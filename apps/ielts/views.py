"""The IELTS API under /api/v1/ielts/: profile, library, essay reads, writing checks and the student's history.

Every route answers `feature_unavailable` (409) unless IELTS is shown to this
account (Admin → IELTS bank) and beta tools are on, so a client asks
`ielts/config` first and draws nothing when it says no. A check is quoted
here and run through the ordinary `POST /jobs`; its report comes back as the
job's file. Essays and feedback are never in a log line or an event.
"""
import random

from django.http import FileResponse, JsonResponse
from django.utils import timezone

from apps.core.errors import DomainError
from apps.core.serializers import quote_data
from apps.core.views import account_limit, api, body

from . import bands, reads, writing
from .features import MAX_WORDS, MIN_WORDS, TASKS, TASK_OF_KIND
from .kinds import LABELS, SKILL_OF, SKILLS

PAGE = 20
QUOTES_PER_MINUTE = 10
READS_PER_MINUTE = 6
TARGETS = [f'{value / 2:.1f}' for value in range(8, 19)]


def _require(request):
    writing.require(request.account)


def _profile(account):
    from .models import IeltsProfile
    profile = IeltsProfile.objects.filter(account=account).first()
    if profile is None:
        return {'module': None, 'target_band': None, 'exam_window': None, 'feedback_language': None, 'onboarded': False}
    return {'module': profile.module or None,
            'target_band': bands.text(profile.target_band) if profile.target_band is not None else None,
            'exam_window': profile.exam_window or None, 'feedback_language': profile.feedback_language or None,
            'onboarded': profile.onboarded_at is not None}


@api(('GET',))
def config(request):
    """Whether IELTS is shown to this account, and the choices its screens offer."""
    from django.conf import settings
    from . import access
    available = bool(settings.ENABLE_BETA_TOOLS and access.available(request.account))
    if not available:
        return {'available': False}
    from .models import IeltsProfile
    return {
        'available': True,
        'profile': _profile(request.account),
        'tasks': [{'id': task, 'label': spec['label'], 'min_words': spec['min_words'], 'minutes': spec['minutes'],
                   'modules': list(spec['modules'])} for task, spec in TASKS.items()],
        'skills': {skill: list(kinds) for skill, kinds in SKILLS.items()},
        'targets': TARGETS, 'exam_windows': [value for value, _ in IeltsProfile.WINDOWS],
        'feedback_languages': list(writing.LANGUAGES),
        'limits': {'essay_min_words': MIN_WORDS, 'essay_max_words': MAX_WORDS, 'read_files': reads.MAX_FILES,
                   'read_pages': reads.MAX_PAGES, 'reads_per_day': reads.DAILY},
    }


@api(('GET', 'PUT'))
def profile(request):
    """The student's answers to the four onboarding questions. PUT sets those given; null clears one."""
    from .models import IeltsProfile
    _require(request)
    if request.method == 'GET':
        return _profile(request.account)
    data = body(request)
    row, _ = IeltsProfile.objects.get_or_create(account=request.account)
    choices = {'module': ('academic', 'general'), 'exam_window': tuple(value for value, _ in IeltsProfile.WINDOWS),
               'feedback_language': writing.LANGUAGES}
    for field, allowed in choices.items():
        if field in data:
            value = data[field] or ''
            if value and value not in allowed:
                raise DomainError('invalid_parameters')
            setattr(row, field, value)
    if 'target_band' in data:
        value = data['target_band']
        if value in (None, ''):
            row.target_band = None
        elif str(value) in TARGETS or f'{float(value):.1f}' in TARGETS:
            row.target_band = f'{float(value):.1f}'
        else:
            raise DomainError('invalid_parameters')
    if data.get('onboarded') and row.onboarded_at is None:
        row.onboarded_at = timezone.now()
    row.save()
    return _profile(request.account)


