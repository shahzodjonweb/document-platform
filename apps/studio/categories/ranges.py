"""Both ends of a range the customer writes once, for numbers.py.

A price range is written with one scale word for its two numbers ("150-400 ming so‘m", "от 5 до 8 млн", "$5-10M",
"besh-olti ming"), with the thousands at its end alone ("150-400 000 so‘m"), or as two full prices whose hyphen makes
`numbers.PHONE` take them for one long number ("150 000-400 000 so‘m"). The paper then tells each price in full ("150
ming so‘mdan 400 ming so‘mgacha"), or shortens the two the customer wrote in full ("150–400 ming so‘m"), and one true
price was blanked, or both (25 December 2026). So each number of a range is also known by its value with the range's
scale: the customer's gives that value, the paper's is found by it. And a scale word with an ending counts as one
without: "150 mingdan 400 minggacha", "10 mlngacha".

A label and its price are written the same way: "razmer 42 - 350 ming", "Vizitka 100 - 150 ming" (a hundred cards),
"2023 – 40 ming", "soat 18 dan 150 ming", "3 filial va 40 ming mijoz", "1-150 ming, 2-280 ming". A thousand read into
one of those would let a price through that nobody gave, so only what reads as a range on its face is one (`_shares`,
`_labelled`, `_listed`), and whatever may be either stays as it was before: its first number is itself alone. A dash
with spaces is how a label's price is written, so it makes a range only right after a word of price.
"""
import re
from collections import defaultdict
from decimal import Decimal
from typing import NamedTuple

from ..uzbek import to_latin
from . import numbers

GAP, APOSTROPHE = numbers.GAP, numbers.APOSTROPHE
DASH = r'(?:[-‐-―−~]|\.{2,3}|…)'
JOIN = re.compile(
    rf"(?P<dash>{DASH})|(?P<spaced>{GAP}*{DASH}{GAP}*)|(?P<slash>{GAP}*/{GAP}*)"
    rf"|{GAP}*-?(?P<dan>dan|дан)(?:{GAP}+(?:to|boshlab|бошлаб))?{GAP}+"
    rf"|{GAP}+(?P<to>до|to|up{GAP}+to|till|until){GAP}+|{GAP}+(?P<or>yoki|ёки|или|or){GAP}+"
    rf"|{GAP}+(?P<and>va|ва|и|and){GAP}+|{GAP}+(?P<with>bilan|билан){GAP}+", re.IGNORECASE)
# A number in digits as the reader's patterns take it, and one of the numbers `numbers.PHONE` reads as one.
TOKEN = re.compile(rf"\d{{1,3}}(?:{GAP}\d{{3}})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*")
PIECE = re.compile(r"\d(?:[\d \u00a0]*\d)?")
WHOLE = re.compile(rf"\d{{1,3}}(?:{GAP}\d{{3}})*|\d{{4,}}")
SCALE_WORDS = "ming|минг|mln|млн|mlrd|млрд|million|миллион|milliard|миллиард"
# A scale word with any ending `numbers.SCALE` leaves unread; "dan" stays for JOIN. A Cyrillic "к" glued to its number
# may be a thousand too (`_scale`).
SCALE = re.compile(
    rf"{GAP}*(?P<word>{SCALE_WORDS})\.?(?:(?=-?(?:dan|дан)(?!\w))|-?(?:g?acha|ga|ni(?:ng)?|da(?:gi)?|cha|lik\w*|ta\w*"
    r"|г?ача|га|ни(?:нг)?|да(?:ги)?|ча|лик\w*|та\w*)?(?!\w))|(?P<glued>к)(?!\w)", re.IGNORECASE)
MONEY = re.compile(
    rf"{GAP}*(?:[$€£₽]|(?:so{APOSTROPHE}?m(?:lik\w*|dan|ga|gacha|ni(?:ng)?|da(?:gi)?|cha|i)?"
    r"|sum(?:s|lik|dan|ga|gacha|ni)?|soums?|uzs|usd|eur|euros?|evro\w*|yevro\w*|rub|rubl\w*|aqsh|doll[ao]r\w*"
    r"|с[уўо]м(?:лик|дан|гача|га|а|ов|ы)?|руб|рубл\w*|долл\w*|евро|сша)(?!\w))", re.IGNORECASE)
SOUMS = re.compile(rf"so{APOSTROPHE}?m|sum|soum|uzs|с[уўо]м", re.IGNORECASE)
SIGN = re.compile(r"(?:[$€£]|(?<![^\W\d_])(?:usd|eur|rub))\s*\Z", re.IGNORECASE)

