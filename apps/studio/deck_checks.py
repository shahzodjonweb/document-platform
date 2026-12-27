"""What can be counted in the text of an Uzbek deck: the faults its readers name, found without a model.

Blind reviewers of customers' decks (December 2026) named the same ones on nearly every slide: a line that says its
headline again, lines that wear a label ("Sababi: …"), notes that repeat the slide, one fact told on two slides, a row
of sentences that end alike, set phrases, a headline that names a slot. `read` finds them slide by slide, and

- the review of a new deck is shown them beside each slide (deck_review.py), so it is told where to look;
- the job logs what is left in the finished deck, as codes and counts (`summary`), never its words;
- the tests and scripts/bench_uzbek_decks.py hold sample decks to them, so a change of prompt or model that brings a
  fault back is seen.

A finding is a reason to read a slide again, never to refuse it: every form named here is good Uzbek in its place.
Pure functions over a deck's `content`; reading 45 slides takes a few milliseconds.
"""
import re
from itertools import groupby

from . import layouts
from .uzbek_style import FILLER, STOCK, form, sentences

_APOSTROPHES = str.maketrans({"'": '‘', '’': '‘', 'ʻ': '‘', '`': '‘', 'ʼ': '‘'})
_WORD = re.compile(r'[^\W\d_]+(?:[‘-][^\W\d_]+)*')
_END = re.compile(r'(?<=[.!?…])\s+')
# What a full stop does not end a sentence after: an initial ("A. Smit", "A.S. Pushkin"), an abbreviation ("mil. avv.
# 128-yilda", "Akad. Ya. G‘ulomov") and an article's or a page's letter ("335-m. 2-qismi"); "Balandligi 5 m." is one.
_SHORT = re.compile(r'(?:^|[\s(“«".])[A-Z][a-z‘’ʻʼ]?\.$|\d-[a-z]\.$|(?:^|[\s(“«"])(?:[abhkqstvy]|aa|sh|yy'
                    r'|(?i:mil|avv?|prof|dots|akad|dr|mln|mlrd|taxm|boshq|ko[‘’ʻʼ\'`]ch))\.$')
# Words that say nothing of what a sentence is about.
_COMMON = frozenset(
    'va bilan uchun bu shu ham esa yoki hamda orqali kabi deb emas bor yo‘q bo‘lib bo‘lgan bo‘ladi bo‘ldi qilib qiladi '
    'qilgan edi ekan har bir ikki uch o‘z keyin avval so‘ng ko‘ra ushbu mazkur u ular uning ularning biz siz lekin ammo '
    'biroq agar faqat yana eng juda qanday qaysi nima nega kerak mumkin the and of to is are was were in'.split())
# A label a line opens with ("Sababi: …"); a time, a date or a formula before a colon is none.
_LABEL = re.compile(r'^([^\W\d_][^:.!?=—–]{0,38}):(?=\s)')
# What a clause ends on: a rule before its examples ("Uzun sifat oldidan more keladi: …") is a sentence, not a label. A
# noun may end alike: "Kushon davlati hududi" claims nothing.
_CLAUSE = re.compile(r'(?:(?<!hudu)(?<!ijo)(?<!avlo)(?<!ajdo)(?<!iqtiso)(?<!maqsa)(?<!savo)(?<!fon)(?<!vuju)di|dir|gan|moqda|kerak'
                     r'|mumkin|emas|yo‘q|bor)$')
# What else a statement ends on: a verb in another person or tense, "bor edi", a predicate with -dir left off.
_CLOSED = re.compile(r'(?:di(?:lar|k|m|ng|ngiz)|dilar|yapti|miz|man|san|siz|dimi|gani? yo‘q|edi|ekan|teng|xos|zarur|lozim|shart'
                     r'|yuqori|past|muhim|katta|kichik|oson|qiyin|yengil|og‘ir|iborat|ega|mumkin|kerak)$')
# The labels that only name a line's part in the argument, which its own words can say.
_ROLES = frozenset(
    'sabab sababi sabablari natija natijasi natijada oqibat oqibati avval avvalo dastlab keyin so‘ng oxirida yakunda '
    'misol masalan misoli maqsad maqsadi vazifa vazifasi ahamiyati xususiyati xulosa xulosasi asosi dalil dalili belgisi '
    'holati jarayoni tartibi usuli vositasi farqi sharti muhimi mohiyati mazmuni taʼsiri tasiri roli o‘rni'.split())
# A headline that names a slot of a deck, whatever its topic.
_SLOT_HEADING = re.compile(
    r'^(?:kirish(?: qismi)?|mundarija|ta‘rif|tushuncha(?:si|lar)?|asosiy (?:qism|ma‘lumot(?:lar)?|tushuncha(?:lar)?|qoida'
    r'|jihatlar)|umumiy ma‘lumot(?:lar)?|muhim jihatlar(?:i)?|xususiyat(?:lari|i)|tahlil(?:i)?|natija(?:lar|lari|si)?'
    r'|ahamiyati|misol(?:lar)?|xulosa(?:lar)?)$')
_ANNOUNCED = re.compile(
    r'\b(?:bu|ushbu|mazkur|shu|keyingi) slayd|\bslaydda\b'
    r'|\b(?:ko‘rib|tanishib|to‘xtalib|sanab|aytib|o‘rganib) (?:chiqa|o‘ta)(?:miz|man|ylik)\b|\b(?:tahlil|muhokama) qila(?:miz|man)\b'
    r'|\b(?:tushuntira|to‘xtala|so‘z yurita|tanishtira|o‘rgana|gaplasha)(?:miz|man)\b|^men\b')
# A closing sentence that only says what the sentences before it show, mean or help with. The second list are verbs of
# plain facts too ("Karvonlar bu shaharga chinni olib kelgan"): empty where the sentence only points back.
_CLOSES = r'[^\W\d_]*(?: edi| kerak| mumkin)?[.!]?$'
_TAIL = re.compile(
    r'(?:ko‘rsat(?:ib ber)?|aks et(?!tir)|dalolat ber|guvohlik ber|darak ber|namoyon (?:bo‘l|qil|et)'
    r'|namoyish et|ochib ber|yordam ber|ko‘maklash|imkon(?:ini|iyat|iyatini)? ber|asos bo‘l|zamin (?:yarat|hozirla|bo‘l)'
    r'|sharoit yarat|yo‘l och|turtki (?:ber|bo‘l)|ahamiyat(?:ga ega| kasb et)|o‘rin (?:tut|egalla)|rol o‘yna|aniqlashtir'
    r'|(?:ish|lig|gan)i(?:ni)? (?:och|yorit|belgila)'
    # What a sentence shows is a clause ("… rivojlanganini anglatadi"); what a word or a sign means is a fact of its own
    # ("Misqol og‘irlikni bildiradi").
    r'|(?:(?<!or)[gkq]anini|(?:[gkq]an|mas|yo‘q|bor|kerak|mumkin|zarur|lozim|muhim|shart)ligini) (?:anglat|bildir|ifodala))' + _CLOSES)
