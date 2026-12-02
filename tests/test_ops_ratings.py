"""The admin's Ratings page: how customers rated the service that made their file.

A small known set of ratings across services, channels and periods, and the
numbers the page must show for it; the filters; who may open it; and the
rating on the job and customer pages.
"""
import uuid
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from apps.core.models import Account, Job, Quote, ServiceRating
from operations.i18n import CATALOGS
from tests.test_operations import staff_client

pytestmark = pytest.mark.django_db


def make_job(account, feature, origin='bot', category=''):
    parameters = {'category': category} if category else {}
    quote = Quote.objects.create(account=account, feature_id=feature, parameters=parameters, input_ids=[], meters={},
                                 policy={'plan': 'free'}, expires_at=timezone.now() + timedelta(hours=1))
    return Job.objects.create(account=account, quote=quote, feature_id=feature, parameters=parameters, input_ids=[],
                              meters={}, policy={'plan': 'free'}, idempotency_key=uuid.uuid4().hex,
                              request_hash=uuid.uuid4().hex, status='succeeded', origin_channel=origin,
                              completed_at=timezone.now())


def rate(account, feature, channel, days_ago, stars=None, comment='', category='', asked=True, via=None, origin=None):
    moment = timezone.now() - timedelta(days=days_ago)
    job = make_job(account, feature, origin or channel, category)
    return ServiceRating.objects.create(
        account=account, job=job, service=feature, category=category, channel=channel,
        asked_at=moment if asked else None, prompt_status='sent' if channel == 'bot' else '',
        stars=stars, comment=comment, rated_at=moment if stars else None,
        rated_via=(via or channel) if stars else '', created_at=moment)


@pytest.fixture
def known():
    aziza = Account.objects.create(telegram_user_id=93001, display_name='Aziza', locale='uz')
    bekzod = Account.objects.create(telegram_user_id=93002, display_name='Bekzod', locale='ru')
    tester = Account.objects.create(telegram_user_id=93003, display_name='Tester', is_test=True)
    return {
        'compress': rate(aziza, 'pdf.compress', 'bot', 2, stars=5),
        'course': rate(aziza, 'ai.pdf_topic', 'web', 3, stars=2, comment='Too short, it needs more sources',
                       category='pdf.kurs_ishi'),
        'topic': rate(bekzod, 'ai.pdf_topic', 'bot', 1, stars=4, comment='Good but <b>slow</b>', via='web'),
        'defence': rate(bekzod, 'ai.pptx', 'bot', 5, category='slides.himoya'),
        'merge': rate(bekzod, 'pdf.merge', 'web', 1.5, stars=1, comment='Pages came out\nin the wrong order', asked=False),
        'old': rate(aziza, 'ai.pptx', 'bot', 60, stars=5, category='slides.mavzu'),
        'test': rate(tester, 'pdf.compress', 'bot', 1, stars=1, comment='Only the tester wrote this'),
        'aziza': aziza, 'bekzod': bekzod,
    }


def summary(response):
    return {key: response.context['summary'][key] for key in ('ratings', 'average_text', 'people', 'asked', 'answered',
                                                                'answer_rate', 'low', 'low_share', 'comments')}


def test_the_page_sums_up_the_period_by_service(known):
    client, _ = staff_client('Analyst')
    response = client.get('/ops/ratings?lang=en')
    assert response.status_code == 200
    # Last 30 days, production: 5, 2, 4 and 1 stars given; four questions asked, three answered.
    assert summary(response) == {'ratings': 4, 'average_text': '3.00', 'people': 2, 'asked': 4, 'answered': 3,
                                 'answer_rate': 75, 'low': 2, 'low_share': 50, 'comments': 3}
    cards = {card['key']: card for card in response.context['cards']}
    assert cards['average']['value'] == '3.00' and cards['answer_rate']['value'] == '75%'
    assert cards['low']['value'] == '50%' and cards['comments']['value'] == 3
    page = response.content.decode()
    assert '3.00' in page and '75%' in page and '3 of 4 asked' in page

    rows = response.context['service_rows']
    assert [row['service'] for row in rows] == ['ai.pdf_topic', 'pdf.compress', 'pdf.merge', 'ai.pptx']
    topic = rows[0]
    assert (topic['ratings'], topic['average_text'], topic['asked'], topic['low_share']) == (2, '3.00', 2, 50)
    assert [bar['count'] for bar in topic['spread']] == [0, 1, 0, 1, 0]
    assert topic['label'] == 'PDF on a topic · AI'
    # Its categories under it, the one without a category as well.
    assert {part['category']: (part['ratings'], part['average_text']) for part in topic['categories']} == {
        'pdf.kurs_ishi': (1, '2.00'), '': (1, '4.00')}
    assert rows[1]['label'] == 'Compress PDF' and rows[1]['categories'] == []
    # Asked about and not answered yet: counted as asked, with no average.
    pptx = rows[3]
    assert (pptx['ratings'], pptx['asked'], pptx['average_text']) == (0, 1, '—')
    assert [part['category'] for part in pptx['categories']] == ['slides.himoya']


def test_the_list_shows_the_newest_ratings_with_their_comments_escaped(known):
    client, _ = staff_client('Support')
    response = client.get('/ops/ratings?lang=en')
    listed = [row['rating'].pk for row in response.context['rows']]
    assert listed == [known['topic'].pk, known['merge'].pk, known['compress'].pk, known['course'].pk]
    page = response.content.decode()
    assert 'Good but &lt;b&gt;slow&lt;/b&gt;' in page and '<b>slow</b>' not in page
    assert 'Pages came out<br>in the wrong order' in page
    assert '★★★★☆' in page and 'answered on Web' in page and 'Rated unasked' in page
    # Support may open the customer and the task.
    assert f'/ops/users/{known["bekzod"].pk}' in page and f'/ops/jobs/{known["topic"].job_id}' in page
    assert 'Only the tester wrote this' not in page and 'Tester' not in page


