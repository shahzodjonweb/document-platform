"""Customers rate the service that made their file (apps/core/ratings.py, telegram/ratings.py)."""
import asyncio
import io
from datetime import timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from pypdf import PdfWriter

from apps.commerce.models import BotDelivery, LocalBotMessage
from apps.core import ratings
from apps.core.models import AnalyticsEvent, BotConversation, Job, ServiceRating
from apps.core.services import create_quote, execute_job, submit_job, upload_file
from telegram.delivery import attempt
from telegram.local import deliver_local, dispatch_local
from telegram.ratings import COPY, PREFIX
from tests.test_bot_delivery_ux import completed_job

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('bot_verification_disabled')]


@pytest.fixture(autouse=True)
def sandbox(settings):
    settings.DEBUG = True
    settings.COMMERCE_SANDBOX_ENABLED = True


def pdf_bytes():
    stream = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=300)
    writer.write(stream)
    return stream.getvalue()


def another_job(account, feature='pdf.rotate', parameters=None, origin='bot', key=None):
    asset = upload_file(account, SimpleUploadedFile('more.pdf', pdf_bytes()))
    quote = create_quote(account, feature, [str(asset.id)], parameters if parameters is not None else {'angle': 90})
    job, _ = submit_job(account, quote.id, key or f'ratings-{timezone.now().timestamp()}', origin=origin)
    job = execute_job(job.id)
    assert job.status == 'succeeded', job.error_code
    return job


def outbound(account):
    return list(LocalBotMessage.objects.filter(account=account, direction='outbound').order_by('created_at'))


def question_of(account, rating):
    """The bot message holding this rating's buttons, or None."""
    for message in outbound(account):
        if any((button.get('callback_data') or '').startswith(f'{PREFIX}{rating.id.hex}:') for row in message.buttons for button in row):
            return message
    return None


def delivered(account, job):
    """The bot task's file sent through the local simulator, as the bot's loop sends it, to a chat past its language choice."""
    BotConversation.objects.get_or_create(telegram_user_id=account.telegram_user_id,
                                          defaults={'locale': account.locale, 'language_selected_at': timezone.now()})
    for delivery in BotDelivery.objects.filter(artifact__job=job):
        deliver_local(account, delivery)
    return ServiceRating.objects.get(job=job)


def tap(account, rating, action):
    return dispatch_local(account, callback_data=f'{PREFIX}{rating.id.hex}:{action}')


# --- the bot ------------------------------------------------------------------------------------

def test_a_bot_task_is_followed_by_one_question_about_its_service():
    account, job = completed_job()
    rating = ServiceRating.objects.get(job=job)
    assert (rating.service, rating.category, rating.channel, rating.prompt_status) == ('pdf.rotate', '', 'bot', 'pending')
    assert rating.asked_at is not None and rating.stars is None
    rating = delivered(account, job)
    assert rating.prompt_status == 'sent' and rating.message_id
    messages = outbound(account)
    assert messages[-2].asset is not None, 'the file comes first'
    question = messages[-1]
    assert question.telegram_message_id == rating.message_id
    assert 'Rotate pages' in question.text and COPY['en']['ask'] in question.text
    assert [button['label'] for button in question.buttons[0]] == ['1⭐', '2⭐', '3⭐', '4⭐', '5⭐']
    # Sent once: the file sent again (Recent tasks, a retry) is not followed by it again.
    for delivery in BotDelivery.objects.filter(artifact__job=job):
        BotDelivery.objects.filter(pk=delivery.pk).update(status='retrying', next_attempt_at=timezone.now())
        deliver_local(account, delivery)
    assert len([m for m in outbound(account) if m.buttons and m.buttons[0][0]['label'] == '1⭐']) == 1


@pytest.mark.parametrize('locale', ['uz', 'ru'])
def test_the_question_speaks_the_customers_language(locale):
    account, job = completed_job(locale=locale)
    account.locale = locale
    account.save(update_fields=['locale'])
    rating = delivered(account, job)
    assert COPY[locale]['ask'] in question_of(account, rating).text


