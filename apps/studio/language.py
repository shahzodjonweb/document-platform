"""The one language a document is written in, decided once and said to every call.

Resolved when a draft is prepared, stored with it, and handed to the outline,
the writing calls, the repair call and the length top-up alike: no later stage
reads the description again and picks a language of its own.

Precedence (owner's rules, 2026-10-12):

1. A language the customer picked for this request — the studio's language
   menu or the bot's review-screen button (`options.locale_chosen`). It is made
   after the description is read and is how a misread one is put right.
2. An output language the description names ("in English", "o‘zbek tilida",
   "на русском языке"), in whichever language it is written.
3. For a change request, the document's own language.
4. A description written in Russian, with no language named, is answered in
   Russian (kept from the first ad wave).
5. The language sent with the request, then the account's settings
   (preferences.output_locale, then the interface language), then English.

A change to selected pages keeps the document's language whatever it names or
picks: only those pages are rewritten (apps/studio/domain.py).

Uzbek is always written in the Latin alphabet, whatever alphabet the
description used; English in Latin; Russian in Cyrillic.
"""
import re
import unicodedata
from dataclasses import dataclass

SUPPORTED = ('en', 'uz', 'ru')
FALLBACK = 'en'
NAMES = {'en': 'English', 'uz': 'Uzbek', 'ru': 'Russian'}
SCRIPTS = {'en': 'latin', 'uz': 'latin', 'ru': 'cyrillic'}


def normalised(text):
    """Uzbek is typed with several apostrophes, and o‘ sometimes as ó; treat them as one."""
    folded = unicodedata.normalize('NFKC', text or '')
    for mark in ('‘', '’', 'ʻ', 'ʼ', '`', '´'):
        folded = folded.replace(mark, "'")
    folded = re.sub('[óòōŏ]', "o'", folded)
    folded = re.sub('[ÓÒŌŎ]', "O'", folded)
    return folded.replace('ğ', "g'").replace('Ğ', "G'")


# --- Reading an output language out of a description ------------------------

LANGUAGE_WORDS = {
    'en': r"ingi?liz|english|англи\w*|инглиз",
    'ru': r"rus|russian|русск\w*|рус",
    'uz': r"o'zbek|ozbek|uzbek|узбек\w*|ўзбек|узбек",
}
# Russian asks for a language in the prepositional ("на английском") and puts
# a text into one in the accusative ("переведи на английский").
RUSSIAN_STEMS = {'en': r"английск", 'ru': r"русск", 'uz': r"узбекск|ўзбекск"}
# What to do, after "… tilida": the request, not a participle ("yozilgan", written).
# Not "tarjima": "inglizcha tarjimasini qo‘shing" adds a translation beside the text.
DOING = (r"(?:tayyorla(?!ngan|gan)\w*|yoz(?!ilgan|gan)\w*|bo'lsin|bolsin|bo'lishi|qil(?!ingan|gan)\w*|kerak"
         r"|chiqsin|chiqar\w*|ber\w*|ishla(?!ngan|gan)\w*|tuz\w*"
         r"|тайёрла\w*|ёз\w*|бўлсин|қил\w*|керак|бер\w*|туз\w*"
         r"|сделай\w*|напиши\w*|подготов\w*|нужн\w*|составь\w*|создай\w*|переведи\w*)")
# Words that may stand between the language and what to do: "o‘zbek tilida
# 15 ta slayd tayyorlab ber". Counts, formats and how it should read.
FILLER = (r"(?:\d+(?:-?ta\w*)?|ta|tadan|-ta|та|varaq\w*|bet\w*|sahifa\w*|slayd\w*|slide\w*|taqdimot\w*|prezentats\w*"
          r"|hujjat\w*|referat\w*|matn\w*|maqola\w*|insho\w*|mustaqil|ish\w*|pdf|pptx|word|doklad\w*"
          r"|batafsil|qisqa\w*|to'liq|chiroyli|ilmiy|rasmiy|menga|bizga|iltimos"
          r"|слайд\w*|тақдимот\w*|ҳужжат\w*|реферат\w*|матн\w*|батафсил|менга|илтимос"
          r"|документ\w*|презентац\w*|текст\w*|доклад\w*|страниц\w*|подробн\w*|кратк\w*|пожалуйста)")
_PUNCT = r"[.,!?;:()\]\n]"
# An Uzbek/Cyrillic-Uzbek construction ends the request, or leads into what to
# do, past a few of those words — the last of them may end the request too:
# "rus tilida 10 ta slayd", "Kosmos haqida ingliz tilida taqdimot".
_UZ_ENDS = r"(?=(?:\s*" + FILLER + r"\b){0,5}\s*(?:" + DOING + r"|" + _PUNCT + r"|$))"
# "ingliz tiliga tarjima qil", "inglizchaga o‘gir": putting the text into a
# language, not "rus tiliga oid so‘zlar" (words to do with Russian).
_UZ_INTO = (r"(?=\s+(?:[^\s.!?;:]+\s+)?(?:tarjima\s+(?:qil|et|ber)(?!ma)\w*|tarjima(?=\s*(?:[.!?,;:]|$))"
            r"|o'gir(?!ma)\w*|o'tkaz(?!il|gan|ma)\w*|qil(?!in|gan|ma)\w*|ber(?!il|gan|ma)\w*"
            r"|таржима\s+(?:қил|эт|бер)\w*|ўгир\w*|ўтказ\w*|қил\w*|бер\w*))")
# "in English" ends the request or leads into the rest of it, never into a noun
# it qualifies: "women in Russian history" is a subject, not an instruction, and
# so are "in Russian and Soviet history" and "in English-speaking countries".
_EN_ENDS = (r"(?=\s*(?:" + _PUNCT + r"|$|\d|(?:please|only|too|as\s+well|for|about|on|with|so|that|using|from|to"
            r"|by|of|covering|including|explaining|describing|where|which|latin|lotin|cyrillic|script"
            r"|and\s+(?:make|add|include|use|keep|put|write|give|send))\b)|\s+[-–—])")
