"""Making bank items with the model: staff run it (`manage.py ielts_generate`), customers never do.

One call writes one item in its kind's strict JSON shape (kinds.SCHEMAS). The
item is tidied and checked (validate.py); a reading set is also answered by
a second call from the passage alone, a chart's model answer is read against
the chart's data, and every model answer is marked by the essay examiner. An
item with no problems waits for a person in Admin → IELTS (`review`); one with
problems is kept as `rejected`, with what was wrong, so a bad batch can be
seen rather than silently lost.

Staff make items from Admin → IELTS, which queues them for the cleanup
container (apps/ielts/making.py); `manage.py ielts_generate` makes them at
once, where a shell is at hand.

What the model is told keeps the bank ours: original writing only, never
published IELTS or Cambridge material, British spelling, topics fit for any
student, and the difficulty of the band asked for.
"""
import re
import secrets
from decimal import Decimal

from django.utils.text import slugify

from . import model_call, validate
from .kinds import (ACADEMIC, ACCEPTED_SCHEMA, CHART, CHART_FACTS_SCHEMA, CUE_CARD, GENERAL, KIND_MODULES, LETTER,
                    PART1, READING, SCHEMAS, SOLVER_SCHEMA, TASK2, VOCABULARY)
from .models import IeltsItem

BAND = re.compile(r'^(\d(?:\.5)?)(?:-(\d(?:\.5)?))?$')
AVOID_TITLES = 40
# A line added to one request ("Essay type: discussion"), so a batch can be spread over the test's variants.
BRIEF_CHARS = 200

