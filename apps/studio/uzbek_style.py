"""How an Uzbek document's prose reads, and the one editorial call that rewrites the parts that read as machine text.

The model's Uzbek is grammatical, and every document sounds written by the same
author. Against 60 articles of kun.uz, daryo.uz and qalampir.uz (2026-12-11),
today's category papers:

- end 79-87% of their sentences on -adi, -di or -dir (the news 42%, with -gan
  21% and -moqda 9%);
- keep every sentence near 13 words (length varies by 0.26-0.34 of its mean;
  the news by 0.9);
- open 40% of paragraphs with a word another paragraph opens with (the news
  14%), 16% of sentences with Bu, Shu, Ushbu (8%);
- use 10 stock phrases per thousand words (3.3), above all "Shu sababli/Shu
  bois/Shu tariqa" before a moral and "… imkon beradi".

A rule in the prompt moves little of this: one on endings, wherever it was put,
moved them from 80% to 75-76%. One call that rewrites the finished prose for how
it reads, keeping every fact, moved them to 46-62%.

So a new Uzbek document's prose (a category paper's ungrounded parts, a plain
PDF's pages), once written and topped up, has each part that reads as machine
text (`problems`) written again by that call (`vary`, through quality.repair).
Its request names each part's own counts and its sentences' last words; its
writing_guidance gains EDITING (prompting). A part is kept as rewritten
only when its numbers and its length are still the original's and no one ending
took over (`kept`); the job keeps the result only when the document still draws
in the same pages. A change is never sent: it keeps every page it does not touch
word for word. A CV and a deck never come here.

The forms -di, -adi, -dir, -gan and -moqda are all good Uzbek: only their
running on, sentence after sentence, is a fault.

Since 2026-12-22 (the owner's three rules for all generated Uzbek, told to the
writer in language.FILLER, REGISTER and CLEAR) the pass also reads a part for
filler a native editor would cut (FILLER) and for words a reader outside
Tashkent may not read as written (`regional`), and its editor is told to name
the noun for a pronoun that could mean two and to write the literary case
endings. The cut is in a sentence's words, never of a sentence: a document
without a category may keep a part up to a quarter shorter while every
sentence and number is still there (EDITORS_CUT), and is still held to its
pages; a category paper's parts keep their length. The register is the
writer's alone: an editor who saw only the flagged pages would leave one
document in two voices.
"""
import logging
import re

logger = logging.getLogger(__name__)

# A part is judged only with this many sentences of four words or more: a short one has no pattern to break.
JUDGED_SENTENCES = 6
# Endings: of the bench's main-branch paper parts, 52 of 62 judged ones crossed one of these; 16 of 44 after the
# rewrite. The news: 42% of sentences on a finite verb, runs of 3.
VERB_SHARE = 0.7
VERB_RUN = 5
PASSIVE_SHARE = 0.5
# Sentences that all keep near one length (their spread 0.23-0.34 of their mean in our output, 0.5-1.0 in the news) are
# told to every writer (language.PROSE) but are no reason to send a part: told in numbers, the rewrite kept their spread
# as it was (0.29 before and after, 2026-12-11).
# Openers: this many sentences opening on a demonstrative (Bu, Shu, Ushbu ...), or on one word, and in a long part this
# share of them (a plain PDF's page holds 20 to 35 sentences; the news opens 8% with a demonstrative).
OPENERS = 3
OPENER_SHARE = 0.15
# Stock: this many of STOCK in one part.
STOCK_FOUND = 2
# Filler: this many of FILLER in one part.
FILLER_FOUND = 3
# A rewritten part is kept only within this share of its words (the bench's moved by 0.5-4%), and only while no one
# form grows past this share of its sentences: a history kurs ishi once came back with 73% on -gan for its -di.
LENGTH_DRIFT = 0.15
ONE_FORM = 0.6
# The editor's cut (the owner's rule 1 of 2026-12-22: "a native Uzbek editor cut 20% of the filler, keeping every
# number and constraint"). Replayed on six staff guides that day, every rewrite kept each sentence and each number and
# came back 0-20% shorter; the four that passed LENGTH_DRIFT (-15% to -20%) were the tightest text of the bench, and
# were put back with the street words they had mended. So a document whose pages flow (no category) keeps a part up
# to this much shorter while none of its sentences is gone; the job still holds it to its pages (execution._restyled).
# A category paper's parts are sized by its template's rows and keep LENGTH_DRIFT: told to strike, they once came
# back 20-30% shorter with their closing sentences gone.
EDITORS_CUT = 0.25
SENTENCES_KEPT = 0.9
CODE = 'uzbek_style'

