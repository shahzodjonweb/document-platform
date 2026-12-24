"""A new deck in Uzbek is settled, planned slide by slide and written in parts that share out its facts
(apps/studio/uzbek_deck.py), and any other document is not.

Every other test runs with this off (tests/conftest.py, no_uzbek_deck_calls); these put it back.
"""
import copy
import functools
import json
import re
import types

import pytest

from apps.core.services import execute_job, submit_job
from apps.studio import checkpoints, deck_review, execution, layouts, provider, quality, research, strategies, uzbek_deck
from apps.studio.categories import catalogue, skeleton
from apps.studio.domain import DOCUMENT, SLIDES, create_draft, draft_data, generation_quote, unpack
from apps.studio.models import GenerationDraft, ProviderAttempt, ProviderUsage
from operations.integrations import save_config
from tests.test_category_prompts import deck as category_deck, decks as category_decks, revised
from tests.test_generation_quality import model, reply, sent
from tests.test_platform import account
from tests.test_prompt_assembly import draft, repairing
from tests.test_provider_contract import CONFIG
from tests.test_studio import paid

# The real gate: tests/conftest.py replaces it before every test.
PLANNED = uzbek_deck.planned

TEA = 'Choy haqida 6 ta slaydli taqdimot tayyorlab bering'
BRIEF = {'subject': 'general', 'purpose': 'university', 'audience': '2-kurs talabalari',
         'message': 'Choyning taʼmini ishlov, narxini yo‘l belgilagan.'}
STUDIED = {'brief': BRIEF, 'scope': 'Camellia sinensis, ko‘k choy, qora choy, 1610-yil Amsterdam, Tomas Garvey, 1784-yil soliq'}
# What the plan gives each slide, and what the parts write of it. The fourth plan has a slip into Cyrillic.
SLIDES_OF = {
    's1': ('', '', '', 'Choy yo‘li', 'cover', 'Botanika kafedrasi', ''),
    's2': ('Camellia sinensis', 'ikkala choy bitta butadan; ko‘k choy darrov qizdiriladi; qora choy so‘litib eziladi',
           'kesilgan olma ham shunday qorayadi', 'Ko‘k choy ham, qora choy ham bitta butadan olinadi', 'paragraph',
           'Camellia sinensis bargidan ikkala choy ham tayyorlanadi, farqi ishlov berishda. Ko‘k choy uchun barg uzilgach '
           'darrov qizdiriladi.\nQora choyda esa barg so‘litilib eziladi: shirasi havoda qorayib, hidi o‘zgaradi.',
           'Kesilgan olmaning qorayishini hamma ko‘rgan, bargdagi o‘zgarish ham shunga yaqin. Issiqda ferment faolligini '
           'yo‘qotgani uchun qizdirilgan barg yashil qoladi. Bitta plantatsiya ikkala navni ham bera oladi, lekin yirik '
           'bargli Assam navi odatda qora choyga ketadi.'),
    's3': ('1610-yil', 'gollandlar Yaponiyadan olib kelgan; Londonda 1657-yildan Garvey qahvaxonasida sotilgan',
           'Garvey choyning o‘n to‘rt foydasini yozib qo‘ygan', 'Choy Yevropaga dengiz orqali yetib bordi', 'paragraph',
           'Gollandiyalik savdogarlar 1610-yilda Yaponiyadan birinchi yukni Amsterdamga olib keldi.\nLondonda u 1657-yildan '
           'Tomas Garvey qahvaxonasida sotila boshlagan, qirq yil o‘tib esa bojxona daromadining sezilarli qismiga aylangan.',
           'Garvey peshtaxtasiga choyning o‘n to‘rtta foydasini yozib qo‘ygan ekan. Bir funti hunarmandning ikki oylik '
           'maoshiga teng bo‘lgani uchun uni qulfli qutida saqlashgan. Xaridorlar avval hidlab ko‘rib, keyin bir necha '
           'choy qoshiq olishgan.'),
    's4': ('1784-yil', 'soliq 119 foizdan 12,5 foizga tushgan; контрабанда бир йилда тугади; choy oddiy uyga kirgan',
           'kontrabandachilar qayiqlarini sotib yuborgan', 'Soliq tushgach, choy oddiy uyga kirib bordi', 'paragraph',
           'Britaniyada 1784-yilda choy solig‘i 119 foizdan 12,5 foizga tushirildi.\nQonuniy savdo bir yilda ikki barobar '
           'oshib, yashirincha olib kelinadigan choyga ehtiyoj qolmadi va u ishchi oilalarning ham nonushtasiga aylandi.',
           'Soliq baland paytda mamlakatga kelgan choyning yarmidan ko‘pi qirg‘oqqa tunda tushirilgan. Narx tenglashgach, '
           'kontrabandachilarning qayiqlari keraksiz bo‘lib qoldi. Qiziq tomoni shundaki, xazina past soliqdan ham avvalgidan '
           'kam bo‘lmagan pul yig‘di, chunki xaridorlar ko‘paydi.'),
    's5': ('', 'taʼm ishlovga, narx yo‘l va soliqqa bog‘liq', '', 'Xulosa: choyning taʼmini ishlov, narxini yo‘l belgilagan',
           'paragraph',
           'Bitta bargdan ikki xil ichimlik chiqishi zavodga, uning zodagonlar dasturxonidan oddiy uyga tushishi esa '
           'soliqqa bog‘liq bo‘lib chiqdi.\nIkkala tarix ham bargning o‘zi emas, odamlar u bilan nima qilgani haqida.',
           'Kimdir iqlim ham taʼsir qiladi deyishi mumkin. To‘g‘ri, tog‘da o‘sgan barg sekin yetiladi va xushbo‘y bo‘ladi, '
           'biroq uni noto‘g‘ri qizdirsangiz, bu farq yo‘qoladi. Xitoyliklar shuning uchun bargni terilgan kuniyoq '
           'tovaga solishadi.'),
    's6': ('Rahmat', 'savollar', '', 'Eʼtiboringiz uchun rahmat!', 'closing', 'Savollaringiz bormi?', ''),
}
FACTS = [{'fact': '1784-yilda Britaniyada choy solig‘i 119 foizdan 12,5 foizga tushirilgan.', 'source_url': 'https://tea.example/act',
          'source_title': 'Commutation Act', 'quote': 'from 119 to 12.5 per cent', 'read_on': '2026-12-24'},
         {'fact': 'Tomas Garvey 1657-yilda Londondagi qahvaxonasida choy sota boshlagan.', 'source_url': 'https://tea.example/garvey',
          'source_title': 'Garway', 'quote': 'Garway in 1657', 'read_on': '2026-12-24'}]


@pytest.fixture(autouse=True)
def planned_again(monkeypatch):
    monkeypatch.setattr(uzbek_deck, 'planned', PLANNED)


def new_deck(count=6, prompt=TEA, locale='uz', **more):
    return {**unwritten(draft(count, 'pptx')), 'source_text': '', 'output_locale': locale, 'prompt': prompt, **more}


def unwritten(data):
    """`data` as a customer's draft is before anything is written: no headline and no text on any slide."""
    for section in data['content']['sections']:
        section.update(heading='', body='')
    return data


def with_category(category, count, prompt=None):
    return unwritten(category_deck(catalogue.get(category), count, 'uz', prompt))


def outlined(data, headings, **fields):
    """`data` as the outline step of the website leaves it: `headings` typed over its slides, None for one left open."""
    for section, heading in zip(data['content']['sections'], headings):
        if heading is not None:
            section.update(heading=heading, **fields)
    return data


def plan_of(body):
    fields = body['text']['format']['schema']['properties']['sections']['items']['properties']
    rows = []
    for section in sent(body)['outline']['sections']:
        anchor, material, aside, heading, layout, _, _ = SLIDES_OF[section['id']]
        row = {'id': section['id'], 'point': '', 'anchor': anchor, 'material': material, 'aside': aside, 'heading': heading, 'layout': layout,
               'image_query': ''}
        rows.append({key: row[key] for key in fields})
    return {'points': ['bitta buta', 'dengiz yo‘li', 'soliq', 'Xulosa: ishlov va yo‘l'], 'title': 'Choy yo‘li', 'sections': rows}


def parts_of(body):
    return reply(body, {section['id']: dict(zip(('heading', 'layout', 'body', 'notes'), SLIDES_OF[section['id']][3:]))
                        for section in sent(body)['outline']['sections']}, title='Choy yo‘li')


def answering(calls, **answers):
    """The fake model of a deck's job: {format name: its answer, or a function of the body}; the plan and the parts are
    the tea deck's. Every request is kept in `calls` as (format name, body)."""
    known = {'deck_study': STUDIED, 'plan': plan_of, 'document': parts_of, **answers}

    def answer(body, number):
        name = body['text']['format']['name']
        calls.append((name, body))
        given = known[name]
        return given(body) if callable(given) else given
    return answer


def generated(monkeypatch, data, *, config=None, facts=None, **answers):
    """(what provider.generate gives for `data`, the calls it made); `facts`: what a look-up finds, None for none."""
    calls = []
    model(monkeypatch, answering(calls, **answers))
    if facts is not None:
        monkeypatch.setattr(research, 'wanted', lambda *_: True)

        def look(config, data, *rest, **more):
            calls.append(('look-up', data))
            return copy.deepcopy(facts)
        monkeypatch.setattr(research, 'run', look)
    made, _ = provider.generate({**CONFIG, 'mode': 'openai', **(config or {})}, data, SLIDES, 'not-a-job', token_limit=120_000)
    return made, calls


# ---------------------------------------------------------------- which documents


@pytest.mark.parametrize('changes, new', [
    ({}, True), ({'output_locale': 'ru'}, False), ({'output_locale': 'en'}, False), ({'output_format': 'pdf'}, False),
    ({'revision': {'request': 'Slayd qo‘shing'}}, False)])
def test_only_a_new_deck_in_uzbek_is_made_this_way(changes, new):
    data = {**new_deck(), **changes}
    assert uzbek_deck.applies(data) is new
    assert uzbek_deck.planned({'mode': 'openai'}, data, SLIDES) is new
    assert not uzbek_deck.planned({'mode': 'local_fixture'}, data, SLIDES)
    assert not uzbek_deck.planned({'mode': 'openai'}, data, 'ai.outline')


def test_a_plan_and_a_part_in_another_language_say_nothing_of_it():
    for locale in ('ru', 'en'):
        for data in (new_deck(10, locale=locale), {**new_deck(10, locale=locale), '_plan': True}):
            body = provider.request_body(CONFIG, data, SLIDES)
            assert 'anchor' not in json.dumps(body['text']) and strategies.for_writer(None)[:60] not in body['instructions']


# ---------------------------------------------------------------- settling what the deck is