# A word of price, never one that only begins as it does: "Rentgen", "центр", "foydalanish", "haqiqiy", "кредитор".
PRICES = (
    rf"(?<![^\W\d_])(?:(?:tan)?narx|qiymat|summa|to{APOSTROPHE}lov|by?udjet|xarajat|tushum|daromad|foyda(?!l)|maosh"
    rf"|oylik|haqi(?!da|q)|ijara(?!chi)|kredit(?!or)|qarz(?!dor)|sarmoya(?!d)|invest(?!or)|mablag{APOSTROPHE}?|aylanma"
    r"|цен(?!т|з)|(?:себе)?стоимост|стоит|стоят|оплат|сумм|доход|выручк|прибыл|зарплат|оклад|аренд(?!ат|од)|вложен"
    r"|расход(?!н)|затрат|плат[её]ж|взнос|price|cost(?!u)|budget|fees?(?!\w)|amount|revenue|income|salar|wage"
    r"|rent(?!g|er)|profit|loan)[^\W\d_]*")
PRICE_RIGHT_BEFORE = re.compile(rf"{PRICES}\s*[-–—:=]?\s*\Z", re.IGNORECASE)
COSTS = re.compile(r"(?<![^\W\d_])(?:narx|цен(?!т|з)|стоит|стоят|costs?|prices?)[^\W\d_]*\s*:?\s*\Z", re.IGNORECASE)
# What a range whose dash has spaces begins right after: a word of price ("Narxi: 150 - 400 ming"), never with a dash of
# its own ("ijara - 2 - 14 mln": two rents), a currency sign, "a month", or "about".
OPEN = re.compile(
    rf"(?:{PRICES}\s*[:=]?|[≈~$€£]|(?<![^\W\d_])(?:(?:oy|kun|yil|soat)iga|(?:hafta|sutka)siga|kunlik|taxminan"
    rf"|o{APOSTROPHE}rtacha|в (?:месяц|день|год|неделю|час|сутки)|между|около|примерно"
    r"|(?:per|a) (?:month|day|year|week|hour)|between|about|around))\s*\Z", re.IGNORECASE)
BETWEEN = re.compile(rf"(?<![^\W\d_])(?:between|между|по){GAP}+\Z", re.IGNORECASE)
BETWEEN_AFTER = re.compile(
    rf"[^.,;\n\d]{{0,20}}(?<![^\W\d_])(?:oralig{APOSTROPHE}|orasi|o{APOSTROPHE}rtasi|оралиғ|ораси|ўртаси)",
    re.IGNORECASE)
# Until how much, never until when: "10 dan 90 ming so‘mgacha", not "10 dan 90 ming so‘m kechgacha".
UP_TO = re.compile(
    rf"(?:{GAP}*(?:{SCALE_WORDS}|so{APOSTROPHE}?m|sum|с[уўо]м|aqsh|сша|dollar|доллар|evro|yevro|евро|rubl|рубл|usd|\$"
    r"|ta|та|nafar|нафар|kishi|киши|dona|дона|tonna|тонна|mijoz|мижоз)(?:i|и)?\.?)*"
    rf"{GAP}*-?(?:g?acha|г?ача|ga{GAP}+qadar|га{GAP}+қадар)(?!\w)", re.IGNORECASE)
FROM = re.compile(r"(?<![^\W\d_])(?:от|со?|from)\s+\Z", re.IGNORECASE)
# "Bir-ikki million so‘m", "один или два миллиона", "one to two million": `numbers.SPELLED` reads no "one" there, for it
# is "a" too, so the customer's two million gives one million beside it.
ONE = re.compile(
    rf"(?<![^\W\d_])(?:bir|бир|од(?:ин|н(?:а|у|ой|ого))|one)(?:{DASH}|{GAP}+(?:yoki|ёки|или|or|до|to){GAP}+)\Z",
    re.IGNORECASE)
# "Дети до 12-20 тыс. сум", "старше 7-40 тыс": until or from what, whose price stands after the dash.
UNTIL = re.compile(r"(?<![^\W\d_])(?:до|от|со?|старше|младше|более|больше|свыше|менее|меньше|up to|from|under|over"
                   r"|above|below|than|till|until)\s+\Z", re.IGNORECASE)
