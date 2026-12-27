"""The IELTS section in the bot (telegram/ielts.py), driven through the local simulator."""
import asyncio
import json
import secrets
from decimal import Decimal

import pytest
from aiogram import Bot
from aiogram.types import Chat, Document, Message, Update, User
from asgiref.sync import async_to_sync
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.commerce.models import BotDelivery
from apps.core.errors import DomainError
from apps.core.identity import resolve_account
from apps.core.models import BotCallback, BotConversation, Job
from apps.ielts import access
from apps.ielts.models import IeltsAttempt, IeltsEssayRead, IeltsItem, IeltsProfile
from operations.integrations import save_config
from telegram import ielts as screens
from telegram.ielts_copy import COPY, MESSAGES
from telegram.local import LocalTelegramSession, deliver_local, dispatch_local
from tests.test_ielts_writing import ESSAY, QUESTION, answer, model, published_task2  # noqa: F401 (model is a fixture)

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('bot_verification_disabled')]


@pytest.fixture
def sandbox(settings):
    settings.DEBUG = True
    settings.COMMERCE_SANDBOX_ENABLED = True
    save_config('telegram', {'token': '', 'username': 'fixture_bot', 'webapp_url': 'https://docmaster.example/en/app'})


@pytest.fixture
def shown(monkeypatch):
    monkeypatch.setattr(access, 'available', lambda account: account is not None)


def student(locale='en', uid=981700, onboarded=True):
    account = resolve_account({'id': uid, 'first_name': 'Student'}, is_test=True)
    account.locale = locale
    account.save(update_fields=['locale'])
    BotConversation.objects.create(telegram_user_id=account.telegram_user_id, locale=locale,
                                   language_selected_at=timezone.now())
    if onboarded:
        IeltsProfile.objects.create(account=account, module='academic', target_band=Decimal('7.0'), onboarded_at=timezone.now())
    return account


def last(result, tapped=None):
    """The screen a message or tap led to: the newest message the bot sent after it, else the tapped one, changed in place."""
    messages = result['messages']
    asked = max(index for index, message in enumerate(messages) if message['direction'] == 'inbound')
    answers = [message for message in messages[asked + 1:] if message['direction'] == 'outbound']
    if answers:
        return answers[-1]
    tapped = tapped or result.get('tapped')
    assert tapped is not None, 'The bot answered nothing'
    return next(message for message in messages if message['id'] == tapped['id'])


def labels(message):
    return [button['label'] for row in message['buttons'] for button in row]


def tap(account, message, label):
    """Tap the button with this label on this message; the simulator's messages after it."""
    for row in message['buttons']:
        for button in row:
            if button['label'] == label:
                result = dispatch_local(account, callback_data=button['callback_data'])
                result['tapped'] = message
                return result
    raise AssertionError(f'No {label!r} in {labels(message)}')


def say(key, locale='en'):
    return COPY[locale][key]


def hub(account):
    home = last(dispatch_local(account, text='/start'))
    return last(tap(account, home, say('home_button', account.locale)))


def to_essay_prompt(account):
    """From the hub to "send your answer", on the bank's Task 2 question."""
    screen = last(tap(account, hub(account), say('write')))
    screen = last(tap(account, screen, say('task_task2')))
    screen = last(tap(account, screen, say('give_question')))
    assert QUESTION in screen['text']
    return last(tap(account, screen, say('use_question')))


def conversation(account):
    return BotConversation.objects.get(pk=account.telegram_user_id)


# ------------------------------------------------------------------ the menu and the hub


def test_the_menu_has_no_ielts_row_until_it_is_shown(sandbox, monkeypatch):
    account = student()
    home = last(dispatch_local(account, text='/start'))
    assert say('home_button') not in labels(home)
    monkeypatch.setattr(access, 'available', lambda account: True)
    home = last(dispatch_local(account, text='/start'))
    rows = [[button['label'] for button in row] for row in home['buttons']]
    # Under the three AI services.
    assert rows[3] == [say('home_button')], rows


def test_the_first_visit_asks_three_questions_then_shows_the_hub(sandbox, shown):
    account = student(onboarded=False)
    home = last(dispatch_local(account, text='/start'))
    screen = last(tap(account, home, say('home_button')))
    assert say('welcome') in screen['text'] and say('ask_module') in screen['text']
    screen = last(tap(account, screen, say('module_general')))
    assert say('ask_target') in screen['text']
    screen = last(tap(account, screen, '6.5'))
    assert say('ask_window') in screen['text']
    screen = last(tap(account, screen, say('skip')))
    assert say('hub_title') in screen['text'] and 'General Training · target 6.5' in screen['text']
    assert labels(screen)[:4] == [say('write'), say('mock'), say('library'), say('progress')]
    profile = IeltsProfile.objects.get(account=account)
    assert (profile.module, profile.target_band, profile.exam_window) == ('general', Decimal('6.5'), '')
    assert profile.onboarded_at is not None
    # Asked once: the hub opens straight away next time.
    assert say('hub_title') in hub(account)['text']