def test_the_first_call_chooses_from_the_lists_and_asks_what_to_look_up_only_when_something_will_be():
    asking, plain = (uzbek_deck.study_body(CONFIG, new_deck(), searching) for searching in (True, False))
    brief = plain['text']['format']['schema']['properties']['brief']['properties']
    assert brief['subject']['enum'] == list(strategies.SUBJECTS) and brief['purpose']['enum'] == list(strategies.PURPOSES)
    assert set(plain['text']['format']['schema']['properties']) == {'brief', 'scope'}
    assert set(asking['text']['format']['schema']['properties']) == {'brief', 'scope', 'searches'}
    assert uzbek_deck.LOOK_UP in asking['instructions'] and uzbek_deck.LOOK_UP not in plain['instructions']
    assert json.loads(plain['input'])['slides'] == 6 and json.loads(plain['input'])['request'] == TEA


@pytest.mark.parametrize('studied, subject, purpose', [
    (STUDIED, 'general', 'university'), (None, 'general', 'university'), ({'brief': 'nonsense'}, 'general', 'university'),
    ({'brief': {'subject': 'law', 'purpose': 'seminar'}, 'scope': 'Аренда шартномаси'}, 'law', 'seminar'),
    ({'brief': {'subject': 'alchemy', 'purpose': 'party'}}, 'general', 'university')])
def test_whatever_the_first_call_answers_the_deck_has_a_subject_and_a_purpose(studied, subject, purpose):
    effective = {}
    uzbek_deck.settle(effective, studied)
    assert (effective['_deck_brief']['subject'], effective['_deck_brief']['purpose']) == (subject, purpose)
    assert not any('Ѐ' <= letter <= 'ӿ' for letter in effective['_scope'])


@pytest.mark.parametrize('subject, purpose, waits', [
    ('history', 'university', True), ('literature', 'school', True), ('law', 'seminar', True), ('science', 'research', True),
    ('economics', 'university', False), ('language', 'lesson', False), ('general', 'work', False)])
def test_a_deck_made_of_dates_words_and_articles_waits_for_what_is_looked_up(subject, purpose, waits):
    assert uzbek_deck.waits({**new_deck(), '_deck_brief': {'subject': subject, 'purpose': purpose}}) is waits


@pytest.mark.django_db
def test_history_is_planned_from_what_was_found_and_a_deck_that_needs_none_beside_its_look_up(monkeypatch):
    history = {**STUDIED, 'brief': {**BRIEF, 'subject': 'history'}, 'searches': [{'query': 'choy tarixi', 'need': 'yillar'}]}
    made, calls = generated(monkeypatch, new_deck(), facts=FACTS, deck_study=history)
    assert [name for name, _ in calls][:3] == ['deck_study', 'look-up', 'plan']
    asked = dict(calls)['look-up']
    assert asked['_searches'] == history['searches'] and asked['_scope'] == STUDIED['scope']
    assert [fact['fact'] for fact in sent(calls[2][1])['researched_facts']] == [fact['fact'] for fact in FACTS]
    assert made['research'] == FACTS
    general = {**STUDIED, 'searches': [{'query': 'choy solig‘i', 'need': 'foizlar'}]}
    _, calls = generated(monkeypatch, new_deck(), facts=FACTS, deck_study=general)
    assert 'researched_facts' not in sent(dict(calls)['plan'])


def test_a_lesson_is_a_lesson_whatever_the_first_call_took_it_for():
    """Where that call failed or said “school”, the notes a teacher reads from were put right into a student's talk."""
    for studied in (None, {'brief': {**BRIEF, 'purpose': 'school'}}):
        lesson, topic = with_category('slides.dars', 10), with_category('slides.mavzu', 10)
        uzbek_deck.settle(lesson, studied)
        uzbek_deck.settle(topic, studied)
        assert lesson['_deck_brief']['purpose'] == 'lesson' != topic['_deck_brief']['purpose']


def test_what_the_first_call_settled_is_spelled_as_everything_else_is():
    """Its index is shown to every writer, and a word it put in Cyrillic came back on a slide."""
    data = {}
    uzbek_deck.settle(data, {'brief': {**BRIEF, 'audience': "2-kurs talabalari, tarix fakul'teti", 'message': 'Choyning narxini йўл belgilagan.'},
                             'scope': "Camellia sinensis,  Тomas Garvey, 1784-yil solig'i, ma'lumot"})
    assert data['_scope'] == 'Camellia sinensis, Tomas Garvey, 1784-yil solig‘i, maʼlumot'
    assert data['_deck_brief']['message'] == 'Choyning narxini yo‘l belgilagan.'
    assert not re.search("[Ѐ-ӿ']", json.dumps(data, ensure_ascii=False)) and data['_deck_brief']['subject'] == 'general'
    uzbek_deck.settle(data, None)
    assert data == {'_deck_brief': strategies.known(None), '_scope': ''}


# ---------------------------------------------------------------- the plan and the parts


@pytest.mark.django_db
def test_a_deck_is_settled_planned_and_written_in_parts_that_know_what_the_others_tell(monkeypatch):
    made, calls = generated(monkeypatch, new_deck())
    assert [name for name, _ in calls] == ['deck_study', 'plan', 'document', 'document']
    plan, first, second = (body for _, body in calls[1:])
    fields = list(plan['text']['format']['schema']['properties']['sections']['items']['properties'])
    assert fields[:6] == ['id', 'point', 'anchor', 'material', 'aside', 'heading'], 'a headline is written after what it is about'
    assert sent(plan)['scope'] == STUDIED['scope'] and strategies.SUBJECTS['general'].anchor in plan['instructions']
    parts = [sent(body) for body in (first, second)]
    assert [[section['id'] for section in part['outline']['sections']] for part in parts] == [['s1', 's2', 's3'], ['s4', 's5', 's6']]
    assert parts[0]['document_plan'] == parts[1]['document_plan']
    assert parts[0]['document_plan'][3].startswith('Soliq tushgach, choy oddiy uyga kirib bordi — 1784-yil; soliq 119 foizdan')
    assert parts[1]['outline']['sections'][0]['aside'] == 'kontrabandachilar qayiqlarini sotib yuborgan'
    # A piece of a plan's note that slid into Cyrillic is told to nobody, and what a slide stands on is always there.
    assert 'choy oddiy uyga kirgan' in parts[1]['outline']['sections'][0]['material']
    assert not any('Ѐ' <= letter <= 'ӿ' for letter in second['input'])
    assert 'material' not in parts[1]['outline']['sections'][2], 'a thank-you has nothing to tell'
    # The deck is on tea, and so is the general sample: its writers are shown another.
    shown = {name: sample.slide in first['instructions'] for name, sample in strategies.SAMPLES.items()}
    assert [name for name, there in shown.items() if there] == ['history'] and strategies.SAMPLES['history'].slide not in plan['instructions']
    assert made['title'] == 'Choy yo‘li' and [section['id'] for section in made['sections']] == list(SLIDES_OF)
    assert made['deck_plan']['brief'] == strategies.known(BRIEF)
    told = made['deck_plan']['materials']
    assert told['s3'][0].startswith('1610-yil; gollandlar') and told['s4'][1] and 's6' not in told


@pytest.mark.django_db
def test_each_fact_is_shown_to_the_part_whose_slide_it_belongs_to(monkeypatch):
    made, calls = generated(monkeypatch, new_deck(), facts=FACTS,
                            deck_study={**STUDIED, 'brief': {**BRIEF, 'subject': 'history'}, 'searches': []})
    first, second = (sent(body) for name, body in calls if name == 'document')
    assert [fact['fact'] for fact in first['researched_facts']] == [FACTS[1]['fact']]
    assert [fact['fact'] for fact in second['researched_facts']] == [FACTS[0]['fact']]
    assert {name: [fact['fact'] for fact in facts] for name, facts in made['deck_plan']['facts'].items()} == {
        's3': [FACTS[1]['fact']], 's4': [FACTS[0]['fact']]}


@pytest.mark.django_db
@pytest.mark.parametrize('failing', ['deck_study', 'plan'])
def test_a_deck_whose_first_calls_give_nothing_is_written_all_the_same(monkeypatch, failing):
    made, calls = generated(monkeypatch, new_deck(), **{failing: {'nonsense': True}})
    assert [section['heading'] for section in made['sections']][1:3] == [SLIDES_OF['s2'][3], SLIDES_OF['s3'][3]]
    assert made['deck_plan']['brief']['subject'] == 'general'
    if failing == 'plan':
        assert [name for name, _ in calls].count('document') == 1, 'written in one call, as decks were'


@pytest.mark.django_db
def test_a_whole_job_keeps_none_of_its_plan_with_the_customer_s_draft(settings, monkeypatch):
    settings.DEBUG = True
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': CONFIG['model'], 'api_key': 'sk-offline-test-only', 'parallel_parts': 'true'})
    calls = []
    model(monkeypatch, answering(calls))
    made = create_draft(customer, {'feature_id': SLIDES, 'prompt': TEA, 'output_locale': 'uz', 'options': {'pages': 6}})
    quote = generation_quote(customer, made.id, made.version)
    job, _ = submit_job(customer, quote.id, 'uzbek-deck')
    job = execute_job(job.id)
    assert job.status == 'succeeded', job.error_code
    assert [name for name, _ in calls] == ['deck_study', 'plan', 'document', 'document']
    assert sorted(ProviderAttempt.objects.filter(job=job).values_list('stage', flat=True)) == ['deck_study', 'generate', 'generate', 'plan']
    kept = GenerationDraft.objects.get()
    text = json.dumps(unpack(kept.encrypted_data), ensure_ascii=False) + json.dumps(draft_data(kept), ensure_ascii=False)
    for name in ('_deck_brief', '_scope', 'deck_plan', '"material"', '"aside"', '"anchor"', 'kesilgan olma ham'):
        assert name not in text, name


# ---------------------------------------------------------------- what the customer settled


TYPED = ['Choy tarixi', None, 'Choyning Yevropaga kelishi', None, 'Yakuniy fikrlar', None]


@pytest.mark.django_db
@pytest.mark.parametrize('category', [None, 'slides.mavzu'])
@pytest.mark.parametrize('config', [{}, {'parallel_parts': True}])
def test_the_headlines_a_customer_wrote_in_the_outline_stand_whatever_is_planned_or_written(monkeypatch, category, config):
    """All five and all ten were gone from the decks of two customers' approved outlines (24 December 2026)."""
    data = outlined(with_category(category, 6) if category else new_deck(), TYPED, body='Garvey qahvaxonasi haqida ham ayting.')
    made, calls = generated(monkeypatch, data, config=config)
    headings = {section['id']: section['heading'] for section in made['sections']}
    assert [headings[name] for name in ('s1', 's3', 's5')] == [TYPED[0], TYPED[2], TYPED[4]]
    assert made['deck_plan']['typed'] == ['s1', 's3', 's5'], 'and the review leaves them'
    study, plan, part = calls[0][1], calls[1][1], sent(calls[2][1])
    assert uzbek_deck.OUTLINED in study['instructions']
    assert json.loads(study['input'])['outline'] == [
        f'{number}. {TYPED[number - 1]}: Garvey qahvaxonasi haqida ham ayting.' for number in (1, 3, 5)]
    assert sent(plan)['writing_guidance'].endswith(uzbek_deck.STANDING)
    assert [part['outline']['sections'][2]['heading'], part['document_plan'][2].partition(' — ')[0]] == [TYPED[2]] * 2
    # The slides they left open are the plan's to name.
    if not category:
        assert (headings['s2'], headings['s4']) == (SLIDES_OF['s2'][3], SLIDES_OF['s4'][3])


