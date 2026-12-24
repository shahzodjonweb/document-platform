"""Facts looked up on the web when a document needs them (apps/studio/research.py).

One call before the writing decides what to look up and returns each fact
with the page it was read on: beside the plan call where a job has one, first
otherwise. What it finds is kept with the draft and shown to every later call
of the job and of a change to it, and the category checks read it as trusted
in the text the model writes of its subject, never on a title page or in the
customer's sources. The pages it was read on are a study paper's online
sources, after the customer's own. Best effort: a failed search leaves the
document written without it.
Every other test runs with it off (tests/conftest.py, no_web_research).
"""
import datetime
import json
import urllib.error

import pytest

from apps.core.services import execute_job, submit_job
from apps.studio import filling, prompting, provider, research, scripts
from apps.studio.categories import catalogue, facts, finish, numbers, skeleton
from apps.studio.categories import prompting as category_prompting
from apps.studio.domain import DOCUMENT, SLIDES, create_draft, draft_data, generation_quote, unpack
from apps.studio.models import GenerationDraft, ProviderAttempt
from operations.integrations import ai_config, save_config
from tests.test_category_finish_decks import (
    SUBJECT, changed_body_slide, finished_body, lines, made)
from tests.test_generation_quality import reply, sent
from tests.test_parallel_parts import TOPICS, planned, written
from tests.test_platform import account
from tests.test_provider_contract import CONFIG, draft
from tests.test_studio import paid

# The real gate: tests/conftest.py replaces it in every other test.
WANTED = research.wanted

POPULATION = {'fact': 'On 1 January 2025 the permanent population of Uzbekistan was 38,321.6 thousand people.',
              'source_url': 'https://stat.uz/en/press-center/news/population', 'source_title': 'Demographic situation',
              'quote': '38 321,6 thousand people'}
TEMUR = {'fact': 'Amir Temur 1370-yilda Movarounnahrda hokimiyatni mustahkamladi.',
         'source_url': 'https://www.samdu.uz/en/pages/BIOGRAPHIES', 'source_title': '',
         'quote': 'In 1370 Timur became the ruler'}
# A link the model wrote with no search behind it: never kept.
UNREAD = {'fact': 'Tashkent had 3,278.5 thousand people in 2026.', 'source_url': 'https://example.org/made-up',
          'source_title': 'Tashkent', 'quote': '3 278,5'}


def stored(*found):
    """The facts as a draft keeps them: with the Tashkent day they were read on, a reference's access date."""
    today = datetime.datetime.now(research.TASHKENT).date().isoformat()
    return [{**fact, 'read_on': today} for fact in found]


@pytest.fixture
def looking(monkeypatch):
    monkeypatch.setattr(research, 'wanted', WANTED)


def searched(facts_found, pages, searches=2):
    """A research reply: its web_search_call items (the pages they returned) and the facts as JSON text."""
    calls = [{'type': 'web_search_call', 'status': 'completed',
              'action': {'type': 'search', 'query': 'q', 'sources': [{'type': 'url', 'url': url} for url in pages]}}
             for _ in range(searches)]
    return calls, {'facts': facts_found}


def transport(monkeypatch, handler):
    """Every provider call answered by `handler(body)`: a research reply as `searched` gives it, anything else as
    JSON text. Returns [(format name, body)], in order."""
    calls = []

    class Response:
        def __init__(self, result): self.result = result
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, limit): return json.dumps(self.result).encode()

    class Opener:
        def open(self, request, timeout):
            body = json.loads(request.data)
            name = body['text']['format']['name']
            calls.append((name, body))
            answer = handler(body)
            extra, answer = answer if name == 'research' else ([], answer)
            return Response({'id': f'resp_offline_{len(calls)}', 'model': CONFIG['model'], 'status': 'completed',
                             'output': [*extra, {'type': 'message', 'content': [
                                 {'type': 'output_text', 'text': json.dumps(answer)}]}],
                             'usage': {'input_tokens': 120, 'output_tokens': 80},
                             **({'tool_usage': {'web_search': {'num_requests': len(extra)}}} if extra else {})})
    monkeypatch.setattr(provider.urllib.request, 'build_opener', lambda _: Opener())
    return calls


