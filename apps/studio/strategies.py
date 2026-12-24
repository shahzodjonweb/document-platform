"""How an Uzbek deck is built, filled and worded for its subject and for the talk it is made for.

One template used to serve every subject: a history deck, a lesson on "was" and a law seminar all opened with Kirish
and Taʼrif, listed "Sababi: … Natijasi: …" and closed by naming their own headings (blind reviewers, December 2026,
gave such decks 4.5 of 10 for depth and 5.3 for academic quality). So a deck's subject and purpose are worked out
first, and each stage is told what that pair calls for:

- a deck's first call (uzbek_deck.study) reads the whole table (`for_study`) and chooses both (`BRIEF`);
- the calls that plan it, write its slides and review them (deck_review.py) are told the chosen pair alone
  (`for_plan`, `for_writer`, `for_review`);
- a deck whose first call failed is a general one for a university, which asks for the least (`known`).

Pure data and pure functions; nothing here is shown to a customer or kept with a draft.
"""
import re
from collections import namedtuple

Subject = namedtuple('Subject', 'shape matter voice care anchor')
Subject.__doc__ = """One subject: how its deck is built, what its slides are made of, how it reads, what must be right, and
the one hard fact the plan of each slide starts from (uzbek_deck.plan_guidance)."""

SUBJECTS = {
    'history': Subject(
        'the setting before the events, their causes, the events in the order they happened, the people who acted, '
        'what changed in power, economy and culture, what sources and historians say',
        'rulers, leaders, places, battles, treaties, finds and documents by name, a year or a century on most slides',
        'It tells what happened, in order and why, in the past tense: "1453-yilda Konstantinopol olingach, Mehmed II '
        'poytaxtini shu yerga ko‘chirdi va bo‘shab qolgan shaharga atrofdan aholi chaqirtirdi." Events are tied by '
        '-gach, -gan edi, -gunga qadar, shundan keyin, not by labels.',
        'Slides keep chronological order. A date or a view historians dispute is given as disputed ("taxminan", '
        '"ko‘pchilik tadqiqotchilar fikricha"), a legend as a legend ("rivoyatga ko‘ra"). Names are written as Uzbek '
        'history books write them.',
        'the year, the years or the century of what the slide tells, as history books give it, with "taxminan" where '
        'it is approximate ("mil. avv. 264–241-yillar", "taxminan 605-yil", "XIII asr boshi")'),
    'science': Subject(
        'what the thing is, what it is built of, how it works step by step, its kinds, where it goes wrong or is used',
        'structures, substances, organs, processes and conditions by the names Uzbek university textbooks print, '
        'quantities with units, the usual causes and signs of a disorder, how it is found',
        'It explains a mechanism in the order it runs, each step causing the next: "Chap qorincha qisqarib, qonni '
        'aortaga haydaydi; bosim pasayganda klapan yopiladi va qon orqaga qaytmaydi." A term is the one '
        'specialists use in Uzbek (often the international one: gemoliz, sistola, diffuziya), explained in plain words '
        'where it first appears, never a home-made translation of it.',
        'Structure, process and disorder are never confused, cause never swapped with effect. What always holds is '
        'said plainly, without "mumkin" or "ko‘pincha". No advice on treatment and no dose.',
        'a quantity of the very thing the slide is about, with its unit, as textbooks print it ("daqiqasiga 70–80 '
        'marta", "pH 1,5–2"), or, where none is certain, the structure or substance it turns on'),
    'economics': Subject(
        'of a quantity, a model or a law of economics, the question, the quantities and how they depend on one another, '
        'the formula, a worked example with numbers, what changes when a condition changes, worked out again with new '
        'numbers, where the model stops holding; of an economy, a branch, a market, a tax or an institution, what it is '
        'made of, how it works, who pays and who gains, what changed it and when, its weak points',
        'where the topic has quantities to reckon with, the formula with every symbol explained and one small numerical '
        'example carried through the slides; elsewhere its parts, rates, dates and participants by name, with one sum '
        'worked out where that makes a rate clear; in both, what it means for buyers, sellers, a firm or the state',
        'It reasons from a condition to its result: "Omonat yiliga 20 foiz keltirsa-yu, narxlar 12 foiz oshsa, '
        'pulning xarid quvvati atigi 7 foizcha o‘sadi." After a calculation it says in words what the number means.',
        'Every calculation is worked out again before it is written, with the same symbols and units throughout; an '
        'invented example is called "shartli misol" where it begins, and its numbers are the same on every slide. What '
        'those numbers give is said of the example ("bu misolda"), never as a law. A quantity is not confused with its '
        'curve, a price with a cost.',
        'the formula or the line of the running example the slide turns on, worked out ("S = 10 · 1,2² = 14,4 mln '
        'so‘m"), or, in a topic without one, the rate, the year or the body it is about'),
    'mathematics': Subject(
        'the problem that needs the idea, the definition, the rule or theorem and why it holds, a worked example, a '
        'typical mistake, where it is used',
        'the formula in plain text (x², √, ≤), a worked example with each step, a check of the answer, a problem of '
        'the audience’s level',
        'It reasons step by step and says why each step is allowed; symbols stand in the sentence as its parts: '
        '"Diskriminant 25 ga teng, demak tenglamaning ikkita ildizi bor."',
        'Every step and answer is computed twice before it is written; notation stays the same throughout.',
        'the formula or the line of the example the slide turns on, worked out ("D = 36 − 20 = 16")'),
    'literature': Subject(
        'of a work, its author and time, what it is about, its people, images or groups of words one by one, how its '
        'language works; of a writer, the life by its turning points, the works one by one, their themes and manner; what '
        'it gives the reader or the scholar',
        'named characters and episodes, what a work tells and when it was written, terms of literary study or linguistics '
        'with an example each, what a named scholar found when that is certain; where the topic is a work’s language, its '
        'own words that today’s reader no longer uses or knows in another sense, each with its meaning and where the work '
        'has it',
        'It shows a word, an image or an episode and then says what it does: "Hudhud qushlarni '
        'yo‘lga chorlaydi, har biri esa bahona topadi; shoir shu bahonalarda inson nafsining qiyofalarini chizadi." It '
        'never advises the listener to study the text or its context, and never explains a word everyone uses today.',
        'A line is put in quotation marks only when it is certain word for word; otherwise its sense is told without '
        'them. A word is given as the work spells it, with its meaning today.',
        'the word, the line, the person or the episode of the work itself the slide is about, as the work has it; in a '
        'writer’s life, the year with the event or the work'),
    'language': Subject(
        'what the learner will be able to do, what is known already, the new rule with examples, the negative and the '
        'question, exceptions, a guided exercise, independent practice, a check, homework',
        'the rule in one sentence, whole example sentences in the language taught with their Uzbek meaning, the '
        'exceptions, the items of each exercise and their answers with the reason',
        'It states a rule, shows it in two or three examples and explains the choice: "My brother plays '
        'football gapida ega bir kishi (u), shuning uchun feʼlga -s qo‘shiladi." A single word of that language inside an '
        'Uzbek sentence stands in quotation marks (“more”dan keyin, “good” so‘zi), an example sentence and its translation '
        'on a line of their own. Instructions are short and polite: "Gapni to‘ldiring."',
        'Nothing but the review of the lesson before is tested or set as homework before a slide has taught it. Every '
        'example fits its rule and the '
        'learners’ level, and is correct in the language taught; a short answer is what the person asked would say ("Do '
        'you play chess?" "Yes, I do"); every exercise has its answers. Parts of a sentence have their names in Uzbek '
        'school grammar, where kesim is the whole predicate.',
        'the example sentence the slide is built on, in the language taught, with its meaning'),
    'law': Subject(
        'of a case, a dispute or a contract, the facts of the situation, told once; the legal question; the rule that '
        'decides it, with its conditions; the rule applied to these facts; what the wronged side can claim and how much, '
        'worked out; what the other side can answer; who must prove what and with which document; where and how the claim '
        'is brought; the answer to the question, not the case told again. Of a constitution, a branch of law, an '
        'institution or an act: what it governs and since when, its principles, whose rights and duties it sets, the '
        'bodies and the procedure, what follows a breach, one of its rules shown on a short example',
        'in a deck on a case, a dispute or a contract, one concrete situation carried through all the slides (when the '
        'description gives none, invented for the talk: two parties by name, what they agreed and on which date, the sum, '
        'what went wrong and when), what each side claims and with which document it proves it; in any other, the '
        'principles, rights, duties and bodies by name, each told by what it allows, demands or forbids; in both, the '
        'branch of law and the act a rule stands in',
        'It separates what happened, what the law says and what follows: "Ijaraga oluvchi olti oydan beri haq '
        'to‘lamagan. Kodeks bunday holda shartnomani sud orqali bekor qilishga yo‘l qo‘yadi. Demak, uy egasi qarzni '
        'undirishni ham, shartnomani bekor qilishni ham so‘ray oladi."',
        'The country whose law applies is named. An invented situation opens as one ("Kazus: …", "Faraz '
        'qilaylik, …"). An article number, a term or a rate is given only from the sources or researched_facts; '
        'otherwise the rule is told without a number. Terms are the code’s own (ijaraga beruvchi, qarzdor, kafillik).',
        'the date, the sum, the document or the rule the slide turns on, with its number where the case or '
        'researched_facts give one ("1-martdan oyiga 3 mln so‘m", "24 mln so‘m qarz")'),
    'technology': Subject(
        'the task it solves, its parts, how it works step by step, a real use, how it compares with other ways, its '
        'weak points and risks',
        'named components, methods, tools and standards, one use followed from input to result, the limits that '
        'matter in practice',
        'It follows one example through the system: what comes in, what each part does with it, what comes out.',
        'A term is explained where it first appears; versions, speeds and shares only when they are certain.',
        'the component, the figure or the step of the followed example the slide turns on ("64 belgili xesh")'),
    'society': Subject(
        'the problem as people meet it, the idea or method and whose it is, how it works, a situation where it is '
        'seen, what speaks for and against it, what to do with it',
        'the terms with their meaning, the author or school when certain, one lifelike situation followed to its end, '
        'an argument on each side',
        'It starts from a situation a listener knows and explains it through the idea; claims are backed by a reason '
        'or an example, not by praise of the topic.',
        'What is shown by research, what is an opinion and what is a value are kept apart.',
        'the author with the year, the term or the moment of the situation the slide turns on ("Ebbingauz, 1885-yil")'),
    'general': Subject(
        'what the listener needs first, then the topic’s own parts in the order they are best understood, an example '
        'or a comparison, what follows from it; of a problem of nature or society, how it began and grew, what caused it, '
        'what it did to people and places, what is being done about it and with what result',
        'names, places, dates, kinds, reasons and one example a slide, all of this topic',
        'It explains as a well-read person would to an attentive listener, from the known to the new.',
        'Only what is certain is stated as a fact.',
        'a name, a place, a year or a number of this very topic ("Camellia sinensis")'),
}

