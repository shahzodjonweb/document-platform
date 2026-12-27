"""The review of a new Uzbek deck (apps/studio/deck_review.py): which slides are read, who is told what, which of the
answers may stand in a customer's deck, and that nothing of it can cost them the deck.

Every other test runs with the review off (tests/conftest.py, no_uzbek_deck_calls); these call the real one.
"""
import functools
import json
import logging
import time
import types

import pytest

from apps.core.errors import DomainError
from apps.core.services import execute_job, submit_job
from apps.studio import deck_checks, deck_review, language, provider, strategies, uzbek_deck
from apps.studio.categories import catalogue, facts, finish, prompting
from apps.studio.domain import SLIDES, create_draft, generation_quote, unpack
from apps.studio.models import GenerationDraft, ProviderAttempt
from operations.integrations import ai_config, save_config
from tests.test_deck_checks import item, slide
from tests.test_generation_quality import model
from tests.test_platform import account
from tests.test_provider_contract import CONFIG
from tests.test_studio import paid
from tests.test_uzbek_deck import BRIEF, FACTS as FOUND, SLIDES_OF, TEA, answering, new_deck, with_category

# The real ones: tests/conftest.py replaces both before every test.
PLANNED, REVIEW = uzbek_deck.planned, deck_review.review
OPENAI = {**CONFIG, 'mode': 'openai'}
JOB = types.SimpleNamespace(id='job-1', feature_id=SLIDES)
PLAN = {'brief': BRIEF, 'scope': 'Camellia sinensis, kontrabanda, Assam navi, Boston choyxo‘rligi',
        'facts': {'s4': [{'fact': '1784-yilda Britaniyada choy solig‘i 119 foizdan 12,5 foizga tushirilgan.'}]},
        'materials': {'s4': ['1784-yil; soliq 119 foizdan 12,5 foizga tushgan', 'kontrabandachilar qayiqlarini sotgan']}}
TOLD = [name for name in SLIDES_OF if name not in ('s1', 's6')]


def draft_deck(**changes):
    """The tea deck as its writers left it, {section id: {field: other words}} changed."""
    sections = []
    for name, (_, _, _, heading, layout, body, notes) in SLIDES_OF.items():
        sections.append({**slide(name, heading, body, notes, layout), **changes.get(name, {})})
    return {'title': 'Choy yo‘li', 'sections': sections}


def of(content, name):
    return next(section for section in content['sections'] if section['id'] == name)


def kept(section):
    """An editor's answer that leaves a slide as it is."""
    return {'id': section['id'], 'known': [], 'faults': [], 'heading': section.get('heading') or '', 'body': section.get('body') or '',
            'items': [dict(one) for one in section.get('items') or []], 'columns': list(section.get('columns') or []),
            'notes': section.get('notes') or ''}


def change(name, sentence, corrected, kind='wrong'):
    return {'slide': name, 'kind': kind, 'sentence': sentence, 'fault': 'xato', 'corrected': corrected}


def finding(name, kind, quote='', told_on='', instead=''):
    return {'slide': name, 'kind': kind, 'quote': quote, 'told_on': told_on, 'instead': instead}


class Calls(list):
    """The calls a review made: {name, key, effort, model, user, instructions, tokens, seconds}."""

    def named(self, name):
        return [call for call in self if call['name'] == name]


def reviewing(monkeypatch, content=None, *, data=None, config=OPENAI, planned=PLAN, deadline=None, **answers):
    """(the reviewed deck, its calls). `answers`: what each kind of call says, or a function of what it is asked; by
    default the listener, the fact check and the proofreader find nothing and an editor leaves its slides as they are."""
    calls = Calls()
    said = {'deck_flow': {'findings': []}, 'deck_facts': {'recalled': [], 'changes': []}, 'deck_proof': {'changes': []},
            'deck_edit': lambda user: {'slides': [kept(row) for row in user['slides']]}, **answers}

    def call(config, key, name, instructions, user, schema, *, tokens, seconds, stage, job, deadline, effort='low'):
        calls.append({'name': name, 'key': key.removeprefix(f'{job.id}-'), 'effort': effort, 'model': config['model'],
                      'user': json.loads(json.dumps(user)), 'instructions': instructions, 'tokens': tokens, 'seconds': seconds})
        answer = said[name]
        return answer(user) if callable(answer) else answer
    monkeypatch.setattr(deck_review, '_call', call)
    return REVIEW(config, data or new_deck(), content or draft_deck(), planned, job=JOB, deadline=deadline), calls


# ---------------------------------------------------------------- which decks and which slides


@pytest.mark.parametrize('changes', [{'output_locale': 'ru'}, {'output_format': 'pdf'}, {'revision': {'request': 'Slayd qo‘shing'}}])
def test_another_language_a_document_and_a_change_are_never_reviewed(monkeypatch, changes):
    content = draft_deck()
    after, calls = reviewing(monkeypatch, content, data={**new_deck(), **changes})
    assert after is content and calls == []
    assert deck_review.budget({**new_deck(), **changes}) == 0 and deck_review.budget(new_deck()) == 200


def test_the_title_page_the_thanks_and_a_divider_are_not_the_editors(monkeypatch):
    divider = draft_deck(s3={'layout': 'section'})
    assert list(deck_review.reviewed(new_deck(), draft_deck())) == TOLD
    assert list(deck_review.reviewed(new_deck(), divider)) == ['s2', 's4', 's5']
    one = {'title': 'Choy', 'sections': [of(draft_deck(), 's4')]}
    assert list(deck_review.reviewed(new_deck(1), one)) == ['s4'], 'the one slide of a deck is its content'


def test_a_slide_left_without_words_is_read_as_well(monkeypatch):
    after, calls = reviewing(monkeypatch, draft_deck(s3={'body': '', 'notes': ''}))
    asked = next(row for call in calls.named('deck_edit') for row in call['user']['slides'] if row['id'] == 's3')
    assert any('nothing stands under the headline' in said for said in asked['findings'])


@pytest.mark.parametrize('category', ['slides.mavzu', 'slides.dars'])
def test_a_category_s_fixed_headlines_and_its_customer_s_facts_are_told_apart(category):
    data = with_category(category, 10)
    found = deck_review.reviewed(data, data['content'])
    assert found and data['content']['sections'][0]['id'] not in found
    assert all(set(one) == set(deck_review.PLAIN) and one['holds'] and not one['form'] for one in found.values())
    # Which of a lesson's slides teach is the category's to say: the aims, the questions and the homework do not.
    fixed = [name for name, one in found.items() if one['fixed']]
    assert [name for name, one in found.items() if one['practice']] == ([] if category == 'slides.mavzu' else
                                                                         ['s2', 's3', 's7', 's8', 's9', 's10'])
    assert fixed and all(found[name]['practice'] for name in fixed) is (category == 'slides.dars')


# ---------------------------------------------------------------- the calls


def test_a_deck_is_heard_once_edited_a_slide_a_call_then_checked_by_threes_and_proofread(monkeypatch):
    content = draft_deck()
    after, calls = reviewing(monkeypatch, content)
    assert [call['key'] for call in calls] == [
        'deck-flow', 'deck-edit0', 'deck-edit1', 'deck-edit2', 'deck-edit3', 'deck-facts0', 'deck-facts1',
        'deck-proof0', 'deck-proof1', 'deck-proof2', 'deck-proof3']
    assert [call['effort'] for call in (calls[0], calls[1], calls[5], calls[7])] == ['low', 'medium', 'medium', 'medium']
    assert after['sections'] == content['sections'], 'nothing found, nothing changed'
    heard = calls[0]['user']
    assert [row['id'] for row in heard['slides']] == TOLD and heard['slides'][0]['notes'] == SLIDES_OF['s2'][6]
    assert heard['untold'] == ['Boston choyxo‘rligi'], 'what the topic holds and no slide tells'
    edit = next(call['user'] for call in calls.named('deck_edit') if call['user']['slides'][0]['id'] == 's4')
    assert [row['id'] for row in edit['deck']] == list(SLIDES_OF)
    assert [edit['slides'][0][key] for key in ('planned', 'aloud')] == PLAN['materials']['s4']
    assert edit['slides'][0]['words'] == 45 and 'practice' not in edit['slides'][0]
    assert edit['slides'][0]['researched_facts'] == [PLAN['facts']['s4'][0]['fact']]
    ending = next(call['user'] for call in calls.named('deck_edit') if call['user']['slides'][0]['id'] == 's5')
    assert ending['slides'][0]['ends_deck'] is True and 'ends_deck' not in edit['slides'][0]
    facts = [[row['id'] for row in call['user']['slides']] for call in calls.named('deck_facts')]
    assert facts == [['s2', 's3'], ['s4', 's5']]
    # The general sample is on tea too: a deck on tea is shown another.
    for call in calls:
        assert (strategies.SAMPLES['history'].notes in call['instructions']) is (call['name'] == 'deck_edit')
        assert strategies.SAMPLES['general'].notes not in call['instructions']


def test_the_check_of_facts_knows_what_the_other_slides_show(monkeypatch):
    """Shown their headlines alone, it took the sums of a case laid down two slides earlier for invented ones, and struck
    them from the conclusion that answers it (24 December 2026)."""
    _, calls = reviewing(monkeypatch)
    first, second = (call['user'] for call in calls.named('deck_facts'))
    assert [row['id'] for row in first['deck']] == ['s4', 's5'] and [row['id'] for row in second['deck']] == ['s2', 's3']
    assert second['deck'][1]['lines'] == first['slides'][1]['lines'] and all('notes' not in row for row in second['deck'])
    _, calls = reviewing(monkeypatch, config={**OPENAI, 'expert_model': 'gpt-strong'})
    [whole] = calls.named('deck_facts')
    assert 'deck' not in whole['user'], 'it is asked about every slide'


def test_a_fact_check_puts_right_a_slide_it_was_only_shown_beside_its_own(monkeypatch):
    """Told to correct the wrong one of two sentences that do not agree, it did so twice where that one stood on a slide of
    another call, and both corrections were dropped (24 December 2026)."""
    old = next(line for line in of(draft_deck(), 's5')['body'].split('\n') if len(line.split()) > 6)
    new = old.replace(old.split()[1], 'keyinchalik', 1)
    said = {'deck_facts': lambda user: {'recalled': [], 'changes': [
        change('s5', old, new)] if any(row['id'] == 's2' for row in user['slides']) else []}}
    after, _ = reviewing(monkeypatch, **said)
    assert new in of(after, 's5')['body'] and old not in of(after, 's5')['body']
    # One of the customer's own slides is theirs to know, whoever was shown it.
    read = deck_review.reviewed
    monkeypatch.setattr(deck_review, 'reviewed', lambda *given: {
        name: {**one, 'theirs': name == 's5'} for name, one in read(*given).items()})
    after, _ = reviewing(monkeypatch, **said)
    assert old in of(after, 's5')['body']


LACKING, MENDED = 'Choy savdosi bo‘yicha iqtisodiy vaziyat tahlil', 'Choy savdosi bo‘yicha iqtisodiy vaziyat tahlili'


@pytest.mark.parametrize('asked, heading, corrected, shown, title', [
    ('Choy savdosi, 6 ta slayd', LACKING, MENDED, True, MENDED),
    ('Choy savdosi, 6 ta slayd', LACKING, f'{MENDED}.', True, MENDED),
    # Its words are its customer's to choose, and one they typed is theirs whole.
    ('Choy savdosi, 6 ta slayd', LACKING, 'Choy savdosining iqtisodiy tahlili', True, LACKING),
    # Put right as a line of any slide is, the page came to say another thing than the deck's name.
    ('Choy savdosi, 6 ta slayd', LACKING, 'Choy savdosi bo‘yicha iqtisodiy holat tahlili', True, LACKING),
    ('Choy savdosi, 6 ta slayd', LACKING, '', True, LACKING),
    (f'{LACKING}, 6 ta slayd', LACKING, MENDED, False, LACKING),
    ('Choy haqida, 6 ta slayd', 'Choynoma', 'Choynomalar', False, 'Choynoma')])
def test_a_title_the_model_worded_is_proofread_and_only_its_endings_change(monkeypatch, asked, heading, corrected, shown, title):
    """“… huquqiy keys tahlil” stood on a title page in the deck's largest letters: no call had read it again."""
    content = {**draft_deck(s1={'heading': heading}), 'title': heading}
    after, calls = reviewing(monkeypatch, content, data={**new_deck(), 'prompt': asked}, deck_proof=lambda user: {
        'changes': [change('s1', heading, corrected)]})
    pages = [row for call in calls.named('deck_proof') for row in call['user']['slides'] if row['id'] == 's1']
    assert pages == ([{'id': 's1', 'title_page': True, 'lines': [heading], 'notes': ''}] if shown else [])
    assert (after['title'], after['sections'][0]['heading']) == (title, title)
    assert after['sections'][1:] == content['sections'][1:]


@pytest.mark.parametrize('where', ['field', 'outline'])
def test_a_title_typed_in_its_own_field_or_over_the_first_slide_is_its_customer_s(monkeypatch, where):
    """It stands neither in their request nor in their text, and “Nodira Karimov” came to be “Nodira Karimova”."""
    typed, data = 'Nodira Karimov hayot yo‘li', {**new_deck(), 'prompt': 'Ustozim haqida 6 ta slayd'}
    if where == 'field':
        data['content']['title'] = typed
    after, calls = reviewing(monkeypatch, {**draft_deck(s1={'heading': typed}), 'title': typed}, data=data,
                             planned={**PLAN, 'typed': ['s1']} if where == 'outline' else PLAN,
                             deck_proof={'changes': [change('s1', typed, 'Nodira Karimova hayot yo‘li')]})
    assert (after['title'], after['sections'][0]['heading']) == (typed, typed)
    assert not any(row.get('title_page') for call in calls.named('deck_proof') for row in call['user']['slides'])


def test_a_deck_s_own_name_stays_where_the_title_page_says_something_else(monkeypatch):
    content = {**draft_deck(s1={'heading': LACKING}), 'title': 'Choy yo‘li'}
    after, _ = reviewing(monkeypatch, content, deck_proof={'changes': [change('s1', LACKING, MENDED)]})
    assert (after['title'], after['sections'][0]['heading']) == ('Choy yo‘li', MENDED)


def test_the_proofreader_is_told_what_the_notes_of_a_slide_tell_again(monkeypatch):
    """The editors work side by side: three of a deck told in their notes in which script one inscription is written."""
    again = 'Londonda choyni 1657-yildan Tomas Garvey o‘z qahvaxonasida sota boshladi.'
    _, calls = reviewing(monkeypatch, draft_deck(s4={'notes': f"{SLIDES_OF['s4'][6]} {again}"}))
    told = {row['id']: row.get('noted') or [] for call in calls.named('deck_proof') for row in call['user']['slides']}
    assert [said for said in told['s4'] if said.startswith(deck_checks.IN_NOTES)]
    _, calls = reviewing(monkeypatch, draft_deck(s4={'body': f"{SLIDES_OF['s4'][5]} {again}"}))
    told = {row['id']: row.get('noted') or [] for call in calls.named('deck_proof') for row in call['user']['slides']}
    assert not any('tells what' in said for said in told['s4']), 'struck from the slide it leaves a hole there'


def test_only_the_calls_that_write_or_proofread_are_told_all_of_the_language(monkeypatch):
    """The listener and the checker of facts, who write a few words each, were told for half of their instructions how
    every field of a deck is to be written."""
    _, calls = reviewing(monkeypatch)
    whole = language.instructions('uz').strip()
    for call in calls:
        assert (whole in call['instructions']) is (call['name'] in ('deck_edit', 'deck_proof')), call['name']
        assert (deck_review.SPELLING in call['instructions']) is (call['name'] in ('deck_flow', 'deck_facts')), call['name']


@pytest.mark.parametrize('category, scripted', [
    ('slides.dars', True), ('slides.tadbir.tarbiyaviy_soat', True), ('slides.tadbir.bayram', True),
    ('slides.tadbir.pedkengash', True), ('slides.tadbir.ota_onalar', True), ('slides.mavzu', False), ('slides.himoya', False)])
def test_the_proofreader_of_a_script_is_told_that_its_directions_stay(monkeypatch, category, scripted):
    """“Bolalardan so‘rang” in the notes of a class hour was put right into “Bolalar javob beradi”."""
    data = with_category(category, 10)
    _, calls = reviewing(monkeypatch, written(data), data=data, planned={'brief': {**BRIEF, 'purpose': 'school'}})
    told = [deck_review.SCRIPT in call['instructions'] for call in calls.named('deck_proof')]
    assert told and set(told) == {scripted}
    # A lesson made without a category is one too.
    if category == 'slides.mavzu':
        _, calls = reviewing(monkeypatch, written(data), data=data, planned={'brief': {**BRIEF, 'purpose': 'lesson'}})
        assert all(deck_review.SCRIPT in call['instructions'] for call in calls.named('deck_proof'))


TITLES = ['Kirish', 'Choy — Sharq ichimligi', 'Choy turlari: qora va ko‘k', 'Issiqlik, namlik va barg', 'O‘zbekiston iqlimi']