# What stands after the last number of "от 150 тыс. до 400": never a noun it counts.
CLOSED = re.compile(rf"{GAP}*(?:[.,;:!?)\n]|\Z)|{MONEY.pattern}", re.IGNORECASE)
# One more price after a range's last number: "Kreslo 2-5 mln so‘m - 10 mln so‘m" is two of five million each.
COLUMN = re.compile(
    rf"(?:{MONEY.pattern})?{GAP}*{DASH}{GAP}*\d[\d\u00a0 .,]*"
    rf"(?:[$€£]|{SCALE_WORDS}|тыс|thousand|so{APOSTROPHE}?m|sum|с[уўо]м)", re.IGNORECASE)


def _before(words, end=r"[.:]?\s*[-–—]?\s*"):
    return re.compile(rf"(?<![^\W\d_])(?:{words}){end}\Z", re.IGNORECASE)


# What a number names, right before it: a size, a code, an age, an order; a make or a set, with no spaced dash between
# ("iPhone 15-17 mln", but "iPhone - 8-12 mln"); a part, by a small number only ("paket 1-2 mln"); a day of a month
# ("yanvar 12-40 mln"), an hour; a phone, which begins with two digits; how many there are, before a price ("gul soni
# 25-150 ming so‘m").
CLOSE = r"(?:\s+|-)"
ATTRIBUTE = _before(
    rf"razmer(?:i|lari?)?|o{APOSTROPHE}lcham\w*|raqami?|nomeri?|kodi?|art|artikul\w*|modeli?|versiya\w*|seriya"
    r"|yosh(?:i|da)?|band|modda|reyting|baho|ball|lot|id|t/r|no(?=\.)|(?-i:N[oO])|n|shartnoma\w*|buyurtma"
    r"|размер(?:ы|ов)?|верси[яи]|возраст|страниц|пункт|статья|оценка|договор|заказ|sizes?|numbers?|codes?|articles?"
    r"|models?|versions?|series|ages?|aged|pages|items?|rating|order|contract|invoice")
MAKE = _before(r"iphone|ipad|galaxy|redmi|windows|playstation|xbox|ryzen|айфон|set|сет|kombo|комбо", CLOSE)
SMALL = _before(
    rf"bosqich|variant|paket|tarif|guruh|gruppa|o{APOSTROPHE}rin|xona|blok|modul|bo{APOSTROPHE}lim|dars|sinf|filial"
    r"|qavati?|smena|kun|hafta|oy|chorak|yil|этап|групп[аы]|комнат[аы]|кабинет|модуля|раздел|глава|урок|класс|место"
    r"|филиал[аы]?|этаж|смена|день|неделя|месяц|квартал|год|stage|phase|option|package|tier|group|room|module|section"
    r"|unit|lesson|class|grade|level|floor|shift|step|branch|branches|day|week|month|quarter|year", CLOSE)
DAY = _before(numbers.MONTH, CLOSE)
HOUR = _before(r"soati?|vaqti?|seans|час|время|time|hour")
TELEPHONE = _before(r"tel|telefon(?:i|imiz)?|faks|aloqa|whatsapp|telegram|phone|fax")
HOW_MANY = _before(r"soni|сони|количество|кол-во|число|quantity|qty")
# What such a word has where the number after it does not name it: a number of its own ("2-bosqich", "birinchi oy", "1-й
# этаж"), which one it is ("o‘tgan oy", "this week"), or what a price is for ("har oy", "в месяц", "a day").
OWN = re.compile(
    rf"(?:\d(?:-?(?:st|nd|rd|th|[а-яё]{{1,2}}))?[-–— \u00a0]*|(?<![^\W\d_])(?:bir|bitta|har|bu|shu|ushbu|joriy"
    rf"|o{APOSTROPHE}tgan|keyingi|oxirgi|\w+nchi|кажд\w+|од(?:ин|н\w+)|эт\w+|прошл\w+|текущ\w+|следующ\w+|последн\w+"
    r"|перв\w+|втор\w+|трет\w+|четв[её]рт\w+|за|в|на|per|an?|one|this|last|next|each|every|first|second|third|fourth)"
    r"\s+)\Z", re.IGNORECASE)
# The thing a number is a part of: "№125-150", "M200-450", "T-150-400", "1/150-400", "30 × 40-60 ming", "3 ga 4-6 mln",
# "2+1-5 ming", "Beton M 200-450 ming"; never the dish of "Osh-25-30 ming", the bold of "**Narxi:** 150-400 ming", the
# star of "Mehmonxona 5* 150-400 ming", nor the words of "A 5-10 million budget" and "SO‘M 150-400 MING".
PART_OF = re.compile(
    rf"(?:[№#]{GAP}*|[^\W\d_]|(?<![^\W\d_])(?:[^\W\d_]{{1,2}}|[A-ZА-ЯЁЎҚҒҲ]{{3,}})[-–—]"
    rf"|\d(?:[/\\*×+]|{GAP}[/\\*×+]{GAP}|{GAP}*[xXхХ]{GAP}*|{GAP}+(?:ga|га|на|by){GAP}+)"
    rf"|(?<![^\W\d_])(?<!{APOSTROPHE})[B-HJ-TV-ZМ]{GAP})\Z")
