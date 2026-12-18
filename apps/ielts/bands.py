"""Band arithmetic, done in code and never asked of the model.

Each criterion of a writing task is a whole band from 0 to 9, as examiners
give them. A band made of several is their mean rounded to the nearest half
band, with the halfway points going up: a mean of 6.25 is 6.5 and 6.75 is
7.0, as the published rule for the overall band says. Fractions are exact
(no floating point), so 6.25 is never 6.249999 and rounded the wrong way.
"""
from decimal import Decimal
from fractions import Fraction

LOWEST, HIGHEST = 0, 9


def rounded(value):
    """`value` to the nearest half band, halfway up: 6.25 → 6.5, 6.75 → 7.0, 6.125 → 6.0."""
    value = Fraction(str(value)) if not isinstance(value, Fraction) else value
    halves = (value * 2 + Fraction(1, 2)).__floor__()
    return Decimal(halves) / 2


def mean(bands):
    """The rounded mean of these bands (a task's four criteria)."""
    bands = [Fraction(str(band)) for band in bands]
    if not bands:
        raise ValueError('no bands')
    return rounded(sum(bands) / len(bands))


def paper(task1, task2):
    """A full Writing paper's band: Task 2 counts twice as much as Task 1 (Phase 3 mock tests)."""
    return rounded((Fraction(str(task1)) + 2 * Fraction(str(task2))) / 3)


def text(band):
    """A band as students write it: '6.0', '6.5'."""
    return f'{Decimal(band):.1f}'


def whole(value):
    """A criterion band from the model: a whole number 0–9, or None for anything else."""
    return value if type(value) is int and LOWEST <= value <= HIGHEST else None
