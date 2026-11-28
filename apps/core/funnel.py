"""Where new people stop on their way to a first document in the bot.

An ad brought 193 people in a day and 50 of them made something; nothing
said where the other 143 stopped. Each step a person reaches is recorded once a
day, so the admin can show how many reached it and how many went on.

Before an account exists (choosing a language, the one-tap check) a person is
known only by a salted hash of their Telegram id, never the id itself.

Looks at the plans screen are kept here too (plans_viewed), each one, with
where it was opened from: the owner asked who looks at the plans and what they
do next.

Where a new person came from is kept too. An ad or a post links to the bot
with a tag after ?start= (t.me/<bot>?start=ig_reel1); the tag rides with the
person through the language choice and the one-tap check, is recorded on
their bot.start, and is saved on the account made for them (Account.source).
Before this, every ad link looked the same, so money spent on ads could not be
told apart from people who found the bot by themselves.
"""
import hashlib
import re
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

# The steps in the order people meet them. job.accepted and job.succeeded are
# recorded where jobs are, for every channel.
STEPS = ('bot.start', 'bot.language', 'bot.verified', 'bot.home', 'service.chosen', 'gate.shown',
         'gate.joined', 'ai.described', 'job.accepted', 'job.succeeded')
BEFORE_ACCOUNT = ('bot.start', 'bot.language', 'bot.verified')

# Where the plans screen was opened from: the main menu, the account screen,
# /plans or /buy (typed, from the command menu, or a /plans link tapped in a
# bot message's text, such as the renewal reminder or a closed-payment refusal:
# Telegram sends the same text for all three), a used-up weekly or edit limit,
# the channel gate, a button under a payment message from the bot (a payment
# confirmed, a receipt received, the /paysupport answer, a card plan's renewal
# reminder), the subscription screen, Back on a payment screen. A button from before sources
# were kept says nothing, and anything not on this list is 'other', so the
# admin's breakdown stays short.
PLAN_SOURCES = ('menu', 'account', 'command', 'limit', 'channels', 'notice', 'subscription', 'payment', 'other')
# A double tap sends the same button twice before the screen has changed, and
# each draws the plans again with fresh buttons, so Telegram never answers the
# second with "message is not modified". One button is one look for this long;
# a tap on it later (an old message the bot could not edit keeps its buttons)
# is a look of its own.
DOUBLE_TAP_SECONDS = 10

# /start payloads that are not ad tags: signing in, coming back from inPAY,
# saving a card, an invite link. Anything else Telegram allows ([A-Za-z0-9_-],
# up to 64) is a tag, kept lower-cased and at most SOURCE_LENGTH long.
RESERVED_STARTS = ('login_', 'pay_', 'card_', 'ref_')
SOURCE_LENGTH = 40
# What bot.start records for someone who came by an invite link. It can never
# be a tag, since tags never start with ref_.
INVITE = 'ref_'
# Only an account made this recently is the newcomer an ad brought: someone who
# already had one and taps another ad's link later is not that ad's newcomer.
NEW_ACCOUNT = timedelta(minutes=15)


def source_tag(payload):
    """The ad tag a /start payload carries, or '' when it carries none."""
    tag = (payload or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9_-]{1,64}', tag) or tag.startswith(RESERVED_STARTS):
        return ''
    return tag[:SOURCE_LENGTH]


def remember_source(account, source):
    """Save the tag of the link that brought someone in on their new account, once. Never raises."""
    tag = source_tag(source)
    if not tag or account is None:
        return
    try:
        from .models import Account
        Account.objects.filter(pk=account.pk, source='', created_at__gte=timezone.now() - NEW_ACCOUNT).update(source=tag)
    except Exception:
        # Counting is never worth a customer's request failing.
        return


def visitor(telegram_user_id):
    return hashlib.sha256(f'{settings.SECRET_KEY}:funnel:{telegram_user_id}'.encode()).hexdigest()[:20]


def environment(account):
    """Test accounts, and anything recorded on a development machine, stay out of production reports."""
    return 'development' if settings.DEBUG or bool(getattr(account, 'is_test', False)) else 'production'


def step(name, *, account=None, telegram_user_id=None, feature='', source=''):
    """Record that someone reached a step, once a day. Never raises.

    `source` is the link's tag (or INVITE) on a step before an account exists.
    """
    try:
        if account is None and telegram_user_id is None:
            return
        who = str(account.pk) if account is not None else visitor(telegram_user_id)
        # Once a day for each service: someone who chooses Slides after PDF has
        # chosen Slides too, which the admin's table of services must see. The
        # funnel counts people, so it is unchanged.
        if not cache.add(f'funnel:{name}:{feature or ""}:{who}:{timezone.now():%Y-%m-%d}', 1, 60 * 60 * 26):
            return
        from .models import AnalyticsEvent
        properties = {} if account is not None else {'visitor': who}
        if source and account is None:
            properties['source'] = source
        AnalyticsEvent.objects.create(
            account=account, event_type=name, feature_id=feature or '', channel='bot',
            locale=getattr(account, 'locale', '') or 'en', plan_at_event=getattr(account, 'plan', 'free'),
            environment=environment(account), properties=properties)
    except Exception:
        # Counting is never worth a customer's request failing.
        return


def plans_viewed(account, source=None, tap=''):
    """Record one look at the plans screen in the bot. Never raises.

    Unlike a funnel step, every look is kept, not one a day: the admin shows
    how many people looked and how many times, and someone opening the plans
    five times before paying is worth seeing. `tap` is the button that opened
    it, so a double tap on that button is one look, not two.
    """
    try:
        if tap and not cache.add(f'plans-viewed:{tap}', 1, DOUBLE_TAP_SECONDS):
            return
        from apps.commerce.services import effective_plan
        from .models import AnalyticsEvent
        try:
            # The plan the screen says they have, which a staff assignment or a
            # lapsed period can make differ from the stored one.
            plan = effective_plan(account)
        except Exception:
            plan = getattr(account, 'plan', '') or 'free'
        AnalyticsEvent.objects.create(
            account=account, event_type='plans.viewed', channel='bot',
            locale=getattr(account, 'locale', '') or 'en', plan_at_event=plan,
            environment=environment(account),
            properties={'source': source if source in PLAN_SOURCES else 'other'})
    except Exception:
        # Counting is never worth a customer's request failing.
        return
