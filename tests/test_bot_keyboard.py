"""The one button below the message field, «DOC Master mini-app» (telegram/keyboard.py): sent once per chat,
it opens the web app inside Telegram signed in through its own address, as an app opened from a keyboard
gets no launch data from Telegram."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core import signing
from django.test import Client
from django.utils import timezone

from apps.core.identity import KEYBOARD_MAX_AGE, exchange_keyboard, keyboard_token, resolve_account
from apps.core.errors import DomainError
from apps.core.models import BotConversation
from operations.integrations import app_launch_url, save_config
from telegram import keyboard
from telegram.local import dispatch_local
from telegram.ux_copy import UX

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('bot_verification_disabled')]

HTTPS = 'https://docmaster.example/uz/app'


def customer(number=1, locale='uz', chosen=True, url=HTTPS):
    save_config('telegram', {'token': '', 'username': 'fixture_bot', 'webapp_url': url})
    account = resolve_account({'id': 981000 + number, 'first_name': 'Key'}, is_test=True)
    account.locale = locale
    account.save(update_fields=['locale'])
    BotConversation.objects.create(telegram_user_id=account.telegram_user_id, locale=locale,
                                   language_selected_at=timezone.now() if chosen else None)
    return account


def keyboards(messages):
    """The messages that carried the keyboard (the simulator answers with the chat's whole history)."""
    return [message for message in messages if any(b.get('web_app') for row in message['buttons'] for b in row)]


def launch_token(url):
    return parse_qs(urlsplit(url).query)['tg_launch'][0]


def test_the_sign_in_opens_its_own_account_and_nothing_else(monkeypatch):
    account = customer()
    token = keyboard_token(account)
    assert exchange_keyboard(token) == account
    # Changed, signed for something else, or no token: refused.
    for forged in (token[:-2] + 'xx', signing.dumps({'a': str(account.pk), 'v': 0}, salt='other'), '', None, 'x' * 600):
        with pytest.raises(DomainError):
            exchange_keyboard(forged)
    # Signing out everywhere ends it, and so does a deleted account.
    account.auth_version += 1
    account.save(update_fields=['auth_version'])
    with pytest.raises(DomainError):
        exchange_keyboard(token)
    fresh = keyboard_token(account)
    later = timezone.now().timestamp() + KEYBOARD_MAX_AGE + 1
    monkeypatch.setattr(signing.time, 'time', lambda: later)
    with pytest.raises(DomainError):
        exchange_keyboard(fresh)
    monkeypatch.undo()
    account.deletion_requested_at = timezone.now()
    account.save(update_fields=['deletion_requested_at'])
    with pytest.raises(DomainError):
        exchange_keyboard(fresh)


def test_the_app_trades_the_buttons_sign_in_for_a_session_replacing_another():
    account = customer()
    other = customer(2)
    client = Client()
    signed = client.post('/api/v1/auth/telegram/keyboard', {'token': keyboard_token(other)}, content_type='application/json')
    assert signed.status_code == 200 and signed.json()['user']['id'] == str(other.id)
    # The phone's web view still holds the other account: the person the button was sent to is the one signed in.
    switched = client.post('/api/v1/auth/telegram/keyboard', {'token': keyboard_token(account)}, content_type='application/json')
    assert switched.status_code == 200 and client.get('/api/v1/auth/session').json()['user']['id'] == str(account.id)
    refused = Client().post('/api/v1/auth/telegram/keyboard', {'token': 'nope'}, content_type='application/json')
    assert refused.status_code == 401 and refused.json()['error']['code'] == 'invalid_telegram_data'


def test_the_button_opens_the_app_with_its_sign_in_kept_below_the_field():
    account = customer()
    markup = keyboard.markup(account, {'webapp_url': HTTPS})
    assert markup.is_persistent and markup.resize_keyboard
    [[button]] = markup.keyboard
    assert button.text == 'DOC Master mini-app' and button.web_app.url.startswith(HTTPS + '?tg_launch=')
    assert exchange_keyboard(launch_token(button.web_app.url)) == account
    # An address with its own query keeps it.
    assert urlsplit(app_launch_url('t', {'webapp_url': HTTPS + '?from=bot'})).query == 'from=bot&tg_launch=t'


def test_start_sends_the_button_before_the_main_menu_and_later_answers_do_not(settings):
    settings.DEBUG = True
    settings.COMMERCE_SANDBOX_ENABLED = True
    account = customer()
    messages = dispatch_local(account, text='/start')['messages']
    sent = keyboards(messages)
    assert len(sent) == 1 and sent[0]['text'] == UX['uz']['app_keyboard']
    assert messages[-1] is not sent[0], 'the main menu stays the last message'
    assert exchange_keyboard(launch_token(sent[0]['buttons'][0][0]['web_app'])) == account
    assert len(keyboards(dispatch_local(account, text='/menu')['messages'])) == 1, 'not again'
    # /start always sends it again, with a fresh sign-in.
    assert len(keyboards(dispatch_local(account, text='/start')['messages'])) == 2


def test_a_new_chat_gets_it_as_soon_as_its_language_is_chosen(settings):
    from telegram.onboarding import LANGUAGE_PREFIX
    settings.DEBUG = True
    settings.COMMERCE_SANDBOX_ENABLED = True
    account = customer(3, chosen=False)
    first = dispatch_local(account, text='/start')['messages']
    assert not keyboards(first), 'not on the language question'
    choice = next(b for m in first for row in m['buttons'] for b in row
                  if (b['callback_data'] or '').startswith(LANGUAGE_PREFIX))
    assert len(keyboards(dispatch_local(account, callback_data=choice['callback_data'])['messages'])) == 1


def offer(account, force=False, bot=None):
    bot = bot or SimpleNamespace(send_message=AsyncMock())
    return asyncio.run(keyboard.offer(bot, account.telegram_user_id, force)), bot


def test_every_chat_gets_it_once_and_again_before_its_sign_in_ages_out():
    account = customer()
    sent, bot = offer(account)
    assert sent is True and bot.send_message.await_args.kwargs['text'] == UX['uz']['app_keyboard']
    assert offer(account)[0] == keyboard.FRESH, 'once'
    conversation = BotConversation.objects.get(pk=account.telegram_user_id)
    conversation.keyboard_sent_at = timezone.now() - keyboard.REFRESH_AFTER - timedelta(minutes=1)
    conversation.save(update_fields=['keyboard_sent_at'])
    assert offer(account)[0] is True, 'again before the sign-in ages out'
    assert keyboard.REFRESH_AFTER.total_seconds() < KEYBOARD_MAX_AGE
    assert offer(account, force=True)[0] is True, 'when asked'


def test_not_before_the_language_is_chosen_nor_at_an_address_telegram_refuses(settings):
    assert offer(customer(locale='ru', chosen=False))[0] == keyboard.WAITING
    settings.DEBUG = True
    assert offer(customer(2, url='http://localhost:3000/en/app'))[0] is False


def test_a_send_that_fails_is_tried_again_on_the_next_update():
    account = customer()
    failing = SimpleNamespace(send_message=AsyncMock(side_effect=RuntimeError('blocked')))
    with pytest.raises(RuntimeError):
        offer(account, bot=failing)
    assert BotConversation.objects.get(pk=account.telegram_user_id).keyboard_sent_at is None
    assert offer(account)[0] is True


def test_start_and_the_apps_request_ask_for_it_and_nothing_else_does():
    from aiogram.types import Message
    def message(**values):
        return Message(message_id=1, date=0, chat={'id': 1, 'type': 'private'}, **values)
    assert keyboard.asked(message(text='/start')) and keyboard.asked(message(text='/start ref_abc'))
    assert keyboard.asked(message(web_app_data={'data': keyboard.ASK, 'button_text': 'DOC Master mini-app'}))
    assert not keyboard.asked(message(web_app_data={'data': 'other', 'button_text': 'x'}))
    assert not keyboard.asked(message(text='/menu')) and not keyboard.asked(message(text='start'))