@pytest.mark.parametrize('typed', [
    '\n'.join(f'{number}. {title}' for number, title in enumerate(TITLES, 2)), '\n'.join(f'{number}.{title}' for number, title in enumerate(TITLES, 2)),
    '\n'.join(f'{number}){title}' for number, title in enumerate(TITLES, 2)), '\n'.join(f'{number}- {title}' for number, title in enumerate(TITLES, 2)),
    '\n'.join(f'{number}-slayd {title}' for number, title in enumerate(TITLES, 2)), '\n'.join(f'{number}-slayd: {title}' for number, title in enumerate(TITLES, 2)),
    ' '.join(f'{number}. {title}' for number, title in enumerate(TITLES, 2)), ' '.join(f'{number}.{title}' for number, title in enumerate(TITLES, 2)),
    '\n'.join(f'- {title}' for title in TITLES), '; '.join(TITLES), ' '.join(f'“{title}”' for title in TITLES),
    '\n'.join(f'{number}. {title}' for number, title in zip(('I', 'II', 'III', 'IV', 'V'), TITLES)), '\n'.join(f'{letter}) {title}' for letter, title in zip('abcde', TITLES)),
    '\n'.join(f'{number}-{title}' for number, title in enumerate(TITLES, 2)), '\n'.join(f'{number}\ufe0f\u20e3 {title}' for number, title in enumerate(TITLES, 2)),
    '\n'.join(f'{number}. {title}' for number, title in enumerate(TITLES, 2)).replace('‘', ''),
    '\n'.join(f'{number}. {title}' for number, title in enumerate(['Кириш', 'Чой — Шарқ ичимлиги', 'Чой турлари: қора ва кўк', 'Иссиқлик, намлик ва барг', 'Ўзбекистон иқлими'], 2))])
def test_the_titles_a_customer_dictates_stand_however_they_are_typed(typed):
    """Titles with a dash, a colon or a comma of their own, numbered without a space or typed without o‘, were written anew."""
    content = {'title': 'Choy', 'sections': [slide('s1', 'Choy', layout='cover'), *(slide(f's{number}', title, 'Matn.', '') for number, title in enumerate(TITLES, 2))]}
    data = new_deck(6, f'Choy haqida 5-sinf uchun 6 ta slayd. Slaydlar nomi aynan shunday bo‘lsin:\n{typed}')
    assert deck_review._dictated(data, content) == {'s2', 's3', 's4', 's5', 's6'}


@pytest.mark.parametrize('typed', ['I. Kirish, II. Choyning yo‘li, III. Xulosa', '1-Kirish, 2-Choyning yo‘li, 3-Xulosa', '1. Kirish, 2. Choyning yo‘li, 3. Xulosa'])
def test_a_plan_typed_on_one_line_dictates_its_titles(typed):
    """Only a plan with a line for each point had its numbers taken off."""
    content = {'title': 'Choy', 'sections': [slide('s1', 'Choy', layout='cover'), *(slide(f's{at}', title, 'Matn.') for at, title in enumerate(('Kirish', 'Choyning yo‘li', 'Xulosa'), 2))]}
    assert deck_review._dictated(new_deck(4, f'Choy haqida 4 ta slayd. Reja: {typed}'), content) == {'s2', 's3', 's4'}


def test_a_word_of_the_request_is_no_title_it_dictates():
    content = {'title': 'Choy', 'sections': [slide('s1', 'Choy', layout='cover'), slide('s2', 'Tarixi', 'Matn.'), slide('s3', 'Choy narxi yo‘lda oshgan', 'Matn.')]}
    assert deck_review._dictated(new_deck(3, 'Choy haqida, tarixi, narxi, foydasi bilan 3 ta slayd'), content) == set()


@pytest.mark.parametrize('text, claims', [
    ('Fuqarolik kodeksining uch yuz o‘ttiz uchinchi moddasi', True), ('FK 335-m. bo‘yicha', True), ('PF-60-son farmon', True), ('XII moddasi', True),
    ('335 moddasi', True), ('335-moddaga ko‘ra', True), ('Reaksiyada 2 modda qatnashadi', False), ('Bu ikkinchi savol edi', False),
    ('Konstitutsiyaning birinchi moddasi', True), ('Uchinchi modda cho‘kmaga tushadi', False), ('Ikkinchi moddaning eruvchanligi past', False)])
def test_a_law_s_number_is_a_claim_however_it_is_written_and_two_substances_are_none(text, claims):
    """An editor's “uch yuz o‘ttiz uchinchi moddasi” went in where “333-moddasi” was refused; “2 modda birikib” was refused."""
    assert any(kind == 'article' for kind, _ in deck_review._claims(text)) is claims


def test_a_number_is_one_with_a_point_or_a_comma():
    known = deck_review.Given('Soliq 12.5 foizga tushirilgan.')
    assert deck_review._brought('Soliq 12,5 foizga tushgan.', known, 'history') == set()
    assert deck_review._brought('Soliq 13 foizga tushgan.', known, 'history') == {'share'}


def test_a_price_of_an_example_is_no_year():
    """“Non narxi 1000 so‘mdan 1200 so‘mga chiqdi” counted as dated, and its sum put right as a claim about the world."""
    known = deck_review.Given('')
    assert deck_review._brought('Non 1000 so‘mdan 1200 so‘mga chiqdi, demak 20 foiz qimmatladi.', known, 'economics') == set()
    assert deck_review._brought('Narxlar 2023-yilda 9 foizga oshgan.', known, 'economics') == {'share'}


@pytest.mark.parametrize('old, new', [('Yurak uch kameradan iborat', 'Yurak to‘rt kamerali'), ('Venera Quyoshga eng yaqin turadi', 'Quyoshga eng yaqin sayyora Merkuriy')])
def test_a_headline_put_right_as_a_fact_stands_however_it_is_worded(old, new):
    """The slide kept its error in its largest letters, because the right headline had no verb."""
    section, how = slide('a', old, 'Matn.', ''), {'known': deck_review.Given(old), 'subject': 'science'}
    assert not deck_review._unfit(section, old, new, facts=True, **how) and deck_review._unfit(section, old, new, facts=False, **how)


@pytest.mark.parametrize('notes, greets', [
    ('Aziz do‘stlar, bugun choy haqida gaplashamiz.', True), ('Assalomu alaykum, hurmatli ustozlar!', True), ('Hurmatli tinglovchilar! Choy', True),
    ('Azizov bu tajribani 1970-yilda o‘tkazgan.', False), ('Aziz kvartirasini Barnoga ijaraga berdi.', False)])
def test_a_person_called_aziz_is_greeted_by_no_one(notes, greets):
    assert bool(deck_review._GREETING.match(notes)) is greets


GIVEN = ('Choy bargi buta bo‘lib o‘sadi va yiliga to‘rt marta teriladi.\nTerilgan barg o‘sha kuniyoq zavodga jo‘natiladi, aks holda qorayadi.\n'
         'Zavodda u so‘litiladi, eziladi va quritiladi.')
LONG = '\nChoyning uzoq yo‘li haqida yana bir necha bet.' * 40


@pytest.mark.parametrize('prompt, asked', [
    *((order, True) for order in (
        'Matnni o‘zgartirmasdan joylang', 'Matnni o‘zgartirmang', 'Matn o‘zgarishsiz qolsin', 'Hech qanday o‘zgartirish kiritmang',
        'Ilovadagi matnni shu holicha 8 ta slaydga joylang', 'Matnni shundayligicha qo‘ying', 'Matnga tegmang, slaydlarga bo‘ling',
        'Matnni qisqartirmasdan slaydga oling', 'Matnni asl holida qoldiring', 'Матнни ўзгартирмасдан жойланг', 'Текст не меняйте', 'Keep the text as is')),
    *((order, False) for order in (
        'Iqlim o‘zgarishi mavzusida taqdimot', 'O‘zgarmas tok haqida', 'Fizik va kimyoviy o‘zgarishlar', 'Aynan 7-sinf uchun', 'Matn asosida tayyorlang',
        'Narxlarning o‘zgarishiga taʼsir qiluvchi omillar'))])
def test_an_order_to_leave_a_text_as_it_is_is_told_from_a_topic(prompt, asked):
    data = new_deck(prompt=prompt, source_text='Barg qorayadi.')
    assert ('barg qorayadi' in deck_review._typed(data)[0]) is asked


@pytest.mark.parametrize('typed, stays', [
    ({'prompt': f'Shu matnni o‘zgartirmasdan slaydga joylab bering: {GIVEN}'}, True),
    ({'prompt': 'Biriktirilgan matnni o‘zgartirmasdan slaydlarga joylang', 'source_text': GIVEN}, True),
    ({'prompt': 'Матнни ўзгартирмасдан слайдларга жойланг', 'source_text': GIVEN}, True),
    # A chapter to make a deck from is there to be told, not copied, sent beside the request or pasted into it.
    ({'prompt': 'Shu matn asosida taqdimot tayyorlang', 'source_text': GIVEN}, False),
    ({'prompt': f'Shu matn asosida taqdimot tayyorlang\n{GIVEN}{LONG}'}, False),
    ({'prompt': f'Shu matnni o‘zgartirmasdan joylang\n{GIVEN}{LONG}'}, True),
    ({'prompt': f'1-slayd: Choy yo‘li\n2-slayd: Barg\n3-slayd:\n{GIVEN}{LONG}'}, True)])
def test_text_the_customer_wants_on_the_slides_unchanged_is_not_worded_anew(monkeypatch, typed, stays):
    """Two of its three lines came back in an editor's and a proofreader's words."""
    content = draft_deck(s3={'layout': 'bullets', 'body': GIVEN})
    better = GIVEN.replace('teriladi', 'yig‘iladi').replace('jo‘natiladi', 'yuboriladi')
    after, calls = reviewing(monkeypatch, content, data=new_deck(**typed), deck_edit=lambda user: {'slides': [
        {**kept(row), **({'body': better} if row['id'] == 's3' else {})} for row in user['slides']]}, deck_proof={'changes': [
            change('s3', 'Zavodda u so‘litiladi, eziladi va quritiladi.', 'Zavodda barg so‘litilib, ezilib, quritiladi.')]})
    assert (of(after, 's3')['body'] == GIVEN) is stays
    row = next(row for call in calls.named('deck_edit') for row in call['user']['slides'] if row['id'] == 's3')
    assert row.get('text_fixed', False) is stays and (not stays or not row.get('findings'))


def test_the_plan_a_customer_s_teacher_set_stands_on_the_outline(monkeypatch):
    """“Reja: 1. … 2. …” of the request was grouped anew and came back with other names and a part fewer."""
    labels = ['Choyning vatani', 'Yevropaga yo‘li', 'Soliq va kontrabanda', 'Bugungi bozori']
    outline = {'layout': 'agenda', 'heading': 'Reja', 'body': '', 'items': [item(label) for label in labels]}
    others = [item(label) for label in ('Barglar safari', 'Dengiz orqali savdo', 'Boj va choyfurushlar', 'Hozirgi narxlar')]
    edit = {'deck_edit': lambda user: {'slides': [{**kept(row), **({'items': others} if row['id'] == 's2' else {})} for row in user['slides']]}}
    asked = 'Choy haqida 6 ta slayd. Reja: ' + ' '.join(f'{number}. {label}' for number, label in enumerate(labels, 1))
    for prompt, stays in ((asked, True), (asked + LONG, True), (TEA, False)):
        after, _ = reviewing(monkeypatch, draft_deck(s2=outline), data=new_deck(prompt=prompt), **edit)
        assert ([one['label'] for one in of(after, 's2')['items']] == labels) is stays
    # The plan of a text they attached to be put on the slides unchanged is theirs too.
    for prompt, stays in (('Ilovadagi matnni o‘zgartirmasdan slaydga joylang', True), ('Ilovadagi matn asosida taqdimot tayyorlang', False)):
        after, _ = reviewing(monkeypatch, draft_deck(s2=outline), data=new_deck(prompt=prompt, source_text=asked + GIVEN), **edit)
        assert ([one['label'] for one in of(after, 's2')['items']] == labels) is stays


def test_an_option_put_right_and_its_answer_stay_one_with_or_without_the_letter():
    """“B) 1424-yil” stayed among the options while the answer became “1428-yil”."""
    known = {'known': deck_review.Given('1424 1428'), 'subject': 'history'}
    for options, answer in ((['A) 1420-yil', 'B) 1424-yil'], '1424-yil'), (['A) 1420-yil', 'B) 1424-yil'], 'B) 1424-yil'), (['1420-yil', '1424-yil'], '1424-yil')):
        for quoted in ('1424-yil', 'B) 1424-yil'):
            question = {'stem': 'Rasadxona qachon qurilgan?', 'options': options, 'answer': answer, 'explanation': ''}
            made, count = deck_review.answered(question, {'facts': [change('savol1', quoted, quoted.replace('1424', '1428'))]}, **known)
            assert made['options'][1] == options[1].replace('1424', '1428') and made['answer'] == answer.replace('1424', '1428'), (options, answer, quoted)
            assert count == {'facts': 1}


@pytest.mark.parametrize('left, asked', [(1000, 60), (deck_review.LEFT_SECONDS / 2 + 20, 20)])
def test_no_call_of_the_review_outlives_its_job(monkeypatch, left, asked):
    seen = []

    def ask(*args, until, **more):
        seen.append(until - time.monotonic())
        return None, {'changes': []}
    monkeypatch.setattr('apps.studio.research._ask', ask)
    deck_review._call(OPENAI, 'k', 'deck_proof', '', {}, {}, tokens=100, seconds=60, stage='deck_proof', job=None, deadline=time.monotonic() + left)
    assert len(seen) == 1 and asked - 5 < seen[0] <= asked


def test_a_slide_of_the_customer_s_own_facts_is_set_as_they_left_it():
    """Theirs is only proofread: neither its paragraphs nor its outline's texts are set anew."""
    body = ('Korxonamizda 45 kishi ishlaydi. Yil davomida 12 ming quti choy sotdik. Tushum o‘sdi, chunki yangi do‘kon ochildi va unga '
            'xaridor ko‘p keldi. Keyingi yilda yana ikkita do‘kon ochmoqchimiz. Bittasi bozor yonida, ikkinchisi vokzal qarshisida bo‘ladi. '
            'Ularga yangi sotuvchilar kerak, shuning uchun bahorda o‘n kishini o‘qitamiz.')
    content = {'title': 'Choy', 'sections': [slide('s1', 'Choy', layout='cover'), slide('s2', 'Natija', body), slide('s3', 'Natija', body)]}
    slides = {'s2': {**deck_review.PLAIN, 'theirs': True}, 's3': deck_review.PLAIN}
    made = deck_review._set(new_deck(3), content, strategies.known(None), slides, None)['sections']
    assert made[1]['body'] == body and '\n' in made[2]['body']


def test_a_definition_whose_edit_failed_is_not_cut_off_in_its_last_sentence(monkeypatch):
    body = ('Oksidlanish — moddaning elektron berishi. U temirning zanglashida ham, olmaning qorayishida ham kechadi. '
            'Zavodda choy bargi aynan shu jarayon uchun eziladi va havoda qoldiriladi, keyin qizdirilib to‘xtatiladi, shunda hidi ham o‘zgaradi.')
    term = {'layout': 'definition', 'body': body, 'items': [item('Oksidlanish', 'moddaning elektron yo‘qotishi')]}
    after, _ = reviewing(monkeypatch, draft_deck(s3=term), deck_edit={'slides': []})
    assert of(after, 's3')['body'] == ' '.join(deck_checks._sentences(body)[:2])


def test_the_proofreader_marks_no_other_answer_right():
    question = {'stem': 'Rasadxona qachon qurilgan?', 'options': ['1420-yil', '1428-yil'], 'answer': '1420-yil', 'explanation': ''}
    how = {'known': deck_review.Given('1420 1428'), 'subject': 'history'}
    asked = [change('savol1', '1420-yil', '1428-yil')]
    assert deck_review.answered(question, {'facts': asked}, **how)[0]['answer'] == '1428-yil'
    assert deck_review.answered(question, {'proof': asked}, **how)[0]['answer'] == '1420-yil'
    named, asked = {**question, 'options': ['Samarqandda', 'Buxoroda'], 'answer': 'Samarqandda'}, [change('savol1', 'Samarqandda', 'Buxoroda')]
    assert deck_review.answered(named, {'facts': asked}, **how)[0]['answer'] == 'Buxoroda'
    assert deck_review.answered(named, {'proof': asked}, **how) == (named, {'proof': 0})


def test_a_fact_check_leaves_what_the_customer_wrote():
    said = ROAD['body'].split('\n')[0]
    wrong = change('s3', said, said.replace('1610', '1609'))
    assert corrected(ROAD, wrong)[1] == {'facts': 1}
    assert corrected(ROAD, wrong, own=f' {deck_checks.held(said)} ') == (ROAD, {'facts': 0})


def test_a_slide_is_the_customer_s_text_only_where_most_of_it_is():
    typed, ours = (f' {deck_checks.held(GIVEN)} ', ' '), 'Zavod egalari bu ishni avval qo‘lda, keyin esa dastgohda bajarib, hosilni saqlab qolishgan.'
    assert deck_review._given(slide('s', 'Choy', GIVEN, layout='bullets'), typed)
    mixed = '\n'.join([GIVEN.split('\n')[0], ours, ours.replace('Zavod', 'Bog‘')])
    assert not deck_review._given(slide('s', 'Choy', mixed, layout='bullets'), typed)


def test_what_a_party_may_do_is_no_doubt_in_a_deck_on_law(monkeypatch):
    rights = {'layout': 'bullets', 'body': 'Ijarachi shartnomani bekor qilishi mumkin.\nUy egasi qarzni sud orqali undirishi mumkin.\n'
                                           'Har ikki tomon garovni qaytarishni talab qilishi mumkin.'}
    for subject, faulted in (('law', False), ('economics', True)):
        planned = {**PLAN, 'brief': {**BRIEF, 'subject': subject}}
        _, calls = reviewing(monkeypatch, draft_deck(s3=rights), planned=planned)
        row = next(row for call in calls.named('deck_edit') for row in call['user']['slides'] if row['id'] == 's3')
        assert any('mumkin' in said for said in row.get('findings') or ()) is faulted