_RU_ENDS = (r"(?=\s*(?:" + _PUNCT + r"|$|\d|(?:пожалуйста|и|для|о|об|про|по|с|на|в|из|чтобы|где|который\w*"
            r"|документ\w*|презентац\w*|слайд\w*|текст\w*|реферат\w*|доклад\w*)(?![\wЀ-ӿ])|" + DOING
            + r")|\s+[-–—])")
# The grammar and study of a language: "Phrasal verbs in English", "Rus tilida
# olmoshlar haqida", "Глаголы на английском" are about the language.
UZBEK_TERMS = (r"fe'l\w*|so'z\w*|zamon(?!aviy)\w*|grammat\w*|omonim\w*|sinonim\w*|antonim\w*|frazeolog\w*"
               r"|talaffuz\w*|imlo\w*|harf\w*|tovush\w*|kelishik\w*|morfolog\w*|sintaksis\w*|leksik\w*|fonetik\w*"
               r"|lug'at\w*|idiom\w*|dialekt\w*|sheva\w*|artikl\w*|predlog\w*|olmosh\w*|sifat(?:dosh\w*|lar\w*)?"
               r"|ravish(?:dosh\w*|lar\w*)?|son(?:lar\w*)?|padej\w*|bog'lovchi\w*|ko'makchi\w*|ko'plik\w*|undov\w*"
               r"|o'zlashma\w*|yasalish\w*")
ENGLISH_TERMS = (r"cases?|verbs?|nouns?|pronouns?|adjectives?|adverbs?|prepositions?|conjunctions?|interjections?"
                 r"|numerals?|particles?|participles?|gerunds?|infinitives?|modals?|conditionals?|tenses?|grammar"
                 r"|vocabulary|loanwords?|borrowings?|neologisms?|synonyms?|antonyms?|homonyms?|idioms?|proverbs?"
                 r"|collocations?|phraseolog\w*|spelling|pronunciation|punctuation|syntax|morphology|phonetics"
                 r"|phonology|intonation|vowels?|consonants?|harmony|dialects?|slang|plurals?|declensions?"
                 r"|conjugations?|suffix(?:es)?|prefix(?:es)?|morphemes?|phonemes?|alphabets?|orthography|terms"
                 r"|terminology|euphemisms?|metaphors?")
RUSSIAN_TERMS = (r"падеж\w*|глагол\w*|местоимен\w*|прилагательн\w*|наречи\w*|существительн\w*|причасти\w*"
                 r"|деепричасти\w*|суффикс\w*|приставк\w*|орфограф\w*|произношен\w*|алфавит\w*|лексик\w*"
                 r"|синоним\w*|антоним\w*|омоним\w*|заимствован\w*|фразеолог\w*|идиом\w*|грамматик\w*|говорящ\w*")
GRAMMAR_PHRASES = (r"word\s+(?:order|formation|stress)|vowel\s+harmony|(?:reported|direct|indirect)\s+speech"
                   r"|(?:present|past|future)(?:\s+perfect)?\s+(?:simple|perfect|continuous|progressive|indefinite)"
                   r"|(?:passive|active)\s+voice")
# The one word (or two) just before the language: "Synonyms in Uzbek", "Word
# order in Russian", "Inglizcha so‘zlar o‘zbek tilida".
TERM_BEFORE = re.compile(UZBEK_TERMS + r"|maqol(?!a)\w*|" + ENGLISH_TERMS + r"|" + RUSSIAN_TERMS, re.IGNORECASE)
PHRASE_BEFORE = re.compile(GRAMMAR_PHRASES, re.IGNORECASE)
# The words between "… tilida" and "haqida": "Rus tilida fe'l zamonlari haqida"
# is about Russian verbs.
LINGUISTIC = re.compile(
    r"\b(?:" + UZBEK_TERMS + r"|" + GRAMMAR_PHRASES + r"|" + RUSSIAN_TERMS
    + r"|gap\w*|qo'shimcha\w*|maqol\w*|adabiyot\w*|she'r\w*|asar\w*|tarjima\w*|qoida\w*|conditional\w*"
    r"|grammar\w*|word\w*|verb\w*|noun\w*|tense\w*|vocabular\w*|literatur\w*"
    # …and speaking, teaching or writing in it: "rus tilida gapiradigan", "o‘qitish".
    r"|gapir\w*|so'zlash\w*|muloqot\w*|o'qit\w*|o'rgan\w*|dars\w*|ta'lim\w*|\w+(?:gan|digan|uvchi\w*))\b",
    re.IGNORECASE)
# "Women in Russian, Soviet and post-Soviet history": a list of adjectives.
_LIST_OF_ADJECTIVES = re.compile(r",\s*(?:[\w'-]+,?\s+){0,3}?(?:and|or)\s+(?:[\w'-]+\s+)?(?:history|literature"
                                 r"|culture|politics|economy|art|music|cinema|society|war|empire|revolution)s?\b",
                                 re.IGNORECASE)
_NAME = re.compile('|'.join(LANGUAGE_WORDS.values()), re.IGNORECASE)
# A correction names the wrong language too: "Не на русском, а на узбекском",
# "Why is it in Russian? I need it in Uzbek", "Rus tilida emas, o‘zbek tilida".
_NOT_BEFORE = re.compile(r"(?<![\wЀ-ӿ'])(?:not|no|nega|why|не|почему|зачем)(?![\wЀ-ӿ'])", re.IGNORECASE)
_NOT_AFTER = re.compile(r"[^.,!?;:\n]{0,15}?(?<![\wЀ-ӿ'])(?:emas|эмас)(?![\wЀ-ӿ'])", re.IGNORECASE)
_WORD = re.compile(r"(?<![\wЀ-ӿ'-])[\wЀ-ӿ'-]+")