# A language in a talk, not a lesson in it: a student's deck on idioms was planned with a guided exercise and homework, and
# its writers were shown notes that send pupils to the board.
ABOUT_LANGUAGE = Subject(
    'what the thing is and where it stands in the language, its kinds one by one, how each is formed and what it does in a '
    'sentence, where speakers and writers use it, what is often confused with it, how another language does the same',
    'real words, forms and whole sentences with their meaning, an example for every kind, the term Uzbek linguists use with '
    'its definition in plain words, what a named linguist found when that is certain',
    'It shows an example first and then says what stands behind it: "“Kitobni o‘qidim” desak, aniq bir kitob tushuniladi, '
    '“kitob o‘qidim” desak, istalgan biri: farq birgina “-ni” qo‘shimchasida." A word or a form under discussion stands in '
    'quotation marks, a sentence of another language and its translation on a line of their own.',
    'Every example is real usage, right in its language, and belongs to the kind it stands under; near kinds are kept apart '
    '(an idiom and a proverb, a synonym and a variant of one word). Parts of speech and of a sentence have the names of Uzbek '
    'grammar, where kesim is the whole predicate. The origin of a word is told only when it is certain.',
    'the word, the phrase or the sentence the slide is built on, with its meaning')

Sample = namedtuple('Sample', 'heading slide notes on')
Sample.__doc__ = """One slide with its notes, on a topic of its own: what good Uzbek on that subject sounds like. `on`: how
the words begin that only a deck on that very topic has (`_on`), with ' for every apostrophe."""

