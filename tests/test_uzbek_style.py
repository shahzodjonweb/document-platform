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


# Filler a native editor cuts: a noun chain, the empty copula, an announcing phrase, an empty intensifier.
PADDED = ('Suv taʼminoti tizimini nazorat qilish ishlari hokimlik tomonidan amalga oshiriladi. Taʼkidlash lozimki, '
          'eski quvurlar shaharning asosiy muammosi hisoblanadi. Loyiha o‘ziga xos yondashuvni talab qilmoqda. '
          'Taʼmirlash 2025-yil bahorida boshlangan. Ustalar har kuni 300 metr quvur yotqizmoqda. Mahalla '
          'aholisi ishlarning borishidan xabardor.')
# The same page as Tashkent says it: a speech form and street Russian a reader in Xorazm may not read as written.
STREET = ('Avtobus ostanovkada to‘xtamadi, chunki svet o‘chgan edi. Haydovchi uje yo‘lga chiqqan. Spravkani ertaga '
          'opke, dedi dispetcher.')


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


def test_filler_a_native_editor_would_cut_is_counted_whichever_apostrophe_it_is_typed_with():
    assert uzbek_style.counts(PADDED)['filler'] == {'amalga oshir': 1, 'hisoblanadi': 1, 'taʼkidlash lozim': 1,
                                                    'o‘ziga xos': 1}
    assert uzbek_style.problems(PADDED) == ['filler']
    typed = PADDED.replace('ʼ', '’').replace('‘', "'")
    assert uzbek_style.counts(typed)['filler'] == uzbek_style.counts(PADDED)['filler']
    assert uzbek_style.problems(VARIED) == [] and uzbek_style.counts(VARIED)['filler'] == {}
    # One "hisoblanadi" is no reason to send a page.
    assert uzbek_style.problems(MONOTONE) == ['endings']


def test_words_a_reader_outside_tashkent_may_not_read_are_named_with_the_literary_word():
    assert uzbek_style.regional(STREET) == {'ostanovkada': 'bekat', 'svet': 'elektr yoki chiroq',
                                            'uje': 'allaqachon', 'opke': 'olib kel'}
    # One such word is a fault in a part of any length.
    assert uzbek_style.problems(STREET) == ['regional']
    assert uzbek_style.regional('U hozir kevotti, biz esa ishlavommiz.') == {
        'kevotti': uzbek_style.SPEECH_FORM, 'ishlavommiz': uzbek_style.SPEECH_FORM}
    # A name, a word shown in quotation marks and a word that only begins alike are not read.
    for fine in ('Svetlana svetoforda kutdi.', 'Buyurtma Zakaz.uz ilovasida berildi.',
                 'Toshkentda «ostanovka» deyishadi, adabiy tilda esa bekat.', 'U "uje" so‘zini tushunmadi.',
                 'Kereyitlar xoni manga kitobini o‘qidi.', 'Maktab oshxonasi ikkinchi qavatda joylashgan.'):
        assert uzbek_style.regional(fine) == {}, fine
    assert uzbek_style.regional('Spravka ertaga tayyor bo‘ladi.') == {}, 'a capital is read as a name'


def test_speech_is_not_judged_where_it_is_the_subject():
    document = plain()
    document['content']['sections'][1]['body'] = VARIED + ' ' + STREET
    assert uzbek_style.flagged(document, document['content']) == ['s1', 's2']
    for prompt in ('Toshkent shevasi haqida maqola', 'Rus tili darsi: kundalik so‘zlar', 'Yoshlar jargoni'):
        about = plain(prompt=prompt)
        about['content']['sections'][1]['body'] = VARIED + ' ' + STREET
        assert not uzbek_style.speech_judged(about)
        assert uzbek_style.flagged(about, about['content']) == ['s1'], prompt
    assert uzbek_style.speech_judged(plain())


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


