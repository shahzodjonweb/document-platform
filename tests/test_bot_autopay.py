"""Saved cards and monthly renewal in the bot: the choice, the card form opened in the mini-app, paying in a tap,
the switches, the messages. The card itself is typed on the website (tests/test_autopay.py)."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from django.utils import timezone

from apps.commerce.models import AutoRenewal, CardCharge, PaymentNotice, SavedCard
from apps.commerce.services import effective_plan
from apps.core.identity import resolve_account
from apps.core.models import BotCallback, BotConversation
from telegram.billing import CARD_COPY, COPY
from telegram.local import dispatch_local
from tests.test_autopay import FakeCards, autopay_on, saved_card

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('bot_verification_disabled')]


@pytest.fixture
def bank(monkeypatch):
    fake = FakeCards()
    monkeypatch.setattr('apps.commerce.inpay._call', fake)
    return fake


def chat(uid=983001, locale='en'):
    account = resolve_account({'id': uid, 'first_name': 'Card payer', 'language_code': locale}, is_test=True)
    BotConversation.objects.create(telegram_user_id=account.telegram_user_id, locale=locale, language_selected_at=timezone.now())
    return account


@pytest.fixture
def customer(settings):
    settings.DEBUG = True
    settings.COMMERCE_SANDBOX_ENABLED = True
    return chat()


def token(result, action, **payload):
    for message in reversed(result['messages']):
        for row in message['buttons']:
            for button in row:
                data = button.get('callback_data')
                ref = BotCallback.objects.filter(pk=data, action=action).first() if data else None
                if ref and all(ref.payload.get(k) == v for k, v in payload.items()):
                    return data
    raise AssertionError(f'No button for {action}')


def has(result, action):
    try:
        token(result, action)
        return True
    except AssertionError:
        return False


def buttons(result):
    return [button for message in result['messages'] for row in message['buttons'] for button in row]


def texts(result):
    return [message['text'] for message in result['messages']]


def newest(result):
    """The bot's latest screen: the simulator answers with the whole chat, the customer's taps too."""
    return {'messages': [message for message in result['messages'] if message['direction'] != 'inbound'][-1:]}


def run_notices():
    from telegram.payment_notices import drain
    bot = Mock(send_message=AsyncMock(return_value=Mock(message_id=77)))
    asyncio.run(drain(bot))
    return bot


def plan_choice(account, plan='plus'):
    return newest(dispatch_local(account, callback_data=token(dispatch_local(account, text='/plans'), 'commerce_plan_choice', plan=plan)))


def test_a_plan_offers_once_or_every_month_and_every_month_opens_the_card_form_in_the_mini_app(customer, bank):
    autopay_on()
    choice = plan_choice(customer)
    assert any('Renew every month' in text for text in texts(choice))
    by_label = {button['label']: button for button in buttons(choice)}
    assert "💳 Pay once — 20 000 so'm" in by_label
    renew = by_label['🔁 Pay and renew every month']
    # The website's own form, inside Telegram: nothing is sent to inPAY from the bot.
    assert renew['callback_data'] is None and renew['url'] == 'https://docmaster.live/en/app/billing?plan=plus&way=renew'
    assert not bank.sent and not SavedCard.objects.exists()
    # Saved there, the first month is paid there; the bot's /subscription shows it.
    saved_card(customer, bank, 'plus')
    from apps.commerce import autopay
    autopay.finish_saved(SavedCard.objects.get())
    assert effective_plan(customer) == 'plus'
    told = ' '.join(texts(newest(dispatch_local(customer, text='/subscription'))))
    assert 'Auto-renewal: on. Next charge' in told and '•••• 4821' in told


def test_a_button_from_before_the_form_shows_the_choice_again(customer, bank):
    from telegram.bot import callback
    autopay_on()
    old = asyncio.run(callback(customer, 'commerce_card_bind', {'plan': 'premium'}))
    again = newest(dispatch_local(customer, callback_data=old))
    renew = next(button for button in buttons(again) if button['label'] == CARD_COPY['en']['pay_renew'])
    assert renew['url'].endswith('/en/app/billing?plan=premium&way=renew') and not bank.sent
    # So does inPAY's old return link: a card it does not know leads to the plans.
    assert has(newest(dispatch_local(customer, text='/start card_' + '0' * 32)), 'commerce_plan_choice')


def test_a_saved_card_pays_in_two_taps_and_a_double_tap_charges_once(customer, bank):
    autopay_on()
    saved_card(customer, bank)
    choice = plan_choice(customer, 'premium')
    labels = [button['label'] for button in buttons(choice)]
    assert "💳 Pay 60 000 so'm with •••• 4821" in labels and '🔁 Pay with •••• 4821 and renew monthly' in labels
    confirm = dispatch_local(customer, callback_data=token(choice, 'commerce_card_confirm', plan='premium', renew=False))
    assert any("<b>60 000 so'm</b> from card •••• 4821" in text for text in texts(confirm))
    assert not bank.charged(), 'nothing is charged before the confirm tap'
    pay = token(confirm, 'commerce_card_pay', plan='premium')
    paid = dispatch_local(customer, callback_data=pay)
    assert any(text.startswith('✅ Payment received! Premium is active until') for text in texts(paid))
    dispatch_local(customer, callback_data=pay)
    assert bank.charged() == 1 and effective_plan(customer) == 'premium'
    assert not AutoRenewal.objects.exists(), 'paid once: nothing renews'
    # Said in the chat: the queued notice is not sent again.
    assert run_notices().send_message.await_count == 0
    # With renewal, from the same card.
    renew = dispatch_local(customer, callback_data=token(plan_choice(customer, 'plus'), 'commerce_card_confirm', plan='plus', renew=True))
    told = ' '.join(texts(dispatch_local(customer, callback_data=token(renew, 'commerce_card_pay', plan='plus'))))
    assert 'renews by itself' in told and AutoRenewal.objects.get().status == 'on' and bank.charged() == 2


def test_the_subscription_shows_renewal_and_turns_it_off_and_removes_the_card(customer, bank):
    from apps.commerce import autopay
    autopay_on()
    card = saved_card(customer, bank, 'plus')
    autopay.finish_saved(card)
    shown = dispatch_local(customer, text='/subscription')
    told = ' '.join(texts(shown))
    assert "Auto-renewal: on. Next charge" in told and "20 000 so'm from card •••• 4821" in told
    # The remove-card button inPAY requires is always there with a saved card.
    assert has(shown, 'commerce_card_remove') and has(shown, 'commerce_renew_off')
    off = dispatch_local(customer, callback_data=token(shown, 'commerce_renew_off'))
    assert any(text.startswith('Auto-renewal is off.') for text in texts(off))
    assert AutoRenewal.objects.get().status == 'off' and has(off, 'commerce_renew_on')
    on = dispatch_local(customer, callback_data=token(off, 'commerce_renew_on'))
    assert AutoRenewal.objects.get().status == 'on' and any('Auto-renewal is on' in text for text in texts(on))
    confirm = dispatch_local(customer, callback_data=token(on, 'commerce_card_remove'))
    assert any(text.startswith('Remove card •••• 4821?') for text in texts(confirm))
    removed = dispatch_local(customer, callback_data=token(confirm, 'commerce_card_remove_yes'))
    assert CARD_COPY['en']['card_removed'] in texts(removed)
    card.refresh_from_db()
    assert card.status == 'removed' and bank.cards[card.payment_method]['status'] == 'detached'
    assert AutoRenewal.objects.get().status == 'stopped'
    assert not has(newest(dispatch_local(customer, text='/subscription')), 'commerce_card_remove')


def test_the_customer_is_told_before_after_and_when_a_renewal_fails(customer, bank):
    from apps.commerce import autopay
    autopay_on()
    autopay.finish_saved(saved_card(customer, bank, 'plus'))
    PaymentNotice.objects.update(status='delivered')
    renewal = AutoRenewal.objects.get()
    autopay.housekeeping(renewal.renews_at - timedelta(days=2))
    bot = run_notices()
    target, text = bot.send_message.await_args.args
    assert target == customer.telegram_user_id and text.startswith('🔁 Your Plus renews on ')
    assert "20 000 so'm will be charged from card •••• 4821" in text
    assert bot.send_message.await_args.kwargs['reply_markup'] is not None
    bank.decline = (402, 'charge_failed')
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    _, failed = run_notices().send_message.await_args.args
    assert failed.startswith("⚠️ We couldn't charge 20 000 so'm from card •••• 4821 to renew Plus")
    assert 'not enough money' in failed and 'try again on' in failed
    bank.decline = None
    autopay.housekeeping(renewal.renews_at + timedelta(days=1, minutes=1))
    _, renewed = run_notices().send_message.await_args.args
    assert renewed.startswith('🔁 Plus renewed until ')
    assert CardCharge.objects.filter(status='paid').count() == 2


def test_without_saved_cards_a_plan_still_leads_straight_to_inpays_page(customer, bank):
    from tests.test_inpay_checkout import switch_on
    switch_on(kassa='bot')
    plans = dispatch_local(customer, text='/plans')
    assert has(plans, 'commerce_checkout_plan') and not has(plans, 'commerce_plan_choice')
    assert not has(dispatch_local(customer, text='/subscription'), 'commerce_card_remove')


@pytest.mark.parametrize('locale', ['uz', 'ru'])
def test_the_card_screens_speak_the_customers_language(settings, bank, locale):
    from apps.commerce import autopay
    settings.DEBUG = True
    settings.COMMERCE_SANDBOX_ENABLED = True
    autopay_on()
    account = chat(983010, locale)
    renew = next(button for button in buttons(plan_choice(account)) if button['label'] == CARD_COPY[locale]['pay_renew'])
    assert renew['url'] == f'https://docmaster.live/{locale}/app/billing?plan=plus&way=renew'
    saved_card(account, bank)
    choice = plan_choice(account)
    paid = dispatch_local(account, callback_data=token(dispatch_local(account, callback_data=token(
        choice, 'commerce_card_confirm', plan='plus', renew=False)), 'commerce_card_pay', plan='plus'))
    assert any(text.startswith(CARD_COPY[locale]['card_paid'].split('{')[0]) for text in texts(paid))
    assert COPY[locale]['plans'] in [button['label'] for button in buttons(paid)]
    assert autopay.active_card(account).last4 == '4821'
