"""What is counted in the text of an Uzbek deck (apps/studio/deck_checks.py): each fault blind reviewers named in
customers' decks is found where it stands, and good Uzbek is left alone."""
import time

import pytest

from apps.studio import deck_checks, layouts, strategies, uzbek


def slide(name, heading='', body='', notes='', layout='paragraph', items=(), columns=()):
    return {'id': name, 'heading': heading, 'body': body, 'notes': notes, 'layout': layout, 'items': list(items),
            'columns': list(columns)}


def item(label='', text='', value=''):
    return {'label': label, 'text': text, 'value': value}


# A deck on tea a reader would pass: every slide tells its own thing, the notes tell what the slide does not.
TEA = [
    slide('cover', 'Choy yo‘li', 'Botanika kafedrasi', layout='cover'),
    slide('kinds', 'Ko‘k choy ham, qora choy ham bitta butadan olinadi',
          'Camellia sinensis bargidan ikkala choy ham tayyorlanadi, farqi ishlov berishda. Ko‘k choy uchun barg uzilgach '
          'darrov qizdiriladi.\nQora choyda esa barg so‘litilib eziladi: shirasi havoda qorayib, hidi o‘zgaradi.',
          'Kesilgan olmaning qorayishini hamma ko‘rgan, bargdagi o‘zgarish ham shunga yaqin. Issiqda ferment faolligini '
          'yo‘qotgani uchun qizdirilgan barg yashil qoladi. Bitta plantatsiya ikkala navni ham bera oladi, lekin yirik '
          'bargli Assam navi odatda qora choyga ketadi.'),
    slide('road', 'Choy Yevropaga dengiz orqali yetib bordi',
          'Gollandiyalik savdogarlar 1610-yilda Yaponiyadan birinchi yukni Amsterdamga olib keldi.\nLondonda u 1657-yildan '
          'Tomas Garvey qahvaxonasida sotila boshlagan, qirq yil o‘tib esa bojxona daromadining sezilarli qismiga aylangan.',
          'Garvey peshtaxtasiga choyning o‘n to‘rtta foydasini yozib qo‘ygan ekan. Bir funti hunarmandning ikki oylik '
          'maoshiga teng bo‘lgani uchun uni qulfli qutida saqlashgan. Narx faqat 1784-yilda, soliq 119 foizdan 12,5 foizga '
          'tushirilgach arzonlashdi va kontrabanda bir yilda tugadi.'),
    slide('end', 'Xulosa: choyning ta’mini ishlov, narxini yo‘l belgilagan',
          'Bitta bargdan ikki xil ichimlik chiqishi zavodga, uning zodagonlar dasturxonidan oddiy uyga tushishi esa '
          'soliqqa bog‘liq bo‘lib chiqdi.\nIkkala tarix ham bargning o‘zi emas, odamlar u bilan nima qilgani haqida.',
          'Kimdir iqlim ham taʼsir qiladi deyishi mumkin. To‘g‘ri, tog‘da o‘sgan barg sekin yetiladi va xushbo‘y bo‘ladi, '
          'biroq uni noto‘g‘ri qizdirsangiz, bu farq yo‘qoladi. Xitoyliklar shuning uchun bargni terilgan kuniyoq '
          'tovaga solishadi.'),
]


def deck(*slides):
    return {'title': 'Choy', 'sections': [dict(one) for one in slides]}


def codes(content, name, **reading):
    return {code for code, _ in deck_checks.read(content, **reading).get(name, [])}


def with_slide(name, **changes):
    return deck(*({**one, **changes} if one['id'] == name else one for one in TEA))


def test_a_deck_a_reader_would_pass_has_nothing_to_read_again():
    assert deck_checks.read(deck(*TEA), ends='end') == {}


@pytest.mark.parametrize('subject', strategies.SAMPLES)
def test_the_samples_shown_to_the_writers_have_none_of_the_faults_they_are_told_to_avoid(subject):
    """A sample teaches its faults better than a rule forbids them."""
    sample = strategies.SAMPLES[subject]
    content = deck(TEA[0], slide('one', sample.heading, sample.slide, sample.notes), TEA[1])
    assert codes(content, 'one', lesson=subject == 'language') <= {'hedged'}
    assert deck_checks.foreign(f'{sample.heading}\n{sample.slide}\n{sample.notes}') == [] or subject == 'language'


@pytest.mark.parametrize('code, changes', [
    ('heading', {'heading': 'Asosiy maʼlumotlar'}),
    ('restated', {'body': 'Choy Yevropaga dengiz orqali yetib bordi. Uni savdogarlar kemada tashigan.\nLondonda u '
                          '1657-yildan qahvaxonada sotila boshlagan, narxi esa juda baland bo‘lgan.'}),
    ('labels', {'body': 'Sababi: choy quruqlikda namlanib buzilgan.\nNatijasi: savdogarlar kemani tanlagan.\n'
                        'Misol: 1610-yilda Amsterdamga birinchi yuk kelgan.'}),
    ('thin', {'body': 'Kemada tashilgan.'}),
    ('script', {'notes': TEA[2]['notes'] + ' Бу narx keyin tushdi.'}),
    ('caveat', {'body': TEA[2]['body'] + ' Bu yuk choyning Yevropadagi birinchi izi ekanini isbotlamaydi. Bu raqam ham uning '
                                         'qadrini to‘liq ko‘rsatmaydi.'}),
    ('advice', {'notes': TEA[2]['notes'] + ' Garvey yozganlarini boshqa manbalar bilan solishtirish kerak.'}),
    ('announced', {'notes': 'Bu slaydda choyning dengiz yo‘lini ko‘rib chiqamiz. ' + TEA[2]['notes']}),
    ('directed', {'notes': TEA[2]['notes'] + ' Talabalardan choy narxini so‘rang.'}),
    ('given', {'notes': TEA[2]['notes'] + ' Berilgan maʼlumotlarda kemaning nomi ko‘rsatilmagan.'}),
    ('note_thin', {'notes': 'Choy qimmat bo‘lgan.'}),
    ('tail', {'body': TEA[2]['body'].replace('aylangan.', 'aylangan. Bu esa savdoning ahamiyatini ko‘rsatadi.')}),
    ('stock', {'body': TEA[2]['body'] + ' Dengiz yo‘li savdoda muhim ahamiyat kasb etadi.'}),
    ('endings', {'body': 'Kema 1610-yilda Amsterdamga keldi. Savdogar yukni qahvaxonaga sotdi. Egasi uni qutiga '
                         'yashirdi. Xaridorlar navbatga turdi. Narx ikki barobar oshdi. Podsho soliqni ko‘tardi.'}),
    ('echoed', {'notes': 'Gollandiyalik savdogarlar birinchi yukni 1610-yilda Yaponiyadan Amsterdamga olib kelgan. '
                         'Londonda choy 1657-yildan Garvey qahvaxonasida sotila boshlagan. Qirq yil o‘tib u bojxona '
                         'daromadining sezilarli qismi edi.'}),
    ('repeated', {'body': 'Ko‘k choy uchun barg uzilgach darrov qizdiriladi, qora choy uchun barg so‘litilib eziladi.\n'
                          'Londonda u 1657-yildan Tomas Garvey qahvaxonasida sotila boshlagan.'}),
    ('blank', {'body': ''}),
])
def test_each_fault_is_found_where_it_stands(code, changes):
    content = with_slide('road', **changes)
    assert code in codes(content, 'road', ends='end')
    assert code not in codes(content, 'kinds', ends='end')


