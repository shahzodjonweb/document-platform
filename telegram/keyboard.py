"""The one button kept below the message field: «DOC Master mini-app», which opens the web app inside Telegram.

The owner's (2026-11-28): one button under the field, as other bots have, not the menu
button beside it, which with its words took the field's room on a phone.

It is a reply-keyboard button, and Telegram opens an app from a keyboard with no launch
data, so the button's address carries a signed sign-in (apps.core.identity.keyboard_token)
that the app trades for a session (POST /auth/telegram/keyboard). A keyboard stays in the
chat until the bot sends another, so the bot sends it at /start, once to every chat that
has not had it, again before its sign-in ages out (REFRESH_AFTER), and when the app asks
for a fresh one (Telegram.WebApp.sendData(ASK): its sign-in no longer works).
"""
import logging
from datetime import timedelta

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo
from asgiref.sync import sync_to_async
from django.utils import timezone

from .ux_copy import UX

log = logging.getLogger(__name__)

REFRESH_AFTER = timedelta(days=150)
# What the app sends the bot for a fresh button.
ASK = 'keyboard'


def markup(account, cfg):
    from apps.core.identity import keyboard_token
    from operations.integrations import MENU_BUTTON_TEXT, app_launch_url
    url = app_launch_url(keyboard_token(account), cfg)
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=MENU_BUTTON_TEXT, web_app=WebAppInfo(url=url))]],
        resize_keyboard=True,
        is_persistent=True,
    )


# What a look at the chat finds: send it, it has a fresh one, or not yet (no language chosen).
DUE, FRESH, WAITING = 'due', 'fresh', 'waiting'


def due(telegram_user_id, force=False):
    """Whether the chat should be sent its keyboard: one read, on every update the bot answers."""
    from apps.core.models import BotConversation
    row = BotConversation.objects.filter(pk=telegram_user_id).values('keyboard_sent_at', 'language_selected_at').first()
    if row is None or not row['language_selected_at']:
        return WAITING
    sent = row['keyboard_sent_at']
    return DUE if force or not sent or sent <= timezone.now() - REFRESH_AFTER else FRESH


def claim(telegram_user_id, force=False):
    """The chat's account, marked as sent its keyboard now; None when the chat has a fresh one,
    has not chosen its language yet, or has no account. Two updates at once claim it once."""
    from apps.core.models import Account, BotConversation
    conversation = BotConversation.objects.filter(pk=telegram_user_id).first()
    if not conversation or not conversation.language_selected_at:
        return None
    sent = conversation.keyboard_sent_at
    if not force and sent and sent > timezone.now() - REFRESH_AFTER:
        return None
    account = Account.objects.filter(telegram_user_id=telegram_user_id, deletion_requested_at__isnull=True).first()
    if not account:
        return None
    if not BotConversation.objects.filter(pk=telegram_user_id, keyboard_sent_at=sent).update(keyboard_sent_at=timezone.now()):
        return None
    return account, sent


def unclaim(telegram_user_id, sent):
    from apps.core.models import BotConversation
    BotConversation.objects.filter(pk=telegram_user_id).update(keyboard_sent_at=sent)


async def offer(bot, telegram_user_id, force=False):
    """Send the chat its keyboard if it is due: True when sent, else what `due` found (falsy only when sent elsewhere)."""
    from operations.integrations import mini_app_ready, telegram_config
    state = await sync_to_async(due)(telegram_user_id, force)
    if state != DUE:
        return state
    cfg = await sync_to_async(telegram_config)()
    if not mini_app_ready(cfg):
        return False
    claimed = await sync_to_async(claim)(telegram_user_id, force)
    if not claimed:
        return False
    account, sent = claimed
    try:
        reply = await sync_to_async(markup)(account, cfg)
        locale = account.locale if account.locale in UX else 'en'
        await bot.send_message(chat_id=telegram_user_id, text=UX[locale]['app_keyboard'], reply_markup=reply)
    except Exception:
        await sync_to_async(unclaim)(telegram_user_id, sent)
        raise
    return True


def asked(event):
    """/start, or the app asking for a fresh button: sent again even if the chat has one."""
    if not isinstance(event, Message):
        return False
    if event.web_app_data and event.web_app_data.data == ASK:
        return True
    return (event.text or '').split(maxsplit=1)[:1] == ['/start']


async def safe_offer(bot, telegram_user_id, force=False):
    try:
        return await offer(bot, telegram_user_id, force)
    except Exception:
        log.warning('The chat keyboard could not be sent', exc_info=True)
        return False


class Keyboard(BaseMiddleware):
    """In a private chat, the keyboard if it is due, just before the bot's answer: the button itself
    sits below the field whatever comes after, and the answer stays the last message. Choosing the
    language never reaches a handler (onboarding.LanguageGate): the bot's on_ready offers it there."""

    async def __call__(self, handler, event, data):
        user = getattr(event, 'from_user', None)
        chat = event.chat if isinstance(event, Message) else (
            event.message.chat if isinstance(event, CallbackQuery) and event.message else None)
        if user and not user.is_bot and chat and chat.type == 'private' and chat.id == user.id:
            await safe_offer(event.bot, user.id, asked(event))
        return await handler(event, data)


def install(dp):
    dp.message.middleware(Keyboard())
    dp.callback_query.middleware(Keyboard())

    @dp.message(lambda message: bool(message.web_app_data))
    async def app_asked(message):
        """The app's request (Keyboard sends the button); any other data from it is not ours to read."""
