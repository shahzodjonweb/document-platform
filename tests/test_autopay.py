"""Saved cards and monthly renewal through inPAY's API v2: what is charged, when, and what never is.

inPAY is a fake here (`FakeCards`): the payments of tests/test_inpay_checkout.py,
plus v2's saved cards (payment-methods), answered the way inPAY documents them.
The card's details are typed in DocMaster's own form and passed to inPAY once;
these tests also hold that they are kept nowhere.
"""
import json
import logging
import re
import secrets
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.commerce import autopay, inpay
from apps.commerce.models import AutoRenewal, CardCharge, CommerceAction, PaymentNotice, SavedCard, SubscriptionPeriod
from apps.commerce.services import effective_plan
from apps.core.errors import DomainError
from apps.core.models import StaffAlert
from operations.integrations import inpay_config, save_config
from tests.test_inpay_checkout import BOT_LIVE, KASSA_OF, LIVE, OWNER, SIGNING, TEST, FakeInpay, switch_on
from tests.test_manual_payments import customer, signed_in, staff_client

pytestmark = pytest.mark.django_db
# What a customer types, as people type it.
NUMBER, EXPIRY, PHONE = '8600 1234 1234 4821', '09/29', '+998 90 123 45 67'
DIGITS = '8600123412344821'
CODE = '4jhq5g'


def error(status, code, message='', kind='invalid_request_error'):
    return status, {'success': False, 'error': {'type': kind, 'code': code, 'message': message or code,
                                                'request_id': 'req_7f67b0b37924'}}


class FakeCards(FakeInpay):
    """inPAY with v2's saved cards: a card is sent once, a code confirms it, then it is charged by its pm_ id.

    A card belongs to the kassa whose key saved it: through another key it is
    unknown, as inPAY's ids mean something to one kassa alone.
    """

    def __init__(self):
        super().__init__()
        self.cards, self.charges, self.keys, self.sent = {}, {}, [], []
        self.next_card = 1
        self.decline = None  # (HTTP status, code) for the next charges
        self.lose = 0  # how many charge answers to lose after charging
        self.paid_amount = None  # an amount inPAY reports other than the one asked
        self.charge_status = 'succeeded'
        self.test_mode = False  # charges answered with livemode false
        self.refuse_create = None  # (HTTP status, code, inPAY's sentence) for the next cards sent
        self.create_answer = None  # (HTTP status, body) inPAY gives instead of a card

    def cancel(self, method_id):
        """The card is taken away at inPAY's side (blocked, or removed by its owner)."""
        self.cards[method_id]['status'] = 'detached'

    def __call__(self, method, path, *, headers=None, body=None, query=None):
        if not path.startswith('/api/v2/payment-methods/'):
            return super().__call__(method, path, headers=headers, body=body, query=query)
        self.calls.append((method, path))
        if self.down:
            raise inpay.Unavailable()
        headers = headers or {}
        key = str(headers.get('Authorization') or '').removeprefix('Bearer ')
        if key not in KASSA_OF:
            return error(401, 'invalid_api_key', 'Yaroqsiz API kalit.')
        action = path.removeprefix('/api/v2/payment-methods/').strip('/') or method.lower()
        self.keys.append((action, key))
        self.sent.append((method, path, body, query, headers.get('Idempotency-Key')))
        if action == 'card/create':
            if self.create_answer:
                return self.create_answer
            if self.refuse_create:
                return error(*self.refuse_create)
            assert set(body) == {'card_number', 'expire_date', 'phone'}
            assert re.fullmatch(r'\d{16}', body['card_number']) and re.fullmatch(r'\d{4}', body['expire_date'])
            assert re.fullmatch(r'998\d{9}', body['phone']) and headers.get('Idempotency-Key')
            identifier, self.next_card = f'pm_{self.next_card:020x}', self.next_card + 1
            number, expire = body['card_number'], body['expire_date']
            masked = number[:6] + '******' + number[-4:]
            self.cards[identifier] = {'status': 'pending_verification', 'key': key, 'masked': masked, 'expire': expire}
            return 200, {'success': True, 'data': {
                'card_masked': masked, 'id': identifier, 'object': 'payment_method', 'type': 'card', 'customer': None,
                'status': 'pending_verification', 'verify_code_sent': True,
                'phone_masked': body['phone'][:5] + '*****' + body['phone'][-2:], 'wait_ms': 60000,
                'card': {'brand': 'uzcard', 'last4': number[-4:], 'exp_month': int(expire[:2]), 'exp_year': 2000 + int(expire[2:]),
                         'masked': masked}, 'created': 1790511524}}
        if action == 'card/verify':
            card = self.cards.get(body['id'])
            if card is None or card['key'] != key:
                return error(404, 'resource_missing')
            if body['code'] != CODE:
                return error(400, 'invalid_code', 'Tasdiqlash kodi noto‘g‘ri.')
            card['status'] = 'active'
            return 200, {'success': True, 'data': {'id': body['id'], 'object': 'payment_method', 'status': 'active', 'card': {
                'number': card['masked'], 'expire': f"{card['expire'][:2]}/{card['expire'][2:]}", 'verify': True}}}
        if action == 'card/charge':
            idem = headers.get('Idempotency-Key')
            assert idem and body['amount'] >= 1000 and body['currency'] == 'UZS' and body['description'] and body['order_id']
            if idem in self.charges:
                return 200, self.charges[idem]
            card = self.cards.get(body['payment_method'])
            if card is None or card['status'] != 'active' or card['key'] != key:
                return error(400, 'payment_method_unverified', 'Karta SMS kod bilan tasdiqlanmagan yoki uzilgan.')
            if self.decline:
                status, code = self.decline
                return error(status, code, "Kartada mablag' yetarli emas.", 'card_error' if status == 402 else 'invalid_request_error')
            identifier = secrets.token_hex(8)
            answer = {'success': True, 'data': {
                'id': identifier, 'object': 'payment', 'amount': self.paid_amount or body['amount'], 'currency': 'UZS',
                'status': self.charge_status, 'payment_method': body['payment_method'], 'card_masked': '************' + card['masked'][-4:],
                'description': body['description'], 'receipt_id': 'rc' + identifier, 'livemode': not self.test_mode,
                'metadata': {'order_id': body['order_id']}, 'created': 1790511524}}
            self.charges[idem] = answer
            if self.lose:
                self.lose -= 1
                raise inpay.Unavailable()
            return 200, answer
        if action == 'delete':
            card = self.cards.get((query or {}).get('id'))
            if card is None or card['key'] != key:
                return error(404, 'resource_missing')
            card['status'] = 'detached'
            return 200, {'success': True, 'data': {'id': query['id'], 'object': 'payment_method', 'status': 'detached'}}
        if action == 'get':
            return 200, {'success': True, 'data': {'object': 'list', 'data': []}}
        raise AssertionError(f'Saved cards were asked something this fake does not know: {method} {path}')

    def charged(self):
        return len(self.charges)


