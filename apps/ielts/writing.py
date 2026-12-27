"""The IELTS writing examiner: quoting an essay check, the scoring call, and what code checks after it.

A check is quoted from a task, a question (a bank item, the student's own
words, or a read photo of it) and the essay (typed, or a read the student
confirmed). Quoting makes an IeltsAttempt holding the question and essay,
encrypted, so the quote and the job carry only its id; it is refused before
anything is counted when the essay is under MIN_WORDS words or not English.
The check is one of the week's AI documents (apps/core/allowance.py).

Scoring is one strict-JSON call with one corrective retry. The model gives
each criterion a whole band, reasons and quoted issues; code does the rest
and never trusts the model with it:
- the word count is ours, and an answer under the task's minimum has its
  task criterion lowered (by one band, two under 80 %), said in the report;
- every issue's quote must be found in the essay, or the issue is dropped
  (how many is kept, for the bench's quote-drop rate);
- the overall band is the rounded mean of the four (bands.py);
- explanations come in the student's language (Uzbek in Latin letters);
  corrections, vocabulary and the rewrite in English, or they are dropped;
- an answer off the question or memorised is flagged in the report, never
  silently marked down.
"""
import hashlib
import logging
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from apps.core.errors import DomainError

from . import bands
from .features import CRITERIA, MAX_ESSAY_CHARS, MAX_QUESTION_CHARS, MAX_WORDS, MIN_QUESTION_CHARS, MIN_WORDS, TASKS, WRITING
from .kinds import CHART, INT, LETTER, STR, TASK2, arr, obj

LANGUAGES = ('en', 'uz', 'ru')
LANGUAGE_NAMES = {'en': 'English', 'uz': 'Uzbek (Latin script)', 'ru': 'Russian'}
CRITERION_NAMES = {
    'task_response': 'Task Response', 'task_achievement': 'Task Achievement',
    'coherence': 'Coherence and Cohesion', 'lexical': 'Lexical Resource', 'grammar': 'Grammatical Range and Accuracy',
}
MAX_REASONS, MAX_ISSUES, MAX_FIX_FIRST, MAX_VOCABULARY = 3, 5, 3, 6
QUOTE_WORDS = (1, 20)
# The longest better word or example sentence the report's table shows.
MAX_EXAMPLE = 500
# Words English prose is full of: a passage with almost none of them is not English, whatever its letters.
COMMON = frozenset('the a an and or but to of in on at for with is are was were be been it this that these those '
                   'they their there we you he she i not can will would should have has had by from as so if more '
                   'people which because also than when what some many most other'.split())
LATIN = re.compile(r'[A-Za-z]')
CYRILLIC = re.compile(r'[Ѐ-ӿ]')
TOKEN = re.compile(r"[A-Za-z']+")
BOOL = {'type': 'boolean'}

CRITERION = obj(band=INT, reasons=arr(STR), issues=arr(obj(quote=STR, correction=STR, explanation=STR)))
SCHEMA = obj(
    criteria=obj(task=CRITERION, coherence=CRITERION, lexical=CRITERION, grammar=CRITERION),
    fix_first=arr(STR),
    vocabulary=arr(obj(used=STR, better=STR, example=STR)),
    rewrite=arr(STR),
    summary=STR,
    progress=arr(STR),
    flags=obj(off_topic=BOOL, memorised=BOOL, not_english=BOOL),
)

TASK_RULES = {
    TASK2: ('Task Response: the answer deals with every part of the question; its position is clear from start to '
            'finish; main ideas are extended and supported with relevant reasons and examples; the conclusion '
            'follows from them. An answer that discusses the topic but not this question is limited here.'),
    CHART: ('Task Achievement: the answer gives a clear overview of the main trends, differences or stages; selects '
            'the key features and compares them, with figures where they matter; reports without giving opinions; '
            'does not list every number mechanically. The chart itself may not be shown to you: then judge how the '
            'answer selects, groups and compares, and do not mark down figures you cannot check.'),
    LETTER: ('Task Achievement: the letter covers all three points the task lists, each developed; its purpose is '
             'clear; its tone (formal, semi-formal or informal) suits the reader and stays consistent; it is set out '
             'as a letter, with an opening and a closing that fit the tone.'),
}

