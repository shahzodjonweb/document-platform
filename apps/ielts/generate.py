"""Making bank items with the model: staff run it (`manage.py ielts_generate`), customers never do.

One call writes one item in its kind's strict JSON shape (kinds.SCHEMAS). The
item is tidied and checked (validate.py); a reading set is also answered by
a second call from the passage alone. An item with no problems waits for a
person in Admin → IELTS (`review`); one with problems is kept as `rejected`,
with what was wrong, so a bad batch can be seen rather than silently lost.

What the model is told keeps the bank ours: original writing only, never
published IELTS or Cambridge material, British spelling, topics fit for any
student, and the difficulty of the band asked for.
"""
import re
import secrets
from decimal import Decimal

from django.utils.text import slugify

from . import model_call, validate
from .kinds import (ACADEMIC, CHART, CUE_CARD, GENERAL, KIND_MODULES, LETTER, PART1, READING, SCHEMAS, SOLVER_SCHEMA,
                    TASK2, VOCABULARY)
from .models import IeltsItem

BAND = re.compile(r'^(\d(?:\.5)?)(?:-(\d(?:\.5)?))?$')
AVOID_TITLES = 40

COMMON = (
    'You write original practice material for students preparing for the IELTS test. Everything must be your '
    'own original writing: never reproduce, adapt or closely paraphrase published IELTS papers, Cambridge IELTS '
    'books or any other copyrighted test material, and never present it as official. Use British English '
    'spelling. Choose content fit for an international audience of teenagers and adults: no party politics, no '
    'religion, no violence, no real living people. Match the difficulty to the band range given. Answer in the '
    'JSON shape given; every field is required, so use an empty string, an empty list or 0 for "none".'
)

RULES = {
    READING: (
        'Write one IELTS {module_name} Reading section: a passage and its questions. '
        'The passage: 700–900 words in 5–8 paragraphs labelled A, B, C… in order, with a title. For Academic, '
        'write like an extract from a magazine, journal or book for a non-specialist reader; for General '
        'Training, an everyday or work-related text (a guide, a notice, a staff handbook, a feature article). '
        'Questions: 13 or 14 in total, numbered from 1 in order, in 2–4 groups. Each group is one question type '
        'with its instructions written as the test writes them. Types: '
        'tfng (statements about information; answers TRUE, FALSE or NOT GIVEN, and use all three); '
        'ynng (statements about the writer\'s views; answers YES, NO or NOT GIVEN); '
        'headings (the group\'s options are the headings, labelled i, ii, iii…, with at least two more headings '
        'than questions; each question\'s text is "Paragraph X"; the answer is a heading\'s label); '
        'mcq (each question has options labelled A–D; the answer is a label); '
        'matching_information (which paragraph contains the information; the answer is a paragraph letter); '
        'sentence_completion, summary_completion, short_answer (answers are words copied exactly from the '
        'passage, within the group\'s word_limit of 1–3, which the instructions also state, e.g. "Choose NO '
        'MORE THAN TWO WORDS from the passage for each answer"). '
        'word_limit is 0 for the other types. A group\'s options are empty except for headings; a question\'s '
        'options are empty except for mcq. For every question give: accepted (other correct forms or '
        'spellings, else empty), explanation (one or two sentences on why the answer is right), evidence (the '
        'exact words of the passage that decide it, copied verbatim; empty only when the answer is NOT GIVEN). '
        'Every answer must follow from the passage alone, with exactly one defensible answer: leave out any '
        'statement a careful reader could argue either way.'
    ),
    TASK2: (
        'Write one IELTS Writing Task 2 question and a model answer. question: the prompt as the test gives it, '
        'a statement of a view or a situation followed by the task ("To what extent do you agree or disagree?", '
        '"Discuss both these views and give your own opinion.", "What are the causes of this problem and what '
        'measures could be taken?" …) and "Give reasons for your answer and include any relevant examples from '
        'your own knowledge or experience." essay_type matches the task. planning_tips: 3–5 short tips for '
        'this question. model_answer: 4–5 paragraphs, 270–320 words, at band 8: a clear position throughout, '
        'well-developed ideas with specific examples, natural cohesion, precise vocabulary, varied and accurate '
        'grammar, no memorised phrases. notes: 3–5 points on what makes the answer strong. vocabulary: 8–10 '
        'useful phrases for this topic with short meanings.'
    ),
    CHART: (
        'Write one IELTS Academic Writing Task 1 question about a chart, the chart\'s data, and a model answer. '
        'chart.type: bar, line, pie or table. categories: 3–8 (a line chart\'s are at least 4 points in time). '
        'series: 1–4, each with one value per category (a pie chart has one series, and in per cent its values '
        'add up to 100). Make the data invented but realistic, with clear trends and at least one notable '
        'comparison. chart.title says what, where and when; chart.unit is e.g. "%", "millions", "tonnes". '
        'question: "The chart below shows … Summarise the information by selecting and reporting the main '
        'features, and make comparisons where relevant." model_answer: 4 paragraphs (an introduction that '
        'paraphrases the question, an overview of the main features starting "Overall,", two body paragraphs '
        'with accurate figures), 170–210 words, at band 8; every figure you quote is one in the data. notes: '
        '3–5 points on what makes it strong. vocabulary: 8–10 phrases for describing data with short meanings.'
    ),
    LETTER: (
        'Write one IELTS General Training Writing Task 1 letter question and a model answer. situation: one or '
        'two sentences that set the scene and say who to write to. bullets: exactly 3 points to cover (the '
        'test\'s "In your letter" list). tone: formal (an official or a company), semi_formal (someone you '
        'know a little), informal (a friend). model_answer: the letter\'s paragraphs, 170–200 words, the first '
        'being the greeting line ("Dear …,") and the last the sign-off and a name, covering all three points in '
        'the right tone, at band 8. notes: 3–5 points on what makes it strong. vocabulary: 8–10 phrases for '
        'letters of this kind with short meanings.'
    ),
    PART1: (
        'Write one IELTS Speaking Part 1 topic: 5 questions an examiner asks about it, everyday and personal, in '
        'the order an examiner would ask them. For each, a natural sample answer at band 7–8 (30–60 words, '
        'spoken style, giving a reason or an example) and 2–4 useful phrases.'
    ),
    CUE_CARD: (
        'Write one IELTS Speaking Part 2 cue card and its Part 3 discussion. card.prompt: "Describe …". '
        'card.points: 3 or 4 points the candidate should say. card.closing: the last line, starting "and '
        'explain …". sample_answer: a band 7–8 talk of 200–270 words (about two minutes), in spoken style, '
        'covering every point. part3: 4–5 discussion questions that move from the topic to wider, more abstract '
        'issues, each with a sample answer of 50–90 words.'
    ),
    VOCABULARY: (
        'Write one IELTS vocabulary list for the topic: 24 words or short phrases a candidate at this band '
        'should use when speaking and writing about it, from common to advanced. For each: part_of_speech, a '
        'plain English definition, an example sentence that uses it about the topic, 2–3 collocations, the '
        'Uzbek translation in Latin script (o‘ and g‘ written with ‘), and the Russian translation.'
    ),
}
OUTPUT_TOKENS = {READING: 24000, TASK2: 12000, CHART: 12000, LETTER: 10000, PART1: 10000, CUE_CARD: 12000,
                 VOCABULARY: 16000}