def test_settings_change_the_profile(sandbox, shown):
    account = student()
    screen = last(tap(account, hub(account), say('settings')))
    assert 'Academic' in screen['text'] and '7.0' in screen['text']
    screen = last(tap(account, screen, say('field_language')))
    screen = last(tap(account, screen, say('language_ru')))
    assert 'Русский' in screen['text']
    screen = last(tap(account, screen, say('field_target')))
    screen = last(tap(account, screen, say('clear')))
    profile = IeltsProfile.objects.get(account=account)
    assert profile.feedback_language == 'ru' and profile.target_band is None


def test_ielts_and_its_old_buttons_open_the_menu_once_it_is_hidden(sandbox, monkeypatch):
    monkeypatch.setattr(access, 'available', lambda account: True)
    account = student()
    screen = hub(account)
    monkeypatch.setattr(access, 'available', lambda account: False)
    after = last(tap(account, screen, say('write')))
    assert say('home_button') not in labels(after) and say('choose_task') not in after['text']
    assert say('hub_title') not in last(dispatch_local(account, text='/ielts'))['text']


def test_a_start_link_opens_the_hub(sandbox, shown):
    account = student()
    screen = last(dispatch_local(account, text='/start ielts'))
    assert say('hub_title') in screen['text']


# ------------------------------------------------------------------ checking an essay


def test_a_typed_essay_is_reviewed_checked_and_sent_with_its_bands(sandbox, shown, model):
    calls, answers = model
    published_task2()
    account = student()
    prompt = to_essay_prompt(account)
    assert say('ask_essay') in prompt['text']
    review = last(dispatch_local(account, text=ESSAY))
    words = IeltsAttempt.objects.get(account=account).words
    assert f'Words: {words}' in review['text'] and say('review_counts') in review['text']
    # Nothing is counted, and the essay is held encrypted, never in the chat's state.
    assert not Job.objects.filter(account=account).exists()
    assert 'goverment' not in json.dumps(conversation(account).prompt)
    answers.append(answer())
    checking = last(tap(account, review, say('check_button')))
    assert say('checking') in checking['text']
    job = Job.objects.get(account=account)
    assert job.status == 'succeeded' and job.origin_channel == 'bot'
    assert calls[0]['text'].count('goverment') == 1
    delivery = BotDelivery.objects.get(artifact__job=job)
    deliver_local(account, delivery)
    from telegram.local import history
    report = next(message for message in reversed(history(account)['messages']) if message['asset'])
    assert 'Estimated band 6.5 · target 7.0' in report['text'], report['text']
    assert 'TR 6 · CC 6 · LR 6 · GRA 7' in report['text']
    assert say('result_note') in report['text']
    assert labels(report) == [say('again_button'), say('new_question_button'), say('menu'), '🏠 Main menu']
    # A new version of it, compared with this check.
    screen = last(tap(account, report, say('again_button')))
    assert say('ask_again') in screen['text']
    review = last(dispatch_local(account, text=ESSAY + '\n\nI hope this is clearer now.'))
    assert say('review_again') in review['text']
    attempt = IeltsAttempt.objects.filter(account=account, status='quoted').get()
    assert attempt.previous is not None and attempt.item.slug == 'free-university'


def test_too_little_or_not_english_is_refused_before_anything_is_made(sandbox, shown, model):
    published_task2()
    account = student()
    to_essay_prompt(account)
    refused = last(dispatch_local(account, text='Hello, this is my essay.'))
    assert 'at least 50 words' in refused['text']
    refused = last(dispatch_local(account, text='Bu mening inshom, men uni kecha kechqurun yozib tugatdim. ' * 12))
    assert 'English' in refused['text']
    assert not IeltsAttempt.objects.filter(account=account).exists()
    # Still waiting for the essay.
    assert conversation(account).state == 'ielts_essay'


def test_an_own_question_and_an_essay_file_are_read_then_confirmed(sandbox, shown, model):
    calls, answers = model
    account = student()
    screen = last(tap(account, hub(account), say('write')))
    screen = last(tap(account, screen, say('task_task2')))
    screen = last(tap(account, screen, say('own_question')))
    assert say('ask_own_question') in screen['text']
    screen = last(dispatch_local(account, text=QUESTION))
    assert say('ask_essay') in screen['text'] and 'university education' in screen['text']
    # A typed file is read without the model, at once.
    upload = SimpleUploadedFile('essay.txt', ESSAY.encode())
    shown_read = last(dispatch_local(account, uploaded=upload))
    assert say('read_done') in shown_read['text'] and 'goverment should pay' in shown_read['text']
    assert conversation(account).state == 'ielts_confirm'
    assert not calls
    review = last(tap(account, shown_read, say('confirm_read')))
    assert say('check_button') in labels(review)
    attempt = IeltsAttempt.objects.get(account=account)
    assert attempt.item is None and attempt.status == 'quoted'


def test_a_corrected_read_sent_back_is_the_essay(sandbox, shown, model):
    published_task2()
    account = student()
    to_essay_prompt(account)
    dispatch_local(account, uploaded=SimpleUploadedFile('essay.txt', ESSAY.replace('goverment', 'gov[?]').encode()))
    assert conversation(account).state == 'ielts_confirm'
    review = last(dispatch_local(account, text=ESSAY))
    assert say('check_button') in labels(review)
    attempt = IeltsAttempt.objects.get(account=account)
    from apps.studio.domain import unpack
    assert '[?]' not in unpack(attempt.encrypted_input)['essay']


