"""Admin-managed credentials. Never put tokens in URLs returned to clients or logs."""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit
from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from apps.core.errors import DomainError
from .models import IntegrationConfig

_process = None
_lock = threading.Lock()

def cipher():
    legacy = Fernet(base64.urlsafe_b64encode(hashlib.sha256((settings.SECRET_KEY + ':integration-secrets-v1').encode()).digest()))
    configured=os.getenv('INTEGRATION_ENCRYPTION_KEY','')
    if configured:return Fernet(configured.encode())
    if not settings.DEBUG:return legacy
    # Persist a random local key outside Git even when the demo signing key is used.
    root=settings.PRIVATE_STORAGE_ROOT
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=root/'integration.key'
    try:
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:pass
    else:
        with os.fdopen(fd,'wb') as output:output.write(Fernet.generate_key())
    # Legacy reader preserves drafts created before local key provisioning.
    return MultiFernet([Fernet(path.read_bytes()),legacy])

def read_config(key):
    row = IntegrationConfig.objects.filter(pk=key).first()
    if not row: return {}, {}
    secrets = json.loads(cipher().decrypt(bytes(row.encrypted_secrets))) if row.encrypted_secrets else {}
    return row.configuration, secrets

def telegram_config():
    cfg, secret = read_config('telegram')
    return {'token':secret.get('token') or settings.TELEGRAM_BOT_TOKEN,
            'username':cfg.get('username') or settings.TELEGRAM_BOT_USERNAME,
            'webhook_secret':secret.get('webhook_secret') or settings.TELEGRAM_WEBHOOK_SECRET,
            'webapp_url':cfg.get('webapp_url') or settings.TELEGRAM_WEBAPP_URL}

# The words on the one button kept below the message field, the chat's keyboard (the owner's,
# 2026-11-28): it opens the web app inside Telegram, signed in (telegram/keyboard.py).
MENU_BUTTON_TEXT = 'DOC Master mini-app'

def mini_app_ready(cfg=None):
    """Whether the bot opens the web app inside Telegram (a Mini App): always, at an address Telegram takes (https).

    There is no switch: customers use the bot and the app side by side. Telegram
    refuses a web_app button at any other address (a local http one), and the
    bot then keeps its browser links and its command list.
    """
    cfg = cfg or telegram_config()
    return str(cfg.get('webapp_url') or '').startswith('https://')

def menu_button(cfg=None):
    """The chat menu button as the Bot API takes it: Telegram's Menu, the command list.

    The app's button is below the message field (telegram/keyboard.py), as the owner
    asked: an app button here, with its words, took the field's room on a phone.
    """
    return {'type':'commands'}

def app_launch_url(token, cfg=None):
    """The app's address with the keyboard button's sign-in (apps.core.identity.keyboard_token) as `tg_launch`."""
    cfg = cfg or telegram_config()
    parts = urlsplit(cfg['webapp_url'])
    query = urlencode([*parse_qsl(parts.query, keep_blank_values=True), ('tg_launch', token)])
    return parts._replace(query=query).geturl()

def apply_menu_button():
    """Show the saved menu button in every chat now, not at the bot's next start. Best effort: False when Telegram
    could not be told, and the bot sets it again when it starts."""
    cfg=telegram_config()
    if not cfg['token']: return False
    try:
        req=urllib.request.Request('https://api.telegram.org/bot'+cfg['token']+'/setChatMenuButton',
                                   data=json.dumps({'menu_button':menu_button(cfg)}).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=10) as response: return bool(json.loads(response.read(65536)).get('ok'))
    except Exception: return False

# What the new editors run on, all off until the owner turns them on, and the
# seconds of free work one account may use a day. Editable at /ops/editor
# (editor_settings.py); the environment answers until the first save there.
EDITOR_FLAGS = ('editor_v2','pdfcraft','text_edit','deck_editor','edit_buttons','count_once','photos_task','vector_blackout')
EDITOR_BUDGETS = {'inspect':120,'text_check':90,'preview':120,'render_deck':300,'photos':600,'paid_multiplier':3}

def _env_budget(name, default):
    try: return int(os.getenv(f'EDITOR_BUDGET_{name.upper()}',''))
    except ValueError: return default

def editor_config():
    cfg, _ = read_config('editor')
    return {**{name:cfg[name] if isinstance(cfg.get(name),bool) else os.getenv(f'EDITOR_FLAG_{name.upper()}','0')=='1' for name in EDITOR_FLAGS},
            **{name:cfg[name] if type(cfg.get(name)) is int else _env_budget(name,default) for name,default in EDITOR_BUDGETS.items()}}

def editor_flags():
    """The switches alone: what `/studio/config` tells the web. The budgets are the server's business."""
    config = editor_config()
    return {name:config[name] for name in EDITOR_FLAGS}

def ai_config():
    cfg, secret = read_config('ai')
    return {'mode':cfg.get('mode','local_fixture' if settings.DEBUG else 'disabled'),
            'model':cfg.get('model') or os.getenv('AI_MODEL',''),
            'image_model':cfg.get('image_model') or os.getenv('AI_IMAGE_MODEL',''),
            'api_key':secret.get('api_key') or os.getenv('OPENAI_API_KEY',''),
            # How calls are tuned (apps/studio/tuning.py): '' leaves a setting out.
            'writing_effort':cfg.get('writing_effort',''),'photo_effort':cfg.get('photo_effort','low'),
            'service_tier':cfg.get('service_tier',''),
            # Long new documents planned, then written in parts side by side (provider.generate).
            'parallel_parts':cfg.get('parallel_parts') is True,
            # Facts looked up on the web when a document needs them (apps/studio/research.py): on unless switched off.
            'web_research':cfg.get('web_research') is not False,
            # New Uzbek decks edited, checked and proofread once written (apps/studio/deck_review.py): on unless switched
            # off, and the model that checks their facts, '' for the one that wrote them.
            'uzbek_review':cfg.get('uzbek_review') is not False,'expert_model':cfg.get('expert_model','')}

def _boolean(value):
    if value is True or value in ('true', '1', 'on'): return True
    if value is False or value in ('false', '0', 'off', '', None): return False
    raise DomainError('invalid_parameters')

