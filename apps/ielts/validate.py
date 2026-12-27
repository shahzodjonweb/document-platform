"""What a generated item must be before a person reviews it.

`clean(kind, content)` tidies what the model wrote (spaces, the case of an
answer, the Uzbek apostrophes). `check(kind, content)` then lists:

- problems: the item cannot be used as it is, so it is rejected without
  reaching a reviewer (a wrong count, an answer the passage does not hold);
- warnings: things a reviewer should look at (a word count at the edge, an
  unbalanced TRUE/FALSE/NOT GIVEN group, a figure the chart does not hold).

A reading set is also answered by a second, independent model call from the
passage alone (`solver_request` / `compare`): a question where that answer
differs from the key is a problem. Generated tests are known for statements
a careful reader could argue either way; this is what keeps them out.

A writing item's model answer is marked by the essay examiner
(apps/ielts/writing.py) and must come out at MODEL_BAND or more
(`marked`); a chart's is first read against the chart's data by another
call (`chart_facts_request`), since a wrong figure or ranking is the mistake
a generated report makes and a reviewer can miss.

Messages are short English lines for staff (Admin → IELTS), never shown to customers.
"""
import math
import re
from decimal import Decimal

from .kinds import (CHART, CUE_CARD, HEADINGS, LETTER, MATCHING, MCQ, PART1, READING, SENTENCE, SUMMARY, TASK2,
                    TFNG, VOCABULARY, WRITTEN, YNNG)

WORD = re.compile(r"[A-Za-z0-9]+(?:[’'\-.,][A-Za-z0-9]+)*")
# A student's own writing: "happy,but" and "think.They" are two words each (a space was forgotten), "1,200", "3.5"
# and "e.g." one; letters of any alphabet, any mark an apostrophe is typed as; and the [?] a photo's reader leaves
# for a word it could not read is a word.
ESSAY_WORD = re.compile(r"""\[\?\]|(?<![^\W_])(?:[^\W\d_]\.){2,}(?:[^\W\d_](?![^\W_]))?"""
                        r"""|[^\W_]+(?:(?:['’‘ʻʼ`´\-‐‑]|(?<=\d)[.,](?=\d))[^\W_]+)*""")
CYRILLIC = re.compile(r'[Ѐ-ӿ]')
PARAGRAPH = re.compile(r'\bparagraph\s+([A-Z])\b', re.IGNORECASE)
NUMBER = re.compile(r'(?<![\w.])\d+(?:[.,]\d+)?(?![\w])')
FLAG_ANSWERS = {TFNG: ('TRUE', 'FALSE', 'NOT GIVEN'), YNNG: ('YES', 'NO', 'NOT GIVEN')}
SHORT_FLAGS = {'T': 'TRUE', 'F': 'FALSE', 'Y': 'YES', 'N': 'NO', 'NG': 'NOT GIVEN'}
NOT_GIVEN = 'NOT GIVEN'
ARTICLES = re.compile(r'^(?:the|a|an)\s+')
OVERVIEW = ('overall', 'in general', 'it is clear', 'it is evident', 'generally', 'in summary', 'at a glance')
# A statement whose subject is the text, its writer or a named document, followed by any verb: "The passage
# identifies…", "The guide does not say…". Its truth is about the text, never the subject.
_ABOUT = (r'^(?:the\s+)?({nouns})\s+(?:does\s+not\s+|doesn[\'’]t\s+|never\s+|also\s+|only\s+)?'
          # "text messages", "guide dogs", "notice boards" are things, not the text.
          r'(?!(?:messages|dogs|boards|books|lines|areas|prices)\b)[a-z]+s\b')
ABOUT_THE_TEXT = {
    TFNG: re.compile(_ABOUT.format(nouns='passage|text|article|guide|guidance|handbook|leaflet|notice|extract|writer|'
                                         'author'), re.IGNORECASE),
    YNNG: re.compile(_ABOUT.format(nouns='passage|text|article|guide|guidance|handbook|leaflet|notice|extract'),
                     re.IGNORECASE),
}
# A General Training document may be named ("The guide recommends booking early" is false when it does not);
# a statement about the passage, text or writer is never a fact about the subject.
DOCUMENTS = ('guide', 'guidance', 'handbook', 'leaflet', 'notice')
# Something the passage itself describes or makes up, named as such anywhere in the statement.
DESCRIBED = re.compile(r'\b(?:(?:described|mentioned|discussed|outlined|given|used)\s+(?:in|by)\s+the\s+'
                       r'(?:passage|text|article|guide|guidance|handbook|leaflet|notice|extract|writer|author)|'
                       r'the\s+(?:passage|text|article|guide|guidance|handbook|leaflet|notice|extract)[\'’]s\s+'
                       r'(?:example|case|scenario)|the\s+example\s+(?:trial|case|scenario|study|team|company|'
                       r'business|workplace|household|person|family))\b', re.IGNORECASE)