# What a native editor strikes from Uzbek prose (language.NATIVE and PROSE name most of them to the writer too): set
# phrases, the moral a paragraph closes on, and the vague verbs that stand in for the exact one. Read as lower case.
STOCK = (
    'shuni taʼkidlash joiz', 'shuni aytish kerakki', 'xulosa qilib aytganda', 'yuqoridagilardan kelib chiqib',
    'bundan tashqari', 'mazkur jarayon', 'ushbu holat', 'bugungi kunda', 'maʼlumki', 'muhim ahamiyat kasb etadi',
    'muhim o‘rin tutadi', 'katta ahamiyatga ega', 'muhim ahamiyatga ega', 'dolzarb masalalardan biri',
    'shu sababli', 'shu bois', 'shu tariqa', 'shunday qilib', 'shu bilan birga', 'xizmat qiladi', 'hissa qo‘shadi',
    'zamin yaratadi', 'imkon beradi', 'imkonini beradi',
)
# What a native editor cuts as filler (the owner's rule 1 of 2026-12-22): a noun chain where one verb says it, the
# empty copula, a phrase that only announces, a paired synonym, an intensifier that adds nothing. Read as lower case,
# anywhere in a word ("amalga oshir" finds oshirildi and oshirish).
FILLER = (
    'amalga oshir', 'olib boril', 'ishlarini olib bor', 'hisoblanadi', 'o‘z navbatida', 'taʼkidlash lozim',
    'taʼkidlash kerak', 'taʼkidlab o‘tish', 'qayd etish lozim', 'qayd etish kerak', 'aytib o‘tish',
    'aytish mumkinki', 'hech kimga sir emas', 'yuqorida aytib o‘tilganidek', 'yuqorida taʼkidlanganidek',
    'umuman olganda', 'hozirgi kunda', 'hozirgi vaqtda', 'nihoyatda', 'juda muhim', 'g‘oyat muhim', 'o‘ziga xos',
    'muhim va dolzarb', 'muhim va ahamiyatli', 'keng va atroflicha', 'chuqur va har tomonlama',
    'har tomonlama chuqur', 'aniq va ravshan', 'izchil va tizimli',
)
# Words a reader outside Tashkent may not read as written (rule 3): the city's street Russian, each with the literary
# word every region reads alike. Only what is nothing else in Uzbek stands here: "manga" is also a comic, "magazin",
# "remont" and "marshrutka" are read everywhere. A noun takes Uzbek endings and nothing else ("svetni", never
# "svetofor" or "Svetlana"); the rest are whole words.
REGIONAL_NOUNS = {
    'ostanovka': 'bekat', 'spravka': 'maʼlumotnoma', 'zapravka': 'yoqilg‘i quyish shoxobchasi',
    'propiska': 'ro‘yxatdan o‘tish', 'ochered': 'navbat', 'skidka': 'chegirma', 'zakaz': 'buyurtma',
    'dostavka': 'yetkazib berish', 'oplata': 'to‘lov', 'zarplata': 'maosh', 'otpusk': 'taʼtil',
    'svet': 'elektr yoki chiroq', 'etaj': 'qavat', 'podyezd': 'yo‘lak', 'padyezd': 'yo‘lak', 'sosed': 'qo‘shni',
    'bolnitsa': 'shifoxona', 'stolovaya': 'oshxona', 'obed': 'tushlik', 'propusk': 'ruxsatnoma',
}
REGIONAL_WORDS = {
    'uje': 'allaqachon', 'prosto': 'shunchaki', 'voobshe': 'umuman', 'vobshe': 'umuman', 'koroche': 'qisqasi',
    'karoche': 'qisqasi', 'srazu': 'darhol', 'tochno': 'aniq', 'konechno': 'albatta', 'kanechno': 'albatta',
    'obyazatelno': 'albatta', 'znachit': 'demak', 'toje': 'ham', 'tolko': 'faqat', 'pochti': 'deyarli',
    'potom': 'keyin', 'yesli': 'agar', 'mojet': 'balki', 'vsyo': 'hammasi', 'davay': 'keling', 'ladno': 'mayli',
    'xorosho': 'yaxshi', 'normalno': 'yaxshi', 'narmalno': 'yaxshi',
    # The city's own speech forms.
    'kere': 'kerak', 'qatta': 'qayerda', 'qattan': 'qayerdan', 'hozi': 'hozir', 'opke': 'olib kel',
    'opkel': 'olib kel', 'obkel': 'olib kel', 'opket': 'olib ket', 'bilmiman': 'bilmayman',
}
# "kevotti", "qivomman", "ishlavossiz": the city's present tense, -yapti in the literary language.
SPEECH_FORM = 'the -yapti form'
DEMONSTRATIVES = ('bu', 'shu', 'ushbu', 'mazkur', 'bunday', 'shunday', 'bunda', 'shuning')
# Enumerators open sentences in turn by design ("Birinchidan … Ikkinchidan …"), as do a thesis's formulas.
FORMULAS = ('birinchidan', 'ikkinchidan', 'uchinchidan', 'to‘rtinchidan', 'beshinchidan', 'ishning', 'kurs')

