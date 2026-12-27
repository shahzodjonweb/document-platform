#!/usr/bin/env python3
"""Real Uzbek decks, made by the real model and held against the ones kept in tests/fixtures/uzbek_decks.

    OPENAI_API_KEY=… SERPER_API_KEY=… python scripts/bench_uzbek_decks.py OUT [--cases kushon …] [--judge MODEL]

Run it before a prompt, the model or a check of an Uzbek deck changes (apps/studio/uzbek_deck.py, deck_review.py,
strategies.py, a category's languages.uz). The test suite holds the code and the wording of the prompts; what a wording
does to a deck only decks show. A local tool, never run in the image or CI, because it costs money: about 4 cents a
deck, and as much again for a pair when a stronger model judges it.

Every deck is a whole job as production runs it (look-ups, parts side by side, review, drawing), without photographs,
in a process, a database and a folder of its own: OUT/<case>/deck.json and deck.pptx. Then

- it is counted: `measure`, and the faults a slide deck_checks.read finds, averaged over all their slides;
- --judge MODEL: a model (a stronger one than writes the decks) scores the new deck and the kept one side by side, not
  told which is which, on the ten dimensions these decks are held to. Only the difference within a pair means
  something: the scores of two judges, or of two runs of one, do not compare;
- --facts: the false statements planted in the kept decks (each case's "planted") go through the fact check alone, with
  what had been looked up for each deck: how many it finds, and how many other sentences it changes beside them (15 of
  15 and 4 on 24 December 2026).

It ends with 1 when the new decks are worse than the kept ones by more than two runs of one version differ. Read the
decks before believing either answer. --keep then makes the new decks the kept ones.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
KEPT = ROOT / 'tests' / 'fixtures' / 'uzbek_decks'
MODEL = 'gpt-6-luna'
FIELDS = ('id', 'layout', 'heading', 'body', 'items', 'columns', 'notes')
# The layouts that draw the names of their columns: on any other a judge read them as loose words over the slide.
NAMED = ('table', 'comparison', 'pros_cons', 'matrix', 'chart')
# What is worse, more (1) or less (-1) of it, and how far two runs of one version were apart on seven decks.
SPREAD = {'faults': (1, 0.5), 'labels': (1, 0.05), 'restated': (1, 0.12), 'echoed': (1, 0.1), 'repeats': (1, 0.08),
          'tails': (1, 0.1), 'one_form': (1, 0.08), 'stock': (1, 1.2), 'words': (-1, 8), 'note_words': (-1, 8)}
DIMENSIONS = {
    'grammar': 'Uzbek grammar, spelling, apostrophes (o‘, g‘, ʼ), case and possessive endings, agreement, punctuation',
    'naturalness': 'reads as written by an educated native speaker: no calque from English or Russian, no set phrase, no '
                   '"Label: fragment" telegraph style',
    'academic': 'register, terminology and analysis right for the purpose and the audience',
    'accuracy': 'facts, dates, names, terms and calculations are right, nothing is invented, no assumption is sold as a fact',
    'depth': 'concrete content (dates, mechanisms, examples, comparisons, formulas, quotations as the subject needs)',
    'diversity': 'sentence patterns, openings and endings vary naturally',
    'structure': 'sections and headlines are built for this topic, a headline tells its slide\'s message, slides build on '
                 'one another',
    'notes': 'the notes add what a speaker would say aloud and do not restate the slide',
    'repetition': '10: nothing is said twice across slides, headlines, notes and conclusion; 1: constantly',
    'readability': 'the right amount of clear text a slide, one idea each',
}
RUBRIC = (
    'You are a native Uzbek editor of an academic publisher in Tashkent, an expert in the subject and an experienced '
    'lecturer. Two slide decks answer the same request; judge each as the finished text a customer received. You see text '
    'only: design and pictures are not judged. Score each deck from 1 to 10 on each dimension, strictly and by itself: 10 '
    'a demanding editor would print it untouched; 9 two or three tiny touches in the whole deck; 8 about one slide in five '
    'needs an edit; 7 decent, but clearly machine-made, thin or repetitive in places; 6 every second or third slide needs '
    'work; 5 mediocre throughout; 3 or 4 poor. Most automatically written decks deserve 5 to 7. Before the scores, faults: '
    'the up to eight of each deck that cost it most, each with the slide\'s number, the exact words and what is wrong, and '
    'errors: what is not true in it, with what is.\nDimensions:\n'
    + '\n'.join(f'- {name}: {what}.' for name, what in DIMENSIONS.items()))


def cases():
    """{case: {'prompt', 'pages', 'category', 'field', 'reading', 'research', 'kept', 'planted', …}} of the decks kept."""
    return {path.stem: json.loads(path.read_text(encoding='utf-8')) for path in sorted(KEPT.glob('*.json'))}


def spoken(deck):
    """A deck as a judge reads it, its title page left out: it holds the customer's own lines."""
    said = []
    for number, section in enumerate(deck['sections'], 1):
        if number == 1 < len(deck['sections']):
            continue
        rows = [' | '.join(str(item.get(key) or '') for key in ('label', 'value', 'text') if item.get(key))
                for item in section.get('items') or []]
        table = [' | '.join(section['columns'])] if section.get('columns') and section.get('layout') in NAMED else []
        said.append('\n'.join(filter(None, (f"## {number}. {section.get('heading') or ''}", section.get('body'), *table, *rows,
                                            section.get('notes') and f"Notes: {section['notes']}"))))
    return '\n\n'.join(said)