# Shown to the calls that write and edit (`_sample`): a rule names a fault, only a text gives a voice. Every fact in them
# is checked, none ends on what it "shows" or "means", and the notes tell what the slide does not.
SAMPLES = {
    'history': Sample(
        'Rasadxona 1908-yilda yer ostidan topildi',
        'Ulug‘bek 1449-yilda o‘ldirilgach, rasadxona homiysiz qoldi, g‘ishtlari ham XVI asrda boshqa imoratlarga tashib '
        'ketilgan edi. Binoning aniq o‘rni unutildi.\n1908-yilda arxeolog Vasiliy Vyatkin eski vaqf hujjatida '
        'tilga olingan tepalikni topib, qazishga kirishdi. Tuproq ostidan ulkan sekstantning qoyaga o‘yib ishlangan '
        'pastki qismi chiqdi.',
        'Vyatkinni bu yerga vaqf hujjati boshlab kelgan: unda yer chegarasi “rasadxona tepaligi”dan o‘tishi yozilgan edi. '
        'Sekstantning yarmi qoyada o‘yilgan chuqurda edi, ustini qulagan devorlar bosib qolgan, shu sabab g‘isht '
        'tashiganlarning qo‘li unga yetmagan. Nega bunchalik katta asbob kerak edi? Yoy qancha uzun bo‘lsa, burchakni '
        'shuncha mayda bo‘laklarga ajratib o‘lchash mumkin. Samarqand olimlari yil uzunligini bir daqiqaga ham '
        'bormaydigan xato bilan hisoblab chiqqan.',
        ("ulug'bek", 'ulugbek', 'rasadxona', 'sekstant', 'vyatkin')),
    'science': Sample(
        'Buyrak bir kunda 180 litr suyuqlikni suzadi',
        'Qon buyrak koptokchasiga yuqori bosim ostida kiradi. Suv, tuzlar, glyukoza va mochevina kapillyar devoridan '
        'o‘tib ketadi, qon hujayralari bilan oqsillar esa tomirda qoladi.\nBir sutkada shu yo‘l bilan hosil bo‘ladigan '
        'birlamchi siydik 180 litrga yaqin. Kanalchalar uning 99 foizini qonga qaytaradi, tashqariga bir yarim litrcha '
        'suyuqlik chiqadi.',
        'Odamda qon plazmasi uch litr atrofida, demak, u buyrakdan kuniga oltmish marta suzilib o‘tadi. Glyukoza sog‘lom '
        'odamning siydigida deyarli bo‘lmaydi, chunki kanalchalar uni qonga qaytarib oladi. Qonda qand litriga taxminan '
        '10 mmoldan oshib ketsa-chi? Unda kanalchalar ulgurmaydi, ortiqcha glyukoza o‘zi bilan suvni ham olib chiqadi: '
        'qandli diabetda '
        'odamning tez-tez chanqashi shundan.',
        ('buyrak', 'nefron', 'siydik', 'filtratsiya')),
    'economics': Sample(
        'Narxlar oshsa, omonatchining real daromadi kamayadi',
        'Shartli misol: bankka yiliga 20 foizdan 10 mln so‘m qo‘yildi, shu yili narxlar 12 foizga oshdi. Yil oxirida '
        'omonatchi 12 mln so‘m oladi. Biroq yil boshida 10 mln so‘m turgan mahsulot endi 11,2 mln so‘m. Demak, '
        'omonatchining real daromadi 2 mln emas, 0,8 mln so‘m.\n'
        'Taxminiy hisobda real foiz = nominal foiz − inflyatsiya '
        '= 20 − 12 = 8 foiz.',
        'Aniqroq natija uchun 12 ni 11,2 ga bo‘lamiz: 1,071 chiqadi, yaʼni omonatdagi pulning xarid qobiliyati 8 emas, 7,1 '
        'foizga oshgan. Inflyatsiya 2–3 foiz bo‘lgan mamlakatda bu farq sezilmaydi, bizning misolimizda esa deyarli bir '
        'foiz bandga teng. Endi teskarisini hisoblab ko‘ring: narxlar 25 foizga oshsa, nima bo‘ladi? O‘sha mahsulot 12,5 '
        'mln so‘m turadi va omonatchi foiz olgan bo‘lsa ham, zarar ko‘radi.',
        ('inflyatsiya', 'omonat', 'real foiz', 'real daromad')),
    'mathematics': Sample(
        'Ildizlar soni diskriminantning ishorasiga bog‘liq',
        'x² − 6x + 5 = 0 tenglamada D = (−6)² − 4 · 1 · 5 = 16. Diskriminant musbat, demak, ildiz ikkita: '
        'x = (6 ± 4) / 2, yaʼni 5 va 1.\nOzod hadni 9 ga almashtirsak, D = 36 − 36 = 0 bo‘lib, bitta ildiz qoladi: x = 3. '
        'Ozod had 10 bo‘lganda esa D = −4 va tenglamaning haqiqiy ildizi yo‘q.',
        'Uchala holatni grafikda ko‘rish osonroq: parabola Ox o‘qini ikki nuqtada kesadi, unga bir nuqtada urinadi '
        'yoki butunlay o‘qdan yuqorida turadi. Birinchi javobni Viyet teoremasi bilan tekshiramiz: 5 + 1 = 6, '
        '5 · 1 = 5. Yig‘indi qarama-qarshi ishora bilan olingan ikkinchi koeffitsiyentga, ko‘paytma esa ozod hadga teng. '
        'Manfiy koeffitsiyentda ko‘pchilik adashadi: (−6)² minus 36 emas, musbat 36 ga teng.',
        ('kvadrat tenglama', 'diskriminant', 'viyet')),
    'literature': Sample(
        'Kumushning o‘limiga kundoshlik sabab bo‘ladi',
        'Toshkentlik Otabek Marg‘ilonda Kumushga uylanadi. Onasi marg‘ilonlik kelinni begona bilib, o‘g‘lini Toshkentda '
        'Zaynabga ham uylantiradi. Otabek ota-onasining ko‘ngli uchun rozi bo‘ladi, lekin ikkinchi xotiniga mehri yo‘q.\n'
        'Kumush Toshkentga ko‘chib kelgach, rashk kuchayadi va Zaynab unga zahar beradi.',
        'Abdulla Qodiriy Zaynabni tug‘ma yovuz qilib tasvirlamagan. U ham o‘zi tanlamagan nikohning qurboni: yillar '
        'davomida eridan mehr ko‘rmaydi, kundoshi kelgach esa butunlay chetda qoladi. Shuning uchun “O‘tkan kunlar” '
        'oxirida kitobxon Zaynabni ayblaydi-yu, unga achinadi ham. Yozuvchi bir ayolni emas, kundoshlikni va '
        'yoshlarning taqdirini ulardan so‘ramay hal qiladigan odatni ayblaydi.',
        ("o'tkan kun", 'qodiriy', 'kumush', 'otabek', 'zaynab')),
    'language': Sample(
        'Qisqa sifat “-er”, uzun sifat “more” oladi',
        'Bir bo‘g‘inli sifatga “-er” qo‘shiladi: cold — colder, old — older.\n'
        'Uzun sifat oldidan “more” keladi: expensive — more expensive.\n'
        'Nima bilan taqqoslansa, o‘sha so‘z oldidan “than” yoziladi: Samarkand is older than Tashkent.\n'
        '“Good” so‘zi qoidaga bo‘ysunmaydi: good — better.',
        'Ikki o‘quvchini doskaga chaqirib, bo‘yini solishtiring: “Aziz is taller than Bobur”. Keyingi gapni sinfning o‘zi '
        'tuzsin. Ko‘p uchraydigan xato — “more taller”: bitta sifatda “more” bilan “-er” birga ishlatilmaydi. “Big” so‘zida '
        'oxirgi undosh ikki marta yoziladi (bigger), chunki undan oldin bitta qisqa unli turibdi. Slaydni yopib, so‘rang: '
        'cold, expensive, good. Javoblari: colder, more expensive, better.',
        ('sifat(?:lar)?(?:ning)? daraja', 'qiyosiy', 'comparative', 'superlative', 'degrees of', 'adjective')),
    'law': Sample(
        'Ijaraga oluvchi uyni muddatidan oldin bo‘shatdi',
        'Kazus: Aziz kvartirasini 2025-yil 1-martdan boshlab bir yil muddatga, oyiga 3 mln so‘mdan Barnoga ijaraga berdi. '
        'Barno 1-iyulda ogohlantirmay ko‘chib ketdi. Aziz qolgan sakkiz oy uchun 24 mln so‘m talab qilyapti.\n'
        'Fuqarolik kodeksining 615-moddasiga ko‘ra, uyni ijaraga olgan odam shartnomani istalgan paytda bekor qila oladi, '
        'faqat uch oy oldin yozma ogohlantirishi shart. Barno shuni qilmagan.',
        'Xo‘sh, Aziz aslida qancha daromadni boy berdi? Barno aybdor, lekin bundan u 24 million to‘laydi degan xulosa '
        'chiqmaydi. Aziz kvartirani avgustdayoq boshqa odamga bergan bo‘lsa, sakkiz oylik pulni nimaga asoslanib talab '
        'qiladi? Bu holda u ko‘pi bilan bir oylik daromadni, 3 '
        'million so‘mni boy bergan. Boshqa odam topish uchun nima qilganini va qancha yo‘qotganini Azizning o‘zi isbotlashi '
        'kerak. Barnoning qo‘lida esa to‘lov cheklari va kalit topshirilganini ko‘rsatuvchi yozishma bo‘lishi lozim.',
        ('ijara', 'uy-joy')),
    'technology': Sample(
        'Sayt parolning o‘zini emas, xeshini saqlashi kerak',
        'Ro‘yxatdan o‘tganingizda parol xesh-funksiya yordamida qayta ishlanadi va belgilarning uzun qatoriga, yaʼni xeshga '
        'aylanadi; SHA-256 algoritmida u o‘n oltilik yozuvda doim 64 belgidan iborat. Maʼlumotlar bazasiga parol emas, shu '
        'xesh yoziladi.\n'
        'Keyingi safar kiritilgan parol yana xeshlanib, bazadagi xesh bilan solishtiriladi. Xeshdan orqaga '
        'hisoblab parolni topib bo‘lmaydi.',
        'Bitta harf o‘zgarsa ham, natija butunlay boshqacha chiqadi: “parol” bilan “Parol” so‘zlarining xeshi bir-biriga '
        'o‘xshamaydi. Baza qo‘lga tushsa, parollar qanday topiladi? Hujumchi eng ko‘p ishlatiladigan millionlab parolni oldindan '
        'xeshlab qo‘yadi va bazadagi xeshlar bilan solishtiradi. “123456”ni topish uchun bir soniya ham ko‘p. Tayyor '
        'ro‘yxatga qarshi dasturchi har bir parolga tasodifiy belgilar, yaʼni “tuz” qo‘shib xeshlaydi, “123456” esa '
        'baribir tez topiladi.',
        ('parol', 'xesh', 'hash', 'sha-')),
    'society': Sample(
        'Ebbingauz tajribasida unutish birinchi soatda eng tez bo‘ldi',
        'Nemis psixologi German Ebbingauz maʼnosiz bo‘g‘inlarni yodlab, unutishni o‘zida sinab ko‘rdi va natijani '
        '1885-yilda eʼlon qildi. Yigirma daqiqadan keyin o‘sha bo‘g‘inlarni qayta yodlashga 58 foiz, bir soatdan keyin 44 '
        'foiz kam vaqt ketdi.\nBir kundan so‘ng tejalgan vaqt uchdan bir qism edi. Shundan keyin unutish sekinlashdi: olti '
        'kundan keyin ham vaqtning chorak qismi tejaldi.',
        'Nega u “necha bo‘g‘in esda qoldi” deb sanamagan? Chunki aytib berolmagan narsamiz ham izsiz yo‘qolmaydi, uni '
        'ikkinchi marta yodlash osonroq. Lekin tajribaning zaif tomoni ham bor. Ebbingauz faqat o‘zini sinagan, u yodlagan '
        'bo‘g‘inlar esa deyarli maʼno anglatmagan. Sheʼr yoki darslikdagi matn odatda sekinroq unutiladi.',
        ('ebbing', 'unutish', 'xotira')),
    'general': Sample(
        'Ko‘k choy ham, qora choy ham bitta o‘simlikdan olinadi',
        'Ikkalasi ham Camellia sinensis degan butaning bargidan tayyorlanadi, farqi ishlov berishda. Ko‘k choy uchun barg '
        'uzilgach, ko‘p o‘tmay qizdiriladi va yashilligicha qoladi.\nQora choy uchun esa barg avval so‘litilib, keyin eziladi: '
        'shirasi havodagi kislorod bilan birikib qorayadi, hidi va taʼmi o‘zgaradi. Ulun choyda bu jarayon yarim yo‘lda '
        'to‘xtatiladi.',
        'Kesilgan olmaning qorayishini hamma ko‘rgan, choy bargida ham shunga o‘xshash kimyoviy o‘zgarish yuz beradi. '
        'Qizdirish uni to‘xtatadi, chunki issiqda ferment faolligini yo‘qotadi. Shuning uchun bitta plantatsiyadan ko‘k choy '
        'ham, qora choy ham olish mumkin. Amalda navlar baribir ajratiladi: yirik bargli Assam navi ko‘proq qora choyga, '
        'mayda bargli Xitoy navi ko‘k choyga ketadi.',
        ('choy', r'tea\b')),
}
# Beside SAMPLES['language'], which is a lesson's: how a talk about a language reads.
TALK = Sample(
    'Taqlid so‘z tovushni ham, harakatni ham bildiradi',
    '“Taq-tuq”, “shov-shuv” va “g‘ir-g‘ir” eshitilgan tovushni takrorlaydi. “Yalt-yult”, “lip-lip” va “milt-milt” esa ko‘zga '
    'ko‘ringan harakatni bildiradi, ularda tovush yo‘q.\n'
    'Ikkala turidan ham feʼl yasaladi: “taq” — “taqillamoq”, “yalt” — “yaltiramoq”. Gapda taqlid so‘z ko‘pincha “etmoq” '
    'bilan keladi: “Chiroq lip etib o‘chdi”.',
    'It o‘zbek tilida “vov-vov” deb huradi, ingliz tilida esa “woof-woof”: hayvonning ovozi bir xil, har bir til uni o‘z '
    'tovushlari bilan takrorlaydi. “Shov-shuv” ham tovushdan chiqqan, bugun u ko‘proq mish-mish maʼnosida ishlatiladi. Nega '
    'yozuvchilar bunday so‘zlarni yaxshi ko‘radi? “Chiroq yondi” desak, xabar beramiz, “chiroq milt-milt yondi” desak, '
    'kitobxon uni ko‘z oldiga keltiradi. Takrorlangan taqlid so‘z doim chiziqcha bilan yoziladi.',
    ('taqlid', 'onomatop'))
