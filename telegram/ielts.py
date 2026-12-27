"""The IELTS section in the bot: the hub, three questions asked once, settings, checking an essay, the library, progress.

Shown only where apps.ielts says so (Admin → IELTS bank, with beta tools on):
the main menu's row, /ielts and a t.me/<bot>?start=ielts link open it, and
nothing of it is drawn otherwise; its old buttons then open the main menu.

Its buttons are BotCallback tokens whose action starts with `ielts_`, handled
here (register) before the bot's general handler. What the student is asked
to send next is the chat's state (BotConversation):

  ielts_question  their own question: typed, or a photo of it
  ielts_essay     the answer: text, photos (an album of up to 4), a scan, .docx, .pdf or .txt
  ielts_read      pages being read to text by the reader (apps/ielts/reads.py)
  ielts_confirm   the text read, on screen to check or send back corrected
  ielts_review    the check's review, on screen until ✅ Check is tapped

The state's prompt holds ids — the task, the bank item's slug, the read, the
attempt — and a question the student wrote sealed (apps.studio.domain.pack):
an essay and its question are never kept in the clear (ielts-plan §9).
The essay's text is quoted into an IeltsAttempt, encrypted, the moment it is
sent; the review shows its word count and what the check uses before anything
is counted. The report comes as the job's file, through the bot's delivery
(telegram/delivery.py), with its bands in the caption and the buttons here.
"""
import asyncio
import base64
import html
import io
import logging
import time
from datetime import datetime, timedelta

from aiogram import F
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from asgiref.sync import sync_to_async
from django.utils import timezone

from apps.core.errors import DomainError
from apps.core.models import BotCallback, BotConversation

from .ielts_copy import COPY

logger = logging.getLogger(__name__)

STATES = ('ielts_question', 'ielts_essay', 'ielts_read', 'ielts_confirm', 'ielts_review')
# How long a question stays open. The bot's other questions close after 30
# minutes (bot.QUESTION_LIFETIME), but a timed Task 2 alone is 40 minutes of
# writing before the answer is sent: these wait an afternoon.
LIFETIME = timedelta(hours=4)
# The kinds of file an essay or its question may come as (apps/core/services IELTS_SUFFIXES).
FILE_KINDS = ('pdf', 'png', 'jpg', 'jpeg', 'webp', 'docx', 'txt')
# The onboarding questions, in order, and the profile field each answers.
STEPS = ('module', 'target', 'window')
FIELDS = {'module': 'module', 'target': 'target_band', 'window': 'exam_window', 'language': 'feedback_language'}
CHOICES = {
    'module': ('academic', 'general'),
    'target': ('5.0', '5.5', '6.0', '6.5', '7.0', '7.5', '8.0', '8.5'),
    'window': ('month', 'quarter', 'later', 'unbooked'),
    'language': ('', 'en', 'uz', 'ru'),
}
# Items on one page of the library.
PAGE = 5
# Slugs "Another question" keeps from coming back at once.
SEEN = 10
# Telegram sends a text longer than 4096 characters as two messages, cut
# somewhere in its second half, at the same moment. Only a text sent within
# SPLIT_GAP of a message at least SPLIT_CHARS long is the rest of that one:
# anything later, or after a short one, is a new version or a remark.
SPLIT_CHARS = 2000
SPLIT_GAP = timedelta(seconds=10)
# A read's wait: looked at every READ_POLL seconds, given up after READ_WAIT
# (the waiting message then offers 🔄 Check again, as it does after a restart).
READ_POLL = 2
READ_WAIT = 180
# Characters of read text in one message: Telegram takes 4096, and the text is
# HTML-escaped inside <pre>.
CHUNK = 3000
_waits = set()
# Buttons whose screen stays when what they ask is refused: the review and its ✅, the text read, the item, the question.
KEEP_SCREEN = ('ielts_check', 'ielts_confirm', 'ielts_retry', 'ielts_file', 'ielts_use', 'ielts_again')


def lifetime(state):
    """How long the chat waits in this state (the bot's other questions: QUESTION_LIFETIME)."""
    from .bot import QUESTION_LIFETIME
    return LIFETIME if state in STATES else QUESTION_LIFETIME


# --------------------------------------------------------------------- words and buttons


def say(account, key):
    return COPY.get(account.locale, COPY['en'])[key]


def esc(value):
    return html.escape(str(value or ''))


async def button(account, label, action, payload=None):
    from .bot import callback
    return InlineKeyboardButton(text=say(account, label), callback_data=await callback(account, action, payload))


async def home_button(account):
    from .bot import button as bot_button
    return await bot_button(account, 'home', 'home')


async def menu_rows(account):
    return [[await button(account, 'menu', 'ielts_hub')], [await home_button(account)]]


async def show(message, body, rows, edit=False):
    """This screen in place of the one tapped, or a new message when that one cannot be changed (a file, a photo, gone)."""
    markup = InlineKeyboardMarkup(inline_keyboard=rows)
    if edit:
        try:
            return await message.edit_text(body, parse_mode='HTML', reply_markup=markup)
        except Exception as exc:
            if 'message is not modified' in str(exc):
                return None
    return await message.answer(body, parse_mode='HTML', reply_markup=markup)


async def fail(message, account, exc, edit=True):
    """A refusal as this section says it: the channels to join, a used-up week with the plans, else why, with the IELTS menu.

    In place of the screen tapped, or under it (`edit` False) when that screen is still needed.
    """
    from apps.core.allowance import LIMIT_CODES
    from .bot import FROM_LIMIT, button as bot_button, own_message, text
    from .errors import bot_error
    edit = edit and own_message(message)
    if exc.code == 'channels_required':
        from .channels import show_gate
        row = await sync_to_async(conversation_of)(account)
        writing = bool(row and row.state in STATES and (row.prompt or {}).get('task'))
        return await show_gate(message, account, resume={'kind': 'ielts_essay' if writing else 'ielts_write'}, edit=edit)
    rows = await menu_rows(account)
    if exc.code in LIMIT_CODES:
        rows.insert(0, [await bot_button(account, 'plans', 'plans', FROM_LIMIT)])
    if exc.code == 'unsupported_file':
        body = say(account, 'file_kinds')
    else:
        body = text(account, 'controls_expired') if exc.code == 'controls_expired' else bot_error(exc, account.locale, account)
    await show(message, esc(body), rows, edit)


def shown(account):
    """Whether this account sees the IELTS section now."""
    from django.conf import settings
    from apps.ielts import access
    return bool(account is not None and settings.ENABLE_BETA_TOOLS and access.available(account))


