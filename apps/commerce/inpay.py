"""inPAY (inpay.uz): the payment page a customer is sent to, and what inPAY says happened.

inPAY has two APIs, and which one is spoken follows from the credentials the
owner saved (operations.integrations.inpay_config):

- v2, with a secret key (`sk_live_…`, or `sk_test_…` for its simulator):
  payments are opened with an Idempotency-Key and webhooks are signed.
- v1, the classic one, with a merchant id and token: a bearer token is fetched
  once a day, and its webhooks carry no signature.

Nothing here decides anything or touches the database. `open_payment` opens a
payment and returns its page, `fetch` asks inPAY where a payment stands, and
`signature_ok` checks a webhook. What a payment means for a plan is decided in
apps/commerce/checkout.py, and only ever from `fetch`: a webhook says a payment
moved, inPAY's own answer says where to.
"""
import hashlib
import hmac
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = 'https://inpay.uz'
TIMEOUT = 8
# A webhook older than this is not acted on (inPAY's own rule for its signature).
SIGNATURE_AGE = 300
BEARER_SECONDS = 23 * 3600
# v1 takes 100 requests an hour from one address, for everything. We stop short
# of that, and checks on a payment's status stop sooner still, so a customer
# can always open a payment within the hour.
V1_HOURLY = 90
V1_STATUS_HOURLY = 65
_ID = re.compile(r'[A-Za-z0-9_-]{6,64}')
# Said on every request. inpay.uz sits behind Cloudflare, which by 2026-12-12
# turns Python's own "Python-urllib/3.x" away (403, error 1010,
# browser_signature_banned) before inPAY sees the request: every payment,
# status check and saved card failed until this was sent instead.
USER_AGENT = 'DocMaster/1.0'
# The fiscal receipt's MXIK (ИКПУ) code, its package code and the VAT rate,
# from tasnif.soliq.uz. inPAY refuses to open a payment without them from
# 2026-12-20 00:00 Tashkent (`fiscal_items_required`); a kassa with no default
# MXIK in its cabinet is refused from 2026-12-15 (`fiscal_mxik_required`).
# The owner's choice on 2026-12-14, also each kassa's cabinet default:
# «Uchinchi shaxslarga dasturiy ta'minotdan foydalanish imkoniyatini berish
# xizmatlari» (access to software for third parties), package «xizmat (marta)»,
# no VAT (the company pays turnover tax). The admin can save another per kassa.
FISCAL = {'mxik': '10305008002000000', 'package_code': '1514296', 'vat_percent': 0}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer, not somewhere to go: the key in the request's header never leaves inpay.uz."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


KEYS_IN_TEXT = re.compile(r'(sk_live_|sk_test_|whsec_|ap_)[A-Za-z0-9_-]+')
# A card number (or any long run of digits) inPAY might echo back: never kept, never shown.
DIGITS_IN_TEXT = re.compile(r'\d(?:[ -]?\d){11,}')


def _plain(text, limit=200):
    """Text for the owner's eyes: one line, short, and never a key or a card number inPAY might echo back."""
    return ' '.join(DIGITS_IN_TEXT.sub('…', KEYS_IN_TEXT.sub('…', text)).split())[:limit] if isinstance(text, str) else ''


class Unavailable(Exception):
    """inPAY did not answer, or answered with something that may pass: worth asking again.

    `reason` is 'rate_limited' when inPAY's request limit (or our own share of
    it) is spent: that too passes, within the hour, but the owner should know.
    `detail` says what came back instead of an answer, for the owner only: a
    card page that kept failing this way went unexplained (2026-12-12).
    """

    def __init__(self, reason='unavailable', detail=''):
        self.reason, self.detail = reason, _plain(detail)
        super().__init__(reason)