GAP = re.compile(r'_{2,}|…|\.{3}')
# "a ______" or "an ______": the answer must start with the sound the article needs.
ARTICLE_GAP = re.compile(r'\b(an?)\s+(?:_{2,}|…|\.{3})', re.IGNORECASE)
VOWEL_SOUND = re.compile(r'^(?:a|e(?!u|we)|i|o(?!ne\b|nce)|u(?!ni|s[eu]|ti|ra)|hour|honest|hono|heir)')
ONE_SIDED = re.compile(r'\bagree\s+(?:fully|completely|entirely|totally|strongly)\b', re.IGNORECASE)
BOTH_SIDES = re.compile(r'disagree|not at all|oppos|against', re.IGNORECASE)
TASK_WORDS = ('agree', 'discuss', 'advantage', 'disadvantage', 'cause', 'problem', 'solution', 'why', 'what',
              'positive or negative', 'opinion', 'your answer')


def words(text):
    """Words as an examiner counts them: a number or a hyphenated word is one."""
    return len(WORD.findall(text or ''))


def essay_words(text):
    """How many words a student wrote, counted in their favour where a space is missing (ESSAY_WORD)."""
    return len(ESSAY_WORD.findall(text or ''))


def plain(text):
    """Lower case, letters and digits only, single spaces: what "the passage holds these words" compares."""
    text = (text or '').lower().replace('’', "'").replace('‘', "'")
    return ' '.join(re.sub(r"[^\w\s]", ' ', text).split())


def _strip(value):
    if isinstance(value, str):
        return value.replace('\r', '').strip()
    if isinstance(value, list):
        return [_strip(item) for item in value]
    if isinstance(value, dict):
        return {key: _strip(item) for key, item in value.items()}
    return value


def flag(answer, kind):
    """A TRUE/FALSE/NOT GIVEN or YES/NO/NOT GIVEN answer in the test's own words, or the answer upper-cased."""
    value = ' '.join((answer or '').upper().split())
    value = SHORT_FLAGS.get(value, value)
    return value if value in FLAG_ANSWERS[kind] else value


def clean(kind, content):
    """The content tidied; a new object, the given one untouched."""
    content = _strip(content)
    if kind == READING:
        for group in content['groups']:
            for question in group['questions']:
                if group['type'] in FLAG_ANSWERS:
                    question['answer'] = flag(question['answer'], group['type'])
                elif group['type'] in (MCQ, MATCHING):
                    question['answer'] = question['answer'].upper()
                elif group['type'] == HEADINGS:
                    question['answer'] = question['answer'].lower()
        for paragraph in content['passage']['paragraphs']:
            paragraph['label'] = paragraph['label'].upper().strip('. ')
    if kind == VOCABULARY:
        from apps.studio import uzbek
        for entry in content['words']:
            entry['uz'] = uzbek.polish_text(uzbek.clean_text(entry['uz']))
    return content


def check(kind, content):
    """{'problems': [...], 'warnings': [...], 'words': {...}} for one item's content."""
    found = {'problems': [], 'warnings': [], 'words': {}}
    if not content.get('title'):
        found['problems'].append('The item has no title.')
    CHECKS[kind](content, found)
    return found


def _range(found, label, value, low, high, *, hard=None):
    """A count outside [low, high] is a warning, outside `hard` (low, high) a problem."""
    if hard and not hard[0] <= value <= hard[1]:
        found['problems'].append(f'{label}: {value} (needs {hard[0]}–{hard[1]}).')
    elif not low <= value <= high:
        found['warnings'].append(f'{label}: {value} (best {low}–{high}).')


# ---------------------------------------------------------------- reading


def passage_text(content):
    return '\n'.join(paragraph['text'] for paragraph in content['passage']['paragraphs'])


def _reading(content, found):
    problems, warnings = found['problems'], found['warnings']
    paragraphs = content['passage']['paragraphs']
    labels = [paragraph['label'] for paragraph in paragraphs]
    if labels != [chr(ord('A') + index) for index in range(len(paragraphs))]:
        problems.append('Paragraphs must be labelled A, B, C… in order.')
    _range(found, 'Paragraphs', len(paragraphs), 5, 8, hard=(4, 9))
    text = passage_text(content)
    plain_text = plain(text)
    found['words']['passage'] = words(text)
    _range(found, 'Passage words', found['words']['passage'], 700, 900, hard=(650, 1000))
    groups = content['groups']
    _range(found, 'Question groups', len(groups), 2, 4, hard=(2, 4))
    numbers = [question['number'] for group in groups for question in group['questions']]
    if numbers != list(range(1, len(numbers) + 1)):
        problems.append('Questions must be numbered 1, 2, 3… in order.')
    _range(found, 'Questions', len(numbers), 13, 14, hard=(12, 14))
    for group in groups:
        _group(group, labels, plain_text, found)
    _giveaways(groups, problems, found['warnings'])


