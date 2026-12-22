"""Where a test's correct options stand: drawn by code (categories/placing.py), since the model deals them in turn.

Three tests of three made by the product in December 2026 had the key A B C D A B C D … or A C B D A C B D …
to the last question. Every person, fact and question here is invented.
"""
import collections

import pytest

from apps.studio.categories import catalogue, finish, placing, skeleton
from apps.studio.paper.blocks import study

WORDS = ('olma', 'behi', 'nok', 'anor', 'uzum', 'gilos', 'shaftoli', 'tarvuz', 'qovun', 'anjir', 'xurmo', 'limon',
         'bodom', 'yong‘oq', 'pista', 'mayiz', 'turshak', 'jiyda', 'do‘lana', 'olcha', 'o‘rik', 'tut',
         'zira', 'kunjut', 'no‘xat', 'mosh', 'loviya', 'sholi', 'arpa', 'bug‘doy', 'suli', 'makka', 'piyoz', 'sabzi',
         'sholg‘om', 'turp', 'karam', 'bodring', 'qalampir', 'rayhon')


def question(number, correct=0, options=None, **more):
    """An invented closed question whose correct option stands at `correct`."""
    options = options or [f'{WORDS[(number * 4 + place) % len(WORDS)]} {number}' for place in range(4)]
    return {'stem': f'{number}-savol: qaysi biri to‘g‘ri?', 'options': list(options), 'answer': options[correct],
            'explanation': '', 'marks': 1, 'topic': '', **more}


def dealt(count, turn='ABCD', start=1):
    """A paper as the model writes it: the correct letters dealt in turn."""
    return [question(number, 'ABCD'.index(turn[(number - start) % len(turn)])) for number in range(start, start + count)]


def key(questions):
    return ''.join(study.key_letter(item) or '?' for item in questions if item.get('options'))


def same_but_for_the_order(made, questions):
    return len(made) == len(questions) and all(
        sorted(new['options']) == sorted(old['options']) and {**new, 'options': old['options']} == old
        for new, old in zip(made, questions))


def finished(prompt, questions, **more):
    test = catalogue.get('pdf.test')
    data = {'options': {'category': test.id, 'length': 3}, 'prompt': prompt, 'output_locale': 'uz',
            'output_format': 'pdf', 'excerpts': [], 'source_ids': [], **more}
    data['content'] = {'title': '', 'sections': skeleton.seed(test, 3, skeleton.cues_of(data)), 'questions': [],
                       'citations': []}
    content = {'title': '', 'sections': [dict(section) for section in data['content']['sections']],
               'questions': questions, 'citations': []}
    return finish.apply(data, content, file_names=[])[0]['questions']


@pytest.mark.parametrize('turn', ['ABCD', 'ACBD'])
def test_a_key_dealt_in_turn_is_drawn_again_and_every_question_keeps_its_answer(turn):
    questions = dealt(20, turn)
    assert key(questions) == turn * 5
    made = finished('Botanika fanidan 6-sinf uchun 20 ta test savoli.', questions)
    # The same questions, options and answers: only where an option stands has changed, and the key follows.
    assert same_but_for_the_order(made, questions)
    assert all(item['options'][placing.LETTERS.index(study.key_letter(item))] == item['answer'] for item in made)
    letters = key(made)
    assert letters != turn * 5 and placing._patterns([placing.LETTERS.index(letter) for letter in letters]) == 0
    assert all(4 <= letters.count(letter) <= 6 for letter in 'ABCD'), letters
    assert questions == dealt(20, turn), 'the model\'s answer is never changed in place'


def test_no_paper_falls_into_an_order_a_pupil_sees_and_the_letters_are_shared():
    seen = collections.Counter()
    for paper in range(40):
        questions = [question(paper * 100 + number, number % 4) for number in range(20)]
        letters = key(placing.place(questions))
        places = [placing.LETTERS.index(letter) for letter in letters]
        assert placing._patterns(places) == 0, letters
        assert not any(letters[index] == letters[index + 1] == letters[index + 2] for index in range(18)), letters
        assert max(letters.count(letter) for letter in 'ABCD') - min(letters.count(letter) for letter in 'ABCD') <= 2
        seen.update(letters)
    # Over many papers no letter is the favourite.
    assert max(seen.values()) - min(seen.values()) < 40, seen


