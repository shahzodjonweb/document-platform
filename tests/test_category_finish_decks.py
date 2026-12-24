"""The finish of a category deck: dressed, grounded, guarded, its cover and sources held to the customer, its pins.

Architecture 3.6, 4 and 7. The decks are made as a job makes them, with the
fixtures standing in for the model (tests/fixtures/categories/deck_*.json,
read by the deck sample tool's own `draft`). Every person, organisation and
figure in them is invented.
"""
import copy
import dataclasses
import json
from pathlib import Path

import pytest

from apps.studio import title_lines, uzbek
from apps.studio.categories import catalogue, facts, finish, sample, skeleton
from apps.studio.categories.catalogue import build, read
from apps.studio.scripts import violations

FIXTURES = Path(__file__).parent / 'fixtures' / 'categories'
HIMOYA = 'slides.himoya'


def fixture(case):
    return json.loads((FIXTURES / f'deck_himoya_{case}.json').read_text(encoding='utf-8'))


def made(case, locale='uz', length=10):
    """(data, content) of a new himoya deck as the job has it after title_lines.apply, before the finish."""
    data, content = sample.draft(catalogue.get(HIMOYA), fixture(case), locale, length)
    return data, title_lines.apply(data, content)


def section(content, slot_id, data, instance=1):
    """The slide of `content` that is the `instance`-th of slot `slot_id` in `data`'s deck."""
    uses = skeleton.parts(catalogue.get(HIMOYA), len(data['content']['sections']), skeleton.cues_of(data))
    wanted = next(use.section_id for use in uses if use.part['id'] == slot_id and use.instance == instance)
    return next(item for item in content['sections'] if item['id'] == wanted)


def lines(text):
    return [line for line in text.split('\n') if line.strip()]


def with_sources_slot(monkeypatch):
    """The catalogue with a sources slide on himoya, as the mavzu deck has one: only under cue:sources."""
    entries, templates, index = read()
    # Read alike in every language, as an entry without a version of its own is.
    entries[HIMOYA].pop('languages')
    slides = entries[HIMOYA]['parts']
    closing = next(part for part in slides if part['id'] == 'rahmat')
    slides.insert(slides.index(closing), {
        'id': 'manbalar', 'kind': 'slide', 'heading': {'uz': 'Manbalar', 'ru': 'Источники', 'en': 'Sources'},
        'heading_mode': 'fixed', 'need': 'usual', 'layouts': ['bullets'], 'pins': ['bullets.classic'],
        'source': 'customer', 'write': 'One row per source the customer gave.', 'when': 'cue:sources', 'from': 5})
    built = build(entries, templates, index)
    monkeypatch.setattr(catalogue, '_catalogue', lambda: built)
    return built.entries[HIMOYA]


# ---------------------------------------------------------------- what is not a category deck


def test_a_paper_gets_no_deck_pins():
    # A paper's finish is its own (tests/test_category_finish_pdf.py); it never takes a deck's pins.
    data = {'options': {'category': 'pdf.xat.ariza', 'length': 1}, 'output_locale': 'uz', 'output_format': 'pdf',
            'content': {'sections': [{'id': 'request'}]}}
    assert finish.pins(data, {'title': 'Ariza', 'sections': [{'id': 'request', 'body': 'Matn.'}]}) == {}


@pytest.mark.parametrize('options', [{}])
def test_a_draft_without_a_deck_category_is_left_as_it_is(options):
    data = {'options': options, 'prompt': 'Toshkent haqida 2026-yil', 'output_locale': 'uz',
            'output_format': 'pptx', 'content': {'sections': [{'id': 's1'}]}}
    content = {'title': 'Toshkent', 'sections': [{'id': 's1', 'heading': 'Toshkent — 2026', 'body': '1990-yil'}]}
    kept = copy.deepcopy(content)
    assert finish.apply(data, content) == (content, [])
    assert finish.apply(data, content)[0] is content
    assert content == kept
    assert finish.pins(data, content) == {}
    assert finish.exempt(data) == set()


def test_an_unknown_category_never_raises_here():
    data = {'options': {'category': 'slides.gone'}, 'output_locale': 'uz', 'content': {'sections': []}}
    content = {'title': 'x', 'sections': []}
    assert finish.apply(data, content) == (content, [])
    assert finish.pins(data, content) == {} and finish.exempt(data) == set()


# ---------------------------------------------------------------- the customer's own figures


@pytest.mark.parametrize('locale', ['uz', 'ru', 'en'])
@pytest.mark.parametrize('length', [3, 6, 10, 15])
def test_a_deck_made_of_the_customers_own_figures_loses_nothing(locale, length):
    data, content = made('figures', locale, length)
    before = copy.deepcopy(content)
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    assert (warnings, codes) == ([], [])
    assert content == before, 'the content handed in is never changed'
    assert len(finished['sections']) == length
    cover = lines(finished['sections'][0]['body'])
    assert len(cover) == 5 and cover == lines(before['sections'][0]['body']), 'every line the customer gave stays'
    if length >= 6:
        figures = section(finished, 'natija', data)
        assert [item['value'] for item in figures['items']] == ['28 %', '14 %']
        assert '11' in finished['sections'][-2]['body'] or '11' in section(finished, 'xulosa', data)['body']
    assert not violations(finished, locale)


def test_the_cover_keeps_the_dictated_lines_as_title_lines_placed_them():
    data, content = made('figures', 'ru')
    finished, _ = finish.apply(data, content, file_names=[])
    assert 'Выполнил: Юсупов Джасур, группа 412' in lines(finished['sections'][0]['body'])
    assert 'Ташкент — 2026' in lines(finished['sections'][0]['body'])


# ---------------------------------------------------------------- what the model added


@pytest.mark.parametrize('locale', ['uz', 'ru', 'en'])
def test_a_topic_only_deck_keeps_its_honest_forms_and_loses_what_the_model_made_up(locale):
    data, content = made('topic_only', locale)
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    assert warnings == [finish.FACTS_BLANKED]
    assert {'cover:line', 'ground:number', 'ground:law', 'ground:quote'} <= set(codes)
    assert all(':' in code and code.split(':')[0] in ('cover', 'ground', 'source', 'finish') for code in codes)
    cover = lines(finished['sections'][0]['body'])
    # The work type is the customer's own words; the city, the year and the stand-ins for names are not.
    assert len(cover) == 1 and '2026' not in cover[0]
    assert not any('2026' in text or 'Rahbar' in text for text in cover)
    result = section(finished, 'natija', data)
    assert '35' not in result['heading'] + result['body'] and facts.BLANK in result['heading']
    assert lines(section(finished, 'natija', data, 2)['body']) == lines(section(content, 'natija', data, 2)['body'])
    conclusions = section(finished, 'xulosa', data)['body']
    assert '81' not in conclusions and len(lines(conclusions)) == 2, 'the made-up law goes, the form stays'
    relevance = section(finished, 'dolzarblik', data)
    assert facts.BLANK in relevance['body'] and lines(relevance['body'])[0] == \
        lines(section(content, 'dolzarblik', data)['body'])[0]
    closing = lines(finished['sections'][-1]['body'])
    assert len(closing) == 1, 'a stand-in author line on the closing slide goes too'
    assert not violations(finished, locale)


def test_a_draft_slot_keeps_general_knowledge_a_customer_slot_does_not():
    data, content = made('topic_only')
    known = 'Kichik korxonalar 1991-yildan beri rivojlanmoqda'
    section(content, 'dolzarblik', data)['body'] = known
    section(content, 'natija', data, 2)['body'] = known
    finished, _ = finish.apply(data, content, file_names=[])
    assert section(finished, 'dolzarblik', data)['body'] == known
    assert section(finished, 'natija', data, 2)['body'] == known.replace('1991', facts.BLANK)