# What the editorial call is told beside its sizes (categories.prompting.paper_guidance and prompting's repair, when
# quality.repair marks the call `_style`). In a new paper's instructions the endings rule moved nothing (80% of
# sentences on -adi, -di or -dir before, 76% after, 2026-12-11); in the rewrite's request alone a part kept most of its
# endings (84% to 67-73%); here as well, 46-58%.
EDITING = (
    'As a native Uzbek editor, rewrite so the prose reads as written in Uzbek by a knowledgeable author. The forms '
    '-adi, -di, -dir, -gan and -moqda are all good Uzbek; their running on is the fault: at most half of a '
    'paragraph\'s sentences, never three in a row, end on a verb in -adi/-ydi or -di or a noun with -dir, and at most '
    'one in four on a passive (-iladi, -inadi), kept for what the work itself does ("… ko‘rib chiqiladi"); a fact of '
    'the subject takes the active verb of what acts ("Model jarayonni soddalashtiradi", not "Jarayon model orqali '
    'soddalashtiriladi"). The others end on a past participle for a result or a state that holds ("… isbotlangan"), '
    '-moqda for what is under way, a word of state where it is true ("… bog‘liq", "… zarur") or a noun after a dash '
    '("Model — obyektning soddalashtirilgan tasviri."), and no one of these takes over: a past participle ends at '
    'most one sentence in three. Vary the length: a short, direct sentence beside a longer one that joins two points '
    'with -ib, -sa, -gach, -ganda or -gani uchun or carries a participle. Open sentences and paragraphs in different '
    'ways, seldom with Bu, Shu or Ushbu, never two in a row alike. Reword stock phrases and the moral a paragraph '
    'closes on ("Shu sababli …", "Bu … ko‘rsatadi") into a plain statement of the same point, never dropping the '
    'sentence, and write the exact verb for xizmat qiladi, imkon beradi, hissa qo‘shadi or zamin yaratadi; every '
    'sentence\'s content stays, so the prose keeps its length. Keep the formulas a reader of the genre expects '
    '("Ishning maqsadi — …", "Birinchidan …"). Not "Model tuziladi. U tajriba bilan tekshiriladi. Natija talqin '
    'qilinadi." but "Model obyektning muhim belgilari asosida tuzilib, tajriba bilan solishtiriladi. Tajribaga mos '
    'kelmagan model — taxmin, xolos. Natijaning maʼnosi esa tanlangan farazlarga bog‘liq." Cut filler as that '
    'editor does, with every number, date, name, condition and limit kept: one verb for a noun chain ("nazorat '
    'qiladi", not "nazoratni amalga oshiradi"), a dash for an empty copula ("Toshkent — poytaxt", not "Toshkent '
    'poytaxt hisoblanadi"), one word of a paired synonym ("muhim", not "muhim va ahamiyatli"), no empty intensifier '
    '(juda, nihoyatda, o‘ziga xos) and no sentence that only announces or repeats another; what they took goes into '
    'saying the part\'s own points more exactly. A pronoun (u, bu, ular, uning) that could mean two nouns gives way '
    'to the noun. Case endings are the literary ones: -ning for the owner, -ni for the object ("talabaning daftari", '
    'not "talabani daftari"). A Tashkent speech form or a street Russian word gives way to the literary word every '
    'region reads alike (kelyapti, not kevotti; bekat, not ostanovka). The register stays the part\'s own.'
)

