"""Web searches made by this server for research (apps/studio/websearch.py, research._searched_here).

With a Serper key saved and switched on (Admin → Integrations → Web search),
research asks the model what to search for, searches here, reads the first
pages and shows the model the parts of them that match, to pick the facts out:
$1 per 1,000 searches instead of the $10 the Responses API's own tool costs.
Without a key, switched off, or when no search answers, the model searches
itself as before. A fact is kept only with a page a search here returned; a
page is read only from a public address.
Nothing here reaches the network: tests/conftest.py refuses it, and these tests fake Serper and the pages.
"""
import datetime
import email.message
import http.server
import io
import ipaddress
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from apps.core.errors import DomainError
from apps.core.services import execute_job, submit_job
from apps.studio import research, uzbek_deck, websearch
from apps.studio.domain import SLIDES, create_draft, generation_quote, unpack
from apps.studio.models import GenerationDraft, ProviderAttempt
from operations.integrations import save_config, search_config
from tests.test_generation_quality import reply, sent
from tests.test_operations import staff_client
from tests.test_parallel_parts import planned, written
from tests.test_platform import account
from tests.test_provider_contract import CONFIG
from tests.test_research import POPULATION, UNREAD, searched, stored, transport
from tests.test_studio import paid

# The real ones: tests/conftest.py refuses them everywhere else.
WANTED, SEARCH, READ = research.wanted, websearch.search, websearch.read
KEY = 'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0'
PAGE = ('Demographic situation', 'Home\nNews\nContacts\n'
        'On 1 January 2025 the permanent population of Uzbekistan was 38 321,6 thousand people.\n'
        'The weather in the capital was sunny and warm for the season, as every spring.\n'
        'Population growth in 2024 was 2,1 percent, the agency reported.\n' + 'Menu item\n' * 40)


@pytest.fixture
def looking(monkeypatch):
    monkeypatch.setattr(research, 'wanted', WANTED)


def found(query, api_key, timeout=None):
    """Serper's results for any query: the statistics page and a video, as Google ranks them."""
    return [{'url': POPULATION['source_url'], 'title': 'Demographic situation',
             'snippet': 'Population of Uzbekistan 38 321,6 thousand', 'date': 'Jan 15, 2025'},
            {'url': 'https://www.youtube.com/watch?v=1', 'title': 'Video', 'snippet': 'A video', 'date': ''}]


def job_of(settings, monkeypatch, *, searches, facts, search=found, read=lambda url, until: PAGE, enabled='true'):
    """A ten-slide deck written with searching here on: the model's answers by request, Serper's and the pages
    faked. Returns (job, [(format name, body)])."""
    settings.DEBUG = True
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': CONFIG['model'], 'api_key': 'sk-offline-test-only',
                       'parallel_parts': 'true'})
    save_config('search', {'search_key': KEY, 'enabled': enabled})
    looked_up = []
    monkeypatch.setattr(websearch, 'search', lambda query, api_key, timeout=None: (
        looked_up.append((query, api_key)), search(query, api_key, timeout))[1])
    monkeypatch.setattr(websearch, 'read', read)

    def answer(body):
        name = body['text']['format']['name']
        if name == 'research_queries':
            return {'searches': searches}
        if name == 'research_facts':
            return {'facts': facts}
        if name == 'research':
            return searched([POPULATION], [POPULATION['source_url']], searches=2)
        if name == 'plan':
            return planned(body)
        return reply(body, {s['id']: written(s['id'], True) for s in sent(body)['outline']['sections']},
                     title='Harbours at work')
    calls = transport(monkeypatch, answer)
    draft = create_draft(customer, {'feature_id': SLIDES, 'prompt': 'How a modern harbour works',
                                    'output_locale': 'en', 'options': {'pages': 10}})
    quote = generation_quote(customer, draft.id, draft.version)
    job, _ = submit_job(customer, quote.id, 'research-here')
    return execute_job(job.id), calls, looked_up


def stages(job):
    return list(ProviderAttempt.objects.filter(job=job, stage__startswith='research').order_by('created_at')
                .values_list('stage', 'provider', 'status', 'web_searches'))


# ---------------------------------------------------------------- research with searching here


@pytest.mark.django_db
def test_the_model_says_what_to_search_this_server_searches_and_reads_and_the_model_picks_the_facts(
        settings, monkeypatch, looking):
    job, calls, looked_up = job_of(settings, monkeypatch, searches=[
        {'query': 'Uzbekistan permanent population 2025', 'need': 'population'},
        {'query': '  uzbekistan PERMANENT population 2025 ', 'need': 'the same again'}],
        facts=[POPULATION, UNREAD])
    assert job.status == 'succeeded', job.error_code
    names = [name for name, _ in calls]
    assert 'research' not in names, 'the model searched nothing itself'
    assert names.index('research_queries') < names.index('research_facts') < names.index('document')
    asked = dict(calls)['research_queries']
    assert 'tools' not in asked and asked['instructions'] == research.QUERY_INSTRUCTIONS
    assert sent(asked)['request'] == 'How a modern harbour works'
    # One search, said twice: searched once, with the saved key.
    assert looked_up == [('Uzbekistan permanent population 2025', KEY)]
    reading = dict(calls)['research_facts']
    assert 'tools' not in reading and reading['instructions'] == research.READ_INSTRUCTIONS
    shown = sent(reading)
    assert shown['searches'] == [{'query': 'Uzbekistan permanent population 2025', 'need': 'population'}]
    # The video is not read; the page is shown as its snippet and its lines that match, not its menus.
    [page] = shown['pages']
    assert page['url'] == POPULATION['source_url'] and page['title'] == 'Demographic situation'
    assert page['date'] == 'Jan 15, 2025'
    assert page['text'].startswith('Population of Uzbekistan 38 321,6 thousand\n')
    assert '38 321,6 thousand people' in page['text'] and 'Population growth in 2024' in page['text']
    assert 'Menu item' not in page['text'] and 'weather' not in page['text']
    # A fact from a page no search here returned is dropped, as when the model searches.
    writing = [body for name, body in calls if name == 'document']
    assert writing and all(sent(body)['researched_facts'] == [{'fact': POPULATION['fact'], 'source': 'stat.uz'}]
                           for body in writing)
    assert unpack(GenerationDraft.objects.get().encrypted_data)['research'] == stored(POPULATION)
    # The AI usage page shows each step: the searches here apart, under Serper, with their count.
    assert stages(job) == [('research_queries', 'openai', 'succeeded', None),
                           ('research_search', 'serper', 'succeeded', 1),
                           ('research', 'openai', 'succeeded', None)]


@pytest.mark.django_db
def test_a_document_that_needs_nothing_looked_up_searches_nothing(settings, monkeypatch, looking):
    job, calls, looked_up = job_of(settings, monkeypatch, searches=[], facts=[POPULATION])
    assert job.status == 'succeeded', job.error_code
    names = [name for name, _ in calls]
    assert 'research_queries' in names and 'research_facts' not in names and 'research' not in names
    assert looked_up == []
    assert unpack(GenerationDraft.objects.get().encrypted_data)['research'] == []
    assert stages(job) == [('research_queries', 'openai', 'succeeded', None)]


@pytest.mark.django_db
def test_when_no_search_here_answers_the_model_searches_itself(settings, monkeypatch, looking):
    def spent(query, api_key, timeout):
        raise urllib.error.HTTPError('https://google.serper.dev/search', 400, 'Not enough credits', {}, None)
    job, calls, _ = job_of(settings, monkeypatch, searches=[{'query': 'Uzbekistan population', 'need': ''}],
                           facts=[], search=spent)
    assert job.status == 'succeeded', job.error_code
    names = [name for name, _ in calls]
    assert names.index('research_queries') < names.index('research') and 'research_facts' not in names
    assert dict(calls)['research']['tools'][0]['type'] == 'web_search'
    assert unpack(GenerationDraft.objects.get().encrypted_data)['research'] == stored(POPULATION)
    assert stages(job) == [('research_queries', 'openai', 'succeeded', None),
                           ('research_search', 'serper', 'failed', None),
                           ('research', 'openai', 'succeeded', 2)]


