"""Stock photos for slide decks, from Pixabay.

This is the one place the server fetches a URL it did not write itself: the
search API returns image URLs, and those are downloaded. So every rule here is
about keeping that narrow.

* The API origin is a constant, `safesearch=true` is always sent (Pixabay
  defaults it to false), and a redirect from the API is refused outright — the
  key travels in its query string.
* An image URL is fetched only if it is https, on exactly `pixabay.com` or
  `cdn.pixabay.com`, with no userinfo and no port; every redirect hop is checked
  against the same rule.
* Bytes are capped, decoded only as JPEG or PNG after a pixel check, and
  re-encoded as a plain JPEG with no EXIF before they go anywhere near a deck.
* Nothing here is ever allowed to fail a job. A photo that cannot be had is a
  slide drawn as text, and the customer is told.

Relevance is checked twice. Search results are ranked by how many words of the
slide's photo subject their Pixabay tags share, and the ones sharing none are
dropped. Then the model looks at the best few for each slide beside that slide's
text and lists the ones that fit, best first — a photo that only shares a word
with the slide is worse than no photo. When the model cannot be asked, the best
tag match is used on its own.

A slide is never left without a photo for want of a search hit alone: the deck's
own subject (its cover's photo subject) is searched too, and each slide is also
offered a couple of those photos, different ones for different slides. Customers
complained of photo slides that came out as text; a photo of the deck's own
topic is relevant on any of its slides, where a stranger's sunset is not.

Pixabay's terms shape the rest: search responses are cached for 24 hours,
images are downloaded rather than hotlinked, and requests happen only inside a
confirmed job, or in a picture task a customer asked for in the slide editor
(deck_photos.py) — never while a draft is being written or priced. Those tasks
are few by design: behind the `photos_task` switch, three fills and ten
searches a day for an account, and only TASK_RATE of the key's rate, so a paid
deck's photos are never kept waiting by them.

No plan limits how many photos a deck has (the owner, 2026-12-03): PER_DECK
lets every slide of all but the longest decks have one.
"""
import hashlib
import io
import json
import re
import time
import urllib.request
import warnings
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

API = 'https://pixabay.com/api/'
IMAGE_HOSTS = frozenset({'pixabay.com', 'cdn.pixabay.com'})
USER_AGENT = 'DocMaster/1.0'
SEARCH_TIMEOUT = 6
DOWNLOAD_TIMEOUT = 10
BUDGET_SECONDS = 90
SEARCH_HITS = 20
# Photos are not limited by plan: a deck may have one on every slide up to
# this many, the most pictures a deck's send can carry (render_export.MAX_LISTED,
# core.services.owned_assets). Only a deck of over 50 slides that asks for a
# photo on every one reaches it.
PER_DECK = 50
# Candidates per slide shown to the model, as small previews: its own best
# hits, and photos of the deck's subject beside them.
CANDIDATES = 4
TOPIC_CANDIDATES = 2
# Previews in one look of the model; a long deck shows each slide fewer.
MAX_SHOWN = 120
PREVIEW_EDGE = 512
PREVIEW_BYTES = 120_000
# The model's look at the candidates may take this long, and is skipped when
# less time than that is left.
PICK_SECONDS = 40
PICK_MIN_SECONDS = 12
SEARCH_BYTES = 256_000
IMAGE_BYTES = 5 * 1024 * 1024
SOURCE_PIXELS = 6_000_000
MAX_REDIRECTS = 2
LONG_EDGE = 1600
MAX_JPEG = 450_000
CACHE_HOURS = 24
# Searches, previews and downloads run side by side on this many threads. At 4,
# a ten-slide deck's twelve previews took three rounds of the network, and a
# thirty-slide deck's photo step about 8 s at 0.5 s a request (2026-11-13).
# Nothing more is fetched than before: only sooner.
POOL_WORKERS = 10
# Pixabay allows 100 requests a minute per key; stay under it across every
# worker, because the limit is on the key, not on the process.
RATE = (90, 60)
# What the editor's picture tasks may take of it: the other 30 a minute are
# always there for paid decks.
TASK_RATE = (60, 60)


