"""The IELTS API under /api/v1/ielts/: profile, library, essay reads, writing checks and the student's history.

Every route answers `feature_unavailable` (409) unless IELTS is shown to this
account (Admin → IELTS bank) and beta tools are on, so a client asks
`ielts/config` first and draws nothing when it says no. A check is quoted
here and run through the ordinary `POST /jobs`; its report comes back as the
job's file. Essays and feedback are never in a log line or an event.
"""
from django.http import FileResponse, JsonResponse
from django.utils import timezone

from apps.core.errors import DomainError
from apps.core.serializers import quote_data
from apps.core.views import account_limit, api, body

from . import bands, mocks, reads, student, writing
from .features import MAX_WORDS, MIN_WORDS, TASKS, TASK_OF_KIND
from .kinds import LABELS, SKILL_OF, SKILLS

PAGE = 20
QUOTES_PER_MINUTE = 10
READS_PER_MINUTE = 6
TARGETS = [f'{value / 2:.1f}' for value in range(8, 19)]


def _require(request):
    writing.require(request.account)


def _channel(request):
    """Where a request comes from, as the client says: the Mini App inside Telegram, else the web."""
    return 'mini_app' if request.headers.get('X-Client-Channel') == 'mini_app' else 'web'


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
    _require(request)
    if request.method == 'GET':
        return _profile(request.account)
    data = body(request)
    student.save_profile(request.account, **{field: data[field] for field in student.PROFILE_FIELDS if field in data},
                         onboarded=bool(data.get('onboarded')))
    return _profile(request.account)


def _item(item, full=False):
    data = {'slug': item.slug, 'kind': item.kind, 'skill': SKILL_OF[item.kind], 'label': LABELS[item.kind],
            'module': item.module, 'band': item.band, 'topic': item.topic, 'title': item.title,
            'has_key': bool(item.key_pdf_key), 'has_picture': bool(item.image_key),
            'task': TASK_OF_KIND.get(item.kind)}
    if full:
        data['question'], data['picture_text'] = writing.shown_question(item) if item.kind in TASK_OF_KIND else (None, '')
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


# Inside Telegram the mini-app saves a PDF through Telegram itself (WebApp.downloadFile), which fetches it
# without the session cookie: as for a result (apps/core/views.artifact_link), it takes a link signed for
# one file of one item for one account, good for a few minutes and only while that account's sign-ins stand.
LINK_SALT = 'docmaster.ielts-library-link'
PARTS = ('sheet', 'key', 'picture')


def _file_of(slug, part, account=None):
    """(item, storage key) of a published item's file, or not_found. The chart of a mock this account took is still
    served when the item has been retired since: it is part of the paper."""
    item = _published().filter(slug=slug).first() if part in PARTS else None
    if item is None and part == 'picture' and account is not None:
        from .models import IeltsItem, IeltsMock
        found = IeltsItem.objects.filter(slug=slug).first()
        if found and any((items or {}).get('task1') == str(found.pk) for items in
                         IeltsMock.objects.filter(account=account).values_list('items', flat=True)):
            item = found
    key = item and {'sheet': item.pdf_key, 'key': item.key_pdf_key, 'picture': item.image_key}.get(part)
    if not key:
        raise DomainError('not_found', 404)
    return item, key


def _name_of(item, part):
    return f'{item.slug}{"-answers" if part == "key" else ""}.{"png" if part == "picture" else "pdf"}'


def _linked_account(token, slug, part):
    """The account a library link was signed for, or None for one forged, old, for another file, or signed out since."""
    from django.core import signing
    from apps.core.models import Account
    from apps.core.views import LINK_SECONDS
    try:
        data = signing.loads(token, salt=LINK_SALT, max_age=LINK_SECONDS)
    except signing.BadSignature:
        return None
    if not isinstance(data, dict) or data.get('slug') != slug or data.get('part') != part:
        return None
    account = Account.objects.filter(pk=data.get('account'), deletion_requested_at__isnull=True).first()
    return account if account and data.get('auth') == account.auth_version else None