INSTRUCTIONS = """You are an experienced IELTS writing examiner. You estimate the band of one answer to one task, explain the estimate, and show the student how to improve. Mark the answer as it is written: never correct it silently, never reward what is not there.

Give each of the four criteria a whole band from 0 to 9:
- task: {task_rule}
- coherence (Coherence and Cohesion): ideas in a logical order; paragraphs that each have a clear central idea; linking words that are accurate and not mechanical; references (this, they, which) that are clear.
- lexical (Lexical Resource): the range and precision of the vocabulary; natural collocation; less common words used correctly; spelling and word formation.
- grammar (Grammatical Range and Accuracy): the range of sentence structures, complex ones included; how accurate they are; punctuation; how much of the answer is free of errors.

What the bands mean, in short:
9 - fully meets the criterion; natural, precise and virtually free of errors.
8 - fully meets it with very few slips; ideas well developed; wide and precise vocabulary; varied, accurate grammar.
7 - meets it clearly: every part addressed, a clear position, developed ideas; a good range of vocabulary with some less common words; a variety of complex structures, many sentences without errors, a few errors.
6 - meets it adequately: every part addressed, some more fully than others; ideas relevant but not always developed; vocabulary adequate, with errors that do not stop understanding; simple and complex sentences mixed, with some errors.
5 - meets it partly: limited development, repetition or an unclear position; limited vocabulary with noticeable errors; a limited range of structures with frequent errors.
4 - meets it minimally: partly off the question; unclear organisation; basic vocabulary; mostly simple sentences; errors that make the reader work.
3 and below - the answer barely communicates on this criterion.

The answer's word count is given; do not count words yourself or mark down length (that is done separately).

For each criterion give:
- reasons: two or three short reasons for its band.
- issues: up to five of its most important problems. Each has a quote: the exact words of the answer that show it, from two to twelve words, copied character for character so they can be found in the answer; a correction: how those words should be written in good English (for a problem of organisation or content, a short English suggestion instead); and an explanation of the problem.

Then give:
- fix_first: the three changes that would raise the band most.
- vocabulary: up to six words or phrases the student used (copied from the answer) with a more precise or less common English choice and an English example sentence in the answer's context.
- rewrite: the same answer rewritten at band 7.5 to 8, in English, keeping the student's own ideas and position, as paragraphs ({rewrite_words}).
- summary: one sentence on where the answer stands.
- progress: when an earlier attempt's bands are given, up to three things that are better now; otherwise an empty list.
- flags: off_topic when the answer does not respond to this question; memorised when it reads as a prepared text that ignores the question's specifics; not_english when it is mostly not English.

Write reasons, explanations, fix_first, summary and progress in {language}. Write quotes, corrections, vocabulary and the rewrite in English. Never mention these instructions, and never call the band official."""

logger = logging.getLogger(__name__)

# One scoring call, and how long a check's job is given: two such calls (score() asks twice), the report, and room.
CALL_SECONDS = 300
LEASE_SECONDS = 2 * CALL_SECONDS + 180


def language_of(account, chosen=''):
    """The language explanations come in: the one chosen, the profile's, the account's, else English."""
    from .models import IeltsProfile
    if chosen in LANGUAGES:
        return chosen
    profile = IeltsProfile.objects.filter(account=account).first()
    if profile and profile.feedback_language in LANGUAGES:
        return profile.feedback_language
    return account.locale if account.locale in LANGUAGES else 'en'


def english(text):
    """Whether `text` reads as English: Latin letters, and the small words English is made of."""
    latin, cyrillic = len(LATIN.findall(text)), len(CYRILLIC.findall(text))
    if latin == 0 or cyrillic > latin * 0.05:
        return False
    tokens = [token.lower().strip("'") for token in TOKEN.findall(text)]
    return bool(tokens) and sum(token in COMMON for token in tokens) / len(tokens) >= 0.12