@pytest.mark.parametrize('sentence, again', [
    # Six of its eight words stand on the slide, then five of nine: what is new in it is worth saying.
    ('Gollandiyalik savdogarlar 1610-yilda birinchi yukni qimmat Yaponiyadan olishgan.', True),
    ('Gollandiyalik savdogarlar birinchi yukni qimmat va uzoq Yaponiyadan qiynalib olishgan.', False)])
def test_a_note_says_the_slide_again_when_two_words_in_three_are_the_slide_s(sentence, again):
    road = with_slide('road', notes=sentence)['sections'][2]
    said, read = deck_checks._echoed(road)
    assert read == 1 and bool(said) is again


@pytest.mark.parametrize('heading, again', [
    ('Birinchi choy yuki dengizdan Yevropaga keldi', True), ('Choy yuki Yevropaga birinchi marta keldi', True),
    ('Choy yuki Yaponiyadan olib kelindi', False), ('Yevropaga qahva choydan oldin keldi', False)])
def test_two_headlines_that_say_one_thing_are_named_on_the_later_slide(heading, again):
    """“The seller did not deliver the goods” stood over two slides of a case, one after the other (24 December 2026)."""
    content = with_slide('road', heading=heading)
    of_kinds = next(section for section in content['sections'] if section['id'] == 'kinds')
    of_kinds['heading'] = 'Birinchi choy yuki Yevropaga keldi'

    def twin(**how):
        return any('its headline says' in said for said in dict(deck_checks.read(content, **how)).get('road', ()) for said in said[1:])
    assert twin() is again and not twin(fixed=('road',)) and not twin(lesson=True)
    assert not any('its headline says' in said for _, said in deck_checks.read(content).get('kinds', ())), 'the earlier one stands'


def test_what_the_notes_tell_again_of_another_slide_is_said_to_stand_in_them():
    """There one sentence can go; on the slide it leaves a hole."""
    again = 'Londonda u 1657-yildan Tomas Garvey qahvaxonasida sotila boshlagan.'

    def told(**changes):
        # The road is told before the kinds are.
        content = with_slide('kinds', **changes)
        content['sections'][1:3] = reversed(content['sections'][1:3])
        return [said for code, said in deck_checks.read(content).get('kinds', ()) if code == 'repeated']
    [on_slide], [aloud] = told(body=f"{TEA[1]['body']}\n{again}"), told(notes=f"{TEA[1]['notes']} {again}")
    assert aloud == deck_checks.IN_NOTES + on_slide and on_slide.startswith('tells what road tells')


def test_one_remark_on_what_is_not_proved_is_let_be_and_the_next_is_named():
    content = deck(*TEA)
    for one in content['sections'][1:3]:
        one['notes'] += ' Bu hujjat choyning vatanini isbotlamaydi.'
    assert ('caveat' in codes(content, 'kinds'), 'caveat' in codes(content, 'road')) == (False, True)
    assert 'caveat' not in codes(content, 'road', warnings=deck_checks.LIMITS)


def test_a_lesson_tells_its_teacher_what_to_do():
    content = with_slide('road', notes=TEA[2]['notes'] + ' O‘quvchilardan narxini so‘rang. Bargni solishtirish kerak.')
    assert not {'directed', 'advice'} & codes(content, 'road', lesson=True)


def test_a_template_s_own_headline_is_not_judged():
    content = with_slide('road', heading='Asosiy maʼlumotlar')
    assert 'heading' not in codes(content, 'road', fixed=('road',))


def test_a_deck_on_the_past_says_when():
    content = with_slide('kinds', body=TEA[1]['body'])
    assert 'undated' in codes(content, 'kinds', dated=True) and 'undated' not in codes(content, 'road', dated=True)


def test_a_conclusion_that_tells_a_slide_again_or_brings_in_news_is_named():
    copied = with_slide('end', body='Gollandiyalik savdogarlar 1610-yilda birinchi yukni Amsterdamga olib keldi.\n'
                                    'Choyning ta’mini ishlov, narxini esa soliq belgilagan.')
    assert deck_checks.copied(copied, 'end') == ['Gollandiyalik savdogarlar 1610-yilda birinchi yukni Amsterdamga olib keldi.']
    assert 'copied' in codes(copied, 'end', ends='end')
    new = with_slide('end', body=TEA[3]['body'] + ' Hindistonda 1839-yilda Darjeeling bog‘lari ochildi.')
    assert deck_checks.novel(new, 'end') == ['Darjeeling', '1839']
    assert deck_checks.novel(deck(*TEA), 'end') == [] and deck_checks.copied(deck(*TEA), 'end') == []


def test_a_quotation_given_as_somebody_s_words_is_traced_to_a_text():
    said = 'Garvey “choy boshni yengil, ko‘ngilni sergak tutadi” deb yozgan.'
    content = with_slide('road', notes=TEA[2]['notes'] + ' ' + said)
    assert 'quoted' in codes(content, 'road', known='')
    assert 'quoted' not in codes(content, 'road', known='U: choy boshni yengil, ko‘ngilni sergak tutadi, degan.')
    # A term or a title in marks is nobody's words, and where quotations are not read nothing is said of them.
    assert deck_checks.untraced('“Osmon ostidagi eng yaxshi choy” navi shu yerdan.', '') == []
    assert 'quoted' not in codes(content, 'road')


def test_items_that_say_one_thing_are_named_and_a_comparison_s_equal_cells_are_not():
    cards = [item('Assam', 'Yirik bargidan achchiq qora choy olinadi'), item('Darjeeling', 'Yirik bargidan qora choy olinadi')]
    assert deck_checks.twins(slide('x', layout='cards', items=cards))
    assert not deck_checks.twins(slide('x', layout='comparison', items=cards, columns=['Nav', 'Choy']))
    assert not deck_checks.twins(slide('x', layout='cards', items=[cards[0], item('Xitoy', 'Mayda barg ko‘k choyga ketadi')]))


def test_a_card_with_a_title_alone_is_hollow_only_beside_full_ones():
    items = [item('Assam', 'Yirik barg'), item('Darjeeling')]
    assert deck_checks.hollow(slide('x', items=items)) == ['Darjeeling']
    assert deck_checks.hollow(slide('x', items=[item('Assam'), item('Darjeeling')])) == []


@pytest.mark.parametrize('heading, says', [
    ('Choy Yevropaga dengiz orqali yetib bordi', True), ('Muz — suvning qattiq holati', True),
    ('Ikkala tomonning haqi teng', True), ('Choy yo‘li', False), ('Ulug‘bek jadvali', False)])
def test_a_headline_that_claims_something_is_told_from_a_label(heading, says):
    assert deck_checks.claims(heading) is says


# ---------------------------------------------------------------- what code puts right itself


