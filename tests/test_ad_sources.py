"""Which ad brought a newcomer, and which service people stop at.

By 28 Nov 2026 the bot had 1,654 accounts, two thirds of them from five days
of ads and posts, and nothing said which link brought whom: /start kept only
invite codes. An ad's link now carries a tag (t.me/<bot>?start=ig_reel1) that
goes with the person through the language choice and the one-tap check onto
their new account, and the admin shows how far each tag's people got.

Of the 982 people who chose a service, 350 never started one, and nothing said
which service they stopped at; the admin now shows it per service.
"""
from datetime import datetime, timedelta, timezone as dt_timezone

import pytest
from django.core.cache import cache
from django.test import RequestFactory
from django.utils import timezone

from apps.commerce.models import Referral
from apps.core import funnel
from apps.core.identity import resolve_account
from apps.core.models import Account, AnalyticsEvent, Job, Quote
from operations.analytics_extra import services, sources
from operations.integrations import save_config
from operations.metrics import Filters
from telegram.verification import _merge_pending
from tests.test_bot_generation import body, tap
from tests.test_bot_onboarding import GateHarness
from tests.test_operations import staff_client
from tests.test_operations_extended import payment_fixture

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('bot_verification_disabled')]
UTC = dt_timezone.utc


@pytest.fixture(autouse=True)
def fresh_cache():
    cache.clear()


@pytest.mark.parametrize(('payload', 'tag'), [
    ('ig_reel1', 'ig_reel1'), ('IG_Reel-Nov', 'ig_reel-nov'), ('x' * 64, 'x' * 40),
    # Signing in, coming back from inPAY, saving a card and invites are not ads.
    ('login_abc', ''), ('pay_abc', ''), ('card_abc', ''), ('ref_abc', ''),
    ('x' * 65, ''), ('bad tag', ''), ('bad/tag', ''), ('ўзбек', ''), ('', ''), (None, ''),
])
def test_only_a_plain_word_after_start_is_an_ad_tag(payload, tag):
    assert funnel.source_tag(payload) == tag


def test_the_tag_goes_through_the_language_choice_and_is_on_the_first_open():
    h = GateHarness()
    h.message(text='/start ig_reel1')
    h.click(h.language('uz'))
    assert h.ready[0][3] == {'source': 'ig_reel1'}
    opened = AnalyticsEvent.objects.get(event_type='bot.start')
    assert opened.account_id is None and opened.properties == {'visitor': funnel.visitor(42), 'source': 'ig_reel1'}


def test_an_invite_link_is_opened_as_an_invite_and_stays_a_referral():
    h = GateHarness()
    h.message(text='/start ref_ABC')
    h.click(h.language('en'))
    assert h.ready[0][3] == {'referral_code': 'ABC'}
    assert AnalyticsEvent.objects.get(event_type='bot.start').properties['source'] == funnel.INVITE


def test_a_plain_start_records_no_source():
    h = GateHarness()
    h.message(text='/start')
    h.click(h.language('en'))
    assert h.ready[0][3] == {}
    assert 'source' not in AnalyticsEvent.objects.get(event_type='bot.start').properties


def test_the_one_tap_check_keeps_the_tag():
    now = timezone.now()
    held = _merge_pending({}, {'source': 'ig_reel1'}, now)
    assert held == {'source': 'ig_reel1'}
    # A later message without a tag (a photo sent while the check waits) keeps it.
    assert _merge_pending(held, {'resend_file': True}, now) == {'source': 'ig_reel1', 'resend_file': True}


def test_only_a_new_account_takes_a_tag_and_only_once():
    new = Account.objects.create(telegram_user_id=7001)
    funnel.remember_source(new, 'ig_reel1')
    funnel.remember_source(new, 'tg_post2')
    old = Account.objects.create(telegram_user_id=7002, created_at=timezone.now() - timedelta(days=3))
    funnel.remember_source(old, 'ig_reel1')
    funnel.remember_source(new, 'not a tag')
    new.refresh_from_db(), old.refresh_from_db()
    assert (new.source, old.source) == ('ig_reel1', '')


@pytest.fixture
def newcomer(settings):
    """Someone opening the bot for the first time: no language chosen yet."""
    settings.DEBUG = True
    settings.COMMERCE_SANDBOX_ENABLED = True
    save_config('telegram', {'token': '', 'username': 'fixture_bot', 'webapp_url': 'https://docmaster.example/en/app'})
    return resolve_account({'id': 980511, 'first_name': 'Ad newcomer'}, is_test=True)


def test_a_newcomer_from_an_ad_link_keeps_its_tag_in_the_real_bot(newcomer):
    from telegram.local import dispatch_local
    picker = dispatch_local(newcomer, text='/start ig_reel1')
    assert 'Choose your language' in body(picker)
    tap(newcomer, picker, 'English')
    newcomer.refresh_from_db()
    assert newcomer.source == 'ig_reel1'


