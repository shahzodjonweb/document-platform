"""An essay check run as a job: the attempt's essay scored, its report drawn, and the bands kept.

Called by apps.core.services.execute_job for `ielts.writing_check`. The job
carries only the attempt's id; the question and essay are read from the
attempt, encrypted. A job taken again after a worker stopped finds its
attempt `scoring` and scores it again. Whatever fails marks the attempt
`failed` with the job's error, and the job settles failed, which gives the
week's AI document back (allowance.NOT_COUNTED).
"""
from django.utils import timezone

from apps.core.errors import DomainError

from . import bands, model_call, report, writing
from .features import TASKS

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
    except Exception as failure:
        code = failure.code if isinstance(failure, DomainError) else 'provider_failed'
        IeltsAttempt.objects.filter(pk=attempt.pk).update(status='failed', error=code[:40], finished_at=timezone.now())
        raise
    path = output_dir / PDF_NAME
    path.write_bytes(pdf)
    overall = result['overall']
    scores = {criterion['key']: criterion['band'] for criterion in result['criteria']}
    IeltsAttempt.objects.filter(pk=attempt.pk).update(
        status='done', overall=overall, scores=scores, encrypted_feedback=pack(result), finished_at=timezone.now(),
        error='')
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