def measure(content):
    """A deck's reading in numbers, for tests and for comparing two versions of the prompts."""
    from apps.studio import deck_checks as checks
    from apps.studio.uzbek_style import FILLER, STOCK, form, sentences
    slides = checks.content_slides(content)
    if not slides:
        return {}
    shown = [checks.shown(section) for section in slides]
    notes = [str(section.get('notes') or '') for section in slides]
    words, noted = [len(' '.join(lines).split()) for lines in shown], [len(note.split()) for note in notes if note.strip()]
    text = ' '.join(f"{' '.join(lines)} {note}" for lines, note in zip(shown, notes))
    forms = [form(sentence) for lines, note in zip(shown, notes) for part in (*lines, note) for sentence in sentences(part)]
    echoed, stock = [checks._echoed(section) for section in slides], dict.fromkeys(STOCK + FILLER)
    return {
        'slides': len(slides),
        'words': statistics.mean(words), 'note_words': statistics.mean(noted) if noted else 0,
        'labels': sum(len(checks.labels(section)) for section in slides)
        / max(sum(len(checks.body_lines(section)) for section in slides), 1),
        'restated': checks.summary(content).get('restated', 0) / len(slides),
        'echoed': sum(len(found) for found, _ in echoed) / max(sum(said for _, said in echoed), 1),
        'repeats': len(checks.repeats(content)) / len(slides),
        'tails': sum(bool(checks.tail('\n'.join(lines))) + bool(checks.tail(note)) for lines, note in zip(shown, notes))
        / (2 * len(slides)),
        'one_form': max(map(forms.count, ('-adi', '-di', '-dir', '-gan'))) / max(len(forms), 1),
        'stock': 1000 * sum(checks._worded(text).count(checks._fold(phrase)) for phrase in stock) / max(len(text.split()), 1),
        'lists': sum(section.get('layout') in ('bullets', 'image_split') for section in slides) / len(slides),
    }


def counted(deck, case):
    """`measure` of a deck, and the faults a slide its checks find."""
    from apps.studio import deck_checks
    ends = next((section['id'] for section in reversed(deck['sections'])
                 if str(section.get('heading') or '').startswith('Xulosa')), None)
    measured = measure(deck)
    found = deck_checks.summary(deck, ends=ends, **case.get('reading') or {})
    return {**measured, 'faults': sum(found.values()) / measured['slides']}


def averages(rows):
    """Each measure over all the slides of the decks `rows`: a deck of one slide does not weigh as much as one of 25."""
    rows = list(rows)
    slides = sum(row['slides'] for row in rows)
    return {key: sum(row[key] * row['slides'] for row in rows) / slides for key in SPREAD}


def worse(new, kept):
    """The measures of the new decks' averages that are worse than the kept ones' by more than their spread."""
    return [f'{key}: {new[key]:.2f}, kept {kept[key]:.2f}' for key, (sign, spread) in SPREAD.items()
            if sign * (new[key] - kept[key]) > spread]