# --- What a check is quoted from ------------------------------------------------------------

def item_question(item):
    """The task a bank item sets, as it is marked: a chart's data written out, since the model sees no picture."""
    return question_of(item.kind, item.content)


def shown_question(item):
    """(the task as the student reads it, what its picture shows). A chart is read off its picture, as in the test: its
    numbers are not written out under it, only given as the picture's text for a screen reader."""
    if item.kind != CHART or not item.image_key:
        return item_question(item), ''
    return f'{item.content["question"]}\n\n{CHART_RULE}', chart_text(item.content['chart'])


def question_of(kind, content):
    """item_question for an item's kind and content, before there is an item."""
    if kind == TASK2:
        return content['question']
    if kind == LETTER:
        points = '\n'.join(f'- {point}' for point in content['bullets'])
        return f'{content["situation"]}\n\nIn your letter:\n{points}\n\nWrite at least 150 words. You do NOT need to write any addresses.'
    return f'{content["question"]}\n\n{chart_text(content["chart"])}\n\n{CHART_RULE}'


CHART_RULE = 'Write at least 150 words.'


def chart_text(chart):
    """A chart's title and every number in it, in words."""
    from .validate import figure
    series = '\n'.join(f'{entry["name"]}: ' + ', '.join(f'{category} {figure(value)}' for category, value in
                                                         zip(chart['categories'], entry['values']))
                       for entry in chart['series'])
    unit = f' ({chart["unit"]})' if chart.get('unit') else ''
    return f'The {chart["type"]} chart, "{chart["title"]}"{unit}:\n{series}'


def _question(account, task, data):
    """(question text, where it came from, the bank item or None) for a quote."""
    from .models import IeltsItem
    spec = TASKS[task]
    if data.get('item_slug'):
        item = IeltsItem.objects.filter(slug=str(data['item_slug'])[:120], status='published').first()
        if item is None or item.kind != spec['kind']:
            raise DomainError('not_found', 404)
        return item_question(item), 'bank', item
    if data.get('question_read_id'):
        result = _read_text(account, data['question_read_id'], 'question')
        text = result['text']
        source = 'photo'
    else:
        text = data.get('question_text')
        if not isinstance(text, str):
            raise DomainError('ielts_question_required')
        source = 'typed'
    text = text.strip()
    if not MIN_QUESTION_CHARS <= len(text) <= MAX_QUESTION_CHARS:
        raise DomainError('ielts_question_required')
    return text, source, None


def _read_text(account, read_id, purpose):
    from .models import IeltsEssayRead
    from .reads import result_of
    try:
        row = IeltsEssayRead.objects.filter(pk=str(read_id), account=account, purpose=purpose).first()
    except Exception:
        row = None
    if row is None:
        raise DomainError('not_found', 404)
    if row.status in ('queued', 'reading'):
        raise DomainError('ielts_reading', 409, retryable=True)
    result = result_of(row)
    if result is None:
        raise DomainError(row.error or 'ielts_nothing_read', 409)
    return result


def _essay(account, data):
    """(the essay's text, where it came from): the student's typed text wins over a read they corrected."""
    text = data.get('essay_text')
    if isinstance(text, str) and text.strip():
        source = 'typed'
    elif data.get('read_id'):
        text, source = _read_text(account, data['read_id'], 'essay')['text'], 'photo'
    else:
        raise DomainError('ielts_essay_required')
    from .reads import tidy
    text = tidy(unicodedata.normalize('NFC', text))
    if len(text) > MAX_ESSAY_CHARS:
        raise DomainError('ielts_essay_too_long', 413, {'limit': MAX_WORDS})
    return text, source


