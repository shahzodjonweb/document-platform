"""Web searches made by this server for research.py, and the pages they found, read here.

research.py asks the model what to look up, searches for it here (Serper, a
Google search API: $1 per 1,000 searches at its smallest plan in December 2026,
where the Responses API's own web_search tool costs $10), reads the pages the
searches found and shows the model the parts of them that match, to pick the
facts out. Admin → Integrations → Web search holds the key; without it, or when
Serper stops answering, research uses the Responses API's tool as before.

A page is read only from a public address (http or https on its usual port, a
host that resolves to no private, loopback or reserved address, after every
redirect too), within a size and a time limit, as HTML, plain text or a PDF's
first pages. Nothing read is kept: the facts picked from it are (research.py).
"""
import concurrent.futures
import io
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

ENDPOINT = 'https://google.serper.dev/search'
# A search's results that are read, by their rank, and the pages read in all: the first of every search before
# the second of any (`chosen`). Every other result is shown as its snippet, which often states the figure itself
# (the model's own search reads those too), up to MAX_RESULTS in all.
PAGES_PER_SEARCH = 3
MAX_PAGES = 10
MAX_RESULTS = 30
SEARCH_SECONDS = 10
PAGE_SECONDS = 8
# A statistics office's yearly PDF runs to several megabytes (stat.uz, 6 MB, December 2026).
PAGE_BYTES = 10_000_000
PDF_PAGES = 15
# What of a page the model is shown: its parts that match the search, in the page's order (`passages`).
PAGE_CHARS = 3500
BLOCK_CHARS = 1200
# Text shorter than this was not read (a consent wall, a script-only page): the search's snippet stands in for it.
READ_AT_LEAST = 200
AGENT = 'Mozilla/5.0 (compatible; DocMaster/1.0; +https://docmaster.live)'
# Sites whose pages are videos or posts behind a sign-in, and Google's own links: a fact is never read there.
SKIPPED = ('youtube.com', 'youtu.be', 'facebook.com', 'instagram.com', 'tiktok.com', 'twitter.com', 'x.com', 't.me',
           'vk.com', 'ok.ru', 'linkedin.com', 'pinterest.com', 'google.com', 'google.uz', 'google.ru')
# A site's own search results or a page of its listing ("stat.uz/…?query=2025&start=3906"): slow, and no source.
LISTING_KEYS = frozenset({'q', 'query', 'search', 's', 'text', 'keyword', 'keywords', 'start'})
# A table row of many cells keeps its first cell (what the row is) and its last ones (the latest periods), as its
# heading row does, so the two still line up.
TABLE_CELLS = 12
TEXT_TYPES = ('text/html', 'application/xhtml+xml', 'text/plain')
# The head goes once its title is read.
DROPPED_TAGS = ('head', 'script', 'style', 'noscript', 'nav', 'header', 'footer', 'aside', 'form', 'svg', 'iframe', 'template',
                'button', 'select', 'canvas', 'menu')
BLOCK_TAGS = frozenset({'p', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'section', 'article', 'main',
                        'table', 'thead', 'tbody', 'ul', 'ol', 'dl', 'dt', 'dd', 'pre', 'blockquote', 'caption',
                        'figcaption', 'br', 'hr', 'address', 'center'})
CELL_TAGS = frozenset({'td', 'th'})
WORD = re.compile(r'\w+')
DIGIT = re.compile(r'\d')
APOSTROPHES = re.compile("[ʻʼ‘’'`]")


class Unavailable(Exception):
    """No search answered: a wrong or spent key, or Serper down. Research uses the Responses API's tool instead."""


