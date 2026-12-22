"""Where the correct option of each closed question stands: drawn by code, never dealt by the model.

The model orders a question's options itself. Told to spread the correct letters over A to D it deals them in turn,
A B C D A B C D to the end of the paper (three tests of three, December 2026), and a pupil who sees that by the
fifth question need read no more. So the place of every correct option that can move is drawn here, once, when the
paper is finished (finish._paper), and the option is moved there. The key is read from the answer's text as before
(paper/blocks/study.key_letter), so it follows by itself.

A question stays exactly as the model wrote it when moving an option could change what it says or how it is keyed:

- its options stand in an order of their own: numbers, years or Roman numerals that rise or fall;
- an option or the explanation names an option by its letter or its place ("A va B", "all of the above", "to‘g‘ri
  javob yo‘q"), or an option is one letter;
- it has fewer than three options (true or false), or its answer names no single option;
- on a change, it is a question of the document as it was: that order was delivered, and may be the customer's.

Such a question still counts: the letters drawn for the others are spread around it.

The letters are dealt as a careful person deals them: each about as often as the others, never three alike in a
row, no order that repeats (A B A B A, A B C D A B C D). The draw comes from the questions' own text (SHA-256, no
random state), so one paper always gets one order and two papers do not share theirs. Only the correct option
moves; the others keep the order they had among themselves.
"""
import hashlib
import logging
import re

log = logging.getLogger(__name__)

LETTERS = 'ABCDEFGH'
# The usual number of options, which the letters are shared out over.
USUAL = 4
# {a period: how many times in a row a letter may equal the one that far back before a pupil sees the order}:
# three alike in a row, A B A B A, A B C A B C A, A B C D A B C D.
RUN = {1: 2, 2: 3, 3: 4, 4: 4}
# The draws tried for one without such an order; the one with the fewest is taken when a paper's fixed questions
# leave none.
ATTEMPTS = 200

APOSTROPHES = str.maketrans({mark: "'" for mark in '‘’ʻʼ`´'})
GROUPED = r'\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?'
# A number as an option writes it; its sign only where it opens the text or follows a space or a bracket, so the
# dash of "1370–1405" is no minus.
NUMBER = re.compile(rf'(?<![\w.,])[-−–+]?(?:{GROUPED}|\d+(?:[.,]\d+)?)|{GROUPED}|\d+(?:[.,]\d+)?')
# A simple fraction, with the whole number before it when there is one ("3/4", "1 1/2"); a date written
# "12/03/2026" is none.
FRACTION = re.compile(r'(?<![\w.,/])(?:(\d+)[ \u00a0](?=\d+\s*/\s*\d))?(\d+)\s*/\s*(\d+)(?![\w/])')
OPENING = re.compile(r'^[\s(«"“„]*')
ROMAN = re.compile(r'^[\s(«"“„]*([IVXLCDM]{1,8})(?![^\W\d_])')
ROMAN_VALUES = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}

LETTER = '[A-HА-З]'
EDGE = r"(?![\w'])"
# An option named by its letter: "A)", "A va B", "A, C", "faqat B", "javob: C", "B varianti", "вариант Б".
BY_LETTER = re.compile(
    rf"(?<![\w'])(?:{LETTER}\)"
    rf"|{LETTER}\s*(?:,|(?i:va|ham|yoki|и|или|and|or)\s|&)\s*{LETTER}{EDGE}"
    rf"|{LETTER}\s*[-—–]?\s*(?i:variant|javob|вариант|ответ)"
    rf"|(?i:faqat|только|only|javob\w*|variant\w*|вариант\w*|ответ\w*|option|answer|choice)\s*[:—–-]?\s*{LETTER}{EDGE})")