def _web_origin(url):
    try:
        parsed = urlsplit(url)
        valid = (parsed.hostname and not parsed.username and not parsed.password
                 and (parsed.port is None or 1 <= parsed.port <= 65535)
                 and not any(ord(c) < 33 or ord(c) == 127 for c in url))
        secure = parsed.scheme == 'https' or (settings.DEBUG and parsed.scheme == 'http'
                                             and parsed.hostname in ('localhost', '127.0.0.1', '::1'))
        if not valid or not secure: raise ValueError()
        return parsed, (parsed.scheme, parsed.hostname.lower(), parsed.port or (443 if parsed.scheme == 'https' else 80))
    except (ValueError, TypeError): raise DomainError('invalid_google_redirect') from None

def _validate_google(cfg, secrets, webapp_url):
    client_id = cfg.get('client_id', '')
    if client_id and not re.fullmatch(r'[A-Za-z0-9_-]{1,220}\.apps\.googleusercontent\.com', client_id):
        raise DomainError('invalid_google_client_id')
    redirect = cfg.get('redirect_uri', '')
    if redirect:
        callback, origin = _web_origin(redirect)
        _, web_origin = _web_origin(webapp_url)
        if origin != web_origin or callback.path != '/api/v1/auth/google/callback' or callback.query or callback.fragment:
            raise DomainError('invalid_google_redirect')
    if cfg.get('enabled') and not (client_id and secrets.get('client_secret') and redirect):
        raise DomainError('google_not_configured')

def google_config():
    cfg, secret = read_config('google')
    webapp_url = telegram_config()['webapp_url']
    parsed = urlsplit(webapp_url)
    redirect_uri = cfg.get('redirect_uri') or f'{parsed.scheme}://{parsed.netloc}/api/v1/auth/google/callback'
    result = {'enabled': cfg.get('enabled', False), 'client_id': cfg.get('client_id', ''),
              'client_secret': secret.get('client_secret', ''), 'redirect_uri': redirect_uri,
              'webapp_url': webapp_url}
    configured = bool(result['client_id'] and result['client_secret'] and redirect_uri)
    try: _validate_google(result, secret, webapp_url)
    except DomainError: configured = False
    return {**result, 'configured': configured, 'ready': bool(result['enabled'] and configured)}

def email_config():
    cfg, secret = read_config('email')
    result = {'enabled': cfg.get('enabled', False), 'host': cfg.get('host', ''), 'port': cfg.get('port', 587),
              'username': cfg.get('username', ''), 'password': secret.get('password', ''),
              'use_tls': cfg.get('use_tls', True), 'use_ssl': cfg.get('use_ssl', False),
              'from_email': cfg.get('from_email', '')}
    configured = bool(result['host'] and result['from_email'] and (not result['username'] or result['password'])
                      and not (result['use_tls'] and result['use_ssl'])
                      and (settings.DEBUG or result['use_tls'] or result['use_ssl']))
    return {**result, 'configured': configured, 'ready': bool(result['enabled'] and configured)}

# Cloudflare's published dummy credentials must never become production protection.
# https://developers.cloudflare.com/turnstile/troubleshooting/testing/
_TURNSTILE_TEST_SITE_KEYS = frozenset({
    '1x00000000000000000000AA', '2x00000000000000000000AB',
    '1x00000000000000000000BB', '2x00000000000000000000BB',
    '3x00000000000000000000FF',
})
_TURNSTILE_TEST_SECRET_KEYS = frozenset({
    '1x0000000000000000000000000000000AA',
    '2x0000000000000000000000000000000AA',
    '3x0000000000000000000000000000000AA',
})
_ANTIBOT_DEFAULT_HOSTS = ('docmaster.live', 'www.docmaster.live')


def _antibot_hostnames(value):
    if isinstance(value, str):
        if len(value) > 6000: raise DomainError('invalid_antibot_hostnames')
        value = re.split(r'[\s,]+', value.strip()) if value.strip() else []
    if not isinstance(value, (list, tuple)) or len(value) > 20:
        raise DomainError('invalid_antibot_hostnames')
    hosts = []
    for hostname in value:
        if not isinstance(hostname, str) or not hostname or len(hostname) > 253:
            raise DomainError('invalid_antibot_hostnames')
        # Exact DNS names only: no schemes, ports, paths, credentials or wildcards.
        hostname = hostname.lower()
        if any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
               for label in hostname.split('.')):
            raise DomainError('invalid_antibot_hostnames')
        if hostname not in hosts: hosts.append(hostname)
    return hosts