def seal(text):
    from apps.studio.domain import pack
    return base64.b64encode(pack({'text': text})).decode()


def unseal(value):
    from apps.studio.domain import unpack
    return unpack(base64.b64decode(value))['text']


def set_state(account, state='', prompt=None):
    from .bot import set_prompt
    set_prompt(account, state, prompt)


def conversation_of(account):
    return BotConversation.objects.filter(pk=account.telegram_user_id).first()


def base(prompt):
    """What a question carries from step to step: the task, the question, the attempt it improves on."""
    return {key: prompt[key] for key in ('task', 'item', 'question', 'previous') if prompt.get(key)}


def task_label(account, task):
    return say(account, f'task_{task}')


def rules_line(account, task):
    from apps.ielts.features import TASKS
    spec = TASKS[task]
    return say(account, 'task_rules').format(task=task_label(account, task), minutes=spec['minutes'], words=spec['min_words'])


# --------------------------------------------------------------------- the hub


def profile_line(account):
    from apps.ielts import bands, student
    row = student.profile_of(account)
    if row is None:
        return ''
    parts = []
    if row.module:
        parts.append(say(account, f'module_{row.module}'))
    if row.target_band is not None:
        parts.append(say(account, 'target_line').format(band=bands.text(row.target_band)))
    if row.exam_window:
        parts.append(say(account, f'exam_{row.exam_window}'))
    return ' · '.join(parts)


def week_line(account):
    """This week's AI documents on a plan that counts them, else ''."""
    from apps.core.policy import usage_snapshot
    from .bot import text
    week = usage_snapshot(account)['ai_documents']
    return text(account, 'ai_week_used').format(used=week['used'], limit=week['limit']) if week['limit'] is not None else ''


def onboarded(account):
    from apps.ielts import student
    row = student.profile_of(account)
    return bool(row and row.onboarded_at)


async def hub(message, account, edit=False):
    await sync_to_async(set_state)(account)
    if not await sync_to_async(onboarded)(account):
        return await onboarding(message, account, STEPS[0], edit)
    line = await sync_to_async(profile_line)(account)
    week = await sync_to_async(week_line)(account)
    body = f'<b>{say(account, "hub_title")}</b>'
    if line:
        body += f'\n{esc(line)}'
    body += f'\n\n{say(account, "hub_body")}\n\n{say(account, "hub_counts")}'
    if week:
        body += f'\n{esc(week)}'
    rows = [[await button(account, 'write', 'ielts_write')], [await button(account, 'mock', 'ielts_mock')],
            [await button(account, 'library', 'ielts_library')],
            [await button(account, 'progress', 'ielts_progress'), await button(account, 'settings', 'ielts_settings')],
            [await home_button(account)]]
    await show(message, body, rows, edit)


async def choice_rows(account, field, action, extra=None):
    """The answers to one profile question as buttons, two to four a row."""
    values = CHOICES[field]
    labels = {'module': lambda value: say(account, f'module_{value}'),
              'target': lambda value: value,
              'window': lambda value: say(account, f'window_{value}'),
              'language': lambda value: say(account, f'language_{value}' if value else 'language_same')}[field]
    buttons = []
    for value in values:
        from .bot import callback
        buttons.append(InlineKeyboardButton(text=labels(value), callback_data=await callback(
            account, action, {**(extra or {}), 'field': field, 'value': value})))
    width = 4 if field == 'target' else 2
    return [buttons[index:index + width] for index in range(0, len(buttons), width)]


async def onboarding(message, account, step, edit=False):
    index = STEPS.index(step)
    body = (say(account, 'welcome') + '\n\n' if index == 0 else '') + f'<b>{index + 1}/{len(STEPS)} · {say(account, f"ask_{step}")}</b>'
    rows = await choice_rows(account, step, 'ielts_onboard')
    rows.append([await button(account, 'skip', 'ielts_onboard', {'field': step, 'value': None})])
    await show(message, body, rows, edit)


async def answer_onboarding(message, account, payload):
    from apps.ielts import student
    step = payload.get('field')
    if step not in STEPS:
        raise DomainError('controls_expired', 409)
    value = payload.get('value')
    last = step == STEPS[-1]
    values = {FIELDS[step]: value} if value else {}
    await sync_to_async(student.save_profile)(account, **values, onboarded=last)
    if last:
        return await hub(message, account, True)
    await onboarding(message, account, STEPS[STEPS.index(step) + 1], True)


# --------------------------------------------------------------------- settings


def setting_value(account, row, field):
    from apps.ielts import bands
    value = getattr(row, FIELDS[field], None) if row else None
    if field == 'language':
        return say(account, f'language_{value}' if value else 'language_same')
    if value in (None, ''):
        return say(account, 'not_set')
    if field == 'target':
        return bands.text(value)
    return say(account, f'{"module" if field == "module" else "window"}_{value}')


async def settings_screen(message, account, edit=False):
    from apps.ielts import student
    row = await sync_to_async(student.profile_of)(account)
    lines = [f'<b>{say(account, "settings_title")}</b>', '']
    for field in ('module', 'target', 'window', 'language'):
        lines.append(f'{say(account, f"field_{field}")}: {esc(setting_value(account, row, field))}')
    rows = [[await button(account, 'field_module', 'ielts_field', {'field': 'module'}),
             await button(account, 'field_target', 'ielts_field', {'field': 'target'})],
            [await button(account, 'field_window', 'ielts_field', {'field': 'window'}),
             await button(account, 'field_language', 'ielts_field', {'field': 'language'})],
            *await menu_rows(account)]
    await show(message, '\n'.join(lines), rows, edit)


async def field_screen(message, account, field, edit=False):
    if field not in FIELDS:
        raise DomainError('controls_expired', 409)
    rows = await choice_rows(account, field, 'ielts_set')
    if field != 'language':
        rows.append([await button(account, 'clear', 'ielts_set', {'field': field, 'value': ''})])
    rows.append([await button(account, 'back', 'ielts_settings')])
    await show(message, f'<b>{say(account, f"ask_{field}")}</b>', rows, edit)


async def set_field(message, account, payload):
    from apps.ielts import student
    field = payload.get('field')
    if field not in FIELDS:
        raise DomainError('controls_expired', 409)
    await sync_to_async(student.save_profile)(account, **{FIELDS[field]: payload.get('value') or ''})
    await settings_screen(message, account, True)


# --------------------------------------------------------------------- checking an essay