WORD_DASH = re.compile(r"[^\W\d_][-–—]\Z")
CYRILLIC = re.compile('[а-яёўқғҳ]', re.IGNORECASE)
MARKUP = re.compile(rf"(?<!\d)(?<!\d{GAP})\*+|_+")  # never the sign of "30*40" or "30 * 40"

# The last number of a range is at most this many times its first: where only a range can be meant ("narxi 1-20 mln", "5
# dan 90 minggacha"), after any other word ("Kiyim 50-500 ming", not "Масло 5-90 тыс", litres), and elsewhere.
WIDEST, WIDE, NARROW = 20, 10, 5
LONGEST = 4  # numbers in one range
# Where an item of a list ends; a number that names one ("2024 - 60-70 mln"); an item that tells how many of something
# its price is for ("5 ta - 20 ming so‘m", "10 va undan ko‘p - 35 ming", not "2 этап - 5-8 млн" or "80 ming - 120
# ming"), or is a pair without its scale ("36-180, 38-190, 40-200 тыс. сум").
ITEM = re.compile(r"[\n,;•/]|(?<=[^.][.!?])\s|(?<!\w)(?:va|hamda|ва|и|and)(?!\w)", re.IGNORECASE)
NUMBERED = re.compile(r"\d\s+[-–—]\s*\Z|\d\s*:\s*\Z")
COUNTED = re.compile(
    rf"\d[\d\s.,]*(?!(?:{SCALE_WORDS}|тыс)\.?{GAP}*[-–—])(?:[^\W\d_]+(?:{APOSTROPHE}[^\W\d_]+)?\.?{GAP}*){{1,4}}"
    rf"[-–—:=]{GAP}*(?!\d[\d.,]*{GAP}*[-–—]{GAP}*\d)\d")
PAIR = re.compile(rf"\d{GAP}*[-–—]{GAP}*\d[\d.,]*\s*\Z")
# The phone keys of a long number that is no pair of prices, given under a name of their own too, by which the paper's
# pair is known as it was before: "Krossovka 42 350 000-450 000 so‘m" is read as one number, and its price stays "350
# 000-450 000 so‘m". A pair of prices gives none: "170 000-400 000" ends as the customer's "150 000-400 000" does.
TEL, TAIL = 'tel:', 'tail:'
# An Uzbek count in words and its ending, which makes it how many, which or when ("beshta", "o‘ntasi", "beshda"), never
# how much; "dan" is where a range begins ("beshdan o‘n minggacha").
COUNT = re.compile(r"(?:bir|yuz|ming|" + '|'.join(stem for stem, _ in numbers.UZ_STEMS) + r")"
                   r"(?P<ending>ta\w*|[gkq]a(?:cha)?|da(?:gi)?|ni(?:ng)?|dan)?\Z")


class Side(NamedTuple):
    """A number as an end of a range: where it starts, where its digits and its own scale word end, the counts it may
    mean ("1,150" two), and that word's power of ten (0 without one)."""

    start: int
    digits: int
    end: int
    counts: tuple
    power: int


class Row(NamedTuple):
    """A range of the text, or a label and its price: where it stands, its first and last values, the values its numbers
    gain, by their place among the text's, and whether one of them is written without its scale."""

    start: int
    stop: int
    low: Decimal
    high: Decimal
    gains: dict
    short: bool