def _giveaways(groups, problems, warnings):
    """A key copied from the passage must not stand in another question's wording or options, nor in a heading."""
    questions = [question for group in groups for question in group['questions']]
    headings = [(option['label'], plain(option['text'])) for group in groups if group['type'] == HEADINGS
                for option in group['options']]
    for group in groups:
        if group['type'] not in WRITTEN or group['options']:
            continue
        for keyed in group['questions']:
            key = plain(keyed['answer'])
            if key and set(_stems(key)) <= set(_stems(keyed['text'])):
                problems.append(f'Q{keyed["number"]} holds its own answer: "{key}".')
            # Every form a student may write, the marker's included: a form another question prints is given away.
            for form in dict.fromkeys([key, *(plain(item) for item in keyed['accepted'])]):
                if len(form) < 4:
                    continue
                for other in questions:
                    said = plain(' '.join([other['text'], *(option['text'] for option in other['options'])]))
                    # Singular or plural: "the Moon and stars" gives away "star".
                    if other is not keyed and _holds(said, form):
                        # A one-word key that another question uses about a different sentence is often only the
                        # passage's topic word ("tree", "energy"): the reviewer judges it.
                        line = f'Q{other["number"]} gives away the answer to Q{keyed["number"]}: "{form}".'
                        target = (problems if ' ' in form or _same_evidence(keyed, other)
                                  or any(_holds(said, phrase) for phrase in _gap_phrases(keyed['text'], form))
                                  else warnings)
                        if line not in target:
                            target.append(line)
                for label, heading in headings:
                    # A one-word key in a heading is often the paragraph's topic word ("routine", "rules"):
                    # the reviewer judges it, as for a question about another sentence.
                    line = f'Heading {label} gives away the answer to Q{keyed["number"]}: "{form}".'
                    target = problems if ' ' in form else warnings
                    if _holds(heading, form) and line not in target:
                        target.append(line)
    keys = {}
    for group in groups:
        if group['type'] in WRITTEN and not group['options']:
            for keyed in group['questions']:
                keys.setdefault(_canon(keyed['answer'], group['type']), []).append(keyed['number'])
    for key, numbers in keys.items():
        if key and len(numbers) > 1:
            problems.append(f'Q{" and Q".join(map(str, numbers))} have the same answer: "{key}".')


GAP_WORDS = re.compile(r'([\w\'’-]+)?\s*(?:_{2,}|…|\.{3})\s*([\w-]+)?')
# Words around a gap too common to make a phrase with the key.
LINKING = frozenset('of and or to is are was were be been for in on at by with as from that which who'.split())


def _gap_phrases(text, form):
    """The form with the word just before or after the gap: "service history" for "The vehicle's service ______".
    Another question printing that phrase gives the answer away."""
    found = GAP_WORDS.search(text or '')
    if not found:
        return []
    before, after = (plain(word or '') for word in found.groups())
    return [phrase for word, phrase in ((before, f'{before} {form}'), (after, f'{form} {after}'))
            if word and _stem(word) not in POINTING and word not in LINKING]


def _holds(text, form):
    """Whether `form` stands in `text` as whole words, singular or plural."""
    part, whole = _stems(form), _stems(text)
    return bool(part) and any(whole[start:start + len(part)] == part for start in range(len(whole) - len(part) + 1))


def _same_evidence(one, other):
    """Whether two questions rest on the same words of the passage."""
    first, second = plain(one.get('evidence')), plain(other.get('evidence'))
    return bool(first and second) and (first in second or second in first)


def _group(group, labels, plain_text, found):
    problems, warnings = found['problems'], found['warnings']
    kind, questions = group['type'], group['questions']
    first = questions[0]['number'] if questions else 0
    where = f'Questions {first}–{first + len(questions) - 1}' if questions else 'A group'
    if len(questions) < 3:
        problems.append(f'{where}: a group needs at least 3 questions.')
    if not group['instructions']:
        problems.append(f'{where}: the group has no instructions.')
    box = [option['label'] for option in group['options']]
    if kind in FLAG_ANSWERS:
        given = [question['answer'] for question in questions]
        for question in questions:
            if question['answer'] not in FLAG_ANSWERS[kind]:
                problems.append(f'Q{question["number"]}: answer must be one of {", ".join(FLAG_ANSWERS[kind])}.')
            about = ABOUT_THE_TEXT[kind].match(question['text'].strip())
            if DESCRIBED.search(question['text']):
                problems.append(f'Q{question["number"]}: the statement is about the passage itself; it must be '
                                f'about the subject.')
            elif about:
                # "The guide says X" is false, not "not given", when the guide never says X.
                named = about.group(1).lower() in DOCUMENTS
                (problems if question['answer'] == NOT_GIVEN or not named else warnings).append(
                    f'Q{question["number"]}: the statement is about the passage itself; it must be about the subject.')
        if len(questions) >= 4 and not set(FLAG_ANSWERS[kind]) <= set(given):
            warnings.append(f'{where}: not every one of {", ".join(FLAG_ANSWERS[kind])} is an answer.')
    elif kind == HEADINGS:
        if len(box) < len(questions) + 1:
            problems.append(f'{where}: a headings list needs more headings than paragraphs asked about.')
        answers = [question['answer'] for question in questions]
        if len(set(answers)) != len(answers):
            problems.append(f'{where}: two paragraphs have the same heading.')
        for question in questions:
            named = PARAGRAPH.search(question['text'])
            if not named or named.group(1).upper() not in labels:
                problems.append(f'Q{question["number"]}: must name a paragraph of the passage ("Paragraph B").')
            if question['answer'] not in [label.lower() for label in box]:
                problems.append(f'Q{question["number"]}: the answer is not one of the headings.')
    elif kind == MCQ:
        letters = {question['answer'] for question in questions}
        if len(questions) >= 3 and len(letters) == 1:
            problems.append(f'{where}: every answer is the same letter.')
        for question in questions:
            options = [option['label'].upper() for option in question['options']]
            if not 3 <= len(options) <= 5:
                problems.append(f'Q{question["number"]}: a multiple-choice question needs 3–5 options.')
            if question['answer'] not in options:
                problems.append(f'Q{question["number"]}: the answer is not one of its options.')
    elif kind == MATCHING:
        for question in questions:
            if question['answer'] not in labels:
                problems.append(f'Q{question["number"]}: the answer must be a paragraph letter.')
    elif kind in WRITTEN:
        limit = group['word_limit']
        if box:
            for question in questions:
                if question['answer'].upper() not in [label.upper() for label in box]:
                    problems.append(f'Q{question["number"]}: the answer is not one of the box\'s letters.')
        else:
            if not 1 <= limit <= 3:
                problems.append(f'{where}: completion answers need a word limit of 1–3 words.')
            for question in questions:
                if kind in (SENTENCE, SUMMARY) and (not GAP.search(question['text']) or '?' in question['text']):
                    problems.append(f'Q{question["number"]}: a completion question is a sentence with a gap (______).')
                for answer in [question['answer'], *question['accepted']]:
                    if words(answer) > limit:
                        problems.append(f'Q{question["number"]}: "{answer}" is over the {limit}-word limit.')
                    if not article_fits(question['text'], answer):
                        problems.append(f'Q{question["number"]}: "{answer}" does not fit the "a" or "an" before the gap.')
                if plain(question['answer']) not in plain_text:
                    problems.append(f'Q{question["number"]}: the answer is not words of the passage.')
    for question in questions:
        if kind != HEADINGS and not question['text']:
            problems.append(f'Q{question["number"]}: the question has no text.')
        if not question['answer']:
            problems.append(f'Q{question["number"]}: no answer.')
        if question['answer'] != NOT_GIVEN:
            if not question['evidence']:
                problems.append(f'Q{question["number"]}: no evidence from the passage.')
            elif plain(question['evidence']) not in plain_text:
                problems.append(f'Q{question["number"]}: the evidence is not words of the passage.')
        if not question['explanation']:
            warnings.append(f'Q{question["number"]}: no explanation.')
        elif kind == HEADINGS and MISFIT.search(question['explanation']):
            # The writer's own explanation says the key heading is only the nearest one.
            problems.append(f'Q{question["number"]}: the explanation says the heading does not fully fit its paragraph.')