class Refused(Exception):
    """inPAY understood and said no. `code` is inPAY's own word for why, `message` its own sentence about it.

    The code is what we act on and keep. The sentence is for the owner only:
    a code inPAY does not document (MAX_AMOUNT, 2026-12-11) says little alone.
    """

    def __init__(self, code, status=400, message=''):
        self.code, self.status = str(code or 'refused')[:64], status
        # Shown in the admin and the owner's Telegram: a key or a card number inPAY might echo back is never part of it.
        self.message = _plain(message)
        super().__init__(self.code)

    def said(self):
        """'MAX_AMOUNT: <inPAY's sentence>', or the code alone when inPAY gave no sentence."""
        return f'{self.code}: {self.message}' if self.message and self.message != self.code else self.code

    def owners(self):
        """Whether only the owner can put this right (the key, the kassa, a permission), not the customer."""
        return self.status in (401, 403) or self.code in OWNER_CODES


# Refusals that are about the owner's key or kassa, whatever HTTP status they come with.
OWNER_CODES = {'invalid_api_key', 'merchant_inactive', 'ip_not_whitelisted', 'not_configured', 'permission_denied',
               'idempotency_key_reused', 'livemode_mismatch'}


def _call(method, path, *, headers=None, body=None, query=None):
    """One request to inPAY: (HTTP status, parsed JSON). Network trouble is Unavailable."""
    url = BASE + path + ('?' + urllib.parse.urlencode(query) if query else '')
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        'Accept': 'application/json', 'User-Agent': USER_AGENT,
        **({'Content-Type': 'application/json'} if data is not None else {}), **(headers or {})})
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            status, raw = response.status, response.read(262144)
    except urllib.error.HTTPError as error:
        status = error.code
        try:
            raw = error.read(262144)
        except Exception:
            raise Unavailable(detail=f'HTTP {status}, no body') from None
    except Exception as error:
        raise Unavailable(detail=f"{type(error).__name__} {getattr(error, 'reason', '')}") from None
    try:
        parsed = json.loads(raw or b'{}')
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        # A gateway page instead of JSON: inPAY is not itself right now.
        raise Unavailable(detail=f"HTTP {status}, not JSON: {(raw or b'').decode('utf-8', 'replace')[:120]}")
    return status, parsed


def _answer(status, parsed):
    """The body of an answer that succeeded; otherwise Refused or Unavailable."""
    if 200 <= status < 300 and parsed.get('success') is not False:
        return parsed
    error = parsed.get('error') if isinstance(parsed.get('error'), dict) else {}
    code = error.get('code') or parsed.get('error_code') or f'http_{status}'
    said = error.get('message') or parsed.get('message') or parsed.get('detail') or parsed.get('title')
    # Too many requests and inPAY's own faults pass by themselves.
    if status == 429 or code in ('RATE_LIMIT_EXCEEDED', 'rate_limited', 'rate_limit_exceeded'):
        raise Unavailable('rate_limited', f'HTTP {status} {code}')
    if status >= 500 or code == 'TRANSACTION_SAVE_FAILED':
        raise Unavailable(detail=f'HTTP {status} {code}' + (f': {said}' if isinstance(said, str) and said else ''))
    # Cloudflare in front of inPAY answers in its own shape (error_code 1010, title, detail): its detail is the sentence.
    raise Refused(code, status, said)


# Where inPAY's own payment pages are.
PAY_HOSTS = ('inpay.uz',)


def _secure_page(url, hosts=PAY_HOSTS):
    """inPAY's own https page, or nothing: this address is handed to a customer to pay on."""
    try:
        parts = urllib.parse.urlsplit(str(url or ''))
    except ValueError:
        return ''
    host = (parts.hostname or '').lower()
    if parts.scheme != 'https' or parts.username or not any(host == name or host.endswith('.' + name) for name in hosts):
        return ''
    return str(url)


def _whole(amount):
    """An amount of so'm as inPAY writes it (15000, 15000.0 or "15000.00") as a whole number, or None."""
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return None
    return int(value) if value >= 0 and value == int(value) else None


# ---- v1: merchant id and token, a bearer token a day -----------------------------------------

