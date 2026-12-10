"""An Uzbek category paper whose sentences all end alike has those parts written again once (categories/endings.py)."""
import pytest

from apps.studio import quality
from apps.studio.categories import endings

MUSTAQIL = 'pdf.mustaqil_ish'
# Every sentence on -adi, -di or -dir, most of them passive: what the customer's paper read like.
MONOTONE = ('Ekologik monitoring atrof-muhit holatini kuzatish jarayoni hisoblanadi. Maʼlumotlar belgilangan '
            'tartibda yig‘iladi. Natijalar 2023 yilgi ko‘rsatkichlar bilan qiyoslanadi. O‘lchov joyi maqsadga '
            'qarab tanlanadi. Asboblar muntazam tekshiriladi. Xulosa natijalar asosida chiqariladi. Monitoring '
            'tizimi uch bosqichdan iboratdir.')
# The same facts, closed as an Uzbek textbook closes them.
VARIED = ('Ekologik monitoring — atrof-muhit holatini kuzatish jarayoni. Maʼlumotlar belgilangan tartibda '
          'yig‘ilib, 2023 yilgi ko‘rsatkichlar bilan qiyoslanadi. O‘lchov joyini tanlash maqsadga bog‘liq. '
          'Asboblar muntazam tekshirilgan bo‘lishi zarur. Xulosa natijalar asosida chiqariladi. Monitoring '
          'tizimi uch bosqichdan tashkil topgan.')


def paper(locale='uz', **more):
    sections = [{'id': 'title_page', 'heading': '', 'body': ''},
                {'id': 'introduction', 'heading': 'Kirish', 'body': MONOTONE},
                {'id': 'section_a', 'heading': '1.1', 'body': VARIED},
                {'id': 'section_b', 'heading': '1.2', 'body': MONOTONE + '\n' + MONOTONE},
                {'id': 'references', 'heading': 'Adabiyotlar', 'body': MONOTONE}]
    data = {'output_locale': locale, 'output_format': 'pdf', 'prompt': 'Mustaqil ish: ekologik monitoring',
            'options': {'category': MUSTAQIL}, 'content': {'title': '', 'sections': sections, 'questions': [],
                                                          'citations': []}}
    data.update(more)
    return data


@pytest.mark.parametrize('sentence, form', [
    ('Model obyektning muhim belgilarini aks ettiradi.', 'verb'),
    ('Bu masala keyingi bobda ko‘rib chiqiladi.', 'passive'),
    ('Jarayon tahlil qilindi.', 'passive'),
    ("Bunday hisob-kitob mumkin bo'ladi.", 'verb'),
    ('Monitoring tizimi ikki qismdan iboratdir.', 'verb'),
    ('Natija dastlabki farazga bog‘liq.', 'other'),
    ('Usul 1960-yillarda isbotlangan.', 'other'),
    ('Model — obyektning soddalashtirilgan tasviri.', 'other'),
    ('Mutaxassislar bu usulni keng qo‘llamoqda.', 'other'),
])
def test_ending_reads_how_an_uzbek_sentence_closes(sentence, form):
    assert endings.ending(sentence) == form


def test_a_part_is_monotone_only_with_enough_sentences_ending_alike():
    assert endings.monotone(MONOTONE)
    assert not endings.monotone(VARIED)
    assert not endings.monotone('. '.join(MONOTONE.split('. ')[:4]) + '.'), 'too few sentences to judge'
    # Five in a row on a verb is monotone, however the rest end.
    assert endings.monotone(VARIED + ' ' + '. '.join(MONOTONE.split('. ')[1:6]) + '.')


def test_only_a_new_uzbek_category_papers_own_prose_is_flagged():
    data = paper()
    assert endings.flagged(data, data['content']) == ['introduction', 'section_b'], 'never the sources'
    russian = paper('ru')
    assert endings.flagged(russian, russian['content']) == []
    changed = paper(revision={'request': 'Kengaytiring'})
    assert endings.flagged(changed, changed['content']) == [], 'a change keeps every page it does not touch'
    plain = paper(options={})
    assert endings.flagged(plain, plain['content']) == []