# An option named by its place among the others, or all or none of them. Words that also have an everyday sense
# ("above sea level", "both parents", «выше нуля») count only in the phrase that names options.
BY_PLACE = re.compile(
    r"(?:barcha|hamma)\s+(?:javob|variant)|(?:javob|variant)lar(?:ning)?\s+(?:barchasi|hammasi)"
    r"|(?:barchasi|hammasi)\s+(?:ham\s+)?(?:no)?to'g'ri|to'g'ri\s+javob\s+(?:yo'q|berilmagan)"
    r"|hech\s+(?:biri|qaysi)|yuqoridagi|sanab\s+o'tilgan|ikkalasi|ikkovi|har\s+ikk\w*\s+(?:javob|variant)"
    r"|^\W*(?:barchasi|hammasi)\W*$"
    r"|все\s+(?:ответы|варианты)|вс[её]\s+(?:выше)?(?:перечисленн|указанн)|вышеперечисленн|вышеуказанн|ни\s+один"
    r"|ничего\s+из|нет\s+(?:правильного|верного)|\bоб[ае]\s+(?:ответа|варианта|верн|правильн|неверн)"
    r"|^\W*(?:вс[её]|оба|обе)\W*$"
    r"|\ball\s+(?:of\s+)?(?:the\s+)?(?:above|these|options|answers)|\bnone\s+of|\bthe\s+above\b"
    r"|\b(?:both|neither)\s+(?:[a-h]\b|of\s+the|options?|answers?|(?:is|are)\s+(?:correct|true|right|wrong|false))"
    r"|\ball\s+are\s+(?:correct|true|right|wrong|false)|^\W*(?:all|none|both|neither)\W*$", re.IGNORECASE)
# An option that opens with a letter of its own: "A vitamini", "B guruhi".
LETTERED = re.compile(r"^[\s(«\"“„]*([A-ZА-ЯЁ])(?![\w'])")


def _study():
    # Late: the paper's blocks load reportlab, and this module is read wherever a category is.
    from ..paper.blocks import study
    return study


def _digest(*parts):
    return hashlib.sha256('\x1f'.join(str(part) for part in parts).encode('utf-8')).digest()


