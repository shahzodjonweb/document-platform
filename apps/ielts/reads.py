"""Essays (and questions) on paper or in files, read to text by `runreader`, the accounts taking turns.

A student sends a photo, a scan or a file of what they wrote (upload purpose
`ielts_essay`, then POST /ielts/essay-reads). The read is queued as a row of
its own (models.IeltsEssayRead) and taken by `runreader` beside the CV's
reads, never in a request; in tests and local development
(settings.LOCAL_SYNC_JOBS) it is read as it is asked for.

How a file is read:
- typed text (.txt), a Word file, or PDFs with a text layer: their text,
  through the CV's bounded reader child (extraction.read_cv), no OCR;
- photos, and a PDF without text (a scan): a vision call that copies the
  writing exactly as written, never correcting it, with `[?]` for a word it
  cannot read. Tesseract, which the CV uses, cannot read handwriting.
A Word or text file is read alone; photos and PDFs go together, up to
MAX_PAGES pages of them (handwriting runs to two pages, sometimes four).
When any of those pages is a picture, all are read as pictures, in order, so
no page is left out.

The student then sees the whole text and confirms it or types a corrected
one before anything is checked, so a misread word is never marked as their
mistake. Reads are free, DAILY a day per account, and kept a day: the text
read is the customer's, encrypted as drafts are, and never logged.

The queue's order, leases and sweeping are the CV reader's (cv/reads.py):
the account served longest ago goes first, a read that has waited five
minutes goes ahead, and a reader that dies mid-read leaves the read to be
taken again once its lease lapses, MAX_ATTEMPTS times in all.
"""
import logging
import re
import shutil
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone

from apps.core.errors import DomainError

logger = logging.getLogger(__name__)

QUEUED, READING, DONE, FAILED = 'queued', 'reading', 'done', 'failed'
WAITING = (QUEUED, READING)
PURPOSES = ('essay', 'question')
MAX_FILES = 4
MAX_PAGES = 4
DAILY = 10
# The vision call's own limit, inside the reader's 120-second stop on a deploy.
READ_SECONDS = 90
LEASE_SECONDS = READ_SECONDS + 90
MAX_ATTEMPTS = 2
KEEP_HOURS = 24
OUR_FAILURES = ('reader_error', 'reader_interrupted', 'provider_failed', 'provider_not_configured')
WINDOW = 500
CLAIM_BATCH = 20
MAX_TEXT = 12000
# A PDF page with fewer characters than this has no text layer worth reading: it is a scan.
SCAN_CHARS = 40
PHOTO_EDGE = 2048
PHOTO_BYTES = 25 * 1024 * 1024
PHOTO_PIXELS = 60_000_000

SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['text', 'not_writing'],
          'properties': {'text': {'type': 'string'}, 'not_writing': {'type': 'boolean'}}}

INSTRUCTIONS = {
    'essay': (
        'You copy a student\'s handwritten or printed English answer from photos of paper, so that it can be '
        'marked as an IELTS writing answer. Copy every word exactly as it is written, in the order written, page '
        'after page. Never correct spelling, grammar, punctuation, capital letters or word choice; never add, '
        'repeat or leave out a word; never finish a sentence the writer did not finish. Keep the writer\'s '
        'paragraphs, with a blank line between them. Leave out words the writer crossed out. Write [?] in place '
        'of each word you cannot read with confidence: never guess one. Copy nothing that is not the answer (page '
        'numbers, a printed form\'s labels). If the pictures hold no writing at all, or are not a piece of writing '
        '(a person, a room, an app\'s screen), set not_writing true and leave text empty.'),
    'question': (
        'You copy an IELTS writing task (the question a student was given) from photos, exactly as printed or '
        'written, in the order written, with a blank line between paragraphs. Never correct or reword it, and '
        'never add to it. Leave out page numbers and anything that is not the task. Write [?] for a word you '
        'cannot read. If the pictures hold no such text, set not_writing true and leave text empty.'),
}


def _model():
    from .models import IeltsEssayRead
    return IeltsEssayRead