def test_a_photo_that_holds_no_writing_is_said_and_asked_again(sandbox, shown, model):
    calls, answers = model
    published_task2()
    account = student()
    to_essay_prompt(account)
    from tests.test_ielts_writing import jpeg
    answers.append({'text': '', 'not_writing': True})
    screen = last(dispatch_local(account, uploaded=SimpleUploadedFile('photo.jpg', jpeg())))
    assert say('ask_essay') in screen['text']
    assert conversation(account).state == 'ielts_essay'
    assert IeltsEssayRead.objects.get(account=account).status == 'failed'


def test_an_essay_sent_after_a_timed_attempt_is_still_taken(sandbox, shown, model):
    published_task2()
    account = student()
    to_essay_prompt(account)
    # 40 minutes of writing and some more: longer than the bot's other questions stay open.
    BotConversation.objects.filter(pk=account.telegram_user_id).update(updated_at=timezone.now() - timezone.timedelta(minutes=75))
    review = last(dispatch_local(account, text=ESSAY))
    assert say('check_button') in labels(review)


def test_a_late_page_of_an_album_is_read_with_the_others(sandbox, shown, model):
    calls, answers = model
    published_task2()
    account = student()
    to_essay_prompt(account)
    from tests.test_ielts_writing import jpeg
    answers.extend([{'text': ESSAY[:600], 'not_writing': False}, {'text': ESSAY, 'not_writing': False}])
    first = last(dispatch_local(account, uploaded=SimpleUploadedFile('photo.jpg', jpeg()), media_group_id='album-1'))
    assert ESSAY[:100] in first['text']
    # The album's one screen, changed in place.
    screen = last(dispatch_local(account, uploaded=SimpleUploadedFile('photo.jpg', jpeg()), media_group_id='album-1'), first)
    newest = IeltsEssayRead.objects.filter(account=account).order_by('-created_at').first()
    assert len(newest.input_ids) == 2 and conversation(account).prompt['read'] == str(newest.pk)
    assert 'In conclusion' in screen['text']


def test_a_used_up_week_is_said_before_an_essay_is_asked_for(sandbox, shown, monkeypatch):
    account = student()
    screen = hub(account)

    def used_up(account):
        raise DomainError('weekly_ai_limit', 429, {'limit': 3, 'used': 3, 'resets_at': timezone.now().isoformat()})
    monkeypatch.setattr('apps.core.allowance.require_ai_document', used_up)
    refused = last(tap(account, screen, say('write')))
    assert say('choose_task') not in refused['text']
    from telegram.ux_copy import UX
    assert labels(refused)[0] == UX['en']['plans'] and say('menu') in labels(refused)


def test_the_channels_come_first_and_joining_them_goes_on_to_the_task(sandbox, shown, monkeypatch):
    from apps.core import channel_gate
    from telegram.channels import COPY as GATE
    from tests.test_channel_gate import Telegram, require_channels
    telegram = Telegram()
    monkeypatch.setattr(channel_gate, '_call', telegram)
    monkeypatch.setattr(channel_gate, '_token', lambda: '123456:TOKEN')
    require_channels()
    account = student()
    gate = last(tap(account, hub(account), say('write')))
    assert GATE['en']['gate_one'] in gate['text'] or GATE['en']['gate_many'] in gate['text'], gate['text']
    telegram.statuses = {'@docmaster_news': 'member'}
    joined = dispatch_local(account, callback_data=next(
        button['callback_data'] for row in gate['buttons'] for button in row
        if button.get('callback_data') and BotCallback.objects.filter(pk=button['callback_data'], action='channels_check').exists()))
    assert any(say('choose_task') in message['text'] for message in joined['messages'])


def test_a_failed_check_offers_the_same_essay_again(sandbox, shown, model):
    calls, answers = model
    published_task2()
    account = student()
    to_essay_prompt(account)
    review = last(dispatch_local(account, text=ESSAY))
    answers.extend([RuntimeError('down'), RuntimeError('down')])
    tap(account, review, say('check_button'))
    job = Job.objects.get(account=account)
    assert job.status == 'failed'
    from telegram.notifications import enqueue_notice, notice_controls
    notice = enqueue_notice(job)
    markup = notice_controls(notice)
    assert [row[0].text for row in markup.inline_keyboard][:2] == [say('retry_button'), say('menu')]
    token = markup.inline_keyboard[0][0].callback_data
    review = last(dispatch_local(account, callback_data=token))
    assert say('check_button') in labels(review)
    assert IeltsAttempt.objects.filter(account=account, status='quoted').count() == 1


# ------------------------------------------------------------------ the library and progress