@pytest.mark.django_db
def test_the_headlines_of_an_outline_stand_when_the_plan_fails_too(monkeypatch):
    made, calls = generated(monkeypatch, outlined(new_deck(), TYPED), plan={'nonsense': True})
    assert [name for name, _ in calls].count('document') == 1
    assert [section['heading'] for section in made['sections']][::2] == TYPED[::2]


@pytest.mark.django_db
def test_a_headline_the_customer_typed_outlasts_the_last_repair_of_its_slide(settings, monkeypatch):
    data = outlined(new_deck(), TYPED)
    content = {**data['content'], 'sections': [
        {**section, 'heading': SLIDES_OF[section['id']][3], 'body': 'Matn.'} for section in data['content']['sections']]}
    content['sections'] = uzbek_deck.put_back(content['sections'], uzbek_deck.standing(data))
    monkeypatch.setattr(provider, 'generate', lambda *args, **kwargs: (
        {'title': 'x', 'sections': [{'id': name, 'heading': 'Boshqa sarlavha', 'body': 'Yozildi.'} for name in ('s3', 's4')]}, {}))
    monkeypatch.setattr(ProviderUsage.objects, 'create', lambda **_: None)
    report = quality.Report()
    for name in ('s3', 's4'):
        report.add('empty_section', name)
    job = types.SimpleNamespace(id='job-1', account=paid(settings, account()), feature_id=SLIDES, quote=types.SimpleNamespace(
        policy={'generation_bounds': {'input_tokens': 50_000}}))
    after, outcome = quality.repair(CONFIG, data, content, report, job=job)
    assert outcome == 'repaired' and [after['sections'][at]['body'] for at in (2, 3)] == ['Yozildi.'] * 2
    assert [after['sections'][at]['heading'] for at in (2, 3)] == [TYPED[2], 'Boshqa sarlavha']


@pytest.mark.parametrize('headings, stands', [
    # Typed in the older alphabet, and set in this one.
    (['Чой тарихи ва савдоси', 'Чой қандай тайёрланади', 'Чойнинг Европага келиши', None, None, None],
     {'s1': 'Choy tarixi va savdosi', 's2': 'Choy qanday tayyorlanadi', 's3': 'Choyning Yevropaga kelishi'}),
    (['Кириш', 'Мақсад', 'Тариф', 'Бозор', None, 'Хулоса'],
     {'s1': 'Kirish', 's2': 'Maqsad', 's3': 'Tarif', 's4': 'Bozor', 's6': 'Xulosa'}),
    # A deck in Uzbek has no letters for a Russian headline, and those beside it stay.
    (['История чая', 'Как чай попал в Европу', 'Почему чай стал таким дешёвым', None, None, None], {}),
    (['Kirish', 'Введение в тему', None, 'Анализ рынка', None, 'Xulosa'], {'s1': 'Kirish', 's6': 'Xulosa'}),
    (['Введение', None, None, None, None, None], {}), (['Методы', 'Итог', None, None, None, None], {}),
    # A lesson of English has its rules in English, and a talk on programming its terms.
    (['Was / were', 'Was: I, he, she, it', 'Were: you, we, they', 'Was he / were they?', None, 'Uyga vazifa'],
     {'s1': 'Was / were', 's2': 'Was: I, he, she, it', 's3': 'Were: you, we, they', 's4': 'Was he / were they?', 's6': 'Uyga vazifa'}),
    (['Python dasturlash tili', 'Data types', 'Loops: for and while', None, None, None],
     {'s1': 'Python dasturlash tili', 's2': 'Data types', 's3': 'Loops: for and while'}),
    ([None] * 6, {})])
def test_an_outline_stands_in_the_language_of_its_deck(headings, stands):
    """Six headlines typed over a Russian chapter, or in a lesson of English, were taken for another deck's and lost."""
    data = outlined(new_deck(), headings, body='Чай пришёл в Европу морем, и его продавали в аптеках как лекарство.')
    assert {name: one['heading'] for name, one in uzbek_deck.standing(data).items()} == stands
    assert ('outline' in json.loads(uzbek_deck.study_body(CONFIG, data, False)['input'])) is bool(stands)


def test_a_deck_already_made_is_planned_anew_and_a_layout_stands_only_where_somebody_chose_it():
    data = outlined(new_deck(), TYPED)
    assert uzbek_deck.standing({**data, '_render': {'design': 'x'}}) == {}
    data['content']['sections'][1]['layout'] = 'table'
    assert uzbek_deck.standing(data)['s2'] == {'layout': 'table'}
    lesson = with_category('slides.dars', 10)
    assert lesson['content']['sections'][3]['layout'] and uzbek_deck.standing(lesson) == {}, 'the draft seeds each slot\'s first'
    lesson['content']['sections'][3]['layout'] = 'quote'
    assert uzbek_deck.standing(lesson) == {'s4': {'layout': 'quote'}}


def test_text_a_draft_was_filled_with_from_a_source_does_not_say_what_language_its_outline_is_in():
    from apps.studio.revisions import source_seed
    data = outlined(new_deck(source_text='Чай пришёл в Европу морем. ' * 20), TYPED)
    for section in data['content']['sections']:
        section['body'] = 'Чай пришёл в Европу морем, и его продавали в аптеках как лекарство от всех болезней.'
    data['_source_seed'] = source_seed(data)
    assert set(uzbek_deck.standing(data)) == {'s1', 's3', 's5'}


@pytest.mark.parametrize('prompt, stands', [('Презентация о чае, 6 слайдов', {}), (TEA, {'s1': 'Limon', 's2': 'Bozor'})])
def test_headlines_that_tell_no_language_are_read_as_the_request_is(prompt, stands):
    data = outlined(new_deck(prompt=prompt), ['Лимон', 'Бозор', None, None, None, None])
    assert {name: one['heading'] for name, one in uzbek_deck.standing(data).items()} == stands


@pytest.mark.django_db
def test_the_headlines_of_a_deck_put_into_uzbek_since_are_worded_anew_but_those_typed_after_it(settings):
    """The plan was told that “How tea came to Europe” stands, in a deck its customer had turned into Uzbek; and a deck
    turned into Uzbek and back keeps its own."""
    from apps.studio.domain import update_draft
    settings.DEBUG = True
    save_config('ai', {**CONFIG, 'mode': 'openai', 'images_per_document': 0, 'parallel_parts': 'true'})
    customer = account(7421)
    customer.plan = 'premium'
    customer.save()
    draft_ = create_draft(customer, {'feature_id': SLIDES, 'title': '', 'prompt': 'The history of tea, 6 slides', 'output_format': 'pptx',
                                     'output_locale': 'en', 'options': {'pages': 6}})

    def saved(**fields):
        update_draft(customer, draft_.id, {'version': GenerationDraft.objects.get(pk=draft_.pk).version, **fields})
        row = GenerationDraft.objects.get(pk=draft_.pk)
        assert '_worded_in' not in draft_data(row)
        return unpack(row.encrypted_data)

    def outline(data, **typed):
        return [{'id': section['id'], 'title': typed.get(section['id'], section['heading']), 'body': ''} for section in data['content']['sections']]
    data = saved(outline=outline(unpack(draft_.encrypted_data), s2='How tea came to Europe', s3='Why the tax was cut'))
    assert '_worded_in' not in data
    data = saved(output_locale='uz')
    assert data['_worded_in'] == {'s2': 'en', 's3': 'en'} and uzbek_deck.standing(data) == {}
    # The website sends the whole outline with every save: what was not typed over is still the earlier deck's.
    data = saved(outline=outline(data, s3='Soliq nega tushirildi'))
    assert data['_worded_in'] == {'s2': 'en'} and uzbek_deck.standing(data) == {'s3': {'heading': 'Soliq nega tushirildi'}}
    assert '_worded_in' in saved(title='Choy') and saved(output_locale='en')['_worded_in'] == {'s3': 'uz'}


@pytest.mark.django_db
@pytest.mark.parametrize('locale, prompt', [('ru', 'История чая. Презентация, 4 слайда'), ('en', 'The history of tea, 4 slides')])
def test_uzbek_headlines_typed_before_the_deck_was_put_into_uzbek_stand(settings, locale, prompt):
    """Six Uzbek headlines, saved while the draft was still taken for Russian, were all worded anew by the plan."""
    from apps.studio.domain import update_draft
    settings.DEBUG = True
    save_config('ai', {**CONFIG, 'mode': 'openai', 'images_per_document': 0, 'parallel_parts': 'true'})
    customer = account(7422)
    draft_ = create_draft(customer, {'feature_id': SLIDES, 'title': '', 'prompt': prompt, 'output_format': 'pptx',
                                     'output_locale': locale, 'options': {'pages': 4}})

    def saved(**fields):
        update_draft(customer, draft_.id, {'version': GenerationDraft.objects.get(pk=draft_.pk).version, **fields})
        return unpack(GenerationDraft.objects.get(pk=draft_.pk).encrypted_data)
    typed = ['Choy yo‘li', 'Choyning Yevropaga kelishi', 'Soliq va kontrabanda', 'Xulosa']
    names = [section['id'] for section in unpack(draft_.encrypted_data)['content']['sections']]
    saved(outline=[{'id': name, 'title': title, 'body': ''} for name, title in zip(names, typed)])
    data = saved(output_locale='uz', options={'pages': 4, 'locale_chosen': True})
    assert data['output_locale'] == 'uz' and '_worded_in' not in data and [one['heading'] for one in uzbek_deck.standing(data).values()] == typed
    # English words in them are the subject's: every save read these as an English deck's, and the plan replaced them all.
    typed = ['There is va there are', 'Is there? Are there?', 'Internet of Things nima?', 'Uyga vazifa']
    saved(outline=[{'id': name, 'title': title, 'body': ''} for name, title in zip(names, typed)])
    data = saved(title='Dars')
    assert '_worded_in' not in data and [one['heading'] for one in uzbek_deck.standing(data).values()] == typed
    saved(output_locale='ru', options={'pages': 4, 'locale_chosen': True})
    data = saved(output_locale='uz', options={'pages': 4, 'locale_chosen': True})
    assert '_worded_in' not in data and [one['heading'] for one in uzbek_deck.standing(data).values()] == typed


# ---------------------------------------------------------------- decks made from the customer's own text


CHAPTERS = [f'{number}-bob. Choy {1700 + number}-yilda {number}-shaharga yetib kelgan.\n' + 'U yerda narxi arzon edi. ' * 40
            for number in range(1, 21)]


