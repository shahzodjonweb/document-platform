"""The slide layouts a deck can use, and when each one is allowed to be used.

This is the single source of truth: the model's schema enum, the guide it is
given, the validation of what it returns, and the fallback when it chose a
layout its content cannot fill all come from here. It is pure data and pure
functions — no pptx, no network — so the provider, the domain and the renderer
can all import it without cost.

The model chooses a layout; this module decides whether that choice holds. A
`stats` slide whose values are not numbers, a `chart` with one bar, a `quote`
nobody said — each falls back along a fixed chain to a layout that can carry the
content. That is never a customer warning: the model misusing a layout is our
problem, not theirs.
"""
import math
import re
import unicodedata

# A storage-only value: "draw it the way decks were drawn before layouts were
# chosen". Legacy drafts, locally authored ones, revision padding and appended
# question slides stay `auto`, so every deck that rendered before still does.
AUTO = 'auto'

MAX_ITEMS = 8
MAX_COLUMNS = 3
LIMITS = {'label': 160, 'text': 600, 'value': 160}
PRO = {'pro', '+', 'for', 'yes', 'plus', 'upside'}
CON = {'con', '-', '–', 'against', 'no', 'minus', 'downside'}


class Layout:
    __slots__ = ('id', 'group', 'needs_photo', 'fallback', 'guide')

    def __init__(self, id, group, fallback, guide, needs_photo=False):
        self.id, self.group, self.fallback = id, group, fallback
        self.guide, self.needs_photo = guide, needs_photo


# Order matters only for the guide the model reads. `fallback` names the next
# layout to try when this one cannot hold the content; every chain ends in
# `section`, which always accepts.
CATALOGUE = {layout.id: layout for layout in (
    Layout('cover', 'text', 'section',
           'title slide: heading is the deck title, body one subtitle line or the lines the customer dictates '
           '("Tayyorladi: …"), whole, one per line, at most 8; image_query optional'),
    Layout('agenda', 'structure', 'bullets',
           "what's coming: 3-6 items, label = topic, text = a sentence (≤15 words)"),
    Layout('section', 'text', 'section',
           'divider between parts: heading only, body an optional one-line kicker'),
    Layout('bullets', 'text', 'section',
           'a list: body is 4-6 lines, each a sentence of 12-20 words'),
    Layout('paragraph', 'text', 'bullets',
           'prose, no list: body is 1-2 paragraphs, one per line, 40-80 words in all, sentences that explain, '
           'describe or tell what happened'),
    Layout('definition', 'text', 'paragraph',
           'a term defined: items[0] label = the term (1-4 words), text = its definition (≤30 words); body optional, '
           'one sentence (≤25 words): an example or what follows'),
    Layout('two_column', 'text', 'bullets',
           'two ideas side by side: exactly 2 items, label = column title, text = 30-50 words'),
    Layout('statement', 'text', 'bullets',
           'one idea set large: body is a single sentence of at most 20 words'),
    Layout('quote', 'text', 'statement',
           'a real or sourced quotation: body = the quote, items[0] label = who said it, text = role or source'),
    Layout('big_number', 'data', 'statement',
           'one statistic: items[0] value = the figure (e.g. 118%), label = what it measures, text = context (≤35 words)'),
    Layout('stats', 'data', 'bullets',
           '2-4 figures: items with value = figure, label = what it measures, text = context (≤15 words)'),
    Layout('timeline', 'structure', 'bullets',
           '3-6 dated events: items with value = date or period, label = event, text = a sentence (≤12 words)'),
    Layout('process', 'structure', 'bullets',
           '3-5 steps in order: items with label = step, text = 1-2 sentences (≤18 words)'),
    Layout('comparison', 'data', 'table',
           'A versus B: columns = [A, B], items with label = criterion, text = A, value = B'),
    Layout('pros_cons', 'structure', 'two_column',
           'for and against: items with label = the point, value exactly "pro" or "con"'),
    Layout('cards', 'structure', 'bullets',
           '3-6 features or options: items with label = name, text = 1-2 sentences (≤25 words), value optional tag'),
    Layout('matrix', 'structure', 'cards',
           'a 2x2 grid such as SWOT: exactly 4 items with label and text (1-2 sentences, ≤22 words); columns optional axis names'),
    Layout('chart', 'data', 'table',
           'compare quantities: 2-8 items with label = category, value = a number; columns[0] optional unit'),
    Layout('table', 'data', 'bullets',
           'a small grid: columns = 2-3 headers, 2-6 items whose label, text, value are the cells'),
    Layout('image_split', 'photo', 'bullets',
           'a photo beside 4 points: body lines, each a sentence of 12-18 words + image_query', needs_photo=True),
    Layout('image_text', 'photo', 'paragraph',
           'a photo beside prose: body is one paragraph of 35-60 words, no list, + image_query', needs_photo=True),
    Layout('image_full', 'photo', 'statement',
           'a full-width photo with a caption: body = caption + image_query; at most once a deck',
           needs_photo=True),
    Layout('closing', 'text', 'section',
           'the last slide: thanks, next step or questions; heading + one line'),
)}
LAYOUT_IDS = list(CATALOGUE)
PHOTO_LAYOUTS = [layout.id for layout in CATALOGUE.values() if layout.needs_photo]