def _patterns(words, stem):
    """Each way of naming a language, and whether a topic can look the same."""
    return [
        # "ingliz tilida", "English language da", "рус тилида": the language, then the request.
        (re.compile(r"\b(?:" + words + r")\s*(?:tilida|tilda|language\s*da|тилида|тилда)\b" + _UZ_ENDS,
                    re.IGNORECASE), True),
        # "inglizcha", "ruscha da", "ўзбекча".
        (re.compile(r"\b(?:" + words + r")(?:cha|ча)(?:\s*(?:da|да))?\b" + _UZ_ENDS, re.IGNORECASE), True),
        # "ingliz tiliga tarjima qil", "inglizchaga o‘gir".
        (re.compile(r"\b(?:" + words + r")(?:\s*(?:tiliga|tilga|тилига|тилга)|chaga|чага)\b" + _UZ_INTO,
                    re.IGNORECASE), False),
        # "in (the) English (language)", "into Russian".
        (re.compile(r"\b(?:in|into)\s+(?:the\s+)?(?:" + words + r")(?:\s+language)?\b" + _EN_ENDS, re.IGNORECASE),
         True),
        # "translate it to English", "convert into Uzbek".
        (re.compile(r"\b(?:translate|convert|rewrite)\b(?:\s+[^\s.!?;:]+){0,8}?\s+(?:in)?to\s+(?:the\s+)?(?:"
                    + words + r")\b", re.IGNORECASE), False),
        # "Make an English version", "Russian version please" — not "add the
        # English translation of each term", which keeps the text as it is.
        (re.compile(r"\b(?:make|create|write|prepare|give|need|want|produce|send)\b(?:\s+(?:me|us|it|this|that|a|an"
                    r"|the|its|my|our|full|complete|whole|separate|new)){0,3}\s+(?:" + words
                    + r")\s+(?:version|translation)\b", re.IGNORECASE), False),
        (re.compile(r"(?:^|(?<=[.!?\n]))\s*(?:an?\s+|the\s+)?(?:" + words
                    + r")\s+(?:version|translation)(?=\s*(?:please\b|[.!]|$))", re.IGNORECASE), False),
        # "на русском языке", "на английском" — not "на английском рынке".
        (re.compile(r"(?<![\wЀ-ӿ])на\s+(?:" + stem + r")ом\s+язык\w*", re.IGNORECASE), True),
        (re.compile(r"(?<![\wЀ-ӿ])на\s+(?:" + stem + r")ом" + _RU_ENDS, re.IGNORECASE), True),
        # "Переведи на английский": into a language only when translating, not
        # "Влияние французского на английский язык".
        (re.compile(r"(?<![\wЀ-ӿ])переве\w*(?:\s+[^\s.!?;:]+){0,5}?\s+на\s+(?:" + stem + r")(?:ий|ом)(?![\wЀ-ӿ])",
                    re.IGNORECASE), False),
        # "по-английски", "по русски".
        (re.compile(r"(?<![\wЀ-ӿ])по-\s*(?:" + words + r")", re.IGNORECASE), False),
        (re.compile(r"(?<![\wЀ-ӿ])по\s+(?:" + stem + r")и(?![\wЀ-ӿ])", re.IGNORECASE), False),
        # "Language: English", "Til: o'zbek", "Язык: русский".
        (re.compile(r"\b(?:output\s+)?(?:language|til|tili|язык|тил|тили)\s*[:=\-–—]\s*(?:" + words + r")",
                    re.IGNORECASE), False),
    ]


PATTERNS = {code: _patterns(words, RUSSIAN_STEMS[code]) for code, words in LANGUAGE_WORDS.items()}
# "Rus tilida fe'l zamonlari haqida slayd": the words between the language and
# "haqida" (about) are its subject. It starts on a non-space, so a run of blank
# space can be matched only one way.
_ABOUT = {code: re.compile(r"\b(?:" + words + r")\s*(?:tilida|tilda|тилида)\s+(\S.{0,79}?)\s+"
                           r"(?:haqida|ҳақида|хақида)\b", re.IGNORECASE)
          for code, words in LANGUAGE_WORDS.items()}


def _clause_start(body, start, size):
    """Where the clause holding `start` begins, looking back at most `size` characters."""
    begin = max(0, start - size)
    cuts = [body.rfind(mark, begin, start) + 1 for mark in '.,!?;:\n–—']
    dash = body.rfind(' - ', begin, start)
    return max(begin, dash + 3 if dash >= 0 else 0, *cuts)


def _negated(body, match):
    """'Not in Russian', 'Не на русском', 'Nega rus tilida?', 'rus tilida emas'."""
    return bool(_NOT_BEFORE.search(body, _clause_start(body, match.start(), 16), match.start())
                or _NOT_AFTER.match(body, match.end()))


def _topic(body, match):
    """'Phrasal verbs in English', 'from English into Uzbek', 'in Russian, Soviet and post-Soviet history'."""
    words = _WORD.findall(body, _clause_start(body, match.start(), 40), match.start())[-2:]
    if words and (TERM_BEFORE.fullmatch(words[-1]) or PHRASE_BEFORE.fullmatch(' '.join(words))):
        return True
    if len(words) == 2 and words[0].lower() == 'from' and _NAME.fullmatch(words[1]):
        return True
    return bool(_LIST_OF_ADJECTIVES.match(body, match.end()))


def _first(pattern, body, checked, keep=None):
    """Where the first naming of a language that is meant as one starts, or None."""
    for match in pattern.finditer(body):
        if (not _negated(body, match) and not (checked and _topic(body, match))
                and (keep is None or keep(body, match))):
            return match.start()
    return None


def explicit(text, keep=None):
    """The output language a description names, or None.

    The earliest one named wins. A language that is the subject — "Xitoy tilida
    omonimlar", "women in Russian history", "на русском рынке" — is not one,
    and neither is one the description says it does not want. `keep(body,
    match)`, when given, says which of the namings left count, read on the
    normalised body: a CV's says a language the person speaks is not one
    (apps/studio/cv/content.py names_the_cvs_language).
    """
    # A run of blank space reads as one space, so no pattern can backtrack over it.
    body = re.sub(r'[^\S\n]+', ' ', normalised(text))
    found = []
    for code, patterns in PATTERNS.items():
        starts = [start for start in (_first(pattern, body, checked, keep) for pattern, checked in patterns)
                  if start is not None]
        if not starts:
            # "Ingliz tilida sun'iy intellekt haqida taqdimot" asks for English;
            # "Rus tilida fe'l zamonlari haqida" is about Russian verbs.
            about = next((about for about in _ABOUT[code].finditer(body)
                          if not LINGUISTIC.search(about.group(1)) and not _negated(body, about)
                          and (keep is None or keep(body, about))), None)
            starts = [about.start()] if about else []
        if starts:
            found.append((min(starts), code))
    return min(found)[1] if found else None


