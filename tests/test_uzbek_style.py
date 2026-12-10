"""A new Uzbek PDF whose prose reads as machine text has those parts written again once by an editor's call
(apps/studio/uzbek_style.py)."""
import pytest

from apps.studio import provider, quality, uzbek_style
from apps.studio.domain import DOCUMENT, unpack
from tests.test_generation_quality import customer, delivered, model, reply, run, sent, usage  # noqa: F401
from tests.test_prompt_assembly import draft, repairing
from tests.test_provider_contract import CONFIG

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
# Endings that vary, every sentence five to seven words long: the even beat of the model's Uzbek, told to the writer
# (language.PROSE) but no reason to send a part, since the rewrite never varied it.
EVEN = ('Suv tanqisligi mintaqada tobora sezilarli bo‘lib bormoqda. Daryolar suvi yozda ancha kamayib ketgan. '
        'Fermerlar tomchilatib sug‘orishga asta-sekin o‘tishmoqda. Bu usul suvni ancha tejashga yordam beradi. '
        'Yangi nasoslar elektr sarfini ham kamaytirgan. Hokimlik yangi loyihalar uchun kredit ajratdi. '
        'Natijada hosildorlik oldingidan biroz oshgan. Mutaxassislar tajribani boshqa tumanlarga yoymoqchi.')
# Every sentence opened with Bu, Shu or Ushbu.
POINTED = ('Bu loyiha shahar chekkasidagi uchta mahallani qamrab oladi. Shu hududlarda suv quvurlari eskirgan. '
           'Ushbu muammo o‘n yildan beri hal qilinmagan. Mahalla faollari hokimlikka bir necha bor murojaat '
           'qilishgan. Bu safar ishlar bahorda boshlanishi rejalashtirilgan. Quvurlarning umumiy uzunligi qirq '
           'kilometrdan oshadi.')
# Two stock phrases in one paragraph.
STOCK = ('Bugungi kunda raqamli to‘lovlar keng tarqalgan. Ular savdoni tezlashtirishga xizmat qiladi. Do‘konlar '
         'naqd puldan voz kechmoqda. Xaridorlar ilovalar orqali to‘lashni afzal ko‘rishadi. Banklar yangi '
         'xizmatlarni joriy etgan. Soliq idorasi ham bu jarayonni qo‘llab-quvvatlamoqda.')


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


def plain(locale='uz', **more):
    """A PDF without a category: its pages, one with a table, and its sources."""
    sections = [{'id': 's1', 'heading': 'Kirish', 'body': MONOTONE},
                {'id': 's2', 'heading': 'Monitoring bosqichlari', 'body': VARIED},
                {'id': 's3', 'heading': 'Ko‘rsatkichlar', 'body': MONOTONE, 'layout': 'table',
                 'columns': ['Ko‘rsatkich', 'Qiymat'], 'items': [{'label': 'Havo', 'text': 'yaxshi', 'value': ''}]},
                {'id': 's4', 'heading': 'Suv tejash', 'body': EVEN},
                {'id': 's5', 'heading': 'Foydalanilgan adabiyotlar', 'body': MONOTONE}]
    data = {'output_locale': locale, 'output_format': 'pdf', 'prompt': 'Ekologik monitoring haqida maqola',
            'options': {}, 'content': {'title': '', 'sections': sections, 'questions': [], 'citations': []}}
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
    assert uzbek_style.ending(sentence) == form


def test_a_part_reads_as_machine_text_by_its_endings_lengths_openers_or_stock_phrases():
    assert uzbek_style.problems(MONOTONE) == ['endings']
    assert uzbek_style.problems(VARIED) == []
    assert uzbek_style.problems('. '.join(MONOTONE.split('. ')[:4]) + '.') == [], 'too few sentences to judge'
    # Five in a row on a verb is monotone, however the rest end.
    assert uzbek_style.monotone(VARIED + ' ' + '. '.join(MONOTONE.split('. ')[1:6]) + '.')
    assert uzbek_style.problems(EVEN) == [], 'even lengths alone are not sent'
    assert uzbek_style.problems(POINTED) == ['openers']
    assert uzbek_style.problems(STOCK) == ['stock']
    # Enumerators open sentences in turn by design.
    assert uzbek_style.problems('Birinchidan, suv tejaladi va hosil oshadi. Ikkinchidan, elektr sarfi kamaygan. '
                                'Uchinchidan, fermerlar yangi texnikani o‘rganishmoqda. To‘rtinchidan, '
                                'tuproq sho‘rlanishi sekinlashgan. Fermer xo‘jaliklari bu tajribani '
                                'qo‘llab-quvvatlagan. '
                                'Hokimlik keyingi yil yana kredit ajratishni rejalashtirmoqda.') == []


