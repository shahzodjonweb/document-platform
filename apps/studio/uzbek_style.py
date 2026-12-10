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
# A rewritten part is kept only within this share of its words (the bench's moved by 0.5-4%), and only while no one
# form grows past this share of its sentences: a history kurs ishi once came back with 73% on -gan for its -di.
LENGTH_DRIFT = 0.15
ONE_FORM = 0.6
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
    'kelmagan model — taxmin, xolos. Natijaning maʼnosi esa tanlangan farazlarga bog‘liq."'
)

_APOSTROPHES = str.maketrans({"'": '‘', '’': '‘', 'ʻ': '‘', '`': '‘'})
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


def _stock(text):
    """{phrase: times} of STOCK in `text`, whichever apostrophe it was typed with."""
    low = (text or '').lower().translate(_APOSTROPHES)
    found = {}
    for phrase in STOCK:
        times = low.count(phrase.translate(_APOSTROPHES))
        if times:
            found[phrase] = times
    return found


def counts(text):
    """How `text` reads: its words, sentences, endings, openers and stock phrases."""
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
        'same_opener': repeated, 'stock': _stock(text),
    }


def problems(text):
    """What makes `text` read as machine text, as names ('endings', 'openers', 'stock'); [] for none.

    Nothing is judged in a part of fewer than JUDGED_SENTENCES sentences.
    """
    read = counts(text)
    n = read['sentences']
    if n < JUDGED_SENTENCES:
        return []
    found = []
    if read['alike'] >= VERB_SHARE * n or read['run'] >= VERB_RUN or read['passive'] >= PASSIVE_SHARE * n:
        found.append('endings')
    if max(read['demonstrative'], read['same_opener']) >= max(OPENERS, round(OPENER_SHARE * n)):
        found.append('openers')
    if sum(read['stock'].values()) >= STOCK_FOUND:
        found.append('stock')
    return found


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
    ids = []
    for section in content['sections']:
        if entry is not None:
            part = entry.part(section.get('id'))
            if not part or part['kind'] != 'prose' or part.get('grounded'):
                continue
        elif section.get('items') or _SOURCES.search(section.get('heading') or ''):
            continue
        if problems(section.get('body') or ''):
            ids.append(section['id'])
    return ids


def _numbers(text):
    return sorted(re.findall(r'\d+(?:[.,]\d+)?', text or ''))


def _shares(text):
    forms = [form(sentence) for sentence in sentences(text)]
    return {one: forms.count(one) / len(forms) for one in ('-adi', '-di', '-dir', '-gan')} if forms else {}


def kept(before, after):
    """Whether a rewritten part may replace `before`: every number still there, the length within LENGTH_DRIFT, and
    no form grown past ONE_FORM of its sentences (one that already held more and fell is the rewrite working)."""
    old, new = before.get('body') or '', after.get('body') or ''
    if not new.strip() or _numbers(old) != _numbers(new):
        return False
    if abs(_words(new) - _words(old)) > LENGTH_DRIFT * max(_words(old), 1):
        return False
    was, now = _shares(old), _shares(new)
    return not any(share > ONE_FORM and share > was.get(one, 0) for one, share in now.items())


def vary(config, data, content, *, job, deadline=None):
    """(content, ids): `content` with its flagged parts rewritten for how they read, and the ids rewritten.

    Never raises: no part to send, no time left or a failed call leave the
    document as it was, (content, []). Headings and every other part stay as
    they were, and a rewritten part that lost a number, drifted in length or
    let one ending take over is put back (`kept`).
    """
    from . import quality
    try:
        ids = flagged(data, content)
        if not ids:
            return content, []
        read = {section['id']: {**counts(section.get('body')), 'problems': problems(section.get('body'))}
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
            if kept(before, section) and section.get('body') != before.get('body'):
                section = {**before, 'body': section['body']}
                changed.append(section['id'])
            else:
                section = before
        sections.append(section)
    logger.info('Job %s Uzbek style: %s of %s parts sent, %s kept', getattr(job, 'id', None), len(ids),
                len(content['sections']), len(changed))
    return {**content, 'sections': sections}, changed