def test_an_outline_keeps_its_labels_alone():
    agenda = slide('plan', 'Reja', layout='agenda', items=[item('Barg', 'Ishlov haqida'), item('Yo‘l', 'Savdo haqida')])
    assert [one['text'] for one in deck_checks.plain_outline(agenda)['items']] == ['', '']
    assert deck_checks.plain_outline(TEA[1]) is TEA[1]
    unlabelled = {**agenda, 'items': [item('', 'Barg'), item('', 'Yo‘l')]}
    assert deck_checks.plain_outline(unlabelled) is unlabelled


def test_prose_in_one_block_is_set_as_two_paragraphs_between_its_sentences():
    block = slide('x', body=TEA[1]['body'].replace('\n', ' ') + ' Ulun choyda bu jarayon yarim yo‘lda to‘xtatiladi.')
    lines = deck_checks.opened(block)['body'].split('\n')
    assert len(lines) == 2 and all(line.endswith('.') for line in lines) and ' '.join(lines) == block['body']
    assert layouts.accepts('paragraph', deck_checks.opened(block), lines, 1, 4, False)
    # What is short, already open or a list stands as it is.
    for one in (TEA[1], slide('x', body='Barg uzilgach qizdiriladi. U yashil qoladi.'), {**block, 'layout': 'bullets'}):
        assert deck_checks.opened(one) is one


def test_a_thank_you_only_thanks_and_keeps_a_way_to_reach_the_speaker():
    said = slide('bye', 'Eʼtiboringiz uchun rahmat!', 'Eʼtiboringiz uchun rahmat\nSavollaringiz bormi?', layout='closing')
    assert deck_checks.plain_closing(said)['body'] == 'Savollaringiz bormi?'
    told = {**said, 'body': 'Choy Xitoydan Yevropaga dengiz orqali borgan va soliq tushgach oddiy xonadonlarga ham kirib '
                            'borgan ekan.\nSavollar uchun: @choy_kafedra'}
    assert deck_checks.plain_closing(told, deck='Choy Yevropaga Xitoydan dengiz orqali borgan. Soliq tushgach u oddiy '
                                                'xonadonlarga kirib borgan.')['body'] == 'Savollar uchun: @choy_kafedra'
    # A short line the deck has too is no summary of it.
    asked = {**said, 'body': 'Savollaringiz bormi?'}
    assert deck_checks.plain_closing(asked, deck='Savollaringiz bormi? Choy haqida so‘rang.') is asked
    assert deck_checks.plain_closing(TEA[1]) is TEA[1]


def test_a_sentence_of_the_notes_that_stands_on_the_slide_goes_while_enough_is_left():
    line = 'Londonda u 1657-yildan Tomas Garvey qahvaxonasida sotila boshlagan.'
    on_slide = slide('x', body=line, notes=line + ' ' + TEA[2]['notes'])
    assert line not in deck_checks.unsaid(on_slide)['notes']
    short = slide('x', body=line, notes=line + ' Narxi baland edi.')
    assert deck_checks.unsaid(short) is short


def test_a_deck_has_one_kind_of_quotation_marks():
    content = deck(TEA[0], slide('a', '«Oq choy» navi', 'Uni «kumush igna» deyishadi, "igna" shaklidan.',
                                 'Kitobda «“Oq choy” haqida» bob bor.', items=[item('«Nav»', '“barg”')]))
    one = deck_checks.one_quote(content)['sections'][1]
    assert one['heading'] == '“Oq choy” navi'
    assert one['body'] == 'Uni “kumush igna” deyishadi, “igna” shaklidan.'
    assert one['notes'] == 'Kitobda «“Oq choy” haqida» bob bor.', 'a mark inside another stays'
    assert one['items'][0]['label'] == '“Nav”'
    theirs = deck_checks.one_quote(content, own='«Oq choy» haqida taqdimot')['sections'][1]
    assert theirs['items'][0]['text'] == '«barg»' and theirs['heading'] == '«Oq choy» navi'
    code = deck(TEA[0], slide('a', 'Dastur', 'print("salom") buyrug‘i matnni chiqaradi, 5" ekran esa kichik.'))
    assert deck_checks.one_quote(code) == code
    assert deck_checks.one_quote(deck(TEA[0], slide('a', body='x = "a b"')), straight=False)['sections'][1]['body'] == 'x = "a b"'


@pytest.mark.parametrize('text, found', [
    ('Narx чухал bo‘ldi', ['чухал']), ('Ular белгилэв usulini qo‘llagan', ['белгилэв']),
    ('Bargda 2 foiz kofein bor', []), ('Camellia sinensis — choy butasi', [])])
def test_words_of_another_alphabet_are_found_in_uzbek_text(text, found):
    assert deck_checks.foreign(text) == found


# ---------------------------------------------------------------- slides that ask, and example sentences


@pytest.mark.parametrize('body, asked', [
    ('Choy qayerdan kelgan?\nNega qora choy qorayadi?\nQaysi biri qizdiriladi?', True),
    ('Bo‘sh joyni to‘ldiring.\nThis tea is ____ than that one.\nGreen tea is ____ in Japan.', True),
    ('Uchta gap yozing.\nIkkitasini savolga aylantiring.\nXatosini toping: He have tea.', True),
    ('Do you like tea? — Choyni yoqtirasizmi?\nIs it hot? — U issiqmi?\nSavolda yordamchi feʼl oldinga chiqadi.', False),
    ('Choy Xitoydan kelgan.\nNega qora choy qorayadi?', False),
    ('Kasalning tarixi bor.\nUning rangi yangi.\nBarg keng.', False), ('', False)])
def test_a_slide_that_asks_is_known_by_its_lines(body, asked):
    assert deck_checks.asks(slide('a', 'Choy', body, '')) is asked
    assert not deck_checks.asks({**slide('a', 'Choy', body, ''), 'layout': 'process'})


def test_a_headline_that_sets_a_task_is_known():
    assert all(map(deck_checks.orders, ('Bo‘sh joyni to‘ldiring', 'Xatoni toping', 'Gapni o‘zgartirib, shaklini tanlang')))
    assert not any(map(deck_checks.orders, ('Choy barggining rangi yangi', 'Barglar keng', 'Bahslar olimning', 'Choy Xitoydan keldi')))


@pytest.mark.parametrize('line', [
    'Matnni o‘qing', 'Rasmga qarang.', 'Tabiatni asrang!', 'Do‘stingizdan so‘rang:', 'Qoidani tushuning', 'QR-kodni skanerlang',
    'Javobni standartlashtiring', 'Bo‘sh joyga was yoki were yozing.', '“She is singing” gapini tarjima qiling', 'Bolalar, qaranglar!',
    'Chizmani telefonga ko‘chiring', 'Ikki guruhga xos so‘zlarni ajrating: ot, sifat'])
def test_an_order_is_one_whatever_its_verb(line):
    assert deck_checks.orders(line)


@pytest.mark.parametrize('line', [
    'Raqamli marketing', 'Kontent-marketing.', 'Moliyaviy monitoring', 'Avtomobil lizing', 'Bank skoring', 'Veb-sayt uchun xosting',
    'Universitetlar reytingi va reyting', 'Uning rangi: och jigarrang.', 'Bozorni o‘rganish: marketing.', 'Milliy ohang', 'Bir farsang',
    'Podsho so‘radi: sen kelding', 'Eng yirik xolding', 'Savollaringiz', 'Eʼtiboringiz:', 'I like swimming.', 'She enjoys reading.',
    'They are eating.', 'I am going.', 'Spelling: double the consonant', 'Arteriyaning devori tarang'])
