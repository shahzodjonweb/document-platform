"""The designs a new deck's bot review offers, best first, chosen by the model from its description alone.

Before this, a deck's design was the model's choice while writing it, or for a
category the category's first look, and the customer saw neither until the file
came. The review now shows the first as a picture and flips through the rest
(telegram/bot.review_screen), so the look is seen, and changed, before anything
is spent. The first becomes the deck's design unless another is picked: softly,
as a category's look does (domain._prepare_draft), so a colour or "dark" named
in the description still applies over it.

One small call when the review is first drawn. When it cannot be made or fails,
the review offers a fixed list instead (deck_designs.shortlist) and the deck is
designed as before.
"""
import json
import time
import urllib.request

from .deck_designs import CATEGORIES, DESIGNS, SHORTLIST, current, listing

# Measured 2.6–4.4 s on gpt-6-luna (2026-12-15); past this the review offers the fixed list.
TIMEOUT_SECONDS = 6
# Reasoning counts against this: a short list of ids needs little of it.
MAX_OUTPUT_TOKENS = 1500
DESCRIPTION_CHARS = 2000

INSTRUCTIONS = (
    'You choose the designs a slide deck is offered in, before it is written. Read its description and return '
    f'{SHORTLIST} design ids from the list below, best first. The first is the one the deck gets: the design '
    'whose category and mood suit its subject, audience and tone best; do not default to the first entry of '
    'the list. The rest are the next best, varied so that flipping through them is a real choice: light and '
    'dark, calm and bold, different colours. When designs recommended for this kind of deck are given, they '
    'suit that kind of deck; use them where they fit its subject. Colours or a dark theme named in the '
    'description are applied separately, so still choose the closest mood.\n'
)


def schema(photos):
    ids = [key for category, (designs, _) in CATEGORIES.items() if photos or category != 'photo' for key in designs]
    return {'type': 'object', 'additionalProperties': False, 'required': ['designs'],
            'properties': {'designs': {'type': 'array', 'items': {'type': 'string', 'enum': ids}}}}


def body(config, data, *, kind='', recommended=(), photos=True):
    """The call's request body: the instructions and the design list, then the description."""
    from . import tuning
    asked = {'description': (data.get('prompt') or data.get('source_text') or '')[:DESCRIPTION_CHARS],
             'language': data.get('output_locale') or '', 'kind_of_deck': kind,
             'recommended_for_this_kind': [key for key in recommended if key in DESIGNS]}
    sent = {'model': config['model'], 'store': False, 'instructions': INSTRUCTIONS + listing(photos),
            'input': json.dumps(asked, ensure_ascii=False, separators=(',', ':')),
            'max_output_tokens': MAX_OUTPUT_TOKENS,
            'text': {'format': {'type': 'json_schema', 'name': 'deck_designs', 'strict': True,
                                'schema': schema(photos)}}}
    tuning.apply(sent, config, 'writing')
    if 'reasoning' not in tuning._refused:
        sent['reasoning'] = {'effort': 'low'}
    return sent


def ranked(answer, photos=True):
    """The answer's designs that exist, each once and as many as the review shows; [] when none does."""
    picked = []
    for key in answer.get('designs') or ():
        key = current(key) if isinstance(key, str) else ''
        if key in DESIGNS and key not in picked and (photos or DESIGNS[key]['category'] != 'photo'):
            picked.append(key)
    return picked[:SHORTLIST]


def asked(config):
    """Whether there is a model to ask. Off in the test suite, as research.wanted is: put back where it is tested."""
    return config.get('mode') == 'openai' and bool(config.get('api_key')) and bool(config.get('model'))


def _post(request, timeout):
    """Every byte of this call goes through here, so tests can stop it."""
    from .provider import _NoRedirect
    return urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout)


def rank(config, data, *, key, account=None, kind='', recommended=(), photos=True, channel='bot'):
    """Up to SHORTLIST design ids for the deck `data` describes, best first; None when not asked or it failed.

    `channel` is where the review asking is shown (bot, web or mini_app), as the call is recorded.
    """
    if not asked(config):
        return None
    from . import provider_usage, tuning
    from .provider import _close, _Rejected, _reply_text, _validate
    sent = body(config, data, kind=kind, recommended=recommended, photos=photos)
    attempt = provider_usage.start_attempt(key, data.get('feature_id') or 'ai.slides', config['model'],
                                           stage='design', account=account, output_locale=data.get('output_locale'),
                                           origin_channel=channel)
    started, received = time.monotonic(), False
    try:
        def post(request_body):
            request = urllib.request.Request(
                'https://api.openai.com/v1/responses',
                data=json.dumps(request_body, ensure_ascii=False, separators=(',', ':')).encode(),
                headers={'Authorization': 'Bearer ' + config['api_key'], 'Content-Type': 'application/json',
                         'Idempotency-Key': key if request_body is sent else key + '-plain'})
            with _post(request, TIMEOUT_SECONDS) as response:
                return response.read(1_000_001)
        raw = tuning.send(post, sent)
        if len(raw) > 1_000_000:
            raise _Rejected('oversized')
        result = json.loads(raw)
        provider_usage.received(attempt, result, round((time.monotonic() - started) * 1000))
        received = True
        if not isinstance(result, dict) or result.get('status') != 'completed':
            raise _Rejected('not_completed')
        try:
            answer = json.loads(_reply_text(result))
        except json.JSONDecodeError:
            raise _Rejected('not_json') from None
        _validate(answer, sent['text']['format']['schema'])
        provider_usage.finish(attempt, 'succeeded')
        return ranked(answer, photos) or None
    except Exception as failure:
        try:
            _close(attempt, failure, received, started)
        except Exception:
            pass
        return None