_POINTS = re.compile(
    r'(?:^|[,;:] )(?:(?:bu|shu|ushbu|mazkur|bunday|shunday|demak|natija|xulosa)[^\W\d_]*\b.*(?:olib kel|och|yorit|belgila'
    r'|xizmat qil|ta‘sir (?:ko‘rsat|qil|et|o‘tkaz)|talab (?:qil|et)|bog‘liq|aks ettir|boyit|jonlantir|kengaytir|kuchaytir'
    r'|mustahkamla|tasdiqla|ko‘rin|ko‘rish mumkin|hisoblan)|(?:bu|shu) esa\b.*(?:anglat|bildir|ifodala))' + _CLOSES)
# A name or a number of its own, which such a sentence has none of.
_NAMED = re.compile(r'\d|\s[“"«(]?[A-Z][‘ʻ’ʼ\']?[^\W\d_]')
# An order in the polite form ("so‘rang", "yozing"), and the words that only end alike: the owner's -ning, "savollaringiz",
# the past -ding, a loan ("Raqamli marketing" was read as a task, and the claim an editor put there was dropped), a noun or
# a colour, and an English word, which has a w, a c without its h or, in -ing, two consonants at its head.
_LOANS = ('marketing|monitoring|reyting|lizing|miting|[xh]osting|kasting|konsalting|banking|faktoring|mentoring|autsorsing'
          '|kontrolling|injiniring|kopirayting|testing|parking|karting|kemping|boksing|demping|doping|viking')
_IMPERATIVE = (
    r'(?<![\w‘])(?![\w‘]*(?:w|c(?!h)|(?:ding|ohang|' + _LOANS + r'|(?<!o‘)(?<!g‘)(?<!qa)(?<!as)(?<!bu)(?<!say)rang)(?:lar)?(?![\w‘])))'
    r'(?!(?:chang|nahang|tufang|farsang|xarsang|shlang)(?:lar)?(?![\w‘]))'
    r'(?!(?!sh|ch)[b-df-hj-np-tv-z]{2}[\w‘]*(?<!tir)ing(?![\w‘]))'
    r'(?:(?:[\w‘]{2,}(?:(?<!n)ing|ang)|(?:tushun|o‘rgan|foydalan|tayyorlan|ishon)ing)(?:lar)?|[\w‘]+(?<!s)angiz)(?![\w‘])')
# Notes that tell a teacher what to do with the listeners: right in a lesson, wrong in a student's own talk.
_DIRECTED = re.compile(
    r'\b(?:talaba|o‘quvchi|tinglovchi|guruh|sinf|bola|auditoriya)[^\W\d_]*(?:dan|ga|ni)\b[^.!?]{0,200}?' + _IMPERATIVE +
    r'|\bkutiladigan javob')
# A quotation, and the words that give it to somebody: a term, a title or an example sentence in marks is none.
_QUOTE = re.compile(r'[“«"]([^”»"]{12,300})[”»"]')
_ATTRIBUTED = re.compile(
    r'\b(?:deb (?:yoz|ayt|de|taʻrif|ta‘rif|tasvirla|ata|qayd|ko‘rsat|bit)|degan|deydi|dedi|tarzida|so‘zlari|satri|misra|bayt'
    r'|iqtibos|yozadi|yozgan|aytgan|taʼkidla|ta‘kidla|bitilgan|keltirilgan)')
# What the writer was given, spoken of to listeners who never saw it.
_GIVEN = re.compile(r'(?:\b(?:berilgan|keltirilgan|topilgan|taqdim etilgan|mavjud|ushbu|bu|shu) (?:ma‘lumot|dalil|fakt|manba|matn)(?:lar)?(?:da)?'
                    r'|(?:^|[.!?]\s)manba(?:lar)?da)\b[^.!?]*?\b(?:ko‘rsatil|aytil|keltiril|sanal|qayd etil|beril|ko‘rsat|sana|ber|bildir|ayt)'
                    r'ma(?:gan|ydi|di)\w*')
# A remark that something is not proved, not shown or not the same thing: right where a listener would go wrong, a
# refrain by the third slide (one deck warned on seven of its ten that a link is no cause).
# A condition of a rule ("muddat belgilanmagan bo‘lsa") and a plain negative fact ("feʼl zamonni bildirmaydi") are none:
# most of these verbs count only where the sentence is about a source, a finding or what was just said, or denies a whole
# clause ("… taʼsir qilganini aniqlamaydi"). What cannot be done is one where it is a way to read or explain a thing
# ("… bilan tenglashtirib bo‘lmaydi"), not where it is a fact ("suvni siqib bo‘lmaydi").
_NOT = r'\w*?ma(?:ydi|gan|y\b|s\b|slig)\w*(?! (?:bo‘lsa|taqdirda|holda|hollarda))'
_SHOWS = r'(?:tasdiqla|bildir|ko‘rsat|ko‘rsatib ber|belgila|aniqla|hal qil|asosla|ifodala|ajrat|bayon qil)'
_CAVEAT = re.compile(
    r'\b(?:isbotla|isbotlab ber|kafolatla|anglat)' + _NOT + r'|\bisbotlangan emas|\bbir narsa emas'
    r'|\b(?:deb|aytib|xulosa (?:qilib|chiqarib)|tenglashtirib|izohlab|tushuntirib|talqin qilib|(?:deb|sifatida) qabul qilib|belgilab) bo‘lmaydi'
    r'|\bdegani emas|\bdegan (?:xulosa|ma‘no)\w* (?:chiqma|kelib chiqma|bermay)\w*'
    r'|\bdeb (?:ayt|hisobla|tushun|qara)\w* (?:to‘g‘ri emas|bo‘lmaydi|noto‘g‘ri)|\bma‘lum emas\b|\b(?:noma‘lum(?:ligicha \w+)?|bahsli)[.!]?$'
    r'|\bjavob top(?:il)?magan|\b(?:qat‘iy|aniq|yetarli|ishonchli|bevosita) (?:\w+ )?(?:dalil|ma‘lumot|javob)\w* '
    r'(?:yo‘q|yetarli emas|saqlanmagan|qolmagan)|(?:gan|lig|ish)ini (?:\w+ )?' + _SHOWS + r'(?:\w*?|b bo‘l)maydi\b'
    r'|^(?:(?:lekin|biroq|ammo) )?(?:bu|shu|ushbu|mazkur|bunday|(?:\w+ ){0,2}(?:manba|ma‘lumot|dalil|fakt|topilma|natija|raqam|yozuv'
    r'|bitik|hujjat|matn|xabar|rivoyat|tadqiqot|jadval|model|tanga|so‘rov))\w*\b.*?\b' + _SHOWS + _NOT)