def test_a_word_that_only_ends_like_an_order_is_none(line):
    """“Raqamli marketing” counted as a task, so the claim an editor put in its place was dropped without a word."""
    assert not deck_checks.orders(line)


def test_a_slide_of_english_examples_or_of_kinds_of_marketing_asks_nothing():
    for body in ('I like swimming.\nShe enjoys reading.\nThey hate waiting.', 'They are eating.\nI am going.\nShe is singing.',
                 'Tarmoqdagi SMM marketing.\nXatlar bilan email marketing.\nMaqolalar bilan kontent-marketing.'):
        assert not deck_checks.asks(slide('a', 'Choy', body, ''))


def test_each_example_sentence_of_a_lesson_stands_on_its_own_line_with_its_meaning():
    run = ('Is it hot? — U issiqmi? Yes, it is. — Ha, issiq. Do you like tea? — Choyni yoqtirasizmi? No, I don’t. — Yo‘q. '
           'I drink coffee. — Men qahva ichaman. Savolda feʼl oldinga chiqadi.')
    assert deck_checks.paired(slide('a', 'Savol', run, ''))['body'].split('\n') == [
        'Is it hot? — U issiqmi? Yes, it is. — Ha, issiq.', 'Do you like tea? — Choyni yoqtirasizmi? No, I don’t. — Yo‘q.',
        'I drink coffee. — Men qahva ichaman. Savolda feʼl oldinga chiqadi.']
    apart = slide('a', 'Qiyos', 'Uzun sifat oldidan “more” keladi: expensive — more expensive.\ncold — colder, old — older', '')
    assert deck_checks.paired(apart) == apart


# ---------------------------------------------------------------- what a slide draws


def rows(*cells):
    return [item(*one) for one in cells]


@pytest.mark.parametrize('layout, columns, said', [
    ('table', ('Ega', 'Shakl', 'Misol'), 'I was I was at home'), ('table', ('Ega', 'Shakl'), 'I was'),
    ('comparison', ('A', 'B'), 'I was I was at home'), ('cards', (), 'I was at home I was')])
def test_an_items_words_are_read_in_the_order_its_slide_draws_them(layout, columns, said):
    """A table read label, value, text had its columns "corrected" into one another in two finished lessons."""
    one = slide('s', 'Was va were', layout=layout, columns=columns, items=rows(('I', 'was', 'I was at home'), ('We', 'were', 'We were ill'),
                                                                               ('He', 'was', 'He was late')))
    assert deck_checks.shown(one)[0] == said


def test_a_body_beside_a_tables_cells_is_on_no_slide_and_goes_to_the_notes_while_there_is_room():
    cells = rows(('Mato', 'qizil qumtosh', 'kulrang slanes'), ('Uslub', 'mahalliy', 'yunoncha'))
    body = 'Ikkala maktab bir podsho homiyligida ishlagan.\nMato: qizil qumtosh, kulrang slanes.'
    one = slide('s', 'Ikki haykaltaroshlik maktabi', body, 'Birinchi haykal 1911-yilda topilgan.', 'comparison', cells, ('Mathura', 'Gandhara'))
    assert 'homiyligida' not in ' '.join(deck_checks.shown(one))
    set_ = deck_checks.settled(one)
    assert set_['body'] == '' and set_['items'] == cells
    assert set_['notes'] == 'Birinchi haykal 1911-yilda topilgan. Ikkala maktab bir podsho homiyligida ishlagan.'
    # No room in the notes: the words are kept where they are, and nothing counts them as shown.
    full = {**one, 'notes': 'Ustaxona haqida uzoq hikoya aytiladi. ' * 25}
    assert deck_checks.settled(full) == full


def test_items_beside_the_lines_of_a_list_become_its_lines():
    """An editor gave an exercise slide its task as the body and five exercises as items, and none was on the slide."""
    tasks = rows(('1', 'I ___ at home yesterday.'), ('2', 'They ___ late.'), ('3', 'She ___ ill.'), ('4', 'We ___ in Buxoro.'), ('5', 'It ___ cold.'))
    one = slide('s', 'Bo‘sh joyni to‘ldiring', 'Egani toping va was yoki were yozing.\nJuftlikda tekshiring.', layout='bullets', items=tasks)
    set_ = deck_checks.settled(one)
    assert set_['items'] == [] and set_['body'].split('\n') == [
        'Egani toping va was yoki were yozing. Juftlikda tekshiring.', 'I ___ at home yesterday.', 'They ___ late.', 'She ___ ill.',
        'We ___ in Buxoro.', 'It ___ cold.']
    # Items that say what the lines say, and slides that draw both, are left.
    same = slide('s', 'Uch belgi', 'Barg yashil.\nPoya tik.', layout='bullets', items=rows(('1', 'Barg yashil.'), ('2', 'Poya tik.')))
    assert deck_checks.settled(same)['body'] == 'Barg yashil.\nPoya tik.'
    term = slide('s', 'Poliz', 'Bobur uni bog‘ maʼnosida ishlatgan.', layout='definition', items=rows(('Poliz', 'ekin maydoni')))
    assert deck_checks.settled(term) == term and deck_checks.shown(term) == ['Bobur uni bog‘ maʼnosida ishlatgan.', 'Poliz ekin maydoni']


def test_the_marks_of_a_list_and_a_decimal_without_its_nought_are_not_set_as_they_were_typed():
    """“– Xlorofill …” stood in a paragraph as the dash of a list no slide had, and “p < .001” as English prints it."""
    made = deck_checks.settled(slide('a', 'Barg', '– Barg yashil.\n• Poya tik.\nIldiz yo‘g‘on.', 'Bog‘lanish r = .24, p < .001. Koeffitsiyent (.5) past.',
                                     items=[], columns=[]))
    assert made['body'] == 'Barg yashil.\nPoya tik.\nIldiz yo‘g‘on.'
    assert made['notes'] == 'Bog‘lanish r = 0,24, p < 0,001. Koeffitsiyent (0,5) past.'
    cells = deck_checks.settled(slide('a', 'Natija', layout='table', items=[item('Uyqu', 'r = .34'), item('Ekran', 'p < .05')], columns=['Omil', 'Bog‘lanish']))
    assert [one['text'] for one in cells['items']] == ['r = 0,34', 'p < 0,05']
    for kept in ('– Kecha qayerda eding?\n– Uyda edim.', '3 – 5 yil saqlanadi.\nBarg — o‘simlikning a’zosi.', 'Fayl kengaytmasi .7z yoki v1.2 bo‘ladi.',
                 '12.05.2024 kuni soat 10.30 da.', 'mil. avv. 5-asr, 2.5.1-bob'):
        assert deck_checks.settled(slide('a', 'Barg', kept))['body'] == kept