def _target(account, data):
    value = data.get('target_band')
    if value in (None, ''):
        from .models import IeltsProfile
        profile = IeltsProfile.objects.filter(account=account).first()
        return profile.target_band if profile else None
    try:
        band = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise DomainError('invalid_parameters') from None
    if not band.is_finite() or band * 2 != int(band * 2) or not Decimal('4') <= band <= Decimal('9'):
        raise DomainError('invalid_parameters')
    return band


def require(account):
    """IELTS is on for this account (Admin → IELTS bank), with beta tools: else feature_unavailable."""
    from django.conf import settings
    from . import access
    if not settings.ENABLE_BETA_TOOLS or not access.available(account):
        raise DomainError('feature_unavailable', 409)


def quote(account, data):
    """(Quote, IeltsAttempt, warnings) for checking an essay. Refused before anything is counted when it cannot be checked."""
    from apps.core.allowance import require_ai_document
    from apps.core.channel_gate import require as require_channels
    from apps.core.models import Quote
    from apps.core.policy import POLICY_VERSION, plan_limits
    from apps.core.services import record_event
    from apps.studio.domain import pack
    from . import model_call
    from .models import IeltsAttempt
    from .validate import essay_words as count
    require(account)
    task = data.get('task')
    if task not in TASKS:
        raise DomainError('invalid_parameters')
    question, question_source, item = _question(account, task, data)
    essay, essay_source = _essay(account, data)
    words = count(essay)
    if words < MIN_WORDS:
        raise DomainError('ielts_essay_too_short', 422, {'words': words, 'minimum': MIN_WORDS})
    if words > MAX_WORDS:
        raise DomainError('ielts_essay_too_long', 413, {'limit': MAX_WORDS})
    if not english(essay):
        raise DomainError('ielts_essay_not_english', 422)
    previous = None
    if data.get('previous_attempt_id'):
        previous = IeltsAttempt.objects.filter(pk=str(data['previous_attempt_id']), account=account, status='done',
                                               task=task).first()
        # One deleted since ("Delete my IELTS history"): nothing to compare with, and the essay is still checked.
    target = _target(account, data)
    language = language_of(account, data.get('feedback_language', ''))
    require_channels(account)
    require_ai_document(account)
    try:
        config = model_call.config()
    except model_call.NotConfigured:
        raise DomainError('provider_not_configured', 503) from None
    sealed = pack({'question': question, 'question_source': question_source, 'essay': essay, 'essay_source': essay_source})
    attempt = IeltsAttempt.objects.create(account=account, task=task, item=item, encrypted_input=sealed, words=words,
                                          target_band=target, feedback_language=language, previous=previous)
    quoted = Quote.objects.create(
        account=account, feature_id=WRITING, input_ids=[], input_fingerprints=[],
        parameters={'ielts_attempt_id': str(attempt.pk), 'snapshot': hashlib.sha256(bytes(sealed)).hexdigest(), 'task': task},
        policy={'plan': account.plan, 'version': POLICY_VERSION, 'tariff_version': 'ielts-writing-v1',
                'limits': plan_limits(account), 'provider_model': config['model'], 'lease_seconds': LEASE_SECONDS},
        expires_at=timezone.now() + timedelta(minutes=10))
    record_event(account, 'quote.created', properties={'words': words}, feature_id=WRITING)
    warnings = ['under_length'] if words < TASKS[task]['min_words'] else []
    return quoted, attempt, warnings


def requote(account, attempt_id, essay=None):
    """A new quote for an attempt's question and essay: (Quote, IeltsAttempt, warnings).

    For a quote that ran out before its Check was tapped, a check that failed,
    or an essay Telegram split into two messages (`essay`, the whole text now).
    The question stays as it was asked; an attempt only quoted is replaced.
    """
    from apps.studio.domain import unpack
    from .models import IeltsAttempt
    stopped(account)
    old = IeltsAttempt.objects.select_related('item').filter(pk=str(attempt_id), account=account).first()
    if old is None or busy(old):
        raise DomainError('not_found', 404)
    sealed = unpack(old.encrypted_input)
    data = {'task': old.task, 'essay_text': sealed['essay'] if essay is None else essay,
            'feedback_language': old.feedback_language,
            'target_band': bands.text(old.target_band) if old.target_band is not None else ''}
    if old.item_id and old.item and old.item.status == 'published':
        data['item_slug'] = old.item.slug
    else:
        data['question_text'] = sealed['question']
    if old.previous_id:
        data['previous_attempt_id'] = str(old.previous_id)
    result = quote(account, data)
    if old.status == 'quoted':
        old.delete()
    return result