class PhotoResult:
    __slots__ = ('photos', 'wanted', 'limited', 'failed', 'unmatched', 'candidates')

    def __init__(self, photos=None, wanted=0, limited=0, failed=0, unmatched=0, candidates=None):
        self.photos, self.wanted, self.limited, self.failed = photos or {}, wanted, limited, failed
        # Of the failed: slides where no candidate fitted, as opposed to a fault.
        self.unmatched = unmatched
        # Per slide, the best hits it could have had: {provider, id, preview, url,
        # page_url}, and `jpeg` when the small copy was already fetched for the
        # model. No model, too little time, or no hit means no bytes or no entry.
        self.candidates = candidates or {}

    @property
    def warnings(self):
        return (['images_skipped'] if self.failed else []) + (['images_limited'] if self.limited else [])


# ---------------------------------------------------------------- network


def _open(request, timeout, handler):
    """Every byte this module fetches comes through here, so tests can stop it."""
    return urllib.request.build_opener(handler).open(request, timeout=timeout)


def _read(response, limit):
    raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('too_large')
    return raw


def _image_url_ok(url):
    """Only an https URL on exactly one of Pixabay's own hosts."""
    if not isinstance(url, str) or len(url) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    hostname = (parts.hostname or '').lower()
    return (parts.scheme == 'https' and parts.username is None and parts.password is None
            and port is None and hostname in IMAGE_HOSTS and parts.netloc.lower() == hostname)


class _PinnedRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a download's redirect only to another Pixabay host, and not far."""

    def __init__(self):
        super().__init__()
        self.hops = 0

    def redirect_request(self, request, fp, code, message, headers, newurl):
        self.hops += 1
        if self.hops > MAX_REDIRECTS or not _image_url_ok(newurl):
            raise ValueError('redirect_refused')
        return super().redirect_request(request, fp, code, message, headers, newurl)


# What Pixabay is asked for: photographs, unless the customer asked for
# drawings ("kitoblardagi rasmlardek", "illustrations"), which Pixabay calls
# illustrations. Anything else is searched as photos.
KINDS = ('photo', 'illustration')


def _kind(style):
    return style if style in KINDS else 'photo'


def _hit(value, kind='photo'):
    """The few fields of a search hit worth keeping, or None if it is malformed."""
    if not isinstance(value, dict) or value.get('type') != kind:
        return None
    identifier, width, height = value.get('id'), value.get('imageWidth'), value.get('imageHeight')
    url = value.get('largeImageURL')
    if not (type(identifier) is int and identifier > 0 and type(width) is int and width > 0
            and type(height) is int and height > 0 and _image_url_ok(url)):
        return None
    page = value.get('pageURL')
    page = page if isinstance(page, str) and page.startswith('https://pixabay.com/') and len(page) <= 512 else ''
    # Tags are kept only as hashed words: enough to rank by, while the cache
    # still holds nothing that reads as what the deck was about.
    tags = value.get('tags')
    tags = ' '.join(sorted({_word_hash(word) for word in _words(tags[:300])})) if isinstance(tags, str) else ''
    # The 640px rendition, which the model looks at when choosing. Pinned like
    # every other URL; a hit without one can still be chosen by its tags.
    preview = value.get('webformatURL')
    preview = preview if _image_url_ok(preview) else ''
    return {'id': identifier, 'page_url': page, 'url': url, 'width': width, 'height': height,
            'tags': tags, 'preview': preview}


def search(query, key, per_page=SEARCH_HITS, image_type='photo'):
    """Up to `per_page` validated hits of that kind for an already-cleaned query."""
    from .provider import _NoRedirect
    image_type = _kind(image_type)
    params = urlencode({'key': key, 'q': query, 'lang': 'en', 'image_type': image_type,
                        'orientation': 'horizontal', 'safesearch': 'true', 'per_page': per_page,
                        'min_width': 1200, 'order': 'popular'})
    request = urllib.request.Request(API + '?' + params, headers={'User-Agent': USER_AGENT})
    with _open(request, SEARCH_TIMEOUT, _NoRedirect()) as response:
        data = json.loads(_read(response, SEARCH_BYTES))
    if not isinstance(data, dict) or type(data.get('totalHits')) is not int or not isinstance(data.get('hits'), list):
        raise ValueError('shape')
    return [hit for hit in (_hit(value, image_type) for value in data['hits'][:per_page]) if hit]