def ranged(text, read, cyrillic=True):
    """The Numbers `read` in `text`, in order, each number of a range known by its value with the range's scale too."""
    read, gains, rows = list(read), defaultdict(frozenset), []
    for at, number in enumerate(read):
        if number.kind == 'phone':
            rows.append(_prices(text, at, number))
            continue
        top = _side(text, number, cyrillic)
        if top is None or not top.power and max(top.counts) < 1000 and not numbers.GLUED_SCALE.match(text, top.digits):
            continue  # only a number with a scale, or with thousands, ends a range
        if top.power:
            gains[at] |= _scaled(top.counts, top.power)  # "400 minggacha"
            near = _near(text, top.start)
            if 1 < top.counts[0] <= NARROW and ONE.search(near):
                read[at] = number._replace(extra=number.extra | _scaled((Decimal(1),), top.power))
            after = _side(text, read[at + 1], cyrillic) if at + 1 < len(read) else None
            # "от 150 тыс. до 400": the last number has the first one's scale. Not "15 mingdan 18 gacha", till six.
            if after is not None and not after.power and CLOSED.match(text, after.end) and FROM.search(near) \
                    and _join(text, top, after) == 'to' and _within(top.counts, after.counts, NARROW):
                gains[at + 1] |= _scaled(after.counts, top.power)
        rows.append(_chain(text, read, at, top, cyrillic))
    rows = sorted((row for row in rows if row is not None), key=lambda row: row.start)
    listed = _listed(text, rows)
    priced = set()
    for at, row in enumerate(rows):
        for place, keys in row.gains.items() if at not in listed else ():
            number = read[place]
            if number.kind == 'phone':
                # Two prices with a hyphen between them are known by both of them, or as the one long number they were
                # read as before: "150 000 400 000 so‘m", the customer's hyphen forgotten.
                before = _tails(number.needs[0]) | {key for key in number.needs[0] if not key.startswith(TEL)}
                read[place] = number._replace(needs=tuple(before | {key} for key in keys),
                                              gives=number.needs[0] | frozenset(keys))
                priced.add(place)
            else:
                gains[place] |= keys
    for place, keys in gains.items():
        read[place] = read[place]._replace(needs=(read[place].needs[0] | keys,))
    for place, number in enumerate(read):
        tails = _tails(number.needs[0] | number.extra)
        if tails and place not in priced:
            read[place] = number._replace(extra=number.extra | tails)
    for place in sorted(priced, reverse=True):
        number, word = read[place], read[place + 1] if place + 1 < len(read) else None
        if word is not None and word.end == _scale(text, number.start, number.end, ())[1]:
            # The scale word of "50-100-150 ming so‘m" is no thousand of its own.
            read[place:place + 2] = [number._replace(end=word.end, extra=number.extra | word.needs[0])]
    return read


def _tails(keys):
    """The phone keys among `keys` under the name a pair of prices is known by (`TAIL`)."""
    return frozenset(TAIL + key[len(TEL):] for key in keys if key.startswith(TEL))


def _scaled(counts, power):
    return frozenset(numbers.canon(count * Decimal(10) ** power) for count in counts)


def _within(counts, highs, spread):
    """The counts that may begin a range ending in one of `highs`."""
    return [count for count in counts if any(0 < count < high <= count * spread for high in highs)]


def _near(text, start):
    """What stands before a number, without the marks of bold and italics: "**Narxi:** 150 - 400 ming"."""
    return MARKUP.sub('', text[max(0, start - 40):start])


def _forms(text):
    """What stands before a number, and its Uzbek Cyrillic put in Latin."""
    return (text, to_latin(text)) if CYRILLIC.search(text) else (text,)


def _said(pattern, text):
    """Whether `pattern` is in `text`, in Latin letters too: a Cyrillic word written as its Latin one is ("бюджет",
    "пакет", "телефон") stands in no list of its own."""
    return any(pattern.search(form) for form in _forms(text))


def _names(pattern, text):
    """Whether a word of `pattern` stands right before a number that names it (`OWN`)."""
    matches = [(form, pattern.search(form)) for form in _forms(text)]
    return any(match is not None and not OWN.search(form[:match.start()]) for form, match in matches)


def _scale(text, start, end, counts):
    """(power of ten, end) of the scale word after a number, one with an ending too, or (0, end)."""
    match = SCALE.match(text, end)
    if match is None:
        return numbers._scale(text, end, start)
    if match.group('glued'):
        # "5-10к сум", "150-400к", "80к-120к"; never the к of "2к квартиры", "1к $28 000", "дом 25к", "забег 5К, 10К",
        # "лампы 3000К".
        after = text[match.end():match.end() + 8]
        thousand = MONEY.match(after) and not re.match(r'\s*[$€£₽]\s*\d', after) or all(
            20 <= count < 1000 and count % 5 == 0 for count in counts) and (
            re.search(rf'\d[кК]?{DASH}\Z', text[max(0, start - 5):start]) or re.match(rf'{DASH}\d', after))
        return (3, match.end()) if thousand else (0, end)
    # "MİNG" and "mıng" are a Turkish keyboard's.
    word = match.group('word').casefold().replace('i\u0307', 'i').replace('ı', 'i')
    return next(power for stem, power in numbers.SCALES if word.startswith(stem)), match.end()


