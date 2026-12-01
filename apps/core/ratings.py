"""Customers rate the service that made their file, from 1 to 5 stars.

The question comes once the file is theirs: in the bot, as a message after the
task's files reached the chat (telegram/ratings.py); on the web, on the
finished task's page, the first time it is opened (`for_view`). Below five
stars it asks what to improve, in the customer's own words.

Asking too often would make the question noise, so a person is asked:
  - only about a task that succeeded with a file to keep (no outline, no deck
    sent again after the customer's own edits);
  - about one service at most once every SERVICE_GAP;
  - at most once every ACCOUNT_GAP, whatever the service.
A rating given unasked (the web's rating of any finished task) counts as an
ask for these gaps too.

Nothing here may cost a customer their file: the settlement's question is made
in a savepoint and any failure is logged and forgotten (`offer_after_settle`).
"""
import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .errors import DomainError
from .models import ServiceRating

logger = logging.getLogger(__name__)

SERVICE_GAP = timedelta(days=14)
# One question a day: 20 hours, so a person who comes back at the same time
# the next day may be asked about what they do then.
ACCOUNT_GAP = timedelta(hours=20)
# The web asks about a task opened this soon after it finished: its files are
# kept for a day, and a task opened later from the history is not news.
WEB_WINDOW = timedelta(hours=24)
COMMENT_CHARS = 1000
STARS = range(1, 6)
# Where a task is started → where its question is asked. A task sent from the
# Mini App is watched there, and the web page asks; the bot asks only about
# its own tasks, after their files.
BOT_ORIGINS = ('bot',)
WEB_ORIGINS = ('web', 'mini_app')


def service_of(job):
    """(service, category) a finished task is rated as, or None when it is not asked about.

    A file it made is what is rated: a task with none, an outline (a plan
    shown in the review) and a deck sent again after the customer's own edits
    (export.generated_pptx: that deck was asked about when it was made) are
    not.
    """
    from apps.studio.domain import RENDER_IDS
    if job.status != 'succeeded' or job.feature_id in RENDER_IDS:
        return None
    parameters = job.parameters or {}
    if parameters.get('stage') == 'outline':
        return None
    if not job.artifacts.exists():
        return None
    category = parameters.get('category')
    return job.feature_id, category if isinstance(category, str) else ''


def due(account, service, now=None):
    """Whether this person may be asked about this service now (the gaps above)."""
    now = now or timezone.now()
    rows = ServiceRating.objects.filter(account=account)
    recent = lambda since: Q(asked_at__gte=since) | Q(rated_at__gte=since)
    if rows.filter(recent(now - ACCOUNT_GAP)).exists():
        return False
    return not rows.filter(service=service).filter(recent(now - SERVICE_GAP)).exists()


def _ask(job, channel, prompt_status=''):
    """The question for this task, made now if it may be asked; None if not."""
    rated = service_of(job)
    if rated is None or not due(job.account, rated[0]):
        return None
    now = timezone.now()
    try:
        with transaction.atomic():
            return ServiceRating.objects.create(account=job.account, job=job, service=rated[0], category=rated[1],
                                                channel=channel, asked_at=now, prompt_status=prompt_status)
    except IntegrityError:
        # Asked already: the one row per task stands.
        return None


def offer_after_settle(job):
    """At a bot task's settlement: the question its files are followed by, if it is due.

    Called inside settle_job's transaction, in a savepoint of its own: a
    failure here is logged and the settlement goes on as if nothing was asked.
    """
    if job.origin_channel not in BOT_ORIGINS or job.account.telegram_user_id is None:
        return None
    try:
        with transaction.atomic():
            return _ask(job, 'bot', prompt_status='pending')
    except Exception:
        logger.exception('The rating question of job %s could not be made', job.id)
        return None


def for_view(job, now=None):
    """The rating a finished task's page shows (`data`), asking now if this is the moment.

    A web task is asked about the first time its page is opened within
    WEB_WINDOW of finishing; one from the bot shows the bot's question until
    it is answered. Never raises for the question: the page matters more.
    """
    rated = service_of(job)
    if rated is None:
        return None
    rating = ServiceRating.objects.filter(job=job).first()
    now = now or timezone.now()
    if (rating is None and job.origin_channel in WEB_ORIGINS and job.completed_at
            and job.completed_at > now - WEB_WINDOW):
        try:
            rating = _ask(job, 'web')
        except Exception:
            logger.exception('The rating question of job %s could not be made', job.id)
            rating = None
    return data(rating, rated)