def test_words_the_slide_never_showed_are_no_length_an_edit_has_to_keep():
    """Of a definition of ninety words its slide drew half, and the edit that said it in thirty was called too short."""
    many = 'yorug‘lik energiyasi bilan karbonat angidrid va suvdan shakar hosil qilish, ' + ', '.join(['bargda'] * 80)
    term = slide('d', 'Fotosintezda shakar hosil bo‘ladi', '', 'Kechasi bu jarayon to‘xtaydi.', 'definition', [item('Fotosintez', many)])
    short = ('yorug‘lik energiyasi yordamida barg karbonat angidrid va suvdan shakar yig‘adigan, havoga esa kislorod chiqaradigan jarayon, '
             'u faqat yashil hujayralarda va faqat kunduzi kechadi')
    section, codes = edited(term, items=[item('Fotosintez', short)], how={'room': 60})
    assert codes == [] and section['items'][0]['text'] == short


def test_the_words_of_the_language_a_deck_teaches_are_no_reason_to_refuse_an_edit():
    was = 'Ich kann schwimmen — Men suza olaman. Fe’l ikkinchi o‘rinda turadi.'
    now = 'Ich kann gut schwimmen — Men yaxshi suzaman. Können fe’li ikkinchi o‘rinda, asosiy feʼl oxirida keladi.'
    how = {'subject': 'language', 'corrected': True}
    assert deck_review._refused(was, now, known=deck_review.Given('', other=deck_checks.CYRILLIC_ONE), **how) == ''
    assert deck_review._refused('Он дома — U uyda.', 'Он был дома — U uyda edi.', known=deck_review.Given(''), **how) == 'script'
    assert deck_review._refused('Он дома — U uyda.', 'Он был дома — U uyda edi.', known=deck_review.Given('', other='cyrillic'), **how) == ''


def test_the_page_an_editor_is_shown_is_the_one_with_its_rare_words():
    """The commonest words of a book chose the page: every page has them."""
    pages = ['Choy savdosi narxi va soliq haqida gap ketganda bozor ahvoli har safar tilga olinadi. ' * 8 + f'{number}-bet.' for number in range(20)]
    rare = 'Garvey qahvaxonasi Londonda ochilgan. ' * 12
    text = deck_review.Theirs('\n'.join([*pages[:9], rare, *pages[9:]]))
    assert 'Garvey' in text.on('Garvey qahvaxonasida choy savdosi, narxi va soliq, bozor', deck_review.PIECE * 2)


def test_a_question_put_to_the_listeners_is_never_struck():
    asks = {**ROAD, 'body': ROAD['body'] + '\nNega bir hovuch barg uchun bojxona kerak bo‘ldi?'}
    for kind in ('facts', 'proof'):
        assert corrected(asks, change('s3', 'Nega bir hovuch barg uchun bojxona kerak bo‘ldi?', ''), kind=kind) == (asks, {kind: 0})


FARM = 'Fermamiz 1998-yilda ochilgan. Suv 47 metrdan olinadi. Har gektardan 31 sentner bug‘doy yig‘amiz.'


@pytest.mark.parametrize('text', [FARM, 'Ферма 1998-йилда очилган. Сув 47 метрдан олинади. Ҳар гектардан 31 центнер буғдой йиғамиз.'])
def test_a_figure_the_customer_gave_is_not_put_right_from_an_editor_s_memory(monkeypatch, text):
    """The editor of a deck made from a farmer's text was not told that there was one: founded in 1998, it came to be of
    1996, its well sixty metres deep."""
    data, content = new_deck(source_text=text), draft_deck(s3={'body': FARM.replace('Fermamiz', 'Ferma'), 'notes': SLIDES_OF['s3'][6]})
    # One figure alone is as wrong: a slide may lose that many of its own.
    for wrong in ({'1998': '1996', '47': '60'}, {'1998': '1996'}, {'31 sentner': '40 sentner'}):
        body = FARM.replace('Fermamiz', 'Ferma')
        for figure, other in wrong.items():
            body = body.replace(figure, other)
        after, calls = reviewing(monkeypatch, content, data=data, deck_edit=lambda user: {
            'slides': [{**kept(row), 'body': body} if row['id'] == 's3' else kept(row) for row in user['slides']]})
        assert of(after, 's3')['body'] == content['sections'][2]['body'], wrong
    asked = {row['id']: (row, call['instructions']) for call in calls.named('deck_edit') for row in call['user']['slides']}
    assert asked['s3'][0]['source_text'] == text and deck_review.OF_THEIRS in asked['s3'][1]
    # Nor in the notes, where the slide under them has the right one.
    spoken = 'Xo‘jalik 1998-yilda ochilganda bu yerda yo‘l ham, elektr ham yo‘q edi.'
    noted = draft_deck(s3={'body': FARM.replace('Fermamiz', 'Ferma'), 'notes': spoken})
    after, _ = reviewing(monkeypatch, noted, data=data, deck_edit=lambda user: {
        'slides': [{**kept(row), 'notes': spoken.replace('1998', '1996')} if row['id'] == 's3' else kept(row) for row in user['slides']]})
    assert of(after, 's3')['notes'] == spoken
    # A figure of theirs may still go where nothing else takes its place, or something of theirs does.
    fewer = 'Ferma 1998-yilda ochilgan va hozir ham ishlab turibdi. Suv 47 metr chuqurlikdagi quduqdan nasos bilan olinadi, bug‘doy ekiladi.'
    after, _ = reviewing(monkeypatch, content, data=data, deck_flow={'findings': [finding('s3', 'conflict', 'Suv 47 metrdan olinadi.', 's4')]},
                         deck_edit=lambda user: {'slides': [{**kept(row), 'body': fewer} if row['id'] == 's3' else kept(row) for row in user['slides']]})
    assert of(after, 's3')['body'].startswith('Ferma 1998-yilda ochilgan va hozir')


@pytest.mark.parametrize('given', [{'source_text': FARM}, {'prompt': f'Fermamiz haqida 6 ta slayd, faqat shu matndan.\n{FARM}{LONG}'}])
def test_what_a_deck_made_from_the_customer_s_text_lacks_is_what_that_text_tells(monkeypatch, given):
    """A deck kept to its customer's text was given a fact of the web by its listener."""
    data = new_deck(**given, research=[{**FOUND[0], 'fact': 'Zomin qo‘riqxonasi 1926-yilda ochilgan.'}])
    _, calls = reviewing(monkeypatch, data=data, planned={**PLAN, 'scope': 'Ferma, quduq 3,2 km narida, bug‘doy hosili'})
    heard = calls.named('deck_flow')[0]
    assert deck_review.TOLD_FROM in heard['instructions'] and heard['user'].get('source_text') == given.get('source_text')
    assert heard['user']['untold'] == ['Ferma', 'quduq 3,2 km narida', 'bug‘doy hosili'], 'nothing that was looked up, and no number in two'
    assert all(deck_review.OF_THEIRS in call['instructions'] for call in calls.named('deck_edit'))
    _, calls = reviewing(monkeypatch, data=new_deck(research=data['research']))
    heard = calls.named('deck_flow')[0]
    assert deck_review.TOLD_FROM not in heard['instructions'] and 'Zomin qo‘riqxonasi 1926-yilda ochilgan.' in heard['user']['untold']


def test_a_deck_without_a_text_of_the_customer_s_has_no_word_of_one(monkeypatch):
    _, calls = reviewing(monkeypatch)
    assert not any('source_text' in row for call in calls.named('deck_edit') for row in call['user']['slides'])
    assert all(deck_review.OF_THEIRS not in call['instructions'] and 'source_text' not in call['user'] for call in calls.named('deck_edit'))


def test_the_part_of_a_long_text_a_slide_is_about_is_what_its_editor_and_its_checker_are_shown(monkeypatch):
    """The check of facts was shown the first 24 000 characters, whatever its slides were about."""
    other = '\n'.join(f'{number}-bo‘lim. Paxta tolasi yigiruv dastgohida ip qilib yigiriladi, keyin to‘quv sexiga o‘tadi.' for number in range(700))
    home = 'Britaniyada 1784-yilda choy solig‘i 119 foizdan 12,5 foizga tushirilgan, kontrabandachilar qayiqlarini sotgan.'
    data = new_deck(source_text=f'{other}\n{home}')
    _, calls = reviewing(monkeypatch, data=data)
    rows = {row['id']: row for call in calls.named('deck_edit') for row in call['user']['slides']}
    assert home in rows['s4']['source_text'] and len(rows['s4']['source_text']) <= deck_review.THEIR_CHARS + 100
    checked = next(call['user'] for call in calls.named('deck_facts') if 's4' in [row['id'] for row in call['user']['slides']])
    assert home in checked['source_text'] and len(checked['source_text']) <= deck_review.SOURCE_CHARS + 500


def written(data):
    """The draft's slides, each with a line of its own to read."""
    content = json.loads(json.dumps(data['content']))
    for number, section in enumerate(content['sections'], 1):
        section.update(heading=section.get('heading') or f'Choyning {number}-tarixi', body=f'Choy {1700 + number}-yilda narxini yo‘qotdi.',
                       notes=f'Bolalardan {1800 + number}-yilni so‘rang.')
    return content


@pytest.mark.parametrize('home, told', [('s4', True), ('s2', False), ('s3', False), ('s9', False)])
def test_what_stands_on_the_wrong_slide_is_told_to_the_editor_of_the_right_one(monkeypatch, home, told):
    """The editor who was shown an astray sentence took it out, and the one whose slide it belonged on never heard of it:
    a deck lost the fact."""
    quote = 'qirq yil o‘tib esa bojxona daromadining sezilarli qismiga aylangan'
    content = draft_deck(s2={'layout': 'agenda', 'body': '', 'items': [item('Choyning kelishi'), item('Soliq'), item('Xulosa')]})
    _, calls = reviewing(monkeypatch, content, deck_flow={'findings': [finding('s3', 'astray', quote, home)]})
    asked = {row['id']: row.get('findings') or [] for call in calls.named('deck_edit') for row in call['user']['slides']}
    assert f'astray{" (belongs on s4)" if told else ""}: “{quote}”' in asked['s3']
    assert {name for name, said in asked.items() if any('belongs here' in one for one in said)} == ({'s4'} if told else set())
    if told:
        assert f'belongs here (now on s3): “{quote}”' in asked['s4']


def test_a_stronger_model_checks_the_facts_of_the_whole_deck_at_once_and_does_nothing_else(monkeypatch):
    _, calls = reviewing(monkeypatch, config={**OPENAI, 'expert_model': 'gpt-strong'})
    assert {call['name'] for call in calls if call['model'] == 'gpt-strong'} == {'deck_facts'}
    [facts] = calls.named('deck_facts')
    assert [row['id'] for row in facts['user']['slides']] == TOLD and facts['effort'] == 'low'
    assert {call['effort'] for call in calls if call['name'] in ('deck_edit', 'deck_proof')} == {'medium'}
    assert [[row['id'] for row in call['user']['slides']] for call in calls.named('deck_proof')] == [['s1', 's2'], ['s3'], ['s4'], ['s5']]


def test_a_deck_is_delivered_as_written_where_the_admin_switched_its_review_off(monkeypatch):
    content = draft_deck()
    after, calls = reviewing(monkeypatch, content, config={**OPENAI, 'uzbek_review': False})
    assert after is content and calls == []


@pytest.mark.django_db
def test_the_review_s_settings_are_on_checked_and_kept_when_the_form_leaves_them_out(settings):
    settings.DEBUG = True
    form = {'mode': 'local_fixture', 'model': 'm'}
    save_config('ai', form)
    assert ai_config()['uzbek_review'] is True and ai_config()['expert_model'] == ''
    save_config('ai', {**form, 'uzbek_review': 'false', 'expert_model': ' gpt-strong '})
    save_config('ai', form)
    assert ai_config()['uzbek_review'] is False and ai_config()['expert_model'] == 'gpt-strong'
    save_config('ai', {**form, 'uzbek_review': 'true', 'expert_model': ''})
    assert ai_config()['uzbek_review'] is True and ai_config()['expert_model'] == ''
    with pytest.raises(DomainError):
        save_config('ai', {**form, 'expert_model': 'gpt strong; drop'})


@pytest.mark.parametrize('count, size, most', [(1, 1, 1), (4, 1, 4), (12, 1, 12), (25, 1, 12), (45, 1, 12), (10, 3, 4), (45, 3, 12)])
def test_every_slide_is_in_one_batch_and_there_are_never_too_many(count, size, most):
    ids = [f's{number}' for number in range(count)]
    made = deck_review.batches(ids, size)
    assert [name for batch in made for name in batch] == ids and len(made) == most
    assert max(map(len, made)) - min(map(len, made)) <= 1


@pytest.mark.parametrize('said, name', [
    ('s7', 's7'), ('s7 — notes', 's7'), ('slide s7, item 2', 's7'), ('s7 and s8', None), ('s70', None), ('', None)])
def test_an_answer_is_read_for_the_slide_it_names(said, name):
    assert deck_review._named(said, ['s6', 's7', 's8']) == name


def test_an_editor_asked_for_one_slide_cannot_put_another_in_its_place(monkeypatch):
    """Asked for one slide, a model may send its neighbour too, or call its own by another name."""
    other = kept(of(draft_deck(), 's4'))

    def with_a_neighbour(user):
        return {'slides': [kept(user['slides'][0]), other]}
    after, _ = reviewing(monkeypatch, deck_edit=with_a_neighbour)
    assert after['sections'] == draft_deck()['sections']
    after, _ = reviewing(monkeypatch, deck_edit={'slides': [other]})
    assert after['sections'] == draft_deck()['sections'], 'the neighbour alone is nobody\'s answer'
    mine = {**kept(ROAD), 'heading': 'Choy Yevropaga kemalarda keldi'}

    def by_another_name(user):
        return {'slides': [{**(mine if user['slides'][0]['id'] == 's3' else kept(user['slides'][0])), 'id': 'slide'}]}
    after, _ = reviewing(monkeypatch, deck_edit=by_another_name)
    assert of(after, 's3')['heading'] == mine['heading'] and of(after, 's4') == of(draft_deck(), 's4')


# ---------------------------------------------------------------- what the editors are told


def test_what_a_listener_marks_reaches_the_editor_of_that_slide_alone(monkeypatch):
    marked = [finding('s3', 'repeated', 'Bitta plantatsiya ikkala navni ham bera oladi', 's2'),
              finding('s4 (notes)', 'missing', instead='1773-yil Boston choyxo‘rligi: 342 quti choy dengizga tashlandi'),
              finding('s9', 'repeated', 'yo‘q slayd', 's2'), finding('s2', 'refrain', 'o‘zi haqida', 's2')]
    _, calls = reviewing(monkeypatch, deck_flow={'findings': marked})
    told = {row['id']: row.get('findings', []) for call in calls.named('deck_edit') for row in call['user']['slides']}
    assert 'repeated (told on s2): “Bitta plantatsiya ikkala navni ham bera oladi”' in told['s3']
    assert 'missing → 1773-yil Boston choyxo‘rligi: 342 quti choy dengizga tashlandi' in told['s4']
    assert not any('o‘zi haqida' in said for said in told['s2']), 'what one slide says twice its own editor sees'


def test_no_more_than_three_things_are_missing_and_an_outline_is_faulted_only_as_one(monkeypatch):
    agenda = draft_deck(s2={'layout': 'agenda', 'body': '', 'items': [item(label) for label in ('Bitta buta', 'Dengiz yo‘li', 'Soliq')]})
    marked = [finding('s2', 'repeated', 'Dengiz yo‘li', 's3'), finding('s2', 'outline', 'Soliq', instead='Soliq va kontrabanda'),
              finding('s3', 'outline', 'reja emas'), *(finding('s4', 'missing', instead=f'{number}-narsa') for number in range(5))]
    _, calls = reviewing(monkeypatch, agenda, deck_flow={'findings': marked})
    told = {row['id']: row.get('findings', []) for call in calls.named('deck_edit') for row in call['user']['slides']}
    assert [said for said in told['s2'] if 'outline' in said or 'told on' in said] == ['outline: “Soliq” → Soliq va kontrabanda']
    assert not any('reja emas' in said for said in told['s3'])
    assert [said for said in told['s4'] if said.startswith('missing')] == ['missing → 0-narsa', 'missing → 1-narsa', 'missing → 2-narsa']


def test_what_is_counted_is_told_the_editor_and_what_a_sentence_can_mend_the_proofreader(monkeypatch):
    worn = draft_deck(s3={'body': 'Sababi: choy qimmat bo‘lgan.\nNatijasi: uni faqat boylar ichgan va qulfli qutida saqlagan.\n'
                                  'Ahamiyati: savdo o‘sgan, bandargohlar kengaygan.'})
    _, calls = reviewing(monkeypatch, worn)
    told = next(row for call in calls.named('deck_edit') for row in call['user']['slides'] if row['id'] == 's3')['findings']
    noted = next(row for call in calls.named('deck_proof') for row in call['user']['slides'] if row['id'] == 's3')['noted']
    assert any('lines wear labels' in said for said in told) and any('lines wear labels' in said for said in noted)