# ---------------------------------------------------------------- values


_NUMBER_UNITS = {
    unit: multiplier
    for multiplier, units in (
        (1e3, ('k', 'тыс', 'ming', 'thousand', 'thousands', 'тысяча', 'тысячи', 'тысяч')),
        (1e6, ('m', 'млн', 'mln', 'million', 'millions', 'миллион', 'миллиона', 'миллионов')),
        (1e9, ('b', 'млрд', 'mlrd', 'billion', 'billions', 'milliard', 'миллиард', 'миллиарда', 'миллиардов')),
    )
    for unit in units
}
_NUMBER = re.compile(r'(-?\d[\d ,.]*)\s*((?:'
                     + '|'.join(sorted(_NUMBER_UNITS, key=len, reverse=True)) + r')(?!\w))?', re.IGNORECASE)


def parse_number(value):
    """The first number in a figure such as "1,200", "3.5k", "$4.2m" or "18%".

    A comma followed by exactly three digits is a thousands separator; any other
    comma is a decimal point, which is how Russian and Uzbek write them.
    """
    text = unicodedata.normalize('NFKC', str(value or '')).replace(' ', ' ').replace('\xa0', ' ')
    # Match a whole unit, longest first: `m` must not consume `ming`, `mlrd`
    # or the beginning of an unrelated word such as `minutes`.
    match = _NUMBER.search(text)
    if not match:
        return None
    raw, suffix = match.group(1).strip(' ,.'), (match.group(2) or '').lower()
    raw = re.sub(r'(?<=\d)[ ,](?=\d{3}(?!\d))', '', raw).replace(' ', '')
    raw = raw.replace(',', '.')
    if raw.count('.') > 1:
        head, _, tail = raw.rpartition('.')
        raw = head.replace('.', '') + '.' + tail
    try:
        number = float(raw)
    except ValueError:
        return None
    number *= _NUMBER_UNITS.get(suffix, 1)
    return number if math.isfinite(number) else None


def has_digit(value):
    return bool(re.search(r'\d', str(value or '')))


def clean_query(text):
    """A stock-photo search: a few lower-case English words and nothing else.

    What leaves the platform for the photo provider is this, never the
    customer's own wording — so it is reduced to plain words, capped, and
    anything that is not a word is dropped.
    """
    folded = unicodedata.normalize('NFKC', str(text or '')).lower()
    words = re.sub(r"[^a-z0-9 '\-]", ' ', folded).split()
    return ' '.join(words[:5])[:100]


def _item(value):
    if not isinstance(value, dict):
        raise ValueError('item')
    return {key: str(value.get(key, '') or '').strip()[:limit] for key, limit in LIMITS.items()}


def clean_slide_fields(section):
    """Layout, items, columns and photo subject of a slide, bounded.

    Raises ValueError on a shape no model can produce under the schema, so a
    malformed client request is refused rather than quietly repaired.
    """
    layout = str(section.get('layout') or AUTO)
    if layout != AUTO and layout not in CATALOGUE:
        raise ValueError('layout')
    items = section.get('items') or []
    columns = section.get('columns') or []
    if not isinstance(items, list) or not isinstance(columns, list):
        raise ValueError('shape')
    items = [item for item in (_item(value) for value in items) if any(item.values())][:MAX_ITEMS]
    columns = [str(column or '').strip()[:80] for column in columns[:MAX_COLUMNS]]
    columns = columns if any(columns) else []
    return {'layout': layout, 'items': items, 'columns': columns,
            'image_query': clean_query(section.get('image_query', ''))}


def as_lines(section):
    """A layout's items as plain lines, for when it falls back to a list."""
    lines = []
    for item in section.get('items') or []:
        label, text, value = item.get('label', ''), item.get('text', ''), item.get('value', '')
        head = ' — '.join(part for part in (value, label) if part)
        lines.append(f'{head}: {text}' if head and text else head or text)
    return [line for line in lines if line]


# ---------------------------------------------------------------- choice


def _labelled(items):
    return [item for item in items if item.get('label')]


# The most a prose slide holds, as the model writes it: its paragraphs (one a line) and their words.
PROSE = {'paragraph': (3, 140), 'image_text': (2, 90)}


