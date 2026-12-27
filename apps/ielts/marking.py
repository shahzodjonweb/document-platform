"""Marking a mock exam's Reading paper: each answer against the key, the raw score, and the band it stands for.

Done in code, never by a model. An answer is right when, made plain the way
an examiner reads it, it is the key or one of the forms the bank accepts:
case, spaces and punctuation do not matter; TRUE/FALSE/NOT GIVEN may be
written T/F/NG; a leading "a", "an" or "the" may be left out; a number may be
written in digits or in words, with or without its thousands comma, and a time
or a date the usual ways ("3pm"/"3 p.m.", "31st March"/"31 March"); British
and American spellings are the same ("colour"/"color", "centre"/"center",
"organise"/"organize", "programme"/"program"). A written
answer over the group's word limit is wrong, however right its words, as the
test marks it.

The raw score is out of the paper's questions (three bank sets make 39 to 42),
scaled to the test's 40 and read off the published conversion table of the
module: Academic and General Training differ, since General Training texts
are easier to read.
"""
import re
from fractions import Fraction

from .kinds import HEADINGS, MATCHING, MCQ, QUESTION_TYPES, WRITTEN
from .validate import ARTICLES, FLAG_ANSWERS, flag, plain, words

# (lowest raw score out of 40, band), highest first: the published tables, then down to 0.
ACADEMIC = ((39, '9.0'), (37, '8.5'), (35, '8.0'), (33, '7.5'), (30, '7.0'), (27, '6.5'), (23, '6.0'), (19, '5.5'),
            (15, '5.0'), (13, '4.5'), (10, '4.0'), (8, '3.5'), (6, '3.0'), (4, '2.5'), (2, '2.0'), (1, '1.0'),
            (0, '0.0'))
GENERAL = ((40, '9.0'), (39, '8.5'), (37, '8.0'), (36, '7.5'), (34, '7.0'), (32, '6.5'), (30, '6.0'), (27, '5.5'),
           (23, '5.0'), (19, '4.5'), (15, '4.0'), (12, '3.5'), (9, '3.0'), (6, '2.5'), (3, '2.0'), (1, '1.0'),
           (0, '0.0'))
TABLES = {'academic': ACADEMIC, 'general': GENERAL}
OUT_OF = 40

UNITS = {word: value for value, word in enumerate(
    ('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen '
     'seventeen eighteen nineteen').split())}
TENS = {word: 10 * value for value, word in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(), 2)}
POWERS = {'thousand': 1000, 'million': 1000000}
# "1,200" and "1 200" are 1200; "3 pm", "3pm", "3 p.m." and "3.00 pm" one time; "31st" the 31 of "31 March".
GROUPED = (re.compile(r'(?<=\d),(?=\d{3}(?!\d))'), re.compile(r'(?<![\d.,])(\d{1,3})((?: \d{3})+)(?![\d.,])'))
CLOCK = re.compile(r'\b(\d{1,2})(?:[.:](\d{2}))?\s*([ap])\.?\s?m\b\.?')
ORDINAL = re.compile(r'\b(\d+)(?:st|nd|rd|th)\b')
MONTHS = 'january february march april may june july august september october november december'.split()
MONTH_FIRST = re.compile(rf'\b({"|".join(MONTHS)}) (\d{{1,2}})\b(?! (?:{"|".join(MONTHS)}))')
# "3.4" is neither "34" nor "3-4"; "6.30" and "6:30" are one time.
POINT = re.compile(r'(?<=\d)[.:](?=\d)')
CURRENCY = frozenset('£$€')
PER_CENT = re.compile(r'\s*%|\bper cent\b')
# "co-ordinator" is "coordinator", "e-mail" is "email".
PREFIXED = re.compile(r'\b(co|e|pre|re|non|anti|multi|semi|mid)-(?=[a-z])')
# British and American spellings made one. Only longer words, so "four", "hour" and "tour" stay themselves.
SPELLINGS = ((re.compile(r'(?<=\w{3})our(s|ed|ing|ful|ite|ites|hood|hoods)?$'), r'or\1'), (re.compile(r'(?<=\w{2})(t|b)re(s?)$'), r'\1er\2'),
             (re.compile(r'(?<=\w{3})is(e|es|ed|ing|ation|ations)$'), r'iz\1'),
             (re.compile(r'(?<=\w{3})yse(s|d)?$'), r'yze\1'), (re.compile(r'(?<=\w{3})ogue(s?)$'), r'og\1'),
             (re.compile(r'(?<=\w{3})amme(s?)$'), r'am\1'),
             (re.compile(r'^((?:cancel|channel|dial|fuel|label|level|model|signal|travel|tunnel))l(ed|ing|er|ers)$'), r'\1\2'))
SAME_WORD = {'tyre': 'tire', 'tyres': 'tires', 'grey': 'gray', 'draught': 'draft', 'draughts': 'drafts',
             'licence': 'license', 'licences': 'licenses', 'defence': 'defense', 'practise': 'practice',
             'aluminium': 'aluminum', 'jewellery': 'jewelry', 'plough': 'plow', 'ploughs': 'plows', 'mould': 'mold',
             'ageing': 'aging', 'sceptical': 'skeptical'}


def _spelling(word):
    if word in SAME_WORD:
        return SAME_WORD[word]
    if len(word) < 5:
        return word
    for pattern, replacement in SPELLINGS:
        word = pattern.sub(replacement, word)
    return word