@api(('POST',))
def library_link(request, slug, part):
    """A link to an item's file that needs no session, for Telegram's own download in the mini-app."""
    from django.core import signing
    from apps.core import storage
    from apps.core.views import LINK_SECONDS, throttle
    _require(request)
    throttle(request, 'ielts_library_link', 30)
    item, key = _file_of(slug, part, request.account)
    if not storage.local(key).is_file():
        raise DomainError('file_unavailable', 404)
    # The PDF is counted here, as a file task: the link's own fetch (by Telegram, or the browser) counts nothing more.
    student.take_file(request.account, item, part, _channel(request))
    token = signing.dumps({'slug': slug, 'part': part, 'account': str(request.account.pk),
                           'auth': request.account.auth_version}, salt=LINK_SALT)
    return {'url': f'/api/v1/ielts/library/{slug}/{part}?link={token}', 'name': _name_of(item, part),
            'expires_in': LINK_SECONDS}


@api(('GET',), auth=False)
def library_file(request, slug, part):
    """An item's PDF (`sheet`, or `key` for the answers) or its chart picture (`picture`).
    The session first, which counts a PDF as one of the week's file tasks (student.take_file); without one, a
    link signed by library_link, which counted it already."""
    from apps.core import storage
    from apps.core.services import record_event
    from apps.core.views import TELEGRAM_WEB
    from .features import LIBRARY
    linked = request.account is None
    request.account = request.account or _linked_account(request.GET.get('link', ''), slug, part)
    if request.account is None:
        raise DomainError('authentication_required', 401)
    _require(request)
    item, key = _file_of(slug, part, request.account)
    path = storage.local(key)
    if not path.is_file():
        raise DomainError('file_unavailable', 404)
    if not linked:
        student.take_file(request.account, item, part, _channel(request))
    record_event(request.account, 'ielts.library_opened', properties={'kind': item.kind, 'part': part}, feature_id=LIBRARY)
    picture = part == 'picture'
    response = FileResponse(path.open('rb'), content_type='image/png' if picture else 'application/pdf',
                            as_attachment=not picture, filename=_name_of(item, part))
    # Telegram Web fetches the file from its own page (core.telegram.org/bots/webapps, downloadFile).
    if linked:
        response['Access-Control-Allow-Origin'] = TELEGRAM_WEB
    return response


@api(('GET',))
def random_question(request):
    """A published question for this task the student has not checked an essay on yet, when there is one."""
    _require(request)
    task = request.GET.get('task', 'task2')
    if task not in TASKS:
        raise DomainError('invalid_parameters')
    # The questions just shown, so "Another question" gives another while there is one.
    exclude = [slug for slug in request.GET.get('exclude', '').split(',') if slug][:20]
    item = student.random_item(request.account, task, exclude)
    if item is None:
        raise DomainError('not_found', 404)
    return _item(item, full=True)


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
    # A check whose job waits for its turn is, to the student, already being checked.
    status = 'scoring' if writing.busy(attempt) else attempt.status
    data = {'id': str(attempt.pk), 'task': attempt.task, 'label': TASKS[attempt.task]['label'], 'status': status,
            'words': attempt.words, 'overall': bands.text(attempt.overall) if attempt.overall is not None else None,
            'scores': attempt.scores or {}, 'target_band': bands.text(attempt.target_band) if attempt.target_band is not None else None,
            'item_slug': attempt.item.slug if attempt.item_id and attempt.item else None,
            'job_id': str(attempt.job_id) if attempt.job_id else None, 'previous_id': str(attempt.previous_id) if attempt.previous_id else None,
            'error': attempt.error or None, 'created_at': attempt.created_at.isoformat(),
            'finished_at': attempt.finished_at.isoformat() if attempt.finished_at else None}
    if full and attempt.status in ('done', 'failed'):
        # A check that did not finish gives its essay back too: "Check it again" may be tapped on another device.
        from apps.studio.domain import unpack
        sealed = unpack(attempt.encrypted_input)
        data['question'], data['essay'] = sealed['question'], sealed['essay']
    if full and attempt.status == 'done':
        feedback = unpack(attempt.encrypted_feedback)
        data['feedback'] = {key: feedback[key] for key in ('criteria', 'fix_first', 'vocabulary', 'rewrite', 'summary',
                                                             'progress', 'flags', 'under_length', 'language')}
    return data