# --- What a text is written in -----------------------------------------------

# Every Cyrillic block, not only the basic one: a stray letter from any of them
# is still a Cyrillic letter in a Latin document.
CYRILLIC = re.compile('[Ѐ-ԯᲀ-᲏ⷠ-ⷿꙀ-ꚟᴫᵸ]')
LATIN = re.compile(r'[A-Za-zÀ-ɏ]')
UZBEK_CYRILLIC = re.compile(r'[ЎўҚқҒғҲҳ]')
RUSSIAN_WORDS = re.compile(r'(?<![\wЀ-ӿ])(?:и|в|на|о|об|с|для|по|не|что|как|это|из|к|у|от|при|или|также|которые|является)'
                           r'(?![\wЀ-ӿ])', re.IGNORECASE)
# A suffix is matched from the start of its word only: from every letter of a
# long unbroken run, the search would take quadratic time. "-лик" is Uzbek
# (бирлик, ёшлик), not the Russian "республик" or "католик".
UZBEK_CYRILLIC_WORDS = re.compile(r'(?<![\wЀ-ӿ])(?:ва|учун|билан|ҳақида|хақида|ҳам|хам|бу|мен|сен|керак|бўлсин|эса|ёки)'
                                  r'(?![\wЀ-ӿ])|(?<![\wЀ-ӿ])[Ѐ-ӿ]+(?:лари|ларни|нинг|даги|(?<![бо])лик)\b',
                                  re.IGNORECASE)
ENGLISH_WORDS = re.compile(r"\b(?:the|and|of|to|is|are|in|that|for|with|as|by|this|it|on|be|from|an|or|which|its"
                           r"|was|were|has|have|can|their|these|such)\b", re.IGNORECASE)
UZBEK_WORDS = re.compile(r"\b(?:va|bilan|uchun|bu|ham|esa|yoki|hamda|bo'lib|qilib|orqali|kabi|deb|emas|bor|yo'q"
                         r"|edi|ekan|bo'ladi|mumkin|kerak|lekin|ammo|shu|ushbu|bunda|qanday|uning|ular)\b"
                         r"|\b\w+(?:ning|larni|lari|dagi|ladi|moqda|ishi|ilgan)\b", re.IGNORECASE)


def cyrillic_share(text):
    cyrillic, latin = len(CYRILLIC.findall(text or '')), len(LATIN.findall(text or ''))
    return cyrillic / (cyrillic + latin) if cyrillic + latin else 0.0


# Russian, not Uzbek Cyrillic: letters Uzbek does not use, Russian endings and requests.
# Endings from the start of a word and numbers from their first digit, as above.
RUSSIAN_LETTERS = re.compile(r'[ЫыЩщ]')
RUSSIAN_SIGNS = re.compile(r'(?<![\wЀ-ӿ])[Ѐ-ӿ]+(?:ого|его|ому|ему|ыми|ими|ая|яя|ую|юю|ое|ые|ых|ться|ешь|ишь|ию)'
                           r'(?![\wЀ-ӿ])'
                           r'|(?<![\wЀ-ӿ])(?:сделай|напиши|подготовь|создай|составь|расскажи|опиши|про)(?![\wЀ-ӿ])'
                           r'|(?<!\d)\d+\s*(?:слайд(?:ов|а)|страниц\w*|лист(?:ов|а))',
                           re.IGNORECASE)


def _russian(body):
    return (len(RUSSIAN_WORDS.findall(body)) >= 2 or bool(RUSSIAN_LETTERS.search(body))
            or bool(RUSSIAN_SIGNS.search(body)))


def written_in_russian(text):
    """A description written in Russian — not Uzbek in Cyrillic letters."""
    body = normalised(text)
    return (cyrillic_share(body) >= 0.6 and not UZBEK_CYRILLIC.search(body)
            and not UZBEK_CYRILLIC_WORDS.search(body) and _russian(body))


# --- Words in no language an Uzbek document is written in ----------------------
#
# Writing Uzbek, the model sometimes slides into a neighbouring language part-way
# through a sentence: Mongolian (бөгөөд, болгоно, зохицуулалт), Kazakh or Kyrgyz.
# Put into Latin letters such a word is no Uzbek word at all ("bogood"), so it is
# found here and sent back to the model rather than transliterated. Uzbek written
# in Cyrillic is not one: it is the same word in the other alphabet.

# The Cyrillic letters Russian and Uzbek words are written with; any other —
# Kazakh, Kyrgyz and Mongolian ә ө ү ң ұ һ і, Tajik ӣ ӯ ҷ, Ukrainian ї є ґ,
# Serbian ђ ћ џ — is in neither language.
RUSSIAN_OR_UZBEK = frozenset('абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ')
CONSONANTS = 'бвгджзйклмнпрстфхцчшщbcdfghjklmnpqrstvwxz'
# Mongolian written with Russian letters alone, in a word with no Uzbek letter
# in it: a doubled vowel Uzbek and Russian write once (эхлээд, зохицуулалт,
# захиргааны), э after a consonant, where both write е (сэн, тэр), and the
# endings of its cases and converbs (-аас, -аад, -аар, -ийн, -ын, -ыг; урвалд).
# Not "оо", nor "аа" before т, л, с or at the end: Russian has соответствие,
# Uzbek manfaat, taalluqli, taassurot and mutolaa.
MONGOLIAN = re.compile(r'ээ|уу|аа[гнрхд]|(?<=[' + CONSONANTS + r'])э'
                       r'|(?:[аэо]{2}[сдр]|ийн|ийг|ын|ыг|лд)$')
