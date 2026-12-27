"""Mock exams made of the bank: a timed Reading paper and a timed Writing paper, marked as the test marks them.

A mock is three published reading sets of the student's module, one from
each band level and easiest first, numbered on as one paper (39 to 42
questions, scaled to 40 when marked), then Task 1 (an Academic chart or a
General Training letter) and Task 2. Items the student met in an earlier
mock come last. Listening and Speaking are not in it yet (ielts-plan §11).

Counting: starting takes one of the week's AI documents at once, because the
mock holds a place while it is being taken (IeltsMock.HOLDING, counted by
apps/core/allowance.py). Finishing turns the place into the marking job
(`ielts.mock_exam`), which counts instead, in the week the mock was started
(`taken_at`), so one taken over Sunday night is not counted in both; a job
that fails gives it back, and so does a mock let go without being opened.

Time: each section's clock starts when it is opened; the server holds the
deadline and takes answers until GRACE after it, for a slow network. Reading
comes first. A mock lasts LIFETIME: when the writing time runs out, or the
mock's day ends with no section open, it is marked with what was saved
(finish_due, from the cleanup loop, and whenever the mock is looked at). One
whose Reading was never opened has nothing to mark: it is deleted. A writing
section never opened is not taken; an empty task is band 0.

Answers and essays are the customer's, kept encrypted (apps.studio.domain.pack)
and never logged; the bands are plain.
"""
import hashlib
import json
import logging
import random
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.errors import DomainError

from .features import MAX_ESSAY_CHARS, MIN_WORDS, MOCK, TASKS
from .kinds import CHART, LETTER, READING, TASK2

logger = logging.getLogger(__name__)

SECTIONS = ('reading', 'writing')
MINUTES = {'reading': 60, 'writing': 60}
GRACE = timedelta(minutes=2)
LIFETIME = timedelta(hours=24)
MODULES = ('academic', 'general')
SETS = 3
MAX_ANSWER = 200
# The tasks of a module's Writing paper, in the order the paper sets them.
WRITING_TASKS = {'academic': (('task1', 'task1_academic'), ('task2', 'task2')),
                 'general': (('task1', 'task1_general'), ('task2', 'task2'))}
TASK1_KIND = {'academic': CHART, 'general': LETTER}


def require(account):
    from .writing import require as require_ielts
    require_ielts(account)


def _module(account, chosen):
    if chosen in MODULES:
        return chosen
    from .student import profile_of
    row = profile_of(account)
    if row and row.module in MODULES:
        return row.module
    raise DomainError('ielts_module_required')


def _published(kind, module=None):
    from .models import IeltsItem
    rows = IeltsItem.objects.filter(status='published', kind=kind)
    return rows.filter(module__in=(module, 'both')) if module else rows


def _met(account):
    """The bank items the student has had in a mock or an essay check."""
    from .models import IeltsAttempt, IeltsMock
    met = set()
    for items in IeltsMock.objects.filter(account=account).values_list('items', flat=True):
        met |= {str(value) for value in (items or {}).get('reading', [])}
        met |= {str(items.get(key)) for key in ('task1', 'task2') if (items or {}).get(key)}
    met |= {str(value) for value in IeltsAttempt.objects.filter(account=account, item__isnull=False)
            .values_list('item_id', flat=True)}
    return met


def _one(rows, met, taken=()):
    rows = [row for row in rows if str(row.pk) not in taken]
    fresh = [row for row in rows if str(row.pk) not in met]
    return random.choice(fresh or rows) if rows else None


def ready(module):
    """Whether the bank has a whole mock for this module."""
    return (_published(READING, module).count() >= SETS and _published(TASK1_KIND[module], module).exists()
            and _published(TASK2).exists())


def _level(row):
    return (row.band_low, row.band_high)