@api(('GET', 'DELETE'))
def attempts(request):
    """The student's checked essays, newest first, bands only; DELETE removes every one of them ("Delete my IELTS history")."""
    from .models import IeltsAttempt
    _require(request)
    if request.method == 'DELETE':
        return {'deleted': student.forget_history(request.account)}
    page = max(1, min(500, int(request.GET.get('page', 1))))
    writing.stopped(request.account)
    rows = list(IeltsAttempt.objects.filter(account=request.account).exclude(status='quoted', job__isnull=True)
                .select_related('item').order_by('-created_at')[(page - 1) * PAGE:page * PAGE + 1])
    return {'attempts': [_attempt(row) for row in rows[:PAGE]], 'page': page, 'more': len(rows) > PAGE}


@api(('GET', 'DELETE'))
def attempt(request, pk):
    """One checked essay: its bands, the question and the essay, and once done the feedback. DELETE removes it."""
    from .models import IeltsAttempt
    _require(request)
    writing.stopped(request.account)
    row = IeltsAttempt.objects.select_related('item').filter(pk=pk, account=request.account).first()
    if row is None:
        raise DomainError('not_found', 404)
    if request.method == 'DELETE':
        if writing.busy(row):
            raise DomainError('ielts_attempt_busy', 409, retryable=True)
        student.drop_files(request.account, [row.job_id])
        row.delete()
        return {'deleted': 1}
    return _attempt(row, full=True)


# ------------------------------------------------------------------ mock exams

SAVES_PER_MINUTE = 120


def _mock_of(request, pk):
    from .models import IeltsMock
    row = IeltsMock.objects.filter(pk=pk, account=request.account).first()
    if row is None:
        raise DomainError('not_found', 404)
    return row


def _review(mock):
    """What a marked mock shows: the bands, Reading question by question, and each essay's feedback."""
    from apps.studio.domain import unpack
    if mock.status != 'done' or not mock.encrypted_review:
        return None
    review = unpack(mock.encrypted_review)
    # A skill not taken is there as null, as the contract has it.
    result = {'reading': None, 'writing': None, **(mock.result or {})}
    if review.get('reading'):
        result['reading'] = {**result.get('reading', {}), 'review': review['reading']['review']}
    if review.get('writing'):
        tasks = []
        for plain, full in zip(result['writing']['tasks'], review['writing']['tasks']):
            feedback = None
            if full.get('report'):
                feedback = {key: full['report'][key] for key in ('criteria', 'fix_first', 'vocabulary', 'rewrite', 'summary',
                                                                  'flags', 'under_length', 'language') if key in full['report']}
            tasks.append({**plain, 'label': TASKS[plain['task']]['label'], 'question': full['question'],
                          'essay': full['essay'], 'feedback': feedback})
        result['writing'] = {**result['writing'], 'tasks': tasks}
    return result


def _section(mock, name, now):
    started, deadline, done = (getattr(mock, f'{name}_started_at'), getattr(mock, f'{name}_deadline'),
                               getattr(mock, f'{name}_done_at'))
    if done:
        state = 'done'
    elif started:
        state = 'open'
    elif mock.status == name:
        state = 'ready'
    elif name == 'writing' and mock.status == 'reading':
        state = 'waiting'
    else:
        state = 'not_taken'
    return {'state': state, 'minutes': mocks.MINUTES[name],
            'started_at': started.isoformat() if started else None,
            'deadline': deadline.isoformat() if deadline else None, 'done_at': done.isoformat() if done else None}