# A lesson's slides speak to pupils and its notes to the teacher, whatever the subject; a language's own sample does.
LESSON = Sample(
    'Muz eriydi, suv bug‘lanadi',
    'Muz 0 °C da eriy boshlaydi va suvga aylanadi.\n'
    'Suv har qanday haroratda bug‘lanadi, qaynash harorati esa 100 °C.\n'
    'Sovuq oynaga tekkan bug‘ yana suv tomchisiga aylanadi.\n'
    'Muz suvdan yengil, shuning uchun suv yuzida qalqib turadi.',
    'Sinfga bir stakan muz olib kiring va stolga qo‘ying: dars oxirigacha unga nima bo‘lishini bolalarning o‘zi aytsin. '
    'So‘ng so‘rang: “Nega kir salqin kunda ham quriydi?” Javob: suv bug‘lanishi uchun qaynashi shart emas. Ko‘pchilik bug‘ni '
    'ko‘zga ko‘rinadigan narsa deb o‘ylaydi; choynak jo‘mragi oldidagi oq tuman aslida mayda suv tomchilari, bug‘ning '
    'o‘zi ko‘rinmaydi. Daftarga suvning uch holatini chizdiring.',
    (r'muz\b', 'muzla', "bug'", 'qayna', 'agregat', 'suvning (?:uch|holat|aylan)'))

