"""What staff do with a bank item, and how Admin → IELTS shows one.

- `publish`: an item waiting for review (or one retired) goes into the
  library. Its PDFs (and a chart's PNG) are drawn then, once, and kept in
  apps.core.storage under `ielts/<id>/`; an item retired and published again
  keeps the files it had. Nothing is drawn on a customer's request.
- `redraw`: published files are drawn again once when their kind's drawing
  is mended (render.VERSIONS); the cleanup loop does it.
- `reject`: an item waiting for review is turned down, with a note.
- `retire`: a published item leaves the library; its files stay.

Every action is audited (`ielts.publish`, `ielts.reject`, `ielts.retire`).
"""
from django.db import transaction
from django.utils import timezone

from apps.core import storage

from . import render
from .validate import figure
from .kinds import CHART, CUE_CARD, LETTER, MCQ, PART1, READING, TASK2, VOCABULARY
from .models import IeltsItem

PDF, PNG = 'application/pdf', 'image/png'
NOTE_LIMIT = 1000


class BankError(ValueError):
    """An action that does not fit the item's status; `code` names it for Admin."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _locked(item_id):
    return IeltsItem.objects.select_for_update().filter(pk=item_id).first()


def _draw(item):
    """Draw the item's files and keep them on it (not saved here)."""
    now = render.version(item)
    # A file drawn anew has a name of its own, so no copy of the old one is ever served for it;
    # the old one, on no item any more, is pruned a day later (storage.prune).
    base, tail = f'ielts/{item.id}', '' if now == 1 else f'-{now}'
    item.pdf_key = f'{base}/sheet{tail}.pdf'
    storage.write(item.pdf_key, render.sheet(item), PDF)
    answers = render.key(item)
    if answers:
        item.key_pdf_key = f'{base}/answers{tail}.pdf'
        storage.write(item.key_pdf_key, answers, PDF)
    if item.kind == CHART:
        item.image_key = f'{base}/chart{tail}.png'
        storage.write(item.image_key, render.chart_png(item), PNG)
    # Telegram's copies are of the old files.
    item.telegram_file_ids = {}
    item.checks = {**item.checks, 'render': {'dropped': render.dropped(item), 'version': now}}


def _outdated(item):
    return ((item.checks or {}).get('render') or {}).get('version', 1) < render.version(item)


def redraw(limit=60):
    """Draw again the published files of kinds drawn better since (render.VERSIONS); how many items.

    Run by the cleanup loop, so a release that mends the drawing mends what
    is already in the library, without anyone retiring and publishing it.
    """
    done = 0
    rows = IeltsItem.objects.filter(kind__in=render.VERSIONS, status='published').exclude(pdf_key='')
    for row in rows.only('id', 'kind', 'checks').order_by('id'):
        if done >= limit:
            break
        if not _outdated(row):
            continue
        with transaction.atomic():
            item = _locked(row.pk)
            if item is None or item.status != 'published' or not _outdated(item):
                continue
            _draw(item)
            item.save(update_fields=['pdf_key', 'key_pdf_key', 'image_key', 'telegram_file_ids', 'checks'])
        done += 1
    return done


def publish(item_id, user, note=''):
    from operations.auth import audit
    with transaction.atomic():
        item = _locked(item_id)
        if item is None:
            raise BankError('not_found')
        if item.status not in ('review', 'retired'):
            raise BankError('not_publishable')
        if not (item.pdf_key and storage.exists(item.pdf_key)) or _outdated(item):
            _draw(item)
        before = item.status
        now = timezone.now()
        item.status, item.published_at = 'published', item.published_at or now
        if before == 'review':
            item.reviewed_by, item.reviewed_at = user, now
        if note:
            item.note = note[:NOTE_LIMIT]
        item.save()
        audit(user, 'ielts.publish', item.slug, reason=f'Published IELTS item {item.title}'[:1000],
              before={'status': before}, after={'status': 'published'})
    return item