def _spend(kind):
    """Count one v1 request against the last hour, or refuse it when this kind's share is spent.

    Counted in ten-minute buckets and summed over the last seven, so no stretch
    of sixty minutes, wherever it starts, holds more than the share. Kept where
    every process counts, so the API, the bot and the cleanup share one budget.
    With that store away nothing is refused: inPAY's own limit still answers,
    and is reported.
    """
    from django.core.cache import caches
    cache, bucket = caches['limits'], int(time.time()) // 600
    keys = [f'inpay:v1:calls:{bucket - back}' for back in range(7)]
    try:
        used = sum(value or 0 for value in cache.get_many(keys).values())
    except Exception:
        return
    if used >= (V1_HOURLY if kind == 'open' else V1_STATUS_HOURLY):
        raise Unavailable('rate_limited', f"our own share of inPAY's hourly requests is spent ({used} in the last hour)")
    try:
        if not cache.add(keys[0], 1, 4500):
            cache.incr(keys[0])
    except Exception:
        pass


def _bearer_key(cfg):
    digest = hashlib.sha256(f"{cfg['merchant_id']}:{cfg['merchant_token']}".encode()).hexdigest()[:24]
    return f'inpay:bearer:{digest}'


def _bearer(cfg, fresh=False):
    """The day's bearer token, kept where every process finds it: fetching one counts against inPAY's hourly limit."""
    from django.core.cache import caches
    cache, key = caches['limits'], _bearer_key(cfg)
    try:
        token = None if fresh else cache.get(key)
    except Exception:
        token = None
    if token:
        return token
    _spend('open')
    parsed = _answer(*_call('GET', '/api/v1/authorization/', query={
        'merchant_id': cfg['merchant_id'], 'merchant_token': cfg['merchant_token']}))
    token = parsed.get('bearer_token')
    if not isinstance(token, str) or not token:
        raise Unavailable()
    try:
        cache.set(key, token, BEARER_SECONDS)
    except Exception:
        pass
    return token


def _v1(cfg, method, path, kind, **request):
    """A v1 call with the bearer token; a token inPAY no longer takes is fetched again, once."""
    for fresh in (False, True):
        headers = {'Authorization': 'Bearer ' + _bearer(cfg, fresh)}
        _spend(kind)
        try:
            return _answer(*_call(method, path, headers=headers, **request))
        except Refused as refused:
            if refused.code != 'INVALID_TOKEN' or fresh:
                raise
    raise Unavailable()


# ---- what the rest of the code calls ---------------------------------------------------------

def open_payment(cfg, *, reference, amount, description, return_url='', webhook_url=''):
    """Open a payment of `amount` so'm; returns {'id', 'url', 'live'}.

    `reference` is our own id for it. v2 takes it as the Idempotency-Key, so a
    request repeated after a lost answer opens nothing twice, and carries it
    back in every answer about the payment. An address left empty is not sent:
    inPAY then uses the one saved on the kassa, or its own page.
    """
    addresses = {'return_url': return_url} if return_url else {}
    # inPAY's short form: one receipt line for the whole amount, named by `description`.
    receipt = fiscal(cfg)
    if cfg['api'] == 'v2':
        parsed = _answer(*_call('POST', '/api/v2/payments/', headers={
            'Authorization': 'Bearer ' + cfg['secret_key'], 'Idempotency-Key': reference}, body={
            'amount': amount, 'currency': 'UZS', 'description': description, **addresses, **receipt,
            **({'webhook_url': webhook_url} if webhook_url else {}), 'metadata': {'checkout': reference}}))
        data = parsed.get('data') if isinstance(parsed.get('data'), dict) else {}
        identifier, url, live = data.get('id'), data.get('checkout_url'), data.get('livemode') is not False
    elif cfg['api'] == 'v1':
        parsed = _v1(cfg, 'POST', '/api/v1/create/', 'open', body={
            'merchant_id': str(cfg['merchant_id']), 'token': cfg['merchant_token'], 'amount': amount,
            'description': description, **addresses, **receipt, **({'callback_url': webhook_url} if webhook_url else {})})
        identifier, url, live = parsed.get('order_id'), parsed.get('pay_url'), True
    else:
        raise Refused('not_configured')
    url = _secure_page(url)
    if not isinstance(identifier, str) or not _ID.fullmatch(identifier) or not url:
        raise Unavailable()
    return {'id': identifier, 'url': url, 'live': live}