MISFIT = re.compile(r'\b(?:closest|best available|least bad|by elimination|only remaining|imperfect|loosely|'
                    r'not a perfect|not perfect|partly fits|partially fits|only partly|not ideal|does not fully)\b',
                    re.IGNORECASE)


SOLVER_INSTRUCTIONS = (
    'You are a careful IELTS candidate. Answer every question using only the passage. '
    'For TRUE/FALSE/NOT GIVEN questions answer TRUE, FALSE or NOT GIVEN; for YES/NO/NOT GIVEN answer YES, NO '
    'or NOT GIVEN. Where a question or its group has labelled options (letters or roman numerals), answer with '
    'the label only. For completion and short-answer questions copy the words exactly from the passage, within '
    'the word limit. For "which paragraph" questions answer with the paragraph letter. Answer every question, '
    'by its number. Then, in also, list any other answer a strict IELTS examiner would have to accept as '
    'equally correct from this passage: another passage wording that fits the gap within the word limit, '
    'another label that fits as well, or TRUE, FALSE or NOT GIVEN where the statement could fairly be argued that '
    'way. Leave also empty when your answer is the only defensible one, as it should be for most questions; never '
    'list a shorter or longer form of your own answer.'
)


def solver_request(content):
    """The passage and its questions as a candidate sees them: no answers, explanations or evidence."""
    lines = [f'Reading passage: {content["passage"]["title"]}', '']
    for paragraph in content['passage']['paragraphs']:
        lines += [f'{paragraph["label"]}  {paragraph["text"]}', '']
    for group in content['groups']:
        numbers = [question['number'] for question in group['questions']]
        lines.append(f'Questions {numbers[0]}–{numbers[-1]} ({group["type"]})' if numbers else group['type'])
        lines.append(group['instructions'])
        if group['word_limit']:
            lines.append(f'Word limit: {group["word_limit"]}')
        for option in group['options']:
            lines.append(f'  {option["label"]}  {option["text"]}')
        for question in group['questions']:
            lines.append(f'{question["number"]}. {question["text"]}')
            for option in question['options']:
                lines.append(f'    {option["label"]}  {option["text"]}')
        lines.append('')
    return '\n'.join(lines)


ACCEPTED_INSTRUCTIONS = (
    'You mark IELTS Reading answers. For each numbered question below, list the shorter forms of its key a fair '
    'IELTS examiner would also mark correct: the key with a describing word or an article left out when what is '
    'left still names the same thing in this passage ("pass" for "staff pass", "box" for "wooden box" when the '
    'passage also calls it "the box", "reference number" for "patient reference number", "ash" for "volcanic ash", '
    '"lunch" for "packed lunch"). Every form must read correctly in the question: keep the key\'s singular or '
    'plural, and fit an "a" or "an" before the gap. List only words of the key: never other words of the passage, '
    'never words the question already contains. Never list a form that loses what the question asks for ("years" '
    'for "the first two years", "dioxide" for "carbon dioxide", "level" for "sea level", "meat" for "uncooked meat" '
    'when only uncooked meat is meant, "shoes" for "closed-toe shoes"), or one the passage also uses for something '
    'else ("room" for "staff room" beside a cold room). Leave the list empty when the key is the only fair answer. '
    'In same_thing, list any other word or words this passage itself uses for exactly the same thing as the key '
    'that read correctly in the gap, which a fair examiner would also have to accept: "middle" where the passage '
    'calls one place both "the centre" and "the middle", "reserves" where it says "stored fat" and later "stored '
    'reserves" of that same fat. Never a related, broader or narrower thing, a part or kind of it, what it does or '
    'causes, or a word only near it in the passage. Leave same_thing empty when the passage has no other name for '
    'the very thing the key names, as for most questions.'
)
# Forms added to one question at most: more would mean the question itself is loose.
MOST_ADDED = 3