def test_the_third_slide_that_opens_on_the_same_two_words_is_named():
    """“Milodiy I–III asrlarda …” stood at the head of six slides of one deck."""
    years = [slide(f's{number}', f'{name} kemasi yo‘lga chiqdi', f'Taxminan 16{number}0-yilda {name} bandargohidan kema yo‘lga chiqqan, unda choy va '
                   'chinni bor edi; yo‘l olti oyga cho‘zilgan va dengizchilarning yarmi qaytmagan.') for number, name in enumerate(('Makao', 'Hirado', 'Bataviya', 'Surat'), 1)]
    years = [{**one, 'body': one['body'].replace('Taxminan 16', 'Taxminan milodiy 16')} for one in years]
    found = {name: [said for code, said in entries if code == 'opening'] for name, entries in deck_checks.read(deck(TEA[0], *years), notes=False).items()}
    assert not found.get('s1') and not found.get('s2') and all('“Taxminan milodiy …”' in found[name][0] for name in ('s3', 's4'))
    assert deck_checks.openings(deck(TEA[0], *years[:2])) == {}


def test_what_the_customer_gave_an_outline_and_a_thank_you_stays():
    """A council's speakers were taken off its agenda and a company's address off its last slide."""
    own = '1-chorak yakunlari to‘g‘risida, maʼruzachi G. Rahimova. Manzil: Buxoro shahri, Navoiy ko‘chasi 12-uy. Aloqa uchun: Dilnoza Karimova'
    agenda = slide('s', 'Kun tartibi', layout='agenda', items=rows(
        ('1-chorak yakunlari to‘g‘risida', 'Maʼruzachi: G. Rahimova'), ('Davomat', 'Darsga kelmaganlar soni kamaygani haqida qisqa so‘z')))
    assert [one['text'] for one in deck_checks.plain_outline(agenda, own)['items']] == ['Maʼruzachi: G. Rahimova', '']
    last = slide('s', 'Biz bilan bog‘laning', 'Manzil: Buxoro shahri, Navoiy ko‘chasi 12-uy\nAloqa uchun: Dilnoza Karimova\n'
                 'Telefon: +998 90 123 45 67', layout='closing')
    assert deck_checks.plain_closing(last, own) == last
    wish = slide('s', 'Bayram muborak!', 'Dasturxoningiz to‘kin, xonadoningiz tinch va farovon bo‘lsin, yangi yil hammamizga omad keltirsin!',
                 layout='closing')
    assert deck_checks.plain_closing(wish) == wish


def test_pairs_of_examples_too_many_for_a_slides_lines_stay_as_they_are():
    pairs = [f'It was number {number}. — Bu {number}-raqam edi.' for number in range(1, 9)]
    assert deck_checks.paired(slide('s', 'Misollar', ' '.join(pairs[:4])))['body'].split('\n') == pairs[:4]
    many = slide('s', 'Misollar', ' '.join(pairs))
    assert deck_checks.paired(many) is many


def test_the_questions_of_a_discussion_are_no_thank_you():
    asks = slide('s', 'Savol va muhokama', 'Choy bargi uzilgandan keyin nega bir necha soatda qorayib qoladi?\n'
                 'Ko‘k choy damlanganda nega yashil rangini uzoq saqlab turadi?', layout='closing')
    assert deck_checks.plain_closing(asks) is asks
    said = {**asks, 'body': asks['body'].replace('?', '.')}
    assert deck_checks.plain_closing(said)['body'] == said['body'].split('\n')[0], 'what only tells is one line'


def test_the_cells_of_a_table_and_the_events_of_a_timeline_are_no_row_of_like_endings():
    said = [f'{place} choy savdosi shu yili boshlandi.' for place in ('Amsterdamda', 'Londonda', 'Parijda', 'Bostonda', 'Buxoroda')]
    events = slide('s', 'Choyning yo‘li', '', TEA[2]['notes'], 'timeline', [item(f'{number}-bosqich', text, str(1600 + number)) for number, text in enumerate(said)])
    lines = slide('s', 'Choyning yo‘li', '\n'.join(said), TEA[2]['notes'], 'bullets')
    found = [{code for code, _ in deck_checks.read(deck(TEA[0], one, TEA[1])).get('s', ())} for one in (events, lines)]
    assert 'endings' not in found[0] and 'endings' in found[1]


def test_a_line_of_figures_beside_a_table_is_said_in_the_notes():
    table = slide('s', 'Ikki choy', '75 + 20 = 95', 'Suv qaynagach kutiladi.', 'table', [item('Ko‘k', '75 °C'), item('Qora', '96 °C')], ['Choy', 'Issiqlik'])
    assert deck_checks.settled(table)['notes'] == 'Suv qaynagach kutiladi. 75 + 20 = 95'


@pytest.mark.parametrize('typed, set_', [
    ("Fe'l 'was'ning shakli", "Feʼl 'was'ning shakli"), ("‘Were not’ning maʼnosi", '‘Were not’ning maʼnosi'), ("B'ning maʼnosi", 'Bʼning maʼnosi'),
    ("print(f'Salom')", "print(f'Salom')"), ("ta'sir va ma'no", 'taʼsir va maʼno')])
def test_a_mark_that_closes_a_quoted_word_is_no_tutuq(typed, set_):
    assert uzbek.polish_text(typed) == set_


def test_code_on_a_slide_keeps_its_marks():
    from apps.studio import uzbek
    code = 'name = "Ali"\nprint(f\'Salom, {name}!\')'
    content = {'title': 'Python', 'sections': [slide('s', 'Satrlar', code, 'Aʼlo: "satr" qo‘shtirnoqda turadi.')]}
    set_ = deck_checks.one_quote(uzbek.polish(content)[0])['sections'][0]
    assert set_['body'] == code and set_['notes'] == 'Aʼlo: “satr” qo‘shtirnoqda turadi.'


def test_a_sentence_of_the_notes_goes_only_when_it_says_the_same_with_the_same_numbers():
    long = ' Do‘konchi buni daftariga yozib boradi va oy oxirida ikki ustunni solishtirib, narxni qayta belgilaydi, chunki omborda qolgan mol joy egallaydi va har kuni eskiradi, buni u yaxshi biladi.'
    body = 'Narx 10 so‘m bo‘lganda xaridorlar 100 dona tovar oladi.'
    for note in ('Narx 20 so‘m bo‘lganda xaridorlar 80 dona tovar oladi.', 'Narx 10 so‘m bo‘lganda xaridorlar 100 dona tovar olmaydi.'):
        one = slide('s', 'Talab', body, note + long)
        assert deck_checks.unsaid(one) == one
    assert deck_checks.unsaid(slide('s', 'Talab', body, body + long))['notes'] == long.strip()


def test_a_full_stop_after_an_initial_or_an_abbreviation_ends_no_sentence():
    one = slide('s', 'Elchi', 'Chjan Syan yuechjilar yurtiga faqat taxminan mil. avv. 128-yilda yetib borib, ular bilan ittifoq tuza '
                'olmagan. Uning hisobotini A. Smit ingliz tiliga o‘girib, izohlari bilan birga ikki jildda nashr ettirgan va o‘quvchilar '
                'orasida shuhrat topgan edi.')
    first, second = deck_checks.opened(one)['body'].split('\n')
    assert first.endswith('tuza olmagan.') and second.startswith('Uning hisobotini A. Smit')