def test_a_topic_decks_draft_slide_keeps_a_works_title_and_a_customer_slot_does_not():
    titles = '«Farhod va Shirin» va «Layli va Majnun» dostonlari Xamsaga kiradi.'
    quoted = 'Navoiy aytganidek, «Ilm o‘rganish har kimning burchidir».'
    data, content, wanted = event_slide('slides.mavzu', 'topic_only', 10, 'izoh', f'{titles}\n{quoted}')
    written, codes, _ = finished_body(data, content, wanted)
    assert written.splitlines() == [titles, 'Navoiy aytganidek, ____.'] and 'ground:quote' in codes
    data, content = made('topic_only')
    section(content, 'natija', data, 2)['body'] = titles
    finished, _ = finish.apply(data, content, file_names=[])
    assert '«' not in section(finished, 'natija', data, 2)['body']


def test_the_notes_items_and_columns_of_a_customer_slot_are_grounded_too():
    data, content = made('figures')
    figures = section(content, 'natija', data)
    figures['items'].append({'label': '2024-yil', 'text': '', 'value': '21 %'})
    figures['notes'] += ' 2024-yilda 21 % edi.'
    figures['columns'] = ['Foiz, 2019-2025']
    finished, warnings = finish.apply(data, content, file_names=[])
    done = section(finished, 'natija', data)
    assert warnings == [finish.FACTS_BLANKED]
    assert done['items'][2]['value'] == f'{facts.BLANK} %' and '21' not in done['notes']
    assert '2019' not in done['columns'][0]


def translated(locale, prompt_locale='ru'):
    """(data, content) of a new himoya deck written in `locale` from a message in another language."""
    data, content = made('figures', locale)
    data['prompt'] = fixture('figures')['prompt'][prompt_locale]
    title_lines.apply(data, content)
    assert finish._translated(data)
    return data, content


def test_a_translated_deck_keeps_the_customers_people_in_their_new_spelling():
    data, content = translated('en')
    section(content, 'natija', data, 3)['body'] = 'The survey of 60 employees was run by Jasur Yusupov'
    finished, _ = finish.apply(data, content, file_names=[])
    assert section(finished, 'natija', data, 3)['body'] == 'The survey of 60 employees was run by Jasur Yusupov'


def test_a_translated_deck_blanks_a_person_the_customer_never_named_in_a_grounded_slot():
    data, content = translated('en')
    section(content, 'natija', data, 3)['body'] = 'The survey was run by Jasur Yusupov and Botir Xolmirzayev'
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    assert section(finished, 'natija', data, 3)['body'] == 'The survey was run by Jasur Yusupov and ____'
    assert 'ground:name' in codes and warnings == [finish.FACTS_BLANKED]


@pytest.mark.parametrize('locale, kept, invented', [
    ('en', ['Prepared by: Jasur Yusupov, group 412', 'Supervisor: N. Rahimova', 'Tashkent — 2026'],
     'Reviewer: Botir Xolmirzayev'),
    ('uz', ['Bajardi: Yusupov Jasur, 412-guruh', 'Ilmiy rahbar: Rahimova N.', 'Toshkent — 2026'],
     'Taqrizchi: Xolmirzayev Botir'),
], ids=['en', 'uz'])
def test_a_translated_cover_keeps_the_customers_people_and_drops_an_invented_one(locale, kept, invented):
    data, content = translated(locale)
    content['sections'][0]['body'] = '\n'.join([*kept[:2], invented, kept[2]])
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    assert lines(finished['sections'][0]['body']) == kept
    assert 'cover:line' in codes and warnings == [finish.FACTS_BLANKED]


@pytest.mark.parametrize('locale, prompt_locale, invented', [
    ('en', 'ru', 'Prepared by: Botir Xolmirzayev'),
    ('uz', 'ru', 'Bajardi: Xolmirzayev Botir'),
    ('uz', None, 'Bajardi: Xolmirzayev Botir'),
    ('en', None, 'Prepared by: Botir Xolmirzayev'),
    ('uz', None, 'Bajardi — Xolmirzayev Botir'),
    ('uz', None, 'Prepared by Botir Xolmirzayev'),
    ('uz', None, 'Xolmirzayev Botir'),
    ('en', 'ru', 'Bajardi — Xolmirzayev Botir'),
    ('en', 'ru', 'Prepared by Botir Xolmirzayev'),
    ('en', 'ru', 'Xolmirzayev Botir'),
    ('uz', 'ru', 'Xolmirzayev'),
], ids=['en-from-ru', 'uz-from-ru', 'uz-from-uz', 'en-from-en', 'dash-uz', 'by-uz', 'bare-uz', 'dash-en-from-ru',
        'by-en-from-ru', 'bare-en-from-ru', 'surname-uz-from-ru'])
def test_a_cover_of_one_invented_author_line_loses_it(locale, prompt_locale, invented):
    # A lone line is a subtitle, which checks only numbers; a labelled one says who made the work and is held as a
    # title-page line, so a model-written author never ships however short the cover is. An unlabelled one ("Bajardi —
    # …", "Prepared by …", a bare name) stays a subtitle but has its names read as guard's 'names' check reads them.
    data, content = translated(locale, prompt_locale) if prompt_locale else made('figures', locale)
    content['sections'][0]['body'] = invented
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    assert lines(finished['sections'][0]['body']) == []
    assert 'cover:line' in codes and warnings == [finish.FACTS_BLANKED]


@pytest.mark.parametrize('case, line, stays', [
    ('figures', 'Bajardi: Yusupov Jasur, 412-guruh', True),
    ('figures', 'Toshkent — 2026', True),
    ('topic_only', 'Toshkent — 2026', False),
    ('topic_only', 'Toshkent davlat iqtisodiyot universiteti', True),
], ids=['dictated', 'subtitle-year-given', 'subtitle-year-not-given', 'subtitle-general-knowledge'])
def test_a_cover_of_one_dictated_line_or_unlabelled_subtitle_is_finished_as_before(case, line, stays):
    data, content = made(case, 'uz')
    content['sections'][0]['body'] = line
    codes = []
    finished, _ = finish.apply(data, content, file_names=[], codes=codes)
    assert lines(finished['sections'][0]['body']) == ([line] if stays else [])
    assert ('cover:line' in codes) is not stays


@pytest.mark.parametrize('locale, prompt_locale, first, kept', [
    ('uz', None, 'Bajardi — Xolmirzayev Botir', 'E’tiboringiz uchun rahmat!'),
    ('en', 'ru', 'Prepared by Botir Xolmirzayev', 'Thank you for your attention!'),
], ids=['uz', 'en-from-ru'])
def test_a_closing_slide_whose_first_line_is_an_invented_author_loses_it(locale, prompt_locale, first, kept):
    data, content = translated(locale, prompt_locale) if prompt_locale else made('figures', locale)
    content['sections'][-1]['body'] = first
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    assert lines(finished['sections'][-1]['body']) == []
    assert 'cover:line' in codes and warnings == [finish.FACTS_BLANKED]
    content['sections'][-1]['body'] = kept
    finished, _ = finish.apply(data, content, file_names=[])
    assert lines(finished['sections'][-1]['body']) == [uzbek.polish_text(kept)]


@pytest.mark.parametrize('locale, lines_given', [
    ('en', ['Term paper', 'Monthly meeting', 'Grocery shop', 'Made-to-order furniture for homes and offices']),
    ('uz', ['Kurs ishi', 'Oylik yig‘ilish', 'Oziq-ovqat do‘koni']),
], ids=['en', 'uz'])
def test_a_translated_cover_keeps_unlabelled_lines_that_name_no_one(locale, lines_given):
    # Held as a person's, such a line lost its opening word and the customer was told of a blank they had no part in.
    data, content = translated(locale)
    content['sections'][0]['body'] = '\n'.join(lines_given)
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    assert lines(finished['sections'][0]['body']) == lines_given
    assert 'cover:line' not in codes


# ---------------------------------------------------------------- dressing, and a change