_SENTENCE_END = re.compile(r'[.!?…][»”"’)]*$')


def paragraphs(section):
    """A prose slide's paragraphs: its body's lines as written, before a list would split them into sentences.

    A model asked for one paragraph a line still sometimes writes a sentence a line. Four or more lines that are
    all whole sentences are that, and read as two paragraphs; lines that are not (a list's items) stay as they
    are, too many for prose, and the slide is drawn as the list it is (accepts).
    """
    lines = [' '.join(line.split()) for line in str(section.get('body') or '').split('\n') if line.strip()]
    if len(lines) > 3 and all(_SENTENCE_END.search(line) for line in lines):
        half = (len(lines) + 1) // 2
        lines = [' '.join(lines[:half]), ' '.join(lines[half:])]
    return lines


def accepts(kind, section, lines, index, total, has_photo):
    """Whether this layout can carry this slide's content."""
    items = section.get('items') or []
    columns = [column for column in section.get('columns') or [] if column]
    if kind == 'cover':
        return index == 0 and total >= 2
    if kind in ('section', 'closing'):
        return True
    if kind == 'bullets':
        return bool(lines or items)
    if kind in PROSE:
        # A body written as a list (more lines than paragraphs) is drawn as one.
        most, words = PROSE[kind]
        written = paragraphs(section)
        return ((has_photo or kind == 'paragraph') and 1 <= len(written) <= most
                and sum(len(paragraph.split()) for paragraph in written) <= words)
    if kind == 'definition':
        return bool(items and items[0].get('label') and items[0].get('text'))
    if kind == 'agenda':
        return 3 <= len(_labelled(items)) <= 6
    if kind == 'two_column':
        titled = [item for item in items if item.get('label') and item.get('text')]
        return len(titled) == 2 or len(lines) >= 2
    if kind == 'statement':
        return len(lines) == 1 and len(lines[0]) <= 120
    if kind == 'quote':
        body = ' '.join(lines)
        return bool(body) and len(body.split()) <= 45 and bool(items and items[0].get('label'))
    if kind == 'big_number':
        return bool(items) and has_digit(items[0].get('value')) and len(items[0]['value']) <= 12
    if kind == 'stats':
        return 2 <= len(items) <= 4 and all(has_digit(item.get('value')) for item in items)
    if kind == 'timeline':
        return 3 <= len(items) <= 6 and all(item.get('value') and item.get('label') for item in items)
    if kind == 'process':
        return 3 <= len(_labelled(items)) <= 5
    if kind == 'comparison':
        return len(columns) >= 2 and len(_labelled(items)) >= 2
    if kind == 'pros_cons':
        values = [item.get('value', '').strip().lower() for item in items]
        return any(value in PRO for value in values) and any(value in CON for value in values)
    if kind == 'cards':
        return 3 <= len(_labelled(items)) <= 6
    if kind == 'matrix':
        return len(_labelled(items)) == 4
    if kind == 'chart':
        numbers = [parse_number(item.get('value')) for item in items]
        return (2 <= len(items) <= 8 and all(n is not None and n >= 0 for n in numbers)
                and max(numbers) > 0)
    if kind == 'table':
        maximum = MAX_ITEMS if section.get('layout') == 'chart' else 6
        return 2 <= len(columns) <= 3 and 2 <= len(items) <= maximum
    if kind in PHOTO_LAYOUTS:
        return has_photo and (kind == 'image_full' or bool(lines or items))
    return False


def legacy(index, lines, total):
    """How a slide was laid out before the model chose: what `auto` still means."""
    if index == 0 and total >= 2:
        return 'cover'
    if not lines:
        return 'section'
    if len(lines) == 1 and len(lines[0]) <= 90:
        return 'statement'
    if len(lines) >= 5:
        return 'two_column'
    return 'bullets'


def resolve(section, lines, index, total, has_photo=False):
    """The layout this slide is drawn with: its own choice if it holds, else a fallback.

    The first slide of a multi-slide deck is always its cover, whatever was
    chosen, because the count the customer asked for includes it.
    """
    if index == 0 and total >= 2:
        return 'cover'
    wanted = section.get('layout') or AUTO
    if wanted == AUTO or wanted not in CATALOGUE:
        return legacy(index, lines, total)
    kind, seen = wanted, set()
    while kind not in seen:
        seen.add(kind)
        if accepts(kind, section, lines, index, total, has_photo):
            return kind
        kind = CATALOGUE[kind].fallback
    return 'section'


