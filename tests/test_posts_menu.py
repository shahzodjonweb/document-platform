"""The one post at the top of the bot's main menu: put there from Admin → Posts."""
import io

import pytest
from aiogram.methods import EditMessageText, SendMessage
from PIL import Image

from apps.core import posts
from apps.core.errors import DomainError
from apps.core.models import Account, BotCallback, Post
from operations.i18n import CATALOGS
from operations.models import AuditLog
from telegram.bot import COPY
from telegram.invites import COPY as INVITES
from telegram.posts import MENU_RULE
from tests.test_bot_transport import Harness
from tests.test_operations import staff_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('bot_verification_disabled')]
GREETING = f'<b>👋 DocMaster</b>\n{COPY["en"]["home_body"]}'


def png():
    out = io.BytesIO()
    Image.new('RGB', (60, 40), 'orange').save(out, 'PNG')
    return out.getvalue()


def reader(uid=42, **fields):
    return Account.objects.create(telegram_user_id=uid, display_name=f'Reader {uid}', **fields)


def menus(harness):
    return [call for call in harness.session.calls if isinstance(call, (SendMessage, EditMessageText))
            and call.text.endswith(GREETING.split('\n')[1])]


def open_menu(uid=42):
    harness = Harness()
    harness.command('/menu', uid=uid)
    return harness, menus(harness)[-1]


def test_only_one_post_is_in_the_menu_and_a_new_one_takes_its_place():
    first = posts.create(None, text='First', audience_kind='everyone')
    second = posts.create(None, text='Second', audience_kind='everyone')
    assert posts.show_in_menu(first.pk) == (first, None)
    shown, replaced = posts.show_in_menu(second.pk)
    assert shown.pk == second.pk and replaced.pk == first.pk
    assert list(Post.objects.filter(in_menu=True).values_list('pk', flat=True)) == [second.pk]
    shown, replaced = posts.show_in_menu(second.pk)
    assert replaced is None, 'twice is still once'
    assert posts.hide_from_menu(second.pk) is True and posts.hide_from_menu(second.pk) is False
    assert not Post.objects.filter(in_menu=True).exists()


def test_a_post_too_long_for_the_menu_is_refused():
    post = posts.create(None, text='x' * (posts.MENU_TEXT_LIMIT + 1), audience_kind='everyone')
    with pytest.raises(DomainError) as error:
        posts.show_in_menu(post.pk)
    assert error.value.code == 'post_menu_too_long'
    assert not Post.objects.filter(in_menu=True).exists()


def test_the_menu_post_is_shown_only_to_its_audience():
    free, plus = reader(42, username='free_one'), reader(43, username='plus_one')
    post = posts.create(None, text='Upgrade!', audience_kind='usernames', usernames='@plus_one')
    posts.show_in_menu(post.pk)
    assert posts.menu_post(free) is None and posts.menu_post(plus) == post
    Post.objects.filter(pk=post.pk).update(audience='everyone', usernames='')
    assert posts.menu_post(free) == post


def test_without_a_post_the_menu_is_as_it_was():
    reader()
    harness, menu = open_menu()
    assert menu.text == GREETING
    assert menu.link_preview_options.is_disabled


def test_the_post_sits_above_the_menu_in_the_same_message_escaped_and_above_any_notice():
    reader()
    post = posts.create(None, text='New: AI CV <b>&</b>\nTry it', audience_kind='everyone')
    posts.show_in_menu(post.pk)
    harness, menu = open_menu()
    assert menu.text == f'New: AI CV &lt;b&gt;&amp;&lt;/b&gt;\nTry it\n{MENU_RULE}\n\n{GREETING}'
    assert menu.link_preview_options.is_disabled
    first_row = menu.reply_markup.inline_keyboard[0]
    assert BotCallback.objects.get(pk=first_row[0].callback_data).action != 'invite', 'a thanks button stays out of the menu'
    # Home on another screen changes that screen into the menu, post and all.
    harness.click(harness.action('menu'))
    harness.click(harness.action('home'))
    edit = menus(harness)[-1]
    assert isinstance(edit, EditMessageText) and edit.text == menu.text
    # A notice the menu answers with comes under the post, which stays on top.
    harness.click('no-such-button')
    stale = [call for call in harness.session.calls if isinstance(call, (SendMessage, EditMessageText))][-1]
    assert stale.text.startswith(f'New: AI CV &lt;b&gt;&amp;&lt;/b&gt;\nTry it\n{MENU_RULE}\n\n')
    assert stale.text.endswith(GREETING) and COPY['en']['stale_button'].split('.')[0] in stale.text