_APOSTROPHES = str.maketrans({"'": '‘', '’': '‘', 'ʻ': '‘', '`': '‘', 'ʼ': '‘'})
_CLOSERS = re.compile(r'[.!?…;:»”"\')\]]+$')
_OPENERS = re.compile(r'^[«“"(\[]+|[,:;]+$')
_SENTENCE_END = re.compile(r'(?<=[.!?…])\s+')
# A numbered line ("1. Karimov I. …", "2) …") is a list's or a source's, not a sentence of prose.
_ITEM = re.compile(r'^\d+[.)]\s')
# A plain document's list of sources, by its heading: its lines are never rewritten.
_SOURCES = re.compile(r'adabiyot|manba|iqtibos|reference|bibliograph|литератур|источник', re.IGNORECASE)
# A finite verb at the end of an Uzbek sentence: -adi/-ydi (present-future), -di (past), -dir (copula), and their
# plurals. A passive or reflexive one has -il/-in/-l/-n before it (qilinadi, tahlil qilindi, ko‘rib chiqiladi).
_VERB = re.compile(r'dir?(?:lar)?$')
_PASSIVE = re.compile(r'(?:il|in|l|n)(?:a|i)?di(?:lar)?$')
# Verbs whose own stem ends in l, never passive: bo‘ladi, qoladi, oladi, keladi, biladi, qiladi ...
_STEM_L = re.compile(r'^(?:bo‘l|qol|ol|kel|bil|qil|sol|o‘l)(?:a|i)?di(?:lar)?$')
# What stands in quotation marks is shown, not said ("«ostanovka» emas, «bekat» deyiladi"): never read for REGIONAL.
_QUOTED = re.compile(r'«[^«»]*»|“[^“”]*”|"[^"]*"')
_WORD = re.compile(r"[^\W\d_]+(?:[‘ʼ’'ʻ`][^\W\d_]+)*")
# A REGIONAL noun with the endings an Uzbek noun takes: plural, possessive, case.
_NOUN = re.compile(r'^(%s)(?:lar)?(?:imiz|ingiz|im|ing|si|i)?(?:ning|ni|ga|dagi|dan|da|gacha)?$'
                   % '|'.join(sorted(REGIONAL_NOUNS, key=len, reverse=True)))
_SPEECH = re.compile(r'^[\w‘]{2,}(?:votti|vomman|vossan|vossiz|vossila|vommiz|vottila)r?$')
# A description about how people speak: there such a word is the content itself (as in one that names Russian).
_SPEECH_SUBJECT = re.compile(r'sheva|lahja|dialekt|jargon|sleng|so.zlashuv|og.zaki nutq|диалект|шева|жаргон|сленг',
                             re.IGNORECASE)


def sentences(text):
    """The sentences of four words or more in `text`, paragraph by paragraph: a list line is not one."""
    found = []
    for paragraph in re.split(r'\n+', text or ''):
        for sentence in _SENTENCE_END.split(paragraph.strip()):
            if len(sentence.split()) > 3 and not sentence.startswith(('–', '-', '•', 'http')) and not _ITEM.match(
                    sentence):
                found.append(sentence)
    return found


def _last(sentence):
    words = _CLOSERS.sub('', sentence.strip()).split()
    return words[-1].lower().translate(_APOSTROPHES) if words else ''


def _first(sentence):
    words = sentence.split()
    return _OPENERS.sub('', words[0]).lower().translate(_APOSTROPHES) if words else ''


def ending(sentence):
    """'passive', 'verb' (any other -adi, -di or -dir) or 'other': how one Uzbek sentence ends."""
    word = _last(sentence)
    if not _VERB.search(word):
        return 'other'
    if len(word) > 6 and _PASSIVE.search(word) and not _STEM_L.match(word):
        return 'passive'
    return 'verb'


def form(sentence):
    """The ending one Uzbek sentence closes on, finer than `ending`: '-adi', '-di', '-dir', '-gan' or 'other'."""
    word = _last(sentence)
    if re.search(r'dir(?:lar)?$', word):
        return '-dir'
    if re.search(r'[aeiouy]di(?:lar)?$', word):
        return '-adi'
    if re.search(r'di(?:lar)?$', word):
        return '-di'
    if re.search(r'[gkq]an(?:lar)?$', word):
        return '-gan'
    return 'other'