def test_the_library_lists_items_and_sends_a_pdf_by_its_kept_id(sandbox, shown):
    item = published_task2()
    account = student()
    screen = last(tap(account, hub(account), say('library')))
    screen = last(tap(account, screen, say('skill_writing')))
    [line] = [label for label in labels(screen) if label.startswith('Free university')]
    card = last(tap(account, screen, line))
    assert 'Free university' in card['text'] and say('check_on_item') in labels(card)
    sent = last(tap(account, card, say('get_pdf')))
    assert sent['asset'] is None or sent['asset']['name']
    item.refresh_from_db()
    assert item.telegram_file_ids == {'bot': 123456, 'sheet': 'local-result'}
    # The second time by the id Telegram gave it.
    tap(account, card, say('get_pdf'))
    item.refresh_from_db()
    assert item.telegram_file_ids['sheet'] == 'local-result'
    # Checking an essay on it asks for the essay at once.
    screen = last(tap(account, card, say('check_on_item')))
    assert say('ask_essay') in screen['text'] and conversation(account).prompt['item'] == item.slug


def test_a_library_pdf_is_a_weekly_file_task_and_a_used_up_week_offers_the_plans(sandbox, shown, monkeypatch):
    from apps.core import policy
    from apps.core.allowance import file_jobs_this_week
    published_task2()
    account = student()
    screen = last(tap(account, hub(account), say('library')))
    assert 'one file task' in screen['text']
    screen = last(tap(account, screen, say('skill_writing')))
    [line] = [label for label in labels(screen) if label.startswith('Free university')]
    card = last(tap(account, screen, line))
    tap(account, card, say('get_pdf'))
    assert file_jobs_this_week(account) == 1
    # The same file again this week is free.
    tap(account, card, say('get_pdf'))
    assert file_jobs_this_week(account) == 1
    limits = policy.plan_limits(account)
    monkeypatch.setattr(policy, 'plan_limits', lambda account: {**limits, 'weekly_file_jobs': 1})
    # Had this week's one file task gone on another file, this one is refused.
    from apps.ielts.models import IeltsDownload
    IeltsDownload.objects.update(part='key')
    refused = last(tap(account, card, say('get_pdf')))
    from telegram.ux_copy import UX
    assert labels(refused)[0] == UX['en']['plans'] and file_jobs_this_week(account) == 1


def test_the_mock_screen_opens_the_app_and_shows_past_mocks(sandbox, shown, model, monkeypatch):
    from apps.ielts import mocks
    from apps.ielts.models import IeltsMock
    from tests.test_ielts_mock import LEVELS, bank_item, chart, reading
    from apps.ielts.kinds import CHART, READING
    account = student()
    screen = last(tap(account, hub(account), say('mock')))
    assert say('mock_unavailable') in screen['text'] and say('mock_start') not in labels(screen)
    for n, level in enumerate(LEVELS):
        bank_item(READING, 'academic', {**reading(), 'title': f'Farms {n}'}, band=level)
    bank_item(CHART, 'academic', chart(), picture=True)
    published_task2()
    screen = last(tap(account, hub(account), say('mock')))
    assert say('mock_cost') in screen['text'] and 'Listening and Speaking are not in the mock' in screen['text']
    [start] = [button for row in screen['buttons'] for button in row if button['label'] == say('mock_start')]
    assert start['url'].startswith('https://docmaster.example/en/app/ielts/mock')
    mock, _ = mocks.start(account, 'academic', 'bot')
    screen = last(tap(account, hub(account), say('mock')))
    [going] = [button for row in screen['buttons'] for button in row if button['label'] == say('mock_continue')]
    assert going['url'].startswith(f'https://docmaster.example/en/app/ielts/mock/{mock.pk}')
    calls, answers = model
    mocks.open_section(mock, 'reading')
    mock = mocks.save(IeltsMock.objects.get(pk=mock.pk), 'reading', {'1': 'TRUE'}, hand_in=True)
    mocks.open_section(mock, 'writing')
    answers.extend([answer(task=6, coherence=6, lexical=6, grammar=6), answer(task=7, coherence=7, lexical=7, grammar=7)])
    mock = mocks.save(IeltsMock.objects.get(pk=mock.pk), 'writing', {'task1': ESSAY, 'task2': ESSAY}, hand_in=True)
    mock.refresh_from_db()
    assert mock.status == 'done'
    screen = last(tap(account, hub(account), say('mock')))
    assert say('mock_history') in screen['text'] and 'Reading 1.0 · Writing 6.5' in screen['text']
    # The result comes to the chat with each skill's band and a way to the next mock.
    from telegram.delivery import ielts_attempt, ielts_controls, ielts_notices
    job = Job.objects.get(pk=mock.job_id)
    assert job.origin_channel == 'bot'
    notices = ielts_notices(ielts_attempt(job), 'en')
    assert notices[0] == 'Mock exam · Academic'.join(['⏱ ', '']) and notices[1] == 'Reading 1.0 · Writing 6.5'
    assert BotDelivery.objects.filter(artifact__job=job).exists()