def _numbered(words):
    """The words with every number in digits: "twenty four hours" is "24 hours", "two hundred and fifty" 250."""
    found, index = [], 0
    while index < len(words):
        total = part = None  # what is before the last thousand or million, and the part being read
        last = 'start'
        while index < len(words):
            word = words[index]
            following = words[index + 1] if index + 1 < len(words) else ''
            if word in UNITS and (last == 'hundred' or last == 'start' or last == 'power' or (last == 'tens' and 0 < UNITS[word] < 10)):
                part, last = (part or 0) + UNITS[word], 'unit'
            elif word in TENS and last in ('start', 'hundred', 'power'):
                part, last = (part or 0) + TENS[word], 'tens'
            elif word.isdigit() and last == 'start' and following in ('hundred', *POWERS):
                part, last = int(word), 'unit'
            elif word == 'hundred' and last in ('start', 'unit') and (part is None or part < 100):
                part, last = (1 if part is None else part) * 100, 'hundred'
            elif word in POWERS and last != 'power':
                total, part, last = (total or 0) + (1 if part is None else part) * POWERS[word], None, 'power'
            elif word == 'and' and last in ('hundred', 'power') and (following in UNITS or following in TENS):
                pass
            else:
                break
            index += 1
        if last == 'start':
            found.append(words[index])
            index += 1
        else:
            found.append(str((total or 0) + (part or 0)))
    return found


def _clock(match):
    hour, minutes, half = match.groups()
    return f'{int(hour)}{"" if minutes in (None, "00") else " " + minutes}{half}m'


def written(value):
    """A written answer as it is compared: plain, no leading article, numbers as digits, one spelling."""
    value = ' '.join(str(value or '').lower().split()).replace('&', ' and ')
    value = GROUPED[0].sub('', value)
    value = GROUPED[1].sub(lambda found: found.group(1) + found.group(2).replace(' ', ''), value)
    value = PER_CENT.sub(' percent', ORDINAL.sub(r'\1', CLOCK.sub(_clock, value)))
    value = ARTICLES.sub('', plain(PREFIXED.sub(r'\1', POINT.sub('_', value))))
    value = ' '.join(_spelling(word) for word in _numbered(value.split()))
    return MONTH_FIRST.sub(r'\2 \1', value)


def canon(value, kind):
    """An answer of this question type as it is compared with the key."""
    value = ' '.join(str(value or '').split()).strip(' .')
    if kind in FLAG_ANSWERS:
        return flag(value, kind)
    if kind == HEADINGS:
        return value.lower().replace(' ', '')
    if kind in (MCQ, MATCHING):
        return value.upper()
    return written(value)


def _spoken(value):
    """The words of an answer, a number being one however it is written ("one hundred metres" is two)."""
    return _numbered(plain(POINT.sub('_', PER_CENT.sub(' percent', CLOCK.sub(_clock, value.lower())))).split())


def right(group, question, given):
    """Whether `given` is a right answer to this question of this group."""
    given = ' '.join(str(given or '').split())
    if not given:
        return False
    kind = group['type']
    forms = [question['answer'], *(question.get('accepted') or [])]
    if kind not in WRITTEN:
        return canon(given, kind) in {canon(form, kind) for form in forms}
    signs, answer, length = CURRENCY & set(given), written(given), min(words(given), len(_spoken(given)))
    for form in forms:
        # A currency's sign may be left out, but another currency's is another answer.
        if written(form) != answer or (signs and CURRENCY & set(form) and signs != CURRENCY & set(form)):
            continue
        # The key's own words are never too many: "light coloured roofs" for "light-coloured roofs", counted as two.
        if not group.get('word_limit') or length <= max(group['word_limit'], len(_spoken(form))):
            return True
    return False


def key_text(group, question):
    """The key as the review shows it: the answer, then the other forms accepted."""
    others = [form for form in question.get('accepted') or [] if canon(form, group['type']) != canon(question['answer'], group['type'])]
    return question['answer'] + (f' ({" / ".join(others)})' if others else '')


def band(raw, total, module):
    """The band of `raw` right out of `total` questions: scaled to 40 (halves up), then the module's table."""
    if total <= 0:
        raise ValueError('no questions')
    scaled = int(Fraction(raw * OUT_OF, total) + Fraction(1, 2))
    for lowest, value in TABLES[module]:
        if scaled >= lowest:
            return value
    return '0.0'


def mark(sets, answers, module):
    """The Reading paper marked: {'raw', 'total', 'band', 'by_type': [{'type', 'right', 'total'}], 'review': [...]}.

    `sets` are the paper's parts as mocks.paper numbers them, each
    {'content', 'offset'}; `answers` maps a question's paper number (as a
    string) to what was written. The review lists every question in order:
    its number, type, the answer given, whether it is right, the key and why.
    """
    review, by_type = [], {}
    for part, entry in enumerate(sets):
        for group in entry['content']['groups']:
            for question in group['questions']:
                number = question['number'] + entry['offset']
                given = ' '.join(str(answers.get(str(number)) or '').split())[:200]
                ok = right(group, question, given)
                counts = by_type.setdefault(group['type'], [0, 0])
                counts[0] += ok
                counts[1] += 1
                review.append({'number': number, 'passage': part + 1, 'type': group['type'], 'text': question['text'], 'given': given,
                               'right': ok, 'key': key_text(group, question), 'explanation': question.get('explanation') or ''})
    raw = sum(entry['right'] for entry in review)
    total = len(review)
    return {'raw': raw, 'total': total, 'band': band(raw, total, module),
            'by_type': [{'type': kind, 'right': by_type[kind][0], 'total': by_type[kind][1]}
                        for kind in QUESTION_TYPES if kind in by_type],
            'review': review}