# Advice to whoever studies the topic, said to people who came to hear of it: how it is to be read, compared or pictured.
# What somebody has to do ("Sud shartlarni tekshirishi kerak", "Kasallikni erta aniqlash kerak") is a fact of the topic.
_ADVICE = re.compile(
    r'\b(?:tekshir|ajrat|farqla|solishtir|qiyosla|taqqosla|talqin qil|hisobga ol|inobatga ol|e‘tiborga ol|yodda tut|esda tut'
    r'|ehtiyot bo‘l|aniqlashtir|e‘tibor (?:ber|qarat)|(?:deb|sifatida|doirasida) (?:tushun|ko‘r|o‘qi))i?sh (?:kerak|lozim|zarur|darkor)\b'
    r'|\b(?:aralashtir|adashtir|chalkashtir|tenglashtir|qo‘shib yubor|unut|(?:deb|sifatida) (?:tushun|ko‘r|(?:qabul|tasavvur|talqin) qil))'
    r'(?:maslik (?:kerak|lozim|zarur|darkor)|mang(?:iz)?)\b|\b(?:yod|es)(?:ingiz)?da tuting\b'
    r'|\b(?:tenglashtir|tushun|tushuntir|izohla|bahola|(?:talqin|deb qabul) qil)i?sh to‘g‘ri (?:emas|bo‘lmaydi)\b')
# A year, a century or a date: what a slide of a history deck stands on.
_DATED = re.compile(r'\d|\b[IVX]+\b')
_CYRILLIC = re.compile('[\u0400-\u04ff]')
_HEDGE = re.compile(r'\b(?:mumkin(?! emas)|ko‘pincha|odatda|balki|ehtimol)\b')
# "Bu jang emas, balki qamal edi" and "nafaqat …, balki" set two things side by side and doubt neither.
_RATHER = re.compile(r'(\b(?:emas|nafaqat|faqat)\b[^.!?]{0,300}?)\bbalki\b')
# In a deck on law what a party or a court may do is its right ("talab qilishi mumkin"); told that it was doubt, an editor
# made the right into something that happens. What may come about ("kechikishi mumkin") is doubt there too.
_RIGHT = re.compile(r'(?<![\w‘])(?<!kelib )(?<!yuz )(?<!zarar )(?<!ta‘sir )(?!(?:bo‘l|qol|kel|ket|yet|o‘zgar|kechik|cho‘zil|tug‘il|tug‘dir'
                    r'|osh|kamay|tush|yo‘qol|buzil|tasdiqla)i?sh(?:i|lari) )[\w‘]+sh(?:i|lari) mumkin(?! emas)')
# The headline of a list of sources.
_SOURCES = re.compile(r'^(?:(?:foydalanilgan|asosiy|tavsiya etilgan|tavsiya qilingan) )?(?:adabiyot|manba)(?:lar)?(?:i)?'
                      r'(?: va (?:manba|adabiyot)(?:lar)?)?(?: ro‘yxati)?$')
# A slide of fewer words says too little to be worth showing, and notes of fewer too little to speak from.
THIN, NOTES = 22, 28
# How much of a headline's words its first line may hold, and of a note's sentence the slide already has.
RESTATED, ECHOED = 0.6, 0.65
# Two slides tell the same when a sentence of one holds this share of a sentence of the other, topic words apart.
REPEATED, SHARED = 0.6, 3
RUN = 4
# The slides of one talk that may open on the same two words.
ALIKE_OPENED = 2
# How much of a thing's own words a deck has to hold for the thing to count as told.
TOLD = 0.6
# Two items of a slide say the same when they share this much of the longer one.
ALIKE = 0.7
# The share of the words of two headlines that makes them one: "Sotuvchi molni bermadi", "Sotuvchi va'da qilgan molni bermadi".
SAME_HEADED = 0.6
# A line of a conclusion only tells an earlier slide again when that slide has this share of its words.
COPIED = 0.7
# The caveats a talk may have before they are its refrain; a report on research has its limits to tell.
CAVEATS, LIMITS = 1, 2
# The layouts of prose, and the words of one paragraph that are too many to stand alone on a slide.
PROSE, BLOCK = ('paragraph', 'image_text'), 32
# The most lines a list draws (slides.MAX_BULLETS), and the most words notes may come to with a line no slide would show.
MOST_LINES, NOTED = 6, 110
# What each layout draws of an item, in the order it stands on the slide (slide_layouts.py); any other sets it as a line
# (layouts.as_lines).
_FIELDS = {**dict.fromkeys(('agenda', 'process', 'matrix', 'definition', 'quote', 'two_column'), ('label', 'text')),
           **dict.fromkeys(('table', 'comparison'), ('label', 'text', 'value')), 'chart': ('label', 'value')}
# The layouts whose slide is its items: their drawers never look at the body.
_ITEMED = frozenset(('agenda', 'stats', 'big_number', 'timeline', 'process', 'comparison', 'pros_cons', 'cards', 'matrix',
                     'chart', 'table'))
# Every fault `read` names.
CODES = frozenset((
    'heading', 'restated', 'labels', 'undated', 'thin', 'script', 'hollow', 'twins', 'block', 'caveat', 'quoted',
    'endings', 'note_endings', 'tail', 'stock', 'hedged', 'note_thin', 'directed', 'announced', 'given', 'advice', 'echoed',
    'blank', 'novel', 'copied', 'repeated', 'opening'))


def _fold(text):
    return str(text or '').lower().translate(_APOSTROPHES)


def stems(text):
    """What a text is about, as the first five letters of its words: Uzbek adds its endings after them."""
    return {word.replace('‘', '')[:5] for word in _WORD.findall(_fold(text)) if len(word) > 2 and word not in _COMMON}


def body_lines(section):
    return [line.strip() for line in str(section.get('body') or '').split('\n') if line.strip()]


def _items(section):
    return [item for item in section.get('items') or [] if isinstance(item, dict)]


def drawn(section):
    """The layout a slide is drawn in, its picture there (layouts.resolve): one that cannot hold it falls back."""
    return layouts.resolve(section, body_lines(section), 1, 3, True)


def _itemed(section, kind):
    """Whether a slide drawn as `kind` is its items, and its body on no slide."""
    return bool(_items(section)) and (kind in _ITEMED or kind == section.get('layout') == 'two_column' and sum(
        bool(item.get('label') and item.get('text')) for item in _items(section)) == 2)


def fields(section):
    """[(item, [field, …])] of the items a slide draws: what of each says something, in the order it stands there. Read
    label, value, text, every row of a table was "corrected" into its neighbour's column (December 2026)."""
    kind, items = drawn(section), _items(section)
    if kind in ('definition', 'quote', 'big_number'):
        items = items[:1]
    order = _FIELDS.get(kind, ('value', 'label', 'text'))
    if kind == 'table':
        # A chart whose figures cannot be drawn becomes a table, its sentence beside its figure.
        many = len([column for column in section.get('columns') or [] if column])
        order = ('label', 'value', 'text') if section.get('layout') == 'chart' else order[:many]
    return [(item, [key for key in ((('label',) if item.get('label') else ('text',)) if kind == 'pros_cons' else order)
                    if str(item.get(key) or '').strip()]) for item in items]


def filled(section):
    """The fields the items of a slide fill in its layout, or (): told only that "each has its fields", an editor put the text
    of a two_column slide into `value`, which no such slide draws, and did so again."""
    kind = drawn(section)
    return tuple(dict.fromkeys(key for _, keys in fields(section) for key in keys)) if _itemed(section, kind) else ()


