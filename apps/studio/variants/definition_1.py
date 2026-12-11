"""Definition variants: a term and what it means — on a band, beside it, on a card, run in with its meaning."""
from . import variant
from .kit import (FOOT, LEFT, RIGHT, WIDTH, block, body_text, header, header_center, header_compact, height,
                  inks, items_of, line, readable, rect, rounded, strong, text)

TERM, MEANING, NOTE = 6, 36, 30     # the classic drawer's word limits
SLACK = 0.1


def _fields(section):
    term = items_of(section)[0]
    return term['label'], term['text'], body_text(section)


def _tall(ctx, value, width, size, *, heading=False, bold=False, spacing=1.2):
    return height(ctx, ' '.join(str(value).split()), width, size, heading=heading, bold=bold, spacing=spacing) + SLACK


# ---------------------------------------------------------------- 1. the term on a band


@variant('definition', 'band')
def band(ctx, section, lines):
    """The term large on a strong band across the slide, its meaning under it and the note after it, quieter."""
    term, meaning, note = _fields(section)
    top = header_compact(ctx, section)
    panel = inks(strong(ctx))
    rect(ctx, (LEFT, top, WIDTH, 1.15), panel['fill'])
    text(ctx, (LEFT + 0.4, top + 0.12, WIDTH - 0.8, 0.91), term, size=40, floor=24, colour=panel['ink'],
         heading=True, bold=True, anchor='middle', words=TERM, spacing=1.05)
    y = top + 1.15 + 0.35
    # One box for both, so a meaning that runs a line longer than measured pushes the note down, never into it.
    block(ctx, (LEFT, y, WIDTH * 0.84, FOOT - y - 0.08), [
        dict(text=meaning, size=24, floor=16, spacing=1.25, words=MEANING),
        dict(text=note, size=17, floor=12, colour='muted', spacing=1.2, before=18, words=NOTE),
    ])


# ---------------------------------------------------------------- 2. the term beside its meaning


SIDE = 4.3


@variant('definition', 'term_beside')
def term_beside(ctx, section, lines):
    """The term in the heading face down a left column, a hairline, its meaning and note to the right."""
    term, meaning, note = _fields(section)
    top = header(ctx, section, width=WIDTH)
    room = FOOT - top - 0.1
    text(ctx, (LEFT, top, SIDE, room), term, size=36, floor=22, colour='accent_text', heading=True, bold=True,
         words=TERM, spacing=1.08)
    x = LEFT + SIDE + 0.55
    middle = LEFT + SIDE + 0.27
    line(ctx, (middle, top + 0.08), (middle, top + room - 0.2), readable(ctx, 'accent_soft', 'surface', 1.8))
    block(ctx, (x, top, RIGHT - x, room), [
        dict(text=meaning, size=23, floor=15, spacing=1.25, words=MEANING),
        dict(text=note, size=16, floor=12, colour='muted', spacing=1.2, before=16, words=NOTE),
    ])


# ---------------------------------------------------------------- 3. on a card


@variant('definition', 'card')
def card(ctx, section, lines):
    """Term, meaning and note centred on one card under a centred heading."""
    term, meaning, note = _fields(section)
    top = header_center(ctx, section)
    fill = inks('card')
    box = (LEFT + 1.1, top, WIDTH - 2.2, FOOT - top - 0.12)
    rounded(ctx, box, fill['fill'], radius=0.16)
    block(ctx, (box[0] + 0.5, box[1] + 0.3, box[2] - 1.0, box[3] - 0.6), [
        dict(text=term, size=38, floor=22, colour=fill['accent'], heading=True, bold=True, align='center',
             spacing=1.05, after=10, words=TERM),
        dict(text=meaning, size=22, floor=15, colour=fill['ink'], align='center', spacing=1.25, words=MEANING),
        dict(text=note, size=16, floor=12, colour=fill['muted'], align='center', spacing=1.2, before=14,
             words=NOTE),
    ], anchor='middle')


# ---------------------------------------------------------------- 4. run in, the note on a soft panel


@variant('definition', 'run_in')
def run_in(ctx, section, lines):
    """The term over its meaning at the top, the note on a soft panel along the foot."""
    term, meaning, note = _fields(section)
    top = header(ctx, section, width=WIDTH)
    soft = inks('accent_soft')
    width = WIDTH * 0.86
    panel = min(1.25, _tall(ctx, note, width - 0.7, 17) + 0.4) if note else 0
    room = FOOT - top - 0.1 - (panel + 0.25 if note else 0)
    y = FOOT
    if note:
        # Under the meaning where it ends, not at the foot with the slide's empty half above it; the term and
        # meaning's box ends above it.
        said = (_tall(ctx, term, width, 34, heading=True, bold=True, spacing=1.05) + 8 / 72
                + _tall(ctx, meaning, width, 24, spacing=1.25))
        y = min(top + said + 0.3, FOOT - 0.1 - panel)
        room = y - 0.15 - top
    block(ctx, (LEFT, top, width, room), [
        dict(text=term, size=34, floor=22, colour='accent_text', heading=True, bold=True, spacing=1.05, after=8,
             words=TERM),
        dict(text=meaning, size=24, floor=16, spacing=1.25, words=MEANING),
    ])
    if note:
        rounded(ctx, (LEFT, y, width, panel), soft['fill'], radius=0.12)
        text(ctx, (LEFT + 0.35, y + 0.2, width - 0.7, panel - 0.4), note, size=17, floor=12, colour=soft['ink'],
             anchor='middle', words=NOTE, spacing=1.2)