@pytest.mark.parametrize('category', [None, 'slides.mavzu', 'slides.dars'])
def test_a_deck_made_from_a_text_is_indexed_and_planned_from_that_text(category):
    """Of a text in twenty chapters the first call saw four and made an index of the topic, and the plan was told to follow
    the index and to fill every slide with what a specialist knows; neither was told that there was a text."""
    text, prompt = '\n'.join(CHAPTERS), 'Shu matn asosida 10 ta slayd tayyorlang, matndan tashqariga chiqmang'
    data = with_category(category, 10, prompt) if category else new_deck(10, prompt)
    # The website and the bot have no place for a text but the request.
    for given in ({'source_text': text}, {'excerpts': [{'asset_id': 'a', 'page': 1, 'text': text}]}, {'prompt': f'{prompt}\n\n{text}'}):
        made = {**copy.deepcopy(data), **given}
        study = uzbek_deck.study_body(CONFIG, made, True)
        assert sent(study).get('customer_text') == (None if 'prompt' in given else text.strip()) and text.strip() in study['input'].replace('\\n', '\n')
        assert uzbek_deck.FROM_TEXT in study['instructions']
        plan = sent(provider.request_body(CONFIG, {**made, '_stage': 'plan', '_deck_brief': strategies.known(None)}, SLIDES))
        assert 'the points follow what they tell, and every material is taken from them first' in plan['writing_guidance']
        assert 'the rest of every material is what you know' not in plan['writing_guidance']
        assert uzbek_deck.SOURCED in guided(made, 0, 3)
    asked = uzbek_deck.study_body(CONFIG, data, True)
    assert 'customer_text' not in sent(asked) and uzbek_deck.FROM_TEXT not in asked['instructions']
    plan = sent(provider.request_body(CONFIG, {**data, '_stage': 'plan', '_deck_brief': strategies.known(None)}, SLIDES))
    assert uzbek_deck.SOURCED not in guided(data, 0, 3) and 'the rest of every material is what you know' in plan['writing_guidance']


def test_a_text_longer_than_the_first_call_reads_is_read_from_its_beginning_to_its_end():
    text = '\n'.join(f'{number}-xat. ' + 'Choy karvon bilan keldi. ' * 20 for number in range(1, 401))
    shown = uzbek_deck._steps(text)
    assert len(text) > 3 * uzbek_deck.SOURCE_CHARS and 0.9 * uzbek_deck.SOURCE_CHARS < len(shown) <= 1.01 * uzbek_deck.SOURCE_CHARS
    pieces = shown.split(' … ')
    places = [text.index(piece[:12]) for piece in pieces]
    assert len(pieces) == 40 and places == sorted(places) and places[0] == 0 and places[-1] > 0.95 * len(text)
    # Each from the head of a letter, and none much further from the last than any other.
    assert all(re.match(r'\d+-xat', piece) for piece in pieces)
    assert max(later - earlier for earlier, later in zip(places, places[1:])) < 1.4 * len(text) / 40
    assert uzbek_deck._steps('Choy') == 'Choy' and len(uzbek_deck._steps('x' * 200_000)) <= uzbek_deck.SOURCE_CHARS + 200


def test_a_deck_of_the_customer_s_own_facts_is_told_of_their_text_as_before():
    data = {**with_category('slides.himoya', 12), 'source_text': 'Choy solig‘i haqidagi bitiruv ishi. ' * 200}
    study = uzbek_deck.study_body(CONFIG, data, True)
    assert len(sent(study)['customer_text']) == research.CUSTOMER_TEXT_CHARS and uzbek_deck.FROM_TEXT not in study['instructions']
    assert uzbek_deck.OWN in guided(data, 0, 3) and uzbek_deck.SOURCED not in guided(data, 0, 3)


# ---------------------------------------------------------------- decks of the customer's own facts


@pytest.mark.parametrize('category, count, prompt', [
    ('slides.hisobot', 8, None), ('slides.kompaniya', 8, None), ('slides.pitch', 12, None),
    ('slides.tadbir.pedkengash', 10, 'Pedagogik kengash: 1-chorak yakunlari va davomat'),
    ('slides.tadbir.ota_onalar', 5, 'Ota-onalar yig‘ilishi: 1-chorak yakunlari')])
def test_a_deck_around_the_customer_s_few_figures_is_made_as_before(category, count, prompt):
    """Judges who did not know which was which liked a report, a company's profile and a pitch made this way no better than
    those of before, two decks of each (25 December 2026). Only a thesis defence, whose category has Uzbek rows, is."""
    from apps.studio import deck_review
    from apps.studio.categories.prompting import UZBEK_DECK
    data = with_category(category, count, prompt)
    assert uzbek_deck.customers(data) and not uzbek_deck.applies(data)
    assert not uzbek_deck.planned(CONFIG, data, SLIDES) and not deck_review.budget(data)
    part = provider.request_body(CONFIG, data, SLIDES, (0, 3))
    asked = part['instructions'] + sent(part)['writing_guidance']
    assert UZBEK_DECK in asked and provider.UZBEK_LINES in asked
    for text in (uzbek_deck.OWN, uzbek_deck.SLIDE, uzbek_deck.ITS_SIZES, uzbek_deck.SETTLED_PHOTOS):
        assert text not in asked, text[:60]
    assert uzbek_deck.applies(with_category('slides.himoya', count))


@pytest.mark.parametrize('count', [5, 8, 12, 20])
def test_a_deck_only_the_customer_can_fill_is_planned_by_its_headlines_and_made_no_material(count):
    """Its plan was asked for “exactly 0 lines” of points and, on every slide, for what a specialist knows of the topic."""
    data = with_category('slides.himoya', count)
    assert uzbek_deck.planned_by(data) is None and uzbek_deck.applies(data)
    data['_deck_brief'] = {'subject': 'economics', 'purpose': 'research'}
    plan = provider.request_body(CONFIG, {**copy.deepcopy(data), '_stage': 'plan'}, SLIDES)
    assert list(plan['text']['format']['schema']['properties']['sections']['items']['properties']) == [
        'id', 'heading', 'layout', 'image_query']
    asked = plan['instructions'] + sent(plan)['writing_guidance']
    for word in ('anchor', 'as a specialist', 'points first', 'subject is economics'):
        assert word not in asked, word
    # The first call is asked for no index of a topic, and a look-up is not waited for: nothing is planned from it.
    study = uzbek_deck.study_body(CONFIG, data, True)
    assert set(study['text']['format']['schema']['properties']) == {'brief', 'searches'}
    assert uzbek_deck.INDEX not in study['instructions'] and uzbek_deck.LOOK_UP not in study['instructions']
    assert not uzbek_deck.waits(data)
    # Its parts are still written in finished Uzbek, but told that nothing is made up: a thesis on bookkeeping was asked for
    # "one small numerical example carried through the slides", and in the same call for a reason, an example and what a
    # listener would object to, beside its category's rule that every fact is the customer's.
    for span in ((0, 3), (max(0, count - 3), count)):
        part = provider.request_body(CONFIG, data, SLIDES, span)
        asked = part['instructions'] + sent(part)['writing_guidance']
        assert uzbek_deck.OWN in asked and 'no example, sum or case is made up' in asked
        for text in (strategies.SUBJECTS['economics'].matter, strategies.SAMPLES['economics'].notes, uzbek_deck.SLIDE,
                     uzbek_deck.NOTES[:60], uzbek_deck.CONCLUSION, 'written from its material in outline'):
            assert text not in asked, text[:60]


@pytest.mark.parametrize('category', ['slides.mavzu', 'slides.dars', 'slides.tadbir.bayram', 'slides.tadbir.ota_onalar',
                                      'slides.tadbir.pedkengash', 'slides.tadbir.tarbiyaviy_soat', None])
def test_every_other_deck_is_planned_by_what_its_slides_tell(category):
    data = with_category(category, 12) if category else new_deck(12)
    assert uzbek_deck.planned_by(data).telling >= 3
    asked = guided(data, 0, 3)
    assert uzbek_deck.SLIDE in asked and uzbek_deck.OWN not in asked and 'written from its material in outline' in asked


def test_a_slide_for_the_customer_s_figures_is_given_nothing_of_the_plan_s_own():
    data = with_category('slides.mavzu', 10, 'Choy haqida taqdimot. Raqamlar: 2023-yil 12 tonna, 2024-yil 15 tonna.')
    by = uzbek_deck.shape(data)
    assert by.theirs, 'a slide of figures'
    asked = uzbek_deck.plan_guidance(10, '', 10, by)
    assert asked.count('source customer') == 2
    assert 'source customer' not in uzbek_deck.plan_guidance(10, '', 10, uzbek_deck.shape(with_category('slides.mavzu', 10)))
    plan = {'sections': [{'id': section['id'], 'anchor': '1610-yil', 'material': 'gollandlar olib kelgan', 'aside': 'Garvey',
                          'heading': 'Choy yo‘li', 'layout': 'paragraph', 'image_query': ''} for section in data['content']['sections']]}
    uzbek_deck.take(data, plan)
    empty = {section['id'] for section in data['content']['sections'] if 'material' not in section and 'aside' not in section}
    assert empty == {'s1', 's10', *by.theirs}


@pytest.mark.parametrize('category, thanks', [
    ('slides.mavzu', True), ('slides.himoya', True), ('slides.tadbir.ota_onalar', True),
    # A company's contacts and the wish a holiday closes on are said, not thanked with; a lesson of ten ends on its marks.
    ('slides.kompaniya', False), ('slides.tadbir.bayram', False), ('slides.dars', False)])
def test_only_the_last_words_of_a_template_thank_the_listeners(category, thanks):
    assert uzbek_deck.shape(with_category(category, 10)).thanks is thanks


@pytest.mark.parametrize('category, count, stating', [
    ('slides.himoya', 12, {'dolzarblik'}), ('slides.tadbir.ota_onalar', 10, {'mavzu'}),
    ('slides.tadbir.pedkengash', 12, {'mohiyati', 'bayon'})])
def test_what_is_looked_up_for_a_deck_of_the_customer_s_own_facts_goes_to_the_slides_that_may_state_it(category, count, stating):
    """Three facts found for a thesis's first slide stood on its results, blanked: “____-yilda … ____ dollarga yetdi”."""
    data = with_category(category, count)
    by, slots = uzbek_deck.shape(data), named_slots(data)
    # Every other slide of the deck has the words of the facts.
    for section in data['content']['sections']:
        section['heading'] = 'Natija' if section['id'] in by.stating else 'Choy solig‘i 1784-yilda, Garvey qahvaxonasi'
    dealt = uzbek_deck.deal([fact('Choy solig‘i 1784-yilda tushgan.'), fact('Garvey qahvaxonasida choy sotilgan.')], data)
    assert {slots[name] for name in dealt} == stating and sum(map(len, dealt.values())) == 2
    assert uzbek_deck.shape(with_category('slides.mavzu', 12)).stating is None


def named_slots(data):
    """{section id: the slot it is} of a category deck."""
    return {use.section_id: use.part['id'] for use in
            skeleton.parts(catalogue.of(data), len(data['content']['sections']), skeleton.cues_of(data))}


