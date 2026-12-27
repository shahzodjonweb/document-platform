"""What the bot and the API both ask of the IELTS section for one student.

The profile, a question to practise on, a page of the library, the progress
made, and deleting it all. The API's views (views.py) and the bot's screens
(telegram/ielts.py) read the same rows the same way through these.
"""
import random
from decimal import Decimal

from apps.core.errors import DomainError

from . import bands
from .features import CRITERIA, TASKS
from .kinds import SKILLS

# How many checks the progress screen looks back over.
RECENT = 10
PROFILE_FIELDS = ('module', 'target_band', 'exam_window', 'feedback_language')


def profile_of(account):
    """The student's profile row, or None before they answered anything."""
    from .models import IeltsProfile
    return IeltsProfile.objects.filter(account=account).first()


def save_profile(account, **values):
    """Set the given profile fields ('' clears one); `onboarded=True` marks the questions answered. The row."""
    from django.utils import timezone
    from .models import IeltsProfile
    from .writing import LANGUAGES
    row, _ = IeltsProfile.objects.get_or_create(account=account)
    choices = {'module': ('academic', 'general'), 'exam_window': tuple(value for value, _ in IeltsProfile.WINDOWS),
               'feedback_language': LANGUAGES}
    for field, allowed in choices.items():
        if field in values:
            value = values[field] or ''
            if value and value not in allowed:
                raise DomainError('invalid_parameters')
            setattr(row, field, value)
    if 'target_band' in values:
        value = values['target_band']
        if value in (None, ''):
            row.target_band = None
        else:
            try:
                band = Decimal(str(value))
            except Exception:
                raise DomainError('invalid_parameters') from None
            if not band.is_finite() or band * 2 != int(band * 2) or not Decimal('4') <= band <= Decimal('9'):
                raise DomainError('invalid_parameters')
            row.target_band = band
    if values.get('onboarded') and row.onboarded_at is None:
        row.onboarded_at = timezone.now()
    row.save()
    return row


def tasks_for(module):
    """The writing tasks of this module, Task 2 first; every task when no module is chosen."""
    return [task for task, spec in TASKS.items() if not module or module in spec['modules']]


def published():
    from .models import IeltsItem
    return IeltsItem.objects.filter(status='published').exclude(pdf_key='')


def random_item(account, task, exclude=()):
    """A published question for this task the student has not checked an essay on, else any; None when there is none.

    `exclude` are slugs just shown, so "Another question" gives another.
    """
    from .models import IeltsAttempt
    if task not in TASKS:
        raise DomainError('invalid_parameters')
    rows = published().filter(kind=TASKS[task]['kind'])
    used = IeltsAttempt.objects.filter(account=account, item__isnull=False).values_list('item_id', flat=True)
    shown = rows.exclude(slug__in=list(exclude))
    for pool in (shown.exclude(pk__in=used), shown, rows):
        ids = list(pool.values_list('pk', flat=True)[:200])
        if ids:
            return rows.get(pk=random.choice(ids))
    return None


def library_page(skill, module='', page=1, size=20):
    """(published items of this skill for this module, newest first, whether more follow)."""
    if skill not in SKILLS:
        raise DomainError('invalid_parameters')
    rows = published().filter(kind__in=SKILLS[skill])
    if module:
        rows = rows.filter(module__in=(module, 'both'))
    page = max(1, min(500, int(page)))
    found = list(rows.order_by('-published_at', 'slug')[(page - 1) * size:page * size + 1])
    return found[:size], len(found) > size


def progress(account):
    """The last checks and what they add up to.

    {'recent': [attempt, …] newest first, 'best': {criterion: band}, 'latest':
    {criterion: band}, 'best_overall', 'latest_overall', 'target', 'gap'}:
    `gap` is how far the latest overall band is below the target (0 at or above
    it), None without a target or a check.
    """
    from .models import IeltsAttempt
    rows = list(IeltsAttempt.objects.filter(account=account, status='done').order_by('-created_at')[:RECENT])
    best = {criterion: max((row.scores or {}).get(criterion, 0) for row in rows) for criterion in CRITERIA} if rows else {}
    latest = {criterion: (rows[0].scores or {}).get(criterion) for criterion in CRITERIA} if rows else {}
    row = profile_of(account)
    target = row.target_band if row else None
    latest_overall = rows[0].overall if rows else None
    gap = None
    if target is not None and latest_overall is not None:
        gap = max(Decimal('0'), Decimal(target) - Decimal(latest_overall))
    return {'recent': rows, 'best': best, 'latest': latest,
            'best_overall': max((row.overall for row in rows), default=None), 'latest_overall': latest_overall,
            'target': target, 'gap': gap}


def has_history(account):
    """Whether there is anything "Delete my IELTS history" would delete: a check, or a finished mock."""
    from . import mocks
    from .models import IeltsAttempt
    return (IeltsAttempt.objects.filter(account=account).exclude(status='quoted', job__isnull=True).exists()
            or mocks.finished(account).exists())


def forget_history(account):
    """Delete every checked essay, finished mock and read of the student's, with the files made of them (not one being
    worked on now). How many checks and mocks went.

    A finished read keeps its row, emptied, until its day is over: the day's
    reads are counted from the rows, so deleting the history buys no more.
    """
    from . import mocks, writing
    from .models import IeltsAttempt, IeltsEssayRead
    writing.stopped(account)
    idle = [row for row in IeltsAttempt.objects.filter(account=account) if not writing.busy(row)]
    drop_files(account, [row.job_id for row in idle])
    deleted, _ = IeltsAttempt.objects.filter(account=account, pk__in=[row.pk for row in idle]).delete()
    IeltsEssayRead.objects.filter(account=account, status='queued').delete()
    IeltsEssayRead.objects.filter(account=account, status__in=('done', 'failed')).update(
        status='failed', error='deleted', encrypted_result=None, input_ids=[], words=0, unreadable=0)
    return deleted + mocks.forget(account)


def drop_files(account, job_ids):
    """The reports of these jobs, which hold the essays, are no longer served; the cleanup deletes their bytes."""
    from django.utils import timezone
    from apps.core.models import FileAsset
    ids = [value for value in job_ids if value]
    if ids:
        FileAsset.objects.filter(account=account, artifact__job_id__in=ids, state='ready').update(expires_at=timezone.now())


def take_file(account, item, part, channel='web'):
    """Count a library PDF the student takes: one of the week's file tasks, once a week for each file.

    `weekly_file_limit` (429) when the week has none left. Taking the same
    file again that week counts nothing (a retried or repeated download); a
    chart picture shown on a screen is not a download. Whether it was counted now.
    """
    from django.db import transaction
    from apps.core.allowance import require_file_jobs, week_bounds
    from apps.core.models import Account
    from .features import DOWNLOAD_PARTS
    from .models import IeltsDownload
    if part not in DOWNLOAD_PARTS:
        return False
    start, end = week_bounds()
    with transaction.atomic():
        # Under the account's lock, as a job's submission is counted, so two quick taps cannot both see room.
        Account.objects.select_for_update().get(pk=account.pk)
        if IeltsDownload.objects.filter(account=account, item=item, part=part, created_at__gte=start,
                                        created_at__lt=end).exists():
            return False
        require_file_jobs(account)
        IeltsDownload.objects.create(account=account, item=item, part=part, channel=channel)
    return True


def band_text(value):
    return bands.text(value) if value is not None else ''