def drawing(section):
    """(the lines, [(item, [field, …])]) a slide draws under its headline, as its layout does: its items alone where they
    are its slide, both of a definition and a quotation, and its body's lines, or its items where it has none, of any
    other."""
    lines, rows = body_lines(section), [(item, keys) for item, keys in fields(section) if keys]
    kind = drawn(section) if rows else ''
    if _itemed(section, kind):
        return [], rows
    return (lines, rows) if kind in ('definition', 'quote') else (lines, []) if lines else ([], rows)


def shown(section):
    """Every line a slide shows under its headline: what of each item says something is one of them."""
    lines, rows = drawing(section)
    return lines + [' '.join(str(item[key]).strip() for key in keys) for item, keys in rows]


# A row of a table typed with bars, which no layout makes a table of, and the cell of the rule under its header. Without that
# rule a table is two such rows at least with a space inside their bars: "|a · b| = |a| · |b|" is a formula.
_BARS, _RULE, _SPACED = re.compile(r'^\|.*\|$'), re.compile(r':?-{2,}:?|'), re.compile(r'^\|\s.*\s\|$')


def _typed_table(lines):
    """[the cells of each row] of the table in a slide's lines, its header first and its rule left out; [] without one."""
    rows = [[cell.strip() for cell in line.strip('|').split('|')] for line in lines if _BARS.match(line)]
    kept = [row for row in rows if not all(map(_RULE.fullmatch, row))]
    if len(kept) == len(rows) and (len(rows) < 2 or len(set(map(len, rows))) > 1 or len(rows[0]) < 2
                                   or not all(_SPACED.match(line) for line in lines if _BARS.match(line))):
        return []
    return kept


def _unbarred(section):
    """`section` with a table its writer typed into the body set there as a line a row, the last of many sharing one; left
    out where the slide's columns and items hold it already (one deck in twenty-five, December 2026)."""
    lines, items = body_lines(section), _items(section)
    typed = _typed_table(lines)
    if not typed:
        return section
    held = stems('\n'.join([*map(str, section.get('columns') or ()), *(
        str(item.get(key) or '') for item in items for key in ('label', 'text', 'value'))]))
    said = [f"{row[0]} — {', '.join(cell or '—' for cell in row[1:])}" for row in typed]
    new = [line for line in said if not items or len(stems(line) - held) > 0.4 * len(stems(line))]
    at = next(number for number, line in enumerate(lines) if _BARS.match(line))
    after = [line for line in lines[at:] if not _BARS.match(line)]
    while len(new) > 1 and at + len(new) + len(after) > MOST_LINES:
        new[-2:] = ['; '.join(new[-2:])]
    return {**section, 'body': '\n'.join([*lines[:at], *new, *after])}


def _counted(items, key):
    """Whether the values or the labels (`key`) of a list's items only count them: 1, 2, 3 or a, b, c. Of the figures "28,
    12, 9" none does, nor do the vitamins A, C and D."""
    values = [re.sub(r'[().]', '', str(item.get(key) or '')).strip().lower() for item in items]
    return values in ([str(number) for number in range(1, len(items) + 1)], [chr(ord('a') + at) for at in range(len(items))])


# A list's mark typed at the head of a line, and a decimal without its nought, as English statistics are printed ("p < .05").
_LISTED = re.compile(r'\s*[•·▪◦‣*–—-]\s+(?=\S)')
_NO_NOUGHT = re.compile(r'(?<![\w.,)\]])\.(?=\d+(?!\w|\.\d))')


def _tidied(section):
    """`section` without the marks of a list at the heads of its lines, which a layout that sets prose draws as they stand,
    and with the nought Uzbek writes before a decimal comma. The dashes of a dialogue are no such marks."""
    section = _mapped({'sections': [section]}, lambda text: _NO_NOUGHT.sub('0,', text) if isinstance(text, str) else text)['sections'][0]
    lines = str(section.get('body') or '').split('\n')
    marked = [line.strip() for line in lines if _LISTED.match(line)]
    if not marked or any(line.endswith(('?', '!')) for line in marked):
        return section
    return {**section, 'body': '\n'.join(_LISTED.sub('', line, count=1) if _LISTED.match(line) else line for line in lines)}


def settled(section):
    """`section` with its text where its layout draws it: the drawer of a table, a comparison or a timeline never looks at
    the body, and a list's looks at the items only where the body is empty. The five exercises of a lesson and two
    paragraphs beside a comparison were on no slide (December 2026)."""
    section = _tidied(_unbarred(section))
    lines, items, kind = body_lines(section), _items(section), drawn(section)
    if not lines or not items or kind in ('cover', 'section', 'closing', 'definition', 'quote', 'image_full'):
        return section
    note = str(section.get('notes') or '').strip()
    if _itemed(section, kind):
        there = stems('\n'.join([str(section.get('heading') or ''), *shown(section), note]))
        said = _held('\n'.join([*shown(section), note]), digits=True)
        new = [line for line in lines if len(stems(line) - there) > 0.4 * len(stems(line))
               or not stems(line) and _held(line, digits=True) not in said]
        note = ' '.join([note, *new]).strip()
        return section if new and len(note.split()) > NOTED else {**section, 'body': '', 'notes': note}
    said, counting = _held(' '.join(lines), digits=True), [key for key in ('label', 'value') if _counted(items, key)]
    rows = layouts.as_lines({'items': [
        {key: '' if key in counting else str(value or '').strip() for key, value in item.items()} for item in items]})
    rows = [row for row in rows if f' {_held(row, digits=True)} ' not in f' {said} ']
    while len(lines) > 1 and len(lines) + len(rows) > MOST_LINES:
        lines[-2:] = [f'{lines[-2]} {lines[-1]}']
    while len(rows) > 1 and len(lines) + len(rows) > MOST_LINES:
        rows[-2:] = [f'{rows[-2]}; {rows[-1]}']
    return {**section, 'body': '\n'.join(lines + rows), 'items': []}


def _sentences(text):
    found = []
    for line in str(text or '').split('\n'):
        parts = []
        for part in filter(None, map(str.strip, _END.split(line.strip()))):
            if parts and (_SHORT.search(parts[-1][-40:]) or part.lstrip('“«"(')[:1].islower()):
                parts[-1] = f'{parts[-1]} {part}'
            else:
                parts.append(part)
        found += parts
    return found


def sources(section):
    """Whether a slide lists what the talk was drawn from, by its headline."""
    return bool(_SOURCES.match(_fold(section.get('heading')).strip(' .:')))


def concludes(section):
    """Whether a slide gathers what the talk found, by its headline ("Xulosa: …", "Umumiy xulosalar")."""
    return bool(re.match(r'\W*(?:(?:umumiy|asosiy|yakuniy|qisqa) )?xulosa', _fold(section.get('heading'))))


def content_slides(content):
    """The slides that tell something: not a title page, an outline, a divider or a thank-you."""
    sections = content.get('sections') or []
    last = len(sections) - 1
    return [section for position, section in enumerate(sections)
            if shown(section) and section.get('layout') not in ('cover', 'agenda', 'section', 'closing')
            and not (position == 0 and last > 0)
            and not (position == last > 1 and len(' '.join(shown(section)).split()) < 12)]


def blank(content):
    """The slides that should tell something and show nothing under their headline: a writer now and then leaves one so."""
    sections = content.get('sections') or []
    return [section for section in sections[1:]
            if section.get('layout') not in ('cover', 'section', 'closing') and not shown(section)]


