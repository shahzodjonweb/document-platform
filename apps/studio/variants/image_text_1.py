"""Image text variants: a picture beside a paragraph — on the left, across the top, inset, as a narrow strip."""
from . import variant
from .kit import (FOOT, LEFT, PROSE_SIZE, RIGHT, RULE, TOP, WIDTH, eyebrow, headline, prose, prose_texts, rect,
                  rule)

TOP_EDGE = 0.62
WORDS = 70       # the classic drawer's word limit for the paragraph beside a picture
SIZE = PROSE_SIZE - 1


def _top(ctx, section, x, width, *, size=30):
    """Eyebrow, heading and rule over a column at `x`, as the classic top. Returns where the text starts."""
    eyebrow(ctx, (x, TOP_EDGE, min(width, 3.2), 0.3))
    headline(ctx, section, (x, 1.0, width, 1.25), size=size, lines=2)
    rule(ctx, (x, 2.38, 1.1, RULE))
    return TOP


# ---------------------------------------------------------------- 1. picture on the left


LEFT_PHOTO = (0.18, 0.0, 6.0, 6.55)


@variant('image_text', 'photo_left', photo=LEFT_PHOTO)
def photo_left(ctx, section, lines):
    """The picture bleeding off the left edge; heading and paragraph beside it."""
    x = LEFT_PHOTO[0] + LEFT_PHOTO[2] + 0.5
    width = RIGHT - x
    top = _top(ctx, section, x, width)
    prose(ctx, (x, top, width, FOOT - top - 0.1), prose_texts(section, WORDS), size=SIZE, words=WORDS)


# ---------------------------------------------------------------- 2. picture across the top


BANNER = (LEFT, TOP_EDGE, WIDTH, 2.35)


@variant('image_text', 'banner', photo=BANNER)
def banner(ctx, section, lines):
    """A wide picture across the top; under it the heading on the left and the paragraph beside it."""
    y = BANNER[1] + BANNER[3] + 0.35
    side = 3.7
    rule(ctx, (LEFT, y, 0.9, RULE))
    headline(ctx, section, (LEFT, y + 0.18, side, FOOT - y - 0.3), size=28, lines=4, anchor='top')
    x = LEFT + side + 0.5
    prose(ctx, (x, y, RIGHT - x, FOOT - y - 0.08), prose_texts(section, WORDS), size=SIZE - 1, words=WORDS)


# ---------------------------------------------------------------- 3. picture inset in a frame


INSET = (7.35, 0.95, RIGHT - 7.35 - 0.24, 5.2)


@variant('image_text', 'inset', photo=INSET)
def inset(ctx, section, lines):
    """The picture inset at the right with an accent block offset behind its corner; text at the left."""
    x, y, w, h = INSET
    # Only the block's edges that show beside the picture, so it reads as lying behind it.
    shift = 0.24
    rect(ctx, (x + w, y + h - 1.0 + shift, shift, 1.0), 'accent')
    rect(ctx, (x + w - 1.2 + shift, y + h, 1.2, shift), 'accent')
    width = x - LEFT - 0.55
    top = _top(ctx, section, LEFT, width)
    prose(ctx, (LEFT, top, width, FOOT - top - 0.1), prose_texts(section, WORDS), size=SIZE, words=WORDS)


# ---------------------------------------------------------------- 4. a narrow strip


STRIP = (LEFT, TOP_EDGE, 2.7, FOOT - TOP_EDGE)


@variant('image_text', 'strip', photo=STRIP)
def strip(ctx, section, lines):
    """A tall narrow strip of the picture at the left, the text in a reading column beside it."""
    x = STRIP[0] + STRIP[2] + 0.6
    width = min(RIGHT - x, 8.0)
    top = _top(ctx, section, x, width)
    prose(ctx, (x, top, width, FOOT - top - 0.1), prose_texts(section, WORDS), size=SIZE, words=WORDS)
