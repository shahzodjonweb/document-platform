"""Web searches made by this server for research.py, and the pages they found, read here.

research.py asks the model what to look up, searches for it here (Serper, a
Google search API: $1 per 1,000 searches at its smallest plan in December 2026,
where the Responses API's own web_search tool costs $10), reads the pages the
searches found and shows the model the parts of them that match, to pick the
facts out. Admin → Integrations → Web search holds the key; without it, or when
Serper stops answering, research uses the Responses API's tool as before.

A page is read only from a public address (http or https on its usual port, a
host that resolves to no private, loopback or reserved address, after every
redirect too, and the address really connected to), within a size and a time
limit, as HTML, plain text or a PDF's first pages. Nothing read is kept: the
facts picked from it are (research.py).
"""
import concurrent.futures
import http.client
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
# the second of any (`chosen`). About half of them cannot be (a journal that turns programs away, a book of 40 MB:
# December 2026), so more are asked for than are shown: the parts of the first PAGES_SHOWN that were read. Every other
# result is shown as its snippet, which often states the figure itself (the model's own search reads those too), up to
# MAX_RESULTS in all.
PAGES_PER_SEARCH = 4
MAX_PAGES = 16
PAGES_SHOWN = 10
MAX_RESULTS = 30
SEARCH_SECONDS = 10
PAGE_SECONDS = 8
# A statistics office's yearly PDF runs to several megabytes (stat.uz, 6 MB, December 2026).
PAGE_BYTES = 10_000_000
PDF_PAGES = 15
# A page of a PDF that unpacks to more than this is a drawing or a map, minutes of work for the few words on it.
PDF_PAGE_BYTES = 2_000_000
# What of a page the model is shown: its parts that match the search, in the page's order (`passages`). Where fewer than
# PAGES_SHOWN pages could be read each is shown longer, up to PAGE_MOST: four pages of a code of laws hold its articles.
PAGE_CHARS, PAGE_MOST = 3500, 9000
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
# The longest line with a figure that may be a table's row in a PDF, and the shortest measure a PDF is set to, in characters.
TABLE_ROW, LEAST_MEASURE = 60, 36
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
# A figure set above or below the line, as its own sign: an article's 28¹, a power 10²³, a base 1011₂.
RAISED = '⁰¹²³⁴-⁹'
SET_OFF = {'sup': str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹'), 'sub': str.maketrans('0123456789', '₀₁₂₃₄₅₆₇₈₉')}
APOSTROPHES = re.compile("[ʻʼ‘’'`]")
# What a PDF's printed line ends with where its paragraph may end too, and where it cannot: at a comma, in a broken word;
# and a row of figures, which is never run on.
SENTENCE_END = re.compile(r'[.!?…:;][)»”"’]*$')
CARRIED_ON = re.compile(r'(?:,|\w-)$')
FIGURES = re.compile(r'(?<![\d.,%–-])(?:\d[\d.,%–-]*+\s+){2,}\d')
# One figure and its unit: "926,4 тыс." ends as a sentence does, and is none.
A_FIGURE = re.compile(r'\d[\d.,%–-]*+\s*\w*\.?')
# What an article of a law opens with ("419-modda. Tovar haqini to‘lash", "Статья 419. …", "Article 7 All are equal …"),
# or a table's title ("3-jadval. Nikohlar soni", "Table 3. …"), not a sentence that speaks of one ("Article 370 of the
# constitution gave …"); how long the heading is that stands over the lines below, and how many of them belong to it.
HEADING = re.compile(rf'(?:\d+[{RAISED}]*(?:[-–.]\d+)*\s*[-–]?\s*(?:modda|модда|jadval|жадвал)\b'
                     r'|(?:статья|article|таблица|table|jadval)\s+\d+(?:[-–.]\d+)*)'
                     r'(?=\s*(?:[.:–—]|$|(?-i:[^\W\d_a-zа-яёўқғҳ])|[“"«(]))[.:]?', re.IGNORECASE)
HEADING_CHARS, HEADING_LINES = 200, 40
ARTICLE = re.compile('modda|модда|статья|article', re.IGNORECASE)
# Where the first sentence of an article's heading ends: at a mark before a capital letter, after a word of five letters at
# least, which no abbreviation has ("mln. AQSH dollari", "prof. Karimov", "U.S. Treasury").
FIRST_SENTENCE = re.compile(r"(?<=[\w‘’ʻʼ'`]{5})[.!?](?=\s+[“\"«(]?[^\W\d_a-zа-яёўқғҳ])")
# A figure that a heading states itself, its unit after it ("21 календарного дня", "5–10 foiz", "30%"): no year, no date ("на
# 1 января 2025 года"), no number in a row ("5-sinf"), nor the page's number that ends a line of the contents.
STATED = re.compile(r'(?<![\d.,/–-])(?!(?:19|20)\d\d(?!\d)|\d\d?\s+[^\W\d_]+\s+(?:19|20)\d\d)'
                    r'\d[\d.,]*+(?:\s*[–-]\s*\d[\d.,]*+)?\s*(?:%|[^\W\d_]{2})')
CYRILLIC = re.compile('[\u0400-\u04ff]')
# What a law's page says of it in a line of its own once it no longer holds, with or without the day (lex.uz: "Hujjat kuchini
# yo‘qotgan 14.10.2026"). Its contents and its articles speak of other acts so ("98-modda. … ayrim qonunlarni o‘z kuchini
# yo‘qotgan deb topish") and of any act ("Hujjat o‘z kuchini yo‘qotgan deb hisoblanadi, agar:").
REPEALED = re.compile(r"^(?:hujjat|ҳужжат|документ|акт)\s+(?:o.z\s+|ўз\s+)?(?:kuchini\s+yo.qotgan|кучини\s+йўқотган|утратил\s+силу)\b"
                      r"(?:[^\w\n]{0,3}(?:с\s+)?\d.{0,30})?[^\w\n]*$", re.IGNORECASE | re.MULTILINE)
# A law's own page there, in any of its views and languages; not the lists of the acts that speak of it ("actinfo/…").
LAW = re.compile(r'lex\.uz/+(?:[a-z]{2}/+)?(?:docs|acts|mact)/+(-?\d+)')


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


def chosen(answered, searches, words=''):
    """The results the model is shown, in rank order across the searches (the first of every search before the
    second of any), each page once, none of a SKIPPED site or a listing, at most MAX_RESULTS. The first
    PAGES_PER_SEARCH of each search are `read`, at most MAX_PAGES; the rest are shown as their snippets. Each carries
    what its search looked for (`need`), which `passages` matches the page against, with `words` beside it."""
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
            picked.append({**result, 'need': f"{search['query']} {search.get('need') or ''} {words}".strip(), 'read': read})
    return picked


def read_all(results, *, until):
    """The pages of `results` as the model is shown them: {url, title, date?, text}, `text` the snippet and the
    page's parts that match its search, after the line that says its law is REPEALED; without those parts where the page
    was not `read` or could not be."""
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
    texts = {}
    for index, future in futures.items():
        if len(texts) < PAGES_SHOWN and future.done() and not future.cancelled() and future.exception() is None \
                and len(future.result()[1]) >= READ_AT_LEAST:
            texts[index] = future.result()
    # No search matches that line, and a law's PDF does not hold it: a deck of December 2026 cited the law on the
    # Constitutional Court that had been repealed in October.
    repealed = {_page(results[index]['url']): said.group() for index, (_, text) in texts.items() if (said := REPEALED.search(text))}
    share = min(PAGE_MOST, PAGES_SHOWN * PAGE_CHARS // max(len(texts), 1))
    pages = []
    for index, result in enumerate(results):
        title, text = texts.get(index, ('', ''))
        body = passages(text, result['need'], share - len(result['snippet'])) if text else ''
        page = {'url': result['url'], 'title': result['title'] or title}
        if result.get('date'):
            page['date'] = result['date']
        page['text'] = '\n'.join(part for part in (repealed.get(_page(result['url'])), result['snippet'], body) if part)
        if page['text']:
            pages.append(page)
    return pages


def read(url, *, until):
    """(title, text) of the page at a public `url`, or ('', '') when it is no page of text."""
    opener = urllib.request.build_opener(_Public, _NoProxy, _Http, _Https)
    _check(url)
    request = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept': 'text/html,application/pdf;q=0.9,*/*;q=0.5',
                                                    'Accept-Language': 'uz,ru;q=0.9,en;q=0.8'})
    with opener.open(request, timeout=_left(until, PAGE_SECONDS)) as response:
        kind = response.headers.get_content_type()
        charset = response.headers.get_content_charset()
        raw = _body(response, until)
    if kind == 'application/pdf' or raw[:5] == b'%PDF-':
        return _pdf(raw, until)
    if kind not in TEXT_TYPES:
        return '', ''
    text = _decoded(raw, charset)
    return _html(text) if kind != 'text/plain' else ('', _tidy(text))


def passages(text, need, limit):
    """The blocks of `text` that match `need` best, a figure counting for one more word, in the order they come,
    at most `limit` characters; a page's matches, not its menus. A paragraph of a law stands under its article's
    heading, and a table's row under the table's, which counts with it: neither is any use without. A heading that states a
    figure itself ("Статья 181. … не менее 21 календарного дня") is shown like any line; an article's that nothing below
    says more of ("129-modda. Sinov muddati uch oydan oshmasligi kerak") in the room that is left, since the contents of a
    code are such lines too; a table's title without its rows never. A search in Latin letters matches an Uzbek page in
    Cyrillic ones too: older pages, the code of laws among them, are printed in both."""
    from .scripts import to_script
    terms, latin = _stems(need), not CYRILLIC.search(need)

    def words(block):
        return _stems(block) | (_stems(to_script(block, 'uz')) if latin and CYRILLIC.search(block) else set())
    blocks, titles, seen, heading, since, law = [], {}, set(), '', 0, False
    lines = [line.strip() for line in text.split('\n')]
    for index, block in enumerate(lines):
        number = HEADING.match(block)
        if number:
            heading, since, law = _titled(block, number.end()), index, ARTICLE.search(number.group()) is not None
            if heading == block and len(block) <= HEADING_CHARS and not SENTENCE_END.search(block[number.end():]) \
                    and not STATED.search(block, number.end()):
                if law:
                    titles.setdefault(block, index)
                continue
        # Under a table's title stand its rows; the prose after them is no better a match for the title's words, which gave the
        # room of an article's figures to its thanks and its references.
        under = law or number or ' | ' in block or FIGURES.search(block) or len(block) < TABLE_ROW and DIGIT.search(block)
        head = heading if under and index - since <= HEADING_LINES else ''
        # A short line is a menu's, but under a table's title it may be its row of years. A line said again under one heading
        # (that row on the table's every page, a menu shown twice) is shown once.
        if len(block) < 30 and not (head and FIGURES.search(block)) or (head, block) in seen:
            continue
        seen.add((head, block))
        block = _cut(block)
        # An article's own number is no figure it is shown for.
        score = len(terms & words(block if number else f'{head} {block}')) \
            + (1 if DIGIT.search(block, number.end() if number else 0) else 0)
        if score:
            # The short line just above it goes with it when it names a period ("2025-yil yanvar–iyun", "I chorak
            # 2025"): without it a half-year's figure reads as the year's. A menu item ("Contacts") does not.
            # One shown by itself (a heading, a table's row of years) is not said twice.
            above = lines[index - 1] if index and not number and 0 < len(lines[index - 1]) < 30 \
                and DIGIT.search(lines[index - 1]) and lines[index - 1] != head \
                and not (head and FIGURES.search(lines[index - 1])) else ''
            blocks.append((score, index, head, f'{above}\n{block}' if above else block, bool(number)))
    said = {head for _, _, head, _, _ in blocks}
    for title, index in titles.items():
        score = len(terms & words(title))
        if score and title not in said:
            blocks.append((score - len(lines) - len(terms), index, title, title, True))
    kept, size, headed = [], 0, set()
    for score, index, head, block, opens in sorted(blocks, key=lambda item: (-item[0], item[1])):
        if opens and block == head and head in headed:
            continue
        more = len(block) + 1 + (len(head) + 1 if head and not opens and head not in headed else 0)
        if size + more > limit:
            continue
        kept.append((index, head, block, opens))
        headed.add(head)
        size += more
    shown, last = [], ''
    for _, head, block, opens in sorted(kept):
        if head and head != last and not opens:
            shown.append(head)
        shown.append(block)
        last = head
    return '\n'.join(shown)


def _titled(block, start):
    """What the lines below a heading are shown under: a table's title as it is, since its unit often stands last
    ("…, млн. долл. США"); an article's number and title, or its first sentence after the number (`start`), cut to a
    heading's length."""
    if not ARTICLE.search(block, 0, start):
        return _cut(block)
    end = FIRST_SENTENCE.search(block, start)
    return (block[:end.end()] if end else block)[:HEADING_CHARS].strip()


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
    return {'url': url, 'title': _line(title, 200), 'snippet': _line(snippet, 600), 'date': _line(date, 40)}


def _line(value, size):
    return re.sub(r'\s+', ' ', _sound(str(value or ''))).strip()[:size]


def _sound(text):
    """`text` without halves of a surrogate pair (an emoji cut in two, a PDF's broken character table): one of them kept
    the whole request from being sent."""
    return text.encode('utf-8', 'ignore').decode()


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


def _page(url):
    """What `url` is a view of: "lex.uz/ru/docs/-5391934?type=pdf" is the law of "lex.uz/docs/-5391934"."""
    law = LAW.match(_key(url))
    return law[1] if law else _key(url)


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
        _refuse_private(address)


def _refuse_private(address):
    if not ipaddress.ip_address(address.split('%')[0]).is_global:
        raise ValueError('not a public address')


class _Connection(http.client.HTTPConnection):
    """A connection to a public address: the host's name was looked up once more to connect, and may have answered
    otherwise than when it was checked."""

    def connect(self):
        super().connect()
        try:
            _refuse_private(self.sock.getpeername()[0])
        except ValueError:
            self.close()
            raise


class _SecureConnection(http.client.HTTPSConnection, _Connection):
    """The same, before anything is said over it."""


class _Http(urllib.request.HTTPHandler):
    def http_open(self, request):
        return self.do_open(_Connection, request)


class _Https(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(_SecureConnection, request)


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
        # What has come so far, not a full 64 KB: a page sent a byte at a time ends at its deadline too.
        chunk = response.read1(65536)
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
    title = _line(document.findtext('.//title'), 200)
    # A comment is no text of its page, and one outside <html>, where caching plugins write theirs, cannot be dropped.
    for element in document.xpath('//' + ' | //'.join(DROPPED_TAGS)):
        element.drop_tree()
    for element in document.iter():
        tag = element.tag if isinstance(element.tag, str) else ''
        if tag in BLOCK_TAGS:
            element.tail = '\n' + (element.tail or '')
        elif tag in CELL_TAGS:
            element.tail = ' | ' + (element.tail or '')
        elif tag in SET_OFF:
            # As plain figures they made one number with those before them: article 28¹ was read as 281.
            for part in element.iter():
                part.text = part.text and part.text.translate(SET_OFF[tag])
    return title, _tidy(document.text_content())


def _pdf(raw, until):
    """(title, text) of a PDF's first PDF_PAGES pages, those that could be read by then; never a page drawn with more than
    PDF_PAGE_BYTES of instructions."""
    import logging
    import pypdf
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            return '', ''
        title, printed = _line((reader.metadata or {}).get('/Title'), 200), []
        for page in reader.pages[:PDF_PAGES]:
            if time.monotonic() > until:
                break
            if _drawn(page) > PDF_PAGE_BYTES:
                continue
            # A soft hyphen is where a word was broken, or might have been: the word is whole without it.
            printed.append(_tidy(re.sub('\xad\\s?', '', page.extract_text() or '')).split('\n'))
    except Exception:
        return '', ''
    return title, '\n'.join(_paragraphs(printed))


def _drawn(page):
    """How many bytes of instructions draw a PDF's page."""
    contents = page.get_contents()
    return len(contents.get_data()) if contents is not None else 0


def _paragraphs(printed):
    """The paragraphs of a PDF's pages, each page its printed lines.

    A PDF gives every printed line by itself, and a line of a book matches a search no better than a scrap: shown by
    lines, an article on the words of the “Boburnoma” lost the very words (December 2026). A line that fills the measure
    runs on into the next when the next begins with a small letter, or when it ends no sentence itself and the next fills
    the measure too or ends one: on a page of short lines a label under its figure ("3,1 mln" / "Toshkent shahri aholisi")
    got the next figure, and the rest of a sentence the number of its page ("41" / "boylar binoni ijaraga olib berdi").
    Before a small letter a line may be a third short, unless it ends in a digit: books set lines of uneven length, and a
    sentence cut in two was shown without its beginning, its year with it. A row of figures stays a line, and so do two
    lines with a figure each ("Andijon viloyati – 3 342,6 ming kishi"): run together, a region had the figure of the next.
    """
    from .language import cyrillic_share
    widths = sorted(len(line) for page in printed for line in page if line)
    full = max(LEAST_MEASURE, 0.85 * widths[int(len(widths) * 0.75)]) if widths else 0
    paragraphs, last = [], ''
    for line in (line for page in printed for line in page if line):
        starts_small = line[0].islower()
        runs_on = any(map(str.isalpha, last)) and not FIGURES.search(last) and not FIGURES.search(line) \
            and len(paragraphs[-1]) + len(line) < BLOCK_CHARS \
            and (last.endswith(('-', ',')) or starts_small and len(last) >= 0.65 * full and not last[-1].isdigit()
                 or len(last) >= full and (starts_small or len(line) >= full
                                           or SENTENCE_END.search(line) is not None and not A_FIGURE.fullmatch(line))) \
            and (starts_small or not (SENTENCE_END.search(last) or last[-1].isdigit() or last[-1] == '%' or HEADING.match(line)
                                      or DIGIT.search(last) and DIGIT.search(line) and not CARRIED_ON.search(last))) \
            and len({cyrillic_share(one) > 0.5 for one in (last, line) if any(map(str.isalpha, one))}) < 2
        if not runs_on:
            paragraphs.append(line)
        elif last.endswith('-') and starts_small:
            # "bo-" + "g‘liq" is one word; "1916-" + "yilda" keeps its hyphen.
            paragraphs[-1] = (paragraphs[-1] if last[-2:-1].isdigit() else paragraphs[-1][:-1]) + line
        else:
            paragraphs[-1] += ' ' + line
        last = line
    return paragraphs


def _tidy(text):
    text = _sound(text)
    lines = (re.sub(r'[ \t\r\f\v ]+', ' ', line).strip(' |') for line in text.split('\n'))
    return '\n'.join(line for line in lines if line)