def block(section):
    """The words of a slide whose prose is one block, too long to take in at a glance; else 0."""
    lines = body_lines(section)
    size = len(lines[0].split()) if len(lines) == 1 else 0
    return size if section.get('layout') in PROSE and size >= BLOCK and len(_sentences(lines[0])) > 1 else 0


def hollow(section):
    """The labels of a slide's items that have nothing under them while others do: a card with a title alone."""
    items = [item for item in section.get('items') or [] if isinstance(item, dict)]
    said = [bool(str(item.get('text') or '').strip() or str(item.get('value') or '').strip()) for item in items]
    return [str(item.get('label') or '').strip() for item, full in zip(items, said) if not full] if any(said) else []


def twins(section):
    """The text two items of a slide share, when what stands under one says what stands under another; else ''."""
    said = [(text, stems(text)) for item in section.get('items') or [] if isinstance(item, dict)
            for text in _sentences(item.get('text')) if len(stems(text)) >= 3]
    # A row of a comparison may be the same on both sides, which is what it tells.
    for place, (text, words) in enumerate(said if not section.get('columns') else ()):
        if any(len(words & others) >= ALIKE * max(len(words), len(others)) for _, others in said[:place]):
            return text
    return ''


def opened(section):
    """`section` with a block of prose set as two paragraphs, broken between the sentences nearest its middle."""
    if not block(section):
        return section
    said = _sentences(body_lines(section)[0])
    sizes = [len(sentence.split()) for sentence in said]
    split = min(range(1, len(said)), key=lambda at: abs(sum(sizes[:at]) - sum(sizes) / 2))
    return {**section, 'body': ' '.join(said[:split]) + '\n' + ' '.join(said[split:])}


# An order given to a learner, at the end of a line or before what it is about: "toping", "gapni to‘ldiring:".
_ORDER = re.compile(_IMPERATIVE + r'\s*(?:[.!:;]|$)')
# The -ing of an English example ("They are eating.", "I like fishing"); a task has a verb there too ("was yoki were yozing").
_GERUND = re.compile(r'\b(?:am|is|are|was|were|be|been|not|likes?|loves?|hates?|enjoys?|go|goes|at|by|for|of) '
                     r'(?!(?:yoz|top|tuz|ayt|ber|ol|qil|kirit|tushir|ishlat|[a-z]*tir)ing\b)[a-z]+ing\b')


def orders(text):
    """Whether a headline or a line sets a task ("Bo‘sh joyni to‘ldiring")."""
    return bool(_ORDER.search(_GERUND.sub(' ', _fold(text))))


def asks(section):
    """Whether most of a slide's lines are questions or tasks for the listeners. A question given with its translation or
    its answer is an example, and a table or a row of steps explains."""
    if section.get('columns') or section.get('layout') not in (None, '', 'auto', 'bullets', 'paragraph', 'image_split'):
        return False
    lines = shown(section)
    asked = sum(1 for line in lines if '__' in line or not re.search(r'\s[—→]\s', line) and (line.endswith('?') or orders(line)))
    return asked >= 2 and asked * 2 > len(lines)


# A sentence of the language a lesson teaches, given with its meaning after another such pair on the same line.
_PAIR = re.compile(r'(?<=[.!…])[^\S\n]+(?=[A-ZÀ-ÖØ-Þ][^.!?…—\n]*[.!?…]?\s—\s)')


def paired(section):
    """A slide of a language lesson with each example sentence and its meaning on a line of their own, a question beside its
    answer: run together in a paragraph, pupils could not tell where one ended."""
    body = str(section.get('body') or '')
    apart = _PAIR.sub('\n', body)
    return {**section, 'body': apart} if apart != body and len(body_lines({'body': apart})) <= MOST_LINES else section


def told_by(text, own):
    """Whether `text` is the customer's: it stands in their words (`own`), or most of its own words do."""
    words = stems(text)
    return _held(text, digits=True) in _held(own, digits=True) or bool(words) and len(words & stems(own)) >= TOLD * len(words)


def plain_outline(section, own=''):
    """An outline with its labels alone: what a part is about stands on its own slides. What the customer gave with one
    (`own`, their words), a speaker or a performer, stays."""
    items = section.get('items') or []
    if section.get('layout') != 'agenda' or not all(str(item.get('label') or '').strip() for item in items):
        return section
    return {**section, 'items': [{**item, 'text': item.get('text') if item.get('text') and told_by(item['text'], own) else ''}
                                 for item in items]}


# The headline of a slide that thanks the listeners or asks for their questions; any other last slide says what it says.
_THANKS = re.compile(r'\brahmat|\be‘tibor|\bsavol|\btashakkur|\bminnatdor')
# A way to reach the speaker, which a customer may ask to have on the last slide.
_CONTACT = re.compile(r'@|https?:|www\.|\bt\.me\b|\+?\d[\d ()-]{7,}\d')


def plain_closing(section, own='', deck=''):
    """The slide that thanks the listeners with one short line of the writer's at most: neither its headline again nor
    what the `deck` has told. A way to reach the speaker stays, and so does all the customer gave for it (`own`)."""
    if section.get('layout') != 'closing' or not _THANKS.search(_fold(section.get('heading'))):
        return section
    headline, lines = stems(section.get('heading')), body_lines(section)
    if sum(line.endswith('?') for line in lines) > 1 or any(map(orders, lines)):
        return section  # the questions of a discussion or a task, not a thank-you
    theirs = {line for line in lines if _CONTACT.search(line) or told_by(line, own)}
    kept = [line for line in lines if line in theirs or not (stems(line) and stems(line) <= headline)
            and not (len(line.split()) > 5 and told_by(line, deck))]
    ours = [line for line in kept if line not in theirs]
    if len(' '.join(ours).split()) > 12:
        kept = [_sentences(line)[0] if line == ours[0] else line for line in kept if line in theirs or line == ours[0]]
    return section if kept == lines else {**section, 'body': '\n'.join(kept)}


# A word or a number, whatever stands between them.
_TOKEN = re.compile(r'[^\W_]+(?:[‘-][^\W_]+)*')


def _held(text, digits=False):
    return ' '.join((_TOKEN if digits else _WORD).findall(_fold(text)))


def held(text):
    """`text` as two texts are compared: its words and numbers alone, one apostrophe, small letters."""
    return _held(text, digits=True)


def quotations(text, *, attributed=True):
    """The quotations of `text` of three words or more; `attributed`: only those given as somebody's words. The title of a
    work and a question put to the listeners are none, as the guard of a category deck has it: “Farhod va Shirin” was
    called words nobody can trace, and an edit that named “Boy ila xizmatchi” was thrown away whole."""
    from .categories.facts import _asked, _title
    found = []
    for match in _QUOTE.finditer(text):
        said, around = match.group(1), _fold(text[max(0, match.start() - 90):match.end() + 60])
        if len(_WORD.findall(said)) >= 3 and (not attributed or _ATTRIBUTED.search(around)) \
                and not _title(text, match, said) and not _asked(text, match, said):
            found.append(said)
    return found


