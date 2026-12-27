"""The bot asks how a service did, once a task's files are in the chat (apps/core/ratings.py).

One message after the files: the service's name and five buttons, 1⭐ to 5⭐.
A tap is answered before anything else sees it (`RatingTaps`, installed beside
the post taps, before the language choice and the anti-bot check), and the
message becomes the answer in place: the stars given, thanks, and below five
stars the question what to improve, which the next text message answers
(state `rating_comment`, read by the bot's text handler through
`comment_text`). A chat in the middle of another question is not taken over:
it gets a button to write the comment instead.
"""
import html
import logging

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from asgiref.sync import sync_to_async
from django.utils import timezone

from apps.core import ratings

from .ux_copy import TOOL_NAMES

logger = logging.getLogger(__name__)

PREFIX = 'rate:'
STATE = 'rating_comment'

COPY = {
    'en': {
        'ask': 'How do you like the result? Tap a star: 1 — poor, 5 — excellent.',
        'yours': 'Your rating:',
        'glad': 'Thank you! Glad it helped 🙌',
        'thanks': 'Thank you for your rating!',
        'what': 'Thank you! What should we improve? Write it in one message — we read every one.',
        'say': '✍️ Write what we should improve in one message.',
        'say_button': '✍️ Tell us what to improve',
        'skip': 'Skip',
        'toast': 'Thanks!',
        'comment_thanks': '✅ Thank you! We got your comment.',
    },
    'uz': {
        'ask': 'Natija sizga yoqdimi? Yulduzchani bosing: 1 — yomon, 5 — juda yaxshi.',
        'yours': 'Bahoyingiz:',
        'glad': 'Rahmat! Foydasi tekkanidan xursandmiz 🙌',
        'thanks': 'Bahoyingiz uchun rahmat!',
        'what': 'Rahmat! Nimani yaxshilashimiz kerak? Bitta xabarda yozib yuboring — har birini o‘qiymiz.',
        'say': '✍️ Nimani yaxshilashimiz kerakligini bitta xabarda yozib yuboring.',
        'say_button': '✍️ Fikr yozish',
        'skip': 'O‘tkazib yuborish',
        'toast': 'Rahmat!',
        'comment_thanks': '✅ Rahmat! Fikringiz qabul qilindi.',
    },
    'ru': {
        'ask': 'Как вам результат? Нажмите на звезду: 1 — плохо, 5 — отлично.',
        'yours': 'Ваша оценка:',
        'glad': 'Спасибо! Рады, что пригодилось 🙌',
        'thanks': 'Спасибо за оценку!',
        'what': 'Спасибо! Что нам улучшить? Напишите одним сообщением — мы читаем каждое.',
        'say': '✍️ Напишите одним сообщением, что нам улучшить.',
        'say_button': '✍️ Написать, что улучшить',
        'skip': 'Пропустить',
        'toast': 'Спасибо!',
        'comment_thanks': '✅ Спасибо! Мы получили ваш отзыв.',
    },
}


def locale_of(account):
    return account.locale if account.locale in COPY else 'en'


def service_title(rating, locale):
    """What the question calls the service: the AI category's name when there is one, else the tool's, without its emoji."""
    if rating.category:
        try:
            from apps.studio import categories
            entry = categories.get(rating.category)
            if entry is not None:
                return entry.name(locale)
        except Exception:
            pass
    label = TOOL_NAMES.get(rating.service, {}).get(locale)
    if not label:
        from apps.core.policy import FEATURES
        return FEATURES.get(rating.service, {}).get('name', rating.service)
    return label.split(' ', 1)[-1]


def heading(rating, locale):
    return f'⭐ <b>{html.escape(service_title(rating, locale))}</b>'


def question(rating):
    """The message after the files: (HTML text, the five buttons)."""
    locale = locale_of(rating.account)
    body = f'{heading(rating, locale)}\n{html.escape(COPY[locale]["ask"])}'
    row = [InlineKeyboardButton(text=f'{stars}⭐', callback_data=f'{PREFIX}{rating.id.hex}:{stars}') for stars in ratings.STARS]
    return body, InlineKeyboardMarkup(inline_keyboard=[row])


def answered(rating, follow):
    """The question once answered: the stars given, and what follows them."""
    locale = locale_of(rating.account)
    stars = f'{html.escape(COPY[locale]["yours"])} {ratings.stars_line(rating.stars)}'
    return f'{heading(rating, locale)}\n{stars}\n\n{html.escape(COPY[locale][follow])}'


def button(rating, key, action):
    locale = locale_of(rating.account)
    return InlineKeyboardButton(text=COPY[locale][key], callback_data=f'{PREFIX}{rating.id.hex}:{action}')