@pytest.mark.django_db
def test_a_page_that_cannot_be_read_is_shown_as_its_snippet(settings, monkeypatch, looking):
    def unreadable(url, until):
        raise socket.timeout('too slow')
    job, calls, _ = job_of(settings, monkeypatch, searches=[{'query': 'Uzbekistan population', 'need': ''}],
                           facts=[POPULATION], read=unreadable)
    assert job.status == 'succeeded', job.error_code
    [page] = sent(dict(calls)['research_facts'])['pages']
    assert page['text'] == 'Population of Uzbekistan 38 321,6 thousand'
    assert unpack(GenerationDraft.objects.get().encrypted_data)['research'] == stored(POPULATION)


@pytest.mark.django_db
def test_a_saved_key_that_is_switched_off_leaves_the_search_to_the_model(settings, monkeypatch, looking):
    job, calls, looked_up = job_of(settings, monkeypatch, searches=[{'query': 'q', 'need': ''}], facts=[],
                                   enabled='false')
    assert job.status == 'succeeded', job.error_code
    names = [name for name, _ in calls]
    assert 'research' in names and 'research_queries' not in names and looked_up == []


def test_the_model_searching_itself_is_asked_as_before():
    """The model's own search is the fallback: what it is told did not change when searching here was added."""
    assert research.INSTRUCTIONS.startswith('You look up facts on the web for a document')
    assert research.DECIDING in research.INSTRUCTIONS and research.DECIDING in research.QUERY_INSTRUCTIONS
    assert research.SOURCES in research.READ_INSTRUCTIONS
    assert 'never from memory' in research.READ_INSTRUCTIONS


# ---------------------------------------------------------------- the Admin card


@pytest.mark.django_db
def test_the_key_is_checked_when_saved_never_shown_and_tested_with_one_search(settings, monkeypatch):
    settings.DEBUG = True
    for bad, code in (({'search_key': 'short'}, 'invalid_search_key'),
                      ({'search_key': 'has a space in it, twenty chars'}, 'invalid_search_key'),
                      ({'enabled': 'true'}, 'search_not_configured')):
        with pytest.raises(DomainError) as refused:
            save_config('search', bad)
        assert refused.value.code == code
    assert search_config()['ready'] is False
    client, _ = staff_client('Administrator')
    saved = client.post('/ops/integrations?lang=en', {'integration': 'search', 'action': 'save', 'search_key': KEY,
                                                      'enabled': 'true'})
    assert saved.status_code == 302
    assert search_config() == {'enabled': True, 'api_key': KEY, 'configured': True, 'ready': True}
    page = client.get('/ops/integrations?lang=en').content.decode()
    assert KEY not in page and 'Web search (Serper)' in page and 'id="search-settings"' in page
    # A blank field keeps the key.
    save_config('search', {'enabled': 'false'})
    assert search_config()['api_key'] == KEY and search_config()['ready'] is False
    monkeypatch.setattr(websearch, 'search', found)
    tested = client.post('/ops/integrations?lang=en', {'integration': 'search', 'action': 'test'})
    assert tested.status_code == 302 and 'search_connected' in tested['Location']

    def refused_key(query, api_key, timeout=None):
        raise urllib.error.HTTPError('https://google.serper.dev/search', 403, 'Unauthorized', {}, None)
    monkeypatch.setattr(websearch, 'search', refused_key)
    page = client.post('/ops/integrations?lang=en', {'integration': 'search', 'action': 'test'}).content.decode()
    assert 'Serper did not answer the test search' in page


# ---------------------------------------------------------------- searching and reading


class Response:
    def __init__(self, body, content_type='application/json'):
        self.body, self.headers = io.BytesIO(body), email.message.Message()
        self.headers['Content-Type'] = content_type

    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read1(self, limit=-1): return self.body.read1(limit)
    read = read1


def opener(monkeypatch, response, sent_requests):
    class Opener:
        def open(self, request, timeout):
            sent_requests.append((request, timeout))
            return response
    monkeypatch.setattr(websearch.urllib.request, 'build_opener', lambda *handlers: Opener())


def public(monkeypatch, address='93.184.216.34'):
    """Every host name resolves to `address`; an address stays itself."""
    def resolve(host, *args, **kwargs):
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return [(2, 1, 6, '', (address, 443))]
        return [(2, 1, 6, '', (host, 443))]
    monkeypatch.setattr(websearch.socket, 'getaddrinfo', resolve)


def picked(fact, own_words='', *, title='', text='', date=None):
    """What a new Uzbek deck keeps of a fact picked out of this page."""
    page = {'url': 'https://stat.uz/a', 'title': title, 'text': text, **({'date': date} if date else {})}
    return research._on_page({'fact': fact, 'page': 1, 'own_words': own_words}, [page])


def test_a_fact_names_one_of_the_pages_it_was_shown_and_quotes_only_what_stands_there():
    """Page 0 was read as the last page, and a sentence the page does not have was kept as its own words."""
    page = {'url': 'https://ziyouz.com/a', 'title': 'Boburnoma', 'text': 'Andijon viloyatining yetti qasabasi bor, deb yozadi Bobur.'}
    for number, kept in ((0, False), (1, True), (2, False), (-1, False)):
        assert (research._on_page({'fact': 'Andijonda qasabalar bor.', 'page': number, 'own_words': ''}, [page]) is not None) is kept
    for words, kept in (('Andijon viloyatining yetti qasabasi bor', True), ('Andijonning qovuni xo‘b bo‘lur', False)):
        found = research._on_page({'fact': 'Andijonda qasabalar bor.', 'page': 1, 'own_words': words}, [page])
        assert (found.get('words') == words) is kept and ('words' in found) is kept


def test_every_number_of_a_fact_stands_on_its_page_as_a_whole():
    text = ('Oʻzbekiston aholisi 2025-yil 1-yanvar holatiga 38 321,6 ming kishini tashkil etdi.\n'
            'Toshkent shahri | 2 694,4 | 2 862,4 | 3 040,8\nUlush, foizda 100 200 300\n1127-modda. Vorislik. Urush 1941–45-yillarda.')
    for fact in ('2025-yil 1-yanvarda aholi 38 321,6 ming kishi edi.', 'Aholi 38,321.6 ming kishi.', 'Toshkentda 3 040,8 ming kishi yashaydi.',
                 'Ulushi 200 ga yetdi.', '1127-modda vorislik haqida.', 'Urush 1945-yilda tugadi.', 'Aholi soni ortib bormoqda.'):
        assert picked(fact, text=text), fact
    # A piece of a number, or of two run together, is no number of the page.
    for fact in ('Aholi 8 million kishi edi.', 'Toshkent aholisi 40 foizga oshdi.', '112-modda vorislik haqida.', 'Aholi 1,6 foizga oʻsdi.',
                 'Ulushi 20 ga yetdi.', 'Aholi 6 mingga koʻpaydi.', 'Urush 1954-yilda tugadi.'):
        assert picked(fact, text=text) is None, fact
    # The date the search gave for the page is shown to the model too, and may be its fact's year.
    assert picked('2018-yilgi tadqiqot buni bahsli deydi.', text='Bir tadqiqot', date='by A. Karim · 2018')