def search_all(queries, api_key, *, until):
    """{query: [result]} for every query that was answered, each result {url, title, snippet, date}, searched at
    once. Raises Unavailable when none was."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(queries))) as pool:
        futures = {query: pool.submit(search, query, api_key, timeout=_left(until, SEARCH_SECONDS))
                   for query in queries}
    answered = {}
    for query, future in futures.items():
        try:
            answered[query] = future.result()
        except Exception:
            continue
    if not answered:
        raise Unavailable()
    return answered


def search(query, api_key, *, timeout=SEARCH_SECONDS):
    """One Google search through Serper, in Uzbekistan: its results in rank order, the answer box first."""
    if timeout <= 0:
        raise TimeoutError('no time to search')
    request = urllib.request.Request(
        ENDPOINT, data=json.dumps({'q': query, 'gl': 'uz'}, ensure_ascii=False).encode(),
        headers={'X-API-KEY': api_key, 'Content-Type': 'application/json'})
    with urllib.request.build_opener(_Refused).open(request, timeout=timeout) as response:
        answer = json.loads(response.read(2_000_001))
    if not isinstance(answer, dict):
        raise ValueError('not a search answer')
    results = []
    box = answer.get('answerBox') if isinstance(answer.get('answerBox'), dict) else {}
    if isinstance(box.get('link'), str):
        results.append(_result(box.get('link'), box.get('title'),
                               ' '.join(str(box.get(field) or '') for field in ('answer', 'snippet')), box.get('date')))
    for item in answer.get('organic') or []:
        if isinstance(item, dict):
            results.append(_result(item.get('link'), item.get('title'), item.get('snippet'), item.get('date')))
    return [result for result in results if result is not None]


def chosen(answered, searches):
    """The results the model is shown, in rank order across the searches (the first of every search before the
    second of any), each page once, none of a SKIPPED site or a listing, at most MAX_RESULTS. The first
    PAGES_PER_SEARCH of each search are `read`, at most MAX_PAGES; the rest are shown as their snippets. Each carries
    what its search looked for (`need`), which `passages` matches the page against."""
    lists = [(search, [result for result in answered.get(search['query']) or [] if not _skipped(result['url'])])
             for search in searches]
    picked, seen, reading = [], set(), 0
    for rank in range(max((len(results) for _, results in lists), default=0)):
        for search, results in lists:
            if rank >= len(results) or len(picked) == MAX_RESULTS:
                continue
            result = results[rank]
            key = _key(result['url'])
            if key in seen:
                continue
            seen.add(key)
            read = rank < PAGES_PER_SEARCH and reading < MAX_PAGES
            reading += read
            picked.append({**result, 'need': f"{search['query']} {search.get('need') or ''}".strip(), 'read': read})
    return picked


def read_all(results, *, until):
    """The pages of `results` as the model is shown them: {url, title, date?, text}, `text` the snippet and the
    page's parts that match its search; the snippet alone where the page was not `read` or could not be."""
    futures = {}
    reading = [index for index, result in enumerate(results) if result.get('read', True)]
    # With no time left to read, the snippets alone are shown.
    if reading and until - time.monotonic() > 1:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(reading))
        futures = {index: pool.submit(read, results[index]['url'], until=min(until, time.monotonic() + PAGE_SECONDS))
                   for index in reading}
        concurrent.futures.wait(futures.values(), timeout=max(0, until - time.monotonic()))
        # A page still being read when time is up is not waited for: its thread ends at its own deadline.
        pool.shutdown(wait=False, cancel_futures=True)
    pages = []
    for index, result in enumerate(results):
        title, text = '', ''
        future = futures.get(index)
        if future is not None and future.done() and not future.cancelled() and future.exception() is None:
            title, text = future.result()
        if len(text) < READ_AT_LEAST:
            text = ''
        body = passages(text, result['need'], PAGE_CHARS - len(result['snippet'])) if text else ''
        page = {'url': result['url'], 'title': result['title'] or title}
        if result.get('date'):
            page['date'] = result['date']
        page['text'] = '\n'.join(part for part in (result['snippet'], body) if part)
        if page['text']:
            pages.append(page)
    return pages