async def may_write(message, account, resume, edit=False):
    """Asked before anything is written, whichever button leads there: the channels are joined (else they are shown,
    `resume` being where joining them leads, and this is False) and the week has an AI document left (else refused)."""
    from apps.core.allowance import require_ai_document
    from .channels import blocked, show_gate
    current = await blocked(account)
    if current:
        await show_gate(message, account, current, resume=resume, edit=edit)
        return False
    await sync_to_async(require_ai_document)(account)
    return True


async def resume(message, account, payload):
    """The channels are joined: back to what was being done."""
    kind = payload.get('kind')
    try:
        if kind == 'ielts_task':
            return await choose_question(message, account, known_task(payload))
        if kind == 'ielts_use':
            return await use_question(message, account, payload)
        if kind == 'ielts_again':
            return await check_again(message, account, payload.get('attempt'))
        if kind == 'ielts_essay':
            row = await sync_to_async(conversation_of)(account)
            if row and row.state in STATES and (row.prompt or {}).get('task'):
                return await ask_essay(message, account, row.prompt)
        await start_writing(message, account)
    except DomainError as exc:
        await fail(message, account, exc)


async def start_writing(message, account, edit=False):
    """Which task: asked only once the channels are joined and the week has an AI document left."""
    from apps.core import funnel
    from apps.ielts import student
    from apps.ielts.features import WRITING
    if not await may_write(message, account, {'kind': 'ielts_write'}, edit):
        return
    await sync_to_async(funnel.step)('service.chosen', account=account, feature=WRITING)
    await sync_to_async(set_state)(account)
    row = await sync_to_async(student.profile_of)(account)
    tasks = student.tasks_for(row.module if row else '')
    rows = [[await button(account, f'task_{task}', 'ielts_task', {'task': task})] for task in tasks]
    rows.extend(await menu_rows(account))
    await show(message, f'<b>{say(account, "choose_task")}</b>', rows, edit)


def known_task(payload):
    from apps.ielts.features import TASKS
    task = (payload or {}).get('task')
    if task not in TASKS:
        raise DomainError('controls_expired', 409)
    return task


async def choose_question(message, account, task, edit=False):
    if not await may_write(message, account, {'kind': 'ielts_task', 'task': task}, edit):
        return
    await sync_to_async(set_state)(account)
    body = say(account, 'choose_question').format(task=f'<b>{esc(rules_line(account, task))}</b>')
    rows = [[await button(account, 'give_question', 'ielts_question', {'task': task})],
            [await button(account, 'own_question', 'ielts_own', {'task': task})],
            [await button(account, 'back', 'ielts_write')], [await home_button(account)]]
    await show(message, body, rows, edit)


def shown_question(item):
    """The question as the student reads it on screen: a chart's own words, its picture sent above them."""
    from apps.ielts.kinds import CHART
    from apps.ielts.writing import item_question
    return item.content['question'] if item.kind == CHART else item_question(item)


async def bank_question(message, account, task, seen=(), edit=False):
    from apps.ielts import student
    item = await sync_to_async(student.random_item)(account, task, seen)
    if item is None:
        rows = [[await button(account, 'own_question', 'ielts_own', {'task': task})],
                [await button(account, 'back', 'ielts_task', {'task': task})]]
        return await show(message, say(account, 'no_questions'), rows, edit)
    body = f'<b>{esc(rules_line(account, task))}</b>\n\n{esc(shown_question(item))}'
    if item.image_key:
        # The chart above its question: a new message, so the screen comes after it.
        await send_part(message, account, item, 'picture')
        body += f'\n\n<i>{say(account, "chart_below")}</i>'
        edit = False
    seen = [*list(seen)[-(SEEN - 1):], item.slug]
    rows = [[await button(account, 'use_question', 'ielts_use', {'task': task, 'slug': item.slug})],
            [await button(account, 'another_question', 'ielts_question', {'task': task, 'seen': seen})],
            [await button(account, 'own_question', 'ielts_own', {'task': task})],
            [await button(account, 'back', 'ielts_task', {'task': task})]]
    await show(message, body, rows, edit)


def question_of(prompt):
    """The words of the question a prompt holds: the student's own, or the bank's."""
    from apps.ielts.models import IeltsItem
    if prompt.get('item'):
        item = IeltsItem.objects.filter(slug=prompt['item']).first()
        return shown_question(item) if item else ''
    return unseal(prompt['question']) if prompt.get('question') else ''


async def ask_essay(message, account, prompt, edit=False):
    """"Now send your answer", under the question itself: it is on screen for as long as the answer takes to write."""
    await sync_to_async(set_state)(account, 'ielts_essay', base(prompt))
    question = await sync_to_async(question_of)(prompt)
    body = f'{say(account, "question_label")}\n<i>{esc(question)}</i>\n\n' if question else ''
    body += say(account, 'ask_again' if prompt.get('previous') else 'ask_essay')
    body += f'\n\n<i>{esc(rules_line(account, prompt["task"]))}</i>'
    await show(message, body, await menu_rows(account), edit)


async def use_question(message, account, payload, edit=False):
    from apps.ielts import student
    task = known_task(payload)
    slug = str(payload.get('slug') or '')
    item = await sync_to_async(lambda: student.published().filter(slug=slug).first())()
    if item is None:
        raise DomainError('not_found', 404)
    if not await may_write(message, account, {'kind': 'ielts_use', 'task': task, 'slug': slug}, edit):
        return
    if payload.get('card') and item.image_key:
        # From the library, where the chart has not been shown yet: above its question, as "Give me a question" sends it.
        await send_part(message, account, item, 'picture')
        edit = False
    await ask_essay(message, account, {'task': task, 'item': slug}, edit)


async def own_question(message, account, task, edit=False):
    await sync_to_async(set_state)(account, 'ielts_question', {'task': task})
    rows = [[await button(account, 'back', 'ielts_task', {'task': task})], [await home_button(account)]]
    await show(message, say(account, 'ask_own_question'), rows, edit)


async def question_refused(message, account, task, value, edit=False):
    """A question no essay could be checked on is said at once, and asked for again. Whether it was refused."""
    from apps.ielts.features import MAX_QUESTION_CHARS, MIN_QUESTION_CHARS
    if MIN_QUESTION_CHARS <= len(value) <= MAX_QUESTION_CHARS:
        return False
    await sync_to_async(set_state)(account, 'ielts_question', {'task': task})
    why = say(account, 'question_short' if len(value) < MIN_QUESTION_CHARS else 'question_long').format(most=MAX_QUESTION_CHARS)
    await show(message, f'{why}\n\n{say(account, "ask_own_question")}', await menu_rows(account), edit)
    return True