def _side(text, number, cyrillic):
    """A number as an end of a range (`Side`), or None for a date, a time, a phone, a fraction, a placing or "1.2.3"."""
    if number.kind == 'spelled':
        word = re.search(r'[^\W\d_]*\Z', text[number.start:number.end])
        if not re.fullmatch(r'\d+(?:\.5)?', number.value):
            return None
        role, value = numbers._spelled_role(word.group(0), cyrillic) or (None, 0)
        if role in ('times', 'fraction'):
            return None  # "doubled", "a third"
        power = numbers.SPELLED_POWER.get(word.group(0).casefold(), value) if role in ('scale', 'alone') else 0
        counts = Decimal(number.value) / 10 ** power,
        return Side(number.start, number.start + word.start(), number.end, counts, power)
    if number.kind not in ('integer', 'decimal', 'amount', 'scaled') or len(number.needs) != 1:
        return None
    keys = number.extra if number.kind == 'scaled' else number.needs[0]
    counts = tuple(Decimal(key) for key in sorted(keys) if re.fullmatch(r'\d{1,15}(?:\.\d+)?', key))  # no account
    digits = TOKEN.match(text, number.start, number.end).end()
    power, end = _scale(text, number.start, digits, counts)
    return Side(number.start, digits, end, counts, power) if counts else None


def _join(text, low, high):
    """How two numbers side by side are joined as the ends of a range may be, or None."""
    match, apart = JOIN.fullmatch(text, low.end, high.start), text[low.end:high.start].isspace()
    count = COUNT.search(numbers.normalised(to_latin(text[low.start:low.end])).casefold())
    if count is not None and count.group('ending'):
        return 'dan' if count.group('ending') == 'dan' and apart else None
    if match is not None:
        return match.lastgroup
    # "besh olti ming", "o‘n o‘n besh ming"; never "ikki besh ming", two of five thousand, nor "besh 10 ming".
    if count is not None and apart and text[high.start].isalpha() and high.counts[0] - low.counts[0] in (1, 5, 10):
        return 'words'
    return None


def _chain(text, read, last, top, cyrillic):
    """The `Row` of the numbers joined as one range's are up to `top`, the last, which alone has the scale: "5-8 mln",
    "10-15-20 ming", "150–400 000 so‘m"."""
    sides, join = [top], None
    for number in reversed(read[max(0, last + 1 - LONGEST):last]):
        side = _side(text, number, cyrillic)
        found = _join(text, side, sides[0]) if side is not None and not side.power else None
        if found is None or join not in (None, found) and found == 'spaced':
            break  # "Paket 1 - 2-3 mln": what the range is the price of
        if join not in (None, found):
            return None  # "soat 9-10 dan 150 ming so‘mgacha": two hours, then a price
        join = found
        sides.insert(0, side)
    return _row(text, sides, join, range(last + 1 - len(sides), last + 1)) if join else None


def _row(text, sides, join, places):
    """The range `sides` are (`Row`), each number of it gaining its value with the scale of the last, or None."""
    first, top = sides[0], sides[-1]
    near = _near(text, first.start)
    if numbers.CURRENCY_BEFORE.search(near):
        glued = numbers.GLUED_SCALE.match(text, top.digits)
        if glued is not None and not text[glued.end():glued.end() + 1].isdigit():  # "$5-10M", never "$5-10m2"
            top = top._replace(power=numbers.GLUED_POWER[glued.group(1)], end=glued.end())
    power, highs = top.power, top.counts
    if not power:
        # "150–400 000 so‘m": the thousands are written at the end alone.
        full = max(highs)
        power = next((power for power in (6, 3) if full % 10 ** power == 0), 0)
        if max(first.counts) >= 1000 or not (MONEY.match(text, top.end) or _said(PRICE_RIGHT_BEFORE, near)):
            return None
        highs = (full / 10 ** power,)
    counts, spread = [highs], _spread(text, first, join, top)
    for side in reversed(sides[:-1]):
        counts.insert(0, _shares(side.counts, counts[0], *spread))
    shared = all(counts) and _even(counts)
    gains = {place: _scaled(own, power) for place, own in zip(places, counts)} if shared else {}
    return _placed(text, first.start, top.end, first.counts[0] * 10 ** power, max(highs) * 10 ** power, gains)


def _placed(text, start, end, low, high, gains, short=True):
    """A `Row`, with no gains too: a list of labels is told by all its rows ("43 – 360 ming" after "42 – 350 ming")."""
    money = MONEY.match(text, end)
    return Row(start, money.end() if money else end, Decimal(low), Decimal(high), gains, short)