# ---------------------------------------------------------------- what an edit may change


ROAD = next(section for section in draft_deck()['sections'] if section['id'] == 's3')
FACTS = {'index': 2, 'total': 6, 'known': '', 'subject': 'general', 'corrected': False, 'room': 60}


def told_of(how):
    """`how` as the review's functions take it: what is known as they read it, what `reviewed` says of a slide in `one`."""
    how = {**how, 'known': deck_review.Given(how['known'])}
    return {**{key: value for key, value in how.items() if key not in deck_review.PLAIN},
            'one': {**deck_review.PLAIN, **{key: value for key, value in how.items() if key in deck_review.PLAIN}}}


def edited(section=ROAD, *, how=None, **changes):
    return deck_review.taken(section, {**kept(section), **changes}, **told_of({**FACTS, **(how or {})}))


def test_an_edit_that_fits_takes_the_draft_s_place_and_keeps_its_layout():
    body = ('Gollandlar 1610-yilda birinchi choy yukini Yaponiyadan Amsterdamga keltirdi.\nLondonda uni 1657-yildan Tomas Garvey '
            'sota boshladi; qirq yil o‘tib choy boji xazinaga yirik daromad berardi.')
    section, codes = edited(heading='Choy Yevropaga dengizdan keldi.', body=body)
    assert codes == [] and section['body'] == body and section['heading'] == 'Choy Yevropaga dengizdan keldi'
    assert section['layout'] == 'paragraph' and section['notes'] == ROAD['notes']
    assert edited(heading='Boshqa sarlavha', how={'fixed': True})[0]['heading'] == ROAD['heading']


@pytest.mark.parametrize('changes, code', [
    ({'body': ''}, 'empty'),
    ({'body': 'Choy Yevropaga kemada keldi.'}, 'length'),
    ({'body': ' '.join(['Choy'] * 160)}, 'layout'),
    ({'body': ROAD['body'].replace('savdogarlar', 'савдогарлар')}, 'script'),
    ({'body': ROAD['body'].replace('1610', 'o‘sha').replace('1657-yildan', 'keyinroq')}, 'numbers'),
    ({'body': ROAD['body'] + ' Aholining 45 foizi choy ichgan.'}, 'claims'),
    ({'body': ROAD['body'] + ' Bu 12-moddada belgilangan.'}, 'claims'),
    ({'body': ROAD['body'] + ' “Choy har kuni ichilishi kerak bo‘lgan dori” deyilgan.'}, 'claims')])
def test_an_edit_that_loses_or_makes_something_up_leaves_the_draft_s_slide(changes, code):
    section, codes = edited(**changes)
    assert codes == [code] and section['body'] == ROAD['body']


def test_a_slide_has_room_for_what_its_seats_can_read_and_is_told_so():
    """An editor filled slides of 34 words to 74, and blind readers gave them five for readability (24 December 2026)."""
    telling, asking = deck_review.PLAIN, {**deck_review.PLAIN, 'practice': True}
    for had, room in ((12, 45), (43, 48), (58, 60), (90, 90)):
        section = slide('a', 'Choy', ' '.join(['choy'] * had), '')
        assert deck_review._room(section, telling) == room and deck_review._room(section, asking) == max(had, 20)
    longer = ROAD['body'] + ' ' + ' '.join(['Uni qulfli qutida saqlashgan.'] * 8)
    assert edited(body=longer)[1] == [] and edited(body=longer, how={'room': 45})[1] == ['length']
    # Eight words more on a slide of tasks that has 25 are no more to read.
    tasks = slide('q', 'Topshiriq', '\n'.join(['Gapni o‘qing va javobni yozing.'] * 5), '', 'bullets')
    for more, code in ((8, []), (14, ['length'])):
        assert edited(tasks, body=tasks['body'] + ' choy' * more, how={'room': 25, 'practice': True})[1] == code


ASKING = slide('q', 'Bo‘sh joyni to‘ldiring', 'Har bir gapga mos so‘zni yozing.\nThis tea is ____ than that one.\nGreen tea is ____ in Japan.\n'
               'Nega ikkinchi gapda boshqa so‘z kerak?', 'Javoblar: stronger, popular. Birinchi gapda ikki choy solishtirilyapti.', 'bullets')


def test_what_asks_goes_on_asking_and_a_task_is_still_named_in_its_headline():
    """Shown what its lesson was to teach, an editor answered the pupils' questions on the slide that asked them."""
    told = 'Bu yerda “stronger” yoziladi.\nThis tea is stronger than that one.\nGreen tea is popular in Japan.\nIkkinchi gapda solishtirish yo‘q.'
    section, codes = edited(ASKING, body=told, how={'subject': 'language'})
    assert codes == ['answered'] and section['body'] == ASKING['body']
    section, codes = edited(ASKING, heading='Sifat darajasi gapga qarab tanlanadi', how={'subject': 'language'})
    assert codes == [] and section['heading'] == ASKING['heading']
    assert edited(ASKING, heading='Mos so‘zni yozing', how={'subject': 'language'})[0]['heading'] == 'Mos so‘zni yozing'
    kept_task, made = corrected(ASKING, change('q', ASKING['heading'], 'Bo‘sh joy mos so‘z bilan to‘ldiriladi'), kind='proof')
    assert made == {'proof': 0} and kept_task['heading'] == ASKING['heading']


def test_a_lesson_s_practice_is_shown_no_plan_and_not_told_that_it_repeats(monkeypatch):
    asking = draft_deck(s4={**ASKING, 'id': 's4'})
    marked = [finding('s4', 'repeated', 'Green tea is ____ in Japan', 's2'), finding('s4', 'unprepared', 'Nega ikkinchi gapda'),
              finding('s3', 'repeated', 'Yaponiyadan birinchi yukni', 's2')]
    _, calls = reviewing(monkeypatch, asking, deck_flow={'findings': marked})
    rows = {row['id']: row for call in calls.named('deck_edit') for row in call['user']['slides']}
    assert rows['s4']['practice'] is True and not {'planned', 'aloud'} & set(rows['s4'])
    assert rows['s4']['words'] == len(ASKING['body'].split())
    assert [said.split(':')[0] for said in rows['s4']['findings'] if 'told on' in said or 'unprepared' in said] == ['unprepared']
    assert any(said.startswith('repeated (told on s2)') for said in rows['s3']['findings'])


def test_a_plan_s_notes_go_with_the_slide_that_was_written_from_them():
    """The writer of a lesson moved its slides on by one, and each editor was given the notes of the next slide."""
    notes = {'s2': ['barg oksidlanadi; ulun yarim yo‘lda to‘xtaydi; ishlov beriladi', 'olma qorayadi'],
             's3': ['gollandlar Yaponiyadan yuk keltirdi; Garvey London do‘konida sota boshladi', 'narxi baland edi'],
             's4': ['soliq pasaydi; kontrabandachilar ishsiz qoldi; qishloq do‘konida arzonlashdi', ''], 's9': ['yo‘q slayd', '']}
    said = {'s2': 'Gollandlar Yaponiyadan yuk keltirdi, Garvey uni London do‘konida sota boshladi.',
            's3': 'Soliq pasaydi, kontrabandachilar ishsiz qoldi, qishloq do‘konida choy arzonlashdi.',
            's4': 'Javobni yozing: bugun choy qayerda o‘sadi?'}
    content = {'title': 'Choy', 'sections': [slide(name, 'Choy', body, '') for name, body in said.items()]}
    assert deck_review._material({'materials': notes}, content) == {'s2': notes['s3'], 's3': notes['s4']}
    as_planned = {'title': 'Choy', 'sections': [slide(name, 'Choy', notes[name][0], '') for name in said]}
    assert deck_review._material({'materials': notes}, as_planned) == {name: notes[name] for name in said}
    assert deck_review._material({}, content) == {}


def test_a_figure_the_deck_or_the_customer_gave_may_be_used_and_one_found_wrong_may_go():
    more = ROAD['body'] + ' Aholining 45 foizi choy ichgan.'
    assert edited(body=more, how={'known': 'So‘rovda 45 foiz chiqqan'})[1] == []
    assert edited(body=more, how={'subject': 'mathematics'})[1] == [], 'a worked example has its own shares'
    gone = ROAD['body'].replace('1610', 'o‘sha').replace('1657-yildan', 'keyinroq')
    assert edited(body=gone, how={'corrected': True})[1] == []


def test_a_slide_and_its_notes_are_judged_apart():
    section, codes = edited(body='', notes=ROAD['notes'].replace('ekan', 'edi'))
    assert codes == ['empty'] and section['body'] == ROAD['body'] and 'yozib qo‘ygan edi' in section['notes']
    section, codes = edited(notes='Qisqa.')
    assert codes == ['notes_length'] and section['notes'] == ROAD['notes']


def test_the_notes_that_answer_a_slide_s_tasks_are_taken_with_it_or_not_at_all():
    """An edited slide was refused and its notes were not: they explained four sentences that stood nowhere."""
    said = {'body': 'Bu yerda “stronger” yoziladi.\nThis tea is stronger than that one.\nGreen tea is popular in Japan.\n'
                    'Ikkinchi gapda solishtirish yo‘q.', 'notes': 'Javoblar: greener, cheaper. Ikki narsa solishtirilgani uchun qiyosiy daraja kerak.'}
    lesson = {'subject': 'language', 'practice': True}
    assert edited(ASKING, **said, how=lesson) == (ASKING, ['answered'])
    assert edited(ASKING, **said, how={'subject': 'language'})[0]['notes'].startswith('Javoblar: greener')
    others = ASKING['body'].replace('Green tea', 'Black tea')
    assert edited(ASKING, body=others, notes='Qisqa.', how=lesson) == (ASKING, ['notes_length'])
    assert edited(ASKING, body=others, how=lesson)[0]['body'] == others


def test_an_edit_that_was_not_taken_goes_back_to_its_editor_once(monkeypatch):
    """One edit in ten was thrown away, most for a few words too many or too few, and the slide its editor had mended
    stayed as the draft had it, often the worst of its deck (24 December 2026)."""
    short, right = 'Choy Yevropaga kemada keldi.', ROAD['body'].replace('birinchi yukni', 'ilk yukni')

    def answer(user, then=right):
        return {'slides': [{**kept(row), 'heading': 'Choyni kemalar olib keldi', 'body': then if row['heading'] != ROAD['heading'] else short}
                           if row['id'] == 's3' else kept(row) for row in user['slides']]}
    after, calls = reviewing(monkeypatch, deck_edit=answer)
    first, again = [call for call in calls.named('deck_edit') if call['user']['slides'][0]['id'] == 's3']
    assert [(call['key'], call['effort']) for call in (first, again)] == [('deck-edit1', 'medium'), ('deck-edit1b', 'low')]
    row, before = again['user']['slides'][0], first['user']['slides'][0]
    assert (row['heading'], row['body'], row['notes']) == ('Choyni kemalar olib keldi', short, ROAD['notes'])
    assert row['findings'] == ['the slide: 4 words: at least 17, from planned and what you know']
    assert row['words'] == before['words'] and 'findings' not in before
    assert again['user']['deck'] == first['user']['deck'] and again['instructions'] == f"{first['instructions']}\n{deck_review.AGAIN}"
    assert 0 < again['seconds'] <= deck_review.EDIT_SECONDS
    assert of(after, 's3')['body'] == right and of(after, 's3')['heading'] == 'Choyni kemalar olib keldi'
    # Once, and only while the round has time for it.
    after, calls = reviewing(monkeypatch, deck_edit=functools.partial(answer, then=short))
    assert len(calls.named('deck_edit')) == 5 and of(after, 's3')['body'] == ROAD['body'] and of(after, 's3')['heading'] == ROAD['heading']
    monkeypatch.setattr(deck_review, 'EDIT_SECONDS', deck_review.LEAST_SECONDS - 1)
    after, calls = reviewing(monkeypatch, deck_edit=answer)
    assert len(calls.named('deck_edit')) == 4 and of(after, 's3')['body'] == ROAD['body']


def test_of_two_edits_the_one_whose_slide_can_be_used_is_taken(monkeypatch):
    """The second keeps the words on the slide and shortens its notes too far: the slide weighs more."""
    right = ROAD['body'].replace('birinchi yukni', 'ilk yukni')

    def answer(user):
        return {'slides': [{**kept(row), **({'body': right, 'notes': 'Qisqa.'} if row['body'] != ROAD['body'] else {'body': 'Kemada keldi.'})}
                           if row['id'] == 's3' else kept(row) for row in user['slides']]}
    after, calls = reviewing(monkeypatch, deck_edit=answer)
    assert len(calls.named('deck_edit')) == 5 and (of(after, 's3')['body'], of(after, 's3')['notes']) == (right, ROAD['notes'])


def test_the_one_slide_of_a_talk_holds_what_it_asks_and_the_answer(monkeypatch):
    """A case told on one slide ended on the question it was made to answer (24 December 2026)."""
    asked = ' Xazina nega kam pul yo‘qotdi?'
    alone = {'title': 'Choy', 'sections': [{**of(draft_deck(), 's4'), 'id': 's1', 'body': of(draft_deck(), 's4')['body'] + asked}]}
    after, calls = reviewing(monkeypatch, alone, data=new_deck(1), planned=None, deck_edit=lambda user: {'slides': [
        {**kept(row), 'body': row['body'].replace(asked, ' Xaridor ko‘paygani uchun xazina kam yo‘qotdi.')} for row in user['slides']]})
    assert calls.named('deck_edit')[0]['user']['slides'][0]['holds'] == deck_review.WHOLE
    assert after['sections'][0]['body'].endswith('xazina kam yo‘qotdi.'), 'nobody puts its question back'
    _, calls = reviewing(monkeypatch)
    assert not any('holds' in row for call in calls.named('deck_edit') for row in call['user']['slides'])


def test_the_answers_in_a_lesson_s_notes_are_not_told_as_a_repeat_of_its_questions(monkeypatch):
    """An answer has the words of what it answers: counted as what the slide shows, two answer keys of a lesson were struck
    from its notes (24 December 2026)."""
    tasks = '“She ____ at school yesterday” gapiga was yozing.\n“They ____ at home yesterday” gapiga were yozing.\nQaysi gapda ega ko‘plikda?'
    answers = '“She was at school yesterday” gapiga was yozing. “They were at home yesterday” gapiga were yozing.'

    def noted(section, said):
        _, calls = reviewing(monkeypatch, draft_deck(s4={**section, 'id': 's4'}))
        return [any(said in one for one in row.get(key) or ()) for name, key in (('deck_edit', 'findings'), ('deck_proof', 'noted'))
                for call in calls.named(name) for row in call['user']['slides'] if row['id'] == 's4']
    told = 'the notes say what the slide shows'
    assert noted({'layout': 'bullets', 'heading': 'Bo‘sh joyga kerakli shaklni yozing', 'body': tasks, 'notes': answers}, told) == [False, False]
    assert noted({'layout': 'paragraph', 'heading': 'Was birlikdagi ega bilan keladi', 'body': answers, 'notes': answers}, told) == [True, True]
    assert 'answer what the slide asks' in deck_review.PROOF


def test_a_lesson_s_sentences_are_no_quotations():
    said = ROAD['body'] + ' Odamlar uni “barcha dardga davo bo‘ladigan ichimlik” deyishgan.'
    assert edited(body=said)[1] == ['claims']
    assert edited(body=ROAD['body'] + ' Unda was turadi: “She was at school yesterday”.', how={'subject': 'language'})[1] == []
    # What the speaker says to the listeners is nobody's, whatever the deck is on.
    assert edited(body=ROAD['body'] + ' “She was at school yesterday” deymiz.')[1] == []
    # But a sentence somebody is named as having said is a quotation in any deck.
    said = ROAD['body'] + ' Navoiy yozadi: “Til — millatning ko‘zgusi, uni asrang”.'
    assert edited(body=said, how={'subject': 'language'})[1] == ['claims']
    assert edited(body=said, how={'subject': 'language', 'known': said})[1] == []


# ---------------------------------------------------------------- what a correction may change


def corrected(section, *changes, kind='facts', **how):
    return deck_review.mended(section, {kind: list(changes)}, **told_of({'index': 2, 'total': 6, 'known': '', 'subject': 'general',
                                                                         **how}))


TABLE = slide('t', 'Ko‘k va qora choy bir bargdan', '', 'Kesilgan olma ham shunday qorayadi.', 'comparison',
              [item('Ishlov', 'qizdiriladi', 'so‘litiladi'), item('Rangi', 'yashil', 'qora')], ['', 'Ko‘k choy', 'Qora choy'])


NAMED = slide('q', 'Uyga vazifa', 'Vazifa: uchta misol yozing.\nMuddat: ertaga topshiring.', 'Daftarga yoziladi, ertaga birga o‘qiymiz.', 'bullets')
FORM = {**ROAD, 'body': ROAD['body'] + '\nBizning do‘konda bir haftada ____ quti sotiladi.'}
TERM = slide('d', 'Fotosintezda shakar hosil bo‘ladi', 'Barg yorug‘likda karbonat angidrid va suvdan shakar yig‘adi.',
             'Kechasi bu jarayon to‘xtaydi.', 'definition', [item('Fotosintez', 'yorug‘lik energiyasi bilan shakar hosil qilish')])


COLUMNS = slide('c', 'Ko‘k va qora choy bir bargdan', '', 'Kesilgan olma ham shunday qorayadi.', 'two_column',
                [item('Ko‘k choy', 'Barg qizdiriladi, shuning uchun u yashilligicha qoladi va achimaydi.'),
                 item('Qora choy', 'Barg so‘litiladi, eziladi va havoda qorayguncha qoldiriladi.')])