async def question_text(message, account, prompt, value):
    if not await question_refused(message, account, prompt['task'], value):
        await ask_essay(message, account, {'task': prompt['task'], 'question': seal(value)})


def quote_request(prompt, **extra):
    data = {'task': prompt['task'], **extra}
    if prompt.get('item'):
        data['item_slug'] = prompt['item']
    elif prompt.get('question'):
        data['question_text'] = unseal(prompt['question'])
    if prompt.get('previous'):
        data['previous_attempt_id'] = prompt['previous']
    return data


def quote_essay(account, prompt, **extra):
    from apps.core.views import account_limit
    from apps.ielts import writing
    from apps.ielts.views import QUOTES_PER_MINUTE
    account_limit(account, 'ielts_quotes', QUOTES_PER_MINUTE)
    return writing.quote(account, quote_request(prompt, **extra))


async def review(message, account, prompt, quoted, edit=False, sent=None):
    """What the check will be, before anything is counted: its words, a length warning, the AI document it uses.

    `sent` is the message the essay's last words came in: (when, how long), kept for the rest of a split one.
    """
    from apps.ielts.features import TASKS
    from apps.ielts.writing import CRITERION_NAMES
    quote, attempt, warnings = quoted
    spec = TASKS[attempt.task]
    split = {'at': sent[0].isoformat(), 'size': sent[1]} if sent else {}
    await sync_to_async(set_state)(account, 'ielts_review', {**base(prompt), 'attempt': str(attempt.pk), **split})
    label = task_label(account, attempt.task)
    lines = [f'<b>{esc(say(account, "review_title").format(task=label))}</b>', '',
             esc(say(account, 'review_words').format(words=attempt.words, task=label, minimum=spec['min_words']))]
    if 'under_length' in warnings:
        lines += ['', esc(say(account, 'review_short').format(minimum=spec['min_words'],
                                                              criterion=CRITERION_NAMES[spec['criterion']]))]
    if attempt.previous_id:
        lines += ['', say(account, 'review_again')]
    lines += ['', say(account, 'review_counts')]
    week = await sync_to_async(week_line)(account)
    if week:
        lines.append(esc(week))
    lines += ['', say(account, 'review_time')]
    rows = [[await button(account, 'check_button', 'ielts_check', {'quote': str(quote.pk)})], *await menu_rows(account)]
    await show(message, '\n'.join(lines), rows, edit)


async def essay_text(message, account, conversation, value):
    """Text sent as the essay; in a review just drawn, the rest of one Telegram split in two."""
    from apps.ielts import writing
    prompt = conversation.prompt or {}
    if 'task' not in prompt:
        raise DomainError('controls_expired', 409)
    sent = (message.date or timezone.now(), len(value))
    if conversation.state == 'ielts_review' and prompt.get('attempt'):
        before_at = datetime.fromisoformat(prompt['at']) if prompt.get('at') else None
        if before_at and prompt.get('size', 0) >= SPLIT_CHARS and sent[0] - before_at <= SPLIT_GAP:
            def joined():
                from apps.ielts.models import IeltsAttempt
                from apps.studio.domain import unpack
                attempt = IeltsAttempt.objects.filter(pk=prompt['attempt'], account=account, status='quoted').first()
                if attempt is None:
                    return None
                before = unpack(attempt.encrypted_input)['essay']
                gap = '\n' if before.rstrip()[-1:] in '.!?:"\'”)' else ' '
                return writing.requote(account, attempt.pk, essay=before.rstrip() + gap + value)
            quoted = await sync_to_async(joined)()
            if quoted is not None:
                return await review(message, account, prompt, quoted, sent=sent)
    quoted = await sync_to_async(quote_essay)(account, prompt, essay_text=value)
    await review(message, account, prompt, quoted, sent=sent)


async def run_check(message, account, quote_id):
    """✅ Check tapped: the job, whose report comes as a file. A quote that ran out is quoted again, shown again."""
    from apps.core.services import submit_job
    from apps.ielts import writing

    def submit():
        from django.conf import settings
        from apps.core.models import Quote
        from apps.core.services import execute_job
        try:
            job, created = submit_job(account, quote_id, f'bot:quote:{quote_id}', 'bot')
            # A local run (the simulator, tests) does the job now, as the rest of the bot does.
            if settings.LOCAL_SYNC_JOBS and created:
                job = execute_job(job.id)
            return job, None
        except DomainError as exc:
            if exc.code != 'quote_expired':
                raise
            quote = Quote.objects.filter(pk=quote_id, account=account).first()
            attempt_id = (quote.parameters or {}).get('ielts_attempt_id') if quote else None
            if not attempt_id:
                raise
            return None, writing.requote(account, attempt_id)
    job, quoted = await sync_to_async(submit)()
    if quoted is not None:
        prompt = await sync_to_async(prompt_of)(account, quoted[1].pk)
        return await review(message, account, prompt, quoted, True)
    await sync_to_async(set_state)(account)
    rows = [[await button(account, 'status_button', 'job', {'job_id': str(job.id)})], *await menu_rows(account)]
    await show(message, say(account, 'checking'), rows, True)


def prompt_of(account, attempt_id):
    """What the chat keeps for another essay on an attempt's question: a checked one is what the next is compared with."""
    from apps.ielts.models import IeltsAttempt
    from apps.studio.domain import unpack
    row = IeltsAttempt.objects.select_related('item').filter(pk=str(attempt_id), account=account).first()
    if row is None:
        raise DomainError('not_found', 404)
    prompt = {'task': row.task}
    if row.item_id and row.item and row.item.status == 'published':
        prompt['item'] = row.item.slug
    else:
        prompt['question'] = seal(unpack(row.encrypted_input)['question'])
    previous = row.pk if row.status == 'done' else row.previous_id
    if previous:
        prompt['previous'] = str(previous)
    return prompt


async def check_again(message, account, attempt_id, edit=False):
    """A new version for the same question (under a report)."""
    prompt = await sync_to_async(prompt_of)(account, attempt_id)
    if await may_write(message, account, {'kind': 'ielts_again', 'attempt': str(attempt_id)}, edit):
        await ask_essay(message, account, prompt, edit)


