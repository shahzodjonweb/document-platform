"""How good the essay check is, measured against teachers: the numbers `ielts_bench` reports (plan §5.6).

Pure arithmetic, so it is tested without a model. Pass bars, before the
section is shown to everyone:
- writing: the overall band within ±0.5 of the teacher's on at least 80 % of
  essays; criterion mean absolute error at most 0.6; five reruns of one essay
  spread at most 0.5; under 3 % of quoted issues dropped;
- handwriting: word error rate at most 5 % on legible pages.
"""
import re
from decimal import Decimal

from .features import CRITERIA

WITHIN, MAE, SPREAD, DROPS, WER = 0.80, 0.6, 0.5, 0.03, 0.05
TOKEN = re.compile(r"\[\?\]|[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*|[^\sA-Za-z0-9]")


def tokens(text):
    """Words and punctuation marks, quote marks made one kind: what the word error rate compares."""
    return TOKEN.findall(str(text or '').replace('’', "'").replace('‘', "'"))


def word_error_rate(truth, read):
    """(substitutions + deletions + insertions) / words of the truth, by edit distance over tokens."""
    truth, read = tokens(truth), tokens(read)
    if not truth:
        return 0.0 if not read else 1.0
    previous = list(range(len(read) + 1))
    for i, word in enumerate(truth, 1):
        current = [i] + [0] * len(read)
        for j, other in enumerate(read, 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (word != other))
        previous = current
    return previous[-1] / len(truth)


def writing_summary(rows, reruns=()):
    """The pass/fail summary of scored essays. `rows`: {'teacher': {...}, 'model': {...}, 'kept', 'dropped'}."""
    scored = [row for row in rows if row.get('model')]
    if not scored:
        return {'essays': 0, 'passed': False}
    within = sum(abs(Decimal(str(row['model']['overall'])) - Decimal(str(row['teacher']['overall']))) <= Decimal('0.5')
                 for row in scored) / len(scored)
    errors = {key: [abs(row['model'][key] - row['teacher'][key]) for row in scored if row['teacher'].get(key) is not None]
              for key in CRITERIA}
    mae = {key: (sum(values) / len(values) if values else None) for key, values in errors.items()}
    every = [value for values in errors.values() for value in values]
    overall_mae = sum(every) / len(every) if every else None
    kept, dropped = sum(row.get('kept', 0) for row in scored), sum(row.get('dropped', 0) for row in scored)
    drops = dropped / (kept + dropped) if kept + dropped else 0.0
    spread = (float(max(reruns)) - float(min(reruns))) if len(reruns) > 1 else None
    bias = sum(float(row['model']['overall']) - float(row['teacher']['overall']) for row in scored) / len(scored)
    checks = {'within_half_band': within >= WITHIN, 'criterion_mae': overall_mae is not None and overall_mae <= MAE,
              'quote_drops': drops < DROPS, 'rerun_spread': spread is None or spread <= SPREAD}
    return {'essays': len(scored), 'failed': len(rows) - len(scored), 'within_half_band': round(within, 3),
            'criterion_mae': {key: round(value, 3) if value is not None else None for key, value in mae.items()},
            'mean_criterion_mae': round(overall_mae, 3) if overall_mae is not None else None,
            'bias': round(bias, 3), 'quote_drop_rate': round(drops, 4), 'rerun_spread': spread,
            'checks': checks, 'passed': all(checks.values()) and len(scored) == len(rows)}


def handwriting_summary(rows):
    """Word error rate over legible pages: `rows` {'wer', 'unreadable', 'legible'}."""
    legible = [row for row in rows if row.get('legible', True) and row.get('wer') is not None]
    rate = sum(row['wer'] for row in legible) / len(legible) if legible else None
    return {'pages': len(rows), 'legible': len(legible), 'word_error_rate': round(rate, 4) if rate is not None else None,
            'unreadable_marks': sum(row.get('unreadable', 0) for row in rows),
            'passed': rate is not None and rate <= WER and len(legible) == len([row for row in rows if row.get('legible', True)])}