def _words(text):
    return len((text or '').split())


def _phrases(text, phrases):
    """{phrase: times} of `phrases` (STOCK, FILLER) in `text`, whichever apostrophe it was typed with."""
    low = (text or '').lower().translate(_APOSTROPHES)
    found = {}
    for phrase in phrases:
        times = low.count(phrase.translate(_APOSTROPHES))
        if times:
            found[phrase] = times
    return found


def regional(text):
    """{word: the literary word} for each word of `text` a reader outside Tashkent may not read as written.

    A word in quotation marks is shown, not said, and one with a capital is a
    name ("Zakaz.uz", "Svet" a shop): neither is read.
    """
    found = {}
    for match in _WORD.finditer(_QUOTED.sub(' ', text or '')):
        word = match.group(0)
        if word != word.lower():
            continue
        plain = word.translate(_APOSTROPHES)
        noun = _NOUN.match(plain)
        if noun:
            found[word] = REGIONAL_NOUNS[noun.group(1)]
        elif plain in REGIONAL_WORDS:
            found[word] = REGIONAL_WORDS[plain]
        elif _SPEECH.match(plain):
            found[word] = SPEECH_FORM
    return found


def counts(text):
    """How `text` reads: its words, sentences, endings, openers, stock phrases, filler and regional words."""
    said = sentences(text)
    forms = [ending(sentence) for sentence in said]
    run = longest = 0
    for one in forms:
        run = run + 1 if one != 'other' else 0
        longest = max(longest, run)
    firsts = [_first(sentence) for sentence in said]
    repeated = max((firsts.count(word) for word in set(firsts) if word not in FORMULAS), default=0)
    return {
        'words': _words(text), 'sentences': len(forms), 'alike': sum(one != 'other' for one in forms),
        'passive': forms.count('passive'), 'run': longest,
        'last': [_CLOSERS.sub('', sentence.strip()).split()[-1] for sentence in said],
        'demonstrative': sum(word in DEMONSTRATIVES for word in firsts),
        'same_opener': repeated, 'stock': _phrases(text, STOCK), 'filler': _phrases(text, FILLER),
        'regional': regional(text),
    }


def problems(text, *, speech=True):
    """What makes `text` read as machine text, as names ('endings', 'openers', 'stock', 'filler', 'regional'); []
    for none.

    Nothing but its words is judged in a part of fewer than JUDGED_SENTENCES
    sentences: one regional word is a fault in a part of any length, unless
    `speech` is false (the description is about how people speak, `flagged`).
    """
    read = counts(text)
    n = read['sentences']
    found = []
    if n >= JUDGED_SENTENCES:
        if read['alike'] >= VERB_SHARE * n or read['run'] >= VERB_RUN or read['passive'] >= PASSIVE_SHARE * n:
            found.append('endings')
        if max(read['demonstrative'], read['same_opener']) >= max(OPENERS, round(OPENER_SHARE * n)):
            found.append('openers')
        if sum(read['stock'].values()) >= STOCK_FOUND:
            found.append('stock')
        if sum(read['filler'].values()) >= FILLER_FOUND:
            found.append('filler')
    if speech and read['regional']:
        found.append('regional')
    return found


def speech_judged(data):
    """Whether a document's words are read for Tashkent speech and street Russian: not when its description is about
    how people speak or names Russian (or another language written in Cyrillic), whose words may be its content."""
    from . import language
    asked = (data.get('prompt') or '') + '\n' + ((data.get('revision') or {}).get('original_prompt') or '')
    return not (_SPEECH_SUBJECT.search(asked) or language.other_cyrillic_language_named(asked))


def monotone(text):
    """Whether `text`'s sentences end alike (`problems` names 'endings')."""
    return 'endings' in problems(text)


