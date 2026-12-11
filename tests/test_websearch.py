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
import email.message
import io
import ipaddress
import json
import socket
import time
import urllib.error
import urllib.request

import pytest

from apps.core.errors import DomainError
from apps.core.services import execute_job, submit_job
from apps.studio import research, websearch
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
    def read(self, limit=-1): return self.body.read(limit)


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
        ('https://f.uz/research/6', True), ('https://d.uz/4', False)]
    assert picked[0]['need'] == 'q1 n1' and picked[2]['need'] == 'q2'
    many = {f'q{n}': [result(f'https://{n}.uz/{rank}') for rank in range(8)] for n in range(5)}
    picked = websearch.chosen(many, [{'query': query, 'need': ''} for query in many])
    assert len(picked) == websearch.MAX_RESULTS and sum(page['read'] for page in picked) == websearch.MAX_PAGES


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