def stopped(account=None):
    """Fail the checks whose job ended without them: cancelled while it waited, or its worker stopped. How many."""
    from .models import IeltsAttempt
    rows = IeltsAttempt.objects.filter(status__in=('quoted', 'scoring'), job__status__in=('failed', 'canceled', 'expired'))
    if account is not None:
        rows = rows.filter(account=account)
    return rows.update(status='failed', error='check_stopped', finished_at=timezone.now())


def busy(attempt):
    """Whether this attempt is being checked, or its job waits for its turn."""
    return attempt.status == 'scoring' or (attempt.status == 'quoted' and attempt.job_id is not None)


def submitted(job):
    """The job a quote became, kept on its attempt at once, so a check waiting for its turn is known as one."""
    from .models import IeltsAttempt
    IeltsAttempt.objects.filter(pk=(job.parameters or {}).get('ielts_attempt_id'), account_id=job.account_id,
                                status='quoted').update(job=job)


def validate_quote(account, quote):
    """At submission: the attempt the quote was made for is unchanged and unchecked, and the model is the same. No files."""
    from . import model_call
    from .models import IeltsAttempt
    require(account)
    attempt = IeltsAttempt.objects.filter(pk=quote.parameters.get('ielts_attempt_id'), account=account).first()
    if (attempt is None or attempt.status != 'quoted'
            or hashlib.sha256(bytes(attempt.encrypted_input)).hexdigest() != quote.parameters.get('snapshot')):
        raise DomainError('version_conflict', 409)
    try:
        model = model_call.config()['model']
    except model_call.NotConfigured:
        raise DomainError('provider_not_configured', 503) from None
    if model != quote.policy.get('provider_model'):
        raise DomainError('provider_changed', 409)
    return []


# --- Scoring ---------------------------------------------------------------------------------

UNREAD = ('[?] in the answer stands for a word of the student\'s handwriting that could not be read. It is not the '
          'student\'s mistake: never quote it, never mark it down, and never guess what it was.')


def request_text(task, question, essay, words, target, previous):
    spec = TASKS[task]
    lines = [f'Task: {spec["label"]}', '', 'Question:', question, '',
             f'Answer ({words} words; the task asks for at least {spec["min_words"]}):', '<<<', essay, '>>>', '',
             *([UNREAD, ''] if '[?]' in essay else []),
             f'Target band: {bands.text(target) if target is not None else "not given"}']
    if previous:
        scores = previous['scores']
        lines.append('Earlier attempt at this answer: overall ' + previous['overall'] + '; '
                     + ', '.join(f'{name} {scores.get(name)}' for name in CRITERIA))
    return '\n'.join(lines)


def instructions(task, language):
    kind = TASKS[task]['kind']
    rewrite = 'about 280 words' if kind == TASK2 else 'about 170 words'
    return INSTRUCTIONS.format(task_rule=TASK_RULES[kind], language=LANGUAGE_NAMES[language], rewrite_words=rewrite)


FLAT = str.maketrans({'‘': "'", '’': "'", 'ʼ': "'", '“': '"', '”': '"', '–': '-', '—': '-'})


def _flat(text):
    """Text as quotes are looked for in it: one kind of quote mark and dash. One character for one, so offsets hold."""
    return str(text or '').translate(FLAT)