@pytest.mark.parametrize('category, count, telling, others', [
    ('slides.dars', 10, ('tarif', 'bayon'), {'savollar', 'uyga_vazifa'}),
    ('slides.tadbir.bayram', 10, ('mohiyat', 'rasm'), {'tilak'}),
    ('slides.tadbir.pedkengash', 12, ('mohiyati', 'bayon'), {'takliflar', 'qaror'}),
    ('slides.tadbir.ota_onalar', 10, ('mavzu',), {'iltimoslar'}),
    ('slides.tadbir.tarbiyaviy_soat', 12, ('bayon', 'rasm'), {'savol'})])
def test_the_slides_that_ask_propose_or_wish_are_not_planned_to_teach(category, count, telling, others):
    """The quiz and the wishes of a holiday, and the proposals of a teachers' council, were each given a point of the topic
    with a fact of its own to stand on, and the slides that tell it had fewer (24 December 2026)."""
    data = with_category(category, count)
    plan, slots = uzbek_deck.planned_by(data), named_slots(data)
    assert plan.teaches == telling and plan.telling == sum(name in telling for name in slots.values()), slots
    assert others <= set(slots.values())
    asked = uzbek_deck.plan_guidance(count, '', count, plan)
    named = telling[0] if len(telling) == 1 else f'{telling[0]} or {telling[1]}'
    assert f'exactly {plan.telling} line' in asked and f'one for each slide whose slot in parts is {named}, for no other' in asked
    assert 'ask, set, name, propose or decide, and an empty anchor' in asked
    # What was looked up is for the slides that tell too, whatever words stand on the others.
    if plan.stating is None:
        sections = data['content']['sections']
        for section in sections:
            section.update(heading='Bog‘ manzarasi', material='tog‘ yonbag‘ri')
        for tells in (False, True):
            one = next(section for section in sections[1:] if (slots[section['id']] in telling) is tells)
            one.update(heading='Garvey qahvaxonasi', material='Garvey qahvaxonasi 1657-yilda')
            dealt = uzbek_deck.deal([fact('Garvey qahvaxonasida 1657-yilda choy sotilgan.')], data)
            assert list(dealt) == ([one['id']] if tells else [])


@pytest.mark.parametrize('count', [3, 4])
def test_a_class_hour_too_short_to_tell_anything_is_planned_by_its_headlines(count):
    """Its plan was asked for “exactly 0 lines” and told that every slide holds only what the others taught."""
    data = with_category('slides.tadbir.tarbiyaviy_soat', count)
    assert uzbek_deck.shape(data).telling == 0 and uzbek_deck.planned_by(data) is None and not uzbek_deck.customers(data)
    data['_deck_brief'] = strategies.known({'subject': 'society', 'purpose': 'school'})
    plan = provider.request_body(CONFIG, {**copy.deepcopy(data), '_stage': 'plan'}, SLIDES)
    assert 'exactly 0' not in plan['input'] and 'anchor' not in json.dumps(plan['text'])
    # It is no deck of the customer's own facts: its writers are told what its subject is made of.
    part = provider.request_body(CONFIG, data, SLIDES, (0, count))
    assert strategies.SUBJECTS['society'].matter in part['instructions'] and uzbek_deck.OWN not in part['input']
    assert uzbek_deck.planned_by(with_category('slides.tadbir.tarbiyaviy_soat', 5)).telling == 1


def test_a_deck_written_one_call_after_another_is_given_the_time_of_all_of_them():
    """Quoted as one call, ten slides were four and more before them: with parallel parts switched off and a slow provider
    the job ran out of time and failed."""
    from apps.studio.provider import call_budget
    one_by_one, side_by_side = {**CONFIG, 'parallel_parts': False}, {**CONFIG, 'parallel_parts': True}
    for count in (1, 6, 10, 20):
        seconds = uzbek_deck.budget(one_by_one, new_deck(count))
        assert seconds > len(uzbek_deck.spans(new_deck(count))) * 180 and seconds > call_budget(count, new_deck(count))
        assert uzbek_deck.budget(side_by_side, new_deck(count)) == 0
    assert uzbek_deck.budget(one_by_one, new_deck(10, locale='ru')) == 0


@pytest.mark.parametrize('count, parts', [(1, 1), (3, 1), (4, 2), (10, 4), (25, 9), (45, 10)])
def test_a_deck_is_written_three_slides_at_a_time_by_ten_writers_at_most(count, parts):
    spans = uzbek_deck.spans(new_deck(count))
    assert len(spans) == parts and spans[0][0] == 0 and spans[-1][1] == count
    assert all(earlier[1] == later[0] for earlier, later in zip(spans, spans[1:]))


def test_a_deck_of_the_customer_s_own_facts_is_planned_and_written_at_the_writer_s_own_effort():
    """Nobody edits it afterwards, and written at low effort a thesis had a slide with nothing under its headline (25 December
    2026)."""
    for data, low in ((with_category('slides.himoya', 10), False), (new_deck(10), True)):
        for body in (provider.request_body(CONFIG, {**copy.deepcopy(data), '_stage': 'plan'}, SLIDES),
                     provider.request_body(CONFIG, {**copy.deepcopy(data), '_planned': True}, SLIDES, span=(0, 5))):
            assert body.get('reasoning') == ({'effort': 'low'} if low else None)


def test_a_deck_of_the_customer_s_own_facts_is_written_by_as_few_as_any_other_deck():
    """Written three slides at a time, a thesis had all four of its results answer the wrong task (24 December 2026)."""
    for count in (8, 12, 20):
        assert uzbek_deck.spans(with_category('slides.himoya', count)) == provider.parallel_spans(count, 'pptx')


@pytest.mark.django_db
@pytest.mark.parametrize('side_by_side', [True, False])
def test_a_deck_s_job_is_held_for_as_long_as_its_calls_and_its_review_may_take(settings, side_by_side):
    """Taken back in mid-job, a deck is written and paid for a second time."""
    from apps.studio import deck_review
    from apps.studio.domain import generation_quote
    from apps.studio.photos import BUDGET_SECONDS
    from apps.studio.provider import call_budget
    from operations.integrations import ai_config
    settings.DEBUG = True
    save_config('ai', {**CONFIG, 'mode': 'openai', 'images_per_document': 0, 'parallel_parts': 'true' if side_by_side else ''})
    customer = account(7424)
    customer.plan = 'premium'
    customer.save()
    draft_ = create_draft(customer, {'feature_id': SLIDES, 'title': '', 'prompt': 'Choy tarixi, 10 ta slayd', 'output_format': 'pptx',
                                     'output_locale': 'uz', 'options': {'pages': 10}})
    data = unpack(draft_.encrypted_data)
    calls, review = uzbek_deck.budget(ai_config(), data), deck_review.budget(data)
    assert review == 200 and bool(calls) is not side_by_side and (side_by_side or calls > call_budget(10, data))
    held = generation_quote(customer, draft_.id, draft_.version).policy['lease_seconds']
    assert held == max(call_budget(10, data), calls) + 240 + BUDGET_SECONDS + review


# ---------------------------------------------------------------- how slides are shared out


@pytest.mark.parametrize('count, telling, ending, thanks', [(1, 1, None, False), (4, 3, None, False), (5, 4, 4, False), (6, 4, 4, True),
                                                           (15, 13, 13, True)])
def test_a_deck_without_a_category_ends_on_its_answer_and_a_longer_one_thanks(count, telling, ending, thanks):
    assert uzbek_deck.shape(new_deck(count)) == uzbek_deck.Shape(telling, ending, thanks)


@pytest.mark.parametrize('prompt, shape', [
    # (slides that tell, the position of the answer, whether the last one thanks)
    ('Suv haqida 8 ta slayd. 1-slayd: Titul. 2-slayd: Daryolar. 8-slayd: Xulosa', (7, 7, False)),
    ('Suv haqida 8 ta slayd. 7-slayd: Suv narxi. 8-slayd — Suv kelajagi va aholi soni', (7, None, False)),
    ('Suv haqida 8 ta slayd. 7-slayd: Xulosa; 8-slayd: Eʼtiboringiz uchun rahmat', (6, 6, True)),
    ('Suv haqida 8 ta slayd, oxirgi slaydda xulosa bo‘lsin', (7, 7, False)), ('Презентация о воде, 8 слайдов. Слайд 8: выводы', (7, 7, False)),
    # What else its thanks shall hold, another slide's name and a number that is no slide's leave it one.
    ('Suv haqida 8 ta slayd, oxirgi slaydda ism-familiyam bo‘lsin', (6, 6, True)), ('Suv haqida 8 ta slayd, 8-slaydda rasm bo‘lsin', (6, 6, True)),
    ('Suv haqida 8 ta slayd. 3-slayd: Xulosa', (6, 6, True)), ('Suv haqida 8 ta slayd', (6, 6, True)),
    # How many slides there are to be names none of them.
    ('Suv fojiasi. 8 slayd. Rasmlar ko‘p bo‘lsin', (6, 6, True)), ('Suv mavzusi, 8 slayd: tushuncha, bosqichlari, ahamiyati', (6, 6, True)),
    ('Презентация о воде, 8 слайдов. На узбекском языке', (6, 6, True)), ('Suv haqida. 8 slayd. 3-slayd: xarita', (6, 6, True)),
    ('Suv haqida. 1 slayd: Titul. 2 slayd: Daryolar. 3 slayd: Ko‘llar. 8 slayd: Suv kelajagi', (7, None, False)),
    # Questions to the listeners are no thanks, and what is named the last slide is one.
    ('Suv haqida 8 ta slayd. Oxirgi slaydda 5 ta test savoli bo‘lsin', (7, None, False)),
    ('Suv haqida 8 ta slayd. Oxirgi slayd: Foydalanilgan adabiyotlar', (7, None, False)),
    ('Suv haqida 8 ta slayd, oxirgi slaydda yakuniy test bo‘lsin', (7, None, False)), ('Suv haqida 8 ta slayd. Oxirgi slayd: savol-javob', (6, 6, True))])
def test_a_deck_ends_on_the_slide_its_customer_named_last(prompt, shape):
    """The eighth slide of eight named one by one was “Xulosa”. The plan was told that it thanks the listeners, and what it
    still gave the slide to tell was thrown away."""
    found = uzbek_deck.shape(new_deck(8, prompt))
    assert (found.telling, found.ending, found.thanks) == shape


def test_a_deck_ends_as_the_outline_its_customer_approved_does():
    for headline, shape in (('Suv kelajagi va aholi soni', (7, None, False)), ('Xulosa: suv tejalsa, yetadi', (7, 7, False)),
                            ('Savollaringiz bormi?', (6, 6, True)), ('Nazorat savollari', (7, None, False)), (None, (6, 6, True))):
        data = outlined(new_deck(8, 'Suv haqida 8 ta slayd'), ['Suv', *[None] * 6, headline])
        found = uzbek_deck.shape(data)
        assert (found.telling, found.ending, found.thanks) == shape, headline
        plan = {'sections': [{'id': section['id'], 'anchor': '1960-yil', 'material': 'orolning sathi', 'aside': 'baliqchilar',
                              'heading': 'Suv', 'layout': 'paragraph', 'image_query': ''} for section in data['content']['sections']]}
        uzbek_deck.take(data, plan)
        assert ('material' in data['content']['sections'][-1]) is not found.thanks