@pytest.mark.parametrize('section, changes, how, why', [
    (ROAD, {'body': ''}, {}, 'the slide: nothing stands there'),
    # Told only that each item has its fields, an editor put the text where no such slide draws it a second time.
    (COLUMNS, {'items': [{**one, 'value': one['text'], 'text': ''} for one in COLUMNS['items']]}, {},
     'as many as the draft has (2 items), each with its label and text'),
    (ROAD, {'body': 'Choy Yevropaga kemada keldi.'}, {}, 'the slide: 4 words: at least '),
    (ROAD, {'body': ' '.join(['choy'] * 70)}, {'room': 45}, 'the slide: 70 words: at most 45'),
    (ROAD, {'body': ' '.join(['Choy'] * 160)}, {}, 'the slide: 1 lines, 160 words do not fit its layout (paragraph): as many as the draft has (2 lines, 26 words)'),
    (TABLE, {'items': TABLE['items'][:1]}, {}, 'the slide: 1 items do not fit its layout (comparison): as many as the draft has (2 items)'),
    (ROAD, {'body': ROAD['body'].replace('savdogarlar', 'савдогарлар')}, {}, 'not Uzbek in Latin letters: “савдогарлар”'),
    (ROAD, {'body': ROAD['body'].replace('1610', 'o‘sha').replace('1657-yildan', 'keyinroq')}, {}, 'numbers nobody found wrong are gone: 1610, 1657'),
    (ROAD, {'body': ROAD['body'] + ' Aholining 45 foizi choy ichgan.'}, {}, 'the slide: a percentage, an article of a law or a quotation'),
    (ROAD, {'body': ROAD['body'].replace('1610', '1611')}, {'theirs_said': '1610-yilda'}, 'a figure the customer gave is gone: 1610'),
    (FORM, {'body': ROAD['body']}, {}, '____ is gone'),
    (TERM, {'items': [item('Fotosintez', 'yorug‘lik energiyasi bilan karbonat angidrid va suvdan shakar hosil qilish, ' + ', '.join(['bargda'] * 28))]},
     {'room': 90}, 'words are cut off when it is drawn'),
    (ASKING, {'body': 'Birinchi gapda ikki choy solishtirilgani uchun stronger turadi.\nIkkinchi gapda solishtirish yo‘q.\nShuning uchun u yerda popular so‘zi kerak bo‘lgan.'},
     {'subject': 'language'}, 'the questions and tasks stay on the slide'),
    (NAMED, {'body': 'Uchta misol yozing.\nErtaga daftarni topshiring.'}, {'practice': True}, 'are gone: “muddat”, “vazifa”'),
    (ASKING, {'body': ASKING['body'].replace('so‘zni yozing', 'so‘zni toping va daftaringizga chiroyli qilib ko‘chirib yozing, keyin sherigingizga ko‘rsating')},
     {'lesson': True}, 'pupils read at most 90'),
    (ROAD, {'notes': 'Qisqa.'}, {}, 'the notes: 1 words: 45 to 75'),
    (ROAD, {'notes': ROAD['notes'] + ' Бу қиммат эди.'}, {}, 'the notes: not Uzbek in Latin letters: “Бу қиммат эди.”')])
def test_an_editor_is_told_why_their_slide_was_not_taken(section, changes, how, why):
    how = dict(how)
    known = deck_review.Given(how.get('theirs_said', ''), how.pop('theirs_said', ''))
    said, one = {**kept(section), **changes}, {**deck_review.PLAIN, **{key: how.pop(key) for key in list(how) if key in deck_review.PLAIN}}
    _, codes = deck_review.taken(section, said, one=one, **{**FACTS, **how, 'known': known})
    told = deck_review._why(section, deck_review._new_slide(section, said, fixed=False), codes, known=known, room=how.get('room', 60))
    assert len(told) == len(codes) == 1 and why in told[0]


def test_an_opening_question_put_back_and_a_formula_on_its_own_line_lose_no_edit():
    """The opening slide's good edit left its question out; put back on a line of its own it made a third paragraph, which the
    layout has no place for, and the whole edit was thrown away."""
    first = {**ROAD, 'layout': 'image_text', 'image_query': 'tea', 'body': ROAD['body'] + ' Narxi nega tushdi?'}
    better = 'Gollandlar birinchi choyni 1610-yilda Yaponiyadan Amsterdamga keltirgan.\nLondonda uni 1657-yildan Tomas Garvey qahvaxonasida sotishgan, narxi oltindan qimmat edi.'
    section, codes = edited(first, body=better, how={'holds': 'ending on the question the deck answers'})
    assert codes == [] and section['body'].endswith('qimmat edi. Narxi nega tushdi?') and section['body'].count('\n') == 1
    formula = 'Gollandlar 1610-yilda keltirgan choyning talabi narxiga bog‘liq edi.\nQd = 1657 − 2P\nNarx oshsa, Londonda sotilgan choy miqdori kamayadi.'
    section, codes = edited({**ROAD, 'layout': 'image_text', 'image_query': 'tea'}, body=formula)
    assert codes == [] and section['body'].split('\n')[1] == 'Qd = 1657 − 2P. Narx oshsa, Londonda sotilgan choy miqdori kamayadi.'
    section, codes = edited({**ROAD, 'layout': 'image_text', 'image_query': 'tea'}, body=formula.replace('2P\n', '2P\nQs = 1610 + P;\nP = 15\n'))
    assert codes == [] and section['body'].split('\n')[1].startswith('Qd = 1657 − 2P. Qs = 1610 + P; P = 15. Narx oshsa')


def test_the_cells_of_a_lesson_s_table_are_no_line_too_long_for_its_pupils():
    """A row of three cells came to 95 characters together, and the table stayed as it was drafted."""
    said = [item('he', 'Was he at school? — U maktabda edimi?', 'Yes, he was at school. — Ha, u maktabda edi.'), item('they', 'Were they late?', 'No, they were not.')]
    table = slide('t', 'Savolda feʼl oldinga chiqadi', '', '', 'table', [item('he', 'Was he late?', 'Yes, he was.'), item('they', 'Were they late?', 'No.')], ['Ega', 'Savol', 'Javob'])
    section, codes = edited(table, items=said, how={'lesson': True, 'subject': 'language'})
    assert codes == [] and section['items'] == said
    long = 'Gollandlar 1610-yilda birinchi choy yukini Yaponiyadan Amsterdamga keltirdi, Londonda esa uni 1657-yildan Tomas Garvey sotgan.'
    listed = {**ROAD, 'layout': 'bullets', 'body': 'Choyni 1610-yilda gollandlar keltirgan.\nLondonda uni 1657-yildan Garvey sotgan.\nNarxi juda baland edi.'}
    assert edited(listed, body=f'{long}\nNarxi juda baland edi.\nUni boylar ichgan.', how={'lesson': True})[1] == ['lines']


def test_notes_that_no_longer_read_the_slide_s_figures_out_are_taken():
    """“20, 25 and 70” stood on the slide and in its notes, and the notes that explained them instead were thrown away."""
    reads = {**ROAD, 'notes': 'Gollandlar 1610-yilda keltirgan. Garvey 1657-yilda sota boshlagan. ' + ROAD['notes']}
    better = 'Kemalar yo‘lda olti oygacha suzgan va barglar namdan qorayib qolardi, shuning uchun qalayli sandiq o‘ylab topilgan. ' + ROAD['notes']
    section, codes = edited(reads, notes=better)
    assert codes == [] and section['notes'] == better
    lost = {**reads, 'notes': reads['notes'].replace('1610', '1611').replace('1657', '1658') + ' 1659-yilda narx tushgan.'}
    assert edited(lost, notes=better)[1] == ['notes_numbers'], 'no other place has those'


def test_a_comparison_given_a_word_over_its_rows_keeps_its_two_sides_and_a_bar_in_a_cell_is_no_wall():
    """“Mezon” stood over the values of green tea and “Ko‘k choy” over black tea's; and the row “|x| = 0” fell into five."""
    for corner in ('Mezon', '—'):
        section, _ = edited(TABLE, columns=[corner, 'Ko‘k choy', 'Qora choy'], items=TABLE['items'])
        assert [column for column in section['columns'] if column] == ['Ko‘k choy', 'Qora choy']
    row = slide('t', 'Modul', '', 'Izoh.', 'table', [item('|x| = 0', 'x = 1', 'bitta ildiz'), item('|x| = 5', 'x = ±5', 'ikki ildiz')], ['Tenglama', 'Yechim', 'Soni'])
    section, made = corrected(row, change('t', '|x| = 0 | x = 1 | bitta ildiz', '|x| = 0 | x = 0 | bitta ildiz'))
    assert made == {'facts': 1} and section['items'][0] == item('|x| = 0', 'x = 0', 'bitta ildiz')


def test_a_struck_line_takes_its_number_with_it():
    listed = {**ROAD, 'layout': 'bullets', 'body': '1. Gollandlar 1610-yilda choyni Yaponiyadan Amsterdamga olib keldi.\n2. Bu holat juda muhim ahamiyatga ega.\n'
              '3. Londonda uni 1657-yildan Tomas Garvey qahvaxonasida sotishgan, narxi baland edi.\n4. Keyin bojxona daromadining bir qismi shundan tushgan va u ortib borgan.'}
    section, made = corrected(listed, change('s3', 'Bu holat juda muhim ahamiyatga ega.', ''), kind='proof')
    assert made == {'proof': 1} and [line[:2] for line in section['body'].split('\n')] == ['1.', '3.', '4.']


def test_the_answer_of_a_sum_stays_when_the_sentence_after_it_goes():
    """“… teng: Q = 60. Bu bozor muvozanatini ko‘rsatadi.” came to “… teng: Q =”."""
    for field in ('body', 'notes'):
        sums = {**ROAD, field: f'{ROAD[field]}\nTalab va taklif teng: Q = 60. Bu bozor muvozanatini ko‘rsatadi.'}
        section, made = corrected(sums, change('s3', 'Bu bozor muvozanatini ko‘rsatadi.', ''), kind='proof')
        assert made == {'proof': 1} and section[field].endswith('teng: Q = 60.')


def test_a_sentence_goes_though_the_one_before_it_was_put_right_first():
    """The century was put right, and the false sentence after it stayed on the finished slide."""
    false = {**ROAD, 'body': f"Gollandlar choyni 1601-yilda keltirdi. Choyni Yevropaga Kolumb olib kelgan. {ROAD['body']}"}
    changes = [change('s3', 'Gollandlar choyni 1601-yilda keltirdi.', 'Gollandlar choyni 1610-yilda keltirdi.'),
               change('s3', 'Choyni Yevropaga Kolumb olib kelgan.', '')]
    for order in (changes, changes[::-1]):
        section, made = corrected(false, *order)
        assert made == {'facts': 2} and section['body'] == f"Gollandlar choyni 1610-yilda keltirdi. {ROAD['body']}"
    # The number a corrected sentence is held by is no number of the slide's.
    zero = {**ROAD, 'body': f"Gollandlar choyni 1601-yilda keltirdi. {ROAD['body']}", 'layout': 'bullets', 'items': []}
    zero['body'] += '\n0'
    section, made = corrected(zero, changes[0], change('s3', '0', '1'))
    assert made == {'facts': 2} and section['body'].startswith('Gollandlar choyni 1610-yilda') and section['body'].endswith('\n1')


def test_notes_lose_a_sentence_that_repeats_the_slide_while_they_say_enough():
    says = 'Kemalar yo‘lda olti oy suzgan, barglar qalayli sandiqda saqlangan va har bandargohda qayta quritilgan, chunki nam tegsa mog‘orlaydi. '
    again = 'Choyni Amsterdamga gollandiyalik savdogarlar kemada olib kelgan ekan.'
    for more, goes in (('Garvey ularni sotuvga qo‘yganda bir funt choy hunarmandning uch haftalik maoshiga teng turgan.', True), ('Bu qimmat edi.', False)):
        notes = f'{says}{again} {more}'
        section, made = corrected({**ROAD, 'notes': notes}, change('s3', again, ''), kind='proof')
        assert made == {'proof': int(goes)} and section['notes'] == (f'{says}{more}' if goes else notes)


@pytest.mark.parametrize('was, now, kind', [
    ('Qosimbek Andijon qo‘shin beklaridan edi', 'Qosimbek Andijon qo‘shinining beklaridan edi', 'proof'),
    ('Amir Temur 1370-yilda Buxoroda taxtga chiqdi', 'Amir Temur 1370-yilda Chig‘atoy ulusining taxtiga chiqdi', 'facts')])
def test_a_headline_with_an_owner_in_it_is_put_right_as_long_as_it_claims_something(was, now, kind):
    section, made = corrected({**ROAD, 'heading': was}, change('s3', was, now), kind=kind)
    assert made == {kind: 1} and section['heading'] == now


def test_a_sentence_is_put_right_where_it_stands():
    section, made = corrected(ROAD, change('s3', 'Gollandiyalik savdogarlar 1610-yilda Yaponiyadan birinchi yukni Amsterdamga olib keldi.',
                                           'Gollandiyalik savdogarlar 1610-yilda Yaponiya va Xitoydan birinchi yukni Amsterdamga olib keldi.'))
    assert made == {'facts': 1} and section['body'].startswith('Gollandiyalik savdogarlar 1610-yilda Yaponiya va Xitoydan')
    assert section['body'].count('\n') == 1 and section['notes'] == ROAD['notes']
    note, made = corrected(ROAD, change('s3', 'Garvey peshtaxtasiga choyning o‘n to‘rtta foydasini yozib qo‘ygan ekan.',
                                        'Garvey e’lonida choyning o‘n to‘rtta foydasini sanagan ekan'))
    assert note['notes'].startswith('Garvey e’lonida choyning o‘n to‘rtta foydasini sanagan ekan. Bir funti')


def test_two_cells_told_to_change_places_do_and_a_row_is_one_piece():
    swapped, made = corrected({**TABLE, 'layout': 'bullets'}, change('t', 'yashil', 'qora'), change('t', 'qora', 'yashil'))
    assert made == {'facts': 2} and swapped['items'][1] == item('Rangi', 'qora', 'yashil')
    row, made = corrected(TABLE, change('t', 'Rangi | yashil | qora', 'Rangi | yashil | qoramtir'))
    assert made == {'facts': 1} and row['items'][1] == item('Rangi', 'yashil', 'qoramtir'), 'a row is quoted as it is drawn'
    for broken in ('Rangi qoramtir', 'Rangi | yashil', 'Rangi | yashil |'):
        assert corrected(TABLE, change('t', 'Rangi | yashil | qora', broken)) == (TABLE, {'facts': 0})


@pytest.mark.parametrize('sentence, new, why', [
    ('Bunday gap yo‘q edi.', 'Boshqa gap.', 'a sentence that does not stand on the slide'),
    ('', 'Choy haqida.', 'nothing at all'), ('.', '!', 'a mark that could be any'), ('…', 'Choy.', 'a mark that stands nowhere'),
    ('sota', 'xarid', 'part of a word'),
    ('Choy Yevropaga dengiz orqali yetib bordi', '', 'a headline cannot go'),
    ('Choy Yevropaga dengiz orqali yetib bordi', 'Choyning Yevropaga yo‘li', 'a claim does not become a label'),
    ('Garvey peshtaxtasiga choyning o‘n to‘rtta foydasini yozib qo‘ygan ekan.', 'Aholining 45 foizi buni o‘qigan ekan.', 'a share made up'),
    ('Garvey peshtaxtasiga choyning o‘n to‘rtta foydasini yozib qo‘ygan ekan.', 'Гарвей буни ёзиб қўйган экан.', 'another alphabet'),
    ('Garvey peshtaxtasiga choyning o‘n to‘rtta foydasini yozib qo‘ygan ekan.', 'Yozgan.', 'most of the sentence lost')])
def test_a_correction_that_does_not_fit_changes_nothing(sentence, new, why):
    section, made = corrected(ROAD, change('s3', sentence, new))
    assert (section, made) == (ROAD, {'facts': 0}), why


def test_a_slide_without_a_headline_is_put_right_as_any():
    bare = {**ROAD, 'heading': ''}
    assert corrected(bare, change('s3', '.', '!')) == (bare, {'facts': 0})
    assert corrected(bare, change('s3', '...', 'Choy')) == (bare, {'facts': 0})


def test_a_fixed_headline_stays_and_a_free_one_may_be_put_right():
    right = change('s3', ROAD['heading'], 'Choy Yevropaga Osiyodan dengiz orqali yetib bordi')
    assert corrected(ROAD, right)[0]['heading'] == right['corrected']
    assert corrected(ROAD, right, fixed=True)[0]['heading'] == ROAD['heading']
    ends = of(draft_deck(), 's5')
    assert corrected(ends, change('s5', ends['heading'], 'Choyning taʼmini ishlov, narxini yo‘l belgilagan'))[1] == {'facts': 0}


def test_a_question_is_not_put_right_by_its_answer():
    asks = {**ROAD, 'body': 'Qaysi choy fermentlanadi?\nNega ko‘k choy yashil qoladi?', 'layout': 'bullets'}
    assert corrected(asks, change('s3', 'Qaysi choy fermentlanadi?', 'Qora choy fermentlanadi.'))[1] == {'facts': 0}
    assert corrected(asks, change('s3', 'Qaysi choy fermentlanadi?', 'Qaysi choy to‘liq fermentlanadi?'))[1] == {'facts': 1}