# Who the deck is for and what the talk is to do.
PURPOSES = {
    'university': 'a student’s or teacher’s talk at a university or college: formal, natural academic Uzbek; terms are '
                  'defined where they first appear, claims are explained and supported, and the talk analyses rather '
                  'than only describes',
    'school': 'pupils of a school: everyday words, shorter sentences, each new term explained at once through '
              'something a pupil has seen, examples from their own life; exact, never childish',
    'lecture': 'a lecture: the fullest explanation, theory with its reasoning, each slide taking up where the last '
               'one ended; the notes carry the lecture',
    'seminar': 'a seminar: a problem to argue about, reasons on both sides, a case to work through, and one or two '
               'questions to the group that the slides give the means to answer',
    'research': 'a report on research: the question, material and method, findings and limitations in exact terms; '
                'findings are credited to whoever made them, and none is claimed for the speaker unless the '
                'description gives it',
    'lesson': 'a lesson given by a teacher: what learners will be able to do, explanation with examples, tasks with '
              'their answers, a check at the end; slides speak to the learners, in short lines they can read from their '
              'seats, notes to the teacher',
    'work': 'a talk to colleagues, clients or the public: plain professional language, what the matter is, what it '
            'means for the listener, what to decide or do',
}

# What a deck is, settled by its first call before any slide (uzbek_deck.study).
BRIEF = {'subject': list(SUBJECTS), 'purpose': list(PURPOSES)}