def by_id(identifier, key):
    """One image by its Pixabay id, with a fresh link to its large copy; None when Pixabay no longer has it.

    A link a search returned lasts about a day (Pixabay's docs give webformatURL 24 hours; largeImageURL's
    /get/ links are of the same kind), while a kept deck's pictures on offer are tapped long after: their
    links are asked for again by id. Its answer is cached for 24 hours, as a search's is.
    """
    from django.utils import timezone
    from .models import PhotoSearch
    from .provider import _NoRedirect
    if type(identifier) is not int or identifier <= 0:
        return None
    now = timezone.now()
    cache = _cache_key(f'#id {identifier}', 'any')
    row = PhotoSearch.objects.filter(key=cache, expires_at__gt=now).first()
    if row is not None:
        return (row.hits or [None])[0]
    take_rate(True)
    request = urllib.request.Request(API + '?' + urlencode({'key': key, 'id': identifier, 'safesearch': 'true'}),
                                     headers={'User-Agent': USER_AGENT})
    with _open(request, SEARCH_TIMEOUT, _NoRedirect()) as response:
        data = json.loads(_read(response, SEARCH_BYTES))
    if not isinstance(data, dict) or not isinstance(data.get('hits'), list):
        raise ValueError('shape')
    found = None
    for value in data['hits'][:1]:
        kind = value.get('type') if isinstance(value, dict) and value.get('type') in KINDS else 'photo'
        hit = _hit(value, kind)
        if hit and hit['id'] == identifier:
            found = hit
    PhotoSearch.objects.update_or_create(key=cache, defaults={'hits': [found] if found else [], 'expires_at': now + timedelta(hours=CACHE_HOURS)})
    return found


def prepare(raw, long_edge=LONG_EDGE, max_bytes=MAX_JPEG):
    """Untrusted image bytes as a plain JPEG a deck can hold, or ValueError."""
    from PIL import Image, ImageOps
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw), formats=['JPEG', 'PNG']) as picture:
            if picture.width * picture.height > SOURCE_PIXELS or getattr(picture, 'n_frames', 1) != 1:
                raise ValueError('image_shape')
            picture.load()
            clean = ImageOps.exif_transpose(picture).convert('RGB')
    clean.thumbnail((long_edge, long_edge))
    for quality in (82, 72):
        out = io.BytesIO()
        # No `exif=`: nothing from the source file survives into the deck.
        clean.save(out, 'JPEG', quality=quality, optimize=True)
        if out.tell() <= max_bytes:
            return {'jpeg': out.getvalue(), 'width': clean.width, 'height': clean.height}
    raise ValueError('image_too_large')


def download(url, long_edge=LONG_EDGE, max_bytes=MAX_JPEG):
    if not _image_url_ok(url):
        raise ValueError('host')
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with _open(request, DOWNLOAD_TIMEOUT, _PinnedRedirect()) as response:
        return prepare(_read(response, IMAGE_BYTES), long_edge, max_bytes)


def preview(url):
    """A small copy for the model to look at, re-encoded like any other photo."""
    return download(url, PREVIEW_EDGE, PREVIEW_BYTES)['jpeg']


# ---------------------------------------------------------------- relevance


def _words(text):
    """Plain lower-case words, a trailing plural `s` dropped, for matching tags."""
    words = []
    for word in re.findall(r'[a-z0-9]+', str(text or '').lower()):
        if len(word) > 3 and word.endswith('s') and not word.endswith('ss'):
            word = word[:-1]
        words.append(word)
    return words


def _word_hash(word):
    return hashlib.sha256(('tag|' + word).encode()).hexdigest()[:12]


def rank(hits, query):
    """Hits whose tags share a word with the query, best first.

    The subject is asked for main word first, so a match on the first word
    counts double; Pixabay's own order breaks ties. A hit sharing no word with
    the query is not a candidate at all — that is how a search for "warehouse
    forklift" came back with a sunset.
    """
    wanted = [_word_hash(word) for word in _words(query)]
    if not wanted:
        return []
    scored = []
    for position, hit in enumerate(hits):
        tags = set(str(hit.get('tags', '')).split())
        shared = sum(1 for word in set(wanted) if word in tags)
        if shared:
            scored.append((shared + (wanted[0] in tags), position, hit))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    return [hit for _, _, hit in scored]


def _broader(query):
    """The main subject alone: the first two words of a longer query."""
    words = query.split()
    return ' '.join(words[:2]) if len(words) > 2 else ''