def test_a_true_fact_is_kept_however_its_page_prints_the_number():
    for text, fact in (
            # A date in figures: its day, its month and its year. lex.uz prints every law's so, and often nowhere else.
            ('21.12.1995. Oʻzbekiston Respublikasining Fuqarolik kodeksi', 'Kodeks 1995-yil 21-dekabrda tasdiqlangan.'),
            ('Указ Президента от 28.01.2022 г. № УП-60', 'PF-60-son Farmon 2022-yil 28-yanvarda imzolangan.'),
            ('Qabul qilingan sana: 28/01/2022', 'Farmon 2022-yil 28-yanvarda imzolangan.'),
            ('Published 2022-01-08', 'Hisobot 2022-yil 8-yanvarda chiqqan.'), ('1441.02.09', 'U 1441-yil 9-fevralda tugʻilgan.'),
            ('Aholi soni | 01.2024 | 01.2025', 'Aholi soni 2025-yil yanvarda oʻsgan.'),
            # A zero that says nothing.
            ('На 01 января 2025 года', '2025-yil 1-yanvar holatiga koʻra.'), ('2 044,0 ming kishi', 'U yerda 2 044 ming kishi yashaydi.'),
            ('r = .21, p < .001', 'Bogʻliqlik 0,21 ga teng (p < 0,001).'),
            # Figures set above the line or below it, and a note's figure after a year.
            ('CO₂ chiqindilari 12 mln tonna', 'CO2 chiqindilari 12 mln tonnaga yetdi.'), ('448 924 km²', 'Maydoni 448 924 km2.'),
            ('PM₂.₅ zarralari', 'PM2.5 zarralari koʻpaygan.'), ('Urush 1945² yilda tugadi', 'Urush 1945-yilda tugadi.'),
            ('Qonunning 28¹-moddasi', 'Qonunning 28¹-moddasiga koʻra sotuvchi narxni koʻrsatadi.'),
            # Thousands set apart by any space, by commas or by points.
            ('38\u2009321,6 ming', 'Aholi 38 321,6 ming kishi.'), ('38\u202f321.6 ming', 'Aholi 38 321,6 ming kishi.'),
            ('62,566.6 million', 'Aylanma 62 566,6 mln dollar.'), ('1.234.567 kishi', 'U yerda 1 234 567 kishi yashaydi.'),
            ('37,543 people', 'U yerda 37 543 kishi yashaydi.'), ('0.125 of them', 'Ularning 0,125 qismi.'),
            # The end of a span is a year, however short it is printed.
            ('2024/25 oʻquv yili', '2025-yilda tugagan oʻquv yili.'), ('milodiy 127/8-yil', 'Bu milodiy 128-yil.'),
            ('Shimoliy urush, 1700 – 21', 'Urush 1721-yilda tugadi.'), ('hukmronligi 241-72', 'U 272-yilgacha hukm surdi.'),
            ('the First Punic War (264–41 BC)', 'Urush miloddan avvalgi 241-yilda tugadi.'), ('175/4 BCE', 'Miloddan avvalgi 174-yil.'),
            ('2021–27 yillar dasturi', 'Dastur 2027-yilgacha moʻljallangan.'),
            # What a page prints in words or in short: a count up to ten, a decade.
            ('Ten articles met all eligibility criteria.', 'Mezonlarga 10 ta maqola mos keldi.'),
            ('20-yillarning ikkinchi yarmida', 'Harakat 1920-yillarning ikkinchi yarmida soʻndi.')):
        assert picked(fact, text=text), fact


def test_a_figure_its_page_never_states_is_no_fact_of_it():
    ahead = datetime.date.today().year
    for text, fact in (
            # A fraction is no whole number, and a whole number no fraction.
            ('Aholi 6,5 foizga oʻsdi', 'Aholi 65 foizga oʻsdi.'), ('Aholi 65 foizga oʻsdi', 'Aholi 6,5 foizga oʻsdi.'),
            ('38 321,6 ming kishi', 'Aholi 383 216 ming kishi.'), ('p < .05', 'Ulushi 5 foiz.'), ('3 040,8 ming', 'Ulushi 40,8 foiz.'),
            # The halves of two numbers, or of a date, are no year.
            ('1200–800 yillar', 'Bu 1800-yilda boʻldi.'), ('2024-12-05', 'Bu 2012-yilda boʻldi.'), ('2019-06', 'Bu 2006-yilda boʻldi.'),
            ('21.12.1995', 'Bu 2112-yilda boʻldi.'), ('Tel.: 71 202-80-80', 'U yerda 280 kishi ishlaydi.'), ('120/80', 'Bosim 180 ga yetdi.'),
            ('Bu 2026-yil edi\n– 34 kishi', 'Bu 2034-yilda boʻladi.'), ('5.1.10-band', 'Bu 110 kishi edi.'),
            ('doi: 10.1016/j.sleep.2023', '10 kishi soʻralgan.'), ('Twelve articles were read.', 'Mezonlarga 12 ta maqola mos keldi.'),
            ('Har oilada bolalar koʻp', 'Har oilada oʻrtacha 3,5 ta bola bor.'),
            # The number of a document that looks like a span reaches years ahead of today.
            (f'{ahead - 6}-{(ahead + 19) % 100}', f'Bu {ahead + 19}-yilda boʻladi.')):
        assert picked(fact, text=text) is None, fact


def test_the_words_a_fact_quotes_are_kept_in_latin_letters_only_when_they_are_uzbek():
    def quoted(words, locale='uz'):
        fact = picked('Bobur Andijonda tugʻilgan.', words, text=f'Bobur haqida.\n{words}')
        return research.in_language({'output_locale': locale, 'prompt': 'Bobur haqida slayd'}, [fact])[0]['words']
    assert quoted('Халқ сўзи — ҳақ сўзи.') == 'Xalq soʻzi — haq soʻzi.'.replace('ʻ', '‘')
    assert quoted('Амир Темур давлатни адолат билан бошқарди.') == 'Amir Temur davlatni adolat bilan boshqardi.'
    assert quoted('Har kimdin yaxshiligʻ qolsa, yaxshi.').startswith('Har kimdin yaxshilig')
    for foreign in ('Он родился в Андижане в 1483 году и стал правителем.', 'Знание — сила, а незнание — беда.',
                    'Работник имеет право расторгнуть трудовой договор.', 'Бидний өвөг дээдэс тал нутгийг эзэгнэж байв.',
                    'Қазақ халқы өз елін сақтап қалды.'):
        assert quoted(foreign) == ''
        # A Russian document quotes Russian as it stands.
        assert quoted(foreign, 'ru') == foreign


def test_a_sentence_in_another_language_is_given_only_to_a_deck_on_a_language_or_a_literature():
    """The writer puts own_words on the slide word for word, in quotation marks: an English page's sentence on the Aral Sea
    would stand there in English."""
    def given(words, **draft):
        fact = {'fact': 'Orol dengizi 1960-yildan keyin quriy boshladi.', 'source_url': 'https://unep.org/aral', 'quote': words, 'words': words}
        [shown] = research.for_writer({'research': [fact], **draft})
        assert shown['fact'] == fact['fact'] and shown['source'] == 'unep.org'
        return shown.get('own_words')
    subjects = {}, {'_about': 'geography'}, {'_about': 'history'}, {'_deck_brief': {'subject': 'science'}}
    for foreign in ('one of the planet’s worst environmental disasters', 'Knowledge is power.', 'Time is money.', 'The king’s peace.',
                    'The city of Qo‘qon was the capital of the khanate.', 'Liberté, égalité, fraternité.', 'Cogito, ergo sum.'):
        assert not any(given(foreign, **draft) for draft in subjects), foreign
        # Its own words are what such a deck is about.
        for draft in ({'_about': 'language'}, {'_about': 'literature'}, {'_deck_brief': {'subject': 'language'}, '_about': None}):
            assert given(foreign, **draft) == foreign
    for own in ('Har kimdin yaxshilig‘ qolsa, yaxshi.', 'Arki janub tarafida voqe bo‘lubtur.', 'Navkarini yaxshi saxlar edi.',
                'Vatan sevmak iymondandir.', 'Turk budun, yo‘q bo‘lma, teyin, budun bo‘l, teyin.', 'To‘g‘ri so‘z to‘qmoqdan qattiq.',
                'On ikki yoshta podshoh bo‘ldum.', 'Is chiqmasa, tutun bo‘lmas.', 'Encyclopaedia Iranica buni 125-yilga qo‘yadi.',
                'COVID-19 pandemiyasi dunyo iqtisodiyotini o‘zgartirib yubordi.'):
        assert all(given(own, **draft) == own for draft in subjects), own


