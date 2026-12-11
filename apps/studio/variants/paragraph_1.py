"""Paragraph variants: prose set to be read — a centred column, a heading beside it, a panel, a lead, two columns."""
from . import variant
from .kit import (FOOT, LEFT, PROSE_SIZE, RIGHT, WIDTH, header, header_center, header_compact, header_side,
                  inks, line, paragraphs, prose, prose_height, prose_size, prose_texts, readable, rounded)

WORDS = 90       # a paragraph's word limit, the classic drawer's
PAD = 0.38       # a panel's inner margin
SLACK = 0.12     # what a fitted box needs beyond its lines


def _two(section, lines):
    return len(paragraphs(section)) == 2


# ---------------------------------------------------------------- 1. a centred reading column


COLUMN = 8.3


@variant('paragraph', 'reading_column')
def reading_column(ctx, section, lines):
    """The heading centred over a column of reading width, the paragraphs set left in it."""
    top = header_center(ctx, section)
    x = LEFT + (WIDTH - COLUMN) / 2
    prose(ctx, (x, top, COLUMN, FOOT - top - 0.1), prose_texts(section, WORDS))


# ---------------------------------------------------------------- 2. heading beside the text


@variant('paragraph', 'side_heading')
def side_heading(ctx, section, lines):
    """The heading in a column down the left, the paragraphs beside it from the same line."""
    x = header_side(ctx, section, width=3.5)
    prose(ctx, (x, 1.25, RIGHT - x, FOOT - 1.25 - 0.1), prose_texts(section, WORDS))


# ---------------------------------------------------------------- 3. on a panel


@variant('paragraph', 'panel')
def panel(ctx, section, lines):
    """The paragraphs on a soft panel as tall as they are, under the classic top."""
    top = header(ctx, section, width=WIDTH)
    fill = inks('card')
    texts = prose_texts(section, WORDS)
    width = WIDTH * 0.82 - 2 * PAD
    room = FOOT - top - 0.1 - 2 * PAD
    size = prose_size(ctx, texts, width, room)
    tall = min(room, prose_height(ctx, texts, width, size) + SLACK)
    rounded(ctx, (LEFT, top, width + 2 * PAD, tall + 2 * PAD), fill['fill'], radius=0.14)
    prose(ctx, (LEFT + PAD, top + PAD, width, tall), texts, size=size, colour=fill['ink'])


# ---------------------------------------------------------------- 4. a lead and the rest


@variant('paragraph', 'lead', accepts=lambda section, lines: len(paragraphs(section)) >= 2)
def lead(ctx, section, lines):
    """The first paragraph set larger in the heading face, the others beneath it at reading size.

    A lead that would come down to near the others' size is no lead: the slide is marked squeezed and passed over.
    """
    top = header_compact(ctx, section)
    first, *rest = prose_texts(section, WORDS)
    width = WIDTH * 0.8
    room = FOOT - top - 0.1

    def need(big, size):
        return prose_height(ctx, [first], width, big, heading=True) + 0.25 + prose_height(ctx, rest, width, size)
    # The largest lead over the largest rest, the lead always 4 pt above it.
    big, size = next(((big, size) for size in range(PROSE_SIZE - 2, PROSE_SIZE - 5, -1)
                      for big in range(26, size + 3, -1) if need(big, size) <= room), (PROSE_SIZE - 1, PROSE_SIZE - 5))
    if need(big, size) > room:
        ctx.squeezed = True
    above = min(room * 0.6, prose_height(ctx, [first], width, big, heading=True) + SLACK)
    prose(ctx, (LEFT, top, width, above), [first], size=big, heading=True)
    prose(ctx, (LEFT, top + above + 0.2, width, room - above - 0.2), rest, size=size)


# ---------------------------------------------------------------- 5. two columns


@variant('paragraph', 'two_columns', accepts=_two)
def two_columns(ctx, section, lines):
    """Two paragraphs side by side at one size, a hairline between them."""
    top = header(ctx, section, width=WIDTH)
    texts = prose_texts(section, WORDS)
    gutter = 0.8
    width = (WIDTH - gutter) / 2
    room = FOOT - top - 0.1
    size = min(prose_size(ctx, [value], width, room) for value in texts)
    tall = max(prose_height(ctx, [value], width, size) for value in texts) + SLACK
    middle = LEFT + width + gutter / 2
    line(ctx, (middle, top + 0.05), (middle, top + min(room, tall) - 0.05),
         readable(ctx, 'accent_soft', 'surface', 1.8), width=1.0)
    for k, value in enumerate(texts):
        prose(ctx, (LEFT + k * (width + gutter), top, width, room), [value], size=size)