# --- Asking for a read -----------------------------------------------------------------------

def create(account, input_ids, purpose='essay'):
    """A read of these files (the account's own, uploaded for `ielts_essay`), queued; read now with LOCAL_SYNC_JOBS."""
    from apps.core.services import owned_assets
    if purpose not in PURPOSES:
        raise DomainError('invalid_parameters')
    if not isinstance(input_ids, list) or not input_ids:
        raise DomainError('invalid_inputs')
    if len(input_ids) > MAX_FILES:
        raise DomainError('ielts_read_pages', 413, {'limit': MAX_PAGES})
    assets = owned_assets(account, input_ids)
    kinds = [asset.metadata.get('kind') for asset in assets]
    if any(kind not in ('image', 'pdf', 'docx', 'text') for kind in kinds):
        raise DomainError('unsupported_file')
    typed = [kind for kind in kinds if kind in ('docx', 'text')]
    # A typed document is the whole answer; photos and scans go together.
    if typed and len(assets) > 1:
        raise DomainError('ielts_read_mixed')
    if sum(asset.page_count or 1 for asset in assets if asset.metadata.get('kind') in ('image', 'pdf')) > MAX_PAGES:
        raise DomainError('ielts_read_pages', 413, {'limit': MAX_PAGES})
    if any(asset.metadata.get('encrypted') for asset in assets):
        raise DomainError('unlock_first')
    IeltsEssayRead = _model()
    since = timezone.now() - timedelta(hours=24)
    # One that failed on our side is not one of the day's.
    used = (IeltsEssayRead.objects.filter(account=account, created_at__gte=since)
            .exclude(status=FAILED, error__in=OUR_FAILURES).count())
    if used >= DAILY:
        raise DomainError('ielts_read_limit', 429, {'limit': DAILY}, retryable=True)
    row = IeltsEssayRead.objects.create(account=account, purpose=purpose, input_ids=[str(asset.pk) for asset in assets])
    if settings.LOCAL_SYNC_JOBS:
        taken = take(row)
        if taken is not None:
            perform(taken)
        row.refresh_from_db()
    return row


def result_of(row):
    """What a done read gave: {'text', 'words', 'unreadable'}; None for one not done."""
    if row.status != DONE or not row.encrypted_result:
        return None
    from apps.studio.domain import unpack
    return unpack(row.encrypted_result)


def state(row):
    """A read as GET /ielts/essay-reads/{id} says it; the text only once it is read."""
    result = result_of(row)
    ahead = 0
    if row.status == QUEUED:
        order, reading = queue()
        ahead = next((index for index, queued in enumerate(order) if queued.pk == row.pk), len(order)) + reading
    return {'id': str(row.pk), 'purpose': row.purpose, 'status': row.status, 'ahead': ahead,
            'error': row.error or None, 'text': result['text'] if result else None,
            'words': row.words, 'unreadable': row.unreadable, 'created_at': row.created_at.isoformat()}


# --- The queue ---------------------------------------------------------------------------------

def queue(now=None):
    """(the queued reads in the order they will be read, how many are being read now): the CV reader's turns."""
    from apps.studio.cv.reads import fair_order
    IeltsEssayRead = _model()
    now = now or timezone.now()
    rows = list(IeltsEssayRead.objects.filter(status=QUEUED).only('id', 'account_id', 'created_at')
                .order_by('created_at', 'id')[:WINDOW])
    owners = {row.account_id for row in rows}
    served = dict(IeltsEssayRead.objects.filter(account_id__in=owners, started_at__isnull=False).values('account_id')
                  .annotate(last=Max('started_at')).values_list('account_id', 'last'))
    return fair_order(rows, served, now), IeltsEssayRead.objects.filter(status=READING).count()


def take(row, now=None):
    """`row` taken for reading if it is still queued; None when another reader has it."""
    IeltsEssayRead = _model()
    now = now or timezone.now()
    taken = IeltsEssayRead.objects.filter(pk=row.pk, status=QUEUED).update(
        status=READING, started_at=now, lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
        attempts=F('attempts') + 1)
    return IeltsEssayRead.objects.select_related('account').get(pk=row.pk) if taken else None