# ---------------------------------------------------------------- deck


def take_rate(task=False):
    """One request of the key's shared rate, or `rate_limited`; a picture task's first out of its own share."""
    from apps.core.customer_auth import auth_limit
    if task:
        auth_limit('pixabay-api-tasks', 'global', *TASK_RATE)
    auth_limit('pixabay-api', 'global', *RATE)


# What a deck keeps back for everything after its searches when it waits for the rate.
RATE_WAIT_MARGIN = 30


def _take_rate_waiting(task, deadline):
    """take_rate, or once the rate's minute is used up, a wait for the next one when the deck has time for it.

    The limit counts fixed minutes (customer_auth.auth_limit). Skipped outright,
    a busy minute left every slide after it as text.
    """
    try:
        return take_rate(task)
    except Exception:
        wait_for = RATE[1] - time.time() % RATE[1] + 0.2
        if time.monotonic() + wait_for > deadline - RATE_WAIT_MARGIN:
            raise
    time.sleep(wait_for)
    take_rate(task)


def find(query, key, style='photo', *, task=False):
    """The hits for one cleaned query: the 24-hour cache, or Pixabay under the key's rate. Raises when neither answers."""
    from django.utils import timezone
    from .models import PhotoSearch
    now = timezone.now()
    row = PhotoSearch.objects.filter(key=_cache_key(query, style), expires_at__gt=now).first()
    if row is not None:
        return row.hits
    take_rate(task)
    found = search(query, key, SEARCH_HITS, _kind(style))
    PhotoSearch.objects.update_or_create(key=_cache_key(query, style),
                                         defaults={'hits': found, 'expires_at': now + timedelta(hours=CACHE_HOURS)})
    return found


def wanted(sections):
    """The slides that asked for a photo, in deck order."""
    from .layouts import PHOTO_LAYOUTS
    chosen = []
    for index, section in enumerate(sections):
        if not section.get('image_query'):
            continue
        layout = section.get('layout')
        # `image` is a document section's photo layout; the rest are a deck's.
        if layout in PHOTO_LAYOUTS or layout == 'image' or (layout == 'cover' and index == 0 and len(sections) >= 2):
            chosen.append(section)
    return chosen


def _cache_key(query, style='photo'):
    # v2: hits carry tags and a preview, which v1 answers did not keep. Photos
    # keep the key they always had, so the cache stays warm; drawings of the
    # same subject are another answer.
    kind = _kind(style)
    return hashlib.sha256(('v2|' + query if kind == 'photo' else f'v2|{kind}|{query}').encode()).hexdigest()


def _shortlist(options, size=CANDIDATES):
    """A slide's best hits with a small copy to show: what the model sees, and what stays on offer.

    The copies fetched to show the model are kept for this too; none is fetched for it alone.
    """
    return [hit for hit in options if hit.get('preview')][:size]


def topic_query(sections):
    """The deck's own subject as a photo search: its cover's photo subject, else the main subject of its first photo slide."""
    from .layouts import clean_query
    cover = clean_query(sections[0].get('image_query')) if sections else ''
    if cover:
        return cover
    first = next((clean_query(section.get('image_query')) for section in wanted(sections)
                  if clean_query(section.get('image_query'))), '')
    return _broader(first) or first


def _offers(chosen, ranked, topic, own=CANDIDATES, extra=TOPIC_CANDIDATES, alone=()):
    """Per slide, the hits it is offered: its own best, then photos of the deck's subject.

    The subject's photos are dealt round the slides, so two slides are seldom
    offered the same ones and the deck does not end up with one picture twice
    over. A slide in `alone`, whose own subject is the deck's (the cover), is
    offered its own hits alone.
    """
    pool = _shortlist(topic, len(topic))
    offers = {}
    for position, section in enumerate(chosen):
        sid = section['id']
        mine = _shortlist(ranked.get(sid, []), own)
        seen = {hit['id'] for hit in mine}
        dealt = []
        for step in range(0 if sid in alone else len(pool)):
            if len(dealt) >= extra:
                break
            hit = pool[(position * extra + step) % len(pool)]
            if hit['id'] not in seen:
                seen.add(hit['id'])
                dealt.append(hit)
        offers[sid] = mine + dealt
    return offers


