"""Marking a mock exam's Reading paper: each answer against the key, the raw score, and the band it stands for.

Done in code, never by a model. An answer is right when, made plain the way
an examiner reads it, it is the key or one of the forms the bank accepts:
case, spaces and punctuation do not matter; TRUE/FALSE/NOT GIVEN may be
written T/F/NG; a leading "a", "an" or "the" may be left out; a number may be
written in digits or in words; British and American spellings are the same
("colour"/"color", "centre"/"center", "organise"/"organize"). A written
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

NUMBERS = {word: str(value) for value, word in enumerate(
    ('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen '
     'seventeen eighteen nineteen twenty').split())}
NUMBERS.update({'thirty': '30', 'forty': '40', 'fifty': '50', 'sixty': '60', 'seventy': '70', 'eighty': '80',
                'ninety': '90', 'hundred': '100', 'thousand': '1000', 'million': '1000000'})
# British and American spellings made one. Only longer words, so "four", "hour" and "tour" stay themselves.
SPELLINGS = ((re.compile(r'(?<=\w{3})our(s?)$'), r'or\1'), (re.compile(r'(?<=\w{2})(t|b)re(s?)$'), r'\1er\2'),
             (re.compile(r'(?<=\w{3})is(e|es|ed|ing|ation|ations)$'), r'iz\1'),
             (re.compile(r'(?<=\w{3})yse(s|d)?$'), r'yze\1'), (re.compile(r'(?<=\w{3})ogue(s?)$'), r'og\1'))


def _spelling(word):
    if len(word) < 5:
        return word
    for pattern, replacement in SPELLINGS:
        word = pattern.sub(replacement, word)
    return word


def written(value):
    """A written answer as it is compared: plain, no leading article, numbers as digits, one spelling."""
    value = ARTICLES.sub('', plain(value))
    return ' '.join(_spelling(NUMBERS.get(word, word)) for word in value.split())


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


def right(group, question, given):
    """Whether `given` is a right answer to this question of this group."""
    given = ' '.join(str(given or '').split())
    if not given:
        return False
    kind = group['type']
    if kind in WRITTEN and group.get('word_limit') and words(given) > group['word_limit']:
        return False
    allowed = {canon(question['answer'], kind)} | {canon(form, kind) for form in question.get('accepted') or []}
    return canon(given, kind) in allowed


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