def pick(account, module):
    """{'reading': [three set ids, easiest first], 'task1': id, 'task2': id}, or ielts_mock_unavailable (409).

    One set from each band level (with more than three levels: the easiest, a
    middle one and the hardest), each the student has not met if there is one.
    """
    met = _met(account)
    sets = list(_published(READING, module))
    levels = sorted({_level(row) for row in sets})
    if len(levels) > SETS:
        levels = [levels[0], levels[len(levels) // 2], levels[-1]]
    chosen = []

    def taken():
        return {str(row.pk) for row in chosen}
    for level in levels:
        found = _one([row for row in sets if _level(row) == level], met, taken())
        if found:
            chosen.append(found)
    while len(chosen) < SETS:
        found = _one(sets, met, taken())
        if found is None:
            break
        chosen.append(found)
    task1 = _one(list(_published(TASK1_KIND[module], module)), met)
    task2 = _one(list(_published(TASK2)), met)
    if len(chosen) < SETS or task1 is None or task2 is None:
        raise DomainError('ielts_mock_unavailable', 409)
    return {'reading': [str(row.pk) for row in sorted(chosen, key=_level)], 'task1': str(task1.pk), 'task2': str(task2.pk)}


def open_mock(account):
    """The mock the student is taking, or None."""
    from .models import IeltsMock
    return IeltsMock.objects.filter(account=account, status__in=IeltsMock.HOLDING).order_by('-created_at').first()


def start(account, module='', channel='web'):
    """(mock, made): the mock being taken if there is one, else a new one, which takes a weekly AI document now."""
    from apps.core.allowance import require_ai_document
    from apps.core.channel_gate import require as require_channels
    from apps.core.models import Account
    from apps.core.services import record_event
    from apps.studio.domain import pack
    from .models import IeltsMock
    require(account)
    module = _module(account, module)
    if channel not in ('web', 'mini_app', 'bot') or (channel != 'web' and account.telegram_user_id is None):
        channel = 'web'
    current = open_mock(account)
    if current is not None:
        current = refresh(current)
        if current is not None and current.status in IeltsMock.HOLDING:
            return current, False
    # Asked of Telegram before the lock, as a job's submission does.
    require_channels(account)
    with transaction.atomic():
        account = Account.objects.select_for_update().get(pk=account.pk)
        current = open_mock(account)
        if current is not None:
            return current, False
        require_ai_document(account)
        items = pick(account, module)
        now = timezone.now()
        mock = IeltsMock.objects.create(account=account, module=module, channel=channel, items=items,
                                        encrypted_answers=pack({'reading': {}, 'writing': {}}), created_at=now,
                                        expires_at=now + LIFETIME)
    record_event(account, 'ielts.mock.started', properties={'module': module}, feature_id=MOCK, channel=channel)
    return mock, True


# ------------------------------------------------------------------ the paper


def _items(mock):
    from .models import IeltsItem
    ids = [*mock.items.get('reading', []), mock.items.get('task1'), mock.items.get('task2')]
    return {str(item.pk): item for item in IeltsItem.objects.filter(pk__in=[value for value in ids if value])}


def sets_of(mock, items=None):
    """The reading paper's parts: [{'item', 'content', 'offset'}], numbered on from one part to the next."""
    items = items or _items(mock)
    found, offset = [], 0
    for value in mock.items.get('reading', []):
        item = items.get(str(value))
        if item is None:
            continue
        found.append({'item': item, 'content': item.content, 'offset': offset})
        offset += sum(len(group['questions']) for group in item.content['groups'])
    return found


def total_questions(mock, items=None):
    return sum(sum(len(group['questions']) for group in entry['content']['groups']) for entry in sets_of(mock, items))


def _numbered(text, first, last, offset):
    """Instructions that name the group's numbers ("Questions 1–5", "boxes 1-5") with the paper's numbers."""
    if not offset:
        return text
    pattern = re.compile(rf'\b{first}(\s*(?:–|-|—|to|and)\s*){last}\b')
    return pattern.sub(lambda found: f'{first + offset}{found.group(1)}{last + offset}', text)


def paper(mock, items=None):
    """The reading passages and their questions as the student sees them: no answers, explanations or evidence."""
    shown = []
    for index, entry in enumerate(sets_of(mock, items)):
        content, offset = entry['content'], entry['offset']
        groups = []
        for group in content['groups']:
            numbers = [question['number'] for question in group['questions']]
            first, last = (numbers[0], numbers[-1]) if numbers else (0, 0)
            groups.append({'type': group['type'], 'instructions': _numbered(group['instructions'], first, last, offset),
                           'word_limit': group.get('word_limit') or 0, 'options': group.get('options') or [],
                           'first': first + offset, 'last': last + offset,
                           'questions': [{'number': question['number'] + offset, 'text': question['text'],
                                          'options': question.get('options') or []} for question in group['questions']]})
        shown.append({'part': index + 1, 'title': content['passage']['title'],
                      'paragraphs': content['passage']['paragraphs'], 'groups': groups})
    return shown


def tasks_of(mock, items=None):
    """The writing paper: [{'key', 'task', 'label', 'question', 'min_words', 'minutes', 'item_slug', 'has_picture'}]."""
    from .writing import item_question
    items = items or _items(mock)
    found = []
    for key, task in WRITING_TASKS[mock.module]:
        item = items.get(str(mock.items.get(key)))
        if item is None:
            continue
        spec = TASKS[task]
        found.append({'key': key, 'task': task, 'label': spec['label'], 'question': item_question(item),
                      'min_words': spec['min_words'], 'minutes': spec['minutes'], 'item_slug': item.slug,
                      'has_picture': bool(item.image_key)})
    return found


# ------------------------------------------------------------------ time


def _running(mock, section, now):
    started = getattr(mock, f'{section}_started_at')
    done = getattr(mock, f'{section}_done_at')
    deadline = getattr(mock, f'{section}_deadline')
    return started is not None and done is None and now <= deadline + GRACE


def _close(mock, section, now):
    """A section's end: when it was handed in, or its deadline once that has passed."""
    if getattr(mock, f'{section}_started_at') is not None and getattr(mock, f'{section}_done_at') is None:
        setattr(mock, f'{section}_done_at', min(now, getattr(mock, f'{section}_deadline')))


def _tidy(mock, now):
    """Close what time has closed. Whether the mock is now due to be marked."""
    if mock.status == 'reading' and mock.reading_started_at and now > mock.reading_deadline + GRACE:
        _close(mock, 'reading', now)
        mock.status = 'writing'
    if mock.status == 'writing' and mock.writing_started_at and now > mock.writing_deadline + GRACE:
        _close(mock, 'writing', now)
        return True
    if mock.status == 'writing' and mock.writing_done_at:
        return True
    return mock.status in ('reading', 'writing') and now >= mock.expires_at and not any(
        _running(mock, section, now) for section in SECTIONS)


def _locked(mock):
    from .models import IeltsMock
    found = IeltsMock.objects.select_for_update().filter(pk=mock.pk).first()
    if found is None:
        raise DomainError('not_found', 404)
    return found


def _unopened(mock, now):
    """Whether the mock's day ended before its Reading was opened: there is nothing to mark, and no document to take."""
    return mock.status == 'reading' and mock.reading_started_at is None and now >= mock.expires_at


def stopped(mocks=None):
    """Fail the mocks whose marking job ended without marking them (cancelled, or its worker stopped). How many."""
    from .models import IeltsMock
    rows = IeltsMock.objects.filter(status='scoring', job__status__in=('failed', 'canceled', 'expired'))
    if mocks is not None:
        rows = rows.filter(pk__in=[mock.pk for mock in mocks])
    return rows.update(status='failed', error='marking_stopped', finished_at=timezone.now())


def refresh(mock, now=None):
    """The mock as time has left it: sections closed, and marked when it is due. The row, read again; None for one
    let go because its day ended before it was opened."""
    now = now or timezone.now()
    from .models import IeltsMock
    if mock.status not in IeltsMock.HOLDING:
        if mock.status == 'scoring' and stopped([mock]):
            mock.refresh_from_db()
        return mock
    job = None
    with transaction.atomic():
        mock = _locked(mock)
        if _unopened(mock, now):
            mock.delete()
            return None
        if mock.status in IeltsMock.HOLDING:
            due = _tidy(mock, now)
            mock.save()
            if due:
                job = _finish(mock, now)
    _run_now(job)
    return IeltsMock.objects.get(pk=mock.pk)


def open_section(mock, section):
    """Start a section's clock (opening it again changes nothing). Reading before writing."""
    from .models import IeltsMock
    if section not in SECTIONS:
        raise DomainError('invalid_parameters')
    mock = refresh(mock)
    if mock is None:
        raise DomainError('not_found', 404)
    with transaction.atomic():
        mock = _locked(mock)
        if mock.status != section:
            raise DomainError('ielts_mock_closed', 409)
        if getattr(mock, f'{section}_started_at') is None:
            now = timezone.now()
            setattr(mock, f'{section}_started_at', now)
            setattr(mock, f'{section}_deadline', now + timedelta(minutes=MINUTES[section]))
            mock.save()
    return IeltsMock.objects.get(pk=mock.pk)


# ------------------------------------------------------------------ answers


def _clean_answers(mock, section, given):
    if not isinstance(given, dict):
        raise DomainError('invalid_parameters')
    if section == 'reading':
        total = total_questions(mock)
        found = {}
        for number, value in given.items():
            if not str(number).isdigit() or not 1 <= int(number) <= total or not isinstance(value, (str, type(None))):
                raise DomainError('invalid_parameters')
            found[str(int(number))] = ' '.join((value or '').split())[:MAX_ANSWER]
        return found
    found = {}
    for key, value in given.items():
        if key not in ('task1', 'task2') or not isinstance(value, (str, type(None))):
            raise DomainError('invalid_parameters')
        # Past the limit it is cut, never refused: a refusal would leave the other task unsaved too.
        found[key] = (value or '').replace('\r', '')[:MAX_ESSAY_CHARS]
    return found


def save(mock, section, given, *, hand_in=False):
    """Keep the answers given (merged over those kept); `hand_in` ends the section. The row, read again.

    Handing in never blanks an answer already kept: a second open page, where
    nothing was typed, hands in too when the time runs out.

    Answers come while the section is open, and until GRACE after its
    deadline; later ones are refused (`ielts_mock_closed`) and the section is
    closed with what was saved. Handing in the writing marks the mock.
    """
    from apps.studio.domain import pack, unpack
    from .models import IeltsMock
    if section not in SECTIONS:
        raise DomainError('invalid_parameters')
    now = timezone.now()
    job = None
    with transaction.atomic():
        mock = _locked(mock)
        if _unopened(mock, now):
            mock.delete()
            closed = True
        elif mock.status != section or not _running(mock, section, now):
            due = mock.status in IeltsMock.HOLDING and _tidy(mock, now)
            mock.save()
            if due:
                job = _finish(mock, now)
            closed = True
        else:
            closed = False
            if given:
                answers = unpack(mock.encrypted_answers)
                kept, given = answers.get(section, {}), _clean_answers(mock, section, given)
                if hand_in:
                    given = {key: value for key, value in given.items() if value.strip() or not kept.get(key)}
                answers[section] = {**kept, **given}
                mock.encrypted_answers = pack(answers)
            if hand_in:
                _close(mock, section, now)
                if section == 'reading':
                    mock.status = 'writing'
                else:
                    job = _finish(mock, now)
            mock.save()
    _run_now(job)
    if closed:
        raise DomainError('ielts_mock_closed', 409)
    return IeltsMock.objects.get(pk=mock.pk)


# ------------------------------------------------------------------ marking


def _finish(mock, now, taken_at=None):
    """Hand the mock to its marking job, under the lock the caller holds. The job.

    `taken_at` is when its weekly place was taken: at the start, or now when it is marked again.

    The job is made here, not through POST /jobs: the place was taken (and the
    channel asked) when the mock started, and a mock whose time ran out must be
    marked whatever the account's week looks like now.
    """
    from apps.core.models import Job, OutboxEvent, Quote
    from apps.core.policy import POLICY_VERSION, plan_limits
    from apps.core.services import TELEGRAM_ORIGINS
    from apps.core import wakeups
    from .writing import LEASE_SECONDS
    for section in SECTIONS:
        _close(mock, section, now)
    origin = mock.channel if mock.channel in TELEGRAM_ORIGINS and mock.account.telegram_user_id else 'web'
    parameters = {'ielts_mock_id': str(mock.pk), 'module': mock.module,
                  'taken_at': (taken_at or mock.created_at).isoformat(),
                  'snapshot': hashlib.sha256(bytes(mock.encrypted_answers or b'')).hexdigest()}
    policy = {'plan': mock.account.plan, 'version': POLICY_VERSION, 'tariff_version': 'ielts-mock-v1',
              # Two essays, each as long as an essay check may take.
              'limits': plan_limits(mock.account), 'lease_seconds': 2 * LEASE_SECONDS}
    quote = Quote.objects.create(account=mock.account, feature_id=MOCK, input_ids=[], input_fingerprints=[],
                                 parameters=parameters, policy=policy, expires_at=now + timedelta(minutes=10))
    key = f'ielts-mock:{mock.pk}:{mock.marking_tries}'
    job = Job.objects.create(account=mock.account, quote=quote, feature_id=MOCK, parameters=parameters, input_ids=[],
                             policy=policy, idempotency_key=key, origin_channel=origin,
                             request_hash=hashlib.sha256(json.dumps({'quote_id': str(quote.pk)}).encode()).hexdigest())
    OutboxEvent.objects.create(job=job)
    wakeups.notify_on_commit(wakeups.JOBS, wakeups.AI_JOBS)
    mock.status, mock.job, mock.error = 'scoring', job, ''
    mock.save()
    return job


def _run_now(job):
    """In development and the tests (LOCAL_SYNC_JOBS) a job runs where it is made, as POST /jobs runs it."""
    if job is not None and settings.LOCAL_SYNC_JOBS:
        from apps.core.services import execute_job
        execute_job(job.id)


def again(mock):
    """Mark a mock whose marking failed once more: it takes a weekly AI document again (the failed job gave it back)."""
    from apps.core.allowance import require_ai_document
    from apps.core.models import Account
    from .models import IeltsMock
    job = None
    stopped([mock])
    with transaction.atomic():
        Account.objects.select_for_update().get(pk=mock.account_id)
        mock = _locked(mock)
        if mock.status != 'failed':
            raise DomainError('ielts_mock_closed', 409)
        require_ai_document(mock.account)
        mock.marking_tries += 1
        now = timezone.now()
        job = _finish(mock, now, taken_at=now)
    _run_now(job)
    return IeltsMock.objects.get(pk=mock.pk)


def finish_due(now=None):
    """Mark every mock whose time is up, and fail those whose marking job ended without marking it. How many."""
    from django.db.models import Q
    from .models import IeltsMock
    now = now or timezone.now()
    count = 0
    due = (IeltsMock.objects.filter(status__in=IeltsMock.HOLDING)
           # Only the open section's own deadline: a passed Reading deadline stays on a mock whose Writing is still to come.
           .filter(Q(expires_at__lte=now) | Q(status='writing', writing_deadline__lt=now - GRACE)
                   | Q(status='reading', reading_deadline__lt=now - GRACE)).order_by('expires_at'))
    for mock in due.select_related('account')[:200]:
        try:
            left = refresh(mock, now)
            if left is None or left.status not in IeltsMock.HOLDING:
                count += 1
        except Exception:
            logger.exception('ielts mock %s could not be finished', mock.pk)
    return count + stopped()


def summary(mock):
    """A mock as a list shows it: its state and bands, nothing the student wrote."""
    result = mock.result or {}
    return {'id': str(mock.pk), 'module': mock.module, 'status': mock.status, 'created_at': mock.created_at.isoformat(),
            'finished_at': mock.finished_at.isoformat() if mock.finished_at else None,
            'reading_band': (result.get('reading') or {}).get('band'),
            'writing_band': (result.get('writing') or {}).get('band'),
            'job_id': str(mock.job_id) if mock.job_id else None}


def history(account, size=20):
    """The student's mocks as time has left them, newest first."""
    from .models import IeltsMock
    rows = [refresh(row) for row in IeltsMock.objects.filter(account=account).order_by('-created_at')[:size]]
    return [row for row in rows if row is not None]


def finished(account):
    """The student's finished mocks: what "Delete my history" deletes (not one being taken or marked)."""
    from .models import IeltsMock
    return IeltsMock.objects.filter(account=account, status__in=('done', 'failed'))


def forget(account):
    """The student's finished mocks and their result files deleted: how many mocks went."""
    from .models import IeltsMock
    from .student import drop_files
    stopped(IeltsMock.objects.filter(account=account, status='scoring'))
    rows = list(finished(account))
    drop_files(account, [row.job_id for row in rows])
    deleted, _ = finished(account).filter(pk__in=[row.pk for row in rows]).delete()
    return deleted