def test_only_a_new_uzbek_pdfs_own_prose_is_flagged():
    data = paper()
    assert uzbek_style.flagged(data, data['content']) == ['introduction', 'section_b'], 'never the sources'
    assert uzbek_style.flagged(paper('ru'), paper('ru')['content']) == []
    changed = paper(revision={'request': 'Kengaytiring'})
    assert uzbek_style.flagged(changed, changed['content']) == [], 'a change keeps every page it does not touch'
    document = plain()
    assert uzbek_style.flagged(document, document['content']) == ['s1'], 'never a table or the sources'
    assert uzbek_style.flagged(plain('en'), plain('en')['content']) == []
    deck = plain(output_format='pptx')
    assert uzbek_style.flagged(deck, deck['content']) == []


def test_a_rewritten_part_is_kept_only_with_its_numbers_and_length():
    before = {'id': 'introduction', 'body': MONOTONE}
    assert uzbek_style.kept(before, {'id': 'introduction', 'body': VARIED})
    assert not uzbek_style.kept(before, {'id': 'introduction', 'body': VARIED.replace('2023', '2022')})
    assert not uzbek_style.kept(before, {'id': 'introduction', 'body': VARIED + ' ' + VARIED})
    assert not uzbek_style.kept(before, {'id': 'introduction', 'body': ''})
    # A history part whose past -di all became -gan has a new sameness, and is put back; -adi falling is kept.
    history = ('Temur 1370-yilda hokimiyatni qo‘lga oldi. U poytaxtni Samarqandga ko‘chirdi. Shaharda yangi '
               'masjidlar qurildi. Savdo yo‘llari qayta tiklandi. Hunarmandlar turli o‘lkalardan keltirildi. '
               'Samarqand tez orada katta markazga aylandi.')
    gan = ('Temur 1370-yilda hokimiyatni qo‘lga olgan. U poytaxtni Samarqandga ko‘chirgan. Shaharda yangi '
           'masjidlar qurilgan. Savdo yo‘llari qayta tiklangan. Hunarmandlar turli o‘lkalardan keltirilgan. '
           'Samarqand tez orada katta markazga aylangan.')
    assert not uzbek_style.kept({'id': 'chapter', 'body': history}, {'id': 'chapter', 'body': gan})
    assert uzbek_style.kept({'id': 'chapter', 'body': MONOTONE + ' ' + MONOTONE},
                            {'id': 'chapter', 'body': MONOTONE + ' ' + VARIED}), '-adi still most, but fewer'


def test_vary_sends_the_flagged_parts_once_and_puts_back_what_did_not_hold(monkeypatch):
    data = paper()
    calls = []

    def repair(config, data, content, report, **kwargs):
        calls.append((report, kwargs))
        rewritten = {'introduction': VARIED, 'section_b': VARIED.replace('2023', '2020') * 2}
        return {**content, 'sections': [{**s, 'heading': 'Changed', 'body': rewritten[s['id']]}
                                        if s['id'] in rewritten else s for s in content['sections']]}, 'repaired'
    monkeypatch.setattr(quality, 'repair', repair)
    content, changed = uzbek_style.vary({}, data, data['content'], job=None)
    (report, kwargs), = calls
    assert report.to_repair() == ['introduction', 'section_b']
    assert report.issues == {uzbek_style.CODE: report.to_repair()}
    assert report.style == {'introduction': {**uzbek_style.counts(MONOTONE), 'problems': ['endings']},
                            'section_b': {**uzbek_style.counts(MONOTONE + '\n' + MONOTONE), 'problems': ['endings']}}
    # "Asboblar muntazam tekshiriladi." is too short to count as a sentence.
    read = uzbek_style.counts(MONOTONE)
    assert {key: read[key] for key in ('words', 'sentences', 'alike', 'passive', 'run', 'last')} == {
        'words': len(MONOTONE.split()), 'sentences': 6, 'alike': 6, 'passive': 5, 'run': 6,
        'last': ['hisoblanadi', 'yig‘iladi', 'qiyoslanadi', 'tanlanadi', 'chiqariladi', 'iboratdir']}
    assert kwargs['key_suffix'] == '-style' and kwargs['provider'] == 'openai_style'
    assert changed == ['introduction']
    sections = {s['id']: s for s in content['sections']}
    assert sections['introduction'] == {'id': 'introduction', 'heading': 'Kirish', 'body': VARIED}, 'its heading kept'
    assert sections['section_b']['body'] == MONOTONE + '\n' + MONOTONE, 'a lost number puts the part back'


@pytest.mark.parametrize('outcome', ['failed', 'no_time', None])
def test_vary_leaves_the_document_as_it_was_when_the_call_does_not_repair(monkeypatch, outcome):
    data = plain()
    monkeypatch.setattr(quality, 'repair', lambda config, data, content, report, **kwargs: (content, outcome))
    assert uzbek_style.vary({}, data, data['content'], job=None) == (data['content'], [])


