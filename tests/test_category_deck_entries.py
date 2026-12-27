"""What the ten deck entries tell the model, and the cues that pick a deck's path.

A deck has no derive step (derive.py is for papers), and the facts guard
blanks any figure on a slide that the brief does not hold. So a slot text
that asks the model to work out a change or a completion percentage gives a
customer who wrote plan and actual figures blanks on the main slides of the
report. These tests read what reaches the model, the category block and each
slot's holds (prompting.block and prompting.rows), and fail on such an
instruction, on a percent example no brief of the entry holds, and on the
research notes that cost tokens on every call and name things that do not
exist. People and organisations in the messages are invented.
"""
import re

from apps.studio.categories import catalogue, prompting, sample, skeleton
from apps.studio.categories.catalogue import LOCALES

DECKS = ('slides.mavzu', 'slides.himoya', 'slides.dars', 'slides.tadbir.tarbiyaviy_soat', 'slides.tadbir.bayram',
         'slides.tadbir.ota_onalar', 'slides.tadbir.pedkengash', 'slides.pitch', 'slides.hisobot', 'slides.kompaniya')
PERCENT = re.compile(r'\d+(?:[.,]\d+)?\s?%')
# Instructions to work a figure out, as the reviewed hisobot slots had them: a label of "name · percent", a
# completion stated as a percentage with its verb, and the research's derivation grammar by name.
DERIVING = re.compile(r'derived_figures|\bspec\.|\w · [↓↑]?\s?\d+(?:[.,]\d+)?\s?%|\d+(?:[.,]\d+)?\s?% bajarildi'
                      r'|percentage follows|draws the percentage|reja \d[\d ]*\w*: \d', re.IGNORECASE)
# Research notes: mock-ups, measurements, scripts, design documents and their section names, which the model
# cannot see and which say nothing about what to write.
NOTES = re.compile(r'\bmock\b|\.png\b|\.py\b|\bwork/|design document|\bmeasured\b|number_scaling|slot_item_rules'
                   r'|launch contract|not mocked|rule is removed|validator|shared with slides\.|\bVEON\b'
                   r'|<[^>]*sarlavha', re.IGNORECASE)


def entries():
    """The deck entries, each followed by its own Uzbek version where its file has one."""
    for entry_id in DECKS:
        yield from dict.fromkeys([catalogue.get(entry_id), catalogue.get(entry_id, 'uz')])


def model_texts(entry):
    """Every text of `entry` the model can be sent: the category block, and each slide slot's holds and notes."""
    texts = prompting.block(entry).split('\n')
    for part in entry.raw['parts']:
        if part['kind'] == 'slide' and not part.get('retired'):
            texts += [part.get('write') or '', part.get('notes') or '']
    return [text for text in texts if text]


def rows_sent(entry):
    """The holds of every row prompting.rows makes for the entry's samples at their longest, in each language."""
    for case in sample.CASES:
        given = sample.load(entry.id, case)
        for locale in LOCALES:
            data, content = sample.draft(entry, given, locale, entry.length['max'])
            data['content'] = content
            yield from (row['holds'] for row in prompting.rows(data, content['sections']))


def test_no_text_the_model_reads_asks_it_to_work_a_figure_out():
    for entry in entries():
        for text in [*model_texts(entry), *rows_sent(entry)]:
            assert not DERIVING.search(text), (entry.id, entry.locale, DERIVING.search(text).group(0), text)


def test_a_percent_example_the_model_reads_is_one_a_brief_of_the_entry_holds():
    # An example is copied: a percentage no customer of the entry wrote teaches the model to make one, which the
    # facts guard then blanks.
    for entry in entries():
        briefs = ' '.join(example[locale] for example in entry.raw['bot']['examples'] for locale in LOCALES)
        written = {figure.replace(' ', '') for figure in PERCENT.findall(briefs)}
        for text in model_texts(entry):
            for figure in PERCENT.findall(text):
                assert figure.replace(' ', '') in written, (entry.id, entry.locale, figure, text)


def test_no_research_note_reaches_the_model():
    for entry in entries():
        for text in [*model_texts(entry), *rows_sent(entry)]:
            assert not NOTES.search(text), (entry.id, entry.locale, NOTES.search(text).group(0), text)


def test_no_text_for_an_uzbek_thesis_names_a_task_by_its_number():
    """An example is copied: “Ikkinchi vazifa bo‘yicha ...” opened the notes of a result slide whichever task it answered, since
    the call that writes the slide does not see the one that lists the tasks."""
    numbered = re.compile(r'(?<!\w)(?:birinchi|ikkinchi|uchinchi|to‘rtinchi|beshinchi|\d+-)\s*vazifa', re.IGNORECASE)
    entry = catalogue.get('slides.himoya', 'uz')
    assert entry.locale == 'uz'
    for text in model_texts(entry):
        assert not numbered.search(text), text


def test_an_uzbek_thesis_slide_headed_with_methods_tells_the_student_none_were_named():
    """Headed “Obyekt, predmet va metodlar”, it had neither a line nor a word on methods when the message named none."""
    entry = catalogue.get('slides.himoya', 'uz')
    assert '“[To‘ldiring: ishingizda qo‘llangan metodlarni ' in entry.part('obyekt_predmet_metodlar')['write']
    # From 13 slides on methods have a slide of their own.
    assert 'To‘ldiring' not in entry.part('obyekt_predmet')['write']


def test_a_report_s_figures_of_different_units_may_share_a_slide():
    """Told that mixed units never share a slide, the writer showed the takings alone and left the exports, the staff and the
    new machines of the customer's message out of the whole deck: in 9 of 20 reports, 6 of 10 Uzbek and 3 of 10 Russian ones,
    and in none of 30 once only a chart keeps to one unit (25 December 2026)."""
    rules = [rule['text'] for rule in catalogue.get('slides.hisobot').raw['rules']]
    assert any('mixed units never share a chart' in rule for rule in rules)
    assert any('mixed units are stats or a table' in rule for rule in rules)
    assert not any('units never share a slide' in rule for rule in rules)


def test_a_report_on_plan_and_actual_is_told_to_show_the_figures_as_written():
    entry = catalogue.get('slides.hisobot')
    for slot in ('natijalar', 'reja_natija'):
        write = entry.part(slot)['write']
        assert 'only when the customer wrote it' in write and '%' not in write, slot


def held(entry_id, message):
    """The cues of a message as a draft's brief reads it (skeleton.brief ends the message with a new line)."""
    return skeleton.cues(catalogue.get(entry_id), skeleton.brief({'prompt': message}), has_files=False)


def test_a_company_profile_keeps_its_path_for_values_and_a_training_programme():
    for message in ('Namuna Ta’lim MChJ haqida taqdimot: ta’lim dasturi, qadriyatlarimiz, mijozlarimiz.',
                    'Презентация компании «Намуна»: наши ценности, программа обучения, клиенты.',
                    'A company presentation of Namuna Training: our values, the training programme, our approach.'):
        assert held('slides.kompaniya', message) == frozenset(), message


def test_a_product_deck_and_prices_are_still_found():
    for message in ('Namuna mobil dasturi taqdimoti, narxlari bilan.',
                    'Презентация нашего программного обеспечения, цены по тарифам.',
                    'A deck for our app, with pricing.',
                    'Prices are in the attachment; the deck is about our app'):
        assert held('slides.kompaniya', message) == {'mahsulot', 'narx'}, message