def test_a_proofreader_mends_how_a_thing_is_said_never_what():
    was = 'Gollandiyalik savdogarlar 1610-yilda Yaponiyadan birinchi yukni Amsterdamga olib keldi.'
    assert corrected(ROAD, change('s3', was, was.replace('1610', '1609')), kind='proof')[1] == {'proof': 0}
    assert corrected(ROAD, change('s3', was, was.replace('olib keldi', 'keltirdi')), kind='proof')[1] == {'proof': 1}
    said = {**ROAD, 'notes': 'Garvey “choy hamma dardga davo” deb yozgan edi, xaridorlar esa bunga ishongan.'}
    assert corrected(said, change('s3', said['notes'], 'Garvey choyni maqtab yozgan edi, xaridorlar esa bunga ishongan.'),
                     kind='proof')[1] == {'proof': 0}


def test_a_sentence_goes_only_while_enough_is_left_to_say():
    last = 'Xaridorlar avval hidlab ko‘rib, keyin bir necha choy qoshiq olishgan.'
    first = 'Kemalar yo‘lda olti oydan ortiq suzgani uchun barglar qalay bilan qoplangan sandiqlarda tashilgan. '
    section, made = corrected({**ROAD, 'notes': first + ROAD['notes']}, change('s3', last, ''))
    assert made == {'facts': 1} and section['notes'].endswith('saqlashgan.') and section['notes'].startswith(first)
    one, made = corrected(ROAD, change('s3', last, ''))
    assert made == {'facts': 0} and one['notes'].endswith(last), 'twenty words are too few to say over a slide'


def test_what_the_notes_say_again_is_struck_from_them_and_stays_on_the_slide():
    """The first line of a thesis's slide went with the sentence its notes repeated (25 December 2026)."""
    said, talk = 'Bir funti hunarmandning ikki oylik maoshiga teng edi.', ROAD['notes'] + ' Kemalar yo‘lda olti oydan ortiq suzgan.'
    shown = ROAD['body'] + ' Choy qulfli qutida saqlangan, kalitini uy bekasi o‘zida olib yurgan, qutini esa mehmon oldidagina ochgan.'
    twice = {**ROAD, 'body': f'{said} {shown}', 'notes': f'{said} {talk}'}
    strike = change('s3', said, '')
    for limited in (False, True):
        assert corrected(twice, strike, kind='proof', limited=limited) == ({**twice, 'notes': talk}, {'proof': 1})
    # What is not true goes from both.
    assert corrected(twice, strike) == ({**ROAD, 'body': shown, 'notes': talk}, {'facts': 1})
    # Said in one place alone it goes too, but not in a deck of the customer's own facts, nor where they typed it.
    for field in ('body', 'notes'):
        once = {**twice, **{'body': shown, 'notes': talk}, field: twice[field]}
        assert corrected(once, strike, kind='proof') == ({**ROAD, 'body': shown, 'notes': talk}, {'proof': 1})
        assert corrected(once, strike, kind='proof', limited=True) == (once, {'proof': 0})
        assert corrected(once, strike, kind='proof', own=deck_checks.held(said)) == (once, {'proof': 0})
    # What says that nothing was given is no fact of theirs.
    for lacking, struck in (('Ishda qo‘llangan metodlar haqida maʼlumot berilmagan.', 1), ('Omborda tovarlar haqida tezkor maʼlumot yo‘q.', 0),
                            ('Metodlar taqdim etilgan maʼlumotlarda ko‘rsatilmagan.', 1), ('Berilgan maʼlumotlarda metodlarga ko‘rsatma yo‘q.', 1)):
        noted = {**ROAD, 'notes': f'{lacking} {talk}'}
        assert corrected(noted, change('s3', lacking, ''), kind='proof', limited=True)[1] == {'proof': struck}, lacking
    # A card shows it as well as the body does.
    card = {**ROAD, 'items': [item('Narxi', said)], 'layout': 'cards', 'body': '', 'notes': f'{said} {talk}'}
    assert corrected(card, strike, kind='proof', limited=True)[1] == {'proof': 1}


def test_a_sentence_the_next_one_takes_up_is_struck_only_after_it():
    """“Ular …” was left standing after a sentence on somebody else."""
    who, they = 'Kontrabandachilar qayiqlarini kunduzi qirg‘oqdagi qamishzorga yashirgan.', 'Ular yukni faqat tunda tushirgan.'
    noted, few = {**ROAD, 'notes': f"{who} {they} {ROAD['notes']}"}, ROAD['notes'].partition(' Xaridorlar')[0]
    goes, too = change('s3', who, ''), change('s3', they, '')
    assert corrected(noted, goes, kind='proof') == (noted, {'proof': 0})
    for both in ((goes, too), (too, goes)):
        section, made = corrected({**ROAD, 'notes': f"{ROAD['notes']} {who} {they}"}, *both, kind='proof')
        assert made == {'proof': 2} and section['notes'] == ROAD['notes']
        section, made = corrected({**ROAD, 'notes': f'{few} {who} {they}'}, *both, kind='proof')
        assert made == {'proof': 1} and section['notes'] == f'{few} {who}', 'the last goes first, and too little is left without both'
    # So does it when the sentence after it is itself put right in the same reading: “U davlatning …” opened the notes.
    section, made = corrected(noted, goes, change('s3', they, 'Ular yukni faqat kechasi tushirgan.'), kind='proof')
    assert made == {'proof': 1} and section['notes'].startswith(f'{who} Ular yukni faqat kechasi tushirgan.')
    # What is not true goes whatever stands after it, and a name that opens like a pronoun takes nothing up.
    assert corrected(noted, goes)[1] == {'facts': 1}
    for after, struck in (('Buda rohiblari choyni ibodat oldidan ichgan.', 1), ('Umar ham choy sotgan.', 1), ('Bundan boylar xursand edi.', 0),
                          ('Shuning uchun narx oshgan.', 0), ('Natijada narx oshgan.', 0),
                          # "Qo‘qonda esa …" opened the notes once what it was set against was gone.
                          ('Shaharda esa choy ochiq sotilgan.', 0), ('Katta port shaharlarida esa choy ochiq sotilgan.', 0),
                          ('Choy ochiq sotilgan joylarda bojxona ishlagan, narx esa oshgan.', 1)):
        section, made = corrected({**ROAD, 'notes': f"{who} {after} {ROAD['notes']}"}, goes, kind='proof')
        assert made == {'proof': struck}, after


def test_how_neighbouring_sentences_end_is_for_their_editor_not_for_the_proofreader(monkeypatch):
    """Shown the count, it gave right sentences another tense one by one: “chekindi” came to “chekingan”."""
    alike = 'Kema bandargohga kirib keldi. Hammollar yukni qirg‘oqqa tushirdi. Savdogar sandiqni ochdi. Garvey choyni do‘konga oldi. Narx shu kuni oshdi. '
    _, calls = reviewing(monkeypatch, draft_deck(s3={'notes': alike + ROAD['notes']}))
    told = {call['name']: row for call in calls if call['name'] in ('deck_edit', 'deck_proof') for row in call['user']['slides'] if row['id'] == 's3'}
    assert any('of the notes in a row end on' in said for said in told['deck_edit']['findings'])
    assert not any('in a row' in said for said in told['deck_proof'].get('noted', ()))
    assert all(deck_review.BY_ITS_RULES in call['instructions'] for call in calls.named('deck_proof'))


def test_a_sentence_both_correct_is_the_fact_check_s(monkeypatch):
    was = 'Bir funti hunarmandning ikki oylik maoshiga teng bo‘lgani uchun uni qulfli qutida saqlashgan.'
    facts, proof = was.replace('ikki oylik', 'bir necha haftalik'), was.replace('saqlashgan', 'saqlashar edi')
    after, _ = reviewing(monkeypatch, deck_facts={'recalled': [], 'changes': [change('s3', was, facts)]},
                         deck_proof={'changes': [change('s3', was, proof)]})
    assert facts in of(after, 's3')['notes'] and 'saqlashar edi' not in of(after, 's3')['notes']


def test_a_fact_called_unsupported_that_was_looked_up_stays(monkeypatch):
    said = 'Britaniyada 1784-yilda choy solig‘i 119 foizdan 12,5 foizga tushirildi.'
    doubt = {'recalled': [], 'changes': [change('s4', said, 'Britaniyada choy solig‘i keskin tushirildi.', 'unsupported')]}
    fact = {'fact': PLAN['facts']['s4'][0]['fact'], 'source_url': 'https://tea.example/act', 'source_title': 'Act', 'quote': '',
            'read_on': '2026-12-24'}
    after, _ = reviewing(monkeypatch, data=new_deck(research=[fact]), deck_facts=doubt)
    assert said in of(after, 's4')['body']
    after, _ = reviewing(monkeypatch, deck_facts=doubt)
    assert 'choy solig‘i keskin tushirildi.' in of(after, 's4')['body'], 'with nothing to stand on the doubt is heard'
    # That its numbers were looked up does not make a sentence right that is wrong in something else.
    wrong = {'recalled': [], 'changes': [change('s4', said, said.replace('tushirildi', 'tushirilgan, bekor qilinmagan'), 'wrong')]}
    after, _ = reviewing(monkeypatch, data=new_deck(research=[fact]), deck_facts=wrong)
    assert 'tushirilgan, bekor qilinmagan.' in of(after, 's4')['body']


# ---------------------------------------------------------------- whatever happens, there is a deck


@pytest.mark.parametrize('failing', ['deck_flow', 'deck_edit', 'deck_facts', 'deck_proof'])
@pytest.mark.parametrize('how', ['raises', 'nonsense', 'other slides'])
def test_a_call_that_fails_or_answers_nonsense_leaves_the_words_as_they_were(monkeypatch, failing, how):
    others = {'deck_flow': {'findings': [finding('zz', 'repeated', 'x', 'yy')]}, 'deck_edit': {'slides': [kept(of(draft_deck(), 's1'))]},
              'deck_facts': {'recalled': [], 'changes': [change('s99', 'x', 'y')]}, 'deck_proof': {'changes': [change('s99', 'x', 'y')]}}

    def answer(user):
        if how == 'raises':
            raise OSError('no answer')
        return {} if how == 'nonsense' else others[failing]
    content = draft_deck()
    after, _ = reviewing(monkeypatch, content, **{failing: answer})
    assert after['sections'] == content['sections']


def test_a_judge_without_an_answer_is_asked_once_more_of_the_deck_s_own_model_and_to_think_less(monkeypatch):
    def cut_off(user):
        raise ValueError('cut off')
    _, calls = reviewing(monkeypatch, config={**OPENAI, 'expert_model': 'gpt-strong'}, deck_facts=cut_off, deck_edit=cut_off)
    assert [(call['key'], call['model'], call['effort']) for call in calls.named('deck_facts')] == [
        ('deck-facts0', 'gpt-strong', 'low'), ('deck-facts0-again', CONFIG['model'], 'low')]
    assert [(call['key'], call['effort']) for call in calls.named('deck_edit')][:2] == [('deck-edit0', 'medium'), ('deck-edit0-again', 'low')]


def test_a_job_with_little_time_left_delivers_what_is_done(monkeypatch):
    content = draft_deck()
    after, calls = reviewing(monkeypatch, content, deadline=time.monotonic() + deck_review.LEFT_SECONDS)
    assert calls == [] and after['sections'] == content['sections']