# ---------------------------------------------------------------- a deck, in a process of its own


def surroundings(folder):
    return {**os.environ, 'DEBUG': '1', 'DEVELOPMENT_LOGIN_ENABLED': '1', 'ENABLE_BETA_TOOLS': '1', 'LOCAL_SYNC_JOBS': '0',
            'REDIS_URL': '', 'DJANGO_SETTINGS_MODULE': 'config.settings', 'DATABASE_URL': f'sqlite:///{folder}/db.sqlite3',
            'PRIVATE_STORAGE_ROOT': str(folder / 'private')}


def django_up():
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    import django
    django.setup()


def ordered(name, case, model):
    """(the job of `case`, not run yet; its draft) for a new customer, with the switches production has."""
    from django.conf import settings
    from apps.core.services import submit_job
    from apps.studio import photos
    from apps.studio.categories import catalogue
    from apps.studio.domain import create_draft, generation_quote
    from operations.integrations import save_config
    from tests.test_platform import account
    from tests.test_studio import paid

    def refused(*_, **__):
        raise OSError('no photographs here')
    photos._open = refused
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': model, 'api_key': os.environ['OPENAI_API_KEY'], 'parallel_parts': 'true',
                       'web_research': 'true'})
    if os.environ.get('SERPER_API_KEY'):
        save_config('search', {'enabled': 'true', 'search_key': os.environ['SERPER_API_KEY']})
    save_config('pixabay', {'enabled': 'true', 'pixabay_key': '12345678-' + 'a' * 25})
    options, feature = {'pages': case['pages']}, 'ai.pptx'
    if case.get('category'):
        catalogue._switch = lambda: {'on': True, 'live': [case['category']]}
        options['category'], feature = case['category'], catalogue.get(case['category']).feature_id
    draft = create_draft(customer, {'feature_id': feature, 'prompt': case['prompt'], 'output_locale': 'uz', 'options': options})
    quote = generation_quote(customer, draft.id, draft.version)
    job, _ = submit_job(customer, quote.id, f'bench-{name}')
    return job, draft


def make(name, case, folder, model):
    """One deck, from its request to the drawn file; writes deck.json and deck.pptx."""
    from apps.core import storage
    from apps.core.services import execute_job
    from apps.studio.domain import unpack
    from apps.studio.models import ProviderAttempt
    job, draft = ordered(name, case, model)
    started = time.monotonic()
    job = execute_job(job.id)
    took = round(time.monotonic() - started, 1)
    draft.refresh_from_db()
    kept = unpack(draft.encrypted_data)
    content = kept['content']
    rows = ProviderAttempt.objects.values_list('stage', 'status', 'input_tokens', 'cached_input_tokens', 'output_tokens')
    if job.status == 'succeeded':
        shutil.copy(storage.local(job.artifacts.first().file.object_key), folder / 'deck.pptx')
    (folder / 'deck.json').write_text(json.dumps({
        'case': name, 'status': job.status, 'error': job.error_code, 'seconds': took, 'calls': len(rows),
        'failed_calls': sorted(stage for stage, status, *_ in rows if status != 'succeeded'),
        'tokens': {key: sum(row[place] or 0 for row in rows) for key, place in (('input', 2), ('cached', 3), ('output', 4))},
        'research': [{key: fact[key] for key in ('fact', 'words', 'source_url') if fact.get(key)} for fact in kept.get('research') or []],
        'title': content['title'], 'sections': [{key: section[key] for key in FIELDS if section.get(key)}
                                                for section in content['sections']],
    }, ensure_ascii=False, indent=1), encoding='utf-8')