def test_a_new_deck_is_dressed_again_after_the_model():
    data, content = made('figures')
    for item in content['sections']:
        item['heading'] = item['heading'] or 'Model'
    section(content, 'xulosa', data)['heading'] = 'Yakun'
    section(content, 'xulosa', data)['layout'] = 'timeline'
    finished, _ = finish.apply(data, content, file_names=[])
    conclusions = section(finished, 'xulosa', data)
    assert conclusions['heading'] == catalogue.get(HIMOYA).part('xulosa')['heading']['uz']
    assert conclusions['layout'] == 'bullets'
    assert [item['id'] for item in finished['sections']] == [f's{number}' for number in range(1, 11)]


def change(data, content, request, *, selected=None):
    """The draft of a change to the deck `content` as the domain stores it: the first message beside the request, and
    the deck as it was, under another name when slides were chosen."""
    data = copy.deepcopy(data)
    data['revision'] = {'request': request, 'original_prompt': data['prompt'],
                        **({'selected_section_ids': selected, 'base_content': content} if selected else {'before': content})}
    data['prompt'] = request
    data['content'] = copy.deepcopy(content)
    return data


def test_a_change_keeps_headings_and_grounds_every_slide_it_cannot_place():
    data, content = made('figures')
    first, _ = finish.apply(data, content, file_names=[])
    data = change(data, first, 'Xulosani qisqartiring')
    revised = copy.deepcopy(first)
    section(revised, 'xulosa', data)['heading'] = 'Yakun'
    # The customer moved a slide: what stands where the relevance slide was is not believed to be a draft slot.
    section(revised, 'dolzarblik', data)['heading'] = 'Yangi slayd'
    section(revised, 'dolzarblik', data)['body'] = 'Korxona 1991-yilda ochilgan'
    section(revised, 'maqsad_vazifalar', data)['body'] += '\nKorxona 1991-yilda ochilgan'
    finished, _ = finish.apply(data, revised, file_names=[])
    assert section(finished, 'xulosa', data)['heading'] == 'Yakun', 'a change is never dressed'
    assert '1991' not in section(finished, 'dolzarblik', data)['body']
    assert '1991' in section(finished, 'maqsad_vazifalar', data)['body'], 'a draft slot still headed as one'
    assert '28 %' in section(finished, 'xulosa', data)['body'], 'the first message is still the customer’s'


# A Topic presentation's body slides (izoh, misol) carry the subject's years and names, which a change must keep.
SUBJECT = 'Amir Temur 1370-yilda Movarounnahrda hokimiyatni mustahkamladi.\nUlug‘bek Samarqandda rasadxona qurdirdi.'
ADDED = 'Shohruh davrida Hirot poytaxtga aylandi.'


def changed_body_slide():
    """(data of a "more information" change, the deck it returned, the id of an explanation slide) of a topic deck."""
    data, content, wanted = event_slide('slides.mavzu', 'topic_only', 10, 'izoh', SUBJECT)
    first, _ = finish.apply(data, content, file_names=[])
    assert next(item for item in first['sections'] if item['id'] == wanted)['body'] == SUBJECT
    data = change(data, first, 'Ko‘proq ma’lumot qo‘shing')
    revised = copy.deepcopy(first)
    next(item for item in revised['sections'] if item['id'] == wanted)['body'] += '\n' + ADDED
    return data, revised, wanted


def test_a_change_keeps_the_years_and_names_of_a_topic_decks_body_slides():
    # Grounded, the slide came back "____-yilda Amir Temur ____ hokimiyatni mustahkamladi".
    data, revised, wanted = changed_body_slide()
    written, codes, warnings = finished_body(data, revised, wanted)
    assert written == f'{SUBJECT}\n{ADDED}' and not codes and not warnings


@pytest.mark.parametrize('shows', ['sources-heading', 'figures-layout'])
def test_a_changed_body_slide_that_shows_a_customers_slot_is_still_grounded(shows):
    data, revised, wanted = changed_body_slide()
    slide = next(item for item in revised['sections'] if item['id'] == wanted)
    if shows == 'sources-heading':
        slide['heading'] = catalogue.get('slides.mavzu').part('manbalar')['heading']['uz']
    else:
        slide['layout'] = 'stats'
    written, codes, _ = finished_body(data, revised, wanted)
    assert '1370' not in written and 'ground:number' in codes


@pytest.mark.parametrize('locale, defined, reheaded, more, name', [
    ('ru', 'Государство Тимуридов было династическим.', 'Государство Тимуридов держалось на династии',
     'Его главными центрами стали Мавераннахр и Хорасан.', 'Хорасан'),
    # A deck made before the Uzbek version of its category, which has no such slide (December 2026).
    ('uz', 'Temuriylar davlati sulolaviy davlat edi.', 'Temuriylar davlati sulolaviy tuzum edi',
     'Movarounnahr va Xuroson uning asosiy markazlari bo‘ldi.', 'Xuroson')], ids=['ru', 'uz'])
@pytest.mark.parametrize('structural', [False, True], ids=['no-slide-moved', 'slides-moved'])
def test_a_definition_slide_a_change_reheaded_stays_its_slot_only_when_no_slide_moved(
        structural, locale, defined, reheaded, more, name):
    # Asked for more information, the model rewrote a definition slide's fixed heading as a claim; the slide is where
    # it was, so it keeps the subject's names. After a structural change the heading is the only evidence left.
    data, content, wanted = event_slide('slides.mavzu', 'topic_only', 10, 'tarif', defined, locale=locale, older=True)
    first, _ = finish.apply(data, content, file_names=[])
    data = change(data, first, 'Добавьте больше информации' if locale == 'ru' else 'Ko‘proq ma’lumot qo‘shing')
    data['revision']['edit'] = {'expand': True, 'structural': structural}
    revised = copy.deepcopy(first)
    slide = next(item for item in revised['sections'] if item['id'] == wanted)
    slide.update(heading=reheaded, body=f'{defined}\n{more}')
    written, codes, _ = finished_body(data, revised, wanted)
    assert (name in written) is not structural
    assert ('ground:name' in codes) is structural


def test_a_change_to_selected_slides_finishes_only_those():
    data, content = made('topic_only')
    data = change(data, content, '5-slaydni qayta yozing', selected=['s5'])
    finished, _ = finish.apply(data, content, file_names=[])
    for before, after in zip(content['sections'], finished['sections']):
        if after['id'] != 's5':
            assert after == before
    assert finished['title'] == content['title']
    assert '35' not in finished['sections'][4]['body']


# ---------------------------------------------------------------- the sources slide


def test_a_sources_slide_keeps_only_sources_the_customer_gave_and_never_a_file_name(monkeypatch):
    entry = with_sources_slot(monkeypatch)
    data, content = made('figures')
    data['prompt'] += '\nAdabiyotlar ro‘yxati:\n1. Karimov A. Kadrlar boshqaruvi. Toshkent, 2021.'
    data['source_ids'] = ['f1']
    data['excerpts'] = [{'asset_id': 'f1', 'page': 1, 'text': 'Rahimova N. Xodimlarni saqlash. Samarqand, 2019.'}]
    blueprint = [use.part['id'] for use in skeleton.parts(entry, 10, skeleton.cues_of(data))]
    assert 'manbalar' in blueprint
    sources = content['sections'][blueprint.index('manbalar')]
    sources['body'] = ('1. Karimov A. Kadrlar boshqaruvi. Toshkent, 2021.\n2. Rahimova N. Xodimlarni saqlash. '
                       'Samarqand, 2019.\n3. Armstrong M. Human Resource Management. London, 2014.\n4. tezis.docx')
    codes = []
    finished, warnings = finish.apply(data, content, file_names=['tezis.docx'], codes=codes)
    kept = lines(finished['sections'][blueprint.index('manbalar')]['body'])
    assert kept == ['1. Karimov A. Kadrlar boshqaruvi. Toshkent, 2021.',
                    '2. Rahimova N. Xodimlarni saqlash. Samarqand, 2019.']
    assert 'source:dropped' in codes and warnings == [finish.FACTS_BLANKED]
    assert finished['sections'][blueprint.index('manbalar')]['heading'] == 'Manbalar'