def _even(counts):
    """Whether three prices in a row go up evenly: "50-100-150 ming", never sizes and their price, "42-44-150 ming"."""
    return all(high[0] - middle[0] <= 4 * (middle[0] - low[0])
               for low, middle, high in zip(counts, counts[1:], counts[2:]))


def _prices(text, place, number):
    """The `Row` of a number `numbers.PHONE` read that is the prices of one range: "150 000-400 000", "150-400 000
    so‘m", "50-100-150 ming so‘m", "150 000-400 ming so‘m", or a range beside another, "42-50 300-500 ming so‘m"."""
    token = text[number.start:number.end]
    if not re.fullmatch(r'\(?\d[\d \u00a0-]*', token):  # "Tortlar (150 000-400 000 so‘m)" is read from its bracket on
        return None
    pieces = [(number.start + match.start(), match.group(0)) for match in PIECE.finditer(token)]
    beside = []
    if len(pieces) == 3 and re.fullmatch(rf'\d+{GAP}[1-9]\d*', pieces[1][1]) and pieces[0][1].isdigit():
        gap = re.search(GAP, pieces[1][1]).start()
        beside = [Decimal(pieces[0][1]), Decimal(pieces[1][1][:gap])]
        pieces[:2] = [(pieces[1][0] + gap + 1, pieces[1][1][gap + 1:])]
    if not all(WHOLE.fullmatch(piece) for _, piece in pieces):
        return None
    sides = [Side(start, start + len(piece), start + len(piece), (Decimal(re.sub(r'\D', '', piece)),), 0)
             for start, piece in pieces]
    values, end, alone, short = _ends(text, sides)
    if not values:
        return None
    keys = tuple(map(numbers.canon, (*beside, *values)))
    return _placed(text, sides[0].start, end, values[0], values[-1], {place: keys} if alone else {}, short)


def _ends(text, sides):
    """(the values of the prices read as one long number, where they end, whether nothing says they may be a
    phone's groups: "98-150 000" is a price beside "104-160 000 so‘m" alone, whether one is written without its scale);
    no values where they are."""
    first, top = sides[0], sides[-1]
    power, end = _scale(text, top.start, top.end, ())
    near = _near(text, first.start)
    money, price = MONEY.match(text, end), _said(PRICE_RIGHT_BEFORE, near)
    last, marked = top.counts[0], bool(power or money or price or numbers.CURRENCY_BEFORE.search(near))
    if not power:
        if len(sides) > 2 and money is None:
            return [], end, False, False  # "Оплата: 90-900-3000"
        power = next((power for power in (6, 3) if last % 10 ** power == 0), 0)
        # A phone has a group of two or three digits, or one of four that is no round number.
        marked = marked or all(side.counts[0] >= 1000 and (
            side.counts[0] % 100 == 0 or not text[side.start:side.end].isdigit()) for side in sides)
        last /= 10 ** power
    if _labelled(text, first, price, money):
        return [], end, False, False
    spread = _spread(text, first, 'dash', top._replace(counts=(last,), power=power, end=end))
    scale, counts, short = 10 ** power, [(last,)], []
    for side in reversed(sides[:-1]):
        count = side.counts[0]
        if power and _shares(side.counts, counts[0], *spread):
            counts.insert(0, (count,))
            short.append(True)
        elif min(last, 1000) <= count < last * scale:
            counts.insert(0, (count / scale,))  # in full: "150 000", "500-10 000 so‘m"
            short.append(False)
        else:
            return [], end, False, False
    alike = len(set(short)) == 1  # never 998 so‘m, 527 thousand and 831 thousand: "998-527-831 000"
    return [count * scale for count, in counts] if alike and _even(counts) else [], end, marked, any(short)