def _mock(mock):
    """A mock for its screens: where it stands, and the paper of the section open now with the answers saved."""
    from apps.studio.domain import unpack
    now = timezone.now()
    items = mocks._items(mock)
    data = {**mocks.summary(mock), 'now': now.isoformat(), 'expires_at': mock.expires_at.isoformat(),
            'error': mock.error or None, 'questions': mocks.total_questions(mock, items),
            'sections': {name: _section(mock, name, now) for name in mocks.SECTIONS},
            'reading': None, 'writing': None, 'result': None}
    answers = unpack(mock.encrypted_answers) if mock.encrypted_answers else {}
    if mock.status == 'reading' and mock.reading_started_at:
        data['reading'] = {'passages': mocks.paper(mock, items), 'answers': answers.get('reading') or {}}
    if mock.status == 'writing' and mock.writing_started_at:
        tasks = mocks.tasks_of(mock, items)
        for task in tasks:
            task['question'], task['picture_text'] = writing.shown_question(items[str(mock.items[task['key']])])
        data['writing'] = {'tasks': tasks, 'answers': answers.get('writing') or {}}
    data['result'] = _review(mock)
    return data


@api(('GET', 'POST'))
def mocks_list(request):
    """GET: the student's mocks, newest first, and whether one can start. POST: start one (or open the one being taken)."""
    from apps.core.policy import usage_snapshot
    _require(request)
    if request.method == 'POST':
        account_limit(request.account, 'ielts_mocks', 10)
        data = body(request)
        mock, made = mocks.start(request.account, str(data.get('module') or ''), _channel(request))
        return JsonResponse(_mock(mock), status=201 if made else 200)
    rows = mocks.history(request.account)
    current = next((row for row in rows if row.status in ('reading', 'writing')), None)
    return {'mocks': [mocks.summary(row) for row in rows], 'open': mocks.summary(current) if current else None,
            'ready': {module: mocks.ready(module) for module in mocks.MODULES},
            'week': usage_snapshot(request.account)['ai_documents'],
            'sections': [{'id': name, 'minutes': mocks.MINUTES[name]} for name in mocks.SECTIONS]}


@api(('GET', 'DELETE'))
def mock(request, pk):
    """GET: one mock, as time has left it. DELETE: a finished one (not one being taken or marked)."""
    _require(request)
    row = mocks.refresh(_mock_of(request, pk))
    if row is None:
        raise DomainError('not_found', 404)
    if request.method == 'DELETE':
        if row.status not in ('done', 'failed'):
            raise DomainError('ielts_mock_busy', 409)
        student.drop_files(request.account, [row.job_id])
        row.delete()
        return {'deleted': 1}
    return _mock(row)


@api(('POST', 'PUT'))
def mock_section(request, pk, section, action):
    """`start` a section's clock; PUT `answers` to save as they change; POST `submit` to hand the section in."""
    _require(request)
    if section not in mocks.SECTIONS or action not in ('start', 'answers', 'submit'):
        raise DomainError('not_found', 404)
    if (action == 'answers') != (request.method == 'PUT'):
        raise DomainError('method_not_allowed', 405)
    row = _mock_of(request, pk)
    if action == 'start':
        return _mock(mocks.open_section(row, section))
    account_limit(request.account, 'ielts_mock_saves', SAVES_PER_MINUTE)
    data = body(request, 131072)
    row = mocks.save(row, section, data.get('answers') or {}, hand_in=action == 'submit')
    if action == 'answers':
        deadline = getattr(row, f'{section}_deadline')
        return {'saved_at': timezone.now().isoformat(), 'deadline': deadline.isoformat() if deadline else None}
    return _mock(row)


@api(('POST',))
def mock_again(request, pk):
    """Mark a mock whose marking failed once more: one of the week's AI documents again."""
    _require(request)
    return _mock(mocks.again(_mock_of(request, pk)))