def test_an_invite_posts_button_leads_the_menu_and_its_picture_shows_above_the_text():
    reader(locale='ru')
    post = posts.create(None, text='Пригласите друзей', audience_kind='everyone', button_action='invite', image=png())
    posts.show_in_menu(post.pk)
    harness = Harness()
    harness.command('/menu', uid=42, locale='ru')
    menu = [call for call in harness.session.calls if isinstance(call, SendMessage)][-1]
    assert menu.text.startswith(f'Пригласите друзей\n{MENU_RULE}\n\n<b>👋 DocMaster</b>')
    [button] = menu.reply_markup.inline_keyboard[0]
    assert button.text == INVITES['ru']['invite_button']
    assert BotCallback.objects.get(pk=button.callback_data).action == 'invite'
    options = menu.link_preview_options
    assert options.url == f'https://api.docmaster.live/api/v1/posts/{post.pk}/picture.jpg'
    assert options.show_above_text and options.prefer_large_media and not options.is_disabled
    Post.objects.filter(pk=post.pk).update(button_label='🎁 Get Plus free')
    harness.command('/menu', uid=42, locale='ru')
    menu = [call for call in harness.session.calls if isinstance(call, SendMessage)][-1]
    assert menu.reply_markup.inline_keyboard[0][0].text == '🎁 Get Plus free'
    harness.click(menu.reply_markup.inline_keyboard[0][0].callback_data)
    invite = [call for call in harness.session.calls if isinstance(call, (SendMessage, EditMessageText))][-1]
    assert INVITES['ru']['title'] in invite.text


def test_telegram_gets_the_picture_only_while_its_post_is_in_the_menu(client):
    post = posts.create(None, text='With a picture', audience_kind='everyone', image=png())
    plain = posts.create(None, text='No picture', audience_kind='everyone')
    url = f'/api/v1/posts/{post.pk}/picture.jpg'
    assert client.get(url).status_code == 404, 'the admin keeps every other picture to itself'
    posts.show_in_menu(post.pk)
    response = client.get(url)
    assert response.status_code == 200 and response['Content-Type'] == 'image/jpeg'
    assert b''.join(response.streaming_content).startswith(b'\xff\xd8')
    assert response['Cache-Control'].startswith('public') and response['X-Content-Type-Options'] == 'nosniff'
    assert client.head(url).status_code == 200
    posts.show_in_menu(plain.pk)
    assert client.get(url).status_code == 404
    assert client.get(f'/api/v1/posts/{plain.pk}/picture.jpg').status_code == 404


def test_the_admin_puts_a_post_in_the_menu_and_takes_it_off():
    client, _ = staff_client()
    first = posts.create(None, text='First post', audience_kind='everyone')
    second = posts.create(None, text='Second post', audience_kind='free')
    t = CATALOGS['en']
    assert t['posts_menu_none'] in client.get('/ops/posts?lang=en').content.decode()
    page = client.get(f'/ops/posts/{first.pk}?lang=en').content.decode()
    assert t['post_menu_show'] in page and t['post_menu_hint'] in page
    response = client.post(f'/ops/posts/{first.pk}/menu', {'show': '1'})
    assert response.status_code == 302 and 'saved=menu_shown' in response['Location']
    response = client.post(f'/ops/posts/{second.pk}/menu', {'show': '1'})
    assert list(Post.objects.filter(in_menu=True).values_list('pk', flat=True)) == [second.pk]
    shown = AuditLog.objects.filter(action='post.menu_shown').order_by('created_at')
    assert [row.after['replaced'] for row in shown] == ['', str(first.pk)]
    listing = client.get('/ops/posts?lang=en').content.decode()
    assert t['posts_menu_current'] in listing and 'Second post' in listing and t['post_in_menu'] in listing
    page = client.get(f'/ops/posts/{first.pk}?lang=en').content.decode()
    assert t['post_menu_other'] in page and f'/ops/posts/{second.pk}' in page
    page = client.get(f'/ops/posts/{second.pk}?lang=en').content.decode()
    assert t['post_menu_hide'] in page and t['post_menu_on'] in page
    response = client.post(f'/ops/posts/{second.pk}/menu', {'show': '0'})
    assert 'saved=menu_hidden' in response['Location'] and not Post.objects.filter(in_menu=True).exists()
    assert AuditLog.objects.filter(action='post.menu_hidden', target=str(second.pk)).count() == 1
    too_long = posts.create(None, text='y' * 1100, audience_kind='everyone')
    response = client.post(f'/ops/posts/{too_long.pk}/menu', {'show': '1'})
    assert 'error=post_menu_too_long' in response['Location'] and not Post.objects.filter(in_menu=True).exists()
    assert t['post_error_menu_too_long'] in client.get(response['Location']).content.decode()


@pytest.mark.parametrize('role', ['Analyst', 'Support', 'Operations', 'Finance', 'Content manager'])
def test_only_administrators_change_the_menu_post(role):
    client, _ = staff_client(role)
    post = posts.create(None, text='Hello', audience_kind='everyone')
    assert client.post(f'/ops/posts/{post.pk}/menu', {'show': '1'}).status_code == 403
    assert not Post.objects.filter(in_menu=True).exists()


def test_the_menu_action_needs_the_csrf_token():
    client, _ = staff_client(csrf=True)
    post = posts.create(None, text='Hello', audience_kind='everyone')
    assert client.post(f'/ops/posts/{post.pk}/menu', {'show': '1'}).status_code == 403
    assert not Post.objects.filter(in_menu=True).exists()