def test_a_plain_document_keeps_an_editors_cut_and_a_paper_its_length():
    """The owner's rule 1: an editor cuts the filler, never a sentence or a number."""
    loose = ('Ish kuni har doim ertalab soat 9:00 da boshlanadi va kechqurun soat 18:00 da tugaydi. Shu sababdan '
             'kundalik rejalaringizni ana shu belgilangan vaqt oralig‘iga moslab tuzishingiz maqsadga muvofiq. '
             'Tushlik uchun esa har kuni soat 13:00 dan 14:00 gacha bo‘lgan vaqt ajratib qo‘yilgan. Ofisimiz '
             'binoning 3-qavatida joylashgan bo‘lib, u yerga lift orqali chiqish mumkin.')
    # Every sentence and number still there, about a fifth of the words gone.
    cut = ('Ish kuni ertalab soat 9:00 da boshlanadi va kechqurun soat 18:00 da tugaydi. Shu sababdan kundalik '
           'rejalaringizni belgilangan vaqtga moslab tuzing. Tushlik uchun har kuni soat 13:00 dan 14:00 gacha '
           'vaqt ajratilgan. Ofisimiz binoning 3-qavatida joylashgan, u yerga lift orqali chiqiladi.')
    # Half the words gone: more than any editor's cut.
    deep = ('Ish kuni 9:00 da boshlanib, 18:00 da tugaydi. Rejangizni shunga moslang. Tushlik 13:00 dan 14:00 '
            'gacha. Ofis 3-qavatda.')
    before = {'id': 's1', 'body': loose}
    gone = 1 - len(cut.split()) / len(loose.split())
    assert uzbek_style.LENGTH_DRIFT < gone <= uzbek_style.EDITORS_CUT, gone
    assert 1 - len(deep.split()) / len(loose.split()) > uzbek_style.EDITORS_CUT
    assert not uzbek_style.kept(before, {'id': 's1', 'body': cut}), 'a paper part keeps its length'
    assert uzbek_style.kept(before, {'id': 's1', 'body': cut}, cut=uzbek_style.EDITORS_CUT)
    assert not uzbek_style.kept(before, {'id': 's1', 'body': deep}, cut=uzbek_style.EDITORS_CUT), 'cut too deep'
    assert not uzbek_style.kept(before, {'id': 's1', 'body': cut.replace('3-qavatida', '4-qavatida')},
                                cut=uzbek_style.EDITORS_CUT), 'a number changed'
    # The same share of words gone by dropping sentences is a loss, not a cut.
    said = [f'Hokimlik shu yili {word} mahallada yangi quvur yotqizdi.' for word in (
        'birinchi', 'ikkinchi', 'uchinchi', 'to‘rtinchi', 'beshinchi', 'oltinchi', 'yettinchi', 'sakkizinchi',
        'to‘qqizinchi', 'o‘ninchi')]
    ten, eight = ' '.join(said), ' '.join(said[:8])
    assert uzbek_style._said(ten) == 10 and uzbek_style._said(eight) == 8
    assert not uzbek_style.kept({'id': 's1', 'body': ten}, {'id': 's1', 'body': eight}, cut=uzbek_style.EDITORS_CUT)
    trimmed = ten.replace('shu yili ', '')
    assert uzbek_style._said(trimmed) == 10
    assert uzbek_style.kept({'id': 's1', 'body': ten + ' ' + ten}, {'id': 's1', 'body': ten + ' ' + trimmed},
                            cut=uzbek_style.EDITORS_CUT)
    # Only a document without a category is told it may come back shorter.
    read = {'s1': {**uzbek_style.counts(MONOTONE), 'problems': ['endings'], 'cut': True}}
    flows = quality.request_text(quality.Report(issues={uzbek_style.CODE: ['s1']}, style=read), 'uz', 'pdf', ['s1'])
    assert 'a part may come back up to a fifth shorter' in flows and 'within a tenth' not in flows
    assert 'Every sentence stays and says what it said' in flows


def test_vary_tells_a_plain_documents_parts_they_may_keep_an_editors_cut(monkeypatch):
    seen = []

    def repair(config, data, content, report, **kwargs):
        seen.append(report)
        return content, None
    monkeypatch.setattr(quality, 'repair', repair)
    for data in (plain(), paper()):
        uzbek_style.vary({}, data, data['content'], job=None)
    flows, rows = seen
    assert all(part.get('cut') for part in flows.style.values())
    assert not any('cut' in part for part in rows.style.values())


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
    assert 'Filler:' not in text and 'Words:' not in text


def test_the_request_names_filler_and_regional_words_and_what_to_write():
    """The owner's rules 1 and 3 (2026-12-22), in the editor's request: the cut never shortens the part."""
    read = {sid: {**uzbek_style.counts(body), 'problems': uzbek_style.problems(body)}
            for sid, body in (('s1', PADDED), ('s2', STREET))}
    text = quality.request_text(quality.Report(issues={uzbek_style.CODE: list(read)}, style=read), 'uz', 'pdf',
                                list(read))
    assert ('filler: "amalga oshir", "hisoblanadi", "taʼkidlash lozim", "o‘ziga xos"') in text
    assert (f's2 (about {len(STREET.split())} words): words a reader outside Tashkent may not read as written: '
            '"ostanovkada" (write bekat), "svet" (write elektr yoki chiroq), "uje" (write allaqachon), "opke" (write '
            'olib kel)') in text
    for told in ('Filler: cut it as a native Uzbek editor would, and spend the room on the part\'s own points',
                 '"Toshkent — poytaxt", not "Toshkent poytaxt hisoblanadi"',
                 'Every number, date, name, condition and limit stays as it is',
                 'Words: every region must read each word alike',
                 'Each part keeps within a tenth of the words given for it'):
        assert told in text, told
    assert 'Endings:' not in text and 'Stock phrases:' not in text


def test_the_writer_and_the_editor_are_told_the_three_rules():
    """De-robotize, register and edge cases: every Uzbek call that writes prose, never a CV or another language."""
    from apps.studio import language
    told = language.instructions('uz')
    for rule in (language.FILLER, language.REGISTER, language.CLEAR):
        assert rule in told and rule not in language.instructions('uz', prose=False)
        assert rule not in language.instructions('ru') and rule not in language.instructions('en')
    assert 'cutting a fifth of a draft as filler' in language.FILLER
    assert 'never touches a number, date, name, condition or limit the description gives' in language.FILLER
    assert 'the polite everyday Uzbek of a good support agent, not formal written Uzbek' in language.REGISTER
    assert 'with exactly the same meaning' in language.REGISTER and 'Academic work keeps' in language.REGISTER
    for edge in ('a pronoun (u, bu, ular, uning) stands only where one noun alone can be meant',
                 '"talabaning daftari", not "talabani daftari"', 'a reader far from Tashkent'):
        assert edge in language.CLEAR
    # The editor cuts filler without shortening, names the noun, mends the ending and the word; the register is the
    # writer's alone, or the pages it was sent would read in another voice than the rest.
    for edit in ('Cut filler as that editor does, with every number, date, name, condition and limit kept',
                 'A pronoun (u, bu, ular, uning) that could mean two nouns gives way to the noun',
                 '-ning for the owner, -ni for the object', 'kelyapti, not kevotti; bekat, not ostanovka',
                 'The register stays the part\'s own.'):
        assert edit in uzbek_style.EDITING, edit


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