def test_a_topic_deck_ends_on_the_conclusion_of_its_blueprint_and_a_lesson_on_none():
    topic = with_category('slides.mavzu', 10)
    ends = uzbek_deck.shape(topic).ending
    assert uzbek_deck.ending(topic, strategies.known(BRIEF)) == topic['content']['sections'][ends]['id']
    lesson = with_category('slides.dars', 10)
    assert uzbek_deck.shape(lesson).ending is None
    assert uzbek_deck.ending(new_deck(10), {'purpose': 'lesson'}) is None


def test_only_the_slides_of_a_lesson_that_teach_take_a_step_of_its_topic():
    """A lesson's plan had a point for each of its slides, so the question form stood under “Savollar” (24 December 2026)."""
    lesson, topic = (with_category(name, 10) for name in ('slides.dars', 'slides.mavzu'))
    shape = uzbek_deck.shape(lesson)
    assert shape.teaches and shape.telling == 3 and uzbek_deck.shape(topic).teaches is None and uzbek_deck.shape(topic).telling == 7
    asked = uzbek_deck.plan_guidance(10, '', 10, shape)
    assert 'exactly 3 lines, one for each slide whose slot in parts is tarif or bayon' in asked
    of_a_topic = uzbek_deck.plan_guidance(10, '', 10, uzbek_deck.shape(topic))
    for rule in ('two steps share one', 'The headline of an exercise names its task'):
        assert rule in asked and rule not in of_a_topic
    # However long the lesson, something in it teaches, and the longer teaches more.
    taught = [uzbek_deck.shape(with_category('slides.dars', count)).telling for count in (3, 5, 10, 20, 45)]
    assert taught[0] >= 1 and taught == sorted(taught) and taught[-1] > 10


@pytest.mark.parametrize('asked, second', [
    ('Tuproq va uning sho‘rlanishi mavzusida 10 ta slayd', 'uning sho‘rlanishi'),
    ('“Internet hamda uning imkoniyatlari” haqida taqdimot', 'uning imkoniyatlari'),
    ("Asal va uning xossalari to'g'risida slayd", 'uning xossalari'), ('Qandli diabet va uning asoratlari. 12 ta slayd', 'uning asoratlari'),
    ('Somoniylar va ularning madaniyati bo‘yicha', 'ularning madaniyati'), ('Navoiy va uning asarlari\n10 ta slayd', 'uning asarlari'),
    ('10 ta slayd kerak. Mavzu: Yer va uning qobiqlari', 'uning qobiqlari'),
    # A wish, an entry of the customer's own plan and a heading of the text they pasted name no topic.
    ('Kompyuter tarmoqlari mavzusida 10 ta slayd. Har bir slaydda rasm va uning izohi bo‘lsin.', ''),
    ('Mavzu: Pul va kredit. 10 ta slayd. Reja: 1. Pulning kelib chiqishi 2. Pul tizimi va uning elementlari 3. Kredit shakllari', ''),
    ('Shu matn asosida 10 ta slayd\n1. Xo‘jalik va uning sharoiti\nXo‘jalik daryo bo‘yida joylashgan.', ''),
    # Two names of one topic, or a word that only opens like it.
    ('O‘zbekiston va Qozog‘iston munosabatlari', ''), ('Navoiy hayoti va ijodi', ''), ('Havo uning tarkibi', ''), ('Fotosurat', '')])
def test_what_a_title_names_beside_its_topic_has_half_of_the_plan(asked, second):
    """Told in general that both halves of a title count alike, a plan gave the illnesses of an organ one slide of ten."""
    data = {**new_deck(10), 'prompt': asked}
    data['content']['title'] = uzbek_deck.UNTITLED
    shape = uzbek_deck.shape(data)
    assert shape.second == second and shape.telling == 8
    asked_for = uzbek_deck.plan_guidance(10, '', 10, shape)
    assert (f'at least 3 of the lines are about {second},' in asked_for) is bool(second)
    assert ('This title does' in asked_for) is bool(second)
    for few in (shape._replace(telling=1, ending=None), shape._replace(telling=2)):
        assert 'This title does' not in uzbek_deck.plan_guidance(few.telling, '', few.telling, few), 'one slide holds both'


def test_a_plan_is_asked_for_a_conclusion_only_where_the_deck_has_one():
    with_one, without = (uzbek_deck.plan_guidance(count, '', count, uzbek_deck.shape(new_deck(count))) for count in (6, 4))
    assert uzbek_deck.ENDING in with_one and uzbek_deck.ENDING not in without
    assert 'exactly 4 lines' in with_one and 'exactly 3 lines' in without
    assert 'exactly 1 line,' in uzbek_deck.plan_guidance(1, '', 1, uzbek_deck.shape(new_deck(1)))


@pytest.mark.parametrize('category', [None, 'slides.mavzu', 'slides.dars'])
def test_only_the_part_that_holds_the_conclusion_is_told_how_it_is_written_and_none_that_it_may_not(category):
    """The part with the conclusion was told “Do not conclude it”, for the thank-you slide after it was another call's; and
    every part of a deck was told at length of a slide it did not have."""
    data = with_category(category, 12) if category else new_deck(12)
    lesson = category == 'slides.dars'
    data.update(_planned=True, _deck_brief=strategies.known({'subject': 'general', 'purpose': 'lesson' if lesson else 'university'}))
    # A lesson is summed up on a slide of its own, which its category describes: no answer of a deck.
    sums = [name for name, slot in named_slots(data).items() if slot == 'xulosa'] if category else ['s11']
    for first, last in ((0, 3), (3, 6), (6, 9), (9, 11), (9, 12)):
        body = provider.request_body(CONFIG, data, SLIDES, (first, last))
        holds = bool({f's{number + 1}' for number in range(first, last)} & set(sums))
        assert (uzbek_deck.CONCLUSION in sent(body)['writing_guidance']) is (holds and not lesson), (first, last)
        assert ('Do not conclude it' in body['input']) is (last < 12 and not holds), (first, last)
        assert ('what follows it is written by another call' in body['input']) is (last < 12 and holds), (first, last)
    assert len(sums) == 1


@pytest.mark.parametrize('count', [12, 15])
def test_the_plan_a_customer_gives_is_not_told_to_have_so_many_parts(count):
    """A plan of five points was to come back as four, two for each of the deck's two chapters."""
    data = with_category('slides.mavzu', count, 'Suv haqida. Reja: 1. Daryolar 2. Ko‘llar 3. Yomg‘ir 4. Muz 5. Bug‘')
    asked = guided(data, 0, 3)
    assert 'The Reja has one item per chapter' not in asked and 'two for each where there are only two chapters' not in asked
    row = next(use.part['write'] for use in uzbek_deck._parts(data) if use.part['id'] == 'reja')
    assert row.startswith('The plan the description gives, where it gives one, its items as they stand, of more than six the neighbours sharing one; else 3 to 6')


def repaired(data, *ids):
    """The writing guidance of the call that writes slides of a new deck again (quality.repair)."""
    fix = repairing(data, list(ids))
    fix['_uzbek_deck'] = True
    return sent(provider.request_body(CONFIG, fix, SLIDES))['writing_guidance']


@pytest.mark.parametrize('category', [None, 'slides.mavzu', 'slides.tadbir.bayram', 'slides.himoya'])
def test_a_slide_written_again_is_asked_for_nothing_it_is_not_shown(category):
    """A repair was to write “from its material in outline”, start the notes “from its aside” and keep to “its row in parts”:
    none of them is in a repair's request."""
    data = with_category(category, 10) if category else new_deck(10)
    for section in data['content']['sections']:
        section.update(heading='Choy yo‘li', body='Choy 1610-yilda kelgan.')
    asked = repaired(data, 's4', 's5')
    for missing in ('material', 'aside', 'its row', 'photo', 'image_split', 'title slide', uzbek_deck.ENDING):
        assert missing not in asked.replace('Over an outline', ''), missing
    own = category == 'slides.himoya'
    assert (uzbek_deck.OWN in asked) is own and ('They tell what the slide does not: how it is known' in asked) is not own
    # Its length is its category's to say, or stands here where it has none.
    assert ('40 to 60 words in two paragraphs' in asked) is (category is None) is ('45 to 75 words' in asked)
    # The conclusion alone is told what a conclusion is.
    data['content']['sections'][8]['heading'] = 'Xulosa: choy narxini yo‘l belgilagan'
    ends = 'gives the deck\'s answer there'
    assert (ends in repaired(data, 's9')) is not own and ends not in repaired(data, 's4')
    assert 'document_plan' not in repaired(data, 's9')


# ---------------------------------------------------------------- room, and a job tried again


@pytest.mark.django_db
def test_a_source_that_leaves_no_room_for_all_a_plan_found_is_written_with_what_fits(monkeypatch):
    """A Cyrillic source just under the accepted length was quoted and paid for, and its job then always failed."""
    data = new_deck()
    quoted = provider.body_tokens(provider.largest_body(CONFIG, data, SLIDES))
    studied = {**STUDIED, 'brief': {**BRIEF, 'subject': 'literature'}, 'searches': []}

    def made_within(limit):
        calls, started = [], []
        model(monkeypatch, answering(calls, deck_study=studied))
        monkeypatch.setattr(research, 'wanted', lambda *_: True)
        monkeypatch.setattr(research, 'run', lambda *_, **__: copy.deepcopy(FACTS))
        made, _ = provider.generate({**CONFIG, 'mode': 'openai'}, copy.deepcopy(data), SLIDES, 'not-a-job', token_limit=limit,
                                    on_plan=started.append)
        assert [section['id'] for section in made['sections']] == list(SLIDES_OF)
        assert made['deck_plan']['brief']['subject'] == 'literature', 'its review knows what it is'
        parts = [body for name, body in calls if name == 'document']
        assert max(map(provider.body_tokens, parts)) <= limit
        assert bool(started) is (len(parts) == 2), 'photographs are chosen for the slides that are written'
        return parts
    whole = made_within(120_000)
    room = max(map(provider.body_tokens, whole))
    assert room > quoted
    seen = []
    for limit in range(room, quoted - 1, -150):
        parts = made_within(limit)
        last = sent(parts[-1])
        rows = last['outline']['sections']
        seen.append((len(parts), any(' — ' in line for line in last.get('document_plan', [])), any('aside' in row for row in rows),
                     bool(last.get('researched_facts')), any('material' in row for row in rows)))
    # The others' material first, then what is said aloud, the facts, the material.
    order = list(dict.fromkeys(seen))
    assert order[0] == (2, True, True, True, True) and order[-1] == (2, False, False, False, False)
    assert (2, False, True, True, True) in order and (2, False, False, False, False) in order
    assert all(material or not facts for _, _, _, facts, material in order), 'the material goes last of all'
    assert {one[0] for one in order} == {2}, 'what was quoted holds the headlines of the plan'
    # Where it does not, the deck is written as one whose plan failed.
    monkeypatch.setattr(uzbek_deck, 'fitted', lambda *_: None)
    assert len(made_within(room)) == 1