def reject(item_id, user, note):
    from operations.auth import audit
    note = ' '.join((note or '').split())[:NOTE_LIMIT]
    if not note:
        raise BankError('note_required')
    with transaction.atomic():
        item = _locked(item_id)
        if item is None:
            raise BankError('not_found')
        if item.status != 'review':
            raise BankError('not_rejectable')
        item.status, item.note, item.reviewed_by, item.reviewed_at = 'rejected', note, user, timezone.now()
        item.save()
        audit(user, 'ielts.reject', item.slug, reason=f'Rejected IELTS item {item.title}: {note}'[:1000],
              before={'status': 'review'}, after={'status': 'rejected'})
    return item


def retire(item_id, user):
    from operations.auth import audit
    with transaction.atomic():
        item = _locked(item_id)
        if item is None:
            raise BankError('not_found')
        if item.status != 'published':
            raise BankError('not_retirable')
        item.status = 'retired'
        item.save()
        audit(user, 'ielts.retire', item.slug, reason=f'Retired IELTS item {item.title}'[:1000],
              before={'status': 'published'}, after={'status': 'retired'})
    return item


# ---------------------------------------------------------------- what Admin shows


def _block(heading, paragraphs=(), items=(), rows=(), note=''):
    return {'heading': heading, 'paragraphs': [p for p in paragraphs if p], 'items': [i for i in items if i],
            'rows': list(rows), 'note': note}


def _reading_preview(content):
    blocks = [_block(content['passage']['title'],
                     [f'{paragraph["label"]}  {paragraph["text"]}' for paragraph in content['passage']['paragraphs']])]
    for group in content['groups']:
        numbers = [question['number'] for question in group['questions']]
        heading = f'Questions {numbers[0]}–{numbers[-1]} · {group["type"]}' if numbers else group['type']
        items = [f'{option["label"]}  {option["text"]}' for option in group['options']]
        rows = []
        for question in group['questions']:
            text = question['text']
            if group['type'] == MCQ:
                text += ' — ' + ' / '.join(f'{option["label"]} {option["text"]}' for option in question['options'])
            answer = question['answer'] + (f' (also: {", ".join(question["accepted"])})' if question['accepted'] else '')
            why = question['explanation'] + (f' “{question["evidence"]}”' if question['evidence'] else '')
            rows.append([str(question['number']), text, answer, why])
        blocks.append(_block(heading, [group['instructions']], items, rows,
                             note=f'Word limit: {group["word_limit"]}' if group['word_limit'] else ''))
    return blocks


def _writing_preview(item):
    content = item.content
    if item.kind == LETTER:
        task = _block('Question', [content['situation'], f'Tone: {content["tone"]}'], content['bullets'])
    elif item.kind == CHART:
        chart = content['chart']
        rows = [[series['name'], *[figure(value) for value in series['values']]] for series in chart['series']]
        task = _block('Question', [content['question'], f'{chart["type"]} chart: {chart["title"]} ({chart["unit"]})'],
                      rows=[['', *chart['categories']], *rows])
    else:
        task = _block('Question', [content['question'], f'Essay type: {content["essay_type"]}'],
                      content['planning_tips'])
    return [task,
            _block('Model answer', content['model_answer']),
            _block('Why it works', items=[f'{note["point"]} — {note["why"]}' for note in content['notes']]),
            _block('Useful language', items=[f'{entry["phrase"]} — {entry["meaning"]}' for entry in content['vocabulary']])]


def preview(item):
    """The item's content as headed blocks of paragraphs, list items and table rows, for the review page."""
    content = item.content
    if item.kind == READING:
        return _reading_preview(content)
    if item.kind in (TASK2, CHART, LETTER):
        return _writing_preview(item)
    if item.kind == PART1:
        return [_block(f'{number}. {question["text"]}', [question['sample_answer']], question['phrases'])
                for number, question in enumerate(content['questions'], 1)]
    if item.kind == CUE_CARD:
        card = content['card']
        return [_block('Cue card', [card['prompt'], card['closing']], card['points']),
                _block('Sample talk', [content['sample_answer']]),
                *[_block(f'Part 3 · {number}. {question["text"]}', [question['sample_answer']])
                  for number, question in enumerate(content['part3'], 1)]]
    if item.kind == VOCABULARY:
        return [_block('Words', rows=[[entry['word'], entry['part_of_speech'], entry['definition'], entry['example'],
                                       '; '.join(entry['collocations']), entry['uz'], entry['ru']]
                                      for entry in content['words']])]
    return []