def written_questions(content):
    """(group, question) for every answer a student writes in words: completion and short-answer, no box."""
    return [(group, question) for group in content['groups'] if group['type'] in WRITTEN and not group['options']
            for question in group['questions']]


def accepted_request(content):
    """The passage and its written questions with their keys, for the marker."""
    lines = [f'Reading passage: {content["passage"]["title"]}', '']
    for paragraph in content['passage']['paragraphs']:
        lines += [f'{paragraph["label"]}  {paragraph["text"]}', '']
    for group, question in written_questions(content):
        lines.append(f'{question["number"]}. {question["text"]}  (word limit: {group["word_limit"]})')
        lines.append(f'   Key: {question["answer"]}')
        if question['accepted']:
            lines.append('   Already accepted: ' + '; '.join(question['accepted']))
    return '\n'.join(lines)


def article_fits(text, answer):
    """Whether `answer` reads correctly after an "a" or "an" written just before the question's gap."""
    found, word = ARTICLE_GAP.search(text or ''), plain(answer)
    if not found or not word:
        return True
    return bool(VOWEL_SOUND.match(word)) == (found.group(1).lower() == 'an')


def _same_number(form, key):
    """A form that ends on the key's last word keeps its singular or plural ("kits", never "kit")."""
    last, key_last = plain(form).split()[-1], plain(key).split()[-1]
    return _stems(last) != _stems(key_last) or last == key_last


def _times(part, words):
    """How often the run of words `part` comes in `words`."""
    return sum(words[start:start + len(part)] == part for start in range(len(words) - len(part) + 1))


def _stem(word):
    """A word without its plural ending: "kits" → kit, "boxes" → box, "prices" → price, "policies" → policy."""
    if len(word) > 4 and word.endswith('ies'):
        return word[:-3] + 'y'
    if re.search(r'(?:ss|x|z|ch|sh)es$', word):
        return word[:-2]
    if word.endswith('s') and not re.search(r'(?:ss|us|is)$', word):
        return word[:-1]
    return word


def _stems(text):
    """Words with a plural ending taken off, so "kit" and "kits", "price" and "prices" compare equal."""
    return [_stem(word) for word in plain(text).split()]


# Words before a shorter form that still point at the key's own thing ("the box", "your pass") or only say how
# much or how good it is ("adequate reserves", "enough water", "a small notebook"): none names another kind.
POINTING = frozenset(_stems('the this that these those a an your our its their his her my each every same any all '
                            'such own more extra enough adequate sufficient large small big little new full whole '
                            'entire good'))


def _names_something_else(form, key, passage_stems):
    """Whether the passage also uses a shorter form for another thing: "area" for "staff area" where it has
    "patient areas" or "another area", "room" for "staff room" beside a "cold room"."""
    part, own = _stems(form), set(_stems(key))
    for start in range(1, len(passage_stems) - len(part) + 1):
        before = passage_stems[start - 1]
        if passage_stems[start:start + len(part)] == part and before not in own and before not in POINTING:
            return True
    return False


def _shorter(form, key):
    """Whether `form` is the key with words left out: its words, in order, one run of the key's."""
    part, whole = _stems(form), _stems(key)
    return bool(part) and any(whole[start:start + len(part)] == part for start in range(len(whole) - len(part) + 1))


def add_accepted(content, found):
    """Add to each written question the marker's forms that are the key with words left out, passage words
    within the limit and not words of the question itself; [(number, form)]."""
    passage = f' {plain(passage_text(content))} '
    passage_stems = _stems(passage)
    listed = {entry['number']: entry['accepted'] for entry in found.get('answers', [])}
    same = {entry['number']: entry.get('same_thing', []) for entry in found.get('answers', [])}
    written = written_questions(content)
    keys = {_canon(question['answer'], group['type']) for group, question in written}
    added = []
    for group, question in written:
        allowed = {_canon(item, group['type']) for item in [question['answer'], *question['accepted']]}
        fresh = 0
        named = named_in_question(question)
        for form in [*named, *listed.get(question['number'], []), *head_forms(question)]:
            form = ' '.join(str(form).split()).strip(' .')
            canon = _canon(form, group['type'])
            if (not canon or canon in allowed or fresh >= MOST_ADDED or words(form) > group['word_limit']
                    or f' {plain(form)} ' not in passage or not _shorter(form, question['answer'])
                    or f' {plain(form)} ' in f' {plain(question["text"])} '
                    or not _same_number(form, question['answer']) or not article_fits(question['text'], form)
                    # Leaving out the key's last word, the thing it names, is fair only where the question
                    # names it; a shorter form the passage also uses for something else names nothing.
                    or (form not in named and (_stems(form)[-1:] != _stems(question['answer'])[-1:]
                                               or _names_something_else(form, question['answer'], passage_stems)))):
                continue
            question['accepted'].append(form)
            allowed.add(canon)
            fresh += 1
            added.append((question['number'], form))
        # A question asking what something is called wants that name, never another description of it.
        for form in ([] if NAME_ASKED.search(question['text']) else same.get(question['number'], [])):
            # Another name the passage gives the same thing: a passage word, never a shorter or longer form of
            # the key (those follow the rules above), another question's key or a word of the question.
            form = ' '.join(str(form).split()).strip(' .')
            canon = _canon(form, group['type'])
            if (not canon or canon in allowed or canon in keys or fresh >= MOST_ADDED
                    or words(form) > group['word_limit'] or f' {plain(form)} ' not in passage
                    or set(_stems(form)) & set(_stems(question['answer']))
                    or set(_stems(form)) & set(_stems(question['text'])) or not article_fits(question['text'], form)):
                continue
            question['accepted'].append(form)
            allowed.add(canon)
            fresh += 1
            added.append((question['number'], form))
    return added


