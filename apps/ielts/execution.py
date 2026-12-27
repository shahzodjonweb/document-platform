"""An essay check or a mock exam run as a job: scored, its report drawn, and the bands kept.

Called by apps.core.services.execute_job for `ielts.writing_check` and `ielts.mock_exam` (execute, validate_quote).
An essay check: The job
carries only the attempt's id; the question and essay are read from the
attempt, encrypted. A job taken again after a worker stopped finds its
attempt `scoring` and scores it again. Whatever fails marks the attempt
`failed` with the job's error, and the job settles failed, which gives the
week's AI document back (allowance.NOT_COUNTED).
"""
from django.utils import timezone

from apps.core.errors import DomainError

from . import bands, model_call, report, writing
from .features import MIN_WORDS, MOCK, TASKS, WRITING

PDF_NAME = 'ielts-writing.pdf'


def title_of(attempt, overall):
    """The report's title, which names its file: 'IELTS Writing Task 2 band 6.5'."""
    label = TASKS[attempt.task]['label'].split(' (')[0]
    return f'IELTS {label} band {bands.text(overall)}'


def _previous(attempt):
    earlier = attempt.previous
    if earlier is None or earlier.status != 'done' or earlier.overall is None:
        return None
    return {'overall': bands.text(earlier.overall), 'scores': dict(earlier.scores or {})}


def execute_writing(job, output_dir):
    from apps.studio.domain import pack, unpack
    from .models import IeltsAttempt
    attempt = (IeltsAttempt.objects.select_related('previous')
               .filter(pk=(job.parameters or {}).get('ielts_attempt_id'), account_id=job.account_id).first())
    if attempt is None or attempt.status not in ('quoted', 'scoring'):
        raise DomainError('version_conflict', 409)
    IeltsAttempt.objects.filter(pk=attempt.pk).update(status='scoring', job=job)
    current = IeltsAttempt.objects.filter(pk=attempt.pk, job=job, status='scoring')
    try:
        sealed = unpack(attempt.encrypted_input)
        try:
            config = model_call.config()
        except model_call.NotConfigured:
            raise DomainError('provider_not_configured', 503) from None
        result = writing.score(config, task=attempt.task, question=sealed['question'], essay=sealed['essay'],
                               words=attempt.words, language=attempt.feedback_language, target=attempt.target_band,
                               previous=_previous(attempt), job=job, account=job.account)
        pdf, pages, missing = report.draw(result, sealed['essay'])
        path = output_dir / PDF_NAME
        path.write_bytes(pdf)
    except Exception as failure:
        code = failure.code if isinstance(failure, DomainError) else 'provider_failed'
        current.update(status='failed', error=code[:40], finished_at=timezone.now())
        raise
    overall = result['overall']
    scores = {criterion['key']: criterion['band'] for criterion in result['criteria']}
    if not current.update(status='done', overall=overall, scores=scores, encrypted_feedback=pack(result),
                          finished_at=timezone.now(), error=''):
        raise DomainError('version_conflict', 409)
    title = title_of(attempt, overall)
    # Numbers only: no word of the essay or the feedback goes on the job or its artifact.
    details = {'ielts_attempt_id': str(attempt.pk), 'task': attempt.task, 'overall': overall, 'scores': scores,
               'words': attempt.words, 'quotes_kept': result['quotes']['kept'],
               'quotes_dropped': result['quotes']['dropped'], 'flags': [name for name, on in result['flags'].items() if on]}
    if missing:
        details['glyphs_replaced'] = len(missing)
    return {'artifacts': [{'path': str(path), 'mime_type': 'application/pdf', 'page_count': pages,
                           'title': title, 'metadata': details}],
            'metadata': {'engine': 'ielts', 'ielts': details}}


def validate_quote(account, quote):
    """At submission through POST /jobs: an essay check's attempt. A mock's job is made by the mock itself (mocks.py), never sent."""
    if quote.feature_id == WRITING:
        return writing.validate_quote(account, quote)
    raise DomainError('version_conflict', 409)


def execute(job, output_dir):
    return execute_mock(job, output_dir) if job.feature_id == MOCK else execute_writing(job, output_dir)


MOCK_PDF = 'ielts-mock-exam.pdf'


def mock_title(result):
    """'IELTS mock exam Reading 6.5 Writing 6.0', which names the file."""
    parts = ['IELTS mock exam']
    for skill in ('reading', 'writing'):
        if (result.get(skill) or {}).get('band'):
            parts.append(f'{skill.title()} {result[skill]["band"]}')
    return ' '.join(parts)