def test_calls_made_one_at_a_time_stop_at_the_first_that_fails(settings):
    settings.LOCAL_SYNC_JOBS = False
    made = []

    def call(number):
        made.append(number)
        if number == 1:
            raise ValueError
    with pytest.raises(ValueError):
        provider.side_by_side([functools.partial(call, number) for number in range(4)], 1)
    assert made == [0, 1]


@pytest.mark.django_db
def test_a_job_tried_again_is_written_from_the_plan_and_the_facts_it_had(settings, monkeypatch):
    """Studied, looked up and planned anew it said something else, so none of its finished parts was used again."""
    settings.DEBUG = True
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': CONFIG['model'], 'api_key': 'sk-offline-test-only', 'parallel_parts': 'true'})
    calls, broken = [], [True]
    monkeypatch.setattr(research, 'wanted', lambda *_: True)

    def look(config, data, *rest, **more):
        calls.append(('look-up', data))
        return copy.deepcopy(FACTS)
    monkeypatch.setattr(research, 'run', look)
    drawn = execution.render_pptx

    def draw(*args, **kwargs):
        if broken[0]:
            raise RuntimeError('the file cannot be drawn')
        return drawn(*args, **kwargs)
    monkeypatch.setattr(execution, 'render_pptx', draw)
    model(monkeypatch, answering(calls, deck_study={**STUDIED, 'searches': [{'query': 'choy solig‘i', 'need': 'yil'}]}))
    made = create_draft(customer, {'feature_id': SLIDES, 'prompt': TEA, 'output_locale': 'uz', 'options': {'pages': 6}})
    job, _ = submit_job(customer, generation_quote(customer, made.id, made.version).id, 'drawn-badly')
    job = execute_job(job.id)
    assert job.status == 'failed' and sorted(name for name, _ in calls) == ['deck_study', 'document', 'document', 'look-up', 'plan']
    broken[0], first = False, len(calls)
    job, _ = submit_job(customer, checkpoints.retry_quote(customer, job.id).id, 'tried-again')
    job = execute_job(job.id)
    assert job.status == 'succeeded', job.error_code
    assert calls[first:] == []


# ---------------------------------------------------------------- facts


def fact(text):
    return {'fact': text, 'source_url': 'https://tea.example', 'source_title': '', 'quote': '', 'read_on': ''}


def dealt(facts, *slides):
    """{slide's position: the facts dealt to it} for slides given as (headline, material)."""
    data = new_deck(max(2, len(slides)))
    for section, (heading, material) in zip(data['content']['sections'], slides):
        section.update(heading=heading, **({'material': material} if material else {}))
    found = uzbek_deck.deal([fact(text) for text in facts], data)
    return {int(name[1:]): [row['fact'] for row in rows] for name, rows in found.items()}


def test_facts_are_dealt_by_the_words_few_slides_share_and_one_that_fits_none_to_none():
    assert dealt(['Choy solig‘i 119 foiz edi.', 'Darjeeling choyi tog‘larda terib olinadi.', 'Kofe Efiopiyadan tarqalgan.'],
                 ('Choy solig‘i', 'choy solig‘i 1784-yilda tushgan'), ('Choy bog‘lari', 'choy Darjeeling tog‘larida o‘sadi'), ('Rahmat', '')) == {
        1: ['Choy solig‘i 119 foiz edi.'], 2: ['Darjeeling choyi tog‘larda terib olinadi.']}
    # Nothing planned to tell, nothing to deal to; one slide alone takes all.
    assert dealt(['Choy solig‘i 119 foiz edi.'], ('Choy', ''), ('Rahmat', '')) == {}
    assert dealt(['Kofe Efiopiyadan tarqalgan.', 'Choy issiq ichiladi.'], ('Choy', 'choy solig‘i')) == {
        1: ['Kofe Efiopiyadan tarqalgan.', 'Choy issiq ichiladi.']}


def test_one_ordinary_word_in_common_gives_a_fact_no_slide_but_a_name_or_a_year_does():
    """The march on Xiva of 1839 was dealt to the rising of the VIII century, by “chiqdi” alone."""
    slides = (('Soliq tushgach, savdo jonlandi', 'soliq 119 foizdan tushdi; kontrabanda tugab, qayiqlar sotildi'),
              ('Choy Yevropaga dengiz orqali yetdi', 'gollandlar Yaponiyadan olib keldi; Garvey qahvaxonasi, 1657-yil'))
    assert dealt(['Hindistonda birinchi bog‘ Assamda ochilib, hosili Londonda sotildi.'], *slides) == {}
    for told in ('Garvey bir funtni o‘n olti shillingga bergan.', 'Bir qahvaxona egasi 1657-yilda uni dori deb maqtagan.'):
        assert dealt([told], *slides) == {2: [told]}
    # A name that every slide has places nothing.
    named = tuple((f'{heading} (Britaniya)', material) for heading, material in slides)
    assert dealt(['Keyinroq Britaniya Assamda bog‘ ochdi.'], *named) == {}


def test_a_conclusion_is_dealt_no_fact_of_its_own():
    slides = (('Soliq tushgach, savdo jonlandi', 'soliq 119 foizdan 12,5 foizga tushdi'),
              ('Xulosa: narxni soliq belgilagan', 'soliq 119 foiz bo‘lgan davr va undan keyingisi; kontrabanda'))
    told = 'Kontrabanda soliq 119 foiz bo‘lganda avj olgan.'
    assert dealt([told], *slides) == {1: [told]}
    # Nor is the outline, whatever its plan names.
    data = new_deck(3)
    for section, (heading, material) in zip(data['content']['sections'], (('Reja', slides[1][1]), *slides)):
        section.update(heading=heading, material=material, layout='agenda' if heading == 'Reja' else 'paragraph')
    assert list(uzbek_deck.deal([fact(told)], data)) == ['s2']


@pytest.mark.parametrize('left, most', [(1000, uzbek_deck.STUDY_SECONDS), (15, 15), (-5, 0)])
def test_no_call_before_the_deck_is_written_outlives_its_job(monkeypatch, left, most):
    """The first call and a look-up are given what is left of the job's time, however long they may take."""
    import time
    seen = []

    def ask(*args, until, **more):
        seen.append(until - time.monotonic())
        raise TimeoutError
    monkeypatch.setattr(research, '_ask', ask)
    assert uzbek_deck.study(CONFIG, new_deck(), SLIDES, 'r', searching=False, deadline=time.monotonic() + left) is None
    assert len(seen) == 1 and seen[0] <= most


def test_what_a_plan_and_a_first_call_run_on_with_is_cut():
    data = new_deck(4)
    uzbek_deck.settle(data, {'brief': BRIEF, 'scope': 'Garvey qahvaxonasi, ' * 400})
    assert len(data['_scope']) == uzbek_deck.SCOPE_CHARS
    plan = {'sections': [{'id': section['id'], 'anchor': '1610-yil', 'material': 'gollandlar olib kelgan ' * 80, 'aside': 'Garvey ' * 90,
                          'heading': 'Choy yo‘li', 'layout': 'paragraph', 'image_query': ''} for section in data['content']['sections']]}
    uzbek_deck.take(data, plan)
    told = data['content']['sections'][1]
    assert (len(told['material']), len(told['aside'])) == (uzbek_deck.MATERIAL_CHARS, uzbek_deck.ASIDE_CHARS) and told['material'].startswith('1610-yil')


def test_a_plan_keeps_the_words_of_the_language_its_deck_teaches():
    """“können” and “müssen” were taken out of the plan of a German lesson."""
    for subject, stays in (('language', True), ('history', False)):
        data = new_deck(3, 'Modal feʼllar, 3 ta slayd')
        data['_deck_brief'] = {**BRIEF, 'subject': subject}
        uzbek_deck.take(data, {'sections': [{'id': section['id'], 'anchor': '', 'material': 'können — qila olmoq; müssen — majbur bo‘lmoq',
                                             'aside': '', 'heading': 'Modal feʼllar'} for section in data['content']['sections']]})
        assert ('können' in data['content']['sections'][1].get('material', '')) is stays


def test_only_a_deck_on_a_work_has_its_index_looked_for_in_the_pages():
    data = new_deck()
    for subject, looked in (('literature', True), ('history', False), ('law', False)):
        effective = {'_deck_brief': {**BRIEF, 'subject': subject}, '_scope': 'Alpomish, Barchinoy'}
        assert ('_words' in uzbek_deck.looked(data, effective, {'searches': []})) is looked


def test_a_look_up_brings_a_fact_a_slide_within_what_a_draft_keeps():
    assert [uzbek_deck.facts_wanted(new_deck(count)) for count in (6, 20, 45)] == [research.MAX_NEW, 20, research.MAX_FACTS]


# ---------------------------------------------------------------- a category's own pictures and sizes


def guided(data, *span, **more):
    """The writing guidance of a call for `data`: of its plan, or of the part `span`."""
    data = {**copy.deepcopy(data), **more}
    data['options'] = {**data['options'], 'image_cap': 50}
    return sent(provider.request_body(CONFIG, data, SLIDES, span or None))['writing_guidance']


@pytest.mark.parametrize('category, count, photos, title', [
    # The title slide and two of three of the slides that may hold one; half of a lesson's new steps.
    ('slides.mavzu', 10, 5, True), ('slides.mavzu', 25, 15, True), ('slides.dars', 10, 2, True), ('slides.dars', 20, 3, True),
    ('slides.tadbir.tarbiyaviy_soat', 12, 3, True), ('slides.tadbir.bayram', 12, 3, None),
    *((category, 12, 0, None) for category in ('slides.himoya', 'slides.tadbir.ota_onalar', 'slides.tadbir.pedkengash'))])
def test_a_category_s_plan_is_asked_for_the_photos_its_own_rules_have(category, count, photos, title):
    """Every plan was asked for the number any deck is: eight of a thesis defence whose rules allow none, eight of a
    lesson with two slides that can hold one."""
    asked = guided(with_category(category, count), _stage='plan')
    if not photos:
        assert 'Do not use image_split, image_text or image_full, and leave image_query empty.' in asked
        assert not re.search(r'Use \d+ photo', asked)
        return
    assert f'Use {photos} photo layouts in this part' in asked
    assert ('Section 1, the title slide, is one of them' in asked) is bool(title)
    assert ('The title slide has none.' in asked) is (title is None)


def test_a_customer_who_asks_for_pictures_has_one_on_every_slide_that_can_hold_one():
    from apps.studio.categories.prompting import pictured
    for category, wanted, photos in (('slides.dars', 10, 3), ('slides.mavzu', 10, 7), ('slides.mavzu', 3, 3),
                                     ('slides.himoya', 10, 1), ('slides.tadbir.bayram', 10, 3)):
        data = with_category(category, 10)
        data['options'].update(image_cap=50, images_wanted=wanted)
        assert pictured(data, data['content']['sections'])[0] == photos, category
    data['options'].update(image_cap=0)
    assert pictured(data, data['content']['sections'])[0] == 0, 'photos are off'


