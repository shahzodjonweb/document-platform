"""Numbers read as c491da9 read them: the customer's side gives exactly its values and place keys, and a paper's
figure is checked at least as it checked it (the owner's rule for stage 2: a leak c491da9 did not have is never
acceptable). Two named exemptions. The owner's decision in round 12: the bare figure c491da9 read in the ordinal of a
placing only the placings read since see, left unread (`_unread_figures`), is no longer given. And since 25 December
2026 each number of a range the customer wrote once is given with the range's scale too, and a number whose scale word
has an ending with that scale (`RANGES`, apps/studio/categories/ranges.py): "Tort 150-400 ming so‘m" gives 150 000, the
true price c491da9 blanked in "150 ming so‘mdan 400 ming so‘mgacha". A long number that is no pair of prices also gives
its last nine digits under a key of its own (`ranges.TAIL`), which is no figure: it stands for the `tel:` key c491da9
knew a paper's pair of prices by.

`fixtures/categories/numbers_c491da9.py` is c491da9's apps/studio/categories/numbers.py byte for byte (its git blob id
is checked), loaded with its two relative imports made absolute. The corpus is every text of the grounding matrix (its
string constants, and its cases' briefs, values, facts and parts) and every text numbers.values was called with across
the stage-2 audit probes that the matrix does not already hold (`fixtures/categories/numbers_corpus.json`).
"""
import ast
import hashlib
import json
import types
from pathlib import Path

import pytest

from apps.studio.categories import numbers, ranges

HERE = Path(__file__).parent
FIXTURES = HERE / 'fixtures' / 'categories'
# git rev-parse c491da9:apps/studio/categories/numbers.py
FIRST_BLOB = '4e362cbdc83927069b547a224b26cd64f5d59b1f'


@pytest.fixture(scope='module')
def first():
    """c491da9's numbers module."""
    path = FIXTURES / 'numbers_c491da9.py'
    source = path.read_bytes()
    assert hashlib.sha1(b'blob %d\0' % len(source) + source).hexdigest() == FIRST_BLOB, \
        'the fixture is c491da9\'s numbers.py, unchanged'
    text = source.decode('utf-8').replace('from ..language import', 'from apps.studio.language import') \
        .replace('from ..uzbek import', 'from apps.studio.uzbek import')
    module = types.ModuleType('numbers_c491da9')
    exec(compile(text, str(path), 'exec'), module.__dict__)  # noqa: S102 - the repository's own frozen source
    return module


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _matrix():
    import test_category_grounding_matrix as matrix
    return matrix