def test_anything_unforeseen_leaves_the_deck_and_nothing_of_it_in_the_log(monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError('Choy yo‘li haqida ' + ROAD['body'])
    monkeypatch.setattr(deck_checks, 'read', broken)
    with caplog.at_level(logging.INFO):
        after, _ = reviewing(monkeypatch)
    assert of(after, 's3')['body'] == ROAD['body']
    assert 'RuntimeError' in caplog.text and 'Garvey' not in caplog.text and 'Choy' not in caplog.text


def test_the_log_counts_and_never_quotes(monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        reviewing(monkeypatch, deck_flow={'findings': [finding('s3', 'repeated', 'Garvey peshtaxtasiga', 's2')]},
                  deck_proof={'changes': [change('s3', 'Garvey peshtaxtasiga choyning o‘n to‘rtta foydasini yozib qo‘ygan ekan.', '')]})
    assert 'deck edit: 1 findings, 4 of 4 slides edited' in caplog.text
    assert 'Garvey' not in caplog.text and 'choy' not in caplog.text.lower()


# ---------------------------------------------------------------- how a finished deck is set


def test_a_deck_has_one_apostrophe_and_one_kind_of_quotation_marks(monkeypatch):
    content = draft_deck(s3={'notes': ROAD['notes'] + ' Uni «xitoy giyohi» deyishgan, Garvey ta\'mini maqtagan.'},
                         s6={'body': 'Eʼtiboringiz uchun rahmat!'})
    after, _ = reviewing(monkeypatch, content)
    note = of(after, 's3')['notes']
    assert '“xitoy giyohi”' in note and 'taʼmini' in note
    assert of(after, 's6')['body'] == '', 'a thank-you says it once'


# ---------------------------------------------------------------- a slide is read as it is drawn


def test_a_table_is_shown_as_it_is_drawn_and_put_right_in_the_same_cells(monkeypatch):
    """Read label, value, text under a header of label, text, value, every right row was "corrected" into its neighbour's
    column, and the sides of a comparison changed places on the slide (December 2026)."""
    tenses = slide('s4', 'Fe’l egaga qarab tanlanadi', '', 'Misolni sinf bilan o‘qiymiz.', 'table',
                   [item('I, he, she, it', 'was', 'I was at home.'), item('you, we, they', 'were', '')], ['Ega', 'Shakl', 'Misol'])
    seen = {}

    def reads(user):
        seen.update({row['id']: row['lines'] for row in user['slides']})
        return {'recalled': [], 'changes': [change('s4', 'you, we, they | were | —', 'you, we, they | were | They were late.')]}
    after, calls = reviewing(monkeypatch, draft_deck(s4=tenses), deck_facts=reads)
    assert seen['s4'][1:] == ['Ega | Shakl | Misol', 'I, he, she, it | was | I was at home.', 'you, we, they | were | —']
    assert of(after, 's4')['items'] == [item('I, he, she, it', 'was', 'I was at home.'), item('you, we, they', 'were', 'They were late.')]
    assert next(row for row in calls[0]['user']['slides'] if row['id'] == 's4')['shows'] == seen['s4'][1:]
    page = deck_review._page(TABLE)['lines']
    assert page[1:3] == ['— | Ko‘k choy | Qora choy', 'Ishlov | qizdiriladi | so‘litiladi']
    named, made = corrected(TABLE, change('t', '— | Ko‘k choy | Qora choy', '— | Yashil choy | Qora choy'))
    assert made == {'facts': 1} and named['columns'] == ['Yashil choy', 'Qora choy']


def test_a_piece_is_put_right_where_it_stands_whole_and_one_sentence_everywhere():
    """A year put right in the notes that quoted it left the wrong one standing on the slide."""
    road = slide('t', 'Choyning yo‘li', '', 'Gollandlar 1610-yilgacha choyni bilmagan. Muddat hisobi shundan boshlanadi.', 'timeline',
                 [item('Amsterdam', 'birinchi yuk keldi', '1610'), item('London', 'Garvey sota boshladi', '1657'),
                  item('Britaniya', 'soliq tushdi', '1784')])
    after, made = corrected(road, change('t', '1610', '1609'))
    assert made == {'facts': 1} and after['items'][0]['value'] == '1609' and after['notes'] == road['notes']
    twice = {**road, 'items': [*road['items'][:2], item('Boston', 'choy dengizga tashlandi', '1657')]}
    assert corrected(twice, change('t', '1657', '1658')) == (twice, {'facts': 0}), 'either could be meant'
    said = 'Bir funti hunarmandning ikki oylik maoshiga teng edi.'
    both = {**ROAD, 'body': f'{said}\nChoy qulfli qutida turgan.', 'notes': f'Bahosi baland edi. {said} Uni hidlab olishgan.'}
    after, made = corrected(both, change('s3', said, said.replace('ikki oylik', 'uch haftalik')))
    assert made == {'facts': 1} and 'uch haftalik' in after['body'] and 'uch haftalik' in after['notes']
    decimal = {**ROAD, 'body': 'Soliq 12,5 foizga tushdi, choy esa 12 pens turadigan bo‘ldi.'}
    assert corrected(decimal, change('s3', '12', '15'))[0]['body'] == 'Soliq 12,5 foizga tushdi, choy esa 15 pens turadigan bo‘ldi.'


@pytest.mark.parametrize('struck, left', [
    ('Bu esa savdoning kuchini ko‘rsatadi', True), ('Bu esa savdoning kuchini ko‘rsatadi.', True),
    ('savdoning kuchini ko‘rsatadi.', False), ('Bu esa savdoning kuchini', False)])
def test_what_is_struck_goes_with_its_full_stop_and_only_as_a_whole_sentence(struck, left):
    note = 'Kemalar yo‘lda olti oy suzgan va barglar qalayli sandiqda saqlangan. Bu esa savdoning kuchini ko‘rsatadi. ' + ROAD['notes']
    after, made = corrected({**ROAD, 'notes': note}, change('s3', struck, ''))
    assert made == {'facts': int(left)}
    assert after['notes'] == (note.replace('Bu esa savdoning kuchini ko‘rsatadi. ', '') if left else note)


def test_an_answer_without_its_question_mark_is_no_question_and_a_quotation_gets_no_second_stop():
    asks = {**ROAD, 'body': 'Qaysi choy fermentlanadi?\nNega ko‘k choy yashil qoladi?', 'layout': 'bullets'}
    assert corrected(asks, change('s3', 'Qaysi choy fermentlanadi?', 'Qora choy fermentlanadi'))[1] == {'facts': 0}
    assert corrected(asks, change('s3', 'Qaysi choy fermentlanadi?', ''))[1] == {'facts': 0}
    said = {**ROAD, 'notes': ROAD['notes'] + ' Garvey “Choy ichingiz.” degan.'}
    after, made = corrected(said, change('s3', 'Garvey “Choy ichingiz.” degan.', 'Garvey shunday degan: “Choy ichingiz.”'), kind='proof')
    assert made == {'proof': 1} and after['notes'].endswith('degan: “Choy ichingiz.”')


def test_an_edit_or_a_correction_that_its_slide_would_cut_off_is_not_taken():
    """The end of an equation was cut off a slide by an edit of 35 words where its layout draws 30."""
    term = slide('d', 'Fotosintezda shakar hosil bo‘ladi', 'Barg yorug‘likda karbonat angidrid va suvdan shakar yig‘adi.',
                 'Kechasi bu jarayon to‘xtaydi.', 'definition', [item('Fotosintez', 'yorug‘lik energiyasi bilan shakar hosil qilish')])
    longer = 'yorug‘lik energiyasi bilan karbonat angidrid va suvdan shakar hosil qilish, ' + ', '.join(['bargda'] * 28)
    section, codes = edited(term, items=[item('Fotosintez', longer)], how={'room': 90})
    assert codes == ['cut'] and section['items'] == term['items']
    # Of a definition's own sentence only as much is taken as its slide draws.
    many = 'Barg yorug‘likda karbonat angidrid va suvdan shakar yig‘adi. ' + ' '.join(['Shakarning bir qismi kraxmalga aylanadi.'] * 6)
    section, codes = edited(term, body=many, how={'room': 90})
    assert codes == [] and len(section['body'].split()) <= deck_review.UNDER_TERM and section['body'].endswith('aylanadi.')
    cells = {**TABLE, 'items': [item('Ishlov', ' '.join(['qizdiriladi'] * 13), 'so‘litiladi'), TABLE['items'][1]]}
    was = f"Ishlov | {' '.join(['qizdiriladi'] * 13)} | so‘litiladi"
    assert corrected(cells, change('t', was, was.replace('so‘litiladi', ' '.join(['eziladi'] * 18))))[1] == {'facts': 0}


# ---------------------------------------------------------------- what is the customer's


def made_by(category, count, prompt, **slides):
    """A deck of `category` as its writer left it: every slide of `slides` ({slot id: fields}) filled, the rest a line."""
    data = with_category(category, count)
    data['prompt'] = prompt
    entry, uses = deck_review._category(data)
    sections = []
    for section in data['content']['sections']:
        part = uses[section['id']].part
        sections.append({**slide(section['id'], (part.get('heading') or {}).get('uz') or 'Ish shu tartibda bordi',
                                 'Korxona ishi besh yo‘nalishda bordi va har biri uchun alohida guruh javob berdi.', 'Guruhlar har '
                                 'oy bir joyga yig‘ilib, qilingan ishni birga ko‘rib chiqdi va keyingi oy rejasini tuzdi, natija esa rahbarga '
                                 'yozma topshirildi.', part['layouts'][0]), **slides.get(part['id'], {})})
    return data, {'title': 'Taqdimot', 'sections': sections}, {part.part['id']: name for name, part in uses.items()}


# A slide of a school's meeting that its category drafts, and has the notes say so.
MARK = '[Qoralama: takliflar maktabingiz natijalari bilan tasdiqlanmagan.]'
SAID = ('Darsga qiziqishni oshirish uchun uch taklif bilan chiqamiz, har biri oldingi slayddagi bitta masalaga javob beradi. Ularni '
        'metodbirlashmalar yig‘ilishida muhokama qilib, keyingi chorakdan sinab ko‘rish mumkin.')


def meeting():
    return made_by('slides.tadbir.pedkengash', 10, 'Pedagogik kengash uchun 10 ta slayd: o‘quvchilarning darsga qiziqishi.',
                   takliflar={'notes': f'{MARK} {SAID}'})


def test_the_mark_that_says_a_slide_is_only_a_draft_outlives_its_editing(monkeypatch):
    """A meeting's proposals are drafted for the school, and the notes say so to it. An editor who reads notes as speech
    took the mark out, and nothing told the customer that the proposals were not theirs."""
    data, content, slot = meeting()

    def editor(mark):
        return lambda user: {'slides': [{**kept(row), 'notes': kept(row)['notes'].replace(MARK, mark).strip()} for row in user['slides']]}
    after, _ = reviewing(monkeypatch, content, data=data, deck_edit=editor(''))
    assert of(after, slot['takliflar'])['notes'] == f'{MARK} {SAID}'
    # Said another way it stays as the editor has it, and it is never put twice; struck by the proofreader, too, it is the
    # editor's that comes back: a thesis was given back a draft's mark that said another thing than its slide.
    worded = '[Qoralama: takliflar umumiy tajribadan olingan.]'
    for proof in ({'changes': []}, {'changes': [change(slot['takliflar'], worded, '')]}):
        after, _ = reviewing(monkeypatch, content, data=data, deck_edit=editor(worded), deck_proof=proof)
        assert of(after, slot['takliflar'])['notes'] == f'{worded} {SAID}'
    # Nor is it the proofreader's to reword: with its first word gone it was no mark any more, and stood there twice.
    after, _ = reviewing(monkeypatch, content, data=data, deck_edit=editor(MARK), deck_proof={'changes': [
        change(slot['takliflar'], MARK, '[Takliflarni maktabingiz natijalari bilan solishtiring]')]})
    assert of(after, slot['takliflar'])['notes'] == f'{MARK} {SAID}'


def test_what_the_notes_tell_the_customer_alone_is_not_heard_by_who_listens_to_the_talk(monkeypatch):
    """A listener shown "[Qoralama: …]" marked it astray, and the editor was told both to keep it and to take it out."""
    data, content, slot = meeting()
    _, calls = reviewing(monkeypatch, content, data=data)
    heard = next(row for row in calls[0]['user']['slides'] if row['id'] == slot['takliflar'])
    assert calls[0]['name'] == 'deck_flow' and heard['notes'] == SAID
    # A term of the talk's own title is the first that has to be explained: the title page is no slide of theirs.
    assert calls[0]['user']['title'] == content['title'] and content['sections'][0]['id'] not in {row['id'] for row in calls[0]['user']['slides']}
    edited = next(row for call in calls.named('deck_edit') for row in call['user']['slides'] if row['id'] == slot['takliflar'])
    assert edited['notes'] == f'{MARK} {SAID}', 'its editor sees the slide as it is'


def test_a_deck_of_the_customer_s_own_facts_is_checked_and_proofread_and_never_rewritten(monkeypatch):
    """Its few drafted slides were edited beside slides that nobody may touch: a thesis lost the law and the share of the
    economy its first slide stood on, and its results answered tasks by numbers its aims did not have."""
    data, content, slot = made_by('slides.himoya', 12, 'Bitiruv ishi himoyasi: savdo hisobini avtomatlashtirish.')
    after, calls = reviewing(monkeypatch, content, data=data)
    assert {call['name'] for call in calls} == {'deck_facts', 'deck_proof'}
    # Nor is anybody told what a deck on its subject is made of: the facts are the student's. (The proofreader hears of
    # no subject at all.)
    assert all('told through the customer’s own facts' in call['instructions'] for call in calls.named('deck_facts'))
    checked = {row['id'] for call in calls.named('deck_facts') for row in call['user']['slides']}
    assert checked == {slot[name] for name in ('dolzarblik', 'maqsad_vazifalar', 'obyekt_predmet_metodlar')}
    # Its lines are labelled and its last slide asks for questions because its category says so, in Uzbek too.
    found = deck_review.reviewed(data, content)
    assert all(found[name]['form'] for name in checked)
    last = {**content, 'sections': [*content['sections'][:-1], {**content['sections'][-1], 'layout': 'closing', 'heading': 'Eʼtiboringiz uchun rahmat!',
                                                                'body': 'Savollaringiz bormi?', 'notes': ''}]}
    assert of(reviewing(monkeypatch, last, data=data)[0], slot['rahmat'])['body'] == 'Savollaringiz bormi?'


def test_a_lesson_is_asked_for_no_more_than_its_aims_and_its_answers_stand_in_its_notes():
    """A sixth form's lesson on two words was given a third rule nobody had promised, and an exercise was marked for
    having its answers in the notes, where its category wants them."""
    assert 'Of a lesson, only what its own aims promise' in deck_review.FLOW
    assert 'whose answer the slide itself shows (the notes are the place for it)' in deck_review.FLOW
    assert 'What other slides call by its number (a task, a stage) keeps that number' in deck_review.EDIT
    assert 'Nothing but the review of the lesson before' in strategies.SUBJECTS['language'].care
    assert 'but not the review of the lesson before' in prompting.block(catalogue.get('slides.dars', 'uz'))


FIGURES = 'Bitiruv ishi himoyasi: Zarafshon Savdo korxonasida yetkazib berish. Yetkazib berish 4 marta kechikdi, 2 nafar sotuvchi ishdan ketdi.'


def test_the_customer_s_own_facts_are_only_proofread(monkeypatch):
    """Told to add nothing, an editor filled a form left for the customer with a happy client, and a fact check called four
    late deliveries of theirs invented."""
    form = {'layout': 'bullets', 'heading': 'Bajarilgan ish', 'body': 'Mijoz: ____\nVazifa: ____\nNatija: ____', 'notes': ''}
    data, content, slot = made_by('slides.himoya', 12, FIGURES)
    theirs = {name for name, one in deck_review.reviewed(data, content).items() if one['theirs']}
    name = slot['natija']
    assert name in theirs and len(theirs) > 4
    content['sections'] = [{**section, **form} if section['id'] == name else section for section in content['sections']]
    after, calls = reviewing(monkeypatch, content, data=data, deck_proof={'changes': [
        change(name, 'Natija: ____', 'Natija: mijoz mamnun'), change(name, 'Vazifa: ____', ''),
        change(name, 'Mijoz: ____', 'Buyurtmachi: ____')]})
    asked = {row['id'] for call in calls if call['name'] != 'deck_proof' for row in call['user']['slides']}
    assert calls.named('deck_proof') and not asked & theirs, 'nobody else is asked about them'
    assert of(after, name)['body'] == 'Buyurtmachi: ____\nVazifa: ____\nNatija: ____'
    noted = [row.get('noted') for call in calls.named('deck_proof') for row in call['user']['slides'] if row['id'] == name]
    assert noted == [None], 'labels and few words are what the category asks for there'


def test_a_headline_that_is_a_name_is_made_no_claim_on_the_customer_s_own_slides(monkeypatch):
    """“Mijozlarimiz” came to be “Bular — mijozlarimiz” and “Davrlar bo‘yicha ko‘rsatkichlar” “Ko‘rsatkichlar davrlar bo‘yicha
    keltiriladi”: the proofreader had been told that a headline is a claim with its verb (25 December 2026)."""
    data, content, slot = made_by('slides.himoya', 12, FIGURES)
    one, other = [name for name, found in deck_review.reviewed(data, content).items() if found['theirs'] and not found['fixed']][:2]
    heads = {one: 'Yirik mijozlarimiz', other: 'Shahardagi omborlarimz'}
    content['sections'] = [{**section, 'heading': heads.get(section['id'], section['heading'])} for section in content['sections']]
    after, calls = reviewing(monkeypatch, content, data=data, deck_proof={'changes': [
        change(one, heads[one], 'Bular — yirik mijozlarimiz'), change(other, heads[other], 'Shahardagi omborlarimiz')]})
    assert of(after, one)['heading'] == heads[one]
    assert of(after, other)['heading'] == 'Shahardagi omborlarimiz', 'its spelling is the proofreader\'s'
    assert all(deck_review.NAMED in call['instructions'] and deck_review.CLAIMED not in call['instructions'] for call in calls.named('deck_proof'))
    # A talk's headline still says something, and may be said better.
    after, calls = reviewing(monkeypatch, draft_deck(s3={'heading': 'Choyning yo‘li'}), deck_proof={'changes': [
        change('s3', 'Choyning yo‘li', 'Choy dengiz orqali kelgan')]})
    assert of(after, 's3')['heading'] == 'Choy dengiz orqali kelgan'
    assert all(deck_review.CLAIMED in call['instructions'] for call in calls.named('deck_proof'))


def test_a_sentence_the_customer_wrote_stays_as_they_wrote_it(monkeypatch):
    data, content, slot = made_by('slides.himoya', 12, FIGURES)
    name = next(name for name, one in deck_review.reviewed(data, content).items() if one['theirs'])
    said = 'Yetkazib berish 4 marta kechikdi, 2 nafar sotuvchi ishdan ketdi.'
    content['sections'] = [{**section, 'layout': 'bullets', 'body': said + '\nIsh shu bilan tugadi.'} if section['id'] == name else section
                           for section in content['sections']]
    after, _ = reviewing(monkeypatch, content, data=data, deck_proof={'changes': [
        change(name, said, 'Yetkazib berish 4 marta kechikkan, 2 nafar sotuvchi ketgan.'),
        change(name, 'Ish shu bilan tugadi.', 'Ish shu bilan yakunlandi.')]})
    assert of(after, name)['body'] == said + '\nIsh shu bilan yakunlandi.'


def test_what_the_request_says_is_no_invention(monkeypatch):
    data = new_deck(prompt='Choy do‘konimiz haqida. Bir haftada 48 quti sotildi, narxi 12 500 so‘m.')
    content = draft_deck(s3={'body': ROAD['body'] + '\nBir haftada 48 quti choy sotildi.'})
    after, _ = reviewing(monkeypatch, content, data=data, deck_facts={'recalled': [], 'changes': [
        change('s3', 'Bir haftada 48 quti choy sotildi.', 'Bir haftada ancha choy sotildi.', 'unsupported')]})
    assert '48 quti' in of(after, 's3')['body']


def test_what_an_order_typed_in_cyrillic_gives_for_the_last_slide_stays_there(monkeypatch):
    """The supervisor's name was taken off it: nothing of such an order was known for the customer's."""
    asked = 'Чой ҳақида 6 та слайд. Охирги слайдда: Илмий раҳбар Дилноза Каримова, доцент, кимё кафедраси мудири, саволларга жавоб беради'
    line = 'Ilmiy rahbar Dilnoza Karimova, dotsent, kimyo kafedrasi mudiri, savollarga javob beradi'
    content = draft_deck(s6={'body': 'Choy haqida savollar kutiladi.\n' + line, 'layout': 'closing', 'heading': 'Eʼtiboringiz uchun rahmat'})
    after, _ = reviewing(monkeypatch, content, data=new_deck(prompt=asked))
    assert line in of(after, 's6')['body']


def test_the_contacts_and_the_speakers_a_customer_gave_stay_on_their_slides(monkeypatch):
    """A thank-you says one line and an outline has labels alone, but not at a holiday or in a council's agenda."""
    contacts = 'Telefon: +998 90 123 45 67\nAloqa uchun: Aziza Karimova\nManzil: Samarqand, Registon ko‘chasi 7\nTashkilotchi: 5-maktab jamoasi'
    data, content, slot = made_by('slides.tadbir.bayram', 10, 'Navro‘z bayrami', closing={'layout': 'closing', 'body': contacts, 'notes': ''})
    after, _ = reviewing(monkeypatch, content, data=data)
    assert of(after, slot['closing'])['body'] == contacts
    told = [item('1-chorak yakunlari', 'Maʼruzachi: G. Rahimova'), item('Davomat', 'Maʼruzachi: S. Aliyeva'), item('Turli masalalar', '')]
    data, content, slot = made_by('slides.tadbir.pedkengash', 10, 'Pedagogik kengash, kun tartibi: darslarga tayyorgarlik',
                                  kun_tartibi={'layout': 'agenda', 'body': '', 'items': told})
    after, _ = reviewing(monkeypatch, content, data=data)
    assert of(after, slot['kun_tartibi'])['items'] == told


def test_nobody_s_words_are_reworded_and_words_nobody_can_trace_are_no_quotation(monkeypatch):
    words = 'Olam ahli, bilingizkim, ish emas dushmanlig‘'
    quoted = {'layout': 'quote', 'heading': 'Navoiy do‘stlikka chaqirgan', 'body': words, 'items': [item('Alisher Navoiy', 'shoir')]}
    content = draft_deck(s3=quoted)
    proof = {'changes': [change('s3', words, 'Olam ahli, bilingki, dushmanlik ish emas'), change('s3', 'Alisher Navoiy', 'Navoiy')]}
    traced = new_deck(prompt=TEA + f'. Epigraf: “{words}”')
    after, calls = reviewing(monkeypatch, content, data=traced, deck_proof=proof, deck_edit=lambda user: {'slides': [
        {**kept(row), 'body': 'Navoiy odamlarni do‘st bo‘lishga chaqiradi', 'items': []} for row in user['slides'] if row['id'] == 's3']
        or [kept(row) for row in user['slides']]})
    assert of(after, 's3')['body'] == words and of(after, 's3')['items'] == quoted['items'] and of(after, 's3')['layout'] == 'quote'
    after, calls = reviewing(monkeypatch, content)
    assert (of(after, 's3')['layout'], of(after, 's3')['body'], of(after, 's3')['items']) == ('paragraph', words, [])
    told = next(row for call in calls.named('deck_edit') for row in call['user']['slides'] if row['id'] == 's3')['findings']
    assert any(said.startswith('quoted: “Olam ahli') for said in told)


@pytest.mark.parametrize('prompt, fixed', [
    ('Slaydlar nomi: 1. Choy yo‘li 2. Kirish 3. Choyning yo‘li 4. Soliq va narx 5. Xulosa', ['s2', 's3', 's4', 's5']),
    ('Choy haqida.\nKirish\nSoliq va narx', ['s2', 's4']),
    ('Choy haqida slayd: kirish, choyning yo‘li, soliq va narx, xulosa bo‘lsin', ['s2', 's3', 's4']),
    ('Choy haqida, kirish qismi ham bo‘lsin', []), ('Soliq va narx haqida gapiring', [])])
def test_the_headlines_a_customer_named_or_typed_stand(monkeypatch, prompt, fixed):
    named = draft_deck(s2={'heading': 'Kirish'}, s3={'heading': 'Choyning yo‘li'}, s4={'heading': 'Soliq va narx'}, s5={'heading': 'Xulosa'})
    found = deck_review.reviewed(new_deck(prompt=prompt), named)
    assert [name for name, one in found.items() if one['fixed']] == fixed
    if fixed != ['s2', 's3', 's4', 's5']:
        return
    after, calls = reviewing(monkeypatch, named, data=new_deck(prompt=prompt), deck_edit=lambda user: {'slides': [
        {**kept(row), 'heading': 'Choy uch asrda butun dunyoni egalladi'} for row in user['slides']]})
    assert [section['heading'] for section in after['sections']] == [section['heading'] for section in named['sections']]
    rows = [row for call in calls.named('deck_edit') for row in call['user']['slides']]
    assert all(row['heading_fixed'] and not any('names a slot' in said for said in row.get('findings', ())) for row in rows)


def test_the_headlines_of_an_outline_the_customer_passed_stand(monkeypatch):
    found = deck_review.reviewed(new_deck(), draft_deck(), typed=['s3'])
    assert [name for name, one in found.items() if one['fixed']] == ['s3']
    after, calls = reviewing(monkeypatch, planned={**PLAN, 'typed': ['s3']}, deck_edit=lambda user: {'slides': [
        {**kept(row), 'heading': 'Choy uch asrda butun dunyoni egalladi'} for row in user['slides']]})
    assert of(after, 's3')['heading'] == ROAD['heading'] and of(after, 's4')['heading'] != SLIDES_OF['s4'][3]
    asked = {row['id']: row for call in calls.named('deck_proof') for row in call['user']['slides']}
    assert asked['s3']['heading_fixed'] is True and 'heading_fixed' not in asked['s4']


def test_a_list_of_sources_is_not_read_and_the_conclusion_before_it_ends_the_deck(monkeypatch):
    """An editor told that the last slide "brings in 1997 and 2012" wrote sentences over a student's list of books."""
    books = slide('s6', 'Foydalanilgan adabiyotlar', 'Pratt J. Choy tarixi, 1982\nHohenegger B. Suyuq yashma, 2006\nTrue W. Choy, 2009', '', 'bullets')
    thanks = {**of(draft_deck(), 's6'), 'id': 's7'}
    content = {'title': 'Choy', 'sections': [*draft_deck()['sections'][:5], books, thanks]}
    data = new_deck(7)
    assert list(deck_review.reviewed(data, content)) == TOLD
    after, calls = reviewing(monkeypatch, content, data=data)
    rows = {row['id']: row for call in calls.named('deck_edit') for row in call['user']['slides']}
    assert [name for name, row in rows.items() if row.get('ends_deck')] == ['s5'] and of(after, 's6') == books


def test_a_short_deck_that_ends_on_its_conclusion_keeps_it(monkeypatch):
    ends = {**of(draft_deck(), 's5'), 'layout': 'closing'}
    content = {'title': 'Choy', 'sections': [*draft_deck()['sections'][:4], ends]}
    assert 's5' in deck_review.reviewed(new_deck(5), content)
    after, _ = reviewing(monkeypatch, content, data=new_deck(5))
    assert of(after, 's5')['body'] == ends['body']


# ---------------------------------------------------------------- what the kind of the deck asks for


def test_the_editor_works_to_the_rules_of_the_deck_s_kind(monkeypatch):
    """Told nothing of its category, the editor of a lesson wrote lines twice as long as pupils can read."""
    data = with_category('slides.dars', 10)
    entry = catalogue.of(data)
    sections = [{**section, 'heading': section.get('heading') or 'Muz eriganda suvga aylanadi', 'layout': 'bullets',
                 'body': 'Muz 0 °C da eriydi.\nSuv 100 °C da qaynaydi.\nBug‘ sovuq oynada tomchiga aylanadi.', 'notes': SLIDES_OF['s2'][6]}
                for section in data['content']['sections']]
    _, calls = reviewing(monkeypatch, {'title': 'Suv', 'sections': sections}, data=data)
    edits = calls.named('deck_edit')
    assert edits and all(call['instructions'].endswith(prompting.block(entry)) and deck_review.OF_ITS_KIND in call['instructions']
                         for call in edits)
    rows = {row['id']: row for call in edits for row in call['user']['slides']}
    slot = {name: use.part for name, use in finish._uses(entry, data).items()}
    assert all(' '.join(slot[name]['write'].split()) in row['holds'] for name, row in rows.items())
    assert all('lines wear labels' not in said for name, row in rows.items() if row.get('practice') for said in row.get('findings', ()))
    _, calls = reviewing(monkeypatch)
    assert all('holds' not in row for call in calls.named('deck_edit') for row in call['user']['slides'])
    assert not any(deck_review.OF_ITS_KIND in call['instructions'] for call in calls)


LINES = slide('l', 'Suv uch holatda bo‘ladi', 'Muz 0 °C da eriydi.\nSuv 100 °C da qaynaydi.\nBug‘ sovuq oynada tomchiga aylanadi.\n'
              'Muz suvdan yengil va uning yuzida qalqadi.', ROAD['notes'], 'bullets')


def test_a_lesson_s_lines_stay_as_short_as_pupils_can_read():
    longer = LINES['body'].replace('Suv 100 °C da qaynaydi.', 'Suv 100 °C da qaynaydi, ammo bug‘lanish har qanday haroratda, hatto muz '
                                   'ustida ham sekin davom etadi.')
    assert edited(LINES, body=longer, how={'lesson': True, 'room': 55})[1] == ['lines']
    assert edited(LINES, body=longer, how={'room': 55})[1] == []


def test_the_aims_of_a_lesson_keep_the_labels_its_teacher_must_write():
    aims = slide('m', 'Darsning maqsadi', 'Taʼlimiy: suvning uch holatini aytib beradi.\nTarbiyaviy: suvni tejaydi.\n'
                 'Rivojlantiruvchi: kuzatganini xulosalaydi.', ROAD['notes'], 'bullets')
    plain = 'Suvning uch holatini aytib beradi.\nSuvni tejashni o‘rganadi.\nKuzatganini xulosalaydi.'
    assert edited(aims, body=plain, how={'practice': True})[1] == ['labels'] and edited(aims, body=plain)[1] == []


def test_the_question_a_talk_opens_with_and_its_greeting_stay():
    """Half the editors took the question that the conclusion answers for one left open, and few greetings outlived them."""
    opens = {**ROAD, 'body': ROAD['body'] + '\nNega bir hovuch barg uchun bojxona kerak bo‘ldi?',
             'notes': 'Assalomu alaykum, hurmatli tinglovchilar! ' + ROAD['notes']}
    holds = 'two short paragraphs, ending on the question the deck answers'
    after, codes = edited(opens, body=ROAD['body'], notes=ROAD['notes'].replace('ekan', 'edi'), how={'holds': holds})
    assert codes == [] and after['body'].endswith(' Nega bir hovuch barg uchun bojxona kerak bo‘ldi?')
    assert after['notes'].startswith('Assalomu alaykum, hurmatli tinglovchilar! Garvey') and 'yozib qo‘ygan edi' in after['notes']
    assert '?' not in edited(opens, body=ROAD['body'])[0]['body'], 'nothing asks for one there'


def test_a_place_left_for_the_customer_is_never_filled_in_or_lost():
    form = {**ROAD, 'body': ROAD['body'] + '\nBizning do‘konda bir haftada ____ quti sotiladi.'}
    assert deck_review.BLANK == facts.BLANK
    assert edited(form, body=ROAD['body'] + '\nBizning do‘konda bir haftada ko‘p quti sotiladi.')[1] == ['blanks']
    was = 'Bizning do‘konda bir haftada ____ quti sotiladi.'
    assert corrected(form, change('s3', was, was.replace('____', 'ellikta')), kind='proof')[1] == {'proof': 0}


def test_notes_are_written_where_there_were_none_but_not_where_none_belong():
    """Three writers in seven hundred left a slide without notes, and the editor's were thrown away with nothing said."""
    silent = {**ROAD, 'notes': ''}
    after, codes = edited(silent, notes=SLIDES_OF['s4'][6].replace('119', '1190'))
    assert codes == [] and after['notes'].startswith('Soliq baland paytda')
    assert edited(silent, notes='Qisqa.')[0]['notes'] == ''
    assert edited(silent, notes=SLIDES_OF['s4'][6], how={'silent': True})[0]['notes'] == ''


# ---------------------------------------------------------------- shares, articles, the deck's own test


@pytest.mark.parametrize('said, found', [
    ('10–15 foiz', {('share', '10'), ('share', '15')}), ('aholining 45,5%i', {('share', '45,5')}),
    ('353-, 354- va 363-moddalar', {('article', '353'), ('article', '354'), ('article', '363')}), ('735-1-modda', {('article', '735-1')}),
    ('278¹-moddasi', {('article', '278¹')}),
    ('aholining yigirma foizi', {('share', '20')}), ('aholining uchdan ikki qismi', {('share', 'f:2/3')}),
    ('bir necha foiz', set()), ('1784-yilda 12 quti', set()), ('9' * 60_000, set())])
def test_a_share_and_an_article_are_read_in_every_form(said, found):
    started = time.monotonic()
    assert deck_review._claims(said) == found and time.monotonic() - started < 2


def test_a_share_is_free_in_a_worked_example_and_not_in_a_claim_about_the_world():
    example, claim = 'Narx 10 foiz oshsa, talab 25 foiz kamayadi.', '2023-yilda eksport 14 foizga oshgan.'
    given = deck_review.Given('')
    assert deck_review._brought(example, given, 'economics') == set() == deck_review._brought(claim, deck_review.Given(claim), 'economics')
    assert deck_review._brought(claim, given, 'economics') == {'share'} == deck_review._brought(example, given, 'history')


def test_the_deck_s_own_test_is_checked_beside_the_slide_it_asks_about(monkeypatch):
    """The slide was put right and its test still gave the old figure as the right answer."""
    asked = {'id': 'q1', 'stem': 'Britaniyada choy solig‘i qachon tushirildi?', 'options': ['1784-yilda', '1610-yilda', '1657-yilda'],
             'answer': '1610-yilda', 'explanation': 'Soliq 1784-yilda 119 foizdan tushirilgan.', 'topic': 'Choy', 'marks': 1}
    content = {**draft_deck(), 'questions': [asked, {**asked, 'id': 'q2', 'stem': 'Garvey choyni qayerda sotgan?', 'options': [
        'Londonda', 'Amsterdamda'], 'answer': 'Londonda', 'explanation': 'U Londonda qahvaxona ochgan edi.'}]}
    changes = [change('savol1', '1610-yilda', '1784-yilda'), change('savol2', 'Londonda', 'London shahrida'),
               change('savol2', 'Garvey choyni qayerda sotgan?', 'U Londonda sotgan.')]
    after, calls = reviewing(monkeypatch, content, deck_facts=lambda user: {'recalled': [], 'changes': [
        one for one in changes if one['slide'] in {test['id'] for test in user.get('test', ())}]})
    first, second = after['questions']
    assert first['answer'] == '1784-yilda' and first['options'] == asked['options'], 'another of the options is marked'
    assert second['answer'] == 'London shahrida' == second['options'][0] and second['stem'] == 'Garvey choyni qayerda sotgan?'
    beside = {test['id']: [row['id'] for row in call['user']['slides']] for call in calls.named('deck_facts')
              for test in call['user'].get('test', ())}
    assert 's4' in beside['savol1'] and 's3' in beside['savol2']
    assert sum(len(call['user'].get('test', ())) for call in calls.named('deck_proof')) == 2
    assert not any('test' in call['user'] for call in calls if call['name'] in ('deck_flow', 'deck_edit'))


# ---------------------------------------------------------------- time, the log, a retry


def test_a_call_and_its_second_try_share_one_clock(monkeypatch):
    now, given = [1000.0], []
    monkeypatch.setattr(deck_review.time, 'monotonic', lambda: now[0])

    def ask(key, config, effort, seconds):
        given.append((key, seconds))
        now[0] += spent
        raise TimeoutError
    for spent, tries in ((60, [60]), (25, [60, 35]), (55, [60])):
        given.clear()
        assert deck_review._judged({'model': 'm'}, 'j-deck-facts0', ask, JOB, 'medium', 60) is None
        assert [seconds for _, seconds in given] == tries


def test_a_slide_s_id_never_reaches_the_log(monkeypatch, caplog):
    def cut_off(user):
        raise ValueError('cut off')
    content = {'title': 'Choy', 'sections': [{**section, 'id': f'Aliyev Vali {number}'} for number, section in
                                             enumerate(draft_deck()['sections'])]}
    with caplog.at_level(logging.INFO):
        reviewing(monkeypatch, content, deck_edit=cut_off, deck_flow=cut_off, deck_facts=cut_off, deck_proof=cut_off)
    assert 'edit0 got no answer (ValueError)' in caplog.text and 'Aliyev' not in caplog.text


# ---------------------------------------------------------------- a whole job


@pytest.mark.django_db
def test_a_customer_s_deck_is_reviewed_before_it_is_drawn(settings, monkeypatch):
    settings.DEBUG = True
    monkeypatch.setattr(uzbek_deck, 'planned', PLANNED)
    monkeypatch.setattr(deck_review, 'review', REVIEW)
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': CONFIG['model'], 'api_key': 'sk-offline-test-only', 'parallel_parts': 'true'})
    calls, was = [], 'Bir funti hunarmandning ikki oylik maoshiga teng bo‘lgani uchun uni qulfli qutida saqlashgan.'

    def editor(body):
        rows = [kept(row) for row in json.loads(body['input'])['slides']]
        return {'slides': [{**row, 'heading': 'Choy Yevropaga kemalarda keldi'} if row['id'] == 's3' else row for row in rows]}
    said = {'deck_flow': {'findings': []}, 'deck_edit': editor, 'deck_proof': {'changes': []}, 'deck_facts': {
        'recalled': [], 'changes': [change('s3', was, was.replace('ikki oylik', 'bir necha haftalik'))]}}
    model(monkeypatch, answering(calls, **said))
    made = create_draft(customer, {'feature_id': SLIDES, 'prompt': TEA, 'output_locale': 'uz', 'options': {'pages': 6}})
    quote = generation_quote(customer, made.id, made.version)
    job, _ = submit_job(customer, quote.id, 'reviewed-deck')
    job = execute_job(job.id)
    assert job.status == 'succeeded', job.error_code
    assert [name for name, _ in calls] == ['deck_study', 'plan', 'document', 'document', 'deck_flow', *['deck_edit'] * 4,
                                           *['deck_facts'] * 2, *['deck_proof'] * 4]
    sections = {section['id']: section for section in unpack(GenerationDraft.objects.get().encrypted_data)['content']['sections']}
    assert sections['s3']['heading'] == 'Choy Yevropaga kemalarda keldi' and 'bir necha haftalik maoshiga' in sections['s3']['notes']
    stages = list(ProviderAttempt.objects.filter(job=job).values_list('stage', 'status'))
    assert {stage for stage, _ in stages} == {'deck_study', 'plan', 'generate', 'deck_flow', 'deck_edit', 'deck_facts', 'deck_proof'}
    assert {status for _, status in stages} == {'succeeded'}


@pytest.mark.django_db
def test_a_job_whose_whole_review_gets_no_answer_is_delivered(settings, monkeypatch):
    settings.DEBUG = True
    monkeypatch.setattr(uzbek_deck, 'planned', PLANNED)
    monkeypatch.setattr(deck_review, 'review', REVIEW)
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': CONFIG['model'], 'api_key': 'sk-offline-test-only', 'parallel_parts': 'true'})
    calls = []
    model(monkeypatch, answering(calls, **{name: {} for name in ('deck_flow', 'deck_edit', 'deck_facts', 'deck_proof')}))
    made = create_draft(customer, {'feature_id': SLIDES, 'prompt': TEA, 'output_locale': 'uz', 'options': {'pages': 6}})
    quote = generation_quote(customer, made.id, made.version)
    job, _ = submit_job(customer, quote.id, 'unreviewed-deck')
    job = execute_job(job.id)
    assert job.status == 'succeeded', job.error_code
    sections = {section['id']: section for section in unpack(GenerationDraft.objects.get().encrypted_data)['content']['sections']}
    assert sections['s4']['heading'] == SLIDES_OF['s4'][3] and sections['s4']['notes'] == SLIDES_OF['s4'][6]