@pytest.fixture
def bank(monkeypatch):
    fake = FakeCards()
    monkeypatch.setattr(inpay, '_call', fake)
    return fake


def autopay_on(audience='everyone', card=True):
    """Payments on in both places, and saved cards on the website's kassa, where every card is saved."""
    switch_on(kassa='bot', card=card)
    save_config('inpay', {'secret_key': LIVE, 'webhook_secret': SIGNING, 'enabled': 'true', 'autopay_enabled': 'true',
                          'autopay_audience': audience})


def saved_card(account, bank, plan=''):
    """A card the customer saved: sent, and its code confirmed (no plan bought with it unless `plan`)."""
    card, request = autopay.begin_binding(account, plan, NUMBER, EXPIRY, PHONE)
    card = autopay.complete_binding(card, *autopay.ask_binding(request))
    return autopay.apply_verify(card.pk, *autopay.ask_verify(autopay.begin_verify(account, card.id, CODE)[1]))


def renewing(account, bank, plan='plus'):
    """A customer who bought `plan` with «Pay and renew every month»."""
    card = saved_card(account, bank, plan)
    row = autopay.finish_saved(card)
    assert row.status == 'paid'
    return AutoRenewal.objects.get(account=account)


def stored_anywhere(needle):
    """Every row of every table, as text, that holds `needle`."""
    from django.apps import apps
    found = []
    for model in apps.get_models():
        for row in model.objects.all().values():
            if needle in json.dumps(row, default=str):
                found.append(model.__name__)
    return found


# ---------------------------------------------------------------- saving a card