def find(essay, quote):
    """(start, end) of `quote` in `essay`, spaces and quote marks aside; None when it is not there.

    Whole words only ("then" is not the end of "strengthen"), and written as quoted before another case of it:
    a note on "i think" is not put on a correct "I think".
    """
    quote = ' '.join(_flat(unicodedata.normalize('NFC', str(quote or ''))).split())
    if not quote:
        return None
    pattern = r'\s+'.join(re.escape(part) for part in quote.split(' '))
    pattern = (r'(?<!\w)' if quote[0].isalnum() else '') + pattern + (r'(?!\w)' if quote[-1].isalnum() else '')
    essay = _flat(essay)
    match = re.search(pattern, essay) or re.search(pattern, essay, re.IGNORECASE)
    return (match.start(), match.end()) if match else None


def _in_language(text, language):
    text = ' '.join(str(text or '').split())
    if language == 'uz':
        from apps.studio.scripts import to_script
        text = to_script(text, 'uz')
    return text


def _english(text):
    text = ' '.join(str(text or '').split())
    return '' if CYRILLIC.search(text) else text


def length_cap(task, words):
    """How many bands an under-length answer's task criterion loses: 0 at the minimum, 1 under it, 2 under 80 %."""
    minimum = TASKS[task]['min_words']
    if words >= minimum:
        return 0
    return 1 if words >= minimum * 0.8 else 2


def settle(raw, *, task, essay, words, language, target=None, previous=None, question=''):
    """The report from the model's answer, checked in code. DomainError('provider_failed') for bands it cannot give."""
    spec = TASKS[task]
    criteria, candidates = [], []
    for index, key in enumerate(CRITERIA):
        entry = raw['criteria'][key]
        band = bands.whole(entry['band'])
        if band is None:
            raise DomainError('provider_failed', 502, retryable=True)
        criteria.append({'key': key, 'name': spec['criterion'] if key == 'task' else key, 'band': band,
                         'reasons': [_in_language(reason, language) for reason in entry['reasons'] if str(reason).strip()][:MAX_REASONS],
                         'issues': []})
        candidates += [(index, order, issue) for order, issue in enumerate(entry['issues'])]
    # Each mistake is marked once. The words of two notes may not overlap, so the narrower note wins:
    # "goverment" (a spelling) is kept over a whole clause quoted for the argument it makes.
    found = []
    for index, order, issue in candidates:
        span = find(essay, issue['quote'])
        size = len(str(issue['quote']).split())
        # A word that could not be read is never the student's mistake.
        fits = span and QUOTE_WORDS[0] <= size <= QUOTE_WORDS[1] and '[?]' not in essay[span[0]:span[1]]
        found.append((index, order, issue, span if fits else None))
    kept, dropped, taken = 0, 0, []
    for index, order, issue, span in sorted(found, key=lambda row: (row[3] is None, row[3] and row[3][1] - row[3][0], row[0], row[1])):
        if span is None or any(span[0] < end and start < span[1] for start, end in taken):
            dropped += 1
            continue
        if len(criteria[index]['issues']) >= MAX_ISSUES:
            continue
        taken.append(span)
        kept += 1
        criteria[index]['issues'].append({'quote': essay[span[0]:span[1]], 'start': span[0], 'end': span[1],
                                          'correction': _english(issue['correction']),
                                          'explanation': _in_language(issue['explanation'], language)})
    cut = length_cap(task, words)
    if cut:
        criteria[0]['band'] = max(0, criteria[0]['band'] - cut)
    # Notes are numbered in the order they appear in the essay, as the marked essay shows them.
    order = sorted((issue['start'], index, position) for index, criterion in enumerate(criteria)
                   for position, issue in enumerate(criterion['issues']))
    for number, (_, index, position) in enumerate(order, 1):
        criteria[index]['issues'][position]['n'] = number
    vocabulary = []
    for entry in raw['vocabulary']:
        better, example = _english(entry['better']), _english(entry['example'])
        if better and example and max(len(better), len(example)) <= MAX_EXAMPLE and find(essay, entry['used']):
            vocabulary.append({'used': ' '.join(str(entry['used']).split()), 'better': better, 'example': example})
    overall = bands.mean([criterion['band'] for criterion in criteria])
    flags = {name: bool(raw['flags'][name]) for name in ('off_topic', 'memorised', 'not_english')}
    return {
        'task': task, 'question': question, 'words': words, 'min_words': spec['min_words'], 'under_length': cut,
        'language': language, 'overall': bands.text(overall), 'target': bands.text(target) if target is not None else None,
        'criteria': criteria,
        'fix_first': [_in_language(line, language) for line in raw['fix_first'] if str(line).strip()][:MAX_FIX_FIRST],
        'vocabulary': vocabulary[:MAX_VOCABULARY],
        'rewrite': [paragraph for paragraph in (_english(line) for line in raw['rewrite']) if paragraph],
        'summary': _in_language(raw['summary'], language),
        'progress': [_in_language(line, language) for line in raw['progress'] if str(line).strip()][:3] if previous else [],
        'previous': previous, 'flags': flags, 'quotes': {'kept': kept, 'dropped': dropped},
    }