def claim(now=None):
    """The next read in turn, taken under a lease (rows locked SKIP LOCKED); None when nothing waits."""
    IeltsEssayRead = _model()
    order, _ = queue(now)
    for start in range(0, len(order), CLAIM_BATCH):
        batch = order[start:start + CLAIM_BATCH]
        with transaction.atomic():
            free = set(IeltsEssayRead.objects.select_for_update(skip_locked=True)
                       .filter(pk__in=[row.pk for row in batch], status=QUEUED).values_list('pk', flat=True))
            for row in batch:
                if row.pk in free:
                    taken = take(row, now)
                    if taken is not None:
                        return taken
    return None


def sweep(now=None):
    """Reads whose reader stopped mid-read: queued again, or failed after MAX_ATTEMPTS. How many."""
    now = now or timezone.now()
    lapsed = _model().objects.filter(status=READING, lease_expires_at__lte=now)
    failed = lapsed.filter(attempts__gte=MAX_ATTEMPTS).update(status=FAILED, error='reader_interrupted',
                                                             finished_at=now, lease_expires_at=None)
    return failed + lapsed.filter(attempts__lt=MAX_ATTEMPTS).update(status=QUEUED, lease_expires_at=None)


def next_read(now=None):
    """One turn of the reader for essays: lapsed reads queued again, and the next in turn read. Whether one was."""
    sweep(now)
    row = claim(now)
    if row is None:
        return False
    perform(row)
    return True


def cleanup(now=None):
    """Reads older than KEEP_HOURS deleted: what they gave lives on only in an essay checked from it. How many."""
    now = now or timezone.now()
    deleted, _ = _model().objects.filter(created_at__lt=now - timedelta(hours=KEEP_HOURS)).delete()
    return deleted


# --- Reading ---------------------------------------------------------------------------------

def tidy(text):
    """The text as read, with its paragraphs kept: no trailing spaces, at most one blank line between paragraphs."""
    text = str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    lines = [line.rstrip() for line in text.split('\n')]
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return text[:MAX_TEXT]


def _photo(raw):
    from apps.core.images import clean_photo
    try:
        return clean_photo(raw, max_bytes=PHOTO_BYTES, max_pixels=PHOTO_PIXELS, edge=PHOTO_EDGE)
    except ValueError:
        raise DomainError('unsupported_file') from None


def _pdf_pictures(path, pages):
    """A scanned PDF's pages as JPEGs, drawn in the processors' sandbox, never in this process."""
    from apps.core.services import storage_path
    from processors.sandbox import execute_sandbox
    scratch_root = storage_path('scratch')
    scratch_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    pictures = []
    with tempfile.TemporaryDirectory(prefix='ielts-read-', dir=scratch_root) as scratch:
        scratch = Path(scratch)
        result = execute_sandbox('pdf.to_images', [path], {'pages': f'1-{pages}', 'format': 'png', 'dpi': 150},
                                 scratch / 'render', timeout=60)
        artifact = result['artifacts'][0]
        produced = Path(artifact['path']).resolve()
        if not produced.is_relative_to(scratch.resolve()) or not produced.is_file():
            raise DomainError('invalid_output')
        if artifact['mime_type'] == 'application/zip':
            with zipfile.ZipFile(produced) as archive:
                for entry in sorted(archive.infolist(), key=lambda entry: entry.filename)[:MAX_PAGES]:
                    if entry.file_size > PHOTO_BYTES:
                        raise DomainError('unsupported_file')
                    pictures.append(_photo(archive.read(entry)))
        else:
            pictures.append(_photo(produced.read_bytes()))
        shutil.rmtree(scratch / 'render', ignore_errors=True)
    return pictures