def _spread(text, first, join, top):
    """How many times over the first number of a range the last may be, by what stands around the two, 0 where they may
    be anything else; and whether only a dash after a plain noun makes them one."""
    near = _near(text, first.start)
    money, sign, price = MONEY.match(text, top.end), SIGN.search(near), _said(PRICE_RIGHT_BEFORE, near)
    between = BETWEEN_AFTER.match(text, top.end) or BETWEEN.search(near)
    if sign and money and SOUMS.search(money.group(0)) or COLUMN.match(text, top.end):
        return 0, True  # "$20 - 250 ming so‘m": one sum in two currencies; "2-5 mln - 10 mln": two of five
    if join == 'dan' and not UP_TO.match(text, top.digits):
        return 0, True  # "soat 18 dan 150 ming so‘m", "10 dan 90 ming so‘m": from when, or from how many
    if join == 'and' and not (between or _said(COSTS, near)) or join == 'with' and not between:
        return 0, True  # "xodimlar 5 va 15 mln so‘m xarajat": two facts side by side
    if join in ('spaced', 'slash') and not _said(OPEN, near) or join == 'slash' and max(first.counts) < 10:
        return 0, True  # "Vizitka 100 - 150 ming so‘m", "PlayStation 5 - 8 mln so‘m", "50/100 ming aholi", "1/2 mln"
    until = UNTIL.search(near) if join == 'dash' else None
    if until and not _said(PRICE_RIGHT_BEFORE, near[:until.start()]):
        return 0, True  # "Дети до 12-20 тыс. сум", but "бюджет до 150-400 тыс. сум"
    if _labelled(text, first, price, money, join == 'dan'):
        return 0, True
    if sign or not price and WORD_DASH.search(near):
        return NARROW, not sign  # "$30 – 380 тыс.": dollars, or thousands of so‘m
    if join in ('dan', 'to') or price and join == 'dash':
        return WIDEST, False
    return (WIDE if join == 'dash' or _said(COSTS, near) else NARROW), join == 'dash'


def _shares(counts, highs, spread, plain):
    """The counts of a range's number that have the scale of `highs`, the next one's."""
    counts = _within(counts, highs, spread)
    if not plain:
        return counts
    # "Krossovka 42-350 ming so‘m", "Kvartira 48-250 mln": a size, where a price that far below the other is a round
    # one; "Cola 1,5-14 ming": litres.
    return [count for count in counts if (not count % 1 or _within((count,), highs, NARROW))
            and (count < 20 or not count % 5 or not all(high > 3 * count and not high % 5 for high in highs))]


def _labelled(text, low, price, money, joined=False):
    """Whether a range's first number names a thing, a day, a year or a time, whose price or count stands after it."""
    near, token, count = _near(text, low.start), text[low.start:low.digits], max(low.counts)
    if PART_OF.search(near) or re.fullmatch(r'0\d.*|\d{1,2}\.(?:00|30)', token):
        return True  # "T-150-400", "Vitrina 05-40 ming", "18.00-150 ming"
    if re.fullmatch(r'(?:19|20)\d\d', token) and (int(token) % 100 or not (price or money)):
        return True  # "2023 – 40 ming"
    if count <= 24 and _names(HOUR, near):
        return True  # "soat 18 dan 100 ming so‘mgacha"
    return not joined and (
        _names(ATTRIBUTE, near) or _names(MAKE, near) or count <= 12 and _names(SMALL, near)
        or count <= 31 and _names(DAY, near) or count >= 20 and _names(TELEPHONE, near)
        or money is not None and _names(HOW_MANY, near))


def _listed(text, rows):
    """The places in `rows` of labels with their prices, one after another: "42-350 ming so‘m, 44-370 ming so‘m".

    The next has no name of its own, as "Manikyur 80-120 ming, pedikyur 100-150 ming" has, or the same one ("Zal 20-45
    ming, zal 30-60 ming"); or the item beside one tells how many its price is for ("5 ta - 20 ming, 10-35 ming").
    Prices written in full are none."""
    listed, names = set(), []
    for at, row in enumerate(rows):
        names.append(ITEM.split(text[max(rows[at - 1].stop if at else 0, row.start - 160):row.start])[-1])
    bare = [not re.search(r'[^\W\d_]', name) and not NUMBERED.search(name) for name in names]
    for at, (one, other) in enumerate(zip(rows, rows[1:])):
        apart = text[one.stop:other.start]
        lines = len(re.findall(r'\n\s*', apart))
        if not (one.short and other.short) or lines > 1 or not lines and len(apart) > 60:
            continue
        name, before = (re.findall(r'[^\W_]+', names[place].casefold()) for place in (at + 1, at))
        if bare[at + 1] or name == before[-len(name):]:
            listed |= {at, at + 1}
    for at, row in enumerate(rows):
        if not row.short:
            continue
        before = [item for item in ITEM.split(text[max(0, row.start - 200):row.start])[:-1] if item.strip()]
        after = re.match(rf'[^\n,;•/]{{0,60}}[\n,;•/][\s–—•*-]*(?={COUNTED.pattern})', text[row.stop:row.stop + 200])
        if bare[at] and before and (COUNTED.search(before[-1]) or PAIR.search(before[-1])) \
                or after and (bare[at] or '\n' not in after.group(0)):
            listed.add(at)
    return listed