def test_a_card_is_sent_to_inpay_once_confirmed_with_its_code_and_kept_nowhere(bank, caplog):
    caplog.set_level(logging.DEBUG)
    autopay_on()
    account = customer()
    card, request = autopay.begin_binding(account, 'plus', NUMBER, EXPIRY, PHONE)
    card = autopay.complete_binding(card, *autopay.ask_binding(request))
    # inPAY got it as it documents, with the website kassa's key and the card's own id as the Idempotency-Key.
    (method, path, body, _, idem), = bank.sent
    assert (method, path, idem) == ('POST', '/api/v2/payment-methods/card/create', str(card.id))
    assert body == {'card_number': DIGITS, 'expire_date': '0929', 'phone': '998901234567'} and bank.keys == [('card/create', LIVE)]
    assert (card.status, card.kassa, card.masked_pan, card.last4, card.expiry, card.phone_masked) == (
        'binding', 'web', '860012******4821', '4821', '09/29', '99890*****67')
    assert card.payment_method.startswith('pm_') and card.code_wait == 60 and not bank.charged()
    # A wrong code is the customer's to put right: said, nothing told to the owner.
    with pytest.raises(DomainError) as wrong:
        autopay.verify(account, card.id, '000000')
    assert (wrong.value.code, wrong.value.status) == ('card_code_refused', 422) and not StaffAlert.objects.exists()
    card, row = autopay.verify(account, card.id, CODE)
    assert (card.status, row.purpose, row.status, row.amount) == ('active', 'first', 'paid', 20_000)
    assert effective_plan(account) == 'plus' and row.payment.provider_charge_id == f'inpay-card:{row.provider_charge_id}'
    renewal = AutoRenewal.objects.get(account=account)
    assert (renewal.status, renewal.plan, renewal.card_id) == ('on', 'plus', card.id)
    assert renewal.renews_at == SubscriptionPeriod.objects.get(payment=row.payment).ends_at
    assert list(PaymentNotice.objects.filter(charge=row).values_list('kind', flat=True)) == ['card_paid']
    # The charge went to the card inPAY saved, under the charge's own id.
    method, path, body, _, idem = bank.sent[-1]
    assert path.endswith('/card/charge') and body['payment_method'] == card.payment_method and idem == str(row.id)
    assert body['description'] == 'DocMaster Plus, 30 days' and body['order_id'] == str(row.id)
    # A confirm tapped twice charges nothing more.
    assert autopay.verify(account, card.id, CODE)[1] is None and bank.charged() == 1
    # The number, and the whole phone, are in no table and no log line.
    assert stored_anywhere(DIGITS) == [] and stored_anywhere('998901234567') == []
    assert DIGITS not in caplog.text and '1234 1234' not in caplog.text


def test_card_details_are_checked_before_inpay_is_asked(bank):
    autopay_on()
    account = customer()
    for number, expiry, phone, field in (('8600 1234 1234', EXPIRY, PHONE, 'card_number'), ('8600-1234-1234-482x', EXPIRY, PHONE, 'card_number'),
                                         (NUMBER, '13/29', PHONE, 'expiry'), (NUMBER, '01/20', PHONE, 'expiry'),
                                         (NUMBER, EXPIRY, '+7 900 123 45 67', 'phone'), (NUMBER, EXPIRY, '', 'phone')):
        with pytest.raises(DomainError) as refused:
            autopay.begin_binding(account, 'plus', number, expiry, phone)
        assert (refused.value.code, refused.value.params) == ('card_details_invalid', {'field': field})
    assert not bank.sent and not SavedCard.objects.exists()
    # Typed as people type them.
    assert autopay.card_details('8600-1234-1234-4821', '0929', '90 123 45 67') == (DIGITS, '0929', '998901234567')
    assert autopay.card_details(DIGITS, '09 / 29', '998901234567')[2] == '998901234567'


def test_inpay_refusing_the_card_is_the_customers_to_fix(bank):
    autopay_on()
    bank.refuse_create = (400, 'card_not_found', "Karta topilmadi yoki SMS-xabarnoma ulanmagan")
    card, request = autopay.begin_binding(customer(), 'plus', NUMBER, EXPIRY, PHONE)
    with pytest.raises(DomainError) as refused:
        autopay.complete_binding(card, *autopay.ask_binding(request))
    assert (refused.value.code, refused.value.status) == ('card_details_refused', 422)
    assert 'SMS-xabarnoma ulanmagan' in refused.value.params['inpay']
    card.refresh_from_db()
    assert card.status == 'expired' and not card.payment_method and not StaffAlert.objects.exists()


def test_inpay_refusing_the_key_tells_the_owner_under_the_websites_section(bank):
    autopay_on()
    bank.refuse_create = (403, 'permission_denied', 'Saqlangan kartalar bu kassa uchun yoqilmagan')
    card, request = autopay.begin_binding(customer(), 'plus', NUMBER, EXPIRY, PHONE)
    with pytest.raises(DomainError) as refused:
        autopay.complete_binding(card, *autopay.ask_binding(request))
    assert refused.value.code == 'autopay_unavailable'
    alert = StaffAlert.objects.get()
    assert alert.kind == 'autopay_refused_web' and 'Automatic payments on the website (inPAY)' in alert.text
    assert 'could not save a card: permission_denied: Saqlangan kartalar bu kassa uchun yoqilmagan' in alert.text