def checked(name, case, folder, model):
    """The fact check alone on the kept deck with false statements planted in it; writes facts.json."""
    from apps.studio import deck_review, strategies
    from apps.studio.domain import unpack
    from operations.integrations import ai_config
    job, draft = ordered(name, case, model)
    if not case['planted']:
        raise SystemExit(f'{name}: no false statement is planted in its kept deck, so there is nothing to find')
    data, deck = {**unpack(draft.encrypted_data), 'research': case['research']}, json.dumps(case['kept'], ensure_ascii=False)
    for true, false in case['planted']:
        deck = deck.replace(true, false)
    deck, config = json.loads(deck), ai_config()
    slides = [section['id'] for section in deck['sections'][1:] or deck['sections']]
    changes = [change for number, ids in enumerate(deck_review.batches(slides, deck_review.FACTS_SLIDES))
               for change in deck_review._facts(config, data, deck, strategies.known(case.get('brief')), ids, deck_review.Theirs(''),
                                                number=number, job=job, deadline=None)]
    found = [false for true, false in case['planted'] if any(false in change['sentence'] for change in changes)]
    (folder / 'facts.json').write_text(json.dumps({
        'planted': len(case['planted']), 'found': found,
        'others': [change for change in changes if not any(false in change['sentence'] for _, false in case['planted'])],
    }, ensure_ascii=False, indent=1), encoding='utf-8')


def child(what, name, out, model):
    """Runs `make` or `checked` for one case in a process of its own; returns what it wrote, or None."""
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(out / 'empty.sqlite3', folder / 'db.sqlite3')
    done = subprocess.run([sys.executable, __file__, str(out), '--child', what, '--cases', name, '--model', model],
                          env=surroundings(folder), capture_output=True, text=True)
    for left in (*folder.glob('db.sqlite3*'), folder / 'private'):
        shutil.rmtree(left) if left.is_dir() else left.unlink(missing_ok=True)
    made = folder / ('deck.json' if what == 'make' else 'facts.json')
    if done.returncode or not made.exists():
        print(f'{name}: failed\n{done.stderr[-1500:]}')
        return None
    return json.loads(made.read_text(encoding='utf-8'))


# ---------------------------------------------------------------- the judge


def verdict(model, case, new):
    """{'new': {dimension: score}, 'kept': …, 'faults', 'errors'} of one pair, shown in an order the judge is not told."""
    from apps.studio.provider import obj as _obj
    text, number, scores = {'type': 'string'}, {'type': 'number'}, {}
    said = _obj({'faults': {'type': 'array', 'items': _obj({'slide': number, 'quote': text, 'fault': text})},
                 'errors': {'type': 'array', 'items': _obj({'slide': number, 'claim': text, 'correct': text})},
                 'scores': _obj({dimension: number for dimension in DIMENSIONS})})
    order = [('new', new), ('kept', case['kept'])]
    random.shuffle(order)
    body = {'model': model, 'store': False, 'instructions': RUBRIC, 'reasoning': {'effort': 'medium'}, 'max_output_tokens': 16000,
            'input': json.dumps({'request': case['prompt'], 'subject and audience': case['field'],
                                 'first': spoken(order[0][1]), 'second': spoken(order[1][1])}, ensure_ascii=False),
            'text': {'format': {'type': 'json_schema', 'name': 'verdict', 'strict': True,
                                'schema': _obj({'first': said, 'second': said})}}}
    request = urllib.request.Request('https://api.openai.com/v1/responses', json.dumps(body).encode(), {
        'Content-Type': 'application/json', 'Authorization': f"Bearer {os.environ['OPENAI_API_KEY']}"})
    with urllib.request.urlopen(request, timeout=600) as response:
        reply = json.loads(response.read())
    answer = json.loads(''.join(part.get('text', '') for item in reply['output'] if item['type'] == 'message' for part in item['content']))
    for (which, _), place in zip(order, ('first', 'second')):
        scores[which] = answer[place]
    return scores


# ---------------------------------------------------------------- the whole of it


def table(rows):
    """Prints {row: {measure: number}}, a line a row."""
    keys = list(SPREAD)
    print(f"{'':14}" + ''.join(f'{key[:10]:>11}' for key in keys))
    for name, row in rows.items():
        print(f'{name:14}' + ''.join(f'{row[key]:11.2f}' for key in keys))