def test_the_patterns_a_pupil_sees_are_counted():
    count = lambda letters: placing._patterns([None if letter == '?' else 'ABCD'.index(letter) for letter in letters])
    assert count('ABCDABCD') and count('ACBDACBD') and count('AAA') and count('ABABA') and count('ABCABCA')
    assert not count('AABBCCDD') and not count('ABCDBADC') and not count('ABAB') and not count('ABCDABC')
    # A question whose key is not known breaks an order: nothing is read across it.
    assert not count('AA?A') and not count('ABCD?BCD')


def test_one_paper_always_gets_one_order_and_two_papers_do_not_share_theirs():
    first, second = dealt(20), dealt(20, start=101)
    assert placing.place(first) == placing.place(first)
    assert key(placing.place(first)) != key(placing.place(second))
    # The order the options came in does not decide the draw: only the text does.
    turned = [{**item, 'options': item['options'][::-1]} for item in first]
    assert key(placing.place(turned)) == key(placing.place(first))


@pytest.mark.parametrize('options, correct', [
    (['1402-yilda', '1403-yilda', '1425-yilda', '1430-yilda'], 0),
    (['1401-yil 20-iyulda Sivosda', '1402-yil 20-iyulda Sivosda', '1402-yil 20-iyulda Anqarada',
      '1403-yil 20-iyulda Anqarada'], 2),
    (['XIV asrda', 'XV asrda', 'XVI asrda', 'XVII asrda'], 1),
    (['950 so‘m', '1 200 so‘m', '1 500 so‘m', '2 000 so‘m'], 3),
    (['x = −7', 'x = 2', 'x = 5', 'x = 9'], 0),
    (['3,5 kg', '4 kg', '4,5 kg', '12 kg'], 2),
    (['12', '9', '6', '3'], 1),
    (['1/4', '1/3', '1/2', '3/4'], 0),
    (['1/2', '1 1/4', '1 1/2', '2'], 3),
    (['A vitamini', 'B vitamini', 'C vitamini', 'D vitamini'], 2),
], ids=['years', 'dates', 'roman', 'grouped', 'signed', 'decimal', 'falling', 'fractions', 'mixed', 'lettered'])
def test_options_in_an_order_of_their_own_stay_as_written(options, correct):
    assert placing.ordered(options)
    held = question(7, correct, options)
    for paper in range(12):
        questions = dealt(8, start=paper * 10 + 1)
        questions[3] = held
        assert placing.place(questions)[3] == held


@pytest.mark.parametrize('options', [
    ['1386-yil — Arzinjon; 1395-yil — Sivos', '1395-yil — Kamoh; 1386-yil — Sivos', '1399-yil — Sivos; 1395-yil — Arzinjon',
     '1386-yil — Sivos; 1399-yil — Arzinjon'],
    ['1370–1405', '1336–1405', '1405–1449', '1409–1447'],
    ['I am', 'I was', 'I have', 'I will'],
    ['A noun', 'A verb', 'A pronoun', 'An adverb'],
    ['Navoiy', 'Bobur', 'Qodiriy', 'Cho‘lpon'],
    ['6', '8', '7', '9'],
    ['5/10', '4/10', '4/20', '3/10'],
    ['5/12', '6/12', '7/24', '7/12'],
], ids=['years-in-no-order', 'ranges', 'pronoun', 'article', 'names', 'figures', 'fractions', 'fractions-by-size'])
def test_numbers_and_letters_in_no_order_are_no_order_to_keep(options):
    # Fractions are read by their size, not by their first figure; one figure is a number, never an option's letter.
    assert not placing.ordered(options)
    assert placing._read(question(7, 1, options), set())[2]


def test_a_fraction_is_read_as_one_number_and_a_date_with_strokes_is_none():
    assert placing._plain('3/4 qismi') == '0.750000000000 qismi' and placing._plain('1 1/2 soat') == '1.500000000000 soat'
    assert placing._plain('12/03/2026') == '12/03/2026' and placing._plain('5/0') == '5/0' and placing._plain('km/soat') == 'km/soat'


@pytest.mark.parametrize('option, explanation', [
    ('Barcha javoblar to‘g‘ri', ''), ('Yuqoridagilarning barchasi', ''), ('Hech biri', ''), ('To‘g‘ri javob yo‘q', ''),
    ('A va B', ''), ('Faqat A', ''), ('A, C', ''), ('B', ''), ('Все перечисленное', ''), ('Нет правильного ответа', ''),
    ('All of the above', ''), ('None of these', ''), ('Both A and B', ''),
    ('O‘simlik', 'To‘g‘ri javob — B, chunki u barg.'), ('O‘simlik', 'B varianti noto‘g‘ri.'),
])
def test_a_question_that_names_an_option_by_letter_or_place_stays_as_written(option, explanation):
    held = question(7, 1, ['Ildiz', 'Barg', 'Poya', option], explanation=explanation)
    for paper in range(12):
        questions = dealt(8, start=paper * 10 + 1)
        questions[5] = held
        assert placing.place(questions)[5] == held