def _item(item, full=False):
    data = {'slug': item.slug, 'kind': item.kind, 'skill': SKILL_OF[item.kind], 'label': LABELS[item.kind],
            'module': item.module, 'band': item.band, 'topic': item.topic, 'title': item.title,
            'has_key': bool(item.key_pdf_key), 'has_picture': bool(item.image_key),
            'task': TASK_OF_KIND.get(item.kind)}
    if full:
        data['question'] = writing.item_question(item) if item.kind in TASK_OF_KIND else None
    return data


def _published():
    from .models import IeltsItem
    return IeltsItem.objects.filter(status='published').exclude(pdf_key='')


@api(('GET',))
def library(request):
    """Published practice items, newest first: filter by skill, kind, module and topic; 20 a page."""
    _require(request)
    rows = _published()
    skill, kind = request.GET.get('skill'), request.GET.get('kind')
    if skill:
        if skill not in SKILLS:
            raise DomainError('invalid_parameters')
        rows = rows.filter(kind__in=SKILLS[skill])
    if kind:
        if kind not in SKILL_OF:
            raise DomainError('invalid_parameters')
        rows = rows.filter(kind=kind)
    module = request.GET.get('module')
    if module:
        if module not in ('academic', 'general'):
            raise DomainError('invalid_parameters')
        rows = rows.filter(module__in=(module, 'both'))
    if request.GET.get('topic'):
        rows = rows.filter(topic=request.GET['topic'][:80])
    page = max(1, min(500, int(request.GET.get('page', 1))))
    rows = list(rows.order_by('-published_at', 'slug')[(page - 1) * PAGE:page * PAGE + 1])
    return {'items': [_item(item) for item in rows[:PAGE]], 'page': page, 'more': len(rows) > PAGE}


@api(('GET',))
def library_item(request, slug):
    """One published item, with the question as a check is quoted from (writing tasks)."""
    _require(request)
    item = _published().filter(slug=slug).first()
    if item is None:
        raise DomainError('not_found', 404)
    return _item(item, full=True)


@api(('GET',))
def library_file(request, slug, part):
    """An item's PDF (`sheet`, or `key` for the answers) or its chart picture (`picture`). Free for every plan."""
    from apps.core import storage
    from apps.core.services import record_event
    from .features import LIBRARY
    _require(request)
    item = _published().filter(slug=slug).first()
    key = item and {'sheet': item.pdf_key, 'key': item.key_pdf_key, 'picture': item.image_key}.get(part)
    if not key:
        raise DomainError('not_found', 404)
    path = storage.local(key)
    if not path.is_file():
        raise DomainError('file_unavailable', 404)
    record_event(request.account, 'ielts.library_opened', properties={'kind': item.kind, 'part': part}, feature_id=LIBRARY)
    picture = part == 'picture'
    name = f'{item.slug}{"-answers" if part == "key" else ""}.{"png" if picture else "pdf"}'
    return FileResponse(path.open('rb'), content_type='image/png' if picture else 'application/pdf',
                        as_attachment=not picture, filename=name)


@api(('GET',))
def random_question(request):
    """A published question for this task the student has not checked an essay on yet, when there is one."""
    from .models import IeltsAttempt
    _require(request)
    task = request.GET.get('task', 'task2')
    if task not in TASKS:
        raise DomainError('invalid_parameters')
    rows = _published().filter(kind=TASKS[task]['kind'])
    used = IeltsAttempt.objects.filter(account=request.account, item__isnull=False).values_list('item_id', flat=True)
    fresh = list(rows.exclude(pk__in=used).values_list('pk', flat=True)[:200]) or list(rows.values_list('pk', flat=True)[:200])
    if not fresh:
        raise DomainError('not_found', 404)
    return _item(rows.get(pk=random.choice(fresh)), full=True)