COMMON = (
    'You write original practice material for students preparing for the IELTS test. Everything must be your '
    'own original writing: never reproduce, adapt or closely paraphrase published IELTS papers, Cambridge IELTS '
    'books or any other copyrighted test material, and never present it as official. Use British English '
    'spelling. Choose content fit for an international audience of teenagers and adults: no party politics, no '
    'religion, no violence, no real living people. State only facts you are sure of: leave out a date, figure, '
    'route or detail you would have to guess, since students learn from it. Match the difficulty to the band '
    'range given. Answer in the '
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
        'mcq (each question has options labelled A–D; the answer is a label, and the answers of a group are '
        'spread over the letters); '
        'matching_information (which paragraph contains the information; the answer is a paragraph letter; '
        'when a letter answers more than one question the instructions add "NB You may use any letter more '
        'than once."); '
        'sentence_completion, summary_completion, short_answer (answers are words copied exactly from the '
        'passage, within the group\'s word_limit of 1–3, which the instructions also state, e.g. "Choose NO '
        'MORE THAN TWO WORDS from the passage for each answer"). '
        'word_limit is 0 for the other types. A group\'s options are empty except for headings; a question\'s '
        'options are empty except for mcq. For every question give: accepted (other correct forms or '
        'spellings, else empty), explanation (one or two sentences on why the answer is right), evidence (the '
        'exact words of the passage that decide it, copied verbatim; empty only when the answer is NOT GIVEN). '
        'Every answer must follow from the passage alone, with exactly one defensible answer: leave out any '
        'statement a careful reader could argue either way. A tfng statement states a fact about the subject; a '
        'ynng statement states a view the writer may hold ("The writer believes…" belongs in ynng, never tfng). '
        'Neither is ever a claim about the passage itself ("The passage states…", "The text mentions…") or about '
        'its own examples and what it describes ("The example trial lasted…", "The workplace described in the '
        'passage…"): the passage gives advice or facts, so state them as facts. Never call a place, person or '
        'organisation in the passage fictional, invented or imaginary. Never '
        'let a statement turn on a hedge (most, often, only, some) the passage does not use in the same way. A NOT '
        'GIVEN statement is one the passage neither supports nor contradicts: never word it as known, proven, '
        'required or always where the passage says it is uncertain, possible or a choice, which makes it FALSE, '
        'and never ask about something a closed list or rule in the passage already rules out ("There are two '
        'ways…", "only…", "do not assume…"), which also makes it FALSE. '
        'A written answer is the only wording of the passage that fits its question: where the passage names two '
        'things together ("salad leaves and herbs", "exits and fire equipment"), ask about one by a detail only '
        'it has, or ask for both. Count the words of every written answer and of everything in accepted; none may '
        'exceed the group\'s word_limit. Make most written answers one word: put a describing word that goes with '
        'the answer into the sentence around the gap ("A short profile states the applicant\'s professional '
        '______." → focus; "What kind of relatives…?" → close), so the student never has to guess whether it '
        'belongs; use two or three words only for a name or a fixed term that cannot be split ("carbon dioxide", '
        '"Greenwich Mean Time"). Put in accepted the forms a fair marker also accepts (British or American '
        'spelling, and the key without a describing word when that alone answers the question: "ash" for "volcanic '
        'ash"); every accepted form reads correctly in the question\'s gap, so keep the key\'s singular or plural '
        'where the sentence needs it ("they are", "This is its") and "a" or "an" before a gap fits every form. '
        'A sentence_completion or summary_completion question is a sentence with its gap '
        'written ______; a short_answer question is a direct question. In headings, each paragraph asked about has its own heading, never one '
        'another paragraph shares; write each such paragraph around one main idea, and its heading sums up the whole '
        'paragraph, not its first sentences or one half of it. The headings that are not answers are about the passage\'s '
        'subject, so a reader must read to rule them out, yet each clearly fails to fit every paragraph asked '
        'about. Each question tests a different sentence of the passage. No question\'s wording or options give '
        'away another\'s answer: no option or stem contains another question\'s key, and no question names a '
        'paragraph together with the gist its heading asks for. A set with a headings group has no '
        'matching_information group, since finding a paragraph\'s information gives away its heading. Word every question so that its key, as the passage words it, '
        'answers it as asked (a question "What should staff do…?" is not answered by "looking away").'
    ),
    TASK2: (
        'Write one IELTS Writing Task 2 question and a model answer. question: the prompt as the test gives it, '
        'a statement of a view or a situation followed by the task ("To what extent do you agree or disagree?", '
        '"Discuss both these views and give your own opinion.", "What are the causes of this problem and what '
        'measures could be taken?" …) and "Give reasons for your answer and include any relevant examples from '
        'your own knowledge or experience." essay_type matches the task. "To what extent do you agree or '
        'disagree?" follows a single statement; two opposing views always take "Discuss both these views and give '
        'your own opinion." planning_tips: 3–5 short tips for '
        'this question that help a student plan whichever position they choose: never tell them which side to '
        'take or what to conclude. A tip on deciding a position names every position open to the student (agree, '
        'disagree or partly agree), never only agreeing ones. model_answer: 4–5 paragraphs, 270–320 words, at '
        'band 8: a clear position throughout, '
        'well-developed ideas with specific examples, natural cohesion, precise vocabulary, varied and accurate '
        'grammar, no memorised phrases. notes: 3–5 points on what makes the answer strong. vocabulary: 8–10 '
        'useful phrases for this topic with short meanings.'
    ),
    CHART: (
        'Write one IELTS Academic Writing Task 1 question about a chart, the chart\'s data, and a model answer. '
        'chart.type: bar, line, pie or table. categories: 3–8 (a line chart\'s are 4–12 points in time, such as the months of a year). '
        'series: 1–4, each with one value per category (a pie chart has one series, and in per cent its values '
        'add up to 100). Make the data invented but realistic, with clear trends and at least one notable '
        'comparison. chart.title says what, where and when; chart.unit is e.g. "%", "millions", "tonnes". '
        'question: "The chart below shows … Summarise the information by selecting and reporting the main '
        'features, and make comparisons where relevant.", naming what the student sees ("The table below shows…" '
        'for a table, "The graph below shows…" for a line chart). model_answer: 4 paragraphs (an introduction that '
        'paraphrases the question, an overview of the main features starting "Overall,", two body paragraphs '
        'with accurate figures), 170–210 words, at band 8; every figure you quote is one in the data, and every '
        'ranking, trend and comparison holds for every point it covers. It reports only what the chart shows: '
        'never call a place or the data invented, fictional or imaginary, and add no causes or interpretation. notes: '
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
        'spoken style, giving a reason or an example) and 2–4 useful phrases, each used word for word in its '
        'answer. The answers sound like a learner living in Uzbekistan (its towns, food and customs; English as '
        'the language being learned), and every question is grammatically correct.'
    ),
    CUE_CARD: (
        'Write one IELTS Speaking Part 2 cue card and its Part 3 discussion. card.prompt: "Describe …". '
        'card.points: 3 or 4 points the candidate should say. card.closing: the last line, starting "and '
        'explain …". sample_answer: a band 7–8 talk of 200–270 words (about two minutes), in spoken style, '
        'covering every point. part3: 4–5 discussion questions that move from the topic to wider, more abstract '
        'issues, each with a sample answer of 50–90 words. The answers sound like a learner living in Uzbekistan, '
        'and every question is grammatically correct.'
    ),
    VOCABULARY: (
        'Write one IELTS vocabulary list for the topic: 30 words or short phrases a candidate at this band '
        'should use when speaking and writing about it, from common to advanced. For each: part_of_speech, a '
        'plain English definition, an example sentence that uses it about the topic, 2–3 collocations, the '
        'Uzbek translation in Latin script (o‘ and g‘ written with ‘), and the Russian translation. Each '
        'collocation contains the word itself in the sense defined, and none teaches a common error ("the reason '
        'is because"). Both translations carry the sense of the definition, not a near word ("rewarding" is '
        '"qoniqish bag‘ishlaydigan", not "qoniqarli", which means "satisfactory").'
    ),
}
OUTPUT_TOKENS = {READING: 24000, TASK2: 12000, CHART: 12000, LETTER: 10000, PART1: 10000, CUE_CARD: 12000,
                 VOCABULARY: 20000}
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