def named_in_question(question):
    """The key without its last word when the question already names that word: "phonological" for
    "phonological awareness" in "What kind of awareness…?", "Greenwich" for "Greenwich time" in "Which time
    standard…?", "hydroponic" for "hydroponic systems" in "rely on ______ systems"."""
    key, text = question['answer'].split(), question['text']
    last = _stems(key[-1])[-1:] if key else []
    if len(key) < 2 or not last:
        return []
    if '?' in text:
        # Named as what is asked for: "What kind of awareness", "Which time standard", "What number".
        asked = re.search(r'\b(?:which|what)\s+(?:(?:kind|type|sort)s?\s+of\s+)?((?:[\w-]+\s+){0,2}[\w-]+)', text,
                          re.IGNORECASE)
        named = bool(asked) and last[0] in _stems(asked.group(1))
    else:
        after = re.search(r'(?:_{2,}|…|\.{3})\s*([\w-]+)', text)
        named = bool(after) and _stems(after.group(1)) == last
    return [' '.join(key[:-1])] if named else []


NAME_ASKED = re.compile(r'\b(?:called|known\s+as|termed|named|term\s+for|name\s+(?:for|of|given))\b',
                        re.IGNORECASE)
KIND_OF = re.compile(r'\b(?:kind|type|sort)s?\s+of\b', re.IGNORECASE)
# A key whose words count, time or own something keeps them: "three months' service", "once each week".
MEASURED = re.compile(r"\d|['’]|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|hundred|"
                      r"once|twice|each|every|first|second|third|last|half|per|several|few|many)\b", re.IGNORECASE)
PREPOSITIONS = frozenset('about after at before by during for from in into on over through to under until with '
                         'within without'.split())


def head_forms(question):
    """The key without its first word: "staff" for "reception staff", "car park" for "east car park". Never where
    the question asks what kind of thing (the describing word is the answer), for a counted or timed key, or a
    phrase that starts with a preposition."""
    key = question['answer'].split()
    if (len(key) not in (2, 3) or KIND_OF.search(question['text']) or MEASURED.search(question['answer'])
            or key[0].lower() in PREPOSITIONS):
        return []
    return [' '.join(key[1:])]


def accepted_note(added):
    """The line Admin shows a reviewer, so every form the marker added is read before the set is published."""
    return 'Accepted forms added by the marker: ' + ', '.join(f'Q{number} "{form}"' for number, form in added) + '.'


def _canon(value, kind):
    value = ' '.join((value or '').split()).strip(' .')
    if kind in FLAG_ANSWERS:
        return flag(value, kind)
    if kind == HEADINGS:
        return value.lower()
    if kind in (MCQ, MATCHING):
        return value.upper()
    return ARTICLES.sub('', plain(value))


def _another(value, allowed, kind):
    """Whether the solver's other answer is one the key does not allow: a shorter or longer form of an allowed
    written answer ("resuspended" for "be resuspended") is the same answer, a different wording is not."""
    if not value or value in allowed:
        return False
    return kind not in WRITTEN or not any(f' {value} ' in f' {one} ' or f' {one} ' in f' {value} ' for one in allowed)


def compare(content, solved):
    """{'agreed', 'asked', 'disagreements': [{'number', 'key', 'solver'}], 'alternatives': [{'number', 'key',
    'also'}]} of the solver's answers and the key: alternatives are the other answers the solver found as good."""
    given = {entry['number']: entry for entry in solved.get('answers', [])}
    agreed, disagreements, alternatives, asked, longer = 0, [], [], 0, []
    written = {id(question) for _, question in written_questions(content)}
    passage = f' {plain(passage_text(content))} '
    for group in content['groups']:
        for question in group['questions']:
            asked += 1
            allowed = {_canon(question['answer'], group['type'])}
            allowed |= {_canon(item, group['type']) for item in question['accepted']}
            entry = given.get(question['number'], {})
            answer = ' '.join(str(entry.get('answer', '')).split()).strip(' .')
            extra = set(_stems(answer)) - set(_stems(question['answer']))
            holds_key = (id(question) in written and _canon(answer, group['type']) not in allowed and answer
                         and _shorter(question['answer'], answer))
            if holds_key and extra <= set(_stems(question['text'])):
                # The reader wrote the key with the stem's own words around the gap ("hydroponic systems" for
                # "use ______ systems"): it found the key, but that form is not one to accept.
                agreed += 1
                continue
            if (holds_key and words(answer) <= group['word_limit'] and f' {plain(answer)} ' in passage
                    and article_fits(question['text'], answer) and not extra & set(_stems(question['text']))):
                # The reader copied the key with a word of the passage around it ("shop policy" for "policy"):
                # the same answer, which a marker accepts too.
                question['accepted'].append(answer)
                allowed.add(_canon(answer, group['type']))
                longer.append((question['number'], answer))
            if _canon(answer, group['type']) in allowed:
                agreed += 1
                also = [item for item in entry.get('also', []) if _another(_canon(item, group['type']), allowed,
                                                                             group['type'])]
                if also:
                    alternatives.append({'number': question['number'], 'key': question['answer'], 'also': also})
            else:
                disagreements.append({'number': question['number'], 'key': question['answer'], 'solver': answer})
    return {'agreed': agreed, 'asked': asked, 'disagreements': disagreements, 'alternatives': alternatives,
            'longer': longer}