def test_a_low_rating_asks_what_to_improve_and_keeps_the_answer():
    account, job = completed_job()
    rating = delivered(account, job)
    tap(account, rating, '2')
    rating.refresh_from_db()
    assert (rating.stars, rating.rated_via) == (2, 'bot') and rating.rated_at
    question = question_of(account, rating)
    assert 'Your rating: ★★☆☆☆' in question.text and COPY['en']['what'] in question.text
    assert [b['label'] for row in question.buttons for b in row] == [COPY['en']['skip']]
    conversation = BotConversation.objects.get(pk=account.telegram_user_id)
    assert conversation.state == 'rating_comment' and conversation.prompt == {'rating_id': str(rating.id)}
    dispatch_local(account, text='  The pages came out upside down  ')
    rating.refresh_from_db()
    assert rating.comment == 'The pages came out upside down'
    assert BotConversation.objects.get(pk=account.telegram_user_id).state == ''
    assert COPY['en']['comment_thanks'] in outbound(account)[-1].text, 'thanks, with the menu'
    question = LocalBotMessage.objects.get(pk=question.pk)
    assert question.buttons == [] and COPY['en']['thanks'] in question.text
    assert AnalyticsEvent.objects.filter(event_type='service.rated', job=job, properties__stars=2).exists()


def test_five_stars_say_thanks_and_ask_nothing_more():
    account, job = completed_job()
    rating = delivered(account, job)
    tap(account, rating, '5')
    rating.refresh_from_db()
    assert rating.stars == 5
    question = question_of(account, rating) or LocalBotMessage.objects.get(account=account, telegram_message_id=rating.message_id)
    assert question.buttons == [] and COPY['en']['glad'] in question.text
    assert BotConversation.objects.get(pk=account.telegram_user_id).state == ''


def test_skip_ends_the_wait_for_a_comment():
    account, job = completed_job()
    rating = delivered(account, job)
    tap(account, rating, '3')
    tap(account, rating, 'skip')
    assert BotConversation.objects.get(pk=account.telegram_user_id).state == ''
    message = LocalBotMessage.objects.get(account=account, telegram_message_id=rating.message_id)
    assert message.buttons == [] and COPY['en']['thanks'] in message.text
    dispatch_local(account, text='Merge these please')
    rating.refresh_from_db()
    assert rating.comment == '', 'text after Skip is not a comment'


def test_a_chat_in_the_middle_of_another_question_is_not_taken_over():
    account, job = completed_job()
    rating = delivered(account, job)
    BotConversation.objects.filter(pk=account.telegram_user_id).update(state='ai_input', prompt={'feature_id': 'ai.pdf_topic'})
    tap(account, rating, '3')
    conversation = BotConversation.objects.get(pk=account.telegram_user_id)
    assert conversation.state == 'ai_input', 'the open question keeps the next message'
    message = LocalBotMessage.objects.get(account=account, telegram_message_id=rating.message_id)
    assert [b['label'] for row in message.buttons for b in row] == [COPY['en']['say_button']]
    tap(account, rating, 'say')
    assert BotConversation.objects.get(pk=account.telegram_user_id).state == 'rating_comment'


def test_a_file_sent_while_a_comment_is_awaited_is_a_new_task():
    account, job = completed_job()
    rating = delivered(account, job)
    tap(account, rating, '1')
    dispatch_local(account, uploaded=SimpleUploadedFile('next.pdf', pdf_bytes()))
    assert BotConversation.objects.get(pk=account.telegram_user_id).state != 'rating_comment'
    rating.refresh_from_db()
    assert rating.comment == ''


def test_only_the_owner_can_answer_and_a_stale_tap_is_harmless():
    account, job = completed_job()
    rating = delivered(account, job)
    assert ratings.from_tap(rating.id.hex, account.telegram_user_id + 1) is None
    assert ratings.from_tap('not-a-uuid', account.telegram_user_id) is None
    tap(account, rating, '9')
    rating.refresh_from_db()
    assert rating.stars is None