def _roman(text):
    """A Roman numeral's value, or None when the letters are not one written as it is read."""
    total = 0
    for index, letter in enumerate(text):
        value = ROMAN_VALUES[letter]
        total += -value if index + 1 < len(text) and value < ROMAN_VALUES[text[index + 1]] else value
    made, left = '', total
    for value, mark in ((1000, 'M'), (900, 'CM'), (500, 'D'), (400, 'CD'), (100, 'C'), (90, 'XC'), (50, 'L'),
                        (40, 'XL'), (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I')):
        while left >= value:
            made, left = made + mark, left - value
    return total if made == text else None


def _value(text):
    text = re.sub(r'[ \u00a0\u202f]', '', text).replace('−', '-').replace('–', '-').replace(',', '.')
    try:
        return float(text)
    except ValueError:
        return None


def _plain(option):
    """An option with each simple fraction written as one number (3/4 as 0.75), so fractions compare by size."""
    def value(found):
        whole, top, bottom = (int(part or 0) for part in found.groups())
        return format(whole + top / bottom, '.12f') if bottom else found.group()
    return FRACTION.sub(value, option)


def _lead(option):
    """The number an option opens with (a Roman numeral too), or None."""
    start = OPENING.match(option).end()
    found = NUMBER.match(option, start)
    if found:
        return _value(found.group())
    found = ROMAN.match(option)
    return _roman(found.group(1)) if found else None


def _in_turn(values):
    pairs = list(zip(values, values[1:]))
    return values[0] != values[-1] and (all(a <= b for a, b in pairs) or all(a >= b for a, b in pairs))


def ordered(options):
    """True when the options stand in an order of their own: their numbers rise, or fall, down the list.

    Either every option opens with a number ("1402-yilda", "XIV asr", "1/4", "1401-yil 20-iyulda Anqarada"), or the
    options are one text in which only the numbers differ ("x = 2", "x = 5"), or each opens with a letter of its
    own in the alphabet's order ("A vitamini", "B vitamini"). Numbers in no order ("1386, 1399, 1395…") are no
    order to keep.
    """
    options = [_plain(option) for option in options]
    leads = [_lead(option) for option in options]
    if all(value is not None for value in leads):
        return _in_turn(leads)
    shapes = {NUMBER.sub('#', option) for option in options}
    if len(shapes) == 1 and '#' in next(iter(shapes)):
        rows = [tuple(_value(number) for number in NUMBER.findall(option)) for option in options]
        if all(value is not None for row in rows for value in row):
            return _in_turn(rows)
    marks = [LETTERED.match(option.translate(APOSTROPHES)) for option in options]
    if all(marks):
        letters = [ord(mark.group(1)) for mark in marks]
        return len(set(letters)) == len(letters) and _in_turn(letters)
    return False


def _names_a_place(question, options):
    """True when an option or the explanation names an option by its letter or place: moving one would unsay it."""
    texts = [option.translate(APOSTROPHES) for option in options]
    # One letter is an option's own name ("B", a note "D"); one figure ("7") is only a short number.
    if any(len(text.strip()) == 1 and text.strip().isalpha() for text in texts):
        return True
    if any(BY_LETTER.search(text) or BY_PLACE.search(text) for text in texts):
        return True
    return bool(BY_LETTER.search(str(question.get('explanation') or '').translate(APOSTROPHES)))


def _same(question):
    """What makes a question the one it was: its stem, its options in their order and its answer."""
    options = question.get('options')
    return (str(question.get('stem') or '').strip(), tuple(str(option) for option in options or [])
            if isinstance(options, list) else None, str(question.get('answer') or '').strip())


def delivered(revision):
    """The questions of the document a change started from, or []: theirs is an order already handed over."""
    for key in ('before', 'base_content'):
        content = (revision or {}).get(key)
        if isinstance(content, dict) and isinstance(content.get('questions'), list):
            return [question for question in content['questions'] if isinstance(question, dict)]
    return []


def _read(question, kept):
    """(the options as printed, where the correct one stands or None, whether it may move)."""
    study = _study()
    raw = question.get('options')
    options = study._options(question)
    letter = study.key_letter(question)
    place = LETTERS.index(letter) if letter else None
    free = (place is not None and isinstance(raw, list) and all(isinstance(option, str) for option in raw)
            and 3 <= len(options) == len(raw) <= len(LETTERS) and _same(question) not in kept
            and not ordered(options) and not _names_a_place(question, options))
    return options, place, free


def _patterns(places):
    """How many times the letters fall into an order a pupil sees (RUN); a place not known breaks one."""
    found = 0
    for period, repeats in RUN.items():
        run = 0
        for index in range(period, len(places)):
            run = run + 1 if places[index] is not None and places[index] == places[index - period] else 0
            found += run >= repeats
    return found


def _shares(seed, total, fixed):
    """{a place: how many of the free questions take it}: the letters shared out evenly, a little unevenly dealt.

    `total` questions of the usual four options, of which `fixed` (a Counter-like dict) already stand where they
    are. Exactly even shares are an order too ("five of each"), so one question in ten is moved from one letter to
    another, never further than one from its share.
    """
    share, rest = divmod(total, USUAL)
    wanted = {place: share for place in range(USUAL)}
    for place in sorted(wanted, key=lambda place: _digest(seed, 'rest', place))[:rest]:
        wanted[place] += 1
    for turn in range(total // 10):
        gives, takes = sorted(wanted, key=lambda place: _digest(seed, 'uneven', turn, place))[:2]
        if wanted[gives] >= max(share, 2) and wanted[takes] <= share:
            wanted[gives], wanted[takes] = wanted[gives] - 1, wanted[takes] + 1
    return {place: max(0, wanted[place] - fixed.get(place, 0)) for place in wanted}


def _pool(seed, total, fixed, size):
    """The places the free four-option questions take, `size` of them, before they are dealt."""
    left = _shares(seed, total, fixed)
    while sum(left.values()) > size:
        # Too many: the letter that would stand most often gives one up.
        place = max((place for place in left if left[place]),
                    key=lambda place: (left[place] + fixed.get(place, 0), left[place], _digest(seed, 'less', place)))
        left[place] -= 1
    while sum(left.values()) < size:
        place = min(left, key=lambda place: (left[place] + fixed.get(place, 0), _digest(seed, 'more', place)))
        left[place] += 1
    return [place for place in sorted(left) for _ in range(left[place])]


def _draw(seed, places, free, sizes):
    """{index: place} for the free questions: the draw whose letters fall into no order, or the nearest to it."""
    usual = [index for index in free if sizes[index] == USUAL]
    fixed = {}
    for index, place in enumerate(places):
        if index not in free and place is not None and place < USUAL:
            fixed[place] = fixed.get(place, 0) + 1
    pool = _pool(seed, sum(fixed.values()) + len(usual), fixed, len(usual))
    best = None
    for attempt in range(ATTEMPTS):
        dealt = sorted(range(len(pool)), key=lambda item: _digest(seed, 'deal', attempt, item))
        drawn = {index: pool[item] for index, item in zip(usual, dealt)}
        for index in free:
            if index not in drawn:
                drawn[index] = int.from_bytes(_digest(seed, 'odd', attempt, index)[:4], 'big') % sizes[index]
        made = [drawn.get(index, place) for index, place in enumerate(places)]
        found = _patterns(made)
        if best is None or found < best[0]:
            best = (found, drawn)
        if not found:
            break
    return best[1]


def _moved(question, options, place, target):
    """The question with its correct option at `target`, or None when its key would no longer name that option."""
    study = _study()
    correct = options[place]
    others = options[:place] + options[place + 1:]
    made = dict(question)
    made['options'] = others[:target] + [correct] + others[target:]
    if study.key_letter(made) != LETTERS[target]:
        # An answer written as a letter, or as a letter and the text: it becomes the option's own text, which is
        # what the model is asked for and what the key reads first.
        made['answer'] = correct
        if study.key_letter(made) != LETTERS[target]:
            return None
    return made


def place(questions, before=()):
    """The questions with every correct option that can move at the place drawn for it; never changed in place.

    `before` are the questions of the document a change started from (`delivered`): one of them that is still as
    it was keeps its order. A paper that cannot be read is returned as it is: the key is right either way, since
    it is read from the answer's text.
    """
    try:
        return _place(list(questions or []), before)
    except Exception as error:
        # The type only: an exception's message may carry the customer's words.
        log.warning('The correct options were left where the model put them (%s)', type(error).__name__)
        return list(questions or [])


def _place(questions, before):
    kept = {_same(question) for question in before or () if isinstance(question, dict)}
    closed = [index for index, question in enumerate(questions)
              if isinstance(question, dict) and question.get('options')]
    # As the paper numbers them: the closed questions, then those on the passage (study.closed_questions).
    closed.sort(key=lambda index: questions[index].get('topic') == 'passage')
    read = [_read(questions[index], kept) for index in closed]
    free = {position for position, (_, _, movable) in enumerate(read) if movable}
    if not free:
        return questions
    # Of the text alone, whatever order the options came in.
    seed = _digest(*(part for index, (options, _, _) in zip(closed, read)
                     for part in ['\x1e', str(questions[index].get('stem') or '')] + sorted(options))).hex()
    drawn = _draw(seed, [where for _, where, _ in read], free, [len(options) for options, _, _ in read])
    made = list(questions)
    for position, target in sorted(drawn.items()):
        options, where, _ = read[position]
        question = questions[closed[position]]
        # Written out even when it stays where it is: a letter each option carried is taken off once, here.
        moved = _moved(question, options, where, target)
        if moved is not None:
            made[closed[position]] = moved
    return made