# Its commonest words that show none of that.
MONGOLIAN_WORDS = frozenset({
    'нь', 'юм', 'байна', 'байдаг', 'байсан', 'байгаа', 'байв', 'байдал', 'болно', 'болон', 'болох', 'болсон',
    'болгоно', 'болгох', 'болж', 'гэж', 'гэх', 'гэсэн', 'харин', 'хийх', 'хийж', 'буюу', 'эсвэл', 'оршино', 'чухал',
    'энэ', 'тэр', 'тул', 'биш', 'улс', 'орон', 'нутаг', 'засаг', 'тухайн', 'хувь', 'эрх',
})
# A letter of a script that is neither Latin, Cyrillic nor Greek (whose letters
# are science's symbols): Armenian, Georgian, Hebrew, Arabic, Indic, Thai, CJK,
# Hangul. Inside a Latin or Cyrillic word it is never meant (պահպանлах).
OTHER_SCRIPT = re.compile('[\u0530-\u06ff\u0900-\u0fff\u10a0-\u10ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]')
# The Latin letters of Turkmen, Turkish and Azerbaijani that Uzbek's Latin alphabet has none of (Turkmen olary\u0148,
# Turkish i\u00e7in, Azerbaijani \u015f\u0259h\u0259r): the model writing Uzbek slides into those as it does into Kazakh. Only in a word
# that starts small: a capital starts a name, which keeps its own letters (Erdo\u011fan, G\u00f6del, M\u00fcller). Not \u011f, which
# language.normalised reads as Uzbek g\u2018, as a customer may type it.
TURKIC_LATIN = re.compile('[\u0148\u00fd\u00e4\u015f\u00e7\u0131\u0259\u017e\u00f6\u00fc]')
_LETTERS = re.compile(r"[\wЀ-ԯ'‘’ʻʼ`]+")

# Mongolian the model writes in Latin letters, as it transliterates Mongolian Cyrillic: in a 45-slide Uzbek deck
# (2026-12-10) "Aktivlarni qaytarish ham olon ulsin ajillagaani neg chuxal xeseg gej bi uzdeg.", in another
# "nazorat n faqat yakuniy shartnomaga emas" (нь, the particle after a subject). These are no Uzbek words, but they
# are plain Latin letters, so only their form gives them away, and only in an Uzbek text: English writes "deer"
# and "chickadee" too. Read in about 9,000 Uzbek texts of the model's and 1,900 of people's (the app's own copy
# and the tests), these flag a word in every slip seen there and no Uzbek word.
# Its commonest words: гэж gej, хэсэг xeseg, үндсэн undsen, улсын ulsin, чухал chuxal, байв bayv, болон bolon,
# харин xarin, тухай tuxay, гурван gurvan…
MONGOLIAN_LATIN_WORDS = frozenset({
    'gej', 'gesen', 'gedeg', 'xeseg', 'heseg', 'undsen', 'ulsin', 'ulsyn', 'ulsiin', 'chuxal', 'chuhal', 'bayv',
    'baiv', 'baina', 'bayna', 'baidag', 'baydag', 'baisan', 'baysan', 'baigaa', 'baygaa', 'baidal', 'baydal', 'bolno',
    'bolon', 'bolood', 'bolgoj', 'bolj', 'bolgono', 'bolgox', 'bolgoh', 'xarin', 'harin', 'xiij', 'hiij', 'xiix',
    'hiih', 'esvel', 'orshino', 'tuxai', 'tuhai', 'tuxay', 'tuhay', 'xamt', 'xamtad', 'xamtdaa', 'talaar', 'talaas',
    'gurvan', 'xoyor', 'hoyor', 'nyagt', 'xuchin', 'huchin', 'deer', 'odoo', 'zorilgo', 'nutag',
})
# … the stems it builds on with Uzbek endings (хэрэгжүүлэх xeregjij, ажиллагаа ajillagaani, тайлбарла taylbarlana) …
MONGOLIAN_LATIN_STEMS = ('ajilla', 'xereg', 'xesg', 'xolboo', 'taylbar', 'xadgal', 'dagavar', 'medeel', 'sonirx',
                         'shaardla', 'oylgol')
# … and its endings, on Mongolian and on Uzbek stems alike: the genitive -iyn/-iin (xamgiyn, boshqaruviyn), uu
# (burduulj, xuuliud: not Latin vacuum, ambiguus or uuid), -jee/-dee (qiljee, oshirishedee), the case endings after a
# long vowel (xeregseeg, xeregseend, xeleer, talaas, xugasaag), the habitual -dag/-deg (joylashdag, uzdeg; toosdog
# after oo), the converb -lj (xadgalj), the infinitive -lax/-lex/-lox (uyalduulax, tasavvurlax: not complex, reflex,
# parallax, relax) and the comitative -toy/-tey (xolbootoy, sonirxoltoy: not Uzbek qurultoy).
MONGOLIAN_LATIN = re.compile(
    r"^[a-z']{3,}(?:iyn|iin)$|uu(?![ms]|id)|eedeg|aadag|oodog|^[a-z']{2,}(?:[jd]|ch|sh)ee$"
    r"|^[a-z']{2,}(?:eeg|eend|[lg]eer|aa[dgrs]|aan|aaray|eerey|oog|oos)$|^[a-z']{2,}d[ae]g$"
    r"|^(?=[a-z']*(?:oo|uu))[a-z']+dog$|^[a-z']{2,}lj$|^[a-z']{2,}(?<![pfl])(?<!^re)l[aeo]x$"
    r"|^[a-z']{2,}(?:ol|oo)t[oe]y$")