def _writing_paper(mock, items, answers, job, language, target):
    """({'band', 'tasks': [bands]}, [review of each task]) of the mock's essays: each scored as an essay check is."""
    from . import mocks
    from .validate import essay_words as count
    try:
        config = model_call.config()
    except model_call.NotConfigured:
        raise DomainError('provider_not_configured', 503) from None
    plain, reviews = [], []
    for task_spec in mocks.tasks_of(mock, items):
        essay = (answers.get(task_spec['key']) or '').strip()
        words = count(essay)
        entry = {'key': task_spec['key'], 'task': task_spec['task'], 'words': words, 'question': task_spec['question'],
                 'essay': essay, 'min_marked': MIN_WORDS, 'report': None}
        if words < MIN_WORDS:
            # Nothing written is band 0, as in the test; a few words are band 1 ("can only use a few isolated words").
            entry['overall'], scores = ('0.0' if not words else '1.0'), {}
        else:
            report = writing.score(config, task=task_spec['task'], question=task_spec['question'], essay=essay,
                                   words=words, language=language, target=target, job=job, account=job.account,
                                   feature=MOCK)
            entry['report'], entry['overall'] = report, bands.text(report['overall'])
            scores = {criterion['key']: criterion['band'] for criterion in report['criteria']}
        reviews.append(entry)
        plain.append({'key': entry['key'], 'task': entry['task'], 'words': words, 'overall': entry['overall'],
                      'scores': scores})
    marks = {entry['key']: entry['overall'] for entry in plain}
    band = bands.text(bands.paper(marks.get('task1', '0'), marks.get('task2', '0')))
    return {'band': band, 'tasks': plain}, reviews


def execute_mock(job, output_dir):
    """Mark a mock: the Reading paper in code, each essay by the examiner; the result PDF and the bands kept."""
    from apps.studio.domain import pack, unpack
    from . import marking, mock_report, mocks
    from .models import IeltsMock
    from .student import profile_of
    mock = IeltsMock.objects.filter(pk=(job.parameters or {}).get('ielts_mock_id'), account_id=job.account_id).first()
    # Only for its own job: one whose lease ran out may still be marking a mock that was handed to another since.
    if mock is None or mock.status != 'scoring' or mock.job_id != job.id:
        raise DomainError('version_conflict', 409)
    current = IeltsMock.objects.filter(pk=mock.pk, job=job, status='scoring')
    try:
        answers = unpack(mock.encrypted_answers) if mock.encrypted_answers else {}
        items = mocks._items(mock)
        result, review = {}, {}
        if mock.reading_started_at:
            marked = marking.mark(mocks.sets_of(mock, items), answers.get('reading') or {}, mock.module)
            result['reading'] = {key: marked[key] for key in ('raw', 'total', 'band', 'by_type')}
            review['reading'] = marked
        if mock.writing_started_at:
            language = writing.language_of(job.account)
            profile = profile_of(job.account)
            target = profile.target_band if profile else None
            result['writing'], tasks = _writing_paper(mock, items, answers.get('writing') or {}, job, language, target)
            review['writing'] = {'tasks': tasks}
        language = writing.language_of(job.account)
        pdf, pages, missing = mock_report.draw(result, review, mock.module, language)
        path = output_dir / MOCK_PDF
        path.write_bytes(pdf)
    except Exception as failure:
        code = failure.code if isinstance(failure, DomainError) else 'provider_failed'
        current.update(status='failed', error=code[:40], finished_at=timezone.now())
        raise
    if not current.update(status='done', result=result, encrypted_review=pack(review), finished_at=timezone.now(), error=''):
        raise DomainError('version_conflict', 409)
    from apps.core.services import record_event
    record_event(job.account, 'ielts.mock.done', properties={skill: (result.get(skill) or {}).get('band')
                                                              for skill in ('reading', 'writing')},
                 feature_id=MOCK, job=job)
    # Bands and counts only: no answer or essay goes on the job or its file.
    details = {'ielts_mock_id': str(mock.pk), 'module': mock.module,
               **{f'{skill}_band': (result.get(skill) or {}).get('band') for skill in ('reading', 'writing')}}
    if missing:
        details['glyphs_replaced'] = len(missing)
    return {'artifacts': [{'path': str(path), 'mime_type': 'application/pdf', 'page_count': pages,
                           'title': mock_title(result), 'metadata': details}],
            'metadata': {'engine': 'ielts', 'ielts': details}}