def test_the_question_waits_for_the_tasks_last_file():
    account, job = completed_job()
    artifact = job.artifacts.get()
    BotDelivery.objects.create(account=account, artifact=artifact, idempotency_key='second-file')
    first = BotDelivery.objects.get(artifact=artifact, idempotency_key=f'job:{job.id}:{artifact.id}')
    deliver_local(account, first)
    assert ServiceRating.objects.get(job=job).prompt_status == 'pending', 'a file still on its way holds it'
    deliver_local(account, BotDelivery.objects.get(idempotency_key='second-file'))
    assert ServiceRating.objects.get(job=job).prompt_status == 'sent'


def test_a_question_that_cannot_be_sent_never_costs_the_file():
    account, job = completed_job()
    delivery = BotDelivery.objects.get(artifact__job=job)
    bot = Mock(send_document=AsyncMock(return_value=Mock(message_id=11)),
               send_message=AsyncMock(side_effect=RuntimeError('Telegram is down')))
    asyncio.run(attempt(delivery.id, bot))
    delivery.refresh_from_db()
    assert delivery.status == 'delivered'
    assert ServiceRating.objects.get(job=job).prompt_status == 'failed'
    asyncio.run(attempt(delivery.id, bot))
    assert bot.send_message.await_count == 1, 'never sent again'


def test_a_settlement_goes_on_when_the_question_fails(monkeypatch):
    monkeypatch.setattr(ratings, '_ask', Mock(side_effect=RuntimeError('broken')))
    account, job = completed_job()
    assert job.status == 'succeeded' and BotDelivery.objects.filter(artifact__job=job).exists()
    assert not ServiceRating.objects.exists()


# --- how often ------------------------------------------------------------------------------------

def test_a_person_is_asked_once_a_day_and_about_a_service_once_a_fortnight():
    account, first = completed_job()
    assert ServiceRating.objects.filter(job=first).exists()
    same_day = another_job(account, 'pdf.compress', {})
    assert not ServiceRating.objects.filter(job=same_day).exists(), 'one question a day'
    ServiceRating.objects.filter(job=first).update(asked_at=timezone.now() - timedelta(hours=21))
    other = another_job(account, 'pdf.compress', {})
    assert ServiceRating.objects.get(job=other).service == 'pdf.compress', 'a day later, another service'
    ServiceRating.objects.filter(job=other).update(asked_at=timezone.now() - timedelta(days=2))
    again = another_job(account)
    assert not ServiceRating.objects.filter(job=again).exists(), 'the same service within a fortnight'
    ServiceRating.objects.filter(job=first).update(asked_at=timezone.now() - timedelta(days=15))
    later = another_job(account)
    assert ServiceRating.objects.filter(job=later).exists()


def test_a_rating_given_unasked_counts_as_asked():
    account, first = completed_job()
    ServiceRating.objects.all().delete()
    ratings.rate(account, first.id, stars=4)
    assert not ServiceRating.objects.filter(job=another_job(account, 'pdf.compress', {})).exists()


def test_what_is_not_asked_about():
    account, job = completed_job()
    job.parameters = {**job.parameters, 'stage': 'outline'}
    assert ratings.service_of(job) is None
    job.parameters, job.feature_id = {}, 'export.generated_pptx'
    assert ratings.service_of(job) is None
    failed = Job(account=account, feature_id='pdf.rotate', status='failed')
    assert ratings.service_of(failed) is None


def test_a_category_task_is_rated_in_its_category():
    account, job = completed_job()
    job.parameters = {**job.parameters, 'category': 'pdf.edu.referat'}
    assert ratings.service_of(job) == ('pdf.rotate', 'pdf.edu.referat')


# --- the web --------------------------------------------------------------------------------------

def signed_in(account):
    from django.test import Client
    client = Client()
    session = client.session
    session['customer_account_id'] = str(account.id)
    session['customer_auth_version'] = account.auth_version
    session.save()
    return client


def rate(client, job, **body):
    return client.post(f'/api/v1/jobs/{job.id}/rating', body, content_type='application/json')