@pytest.mark.parametrize('text, sentences', [
    ('Shaharni dastlab Akad. Ya. G‘ulomov qazigan.', 1), ('Asarni A.S. Pushkin yozgan.', 1), ('Quyi qatlam m. a. VIII asrga oid.', 1),
    ('XIV–XV aa. Samarqandda uch madrasa qurilgan.', 1), ('Asar mil. av. 1200-yilga oid.', 1), ('Mil. avv. 3-asrda devor tiklangan.', 1),
    ('U Toshkent sh. Chilonzor tumanida yashaydi.', 1), ('Manzil: Navoiy ko‘ch. 12-uy.', 1), ('Kodeks 335-m. 2-qismi buni aytadi.', 1),
    ('Balandligi 5 m. Diametri 3 m.', 2), ('Og‘irligi 2 kg. Bo‘yi 40 sm.', 2), ('Bozorda nok, olma va h.k. Karvon kechqurun kelgan.', 2),
    ('Bu 5-rasm. Unda ombor bor.', 2)])
def test_a_text_is_split_where_its_sentences_end(text, sentences):
    assert len(deck_checks._sentences(text)) == sentences


@pytest.mark.parametrize('shown, noted', [
    ('A guruhli qon B guruhli odamga quyilmaydi.', 'B guruhli qon ham A guruhli odamga quyilmaydi.'),
    ('AA genotipli o‘simlikning guli qizil bo‘ladi.', 'Aa genotipli o‘simlikning guli qizil bo‘ladi.'),
    ('R₁ qarshilik ortsa, zanjirdagi tok kamayadi.', 'R₂ qarshilik ortsa, zanjirdagi tok kamayadi.'),
    ('B vitamini yetishmasa, teri va asab kasallanadi.', 'C vitamini yetishmasa, teri va asab kasallanadi.')])
def test_two_sentences_about_things_with_one_letter_names_are_two(shown, noted):
    """The second half of the rule on blood groups was struck from the notes as said on the slide."""
    long = ' Buni birinchi bo‘lib venalik shifokor aniqlagan, o‘shanga qadar esa qon quyilgan bemorlarning yarmidan ko‘pi sababi noma’lum holda o‘lib ketar, vrachlar bu usuldan qo‘rqib, undan uzoq vaqt voz kechgan edi.'
    assert deck_checks.unsaid(slide('s', 'Qon', shown, noted + long))['notes'].startswith(noted)
    assert deck_checks.unsaid(slide('s', 'Qon', shown, shown + long))['notes'] == long.strip()


@pytest.mark.parametrize('sentence, empty', [
    ('Shu yili elchixona O‘zbekistonda ochildi.', False), ('Karvonlar bu shaharga ipak va chinni olib kelgan.', False),
    ('Tovush balandligi tebranish chastotasiga bog‘liq.', False), ('U o‘n yil saroyda xizmat qilgan.', False),
    ('Bu voqea xalqning birligiga guvohlik beradi.', True), ('Bundan savdoning rivojlangani ko‘rinadi.', True),
    ('Bu esa savdoning kengayishiga olib keldi.', True), ('Shu bois u muhim hisoblanadi.', True),
    # What a word means, and what a teacher is to do, are told nowhere else.
    ('Misqol og‘irlikni, tanga esa pul birligini anglatadi.', False), ('“Rabot” so‘zi karvon tunaydigan joyni bildiradi.', False),
    ('Bu so‘z tun yarmini anglatadi.', False), ('O‘quvchilar adashsa, “they” bilan “are” ishlatilishini ko‘rsating.', False),
    ('Doskada ikkala shaklni ham yozib ko‘rsating.', False), ('Bu shaharda savdo rivojlanganini anglatadi.', True),
    ('Demak, yo‘l xavfsiz bo‘lganligini bildiradi.', True), ('Bu esa savdoning kuchini ifodalaydi.', True),
    ('Topilma yo‘lning gavjum bo‘lganini ko‘rsatadi.', True)])
def test_a_closing_sentence_is_empty_only_when_it_tells_no_fact(sentence, empty):
    assert bool(deck_checks.tail('Karvon yo‘li cho‘l orqali o‘tgan. ' + sentence)) == empty


@pytest.mark.parametrize('note, code, found', [
    ('Bu guruhga hayvonlarning besh turi kiradi.', 'directed', False), ('Interfaol usullar darsda o‘quvchining faolligini oshiradi.', 'directed', False),
    ('Talabalarga yiliga 5 ming o‘rin ajratilgan.', 'directed', False), ('Bolalardan misol so‘rang.', 'directed', True),
    ('Auditoriyaga savol bering.', 'directed', True), ('Sud shartnoma shartlarini tekshirishi kerak.', 'advice', False),
    ('Bu farqni unutmaslik kerak.', 'advice', True), ('Buni yodda tutish kerak.', 'advice', True),
    ('Tangalarni bitiklar bilan qiyoslash kerak.', 'advice', True), ('Bu rivoyatni ehtiyotkorlik bilan talqin qilish kerak.', 'advice', True),
    ('Yo‘lni bitta karvon bosib o‘tgan deb tasavvur qilmaslik kerak.', 'advice', True), ('Uni aniq sana sifatida tushunish kerak.', 'advice', True),
    ('Arkni butun shahar bilan tenglashtirmaslik lozim.', 'advice', True), ('Ularni bir xil talqin qilish to‘g‘ri emas.', 'advice', True),
    # What a rule, a doctor or a party asks for is the topic itself.
    ('Kasallikni erta aniqlash kerak.', 'advice', False), ('Dorini sut bilan birga qabul qilish kerak.', 'advice', False),
    ('Sudya qonunni to‘g‘ri talqin qilishi kerak.', 'advice', False), ('Shartnomani bir tomonlama bekor qilish to‘g‘ri emas.', 'advice', False),
    ('O‘smirni tushunish kerak, degan psixolog.', 'advice', False), ('Ariza ikki nusxada yozilishi lozim.', 'advice', False),
    ('Keyin sabablarini muhokama qilamiz.', 'announced', True), ('Endi davlat xazinasiga to‘xtalib o‘tamiz.', 'announced', True),
    ('Yozma manbalarda uning onasi haqida hech narsa aytilmagan.', 'given', False), ('Taqdim etilgan matnda bu aytilmagan.', 'given', True)])
def test_what_notes_should_not_do_is_told_from_plain_facts(note, code, found):
    assert (code in codes(with_slide('road', notes=TEA[2]['notes'] + ' ' + note), 'road')) == found