def test_an_old_customer_tapping_an_ad_link_is_not_its_newcomer(newcomer):
    from telegram.local import dispatch_local
    Account.objects.filter(pk=newcomer.pk).update(created_at=timezone.now() - timedelta(days=10))
    tap(newcomer, dispatch_local(newcomer, text='/start ig_reel1'), 'English')
    dispatch_local(newcomer, text='/start tg_post2')
    newcomer.refresh_from_db()
    assert newcomer.source == ''


def at(day, hour=10):
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def november(**values):
    query = {'date_from': '2026-11-01', 'date_to': '2026-12-01', 'timezone': 'UTC', **values}
    return Filters.from_request(RequestFactory().get('/', query))


def made(who, feature, when, status='succeeded'):
    quote = Quote.objects.create(account=who, feature_id=feature, expires_at=timezone.now())
    return Job.objects.create(account=who, quote=quote, feature_id=feature, status=status, origin_channel='bot',
                              created_at=when, idempotency_key=str(quote.id), request_hash='x')


def opened(visitor, source, when):
    AnalyticsEvent.objects.create(event_type='bot.start', channel='bot', environment='production', occurred_at=when,
                                  properties={'visitor': visitor, **({'source': source} if source else {})})


@pytest.fixture
def ads(settings):
    """November in production: an Instagram reel, a Telegram post, an invite and people with no tag."""
    settings.DEBUG = False
    reel = [Account.objects.create(telegram_user_id=8100 + i, source='ig_reel1', created_at=at(3)) for i in range(4)]
    post = Account.objects.create(telegram_user_id=8200, source='tg_post2', created_at=at(4))
    inviter = Account.objects.create(telegram_user_id=8300, created_at=at(1))
    invited = Account.objects.create(telegram_user_id=8301, created_at=at(5))
    Referral.objects.create(inviter=inviter, invitee=invited)
    # Reel: three got a document, one of them again another day and paid, one twice the same day
    # (not coming back); a failed job is no document.
    made(reel[0], 'ai.pptx', at(3)), made(reel[0], 'ai.pptx', at(9)), made(reel[1], 'ai.pdf_topic', at(3))
    made(reel[2], 'pdf.images_to_pdf', at(3, 9)), made(reel[2], 'pdf.images_to_pdf', at(3, 18))
    made(reel[3], 'ai.pptx', at(3), status='failed')
    payment_fixture(reel[0], 20000, at(9))
    # An invite's Plus months are no money.
    made(invited, 'ai.pptx', at(5))
    # Opened the bot: six from the reel (two never went on), one from the post, two invites, three untagged.
    for i in range(6):
        opened(f'reel{i}', 'ig_reel1', at(3))
    opened('post0', 'tg_post2', at(4))
    opened('inv0', funnel.INVITE, at(5)), opened('inv1', funnel.INVITE, at(5))
    for i in range(3):
        opened(f'plain{i}', '', at(2))
    # Another month and a test account count nowhere.
    Account.objects.create(telegram_user_id=8400, source='ig_reel1', created_at=datetime(2026, 10, 20, tzinfo=UTC))
    Account.objects.create(telegram_user_id=8401, source='ig_reel1', created_at=at(3), is_test=True)
    opened('reel-oct', 'ig_reel1', datetime(2026, 10, 20, tzinfo=UTC))
    return reel


def by_source(report):
    return {row['tag'] or ('invite' if row['invite'] else 'other' if row['other'] else 'none'): row for row in report['rows']}


def test_each_tag_shows_who_opened_joined_got_a_document_came_back_and_paid(ads):
    report = sources(november())
    rows = by_source(report)
    assert list(rows) == ['ig_reel1', 'tg_post2', 'invite', 'none']
    reel = rows['ig_reel1']
    assert (reel['opened'], reel['accounts'], reel['made'], reel['back'], reel['paid']) == (6, 4, 3, 1, 1)
    assert (reel['made_share'], reel['back_share']) == (75, 25)
    assert (rows['tg_post2']['opened'], rows['tg_post2']['accounts'], rows['tg_post2']['made']) == (1, 1, 0)
    assert (rows['invite']['opened'], rows['invite']['accounts'], rows['invite']['made'], rows['invite']['paid']) == (2, 1, 1, 0)
    # The inviter joined with no tag; three people opened the bot with none.
    assert (rows['none']['opened'], rows['none']['accounts']) == (3, 1)
    assert (report['tagged'], report['accounts']) == (5, 7)


def test_who_opened_is_unknown_for_a_language_or_another_channel(ads):
    for filters in (november(locale='uz'), november(channel='web')):
        assert all(row['opened'] is None for row in sources(filters)['rows'])


