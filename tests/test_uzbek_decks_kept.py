"""Seven decks customers asked for, kept as today's prompts make them (tests/fixtures/uzbek_decks).

Each file holds a request and two decks the real model made of it: `before`, as the version before the planned and
reviewed decks wrote it (December 2026), and `kept`, as this one does. The requests are the customers' topics with
invented names. The checks must go on telling the two apart, and whatever the code does to a finished deck must leave a
good one as it is. New decks are held against the kept ones by scripts/bench_uzbek_decks.py, which costs money.
"""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from apps.studio import deck_checks, deck_review, quality, research, strategies
from apps.studio.domain import pack
from apps.studio.scripts import violations
from tests.test_deck_checks import TEA, deck, slide
from tests.test_uzbek_deck import new_deck

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/bench_uzbek_decks.py'
spec = importlib.util.spec_from_file_location('docmaster_bench_uzbek_decks', SCRIPT)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
CASES = bench.cases()
TOPICS = ['boburnoma', 'bozor', 'eshitish', 'keys', 'kushon', 'ozodlik', 'was_were']


def averages(which):
    return bench.averages(bench.counted(case[which], case) for case in CASES.values())


def test_the_numbers_of_a_deck_tell_a_good_one_from_a_generic_one():
    generic = deck(TEA[0], *(slide(f's{n}', 'Muhim jihatlar',
                                   'Sababi: bu jarayon muhim ahamiyatga ega hisoblanadi.\nNatijasi: savdo rivojlanadi.\n'
                                   'Misol: bozor kengayadi.', 'Muhim jihatlar haqida: savdo rivojlanadi, bozor kengayadi.')
                             for n in range(4)))
    good, bad = bench.measure(deck(*TEA)), bench.measure(generic)
    assert good['slides'] == 3 and good['labels'] == good['restated'] == good['repeats'] == 0
    assert bad['labels'] == 1 and bad['echoed'] > good['echoed'] and bad['stock'] > good['stock']
    # Interest that is worked out is no set phrase.
    assert bench.measure(deck(TEA[0], slide('s', '', 'Foiz qolgan qarzga hisoblanadi.'), TEA[1]))['stock'] == 0
    assert bench.measure({'sections': []}) == {}
    assert deck_checks.summary(generic).keys() >= {'heading', 'labels', 'echoed'}


def test_the_seven_topics_are_there():
    assert list(CASES) == TOPICS
    for case in CASES.values():
        assert case['prompt'] and case['field'] and len(case['kept']['sections']) == case['pages']
        assert strategies.known(case['brief'])['subject'] == case['brief']['subject']


def test_the_checks_tell_a_deck_of_before_from_one_of_now():
    """The faults the owner's seven customers got, counted: labels on every third line, headlines said twice, thin notes."""
    before, kept = averages('before'), averages('kept')
    assert before['labels'] > 0.2 and kept['labels'] < 0.02
    assert before['faults'] > 2 * kept['faults'], (before['faults'], kept['faults'])
    assert before['restated'] > kept['restated'] and before['repeats'] > kept['repeats']
    assert kept['words'] > before['words'] + 5 and kept['note_words'] > before['note_words'] + 15
    assert bench.worse(before, kept) and not bench.worse(kept, kept) and not bench.worse(kept, before)


@pytest.mark.parametrize('name', TOPICS)
def test_a_finished_deck_is_set_as_it_stands(name):
    """One apostrophe, one kind of quotation marks, a name spelled one way, prose in paragraphs: done once, nothing is
    left to do, so none of those rules takes a good text apart."""
    case = CASES[name]
    content = json.loads(json.dumps(case['kept']))
    data, brief = new_deck(case['pages'], prompt=case['prompt']), strategies.known(case['brief'])
    slides = deck_review.reviewed(data, content)
    after = deck_review._set(data, content, brief, slides, deck_review._ends(data, content, brief, slides))
    assert after['sections'] == case['kept']['sections']


@pytest.mark.parametrize('name', TOPICS)
def test_a_kept_deck_is_uzbek_in_latin_letters_with_nothing_to_repair(name):
    case = CASES[name]
    content = {'questions': [], 'citations': [], **case['kept']}
    assert not violations(content, 'uz')
    for section in content['sections']:
        text = '\n'.join([section.get('heading') or '', *deck_checks.shown(section), section.get('notes') or ''])
        assert not deck_checks.foreign(text), section['id']
    assert not quality.check(content, locale='uz', fmt='pptx', prompt=case['prompt']).to_repair()


@pytest.mark.parametrize('name', TOPICS)
def test_the_errors_planted_for_the_fact_check_stand_in_its_deck(name):
    text = json.dumps(CASES[name]['kept'], ensure_ascii=False)
    assert CASES[name]['planted'] and research.kept(CASES[name]) == CASES[name]['research']
    for true, false in CASES[name]['planted']:
        assert text.count(true) == 1 and false not in text


@pytest.mark.django_db
@pytest.mark.parametrize('name', ['bozor', 'eshitish', 'keys'])
def test_the_script_shows_the_fact_check_every_slide_its_errors_and_what_was_looked_up(name, monkeypatch, tmp_path):
    """The one slide of a case was taken for a title page and never read (24 December 2026)."""
    case, asked = CASES[name], []
    draft = SimpleNamespace(encrypted_data=pack(new_deck(case['pages'], prompt=case['prompt'])))
    monkeypatch.setattr(bench, 'ordered', lambda *_: (None, draft))

    def facts(_config, data, deck, brief, ids, _theirs, **_):
        assert data['research'] == case['research'] and brief['subject'] == case['brief']['subject']
        asked.extend(ids)
        return [{'slide': section['id'], 'sentence': json.dumps(section, ensure_ascii=False)}
                for section in deck['sections'] if section['id'] in ids and any(false in json.dumps(section, ensure_ascii=False)
                                                                                for _, false in case['planted'])]
    monkeypatch.setattr(deck_review, '_facts', facts)
    bench.checked(name, case, tmp_path, 'gpt-test')
    slides, told = [section['id'] for section in case['kept']['sections']], json.loads((tmp_path / 'facts.json').read_text())
    assert asked == (slides[1:] or slides)
    assert told == {'planted': len(case['planted']), 'found': [false for _, false in case['planted']], 'others': []}


def test_a_judge_is_shown_neither_a_title_page_nor_which_deck_is_new():
    said = bench.spoken(CASES['kushon']['kept'])
    assert said.startswith('## 2. ') and 'Karimov' not in said and 'Notes: ' in said
    assert 'kept' not in bench.RUBRIC and 'new deck' not in bench.RUBRIC