def test_a_sources_slide_with_nothing_left_is_a_numbered_form(monkeypatch):
    entry = with_sources_slot(monkeypatch)
    data, content = made('topic_only')
    data['source_ids'] = ['f1']
    blueprint = [use.part['id'] for use in skeleton.parts(entry, 10, skeleton.cues_of(data))]
    sources = content['sections'][blueprint.index('manbalar')]
    sources.update(body='', items=[{'label': '1', 'text': 'Armstrong M. Human Resource Management, 2014', 'value': ''}])
    finished, _ = finish.apply(data, content, file_names=[])
    done = finished['sections'][blueprint.index('manbalar')]
    assert done['items'] == [] and lines(done['body']) == [f'{number}. {facts.BLANK}' for number in (1, 2, 3)]


# ---------------------------------------------------------------- never raises


def test_a_slide_that_cannot_be_finished_becomes_a_form(monkeypatch):
    data, content = made('figures')

    def broken(*args, **kwargs):
        raise RuntimeError('boom')
    monkeypatch.setattr(facts, 'ground', broken)
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    figures = section(finished, 'natija', data)
    assert figures['items'] == [] and set(lines(figures['body'])) == {facts.BLANK}
    assert 'finish:form' in codes and warnings == [finish.FACTS_BLANKED]
    assert lines(finished['sections'][0]['body']) == lines(content['sections'][0]['body'])


def test_a_deck_that_cannot_be_finished_at_all_is_not_a_failed_job(monkeypatch):
    data, content = made('figures')
    monkeypatch.setattr(skeleton, 'parts', lambda *args, **kwargs: 1 / 0)
    finished, warnings = finish.apply(data, content, file_names=[])
    assert warnings == [] and len(finished['sections']) == 10
    assert finish.pins(data, content) == {} and finish.exempt(data) == set()


# ---------------------------------------------------------------- pins and exemptions


def test_pins_are_the_slots_own_in_the_layout_each_slide_will_be_drawn_with():
    from apps.studio import variants
    from apps.studio.slides import prepare_slides
    data, content = made('figures', length=15)
    finished, _ = finish.apply(data, content, file_names=[])
    pinned = finish.pins(data, finished)['variants']
    kinds = {item['id']: kind for kind, _, item in prepare_slides(finished, 'uz', {})[0]}
    entry = catalogue.get(HIMOYA)
    uses = {use.section_id: use for use in skeleton.parts(entry, 15, skeleton.cues_of(data))}
    assert 's1' not in pinned and 's15' not in pinned, 'a cover and a closing slide have no variants'
    for section_id, pin in pinned.items():
        variants.get(pin)
        assert pin.split('.')[0] == kinds[section_id]
        offered = [item for item in uses[section_id].part['pins'] if item.startswith(kinds[section_id] + '.')]
        assert pin in (offered or [f'{kinds[section_id]}.{name}' for name in entry.look['variants'][kinds[section_id]]])
    assert pinned[section(finished, 'natija', data)['id']] == 'stats.rows'
    assert pinned[section(finished, 'natija', data, 2)['id']] == 'big_number.classic'


def test_pins_take_the_entrys_look_when_the_slot_names_none_and_skip_what_is_not_registered(monkeypatch):
    entries, templates, index = read()
    entries[HIMOYA].pop('languages')
    slot = next(part for part in entries[HIMOYA]['parts'] if part['id'] == 'xulosa')
    slot['pins'] = []
    built = build(entries, templates, index)
    monkeypatch.setattr(catalogue, '_catalogue', lambda: built)
    data, content = made('figures')
    finished, _ = finish.apply(data, content, file_names=[])
    assert finish.pins(data, finished)['variants'][section(finished, 'xulosa', data)['id']] == 'bullets.lead_line'
    assert not finish._registered('bullets.no_such_variant')


def test_a_change_gets_no_new_pins():
    data, content = made('figures')
    assert finish.pins(change(data, content, 'Rangini o‘zgartiring'), content) == {}


def test_the_finished_deck_draws_with_its_pins(tmp_path):
    from apps.studio.slides import render_pptx
    data, content = made('figures', 'en', 6)
    finished, _ = finish.apply(data, content, file_names=[])
    pinned = finish.pins(data, finished)
    deck = render_pptx(finished, tmp_path / 'deck.pptx', 'en', 'user_document', style={'deck_design': 'boardroom'},
                       pins=pinned)
    assert deck['page_count'] == 6
    held = {item['id']: variant for item, variant in zip(finished['sections'], deck['metadata']['variants'])}
    for section_id, pin in pinned['variants'].items():
        assert held[section_id] == pin or section_id in deck['metadata']['repinned']


def test_repeating_slots_of_honest_forms_are_exempt_from_being_sent_back_as_duplicates(monkeypatch):
    data, _ = made('topic_only', length=10)
    results = [use.section_id for use in skeleton.parts(catalogue.get(HIMOYA), 10, skeleton.cues_of(data))
               if use.part['id'] == 'natija']
    assert len(results) == 3 and finish.exempt(data) == set(results)
    entries, templates, index = read()
    entries[HIMOYA].pop('languages')
    slot = next(part for part in entries[HIMOYA]['parts'] if part['id'] == 'natija')
    slot.update(source='draft', heading_mode='fixed', heading={'uz': 'Natija', 'ru': 'Результат', 'en': 'Result'})
    built = build(entries, templates, index)
    monkeypatch.setattr(catalogue, '_catalogue', lambda: built)
    assert finish.exempt(data) == set(results), 'a fixed heading that repeats is exempt too'
    slot.update(heading_mode='model', heading=None)
    built = build(entries, templates, index)
    monkeypatch.setattr(catalogue, '_catalogue', lambda: built)
    assert finish.exempt(data) == set(), 'a drafted slide that repeats another is still sent back'


# ---------------------------------------------------------------- the sample tool