def known(brief):
    """`brief` with a subject and a purpose of the lists above, whatever a model or a stored draft said."""
    brief = brief if isinstance(brief, dict) else {}
    return {'subject': brief.get('subject') if brief.get('subject') in SUBJECTS else 'general',
            'purpose': brief.get('purpose') if brief.get('purpose') in PURPOSES else 'university',
            'audience': str(brief.get('audience') or '')[:200], 'message': str(brief.get('message') or '')[:400]}


def _built(subject):
    return f'{subject.shape}. Made of: {subject.matter}.'


def for_study():
    """The table a deck's first call chooses from: how each subject's deck is built and filled, and what each purpose
    asks."""
    return ('Subjects, each with how its deck is built and what its slides are made of:\n'
            + '\n'.join(f'- {name}: ' + (f'in a lesson, {_built(subject)} In a talk about a language, {_built(ABOUT_LANGUAGE)}'
                                         if name == 'language' else _built(subject)) for name, subject in SUBJECTS.items())
            + '\nPurposes:\n' + '\n'.join(f'- {name}: {text}.' for name, text in PURPOSES.items()))


def _subject(brief):
    return ABOUT_LANGUAGE if brief['subject'] == 'language' and brief['purpose'] != 'lesson' else SUBJECTS[brief['subject']]