@pytest.mark.parametrize('sentence, warns', [
    ('Qonunda muddat belgilanmagan bo‘lsa, qarz talab qilingach o‘ttiz kun ichida qaytariladi.', False),
    ('Mandarin tilida feʼl zamonni bildirmaydi.', False), ('Dorini shifokor ko‘rsatmasiga binoan qabul qilish shart.', False),
    ('Bu bog‘liqlik sababni isbotlamaydi.', True), ('Yozma manbalar buni tasdiqlamaydi.', True), ('Uning tug‘ilgan yili nomaʼlum.', True),
    ('Sababini aniq aytib bo‘lmaydi.', True), ('Nomaʼlum shoir uni saroyda yozgan.', False),
    ('Uni bugungi viloyat bilan tenglashtirib bo‘lmaydi.', True), ('Buni faqat savdo bilan izohlab bo‘lmaydi.', True),
    ('Natijani sabab deb talqin qilib bo‘lmaydi.', True), ('Bundan butun mamlakat haqida xulosa chiqarib bo‘lmaydi.', True),
    ('Uning yilini qatʼiy belgilab bo‘lmaydi.', True), ('Qaysi biri avval boshlanganini aniqlab bo‘lmaydi.', True),
    ('Ularni kim zarb qilgani bahsli.', True), ('Uning bolaligi haqida aniq maʼlumot saqlanmagan.', True),
    # What cannot be done is a fact of the topic.
    ('Garovdagi mashinani egasi sotib bo‘lmaydi.', False), ('Iborani so‘zma-so‘z tarjima qilib bo‘lmaydi.', False),
    ('Suvni siqib bo‘lmaydi.', False), ('Bu virusni oddiy mikroskopda aniqlab bo‘lmaydi.', False),
    ('Yengib bo‘lmaydigan kuch qarzdorni javobgarlikdan ozod qiladi.', False),
    ('Muddatni shartnomadan aniqlab bo‘lmasa, 242-modda qo‘llanadi.', False), ('Bahsli yerni ikki xon bo‘lib olgan.', False),
    ('Dorini och qoringa qabul qilib bo‘lmaydi.', False)])
def test_a_condition_or_a_plain_negative_fact_is_no_warning(sentence, warns):
    assert bool(deck_checks.caveats(slide('s', '', sentence))) == warns


def test_a_table_typed_with_bars_is_set_a_line_a_row_and_loses_none():
    """The filter for the rule under a header took every row of figures with it: a report's results came to “Yil — Tushum,
    Foyda”."""
    figures = '| Yil | Tushum | Foyda |\n|---|---|---|\n| 2022 | 120 | 15 |\n| 2023 | | 21 |'
    made = deck_checks.settled(slide('a', 'Natija', 'Quyida uch yil bor.\n' + figures))
    assert made['body'] == 'Quyida uch yil bor.\nYil — Tushum, Foyda\n2022 — 120, 15\n2023 — —, 21' and made['layout'] == 'paragraph'
    # The items of the slide hold it already: nothing of it is said twice, on the slide or in the notes.
    typed = '| Choy | Issiqlik | Vaqt |\n|---|:---:|---|\n| Ko‘k | 75 °C | 2 daqiqa |\n| Qora | 95 °C | 4 daqiqa |'
    both = slide('t', 'Har choyning o‘z issig‘i bor', 'Suv issiqligi taʼmni belgilaydi.\n\n' + typed, 'Suv qaynagach kutiladi.', 'comparison',
                 [item('Issiqlik', '75 °C', '95 °C'), item('Vaqt', '2 daqiqa', '4 daqiqa')], ['Ko‘k', 'Qora'])
    made = deck_checks.settled(both)
    assert made['items'] == both['items'] and '|' not in made['body'] + made['notes']
    # A header the slide's columns hold is said over it no second time.
    named = {**both, 'body': typed.replace('Choy', 'Xossa'), 'columns': ['Xossa', 'Issiqlik', 'Vaqt'], 'layout': 'table',
             'items': [item('Ko‘k', '75 °C', '2 daqiqa'), item('Qora', '95 °C', '4 daqiqa')]}
    assert deck_checks.settled(named)['notes'] == both['notes']
    # A long one keeps its last rows, and the sentence after it its place.
    months = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul']
    long = '\n'.join(['Oylar isiydi.', '| Oy | Harorat |', '|---|---|', *(f'| {month} | {at * 5} |' for at, month in enumerate(months)), 'Farqi katta.'])
    assert deck_checks.shown(deck_checks.settled(slide('a', 'Harorat', long))) == [
        'Oylar isiydi.', 'Oy — Harorat', 'Yanvar — 0', 'Fevral — 5', 'Mart — 10; Aprel — 15; May — 20; Iyun — 25; Iyul — 30', 'Farqi katta.']
    # What the items beside it do not have is no loss of the slide's.
    beside = deck_checks.settled(slide('a', 'Farqi', '| Belgi | Gripp | Shamollash |\n|---|---|---|\n| Isitma | yuqori | past |', items=[item('Dori'), item('Uyqu')]))
    assert 'Isitma — yuqori, past' in deck_checks.shown(beside)
    plain = slide('p', 'Choy', 'Ko‘k choy | qora choy', '')
    assert deck_checks.settled(plain) == plain


@pytest.mark.parametrize('line', ['|a · b| = |a| · |b|', '|a + b| ≤ |a| + |b|', '|−5| = |5|', '| x − 3 | = | 7 |'])
def test_a_formula_with_bars_is_no_table(line):
    """“Sonning moduli” came out without its first formula, and with “a + b — ≤, a, +, b” for its second."""
    text = f'Modul manfiy bo‘lmaydi:\n{line}\nYig‘indi moduli modullar yig‘indisidan oshmaydi.'
    assert deck_checks.settled(slide('a', 'Modul', text))['body'] == text


def test_a_list_s_figures_and_its_last_item_stay():
    figures = [item('Qashqadaryo', '', '28'), item('Buxoro', '', '12'), item('Navoiy', '', '9')]
    made = deck_checks.settled(slide('a', 'Yer', 'Sho‘rlangan yer, foiz', items=figures))
    assert [line for line in deck_checks.shown(made) if '28' in line and 'Qashqadaryo' in line]
    counting = deck_checks.settled(slide('a', 'Yer', 'Tartibi shunday', items=[item(name, '', str(number)) for number, name in enumerate(('Hayda', 'Ek', 'Sug‘or'), 1)]))
    assert deck_checks.shown(counting) == ['Tartibi shunday', 'Hayda', 'Ek', 'Sug‘or']
    vitamins = deck_checks.settled(slide('a', 'Vitamin', 'Yog‘da eriydi', items=[item(name) for name in 'ADEK']))
    assert deck_checks.shown(vitamins) == ['Yog‘da eriydi', *'ADEK']
    many = deck_checks.settled(slide('a', 'Yer', 'Bosqichlar', items=[item(f'{number}-qadam', f'{word} yeri') for number, word in enumerate(('Paxta', 'Bug‘doy', 'Sholi', 'Arpa', 'Zig‘ir', 'Beda'), 1)]))
    assert len(deck_checks.shown(many)) == deck_checks.MOST_LINES and 'Beda' in deck_checks.shown(many)[-1]


def test_the_questions_of_a_discussion_are_no_thanks():
    asked = 'Suvni qanday tejaymiz?\nKim javobgar?\nNima qila olamiz?'
    assert deck_checks.plain_closing(slide('z', 'Muhokama uchun savollar', asked, layout='closing'))['body'] == asked
    tasks = 'Bitta tajriba o‘tkazing.\nNatijasini yozing.'
    assert deck_checks.plain_closing(slide('z', 'Savol va topshiriqlar', tasks, layout='closing'))['body'] == tasks


def test_a_deck_that_shows_code_keeps_its_straight_marks():
    for line in ('["olma", "anor"]', 'echo "Salom"', 'cout << "Salom";', '#include "stdio.h"', '"Salom" + " dunyo"'):
        content = deck(slide('a', 'Dastur', f'Bu "salom" deydi.\n{line}', ''))
        assert deck_checks.one_quote(content)['sections'][0]['body'].endswith(line), line
    assert deck_checks.one_quote(deck(slide('a', 'Choy', 'Bu "ko‘k choy" deyiladi.', '')))['sections'][0]['body'] == 'Bu “ko‘k choy” deyiladi.'