async def retry_failed(message, account, job_id):
    """🔁 under a failed check's notice: the same essay quoted again, its review shown (nothing runs before ✅).
    Under a failed mock's notice: the mock marked once more (a weekly AI document again), then its screen."""
    from apps.ielts import mocks, writing

    def marked_again():
        # Found by what the job was for: the mock has another job once it is marked again (a second tap shows its screen).
        from apps.core.models import Job
        from apps.ielts.models import IeltsMock
        job = Job.objects.filter(pk=str(job_id), account=account).first()
        mock_id = (job.parameters or {}).get('ielts_mock_id') if job else None
        if not mock_id:
            return False
        mock = IeltsMock.objects.filter(pk=mock_id, account=account).first()
        mock = mocks.refresh(mock) if mock else None
        if mock is None:
            raise DomainError('not_found', 404)
        if mock.status == 'failed':
            mocks.again(mock)
        return True
    if await sync_to_async(marked_again)():
        return await mock_screen(message, account)

    def quoted():
        from apps.ielts.models import IeltsAttempt
        attempt = IeltsAttempt.objects.filter(job_id=str(job_id), account=account).first()
        if attempt is None:
            raise DomainError('not_found', 404)
        result = writing.requote(account, attempt.pk)
        return result, prompt_of(account, result[1].pk)
    result, prompt = await sync_to_async(quoted)()
    await review(message, account, prompt, result)


# --------------------------------------------------------------------- reading pages


async def file_in(message, bot, account, conversation, name, ext, doc):
    """A file sent while IELTS waits for one: a photo of the question, or the essay's pages or file."""
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.core.services import upload_file
    from .bot import album_shown, album_target, chat_lock
    from .workflows import record_receipt
    if ext not in FILE_KINDS:
        return await fail(message, account, DomainError('unsupported_file'))
    stream = io.BytesIO()
    try:
        await bot.download(doc, destination=stream)
    except (TelegramAPIError, OSError, TimeoutError):
        from .bot import text
        return await message.answer(text(account, 'download_error'))
    try:
        asset = await sync_to_async(upload_file)(account, SimpleUploadedFile(name, stream.getvalue()), 'bot', purpose='ielts_essay')
        await sync_to_async(record_receipt)(account, asset, message.chat.id, message.message_id)
    except DomainError as exc:
        return await fail(message, account, exc)
    group = str(getattr(message, 'media_group_id', '') or '')
    # Kept with its place in the chat: an album's files are downloaded side by side and arrive in any order.
    page = [message.message_id, str(asset.pk)]

    def gather():
        # The files of one album, gathered on the chat's state as each arrives.
        row = BotConversation.objects.select_for_update().filter(pk=account.telegram_user_id).first()
        prompt = dict(row.prompt or {})
        same = bool(group) and prompt.get('group') == group
        if same:
            # One more page of an album whose read began without it (`read_files`) is read again with it.
            prompt['files'] = [*(prompt.get('files') or prompt.get('read_files') or []), page]
        else:
            prompt['files'], prompt['group'] = [page], group
        if row.state == 'ielts_question' or (row.state == 'ielts_read' and prompt.get('purpose') == 'question'):
            prompt['purpose'] = 'question'
        else:
            prompt['purpose'] = 'essay'
        row.prompt = prompt
        row.updated_at = timezone.now()
        row.save(update_fields=['prompt', 'updated_at'])
    async with chat_lock(message.chat.id):
        from django.db import transaction
        await sync_to_async(transaction.atomic(gather))()
    target, edit = await album_target(message, bot)
    if target is None:
        return
    try:
        sent = await start_read(target, bot, account, edit, message.chat.id)
    except DomainError as exc:
        return await fail(target, account, exc)
    album_shown(message, sent)


async def start_read(target, bot, account, edit, chat_id):
    from apps.ielts import reads
    from .bot import chat_lock

    def begin():
        from apps.core.views import account_limit
        from apps.ielts.views import READS_PER_MINUTE
        account_limit(account, 'ielts_reads', READS_PER_MINUTE)
        row = conversation_of(account)
        prompt = dict(row.prompt or {})
        # In the order they were sent. (A plain id is one kept before files had a place.)
        files = sorted((entry if isinstance(entry, list) else [0, entry] for entry in prompt.pop('files', [])),
                       key=lambda entry: entry[0])
        if not files or 'task' not in prompt:
            raise DomainError('controls_expired', 409)
        read = reads.create(account, [asset_id for _, asset_id in files], prompt['purpose'])
        set_state(account, 'ielts_read', {**base(prompt), 'purpose': prompt['purpose'], 'group': prompt.get('group', ''),
                                          'read': str(read.pk), 'read_files': files})
        return reads.state(read)
    # Under the chat's lock, so a page gathered meanwhile is not written over.
    async with chat_lock(chat_id):
        state = await sync_to_async(begin)()
    if state['status'] in ('done', 'failed'):
        return await read_finished(target, account, state, edit)
    sent = await waiting(target, account, state, edit)
    screen = sent if hasattr(sent, 'message_id') else target
    if getattr(screen, 'message_id', None) and getattr(screen, 'chat', None):
        task = asyncio.create_task(wait_for_read(bot, screen.chat.id, screen.message_id, account, state['id']))
        _waits.add(task)
        task.add_done_callback(_waits.discard)
    return sent


async def waiting(message, account, state, edit, slow=False):
    if slow:
        body = say(account, 'reading_slow')
    elif state.get('ahead'):
        body = say(account, 'reading_ahead').format(ahead=state['ahead'])
    else:
        body = say(account, 'reading')
    rows = [[await button(account, 'check_again', 'ielts_read_check', {'read': state['id']})], *await menu_rows(account)]
    return await show(message, body, rows, edit)


def read_now(account, read_id):
    from apps.ielts import reads
    from apps.ielts.models import IeltsEssayRead
    row = IeltsEssayRead.objects.filter(pk=read_id, account=account).first()
    return reads.state(row) if row else None


def still_waiting(account, read_id, states=('ielts_read',)):
    row = conversation_of(account)
    return bool(row and row.state in states and (row.prompt or {}).get('read') == read_id)


async def finish_once(screen, account, state, chat_id, states=('ielts_read',)):
    """What was read, shown once, whichever sees it first: the wait, or a tap on 🔄."""
    from .bot import chat_lock
    async with chat_lock(chat_id):
        if await sync_to_async(still_waiting)(account, state['id'], states):
            await read_finished(screen, account, state, True)


async def wait_for_read(bot, chat_id, message_id, account, read_id):
    """Look at a read until it is done, and turn its waiting message into what was read. Never raises."""
    from .bot import _Screen
    screen = _Screen(bot, chat_id, message_id)
    started, ahead = time.monotonic(), None
    try:
        while True:
            await asyncio.sleep(READ_POLL)
            if not await sync_to_async(still_waiting)(account, read_id):
                return
            state = await sync_to_async(read_now)(account, read_id)
            if state is None:
                return
            if state['status'] in ('done', 'failed'):
                return await finish_once(screen, account, state, chat_id)
            if time.monotonic() - started > READ_WAIT:
                return await waiting(screen, account, state, True, slow=True)
            if state.get('ahead') != ahead:
                ahead = state.get('ahead')
                await waiting(screen, account, state, True)
    except Exception:
        logger.exception('An IELTS read could not be waited for')