def untraced(text, known, *, taught=False):
    """The quotations of `text` that `known` does not have; `taught`: of a deck about a language, whose example sentences
    are nobody's words, so only those given to somebody by name."""
    from .categories.facts import sayings
    found = sayings(text) if taught else quotations(text)
    whole = held(known) if found else ''
    return [said for said in found if held(said) not in whole]


# A word with a capital that does not open its sentence.
_NAME = re.compile(r'(?<=[^\W\d_][ ,;–—-])[ ]?([A-Z][^\W\d_]*(?:‘[^\W\d_]*)*)')


def _mapped(content, change):
    """`content` with `change` made to every text of its slides, its notes and its test questions."""
    changed = {**content, 'sections': [
        {**section, **{key: change(section[key]) for key in ('heading', 'body', 'notes') if key in section},
         **({'items': [{key: change(value) for key, value in item.items()} for item in section['items']]}
            if section.get('items') else {}),
         **({'columns': [change(column) for column in section['columns']]} if section.get('columns') else {})}
        for section in content['sections']]}
    if content.get('questions'):
        changed['questions'] = [
            {**question, **{key: change(question[key]) for key in ('stem', 'answer', 'explanation') if key in question},
             'options': [change(option) for option in question.get('options') or []]} for question in content['questions']]
    return changed


_MARKED = {'“': re.compile(r'«([^«»“”]*)»'), '«': re.compile(r'“([^«»“”]*)”')}
_STRAIGHT = re.compile(r'(?<![\w("=])"(?=[^\W_])([^"\n«»“”]{1,200})(?<=[^\s])"(?!\w)')
# A line of a program, whose marks are its own: name = "Ali", print("…"), {"a": 1}, <a href="…">.
_CODE = re.compile(r'=\s*[fbr]?["\']|\w\([^)\n]*["\']|[{}]|</?[a-z]+[\s>/]|\[\s*"|"\s*\]|<<|^\s*#include\b|"\s*\+|\+\s*"'
                   r'|"[^"\n]*"\s*;\s*$|^\s*echo\s')


def one_quote(content, own='', straight=True):
    """`content` with one kind of quotation marks: “ ”, or « » where the customer's text (`own`) has only those. Marks
    inside others stay. `straight`: whether "…" is a quotation too, as it is not in a line of code: pupils copy it, and
    none runs with “ ” in it."""
    kind = '«' if '«' in own and '“' not in own else '“'
    open_, close = ('«', '»') if kind == '«' else ('“', '”')

    def same(value):
        if not isinstance(value, str):
            return value
        value = _MARKED[kind].sub(rf'{open_}\1{close}', value)
        return '\n'.join(line if _CODE.search(line) else _STRAIGHT.sub(rf'{open_}\1{close}', line)
                         for line in value.split('\n')) if straight else value
    return _mapped(content, same)


def openings(content):
    """{section id: the words it opens on} of the slides whose first line begins as two before it did: "Milodiy I–III
    asrlarda …" stood at the head of six slides of one deck (December 2026)."""
    met, found = {}, {}
    for section in content_slides(content):
        words = ' '.join(body_lines(section)[:1]).split()[:2]
        first = _fold(' '.join(words))
        met[first] = met.get(first, 0) + 1
        if len(words) == 2 and met[first] > ALIKE_OPENED:
            found[section['id']] = ' '.join(words)
    return found


def novel(content, ends):
    """The names and numbers of the slide `ends`, a deck's conclusion, that no slide before it has: a conclusion gathers
    what was told, and what it brings in itself nobody has explained."""
    before, told = [], None
    for section in content.get('sections') or []:
        if section['id'] == ends:
            told = section
            break
        before.append('\n'.join([str(section.get('heading') or ''), *shown(section), str(section.get('notes') or '')]))
    if told is None or not before:
        return []
    earlier, text = '\n'.join(before), '\n'.join(shown(told)).translate(_APOSTROPHES)
    known, numbers = stems(earlier), set(re.findall(r'\d+', earlier))
    names = [match.group(1) for match in _NAME.finditer(text) if len(match.group(1)) > 3 and not stems(match.group(1)) <= known]
    return list(dict.fromkeys(names + [number for number in re.findall(r'\d+', text) if number not in numbers]))


def copied(content, ends):
    """The lines of the slide `ends`, a deck's conclusion, that tell one earlier slide over again: it is to draw the talk
    together, and its listeners have just heard the facts."""
    before, told = [], None
    for section in content_slides(content):
        if section['id'] == ends:
            told = section
            break
        before.append(stems(' '.join([str(section.get('heading') or ''), *shown(section)])))
    lines = [(line, stems(line)) for line in shown(told)] if told is not None else []
    return [line for line, words in lines if len(words) >= 5 and any(len(words & one) >= COPIED * len(words) for one in before)]


def caveats(section):
    """The sentences of a slide and its notes that only say what is not proved, shown or known."""
    return [sentence for text in (*shown(section), section.get('notes')) for sentence in _sentences(text)
            if _CAVEAT.search(_fold(sentence))]


def untold(entries, content):
    """The `entries` (names from the index of a topic, facts looked up for the deck) that no slide or note of it tells."""
    there = stems('\n'.join('\n'.join([str(section.get('heading') or ''), *shown(section), str(section.get('notes') or '')])
                            for section in content.get('sections') or []))
    kept = [(entry.strip(), stems(entry)) for entry in entries]
    return [entry for entry, words in kept if words and len(words & there) < TOLD * len(words)]


_DENIED = re.compile(r'\b(?:emas|yo‘q|na)\b|[^\W\d_]ma(?:ydi|gan|di|y\b|s\b|ng\b|slik)')


def _said(sentence):
    """What two sentences that say the same have alike: their words in order but for the endings, their names of a letter
    or two as they are spelled (a gene AA is not Aa, nor R₁ R₂), their numbers and how many times they deny."""
    folded, spelled = _fold(sentence), (sentence[:1].lower() + sentence[1:]).translate(_APOSTROPHES)
    return (tuple(word.replace('‘', '')[:5] for word in _WORD.findall(folded) if len(word) > 2 and word not in _COMMON),
            tuple(word for word in _WORD.findall(spelled) if len(word) < 3 and word not in _COMMON),
            tuple(re.findall(r'\d+', folded)), len(_DENIED.findall(folded)))


def unsaid(section):
    """`section` with no sentence of its notes that stands on the slide word for word, where enough is left to say."""
    note = str(section.get('notes') or '')
    there = {_said(sentence) for text in shown(section) for sentence in _sentences(text)}
    said = _sentences(note)
    kept = [sentence for sentence in said if len(stems(sentence)) < 4 or _said(sentence) not in there]
    if len(kept) == len(said) or len(' '.join(kept).split()) < NOTES:
        return section
    return {**section, 'notes': ' '.join(kept)}


def claims(heading):
    """Whether a headline says something of its topic: it ends on a verb, asks, or joins its two halves as Uzbek does
    without one (“Muz — suvning qattiq holati”)."""
    said = _fold(heading).strip()
    asked, said = said.endswith('?'), said.strip(' .!?…')
    return bool(asked or _CLAUSE.search(said) or _CLOSED.search(said) or re.search(r'\S\s+[—–]\s+\S', said))