# Short words Uzbek has none of but a typo or an abbreviation may give (юм yum, олон olon, нэг neg, би bi, орон oron,
# энэ ene): Mongolian only beside one of the above.
MONGOLIAN_LATIN_ALSO = frozenset({'yum', 'olon', 'neg', 'bi', 'bid', 'oron', 'ene'})
# нь written n, alone between two words. Not where n is a number ("n ta", "agar n juft bo‘lsa, n = 2k"): a text with
# a sign of a formula, another one-letter name, n beside a digit or bracket, or a word of mathematics has none read.
MONGOLIAN_PARTICLE = re.compile(r"(?<=[a-z'‘’ʼ]{4} )n(?= [a-z'‘’ʼ]{3})")
FORMULA = re.compile(r"[=+<>≤≥×÷^²³√∑∫∞∈→_]|(?<![\w'‘’ʼ`])[a-mo-tv-z](?![\w'‘’ʼ`])|\dn\b|\bn[-!)(\d]|\(n\b"
                     r"|(?i:funksiya|tenglam|formula|massiv|algoritm|o['‘’ʼ`]?zgaruvchi|ketma-ketlik|matritsa|vektor"
                     r"|indeks|\b(?:natural|juft|toq|butun) son|\bhad(?:i|lar)|\bsoni n\b)")
# Links and addresses are read as nothing: their words are names (webspace.science.uu.nl, lex.uz).
_ADDRESS_END = re.compile(r"\.(?:uz|com|org|net|gov|edu|int|ru|mn|io|info|nl|de|uk)\b")


def _address(token):
    return ('://' in token or '@' in token or token.startswith('www.')
            or ('.' in token and bool(_ADDRESS_END.search(token))))


_LATIN_WORD = re.compile(r"[A-Za-z'‘’ʻʼ`]+")
_APOSTROPHES = str.maketrans({'‘': "'", '’': "'", 'ʻ': "'", 'ʼ': "'", '`': "'"})


def _mongolian_latin(text):
    """(position, word) of each word of Mongolian written in Latin letters in an Uzbek text.

    Only a word that starts small: a capital starts a name. One pass over the words, as foreign_words.
    """
    text = re.sub(r'\S+', lambda match: ' ' * len(match.group(0)) if _address(match.group(0)) else match.group(0),
                  text)
    found, also = [], []
    for match in _LATIN_WORD.finditer(text):
        word = match.group(0)
        if not word[:1].islower():
            continue
        plain = word if word.isascii() else word.translate(_APOSTROPHES)
        if not plain.isascii():
            continue
        if plain in MONGOLIAN_LATIN_WORDS or plain.startswith(MONGOLIAN_LATIN_STEMS) or MONGOLIAN_LATIN.search(plain):
            found.append((match.start(), word))
        elif plain in MONGOLIAN_LATIN_ALSO:
            also.append((match.start(), word))
    particles = [(match.start(), 'n') for match in MONGOLIAN_PARTICLE.finditer(text)]
    if particles and FORMULA.search(text):
        particles = []
    return found + (also if found else []) + particles


# A brief about another language written in Cyrillic may show its words as content
# ("Qozoq tilidagi o‘zlashma so‘zlar"), so none is sent back for this. Named as a
# language, not a people: "Mo‘g‘ullar istilosi" is Uzbek history.
OTHER_CYRILLIC_LANGUAGES = re.compile(
    r"(?<![\wЀ-ӿ'])(?:qozoq|kazakh|қозоқ|казах|қазақ|qirg'iz|qirgiz|kyrgyz|kirgiz|қирғиз|кирги|кыргыз|mo'g'ul|mongol"
    r"|мўғул|монгол|tojik|tajik|тожик|тоҷик|таджик|tatar|татар|boshqird|bashkir|бошқирд|башкир|ukrain|украин"
    r"|belarus|беларус|белорус|bolgar|bulgar|болгар|serb|серб|makedon|macedon|македон|qoraqalpoq|karakalpak"
    r"|қорақалпоқ|каракалпак)[\wЀ-ӿ']{0,6}?\s*(?:tili|tilida|tilin|tilid|tilig|tilg|tild|til\b|cha\b|chas|chad"
    r"|language|тил|ча\b|язык)", re.IGNORECASE)


def _foreign(word):
    """Whether one word (look-alikes settled) is in neither Uzbek nor Russian, or mixes in a third script."""
    if OTHER_SCRIPT.search(word):
        return bool(LATIN.search(word) or CYRILLIC.search(word))
    lower = word.lower()
    letters = [letter for letter in lower if CYRILLIC.match(letter)]
    if not letters:
        return word[:1].islower() and bool(TURKIC_LATIN.search(word))
    if any(letter.isalpha() and letter not in RUSSIAN_OR_UZBEK for letter in letters):
        return True
    if UZBEK_CYRILLIC.search(lower):
        return False
    return lower in MONGOLIAN_WORDS or bool(MONGOLIAN.search(lower))


def foreign_words(text, locale=None):
    """The words of `text` written in a language that is neither Uzbek nor Russian, in order.

    One pass over the words; each is looked at alone, so the time grows with
    the text. A word that mixes the alphabets is first settled (a lone
    look-alike put into the alphabet around it), so "mіnі" with a Cyrillic і
    is a typo, not a foreign word. An Uzbek text (`locale` 'uz') is also read
    for Mongolian written in Latin letters (_mongolian_latin), which in an
    English one would be English.
    """
    from .uzbek import settle
    found = []
    for match in _LETTERS.finditer(text or ''):
        word = match.group(0)
        if not word.isascii() and _foreign(settle(word)):
            found.append((match.start(), word))
    if locale == 'uz':
        found += _mongolian_latin(text or '')
    return [word for _, word in sorted(set(found))]


def other_cyrillic_language_named(text):
    """Whether a brief or change request names Russian or another language written in Cyrillic."""
    body = normalised(text)
    return bool(OTHER_CYRILLIC_LANGUAGES.search(body)
                or re.search(r"(?<![\wЀ-ӿ'])(?:rus(?:cha\w*)?|russian\w*|русск\w*|рус(?:ча\w*)?)(?![\wЀ-ӿ'])", body,
                             re.IGNORECASE))