async def check_read(message, account, read_id):
    """🔄 Check again on a waiting message. One the chat has moved on from is said to be so, and what the chat waits for now stays."""
    states = ('ielts_read', 'ielts_confirm')
    state = await sync_to_async(read_now)(account, read_id)
    if state is None or not await sync_to_async(still_waiting)(account, read_id, states):
        return await show(message, say(account, 'reading_replaced'), await menu_rows(account), True)
    if state['status'] in ('done', 'failed'):
        return await finish_once(message, account, state, message.chat.id, states)
    await waiting(message, account, state, True)


async def read_finished(target, account, state, edit):
    from .errors import bot_error
    row = await sync_to_async(conversation_of)(account)
    prompt = (row.prompt or {}) if row else {}
    if 'task' not in prompt:
        return await hub(target, account, edit)
    question = state['purpose'] == 'question'
    if state['status'] == 'failed':
        # Said why, and asked again: another photo, or the text typed.
        await sync_to_async(set_state)(account, 'ielts_question' if question else 'ielts_essay', base(prompt))
        body = esc(bot_error(DomainError(state.get('error') or 'reader_error'), account.locale, account))
        body += '\n\n' + say(account, 'ask_own_question' if question else 'ask_essay')
        return await show(target, body, await menu_rows(account), edit)
    if question:
        text = state['text']
        if await question_refused(target, account, prompt['task'], text, edit):
            return
        await sync_to_async(set_state)(account, 'ielts_essay', {'task': prompt['task'], 'question': seal(text)})
        body = f'{say(account, "question_read")}\n<i>{esc(text[:1500])}</i>\n\n{say(account, "ask_essay")}'
        rows = [[await button(account, 'retype_question', 'ielts_own', {'task': prompt['task']})], *await menu_rows(account)]
        return await show(target, body, rows, edit)
    await sync_to_async(set_state)(account, 'ielts_confirm', {**base(prompt), 'read': state['id'], 'group': prompt.get('group', ''),
                                                              'read_files': prompt.get('read_files', [])})
    rows = [[await button(account, 'confirm_read', 'ielts_confirm', {'read': state['id']})], *await menu_rows(account)]
    text = state['text'] or ''
    whole = f'{say(account, "read_done")}\n\n<pre>{esc(text)}</pre>'
    if len(whole) <= 4000:
        return await show(target, whole, rows, edit)
    # A long text in pieces, the buttons under the last.
    await show(target, say(account, 'read_follows'), [], edit)
    for start in range(0, len(text), CHUNK):
        await target.answer(f'<pre>{esc(text[start:start + CHUNK])}</pre>', parse_mode='HTML')
    return await show(target, say(account, 'read_done'), rows)


async def confirm_read(message, account, read_id):
    """✅ Check this text: the read, as it is, quoted."""
    row = await sync_to_async(conversation_of)(account)
    prompt = (row.prompt or {}) if row else {}
    if not row or row.state != 'ielts_confirm' or prompt.get('read') != read_id:
        raise DomainError('controls_expired', 409)
    quoted = await sync_to_async(quote_essay)(account, prompt, read_id=read_id)
    await review(message, account, prompt, quoted, True)


# --------------------------------------------------------------------- the library


SKILL_ORDER = ('reading', 'writing', 'speaking', 'vocabulary')


async def library(message, account, edit=False):
    await sync_to_async(set_state)(account)
    rows = [[await button(account, f'skill_{skill}', 'ielts_list', {'skill': skill, 'page': 1})] for skill in SKILL_ORDER]
    rows.extend(await menu_rows(account))
    await show(message, say(account, 'library_title'), rows, edit)


def page_of(account, skill, page):
    from apps.ielts import student
    row = student.profile_of(account)
    return student.library_page(skill, row.module if row else '', page, PAGE)


def item_line(account, item):
    return f'{item.title} · {say(account, "item_band").format(band=item.band)}'


async def item_list(message, account, payload, edit=False):
    from apps.ielts.kinds import SKILLS
    skill = payload.get('skill')
    if skill not in SKILLS:
        raise DomainError('controls_expired', 409)
    page = max(1, int(payload.get('page') or 1))
    items, more = await sync_to_async(page_of)(account, skill, page)
    body = f'<b>{say(account, f"skill_{skill}")}</b> · {say(account, "list_page").format(page=page)}'
    if not items:
        body = f'<b>{say(account, f"skill_{skill}")}</b>\n\n{say(account, "list_empty")}'
    from .bot import callback
    rows = []
    for index, item in enumerate(items):
        token = await callback(account, 'ielts_item', {'slug': item.slug, 'skill': skill, 'page': page, 'index': index})
        rows.append([InlineKeyboardButton(text=item_line(account, item)[:60], callback_data=token)])
    turn = []
    if page > 1:
        turn.append(InlineKeyboardButton(text='◀️', callback_data=await callback(account, 'ielts_list', {'skill': skill, 'page': page - 1})))
    if more:
        turn.append(InlineKeyboardButton(text='▶️', callback_data=await callback(account, 'ielts_list', {'skill': skill, 'page': page + 1})))
    if turn:
        rows.append(turn)
    rows.append([await button(account, 'back', 'ielts_library')])
    rows.append([await home_button(account)])
    await show(message, body, rows, edit)


async def item_card(message, account, payload, edit=False):
    from apps.ielts import student
    from apps.ielts.features import TASK_OF_KIND
    from apps.ielts.kinds import LABELS
    slug = str(payload.get('slug') or '')
    item = await sync_to_async(lambda: student.published().filter(slug=slug).first())()
    if item is None:
        raise DomainError('not_found', 404)
    module = say(account, f'module_{item.module}') if item.module in CHOICES['module'] else ''
    details = ' · '.join(part for part in (LABELS[item.kind], module, say(account, 'item_band').format(band=item.band)) if part)
    body = f'<b>{esc(item.title)}</b>\n{esc(details)}\n{esc(item.topic)}' 
    rows = [[await button(account, 'get_pdf', 'ielts_file', {'slug': slug, 'part': 'sheet'})]]
    if item.key_pdf_key:
        rows[0].append(await button(account, 'get_key', 'ielts_file', {'slug': slug, 'part': 'key'}))
    task = TASK_OF_KIND.get(item.kind)
    if task:
        rows.append([await button(account, 'check_on_item', 'ielts_use', {'task': task, 'slug': slug, 'card': True})])
    skill, page, index = payload.get('skill'), int(payload.get('page') or 1), int(payload.get('index') or 0)
    if skill:
        # The next item of the same list: the one below this, or the first of the next page.
        items, more = await sync_to_async(page_of)(account, skill, page)
        after = None
        if index + 1 < len(items):
            after = {'slug': items[index + 1].slug, 'skill': skill, 'page': page, 'index': index + 1}
        elif more:
            following, _ = await sync_to_async(page_of)(account, skill, page + 1)
            if following:
                after = {'slug': following[0].slug, 'skill': skill, 'page': page + 1, 'index': 0}
        if after:
            rows.append([await button(account, 'next_item', 'ielts_item', after)])
        rows.append([await button(account, 'back', 'ielts_list', {'skill': skill, 'page': page})])
    else:
        rows.append([await button(account, 'back', 'ielts_library')])
    rows.append([await home_button(account)])
    await show(message, body, rows, edit)


