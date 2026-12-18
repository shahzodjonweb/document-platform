"""Measure the essay check against teachers, or the handwriting reader against typed transcripts (plan §5.6).

    manage.py ielts_bench writing FOLDER [--reruns 5] [--limit N] [--out results.json]
    manage.py ielts_bench handwriting FOLDER [--out results.json]

writing: FOLDER holds `essays.jsonl`, one essay a line:
    {"id": "t2-014", "task": "task2", "question": "...", "essay": "...",
     "teacher": {"overall": 6.5, "task": 6, "coherence": 7, "lexical": 6, "grammar": 6}}
Each is scored once with the live model (Admin → Integrations → AI), the
first `--reruns` times more for the spread. Teacher-graded essays are kept
out of the repository: they are someone's writing, given for this.

handwriting: FOLDER holds `<name>.txt` (what is written, typed exactly) and
its photos `<name>.jpg`, or `<name>-1.jpg`, `<name>-2.jpg` for more pages
(.png and .webp too). A `<name>.illegible` file beside them marks a page
nobody could read, left out of the rate.

Calls cost money and land in Admin → AI usage under ielts.writing_check.
Nothing is sent anywhere but the model; the results file holds bands and
rates, never the essays.
"""
import json
import time
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

PICTURES = ('.jpg', '.jpeg', '.png', '.webp')


class Command(BaseCommand):
    help = 'Measure the IELTS essay check against teacher bands, or the handwriting reader against transcripts.'

    def add_arguments(self, parser):
        parser.add_argument('bench', choices=['writing', 'handwriting'])
        parser.add_argument('folder')
        parser.add_argument('--reruns', type=int, default=5, help='Times the first essay is scored again (writing).')
        parser.add_argument('--limit', type=int, default=0, help='Score only the first N essays.')
        parser.add_argument('--language', default='en', choices=['en', 'uz', 'ru'], help='Feedback language asked for.')
        parser.add_argument('--out', default='', help='Write the per-essay results and the summary here (JSON).')

    def handle(self, *args, **options):
        from apps.ielts import model_call
        folder = Path(options['folder'])
        if not folder.is_dir():
            raise CommandError(f'No folder {folder}')
        try:
            model_call.config()
        except model_call.NotConfigured as error:
            raise CommandError(str(error)) from None
        result = self.writing(folder, options) if options['bench'] == 'writing' else self.handwriting(folder)
        if options['out']:
            Path(options['out']).write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str) + '\n')
        summary = result['summary']
        self.stdout.write(json.dumps(summary, indent=2, default=str))
        self.stdout.write(self.style.SUCCESS('PASS') if summary['passed'] else self.style.ERROR('FAIL'))

    def writing(self, folder, options):
        from apps.ielts import bench, writing
        from apps.ielts.features import TASKS
        from apps.ielts.validate import words
        source = folder / 'essays.jsonl'
        if not source.is_file():
            raise CommandError(f'No {source}')
        essays = [json.loads(line) for line in source.read_text().splitlines() if line.strip()]
        if options['limit']:
            essays = essays[:options['limit']]
        from apps.ielts import model_call
        config = model_call.config()

        def score(essay):
            if essay['task'] not in TASKS:
                raise CommandError(f'{essay.get("id")}: unknown task {essay["task"]}')
            text = essay['essay'].strip()
            return writing.score(config, task=essay['task'], question=essay['question'], essay=text, words=words(text),
                                 language=options['language'])

        rows = []
        for index, essay in enumerate(essays, 1):
            started = time.monotonic()
            row = {'id': essay.get('id', index), 'task': essay['task'], 'teacher': essay['teacher']}
            try:
                report = score(essay)
                row.update(model={'overall': report['overall'], **{c['key']: c['band'] for c in report['criteria']}},
                           kept=report['quotes']['kept'], dropped=report['quotes']['dropped'],
                           flags=[name for name, on in report['flags'].items() if on])
            except Exception as failure:
                row['error'] = getattr(failure, 'code', type(failure).__name__)
            row['seconds'] = round(time.monotonic() - started, 1)
            rows.append(row)
            self.stdout.write(f'{index}/{len(essays)} {row["id"]}: teacher {essay["teacher"]["overall"]}, '
                              f'model {row.get("model", {}).get("overall", row.get("error"))} ({row["seconds"]} s)')
        reruns = []
        if essays and options['reruns'] > 0:
            first = rows[0].get('model', {}).get('overall')
            reruns = [Decimal(str(first))] if first is not None else []
            for _ in range(options['reruns']):
                try:
                    reruns.append(Decimal(score(essays[0])['overall']))
                except Exception as failure:
                    self.stdout.write(f'rerun failed: {getattr(failure, "code", type(failure).__name__)}')
            self.stdout.write(f'reruns of {rows[0]["id"]}: {", ".join(map(str, reruns))}')
        return {'rows': rows, 'reruns': [str(value) for value in reruns], 'summary': bench.writing_summary(rows, reruns)}

    def handwriting(self, folder):
        from apps.core.images import clean_photo
        from apps.ielts import bench, reads
        rows = []
        for truth in sorted(folder.glob('*.txt')):
            name = truth.stem
            pages = sorted(path for path in folder.iterdir() if path.suffix.lower() in PICTURES
                           and (path.stem == name or path.stem.startswith(f'{name}-')))
            if not pages:
                continue
            row = {'name': name, 'pages': len(pages), 'legible': not (folder / f'{name}.illegible').exists()}
            started = time.monotonic()
            try:
                pictures = [clean_photo(path.read_bytes(), max_bytes=reads.PHOTO_BYTES, max_pixels=reads.PHOTO_PIXELS,
                                        edge=reads.PHOTO_EDGE) for path in pages]
                text = reads.tidy(reads.vision(pictures, 'essay')['text'])
                row.update(wer=round(bench.word_error_rate(truth.read_text(), text), 4), unreadable=text.count('[?]'))
            except Exception as failure:
                row['error'] = getattr(failure, 'code', type(failure).__name__)
            row['seconds'] = round(time.monotonic() - started, 1)
            rows.append(row)
            self.stdout.write(f'{name}: WER {row.get("wer", row.get("error"))}, [?] {row.get("unreadable", 0)} ({row["seconds"]} s)')
        return {'rows': rows, 'summary': bench.handwriting_summary(rows)}