def job_of(settings, monkeypatch, *, found=None, pages=10, fmt='pptx', failure=None, prompt='How a modern harbour works'):
    settings.DEBUG = True
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': CONFIG['model'], 'api_key': 'sk-offline-test-only',
                       'parallel_parts': 'true'})

    def answer(body):
        name = body['text']['format']['name']
        if name == 'research':
            if failure == 'http':
                raise urllib.error.HTTPError('https://api.openai.com/v1/responses', 500, 'error', {}, None)
            return searched(*found) if found else searched([], [], searches=0)
        if name == 'plan':
            return planned(body)
        if name == 'additions':
            return {'sections': [{'id': s['id'], 'addition': ''} for s in sent(body)['sections']]}
        return reply(body, {s['id']: written(s['id'], fmt == 'pptx') for s in sent(body)['outline']['sections']},
                     title='Harbours at work')
    calls = transport(monkeypatch, answer)
    feature = SLIDES if fmt == 'pptx' else DOCUMENT
    draft = create_draft(customer, {'feature_id': feature, 'prompt': prompt, 'output_locale': 'en',
                                    'options': {'pages': pages}})
    quote = generation_quote(customer, draft.id, draft.version)
    job, _ = submit_job(customer, quote.id, f'research-{fmt}-{pages}')
    return execute_job(job.id), calls, customer


def attempts(job):
    return list(ProviderAttempt.objects.filter(job=job, stage='research').values_list('status', 'web_searches'))


@pytest.mark.django_db
def test_it_is_on_unless_the_admin_switches_it_off(settings):
    settings.DEBUG = True
    save_config('ai', {'mode': 'local_fixture', 'model': 'm'})
    assert ai_config()['web_research'] is True
    save_config('ai', {'mode': 'local_fixture', 'model': 'm', 'web_research': 'false'})
    assert ai_config()['web_research'] is False
    save_config('ai', {'mode': 'local_fixture', 'model': 'm'})
    assert ai_config()['web_research'] is False, 'kept when the form did not send it'
    save_config('ai', {'mode': 'local_fixture', 'model': 'm', 'web_research': 'true'})
    assert ai_config()['web_research'] is True


def test_it_looks_up_a_new_document_or_a_change_and_never_a_cv_an_outline_a_repair_or_a_new_format():
    on = {**CONFIG, 'mode': 'openai', 'web_research': True}
    data = {'prompt': 'Uzbekistan economy', 'content': {'sections': []}}
    assert WANTED(on, data, SLIDES) and WANTED(on, data, DOCUMENT)
    assert WANTED(on, {**data, 'revision': {'request': 'add statistics', 'edit': {'expand': True}}}, SLIDES)
    assert not WANTED({**on, 'web_research': False}, data, SLIDES)
    assert not WANTED({**on, 'mode': 'local_fixture'}, data, SLIDES)
    assert not WANTED({key: value for key, value in on.items() if key != 'web_research'}, data, SLIDES), \
        'a config without the switch is not looked up'
    assert not WANTED(on, data, 'ai.cv') and not WANTED(on, data, 'ai.outline')
    assert not WANTED(on, {**data, '_stage': 'repair'}, DOCUMENT)
    assert not WANTED(on, {**data, 'revision': {'request': 'as pdf', 'edit': {'format_only': True}}}, SLIDES)


@pytest.mark.django_db
def test_a_long_deck_looks_facts_up_beside_its_plan_and_every_part_is_written_with_them(settings, monkeypatch, looking):
    job, calls, _ = job_of(settings, monkeypatch, found=([POPULATION, UNREAD], [POPULATION['source_url'] + '/']))
    assert job.status == 'succeeded', job.error_code
    assert [name for name, _ in calls] == ['plan', 'research', 'document', 'document']
    asked = calls[1][1]
    assert asked['tools'] == [{'type': 'web_search', 'user_location': {'type': 'approximate', 'country': 'UZ'}}]
    assert asked['tool_choice'] == 'auto' and asked['max_tool_calls'] == research.MAX_SEARCHES
    assert asked['reasoning'] == {'effort': 'low'} and asked['text']['format']['strict'] is True
    assert sent(asked)['request'] == 'How a modern harbour works' and 'change_request' not in sent(asked)
    for _, body in calls[2:]:
        assert sent(body)['researched_facts'] == [{'fact': POPULATION['fact'], 'source': 'stat.uz'}]
        assert research.WRITER_RULE in body['instructions']
    assert 'researched_facts' not in sent(calls[0][1]), 'the plan is made at the same time'
    # The link no search returned is dropped; what is kept stays with the draft, out of what the app is shown.
    draft = GenerationDraft.objects.get()
    assert unpack(draft.encrypted_data)['research'] == stored(POPULATION)
    assert 'research' not in draft_data(draft)
    assert attempts(job) == [('succeeded', 2)]