def reference(photos=False):
    """Stable layout rules, shared across the parts of a deck."""
    lines = [f'- {layout.id}: {layout.guide}' for layout in CATALOGUE.values()
             if photos or not layout.needs_photo]
    return ('Choose a layout for every section from this list:\n' + '\n'.join(lines) + '\n'
            'Vary the layouts: never the same one more than twice in a row, and at most half of them lists '
            '(bullets, image_split): what explains or tells is prose (paragraph, image_text), a term a definition. '
            'Most slides should '
            'carry several sentences of substance; use statement, quote, big_number and section '
            'at most twice a deck. Fill only the fields the layout uses and leave '
            'the others empty ("" or []). A stats, big_number or chart slide needs figures from the '
            'description or the sources; a timeline may use well-established dates you are certain of; '
            'quote only a real, attributable quotation. ')


def _naming(document=False):
    """How a picture is named for the stock photo search, the same wherever pictures are asked for.

    Tied to the customer's topic: told only to match its slide, the model named
    generic scenes ("students classroom", "money coins") that fit any deck, and
    customers asked why their photos had nothing to do with their topic.
    """
    unit, whole = ('page', 'document') if document else ('slide', 'deck')
    example = ('' if document else
               ' (for a deck on cotton growing: "cotton field harvest", "cotton boll plant", never "farmer" '
               'or "money")')
    return (f'image_query names what the photo literally shows, for a stock photo search: 2-4 plain words in '
            f'English, even when the {whole} is in another language, main subject first: a concrete thing, '
            f'place, animal, plant or activity of this {whole}\'s own topic that matches this {unit}, so the '
            f'photo is recognisably about the topic{example}. A named city, landmark or natural site is fine. '
            f'Never an abstract idea such as success, growth or strategy, and never a person, brand or company '
            f'name. ')


def photo_guidance(photos=0, document=False, cover=False):
    """How many photos this part uses and how to name them for the stock search.

    A document (a change asking a PDF for pictures) has one photo layout,
    `image`, where a deck has two. `cover`: this part holds a new deck's title
    slide, whose photo subject is the deck's own subject — the photos any of
    its slides may fall back on (photos.topic_query); None where the deck's
    title slide takes none (a holiday's).
    """
    if document:
        return (f'Use the image layout on {photos} section{"s" if photos != 1 else ""} in this part, on '
                f'pages a picture supports. ' + _naming(True)
                if photos else 'Do not use the image layout, and leave image_query empty. ')
    if not photos:
        return 'Do not use image_split, image_text or image_full, and leave image_query empty. '
    title = ('Section 1, the title slide, is one of them: its image_query names the subject of the whole deck. '
             if cover else 'The title slide has none. ' if cover is None else
             'The cover counts when it has an image_query. ')
    return (f'Use {photos} photo layout{"s" if photos != 1 else ""} in this part, spread through it: image_split '
            f'or image_text on slides a picture supports, image_full at most once in the deck. {title}'
            f'Use fewer only if the description asks for fewer or no photos. ' + _naming())


def deck_photos(count, cap, asked=0):
    """How many photo layouts a deck of `count` slides is asked for.

    As many as the description names ("har bir slaydda rasm" names every
    slide), else the cover and about two content slides in three. It was one
    slide in three, the cover among them: customers found most of their slides
    without a picture. Never more than `cap`, which is no plan's limit but the
    photos being on at all (domain._image_cap).
    """
    if not cap or not count:
        return 0
    if asked:
        return min(cap, asked)
    content = count - 1 - (1 if count > 2 else 0)
    return min(cap, (1 if count >= 2 else 0) + max(1, round(content * 2 / 3)))


def share(total, count, first, sections):
    """This part's share of a deck's `total` photos: the part's slides `first` to `first + sections` of `count`."""
    if not count:
        return 0
    return max(0, round(total * (first + sections) / count) - round(total * first / count))


def added_photo_guidance(added=0, every=False, document=False):
    """The pictures a change adds in this part, on top of the ones it keeps.

    Told a total ("use 2 photo layouts in this part"), a part that already had
    two kept them and added none, and a part with a smaller share than it had
    was told to use no photo layouts at all, and dropped the ones it had.
    `every` is a picture on every page or slide of the part that has none.
    """
    unit, how = ('page', 'the image layout') if document else ('slide', 'image_split, image_text or image_full')
    if not (added or every):
        return f'Add no picture in this part, and keep every picture these {unit}s already have. '
    if every:
        lead = (f'Give a picture to every {unit} of this part that has none ({how})'
                + ('' if document else ', the cover aside') + '; ')
    else:
        lead = (f'Add a picture to {added} more {unit}{"s" if added != 1 else ""} of this part that '
                f'{"have" if added != 1 else "has"} none ({how}), on {unit}s a picture supports; ')
    return lead + f'keep every picture these {unit}s already have. ' + _naming(document)


def guide(photos=0, cover=False):
    """Compatibility combined guide; provider prefixes keep its stable part first."""
    return reference(bool(photos)) + photo_guidance(photos, cover=cover)