def file_bytes(item, part):
    from apps.core import storage
    key = {'sheet': item.pdf_key, 'key': item.key_pdf_key, 'picture': item.image_key}.get(part)
    if not key or not storage.exists(key):
        return None
    return storage.read_bytes(key)


def remember_file(item_id, bot_id, part, file_id):
    from django.db import transaction
    from apps.ielts.models import IeltsItem
    with transaction.atomic():
        item = IeltsItem.objects.select_for_update().filter(pk=item_id).first()
        if item is None:
            return
        known = item.telegram_file_ids if isinstance(item.telegram_file_ids, dict) else {}
        known = known if known.get('bot') == bot_id else {'bot': bot_id}
        known[part] = file_id
        IeltsItem.objects.filter(pk=item_id).update(telegram_file_ids=known)


async def send_part(message, account, item, part):
    """An item's sheet, answer key or chart: by the id Telegram gave it, else uploaded once and its id kept."""
    from apps.core.services import record_event
    from apps.ielts.features import LIBRARY
    picture = part == 'picture'
    send = message.answer_photo if picture else message.answer_document
    bot_id = message.bot.id
    known = item.telegram_file_ids if isinstance(item.telegram_file_ids, dict) else {}
    sent = None
    if known.get('bot') == bot_id and known.get(part):
        try:
            sent = await send(known[part])
        except TelegramBadRequest:
            sent = None
    if sent is None:
        payload = await sync_to_async(file_bytes)(item, part)
        if payload is None:
            return await message.answer(say(account, 'file_missing'))
        name = f'{item.slug}{"-answers" if part == "key" else ""}.{"png" if picture else "pdf"}'
        sent = await send(BufferedInputFile(payload, filename=name))
        kept = sent.photo[-1].file_id if picture and getattr(sent, 'photo', None) else getattr(getattr(sent, 'document', None), 'file_id', None)
        if kept:
            await sync_to_async(remember_file)(item.pk, bot_id, part, kept)
    if not picture:
        await sync_to_async(record_event)(account, 'ielts.library_opened', properties={'kind': item.kind, 'part': part},
                                          feature_id=LIBRARY, channel='bot')
    return sent


async def send_file(message, account, payload):
    """A library PDF, counted first as one of the week's file tasks (once a week for each file)."""
    from apps.ielts import student
    slug, part = str(payload.get('slug') or ''), payload.get('part')
    if part not in ('sheet', 'key'):
        raise DomainError('controls_expired', 409)
    item = await sync_to_async(lambda: student.published().filter(slug=slug).first())()
    if item is None:
        raise DomainError('not_found', 404)
    from apps.core import storage
    if not await sync_to_async(storage.exists)({'sheet': item.pdf_key, 'key': item.key_pdf_key}[part]):
        return await message.answer(say(account, 'file_missing'))
    await sync_to_async(student.take_file)(account, item, part, 'bot')
    await send_part(message, account, item, part)


# --------------------------------------------------------------------- mock exams


async def app_link(message, account, label, route):
    """A button opening a page of the app: the Mini App in a private chat where Telegram takes one, else the browser."""
    from apps.commerce.providers import telegram_config
    from operations.integrations import mini_app_ready
    from .bot import private_chat, web_url
    from .delivery import app_button
    url = await web_url(account, route)
    if private_chat(message) and mini_app_ready(await sync_to_async(telegram_config)()):
        return app_button(label, url)
    return InlineKeyboardButton(text=label, url=url)


HISTORY = 5


def mock_data(account):
    """(the mock being taken or None, the last mocks, whether one can start for the student's module)."""
    from apps.ielts import mocks, student
    current = mocks.open_mock(account)
    if current is not None:
        current = mocks.refresh(current)
        if current is not None and current.status not in ('reading', 'writing'):
            current = None
    past = [row for row in mocks.history(account, HISTORY + 1) if row.status in ('scoring', 'done', 'failed')][:HISTORY]
    row = student.profile_of(account)
    module = row.module if row and row.module in mocks.MODULES else ''
    ready = mocks.ready(module) if module else any(mocks.ready(value) for value in mocks.MODULES)
    return current, past, ready


def mock_line(account, row):
    from .clock import local_time
    when = local_time(account, row.created_at).strftime('%d.%m')
    if row.status == 'scoring':
        return f'{when} · {say(account, "mock_marking")}'
    if row.status == 'failed':
        return f'{when} · {say(account, "mock_failed")}'
    result = row.result or {}
    skills = [f'{name} {(result.get(skill) or {}).get("band") or say(account, "mock_not_taken")}'
              for skill, name in (('reading', 'Reading'), ('writing', 'Writing'))]
    return f'{when} · ' + ' · '.join(skills)


async def mock_screen(message, account, edit=False):
    await sync_to_async(set_state)(account)
    current, past, ready = await sync_to_async(mock_data)(account)
    body = f'<b>{say(account, "mock_title")}</b>\n\n{say(account, "mock_body")}\n\n{say(account, "mock_cost")}'
    week = await sync_to_async(week_line)(account)
    if week:
        body += f'\n{esc(week)}'
    rows = []
    if current is not None:
        body += f'\n\n{say(account, "mock_open_line")}'
        rows.append([await app_link(message, account, say(account, 'mock_continue'), f'ielts/mock/{current.pk}')])
    elif ready:
        rows.append([await app_link(message, account, say(account, 'mock_start'), 'ielts/mock')])
    else:
        body += f'\n\n{say(account, "mock_unavailable")}'
    if past:
        lines = await sync_to_async(lambda: [esc(mock_line(account, row)) for row in past])()
        body += f'\n\n{say(account, "mock_history")}\n' + '\n'.join(lines)
    rows.extend(await menu_rows(account))
    await show(message, body, rows, edit)