@api(('POST',))
def essay_reads(request):
    """Read photos, a scan or a file of an essay (or of its question) to text: queued, then GET until done."""
    _require(request)
    account_limit(request.account, 'ielts_reads', READS_PER_MINUTE)
    data = body(request)
    row = reads.create(request.account, data.get('input_ids'), data.get('purpose', 'essay'))
    return JsonResponse(reads.state(row), status=201)


@api(('GET',))
def essay_read(request, pk):
    """How a read stands; its text once read, for the student to confirm or correct."""
    from .models import IeltsEssayRead
    _require(request)
    row = IeltsEssayRead.objects.filter(pk=pk, account=request.account).first()
    if row is None:
        raise DomainError('not_found', 404)
    return reads.state(row)


@api(('POST',))
def writing_quote(request):
    """Quote an essay check: one of the week's AI documents. Run it with POST /jobs and the quote's id."""
    _require(request)
    account_limit(request.account, 'ielts_quotes', QUOTES_PER_MINUTE)
    quote, attempt, warnings = writing.quote(request.account, body(request, 65536))
    return JsonResponse({**quote_data(quote), 'attempt_id': str(attempt.pk), 'words': attempt.words,
                         'min_words': TASKS[attempt.task]['min_words'], 'warnings': warnings}, status=201)


def _attempt(attempt, full=False):
    data = {'id': str(attempt.pk), 'task': attempt.task, 'label': TASKS[attempt.task]['label'], 'status': attempt.status,
            'words': attempt.words, 'overall': bands.text(attempt.overall) if attempt.overall is not None else None,
            'scores': attempt.scores or {}, 'target_band': bands.text(attempt.target_band) if attempt.target_band is not None else None,
            'item_slug': attempt.item.slug if attempt.item_id and attempt.item else None,
            'job_id': str(attempt.job_id) if attempt.job_id else None, 'previous_id': str(attempt.previous_id) if attempt.previous_id else None,
            'error': attempt.error or None, 'created_at': attempt.created_at.isoformat(),
            'finished_at': attempt.finished_at.isoformat() if attempt.finished_at else None}
    if full and attempt.status == 'done':
        from apps.studio.domain import unpack
        feedback = unpack(attempt.encrypted_feedback)
        sealed = unpack(attempt.encrypted_input)
        data['feedback'] = {key: feedback[key] for key in ('criteria', 'fix_first', 'vocabulary', 'rewrite', 'summary',
                                                             'progress', 'flags', 'under_length', 'language')}
        data['question'], data['essay'] = sealed['question'], sealed['essay']
    return data


@api(('GET', 'DELETE'))
def attempts(request):
    """The student's checked essays, newest first, bands only; DELETE removes every one of them ("Delete my IELTS history")."""
    from .models import IeltsAttempt, IeltsEssayRead
    _require(request)
    if request.method == 'DELETE':
        deleted, _ = IeltsAttempt.objects.filter(account=request.account).exclude(status='scoring').delete()
        IeltsEssayRead.objects.filter(account=request.account).exclude(status='reading').delete()
        return {'deleted': deleted}
    page = max(1, min(500, int(request.GET.get('page', 1))))
    rows = list(IeltsAttempt.objects.filter(account=request.account, status__in=('scoring', 'done', 'failed'))
                .select_related('item').order_by('-created_at')[(page - 1) * PAGE:page * PAGE + 1])
    return {'attempts': [_attempt(row) for row in rows[:PAGE]], 'page': page, 'more': len(rows) > PAGE}


@api(('GET', 'DELETE'))
def attempt(request, pk):
    """One checked essay: its bands, and once done the feedback, the question and the essay. DELETE removes it."""
    from .models import IeltsAttempt
    _require(request)
    row = IeltsAttempt.objects.select_related('item').filter(pk=pk, account=request.account).first()
    if row is None:
        raise DomainError('not_found', 404)
    if request.method == 'DELETE':
        if row.status == 'scoring':
            raise DomainError('ielts_attempt_busy', 409, retryable=True)
        row.delete()
        return {'deleted': 1}
    return _attempt(row, full=True)