def test_a_failed_mock_is_marked_again_from_its_notice(sandbox, shown, model):
    from apps.ielts import mocks
    from apps.ielts.models import IeltsMock
    from tests.test_ielts_mock import LEVELS, bank_item, chart, reading
    from apps.ielts.kinds import CHART, READING
    from apps.core.allowance import ai_documents_this_week
    for n, level in enumerate(LEVELS):
        bank_item(READING, 'academic', {**reading(), 'title': f'Farms {n}'}, band=level)
    bank_item(CHART, 'academic', chart(), picture=True)
    published_task2()
    account = student()
    calls, answers = model
    mock, _ = mocks.start(account, 'academic', 'bot')
    mocks.open_section(mock, 'reading')
    mock = mocks.save(IeltsMock.objects.get(pk=mock.pk), 'reading', {}, hand_in=True)
    mocks.open_section(mock, 'writing')
    answers.extend([RuntimeError('down'), RuntimeError('down')])
    mocks.save(IeltsMock.objects.get(pk=mock.pk), 'writing', {'task2': ESSAY}, hand_in=True)
    mock.refresh_from_db()
    assert mock.status == 'failed' and ai_documents_this_week(account) == 0
    from telegram.notifications import enqueue_notice, notice_controls
    markup = notice_controls(enqueue_notice(Job.objects.get(pk=mock.job_id)))
    assert markup.inline_keyboard[0][0].text == say('retry_button')
    answers[:] = [answer()]
    screen = last(dispatch_local(account, callback_data=markup.inline_keyboard[0][0].callback_data))
    mock.refresh_from_db()
    assert mock.status == 'done'
    assert say('mock_title') in screen['text'] and ai_documents_this_week(account) == 1


def test_progress_shows_the_bands_and_deletes_the_history(sandbox, shown, model):
    calls, answers = model
    published_task2()
    account = student()
    to_essay_prompt(account)
    review = last(dispatch_local(account, text=ESSAY))
    answers.append(answer())
    tap(account, review, say('check_button'))
    screen = last(tap(account, hub(account), say('progress')))
    assert 'Latest: 6.5' in screen['text'] and 'Target 7.0: 0.5 to go.' in screen['text']
    screen = last(tap(account, screen, say('forget_button')))
    assert say('forget_question') in screen['text']
    screen = last(tap(account, screen, say('forget_yes')))
    assert say('forgotten') in screen['text']
    assert not IeltsAttempt.objects.filter(account=account).exists()


# ------------------------------------------------------------------ words


def test_every_language_has_every_key_with_the_same_placeholders():
    import string
    for key, values in MESSAGES.items():
        assert len(values) == 3 and all(values), key
        fields = [sorted(name for _, name, _, _ in string.Formatter().parse(value) if name) for value in values]
        assert fields[0] == fields[1] == fields[2], key
        # Uzbek in Latin letters, with ‘ and ’, never a straight quote (a language's own name aside).
        assert "'" not in values[1], key
        assert key.startswith('language_') or not any('Ѐ' <= letter <= 'ӿ' for letter in values[1]), key


def test_ielts_buttons_are_registered_as_reusable_only_when_they_open_a_screen():
    from telegram.bot import REUSABLE
    assert {'ielts_hub', 'ielts_library', 'ielts_file', 'ielts_again', 'ielts_mock'} <= REUSABLE
    assert not {'ielts_check', 'ielts_forget_yes', 'ielts_onboard', 'ielts_set', 'ielts_confirm'} & REUSABLE


def test_the_states_fit_the_conversation_field():
    assert all(len(state) <= BotConversation._meta.get_field('state').max_length for state in screens.STATES)
    assert BotCallback._meta.get_field('action').max_length >= len('ielts_read_check')
    assert IeltsItem._meta.get_field('telegram_file_ids')


# ------------------------------------------------------------------ writing for 40 minutes, in a chat that goes on


SHORT = ' '.join(ESSAY.split()[:120])


def essays(account):
    from apps.studio.domain import unpack
    return [unpack(row.encrypted_input)['essay'] for row in IeltsAttempt.objects.filter(account=account).order_by('created_at')]


class SideBySide(LocalTelegramSession):
    """The simulator's session with the time each download takes, for updates handled side by side as polling does."""

    def __init__(self, account):
        super().__init__(account)
        self.slow, self.turn = {}, asyncio.Lock()

    async def stream_content(self, url, **kwargs):
        file_id = url.rsplit('/', 1)[-1]
        await asyncio.sleep(self.slow.get(file_id, 0))
        yield self.files[file_id]

    async def make_request(self, bot, method, timeout=None):
        async with self.turn:
            return await super().make_request(bot, method, timeout)


def feed(account, *items):
    """Messages that reach the bot at once: {'text'}, or a page of an album {'name', 'slow'} (seconds its download takes)."""
    from tests.test_ielts_writing import jpeg

    async def run():
        from telegram.bot import build_dispatcher
        session = SideBySide(account)
        dispatcher, bot = build_dispatcher(), Bot('123456:LOCAL_SIMULATOR_NO_NETWORK', session=session)

        async def one(index, item):
            data = {'message_id': 5000 + index, 'date': timezone.now(), 'chat': Chat(id=account.telegram_user_id, type='private'),
                    'from_user': User(id=account.telegram_user_id, is_bot=False, first_name='Student', language_code='en')}
            if 'text' in item:
                data['text'] = item['text']
            else:
                key = secrets.token_hex(12)
                session.files[key], session.slow[key] = jpeg(), item.get('slow', 0)
                data |= {'media_group_id': 'pages', 'document': Document(file_id=key, file_unique_id=key, file_name=item['name'],
                                                                         file_size=len(session.files[key]))}
            await dispatcher.feed_update(bot, Update(update_id=5000 + index, message=Message(**data)))
        await asyncio.gather(*(one(index, item) for index, item in enumerate(items)))
        await bot.session.close()
    async_to_sync(run)()


