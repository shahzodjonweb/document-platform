"""How the sentences of an Uzbek category paper end, and the one call that varies them where they all end alike.

A customer's mustaqil ish (2026-12-10) ended 79 of its 98 sentences on -adi or
-di and 53 on a passive (-iladi, -inadi): every sentence closed on the same
sound. The model writes Uzbek academic prose that way whatever it is told. A
rule on endings, tried at the end of the Uzbek block, beside the sizes in
writing_guidance, and with the category's voice line asking for the subject's
facts in active verbs, moved such endings from 80% of a paper's sentences to
75-76% on the bench (2026-12-11, gpt-6-luna, three subjects, two samples each).

So a new Uzbek category paper, once written and topped up, has each part whose
sentences end alike (`monotone`) written again by one call (`vary`, through
quality.repair): told each part's counts and its sentences' last words in its
request, and how Uzbek prose ends (categories.prompting.UZBEK_ENDINGS) beside
its sizes. On the bench that took three fresh mustaqil ishlar from 74-86% of
sentences on -adi, -di or -dir to 46-58% (the passive from 30-43% to 16-26%),
and a history kurs ishi from 91% to 62%, its past -di now beside -gan; every
paper kept its pages, for 24-48 seconds more.

A part is kept as rewritten only when its numbers and its length are still the
original's and no one ending took over (`kept`); the job finishes the result as
it finishes a top-up and keeps it only when the paper still draws in the same
pages. A change is never sent: it keeps every page it does not touch word for
word.
"""
import logging
import re

logger = logging.getLogger(__name__)

# A part is judged only with this many sentences of four words or more: a short one has no pattern to break.
JUDGED_SENTENCES = 6
# Of the bench's main-branch parts, 52 of 62 judged ones crossed one of these; 16 of 44 after the rewrite.
VERB_SHARE = 0.7
VERB_RUN = 5
PASSIVE_SHARE = 0.5
# A rewritten part is kept only within this share of its words (the bench's moved by 0.5-4%), and only while no one
# form ends more than this share of its sentences: a history kurs ishi once came back with 73% on -gan for its -di.
LENGTH_DRIFT = 0.15
ONE_FORM = 0.6
CODE = 'monotone_endings'

_APOSTROPHES = str.maketrans({"'": '‘', '’': '‘', 'ʼ': '‘', '`': '‘'})
_CLOSERS = re.compile(r'[.!?…;:»”"\')\]]+$')
_SENTENCE_END = re.compile(r'(?<=[.!?…])\s+')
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
            if len(sentence.split()) > 3 and not sentence.startswith(('–', '-', '•', 'http')):
                found.append(sentence)
    return found


def _last(sentence):
    words = _CLOSERS.sub('', sentence.strip()).split()
    return words[-1].lower().translate(_APOSTROPHES) if words else ''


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


def counts(text):
    """How `text` reads: its words, its sentences, those ending on a finite verb (`alike`) and the passive ones."""
    forms = [ending(sentence) for sentence in sentences(text)]
    last = [_CLOSERS.sub('', sentence.strip()).split()[-1] for sentence in sentences(text)]
    return {'words': _words(text), 'sentences': len(forms), 'alike': sum(form != 'other' for form in forms),
            'passive': forms.count('passive'), 'last': last}


def monotone(text):
    """Whether `text` has enough sentences to judge and too many of them end alike on a finite verb."""
    forms = [ending(sentence) for sentence in sentences(text)]
    if len(forms) < JUDGED_SENTENCES:
        return False
    verbs = sum(form != 'other' for form in forms)
    run = longest = 0
    for form in forms:
        run = run + 1 if form != 'other' else 0
        longest = max(longest, run)
    return (verbs >= VERB_SHARE * len(forms) or longest >= VERB_RUN
            or forms.count('passive') >= PASSIVE_SHARE * len(forms))


def flagged(data, content):
    """The ids of a new Uzbek category paper's prose parts whose sentences end alike; [] for any other document.

    A grounded part (a letter's request, a form's facts) holds the customer's
    own words and is never sent; nor is a list, a table or the sources.
    """
    from . import catalogue
    entry = catalogue.of(data)
    if (entry is None or entry.service != 'pdf' or data.get('output_locale') != 'uz' or data.get('revision')
            or data.get('output_format', 'pdf') != 'pdf'):
        return []
    ids = []
    for section in content['sections']:
        part = entry.part(section.get('id'))
        if part and part['kind'] == 'prose' and not part.get('grounded') and monotone(section.get('body') or ''):
            ids.append(section['id'])
    return ids


def _numbers(text):
    return sorted(re.findall(r'\d+(?:[.,]\d+)?', text or ''))


def _words(text):
    return len((text or '').split())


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
    """(content, ids): `content` with its monotone parts rewritten for their endings, and the ids rewritten.

    Never raises: no part to send, no time left or a failed call leave the
    paper as it was, (content, []). Headings and every other part stay as they
    were, and a rewritten part that lost a number or drifted in length is put
    back (`kept`).
    """
    from .. import quality
    try:
        ids = flagged(data, content)
        if not ids:
            return content, []
        read = {section['id']: counts(section.get('body')) for section in content['sections'] if section['id'] in ids}
        rewritten, outcome = quality.repair(config, data, content, quality.Report(issues={CODE: ids}, endings=read),
                                            job=job, deadline=deadline, key_suffix='-endings',
                                            provider='openai_endings')
    except Exception as failure:  # a paper is never lost to a style pass
        logger.warning('Job %s: endings pass failed: %s', getattr(job, 'id', None), type(failure).__name__)
        return content, []
    if outcome != 'repaired':
        logger.info('Job %s endings: %s of %s parts sent, %s', getattr(job, 'id', None), len(ids),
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
    logger.info('Job %s endings: %s of %s parts sent, %s kept', getattr(job, 'id', None), len(ids),
                len(content['sections']), len(changed))
    return {**content, 'sections': sections}, changed