def written_in(text, *, least_words=8):
    """'en', 'uz', 'ru', or None when the text is too short or too mixed to tell.

    Only a whole passage is judged: a heading, a name or a term in another
    alphabet says nothing about the language of the text around it.
    """
    body = normalised(text)
    words = re.findall(r"[\wЀ-ӿ']+", body)
    if len(words) < least_words:
        return None
    share = cyrillic_share(body)
    if share >= 0.6:
        uzbek = len(UZBEK_CYRILLIC.findall(body)) + 2 * len(UZBEK_CYRILLIC_WORDS.findall(body))
        russian = (len(RUSSIAN_WORDS.findall(body)) + len(RUSSIAN_LETTERS.findall(body))
                   + len(RUSSIAN_SIGNS.findall(body)))
        if uzbek >= 2 and uzbek >= russian / 2:
            return 'uz'
        return 'ru' if russian >= 2 else None
    if share > 0.25:
        return None
    english, uzbek = len(ENGLISH_WORDS.findall(body)), len(UZBEK_WORDS.findall(body))
    if english >= 0.12 * len(words) and english > 2 * uzbek:
        return 'en'
    if uzbek >= 0.08 * len(words) and uzbek > 2 * english:
        return 'uz'
    return None


# --- Deciding ----------------------------------------------------------------

@dataclass(frozen=True)
class Resolution:
    locale: str
    source: str  # picked | prompt | document | prompt_language | request | settings | default

    @property
    def script(self):
        return SCRIPTS[self.locale]


def settings_locale(account):
    """The account's chosen output language, then its interface language."""
    preferences = getattr(account, 'preferences', None) or {}
    for value in (preferences.get('output_locale') if isinstance(preferences, dict) else None,
                  getattr(account, 'locale', None)):
        if value in SUPPORTED:
            return value
    return None


def resolve(prompt, *, picked=None, requested=None, settings=None, document=None, keep=None):
    """The language to write in, and what decided it.

    `keep` narrows which languages the prompt names count (explicit).
    """
    if picked in SUPPORTED:
        return Resolution(picked, 'picked')
    named = explicit(prompt, keep)
    if named:
        return Resolution(named, 'prompt')
    # A change request may be written in any language about a document that
    # stays in its own: only a language it names, or one picked, changes it.
    if document in SUPPORTED:
        return Resolution(document, 'document')
    if written_in_russian(prompt):
        return Resolution('ru', 'prompt_language')
    if requested in SUPPORTED:
        return Resolution(requested, 'request')
    if settings in SUPPORTED:
        return Resolution(settings, 'settings')
    return Resolution(FALLBACK, 'default')


# --- What the model is told ----------------------------------------------------

# The same for every call in one language, and placed after the long stable
# instructions so a deck's cached prefix is shared across languages.
COMMON = (
    'Target language: {name}. It was resolved from the customer\'s request before this call and is final: '
    'it overrides the language the description, the sources or the outline happen to be written in. Write '
    'every text field in it — title, headings, body, list items, table cells, chart labels, captions, '
    'speaker notes, questions and answers — except image_query, which is always in English, and verbatim '
    'source quotes. Compose each sentence directly in {name}, as a native writer of {name} would, rather than '
    'translating a draft from another language.'
)
NATIVE = {
    'uz': (
        ' Write modern standard Uzbek in the Latin alphabet only: o‘ and g‘ with the ‘ mark (o‘zbek, g‘oya), ʼ for '
        'the tutuq belgisi (maʼlumot, taʼlim, sanʼat), sh, ch, ng — never a Cyrillic letter, not in a heading, a list '
        'item, a table, a name or within a word, even when the description is written in Cyrillic. Write as an '
        'educated native speaker writes: natural Uzbek word order and grammar, the terms Uzbek textbooks and '
        'official texts use in the field, and an Uzbek word instead of a needless Russian or English loanword '
        '("sohalarida keng qo‘llanilmoqda", not "sferalarida realizatsiya qilinmoqda"); established international '
        'terms (texnologiya, internet, iqtisodiyot) stay. Dates and ordinals the Uzbek way: 2024-yil, 15-mart, '
        '3-bob; decimals with a comma (3,5 foiz). Keep each term the same throughout. Avoid stock phrases '
        '("Bugungi kunda", "Maʼlumki", "Shuni taʼkidlash joizki", "muhim ahamiyat kasb etadi", "muhim o‘rin '
        'tutadi", "katta ahamiyatga ega", "dolzarb masalalardan biri hisoblanadi", "Xulosa qilib aytganda"), do not '
        'chain sentences with "Shuningdek", "Bundan tashqari" and "Shu bilan birga", and never begin two '
        'sections the same way; do not be stiff or bureaucratic. Russian names in Uzbek Latin spelling (Pushkin, '
        'Moskva), well-known foreign names in their established Uzbek form (Shekspir, Nyuton), brand, product and '
        'organisation names as their owners write them (Google, Payme, IT Park).'
    ),
    'en': (
        ' Write fluent, natural English in the Latin alphabet only: never a Cyrillic letter. Write Russian or '
        'Uzbek names and terms in Latin letters, using the established English form where there is one '
        '(Tashkent, Samarkand). Use precise, internationally accepted terminology and a tone that suits the '
        'kind of document; prefer specific explanations to general statements, connect paragraphs logically, '
        'and avoid filler and stock phrasing ("in today\'s fast-paced world", "it is important to note", '
        '"delve into", "plays a crucial role", "a testament to", "in the realm of", "the landscape of", '
        '"multifaceted", "In conclusion,"); do not chain paragraphs with "Furthermore", "Moreover" and '
        '"Additionally".'
    ),
    'ru': (
        ' Write natural, grammatical Russian in standard Russian orthography, as an educated native speaker '
        'writes it — not a word-for-word rendering of English or Uzbek: Russian word order, correct cases and '
        'aspect, established Russian academic and technical terms, and no calques, needless anglicisms or '
        'transliterated words where a Russian term exists. Latin letters only for URLs, brand and product names '
        'and technical identifiers; units of measurement in Russian (км, кг, МВт, %); Uzbek and other names in '
        'their established Russian form (Ташкент, Самарканд, Узбекистан); quotation marks «ёлочки». Avoid '
        'канцелярит and stock phrases («в современном мире», «играет важную роль», «следует отметить», '
        '«является неотъемлемой частью», «на сегодняшний день», «немаловажно», «в заключение можно сказать»), '
        'do not chain sentences with «Кроме того», «Также» and «Более того»; prefer a verb to a chain of nouns («влияет», not «оказывает '
        'влияние»). Keep paragraphs coherent, with smooth transitions.'
    ),
}