def fiscal(cfg):
    """The receipt fields sent with a payment: the kassa's saved code, else FISCAL.

    Saved-card charges send none: inPAY takes the kassa's default MXIK for them
    and does not ask for a code in the request.
    """
    saved = cfg.get('fiscal') if isinstance(cfg.get('fiscal'), dict) else {}
    # A package code belongs to its MXIK: the two are taken together, never one of each.
    code = saved if saved.get('mxik') and saved.get('package_code') else FISCAL
    vat = saved.get('vat_percent')
    return {'mxik': str(code['mxik']), 'package_code': str(code['package_code']),
            'vat_percent': vat if type(vat) is int and vat in (0, 12) else FISCAL['vat_percent']}


_V2_STATES = {'succeeded': 'paid', 'failed': 'failed', 'canceled': 'cancelled'}
_V1_STATES = {'success': 'paid', 'failed': 'failed', 'cancelled': 'cancelled'}


def fetch(cfg, api, identifier):
    """Where inPAY says a payment stands.

    {'state': 'pending' | 'paid' | 'failed' | 'cancelled', 'amount': so'm or None,
     'currency', 'live', 'reference': our id when inPAY carries it, 'receipt': fiscal receipt link}
    """
    if not _ID.fullmatch(str(identifier or '')):
        raise Refused('invalid_id')
    if api == 'v2' and cfg.get('secret_key'):
        parsed = _answer(*_call('GET', f'/api/v2/payments/{identifier}', headers={
            'Authorization': 'Bearer ' + cfg['secret_key']}))
        data = parsed.get('data') if isinstance(parsed.get('data'), dict) else {}
        metadata = data.get('metadata') if isinstance(data.get('metadata'), dict) else {}
        if data.get('id') != identifier:
            raise Unavailable()
        return {'state': _V2_STATES.get(data.get('status'), 'pending'), 'amount': _whole(data.get('amount')),
                'currency': str(data.get('currency') or 'UZS').upper(), 'live': data.get('livemode') is not False,
                'reference': str(metadata.get('checkout') or '') or None, 'receipt': _receipt(data.get('fiscal_url'))}
    if api == 'v1' and cfg.get('merchant_id') and cfg.get('merchant_token'):
        parsed = _v1(cfg, 'GET', '/api/v1/transactions/', 'status', query={'order_id': identifier})
        if parsed.get('order_id') != identifier:
            raise Unavailable()
        return {'state': _V1_STATES.get(parsed.get('status'), 'pending'), 'amount': _whole(parsed.get('amount')),
                'currency': 'UZS', 'live': True, 'reference': None, 'receipt': ''}
    # The credentials this payment was opened with are gone: nobody can be asked.
    raise Refused('not_configured')


def _receipt(url):
    """A fiscal receipt link on the tax committee's own site, or ''."""
    try:
        parts = urllib.parse.urlsplit(str(url or ''))
    except ValueError:
        return ''
    host = (parts.hostname or '').lower()
    return str(url) if parts.scheme == 'https' and (host == 'soliq.uz' or host.endswith('.soliq.uz')) else ''


def signature_state(secret, header, raw, now=None):
    """How a v2 webhook is signed: `t=<unix>,v1=<hex>` over "<t>.<raw body>".

    'valid': by inPAY, lately. 'stale': by inPAY, but long ago, which a retry
    sent with its first timestamp would be as well as a replay; either way the
    payment is only looked up, so it is listened to like an unsigned webhook.
    'invalid': not by inPAY.
    """
    parts = dict(part.strip().split('=', 1) for part in str(header or '').split(',') if '=' in part)
    stamp, given = parts.get('t', ''), parts.get('v1', '').strip().lower()
    if not secret or not stamp.isascii() or not stamp.isdigit() or not given:
        return 'invalid'
    expected = hmac.new(secret.encode(), stamp.encode() + b'.' + raw, hashlib.sha256).hexdigest()
    try:
        if not hmac.compare_digest(expected.encode(), given.encode()):
            return 'invalid'
    except (TypeError, ValueError, UnicodeError):
        return 'invalid'
    return 'valid' if abs((now if now is not None else time.time()) - int(stamp)) <= SIGNATURE_AGE else 'stale'