def for_plan(brief):
    """What the call that plans a deck's slides is told of its subject and purpose."""
    brief = known(brief)
    subject = _subject(brief)
    return (f"This deck’s subject is {brief['subject']}. What such a deck is built of: {subject.shape}. What its slides are "
            f"made of: {subject.matter}. {subject.care} The anchor of a slide is {subject.anchor}.\n"
            f"It is for {PURPOSES[brief['purpose']]}."
            + (f" Audience: {brief['audience']}." if brief['audience'] else '')
            + (f" What they should take away: {brief['message']}" if brief['message'] else ''))


def _on(sample, topic):
    """Whether a deck is on the sample's own topic: one of its words begins a word of what the customer asked for, or two of
    them stand in the index of the topic. `topic`: (the one, the other)."""
    from .language import normalised
    from .scripts import to_script
    asked, scope = (normalised(to_script(text or '', 'uz')).lower() for text in topic)

    def there(text):
        return sum(re.search(rf"(?<![\w'])(?:{stem})", text) is not None for stem in sample.on)
    return there(asked) > 0 or there(scope) > 1


def _sample(brief, topic):
    """The sample a deck of this brief is shown and how to take it: its subject's, or another where that one is on the
    deck's own topic. A deck on “O‘tkan kunlar” was given a finished slide of the novel as one "about something else", whose
    facts it was not to take: the best known of its topic."""
    if brief['purpose'] == 'lesson':
        kept = [LESSON, SAMPLES['language']][::-1 if brief['subject'] == 'language' else 1]
    else:
        kept = [TALK if brief['subject'] == 'language' else SAMPLES[brief['subject']], SAMPLES['general'], SAMPLES['history']]
    one = next((sample for sample in kept if not _on(sample, topic)), kept[-1])
    return ('This is how one such slide and its notes read. They are about something else: take the manner (plain exact '
            'words, one fact leading to the next, an end that is itself a fact, notes that tell what the slide does '
            f'not), never the facts, the questions or the openings.\nHeadline: {one.heading}\nSlide: {one.slide}\n'
            f'Notes: {one.notes}')