# --------------------------------------------------------------------- progress


def progress_body(account):
    from apps.ielts import bands, student
    from apps.ielts.report import SHORT
    from apps.ielts.features import CRITERIA, TASKS
    from .clock import local_time
    data = student.progress(account)
    title = f'<b>{say(account, "progress")}</b>'
    if not data['recent']:
        return f'{title}\n\n{say(account, "progress_empty")}', False
    lines = [title, '']

    def short(criterion, task='task2'):
        return SHORT[TASKS[task]['criterion']] if criterion == 'task' else SHORT[criterion]
    latest = data['recent'][0]
    for label, values in (('progress_latest', data['latest']), ('progress_best', data['best'])):
        scores = ' · '.join(f'{short(criterion, latest.task)} {values.get(criterion, "–")}' for criterion in CRITERIA)
        overall = bands.text(data['latest_overall'] if label == 'progress_latest' else data['best_overall'])
        lines.append(f'<b>{say(account, label)}: {overall}</b>  ({scores})')
    if data['target'] is not None:
        target = bands.text(data['target'])
        lines += ['', say(account, 'progress_reached').format(target=target) if not data['gap']
                  else say(account, 'progress_gap').format(target=target, gap=bands.text(data['gap']))]
    lines += ['', say(account, 'progress_recent')]
    for row in data['recent']:
        when = local_time(account, row.created_at).strftime('%d.%m')
        lines.append(f'{when} · {esc(task_label(account, row.task))} · <b>{bands.text(row.overall)}</b>')
    return '\n'.join(lines), True


async def progress(message, account, edit=False):
    await sync_to_async(set_state)(account)
    body, any_checks = await sync_to_async(progress_body)(account)
    rows = []
    if any_checks:
        rows.append([await button(account, 'write', 'ielts_write')])
    from apps.ielts import student
    if await sync_to_async(student.has_history)(account):
        rows.append([await button(account, 'forget_button', 'ielts_forget')])
    rows.extend(await menu_rows(account))
    await show(message, body, rows, edit)


async def forget_question(message, account):
    rows = [[await button(account, 'forget_yes', 'ielts_forget_yes')], [await button(account, 'back', 'ielts_progress')]]
    await show(message, say(account, 'forget_question'), rows, True)


async def forget(message, account):
    from apps.ielts import student
    await sync_to_async(student.forget_history)(account)
    await show(message, say(account, 'forgotten'), await menu_rows(account), True)


# --------------------------------------------------------------------- the router


def register(dp):
    """The IELTS buttons and /ielts. Registered before the bot's general handler, which opens the menu for anything else."""
    from aiogram.dispatcher.event.bases import SkipHandler
    from .bot import account_for, usable

    @dp.message(Command('ielts'))
    async def ielts_command(message):
        account = await account_for(message.from_user)
        if not await sync_to_async(shown)(account):
            return await dp.ielts_home(message, account)
        await hub(message, account)

    @dp.callback_query(F.data)
    async def ielts_callback(query):
        ref = await sync_to_async(lambda: BotCallback.objects.filter(
            token=query.data, account__telegram_user_id=query.from_user.id, action__startswith='ielts_').first())()
        # An old button that had to be fresh goes on to the general handler, which opens the menu.
        if not usable(ref):
            raise SkipHandler()
        await query.answer()
        account = await account_for(query.from_user)
        message, payload, action = query.message, ref.payload or {}, ref.action
        if not await sync_to_async(shown)(account):
            return await dp.ielts_home(message, account, True)
        try:
            if action == 'ielts_hub':
                await hub(message, account, True)
            elif action == 'ielts_onboard':
                await answer_onboarding(message, account, payload)
            elif action == 'ielts_settings':
                await settings_screen(message, account, True)
            elif action == 'ielts_field':
                await field_screen(message, account, payload.get('field'), True)
            elif action == 'ielts_set':
                await set_field(message, account, payload)
            elif action == 'ielts_write':
                await start_writing(message, account, True)
            elif action == 'ielts_task':
                await choose_question(message, account, known_task(payload), True)
            elif action == 'ielts_question':
                await bank_question(message, account, known_task(payload), payload.get('seen') or (), True)
            elif action == 'ielts_use':
                await use_question(message, account, payload, True)
            elif action == 'ielts_own':
                await own_question(message, account, known_task(payload), True)
            elif action == 'ielts_read_check':
                await check_read(message, account, payload.get('read'))
            elif action == 'ielts_confirm':
                await confirm_read(message, account, payload.get('read'))
            elif action == 'ielts_check':
                await run_check(message, account, payload.get('quote'))
            elif action == 'ielts_again':
                await check_again(message, account, payload.get('attempt'), True)
            elif action == 'ielts_retry':
                await retry_failed(message, account, payload.get('job_id'))
            elif action == 'ielts_mock':
                await mock_screen(message, account, True)
            elif action == 'ielts_library':
                await library(message, account, True)
            elif action == 'ielts_list':
                await item_list(message, account, payload, True)
            elif action == 'ielts_item':
                await item_card(message, account, payload, True)
            elif action == 'ielts_file':
                await send_file(message, account, payload)
            elif action == 'ielts_progress':
                await progress(message, account, True)
            elif action == 'ielts_forget':
                await forget_question(message, account)
            elif action == 'ielts_forget_yes':
                await forget(message, account)
            else:
                await hub(message, account, True)
        except DomainError as exc:
            await fail(message, account, exc, edit=action not in KEEP_SCREEN)


async def text_in(message, account, conversation, value):
    """Words sent while IELTS waits for something: the question, the essay, or a corrected read. False when IELTS is
    no longer shown, or no longer waits.

    One at a time for each chat, the chat's state read afresh in turn: the two
    halves of an essay Telegram split are handled side by side.
    """
    from .bot import chat_lock
    if not await sync_to_async(shown)(account):
        await sync_to_async(set_state)(account)
        return False
    async with chat_lock(message.chat.id):
        conversation = await sync_to_async(conversation_of)(account)
        if conversation is None or conversation.state not in STATES:
            return False
        try:
            prompt = conversation.prompt or {}
            if conversation.state == 'ielts_question' or (conversation.state == 'ielts_read' and prompt.get('purpose') == 'question'):
                await question_text(message, account, prompt, value)
            else:
                await essay_text(message, account, conversation, value)
        except DomainError as exc:
            await fail(message, account, exc)
    return True