async def ask_after(delivery, bot):
    """After a file reached the chat: the task's question, if this was its last file and one is due. Never raises."""
    rating = None
    try:
        rating = await sync_to_async(ratings.claim_prompt)(delivery.artifact.job_id)
        if rating is None:
            return
        body, markup = question(rating)
        response = await bot.send_message(rating.account.telegram_user_id, body, parse_mode='HTML', reply_markup=markup)
        await sync_to_async(ratings.prompt_sent)(rating.id, response.message_id)
    except Exception:
        logger.exception('The rating question after delivery %s could not be sent', delivery.id)
        if rating is not None:
            try:
                await sync_to_async(ratings.prompt_failed)(rating.id)
            except Exception:
                pass


def _rate(rating, stars):
    return ratings.rate(rating.account, rating.job_id, stars=stars, via='bot')


def take_comment(rating, force=False):
    """Make the chat's next text this rating's comment, unless the chat is in the middle of another question.

    `force`: the customer asked to write one (the button), which is theirs to choose.
    """
    from apps.core.models import BotConversation
    from .bot import set_prompt
    from .ielts import lifetime
    conversation = BotConversation.objects.filter(pk=rating.account.telegram_user_id).first()
    if conversation is None:
        return False
    free = (force or not conversation.state or conversation.state == STATE
            or conversation.updated_at < timezone.now() - lifetime(conversation.state))
    if free:
        set_prompt(rating.account, STATE, {'rating_id': str(rating.id)})
    return free


def release(rating):
    """Skip: the chat stops waiting for this rating's comment."""
    from apps.core.models import BotConversation
    BotConversation.objects.filter(pk=rating.account.telegram_user_id, state=STATE,
                                   prompt__rating_id=str(rating.id)).update(state='', prompt={}, updated_at=timezone.now())


async def _show(query, body, rows):
    if not query.message:
        return
    try:
        await query.message.edit_text(body, parse_mode='HTML', reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    except Exception:
        # An old or already changed message: the rating is kept all the same.
        logger.info('The rating message could not be changed', exc_info=True)


async def tap(query):
    from apps.core.errors import DomainError
    from .bot import sender_language, text
    identifier, _, action = (query.data or '')[len(PREFIX):].partition(':')
    rating = await sync_to_async(ratings.from_tap)(identifier, query.from_user.id)
    if rating is None:
        return await query.answer(text(sender_language(query.from_user), 'controls_expired'), show_alert=True)
    copy = COPY[locale_of(rating.account)]
    try:
        if action in {str(stars) for stars in ratings.STARS}:
            rating = await sync_to_async(_rate)(rating, int(action))
            await query.answer(copy['toast'])
            if rating.stars == 5:
                await sync_to_async(release)(rating)
                return await _show(query, answered(rating, 'glad'), [])
            if await sync_to_async(take_comment)(rating):
                return await _show(query, answered(rating, 'what'), [[button(rating, 'skip', 'skip')]])
            return await _show(query, answered(rating, 'thanks'), [[button(rating, 'say_button', 'say')]])
        if action == 'say' and rating.stars is not None:
            await query.answer()
            await sync_to_async(take_comment)(rating, True)
            return await _show(query, answered(rating, 'say'), [[button(rating, 'skip', 'skip')]])
        if action == 'skip' and rating.stars is not None:
            await query.answer()
            await sync_to_async(release)(rating)
            return await _show(query, answered(rating, 'thanks'), [])
    except DomainError:
        pass
    await query.answer(text(sender_language(query.from_user), 'controls_expired'), show_alert=True)


def save_comment(account, rating_id, value):
    """The comment the chat was waiting for: kept, and the wait ended. The rating, or None when it is gone."""
    from apps.core.errors import DomainError
    from apps.core.models import ServiceRating
    from .bot import set_prompt
    set_prompt(account)
    rating = ServiceRating.objects.filter(pk=rating_id, account=account).first() if rating_id and value else None
    if rating is None or rating.stars is None:
        return None
    try:
        return ratings.rate(account, rating.job_id, comment=value, via='bot')
    except DomainError:
        return None


async def comment_text(message, account, conversation, value):
    """A text sent while the chat waits for a rating's comment: kept. Returns the notice to show with the menu."""
    rating_id = (conversation.prompt or {}).get('rating_id', '')
    rating = await sync_to_async(save_comment)(account, rating_id, value)
    if rating is None:
        return ''
    if rating.message_id:
        # The question's Skip is answered now: the message keeps the stars, without the button.
        try:
            await message.bot.edit_message_text(answered(rating, 'thanks'), chat_id=account.telegram_user_id,
                                                message_id=rating.message_id, parse_mode='HTML',
                                                reply_markup=InlineKeyboardMarkup(inline_keyboard=[]))
        except Exception:
            logger.info('The rating message could not be changed', exc_info=True)
    return COPY[locale_of(account)]['comment_thanks']


class RatingTaps(BaseMiddleware):
    """A tap on a rating's button, answered before the language choice, the anti-bot check and the menu's catch-all."""

    async def __call__(self, handler, event, data):
        if not isinstance(event, CallbackQuery) or not (event.data or '').startswith(PREFIX):
            return await handler(event, data)
        await tap(event)


def install_rating_taps(dp):
    dp.callback_query.outer_middleware(RatingTaps())