def test_filters_narrow_the_page(known):
    client, _ = staff_client('Operations')
    bot = client.get('/ops/ratings?channel=bot')
    assert summary(bot)['ratings'] == 2 and summary(bot)['average_text'] == '4.50'
    assert (summary(bot)['asked'], summary(bot)['answered']) == (3, 2)
    web = client.get('/ops/ratings?channel=web')
    assert summary(web)['ratings'] == 2 and summary(web)['average_text'] == '1.50'

    service = client.get('/ops/ratings?service=ai.pdf_topic')
    assert summary(service)['ratings'] == 2 and [row['service'] for row in service.context['service_rows']] == ['ai.pdf_topic']
    assert {row['rating'].service for row in service.context['rows']} == {'ai.pdf_topic'}

    # All time reaches the rating from two months ago; 90 days does too, 30 does not.
    everything = client.get('/ops/ratings?period=all')
    assert summary(everything)['ratings'] == 5 and summary(everything)['average_text'] == '3.40'
    assert (summary(everything)['asked'], summary(everything)['answer_rate']) == (5, 80)
    assert 'aria-current="true">All time</a>' in everything.content.decode()
    today = timezone.now().date()
    ninety = client.get(f'/ops/ratings?date_from={today - timedelta(days=89)}&date_to={today + timedelta(days=1)}')
    assert summary(ninety)['ratings'] == 5

    # Stars and comments narrow the list only; the summary stays the period's.
    low = client.get('/ops/ratings?stars=low')
    assert [row['rating'].stars for row in low.context['rows']] == [1, 2]
    assert summary(low)['ratings'] == 4
    assert [row['rating'].stars for row in client.get('/ops/ratings?stars=4').context['rows']] == [4]
    commented = client.get('/ops/ratings?comments=1').context['rows']
    assert {row['rating'].pk for row in commented} == {known['topic'].pk, known['merge'].pk, known['course'].pk}

    # The test accounts are their own environment.
    development = client.get('/ops/ratings?environment=development')
    assert summary(development)['ratings'] == 1 and summary(development)['average_text'] == '1.00'
    # Nonsense is ignored, or refused as on every report.
    assert client.get('/ops/ratings?stars=9&service=DROP%20TABLE').status_code == 200
    assert client.get('/ops/ratings?channel=fax').status_code == 400


def test_an_empty_period_says_so(known):
    client, _ = staff_client('Analyst')
    response = client.get('/ops/ratings?service=pdf.split&lang=en')
    assert response.status_code == 200
    assert summary(response)['ratings'] == 0 and summary(response)['average_text'] == '—'
    assert response.content.decode().count('No ratings in this period') == 2


@pytest.mark.parametrize('locale', ['en', 'uz', 'ru'])
def test_the_page_renders_in_every_language(known, locale):
    client, _ = staff_client()
    response = client.get(f'/ops/ratings?lang={locale}')
    assert response.status_code == 200
    assert CATALOGS[locale]['ratings'] in response.content.decode()
    nav = {item['path']: item for group in response.context['nav'] for item in group['items']}
    assert nav['ratings']['active']


def test_only_staff_with_a_reporting_role_may_open_it(known):
    assert Client().get('/ops/ratings').url == '/ops/login'
    for role in ('Finance', 'Content manager'):
        client, _ = staff_client(role)
        assert client.get('/ops/ratings').status_code == 403, role
        nav = client.get('/ops/today').context['nav']
        assert 'ratings' not in {item['path'] for group in nav for item in group['items']}
    # An analyst sees the numbers and the words, not who wrote them.
    client, _ = staff_client('Analyst')
    page = client.get('/ops/ratings').content.decode()
    assert 'Too short, it needs more sources' in page
    assert 'Aziza' not in page and 'Bekzod' not in page and '/ops/jobs/' not in page


def test_the_job_page_shows_its_rating(known):
    client, _ = staff_client('Support')
    page = client.get(f'/ops/jobs/{known["topic"].job_id}?lang=en').content.decode()
    assert 'data-testid="job-rating"' in page and 'Customer rating' in page
    assert '★★★★☆' in page and '4 / 5' in page and 'Good but &lt;b&gt;slow&lt;/b&gt;' in page
    assert 'answered on Web' in page and 'Telegram Bot' in page
    waiting = client.get(f'/ops/jobs/{known["defence"].job_id}?lang=en').content.decode()
    assert 'Asked, no answer yet' in waiting
    unrated = make_job(known['aziza'], 'pdf.rotate')
    assert 'job-rating' not in client.get(f'/ops/jobs/{unrated.pk}').content.decode()


def test_the_customer_page_lists_their_ratings(known):
    client, _ = staff_client('Support')
    response = client.get(f'/ops/users/{known["bekzod"].pk}?lang=en')
    assert response.status_code == 200
    ratings = response.context['ratings']
    assert ratings['count'] == 2 and ratings['text'] == 'Ratings: 2 · average 2.50'
    assert [row['rating'].pk for row in ratings['rows']] == [known['topic'].pk, known['merge'].pk]
    assert 'data-testid="user-ratings"' in response.content.decode()
    none = client.get(f'/ops/users/{Account.objects.create(telegram_user_id=93009).pk}?lang=en')
    assert none.context['ratings']['text'] == 'No ratings from this customer yet.'