def test_an_answer_that_is_not_a_card_tells_the_owner_what_came_back(bank):
    autopay_on()
    people = iter(range(7200, 7300))

    def failure():
        StaffAlert.objects.all().delete()
        card, request = autopay.begin_binding(customer(next(people)), 'plus', NUMBER, EXPIRY, PHONE)
        with pytest.raises(DomainError) as refused:
            autopay.complete_binding(card, *autopay.ask_binding(request))
        assert refused.value.code == 'autopay_unavailable'
        return StaffAlert.objects.get(kind='autopay_refused_web').text

    bank.create_answer = (200, {'success': True, 'data': {'status': 'pending_verification', 'card_masked': '860012******4821'}})
    assert "no card id in inPAY's answer: fields card_masked, status" in failure()
    bank.create_answer = (502, {'success': False, 'error': {'code': 'bad_gateway', 'message': 'Upstream down'}})
    assert 'provider_unavailable: HTTP 502 bad_gateway: Upstream down' in failure()
    # inPAY echoing the number back never puts it in the owner's chat.
    bank.create_answer = (400, {'success': False, 'error': {'code': 'invalid_api_key', 'message': f'Card {DIGITS} with key sk_live_abc'}})
    said = failure()
    assert DIGITS not in said and 'sk_live_abc' not in said and 'Card … with key …' in said


def test_inpay_refusing_the_code_for_the_owners_reason_reaches_the_owner(bank):
    autopay_on()
    account = customer()
    card, request = autopay.begin_binding(account, 'plus', NUMBER, EXPIRY, PHONE)
    card = autopay.complete_binding(card, *autopay.ask_binding(request))
    save_config('inpay', {'secret_key': 'sk_live_00000000000000000000', 'enabled': 'true'})
    with pytest.raises(DomainError) as refused:
        autopay.verify(account, card.id, CODE)
    assert refused.value.code == 'autopay_unavailable' and not bank.charged()
    assert 'invalid_api_key' in StaffAlert.objects.get(kind='autopay_refused_web').text
    assert SavedCard.objects.get(pk=card.pk).status == 'binding', 'the code may still be confirmed once the key is fixed'


def test_a_code_expires_and_asking_again_lets_the_card_before_it_go(bank):
    autopay_on()
    account = customer()
    first, request = autopay.begin_binding(account, 'plus', NUMBER, EXPIRY, PHONE)
    first = autopay.complete_binding(first, *autopay.ask_binding(request))
    second, request = autopay.begin_binding(account, 'plus', NUMBER, EXPIRY, PHONE)
    second = autopay.complete_binding(second, *autopay.ask_binding(request))
    first.refresh_from_db()
    assert first.status == 'expired' and second.status == 'binding' and second.payment_method != first.payment_method
    with pytest.raises(DomainError) as gone:
        autopay.verify(account, first.id, CODE)
    assert gone.value.code == 'card_code_expired'
    SavedCard.objects.filter(pk=second.pk).update(bind_expires_at=timezone.now() - timedelta(seconds=1))
    with pytest.raises(DomainError) as late:
        autopay.verify(account, second.id, CODE)
    assert late.value.code == 'card_code_expired' and not bank.charged()
    # The periodic run lets cards that never got their code go.
    SavedCard.objects.filter(pk=second.pk).update(created_at=timezone.now() - timedelta(minutes=autopay.CODE_MINUTES + 6))
    autopay.housekeeping()
    assert SavedCard.objects.get(pk=second.pk).status == 'expired'
    # Another customer's card is not theirs to confirm.
    with pytest.raises(DomainError) as theirs:
        autopay.verify(customer(7301), second.id, CODE)
    assert theirs.value.code == 'not_found'


# ---------------------------------------------------------------- charging


def test_a_lost_answer_is_asked_again_under_the_same_key_and_charged_once(bank):
    autopay_on()
    account = customer()
    card = saved_card(account, bank, 'plus')
    bank.lose = 1
    row = autopay.finish_saved(card)
    assert row.status == 'unknown' and bank.charged() == 1 and effective_plan(account) == 'free'
    assert not PaymentNotice.objects.exists(), 'the next run says how it went'
    CardCharge.objects.update(created_at=timezone.now() - timedelta(minutes=2))
    autopay.housekeeping()
    row.refresh_from_db()
    assert row.status == 'paid' and bank.charged() == 1 and effective_plan(account) == 'plus'
    assert AutoRenewal.objects.get(account=account).status == 'on'
    assert PaymentNotice.objects.get(charge=row).kind == 'card_paid'


def test_an_amount_inpay_did_not_agree_to_goes_to_the_owner(bank):
    autopay_on()
    account = customer()
    card = saved_card(account, bank, 'plus')
    bank.paid_amount = 15_000
    row = autopay.finish_saved(card)
    assert (row.status, row.failure) == ('review', 'amount_mismatch') and effective_plan(account) == 'free'
    assert StaffAlert.objects.get(kind='autopay_review_web')


def test_a_test_mode_answer_grants_nothing(bank):
    autopay_on()
    account = customer()
    card = saved_card(account, bank, 'plus')
    bank.test_mode = True
    row = autopay.finish_saved(card)
    assert (row.status, row.failure) == ('review', 'test_mode') and effective_plan(account) == 'free'
    assert 'livemode false' in StaffAlert.objects.get(kind='autopay_review_web').text