def read(url, *, until):
    """(title, text) of the page at a public `url`, or ('', '') when it is no page of text."""
    opener = urllib.request.build_opener(_Public, _NoProxy)
    _check(url)
    request = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept': 'text/html,application/pdf;q=0.9,*/*;q=0.5',
                                                    'Accept-Language': 'uz,ru;q=0.9,en;q=0.8'})
    with opener.open(request, timeout=_left(until, PAGE_SECONDS)) as response:
        kind = response.headers.get_content_type()
        charset = response.headers.get_content_charset()
        raw = _body(response, until)
    if kind == 'application/pdf' or raw[:5] == b'%PDF-':
        return _pdf(raw)
    if kind not in TEXT_TYPES:
        return '', ''
    text = _decoded(raw, charset)
    return _html(text) if kind != 'text/plain' else ('', _tidy(text))


def passages(text, need, limit):
    """The blocks of `text` that match `need` best, a figure counting for one more word, in the order they come,
    at most `limit` characters; a page's matches, not its menus."""
    terms = _stems(need)
    blocks, seen = [], set()
    lines = [line.strip() for line in text.split('\n')]
    for index, block in enumerate(lines):
        # A line said again (a table's repeated heading, a menu shown twice) is shown once.
        if len(block) < 30 or block in seen:
            continue
        seen.add(block)
        block = _cut(block)
        score = len(terms & _stems(block)) + (1 if DIGIT.search(block) else 0)
        if score:
            # The short line just above it goes with it when it names a period ("2025-yil yanvar–iyun", "I chorak
            # 2025"): without it a half-year's figure reads as the year's. A menu item ("Contacts") does not.
            above = lines[index - 1] if index and 0 < len(lines[index - 1]) < 30 and DIGIT.search(lines[index - 1]) \
                else ''
            blocks.append((score, index, f'{above}\n{block}' if above else block))
    kept, size = [], 0
    for score, index, block in sorted(blocks, key=lambda item: (-item[0], item[1])):
        if size + len(block) + 1 > limit:
            continue
        kept.append((index, block))
        size += len(block) + 1
    return '\n'.join(block for _, block in sorted(kept))


def _cut(block):
    """A block at most BLOCK_CHARS long. A table row of many cells is its first cell and its last TABLE_CELLS,
    whatever its length, so a heading row and its rows of figures are cut alike and still line up."""
    cells = block.split(' | ')
    if len(cells) > TABLE_CELLS + 1:
        block = ' | '.join([cells[0], '…', *cells[-TABLE_CELLS:]])
    return block[:BLOCK_CHARS]


def _stems(text):
    # A word's first five letters: Uzbek and Russian endings (aholisi, aholining; населения, население) fall away;
    # and its apostrophes, which pages write four ways (Oʻzbekiston, O‘zbekiston, O'zbekiston, Oʼzbekiston).
    text = APOSTROPHES.sub('', str(text).casefold())
    return {word[:5] for word in WORD.findall(text) if len(word) >= 3 and not word.isdigit()}


def _result(url, title, snippet, date):
    url = str(url or '').strip()
    if not url.startswith(('https://', 'http://')) or len(url) > 500:
        return None
    clean = (lambda value, size: re.sub(r'\s+', ' ', str(value or '')).strip()[:size])
    return {'url': url, 'title': clean(title, 200), 'snippet': clean(snippet, 600), 'date': clean(date, 40)}


def _skipped(url):
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or '').lower()
    listing = bool(LISTING_KEYS & {key.lower() for key, _ in urllib.parse.parse_qsl(parts.query)}) \
        or 'search' in parts.path.lower().split('/')
    return listing or any(host == site or host.endswith('.' + site) for site in SKIPPED)


def _key(url):
    parts = urllib.parse.urlsplit(url)
    return (parts.hostname or '').lower().removeprefix('www.') + parts.path.rstrip('/') + \
        ('?' + parts.query if parts.query else '')


def _left(until, most):
    return max(0.0, min(most, until - time.monotonic()))


def _check(url):
    """Refuses an address that is not a public web page's: another scheme or port, or a host that resolves to a
    private, loopback, link-local or reserved address."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
        raise ValueError('not a web page')
    if parts.port not in (None, 80, 443):
        raise ValueError('not a web port')
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443,
                                                               proto=socket.IPPROTO_TCP)}
    except (OSError, UnicodeError):
        raise ValueError('no address') from None
    for address in addresses:
        if not ipaddress.ip_address(address.split('%')[0]).is_global:
            raise ValueError('not a public address')


class _Public(urllib.request.HTTPRedirectHandler):
    """Follows at most three redirects, each to a public page (_check)."""
    max_redirections = 3

    def redirect_request(self, request, fp, code, message, headers, url):
        _check(url)
        return super().redirect_request(request, fp, code, message, headers, url)


class _NoProxy(urllib.request.ProxyHandler):
    def __init__(self):
        super().__init__({})


class _Refused(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('search redirect refused')


def _body(response, until):
    chunks, size = [], 0
    while True:
        if time.monotonic() > until:
            raise TimeoutError('page too slow')
        chunk = response.read(65536)
        if not chunk:
            return b''.join(chunks)
        size += len(chunk)
        if size > PAGE_BYTES:
            raise ValueError('page too large')
        chunks.append(chunk)


def _decoded(raw, charset):
    if not charset:
        found = re.search(rb'<meta[^>]+charset=["\']?([A-Za-z0-9_.:-]+)', raw[:4096], re.IGNORECASE)
        charset = found.group(1).decode('ascii') if found else 'utf-8'
    try:
        return raw.decode(charset, errors='replace')
    except LookupError:
        return raw.decode('utf-8', errors='replace')


def _html(text):
    """(title, text) of an HTML page: its blocks one a line and a table's cells side by side, without its scripts,
    menus, headers, footers and forms."""
    import lxml.etree
    import lxml.html
    text = re.sub(r'^\s*<\?xml[^>]*\?>', '', text)
    try:
        document = lxml.html.document_fromstring(text)
    except (lxml.etree.ParserError, ValueError):
        return '', ''
    title = re.sub(r'\s+', ' ', document.findtext('.//title') or '').strip()[:200]
    for element in document.xpath('//' + ' | //'.join(DROPPED_TAGS) + ' | //comment()'):
        element.drop_tree()
    for element in document.iter():
        tag = element.tag if isinstance(element.tag, str) else ''
        if tag in BLOCK_TAGS:
            element.tail = '\n' + (element.tail or '')
        elif tag in CELL_TAGS:
            element.tail = ' | ' + (element.tail or '')
    return title, _tidy(document.text_content())


def _pdf(raw):
    """(title, text) of a PDF's first PDF_PAGES pages."""
    import logging
    import pypdf
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            return '', ''
        title = str((reader.metadata or {}).get('/Title') or '')[:200]
        text = '\n'.join(page.extract_text() or '' for page in reader.pages[:PDF_PAGES])
    except Exception:
        return '', ''
    return re.sub(r'\s+', ' ', title).strip(), _tidy(text)


def _tidy(text):
    lines = (re.sub(r'[ \t\r\f\v ]+', ' ', line).strip(' |') for line in text.split('\n'))
    return '\n'.join(line for line in lines if line)