def labels(section):
    """The labels a slide's lines open with, when they are no true list: a role each, or most of three lines or more."""
    lines, worn = body_lines(section), {_fold(role) for role in _ROLES}
    found = [match.group(1) for match in map(_LABEL.match, lines)
             if match and (_fold(match.group(1)).strip() in worn or not _CLAUSE.search(_fold(match.group(1))))]
    roles = [label for label in found if _fold(label).strip() in worn]
    return found if len(lines) >= 3 and len(found) >= 0.6 * len(lines) else roles


def _run(texts, apart=False):
    """The longest row of sentences closing on one form of the verb (-adi, -di, -dir or -gan), that form and how the row
    begins. `apart`: each text stands by itself, a cell or a card, and a row ends with it."""
    longest, row, last, first = (0, '', ''), 0, None, ''
    for text in texts:
        last = None if apart else last
        for sentence in sentences(text):
            now = form(sentence)
            row, first = (row + 1, first) if now == last and now != 'other' else (1, sentence)
            last = now
            if now != 'other' and row > longest[0]:
                longest = row, now, ' '.join(first.split()[:6])
    return longest


# "hisoblanadi" is an empty copula ("eng yirik shahri hisoblanadi") but where a sum is worked out from, on, until or by
# something: "qolgan qarzga hisoblanadi" is the right word in a deck on credit.
_WORKED_OUT = re.compile(
    r'((?:(?<!lar)(?<!lari)dan|(?<!\be)ga|kka|qqa|gacha|guncha|gach|(?:foiz|so‘m|pul|usul|tartib)da|\b(?:uchun|bo‘yicha|asosida|qarab|qayta'
    r'|alohida|muvofiq|ko‘ra|bilan|orqali|quyidagicha|qanday|shunday|qo‘shib|ayirib|chegirib)) )hisoblanadi')


def _worded(text):
    return _WORKED_OUT.sub(r'\1', _fold(text))


def _phrases(text):
    low = _worded(text)
    return [phrase for phrase in dict.fromkeys(STOCK + FILLER) if _fold(phrase) in low]


def _echoed(section):
    """(the sentences of the notes that say what the slide shows, how many sentences were read)."""
    seen = stems(section.get('heading')) | stems(' '.join(shown(section)))
    said = [(sentence, stems(sentence)) for sentence in _sentences(section.get('notes'))]
    said = [(sentence, words) for sentence, words in said if len(words) >= 3]
    return [sentence for sentence, words in said if len(words & seen) >= ECHOED * len(words)], len(said)


def tail(text):
    """The last sentence of a text when it only interprets the rest: no number, no name of its own, and no order to a
    teacher ("… ishlatilishini ko‘rsating"); else ''."""
    said = _sentences(text)
    last = said[-1] if len(said) > 1 else ''
    empty = any(pattern.search(_fold(last).strip()) for pattern in (_TAIL, _POINTS))
    return last if last and empty and not _NAMED.search(last) and not orders(last) else ''


def _hedges(text, rights=False):
    text = _RATHER.sub(r'\1', _fold(text))
    return len(_HEDGE.findall(_RIGHT.sub(' ', text) if rights else text))


def foreign(text, other=None):
    """The runs of `text` that are not Uzbek in its Latin letters: the model slides into Cyrillic Uzbek, Kazakh or
    Mongolian in mid-sentence, about one writing call in six (December 2026).

    `other` (`tongue`): the words of the language a deck is about are its matter. The examples of a lesson of German were
    called slips, "können" and "müssen" taken out of its plan, and every edit that kept them refused.
    """
    from .language import foreign_words
    if other == CYRILLIC_ONE:
        return []
    runs = [' '.join(words) for slipped, words in groupby(str(text or '').split(), lambda word: bool(_CYRILLIC.search(word)))
            if slipped]
    if other == LATIN_ONE:
        return runs
    return runs + [word for word in foreign_words(text, 'uz') if not any(word in run for run in runs)]


# The letters of the language a deck is about, where that is one beside Uzbek.
CYRILLIC_ONE, LATIN_ONE = 'cyrillic', 'latin'
# A language a request is about: "rus tili darsi", not "rus tilida yozing".
_A_LANGUAGE = re.compile(r'(\w+)\s+(?:til(?:i|idan|ini|ining)|язык\w*)\b', re.IGNORECASE)


def tongue(asked, subject):
    """The letters of the other language an Uzbek deck has words of, one on a language: Cyrillic where Russian, Kazakh …
    was `asked` for, in which the rest of the app leaves such words too, else Latin. None for any other deck, a history of
    the Russo-Japanese war among them."""
    from .language import normalised, other_cyrillic_language_named
    asked = str(asked or '')
    if any(map(other_cyrillic_language_named, [asked] if subject == 'language' else _A_LANGUAGE.findall(normalised(asked)))):
        return CYRILLIC_ONE
    return LATIN_ONE if subject == 'language' else None


def repeats(content, notes=False):
    """[(earlier id, later id, words)]: the later slide holds a sentence that tells what a sentence of the earlier does.

    Words most slides have (the topic's own) count for nothing; a conclusion may gather what the deck told, so the last
    content slide is never the later one. `notes`: what the speaker says over the slides is read with them.
    """
    slides = content_slides(content)
    held = [(section['id'], [(line, stems(line)) for text in (*shown(section), *([section.get('notes')] if notes else []))
                             for line in _sentences(text)]) for section in slides]
    spread = {}
    for _, lines in held:
        for word in set().union(*(words for _, words in lines)) if lines else ():
            spread[word] = spread.get(word, 0) + 1
    topic = {word for word, count in spread.items() if count >= max(3, len(held) / 3)}
    # The words of its own each sentence has, once: a text that loops is read as the one sentence it says.
    held = [(name, {frozenset(words - topic): line for line, words in sorted(lines, key=lambda one: len(one[0]))
                    if len(words - topic) >= SHARED}) for name, lines in held]
    found = []
    for later in range(1, len(held) - 1 if len(held) > 3 else len(held)):
        for earlier in range(later):
            best = None
            for words, line in held[later][1].items():
                for others in held[earlier][1]:
                    common = len(words & others)
                    if common >= SHARED and common >= REPEATED * min(len(words), len(others)):
                        best = line if best is None or len(line) > len(best) else best
            if best is not None:
                found.append((held[earlier][0], held[later][0], ' '.join(best.split()[:8])))
    return found


def same_headed(content):
    """[(earlier id, later id)] of the slides whose headline says what an earlier one's says."""
    headed = [(section['id'], stems(section.get('heading'))) for section in content_slides(content)]
    return [(earlier, later) for place, (later, words) in enumerate(headed) for earlier, others in headed[:place]
            if len(words & others) >= max(2, SAME_HEADED * max(len(words), len(others)))]


# What a fault says of a sentence that stands in the notes, where it can be struck without leaving a hole on the slide.
IN_NOTES = 'the notes: '