@pytest.mark.parametrize('option, explanation', [
    ('Barcha yerlarni bo‘lib berish', ''), ('Har ikki tomon sulh tuzgan', ''), ('Above sea level', ''),
    ('Both parents', ''), ('Температура выше нуля', ''), ('Оба государства', ''), ('A vitamini yetishmasligi', ''),
    ('O‘simlik', 'A cell makes its energy in the mitochondria.'), ('Javob berish', ''), ('A and B12 vitamins', ''),
])
def test_everyday_words_hold_no_question(option, explanation):
    held = question(7, 1, ['Ildizdan oladi', 'Bargdan oladi', 'Poyadan oladi', option], explanation=explanation)
    assert placing._read(held, set())[2]


@pytest.mark.parametrize('answer', ['B', 'b)', 'B) Barg', 'Б', 'barg.'])
def test_an_answer_written_as_a_letter_becomes_the_options_text_when_its_option_moves(answer):
    moved = 0
    for paper in range(12):
        questions = dealt(8, start=paper * 10 + 1)
        questions[2] = {**question(7, 1, ['Ildiz', 'Barg', 'Poya', 'Gul']), 'answer': answer}
        assert study.key_letter(questions[2]) == 'B'
        made = placing.place(questions)[2]
        letter = study.key_letter(made)
        assert sorted(made['options']) == ['Barg', 'Gul', 'Ildiz', 'Poya']
        assert made['options'][placing.LETTERS.index(letter)] == 'Barg', (answer, made)
        if letter == 'B':
            assert made['answer'] == answer, 'an option that stays leaves the answer as written'
        moved += letter != 'B'
    assert moved


def test_letters_the_model_typed_on_its_options_are_taken_off_before_one_moves():
    typed = {**question(7, 2), 'options': ['A) Ildiz', 'B) Barg', 'C) Poya', 'D) Gul'], 'answer': 'C) Poya'}
    for paper in range(12):
        questions = dealt(8, start=paper * 10 + 1)
        questions[4] = typed
        made = placing.place(questions)[4]
        assert sorted(made['options']) == ['Barg', 'Gul', 'Ildiz', 'Poya']
        assert made['options'][placing.LETTERS.index(study.key_letter(made))] == 'Poya'


def test_true_or_false_an_answer_no_option_matches_and_written_questions_stay():
    pair = question(7, 0, ['To‘g‘ri', 'Noto‘g‘ri'])
    unkeyed = {**question(8), 'answer': 'Bu javob variantlarda yo‘q'}
    alike = {**question(9, 0, ['Barg', 'barg.', 'Poya', 'Gul'])}
    written = {'stem': 'Fotosintezni tushuntiring.', 'options': [], 'answer': 'Namunaviy javob.', 'explanation': '',
               'marks': 3, 'topic': ''}
    assert study.key_letter(unkeyed) is None and study.key_letter(alike) is None
    for paper in range(12):
        questions = dealt(8, start=paper * 10 + 1) + [pair, unkeyed, alike, written]
        assert placing.place(questions)[8:] == [pair, unkeyed, alike, written]


def test_the_letters_are_spread_around_the_questions_that_stay():
    years = lambda number: question(number, 0, [f'{1400 + number}-yilda', f'{1500 + number}-yilda',
                                                f'{1600 + number}-yilda', f'{1700 + number}-yilda'])
    for paper in range(12):
        questions = dealt(20, start=paper * 100 + 1)
        for index in range(0, 20, 3):
            questions[index] = years(paper * 100 + index)
        made = placing.place(questions)
        letters = key(made)
        # Seven of twenty stand at A and cannot move: none of the thirteen that can joins them there.
        assert letters.count('A') == 7 and all(made[index] == questions[index] for index in range(0, 20, 3))
        assert placing._patterns([placing.LETTERS.index(letter) for letter in letters]) == 0, letters
        assert all(4 <= letters.count(letter) <= 5 for letter in 'BCD'), letters