def _corpus():
    """Every text of the grounding matrix and of the probes' corpus, once."""
    matrix = _matrix()
    source = (HERE / 'test_category_grounding_matrix.py').read_text('utf-8')
    texts = {node.value for node in ast.walk(ast.parse(source))
             if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    for case in matrix.CASES:
        texts.update(_strings((case.brief, case.value, case.facts, case.parts, case.row)))
    for change in matrix.CHANGES:
        texts.update(_strings((change.brief, change.first, change.request, change.second, change.value)))
    for cover in matrix.COVERS:
        texts.update((cover.line, cover.said))
    texts.update(json.loads((FIXTURES / 'numbers_corpus.json').read_text('utf-8')))
    return sorted(text for text in texts if text.strip())


def test_the_first_reading_is_c491da9s_own(first):
    """The first reading's ordinals are c491da9's patterns, character for character."""
    for now, then in (('FIRST_PLACE', 'ORDINAL_PLACE'), ('FIRST_SPOT', 'ORDINAL_SPOT'), ('FIRST_RANK', 'ORDINAL_RANK'),
                      ('FIRST_CONTEST', 'CONTEST'), ('FIRST_ORDINAL_DATE', 'ORDINAL_DATE'),
                      ('SPOT_EXEMPT', 'SPOT_EXEMPT')):
        assert (getattr(numbers, now).pattern, getattr(numbers, now).flags) == \
            (getattr(first, then).pattern, getattr(first, then).flags), now
    assert numbers.FIRST_RU_ORDINAL_ENDING == first.RU_ORDINAL_ENDING


def _first_values(first, text):
    """c491da9's values of `text`, or None where it failed: an ordinal's words that make no ordinal ("kechinchi
    o‘rinni") stopped its reading."""
    try:
        return first.values(text)
    except StopIteration:
        return None


def _unread_figures(text):
    """The bare figures c491da9 read in the number words of a placing only the placings read since see, its Uzbek
    ordinal with its apostrophe left unread (`numbers.UNREAD`: "to‘rtinchi natijani ko‘rsatdi", "to‘rtinchi o‘rinda
    turadi"): c491da9 read the word alone as a figure ("4"), eb8b05c stopped reading there and failed the job, and the
    owner's decision (round 12) is that the customer's placing gives its place key alone, as every placing read since
    does. These are the only values c491da9 gave that `numbers.values` no longer gives."""
    unread = [number for number in numbers._Reader(text).read(words=True) if number.value == numbers.UNREAD]
    return numbers._words(' ; '.join(text[number.start:number.end] for number in unread))


def _figures(text):
    """The values the customer's text gives, less the key of a long number that is no pair of prices (`ranges.TAIL`)."""
    return {key for key in numbers.values(text) if not key.startswith(ranges.TAIL)}


def test_the_customers_values_are_c491da9s_with_place_keys_alone(first):
    corpus = _corpus()
    assert len(corpus) > 3000
    differ, places, unread = [], 0, 0
    for text in corpus:
        before = _first_values(first, text)
        if before is None:
            continue
        now = _figures(text)
        added = now - before
        places += bool(added)
        missing = before - now
        if missing and missing <= _unread_figures(text):
            unread += 1
            missing = set()
        if missing or any(not key.startswith(numbers.PLACE) for key in added):
            differ.append((text, sorted(missing), sorted(key for key in added if not key.startswith('place:'))))
    assert not differ, f'{len(differ)} texts give other values than c491da9 (text, missing, added): {differ[:5]}'
    assert places > 100, 'the placings read since give their place keys'
    assert unread, 'the placings read since with an unread ordinal give no bare figure (_unread_figures)'


def test_an_unread_placing_read_since_gives_its_place_key_alone():
    """The customer's placing only the placings read since see, its apostrophe ordinal unread, grounds no bare figure
    (round 12): their "to‘rtinchi natijani ko‘rsatdi" is no "4 yil"."""
    for text, place in (('Tuman olimpiadasida to‘rtinchi natijani ko‘rsatdi.', 'place:4'),
                        ('Musobaqada to‘rtinchi pog‘onaga ko‘tarildi.', 'place:4'),
                        ("U to'rtinchi darajali diplom oldi.", 'place:4'),
                        ('Savdo hajmi bo‘yicha o‘ninchi o‘ringa chiqdi.', 'place:10'),
                        ('Olimpiadada to`qqizinchi bo`ldi.', 'place:9'),
                        ('Savdo bo‘yicha to’rtinchi o’rinda turadi.', 'place:4')):
        assert numbers.values(text) == {place}, (text, numbers.values(text))


def test_a_place_key_is_never_a_figure():
    for text in ('U olimpiadada birinchi bo‘ldi.', 'I was first in sales last year.', 'Она стала третьей на олимпиаде.',
                 'Она вошла в тройку лучших на олимпиаде.', 'Bu tanlov u uchun birinchi edi.'):
        keys = numbers.values(text)
        assert keys and all(key.startswith(numbers.PLACE) for key in keys), (text, keys)


# A range the customer wrote once: the prices it states, and which of them c491da9 did not read in it, each number
# having the scale written for both, the two being taken for one phone number, or the scale word having an ending.
RANGES = {
    'Tort 150-400 ming so‘m': ('150000 400000', '150000'),
    'Tort 150 dan 400 ming so‘mgacha': ('150000 400000', '150000'),
    'Tort 150 yoki 400 ming so‘m': ('150000 400000', '150000'),
    'Narxi 150 va 400 ming so‘m': ('150000 400000', '150000'),
    'Narxi: 150 - 400 ming so‘m': ('150000 400000', '150000'),
    'Tort-150-400 ming so‘m': ('150000 400000', '150000'),
    'Tort 1 - 150-400 ming so‘m': ('150000 400000 1', '150000'),
    'Tort\n150-400 ming so‘m': ('150000 400000', '150000'),
    'Tort 150 ming so‘mdan 400 minggacha': ('150000 400000', '400000'),
    'Tort 150-400 000 so‘m': ('150000 400000', '150000 400000'),
    'Tort 150–400 000 so‘m': ('150000 400000', '150000'),
    'Tort 150 000-400 000 so‘m': ('150000 400000', '150000 400000'),
    'Tort 50-100-150 ming so‘m': ('50000 100000 150000', '50000 100000 150000'),
    'Uy 5-8 mln so‘m': ('5000000 8000000', '5000000'),
    'Uy 5 mlndan 8 mlngacha': ('5000000 8000000', '5000000 8000000'),
    'Besh-olti ming so‘m': ('5000 6000', '5000'),
    'Торт 150-400 тыс. сум': ('150000 400000', '150000'),
    'Торт от 150 до 400 тыс. сум': ('150000 400000', '150000'),
    'Торт 150-400к сум': ('150000 400000', '150000 400000'),
    'Cakes 150-400 thousand sums': ('150000 400000', '150000'),
    'Cakes from 150 thousand to 400': ('150000 400000', '400000'),
    'Budget $5-10M': ('5000000 10000000', '5000000 10000000'),
}


# Written as a range is, and none: each gives what c491da9 read in it.
NO_RANGE = (
    # A label, a size, a count, a year, a date or an hour before a price, and a list of such pairs.
    'Razmer 42-350 ming so‘m', 'Razmer 42 - 350 ming so‘m', 'Razmer 42-150 000 so‘m', 'Razmer:\n42-350 ming so‘m',
    'Kod 125 - 150 ming so‘m', '42-350 ming so‘m, 44-370 ming so‘m', '92 - 120 ming so‘m\n98 - 130 ming so‘m',
    '1-150 ming, 2-280 ming', '1-2 mln, 2-3 mln, 3-5 mln', 'Massaj:\n30-100 000 so‘m\n60-180 000 so‘m',
    'Narxlar:\n5 ta - 20 ming so‘m\n10 - 35 ming so‘m', 'Paket 1-2 mln, paket 2-3 mln', 'iPhone 15 - 17 mln so‘m',
    '2023 – 40 ming tonna', '2023-2500 ming so‘m', '15.01 – 40 ming so‘m', '3-noyabr – 40 ming so‘m',
    'Soat 10:00 – 40 ming so‘m', 'Seans 18.00-50 ming so‘m', 'January 12 – 40 thousand visits', '№ 12 – 40 ming so‘m',
    '5-sinf – 20 ming so‘m', 'Tort 150 - 400 ming so‘m', 'Vizitka 100 - 150 ming so‘m', 'PlayStation 5 - 8 mln so‘m',
    'Yosh 5 – 20 ming so‘m', 'T-150-400 ming so‘m', '30×40-60 ming so‘m', '42-44 - 150 ming so‘m',
    'Дети до 12 - 20 тыс. сум',
    # Two facts side by side, a time from which, a growth, a rate, a half and one sum in two currencies.
    '2 ta filial va 40 ming mijoz', 'Filiallar soni 2 va 10 ming mijoz', 'Сотрудников 12 и 40 тыс. клиентов',
    '15% va 40 ming so‘m', 'Xodimlar 5 va 15 mln so‘m oylik xarajat', 'Soat 18 dan 150 ming so‘m',
    'Futbolka 10 dan 90 ming so‘m, 50 dan 80 ming so‘m', 'Tort 150 va 400 ming so‘mlik',
    'Mijozlar 5 dan 40 ming nafarga o‘sdi', '50/100 ming aholiga', '1/2 mln so‘m', '3/4 mln so‘m',
    'Narxi 150 so‘mdan 400 ming so‘mgacha', 'Guruhda 10 – 400 ming so‘m', 'Курс $20 - 250 тыс. сум',
    'Ikkita besh ming so‘mlik non', '5-10m2', '2к и 3к квартиры', 'Лампы 2700-6500К',
    # Phones.
    '+998 90 123-45-67', '90 123-45-67', '(71) 200-30-30', '71 200-300', '998 901-234 567', 'Tel: 90-123 000',
    '8 800 555-35-35', 'Tel: 200-300-400 ming rahmat', 'Buyurtma №100 000-200 000')


def test_a_ranges_prices_are_the_only_values_the_customer_gives_since(first):
    """The second exemption: a range gives its prices beside all c491da9 read in it, and nothing written like one gives
    any (`NO_RANGE`)."""
    for text, (_, unread) in RANGES.items():
        before, now = first.values(text), _figures(text)
        assert (before - now, now - before) == (set(), set(unread.split())), text
    for text in NO_RANGE:
        assert _figures(text) == first.values(text), text


def test_a_papers_range_is_kept_only_where_its_prices_are_the_customers():
    """However each of them wrote it: a price of the paper's range that is not the customer's is blanked, by itself or
    with the whole range, and the customer's own stay."""
    papers = {text: prices.split() for text, (prices, _) in RANGES.items()}
    for old, new in (('150', '170'), ('400', '470')):
        papers |= {text.replace(old, new): [price.replace(old, new) for price in prices]
                   for text, prices in papers.items()}
    briefs = {text: set(prices.split()) for text, (prices, _) in RANGES.items()} | {
        'Tort 150 ming so‘m yoki 400 ming so‘m': {'150000', '400000'}, 'Tort 400 ming so‘m': {'400000'}}
    for brief, given in briefs.items():
        values = numbers.values(brief)
        for paper, prices in papers.items():
            blanked = [paper[number.start:number.end] for number in numbers.found(paper, words=True)
                       if not numbers.known(number, values)]
            assert bool(blanked) is not given.issuperset(prices), (brief, paper, blanked)


def _papers():
    """{the paper's text: the briefs it is read under}: each matrix case's brief for every text of its value, and every
    corpus text under a few briefs that name placings, figures and dates."""
    matrix = _matrix()
    papers = {}
    for case in matrix.CASES:
        for text in _strings((case.value, case.facts, case.parts, case.row)):
            papers.setdefault(text, set()).add(case.brief)
    briefs = sorted({case.brief for case in matrix.CASES if numbers.ORDINAL_HINT.search(case.brief)
                     or any(character.isdigit() for character in case.brief)})[::25]
    briefs += ['', 'Bu tanlov u uchun birinchi edi.', 'She was not first in the ranking, but she improved a lot.',
               'Эта олимпиада стала третьей в её жизни.', 'Она вошла в тройку лучших.']
    for text in _corpus():
        papers.setdefault(text, set()).update(briefs)
    return papers


def test_a_papers_figure_is_blanked_wherever_c491da9_blanked_it(first):
    """Every number c491da9 reads in a paper and does not find in the customer's values lies inside a number read now
    that is not found either: blanked whole, whatever was read since."""
    missed, values = [], {}
    for paper, briefs in sorted(_papers().items()):
        for words in (False, True):
            for uzbek_cyrillic in (False, True):
                try:
                    before = first.found(paper, words=words, uzbek_cyrillic=uzbek_cyrillic)
                except StopIteration:
                    continue
                if not before:
                    continue
                now = numbers.found(paper, words=words, uzbek_cyrillic=uzbek_cyrillic)
                for brief in sorted(briefs):
                    if brief not in values:
                        values[brief] = (_first_values(first, brief), numbers.values(brief))
                    before_values, now_values = values[brief]
                    if before_values is None:
                        continue
                    blanked = [number for number in now if not numbers.known(number, now_values)]
                    for number in before:
                        if not first.known(number, before_values) and not any(
                                held.start <= number.start and number.end <= held.end for held in blanked):
                            missed.append((brief, paper, words, paper[number.start:number.end]))
    assert not missed, f'{len(missed)} figures c491da9 blanked are kept (brief, paper, words, figure): {missed[:5]}'