def signature_ok(secret, header, raw, now=None):
    """Whether a v2 webhook was signed by inPAY, lately."""
    return signature_state(secret, header, raw, now) == 'valid'


def webhook_claim(payload):
    """What a webhook says happened: 'paid', 'failed', or None. Only ever a reason to ask inPAY."""
    if not isinstance(payload, dict):
        return None
    if payload.get('object') == 'event':
        kind = str(payload.get('type') or '')
        return 'paid' if kind == 'payment.succeeded' else 'failed' if kind in ('payment.failed', 'payment.canceled') else None
    status = payload.get('status')
    return 'paid' if status == 'success' else 'failed' if status in ('failed', 'cancelled') else None


def webhook_payment(payload):
    """The id of the payment a webhook is about, in either API's shape; None when it is about something else."""
    if not isinstance(payload, dict):
        return None
    if payload.get('object') == 'event':
        if not str(payload.get('type') or '').startswith('payment.'):
            return None
        data = payload.get('data') if isinstance(payload.get('data'), dict) else {}
        subject = data.get('object') if isinstance(data.get('object'), dict) else {}
        identifier = subject.get('id')
    else:
        identifier = payload.get('order_id')
    return identifier if isinstance(identifier, str) and _ID.fullmatch(identifier) else None


def check(cfg):
    """One harmless call that proves the saved credentials work: {'live': bool}."""
    if cfg['api'] == 'v2':
        parsed = _answer(*_call('GET', '/api/v2/balance/', headers={'Authorization': 'Bearer ' + cfg['secret_key']}))
        data = parsed.get('data') if isinstance(parsed.get('data'), dict) else {}
        return {'live': data.get('livemode') is not False}
    if cfg['api'] == 'v1':
        _bearer(cfg, fresh=True)
        return {'live': True}
    raise Refused('not_configured')


# ---- saved cards (API v2): typed in DocMaster's own form, kept by inPAY ---------------------
#
# The owner moved saved cards to API v2 on 2026-12-12 (v1's Avto PAY page never
# saved one). v2 has no page of inPAY's for this: the customer types the card
# number, its expiry and the phone its SMS go to in DocMaster's form, we pass
# them to inPAY once (`create_card`) and inPAY texts a code to that phone.
# The number is never stored, logged or sent anywhere else: inPAY keeps the
# card and gives us its id (`pm_…`). Every call uses the kassa's own v2 key.

_METHOD = re.compile(r'pm_[A-Za-z0-9]{6,60}')
_CHARGE_STATES = {'succeeded': 'paid', 'failed': 'failed', 'canceled': 'failed'}


def _v2(cfg, method, path, *, body=None, query=None, idem_key=''):
    """One v2 request with the kassa's secret key: the answer's `data`, or Refused / Unavailable."""
    if cfg.get('api') != 'v2' or not cfg.get('secret_key'):
        raise Refused('not_configured')
    headers = {'Authorization': 'Bearer ' + cfg['secret_key'], **({'Idempotency-Key': idem_key} if idem_key else {})}
    parsed = _answer(*_call(method, '/api/v2' + path, headers=headers, body=body, query=query))
    data = parsed.get('data')
    return data if isinstance(data, dict) else {}


def _fields(data):
    """What an answer held, by name only, for the owner when it is not as documented."""
    return ', '.join(sorted(map(str, data))) or 'none'


def _expiry(card):
    """'09/29' from inPAY's card details, or ''."""
    month, year = card.get('exp_month'), card.get('exp_year')
    if type(month) is int and type(year) is int and 1 <= month <= 12:
        return f'{month:02d}/{year % 100:02d}'
    expire = str(card.get('expire') or '')
    return expire[:5] if re.fullmatch(r'\d\d/\d\d', expire[:5]) else ''