def test_the_questions_on_a_passage_are_dealt_where_the_paper_numbers_them():
    questions = dealt(16)
    for index in (1, 5, 9, 13):
        questions[index]['topic'] = 'passage'
    made = placing.place(questions)
    numbered = [item for item in made if item['topic'] != 'passage'] + [item for item in made if item['topic'] == 'passage']
    assert placing._patterns([placing.LETTERS.index(letter) for letter in key(numbered)]) == 0
    assert same_but_for_the_order(made, questions)


def test_questions_with_three_or_five_options_are_drawn_within_their_own_letters():
    seen = set()
    for paper in range(30):
        base = paper * 10
        three = question(base + 1, 0, ['Ildiz', 'Barg', 'Poya'])
        five = question(base + 2, 0, ['Ildiz', 'Barg', 'Poya', 'Gul', 'Meva'])
        made = placing.place([three, five] + dealt(6, start=base + 3))
        assert same_but_for_the_order(made[:2], [three, five])
        seen.add((study.key_letter(made[0]), study.key_letter(made[1])))
    assert {first for first, _ in seen} == set('ABC') and {second for _, second in seen} == set('ABCDE')


def test_a_change_keeps_the_order_of_the_questions_it_left_as_they_were():
    prompt = 'Botanika fanidan 6-sinf uchun 20 ta test savoli.'
    delivered = finished(prompt, dealt(20))
    # The customer asks for five more: the model returns the twenty as they were and five new ones, dealt in turn.
    longer = [dict(item) for item in delivered] + dealt(5, start=21)
    for revision in ({'before': {'questions': delivered}}, {'base_content': {'questions': delivered}}):
        made = finished(prompt, longer, revision={'request': 'Yana 5 ta savol qo‘shing', **revision})
        assert made[:20] == delivered, 'a question delivered once stays as it was'
        assert same_but_for_the_order(made[20:], longer[20:]) and key(made[20:]) != 'ABCDA'
        assert placing._patterns([placing.LETTERS.index(letter) for letter in key(made)]) == 0
    # A question the change rewrote is a new one, and is drawn.
    rewritten = [dict(item) for item in delivered]
    rewritten[4] = question(4, 0, ['Yangi bir', 'Yangi ikki', 'Yangi uch', 'Yangi to‘rt'])
    made = finished(prompt, rewritten, revision={'request': '5-savolni almashtiring', 'before': {'questions': delivered}})
    assert made[:4] + made[5:] == delivered[:4] + delivered[5:] and same_but_for_the_order(made[4:5], rewritten[4:5])
    assert placing.delivered(None) == [] and placing.delivered({'before': 'not a document'}) == []


def test_a_top_up_of_some_sections_leaves_the_questions_where_they_are():
    test = catalogue.get('pdf.test')
    data = {'options': {'category': test.id, 'length': 3}, 'prompt': 'Botanika fanidan test.', 'output_locale': 'uz',
            'output_format': 'pdf', 'excerpts': [], 'source_ids': []}
    data['content'] = {'title': '', 'sections': skeleton.seed(test, 3, skeleton.cues_of(data)), 'questions': [],
                       'citations': []}
    questions = dealt(20)
    content = {'title': '', 'sections': data['content']['sections'], 'questions': questions, 'citations': []}
    made, _ = finish.apply(data, content, only={'no-such-section'}, file_names=[])
    assert made['questions'] == questions


def test_a_paper_that_cannot_be_read_is_returned_as_it_is(monkeypatch, caplog):
    odd = [None, 'savol', {'stem': 'x', 'options': 'abc', 'answer': 'a'}, {'stem': 'y', 'options': [1, 2, 3, 4],
                                                                         'answer': 2}, {'options': [None, '', 'a']}]
    assert placing.place(odd) == odd and placing.place(None) == [] and placing.place([]) == []
    # Whatever goes wrong, the paper keeps the model's order and is still keyed by the answer's text.
    questions = dealt(8)
    monkeypatch.setattr(placing, '_draw', lambda *a, **k: 1 / 0)
    with caplog.at_level('WARNING'):
        assert placing.place(questions) == questions
    assert 'ZeroDivisionError' in caplog.text and 'savol' not in caplog.text


def test_the_model_is_no_longer_told_to_deal_the_letters():
    rules = ' '.join(rule['text'] for rule in catalogue.get('pdf.test').raw['rules'])
    assert 'spread over A to D' not in rules and 'never A, B, C, D in turn' in rules
    assert 'numbers in ascending order' in rules