@pytest.mark.django_db
def test_a_paper_looks_facts_up_first_and_its_top_up_is_shown_them(settings, monkeypatch, looking):
    job, calls, _ = job_of(settings, monkeypatch, found=([POPULATION], [POPULATION['source_url']]), pages=3, fmt='pdf')
    assert job.status == 'succeeded', job.error_code
    names = [name for name, _ in calls]
    assert names[:2] == ['research', 'document'], 'nothing to write beside: it goes first'
    assert sent(calls[1][1])['researched_facts'][0]['fact'] == POPULATION['fact']
    for name, body in calls:
        if name == 'additions':
            assert sent(body)['researched_facts'][0]['fact'] == POPULATION['fact']
            assert research.WRITER_RULE in body['instructions']


@pytest.mark.django_db
@pytest.mark.parametrize('failure', ['none-needed', 'http'])
def test_a_document_that_needs_no_facts_or_whose_search_fails_is_written_as_before(settings, monkeypatch, looking,
                                                                                 failure):
    job, calls, _ = job_of(settings, monkeypatch, failure=None if failure == 'none-needed' else failure)
    assert job.status == 'succeeded', job.error_code and job.error_code == ''
    for name, body in calls:
        if name == 'document':
            assert 'researched_facts' not in sent(body) and research.WRITER_RULE not in body['instructions']
    kept = unpack(GenerationDraft.objects.get().encrypted_data)
    if failure == 'http':
        assert 'research' not in kept and attempts(job) == [('failed', None)]
    else:
        assert kept['research'] == [] and attempts(job) == [('succeeded', 0)]


@pytest.mark.django_db
def test_a_change_is_written_with_the_facts_of_its_document_and_looks_up_only_what_it_adds(settings, monkeypatch,
                                                                                          looking):
    job, calls, customer = job_of(settings, monkeypatch, found=([POPULATION], [POPULATION['source_url']]))
    assert job.status == 'succeeded', job.error_code
    source = GenerationDraft.objects.get()
    change = create_draft(customer, {'feature_id': SLIDES, 'prompt': 'Add the size of the harbour', 'output_locale': 'en',
                                     'options': {'revise_draft_id': str(source.id)}})
    assert unpack(change.encrypted_data)['research'] == stored(POPULATION), 'the change starts from its document’s facts'
    calls.clear()
    harbour = {'fact': 'The harbour covers 4.2 square kilometres.', 'source_url': 'https://port.example/about',
               'source_title': 'About the port', 'quote': '4.2 km²'}
    found = ([harbour, POPULATION], [harbour['source_url'], POPULATION['source_url']])

    def answer(body):
        if body['text']['format']['name'] == 'research':
            return searched(*found)
        return reply(body, {s['id']: written(s['id']) for s in sent(body)['outline']['sections']})
    calls = transport(monkeypatch, answer)
    quote = generation_quote(customer, change.id, change.version)
    revised, _ = submit_job(customer, quote.id, 'research-change')
    revised = execute_job(revised.id)
    assert revised.status == 'succeeded', revised.error_code
    asked = sent(calls[0][1])
    assert calls[0][0] == 'research' and asked['change_request'] == 'Add the size of the harbour'
    assert asked['request'] == 'How a modern harbour works' and asked['already_found'] == [POPULATION['fact']]
    assert [fact['fact'] for fact in sent(calls[1][1])['researched_facts']] == [POPULATION['fact'], harbour['fact']]
    assert unpack(GenerationDraft.objects.get(pk=change.pk).encrypted_data)['research'] == stored(POPULATION, harbour)


