"""The web app opened inside Telegram (the Mini App): always on, opened from the button below the message field
(tests/test_bot_keyboard.py) and the bot's Open app buttons, Telegram's Menu kept for the commands, and the
download link Telegram fetches a result with."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from django.core import signing
from django.utils import timezone

from apps.core.models import Artifact
from operations.models import IntegrationConfig
from apps.core.services import execute_job, submit_job
from apps.core.views import LINK_SALT
from operations.integrations import MENU_BUTTON_TEXT, mini_app_ready, menu_button, save_config, telegram_config
from tests.test_platform import account, login_client, quote, upload

pytestmark = pytest.mark.django_db

HTTPS = 'https://docmaster.example/uz/app'
MENU = {'type': 'commands'}


def address(url=HTTPS, **extra):
    save_config('telegram', {'token': '', 'username': 'fixture_bot', 'webapp_url': url, **extra})


def test_the_app_is_always_on_and_no_switch_is_kept_or_read():
    """Customers use the bot and the app side by side: there is nothing for the owner to turn on or off."""
    address()
    assert MENU_BUTTON_TEXT == 'DOC Master mini-app'
    assert mini_app_ready() and 'mini_app' not in telegram_config()
    # An older page or a script that still sends the box changes nothing, and a stored switch is dropped.
    address(mini_app='false')
    assert mini_app_ready()
    IntegrationConfig.objects.filter(pk='telegram').update(configuration={'username': 'fixture_bot', 'webapp_url': HTTPS,
                                                                          'mini_app': False})
    assert mini_app_ready()
    address()
    assert 'mini_app' not in IntegrationConfig.objects.get(pk='telegram').configuration


def test_the_menu_button_is_telegrams_menu_and_the_app_needs_an_https_address(settings):
    """The app's button is below the message field (the owner's, 2026-11-28): an app button beside it, with its
    words, took the field's room on a phone."""
    address()
    assert menu_button() == MENU
    settings.DEBUG = True
    address('http://localhost:3000/en/app')
    # Telegram refuses a web_app button that is not https.
    assert not mini_app_ready() and menu_button() == MENU


# Async code reads the database from another thread: SQLite needs real transactions.
@pytest.mark.django_db(transaction=True)
def test_the_bot_puts_telegrams_menu_back_when_it_starts(settings):
    """Chats that had the app's menu button get the command list back at the bot's next start."""
    from telegram.commands import install_commands
    address()
    bot = Mock(set_my_commands=AsyncMock(), set_chat_menu_button=AsyncMock())
    asyncio.run(install_commands(bot))
    assert bot.set_chat_menu_button.await_args.kwargs['menu_button'].type == 'commands'


def test_saving_the_card_has_nothing_to_tell_telegram_and_says_where_the_button_is(settings, monkeypatch):
    from tests.test_operations import staff_client
    settings.DEBUG = True
    monkeypatch.delenv('INTEGRATION_ENCRYPTION_KEY', raising=False)
    calls = []
    monkeypatch.setattr('operations.integration_views.apply_menu_button', lambda: calls.append(menu_button()) or True)
    client, _ = staff_client()
    form = {'integration': 'telegram', 'action': 'save', 'token': '', 'username': 'fixture_bot', 'webapp_url': HTTPS,
            'reason': 'The address customers open the app at'}
    assert client.post('/ops/integrations', form).status_code == 302
    moved = 'https://docmaster.example/ru/app'
    assert client.post('/ops/integrations', {**form, 'webapp_url': moved}).status_code == 302
    assert calls == [], 'the menu is the command list at any address: Telegram is not asked'
    # The card offers no switch: it says where the button is.
    page = client.get('/ops/integrations').content.decode()
    assert 'name="mini_app"' not in page and 'DOC Master mini-app' in page and 'below the message field' in page