def solver_problems(result):
    return ([f'Q{entry["number"]}: an independent reader answered "{entry["solver"] or "nothing"}", '
             f'the key says "{entry["key"]}".' for entry in result['disagreements']] +
            [f'Q{entry["number"]}: an independent reader found another answer as good as the key "{entry["key"]}": '
             + ', '.join(f'"{item}"' for item in entry['also']) + '.' for entry in result.get('alternatives', [])])


# ---------------------------------------------------------------- writing


def _writing_common(content, found, low, high, hard):
    found['words']['model_answer'] = words(' '.join(content['model_answer']))
    _range(found, 'Model answer words', found['words']['model_answer'], low, high, hard=hard)
    _range(found, 'Notes', len(content['notes']), 3, 6)
    _range(found, 'Vocabulary', len(content['vocabulary']), 6, 12)


def _task2(content, found):
    if not content['question']:
        found['problems'].append('No question.')
    elif not any(word in content['question'].lower() for word in TASK_WORDS):
        found['warnings'].append('The question has no task line ("To what extent do you agree…?").')
    _range(found, 'Planning tips', len(content['planning_tips']), 3, 5)
    for tip in content['planning_tips']:
        if ONE_SIDED.search(tip) and not BOTH_SIDES.search(tip):
            quoted = tip.rstrip('.')
            found['problems'].append(f'A planning tip offers only agreeing positions: "{quoted}".')
    _range(found, 'Model answer paragraphs', len(content['model_answer']), 4, 5, hard=(3, 6))
    _writing_common(content, found, 260, 340, (250, 380))


def _letter(content, found):
    if not content['situation']:
        found['problems'].append('No situation.')
    if len(content['bullets']) != 3:
        found['problems'].append(f'A letter question has 3 points to cover, not {len(content["bullets"])}.')
    if not content['model_answer'] or not content['model_answer'][0].startswith('Dear'):
        found['problems'].append('The model letter must open with "Dear …".')
    _writing_common(content, found, 160, 220, (150, 240))


# Words a chart's model answer has no business using: the chart never says its data is made up.
MADE_UP = re.compile(r'\b(fictional|fictitious|imaginary|invented|hypothetical)\b', re.IGNORECASE)


def figure(value):
    """A figure as a text writes it: 1500000 → '1500000', 12.50 → '12.5'."""
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


SCALES = {'thousand': 1000, 'million': 1000000, 'billion': 1000000000}


def _figures(chart):
    # A chart "in thousands" holding 11 is written "11,000" in a report as often as "11 thousand".
    scale = next((size for word, size in SCALES.items() if word in chart['unit'].lower()), None)
    values = set()
    for series in chart['series']:
        for value in series['values']:
            if isinstance(value, (int, float)) and math.isfinite(value):
                values |= {figure(value), figure(round(value)), figure(round(value, 1))}
                if scale:
                    values.add(figure(round(value * scale, 6)))
    for category in chart['categories']:
        values |= set(NUMBER.findall(category))
    values |= set(NUMBER.findall(chart['title']))
    return values


def _chart(content, found):
    problems, chart = found['problems'], content['chart']
    categories, series = chart['categories'], chart['series']
    # A line chart may follow a year month by month, as the test's line graphs often do.
    low, high = (4, 12) if chart['type'] == 'line' else (3, 8)
    _range(found, 'Chart categories', len(categories), low, high, hard=(low, high))
    _range(found, 'Chart series', len(series), 1, 4, hard=(1, 5))
    for entry in series:
        if len(entry['values']) != len(categories):
            problems.append(f'Series "{entry["name"]}" has {len(entry["values"])} values for {len(categories)} categories.')
        if any(not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 for value in entry['values']):
            problems.append(f'Series "{entry["name"]}" has a value that is not a positive number.')
    if chart['type'] == 'pie':
        if len(series) != 1:
            problems.append('A pie chart has one series.')
        elif chart['unit'].strip() in ('%', 'per cent', 'percent'):
            total = sum(value for value in series[0]['values'] if isinstance(value, (int, float)))
            if not 95 <= total <= 105:
                problems.append(f'A pie chart in per cent adds up to {total:g}, not 100.')
    if not chart['title']:
        problems.append('The chart has no title.')
    if not content['question']:
        problems.append('No question.')
    answer = ' '.join(content['model_answer'])
    if not any(phrase in answer.lower() for phrase in OVERVIEW):
        found['warnings'].append('The model answer has no clear overview ("Overall, …").')
    if MADE_UP.search(answer):
        problems.append(f'The model answer calls the chart "{MADE_UP.search(answer).group(0)}"; a Task 1 answer reports '
                        'only what the chart shows.')
    known = _figures(chart)
    unknown = sorted({number for number in NUMBER.findall(answer)
                      if number.replace(',', '') not in known and number not in known})
    if unknown:
        found['warnings'].append(f'Figures in the model answer the chart does not hold: {", ".join(unknown)}.')
    _range(found, 'Model answer paragraphs', len(content['model_answer']), 4, 4, hard=(3, 5))
    _writing_common(content, found, 170, 230, (150, 260))