def test_many_one_off_tags_share_one_row(ads):
    for i in range(35):
        Account.objects.create(telegram_user_id=9000 + i, source=f'typo{i:02}', created_at=at(6))
    rows = sources(november())['rows']
    tags = [row['tag'] for row in rows if row['tag']]
    # The largest first; a tag someone opened beats one nobody did; then by name.
    assert len(tags) == 30 and tags[:3] == ['ig_reel1', 'tg_post2', 'typo00'] and tags[-1] == 'typo27'
    other = next(row for row in rows if row['other'])
    assert other['accounts'] == 7 and other['tag'] == ''


def chose(who, feature, when):
    AnalyticsEvent.objects.create(account=who, event_type='service.chosen', feature_id=feature, channel='bot',
                                  environment='production', occurred_at=when)


def described(who, feature, when):
    AnalyticsEvent.objects.create(account=who, event_type='ai.described', feature_id=feature, channel='bot',
                                  environment='production', occurred_at=when)


def test_each_service_shows_who_chose_it_and_who_went_on_with_it(settings):
    settings.DEBUG = False
    people = [Account.objects.create(telegram_user_id=8500 + i, created_at=at(1)) for i in range(5)]
    a, b, c, d, e = people
    # Slides: four chose; three described, two started, one got a result.
    for who in (a, b, c, d):
        chose(who, 'ai.pptx', at(3))
    chose(a, 'ai.pptx', at(4))  # a second day is still one person
    for who in (a, b, c):
        described(who, 'ai.pptx', at(3, 11))
    made(a, 'ai.pptx', at(3, 12)), made(b, 'ai.pptx', at(3, 12), status='failed')
    # A deck made before choosing is not going on from that choice.
    made(d, 'ai.pptx', at(2))
    # Images to PDF: e chose it and made one; d chose it and stopped.
    chose(e, 'pdf.images_to_pdf', at(5)), chose(d, 'pdf.images_to_pdf', at(5))
    made(e, 'pdf.images_to_pdf', at(5, 11))
    # Going on with another service is not going on with this one.
    made(c, 'ai.pdf_topic', at(3, 12))
    rows = {row['feature_id']: row for row in services(november())}
    assert list(rows) == ['ai.pptx', 'pdf.images_to_pdf']
    slides, images = rows['ai.pptx'], rows['pdf.images_to_pdf']
    assert (slides['chose'], slides['described'], slides['started'], slides['succeeded'], slides['share']) == (4, 3, 2, 1, 50)
    assert (images['chose'], images['described'], images['started'], images['succeeded'], images['share']) == (2, None, 1, 1, 50)


def test_a_second_service_the_same_day_is_recorded_and_the_funnel_still_counts_people(settings):
    who = Account.objects.create(telegram_user_id=8600)
    funnel.step('service.chosen', account=who, feature='ai.pdf_topic')
    funnel.step('service.chosen', account=who, feature='ai.pptx')
    funnel.step('service.chosen', account=who, feature='ai.pptx')
    assert sorted(AnalyticsEvent.objects.filter(event_type='service.chosen').values_list('feature_id', flat=True)) == [
        'ai.pdf_topic', 'ai.pptx']
    from operations.analytics_extra import bot_funnel
    today = timezone.now().date()
    filters = Filters(str(today - timedelta(days=1)), str(today + timedelta(days=1)), 'UTC',
                      'development' if settings.DEBUG else 'production', '', '')
    assert {row['event']: row['count'] for row in bot_funnel(filters)}['service.chosen'] == 1


def test_the_admin_pages_show_both_tables_and_the_profile_shows_the_tag(ads):
    client, _ = staff_client()
    page = client.get('/ops/analytics/acquisition?date_from=2026-11-01&date_to=2026-12-01&timezone=UTC&lang=en')
    html = page.content.decode()
    assert page.status_code == 200 and 'data-testid="acquisition-sources"' in html
    assert 'data-source="ig_reel1"' in html and 'Invite link' in html and '?start=ig_reel1' in html
    engagement = client.get('/ops/analytics/engagement?date_from=2026-11-01&date_to=2026-12-01&timezone=UTC&lang=uz')
    assert engagement.status_code == 200 and 'Qaysi xizmat tanlandi' in engagement.content.decode()
    profile = client.get(f'/ops/users/{ads[0].pk}?lang=en').content.decode()
    assert 'Came from' in profile and 'ig_reel1' in profile


def test_the_users_export_carries_the_tag(ads):
    client, _ = staff_client()
    text = client.get('/ops/export/users?date_from=2026-11-01&date_to=2026-12-01&timezone=UTC').content.decode()
    header = next(line for line in text.splitlines() if line.startswith('id,'))
    assert header.split(',')[-2:] == ['source', 'created_at']
    assert ',ig_reel1,' in text