def for_writer(brief, own=False, topic=('', '')):
    """What the calls that write a deck's slides are told of its subject and purpose. `own`: most of its slides hold what
    only the customer can say (uzbek_deck.customers): told what a deck on economics is made of, a thesis on bookkeeping
    was asked for a sum of its own, against the first rule of its category. Nor what the first call made of its listeners and
    of what they should take away, which came out on its slides as facts of the customer's (December 2026). `topic`: as
    `_on` takes it."""
    brief = known(brief)
    subject = _subject(brief)
    told = (f"This deck’s subject is {brief['subject']}, told through the customer’s own facts: what a row of parts lets "
            "you draft beside them keeps to the words of their topic, and no example, sum or case is made up." if own else
            f"This deck’s subject is {brief['subject']}. What its slides are made of: {subject.matter}. {subject.voice} "
            f"{subject.care}")
    if own:
        return f"{told}\nIt is for {PURPOSES[brief['purpose']]}."
    return (f"{told}\nIt is for {PURPOSES[brief['purpose']]}."
            + (f" Audience: {brief['audience']}." if brief['audience'] else '')
            + (f" What they should take away: {brief['message']}" if brief['message'] else '')
            + '\n' + _sample(brief, topic))


def for_review(brief, *, sample=False):
    """What the review of a written deck checks it against: the same pair, the subject's care first; the sample is for
    the call that rewrites. `own` and `topic` in the brief: as for_writer has them."""
    given = brief if isinstance(brief, dict) else {}
    own, topic, brief = bool(given.get('own')), given.get('topic') or ('', ''), known(brief)
    subject = _subject(brief)
    told = (f"Subject: {brief['subject']}, told through the customer’s own facts: no example, sum or case is made up "
            "beside them." if own else
            f"Subject: {brief['subject']}. What must be right: {subject.care} What its slides are made of: "
            f"{subject.matter}. How it reads: {subject.voice}")
    if own:
        return f"{told}\nPurpose: {PURPOSES[brief['purpose']]}."
    return (f"{told}\nPurpose: {PURPOSES[brief['purpose']]}."
            + (f" Audience: {brief['audience']}." if brief['audience'] else '')
            + (f" What the audience should take away: {brief['message']}" if brief['message'] else '')
            + ('\n' + _sample(brief, topic) if sample else ''))