def test_a_rewritten_part_is_kept_only_with_its_numbers_and_length():
    before = {'id': 'introduction', 'body': MONOTONE}
    assert endings.kept(before, {'id': 'introduction', 'body': VARIED})
    assert not endings.kept(before, {'id': 'introduction', 'body': VARIED.replace('2023', '2022')})
    assert not endings.kept(before, {'id': 'introduction', 'body': VARIED + ' ' + VARIED})
    assert not endings.kept(before, {'id': 'introduction', 'body': ''})
    # A history part whose past -di all became -gan has a new sameness, and is put back; -adi falling is kept.
    history = ('Temur 1370-yilda hokimiyatni qo‘lga oldi. U poytaxtni Samarqandga ko‘chirdi. Shaharda yangi '
               'masjidlar qurildi. Savdo yo‘llari qayta tiklandi. Hunarmandlar turli o‘lkalardan keltirildi. '
               'Samarqand tez orada katta markazga aylandi.')
    gan = ('Temur 1370-yilda hokimiyatni qo‘lga olgan. U poytaxtni Samarqandga ko‘chirgan. Shaharda yangi '
           'masjidlar qurilgan. Savdo yo‘llari qayta tiklangan. Hunarmandlar turli o‘lkalardan keltirilgan. '
           'Samarqand tez orada katta markazga aylangan.')
    assert not endings.kept({'id': 'chapter', 'body': history}, {'id': 'chapter', 'body': gan})
    assert endings.kept({'id': 'chapter', 'body': MONOTONE + ' ' + MONOTONE},
                        {'id': 'chapter', 'body': MONOTONE + ' ' + VARIED}), '-adi still most, but fewer'


def test_vary_sends_the_monotone_parts_once_and_puts_back_what_did_not_hold(monkeypatch):
    data = paper()
    calls = []

    def repair(config, data, content, report, **kwargs):
        calls.append((report, kwargs))
        rewritten = {'introduction': VARIED, 'section_b': VARIED.replace('2023', '2020') * 2}
        return {**content, 'sections': [{**s, 'heading': 'Changed', 'body': rewritten[s['id']]}
                                        if s['id'] in rewritten else s for s in content['sections']]}, 'repaired'
    monkeypatch.setattr(quality, 'repair', repair)
    content, changed = endings.vary({}, data, data['content'], job=None)
    (report, kwargs), = calls
    assert report.to_repair() == ['introduction', 'section_b'] and report.issues == {endings.CODE: report.to_repair()}
    assert report.endings == {'introduction': endings.counts(MONOTONE),
                              'section_b': endings.counts(MONOTONE + '\n' + MONOTONE)}
    # "Asboblar muntazam tekshiriladi." is too short to count as a sentence.
    assert endings.counts(MONOTONE) == {'words': len(MONOTONE.split()), 'sentences': 6, 'alike': 6, 'passive': 5,
                                        'last': ['hisoblanadi', 'yig‘iladi', 'qiyoslanadi', 'tanlanadi',
                                                 'chiqariladi', 'iboratdir']}
    assert kwargs['key_suffix'] == '-endings' and kwargs['provider'] == 'openai_endings'
    assert changed == ['introduction']
    sections = {s['id']: s for s in content['sections']}
    assert sections['introduction'] == {'id': 'introduction', 'heading': 'Kirish', 'body': VARIED}, 'its heading kept'
    assert sections['section_b']['body'] == MONOTONE + '\n' + MONOTONE, 'a lost number puts the part back'


@pytest.mark.parametrize('outcome', ['failed', 'no_time', None])
def test_vary_leaves_the_paper_as_it_was_when_the_call_does_not_repair(monkeypatch, outcome):
    data = paper()
    monkeypatch.setattr(quality, 'repair', lambda config, data, content, report, **kwargs: (content, outcome))
    assert endings.vary({}, data, data['content'], job=None) == (data['content'], [])


def test_the_repair_request_names_each_parts_endings_and_length():
    report = quality.Report(issues={endings.CODE: ['introduction', 'section_b']},
                            endings={'introduction': endings.counts(MONOTONE), 'section_b': endings.counts(VARIED)})
    text = quality.request_text(report, 'uz', 'pdf', ['introduction', 'section_b'])
    assert ('introduction: 6 of its 6 sentences end on -adi, -di or -dir, 5 of them passive (its sentences now end: '
            'hisoblanadi, yig‘iladi, qiyoslanadi, tanlanadi, chiqariladi, iboratdir), about '
            f'{len(MONOTONE.split())} words; section_b: 2 of its 6 sentences') in text
    assert '-moqda' in text and 'Keep every fact, name, number, term, ____ and citation' in text
