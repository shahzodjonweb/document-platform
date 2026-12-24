"""How a provider call is tuned: reasoning effort and processing tier (Admin → Integrations).

A call's time is about one second plus 9.5 ms per output token, and the model's
reasoning counts as output: in November 2026 it was 31% of all output tokens,
and about 85% of the photo choice's, whose answer is a dozen tokens a slide.
So the effort is a time setting as much as a quality one.

Nothing is sent that is not set, except the photo choice's effort, which is
`low` unless the admin chooses otherwise: the tag ranking already stands in
when its answer is unusable. A writing call keeps the model's own effort until
one is chosen, because a weaker answer there costs the customer the document. A
look-up on the web is always at `low`; so are, until one is chosen, the plan and
the parts of a new deck in Uzbek, which an editor goes over afterwards.

A model that does not take a setting answers 400 and names it. The call is
then sent once more without it, and the setting is left out of every later
call to that model in this process, so a wrong choice in the admin never fails
a job, nor does a second model's refusal slow the first one down.
"""
import json
import urllib.error

EFFORTS = ('none', 'minimal', 'low', 'medium', 'high')
# Priority processing is faster and dearer; 'default' is the account's own.
# Flex is slower and is not offered: these settings exist to save time.
TIERS = ('default', 'priority')
PHOTO_EFFORT = 'low'
_PARAMETERS = ('reasoning', 'service_tier')
# The settings a model refused in this process, as (model, setting): never sent to it again until a restart.
_refused = set()


def takes(model, name):
    """Whether `model` has not refused the setting `name` in this process."""
    return (model, name) not in _refused


def settings(config, kind, model=None):
    """{'reasoning': ..., 'service_tier': ...} for a `kind` of call ('writing' or 'photos') to `model` (the config's own
    when it is not said), or empty."""
    effort = config.get('photo_effort', PHOTO_EFFORT) if kind == 'photos' else config.get('writing_effort', '')
    tier, model = config.get('service_tier', ''), model or config.get('model')
    extra = {}
    if effort in EFFORTS and takes(model, 'reasoning'):
        extra['reasoning'] = {'effort': effort}
    if tier in TIERS and takes(model, 'service_tier'):
        extra['service_tier'] = tier
    return extra


def apply(body, config, kind):
    """The request body with its tuning added; the body itself is changed and returned."""
    body.update(settings(config, kind, body.get('model')))
    return body


def low(body):
    """The request body at low effort (`at`), for a call whose answer is as good without more: a look-up, a new Uzbek
    deck's plan and parts (measured December 2026: the same facts in half the time)."""
    return at(body, 'low')


def at(body, effort):
    """The request body at `effort` whatever the admin chose for the rest; a model that refuses it is asked without."""
    if takes(body.get('model'), 'reasoning'):
        body['reasoning'] = {'effort': effort}
    return body


def refused(error, body):
    """The tuning parameter a provider's 400 refuses, if this body carried it; else None."""
    if not isinstance(error, urllib.error.HTTPError) or error.code != 400:
        return None
    carried = [name for name in _PARAMETERS if name in body]
    if not carried:
        return None
    try:
        raw = error.read(65536)
    except Exception:
        raw = b''
    text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw or '')
    try:
        detail = json.loads(text).get('error') or {}
    except (ValueError, AttributeError):
        detail = {}
    named = str(detail.get('param') or '') if isinstance(detail, dict) else ''
    message = (str(detail.get('message') or '') if isinstance(detail, dict) else '') or text
    for name in carried:
        if named.split('.')[0] == name or name in message:
            return name
    return None


def send(post, body):
    """`post(body)` once, and once more without a tuning setting the model refused.

    `post` sends a body and returns what it read; any other failure is the
    caller's, exactly as before. Every request to the model leaves here, so
    here a call made beside others gives up its database connection.
    """
    from .provider import let_go
    let_go()
    try:
        return post(body)
    except urllib.error.HTTPError as error:
        name = refused(error, body)
        if name is None:
            raise
        _refused.add((body.get('model'), name))
        return post({key: value for key, value in body.items() if key != name})


def forget():
    """Tests: let refused settings be sent again."""
    _refused.clear()