def request_text(kind, module, low, high, topic, avoid, brief=''):
    lines = [f'Module: {MODULE_NAMES.get(module, "Academic and General Training")}',
             f'Band range: {low:g}–{high:g}', f'Topic: {topic}']
    if brief:
        lines.append(brief)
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


def accept(settings, content):
    """Add the other forms a fair examiner accepts to a reading set's written answers; [(number, form)] added."""
    if not validate.written_questions(content):
        return []
    found = model_call.call(settings, stage='ielts_accept', name='ielts_accepted',
                            instructions=validate.ACCEPTED_INSTRUCTIONS, text=validate.accepted_request(content),
                            schema=ACCEPTED_SCHEMA, max_output_tokens=8000)
    return validate.add_accepted(content, found)


def check_chart(settings, content):
    """Problems the chart checker finds in a chart's model answer: statements its data does not support."""
    from .writing import question_of
    found = model_call.call(settings, stage='ielts_chart_facts', name='ielts_chart_facts',
                            instructions=validate.CHART_FACTS_INSTRUCTIONS,
                            text=validate.chart_facts_request(question_of(CHART, content), '\n\n'.join(content['model_answer'])),
                            schema=CHART_FACTS_SCHEMA, max_output_tokens=6000)
    return validate.chart_fact_problems(found)


def mark(settings, kind, content):
    """(the examiner's marks for a model answer as Admin keeps them, their problems)."""
    from .features import TASK_OF_KIND
    from .writing import question_of, score
    essay = '\n\n'.join(content['model_answer'])
    report = score(settings, task=TASK_OF_KIND[kind], question=question_of(kind, content), essay=essay,
                   words=validate.words(essay), language='en', feature=model_call.FEATURE)
    return validate.marked(report)


def build(settings, kind, module, low, high, topic, brief=''):
    """One new item, not yet saved: `review` or `rejected` with its checks. Raises when a model call fails."""
    avoid = list(IeltsItem.objects.filter(kind=kind).exclude(status='rejected')
                 .order_by('-created_at').values_list('title', flat=True)[:AVOID_TITLES])
    content = model_call.call(settings, stage='ielts_generate', name=f'ielts_{kind}', instructions=instructions(kind, module),
                              text=request_text(kind, module, low, high, topic, avoid, brief), schema=SCHEMAS[kind],
                              max_output_tokens=OUTPUT_TOKENS[kind])
    content = validate.clean(kind, content)
    checks = validate.check(kind, content)
    if kind == READING and not checks['problems']:
        # Reviewers turned sets down most for a fair shorter answer the key left out ("cue" for "starting
        # cue"): a marker lists them first, and the solver then checks the key with them.
        added = accept(settings, content)
        if added:
            checks['warnings'].append(validate.accepted_note(added))
            # An added form may stand in another question or a heading: check the set again with it.
            again = validate.check(kind, content)
            checks['problems'] += [line for line in again['problems'] if line not in checks['problems']]
            checks['warnings'] += [line for line in again['warnings'] if line not in checks['warnings']]
        checks['solver'] = solve(settings, content)
        checks['problems'] += validate.solver_problems(checks['solver'])
        if checks['solver']['longer']:
            checks['warnings'].append(validate.accepted_note(checks['solver']['longer']).replace(
                'by the marker', 'from the independent reader'))
    if kind == CHART and not checks['problems']:
        checks['problems'] += check_chart(settings, content)
    if kind in (TASK2, CHART, LETTER) and not checks['problems']:
        checks['examiner'], problems = mark(settings, kind, content)
        checks['problems'] += problems
    title = (content.get('title') or topic)[:200]
    return IeltsItem(
        slug=_slug(kind, module, title), kind=kind, module=module, band_low=low, band_high=high,
        topic=(content.get('topic') or topic)[:80], title=title, content=content, checks=checks,
        status='rejected' if checks['problems'] else 'review', model=settings['model'][:100])


def make(settings, kind, module, low, high, topic, brief=''):
    """build(), saved."""
    item = build(settings, kind, module, low, high, topic, brief)
    item.save()
    return item


def request(kind, module, band, topic, count=1, brief=''):
    """The request in the form generate() takes, checked: (kind, module, low, high, topic, brief)."""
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
    return kind, module, low, high, topic, ' '.join((brief or '').split())[:BRIEF_CHARS]


def generate(kind, module, band, topic, count=1, *, brief='', report=print):
    """Make `count` items; the items made. Each call's failure is reported and the next one tried."""
    kind, module, low, high, topic, brief = request(kind, module, band, topic, count, brief)
    settings = model_call.config()
    made = []
    for number in range(1, count + 1):
        try:
            item = make(settings, kind, module, low, high, topic, brief)
        except Exception as failure:
            report(f'{number}/{count}: the model call failed ({type(failure).__name__}: {getattr(failure, "reason", failure)})')
            continue
        made.append(item)
        flags = f'{len(item.checks["problems"])} problems, {len(item.checks["warnings"])} warnings'
        report(f'{number}/{count}: {item.status} · {item.title} · {flags}')
    return made