def pages(read):
    from apps.core.models import FileAsset
    return [FileAsset.objects.get(pk=pk).name for pk in read.input_ids]


def test_the_question_stays_on_screen_while_the_answer_is_written(sandbox, shown):
    published_task2()
    account = student()
    prompt = to_essay_prompt(account)
    assert QUESTION in prompt['text'] and say('ask_essay') in prompt['text']


def test_an_essay_question_outlives_the_cleanup_of_the_bots_other_questions(sandbox, shown, model):
    from apps.core.services import cleanup_expired
    published_task2()
    account = student()
    to_essay_prompt(account)
    writing = BotConversation.objects.filter(pk=account.telegram_user_id)
    writing.update(updated_at=timezone.now() - timezone.timedelta(minutes=45))
    cleanup_expired()
    assert conversation(account).state == 'ielts_essay'
    assert say('check_button') in labels(last(dispatch_local(account, text=ESSAY)))
    writing.update(updated_at=timezone.now() - screens.LIFETIME - timezone.timedelta(minutes=1))
    cleanup_expired()
    assert conversation(account).state == '' and conversation(account).prompt == {}


@pytest.mark.parametrize('count', [4, 3])
def test_an_essay_telegram_split_in_two_is_one_essay(sandbox, shown, model, count):
    published_task2()
    account = student()
    to_essay_prompt(account)
    whole = '\n\n'.join([ESSAY] * count)[:6000 if count == 4 else 4300]
    cut = whole.rfind(' ', 0, 4096)
    feed(account, {'text': whole[:cut]}, {'text': whole[cut + 1:]})
    from apps.ielts.validate import words
    [attempt] = IeltsAttempt.objects.filter(account=account)
    assert attempt.words == words(whole)


def test_a_new_version_or_a_remark_is_not_glued_to_the_essay_before_it(sandbox, shown, model):
    published_task2()
    account = student()
    to_essay_prompt(account)
    review = last(dispatch_local(account, text=SHORT))
    assert say('review_short').split('{')[0] in review['text']
    review = last(dispatch_local(account, text=ESSAY))
    assert say('check_button') in labels(review)
    # Kept as sent: the shorter one is not in it.
    assert essays(account) == [SHORT, ESSAY]
    dispatch_local(account, text='Please check it carefully, thank you!')
    assert essays(account) == [SHORT, ESSAY]


def test_pages_of_an_album_are_read_in_the_order_sent(sandbox, shown, model):
    model[1].extend([{'text': ESSAY, 'not_writing': False}] * 2)
    published_task2()
    account = student()
    to_essay_prompt(account)
    feed(account, {'name': 'page1.jpg', 'slow': 0.3}, {'name': 'page2.jpg'})
    assert pages(IeltsEssayRead.objects.filter(account=account).latest('created_at')) == ['page1.jpg', 'page2.jpg']


def test_two_late_pages_of_an_album_are_both_read(sandbox, shown, settings):
    published_task2()
    account = student()
    to_essay_prompt(account)
    settings.LOCAL_SYNC_JOBS = False  # The read waits for its worker, as in production.
    feed(account, {'name': 'page1.jpg'}, {'name': 'page2.jpg', 'slow': 1.5}, {'name': 'page3.jpg', 'slow': 1.7})
    newest = IeltsEssayRead.objects.filter(account=account).latest('created_at')
    assert pages(newest) == ['page1.jpg', 'page2.jpg', 'page3.jpg'] and conversation(account).prompt['read'] == str(newest.pk)


def test_an_older_reading_message_leaves_the_newer_read_alone(sandbox, shown, settings):
    from apps.ielts import reads
    from tests.test_ielts_writing import jpeg
    published_task2()
    account = student()
    to_essay_prompt(account)
    settings.LOCAL_SYNC_JOBS = False
    first = last(dispatch_local(account, uploaded=SimpleUploadedFile('page1.jpg', jpeg())))
    second = last(dispatch_local(account, uploaded=SimpleUploadedFile('better.jpg', jpeg())))
    assert say('reading_replaced') in last(tap(account, first, say('check_again')))['text']
    newest = IeltsEssayRead.objects.filter(account=account).latest('created_at')
    IeltsEssayRead.objects.filter(pk=newest.pk).update(status='reading', attempts=1)
    newest.refresh_from_db()
    reads.finish(newest, 'done', result={'text': ESSAY, 'words': 253, 'unreadable': 0})
    assert 'Nowadays' in last(tap(account, second, say('check_again')))['text']