# Async code reads the database from another thread: SQLite needs real transactions.
@pytest.mark.django_db(transaction=True)
def test_open_buttons_open_the_app_inside_telegram_in_a_private_chat_at_an_https_address(settings):
    from telegram.bot import open_button
    customer = SimpleNamespace(locale='ru')
    private, group = SimpleNamespace(chat_id=4242), SimpleNamespace(chat_id=-100500)
    address()
    on = asyncio.run(open_button(private, customer, 'tools', 'web_tools'))
    assert on.url is None and on.web_app.url == 'https://docmaster.example/ru/app/tools'
    assert on.text == '📱 Больше инструментов в приложении'
    # Telegram takes web_app buttons in private chats only.
    assert asyncio.run(open_button(group, customer)).url == 'https://docmaster.example/ru/app'
    # A local http address is no Mini App: the browser link, as before.
    settings.DEBUG = True
    address('http://localhost:3000/en/app')
    local = asyncio.run(open_button(private, customer))
    assert local.web_app is None and local.url == 'http://localhost:3000/ru/app' and local.text == '🌐 Открыть сайт'


def result_of(owner):
    job, _ = submit_job(owner, quote(owner, upload(owner)).id, 'mini-app-link-key')
    execute_job(job.id)
    return Artifact.objects.get(job=job)


def test_a_download_link_serves_one_result_without_the_session_for_five_minutes():
    owner = account()
    artifact = result_of(owner)
    answer = login_client(owner).post(f'/api/v1/artifacts/{artifact.id}/link', {}, content_type='application/json')
    assert answer.status_code == 200
    link = answer.json()
    assert link['expires_in'] == 300 and link['name'] == artifact.file.name
    assert link['url'].startswith(f'/api/v1/artifacts/{artifact.id}/download?link=')
    from django.test import Client
    anonymous = Client()
    response = anonymous.get(link['url'])
    assert response.status_code == 200 and response['Content-Disposition'].startswith('attachment')
    # Telegram Web fetches it from its own page; a download with the session needs no such header.
    assert response['Access-Control-Allow-Origin'] == 'https://web.telegram.org'
    assert 'Access-Control-Allow-Origin' not in login_client(owner).get(link['url'].split('?')[0])
    # The link alone, for nothing else: another result, a changed token, no token.
    other = result_of(account(43))
    token = link['url'].split('link=')[1]
    assert anonymous.get(f'/api/v1/artifacts/{other.id}/download?link={token}').status_code == 401
    assert anonymous.get(link['url'] + 'x').status_code == 401
    assert anonymous.get(f'/api/v1/artifacts/{artifact.id}/download').status_code == 401


def test_a_download_link_stops_when_old_or_when_the_account_signs_out_everywhere(monkeypatch):
    owner = account()
    artifact = result_of(owner)
    url = login_client(owner).post(f'/api/v1/artifacts/{artifact.id}/link', {}, content_type='application/json').json()['url']
    from django.test import Client
    later = timezone.now().timestamp() + 301
    monkeypatch.setattr(signing.time, 'time', lambda: later)
    assert Client().get(url).status_code == 401
    monkeypatch.undo()
    owner.auth_version += 1
    owner.save(update_fields=['auth_version'])
    assert Client().get(url).status_code == 401


def test_no_link_for_someone_elses_result_or_a_file_that_is_gone():
    owner = account()
    artifact = result_of(owner)
    stranger = login_client(account(44))
    assert stranger.post(f'/api/v1/artifacts/{artifact.id}/link', {}, content_type='application/json').status_code == 404
    artifact.file.expires_at = timezone.now() - timedelta(minutes=1)
    artifact.file.save(update_fields=['expires_at'])
    answer = login_client(owner).post(f'/api/v1/artifacts/{artifact.id}/link', {}, content_type='application/json')
    assert answer.status_code == 410 and answer.json()['error']['code'] == 'file_expired'


def test_a_link_signed_with_another_salt_is_not_a_download_link():
    owner = account()
    artifact = result_of(owner)
    forged = signing.dumps({'artifact': str(artifact.id), 'account': str(owner.id), 'auth': owner.auth_version}, salt='other')
    from django.test import Client
    assert Client().get(f'/api/v1/artifacts/{artifact.id}/download?link={forged}').status_code == 401
    assert LINK_SALT != 'other'