def test_a_web_task_asks_when_its_page_is_first_opened_and_not_at_settlement():
    account, job = completed_job(origin='web')
    assert not ServiceRating.objects.exists() and not BotDelivery.objects.exists()
    client = signed_in(account)
    shown = client.get(f'/api/v1/jobs/{job.id}').json()['rating']
    assert shown == {'service': 'pdf.rotate', 'category': '', 'stars': None, 'comment': '', 'rated_at': None,
                     'ask': True, 'asks_comment': False}
    rating = ServiceRating.objects.get(job=job)
    assert rating.channel == 'web' and rating.prompt_status == ''
    assert client.get(f'/api/v1/jobs/{job.id}').json()['rating']['ask'] is True, 'opened again, still asked'
    assert ServiceRating.objects.count() == 1


def test_an_old_web_task_is_not_asked_about():
    account, job = completed_job(origin='web')
    Job.objects.filter(pk=job.pk).update(completed_at=timezone.now() - timedelta(days=2))
    shown = signed_in(account).get(f'/api/v1/jobs/{job.id}').json()['rating']
    assert shown['ask'] is False and shown['stars'] is None
    assert not ServiceRating.objects.exists()


def test_rating_on_the_web_stars_comment_change_and_not_now():
    account, job = completed_job(origin='web')
    client = signed_in(account)
    client.get(f'/api/v1/jobs/{job.id}')
    answer = rate(client, job, stars=3)
    assert answer.status_code == 200, answer.content
    assert answer.json()['stars'] == 3 and answer.json()['ask'] is False and answer.json()['asks_comment'] is True
    answer = rate(client, job, comment='x' * 1200)
    assert answer.status_code == 200 and len(answer.json()['comment']) == ratings.COMMENT_CHARS
    assert rate(client, job, stars=5).json()['asks_comment'] is False
    rating = ServiceRating.objects.get(job=job)
    assert (rating.stars, rating.rated_via) == (5, 'web')
    assert client.get(f'/api/v1/jobs/{job.id}').json()['rating']['stars'] == 5


def test_not_now_puts_the_question_off():
    account, job = completed_job(origin='web')
    client = signed_in(account)
    client.get(f'/api/v1/jobs/{job.id}')
    assert rate(client, job, dismiss=True).json()['ask'] is False
    assert client.get(f'/api/v1/jobs/{job.id}').json()['rating']['ask'] is False
    assert ServiceRating.objects.get(job=job).dismissed_at


@pytest.mark.parametrize('body', [{'stars': 0}, {'stars': 6}, {'stars': '5'}, {'stars': True}, {}, {'comment': 'no stars yet'},
                                  {'dismiss': 'yes'}, {'stars': 4, 'comment': 7}])
def test_bad_ratings_are_refused(body):
    account, job = completed_job(origin='web')
    client = signed_in(account)
    response = rate(client, job, **body)
    assert response.status_code == 400 and response.json()['error']['code'] == 'invalid_request'
    assert not ServiceRating.objects.filter(stars__isnull=False).exists()


def test_only_ones_own_finished_task_can_be_rated():
    account, job = completed_job(origin='web')
    from apps.core.identity import resolve_account
    stranger = resolve_account({'id': 667799, 'first_name': 'Someone else'}, is_test=True)
    assert rate(signed_in(stranger), job, stars=1).status_code == 404
    Job.objects.filter(pk=job.pk).update(status='failed')
    response = rate(signed_in(account), job, stars=1)
    assert response.status_code == 409 and response.json()['error']['code'] == 'job_not_rateable'
    assert signed_in(account).get(f'/api/v1/jobs/{job.id}').json()['rating'] is None


def test_a_bot_question_shows_on_the_web_until_answered():
    account, job = completed_job()
    delivered(account, job)
    client = signed_in(account)
    assert client.get(f'/api/v1/jobs/{job.id}').json()['rating']['ask'] is True
    tap(account, ServiceRating.objects.get(job=job), '4')
    shown = client.get(f'/api/v1/jobs/{job.id}').json()['rating']
    assert shown['stars'] == 4 and shown['ask'] is False and shown['asks_comment'] is True