@pytest.mark.parametrize('sent, said', [('Is it good?', 'question_short'), (QUESTION + ' More of the page.' * 120, 'question_long')])
def test_a_question_that_cannot_be_used_is_said_at_once(sandbox, shown, sent, said):
    account = student()
    screen = last(tap(account, hub(account), say('write')))
    screen = last(tap(account, screen, say('task_task2')))
    tap(account, screen, say('own_question'))
    for result in (dispatch_local(account, uploaded=SimpleUploadedFile('question.txt', sent.encode())),
                   dispatch_local(account, text=sent)):
        assert say(said).format(most=2000) in last(result)['text']
        assert conversation(account).state == 'ielts_question'
    assert say('ask_essay') in last(dispatch_local(account, text=QUESTION))['text']


def test_a_file_of_another_kind_is_told_the_kinds_taken_here(sandbox, shown):
    published_task2()
    account = student()
    to_essay_prompt(account)
    assert say('file_kinds') in last(dispatch_local(account, uploaded=SimpleUploadedFile('essay.pptx', b'PK')))['text']
    assert conversation(account).state == 'ielts_essay'


def test_a_refusal_leaves_the_screen_it_was_asked_from(sandbox, shown, model):
    from telegram.local import history
    published_task2()
    account = student()
    to_essay_prompt(account)
    read = last(dispatch_local(account, uploaded=SimpleUploadedFile('essay.txt', ' '.join(ESSAY.split()[:45]).encode())))
    # Too short to check: said under the text as read, which the student still has to copy and make longer.
    refusal = last(tap(account, read, say('confirm_read')))
    assert refusal['id'] != read['id']
    kept = next(message for message in history(account)['messages'] if message['id'] == read['id'])
    assert 'Nowadays many people think' in kept['text'] and say('confirm_read') in labels(kept)


def test_a_star_tapped_while_writing_leaves_the_question_open(sandbox, shown, model):
    from apps.core.models import ServiceRating
    model[1].append(answer())
    published_task2()
    account = student()
    to_essay_prompt(account)
    tap(account, last(dispatch_local(account, text=ESSAY)), say('check_button'))
    job = Job.objects.get(account=account)
    rating = ServiceRating.objects.filter(job=job).first() or ServiceRating.objects.create(
        account=account, job=job, service=job.feature_id, channel='bot', prompt_status='sent')
    to_essay_prompt(account)
    BotConversation.objects.filter(pk=account.telegram_user_id).update(updated_at=timezone.now() - timezone.timedelta(minutes=35))
    dispatch_local(account, callback_data=f'rate:{rating.id.hex}:3')
    assert conversation(account).state == 'ielts_essay'
    assert say('check_button') in labels(last(dispatch_local(account, text=ESSAY)))


# ------------------------------------------------------------------ what stands in the way is said before the writing


def item_card(account):
    screen = last(tap(account, hub(account), say('library')))
    screen = last(tap(account, screen, say('skill_writing')))
    [line] = [label for label in labels(screen) if label.startswith('Free university')]
    return last(tap(account, screen, line))


def test_a_used_up_week_is_said_before_an_essay_from_the_library(sandbox, shown, monkeypatch):
    published_task2()
    account = student()
    card = item_card(account)

    def used_up(account):
        raise DomainError('weekly_ai_limit', 429, {'limit': 3, 'used': 3, 'resets_at': timezone.now().isoformat()})
    monkeypatch.setattr('apps.core.allowance.require_ai_document', used_up)
    assert say('ask_essay') not in last(tap(account, card, say('check_on_item')))['text']
    assert conversation(account).state == ''


def test_the_channels_come_before_the_writing_and_lead_back_to_the_question(sandbox, shown, monkeypatch):
    from apps.core import channel_gate
    from tests.test_channel_gate import Telegram, require_channels
    telegram = Telegram()
    monkeypatch.setattr(channel_gate, '_call', telegram)
    monkeypatch.setattr(channel_gate, '_token', lambda: '123456:TOKEN')
    published_task2()
    account = student()
    card = item_card(account)
    require_channels()
    gate = last(tap(account, card, say('check_on_item')))
    assert say('ask_essay') not in gate['text']
    telegram.statuses = {'@docmaster_news': 'member'}
    asked = last(tap(account, gate, "✅ I've joined"))
    assert QUESTION in asked['text'] and say('ask_essay') in asked['text']


# ------------------------------------------------------------------ after a failure


def failed_check(account, answers, failure, essay=ESSAY):
    to_essay_prompt(account)
    review = last(dispatch_local(account, text=essay))
    answers.extend([failure, failure])
    tap(account, review, say('check_button'))
    return Job.objects.get(account=account)


def send_notice(account, notice):
    from telegram.notifications import attempt_notice

    async def run():
        bot = Bot('123456:LOCAL_SIMULATOR_NO_NETWORK', session=LocalTelegramSession(account))
        await attempt_notice(notice.pk, bot)
        await bot.session.close()
    async_to_sync(run)()
    notice.refresh_from_db()
    return notice.status