def test_vary_never_fails_a_job(monkeypatch):
    data = plain()

    def broken(*args, **kwargs):
        raise RuntimeError('provider down')
    monkeypatch.setattr(quality, 'repair', broken)
    assert uzbek_style.vary({}, data, data['content'], job=None) == (data['content'], [])


def test_the_request_names_each_parts_own_faults_and_length():
    read = {sid: {**uzbek_style.counts(text), 'problems': uzbek_style.problems(text)}
            for sid, text in (('s1', MONOTONE), ('s6', POINTED), ('s7', STOCK))}
    report = quality.Report(issues={uzbek_style.CODE: list(read)}, style=read)
    text = quality.request_text(report, 'uz', 'pdf', list(read))
    assert (f's1 (about {len(MONOTONE.split())} words): 6 of its 6 sentences end on -adi, -di or -dir, 5 of them '
            'passive (they now end: hisoblanadi, yig‘iladi, qiyoslanadi, tanlanadi, chiqariladi, iboratdir)') in text
    assert 's6 (about' in text and '4 sentences open the same way' in text
    assert 's7 (about' in text and 'stock phrases: "bugungi kunda", "xizmat qiladi"' in text
    assert 'Each part keeps within a tenth of the words given for it' in text
    assert 'never into a new fact or a sentence that only fills space' in text
    assert 'Keep every fact, name, number, term, ____ and citation' in text
    # Each fault named is told what to do about it, in numbers.
    for told in ('change the ending of at least every other sentence', 'at most one in ten with Bu, Shu or Ushbu',
                 'reword each one named, never drop its sentence'):
        assert told in text
    only = quality.request_text(quality.Report(issues={uzbek_style.CODE: ['s7']}, style={'s7': read['s7']}), 'uz',
                                'pdf', ['s7'])
    assert 'reword each one named' in only and 'every other sentence' not in only and 'Openers:' not in only


def test_only_the_editorial_call_is_told_how_a_native_editor_reads_uzbek():
    """A plain PDF's repair, as a category paper's (tests/test_category_prompts_pdf.py), gains EDITING when `_style`."""
    data = draft(5, 'pdf')
    data['output_locale'] = 'uz'
    data = repairing(data, ['s1'])
    plain_body = provider.request_body(CONFIG, data, DOCUMENT)
    told = provider.request_body(CONFIG, {**data, '_style': True}, DOCUMENT)
    assert uzbek_style.EDITING not in plain_body['input']
    assert sent(told)['writing_guidance'] == sent(plain_body)['writing_guidance'] + ' ' + uzbek_style.EDITING
    assert told['instructions'] == plain_body['instructions'] and '_style' not in told['input']


@pytest.mark.django_db
def test_a_plain_uzbek_pdf_that_reads_as_machine_text_is_delivered_rewritten(customer, monkeypatch):
    pages = {'s1': {'heading': 'Kirish', 'body': MONOTONE}, 's2': {'heading': 'Bosqichlar', 'body': VARIED}}

    def answer(body, number):
        revision = sent(body).get('revision') or {}
        if 'how their Uzbek reads' in revision.get('request', ''):
            return reply(body, {'s1': {'heading': 'Boshqa sarlavha', 'body': VARIED}})
        return reply(body, pages, title='Ekologik monitoring')
    requests = model(monkeypatch, answer)
    job, authored = run(customer, 'Ekologik monitoring haqida ikki betlik maqola', feature='ai.pdf_topic',
                        locale='uz', pages=2, key='uzbek-style-plain')
    assert job.status == 'succeeded', job.error_code
    edits = [body for body in requests if sent(body).get('revision')]
    assert len(edits) == 1 and sent(edits[0])['revision']['selected_section_ids'] == ['s1']
    assert sent(edits[0])['writing_guidance'].endswith(uzbek_style.EDITING)
    stored = unpack(authored.encrypted_data)['content']['sections']
    assert stored[0] == {**stored[0], 'heading': 'Kirish', 'body': VARIED}, 'its heading kept'
    assert 'iboratdir' not in delivered(job) and 'tashkil topgan' in delivered(job)
    assert ('openai_style', 'succeeded') in usage(job)


@pytest.mark.django_db
def test_an_uzbek_pdf_that_reads_well_is_sent_nowhere(customer, monkeypatch):
    requests = model(monkeypatch, lambda body, number: reply(body, {
        's1': {'heading': 'Kirish', 'body': VARIED}, 's2': {'heading': 'Suv tejash', 'body': EVEN}}))
    job, _ = run(customer, 'Ekologik monitoring haqida ikki betlik maqola', feature='ai.pdf_topic', locale='uz',
                 pages=2, key='uzbek-style-varied')
    assert job.status == 'succeeded', job.error_code
    assert not [body for body in requests if sent(body).get('revision')]
    assert not [row for row in usage(job) if row[0] == 'openai_style']
