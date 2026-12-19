"""Making bank items in the background, from what staff queue in Admin → IELTS.

There is no shell on the production server, so `manage.py ielts_generate` is
for a developer's machine. Admin queues `IeltsRequest` rows instead: a few
from its form (`queue`), or the whole launch bank (`queue_launch`). MAKERS
threads of the cleanup container (scripts/cleanup_loop.py, `keep_making`)
make them, oldest first, each taking its own request (rows locked with
SKIP LOCKED), so the bank never waits on a customer's work and never holds
one up; every call is in Admin → AI usage under `ielts.bank`.

A request is leased while it is made: one left by a container that stopped
(a deploy) is taken again once LEASE has passed. A failed call is tried again
until MAX_ATTEMPTS, then the request is `failed` with the error's name. With
no OpenAI key set the queue simply waits. The item and its request are saved
together, so an item is never made twice for one request.
"""
import logging
import time
from datetime import timedelta

from django.db import close_old_connections, transaction
from django.db.models import Count, Q
from django.utils import timezone

from . import generate, launch, model_call
from .models import IeltsItem, IeltsRequest

log = logging.getLogger('ielts.making')

LEASE = timedelta(minutes=20)
# Requests made at once. A reading set takes about two minutes and most drafts
# fail their checks or review, so one maker alone took a working day to grow the bank.
MAKERS = 3
MAX_ATTEMPTS = 3
IDLE_SECONDS = 15
# With no key set nothing can be made: look again now and then, not every few seconds.
UNSET_SECONDS = 300
WAITING = ('queued', 'making')
RECENT_FAILURES = 5


class MakingError(ValueError):
    """A request Admin must refuse; `code` names it for the page."""

    def __init__(self, code, detail=''):
        super().__init__(detail or code)
        self.code = code


def queue(kind, module, band, topic, count, brief, user):
    """Queue `count` requests for one kind and topic; the requests. MakingError('invalid') says what is wrong."""
    from operations.auth import audit
    try:
        kind, module, low, high, topic, brief = generate.request(kind, module, band, topic, count, brief)
    except generate.GenerateError as error:
        raise MakingError('invalid', str(error)) from None
    with transaction.atomic():
        rows = IeltsRequest.objects.bulk_create([
            IeltsRequest(kind=kind, module=module, band_low=low, band_high=high, topic=topic, brief=brief,
                         requested_by=user) for _ in range(count)])
        audit(user, 'ielts.make', kind, reason=f'Asked for {count} IELTS items: {kind}, {topic}'[:1000],
              after={'kind': kind, 'module': module, 'topic': topic, 'count': count})
    return rows


def _settled(row):
    """Whether a launch entry needs nothing more: waiting, or made into an item that was not rejected."""
    if row.status in WAITING:
        return True
    return row.status == 'made' and row.item_id is not None and row.item.status != 'rejected'


def launch_missing():
    """The launch bank's entries not waiting and not made into a usable item."""
    rows = {row.plan_key: row for row in IeltsRequest.objects.filter(plan_key__isnull=False).select_related('item')}
    return [entry for entry in launch.entries() if entry.key not in rows or not _settled(rows[entry.key])]


def queue_launch(user):
    """Queue every launch entry still missing (an item rejected is made again); how many were queued."""
    from operations.auth import audit
    with transaction.atomic():
        missing = launch_missing()
        known = {row.plan_key: row for row in IeltsRequest.objects.select_for_update()
                 .filter(plan_key__in=[entry.key for entry in missing])}
        now = timezone.now()
        for position, entry in enumerate(missing):
            low, high = generate.bands(entry.band)
            row = known.get(entry.key) or IeltsRequest(plan_key=entry.key)
            row.kind, row.module, row.band_low, row.band_high = entry.kind, entry.module, low, high
            row.topic, row.brief, row.status, row.attempts, row.error = entry.topic, entry.brief, 'queued', 0, ''
            # Made in the plan's order: the queue is taken oldest first.
            row.item, row.started_at, row.finished_at, row.requested_by = None, None, None, user
            row.created_at = now + timedelta(microseconds=position)
            row.save()
        if missing:
            audit(user, 'ielts.launch', 'launch', reason=f'Queued the IELTS launch bank: {len(missing)} items',
                  after={'queued': len(missing)})
    return len(missing)