def main():
    known = cases()
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out', type=Path, help='a folder outside the repository')
    parser.add_argument('--cases', nargs='+', choices=sorted(known), default=sorted(known), metavar='CASE')
    parser.add_argument('--model', default=MODEL, help='what writes the decks')
    parser.add_argument('--judge', metavar='MODEL', help='also scores each new deck beside the kept one')
    parser.add_argument('--facts', action='store_true', help='only the fact check, on the kept decks with errors planted')
    parser.add_argument('--made', action='store_true', help='compare the decks OUT already holds, making none')
    parser.add_argument('--keep', action='store_true', help='make the new decks the kept ones')
    parser.add_argument('--at-once', type=int, default=4)
    parser.add_argument('--child', choices=('make', 'checked'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    out = args.out.resolve()
    if args.child:
        django_up()
        return {'make': make, 'checked': checked}[args.child](args.cases[0], known[args.cases[0]], out / args.cases[0], args.model)
    if ROOT in out.parents or out == ROOT:
        parser.error('OUT is inside the repository')
    if not args.made and not os.environ.get('OPENAI_API_KEY'):
        parser.error('OPENAI_API_KEY is not set')
    out.mkdir(parents=True, exist_ok=True)
    os.environ.update({key: value for key, value in surroundings(out).items() if key != 'DATABASE_URL'},
                      DATABASE_URL=f'sqlite:///{out}/empty.sqlite3')
    django_up()
    if not args.made and not (out / 'empty.sqlite3').exists():
        from django.core.management import call_command
        from django.db import connections
        call_command('migrate', verbosity=0, interactive=False)
        connections.close_all()
    with ThreadPoolExecutor(max_workers=args.at_once) as pool:
        def each(work):
            return {name: row for name, row in zip(args.cases, pool.map(work, args.cases)) if row}
        if args.facts:
            made = each(lambda name: known[name].get('planted') and child('checked', name, out, args.model))
            for name, row in made.items():
                print(f"{name:14}{len(row['found'])} of {row['planted']} found, {len(row['others'])} other sentences changed")
            return None
        if args.made:
            decks = each(lambda name: json.loads((out / name / 'deck.json').read_text(encoding='utf-8'))
                         if (out / name / 'deck.json').exists() else None)
        else:
            decks = each(lambda name: child('make', name, out, args.model))
        for name, deck in decks.items():
            print(f"{name:14}{deck['status']} {deck['error'] or ''} {deck['seconds']} s, {deck['calls']} calls, {deck['tokens']}"
                  + (f", failed {deck['failed_calls']}" if deck['failed_calls'] else ''))
        lost = [name for name in args.cases if name not in decks or decks[name]['status'] != 'succeeded']
        done = [name for name in args.cases if name not in lost]
        if not done:
            print('no deck was made')
            return 1
        new = {name: counted(decks[name], known[name]) for name in done}
        kept = {name: counted(known[name]['kept'], known[name]) for name in done}
        table({**new, 'all, new': averages(new.values()), 'all, kept': averages(kept.values())})
        found = worse(averages(new.values()), averages(kept.values()))
        if args.judge:
            scores = {name: row for name, row in zip(done, pool.map(
                lambda name: verdict(args.judge, known[name], decks[name]), done))}
            (out / 'verdicts.json').write_text(json.dumps(scores, ensure_ascii=False, indent=1), encoding='utf-8')
            for dimension in DIMENSIONS:
                ours, theirs = (statistics.mean(row[which]['scores'][dimension] for row in scores.values()) for which in ('new', 'kept'))
                print(f'{dimension:14}{ours:6.2f}   kept {theirs:.2f}')
                if theirs - ours > 0.7:
                    found.append(f'{dimension}: {ours:.2f}, kept {theirs:.2f}')
    if args.keep:
        for name in done:
            deck = {key: decks[name][key] for key in ('title', 'sections')}
            text = json.dumps(deck, ensure_ascii=False)
            row = {**known[name], 'research': decks[name]['research'], 'kept': deck,
                   'planted': [pair for pair in known[name]['planted'] if text.count(pair[0]) == 1]}
            print(f"{name}: {len(known[name]['planted']) - len(row['planted'])} false statements are to be planted anew")
            (KEPT / f'{name}.json').write_text(json.dumps(row, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('\n'.join([*(f'worse in {line}' for line in found), *(f'{name} was not made' for name in lost)]) or 'no worse than the kept decks')
    return 1 if found or lost else 0


if __name__ == '__main__':
    sys.exit(main())