def test_a_search_is_one_serper_request_in_uzbekistan_and_its_results_come_in_rank_order(monkeypatch):
    requests = []
    opener(monkeypatch, Response(json.dumps({
        'answerBox': {'title': 'Population', 'answer': '38.3 million', 'link': 'https://stat.uz/en/a'},
        'organic': [{'title': ' Demographic\n situation ', 'link': 'https://stat.uz/en/b', 'snippet': 'Population…',
                     'date': 'Jan 15, 2025', 'position': 1},
                    {'title': 'No link'}, {'title': 'Not the web', 'link': 'ftp://files.uz/x'}, 'junk'],
        'peopleAlsoAsk': [{'question': 'q'}]}).encode()), requests)
    results = SEARCH('Oʻzbekiston aholisi 2025', KEY, timeout=7)
    assert results == [{'url': 'https://stat.uz/en/a', 'title': 'Population', 'snippet': '38.3 million', 'date': ''},
                       {'url': 'https://stat.uz/en/b', 'title': 'Demographic situation', 'snippet': 'Population…',
                        'date': 'Jan 15, 2025'}]
    [(request, timeout)] = requests
    assert request.full_url == websearch.ENDPOINT and request.get_header('X-api-key') == KEY and timeout == 7
    assert json.loads(request.data) == {'q': 'Oʻzbekiston aholisi 2025', 'gl': 'uz'}


def test_searches_run_at_once_and_only_when_none_answers_is_search_unavailable(monkeypatch):
    def some(query, api_key, timeout):
        if query == 'broken':
            raise urllib.error.URLError('down')
        return [{'url': f'https://a.uz/{query}', 'title': '', 'snippet': '', 'date': ''}]
    monkeypatch.setattr(websearch, 'search', some)
    until = time.monotonic() + 30
    assert websearch.search_all(['one', 'broken'], KEY, until=until) == {
        'one': [{'url': 'https://a.uz/one', 'title': '', 'snippet': '', 'date': ''}]}
    with pytest.raises(websearch.Unavailable):
        websearch.search_all(['broken'], KEY, until=until)


def test_the_first_result_of_every_search_is_read_before_the_second_of_any_and_the_rest_shown_as_snippets():
    def result(url):
        return {'url': url, 'title': '', 'snippet': '', 'date': ''}
    answered = {'q1': [result('https://a.uz/1'), result('https://b.uz/2'), result('https://c.uz/3'),
                       result('https://d.uz/4')],
                'q2': [result('https://www.a.uz/1/'), result('https://m.youtube.com/watch?v=x'),
                       result('https://e.uz/5'), result('https://www.google.com/goto?url=CAES'),
                       result('https://stat.uz/uz/matbuot-markazi/yangiliklar?query=2025&start=3906'),
                       result('https://lex.uz/search/all?searchtitle=soliq'), result('https://f.uz/research/6')]}
    picked = websearch.chosen(answered, [{'query': 'q1', 'need': 'n1'}, {'query': 'q2', 'need': ''},
                                         {'query': 'q3', 'need': ''}])
    # Each page once; no video, no Google link, no site's own search results.
    assert [(page['url'], page['read']) for page in picked] == [
        ('https://a.uz/1', True), ('https://b.uz/2', True), ('https://e.uz/5', True), ('https://c.uz/3', True),
        ('https://f.uz/research/6', True), ('https://d.uz/4', True)]
    assert picked[0]['need'] == 'q1 n1' and picked[2]['need'] == 'q2'
    many = {f'q{n}': [result(f'https://{n}.uz/{rank}') for rank in range(8)] for n in range(5)}
    picked = websearch.chosen(many, [{'query': query, 'need': ''} for query in many])
    assert len(picked) == websearch.MAX_RESULTS and sum(page['read'] for page in picked) == websearch.MAX_PAGES


LAW = """419-modda. Tovar haqini toʻlash
Oldingi tahrirga qarang.
Sotib oluvchi tovar haqini uni olganidan soʻng kechiktirmasdan toʻlashi lozim.
420-modda. Tovar haqini oldindan toʻlash
Haq oldindan toʻlanib, tovar topshirilmasa, sotib oluvchi toʻlangan haqni qaytarishni talab qila oladi.
421-modda. Ishonchnoma
Ishonchnoma bir shaxsning boshqa shaxsga vakillik uchun beradigan yozma vakolatidir."""


def test_a_paragraph_of_a_law_is_shown_under_its_articles_heading_which_counts_as_a_match():
    shown = websearch.passages(LAW, 'tovar haqini toʻlash muddati', 3000).split('\n')
    assert shown == [LAW.split('\n')[0], LAW.split('\n')[2], LAW.split('\n')[3], LAW.split('\n')[4]]
    # Two paragraphs of one article share its heading, and a heading with nothing of its own to show is not shown.
    two = LAW.split('\n')[:3] + ['Haq oʻz vaqtida toʻlanmasa, 327-moddaga muvofiq foiz toʻlanadi.']
    assert websearch.passages('\n'.join(two), 'tovar haqini toʻlash', 3000).count('419-modda.') == 1
    assert '421-modda' not in websearch.passages(LAW, 'tovar haqini toʻlash', 3000)
    # The heading takes its part of the room, and one far above is another article's.
    assert len(websearch.passages(LAW, 'tovar haqini toʻlash', 120)) <= 120
    far = '\n'.join(['419-modda. Tovar haqini toʻlash', *(f'{n}-satr: bu yerda boshqa gap boradi, xolos.' for n in range(60)),
                     'Tovar haqini toʻlash haqida yana bir gap.'])
    assert websearch.passages(far, 'tovar haqini', 60) == 'Tovar haqini toʻlash haqida yana bir gap.'


def test_an_article_printed_as_one_paragraph_is_shown_with_its_number():
    law = '\n'.join([
        'O‘zbekiston Respublikasining Konstitutsiyasi',
        '3-modda. Davlat ramzlari qonun bilan tasdiqlanadi, ular hamma joyda bir xil qo‘llanadi.',
        '4-modda. O‘zbekiston Respublikasining davlat tili o‘zbek tilidir.',
        'Boshqa millatlarning tillari hurmat qilinadi, ular uchun ham sharoit yaratiladi.',
        '5-modda. Bayroq, gerb va madhiya'])
    assert websearch.passages(law, 'davlat tili', 170).split('\n') == [law.split('\n')[2], law.split('\n')[3]]
    # What stands below an article comes under its number even where the article's own words are no match.
    assert websearch.passages(law, 'millatlarning tillari', 170).split('\n') == [law.split('\n')[2], law.split('\n')[3]]
    russian = 'Гражданский кодекс\nСтатья 150. Общий срок исковой давности — три года.\nСтатья 151. Начало течения срока'
    assert websearch.passages(russian, 'общий срок исковой давности', 3000) == russian.split('\n')[1]
    # However long the paragraph is, what stands below it belongs to it, not to the article before.
    long = '419-modda. ' + 'Sotib oluvchi tovar haqini shartnomada belgilangan muddatda toʻlashi shart, ' * 4 + 'xolos.'
    shown = websearch.passages(f'418-modda. Tovarning narxi\n{long}\nKechiktirilgan har kun uchun penya toʻlanadi, deydi qonun.',
                               'penya toʻlash', 3000).split('\n')
    assert '418' not in shown[0] and shown[0].startswith('419-modda. Sotib oluvchi')
    # A sentence that speaks of an article is no heading of what follows it.
    speaks = 'Article 370 of the constitution gave the region its own laws.\nThe weather of the region is mild in every season.'
    assert websearch.passages(speaks, 'weather region', 3000) == speaks
    assert not websearch.HEADING.match('Table 3 shows the population by region') and websearch.HEADING.match('Table 3. Marriages')