def test_a_charge_inpay_answers_as_failed_is_a_decline(bank):
    autopay_on()
    account = customer()
    card = saved_card(account, bank, 'plus')
    bank.charge_status = 'failed'
    row = autopay.finish_saved(card)
    assert (row.status, row.failure) == ('failed', autopay.DECLINED) and effective_plan(account) == 'free'
    assert PaymentNotice.objects.get(charge=row).kind == 'card_failed' and not AutoRenewal.objects.exists()


def test_a_double_tap_charges_once(bank):
    autopay_on()
    account = customer()
    card = saved_card(account, bank)
    first = autopay.charge(account, card, 'plus', 'one_tap')
    again = autopay.charge(account, card, 'plus', 'one_tap')
    assert first.pk == again.pk and bank.charged() == 1


# ---------------------------------------------------------------- renewing every month


def test_a_renewal_is_reminded_three_days_ahead_then_charged_on_the_last_day(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    first_end = renewal.renews_at
    # Four days before: nothing yet.
    autopay.housekeeping(first_end - timedelta(days=4))
    assert not PaymentNotice.objects.filter(kind='renewal_upcoming').exists()
    # Three days before: reminded once, and the plain "your plan ends" reminder is not sent.
    from apps.commerce import checkout
    for _ in range(2):
        autopay.housekeeping(first_end - timedelta(days=2))
        checkout.housekeeping(first_end - timedelta(days=2))
    assert PaymentNotice.objects.filter(renewal=renewal, kind='renewal_upcoming').count() == 1
    assert not PaymentNotice.objects.filter(kind='renewal_reminder').exists()
    # Not yet on the last day's morning... then, within its last hours, charged.
    autopay.housekeeping(first_end - timedelta(hours=7))
    assert bank.charged() == 1
    autopay.housekeeping(first_end - timedelta(hours=3))
    assert bank.charged() == 2
    row = CardCharge.objects.get(purpose='renewal')
    assert (row.status, row.amount, row.attempt) == ('paid', 20_000, 1)
    period = SubscriptionPeriod.objects.get(payment=row.payment)
    # The new month follows the old one: nothing paid for is lost.
    assert period.starts_at == first_end and period.ends_at == first_end + timedelta(days=30)
    renewal.refresh_from_db()
    assert renewal.renews_at == period.ends_at and renewal.attempts == 0
    assert PaymentNotice.objects.get(charge=row).kind == 'renewed'
    # The next month is reminded again.
    autopay.housekeeping(period.ends_at - timedelta(days=2))
    assert PaymentNotice.objects.filter(renewal=renewal, kind='renewal_upcoming').count() == 2


def test_a_declined_renewal_is_tried_after_one_and_three_days_then_stops(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    end = renewal.renews_at
    bank.decline = (402, 'charge_failed')
    autopay.housekeeping(end - timedelta(hours=3))
    renewal.refresh_from_db()
    assert (renewal.status, renewal.attempts, renewal.next_try_at) == ('on', 1, end + timedelta(days=1))
    assert PaymentNotice.objects.filter(kind='renewal_failed').count() == 1
    # Not before the day after.
    autopay.housekeeping(end + timedelta(hours=12))
    assert CardCharge.objects.filter(purpose='renewal').count() == 1
    autopay.housekeeping(end + timedelta(days=1, minutes=1))
    renewal.refresh_from_db()
    assert (renewal.attempts, renewal.next_try_at) == (2, end + timedelta(days=3))
    autopay.housekeeping(end + timedelta(days=3, minutes=1))
    renewal.refresh_from_db()
    assert (renewal.status, renewal.stopped_reason, renewal.attempts) == ('stopped', 'declined', 3)
    assert list(CardCharge.objects.filter(purpose='renewal').order_by('attempt').values_list('attempt', 'status')) == [
        (1, 'failed'), (2, 'failed'), (3, 'failed')]
    assert PaymentNotice.objects.filter(kind='renewal_failed').count() == 2
    assert PaymentNotice.objects.filter(renewal=renewal, kind='renewal_stopped').count() == 1
    # Stopped is stopped: no new month after the one first paid for.
    bank.decline = None
    autopay.housekeeping(end + timedelta(days=10))
    assert bank.charged() == 1 and SubscriptionPeriod.objects.filter(account=account).count() == 1


def test_a_renewal_that_goes_through_on_a_retry_starts_the_plan_again(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    end = renewal.renews_at
    bank.decline = (402, 'charge_failed')
    autopay.housekeeping(end - timedelta(hours=3))
    bank.decline = None
    later = end + timedelta(days=1, minutes=5)
    autopay.housekeeping(later)
    row = CardCharge.objects.get(purpose='renewal', status='paid')
    assert row.attempt == 2
    period = SubscriptionPeriod.objects.get(payment=row.payment)
    assert period.starts_at == later and period.ends_at == later + timedelta(days=30)
    renewal.refresh_from_db()
    assert (renewal.status, renewal.attempts, renewal.renews_at) == ('on', 0, period.ends_at)


def test_a_card_taken_away_at_inpay_stops_renewal_at_once(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    bank.cancel(renewal.card.payment_method)
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    renewal.refresh_from_db()
    assert (renewal.status, renewal.stopped_reason) == ('stopped', 'card_removed')
    assert SavedCard.objects.get().status == 'removed'
    assert PaymentNotice.objects.filter(renewal=renewal, kind='renewal_stopped').exists()


def test_inpay_refusing_the_key_is_the_owners_to_fix_and_no_try_is_counted(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    bank.decline = (403, 'merchant_inactive')
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    renewal.refresh_from_db()
    assert (renewal.status, renewal.attempts, renewal.failure) == ('on', 0, 'merchant_inactive')
    assert 'Test saved cards' in StaffAlert.objects.get(kind='autopay_refused_web').text
    assert not PaymentNotice.objects.filter(kind='renewal_failed').exists()


def test_time_paid_for_meanwhile_moves_the_renewal(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    card = renewal.card
    # A month paid in one tap, without renewal: the renewal waits for its end.
    autopay.charge(account, card, 'plus', 'one_tap')
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    renewal.refresh_from_db()
    assert renewal.renews_at == autopay.paid_until(account) and bank.charged() == 2


def test_a_plan_no_longer_sold_is_not_renewed(bank):
    from operations import plans as plan_settings
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    plan_settings.save('plus', {'price_uzs': ''})
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    renewal.refresh_from_db()
    assert (renewal.status, renewal.stopped_reason) == ('stopped', 'not_on_sale') and bank.charged() == 1


# ---------------------------------------------------------------- the customer's switches


def test_turning_renewal_off_and_on_and_removing_the_card(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    autopay.turn_off(account)
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    assert bank.charged() == 1 and AutoRenewal.objects.get().status == 'off'
    autopay.turn_on(account)
    assert AutoRenewal.objects.get().status == 'on'
    card = autopay.remove(account, renewal.card_id)
    assert card.status == 'removed' and bank.cards[card.payment_method]['status'] == 'detached'
    assert ('DELETE', '/api/v2/payment-methods/', None, {'id': card.payment_method}, None) in bank.sent
    assert AutoRenewal.objects.get().status == 'stopped'
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    assert bank.charged() == 1
    with pytest.raises(DomainError):
        autopay.turn_on(account)
    assert set(CommerceAction.objects.values_list('action', flat=True)) >= {
        'card.saved', 'card_charge.paid', 'renewal.on', 'renewal.off', 'card.removed'}


def test_a_card_removed_while_inpay_is_away_is_never_charged_and_told_to_inpay_later(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    bank.down = True
    card = autopay.remove(account, renewal.card_id)
    assert card.status == 'removing'
    bank.down = False
    autopay.housekeeping()
    card.refresh_from_db()
    assert card.status == 'removed' and bank.cards[card.payment_method]['status'] == 'detached'


def test_a_new_card_replaces_the_old_one_and_renewal_goes_on_from_it(bank):
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    old = renewal.card
    new = saved_card(account, bank)
    renewal.refresh_from_db()
    old.refresh_from_db()
    assert renewal.status == 'on' and renewal.card_id == new.id and old.status == 'removing'
    autopay.housekeeping(renewal.renews_at - timedelta(hours=3))
    old.refresh_from_db()
    assert old.status == 'removed' and bank.cards[old.payment_method]['status'] == 'detached'
    assert bank.charged() == 2 and bank.sent[-1][2]['payment_method'] == new.payment_method


def test_saving_a_card_is_offered_to_the_owner_alone_until_switched_to_everyone(bank, settings):
    autopay_on(audience='owner')
    assert autopay.offered(customer(OWNER)) and not autopay.offered(customer(7002))
    with pytest.raises(DomainError):
        autopay.begin_binding(customer(7002), 'plus', NUMBER, EXPIRY, PHONE)
    save_config('inpay', {'enabled': 'true', 'autopay_enabled': 'true', 'autopay_audience': 'everyone'})
    assert autopay.offered(customer(7002)) and autopay.offered(customer(7002), 'web')
    # The bot opens the card form in the mini-app: not while it cannot open (no https address).
    settings.DEBUG = True
    save_config('telegram', {'webapp_url': 'http://localhost:3000/en/app'})
    assert not autopay.offered(customer(7002), 'bot') and autopay.offered(customer(7002), 'web')
    save_config('telegram', {'webapp_url': 'https://docmaster.live/en/app'})
    # A test key moves no money: saved cards are not offered with one.
    save_config('inpay', {'secret_key': TEST, 'enabled': 'true'})
    assert not autopay.offered(customer(OWNER), 'web')
    save_config('inpay', {'secret_key': LIVE, 'enabled': 'true'})
    assert autopay.offered(customer(OWNER), 'web')
    # Switched off, nobody is offered it.
    save_config('inpay', {'enabled': 'true', 'autopay_enabled': 'false'})
    assert not autopay.offered(customer(OWNER)) and not autopay.offered(customer(OWNER), 'web')


# ---------------------------------------------------------------- the website, the admin, refunds


def test_the_website_saves_a_card_with_its_code_pays_once_and_renews(bank):
    autopay_on()
    account = customer()
    client = signed_in(account)
    assert client.get('/api/v1/billing/renewal').json()['offered'] is True
    details = {'plan': 'plus', 'card_number': NUMBER, 'expiry': EXPIRY, 'phone': PHONE}
    sent = client.post('/api/v1/billing/cards', details, content_type='application/json')
    assert sent.status_code == 201
    state = sent.json()
    assert (state['status'], state['plan'], state['phone'], state['resend_in'], state['charge'], state['bind_url']) == (
        'binding', 'plus', '99890*****67', 60, None, None)
    assert state['code_expires_at'] and DIGITS not in sent.content.decode()
    card_id = state['id']
    # Looked at again while waiting: still waiting, nothing charged.
    assert client.get(f'/api/v1/billing/cards/{card_id}').json()['status'] == 'binding' and not bank.charged()
    wrong = client.post(f'/api/v1/billing/cards/{card_id}/verify', {'code': '111111'}, content_type='application/json')
    assert wrong.status_code == 422 and wrong.json()['error']['code'] == 'card_code_refused'
    done = client.post(f'/api/v1/billing/cards/{card_id}/verify', {'code': CODE}, content_type='application/json').json()
    assert done['status'] == 'active' and done['last4'] == '4821' and done['phone'] == ''
    assert done['charge']['status'] == 'paid' and done['charge']['amount'] == 20_000 and done['charge']['renews_at']
    assert effective_plan(account) == 'plus'
    # Asked again, or the periodic run: never charged twice.
    again = client.get(f'/api/v1/billing/cards/{card_id}').json()
    autopay.housekeeping()
    assert again['charge']['id'] == done['charge']['id'] and bank.charged() == 1
    assert PaymentNotice.objects.filter(charge_id=done['charge']['id'], kind='card_paid').exists()
    shown = client.get('/api/v1/billing/renewal').json()
    assert shown['card']['here'] is True and shown['card']['last4'] == '4821' and shown['renewal']['status'] == 'on'
    # One tap from it, and a second tap is the first charge.
    paid = client.post(f'/api/v1/billing/cards/{card_id}/charge', {'plan': 'premium'}, content_type='application/json').json()
    twice = client.post(f'/api/v1/billing/cards/{card_id}/charge', {'plan': 'premium'}, content_type='application/json').json()
    assert paid['status'] == 'paid' and twice['id'] == paid['id'] and bank.charged() == 2
    # A declined charge says why.
    bank.decline = (402, 'charge_failed')
    CardCharge.objects.update(created_at=timezone.now() - timedelta(minutes=5))
    failed = client.post(f'/api/v1/billing/cards/{card_id}/charge', {'plan': 'plus'}, content_type='application/json').json()
    assert (failed['status'], failed['reason']) == ('failed', 'declined')
    # Turned off, on, and the card removed.
    off = client.delete('/api/v1/billing/renewal').json()
    assert off['renewal']['status'] == 'off' and off['can_turn_on'] is True
    assert client.post('/api/v1/billing/renewal').json()['renewal']['status'] == 'on'
    gone = client.delete(f'/api/v1/billing/cards/{card_id}').json()
    assert gone['card'] is None and AutoRenewal.objects.get().status == 'stopped'
    # Someone else's card is not theirs to look at, confirm or remove.
    other = signed_in(customer(7002))
    assert other.get(f'/api/v1/billing/cards/{card_id}').status_code == 404
    assert other.post(f'/api/v1/billing/cards/{card_id}/verify', {'code': CODE}, content_type='application/json').status_code == 404
    from django.test import Client
    assert Client().get('/api/v1/billing/renewal').status_code == 401


def test_the_website_says_what_is_wrong_with_the_card_and_refuses_without_saved_cards(bank):
    switch_on(kassa='bot', card=True)
    switch_on(kassa='web', card=True)
    client = signed_in(customer())
    details = {'plan': 'plus', 'card_number': NUMBER, 'expiry': EXPIRY, 'phone': PHONE}
    assert client.get('/api/v1/billing/renewal').json()['offered'] is False
    refused = client.post('/api/v1/billing/cards', details, content_type='application/json')
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'autopay_unavailable' and not bank.sent
    autopay_on()
    assert client.post('/api/v1/billing/cards', {**details, 'plan': 'gold'}, content_type='application/json').status_code == 400
    invalid = client.post('/api/v1/billing/cards', {**details, 'expiry': '1/2'}, content_type='application/json')
    assert invalid.status_code == 422 and invalid.json()['error']['code'] == 'card_details_invalid'
    bank.refuse_create = (400, 'invalid_card', 'Karta raqami noto‘g‘ri')
    told = client.post('/api/v1/billing/cards', details, content_type='application/json')
    assert told.status_code == 422 and told.json()['error']['code'] == 'card_details_refused'
    # Without a saved card there is nothing to renew from.
    without = client.post('/api/v1/billing/renewal')
    assert without.status_code == 409 and without.json()['error']['code'] == 'card_unavailable'


def test_the_admin_sets_saved_cards_on_the_websites_kassa_and_tests_them(bank):
    from operations.integrations import read_config
    from operations.models import IntegrationConfig
    switch_on(kassa='bot', card=True)
    # Before v2: Avto PAY's own key and "every customer" on both kassas, as the owner had them.
    for key in ('inpay', 'inpay_bot'):
        row, _ = IntegrationConfig.objects.get_or_create(pk=key)
        row.configuration = {**row.configuration, 'enabled': key == 'inpay_bot', 'autopay_enabled': True,
                             'autopay_audience': 'everyone', 'autopay_key_id': 'ap_7c41d0e9b2'}
        row.save()
    admin, _ = staff_client('Administrator')
    page = admin.get('/ops/integrations?lang=en').content.decode()
    # One section, on the website's card; the bot's card says where it is.
    assert page.count('data-testid="autopay-settings"') == 1 and page.count('data-testid="autopay-bot-note"') == 1
    assert 'ap_7c41d0e9b2' not in page and 'Avto PAY key' not in page
    # The switch carries over, but who sees it starts again with the owner alone; no live key, nothing is on.
    cfg = inpay_config('web')
    assert (cfg['autopay_enabled'], cfg['autopay_audience'], cfg['autopay_ready']) == (True, 'owner', False)
    assert 'Needs a live API v2 key' in page
    refused = admin.post('/ops/integrations', {'integration': 'inpay', 'action': 'save', 'enabled': 'true', 'secret_key': TEST,
                                               'autopay_enabled': 'true', 'autopay_audience': 'owner'})
    assert refused.status_code == 200 and 'live API v2 key (sk_live_…) saved first' in refused.content.decode()
    saved = admin.post('/ops/integrations', {'integration': 'inpay', 'action': 'save', 'enabled': 'true', 'secret_key': LIVE,
                                             'autopay_enabled': 'true', 'autopay_audience': 'owner'})
    assert saved.status_code == 302
    cfg, secret = read_config('inpay')
    assert 'autopay_key_id' not in cfg and 'autopay_secret' not in secret and cfg['cards_audience'] == 'owner'
    assert inpay_config('web')['autopay_ready'] and 'shown only to you' in admin.get('/ops/integrations?lang=en').content.decode()
    tested = admin.post('/ops/integrations', {'integration': 'inpay', 'action': 'test_autopay'})
    assert tested.status_code == 302 and 'autopay_connected' in tested['Location']
    assert bank.sent[-1][:4] == ('GET', '/api/v2/payment-methods/', None, {'limit': 1}) and bank.keys[-1] == ('get', LIVE)
    # The bot's kassa has no saved cards of its own to test.
    assert admin.post('/ops/integrations', {'integration': 'inpay_bot', 'action': 'test_autopay'}).status_code == 200
    for lang in ('uz', 'ru'):
        assert admin.get(f'/ops/integrations?lang={lang}').status_code == 200
    assert BOT_LIVE not in page and LIVE not in admin.get('/ops/integrations?lang=en').content.decode()


def test_a_refunded_card_charge_takes_the_plan_back_and_turns_renewal_off(bank):
    from apps.commerce import checkout
    autopay_on()
    account = customer()
    renewal = renewing(account, bank)
    row = CardCharge.objects.get()
    admin, user = staff_client('Administrator')
    page = admin.get(f'/ops/payments/{row.payment_id}?lang=en')
    assert page.status_code == 200 and f'card {row.provider_charge_id}' in page.content.decode()
    checkout.refund(row.payment, user, 'Customer asked')
    row.refresh_from_db()
    renewal.refresh_from_db()
    assert row.status == 'refunded' and effective_plan(account) == 'free'
    assert (renewal.status, renewal.stopped_reason) == ('off', 'refund')