@pytest.mark.parametrize('locale', ['en', 'uz', 'ru'])
def test_the_notice_of_a_failed_check_is_sent_and_names_it(sandbox, shown, model, locale):
    from telegram.local import history
    from telegram.notifications import enqueue_notice
    from telegram.ux_copy import TOOL_NAMES, UX
    published_task2()
    account = student()
    job = failed_check(account, model[1], DomainError('provider_failed', 502, retryable=True))
    assert job.status == 'failed'
    type(account).objects.filter(pk=account.pk).update(locale=locale)
    account.refresh_from_db()
    assert send_notice(account, enqueue_notice(job)) == 'delivered'
    said = history(account)['messages'][-1]
    assert say('retry_button', locale) in labels(said) and 'ielts.writing_check' not in said['text']
    # Nothing to describe: the advice for a new AI document is not for an essay.
    assert UX[locale]['ai_failed_advice'] not in said['text']
    assert TOOL_NAMES['ielts.writing_check'][locale] and TOOL_NAMES['ielts.mock_exam'][locale]


def test_a_longer_version_is_taken_after_a_retry_and_after_an_expired_review(sandbox, shown, model):
    from apps.core.models import Quote
    from telegram.notifications import enqueue_notice, notice_controls
    published_task2()
    account = student()
    job = failed_check(account, model[1], RuntimeError('down'), SHORT)
    token = notice_controls(enqueue_notice(job)).inline_keyboard[0][0].callback_data
    review = last(dispatch_local(account, callback_data=token))
    assert say('check_button') in labels(review)
    # The question is still known.
    assert conversation(account).prompt['item'] == IeltsItem.objects.get().slug
    review = last(dispatch_local(account, text=ESSAY))
    assert say('check_button') in labels(review) and essays(account)[-1] == ESSAY
    dispatch_local(account, text='/start')
    Quote.objects.filter(account=account).update(expires_at=timezone.now() - timezone.timedelta(minutes=1))
    review = last(tap(account, review, say('check_button')))
    assert say('check_button') in labels(review)
    assert say('check_button') in labels(last(dispatch_local(account, text=ESSAY + ' One more sentence.')))


def test_a_new_version_is_taken_after_the_check_before_it_was_deleted(sandbox, shown, model):
    model[1].append(answer())
    published_task2()
    account = student()
    to_essay_prompt(account)
    tap(account, last(dispatch_local(account, text=ESSAY)), say('check_button'))
    done = IeltsAttempt.objects.get(account=account)
    row = conversation(account)
    row.state, row.prompt = 'ielts_essay', {'task': 'task2', 'item': done.item.slug, 'previous': str(done.pk)}
    row.save()
    done.delete()
    assert say('check_button') in labels(last(dispatch_local(account, text=ESSAY)))


def finished_mock(account):
    from apps.ielts import mocks
    from apps.ielts.models import IeltsMock
    mock, _ = mocks.start(account, 'academic', 'bot')
    mocks.open_section(mock, 'reading')
    mock = mocks.save(IeltsMock.objects.get(pk=mock.pk), 'reading', {}, hand_in=True)
    mocks.open_section(mock, 'writing')
    mocks.save(IeltsMock.objects.get(pk=mock.pk), 'writing', {'task2': ESSAY}, hand_in=True)
    mock.refresh_from_db()
    return mock


def mock_bank():
    from apps.ielts.kinds import CHART, READING
    from tests.test_ielts_mock import LEVELS, bank_item, chart, reading
    for number, level in enumerate(LEVELS):
        bank_item(READING, 'academic', {**reading(), 'title': f'Farms {number}'}, band=level)
    bank_item(CHART, 'academic', chart(), picture=True)
    published_task2()


def test_a_failed_mocks_notice_is_sent_and_its_button_can_be_tapped_twice(sandbox, shown, model, settings):
    from telegram.notifications import enqueue_notice, notice_controls
    mock_bank()
    account = student()
    model[1].extend([ValueError('cut'), ValueError('cut')])
    mock = finished_mock(account)
    assert mock.status == 'failed'
    notice = enqueue_notice(Job.objects.get(pk=mock.job_id))
    assert send_notice(account, notice) == 'delivered'
    token = notice_controls(notice).inline_keyboard[0][0].callback_data
    settings.LOCAL_SYNC_JOBS = False
    for _ in range(2):
        screen = last(dispatch_local(account, callback_data=token))
        assert say('mock_title') in screen['text'] and say('mock_marking') in screen['text']


def test_a_student_with_only_mocks_can_delete_the_history(sandbox, shown, model):
    from apps.ielts.models import IeltsMock
    mock_bank()
    account = student()
    model[1].append(answer())
    finished_mock(account)
    screen = last(tap(account, hub(account), say('progress')))
    screen = last(tap(account, screen, say('forget_button')))
    assert 'mock exam results' in screen['text']
    screen = last(tap(account, screen, say('forget_yes')))
    assert say('forgotten') in screen['text'] and not IeltsMock.objects.filter(account=account).exists()


def test_a_missing_library_file_is_said_and_not_counted(sandbox, shown):
    from apps.core import storage
    from apps.core.allowance import file_jobs_this_week
    item = published_task2()
    account = student()
    card = item_card(account)
    storage.local(item.pdf_key).unlink()
    assert say('file_missing') in last(tap(account, card, say('get_pdf')))['text']
    assert file_jobs_this_week(account) == 0