def test_a_tables_title_keeps_its_unit_and_an_articles_heading_ends_with_its_first_sentence():
    """Cut at the full stop of "млн." a table left its reader to guess between dollars and soʻm."""
    long = '7-jadval. ' + 'Oʻzbekiston Respublikasining hududlari boʻyicha tashqi savdo aylanmasi va uning oʻsish surʼatlari, ' * 2 + 'mln. AQSH dollari'
    for title in ('Таблица 3. Экспорт товаров и услуг, млн. долл. США', 'Таблица 4. Расходы бюджета, трлн. Сум',
                  '3-jadval. Tashqi savdo aylanmasi, mln. AQSH dollari', 'Table 5. Foreign trade turnover, U.S. Dollars, millions', long):
        # Over its rows, which match better than it does, and in the room it takes: nowhere is it shown by itself.
        printed = '\n'.join([title, '2021 2022 2023', 'Jami 16 662,8 19 293,7 24 426,2'])
        assert websearch.passages(printed, title.split(',')[0], len(printed) + 1) == printed
    for printed, heading in (
            ('12-modda. Soliq stavkalari. Stavka yil boshida belgilanadi.', '12-modda. Soliq stavkalari.'),
            ('Статья 12. Ставки налога на доходы. «Доходы» здесь — выплаты.', 'Статья 12. Ставки налога на доходы.'),
            ('8-modda. Kim javobgar? Ijarachi javobgar.', '8-modda. Kim javobgar?'),
            # An abbreviation ends no sentence, whatever follows it; nor does a stop before a small letter or a figure.
            ('9-modda. Toshkent sh. Yunusobod tumani hokimligi', None), ('10-modda. Toʻlov mln. AQSH dollarida', None),
            ('Статья 7. Адвокаты г. Ташкента и им. Навои', None), ('5-modda. Prof. Karimov va dots. Olimov haqida', None),
            ('Article 4. The U.S. Treasury and its duties', None), ('6-modda. Oliy sud qarori, 12-son. 2020-yil', None)):
        assert websearch._titled(printed, websearch.HEADING.match(printed).end()) == (heading or printed)


def test_a_heading_that_says_its_rule_itself_is_shown():
    """A look-up for how long a probation may last got nothing from a page that prints its rule with no full stop."""
    for printed, need in (
            ('Статья 181. Продолжительность ежегодного отпуска составляет не менее 21 календарного дня', 'продолжительность отпуска'),
            ('Table 2. Population of Uzbekistan reached 37.5 million in January 2025', 'population Uzbekistan'),
            ('12-modda. Soliq stavkasi. Stavka 12 foizni tashkil etadi', 'soliq stavkasi'), ('30-modda. Yosh xodimlarga 30% chegirma', 'yosh xodimlar'),
            # With no figure in it: nothing that stands below says more.
            ('129-modda. Sinov muddati uch oydan oshmasligi kerak', 'sinov muddati'),
            ('4-modda. Oʻzbekiston Respublikasining davlat tili oʻzbek tilidir [1]', 'davlat tili')):
        page = f'Mehnat kodeksi\n{printed}\n999-modda. Boshqa narsa haqida\nBu yerda butunlay boshqa mavzuda gap boradi, xolos.'
        assert websearch.passages(page, need, 3000) == printed
    # Said once, where the lines below it are shown under it.
    rule = '129-modda. Sinov muddati uch oydan oshmasligi kerak\nSinov muddati toʻgʻrisidagi shart shartnomada koʻrsatiladi.'
    assert websearch.passages(f'{rule}\n130-modda. Sinov natijasi', 'sinov muddati', 3000).split('\n')[:2] == rule.split('\n')
    # The contents of a code never take the room of its text, nor does a table's title say anything without its rows.
    contents = [f'{number}-modda. Sinov muddati va uning sharti' for number in range(1, 60)]
    text = [f'Sinov davri {number} oydan oshmaydi, deb belgilangan ushbu kodeksda.' for number in range(3, 9)]
    room = len('\n'.join(text)) + 1
    assert websearch.passages('\n'.join(contents + ['Umumiy qoidalar bobi'] * 41 + text), 'sinov muddati', room).split('\n') == text
    for title in ('3-jadval. Nikohlar soni, 2024-yilda ........ 27', 'Таблица 3. Число браков на 1 января 2025 года',
                  '4-jadval. 5-sinf oʻquvchilari soni, 2023–2024 oʻquv yili'):
        assert websearch.passages(f'{title}\n5-jadval. Boshqa jadval', title, 3000) == ''


def test_the_rows_of_a_table_are_shown_under_its_own_title_and_years():
    regions = ['Andijon viloyati', 'Buxoro viloyati', 'Toshkent shahri']
    tables = [('1-jadval. Tugʻilganlar soni, kishi', 40), ('2-jadval. Nikohlar soni, dona', 10)]
    text = [line for title, start in tables for line in
            [title, 'Hududlar 2022 2023 2024', *(f'{region} {start + n} 611 {start + n} 943 {start + n} 937'
                                                 for n, region in enumerate(regions))]]
    assert websearch.passages('\n'.join(text), 'nikohlar soni', 220).split('\n') == text[5:]
    # Each table under its own title and its own row of years, though the rows of years are the same.
    assert websearch.passages('\n'.join(text), 'nikohlar soni', 3000).split('\n') == text


def test_a_search_in_latin_letters_finds_an_uzbek_page_printed_in_cyrillic():
    page = ('Ҳавонинг ҳарорати ҳақида бу ерда ҳеч нарса айтилмаган, холос.\n'
            '419-модда. Товар ҳақини тўлаш\nСотиб олувчи товар ҳақини уни олганидан сўнг кечиктирмасдан тўлаши лозим.')
    assert websearch.passages(page, 'tovar haqini toʻlash', 3000) == '\n'.join(page.split('\n')[1:])
    # A search in Cyrillic is matched letter for letter, as before.
    assert websearch.passages(page, 'погода в Ташкенте', 3000) == ''


def test_a_page_that_could_not_be_read_gives_its_place_and_its_room_to_the_others(monkeypatch):
    text = '\n'.join(f'{n}-fakt: aholi soni {n} ming kishi boʻlgan, deb yozilgan.' for n in range(900))

    def read(url, *, until):
        if 'closed' in url:
            raise OSError('closed')
        return 'T', text
    monkeypatch.setattr(websearch, 'read', read)

    def shown(urls):
        results = [{'url': url, 'title': '', 'snippet': 'Qisqasi.', 'date': '', 'need': 'aholi soni', 'read': True} for url in urls]
        return [page['text'] for page in websearch.read_all(results, until=time.monotonic() + 5)]
    # The first ten that were read are shown, whichever failed before them; the others as their snippets.
    open_pages = [f'https://open{n}.uz' for n in range(12)]
    pages = shown(['https://closed1.uz', *open_pages, 'https://closed2.uz'])
    assert [len(page) > 100 for page in pages] == [False] + [True] * websearch.PAGES_SHOWN + [False] * 3
    assert all(len(page) <= websearch.PAGE_CHARS + 1 for page in pages)
    # Few pages are shown longer, but no longer than PAGE_MOST.
    few = shown(open_pages[:2])
    assert all(websearch.PAGE_CHARS < len(page) <= websearch.PAGE_MOST + 1 for page in few)