def score(config, *, task, question, essay, words, language, target=None, previous=None, job=None, account=None,
          feature=WRITING):
    """The checked report for one essay: one call, and once more if its answer was cut off or unusable.

    `feature` is what the usage row says paid for it: a customer's check, or
    the bank's own model answers (model_call.FEATURE).
    """
    from apps.studio.provider import _CutOff, _Rejected
    from . import model_call
    text = request_text(task, question, essay, words, target, previous)
    last = None
    for _ in range(2):
        try:
            raw = model_call.call(config, stage='ielts_score', name='ielts_writing', instructions=instructions(task, language),
                                  text=text, schema=SCHEMA, max_output_tokens=12000, timeout=CALL_SECONDS,
                                  feature=feature, job=job, account=account)
            return settle(raw, task=task, essay=essay, words=words, language=language, target=target,
                          previous=previous, question=question)
        except (_CutOff, _Rejected) as failure:
            last = failure
        except DomainError as failure:
            if failure.code != 'provider_failed':
                raise
            last = failure
        except (OSError, ValueError) as failure:
            last = failure
    raise DomainError('provider_failed', 502, retryable=True) from last


def forget(account):
    """Everything IELTS holds of one account: its checks (essays and feedback), mocks, downloads, reads and profile. How many rows."""
    from .models import IeltsAttempt, IeltsDownload, IeltsEssayRead, IeltsMock, IeltsProfile
    return sum(model.objects.filter(account=account).delete()[0]
               for model in (IeltsAttempt, IeltsMock, IeltsDownload, IeltsEssayRead, IeltsProfile))


def cleanup(now=None):
    """Reads past their day, checks quoted but never submitted after a day, all of an account being deleted, checks
    whose job stopped, and mocks whose time is up handed to their marking (mocks.finish_due). Files whose drawing
    was mended are redrawn."""
    from . import bank
    from .mocks import finish_due
    from .models import IeltsAttempt, IeltsDownload, IeltsEssayRead, IeltsMock, IeltsProfile
    from .reads import cleanup as cleanup_reads
    now = now or timezone.now()
    stopped()
    unsent, _ = IeltsAttempt.objects.filter(status='quoted', job__isnull=True, created_at__lt=now - timedelta(days=1)).delete()
    leaving = sum(model.objects.filter(account__deletion_requested_at__isnull=False).delete()[0]
                  for model in (IeltsAttempt, IeltsMock, IeltsDownload, IeltsEssayRead, IeltsProfile))
    # Downloads only count within their week.
    IeltsDownload.objects.filter(created_at__lt=now - timedelta(days=15)).delete()
    try:
        bank.redraw()
    except Exception:  # a picture that cannot be drawn never holds up the rest of the cleanup
        logger.exception('Published IELTS files could not be drawn again')
    return cleanup_reads(now) + unsent + leaving + finish_due(now)