def flagged(data, content):
    """The ids of a new Uzbek PDF's prose parts that read as machine text; [] for any other document.

    A category paper's grounded parts (a letter's request, a form's facts) hold
    the customer's own words and are never sent; nor are its lists, tables and
    sources. A plain PDF's page with a list or a table (items), or headed as its
    sources, is not sent either.
    """
    if data.get('output_locale') != 'uz' or data.get('revision') or data.get('output_format', 'pdf') != 'pdf':
        return []
    entry = None
    if (data.get('options') or {}).get('category') is not None:
        from .categories import catalogue
        entry = catalogue.of(data)
        if entry is None or entry.service != 'pdf':
            return []
    ids, speech = [], speech_judged(data)
    for section in content['sections']:
        if entry is not None:
            part = entry.part(section.get('id'))
            if not part or part['kind'] != 'prose' or part.get('grounded'):
                continue
        elif section.get('items') or _SOURCES.search(section.get('heading') or ''):
            continue
        if problems(section.get('body') or '', speech=speech):
            ids.append(section['id'])
    return ids


def _numbers(text):
    return sorted(re.findall(r'\d+(?:[.,]\d+)?', text or ''))


def _shares(text):
    forms = [form(sentence) for sentence in sentences(text)]
    return {one: forms.count(one) / len(forms) for one in ('-adi', '-di', '-dir', '-gan')} if forms else {}


def _said(text):
    """How many sentences `text` holds, of any length."""
    return sum(1 for paragraph in re.split(r'\n+', text or '') for sentence in _SENTENCE_END.split(paragraph.strip())
               if sentence.strip())


def kept(before, after, *, cut=LENGTH_DRIFT):
    """Whether a rewritten part may replace `before`: every number still there, the length within LENGTH_DRIFT, and
    no form grown past ONE_FORM of its sentences (one that already held more and fell is the rewrite working).

    `cut` (EDITORS_CUT for a document without a category) is how much shorter a part may come back when its
    sentences are all still there: an editor's cut of filler, never of what the part says.
    """
    old, new = before.get('body') or '', after.get('body') or ''
    if not new.strip() or _numbers(old) != _numbers(new):
        return False
    drift = (_words(new) - _words(old)) / max(_words(old), 1)
    if drift > LENGTH_DRIFT:
        return False
    if -drift > LENGTH_DRIFT and (-drift > cut or _said(new) < SENTENCES_KEPT * _said(old)):
        return False
    was, now = _shares(old), _shares(new)
    return not any(share > ONE_FORM and share > was.get(one, 0) for one, share in now.items())


def vary(config, data, content, *, job, deadline=None):
    """(content, ids): `content` with its flagged parts rewritten for how they read, and the ids rewritten.

    Never raises: no part to send, no time left or a failed call leave the
    document as it was, (content, []). Headings and every other part stay as
    they were, and a rewritten part that lost a number, drifted in length
    (beyond an editor's cut, in a document without a category) or let one
    ending take over is put back (`kept`).
    """
    from . import quality
    try:
        ids = flagged(data, content)
        if not ids:
            return content, []
        speech = speech_judged(data)
        # A document without a category flows over its pages, and may keep an editor's cut (EDITORS_CUT).
        cut = EDITORS_CUT if (data.get('options') or {}).get('category') is None else LENGTH_DRIFT
        read = {section['id']: {**counts(section.get('body')),
                                'problems': problems(section.get('body'), speech=speech),
                                **({'cut': True} if cut > LENGTH_DRIFT else {})}
                for section in content['sections'] if section['id'] in ids}
        rewritten, outcome = quality.repair(config, data, content, quality.Report(issues={CODE: ids}, style=read),
                                            job=job, deadline=deadline, key_suffix='-style',
                                            provider='openai_style')
    except Exception as failure:  # a document is never lost to an editorial pass
        logger.warning('Job %s: Uzbek editorial pass failed: %s', getattr(job, 'id', None), type(failure).__name__)
        return content, []
    if outcome != 'repaired':
        logger.info('Job %s Uzbek style: %s of %s parts sent, %s', getattr(job, 'id', None), len(ids),
                    len(content['sections']), outcome)
        return content, []
    old = {section['id']: section for section in content['sections']}
    changed, sections = [], []
    for section in rewritten['sections']:
        before = old.get(section['id'])
        if section['id'] in ids and before is not None:
            if kept(before, section, cut=cut) and section.get('body') != before.get('body'):
                section = {**before, 'body': section['body']}
                changed.append(section['id'])
            else:
                section = before
        sections.append(section)
    logger.info('Job %s Uzbek style: %s of %s parts sent, %s kept', getattr(job, 'id', None), len(ids),
                len(content['sections']), len(changed))
    return {**content, 'sections': sections}, changed