def test_the_writer_is_shown_the_facts_after_the_customers_sources_and_never_on_a_cv():
    data = draft(5, 'pptx')
    data['research'] = [POPULATION, {'fact': ''}, 'not a fact']
    body = prompting.request_body(CONFIG, data, SLIDES)
    user = sent(body)
    keys = list(user)
    assert keys.index('researched_facts') == keys.index('excerpts') + 1
    assert user['researched_facts'] == [{'fact': POPULATION['fact'], 'source': 'stat.uz'}]
    assert research.WRITER_RULE in body['instructions']
    assert 'researched_facts' not in sent(prompting.request_body(CONFIG, data, 'ai.cv'))
    data.pop('research')
    body = prompting.request_body(CONFIG, data, SLIDES)
    assert 'researched_facts' not in sent(body) and research.WRITER_RULE not in body['instructions']


def test_a_fact_is_kept_only_when_its_page_was_read_and_a_draft_keeps_at_most_its_share():
    result = {'output': [{'type': 'web_search_call', 'action': {
        'type': 'search', 'sources': [{'type': 'url', 'url': 'https://WWW.Stat.uz/en/x/#part'}]}},
        {'type': 'web_search_call', 'action': {'type': 'open_page', 'url': 'http://lex.uz/docs/-1?ONDATE=01.01.2026'}}]}
    assert research.pages(result) == {'stat.uz/en/x', 'lex.uz/docs/-1?ONDATE=01.01.2026'}
    assert research.searches(result) == 2
    many = [{'fact': f'Fact {n}.', 'source_url': 'https://a.uz', 'quote': ''} for n in range(30)]
    assert research.merged(many[:5], many[3:]) == many[:research.MAX_FACTS]
    assert research.merged([TEMUR], [{**TEMUR, 'fact': TEMUR['fact'].upper()}]) == [TEMUR]


def test_a_researched_figure_survives_the_category_checks_where_the_subject_is_written():
    # A change's explanation slide shown as figures is grounded: without research its year goes.
    data, revised, wanted = changed_body_slide()
    slide = next(item for item in revised['sections'] if item['id'] == wanted)
    slide['layout'] = 'stats'
    text, codes, _ = finished_body(data, revised, wanted)
    assert '1370' not in text and 'ground:number' in codes
    data['research'] = [TEMUR]
    text, codes, _ = finished_body(data, revised, wanted)
    assert text.startswith(SUBJECT.splitlines()[0]) and 'ground:number' not in codes


def test_a_researched_name_never_reaches_a_title_slide():
    data, content = made('figures')
    data['research'] = [{'fact': 'Botir Xolmirzayev wrote the standard textbook in 2019.',
                         'source_url': 'https://a.uz/b', 'quote': ''}]
    content['sections'][0]['body'] = 'Xolmirzayev Botir'
    codes = []
    finished, _ = finish.apply(data, content, file_names=[], codes=codes)
    assert lines(finished['sections'][0]['body']) == [] and 'cover:line' in codes
    assert 'xolmirzayev' in facts.trusted(data, researched=True).lower
    assert 'xolmirzayev' not in facts.trusted(data).lower


def test_a_top_up_is_told_the_facts_only_when_there_are_some():
    data = {'output_locale': 'en', 'prompt': 'Plastic in the oceans', 'research': [POPULATION]}
    content = {'title': 'T', 'sections': [{'id': 's1', 'heading': 'H', 'body': 'Text.'}]}
    body = filling.request_body(CONFIG, data, content, 300)
    assert sent(body)['researched_facts'] == [{'fact': POPULATION['fact'], 'source': 'stat.uz'}]
    assert research.WRITER_RULE in body['instructions']
    data.pop('research')
    body = filling.request_body(CONFIG, data, content, 300)
    assert 'researched_facts' not in sent(body) and research.WRITER_RULE not in body['instructions']


def test_only_the_facts_the_input_budget_leaves_room_for_are_shown():
    data = draft(5, 'pptx')
    alone = provider.body_tokens(provider.largest_body(CONFIG, data, SLIDES))
    many = [{'fact': f'Fact number {n} of the harbour, with a long enough sentence to count.',
             'source_url': f'https://a.uz/{n}', 'quote': ''} for n in range(20)]
    assert research.fitting(CONFIG, data, SLIDES, alone + 100_000, many) == many
    some = research.fitting(CONFIG, data, SLIDES, alone + 1500, many)
    assert 0 < len(some) < len(many) and some == many[:len(some)]
    assert research.fitting(CONFIG, data, SLIDES, alone, many) == []