def read(content, *, fixed=(), notes=True, lesson=False, known=None, taught=False, ends=None, dated=False, rights=False,
         warnings=CAVEATS, spared=None, other=None):
    """{section id: [(code, what the review is told)]} for each content slide with something to read again.

    `fixed`: the ids whose headline is the template's, never judged. `notes`: whether the deck is to have any.
    `lesson`: whether they are a teacher's, who is told what to do with the class. `known`: the text a quotation may
    come from (the customer's, what was looked up); None leaves quotations unread. `taught`: whether the deck is about a
    language (`untraced`). `ends`: the id of the slide that gives the deck's answer, where one does. `dated`: whether the
    deck tells of the past, where a slide says when. `rights`: whether it is on law, where what a party may do is no doubt.
    `other`: the letters of another language it has words of (`tongue`).
    `warnings`: how many times the talk may say what is not proved or not known. `spared`: {id: the codes that are no
    fault there}, for a slide whose form somebody else has set: a lesson's aims wear the labels its teacher must write.
    """
    found, warned, spared = {}, 0, spared or {}

    def add(section_id, code, said):
        if code not in spared.get(section_id, ()):
            found.setdefault(section_id, []).append((code, said))
    for section in content_slides(content):
        name, lines, note = section['id'], shown(section), str(section.get('notes') or '')
        headline, text = stems(section.get('heading')), ' '.join(lines)
        words = len(text.split())
        if name not in fixed:
            if _SLOT_HEADING.match(_fold(section.get('heading')).strip(' .:!?')):
                add(name, 'heading', 'the headline names a slot, not a point')
            first = _sentences(lines[0])[:1]
            if len(headline) >= 2 and first and len(headline & stems(first[0])) >= RESTATED * len(headline):
                add(name, 'restated', 'the first line says the headline again')
        worn = labels(section)
        if worn:
            add(name, 'labels', 'lines wear labels: ' + ', '.join(f'“{label}:”' for label in worn[:4]))
        if dated and section.get('layout') != 'agenda' and words and not _DATED.search(f"{section.get('heading') or ''} {text}"):
            add(name, 'undated', 'no year or century on the slide: say when it was, if you are certain')
        if words < THIN:
            add(name, 'thin', f'only {words} words on the slide')
        stray = foreign(f"{section.get('heading') or ''}\n{text}\n{note}", other)
        if stray:
            add(name, 'script', 'not Uzbek in Latin letters, to be written anew: ' + ', '.join(f'“{run}”' for run in stray[:4]))
        empty = hollow(section)
        if empty:
            add(name, 'hollow', 'nothing stands under ' + ', '.join(f'“{label}”' for label in empty[:4]))
        same = twins(section)
        if same:
            add(name, 'twins', f'two items say one thing: “{" ".join(same.split()[:8])} …”; each has its own to tell')
        if block(section):
            add(name, 'block', f'{block(section)} words in one block: two short paragraphs, or a formula on its own line')
        for said in caveats(section):
            warned += 1
            if warned > warnings:
                add(name, 'caveat', f'one more remark on what is not proved, shown or known: “{" ".join(said.split()[:9])} …”; '
                                    'say what is')
        for said in untraced('\n'.join([*lines, note]), known, taught=taught) if known is not None and (
                taught or not lesson) else ():
            add(name, 'quoted', f'words nobody can trace, given as a quotation: “{" ".join(said.split()[:8])} …”; tell their '
                                'sense without quotation marks')
        # No reader hears a row in the events of a timeline, but its editor bent a cell out of shape to break one.
        run, ending, first = _run([*body_lines(section), *(str(item.get('text') or '') for item in section.get('items') or [])],
                                  apart=drawn(section) in _ITEMED)
        if run >= RUN:
            add(name, 'endings', f'{run} sentences in a row end on {ending}, from “{first} …”')
        run, ending, first = _run([note])
        if run >= RUN:
            add(name, 'note_endings', f'{run} sentences of the notes in a row end on {ending}, from “{first} …”')
        for part, end in (('slide ends', tail('\n'.join(lines))), ('notes end', tail(note))):
            if end:
                add(name, 'tail', f'the {part} on a sentence that only says what the rest shows or helps with: '
                                  f'“… {" ".join(end.split()[-6:])}”')
        stock = _phrases(f'{text} {note}')
        if stock:
            add(name, 'stock', 'set phrases: ' + ', '.join(f'“{phrase}”' for phrase in stock[:4]))
        hedges = _hedges(f'{text} {note}', rights)
        if hedges >= 3:
            add(name, 'hedged', f'mumkin, odatda and the like {hedges} times')
        if notes:
            size = len(note.split())
            if size < NOTES:
                add(name, 'note_thin', f'the notes hold {size} words')
            directed = None if lesson else _DIRECTED.search(_fold(note))
            if directed:
                add(name, 'directed', 'the notes of a talk tell a teacher what to do: '
                                      f'“{" ".join(directed.group(0).split()[:6])} …”')
            announced = _ANNOUNCED.search(_fold(note))
            if announced:
                add(name, 'announced', f'the notes announce: “{announced.group(0).strip()}”')
            given = _GIVEN.search(_fold(f'{text} {note}'))
            if given:
                add(name, 'given', f'speaks of what the writer was given, which no listener saw: “{" ".join(given.group(0).split()[:9])}”')
            advice = None if lesson else _ADVICE.search(_fold(note))
            if advice:
                add(name, 'advice', f'the notes advise whoever studies the topic: “{advice.group(0)}”; tell the listeners '
                                    'something of it instead')
            echoed, said = _echoed(section)
            if said and len(echoed) >= max(1, round(said / 2)):
                add(name, 'echoed', 'the notes say what the slide shows: '
                                    + ', '.join(f'“{" ".join(sentence.split()[:7])} …”' for sentence in echoed[:3])
                                    + '; tell something else there')
    for section in blank(content):
        add(section['id'], 'blank', 'nothing stands under the headline: write the slide, from planned where it is given')
    new = novel(content, ends) if ends else []
    if new:
        add(ends, 'novel', 'the conclusion brings in what no slide before it told: ' + ', '.join(f'“{word}”' for word in new[:6])
            + '; gather what the slides found instead')
    for line in copied(content, ends) if ends else ():
        add(ends, 'copied', f'only tells an earlier slide again: “{" ".join(line.split()[:9])} …”; set what two slides found '
                            'side by side instead')
    said = {section['id']: ' '.join(str(section.get('notes') or '').split()) for section in content_slides(content)}
    for earlier, later, words in repeats(content, notes):
        add(later, 'repeated', f'{IN_NOTES if words in said[later] else ""}tells what {earlier} tells: “{words} …”')
    for earlier, later in () if lesson else same_headed(content):
        if later not in fixed:
            add(later, 'repeated', f'its headline says what the headline of {earlier} says; it names what only this slide tells')
    for name, words in openings(content).items():
        add(name, 'opening', f'opens on the words two slides before it opened on: “{words} …”; open on what this one alone has')
    return found


def summary(content, **reading):
    """{code: slides} of what is left to fault in a finished deck: what the job logs. `reading`: as `read` takes it."""
    counted = {}
    for entries in read(content, **reading).values():
        for code in {code for code, _ in entries}:
            counted[code] = counted.get(code, 0) + 1
    return dict(sorted(counted.items()))