MODULE_NAMES = {ACADEMIC: 'Academic', GENERAL: 'General Training'}


class GenerateError(ValueError):
    """A request staff must fix before anything is made."""


def bands(text):
    """'6-7' → (Decimal('6'), Decimal('7')); '6.5' → both 6.5. Bands 4–9 in half steps."""
    match = BAND.match((text or '').strip())
    if not match:
        raise GenerateError('Give the band as 6 or 6-7 or 5.5-6.5.')
    low = Decimal(match.group(1))
    high = Decimal(match.group(2) or match.group(1))
    if not Decimal(4) <= low <= high <= Decimal(9):
        raise GenerateError('Bands go from 4 to 9, the lower first.')
    return low, high


def request_text(kind, module, low, high, topic, avoid):
    lines = [f'Module: {MODULE_NAMES.get(module, "Academic and General Training")}',
             f'Band range: {low:g}–{high:g}', f'Topic: {topic}']
    if avoid:
        lines.append('Already in the bank, so write something different from: ' + '; '.join(avoid))
    return '\n'.join(lines)


def instructions(kind, module):
    return COMMON + '\n\n' + RULES[kind].format(module_name=MODULE_NAMES.get(module, ''))


def _slug(kind, module, title):
    return f'{slugify(f"{kind}-{module}-{title}")[:100].strip("-")}-{secrets.token_hex(3)}'


def solve(settings, content):
    """The solver's check of a reading set's key: validate.compare's result."""
    answer = model_call.call(settings, stage='ielts_solve', name='ielts_solver',
                             instructions=validate.SOLVER_INSTRUCTIONS, text=validate.solver_request(content),
                             schema=SOLVER_SCHEMA, max_output_tokens=12000)
    return validate.compare(content, answer)


def make(settings, kind, module, low, high, topic):
    """One new item, saved as `review` or `rejected` with its checks. Raises when a model call fails."""
    avoid = list(IeltsItem.objects.filter(kind=kind).exclude(status='rejected')
                 .order_by('-created_at').values_list('title', flat=True)[:AVOID_TITLES])
    content = model_call.call(settings, stage='ielts_generate', name=f'ielts_{kind}', instructions=instructions(kind, module),
                              text=request_text(kind, module, low, high, topic, avoid), schema=SCHEMAS[kind],
                              max_output_tokens=OUTPUT_TOKENS[kind])
    content = validate.clean(kind, content)
    checks = validate.check(kind, content)
    if kind == READING and not checks['problems']:
        checks['solver'] = solve(settings, content)
        checks['problems'] += validate.solver_problems(checks['solver'])
    title = (content.get('title') or topic)[:200]
    return IeltsItem.objects.create(
        slug=_slug(kind, module, title), kind=kind, module=module, band_low=low, band_high=high,
        topic=(content.get('topic') or topic)[:80], title=title, content=content, checks=checks,
        status='rejected' if checks['problems'] else 'review', model=settings['model'][:100])


def generate(kind, module, band, topic, count=1, *, report=print):
    """Make `count` items; the items made. Each call's failure is reported and the next one tried."""
    if kind not in RULES:
        raise GenerateError(f'Unknown kind {kind!r}; one of: {", ".join(RULES)}.')
    if module not in KIND_MODULES[kind]:
        raise GenerateError(f'A {kind} is made for: {", ".join(KIND_MODULES[kind])}.')
    topic = ' '.join((topic or '').split())[:80]
    if not topic:
        raise GenerateError('Give a topic.')
    if not 1 <= count <= 20:
        raise GenerateError('Make 1 to 20 at a time.')
    low, high = bands(band)
    settings = model_call.config()
    made = []
    for number in range(1, count + 1):
        try:
            item = make(settings, kind, module, low, high, topic)
        except Exception as failure:
            report(f'{number}/{count}: the model call failed ({type(failure).__name__}: {getattr(failure, "reason", failure)})')
            continue
        made.append(item)
        flags = f'{len(item.checks["problems"])} problems, {len(item.checks["warnings"])} warnings'
        report(f'{number}/{count}: {item.status} · {item.title} · {flags}')
    return made