def test_a_law_that_was_repealed_is_shown_with_the_line_that_says_so(monkeypatch):
    """A deck cited the law on the Constitutional Court two months after a new one had replaced it: its page says so far above
    the articles, in a line no search matches, and its PDF not at all. The contents of a law in force speak of others."""
    contents = '<p>98-modda. Ayrim qonun hujjatlarini oʻz kuchini yoʻqotgan deb topish</p>'
    article = '<p>4-modda. Konstitutsiyaviy sud qonunlarning Konstitutsiyaga muvofiqligini aniqlaydi va sharh beradi.</p>'
    said = '<table><tr><td><div class="act_warning"> Hujjat kuchini yo‘qotgan&nbsp;14.10.2026 </div></td></tr></table>'
    filler = '<p>Mazkur Qonunning maqsadi munosabatlarni tartibga solishdan iborat.</p>' * 4
    pages = {'https://lex.uz/docs/-5391934': contents + said + article + filler,
             'https://lex.uz/ru/docs/-5391934?type=pdf': article + filler,
             'https://nrm.uz/contentf?doc=1': '<p>Документ утратил силу 01.01.2025</p>' + article + filler,
             'https://nrm.uz/contentf?doc=2': article + filler,
             'http://lex.uz/pages/getpage.aspx?lact_id=1': '<p>Документ утратил силу</p>' + article + filler,
             'http://lex.uz/pages/getpage.aspx?lact_id=2': article + filler,
             'https://lex.uz/uz/actinfo/respondents/-8536927': '<p>Hujjat kuchini yo‘qotgan 01.01.2020</p>' + article + filler,
             'https://lex.uz/docs/-8536927': contents + '<p>Quyidagilar oʻz kuchini yoʻqotgan deb topilsin:</p>'
                                                        '<p>Hujjat oʻz kuchini yoʻqotgan deb hisoblanadi, agar:</p>' + article + filler}
    monkeypatch.setattr(websearch, 'read', lambda url, *, until: websearch._html(f'<html><body>{pages[url]}</body></html>'))
    results = [{'url': url, 'title': '', 'snippet': '', 'need': 'Konstitutsiyaviy sud vakolatlari', 'read': True} for url in pages]
    shown = [page['text'].split('\n') for page in websearch.read_all(results, until=time.monotonic() + 5)]
    assert [(websearch.REPEALED.match(lines[0]) or [''])[0] for lines in shown] == [
        *['Hujjat kuchini yo‘qotgan 14.10.2026'] * 2, 'Документ утратил силу 01.01.2025', '', 'Документ утратил силу', '',
        'Hujjat kuchini yo‘qotgan 01.01.2020', '']
    assert all(any(line.startswith('4-modda. Konstitutsiyaviy sud') for line in lines) for lines in shown)
    # Both calls that pick facts out of pages are told what the line means.
    for told in (research.READ_INSTRUCTIONS, uzbek_deck.reading({'content': {'sections': [{}] * 10}})):
        assert research.REPEALED in told and '"Hujjat kuchini yo‘qotgan"' in told


def test_a_pdfs_printed_lines_are_put_back_into_paragraphs():
    printed = [
        ['Ilmiy axborotnoma 2025', 'Boburning “Boburnoma” asarida harbiy atamalar ko‘p uchraydi: ilg‘or, barang‘ar,',
         'javang‘ar va g‘o‘l shular jumlasidandir. Ularning har biri qo‘shinning bir qis-', 'mini bildiradi.',
         'Ikkinchi xatboshi shu yerdan boshlanadi va o‘z gapi bilan tugaydi.', '1'],
        ['Mardikorlikka olish haqida 1916-', 'yilda farmon chiqdi.', 'Yil 2019 2020 2021', 'Soni 10 12 15', '2']]
    assert websearch._paragraphs(printed) == [
        'Ilmiy axborotnoma 2025',
        'Boburning “Boburnoma” asarida harbiy atamalar ko‘p uchraydi: ilg‘or, barang‘ar, javang‘ar va g‘o‘l shular '
        'jumlasidandir. Ularning har biri qo‘shinning bir qismini bildiradi.',
        'Ikkinchi xatboshi shu yerdan boshlanadi va o‘z gapi bilan tugaydi.', '1',
        'Mardikorlikka olish haqida 1916-yilda farmon chiqdi.', 'Yil 2019 2020 2021', 'Soni 10 12 15', '2']


def test_each_row_of_a_pdf_keeps_its_own_figure():
    """Run together, “3 342,6 ming kishi Andijon viloyati 2 044,0 ming kishi Buxoro viloyati” gave Andijon the figure of Buxoro."""
    for rows in (['3 342,6 ming kishi Andijon viloyati', '2 044,0 ming kishi Buxoro viloyati', '1 533,1 ming kishi Jizzax viloyati'],
                 ['Qashqadaryo viloyati – 3 560,6 ming kishi', 'Nikohlar soni, 2024-yilda', 'Andijon viloyati – 27,4 ming'],
                 # A label under its figure or its date, on a page of short lines: a slide, a chronicle, a table column by column.
                 ['4,2 mln', 'Samarqand viloyati aholisi', '4,1 mln', 'Fargʻona viloyati aholisi', '3,1 mln', 'Toshkent shahri aholisi'],
                 ['1991-yil 31-avgust', 'Oʻzbekiston Respublikasining davlat mustaqilligi eʼlon qilindi', '1992-yil 8-dekabr',
                  'Oʻzbekiston Respublikasining Konstitutsiyasi qabul qilindi', '1994-yil 1-iyul', 'Milliy valyuta — soʻm muomalaga kiritildi'],
                 ['37,5 млн.', 'Численность постоянного населения республики', '926,4 тыс.', 'Число родившихся за январь–декабрь 2024 года'],
                 ['erkaklar', '18 902,4', 'ayollar', '18 640,8', 'shahar aholisi'],
                 # A dash for "none" is no broken word.
                 ['Andijon viloyati 27 -', 'Buxoro viloyati 14 -'],
                 # The two columns of a page printed in two languages.
                 ['Oʻzbekiston Respublikasi aholisi soni', 'Численность населения Республики Узбекистан', 'Doimiy aholi hududlar boʻyicha',
                  'Постоянное население по регионам']):
        assert websearch._paragraphs([rows]) == rows
    # A sentence is still put together where it cannot be a row: at a small letter, a comma or a broken word, or with one figure.
    for lines in (['Mardikorlikka olish toʻgʻrisidagi farmon 1916-yil', 'yozida chiqdi va 1917-yilgacha amal qildi.'],
                  ['Farmon 1916-yilning yozida eʼlon qilingach butun', 'Turkiston qoʻzgʻolon ichida qoldi.'],
                  ['Farmon 1916-yil 25-iyunda, qoʻzgʻolondan ikki hafta oldin,', '1916-yilning yozida chiqdi.'],
                  ['1437-yilda tuzilgan jadvalni Ulugʻbek bilan al-', 'Koshiy va yana 60 nafar olim hisoblagan.'],
                  ['Uning toʻliq nomi — World Health Organization', 'tashkiloti Jenevada joylashgan.'],
                  ['В 2024 году население Узбекистана превысило', 'рубеж в 37 миллионов человек.'],
                  ['Respublikaning doimiy aholisi oʻtgan yil oxirida', '37,5 million kishiga yetdi.']):
        assert websearch._paragraphs([lines]) == [' '.join(lines)]