MODEL_BAND = Decimal('7.5')
EXAMINER_NOTES = 8

CHART_FACTS_INSTRUCTIONS = (
    'You check a report on a chart against the chart\'s data. List every statement in the report that the data '
    'does not support: a wrong figure, a wrong ranking, order or comparison, a trend the data does not show, or a '
    'detail the data does not hold. A figure rounded as people write it ("just over 20%", "about a third") and a '
    'fair summary of a clear pattern are supported. Copy each statement exactly as the report writes it, and say '
    'in one short sentence what the data shows instead. When every statement is supported, the list is empty.'
)


def chart_facts_request(question, answer):
    """The chart's data (as the task gives it) and the model answer, for the chart checker."""
    return f'{question}\n\nReport:\n<<<\n{answer}\n>>>'


def chart_fact_problems(found):
    return [f'The model answer says "{" ".join(str(entry["quote"]).split())}", but {str(entry["why"]).strip()}'
            for entry in found.get('errors', []) if str(entry.get('quote', '')).strip()]


def _note(issue):
    """One of the examiner's notes as a reviewer reads it: "quote" → correction (why)."""
    line = f'"{issue["quote"]}"'
    if issue['correction']:
        line += f' → {issue["correction"]}'
    if issue['explanation']:
        line += f' ({issue["explanation"]})'
    return line


def marked(report):
    """(what Admin keeps of the examiner's report on a model answer, its problems)."""
    kept = {'overall': report['overall'],
            'criteria': {criterion['key']: criterion['band'] for criterion in report['criteria']},
            'notes': [_note(issue) for criterion in report['criteria'] for issue in criterion['issues']][:EXAMINER_NOTES],
            'summary': report['summary']}
    problems = []
    if Decimal(report['overall']) < MODEL_BAND:
        problems.append(f'The examiner marked the model answer {report["overall"]}; a model answer needs '
                        f'{MODEL_BAND:g} or more.')
    flagged = [name.replace('_', ' ') for name, value in report['flags'].items() if value]
    if flagged:
        problems.append(f'The examiner flagged the model answer: {", ".join(flagged)}.')
    return kept, problems


# ---------------------------------------------------------------- speaking and vocabulary


def _part1(content, found):
    questions = content['questions']
    _range(found, 'Questions', len(questions), 5, 5, hard=(4, 6))
    for number, question in enumerate(questions, 1):
        if not question['text'].endswith('?'):
            found['warnings'].append(f'Question {number} does not end with "?".')
        _range(found, f'Question {number} sample answer words', words(question['sample_answer']), 25, 70,
               hard=(10, 120))


def _cue_card(content, found):
    card = content['card']
    if not card['prompt'].startswith('Describe'):
        found['warnings'].append('The cue card does not start with "Describe".')
    _range(found, 'Cue card points', len(card['points']), 3, 4, hard=(3, 4))
    if not card['closing'].lower().startswith('and'):
        found['warnings'].append('The cue card\'s last line does not start with "and explain…".')
    found['words']['sample_answer'] = words(content['sample_answer'])
    _range(found, 'Part 2 sample answer words', found['words']['sample_answer'], 190, 290, hard=(120, 360))
    _range(found, 'Part 3 questions', len(content['part3']), 4, 5, hard=(4, 6))
    for number, question in enumerate(content['part3'], 1):
        if not question['text'].endswith('?'):
            found['warnings'].append(f'Part 3 question {number} does not end with "?".')


def _vocabulary(content, found):
    entries = content['words']
    _range(found, 'Words', len(entries), 28, 32, hard=(24, 36))
    seen = [entry['word'].lower() for entry in entries]
    repeated = sorted({word for word in seen if seen.count(word) > 1})
    if repeated:
        found['problems'].append(f'Listed twice: {", ".join(repeated)}.')
    for entry in entries:
        word = entry['word']
        if not entry['definition']:
            found['problems'].append(f'"{word}" has no definition.')
        if not entry['uz'] or CYRILLIC.search(entry['uz']):
            found['problems'].append(f'"{word}": the Uzbek gloss must be in Latin script.')
        if not CYRILLIC.search(entry['ru']):
            found['problems'].append(f'"{word}": the Russian gloss must be in Cyrillic.')
        stem = plain(word).split()[0][:4] if plain(word) else ''
        if stem and not any(token.startswith(stem) for token in plain(entry['example']).split()):
            found['warnings'].append(f'"{word}" is not in its example sentence.')


CHECKS = {READING: _reading, TASK2: _task2, CHART: _chart, LETTER: _letter, PART1: _part1, CUE_CARD: _cue_card,
          VOCABULARY: _vocabulary}