def create_card(cfg, *, number, expiry, phone, idem_key):
    """Begin saving a card: inPAY texts a code to `phone`. {'id', 'masked', 'expiry', 'phone', 'wait'}.

    `number` is 16 digits, `expiry` MMYY, `phone` 998XXXXXXXXX. `wait` is how
    many seconds before another code may be asked for. The card can be charged
    only once the code is confirmed (`verify_card`).
    """
    data = _v2(cfg, 'POST', '/payment-methods/card/create',
               body={'card_number': number, 'expire_date': expiry, 'phone': phone}, idem_key=idem_key)
    identifier = data.get('id')
    if not isinstance(identifier, str) or not _METHOD.fullmatch(identifier):
        raise Unavailable(detail=f"no card id in inPAY's answer: fields {_fields(data)}")
    card = data.get('card') if isinstance(data.get('card'), dict) else {}
    wait = data.get('wait_ms')
    return {'id': identifier, 'masked': _plain_masked(data.get('card_masked') or card.get('masked')),
            'expiry': _expiry(card), 'phone': str(data.get('phone_masked') or '')[:20],
            'wait': min(600, max(0, wait // 1000)) if type(wait) is int else 60}


def _plain_masked(value):
    """A masked card number as inPAY writes it ('860012******4821'): never more than six and four digits shown."""
    text = str(value or '')[:32]
    digits = sum(c.isdigit() for c in text)
    return text if digits <= 10 else ''


def verify_card(cfg, *, method_id, code):
    """Confirm the code the customer got: {'state': 'active' | 'pending', 'masked', 'expiry'}."""
    data = _v2(cfg, 'POST', '/payment-methods/card/verify', body={'id': method_id, 'code': code})
    if data.get('id') not in (None, method_id):
        raise Unavailable(detail=f"another card in inPAY's answer: fields {_fields(data)}")
    card = data.get('card') if isinstance(data.get('card'), dict) else {}
    return {'state': 'active' if data.get('status') == 'active' else 'pending',
            'masked': _plain_masked(card.get('number') or card.get('masked')), 'expiry': _expiry(card)}


def charge_card(cfg, *, method_id, amount, idem_key, description, order_id):
    """Charge a saved card, without the customer: {'charge_id', 'state': 'paid' | 'failed' | 'pending', 'amount', 'live', 'receipt'}.

    `idem_key` makes a repeat safe for a day: the same key returns the first
    answer, so a request whose answer was lost is sent again with it, never a
    new one. A decline is Refused('charge_failed', 402); a card no longer
    usable is Refused('payment_method_unverified').
    """
    data = _v2(cfg, 'POST', '/payment-methods/card/charge', body={
        'payment_method': method_id, 'amount': amount, 'currency': 'UZS', 'description': description,
        'order_id': order_id}, idem_key=idem_key)
    identifier = data.get('id')
    if not isinstance(identifier, str) or not _ID.fullmatch(identifier):
        raise Unavailable(detail=f"no payment id in inPAY's answer: fields {_fields(data)}")
    return {'charge_id': identifier, 'state': _CHARGE_STATES.get(data.get('status'), 'pending'),
            'amount': _whole(data.get('amount')), 'live': data.get('livemode') is not False,
            'receipt': str(data.get('receipt_id') or '')[:64]}


def detach_card(cfg, *, method_id):
    """Take a saved card away at inPAY: nothing can be charged to it afterwards."""
    _v2(cfg, 'DELETE', '/payment-methods/', query={'id': method_id})


def check_cards(cfg):
    """One harmless call that proves the key may use saved cards (the admin's «Test»)."""
    _v2(cfg, 'GET', '/payment-methods/', query={'limit': 1})


def webhook_secret(cfg):
    """The secret inPAY signs this kassa's webhooks with. inPAY gives it to a live v2 key only."""
    parsed = _answer(*_call('GET', '/api/v2/webhooks/secret/', headers={'Authorization': 'Bearer ' + cfg['secret_key']}))
    data = parsed.get('data') if isinstance(parsed.get('data'), dict) else {}
    secret = data.get('secret')
    return secret if isinstance(secret, str) and secret.startswith('whsec_') else ''