def _slide_text(section):
    """What the model reads about a slide when choosing its photo."""
    parts = [section.get('heading', ''), section.get('body', '')]
    parts += [item.get('label', '') for item in section.get('items') or [] if isinstance(item, dict)]
    return ' '.join(' '.join(str(part or '') for part in parts).split())[:400]


def fetch_for_deck(sections, *, cap, budget, job=None, style='photo', account=None, task=False):
    """Photos for the slides that want one, at most `cap` of them.

    `style` is the draft's photo_style: 'illustration' searches Pixabay for
    drawings instead of photographs. `task`: a picture task of the slide editor
    asks, for `account`, within its own share of the key's rate (take_rate).

    Database work — the cache, the shared rate limit and the record of the
    model's choice — stays on this thread; the pool only does network and
    decoding. Everything shares one deadline, and anything unfinished when it
    passes is a slide drawn as text.
    """
    from django.utils import timezone
    from operations.integrations import ai_config, pixabay_config
    from .layouts import clean_query
    from .models import PhotoSearch

    asking = wanted(sections)
    config = pixabay_config()
    # Photos are not a feature right now: nothing is fetched, and nothing is a
    # failure the customer needs telling about.
    if not asking or not config['ready']:
        return PhotoResult()
    chosen, limited = asking[:max(0, cap)], len(asking) - min(len(asking), max(0, cap))
    result = PhotoResult(wanted=len(asking), limited=limited)
    if not chosen or budget < 5:
        result.failed = len(chosen)
        return result
    deadline = time.monotonic() + budget
    now = timezone.now()
    queries = {section['id']: section['image_query'] for section in chosen}
    topic = clean_query(topic_query(sections))
    hits = {}
    pool = ThreadPoolExecutor(max_workers=POOL_WORKERS)

    def searched(wanted_queries):
        """Answers for these queries, from the cache or Pixabay, into `hits`."""
        searching = {}
        for query in sorted(wanted_queries):
            row = PhotoSearch.objects.filter(key=_cache_key(query, style), expires_at__gt=now).first()
            if row is not None:
                hits[query] = row.hits
                continue
            try:
                _take_rate_waiting(task, deadline)
            except Exception:
                continue
            searching[pool.submit(search, query, config['api_key'], SEARCH_HITS, _kind(style))] = query
        done, _ = wait(searching, timeout=max(0, deadline - time.monotonic()))
        for future in done:
            try:
                found = future.result()
            except Exception:
                continue
            hits[searching[future]] = found
            PhotoSearch.objects.update_or_create(
                key=_cache_key(searching[future], style),
                defaults={'hits': found, 'expires_at': now + timedelta(hours=CACHE_HOURS)})

    try:
        # The deck's own subject is searched with its slides' subjects: its
        # photos are what a slide is offered when its own search finds too little.
        searched(set(queries.values()) | ({topic} if topic else set()))
        # A subject too specific to find much is searched again as its main
        # subject alone, and ranked against the whole of it.
        thin = {query: _broader(query) for query in set(queries.values()) | ({topic} if topic else set())
                if query in hits and len(rank(hits[query], query)) < 2 and _broader(query)}
        if thin:
            searched(set(thin.values()) - set(hits))
            for query, broader in thin.items():
                seen = {hit['id'] for hit in hits[query]}
                hits[query] = hits[query] + [hit for hit in hits.get(broader, []) if hit['id'] not in seen]
        ranked = {sid: rank(hits.get(query, []), query) for sid, query in queries.items()}
        on_topic = rank(hits.get(topic, []), topic) if topic else []
        alone = {sid for sid, query in queries.items() if query == topic}
        # A long deck shows the model fewer photos a slide, so its one look stays small.
        own, extra = CANDIDATES, TOPIC_CANDIDATES
        if len(chosen) * (own + extra) > MAX_SHOWN:
            own, extra = max(2, MAX_SHOWN // len(chosen) - 1), 1
        offers = _offers(chosen, ranked, on_topic, own, extra, alone)

        title = sections[0].get('heading', '') if sections else ''
        previews = {}
        picked = _ask_the_model(chosen, offers, pool, deadline, ai_config(), job, title, previews, account)
        result.candidates = {
            sid: [{'provider': 'pixabay', 'id': hit['id'], 'preview': hit['preview'], 'url': hit['url'],
                   'page_url': hit['page_url'], **({'jpeg': previews[hit['id']]} if hit['id'] in previews else {})}
                  for hit in shown]
            for sid, shown in offers.items() if shown}
        # The model's list is all it leaves a slide it looked at; a slide it
        # could not be shown, or a deck it could not be asked about, has the tag
        # ranking, the slide's own matches first and then the deck's subject's.
        options = {}
        for section in chosen:
            sid = section['id']
            if picked is not None and sid in picked:
                options[sid] = picked[sid]
            else:
                options[sid] = ranked.get(sid, []) + ([] if sid in alone else on_topic)

        # One photo per slide, and never the same photo twice in a deck. The
        # slides with fewest options choose first, so one with a single fitting
        # photo is not left without it by a slide that had others.
        used, final = set(), {}
        order = sorted(range(len(chosen)), key=lambda n: (len(options[chosen[n]['id']]), n))
        for n in order:
            sid = chosen[n]['id']
            pick = next((hit for hit in options[sid] if hit['id'] not in used), None)
            if pick is not None:
                used.add(pick['id'])
                final[sid] = pick
        result.unmatched = sum(1 for section in chosen
                               if section['id'] not in final and offers.get(section['id']))
        fetched = {}
        # A photo that cannot be downloaded gives way to the slide's next option, once.
        for _ in range(2):
            if not final or deadline - time.monotonic() < 1:
                break
            downloading = {pool.submit(download, pick['url']): (sid, pick) for sid, pick in final.items()}
            done, _ = wait(downloading, timeout=max(0, deadline - time.monotonic()))
            failed = []
            for future in downloading:
                sid, pick = downloading[future]
                try:
                    prepared = future.result() if future in done else None
                except Exception:
                    prepared = None
                if prepared is None:
                    failed.append(sid)
                    continue
                fetched[sid] = {**prepared, 'provider': 'pixabay', 'id': pick['id'], 'page_url': pick['page_url']}
            final = {}
            for sid in failed:
                pick = next((hit for hit in options[sid] if hit['id'] not in used), None)
                if pick is not None:
                    used.add(pick['id'])
                    final[sid] = pick
        # Downloads finish in whatever order the network allows; the result is
        # given in deck order, so the same deck always comes back the same way.
        result.photos = {section['id']: fetched[section['id']] for section in chosen if section['id'] in fetched}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    result.failed = len(chosen) - len(result.photos)
    return result


def _ask_the_model(chosen, offers, pool, deadline, ai, job, title, previews, account=None):
    """For each slide it was shown, the model's list of the photos that fit it, best first — empty for "none fits".

    None when the model could not be asked at all: no provider, too little
    time, no preview to show it, or any failure of the call itself. A slide
    with no preview to show is absent. The small copies fetched to show it go
    into `previews`, by hit id, whatever it says.
    """
    from . import photo_choice
    if ai.get('mode') != 'openai' or not ai.get('api_key') or not ai.get('model'):
        return None
    if deadline - time.monotonic() < PICK_MIN_SECONDS + 10:
        return None
    shown = {sid: [hit for hit in options if hit.get('preview')] for sid, options in offers.items()}
    unique = {hit['id']: hit['preview'] for options in shown.values() for hit in options}
    if not unique:
        return None
    loading = {pool.submit(preview, url): identifier for identifier, url in unique.items()}
    # Leave the model its time, and the chosen photos theirs.
    done, _ = wait(loading, timeout=max(0, min(DOWNLOAD_TIMEOUT, deadline - time.monotonic() - PICK_MIN_SECONDS - 5)))
    for future in done:
        try:
            previews[loading[future]] = future.result()
        except Exception:
            continue
    shown = {sid: [hit for hit in options if hit['id'] in previews] for sid, options in shown.items()}
    slides = [{'id': section['id'], 'text': _slide_text(section),
               'photos': [previews[hit['id']] for hit in shown[section['id']]]}
              for section in chosen if shown.get(section['id'])]
    if not slides:
        return None
    timeout = min(PICK_SECONDS, deadline - time.monotonic() - 5)
    if timeout < PICK_MIN_SECONDS:
        return None
    try:
        choice = photo_choice.choose(ai, title, slides, timeout=timeout, job=job, account=account)
    except Exception:
        return None
    return {sid: [shown[sid][number - 1] for number in numbers] for sid, numbers in choice.items()}