def test_a_sentence_whose_first_line_is_a_little_short_keeps_its_beginning():
    """Cut there, a paper on a rising showed its second line alone: the year stood nowhere on the page, and the only one beside
    the rising was that of the next sentence, so the true year was refused and the false one kept."""
    short = 'Jumladan, 1878-yili Mingtepa qishlogʻida (hozirgi tuman)'
    rest = 'soliq zulmiga qarshi dehqonlar qoʻzgʻolon koʻtardi. Ikkinchi qoʻzgʻolon 1879-yilning'
    printed = ['Mustamlaka davrida Fargʻona vodiysida soliqlar bir necha barobar oshirildi va xalq', 'noroziligi kuchaydi.', short, rest,
               'kuzida boshlandi va u ham kuch bilan bostirildi.', 'Isyon ishtirokchilari surgun qilindi.']
    assert len(short) < 0.85 * len(rest)
    assert f'{short} {rest} {printed[4]}' in websearch._paragraphs([printed])


@pytest.mark.parametrize('between', [['41'], ['- 41 -'], ['Oʻzbekiston tarixi 41'], ['42 OʻZBEKISTON TARIXI'], ['41', 'Oʻzbekiston tarixi, 2025']])
def test_the_number_of_a_page_is_no_count_of_what_its_next_one_opens_with(between):
    """“41” and “boylar binoni ijaraga olib berdi” were run together: a fact with 41 rich men stood on the page."""
    before = ['Yigirmanchi asr boshida viloyatda yangi usul maktablari ochildi, mahalliy']
    after = ['boylar binoni ijaraga olib berdi, oʻqituvchilar esa darslikni oʻzlari', 'yozdi.']
    for printed in ([before + between[:1], between[1:] + after], [before, between + after]):
        assert websearch._paragraphs(printed) == [*before, *between, ' '.join(after)]


def test_a_paragraph_longer_than_what_is_shown_of_one_ends():
    lines = [f'{word} soʻzlardan tuzilgan uzun satr bu yerda tugamaydi va keyingisiga oʻtadi,' for word in ('kichik', 'mayda', 'qisqa') * 12]
    read = websearch._paragraphs([lines])
    assert len(read) > 1 and max(map(len, read)) < websearch.BLOCK_CHARS and ' '.join(read) == ' '.join(lines)


def test_a_figure_set_above_or_below_the_line_is_read_as_one():
    """“278<sup>1</sup>-modda” was read as “2781-modda”: the true fact was dropped for a number no page had, the false one kept."""
    for html, true, false in (
            ('278<sup>1</sup>-modda. Axborotlashtirish qoidalarini buzish', '278¹-moddasi', '2781-moddasi'),
            ('Bir mol moddada 6,022·10<sup>23</sup> ta zarracha bor.', '6,022·10²³ ta', '6,022·1023 ta'),
            ('Ikkilik sanoqda 1011<sub>2</sub> soni', '1011₂', '10112'),
            ('Universitet 1918<sup><a href="#n2">2</a></sup> yilda ochilgan.', '1918-yilda', '19182-yilda')):
        _, text = websearch._html(f'<html><body><p>{html}</p></body></html>')
        assert picked(f'Manbada {true} deyilgan.', text=text) is not None and picked(f'Manbada {false} deyilgan.', text=text) is None
    law = '\n'.join(['278¹-modda. Axborotlashtirish qoidalarini buzish', 'Bu qilmish uchun jarima belgilanadi, takroran sodir etilsa ozodlik cheklanadi.'])
    assert websearch.passages(law, 'axborotlashtirish qoidalarini buzish', 3000).split('\n') == law.split('\n')


def test_a_tables_title_counts_with_its_rows_alone():
    """The thanks and the references below a table took the room of the figures asked for."""
    rows = ['Andijon viloyati – 48,1 ming bemor', 'Buxoro viloyati – 21,6 ming bemor']
    prose = ['Fotosuratlar matbuot xizmati tomonidan taqdim etilgan, ruxsatsiz koʻchirib bosish mumkin emas.',
             'Maqolaning toʻliq matni vazirlik saytida ikki tilda joylashtirilgan, uni istagan kishi oʻqishi mumkin.']
    asked = 'Mamlakatda 366 ming kishi hisobda turadi, ulardan 7,9 foizi yoshlar.'
    page = '\n'.join(['1-jadval. Qandli diabet bilan kasallangan bemorlar soni', *rows, *prose, asked])
    shown = websearch.passages(page, 'qandli diabet bilan kasallangan bemorlar soni', 3000).split('\n')
    assert shown == ['1-jadval. Qandli diabet bilan kasallangan bemorlar soni', *rows, asked]


def pdf_of(*pages):
    from reportlab.pdfgen import canvas
    buffer = io.BytesIO()
    drawing = canvas.Canvas(buffer, pageCompression=1)
    for text, strokes in pages:
        drawing.drawString(72, 720, text)
        path = drawing.beginPath()
        for n in range(strokes):
            path.moveTo(n % 500, 0)
        drawing.drawPath(path)
        drawing.showPage()
    drawing.save()
    return buffer.getvalue()


def test_a_pdfs_page_that_is_one_large_drawing_is_passed_over_and_reading_stops_when_time_is_up(monkeypatch):
    raw = pdf_of(('The population was 38 321.6 thousand people.', 0), ('A map of the regions, drawn point by point.', 9000),
                 ('Marriages were 283 thousand in 2024.', 0))
    monkeypatch.setattr(websearch, 'PDF_PAGE_BYTES', 50_000)
    _, text = websearch._pdf(raw, time.monotonic() + 8)
    assert 'population' in text and 'Marriages' in text and 'map' not in text
    clock = iter([0, 0, 9, 9, 9])
    monkeypatch.setattr(websearch.time, 'monotonic', lambda: next(clock))
    _, text = websearch._pdf(raw, 8)
    assert 'population' in text and 'Marriages' not in text


def test_a_line_of_nothing_but_figures_is_read_in_a_moment():
    started = time.monotonic()
    for line in ('1' * 200_000, '1 ' * 50_000 + 'x', '1.' * 100_000, 'Kirish ' + '.' * 100_000 + ' 7'):
        websearch.FIGURES.search(line), websearch.HEADING.match(line)
    websearch._paragraphs([['1' * 200_000, 'Bir gap.']])
    assert time.monotonic() - started < 2


def test_half_of_a_surrogate_pair_never_reaches_the_request():
    assert websearch._tidy('The value of \ud835 was 12') == 'The value of was 12'
    assert websearch._result('https://stat.uz/', 'Aholi \ud83d', 'soni \udc00 38', '') == {
        'url': 'https://stat.uz/', 'title': 'Aholi', 'snippet': 'soni 38', 'date': ''}


def test_a_long_table_row_keeps_what_it_is_and_its_latest_periods_as_its_heading_does():
    heading = ' | '.join(['Davr'] + [f'{year}-M{month:02d}' for year in range(2016, 2026) for month in range(1, 13)])
    values = ' | '.join(['Eksport, mln $'] + [f'{1000 + n},4' for n in range(120)])
    # The heading row is longer than a block and its figures are not: both are cut alike.
    assert len(heading) > websearch.BLOCK_CHARS > len(values)
    shown = websearch.passages(f'{heading}\n{values}', 'eksport hajmi 2025', 3000).split('\n')
    assert shown[0].startswith('Davr | … | 2025-M01') and shown[0].endswith('2025-M12')
    assert shown[1].startswith('Eksport, mln $ | … | 1108,4') and shown[1].endswith('1119,4')