@pytest.mark.parametrize('asked, subject, text, slips', [
    ('Nemis tilida modal feʼllar', 'language', 'müssen feʼli majburiyatni, dürfen ruxsatni bildiradi.', []),
    ('Rus tili darsi, otlarda rod', 'language', 'Книга — ayol rodi, стол — erkak rodi.', []),
    ('Rus tili darsi, otlarda rod', 'general', 'Книга — ayol rodi.', []),
    # A people or an order for the deck's own language is no language it is about.
    ('Rus-yapon urushi haqida 10 ta slayd', 'history', 'Bu чухал voqea edi.', ['чухал']), ('Rus adabiyoti', 'literature', 'Bu чухал asar.', ['чухал']),
    ('Suv. O‘zbek tilida bo‘lsin, ruscha so‘zlar ishlatilmasin', 'science', 'Suv ифлосланиши.', ['ифлосланиши.']),
    # The slip a deck of any subject may have, in a lesson of German too.
    ('Nemis tilida modal feʼllar', 'language', 'Bu feʼl мажбурият маъносини beradi.', ['мажбурият маъносини']),
    ('Choy tarixi', 'history', 'Choy yo‘li дарё bo‘ylab ketgan.', ['дарё']), ('Choy tarixi', 'history', 'Choy yo‘li chuxal edi.', ['chuxal'])])
def test_the_words_of_the_language_a_deck_teaches_are_no_slips(asked, subject, text, slips):
    """“können”, “müssen” and “dürfen” were taken out of the plan of a lesson on them, and a right correction refused."""
    assert deck_checks.foreign(text, deck_checks.tongue(asked, subject)) == slips


@pytest.mark.parametrize('text, found', [
    ('Navoiy “Farhod va Shirin” dostonini 1484-yilda yozgan.', False), ('Darvin “Turlarning kelib chiqishi” asarini 1859-yilda yozgan.', False),
    ('So‘rang: “Nega kir salqin kunda ham quriydi?”', False), ('Hamzaning “Boy ila xizmatchi” dramasi 1918-yilda sahnalashtirilgan.', False),
    ('Navoiy shunday yozgan: “Odami ersang demagil odami, onikim yo‘q xalq g‘amidin g‘ami”.', True)])
def test_a_title_and_a_question_to_the_listeners_are_nobody_s_words(text, found):
    assert bool(deck_checks.quotations(text, attributed=False)) is found


def test_two_things_set_side_by_side_are_no_doubt():
    plain = 'Bu jang emas, balki qamal edi. Yo‘l nafaqat savdo, balki din yo‘li ham edi. Bunday shartnoma tuzish mumkin emas.'
    assert 'hedged' not in codes(with_slide('road', notes=TEA[2]['notes'] + ' ' + plain), 'road')


def test_what_a_party_may_do_is_a_right_in_a_deck_on_law_and_what_may_happen_is_doubt():
    """An editor told of three doubts made "sudga murojaat qilishi mumkin" into "sudga murojaat qiladi"."""
    right = ('Xaridor tovarni topshirishni talab qilishi mumkin. U to‘lagan pulini qaytarib so‘rashi mumkin. Kelishuv bo‘lmasa, '
             'taraflar sudga murojaat qilishlari mumkin.')
    doubt = 'Tovar yo‘lda kechikishi mumkin. Hujjat yo‘qolgan bo‘lishi mumkin. Nizo narxdan kelib chiqishi mumkin.'
    for notes, law, other in ((right, False, True), (doubt, True, True)):
        content = with_slide('road', notes=TEA[2]['notes'] + ' ' + notes)
        assert ('hedged' in codes(content, 'road', rights=True), 'hedged' in codes(content, 'road')) == (law, other)


@pytest.mark.parametrize('sentence, said', [
    ('Kredit foizi qolgan qarzga hisoblanadi.', []), ('Davlat boji daʼvo summasiga qarab hisoblanadi.', []),
    ('Penya har bir kechikkan kun uchun hisoblanadi.', []), ('Foiz 2-noyabrdan pul qaytarilguncha hisoblanadi.', []),
    ('Muvozanat narxi qayta hisoblanadi.', []), ('Era 127-yildan hisoblanadi.', []), ('Soliq foizda hisoblanadi.', []),
    ('Toshkent mamlakatning eng yirik shahri hisoblanadi.', ['hisoblanadi']), ('Bu shahar savdo markazlaridan hisoblanadi.', ['hisoblanadi']),
    ('U yerga ega hisoblanadi.', ['hisoblanadi']), ('Glyukoza organik modda hisoblanadi.', ['hisoblanadi']),
    ('Bu muhim omillardan biri bo‘lib hisoblanadi.', ['hisoblanadi'])])
def test_what_is_worked_out_is_told_from_the_empty_copula(sentence, said):
    assert deck_checks._phrases(sentence) == said


def test_a_fault_is_not_named_where_the_slides_form_is_set_by_somebody_else():
    """An open lesson's aims must wear the labels Taʼlimiy, Tarbiyaviy and Rivojlantiruvchi."""
    body = 'Taʼlimiy: feʼlning o‘tgan zamonini tuzadi.\nTarbiyaviy: juftlikda birovni eshitadi.\nRivojlantiruvchi: kechagi kunini so‘zlab beradi.'
    content = with_slide('road', heading='Darsning maqsadi', body=body)
    assert 'labels' in codes(content, 'road') and 'labels' not in codes(content, 'road', spared={'road': {'labels'}})


def test_every_fault_has_its_name_among_the_codes():
    import inspect
    import re
    named = set(re.findall(r"add\(\S+, '(\w+)'", inspect.getsource(deck_checks.read)))
    assert named == deck_checks.CODES


@pytest.mark.parametrize('heading, lists', [('Foydalanilgan adabiyotlar', True), ('Manbalar ro‘yxati', True), ('Adabiyotlar', True),
                                            ('Energiya manbalari', False), ('Huquq manbalari', False), ('O‘zbek adabiyoti', False)])
def test_a_list_of_sources_is_known_by_its_headline(heading, lists):
    assert deck_checks.sources(slide('s', heading)) == lists


@pytest.mark.parametrize('letters', ['a', 'A', "a'", '“', '1', 'a_b ', 'bo‘ladi', 'Sababi: ', 'Ж', '. ', 'mil. avv. ',
                                     'Bu choy kecha dengizdan yuk bilan keldi. '])
def test_a_text_that_loops_is_read_in_no_time(letters):
    """A model that falls into a loop repeats one letter for thousands: reading it took ten seconds a check."""
    text = letters * (12_000 // len(letters))
    looped = {'title': 'x', 'questions': [], 'sections': [slide('s1', text[:160], text, text), slide('s2', 'Choy', text, '')]}
    started = time.monotonic()
    deck_checks.read(looped, fixed=set(), known=text, ends='s2')
    deck_checks.one_quote(uzbek.polish(looped)[0], text)
    assert time.monotonic() - started < 3