def test_a_research_call_that_cannot_even_be_recorded_leaves_the_document_to_be_written(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError('database gone')
    monkeypatch.setattr('apps.studio.provider_usage.start_attempt', broken)
    data = {**draft(5, 'pptx'), 'output_locale': 'en'}
    assert research.run({**CONFIG, 'mode': 'openai', 'web_research': True}, data, SLIDES, 'not-a-job') is None


def uz_fact(text, n=1):
    return {'fact': text, 'source_url': f'https://stat.uz/uz/{n}', 'source_title': 'Statistika', 'quote': ''}


# Facts as research has written them for an Uzbek document: one clean, one sliding into Kazakh and Mongolian
# part-way, one written in Russian, one with an Uzbek word in Cyrillic, one mixing a third script into a word.
CLEAN = uz_fact('2025-yilda O‘zbekistonda 887 ming gektarda suv tejovchi texnologiyalar joriy etildi.', 1)
DRIFTED = uz_fact('Akademiya ota-onalarga ovqatlanish paytida телефондарын қоя тұруын ұсынады va uyqudan '
                  'өмнө ekranni o‘chirishni tavsiya qiladi.', 2)
RUSSIAN = uz_fact('По данным агентства, в 2025 году в Узбекистане было сэкономлено 10 млрд кубометров воды.', 3)
CYRILLIC_WORD = uz_fact('2025-yil 1-yanvar holatiga aholi zichligi 1 kvadrat kilometrga 83,6 kishini ташкил etdi.', 4)
THIRD_SCRIPT = uz_fact('Suvni tejash dasturi 2028-yilgacha պահպանlash choralarini belgilaydi.', 5)
# Mongolian in Latin letters, which only its words give away (улсын, хамтдаа, үндсэн хэсэг гэж).
LATIN_MONGOLIAN = uz_fact('Suvni tejash olon ulsin xamtad ajillagaani undsen xeseg gej baholanadi.', 6)


def test_a_fact_in_a_neighbouring_language_is_dropped_and_an_uzbek_word_in_cyrillic_is_put_into_latin():
    data = {'output_locale': 'uz', 'prompt': 'Suvni tejash haqida 10 slayd'}
    kept = research.in_language(data, [CLEAN, DRIFTED, RUSSIAN, CYRILLIC_WORD, THIRD_SCRIPT, LATIN_MONGOLIAN])
    assert kept == [CLEAN, {**CYRILLIC_WORD, 'fact': CYRILLIC_WORD['fact'].replace('ташкил', 'tashkil')}]
    # An English document is in Latin letters too, and its English is never taken for Mongolian (deer, bazaar).
    english = uz_fact('In 2025 the water committee counted every deer near the bazaar reservoir.', 7)
    kept = research.in_language({**data, 'output_locale': 'en'}, [RUSSIAN, DRIFTED, english])
    assert kept == [english]


def test_a_russian_document_keeps_its_russian_facts_and_one_about_another_cyrillic_language_its_words():
    # Russian writes э after a consonant (сэкономлено), which the foreign-word check takes for Mongolian.
    assert research.in_language({'output_locale': 'ru', 'prompt': 'Экономия воды, 10 слайдов'}, [RUSSIAN]) == [RUSSIAN]
    about_kazakh = {'output_locale': 'uz', 'prompt': 'Qozoq tilidagi o‘zlashma so‘zlar haqida referat'}
    kept = research.in_language(about_kazakh, [DRIFTED])
    assert len(kept) == 1 and not scripts.CYRILLIC.search(kept[0]['fact'])


@pytest.mark.django_db
def test_research_keeps_only_the_facts_in_the_documents_language(monkeypatch):
    pages = [fact['source_url'] for fact in (CLEAN, DRIFTED, RUSSIAN, CYRILLIC_WORD)]
    transport(monkeypatch, lambda body: searched([CLEAN, DRIFTED, RUSSIAN, CYRILLIC_WORD], pages))
    data = {**draft(5, 'pptx'), 'output_locale': 'uz', 'prompt': 'Suvni tejash haqida 5 slayd'}
    found = research.run({**CONFIG, 'mode': 'openai', 'web_research': True}, data, SLIDES, 'uz-facts')
    assert [fact['fact'] for fact in found] == [CLEAN['fact'], CYRILLIC_WORD['fact'].replace('ташкил', 'tashkil')]


@pytest.mark.parametrize('category, looked_up', [
    ('slides.mavzu', True), ('slides.tadbir.tarbiyaviy_soat', True), ('pdf.kurs_ishi', True), ('pdf.test', True),
    ('slides.hisobot', False), ('slides.kompaniya', False), ('pdf.biz.biznes_reja', False),
    ('pdf.xat.ariza', False)], ids=['mavzu', 'tarbiyaviy', 'kurs', 'test', 'hisobot', 'kompaniya', 'biznes', 'ariza'])
def test_a_category_of_the_customers_own_facts_is_never_looked_up(category, looked_up):
    on = {**CONFIG, 'mode': 'openai', 'web_research': True}
    data = {'prompt': 'x', 'content': {'sections': []}, 'options': {'category': category}}
    assert WANTED(on, data, SLIDES if category.startswith('slides') else DOCUMENT) is looked_up


def deck_of(category, slides, prompt='x'):
    return {'prompt': prompt, 'output_locale': 'uz', 'output_format': 'pptx', 'source_text': '', 'excerpts': [],
            'options': {'category': category}, 'content': {'sections': [{'id': f's{n}'} for n in range(1, slides + 1)]}}


@pytest.mark.parametrize('category, slides, looked_up', [
    ('slides.pitch', 3, True), ('slides.himoya', 8, True), ('slides.himoya', 6, False),
    ('slides.tadbir.pedkengash', 6, True), ('slides.tadbir.ota_onalar', 3, True), ('slides.hisobot', 14, False),
    ('slides.kompaniya', 14, False)],
    ids=['pitch', 'himoya', 'himoya-without-relevance', 'pedkengash', 'ota-onalar', 'hisobot', 'kompaniya'])
def test_a_deck_of_the_customers_own_facts_is_looked_up_only_for_a_slide_of_its_subject(category, slides,
                                                                                         looked_up):
    # The owner's call (December 2026): a defence's relevance, a pitch's problem and market, a council's essence and
    # a meeting's talk carry checked facts as every other deck does; a report or a company deck has no such slide.
    on = {**CONFIG, 'mode': 'openai', 'web_research': True}
    assert WANTED(on, deck_of(category, slides), SLIDES) is looked_up


def test_such_a_deck_looks_up_only_what_its_subject_slides_may_state():
    pitch = research.request_body(CONFIG, deck_of('slides.pitch', 8, 'Pitch: onlayn non yetkazib berish ilovasi'))
    assert json.loads(pitch['input'])['look_up_only'] == research.FOCUS['slides.pitch']
    assert 'When look_up_only is given' in pitch['instructions']
    topic = research.request_body(CONFIG, deck_of('slides.mavzu', 8, 'Amir Temur haqida taqdimot'))
    assert 'look_up_only' not in json.loads(topic['input'])


def test_only_a_category_documents_search_is_told_to_keep_the_requests_terms():
    """A fact found as "bosh miya ustuni" sat beside the deck's "miya pog‘onasi"; a plain document is asked as before."""
    from apps.studio import uzbek_deck
    russian = {**deck_of('slides.mavzu', 8, 'Ядра ствола мозга'), 'output_locale': 'ru'}
    topic = research.request_body(CONFIG, russian)
    assert topic['instructions'] == f'{research.INSTRUCTIONS}\n{research.CATEGORY_INSTRUCTIONS}'
    assert research.request_body(CONFIG, draft(5, 'pptx'))['instructions'] == research.INSTRUCTIONS
    # An Uzbek deck's slides are made of what is looked up, so its search is also told what to bring back.
    uzbek = research.request_body(CONFIG, deck_of('slides.mavzu', 8, 'Miya pog‘onasi o‘zaklari'))
    assert uzbek['instructions'] == f"{topic['instructions']}\n{uzbek_deck.LOOK_UP}"


def test_every_deck_with_a_slide_of_its_subject_is_one_of_the_customers_own_facts_and_says_what_it_looks_up():
    marked = {entry.id for entry in catalogue._catalogue().entries.values()
              if any(part.get('researched') for part in entry.parts)}
    assert marked == set(research.FOCUS) == research.OWN_FACTS - {'slides.hisobot', 'slides.kompaniya'}


def test_the_writer_is_told_which_slides_of_such_a_deck_may_state_what_was_looked_up():
    data = deck_of('slides.pitch', 8)
    rows = {row['slot']: row for row in category_prompting.rows(data, data['content']['sections'])}
    assert {slot for slot, row in rows.items() if row.get('researched')} == {'muammo', 'bozor'}
    assert 'researched_facts' in rows['bozor']['holds'] and 'Manba: <whose>' in rows['bozor']['holds']


PITCH_MARKET = {'fact': 'O‘zbekistonda 2024-yilda elektron tijorat hajmi 15,2 trln so‘mni tashkil etdi.',
                'source_url': 'https://www.stat.uz/uz/matbuot-markazi/yangiliklar/e-commerce',
                'source_title': 'Elektron tijorat', 'quote': '15,2 trln so‘m'}


@pytest.mark.parametrize('with_research', [True, False], ids=['researched', 'not-researched'])
def test_a_pitch_states_a_researched_market_figure_on_its_market_slide_and_nowhere_else(with_research):
    data = deck_of('slides.pitch', 14, 'Pitch: onlayn non yetkazib berish ilovasi, Toshkent')
    if with_research:
        data['research'] = stored(PITCH_MARKET)
    slots = [slot['id'] for slot in skeleton.slots(catalogue.get('slides.pitch'), 14, frozenset())]
    figure = 'Elektron tijorat: 15,2 trln so‘m (2024)\nManba: stat.uz'
    content = {'title': 'NonGo', 'sections': [
        {'id': f's{n}', 'heading': '', 'body': figure if slot in ('bozor', 'moliya') else 'Matn.', 'layout': 'bullets',
         'notes': ''} for n, slot in enumerate(slots, 1)]}
    finished, _ = finish.apply(data, content)
    body = {slot: section['body'] for slot, section in zip(slots, finished['sections'])}
    # The market slide may say whose figure it is; the finances slide is the customer's own, researched or not.
    assert (body['bozor'] == figure) is with_research
    assert '15,2' not in body['moliya'] and 'stat.uz' not in body['moliya']


# ---------------------------------------------------------------- a study paper's online sources


def test_the_pages_the_facts_were_read_on_are_online_sources_as_the_papers_language_writes_them():
    law = {'fact': 'Ta’lim to‘g‘risidagi qonun 2020-yilda qabul qilingan.', 'source_url': "https://lex.uz/docs/O'zbekiston#top",
           'source_title': 'Закон «Об образовании»', 'quote': '', 'read_on': '2026-12-01'}
    wiki = {'fact': 'Temur 1336-yilda tug‘ilgan.', 'source_url': 'https://ru.wikipedia.org/wiki/%D0%A2%D0%B8%D0%BC%D1%83%D1%80',
            'source_title': 'Тимур — Википедия', 'quote': ''}
    again = {**POPULATION, 'fact': 'Another figure.', 'source_url': 'http://www.stat.uz/en/press-center/news/population/'}
    data = {'research': stored(POPULATION, TEMUR, again) + [law, wiki]}
    today = datetime.datetime.now(research.TASHKENT).strftime('%d.%m.%Y')
    uz = research.references(data, 'uz')
    # One line a page, in the order found; a page that gave no title, or one in an alphabet the paper does not print,
    # is named by its site; the address is ASCII, so no alphabet rule changes it; a page with no day read has none.
    assert uz == [
        f'Demographic situation [Elektron resurs]. – URL: https://stat.uz/en/press-center/news/population '
        f'(murojaat sanasi: {today}).',
        f'samdu.uz [Elektron resurs]. – URL: https://www.samdu.uz/en/pages/BIOGRAPHIES (murojaat sanasi: {today}).',
        'lex.uz [Elektron resurs]. – URL: https://lex.uz/docs/O%27zbekiston (murojaat sanasi: 01.12.2026).',
        'ru.wikipedia.org [Elektron resurs]. – URL: https://ru.wikipedia.org/wiki/%D0%A2%D0%B8%D0%BC%D1%83%D1%80.']
    assert [scripts.to_script(line, 'uz') for line in uz] == uz
    ru = research.references(data, 'ru')
    assert ru[2:] == ['Закон «Об образовании» [Электронный ресурс]. – URL: https://lex.uz/docs/O%27zbekiston '
                      '(дата обращения: 01.12.2026).',
                      'Тимур — Википедия [Электронный ресурс]. – URL: https://ru.wikipedia.org/wiki/Тимур.']
    assert research.references(data, 'en')[0] == (
        f'Demographic situation [Electronic resource]. – URL: https://stat.uz/en/press-center/news/population '
        f'(accessed {today}).')
    # However a page is written, it is the same page.
    assert research.pages_in(ru[3]) == research.pages_in(uz[3]) == {'ru.wikipedia.org/wiki/Тимур'}
    assert research.pages_of(data) == {'stat.uz/en/press-center/news/population', 'samdu.uz/en/pages/BIOGRAPHIES',
                                       "lex.uz/docs/O'zbekiston", 'ru.wikipedia.org/wiki/Тимур'}
    pdf = {'fact': 'F.', 'source_url': 'https://whc.unesco.org/document/205746#page=1', 'quote': '',
           'source_title': '# Silk Roads: Zarafshan-Karakum Corridor…'}
    assert research.references({'research': [pdf]}, 'en') == [
        'Silk Roads: Zarafshan-Karakum Corridor [Electronic resource]. – URL: https://whc.unesco.org/document/205746.']
    many = {'research': [{'fact': f'Fact {n}.', 'source_url': f'https://a.uz/{n}', 'source_title': '', 'quote': ''}
                         for n in range(20)]}
    assert len(research.references(many, 'uz')) == research.MAX_REFERENCES and research.references({}, 'uz') == []


def studied(body, research_found=True):
    """A mustaqil ish's references part as the model wrote it, finished: (data, section, codes)."""
    data = {'prompt': 'Mustaqil ish: O‘zbekiston aholisi. Manbalar: Karimov A. Demografiya asoslari. – Toshkent, 2019.',
            'output_locale': 'uz', 'options': {'category': 'pdf.mustaqil_ish'}}
    if research_found:
        data['research'] = stored(POPULATION, TEMUR)
    content = {'title': 'O‘zbekiston aholisi',
               'sections': [{'id': 'references', 'heading': '', 'body': body, 'items': [], 'layout': 'list'}]}
    codes = []
    made, _ = finish.apply(data, content, file_names=[], codes=codes)
    return data, next(section for section in made['sections'] if section['id'] == 'references'), codes


def test_a_study_paper_lists_those_pages_after_the_customers_sources_each_once():
    # A change's model copies the research's own line back, in its own words: it is put back as the list writes it,
    # never dropped as a source the customer did not give.
    copied = ('Aholi soni [Elektron resurs]. – URL: https://www.stat.uz/en/press-center/news/population '
              '(murojaat sanasi: 01.01.2026).')
    data, section, codes = studied('1. Karimov A. Demografiya asoslari. – Toshkent, 2019.\n2. ' + copied)
    assert [item['text'] for item in section['items']] == ['Karimov A. Demografiya asoslari. – Toshkent, 2019.']
    assert section['body'].split('\n') == research.references(data, 'uz') and len(section['body'].split('\n')) == 2
    assert 'source:dropped' not in codes
    # With nothing looked up the same line is no one's source.
    _, section, codes = studied('1. Karimov A. Demografiya asoslari. – Toshkent, 2019.\n2. ' + copied, False)
    assert section['body'] == '' and 'source:dropped' in codes
    # With no source of the customer's, the pages are the whole list: the template draws the form for books first.
    data, section, codes = studied('')
    assert section['items'] == [] and section['body'].split('\n') == research.references(data, 'uz')


def test_a_change_never_reads_a_page_looked_up_in_the_sources_as_the_customers():
    line = 'Aholi soni 39 535,2 ming kishi [Elektron resurs]. – URL: https://stat.uz/en/press-center/news/population.'
    data = {'prompt': 'Mustaqil ish: aholi.', 'output_locale': 'uz', 'options': {'category': 'pdf.mustaqil_ish'},
            'revision': {'request': 'Qisqartiring',
                         'base_content': {'sections': [{'id': 'references', 'heading': '', 'body': line,
                                                        'items': []}]}}}
    figure = frozenset(numbers.values('39 535,2'))
    assert figure and figure <= facts.trusted(data).values, 'a verified source of the customer is theirs next time'
    data['research'] = stored(POPULATION)
    assert not figure & facts.trusted(data).values