def _validate_antibot(cfg, secrets):
    site_key, secret_key = cfg.get('site_key', ''), secrets.get('secret_key', '')
    if site_key and (not isinstance(site_key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{10,256}', site_key)):
        raise DomainError('invalid_antibot_site_key')
    if secret_key and (not isinstance(secret_key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{10,1024}', secret_key)):
        raise DomainError('invalid_antibot_secret_key')
    hosts = _antibot_hostnames(cfg.get('allowed_hostnames', list(_ANTIBOT_DEFAULT_HOSTS)))
    if not settings.DEBUG and (site_key in _TURNSTILE_TEST_SITE_KEYS or secret_key in _TURNSTILE_TEST_SECRET_KEYS):
        raise DomainError('antibot_test_keys_forbidden')
    if cfg.get('web_enabled') and not (site_key and secret_key and hosts):
        raise DomainError('antibot_not_configured')


def antibot_config():
    cfg, secret = read_config('antibot')
    result = {'web_enabled': cfg.get('web_enabled', False),
              'bot_enabled': cfg.get('bot_enabled', not settings.DEBUG),
              'site_key': cfg.get('site_key', ''), 'secret_key': secret.get('secret_key', ''),
              'allowed_hostnames': cfg.get('allowed_hostnames', list(_ANTIBOT_DEFAULT_HOSTS))}
    configured = bool(result['site_key'] and result['secret_key'] and result['allowed_hostnames'])
    try: _validate_antibot(result, secret)
    except DomainError: configured = False
    return {**result, 'configured': configured, 'ready': bool(result['web_enabled'] and configured)}

# Pixabay issues keys as "<account number>-<hex>". Anything else is a paste
# error, and refusing it here beats discovering it inside a customer's job.
_PIXABAY_KEY = re.compile(r'[0-9]{1,12}-[0-9a-f]{20,40}')


def pixabay_config():
    """Stock photos for slide decks. `enabled` is the kill switch."""
    cfg, secret = read_config('pixabay')
    api_key = secret.get('api_key') or os.getenv('PIXABAY_API_KEY', '')
    enabled = bool(cfg.get('enabled', False))
    return {'enabled': enabled, 'api_key': api_key, 'configured': bool(api_key),
            'ready': bool(enabled and api_key)}


# Serper's keys are long runs of letters and digits; a space or a quote is a paste error.
_SEARCH_KEY = re.compile(r'[A-Za-z0-9_-]{20,128}')


def search_config():
    """Web searches made by this server for research (apps/studio/websearch.py) instead of the model's own tool.
    `enabled` is the switch; without a key, or switched off, the model searches as before."""
    cfg, secret = read_config('search')
    api_key = secret.get('api_key') or os.getenv('SERPER_API_KEY', '')
    enabled = bool(cfg.get('enabled', False))
    return {'enabled': enabled, 'api_key': api_key, 'configured': bool(api_key), 'ready': bool(enabled and api_key)}


# Telegram usernames: 5-32 characters, letters, digits and underscores, starting with a letter.
_TELEGRAM_USERNAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{4,31}')
CONTACT_KINDS = ('support', 'ads')


def contacts_config():
    """The Telegram accounts customers are pointed to: support, and ads or partnerships."""
    cfg, _ = read_config('contacts')
    def one(kind):
        username = str(cfg.get(kind) or '').strip()
        return {'username': username, 'url': f'https://t.me/{username}' if username else ''}
    return {kind: one(kind) for kind in CONTACT_KINDS}


def _contact_username(value):
    """@name, name or a t.me link, as the bare username; '' clears it."""
    value = str(value or '').strip()
    value = re.sub(r'^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/', '', value, flags=re.IGNORECASE)
    value = value.lstrip('@').strip('/')
    if value and not _TELEGRAM_USERNAME.fullmatch(value):
        raise DomainError('invalid_contact_username')
    return value


# The company behind the service, which payment providers require on the site
# and in the bot. The name, taxpayer number (STIR) and address are the state
# registration certificate's; the phone and the email are set in the admin.
COMPANY_FIELDS = ('name', 'tin', 'address', 'phone', 'email')
COMPANY_DEFAULTS = {
    'name': '"ARCANIUM TECHNOLOGIES" MCHJ', 'tin': '313458514',
    'address': 'Toshkent shahri, Yunusobod tumani, Qashqar MFY, Markaz 4 mavzesi, 25-uy',
    'phone': '', 'email': '',
}


def company_details():
    """The company's legal details, saved with the contacts; a name, number or address left empty is the certificate's."""
    cfg, _ = read_config('contacts')
    saved = cfg.get('company') if isinstance(cfg.get('company'), dict) else {}
    return {field: str(saved.get(field) or COMPANY_DEFAULTS[field]) for field in COMPANY_FIELDS}


def _company(values, saved):
    """The company fields of the contacts form; a field not sent keeps what was saved."""
    company = {field: ' '.join(str(values.get('company_' + field, saved.get(field, '')) or '').split())
               for field in COMPANY_FIELDS}
    company['tin'] = company['tin'].replace(' ', '')
    # A company's taxpayer number (STIR) has 9 digits.
    if company['tin'] and not re.fullmatch(r'[0-9]{9}', company['tin']):
        raise DomainError('invalid_company_tin')
    phone = company['phone']
    if phone and not (re.fullmatch(r'\+?[0-9][0-9 ()-]{6,23}', phone) and 9 <= sum(c.isdigit() for c in phone) <= 15):
        raise DomainError('invalid_company_phone')
    if company['email']:
        try: validate_email(company['email'])
        except ValidationError: raise DomainError('invalid_company_email') from None
    if len(company['name']) > 160 or len(company['address']) > 300 or any(c in '<>' for c in company['name'] + company['address']):
        raise DomainError('invalid_parameters')
    return company


_BUCKET = re.compile(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]')
_STORAGE_KEY = re.compile(r'[A-Za-z0-9/+=_-]{8,128}')
OBJECT_STORAGE_DEFAULTS = {'endpoint': 'https://usc1.contabostorage.com', 'bucket': 'pdfmaster', 'region': ''}


def object_storage_config():
    """The S3-compatible bucket files are kept in (Contabo Object Storage).

    `enabled` sends new files there; reading files already there needs only the
    credentials, so switching it off never strands what is stored.
    """
    cfg, secret = read_config('object_storage')
    values = {key: cfg.get(key) or default for key, default in OBJECT_STORAGE_DEFAULTS.items()}
    configured = bool(secret.get('access_key') and secret.get('secret_key'))
    enabled = bool(cfg.get('enabled', False))
    return {**values, 'enabled': enabled, 'configured': configured, 'ready': enabled and configured,
            'access_key': secret.get('access_key', ''), 'secret_key': secret.get('secret_key', '')}


def test_object_storage():
    """Write, read back and delete a small object, so the keys are known to work."""
    from apps.core import storage
    cfg = object_storage_config()
    if not cfg['configured']: raise DomainError('object_storage_not_configured', 409)
    try: storage.check(cfg)
    except Exception: raise DomainError('object_storage_connection_failed', 409) from None
    IntegrationConfig.objects.filter(pk='object_storage').update(check_status='connected', checked_at=timezone.now())


_CARD = re.compile(r'[0-9]{16}')
CARD_LABELS = ('Uzcard', 'Humo', 'Visa', 'Mastercard')


def _luhn(number):
    """The card-number checksum, which catches nearly every mistyped digit."""
    total = 0
    for position, digit in enumerate(int(c) for c in reversed(number)):
        if position % 2:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0


def manual_payment_config():
    """Card transfers the owner reviews by hand.

    Not a secret: the card is shown to every customer who starts a payment, so
    it lives in the plain configuration. `enabled` is the switch, and it starts
    on, as the owner asked; customers see the option only when it is on, a valid
    card and holder are set, and a plan has a price.
    """
    cfg, _ = read_config('manual_payments')
    number = str(cfg.get('card_number') or '')
    holder = str(cfg.get('card_holder') or '')
    configured = bool(_CARD.fullmatch(number) and _luhn(number) and holder)
    enabled = bool(cfg.get('enabled', True))
    alert = cfg.get('alert_telegram_id')
    return {'enabled': enabled, 'configured': configured, 'ready': enabled and configured,
            'card_number': number, 'card_holder': holder,
            'card_label': cfg.get('card_label', '') if cfg.get('card_label') in CARD_LABELS else '',
            'alert_telegram_id': alert if type(alert) is int and alert > 0 else None}


# inPAY's keys as its cabinet issues them. A v2 secret key says in its name
# whether it moves money (sk_live_) or only drives the simulator (sk_test_).
_INPAY_KEY = re.compile(r'sk_(live|test)_[A-Za-z0-9_-]{8,200}')
_INPAY_WEBHOOK_SECRET = re.compile(r'whsec_[A-Za-z0-9_-]{8,200}')
_INPAY_MERCHANT_ID = re.compile(r'[0-9]{1,12}')
_INPAY_MERCHANT_TOKEN = re.compile(r'[A-Za-z0-9]{16,64}')
# A fiscal receipt's MXIK code (tasnif.soliq.uz) and the package code that belongs to it.
_MXIK = re.compile(r'[0-9]{17}')
_MXIK_PACKAGE = re.compile(r'[0-9]{1,12}')
# Avto to'lov's own key: an id the cabinet names `ap_…`, and its secret, shown once.


# One inPAY kassa per place customers pay, each with its own keys and signing
# secret: inPAY approves a kassa for one website, or one Telegram bot. A
# payment is opened and checked with the kassa of the place it began in.
INPAY_KASSAS = {'web': 'inpay', 'bot': 'inpay_bot'}


def inpay_config(kassa='web'):
    """Automatic payments through one inPAY kassa (apps/commerce/inpay.py). `enabled` is the switch.

    `kassa` is 'web' for the website's and 'bot' for the Telegram bot's. A v2
    secret key is used when one is saved; otherwise the classic merchant id
    and token (v1). `live` is False only for a v2 test key, which moves no
    money: with one, automatic payment is shown to the owner alone and grants
    nothing (apps/commerce/checkout.py).
    """
    cfg, secret = read_config(INPAY_KASSAS.get(kassa, 'inpay'))
    key = str(secret.get('secret_key') or '')
    merchant_id, token = str(cfg.get('merchant_id') or ''), str(secret.get('merchant_token') or '')
    api = 'v2' if key else 'v1' if merchant_id and token else ''
    enabled = bool(cfg.get('enabled', False))
    # Saved cards and monthly renewal (apps/commerce/autopay.py): API v2's saved
    # cards, with this kassa's own live v2 key, so there is no key of their own.
    # They move real money with no test mode for cards here, so a live key only.
    # Moved from v1's Avto PAY on 2026-12-12: the switch carries over, but who
    # sees it starts again at the owner alone (`cards_audience`), to try v2 first.
    autopay_configured = api == 'v2' and key.startswith('sk_live_')
    autopay_enabled = bool(cfg.get('cards_enabled', cfg.get('autopay_enabled', False)))
    return {'enabled': enabled, 'api': api, 'configured': bool(api), 'ready': enabled and bool(api),
            'live': bool(api) and not key.startswith('sk_test_'), 'kassa': kassa if kassa in INPAY_KASSAS else 'web',
            'secret_key': key, 'webhook_secret': str(secret.get('webhook_secret') or ''),
            'merchant_id': merchant_id, 'merchant_token': token,
            'autopay_configured': autopay_configured,
            'autopay_enabled': autopay_enabled, 'autopay_ready': autopay_enabled and autopay_configured,
            'autopay_audience': 'everyone' if cfg.get('cards_audience') == 'everyone' else 'owner',
            'fiscal': _fiscal(cfg)}


def _fiscal(cfg):
    """The receipt's MXIK code, package code and VAT rate this kassa sends: the saved ones, else inpay.FISCAL."""
    from apps.commerce.inpay import fiscal
    return fiscal({'fiscal': {'mxik': cfg.get('fiscal_mxik'), 'package_code': cfg.get('fiscal_package'), 'vat_percent': cfg.get('fiscal_vat')}})


def _inpay_said(error):
    """inPAY's own word for why a check failed, shown beside ours.

    A wrong key (401), a kassa that is not active or limited to other IPs (403)
    and a spent request limit (429) need different fixes; our message alone
    cannot tell them apart. Never any part of the key: inPAY's code and its
    sentence, from which anything shaped like a key is taken out (inpay.Refused).
    """
    from apps.commerce import inpay
    if isinstance(error, inpay.Refused):
        return f'{error.code} (HTTP {error.status})' + (f': {error.message}' if error.message and error.message != error.code else '')
    if isinstance(error, inpay.Unavailable): return error.reason
    return 'unexpected_answer'


def test_autopay(kassa='web'):
    """One harmless call to inPAY's saved cards with the kassa's v2 key, so the owner knows it works before anyone saves a card."""
    from apps.commerce import inpay
    cfg = inpay_config(kassa)
    if not cfg['autopay_configured']: raise DomainError('autopay_not_configured', 409)
    try: inpay.check_cards(cfg)
    except Exception as error: raise DomainError('autopay_connection_failed', 409, {'inpay': _inpay_said(error)}) from None
    return cfg


def test_inpay(kassa='web'):
    """One harmless call with one kassa's saved credentials, so the owner knows they work before a customer pays.

    With a live v2 key it also fetches the secret inPAY signs that kassa's
    webhooks with, when none is saved yet: inPAY gives it to a live key only.
    """
    from apps.commerce import inpay
    key = INPAY_KASSAS.get(kassa, 'inpay')
    cfg = inpay_config(kassa)
    if not cfg['configured']: raise DomainError('inpay_not_configured', 409)
    try: inpay.check(cfg)
    except Exception as error: raise DomainError('inpay_connection_failed', 409, {'inpay': _inpay_said(error)}) from None
    if cfg['api'] == 'v2' and cfg['live'] and not cfg['webhook_secret']:
        try: fetched = inpay.webhook_secret(cfg)
        except Exception: fetched = ''
        if fetched:
            with transaction.atomic():
                row = IntegrationConfig.objects.select_for_update().get(pk=key)
                secrets = json.loads(cipher().decrypt(bytes(row.encrypted_secrets))) if row.encrypted_secrets else {}
                secrets['webhook_secret'] = fetched
                row.encrypted_secrets = cipher().encrypt(json.dumps(secrets).encode())
                row.save(update_fields=['encrypted_secrets'])
    IntegrationConfig.objects.filter(pk=key).update(check_status='connected', checked_at=timezone.now())
    return inpay_config(kassa)


_PUBLIC_CHANNEL = re.compile(r'(?:https://)?(?:t\.me|telegram\.me)/([A-Za-z][A-Za-z0-9_]{3,31})/?|@([A-Za-z][A-Za-z0-9_]{3,31})')
_INVITE_LINK = re.compile(r'https://t\.me/(?:\+|joinchat/)[A-Za-z0-9_-]{8,64}')
_CHAT_ID = re.compile(r'-100[0-9]{6,15}')
MAX_CHANNELS = 5


def parse_channels(text):
    """Required channels, one per line: `@name`, `https://t.me/name`, or for a
    private channel or group its invite link and numeric chat ID together.

    The chat is what the bot asks Telegram about; the link is what customers
    tap to join. A public channel's username is both.
    """
    channels, seen = [], set()
    for number, raw in enumerate(str(text or '').splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split()
        public = _PUBLIC_CHANNEL.fullmatch(parts[0]) if len(parts) == 1 else None
        if public:
            name = public.group(1) or public.group(2)
            if name.lower() in ('joinchat', 'share', 'addstickers', 'proxy', 'iv'):
                raise DomainError('invalid_channel', 400, {'line': number})
            chat, url = '@' + name, 'https://t.me/' + name
        else:
            invite = next((part for part in parts if _INVITE_LINK.fullmatch(part)), None)
            chat = next((part for part in parts if _CHAT_ID.fullmatch(part)), None)
            if len(parts) != 2 or not invite or not chat:
                raise DomainError('invalid_channel', 400, {'line': number})
            url = invite
        if chat.lower() in seen:
            continue
        seen.add(chat.lower())
        channels.append({'chat': chat, 'url': url})
    if len(channels) > MAX_CHANNELS:
        raise DomainError('too_many_channels', 400, {'max': MAX_CHANNELS})
    return channels


def channel_gate_config():
    """Telegram channels a free account must join before using a service."""
    cfg, _ = read_config('channels')
    channels = [c for c in cfg.get('channels') or [] if isinstance(c, dict) and c.get('chat') and c.get('url')]
    checks = cfg.get('checks') if isinstance(cfg.get('checks'), dict) else {}
    for channel in channels:
        check = checks.get(channel['chat']) or {}
        channel['title'] = str(check.get('title') or '')[:80] or channel['chat'].lstrip('@')
        channel['check'] = {'ok': check.get('ok'), 'reason': check.get('reason', ''), 'checked_at': check.get('checked_at')}
    enabled = bool(cfg.get('enabled', False))
    return {'enabled': enabled, 'channels': channels, 'ready': enabled and bool(channels)}


def test_channels():
    """Ask Telegram, for each channel, whether the bot can see who has joined.

    A channel needs the bot as an administrator; a group needs it as a member.
    The result and the channel's title are kept, so the panel can say which
    channel needs fixing and customers see the real name.
    """
    from apps.core import channel_gate
    config = channel_gate_config()
    token = telegram_config()['token']
    if not token: raise DomainError('bot_not_configured')
    if not config['channels']: raise DomainError('channels_not_configured')
    bot_id = int(token.split(':', 1)[0])
    checks, problems = {}, []
    for channel in config['channels']:
        result = channel_gate.inspect(channel['chat'], bot_id, token)
        checks[channel['chat']] = {**result, 'checked_at': timezone.now().isoformat()}
        if not result['ok']: problems.append(channel['chat'])
    row = IntegrationConfig.objects.get(pk='channels')
    row.configuration = {**row.configuration, 'checks': checks}
    row.check_status = 'connected' if not problems else 'attention'
    row.checked_at = timezone.now()
    row.save(update_fields=['configuration', 'check_status', 'checked_at'])
    if problems: raise DomainError('channels_bot_not_admin', 409, {'channels': problems})


def test_pixabay():
    """One real search, so an operator knows the key works before a customer does."""
    from apps.studio import photos
    cfg = pixabay_config()
    if not cfg['configured']: raise DomainError('pixabay_not_configured', 409)
    try: photos.search('nature', cfg['api_key'], per_page=3)
    except Exception: raise DomainError('pixabay_connection_failed', 409) from None
    IntegrationConfig.objects.filter(pk='pixabay').update(check_status='connected', checked_at=timezone.now())


def test_search():
    """One real search (one billed credit), so an operator knows the key works before a document does."""
    from apps.studio import websearch
    cfg = search_config()
    if not cfg['configured']: raise DomainError('search_not_configured', 409)
    try:
        if not websearch.search('Oʻzbekiston aholisi', cfg['api_key']): raise ValueError()
    except Exception: raise DomainError('search_connection_failed', 409) from None
    IntegrationConfig.objects.filter(pk='search').update(check_status='connected', checked_at=timezone.now())


def _email_connection(cfg):
    from django.core.mail import get_connection
    # Only the memory backend can replace SMTP in development; codes never go to stdout.
    backend = ('django.core.mail.backends.locmem.EmailBackend'
               if settings.DEBUG and settings.EMAIL_BACKEND == 'django.core.mail.backends.locmem.EmailBackend'
               else 'django.core.mail.backends.smtp.EmailBackend')
    return get_connection(backend, host=cfg['host'], port=cfg['port'], username=cfg['username'],
                          password=cfg['password'], use_tls=cfg['use_tls'], use_ssl=cfg['use_ssl'],
                          timeout=10, fail_silently=False)

def test_email():
    cfg = email_config()
    if not cfg['configured']: raise DomainError('email_not_configured', 409)
    connection = _email_connection(cfg)
    try:
        # Opening SMTP performs TLS negotiation and authentication without sending mail.
        connection.open()
    except Exception: raise DomainError('email_connection_failed', 409) from None
    finally:
        try: connection.close()
        except Exception: pass
    row, _ = IntegrationConfig.objects.get_or_create(key='email')
    row.checked_at = timezone.now(); row.check_status = 'connected'
    row.save(update_fields=['checked_at', 'check_status'])

def send_auth_email(recipient, code, purpose, locale='en'):
    from django.core.mail import EmailMessage
    cfg = email_config()
    if not cfg['ready']: raise DomainError('email_not_configured', 503)
    try: validate_email(recipient)
    except (ValidationError, TypeError): raise DomainError('invalid_email') from None
    if not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9_-]{4,128}', code):
        raise DomainError('invalid_parameters')
    messages = {
        'en': ('DocMaster verification code', 'Your DocMaster verification code is: {code}\n\nUse this code only in DocMaster. If you did not request it, you can ignore this email.', 'DocMaster password reset code'),
        'uz': ('DocMaster tasdiqlash kodi', 'DocMaster tasdiqlash kodingiz: {code}\n\nKodni faqat DocMaster ilovasida kiriting. Agar so‘rov yubormagan bo‘lsangiz, xatni e’tiborsiz qoldiring.', 'DocMaster parolni tiklash kodi'),
        'ru': ('Код подтверждения DocMaster', 'Ваш код подтверждения DocMaster: {code}\n\nИспользуйте код только в DocMaster. Если вы не запрашивали код, проигнорируйте письмо.', 'Код сброса пароля DocMaster'),
    }
    subject, body, reset_subject = messages.get(locale, messages['en'])
    if purpose in ('reset_password', 'password_reset', 'reset'): subject = reset_subject
    connection = _email_connection(cfg)
    try:
        sent = EmailMessage(subject, body.format(code=code), cfg['from_email'], [recipient], connection=connection).send()
        if sent != 1: raise ValueError()
    except Exception: raise DomainError('email_delivery_failed', 503) from None
    finally:
        try: connection.close()
        except Exception: pass

@transaction.atomic
def save_config(key, values):
    cfg, secrets = read_config(key)
    if key == 'telegram':
        token = values.get('token','').strip()
        if token:
            if not re.fullmatch(r'[0-9]{5,20}:[A-Za-z0-9_-]{25,150}',token): raise DomainError('invalid_bot_token')
            secrets['token'] = token
        username = values.get('username','').strip().lstrip('@')
        if username and not re.fullmatch(r'[A-Za-z0-9_]{5,32}',username): raise DomainError('invalid_bot_username')
        url = values.get('webapp_url',settings.TELEGRAM_WEBAPP_URL).strip()
        from urllib.parse import urlparse
        try:
            parsed = urlparse(url)
            valid_host=bool(parsed.hostname) and not parsed.username and not parsed.password
            valid_port=parsed.port is None or 1<=parsed.port<=65535
        except ValueError:raise DomainError('invalid_webapp_url') from None
        if not valid_host or not valid_port or any(ord(c)<33 for c in url):raise DomainError('invalid_webapp_url')
        if parsed.scheme != 'https' and not (settings.DEBUG and parsed.scheme=='http' and parsed.hostname in ('localhost','127.0.0.1')): raise DomainError('invalid_webapp_url')
        cfg.update(username=username,webapp_url=url)
        # The Mini App switch is gone: it is always on (mini_app_ready). A box sent by an older page is ignored.
        cfg.pop('mini_app',None)
    elif key == 'ai':
        mode = values.get('mode','local_fixture')
        if mode not in ('local_fixture','openai','disabled') or (mode=='local_fixture' and not settings.DEBUG): raise DomainError('invalid_parameters')
        if values.get('api_key','').strip(): secrets['api_key']=values['api_key'].strip()
        model=values.get('model','').strip()
        if mode=='openai' and (not (secrets.get('api_key') or os.getenv('OPENAI_API_KEY','')) or not model): raise DomainError('provider_not_configured')
        image_model=values.get('image_model',cfg.get('image_model','')).strip()
        if image_model and not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}',image_model):raise DomainError('invalid_parameters')
        expert_model=str(values.get('expert_model',cfg.get('expert_model','')) or '').strip()
        if expert_model and not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}',expert_model):raise DomainError('invalid_parameters')
        cfg.update(mode=mode,model=model[:100],image_model=image_model,expert_model=expert_model)
        # Tuning (apps/studio/tuning.py), kept as it is when the form did not send it.
        from apps.studio.tuning import EFFORTS,TIERS,PHOTO_EFFORT
        for name,choices,default in (('writing_effort',EFFORTS,''),('photo_effort',EFFORTS,PHOTO_EFFORT),('service_tier',TIERS,'')):
            value=str(values.get(name,cfg.get(name,default)) or '').strip()
            if value and value not in choices:raise DomainError('invalid_parameters')
            cfg[name]=value
        # Kept as it is when not sent; the form sends 'false' under the box, as its other switches do.
        if 'parallel_parts' in values:cfg['parallel_parts']=values.get('parallel_parts') in (True,'true','on','1')
        if 'web_research' in values:cfg['web_research']=values.get('web_research') in (True,'true','on','1')
        if 'uzbek_review' in values:cfg['uzbek_review']=values.get('uzbek_review') in (True,'true','on','1')
    elif key == 'google':
        client_secret = values.get('client_secret', '')
        if client_secret.strip():
            if len(client_secret) > 1024 or any(ord(c) < 33 or ord(c) == 127 for c in client_secret):
                raise DomainError('invalid_parameters')
            secrets['client_secret'] = client_secret
        current = google_config()
        cfg.update(enabled=_boolean(values.get('enabled', False)),
                   client_id=values.get('client_id', cfg.get('client_id', '')).strip(),
                   redirect_uri=values.get('redirect_uri', current['redirect_uri']).strip())
        _validate_google(cfg, secrets, current['webapp_url'])
    elif key == 'email':
        password = values.get('password', '')
        if password.strip():
            if len(password) > 1024 or any(ord(c) < 32 or ord(c) == 127 for c in password):
                raise DomainError('invalid_parameters')
            secrets['password'] = password
        raw_host = values.get('host', cfg.get('host', ''))
        if any(ord(c) < 32 or ord(c) == 127 for c in raw_host): raise DomainError('invalid_smtp_host')
        host = raw_host.strip()
        username = values.get('username', cfg.get('username', '')).strip()
        sender = values.get('from_email', cfg.get('from_email', '')).strip()
        if len(sender) > 254: raise DomainError('invalid_email_sender')
        if host and (len(host) > 253 or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', host)):
            raise DomainError('invalid_smtp_host')
        if len(username) > 254 or any(ord(c) < 32 or ord(c) == 127 for c in username):
            raise DomainError('invalid_parameters')
        if sender:
            try: validate_email(sender)
            except ValidationError: raise DomainError('invalid_email_sender') from None
        try:
            port = int(values.get('port', cfg.get('port', 587)))
            if not 1 <= port <= 65535: raise ValueError()
        except (ValueError, TypeError): raise DomainError('invalid_smtp_port') from None
        use_tls = _boolean(values.get('use_tls', cfg.get('use_tls', True)))
        use_ssl = _boolean(values.get('use_ssl', cfg.get('use_ssl', False)))
        enabled = _boolean(values.get('enabled', False))
        if use_tls and use_ssl: raise DomainError('invalid_email_security')
        if not settings.DEBUG and not (use_tls or use_ssl): raise DomainError('email_tls_required')
        if enabled and (not host or not sender or (username and not secrets.get('password'))):
            raise DomainError('email_not_configured')
        cfg.update(enabled=enabled, host=host, port=port, username=username, from_email=sender,
                   use_tls=use_tls, use_ssl=use_ssl)
    elif key == 'antibot':
        secret_key = values.get('secret_key', '')
        if not isinstance(secret_key, str): raise DomainError('invalid_antibot_secret_key')
        if secret_key.strip(): secrets['secret_key'] = secret_key.strip()
        site_key = values.get('site_key', cfg.get('site_key', ''))
        if not isinstance(site_key, str): raise DomainError('invalid_antibot_site_key')
        cfg.update(web_enabled=_boolean(values.get('web_enabled', False)),
                   bot_enabled=_boolean(values.get('bot_enabled', not settings.DEBUG)),
                   site_key=site_key.strip(),
                   allowed_hostnames=_antibot_hostnames(values.get('allowed_hostnames', cfg.get('allowed_hostnames', list(_ANTIBOT_DEFAULT_HOSTS)))))
        _validate_antibot(cfg, secrets)
    elif key == 'channels':
        channels = parse_channels(values.get('channels', ''))
        enabled = _boolean(values.get('enabled', False))
        if enabled and not channels: raise DomainError('channels_not_configured')
        # Checks are kept only for channels still on the list.
        kept = {c['chat'] for c in channels}
        checks = {chat: value for chat, value in (cfg.get('checks') or {}).items() if chat in kept}
        cfg.update(enabled=enabled, channels=channels, checks=checks)
    elif key == 'manual_payments':
        number = re.sub(r'[\s-]', '', str(values.get('card_number', '') or ''))
        if number:
            # A wrong digit here sends customers' money to a stranger's card.
            if not _CARD.fullmatch(number) or not _luhn(number): raise DomainError('invalid_card_number')
            cfg['card_number'] = number
        holder = ' '.join(str(values.get('card_holder', cfg.get('card_holder', '')) or '').split())
        if holder and (not 2 <= len(holder) <= 60 or any(c.isdigit() or c in '<>' for c in holder)):
            raise DomainError('invalid_card_holder')
        if holder: cfg['card_holder'] = holder
        label = str(values.get('card_label', cfg.get('card_label', '')) or '')
        if label and label not in CARD_LABELS: raise DomainError('invalid_parameters')
        cfg['card_label'] = label
        alert = str(values.get('alert_telegram_id', '') or '').strip()
        if alert and not re.fullmatch(r'[0-9]{1,15}', alert): raise DomainError('invalid_telegram_id')
        cfg['alert_telegram_id'] = int(alert) if alert else None
        enabled = _boolean(values.get('enabled', False))
        if enabled and not (cfg.get('card_number') and cfg.get('card_holder')):
            raise DomainError('manual_payments_not_configured')
        cfg.update(enabled=enabled)
    elif key in INPAY_KASSAS.values():
        # A blank secret field keeps what is saved; "remove" boxes take a credential away.
        secret_key = str(values.get('secret_key', '') or '').strip()
        if secret_key:
            if not _INPAY_KEY.fullmatch(secret_key): raise DomainError('invalid_inpay_key')
            # Another key is another kassa or another mode: its webhooks are signed with another secret.
            if secret_key != secrets.get('secret_key'): secrets.pop('webhook_secret', None)
            secrets['secret_key'] = secret_key
        elif _boolean(values.get('remove_secret_key', False)):
            secrets.pop('secret_key', None); secrets.pop('webhook_secret', None)
        webhook_secret = str(values.get('webhook_secret', '') or '').strip()
        if webhook_secret:
            if not _INPAY_WEBHOOK_SECRET.fullmatch(webhook_secret): raise DomainError('invalid_inpay_webhook_secret')
            secrets['webhook_secret'] = webhook_secret
        merchant_id = str(values.get('merchant_id', cfg.get('merchant_id', '')) or '').strip()
        if merchant_id and not _INPAY_MERCHANT_ID.fullmatch(merchant_id): raise DomainError('invalid_inpay_merchant')
        cfg['merchant_id'] = merchant_id
        merchant_token = str(values.get('merchant_token', '') or '').strip()
        if merchant_token:
            if not _INPAY_MERCHANT_TOKEN.fullmatch(merchant_token): raise DomainError('invalid_inpay_merchant')
            secrets['merchant_token'] = merchant_token
        if not merchant_id: secrets.pop('merchant_token', None)
        enabled = _boolean(values.get('enabled', False))
        if enabled and not (secrets.get('secret_key') or (merchant_id and secrets.get('merchant_token'))):
            raise DomainError('inpay_not_configured')
        cfg.update(enabled=enabled)
        # The receipt's code: left as it is by a form without it; both fields empty go back to inpay.FISCAL.
        if 'fiscal_mxik' in values:
            mxik = str(values.get('fiscal_mxik', '') or '').strip()
            package = str(values.get('fiscal_package', '') or '').strip()
            vat = str(values.get('fiscal_vat', '0') or '0').strip()
            if vat not in ('0', '12') or ((mxik or package) and not (_MXIK.fullmatch(mxik) and _MXIK_PACKAGE.fullmatch(package))):
                raise DomainError('invalid_fiscal_code')
            if mxik: cfg.update(fiscal_mxik=mxik, fiscal_package=package)
            else: cfg.pop('fiscal_mxik', None); cfg.pop('fiscal_package', None)
            cfg['fiscal_vat'] = int(vat)
        # v1's Avto PAY key is not used since saved cards moved to v2 (2026-12-12): it is not kept.
        cfg.pop('autopay_key_id', None)
        secrets.pop('autopay_secret', None)
        # Saved cards, on the website kassa's card that shows them: left as they are by a form without them.
        if 'autopay_enabled' in values:
            autopay = _boolean(values.get('autopay_enabled', False))
            if autopay and not str(secrets.get('secret_key') or '').startswith('sk_live_'):
                raise DomainError('autopay_not_configured')
            audience = str(values.get('autopay_audience', cfg.get('cards_audience', 'owner')) or 'owner')
            if audience not in ('owner', 'everyone'): raise DomainError('invalid_parameters')
            cfg.pop('autopay_enabled', None)
            cfg.pop('autopay_audience', None)
            cfg.update(cards_enabled=autopay, cards_audience=audience)
    elif key == 'contacts':
        cfg.update({kind: _contact_username(values.get(kind, '')) for kind in CONTACT_KINDS})
        cfg['company'] = _company(values, cfg.get('company') if isinstance(cfg.get('company'), dict) else {})
    elif key == 'pixabay':
        api_key = values.get('pixabay_key', '')
        if not isinstance(api_key, str): raise DomainError('invalid_pixabay_key')
        if api_key.strip():
            if not _PIXABAY_KEY.fullmatch(api_key.strip()): raise DomainError('invalid_pixabay_key')
            secrets['api_key'] = api_key.strip()
        enabled = _boolean(values.get('enabled', False))
        if enabled and not (secrets.get('api_key') or os.getenv('PIXABAY_API_KEY', '')):
            raise DomainError('pixabay_not_configured')
        cfg.update(enabled=enabled)
    elif key == 'search':
        api_key = values.get('search_key', '')
        if not isinstance(api_key, str): raise DomainError('invalid_search_key')
        if api_key.strip():
            if not _SEARCH_KEY.fullmatch(api_key.strip()): raise DomainError('invalid_search_key')
            secrets['api_key'] = api_key.strip()
        enabled = _boolean(values.get('enabled', False))
        if enabled and not (secrets.get('api_key') or os.getenv('SERPER_API_KEY', '')):
            raise DomainError('search_not_configured')
        cfg.update(enabled=enabled)
    elif key == 'object_storage':
        from urllib.parse import urlparse
        endpoint = str(values.get('endpoint') or OBJECT_STORAGE_DEFAULTS['endpoint']).strip().rstrip('/')
        parsed = urlparse(endpoint)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query: raise DomainError('invalid_storage_endpoint')
        bucket = str(values.get('bucket') or OBJECT_STORAGE_DEFAULTS['bucket']).strip()
        if not _BUCKET.fullmatch(bucket): raise DomainError('invalid_storage_bucket')
        region = str(values.get('region') or '').strip()
        if region and not re.fullmatch(r'[a-z0-9-]{1,32}', region): raise DomainError('invalid_storage_region')
        for field in ('access_key', 'secret_key'):
            value = values.get(field, '')
            if not isinstance(value, str): raise DomainError('invalid_storage_key')
            if value.strip():
                if not _STORAGE_KEY.fullmatch(value.strip()): raise DomainError('invalid_storage_key')
                secrets[field] = value.strip()
        enabled = _boolean(values.get('enabled', False))
        if enabled and not (secrets.get('access_key') and secrets.get('secret_key')):
            raise DomainError('object_storage_not_configured')
        cfg.update(enabled=enabled, endpoint=endpoint, bucket=bucket, region=region)
    else: raise DomainError('invalid_parameters')
    row = IntegrationConfig.objects.update_or_create(key=key,defaults={'configuration':cfg,'encrypted_secrets':cipher().encrypt(json.dumps(secrets).encode()),'check_status':'not_checked'})[0]
    if key == 'object_storage':
        from apps.core import storage
        storage.forget_config()  # this process; the others reread within half a minute
    return row

def test_telegram():
    cfg=telegram_config()
    if not cfg['token']: raise DomainError('bot_not_configured')
    # The URL is internal to this bounded request and never returned/logged on errors.
    try:
        req=urllib.request.Request('https://api.telegram.org/bot'+cfg['token']+'/getMe',data=b'{}',headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=10) as response: data=json.loads(response.read(65536))
        if not data.get('ok') or not data.get('result',{}).get('is_bot'): raise ValueError()
    except Exception: raise DomainError('bot_connection_failed',409) from None
    username=data['result'].get('username','')
    row,_=IntegrationConfig.objects.get_or_create(key='telegram')
    row.configuration={**row.configuration,'username':username};row.checked_at=timezone.now();row.check_status='connected'
    row.save(update_fields=['configuration','checked_at','check_status'])
    return username

def _locked_runner_pid():
    import fcntl
    import shlex
    path=settings.PRIVATE_STORAGE_ROOT/'runbot.lock'
    try:
        with path.open('r') as handle:
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                raw=handle.read(30).strip()
                if not raw.isdigit():return None
                pid=int(raw)
                result=subprocess.run(['/bin/ps','-p',str(pid),'-o','args='],capture_output=True,text=True,timeout=2)
                args=shlex.split(result.stdout.strip())
                if pid>1 and result.returncode==0 and len(args)>=3 and args[1]==str(settings.BASE_DIR/'manage.py') and args[2]=='runbot':return pid
                return None
            return None
    except (OSError,ValueError,subprocess.SubprocessError):return None

def runner_status():
    with _lock:
        return 'running' if (_process is not None and _process.poll() is None) or _locked_runner_pid() else 'stopped'

def control_runner(action):
    global _process
    if not settings.DEBUG: raise DomainError('local_control_only',403)
    with _lock:
        known_pid=_locked_runner_pid()
        running=(_process is not None and _process.poll() is None) or bool(known_pid)
        if action=='stop':
            if _process is not None and _process.poll() is None:_process.terminate()
            elif known_pid:
                import signal
                try:os.kill(known_pid,signal.SIGTERM)
                except ProcessLookupError:pass
            return
        if action!='start': raise DomainError('invalid_parameters')
        if running: return
        cfg=telegram_config()
        if not cfg['token']: raise DomainError('bot_not_configured')
        if cfg['webhook_secret']: raise DomainError('webhook_polling_conflict',409)
        test_telegram()
        # Credentials are fetched by the child from encrypted DB; never passed in argv.
        _process=subprocess.Popen([sys.executable,str(settings.BASE_DIR/'manage.py'),'runbot'],cwd=settings.BASE_DIR,
                                  stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