def test_a_part_keeps_the_photos_its_plan_settled_and_is_told_no_number():
    """The part of a lesson that holds its exercise and its homework was told to put one photo in them."""
    lesson = with_category('slides.dars', 10)
    for data, first, last in ((lesson, 6, 8), (new_deck(10), 3, 6)):
        asked = guided(data, first, last, _planned=True)
        assert uzbek_deck.SETTLED_PHOTOS.strip() in asked and not re.search(r'Use \d+ photo', asked)
    # Where the plan failed, a part has its own share: none in the slides that cannot hold one.
    assert 'Do not use image_split' in guided(lesson, 6, 8) and 'Use 1 photo layout in this part' in guided(lesson, 3, 6)
    assert 'Use 2 photo layouts in this part' in guided(new_deck(10), 3, 6)
    assert 'Do not use image_split' in guided(with_category('slides.himoya', 12), 0, 3, _planned=True)


@pytest.mark.parametrize('category', [entry.id for entry in category_decks() if uzbek_deck.applies(with_category(entry.id, 12))])
def test_a_category_deck_is_given_one_set_of_sizes_its_own(category):
    """A lesson's lines were asked for 10 to 18 words beside a rule of at most 11, a defence's topic, "never cut", for a
    title of 8."""
    asked = guided(with_category(category, 12), 0, 3)
    for general in ('10 to 18 words', '40 to 60 words', '45 to 75 in two or three', 'the title of the whole deck, at most 8 words'):
        assert general not in asked, general
        assert general in guided(new_deck(12), 0, 3), general
    assert uzbek_deck.ITS_SIZES in asked and uzbek_deck.ITS_TITLE in asked


# ---------------------------------------------------------------- what the calls are told


@pytest.mark.parametrize('subject', strategies.SUBJECTS)
@pytest.mark.parametrize('purpose', strategies.PURPOSES)
def test_every_subject_and_purpose_has_its_own_guidance_at_every_stage(subject, purpose):
    brief = {'subject': subject, 'purpose': purpose}
    # A talk about a language is no lesson of it: asked for a rule and exercises, a lecture on a dialect was to be both.
    one = strategies.ABOUT_LANGUAGE if subject == 'language' and purpose != 'lesson' else strategies.SUBJECTS[subject]
    assert one.shape in strategies.for_plan(brief) and one.anchor in strategies.for_plan(brief)
    assert one.voice in strategies.for_writer(brief) and one.care in strategies.for_review(brief)
    assert strategies.PURPOSES[purpose] in strategies.for_plan(brief) and strategies.PURPOSES[purpose] in strategies.for_review(brief)
    shown = (strategies.LESSON if purpose == 'lesson' and subject != 'language' else
             strategies.TALK if subject == 'language' and purpose != 'lesson' else strategies.SAMPLES[subject])
    assert shown.notes in strategies.for_writer(brief) and shown.notes in strategies.for_review(brief, sample=True)
    assert shown.notes not in strategies.for_review(brief)
    # A deck of the customer's own facts hears what it is for, and nothing of what such a subject's slides are made of, nor
    # what the first call made of its listeners and of the point: "xarajatlarni nazorat qilib" came to a report as its plan.
    heard = {'audience': 'Rahbariyat; ko‘rsatkichlarni biladi', 'message': 'Xarajatlarni nazorat qilish kerak.'}
    for told in (strategies.for_writer({**brief, **heard}, own=True), strategies.for_review({**brief, **heard, 'own': True}, sample=True)):
        assert strategies.PURPOSES[purpose] in told and subject in told
        assert all(text not in told for text in (one.matter, one.voice, shown.notes, *heard.values()))
    for told in (strategies.for_plan({**brief, **heard}), strategies.for_writer({**brief, **heard}), strategies.for_review({**brief, **heard})):
        assert all(text in told for text in heard.values())


def test_no_sample_or_example_comes_from_the_topics_decks_are_judged_on():
    """Seen in a prompt, a fact of a test topic would come back in the test, and a fault named to it would be missing."""
    samples = ' '.join(text for one in [*strategies.SAMPLES.values(), strategies.TALK, strategies.LESSON]
                       for text in (one.heading, one.slide, one.notes)).lower()
    told = ' '.join([uzbek_deck.STUDY, uzbek_deck.INDEX, uzbek_deck.OUTLINED, uzbek_deck.LOOK_UP, uzbek_deck.READ_FACTS,
                     uzbek_deck.OWN_WORDS, uzbek_deck.STANDING, uzbek_deck.SIZES, uzbek_deck.CONCLUSION, uzbek_deck.SLIDE,
                     uzbek_deck.NOTES, uzbek_deck.OWN, deck_review.FLOW, deck_review.EDIT, deck_review.FACTS, deck_review.PROOF,
                     uzbek_deck.plan_guidance(10, '', 10, uzbek_deck.shape(new_deck(10))),
                     *(text for one in [*strategies.SUBJECTS.values(), strategies.ABOUT_LANGUAGE] for text in one)]).lower()
    for word in ('kushon', 'kanishka', 'boburnoma', 'andijon', 'eshituv', 'quloq', 'jizzax', 'spitamen', 'fotosintez',
                 'xlorofill', 'talab egri', 'yetkazib ber', 'zhang qian', 'yuezhi', 'ipak yo‘li', 'mil. avv. 138',
                 'harbiy atama', 'joy nom', 'madaniy hayot', 'shartli vaziyat', 'turli shakllar oldi', 'boshqa sharoit'):
        assert word not in samples + told, word
    # Words of ordinary English instructions, so only the samples are held to them.
    assert not re.search(r'\b(?:was|were)\b', samples)


@pytest.mark.parametrize('subject, purpose, asked, scope, shown', [
    ('literature', 'university', 'Abdulla Qodiriyning “O‘tkan kunlar” romani', '', 'general'),
    ('literature', 'university', 'Абдулла Қодирий ҳаёти ва ижоди', '', 'general'),
    # Its title says nothing of the novel, and its index names it, or only one of its people among a hundred others.
    ('literature', 'university', 'XX asr o‘zbek romanchiligi', 'Abdulla Qodiriy, Otabek va Kumush, Cho‘lpon, Oybek', 'general'),
    ('literature', 'university', 'XX asr o‘zbek romanchiligi', 'Cho‘lpon, Oybek, Abdulla Qodiriy, G‘afur G‘ulom', 'literature'),
    ('general', 'university', 'Choy va uning navlari', '', 'history'), ('general', 'school', 'Qahva tarixi', '', 'general'),
    ('history', 'university', 'Mirzo Ulug‘bek va uning davri', '', 'general'),
    ('language', 'lesson', 'Sifat darajalari, 7-sinf ingliz tili', '', 'lesson'), ('biology', 'lesson', 'Suvning uch holati', '', 'language'),
    ('language', 'university', 'O‘zbek tilida taqlid so‘zlar', '', 'general'), ('language', 'university', 'Toshkent shevasi', '', 'talk')])
def test_a_deck_is_never_shown_a_sample_on_its_own_topic(subject, purpose, asked, scope, shown):
    """A deck on “O‘tkan kunlar” was given a finished slide of that novel as one on something else, never to be used: the
    best-known turn of its plot."""
    samples = {**strategies.SAMPLES, 'lesson': strategies.LESSON, 'talk': strategies.TALK}
    brief = {'subject': subject if subject in strategies.SUBJECTS else 'science', 'purpose': purpose}
    told = strategies.for_writer(brief, topic=(asked, scope))
    assert [name for name, sample in samples.items() if sample.slide in told] == [shown]
    assert samples[shown].slide in strategies.for_review({**brief, 'topic': (asked, scope)}, sample=True)


@pytest.mark.parametrize('subject, tried, others', [
    ('law', ('of a case, a dispute or a contract', 'in a deck on a case'), ('Of a constitution, a branch of law', 'in any other')),
    ('literature', ('of a work, its author', 'where the topic is a work’s language'), ('of a writer, the life', 'in a writer’s life')),
    ('economics', ('of a quantity, a model', 'where the topic has quantities'), ('of an economy, a branch, a market', 'in a topic without one'))])
def test_a_subject_is_wider_than_the_one_topic_its_words_were_tried_on(subject, tried, others):
    """A deck on the Constitution was to be built on an invented dispute, one on a poet's life on words nobody uses now,
    one on the tax system on a formula."""
    told = strategies.for_plan({'subject': subject, 'purpose': 'university'})
    for words in tried + others:
        assert words in told, words
    assert 'Of a constitution, a branch of law, an institution or an act, no case' in uzbek_deck.INDEX
    assert 'A writer or a scholar: the stages of the life' in uzbek_deck.INDEX


def test_what_is_not_known_is_told_in_a_report_on_research_alone_and_a_slide_may_end_on_its_question():
    asked = uzbek_deck.plan_guidance(10, '', 10, uzbek_deck.shape(new_deck(10)))
    assert 'nor, but in a report on research, about what is not known or not proved' in asked
    assert 'unknown' not in strategies.SUBJECTS['science'].shape and 'limitations' in strategies.PURPOSES['research']
    opening = next(part for part in catalogue.get('slides.mavzu', 'uz').raw['parts'] if part['id'] == 'kirish')
    assert 'ending on the question the deck answers' in opening['write']
    assert 'or on the question its row in parts asks for' in uzbek_deck.SLIDE
    assert 'a greeting opens only those the category gives one' in uzbek_deck.NOTES


def test_a_prose_slide_of_the_size_asked_for_fits_its_layout():
    text = ' '.join(['Barg'] * 24) + '.'
    for layout in ('paragraph', 'image_text'):
        assert layouts.accepts(layout, {'body': f'{text}\n{text}', 'items': [], 'columns': []}, [text, text], 1, 6, True)


def test_a_work_s_own_sentence_is_for_the_deck_built_on_it_and_not_for_a_later_change_of_it():
    """“Word for word, never cut or changed” was told to the call that put the deck into Russian."""
    kept = [{**FACTS[0], 'words': 'Bizda choy ichish odati yo‘q edi, uni savdogarlar olib keldi.'}]
    new = provider.request_body(CONFIG, new_deck(research=kept), SLIDES)
    assert sent(new)['researched_facts'][0]['own_words'] == kept[0]['words'] and uzbek_deck.OWN_WORDS in new['instructions']
    for locale in ('uz', 'ru'):
        change = provider.request_body(CONFIG, {**revised(with_category('slides.mavzu', 6)), 'research': kept, 'output_locale': locale}, SLIDES)
        assert sent(change)['researched_facts'] == [{'fact': kept[0]['fact'], 'source': 'tea.example'}]
        assert uzbek_deck.OWN_WORDS not in change['instructions']


def test_a_change_to_a_deck_and_a_document_are_asked_for_as_before():
    change = provider.request_body(CONFIG, revised(with_category('slides.mavzu', 10)), SLIDES)
    paper = draft(5)
    paper['output_locale'] = 'uz'
    for body in (change, provider.request_body(CONFIG, paper, DOCUMENT)):
        assert uzbek_deck.NOTES not in body['input'] and 'This deck’s subject' not in body['instructions']