# Three rules the owner set for all generated Uzbek on 2026-12-22, "so that it will feel more real". Each is told to
# the writer here and to the editorial pass in its own words (uzbek_style.EDITING), which also counts what can be
# counted (uzbek_style.FILLER, uzbek_style.regional).
#
# 1. De-robotize: the text a native Uzbek editor would leave after cutting a fifth of a draft as filler, every number
#    and condition kept. A document's length is the customer's (its pages are held), so the cut is made in the words,
#    before they are written, and never in the sentences or the page count. What a page says is SYSTEM's rule ("write
#    more substance instead"). A brief with few facts and a set page count still makes the model say its facts again
#    or write what "is not given here"; that is the same with and without this rule (8 runs each, 2026-12-22), so
#    this wording neither causes nor cures it.
FILLER = (
    ' Write as tightly as a native Uzbek editor leaves a text after cutting a fifth of a draft as filler: no paired '
    'synonyms ("muhim va ahamiyatli"), no empty intensifier (juda, nihoyatda, albatta, o‘ziga xos), no phrase that '
    'only announces ("Taʼkidlash lozimki", "Aytish mumkinki"), one verb for a noun chain ("o‘rgandi", not "o‘rganish '
    'ishlarini olib bordi") and a dash for an empty copula ("Toshkent — poytaxt", not "Toshkent poytaxt '
    'hisoblanadi"). Such a cut never touches a number, date, name, condition or limit the description gives.'
)
# 2. Register: the same meaning in the polite everyday Uzbek of customer support, not formal written Uzbek, wherever
#    the text speaks to its reader. A study paper, an official letter and a contract are judged by the formal register
#    of their genre (a teacher returns a kurs ishi written as a chat), so they keep it, plainly.
REGISTER = (
    ' Fit the register. What speaks to its reader (a guide, instruction, announcement, message, answer, lesson, '
    'speaker notes) is in the polite everyday Uzbek of a good support agent, not formal written Uzbek, with exactly '
    'the same meaning: siz, a direct request ("Arizani 5-martgacha topshiring", not "Arizalar 5-martga qadar '
    'topshirilishi lozim") and the everyday word for the bookish one (bor, not mavjud; kerak, not talab etiladi; '
    'qiladi, not amalga oshiradi; beradi, not taqdim etadi). Academic work keeps its precise terms and an official '
    'letter, application or contract its plain official sentences; an article has a lively line, a slide one idea in '
    'brief lines.'
)
# 3. Edge cases: no pronoun that could mean two things, literary case endings, and no word a reader outside Tashkent
#    could misread. Tashkent speech writes the owner's -ning as -ni ("talabani daftari") and mixes in street Russian;
#    a customer's description often does both, and the writer must not carry them over.
CLEAR = (
    ' Read each sentence as a reader far from Tashkent would: a pronoun (u, bu, ular, uning) stands only where one '
    'noun alone can be meant, otherwise the noun is named again; case endings are the literary ones (-ning for the '
    'owner, -ni for the object: "talabaning daftari", not "talabani daftari"; -ga, -da, -dan as the verb governs); '
    'and only literary standard words every region reads alike, also when the description is written otherwise: no '
    'Tashkent speech form (kelyapti, not kevotti; qayerda, not qatta) and no street Russian (bekat, not ostanovka; '
    'maʼlumotnoma, not spravka; allaqachon, not uje).'
)

# How an Uzbek author varies prose, told to every call that writes it since 2026-12-11; a CV's lines and labels
# (cv/) are no prose, and its request stays under 10,000 characters. Against 60 news articles (uzbek_style.py) the
# model's Uzbek closed 57-87% of its sentences on -adi, -di or -dir (the news 42%), all near one length, with three
# times the stock phrases. The rule alone moves little; the editorial pass does the rest.
PROSE = {
    'uz': (
        ' Avoid also "Albatta, shuni aytish kerakki", "Yuqoridagilardan kelib chiqib", "Mazkur jarayon" and "Ushbu '
        'holat", and write the exact verb for a vague one (xizmat qiladi, imkon beradi, hissa qo‘shadi, zamin '
        'yaratadi: "savdoni kengaytirdi", not "savdoning kengayishiga xizmat qildi"). Vary sentences as an Uzbek '
        'author does: a short, direct statement beside a longer one joined with -ib, -sa, -gach or a participle. The '
        'forms -adi, -di, -dir, -gan and -moqda are all good Uzbek; only their running on is a fault, so never close '
        'three sentences in a row on the same kind of predicate: a result may end in -gan, what is under way in '
        '-moqda, a state in bog‘liq or zarur, a definition after a dash; the passive only where who acts does not '
        'matter. Open sentences and paragraphs in different ways, seldom with Bu, Shu or Ushbu; end a paragraph on '
        'its last fact rather than a moral ("Shu sababli …", "Bu … ko‘rsatadi"). Each paragraph makes its own point '
        'with a concrete detail, at its own length; never pad.' + FILLER + REGISTER + CLEAR + ' A speaker note says '
        'the subject, never opening "Men" or only announcing what the speaker will do ("… ko‘rib chiqaman").'
    ),
}


def instructions(locale, prose=True):
    """The language part of a call's instructions; `prose` false for a CV's, which writes none (PROSE)."""
    return COMMON.format(name=NAMES[locale]) + NATIVE[locale] + (PROSE.get(locale, '') if prose else '')


def wire(locale):
    """The language fields of a call's input."""
    return {'output_locale': locale, 'output_language': NAMES[locale], 'output_script': SCRIPTS[locale]}