def test_a_page_is_shown_as_its_lines_that_match_its_search_in_their_order():
    _, text = PAGE
    shown = websearch.passages(text, 'Uzbekistan permanent population 2025', 1000)
    assert shown.split('\n') == [
        'On 1 January 2025 the permanent population of Uzbekistan was 38 321,6 thousand people.',
        'Population growth in 2024 was 2,1 percent, the agency reported.']
    # Short of room, the best match alone.
    assert websearch.passages(text, 'Uzbekistan permanent population', 100).startswith('On 1 January 2025')
    # A word matches however the page writes its apostrophe, and a line said twice is shown once.
    uzbek = 'O‘zbekiston aholisi 2025-yil 1-yanvar holatiga 38,3 mln kishini tashkil etdi.'
    assert websearch.passages(f'{uzbek}\nBosh sahifa yangiliklari va eʼlonlar\n{uzbek}', 'Oʻzbekiston aholisi',
                              1000) == uzbek
    # The short heading just above a figure goes with it: it says which period the figure is of.
    page = 'Asosiy kapital\n2025-yil yanvar–iyun\nAsosiy kapitalga investitsiyalar hajmi 273,4 trln so‘mni tashkil etdi.'
    assert websearch.passages(page, 'investitsiyalar hajmi 2025', 1000) == page.split('\n', 1)[1]


def test_an_html_page_is_read_as_its_text_without_scripts_menus_or_footers_in_its_own_encoding(monkeypatch):
    html = ('<html><head><title>Демографическая ситуация</title><script>var hidden = 1;</script></head><body>'
            '<nav><a>Главная</a><a>Новости</a></nav><div><h1>Численность населения</h1>'
            '<p>Численность постоянного населения Узбекистана на 1 января 2025 года составила 38 321,6 тыс. человек.</p>'
            '<table><tr><th>Год</th><th>Население</th></tr><tr><td>2024</td><td>37 543,2</td></tr></table>'
            '<!-- a note --></div><footer>Все права защищены</footer></body></html>').encode('cp1251')
    public(monkeypatch)
    opener(monkeypatch, Response(html, 'text/html; charset=windows-1251'), [])
    title, text = READ('https://stat.uz/ru/demography', until=time.monotonic() + 8)
    assert title == 'Демографическая ситуация'
    assert text.split('\n') == ['Численность населения',
                                'Численность постоянного населения Узбекистана на 1 января 2025 года составила '
                                '38 321,6 тыс. человек.', 'Год | Население', '2024 | 37 543,2']


def test_a_comment_outside_the_html_of_a_page_loses_none_of_its_text():
    """Caching plugins write one after </html> on every page they serve: 13 characters were shown of 3,223."""
    page = ('<html><head><title>Aholi soni</title></head><body><!-- menyu --><p>Aholi <!-- yangi --> 38 321,6 ming kishi.</p>'
            '<!--[if IE]><p>eski</p><![endif]--><p>Oʻsish 2,1 foiz.</p></body></html>')
    for printed in (page, f'{page}\n<!-- Page cached by LiteSpeed Cache 6.5 -->', f'<!-- saved from url=(0022) -->\n{page}',
                    f'<!DOCTYPE html>\n<!--[if lt IE 9]><html class="ie"><![endif]-->\n{page}<!-- a --><!-- b -->'):
        assert websearch._html(printed) == ('Aholi soni', 'Aholi 38 321,6 ming kishi.\nOʻsish 2,1 foiz.')


def test_a_pdf_is_read_as_the_text_of_its_first_pages(monkeypatch):
    from reportlab.pdfgen import canvas
    buffer = io.BytesIO()
    drawing = canvas.Canvas(buffer)
    drawing.setTitle('Statistical bulletin')
    drawing.drawString(72, 720, 'The permanent population was 38 321.6 thousand people.')
    drawing.save()
    public(monkeypatch)
    opener(monkeypatch, Response(buffer.getvalue(), 'application/octet-stream'), [])
    title, text = READ('https://stat.uz/bulletin.pdf', until=time.monotonic() + 8)
    assert title == 'Statistical bulletin' and '38 321.6 thousand' in text


def test_an_image_or_a_page_too_large_is_not_read(monkeypatch):
    public(monkeypatch)
    opener(monkeypatch, Response(b'\x89PNG....', 'image/png'), [])
    assert READ('https://stat.uz/chart.png', until=time.monotonic() + 8) == ('', '')
    opener(monkeypatch, Response(b'x' * (websearch.PAGE_BYTES + 1), 'text/html'), [])
    with pytest.raises(ValueError):
        READ('https://stat.uz/huge', until=time.monotonic() + 8)


@pytest.mark.parametrize('url', ['http://127.0.0.1/', 'http://10.0.0.5/data', 'http://169.254.169.254/latest/meta-data',
                                 'http://[::1]/', 'file:///etc/passwd', 'ftp://stat.uz/x', 'http://stat.uz:8080/',
                                 'http://user:secret@stat.uz/'],
                         ids=['loopback', 'private', 'metadata', 'ipv6-loopback', 'file', 'ftp', 'port', 'credentials'])
def test_only_a_public_web_page_is_read(url):
    with pytest.raises(ValueError):
        websearch._check(url)


def test_a_name_that_resolves_to_a_private_address_is_not_read_and_nor_is_a_redirect_to_one(monkeypatch):
    public(monkeypatch, '192.168.1.10')
    with pytest.raises(ValueError):
        websearch._check('https://intranet.example.uz/')
    public(monkeypatch)
    websearch._check('https://stat.uz/')
    request = urllib.request.Request('https://stat.uz/')
    with pytest.raises(ValueError):
        websearch._Public().redirect_request(request, None, 302, 'Found', {}, 'http://127.0.0.1/admin')
    assert websearch._Public.max_redirections == 3


def test_a_page_sent_a_byte_at_a_time_ends_when_its_time_is_up(monkeypatch):
    class Drip:
        def read1(self, limit): return b'a'
    clock = iter(range(100))
    monkeypatch.setattr(websearch.time, 'monotonic', lambda: next(clock))
    with pytest.raises(TimeoutError):
        websearch._body(Drip(), 5)
    assert next(clock) < 10


def test_a_name_that_answers_otherwise_when_it_is_opened_is_not_read(monkeypatch):
    """The page's host is looked up twice: when it is checked and when it is connected to."""
    asked = []

    class Inside(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(b'a secret of the inner network, ' * 20)

        def log_message(self, *args): pass
    server = http.server.HTTPServer(('127.0.0.1', 0), Inside)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    answers = iter([('93.184.216.34', 80), ('127.0.0.1', server.server_port)] * 2)
    monkeypatch.setattr(websearch.socket, 'getaddrinfo', lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', next(answers))])
    try:
        for scheme in ('http', 'https'):
            with pytest.raises(ValueError, match='public'):
                READ(f'{scheme}://rebind.example/secret', until=time.monotonic() + 5)
    finally:
        server.shutdown()
        server.server_close()
    assert asked == []


def test_pages_are_read_at_once_and_one_still_being_read_when_time_is_up_is_not_waited_for(monkeypatch):
    def slow_or_fast(url, until):
        if 'slow' in url:
            time.sleep(1.5)
        return PAGE
    monkeypatch.setattr(websearch, 'read', slow_or_fast)
    results = [{'url': f'https://{name}.uz/', 'title': name, 'snippet': f'{name} snippet', 'date': '',
                'need': 'Uzbekistan population'} for name in ('fast', 'slow')]
    started = time.monotonic()
    pages = websearch.read_all(results, until=started + 1.2)
    assert time.monotonic() - started < 1.45
    assert '38 321,6 thousand people' in pages[0]['text'] and pages[1]['text'] == 'slow snippet'
    # With no time left nothing is read: the snippets alone are shown.
    assert [page['text'] for page in websearch.read_all(results, until=time.monotonic())] == \
        ['fast snippet', 'slow snippet']

