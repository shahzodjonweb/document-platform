"""One strict-JSON call to the model for IELTS, accounted like every other provider call.

The same Responses API, settings (Admin → Integrations → AI) and usage rows
as the documents (apps/studio/provider.py). The feature id on the usage row
says what paid for it: `ielts.bank` for making the bank, `ielts.writing_check`
for reading and scoring a customer's essay (with their account and job), so
Admin → AI usage shows each. Any failure raises; the caller decides what it
means. Nothing sent or received is logged: an essay is the customer's.
"""
import json
import time
import urllib.request

API = 'https://api.openai.com/v1/responses'
FEATURE = 'ielts.bank'
MAX_RESPONSE = 2_000_000


class NotConfigured(RuntimeError):
    """The AI integration is not set to OpenAI with a key."""


def config():
    from operations.integrations import ai_config
    settings = ai_config()
    if settings['mode'] != 'openai' or not settings['api_key'] or not settings['model']:
        raise NotConfigured('Set Admin → Integrations → AI to OpenAI, with a model and a key, to make the IELTS bank.')
    return settings


def _post(request, timeout):
    """Every byte of this call goes through here, so tests can stop it."""
    from apps.studio.provider import _NoRedirect
    return urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout)


def image_part(jpeg, detail='high'):
    """A picture for `content`: handwriting needs `high`, which reads it in tiles."""
    import base64
    return {'type': 'input_image', 'detail': detail, 'image_url': 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode()}


def call(settings, *, stage, name, instructions, text='', schema, max_output_tokens, timeout=300, content=None,
         feature=FEATURE, job=None, account=None):
    """The model's answer to `text` (or the parts in `content`) under `instructions`, as JSON valid against `schema`."""
    from apps.studio import provider_usage, tuning
    from apps.studio.provider import _CutOff, _Rejected, _close, _reply_text, _validate
    parts = list(content) if content is not None else [{'type': 'input_text', 'text': text}]
    body = {'model': settings['model'], 'store': False, 'instructions': instructions,
            'input': [{'role': 'user', 'content': parts}],
            'max_output_tokens': max_output_tokens,
            'text': {'format': {'type': 'json_schema', 'name': name, 'strict': True, 'schema': schema}}}
    tuning.apply(body, settings, 'writing')
    # The bank is made by staff for no one's account: it is production spending all the same.
    attempt = provider_usage.start_attempt(f'ielts-{stage}-{time.time_ns()}', feature, settings['model'], stage=stage,
                                           job=job, account=account,
                                           environment='production' if feature == FEATURE else None)
    started, received = time.monotonic(), False
    try:
        def post(sent):
            request = urllib.request.Request(
                API, data=json.dumps(sent, separators=(',', ':')).encode(),
                headers={'Authorization': 'Bearer ' + settings['api_key'], 'Content-Type': 'application/json'})
            with _post(request, timeout) as response:
                return response.read(MAX_RESPONSE + 1)
        raw = tuning.send(post, body)
        if len(raw) > MAX_RESPONSE:
            raise _Rejected('oversized')
        result = json.loads(raw)
        provider_usage.received(attempt, result, round((time.monotonic() - started) * 1000))
        received = True
        if not isinstance(result, dict):
            raise _Rejected('no_output')
        if result.get('status') == 'incomplete':
            raise _CutOff()
        if result.get('status') != 'completed':
            raise _Rejected('not_completed')
        try:
            answer = json.loads(_reply_text(result))
        except json.JSONDecodeError:
            raise _Rejected('not_json') from None
        _validate(answer, schema)
        provider_usage.finish(attempt, 'succeeded')
        return answer
    except Exception as failure:
        _close(attempt, failure, received, started)
        raise