def data(rating, rated=None):
    """What a task's page is told: its service, its stars, and whether to ask now."""
    service, category = (rating.service, rating.category) if rating else rated
    answered = rating is not None and rating.stars is not None
    return {
        'service': service,
        'category': category,
        'stars': rating.stars if answered else None,
        'comment': rating.comment if rating else '',
        'rated_at': rating.rated_at if rating else None,
        'ask': rating is not None and rating.asked_at is not None and not answered and rating.dismissed_at is None,
        'asks_comment': answered and rating.stars < 5,
    }


def _owned_job(account, job_id):
    from .models import Job
    job = Job.objects.select_for_update().filter(pk=job_id, account=account).first()
    if job is None:
        raise DomainError('not_found', 404)
    rated = service_of(job)
    if rated is None:
        raise DomainError('job_not_rateable', 409)
    return job, rated


def _clean_comment(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise DomainError('invalid_request')
    return value.strip()[:COMMENT_CHARS]


@transaction.atomic
def rate(account, job_id, stars=None, comment=None, via='web', dismiss=False):
    """Answer a task's question: stars (1–5), a comment, both, or "not now" (`dismiss`).

    Stars may be changed; a comment replaces the last one. A task never asked
    about can be rated all the same: its row then has no `asked_at`. Returns
    the row.
    """
    if stars is not None and (type(stars) is not int or stars not in STARS):
        raise DomainError('invalid_request')
    comment = _clean_comment(comment)
    job, (service, category) = _owned_job(account, job_id)
    rating = ServiceRating.objects.select_for_update().filter(job=job).first()
    if rating is None:
        if stars is None:
            # Nothing to keep: a comment or a "not now" answers a question that was never asked.
            raise DomainError('invalid_request')
        rating = ServiceRating(account=account, job=job, service=service, category=category, channel=via)
    # The owner, as given: the bot reads the row's account once this returns, where it may not query.
    rating.account = account
    now = timezone.now()
    if dismiss and rating.stars is None:
        rating.dismissed_at = now
    if stars is not None:
        rating.stars, rating.rated_at, rating.rated_via = stars, now, via
    if comment is not None:
        if rating.stars is None:
            raise DomainError('invalid_request')
        rating.comment = comment
    rating.save()
    if stars is not None:
        from .services import record_event
        record_event(account, 'service.rated', job=job, channel=via, feature_id=service,
                     properties={'stars': stars, 'category': category})
    return rating


# The bot's side: its question is sent after the task's last file, once.

def claim_prompt(job_id):
    """The bot question to send now for this task, marked as being sent; None when there is none.

    It goes once every file of the task that is still on its way has reached
    the chat: the last file's send claims it. A file that failed for good does
    not hold it back.
    """
    from apps.commerce.models import BotDelivery
    with transaction.atomic():
        rating = (ServiceRating.objects.select_for_update().select_related('account', 'job')
                  .filter(job_id=job_id, channel='bot', prompt_status='pending').first())
        if rating is None:
            return None
        deliveries = BotDelivery.objects.filter(artifact__job_id=job_id)
        if deliveries.filter(status__in=('pending', 'retrying', 'sending')).exists():
            return None
        if not deliveries.filter(status='delivered').exists():
            return None
        rating.prompt_status = 'sending'
        rating.save(update_fields=['prompt_status'])
        return rating


def prompt_sent(rating_id, message_id):
    ServiceRating.objects.filter(pk=rating_id, prompt_status='sending').update(prompt_status='sent', message_id=message_id)


def prompt_failed(rating_id):
    """A question that could not be sent is not sent again: the file was what mattered."""
    ServiceRating.objects.filter(pk=rating_id, prompt_status='sending').update(prompt_status='failed')


def from_tap(identifier, telegram_user_id):
    """The bot question a tap answers: its row, when it is this person's; else None."""
    try:
        rating = ServiceRating.objects.select_related('account', 'job').filter(pk=identifier).first()
    except Exception:
        return None
    if rating is None or rating.account.telegram_user_id != telegram_user_id:
        return None
    return rating


def stars_line(stars):
    return '★' * stars + '☆' * (5 - stars)