def stop(user):
    """Take back every request not started yet; how many."""
    from operations.auth import audit
    with transaction.atomic():
        stopped = IeltsRequest.objects.filter(status='queued').update(status='stopped', finished_at=timezone.now())
        if stopped:
            audit(user, 'ielts.stop', 'queue', reason=f'Stopped {stopped} IELTS items being made',
                  after={'stopped': stopped})
    return stopped


def take(now=None):
    """The oldest request to make, leased to this caller; None when there is none."""
    now = now or timezone.now()
    with transaction.atomic():
        while True:
            row = (IeltsRequest.objects.select_for_update(skip_locked=True)
                   .filter(Q(status='queued') | Q(status='making', started_at__lt=now - LEASE))
                   .order_by('created_at', 'id').first())
            if row is None:
                return None
            if row.status == 'making' and row.attempts >= MAX_ATTEMPTS:
                row.status, row.error, row.finished_at = 'failed', 'Stopped while being made, too often.', now
                row.save(update_fields=['status', 'error', 'finished_at'])
                continue
            row.status, row.started_at, row.attempts = 'making', now, row.attempts + 1
            row.save(update_fields=['status', 'started_at', 'attempts'])
            return row


def _describe(failure):
    """An exception as staff read it: its name and short reason. The bank's own content, never a customer's."""
    reason = getattr(failure, 'reason', None) or getattr(failure, 'code', None) or str(failure)
    return f'{type(failure).__name__}: {" ".join(str(reason).split())}'.strip(': ')[:200]


def run_one(settings=None):
    """Make the oldest request; it, 'unset' when no key is set (it waits, untouched), or None when none waits."""
    try:
        settings = settings or model_call.config()
    except model_call.NotConfigured:
        return 'unset' if IeltsRequest.objects.filter(status='queued').exists() else None
    row = take()
    if row is None:
        return None
    try:
        item = generate.build(settings, row.kind, row.module, row.band_low, row.band_high, row.topic, row.brief)
    except Exception as failure:  # one failed request never stops the queue
        row.error = _describe(failure)
        if row.attempts >= MAX_ATTEMPTS:
            row.status, row.finished_at = 'failed', timezone.now()
        else:
            row.status = 'queued'
        row.save(update_fields=['status', 'error', 'finished_at'])
        log.warning('IELTS item %s not made (attempt %s): %s', row.id, row.attempts, row.error)
        return row
    with transaction.atomic():
        current = IeltsRequest.objects.select_for_update().get(pk=row.pk)
        item.save()
        current.item, current.status, current.error, current.finished_at = item, 'made', '', timezone.now()
        current.save(update_fields=['item', 'status', 'error', 'finished_at'])
    return current


def keep_making(stopping=None):
    """Make what is queued, for as long as the process runs: the cleanup container's thread."""
    while not (stopping and stopping.is_set()):
        close_old_connections()
        try:
            result = run_one()
        except Exception:  # the thread must outlive a database hiccup
            log.exception('IELTS making failed; trying again shortly')
            result = None
        if result is None:
            time.sleep(IDLE_SECONDS)
        elif result == 'unset':
            time.sleep(UNSET_SECONDS)


def progress():
    """What Admin shows: requests by status, the one being made, recent failures and the launch plan's state."""
    counts = dict(IeltsRequest.objects.values_list('status').annotate(n=Count('id')))
    making = IeltsRequest.objects.filter(status='making').order_by('started_at').first()
    failures = list(IeltsRequest.objects.filter(status='failed').order_by('-finished_at')[:RECENT_FAILURES])
    plan = launch.entries()
    missing = launch_missing()
    made = IeltsItem.objects.filter(pk__in=IeltsRequest.objects.filter(plan_key__isnull=False, status='made')
                                    .values('item_id'))
    return {'counts': {status: counts.get(status, 0) for status, _ in IeltsRequest.STATUSES},
            'making': making, 'failures': failures,
            'launch': {'total': len(plan), 'missing': len(missing), 'made': made.count(),
                       'waiting': made.filter(status='review').count(),
                       'rejected': made.filter(status='rejected').count(),
                       'published': made.filter(status='published').count()}}