def _typed(asset, path):
    """The text of a typed answer: a .txt, a Word file or a PDF with a text layer ('' when a page of it is a scan)."""
    kind = asset.metadata.get('kind')
    if kind == 'text':
        from processors.source_text import decode
        # Every encoding the upload takes: UTF-8, Notepad's "Unicode" and its "ANSI". Cut on whole characters.
        return (decode(path.read_bytes()) or '')[:MAX_TEXT]
    from apps.studio.extraction import read_cv
    result = read_cv(path, 'prose' if kind == 'pdf' else kind, ocr_pages=0, seconds=30)
    pages = [str(page.get('text') or '').strip() for page in result['pages'] if isinstance(page, dict)]
    if kind != 'pdf':
        return '\n\n'.join(page for page in pages if page)
    return '' if any(len(page) < SCAN_CHARS for page in pages) else _joined(pages)


def _joined(pages):
    """Pages of running text as one, a sentence that runs over a page's end kept whole."""
    text = ''
    for page in pages:
        text += ('' if not text else '\n\n' if text[-1] in '.!?:"”’)' else ' ') + page
    return text


def read_files(row):
    """{'text', 'not_writing'} for the read's files, by text extraction or the vision call. DomainError when unreadable."""
    from apps.core import storage
    from apps.core.services import owned_assets
    assets = owned_assets(row.account, row.input_ids)
    files = [(asset, storage.local(asset.object_key)) for asset in assets]
    if not all(path.is_file() for _, path in files):
        raise DomainError('file_unavailable', 404)
    kinds = [asset.metadata.get('kind') for asset in assets]
    if 'image' not in kinds:
        typed = [_typed(asset, path) for asset, path in files]
        if all(text.strip() for text in typed):
            return {'text': _joined([text.strip() for text in typed]), 'not_writing': False}
        if any(kind != 'pdf' for kind in kinds):
            raise DomainError('ielts_nothing_read')
    pictures = []
    for asset, path in files:
        if asset.metadata.get('kind') == 'image':
            pictures.append(_photo(path.read_bytes()))
        else:
            pictures.extend(_pdf_pictures(path, min(asset.page_count or 1, MAX_PAGES)))
    return vision(pictures, row.purpose, account=row.account)


def vision(pictures, purpose='essay', *, account=None):
    """{'text', 'not_writing'} copied from these JPEGs (pages in order) by the model; the bench calls this too."""
    from . import model_call
    from .features import WRITING
    content = [{'type': 'input_text', 'text': f'{len(pictures[:MAX_PAGES])} page(s), in order:'}]
    content += [model_call.image_part(picture) for picture in pictures[:MAX_PAGES]]
    try:
        config = model_call.config()
    except model_call.NotConfigured:
        raise DomainError('provider_not_configured', 503) from None
    return model_call.call(config, stage='ielts_read', name='ielts_read', instructions=INSTRUCTIONS[purpose],
                           content=content, schema=SCHEMA, max_output_tokens=6000, timeout=READ_SECONDS,
                           feature=WRITING, account=account)


def finish(row, status, *, result=None, error=''):
    """The read taken as `row` finished; not kept when it was given up and taken again meanwhile."""
    from apps.studio.domain import pack
    values = {'status': status, 'error': error[:40], 'finished_at': timezone.now(), 'lease_expires_at': None}
    if result is not None:
        values.update(encrypted_result=pack(result), words=result['words'], unreadable=result['unreadable'])
    return bool(_model().objects.filter(pk=row.pk, status=READING, attempts=row.attempts).update(**values))


def perform(row):
    """The read taken as `row` read and finished. Nothing of the files or the text is logged."""
    from .validate import essay_words as words
    try:
        answer = read_files(row)
        text = tidy(answer.get('text'))
        if answer.get('not_writing'):
            raise DomainError('ielts_not_writing')
        if not text:
            raise DomainError('ielts_nothing_read')
    except DomainError as exc:
        return finish(row, FAILED, error=exc.code)
    except Exception as failure:
        # The provider's own failures say only their kind; a parser's never say anything of the file.
        logger.warning('An IELTS essay read failed: %s', type(failure).__name__)
        return finish(row, FAILED, error='reader_error')
    return finish(row, DONE, result={'text': text, 'words': words(text), 'unreadable': text.count('[?]')})