def test_the_sample_tool_draws_every_case_through_the_finish(tmp_path, capsys):
    # The fixtures are passed with --sample: the entry's own samples (categories/samples/, C2s) come first
    # in the tool's search and are kept clean, while these carry a cover line the customer never wrote.
    for case in ('figures', 'topic_only'):
        assert sample.main(['--deck', HIMOYA, '--lengths', '3,6', '--locale', 'uz,en', '--case', case,
                            '--sample', str(FIXTURES / f'deck_himoya_{case}.json'), '--out', str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    for case in ('figures', 'topic_only'):
        for locale in ('uz', 'en'):
            for length in (3, 6):
                stem = f'{HIMOYA}-{case}-{locale}-{length}'
                assert (tmp_path / f'{stem}.pptx').is_file() and (tmp_path / f'{stem}.png').is_file()
                assert f'ok   {stem}: {length} slides' in printed
    assert 'took out cover:line' in printed


def test_the_sample_tool_draws_blank_forms_for_an_entry_without_samples(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sample, 'sample_path', lambda *args: None)
    assert sample.main(['--deck', HIMOYA, '--lengths', '4', '--case', 'figures', '--out', str(tmp_path)]) == 0
    assert 'has no figures sample' in capsys.readouterr().out
    with pytest.raises(SystemExit):
        sample.main(['--deck', 'pdf.xat.ariza', '--out', str(tmp_path)])


# ---------------------------------------------------------------- draft slots about the customer's own school

COUNCIL, PARENTS = 'slides.tadbir.pedkengash', 'slides.tadbir.ota_onalar'


def event_slide(entry_id, case, length, slot_id, body, *, prompt_more='', locale='uz', older=False):
    """(data, content, section id) of a new event deck from its sample, the slide of `slot_id` holding `body`. `older`: one
    laid out before its entry had a version for a language."""
    entry = dataclasses.replace(catalogue.get(entry_id), versions={}) if older else catalogue.get(entry_id, locale)
    given = copy.deepcopy(sample.load(entry_id, case))
    given['prompt'][locale] += prompt_more
    data, content = sample.draft(entry, given, locale, length)
    content = title_lines.apply(data, content)
    uses = skeleton.parts(entry, length, skeleton.cues_of(data))
    wanted = next(use.section_id for use in uses if use.part['id'] == slot_id)
    slide = next(item for item in content['sections'] if item['id'] == wanted)
    slide.update(body=body, items=[])
    return data, content, wanted


PEOPLE = 'Mixail Masson 1941-yilda poydevorni ochdi.\nBino Samarqandda, Cho‘ponota tepaligida turgan.'


@pytest.mark.parametrize('chosen', [False, True], ids=['every-slide', 'one-slide'])
@pytest.mark.parametrize('layout, stays', [('image_text', True), ('table', True), ('stats', False), ('chart', False),
                                           ('big_number', False)])
def test_a_topic_s_conclusion_drawn_another_way_keeps_its_years_names_and_places(chosen, layout, stays):
    # “A picture on every slide” laid the conclusion out as image_text, which its slot does not take: it came back as
    # “____-yilda poydevorni ochdi”. A slide made of figures is still held to the customer's and the looked-up ones.
    data, content, wanted = event_slide('slides.mavzu', 'topic_only', 10, 'xulosa', PEOPLE)
    first, _ = finish.apply(data, content, file_names=[])
    data = change(data, first, 'Har bir slaydga rasm qo‘ying', selected=[wanted] if chosen else None)
    data['revision'].update({} if chosen else {'edit': {'structural': False}})
    revised = copy.deepcopy(first)
    next(item for item in revised['sections'] if item['id'] == wanted)['layout'] = layout
    written, codes, _ = finished_body(data, revised, wanted)
    assert (written == PEOPLE) is stays and (not codes) is stays


@pytest.mark.parametrize('chosen', [False, True], ids=['every-slide', 'one-slide'])
@pytest.mark.parametrize('layout, stays', [('bullets', True), ('image_text', True), ('stats', False)])
def test_a_topic_s_definition_reheaded_and_drawn_another_way_keeps_its_names_too(chosen, layout, stays):
    # Its slot's heading is a fixed one, unlike the conclusion's: a model asked for a picture rewrites that as well.
    defined = 'Темуриды правили Мавераннахром и Хорасаном с 1370 года.'
    data, content, wanted = event_slide('slides.mavzu', 'topic_only', 10, 'tarif', defined, locale='ru')
    first, _ = finish.apply(data, content, file_names=[])
    data = change(data, first, 'Добавьте картинку', selected=[wanted] if chosen else None)
    data['revision'].update({} if chosen else {'edit': {'structural': False}})
    revised = copy.deepcopy(first)
    next(item for item in revised['sections'] if item['id'] == wanted).update(
        heading='Держава Темуридов держалась на династии', layout=layout)
    written, codes, _ = finished_body(data, revised, wanted)
    assert (written == defined) is stays and (not codes) is stays
    if stays and not chosen:
        # With a slide more or fewer nothing says which slide is which.
        moved = {**revised, 'sections': [*revised['sections'], {**copy.deepcopy(revised['sections'][-1]), 'id': 'new'}]}
        assert finished_body(data, moved, wanted)[1]


# What a model makes of a slide asked to show "our sales", "our results" or "our team": not one figure or name given.
RESHAPED = {
    'chart': {'body': '', 'items': [{'label': 'I', 'text': '', 'value': '412'}, {'label': 'II', 'text': '', 'value': '538'}]},
    'stats': {'body': '', 'items': [{'label': 'Savdo', 'text': '', 'value': '37%'}]},
    'table': {'body': 'Rahbar | Sardor Karimov | 12 yil', 'items': [], 'columns': ['Lavozim', 'F.I.Sh.', 'Staj']}}
MADE_UP = ('412', '538', '37', '95', '12', 'Karimov')


@pytest.mark.parametrize('layout', sorted(RESHAPED))
@pytest.mark.parametrize('chosen', [False, True], ids=['whole-deck', 'one-slide'])
@pytest.mark.parametrize('locale, heading, notes', [
    ('uz', 'Savdo yil davomida o‘sdi', 'Savdo hajmi 95 foizga oshdi.'),
    ('ru', 'Продажи росли весь год', 'Продажи выросли на 95 процентов.'),
    ('en', 'Sales grew all year', 'Sales grew by 95 percent.')])
@pytest.mark.parametrize('entry_id, slot_id', [('slides.hisobot', 'mundarija'), ('slides.tadbir.pedkengash', 'maqsad')])
def test_a_slide_of_the_customers_own_facts_remade_into_figures_is_no_draft(
        entry_id, slot_id, locale, heading, notes, chosen, layout):
    # "Bu slaydni savdo hajmi diagrammasiga aylantir" on a report's contents slide: the heading it had before the change
    # made it a draft, and the sales the model made up stood there as the firm's, with no warning (December 2026).
    data, content, wanted = event_slide(entry_id, 'topic_only', 14, slot_id, '', locale=locale)
    first, _ = finish.apply(data, content, file_names=[])
    data = change(data, first, 'Bu slaydni o‘zgartiring', selected=[wanted] if chosen else None)
    data['revision'].update({} if chosen else {'edit': {'structural': False}})
    revised = copy.deepcopy(first)
    slide = next(item for item in revised['sections'] if item['id'] == wanted)
    slide.update(RESHAPED[layout], layout=layout, heading=heading, notes=notes)
    finished, warnings = finish.apply(data, revised, file_names=[])
    shown = json.dumps(next(item for item in finished['sections'] if item['id'] == wanted), ensure_ascii=False)
    assert not [figure for figure in MADE_UP if figure in shown] and warnings == [finish.FACTS_BLANKED]


def test_a_contents_slide_made_a_chart_under_its_own_heading_is_no_draft_and_a_kept_one_is():
    data, content, wanted = event_slide('slides.hisobot', 'topic_only', 14, 'mundarija', 'Savdo\nXodimlar\nRejalar')
    first, _ = finish.apply(data, content, file_names=[])
    data = change(data, first, 'Bu slaydni o‘zgartiring', selected=[wanted])
    same = copy.deepcopy(first)
    assert finished_body(data, same, wanted) == ('Savdo\nXodimlar\nRejalar', [], [])
    next(item for item in same['sections'] if item['id'] == wanted).update(RESHAPED['chart'], layout='chart')
    finished, warnings = finish.apply(data, same, file_names=[])
    slide = next(item for item in finished['sections'] if item['id'] == wanted)
    assert [item['value'] for item in slide['items']] == [facts.BLANK] * 2 and warnings == [finish.FACTS_BLANKED]


def test_what_a_deck_is_about_holds_for_every_change_of_it():
    decree = 'Nikolay II ning 1916-yil 25-iyundagi farmoni qo‘zg‘olonga sabab bo‘ldi.\nXalq mardikorlikka borishdan bosh tortdi.'
    data, content, wanted = event_slide('slides.mavzu', 'topic_only', 10, 'izoh', decree)
    assert finished_body(data, content, wanted)[0] != decree, 'no plan settled what this deck is about'
    data['_about'] = 'history'
    said = 'Podsho farmoni 1916-yil iyunda chiqqan. ' + decree.split('\n')[0]
    next(item for item in content['sections'] if item['id'] == wanted)['notes'] = said
    first, _ = finish.apply(data, content, file_names=[])
    assert next(item for item in first['sections'] if item['id'] == wanted)['notes'] == said, 'the notes are of the same subject'
    data = change(data, first, 'Birinchi slaydni qisqartiring')
    data['revision']['edit'] = {'structural': False}
    assert finished_body(data, first, wanted) == (decree, [], [])


@pytest.mark.parametrize('about, invented', [
    ('language', 'Ilmiy rahbar: “Bu ish o‘zbek va ingliz iboralarini birinchi marta qiyoslaydi”.'),
    ('language', 'Taqrizda “ish himoyaga tavsiya etiladi, natijalari yangi” deyilgan.'),
    ('history', 'Prezidentning 2019-yil 14-maydagi qarori aynan shu qo‘zg‘olonni o‘rganishni vazifa qilib qo‘ygan.'),
    ('history', 'Vazirlar Mahkamasining qarori bilan bu mavzu davlat ilmiy dasturiga kiritilgan.')])
@pytest.mark.parametrize('changed', [False, True], ids=['new', 'changed'])
def test_what_a_thesis_is_about_never_lets_words_or_decrees_about_the_thesis_itself_in(about, invented, changed):
    # A supervisor's words are no example sentence, and a decree that made the topic timely is no event of its history.
    lead = 'Mavzu kam o‘rganilgan.'
    data, content, wanted = event_slide(HIMOYA, 'topic_only', 12, 'dolzarblik', lead)
    data['_about'] = about
    if changed:
        first, _ = finish.apply(data, content, file_names=[])
        data, content = change(data, first, 'Bu slaydni kengaytiring', selected=[wanted]), copy.deepcopy(first)
    next(item for item in content['sections'] if item['id'] == wanted).update(
        body=f'{lead}\n{invented}', notes=f'{lead} {invented}')
    finished, warnings = finish.apply(data, content, file_names=[])
    slide = next(item for item in finished['sections'] if item['id'] == wanted)
    assert invented not in slide['body'] and invented not in slide['notes'] and warnings == [finish.FACTS_BLANKED]
    assert lead in slide['body'] and lead in slide['notes']


def test_a_thesis_may_still_name_the_code_its_subject_stands_on():
    named = 'Mehnat kodeksi ishdan bo‘shatish tartibini belgilaydi.'
    data, content, wanted = event_slide(HIMOYA, 'topic_only', 12, 'dolzarblik', named)
    assert finished_body(data, content, wanted)[0] != named, 'no plan settled what this deck is about'
    for about in ('law', 'language', 'history'):
        assert finished_body({**data, '_about': about}, content, wanted) == (named, [], [])


def test_the_title_the_cover_and_the_last_words_of_a_deck_are_of_its_subject_too():
    """A deck on the constitution was delivered without a title."""
    title, spoken = 'O‘zbekiston Konstitutsiyasi — asosiy qonunimiz', 'Bugun Konstitutsiyamiz, asosiy qonunimiz haqida gaplashamiz.'
    data, content, _ = event_slide('slides.mavzu', 'topic_only', 10, 'izoh', '')
    content['title'] = title
    content['sections'][0].update(heading=title, notes=spoken)
    content['sections'][-1]['notes'] = spoken
    for about, stays in (('law', True), (None, False)):
        finished, _ = finish.apply({**data, '_about': about} if about else data, content, file_names=[])
        told = [finished['title'], finished['sections'][0]['heading'], finished['sections'][0]['notes'], finished['sections'][-1]['notes']]
        assert (told == [title, title, spoken, spoken]) is stays


def test_a_saying_on_a_card_that_bears_somebody_s_name_is_no_example_of_a_language_lesson():
    data, content, wanted = event_slide('slides.mavzu', 'topic_only', 10, 'izoh', '')
    data['_about'] = 'language'
    said = '“Har bir millatning borlig‘ini ko‘rsatadigan oyna uning tilidir”'
    next(item for item in content['sections'] if item['id'] == wanted).update(layout='cards', items=[
        {'label': 'Abdulla Avloniy', 'text': said, 'value': ''}, {'label': 'Qo‘shma gap', 'text': said, 'value': ''},
        {'label': 'Darak gap', 'text': '“She was at home yesterday”', 'value': ''}])
    finished, _ = finish.apply(data, content, file_names=[])
    items = next(item for item in finished['sections'] if item['id'] == wanted)['items']
    assert [item['text'] for item in items] == [facts.BLANK, said, '“She was at home yesterday”']
    # What the notes quote is theirs whom the headline names, and the words of a quotation's slide theirs who stands under them.
    slide = next(item for item in content['sections'] if item['id'] == wanted)
    for heading, stays in (('Abdulla Avloniy maktabi', False), ('Qo‘shma gap turlari', True)):
        slide.update(layout='paragraph', heading=heading, body='Ot va feʼl gapda moslashadi.', notes=said, items=[])
        finished, _ = finish.apply(data, content, file_names=[])
        assert (next(item for item in finished['sections'] if item['id'] == wanted)['notes'] == said) is stays
    over = {}
    finish._texts({'layout': 'quote', 'heading': 'Til haqida', 'body': said, 'items': [{'label': 'Abdulla Avloniy'}]},
                  lambda text, by: over.update({text: by}) or text, True)
    assert over[said].split('\n') == ['Til haqida', 'Abdulla Avloniy']


def test_a_chosen_slide_of_the_customer_s_own_deck_is_judged_by_what_it_became():
    before = {'sections': [{'id': 's1', 'heading': 'Mavzu'}, {'id': 's2', 'heading': 'Mavzuning dolzarbligi'}]}
    chosen = {'selected_section_ids': ['s2'], 'base_content': before}
    assert finish._kept(chosen, before)['s2'] == 'Mavzuning dolzarbligi' and finish._kept(chosen, before, limited=True) == {}


def finished_body(data, content, wanted):
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    slide = next(item for item in finished['sections'] if item['id'] == wanted)
    return slide['body'], codes, warnings


@pytest.mark.parametrize('entry_id, case, length, slot_id, invented, written', [
    (COUNCIL, 'figures', 12, 'muammolar', 'Bilim sifati 41,3 foizga tushdi', 'Bilim sifati ____ foizga tushdi'),
    (COUNCIL, 'figures', 12, 'takliflar_natija', 'Qo‘shimcha darslarni 15-dekabrgacha o‘tkazish',
     'Qo‘shimcha darslarni ____ o‘tkazish'),
    # The sentence's first word is in the invented name's run, and goes with it: a false blank, never a name.
    (COUNCIL, 'figures', 12, 'qaror', 'Nazorat Sardor Xolmatov zimmasiga yuklansin',
     '____ zimmasiga yuklansin'),
    (COUNCIL, 'figures', 12, 'qaror', 'Qo‘shimcha darslar 2026-yil 20-dekabrgacha tashkil etilsin',
     'Qo‘shimcha darslar ____-yil ____ tashkil etilsin'),
    (COUNCIL, 'figures', 8, 'muammo_yechim', 'Haftasiga 3 marta qo‘shimcha dars',
     'Haftasiga ____ marta qo‘shimcha dars'),
    (COUNCIL, 'topic_only', 8, 'takliflar', 'O‘qish soatini haftasiga 3 marta o‘tkazish',
     'O‘qish soatini haftasiga ____ marta o‘tkazish'),
    (PARENTS, 'figures', 8, 'iltimoslar', 'Sinf fondiga oyiga 50 000 so‘m to‘lang',
     'Sinf fondiga oyiga ____ so‘m to‘lang'),
    (PARENTS, 'figures', 8, 'kun_tartibi', 'Keyingi yig‘ilish 20-dekabrda', 'Keyingi yig‘ilish ____'),
], ids=['council-problems', 'council-proposals', 'council-resolution-person', 'council-resolution-deadline',
        'council-problems-and-solutions', 'council-topic-proposals', 'parents-requests', 'parents-agenda'])
def test_an_invented_figure_date_or_person_in_an_event_decks_own_draft_slot_is_blanked(
        entry_id, case, length, slot_id, invented, written):
    data, content, wanted = event_slide(entry_id, case, length, slot_id, invented)
    body, codes, warnings = finished_body(data, content, wanted)
    assert body == written
    assert warnings == [finish.FACTS_BLANKED] and set(codes) & {'ground:number', 'ground:name'}


@pytest.mark.parametrize('entry_id, case, length, slot_id, given, more', [
    (COUNCIL, 'figures', 12, 'muammolar',
     'Bilim sifati 58,4% (o‘tgan yil 55,1%)\n23 nafar o‘quvchi qoniqarsiz baho oldi', ''),
    (COUNCIL, 'figures', 12, 'qaror', 'Qo‘shimcha darslar 20-dekabrgacha tashkil etilsin\n'
     'Nazorat Mohira Namunova zimmasiga yuklansin',
     ' Qo‘shimcha darslar 20-dekabrgacha, nazorat direktor o‘rinbosari Mohira Namunovaga yuklatilsin.'),
    (PARENTS, 'figures', 8, 'iltimoslar', 'Ochiq dars: 25-noyabrda albatta keling', ''),
], ids=['council-problems', 'council-resolution', 'parents-requests'])
def test_the_customers_own_figures_dates_and_people_stay_in_those_slots(entry_id, case, length, slot_id, given, more):
    data, content, wanted = event_slide(entry_id, case, length, slot_id, given, prompt_more=more)
    body, codes, warnings = finished_body(data, content, wanted)
    assert (body, codes, warnings) == (given, [], [])


AGENDA = ' Kun tartibi: choraklik natijalar, takliflar va qaror.'


@pytest.mark.parametrize('length, slot_id, more, body, written', [
    (12, 'kun_tartibi', AGENDA, 'Choraklik natijalar to‘g‘risida\nMa’ruzachi: Xolmatov S.',
     'Choraklik natijalar to‘g‘risida\nMa’ruzachi: ____'),
    (12, 'qaror', '', 'Qo‘shimcha darslar tashkil etilsin — mas’ul: Xolmatov S.',
     'Qo‘shimcha darslar tashkil etilsin — mas’ul: ____'),
], ids=['reporter', 'responsible'])
def test_an_invented_reporter_or_responsible_person_goes_whole(length, slot_id, more, body, written):
    data, content, wanted = event_slide(COUNCIL, 'figures', length, slot_id, body, prompt_more=more)
    finished, codes, warnings = finished_body(data, content, wanted)
    assert finished == uzbek.polish_text(written)
    assert 'ground:name' in codes and warnings == [finish.FACTS_BLANKED]


@pytest.mark.parametrize('entry_id, length, slot_id, body, written', [
    (COUNCIL, 12, 'muammolar', 'Xolmatov S. sinfida davomat past', '____ sinfida davomat past'),
    (COUNCIL, 12, 'takliflar_natija', 'Xolmatovga qo‘shimcha dars topshirish', '____ qo‘shimcha dars topshirish'),
    (COUNCIL, 8, 'muammo_yechim', 'Davomat past — Sardor Xolmatov nazorat qiladi',
     'Davomat past — ____ nazorat qiladi'),
    (PARENTS, 8, 'iltimoslar', 'Xolmatova Dilnozaning ota-onasi maktabga kelsin', '____ ota-onasi maktabga kelsin'),
    (COUNCIL, 12, 'qaror', '1. Xolmatov javobgar', '1. ____ javobgar'),
], ids=['council-problems', 'council-proposals', 'council-problems-and-solutions', 'parents-requests',
        'resolution-lone-surname'])
def test_an_invented_person_in_a_problem_proposal_or_request_is_blanked(entry_id, length, slot_id, body, written):
    # Their write texts forbid a name the source does not give; a false blank there costs less than a named child.
    data, content, wanted = event_slide(entry_id, 'figures', length, slot_id, body)
    finished, codes, warnings = finished_body(data, content, wanted)
    assert finished == uzbek.polish_text(written)
    assert 'ground:name' in codes and warnings == [finish.FACTS_BLANKED]


def test_an_invented_person_as_a_row_of_its_own_goes_whole():
    data, content, wanted = event_slide(COUNCIL, 'figures', 12, 'qaror', 'Nazorat:')
    next(item for item in content['sections'] if item['id'] == wanted)['items'] = [{'text': 'Sardor Xolmatov'}]
    finished, warnings = finish.apply(data, content, file_names=[])
    assert next(item for item in finished['sections'] if item['id'] == wanted)['items'][0]['text'] == facts.BLANK
    assert warnings == [finish.FACTS_BLANKED]


def test_the_customers_own_reporter_stays_in_the_surname_and_initial_form():
    more = AGENDA + ' Ma’ruzachi — direktor o‘rinbosari Mohira Namunova.'
    body = 'Choraklik natijalar to‘g‘risida\nMa’ruzachi: Namunova M.'
    data, content, wanted = event_slide(COUNCIL, 'figures', 12, 'kun_tartibi', body, prompt_more=more)
    assert finished_body(data, content, wanted) == (uzbek.polish_text(body), [], [])


@pytest.mark.parametrize('notes, written', [
    ('Assalomu alaykum! Bugun 4 ta masala ko‘riladi.', 'Assalomu alaykum! Bugun 4 ta masala ko‘riladi.'),
    ('Assalomu alaykum! Bugun 5 ta masala ko‘riladi.', 'Assalomu alaykum! Bugun ____ ta masala ko‘riladi.'),
], ids=['the-slides-own-count', 'a-count-it-does-not-have'])
def test_the_agenda_notes_may_count_the_agendas_own_rows(notes, written):
    body = 'Sinf natijalari\nDavomat\nOta-onalarga iltimoslar\nSavol va takliflar'
    data, content, wanted = event_slide(PARENTS, 'figures', 8, 'kun_tartibi', body)
    next(item for item in content['sections'] if item['id'] == wanted)['notes'] = notes
    codes = []
    finished, warnings = finish.apply(data, content, file_names=[], codes=codes)
    slide = next(item for item in finished['sections'] if item['id'] == wanted)
    assert (slide['notes'], slide['body']) == (written, body)
    assert bool(warnings) is (notes != written)


@pytest.mark.parametrize('listed, value, shown', [
    ('Olmazor, Yunusobod, Sergeli, Uchtepa va Bektemir', '5 ta', '5 ta'), ('Olmazor va Bektemir', '2 ta filial', '2 ta filial'),
    # No other count, none of one thing, and no share of anything.
    ('Olmazor, Yunusobod va Bektemir', '5 ta', '____ ta'), ('Olmazor', '1 ta', '____ ta'),
    ('Olmazor, Yunusobod, Sergeli, Uchtepa va Bektemir', '5,5 ta', '____ ta'),
    # Nor a term or a share of two things named together: an invented warranty stood as the company's own.
    ('kafolat va servis', '2 yil', '____ yil'), ('chegirma va bonus', '2%', '____%'), ('dizayn, chizma, qurilish va sinov', '4 oy', '____ oy'),
    ('kafolat va servis', '2', '____'), ('Tez, sifatli, qulay va arzon', '4 ta', '____ ta')])
def test_a_figure_may_count_what_its_own_item_lists(listed, value, shown):
    """A company named the three cities of its warehouses, and its slide said they were "____ ta" (25 December 2026)."""
    data, content, wanted = event_slide('slides.kompaniya', 'figures', 10, 'haqimizda', '',
                                        prompt_more=' Olmazor, Yunusobod, Sergeli, Uchtepa va Bektemir tumanlarida filiallarimiz bor.')
    slide = next(item for item in content['sections'] if item['id'] == wanted)
    slide.update(layout='stats', items=[{'label': 'filial', 'text': listed, 'value': value}], notes=f'Bizda {value}.')
    finished, warnings = finish.apply(data, content, file_names=[])
    slide = next(item for item in finished['sections'] if item['id'] == wanted)
    item = slide['items'][0]
    # What the slide shows its notes may say too, and no more than that.
    assert (item['text'], item['value'], slide['notes'], bool(warnings)) == (listed, shown, f'Bizda {shown}.', shown != value)


def test_a_figure_counts_no_list_with_a_blank_in_it():
    """The invented clients were taken out and their invented number stayed."""
    data, content, wanted = event_slide('slides.kompaniya', 'figures', 10, 'haqimizda', '')
    slide = next(item for item in content['sections'] if item['id'] == wanted)
    slide.update(layout='stats', items=[{'label': 'yangi mijozlar', 'text': 'bular Artel, Akfa, Ucell va Hamkorbank', 'value': '4 ta'}])
    finished, _ = finish.apply(data, content, file_names=[])
    item = next(item for item in finished['sections'] if item['id'] == wanted)['items'][0]
    assert (item['text'], item['value']) == ('bular ____, ____, ____ va ____', '____ ta')


@pytest.mark.parametrize('body, notes, finished_notes', [
    ('1. O‘z ishlab chiqarishimiz.\n2. Tabiiy yog‘och.\n3. Bepul o‘lchov.\n4. Kafolatli xizmat.',
     'Kafolat 4 yil. Mebel 2 haftada tayyor bo‘ladi.', 'Kafolat ____ yil. Mebel ____ haftada tayyor bo‘ladi.'),
    ('Mijozlar soni: 340+', 'Bizda 340 dan ortiq mijoz, 34 ta shahar.', 'Bizda 340 dan ortiq mijoz, ____ ta shahar.')])
def test_the_numbers_of_a_slide_s_lines_and_the_day_of_its_date_are_no_figures_for_its_notes(body, notes, finished_notes):
    """Beside a list numbered 1 to 4 the notes gave an invented warranty of four years (25 December 2026)."""
    data, content, wanted = event_slide('slides.kompaniya', 'figures', 10, 'keys', body)
    next(item for item in content['sections'] if item['id'] == wanted)['notes'] = notes
    finished, _ = finish.apply(data, content, file_names=[])
    slide = next(item for item in finished['sections'] if item['id'] == wanted)
    assert (slide['body'], slide['notes']) == (body, finished_notes)


@pytest.mark.parametrize('notes, finished_notes', [
    ('Vaziyatga ish boshlangan sharoitni, Yechimga bajarilgan ishni, Natija bo‘limiga esa yakunni yozing.', None),
    ('[To‘ldiring: loyiha va uning natijasi] Bugungi holatni ham qo‘shing.', None),
    ('Vaziyatni Olimjon, Natijani rahbar yozadi.', 'Vaziyatni ____, Natijani rahbar yozadi.')])
def test_notes_may_name_what_their_own_slide_shows(notes, finished_notes):
    """A company's notes lost the names of its slide's boxes ("____ bo‘limiga") and the word after a remark to the
    customer (25 December 2026); a name the slide does not show is still no one's."""
    data, content, wanted = event_slide('slides.kompaniya', 'figures', 10, 'keys',
                                        'Vaziyat: ________\nYechim: ________\nNatija: ________')
    next(item for item in content['sections'] if item['id'] == wanted)['notes'] = notes
    finished, _ = finish.apply(data, content, file_names=[])
    slide = next(item for item in finished['sections'] if item['id'] == wanted)
    assert slide['notes'] == (finished_notes or notes)


def test_a_draft_slot_without_checks_still_keeps_general_knowledge_in_an_event_deck():
    data, content, wanted = event_slide(COUNCIL, 'topic_only', 8, 'mohiyati', 'Bu usul 1990-yillarda keng tarqalgan')
    assert finished_body(data, content, wanted) == ('Bu usul 1990-yillarda keng tarqalgan', [], [])


# ---------------------------------------------------------------- the aim, once


def mavzu(prompt='“Miya pog‘onasi o‘zaklari” mavzusida 2-kurs talabasi uchun slayd', length=15):
    """(data, content, {slot id: its first slide}) of a new topic deck for a student, before the finish."""
    entry = catalogue.get('slides.mavzu')
    data, content = sample.draft(entry, {**sample.load(entry.id, 'topic_only'), 'prompt': {'uz': prompt}}, 'uz',
                                 length)
    content = title_lines.apply(data, content)
    slides = {item['id']: item for item in content['sections']}
    first = {use.part['id']: slides[use.section_id] for use in skeleton.parts(entry, length, skeleton.cues_of(data))
             if use.instance == 1}
    return data, content, first


INTRODUCTION = ('Miya pog‘onasi bosh miya nervlarining ko‘p o‘zaklarini birlashtiradi.\n'
                'Dolzarbligi: o‘zaklar sezgi, harakat va hayotiy faoliyatni boshqaradi.\n'
                'Ularning joylashuvi nerv vazifalarini tushunishga yordam beradi.\n'
                'Maqsad: miya pog‘onasi o‘zaklarining tuzilishi va ahamiyatini yoritish.')
AIM_AND_TASKS = ('Maqsad: miya pog‘onasi o‘zaklarining tuzilishi va ahamiyatini o‘rganish.\n'
                 'O‘rta miya o‘zaklarining vazifalarini tavsiflash.\n'
                 'Ko‘prik va uzunchoq miya o‘zaklarini farqlash.')


def test_a_student_topic_deck_states_its_aim_once_on_the_slide_made_for_it():
    """The introduction ended on its aim and the aim-and-tasks slide opened with it again (a real deck)."""
    data, content, first = mavzu()
    first['kirish']['body'], first['maqsad']['body'] = INTRODUCTION, AIM_AND_TASKS
    finished, _ = finish.apply(data, content, file_names=[])
    slides = {item['id']: item for item in finished['sections']}
    assert lines(slides[first['kirish']['id']]['body']) == lines(INTRODUCTION)[:3]
    assert lines(slides[first['maqsad']['id']]['body']) == lines(AIM_AND_TASKS)


def test_a_topic_deck_without_an_aim_slide_keeps_the_introductions_aim():
    data, content, first = mavzu(prompt='“Miya pog‘onasi o‘zaklari” mavzusida slayd', length=10)
    assert 'maqsad' not in first
    first['kirish']['body'] = INTRODUCTION
    finished, _ = finish.apply(data, content, file_names=[])
    slides = {item['id']: item for item in finished['sections']}
    assert lines(slides[first['kirish']['id']]['body']) == lines(INTRODUCTION)


def test_an_introduction_of_its_aim_alone_keeps_it():
    data, content, first = mavzu()
    first['kirish']['body'] = 'Mavzu muhim.\nMaqsad: o‘zaklarni o‘rganish.'
    first['maqsad']['body'] = AIM_AND_TASKS
    finished, _ = finish.apply(data, content, file_names=[])
    slides = {item['id']: item for item in finished['sections']}
    assert lines(slides[first['kirish']['id']]['body']) == ['Mavzu muhim.', 'Maqsad: o‘zaklarni o‘rganish.']


def test_an_uzbek_topic_deck_is_stored_as_drawn_with_one_tutuq_mark_and_one_greeting():
    """The bench's decks kept "01 …" in a conclusion the layout numbers, greeted again on a later slide's notes and
    wrote the tutuq two ways on neighbouring slides (a’zolar, aʼzolar)."""
    data, content, first = mavzu()
    first['kirish']['body'] = ('Miya pog‘onasi ichki a’zolar faoliyatini boshqaradi.\nUnda nerv o‘zaklari\n'
                               'joylashadi.')
    first['kirish']['notes'] = 'Assalomu alaykum, hurmatli tinglovchilar! O‘zaklar ichki aʼzolarni boshqaradi.'
    first['xulosa']['body'] = '01 O‘zaklar sezgini uzatadi.\n02 O‘zaklar harakatni boshqaradi.'
    first['xulosa']['notes'] = 'Assalomu alaykum! O‘zaklar 1483—1485-yillarda emas, doim ishlaydi.'
    finished, _ = finish.apply(data, content, file_names=[])
    slides = {item['id']: item for item in finished['sections']}
    assert lines(slides[first['kirish']['id']]['body']) == ['Miya pog‘onasi ichki aʼzolar faoliyatini boshqaradi.',
                                                            'Unda nerv o‘zaklari joylashadi.']
    assert slides[first['kirish']['id']]['notes'].startswith('Assalomu alaykum, hurmatli tinglovchilar!')
    assert lines(slides[first['xulosa']['id']]['body']) == ['O‘zaklar sezgini uzatadi.', 'O‘zaklar harakatni boshqaradi.']
    assert slides[first['xulosa']['id']]['notes'] == 'O‘zaklar 1483–1485-yillarda emas, doim ishlaydi.'
    assert not any('’' in text for item in finished['sections'] for text in (item.get('body') or '',
                                                                              item.get('notes') or ''))
