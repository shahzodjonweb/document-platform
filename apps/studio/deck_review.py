"""The review a new Uzbek deck goes through before it is drawn: the talk as a whole, its Uzbek, its facts.

Writing and reviewing are separate work. A deck's parts are written at the same time by calls that do not see one
another, and what blind reviewers of the finished decks quoted (December 2026) is what an editor catches and a writer
does not: one fact on three slides, a conclusion that answers nothing, a Russian turn in Uzbek words, a sum that does not
add up, notes that read the slide aloud. So a finished draft is

1. read as a talk, from its first slide to its last, by one call (`_flow`): what is told twice, what comes back as a
   refrain, what does not belong, what no slide has prepared. It only marks the places, which takes it seconds: asked
   for what to tell there instead, it thought for a minute and offered warnings. And read by code for what can be
   counted (deck_checks.read);
2. edited a slide a call, the calls side by side (`_edit`), each shown the whole deck and what its own slide was faulted
   for. One call mends the facts, the Uzbek, the headline, the density and the notes of a slide together, because a
   sentence should be written once, not three times; it first answers from memory what the slide's boldest statements
   answer, and compares after. An edited slide is taken only when it still fits its layout and has neither lost nor made
   up anything (`taken`); its editor is told why it was not and asked once more, and the draft's own stands otherwise;
3. checked for facts a few slides at a time (`_facts`) and proofread slide by slide (`_proof`), all at the same time.
   Both answer with single sentences and what each should say, so they are short, and code puts each in the place of the
   sentence it quotes (`mended`). The facts come last because an edit brings in as many slips as it finds: of nine wrong
   statements in a finished history deck, a check of its draft had seen one. The questions of the deck's own test are
   checked beside the slides they ask about (`answered`).

A slide that states the customer's own facts (`reviewed`: theirs) is only proofread, and a headline they named, a
quotation and a place left for them to fill in stand as they are.

Then the deck goes on as every deck does: quality.finish, its category's never-invent guard, the check of its script.
Nothing here can fail a job: no time left, a failed call or an answer that cannot be used leave the words as they were,
and a job tried again is given the answers it already had (checkpoints.recalled).
Only the decks uzbek_deck.applies names are reviewed here, and Admin → Integrations can switch the review off: it is most
of what such a deck costs and takes.
"""
import functools
import json
import logging
import re
import time

from . import deck_checks, layouts, pages, strategies
from .provider import obj, parallel_spans
from .uzbek_deck import ENDING
from .websearch import RAISED

logger = logging.getLogger(__name__)

FLOW_STAGE, EDIT_STAGE, FACTS_STAGE, PROOF_STAGE = 'deck_flow', 'deck_edit', 'deck_facts', 'deck_proof'
# The most each of the three rounds may take; the last two calls run at the same time.
FLOW_SECONDS, EDIT_SECONDS, LAST_SECONDS = 40, 100, 60
# Low effort left most of what the editor had marked, and half of what a fact check reported at low was no fault; at
# medium nearly all of it was (2026-12-23). A stronger model checks facts at low as this one does at medium.
FLOW_EFFORT, EDIT_EFFORT, FACTS_EFFORT, PROOF_EFFORT = 'low', 'medium', 'medium', 'medium'
# A call given less than this is not made.
LEAST_SECONDS = 10
# With less of the job's time than this left the draft is delivered as written: a repair, the photographs and the
# drawing still come after.
LEFT_SECONDS = 150
# The calls of one round made at once: a slide each while there are enough, because the deck waits for the slowest.
SIDE_CALLS = 12
# The slides whose facts one call checks: three were checked twice as well as a whole deck at once (2026-12-24). A
# stronger model takes the whole deck, and sees where two slides differ.
FACTS_SLIDES = 3
# What a call may answer with, reasoning included.
FLOW_TOKENS = 5000
FACTS_BASE_TOKENS, FACTS_SLIDE_TOKENS = 5000, 1000
EDIT_BASE_TOKENS, EDIT_SLIDE_TOKENS = 6000, 1600
PROOF_BASE_TOKENS, PROOF_SLIDE_TOKENS = 4000, 1200
MOST_FINDINGS, MOST_CHANGES, MOST_UNTOLD, MOST_MISSING = 40, 16, 24, 3
# The customer's own text a check is shown, in characters: the facts it is held to; what of it the editor of one slide is
# shown; and the pieces a long one is read by (`Theirs`).
SOURCE_CHARS, THEIR_CHARS, PIECE = 24000, 3000, 700
# The most words an edited slide may show: provider.writing_guidance's own bound.
MOST_WORDS = round(pages.target_words('pptx') * 1.3)
# What a slide that explains has room for, in words: readers of slides an editor had filled to 70 and 80 could not read
# them from their seats. One that asks keeps its own length (`_room`), and an edit may miss its room by a quarter, or by as
# many words as MISSED: 33 on a slide of tasks that had 25 are no more to read.
ROOM = (45, 60)
OVER, MISSED = 1.25, 10
# The longest line a list of a lesson's slide may come to, in characters: its category asks for 70 and pupils read it from
# their seats. The most a definition's slide draws of its body, in words (slide_layouts.definition).
LESSON_LINE, UNDER_TERM = 90, 30
# A place left for the customer to fill in (categories.facts.BLANK).
BLANK = '____'
# The words of a sentence no longer found by chance: the same one in several places is put right in each.
SENTENCE = 5
# Between the cells of a table's row where a call is shown the row as one line, and what stands for a cell left empty.
CELL, EMPTY = ' | ', '—'
# The id of a test question of the deck beside its slides'.
TEST_ID = 'savol{}'

FLOW = (
    'You hear this Uzbek talk from its first slide to its last before its audience does, and you forget nothing of it. '
    'slides are what each slide shows and what the speaker says over it (notes); the title page and the thank-you slide '
    'are not shown. Then each slide goes to an editor of its own who sees little of the others, and you mark for the '
    'editors what only somebody who heard the whole talk can tell. Whether the Uzbek is good is for others. You rewrite '
    'nothing and praise nothing.\n'
    'Go through the talk slide by slide, the notes with it, keeping in mind what has been told by then. Mark:\n'
    '- repeated: a fact, a figure, a definition, a reason, an example or a chain of steps that an earlier slide or its '
    'notes have already told, however it is worded: mark the later place, or the earlier one where the matter is what the '
    'later slide\'s headline names. The facts of a case or of an example are told '
    'once; after that they are used, not told again. The review, the questions, the exercises, the summary and the homework '
    'of a lesson go back to what was taught: that is no repetition.\n'
    '- refrain: a warning, a piece of advice, a thought or a turn of speech that has already come up on an earlier slide '
    '("bu hali hammasi emas", "tabiatni asrash kerak", "… bir narsa emas"): mark every place after the first.\n'
    '- conflict: two places that cannot both be so: two dates of one event, the same events in another order, a sum or a '
    'name that changes. Mark the one that is wrong, the later when you cannot tell.\n'
    '- astray: a sentence, an item or a note that belongs to another slide, which told_on names, or to none.\n'
    '- headline: one that its slide contradicts, does not bear out or never comes to, that only names a topic, or that '
    'says what another headline says.\n'
    '- unprepared: a term these listeners do not know and nobody explains, the one in the talk\'s own title first of all; '
    'a question the speaker asks and nobody answers; an exercise, a question or homework that no earlier slide gives the '
    'means to answer, or whose answer the slide itself shows (the notes are the place for it); an aim no slide reaches.\n'
    '- outline: the plan of the talk (agenda) names a part no slide takes up, leaves out one they have or puts them in '
    'another order.\n'
    '- conclusion: a line of it that tells again what one slide told, that does not help answer what the talk set out to '
    'answer, or that brings in what no slide told.\n'
    '- missing: what anyone who knows the topic expects of such a talk first of all and no slide has. untold, where it '
    'stands, lists what belongs to the topic or was looked up for this talk and no slide tells: choose from it. Of a '
    'lesson, only what its own aims promise. slide is the one it belongs on; at most three in the whole talk.\n'
    'For each: slide, its id alone; kind; quote, the words it is about exactly as they stand, at most 12 of them, "" for '
    'missing; told_on, the id of the other slide for repeated, refrain, conflict, conclusion and astray, else ""; instead, "" or, '
    'in Uzbek in the Latin alphabet: for headline the better headline, 4 to 9 words; for outline the label as it should '
    'be; for unprepared the explanation or the answer that is missing, at most 15 words; for missing the fact itself with '
    'its name and year, at most 20 words. Mark the plain cases, at most three a slide, the worst first; a sound slide has '
    'none.'
)

EDIT = (
    'You are the last editor of an Uzbek slide deck before its audience sees it: a native speaker of Uzbek who has '
    'edited university textbooks and lectures for twenty years, and a specialist in the subject named below. The '
    'draft was written quickly by several hands. Parts of it read as translated from Russian or English, parts say '
    'nothing, parts repeat, parts are not so. Make it read as one educated Uzbek author wrote it.\n'
    'deck is the whole draft, so you know what the other slides show and their speaker says. slides are those to edit '
    'now: return each of them, in order, finished; what is said below of a field a slide does not have (findings, '
    'researched_facts, planned, holds) is not for it. For each, known first: the two or three statements of the slide and its '
    'notes a specialist would question first, each as a question with your own answer to it from the best books of the '
    'subject, as if you had not read the slide ("Shpris nechanchi yilda ixtiro qilingan? 1853-yilda, Pravaz va Vud bir '
    'vaqtda"); [] for aims and tasks. Then faults, as you would mark them in the margin, a few words '
    'each: what your answers or researched_facts deny, those in its findings, and your own (at most 8, [] when there are '
    'none). Then write the slide with every one of them mended. A sentence you would pass for print stays as it is; the '
    'others you write anew, as freely as good Uzbek needs.\n'
    'Findings. They come from somebody who heard the whole talk and from a program that counts. Words marked repeated or '
    'refrain go, and the slide tells another side of its own headline in their place: from planned and researched_facts '
    'first, then from what you know, never what deck has; a line of the conclusion marked so gives way to one that sets '
    'what two slides found side by side. What stands after → is told in place of the words quoted, in your own sentences, '
    'where you know it to be true. What is marked unprepared gets what it lacks where it stands: a term its meaning, a '
    'question the speaker asks its answer right after it. But a question, an exercise or homework put to the listeners '
    'stays one, or becomes one the slides before it answer: what stands after its → is the answer and goes into the notes '
    'alone. Words marked astray go, and what is said to belong here is told here, if it is not yet. Of a conflict the '
    'slide tells what is so.\n'
    'Facts. The headline claims no more than what stands under it, and slide and notes agree; what the numbers of one '
    'example gave is said of that example ("bu misolda"), never as a law. Work out every calculation, '
    'count and exercise again; an exercise item has one right answer, for the reason that is the rule\'s, and the answer '
    'in the notes is that one. A slide tells what is known. What something does not prove, show or settle ("… ni '
    'isbotlamaydi", "… bir narsa emas", "… deb bo‘lmaydi"), and that the facts given, a source or the case do not say '
    'something, is no news to a listener (only a report on a study names its limits, once); nor is advice to whoever '
    'studies the topic ("tekshirish kerak", "farqlash lozim"). A made-up case or sum keeps its names, numbers and units on '
    'every slide of deck and is called one '
    '("shartli misol") once, where it begins; a sentence made up to show a rule never is. What other slides call by its '
    'number (a task, a stage) keeps that number. A person first named is '
    'introduced by who they were. The draft\'s names, '
    'dates, numbers, terms, formulas and examples stay unless they are wrong. Never add a percentage, a statistic, an '
    'article of a law or a quotation that researched_facts does not give, and tell the sense, without quotation marks, of '
    'words you do not know word for word.\n'
    'Substance. The thing itself stands where the draft names its kind: "ayrim metallar" becomes "mis va qalay", "bir '
    'olim" the scholar and the year, "turli omillar" the two that weigh most. What these listeners have known since '
    'childhood ("tulki — yirtqich hayvon") is not defined: the slide tells what this work, place or case has of it. A '
    'sentence that would fit another topic, or '
    'that only says what the others show, mean, help with or lead to ("… ni ko‘rsatadi", "… ekanini anglatadi", "… zamin '
    'yaratdi"), gives way to what this topic has to say there: who, when, where, which, how, why, for example. Two '
    'sentences that say one thing become one. A slide and its notes end on a fact, or on the question its holds asks '
    'for there. A claim has its reason, a term its '
    'meaning where it first appears. planned is what the slide was to tell and aloud what its speaker was to add: what '
    f'the draft left out of them fills a gap first. ends_deck marks the conclusion: its headline opens with "{ENDING}" and '
    'gives the deck\'s answer; under it '
    'stand 2 to 4 lines, none of which one slide of deck already tells: each sets side by side what two or more of them '
    'found, what they have in common, where they part, what changed from the first to the last or which cause weighed '
    'most ("Drayz mashinasi unutildi, Rover shakli esa bugungacha saqlanib qoldi" joins two slides and repeats neither), '
    'the last what follows from that in the subject itself, with no word of who listens or studies it; nothing no slide '
    'has told, and no matter taken up twice.\n'
    'Uzbek. Read each sentence as an Uzbek reader hears it.\n'
    '- What was carried over word for word becomes what an Uzbek author writes: "Harorat ortishiga bosim ko‘tarilish '
    'bilan javob beradi" is "Harorat ortsa, bosim ham ko‘tariladi"; "Vodiyda paxtachilik keng rivojlanish oldi" is '
    '"Vodiyda paxtachilik tez rivojlandi"; "Olim bahslar markazida turdi" is "Bahslar shu olim atrofida ketdi"; "Bu usul '
    'keng qo‘llanish imkoniyatiga ega" is "Bu usul ko‘p qo‘llanadi". People act, not abstractions: "Davr yangi '
    'maktablarni yuzaga chiqardi" is "Bu davrda yangi maktablar ochildi".\n'
    '- Cases, possessives and links are right: "Samarqanddagi eng baland yodgorlik minora" lacks bo‘lgan; "voqeani '
    'urushga bog‘laydi" is "urush bilan bog‘laydi"; "buyrak zarari" is "buyrakning zararlanishi"; after a number the '
    'noun is singular ("besh shahar"). What is denied stands before what is affirmed: "Bezgak suvdan emas, chivindan '
    'yuqadi", not "Bezgak chivindan yuqadi, suvdan emas".\n'
    '- One word is not used twice in a sentence for two things ("taʼsiri … taʼsir qiladi"), a chain of nouns becomes a '
    'verb ("rivojlanishining tezlashishiga sabab bo‘ldi" is "rivojini tezlashtirdi"), and mumkin, odatda and '
    'ko‘pincha stay only where the thing is truly not always so.\n'
    '- Three sentences in a row do not close alike: join two with -ib, -gach, -sa or -gani uchun, or close one on a '
    'noun or an adjective. The cells of a table, a timeline or steps are no such row. Never force a synonym or break good '
    'grammar for it.\n'
    '- The subject\'s own terms are those of Uzbek textbooks, the same on every slide; names are capitalised and '
    'spelled as Uzbek books spell them.\n'
    'Slide. One idea. The headline is a claim of 4 to 9 words as an Uzbek textbook would print it: who did what, what '
    'happened or how a thing works ("Ekin tuproqqa qarab tanlanadi", not "Tuproq holati ekin tanlovini belgilaydi"), '
    'with the verb Uzbek uses there ("loyihani qo‘llab-quvvatladi", not "qo‘lladi"); neighbouring headlines are not '
    'built alike ("… ni ochadi", "… ni ko‘rsatadi"). text_fixed: what stands under the headline is the customer\'s own '
    'text and stays word for word; its notes are yours. heading_fixed: keep the headline as it is; one that names a task '
    '("Bo‘sh joyni to‘ldiring") goes on naming it. The first line adds to '
    'the headline and does not say it again. No line wears a label of its role (Sababi:, Natijasi:, Misol:). Prose '
    'reads on from sentence to sentence, in two short paragraphs, each on a line of its own; a formula, a calculation and '
    'an example sentence with its translation each have a line to themselves; a list holds things of one kind, built '
    'alike. A definition has the meaning of its term in its item, at most 30 words, and under it, as its body, one '
    'sentence of at most 25. A table, a comparison, steps, kinds, dates, figures and an outline are told in their items '
    'alone, their body empty; a cell has at most 12 words, and the cells of a row stand in label, text and value in the '
    'order of columns: in a comparison label is what is compared, text and value are its two sides. An outline (agenda) '
    'is labels alone, 2 to 6 words each: go through deck\'s headlines in order, group neighbours and name each group by '
    'what its slides '
    'tell; no label without a slide, no slide without a label.\n'
    'Notes. 3 to 5 sentences, 45 to 75 words, as a person says them to listeners: how it is known, what stood behind '
    'it, an example worked through, the answer to what a listener would ask. No sentence of the notes says what the '
    'slide shows or what deck tells elsewhere, in the same words or in others; they never announce ("bu slaydda", '
    '"ko‘rib chiqamiz") and never open two slides alike. In a talk they are the speaker\'s own words to the people '
    'listening, and a question among them is answered there; only in a lesson do they tell a teacher what to do '
    '("so‘rang", "eslating"), with the answers. A greeting that opens them stays. Over an outline they open the talk: what '
    'makes the topic worth these listeners\' time, not its parts one by one. Over the conclusion they take up what a '
    'listener would object to the answer and reply to it, with a fact of their own where the reply needs one, and never '
    'sum up.\n'
    'Frame. The layout of a slide and its picture are settled, whatever is said further on of photos and image_query: fill '
    'the fields it filled, the same number of items or lines or one more or fewer. words is the most it may show under its '
    'headline: count them, and what weighs less is said aloud or left '
    'out. practice: the slide names aims, asks, sets tasks, greets, wishes, proposes, decides or sums a lesson up; it goes '
    'on doing that and nothing else, going back to what was told is no fault there, no answer to what it asks stands on '
    'it, its labels stay, and its notes have each answer with its reason. ____ is a place the customer fills in and stays. '
    'holds, where a slide has '
    'it, is what this slide is for: it and the rules of the deck\'s kind, when they stand at the end of these '
    'instructions, win over all that is said here wherever the two differ: how many lines and how long, labels, the '
    'headline, the notes.'
)
# To the editor of a slide whose edit was not `taken`: one in ten was not (24 December 2026), most for its length, and the
# draft's slide that stayed was often the worst of its deck.
AGAIN = (
    'You have edited this slide once already. slides has it as you left it, deck as the draft had it. Yours could not be '
    'put in the deck for what its findings say, and for nothing else: mend that, leave the rest as you wrote it and return '
    'the whole slide with its notes, known and faults [].')
# What the one slide of a talk that has no other is for: an editor made a case of it that ended on what the case asked.
WHOLE = ('this one slide is the whole talk: the case or the matter with its facts, what decides it, and the answer, which '
         'stands on the slide; whatever is put to the listeners is said in the notes and answered there')
# To the editor of a slide of a deck made from the customer's own text, who was not told there was one and mended what it
# "knew" better: the year a farm was founded, the depth of its well.
OF_THEIRS = (
    'source_text of a slide, or without it the text that stands in request itself, is what the customer\'s own text says of '
    'it. The deck is made from that text, and it outranks '
    'your memory, researched_facts and planned: what it says is so, its names, dates, numbers, terms and examples stay as '
    'it gives them, known asks nothing it answers, and what fills a gap comes from it first; where request keeps the deck '
    'to it, nothing is added.')
# To the one who hears the whole of such a deck: what they found missing was what the customer's text leaves out.
TOLD_FROM = (
    'The deck is made from the customer\'s own text, source_text or without it the text that stands in request itself. '
    'missing is then only what that text tells and no slide has, and its instead is as the text has it.')
# What the rules of a deck's category (categories.prompting.block) are headed with for the editor.
OF_ITS_KIND = 'The deck is of a kind with rules of its own. These win over everything above wherever the two differ.\n'

FACTS = (
    'You are the scientific editor of an Uzbek slide deck and a specialist in exactly what request asks for. The deck is '
    'finished; before anyone sees it you find what in it is not true. Style, repetition and taste are for others, and you '
    'praise nothing. slides are the ones you check: what each shows (lines: the '
    'headline first, then each line and label by itself; a row of a table is one line with | between its cells, — for an '
    'empty one, and stays so) and what the speaker says over it (notes); deck is what the other slides of the talk show, '
    'for you to know, not to check; test, where there is one, is a question of the '
    'deck\'s own test with its options, its right answer and why.\n'
    'First recalled: from each slide, its notes with it, the two statements a specialist in the room would question first, '
    'none of an outline or of a slide that only asks: a year or a figure and what it belongs to; who did it, to whom and '
    'where; what came before and after it; the whole a '
    'part belongs to; what a term or an old word means; the rule, its article and what must be so for it to hold; a '
    'reason; something said to be unknown, absent or never so; a result worked out. For each: slide, its id; asks, the '
    'question that statement answers, without its answer, 3 to 10 words; known, your own answer to it as the best books of '
    'the subject give it, 4 to 25 words with its names, years, figures or conditions, as if you had not seen the slide, or '
    '"" where you are not certain of it; a sum or an exercise you work out again here.\n'
    'Then changes: every sentence of slides that differs from what you recalled, that another of them denies, or that you '
    'see to be untrue as you go. Kinds:\n'
    '- wrong: a name, date, place, event, order, term, definition, rule, cause or number that is not so; a deed, find, '
    'word or work given to the wrong person, place, time or source; a rule told without the condition that makes it true '
    'or tied to one it does not have; an exercise item with two right answers, or a reason that is not the reason.\n'
    '- conflict: two sentences that cannot both be so, on two slides, on one and in deck, or on a slide and in its notes or '
    'headline. Correct the one that is not so.\n'
    '- unsupported: a share, ranking, sum or article of a law you have a reason to think invented or misremembered; words '
    'in quotation marks given as somebody\'s that you do not know word for word; a disputed date or view given as '
    'settled. A known event, study, law or term is no fault only because nobody named its source, a loose word is none '
    'where its sense is plain, a textbook rule none for a rare case it leaves out nor for being put as simply as these '
    'listeners\' own textbook puts it, and a question or a task none for '
    'standing without its answer.\n'
    'What the deck itself makes up for a case, an example or an exercise (its people and firms, sums, dates, rates, the '
    'terms of their contract, a function) is given, on whichever slide it was laid down: it needs no source, no "faraz '
    'qilaylik" and no second telling where a later slide goes on from it, and its numbers stay. What is worked out from '
    'it you work out again.\n'
    'request, and source_text where there is one, are the customer\'s: what they say is so and outranks everything. '
    'researched_facts, where there are any, were read on the web pages named: for a name, a year, a figure or an article '
    'they outrank your memory. But each puts its matter in one short line, often loosely, and a slide that says the same '
    'thing more exactly than its line does is right. Where you are not '
    'sure of your own answer there is no '
    'change: a true sentence changed '
    f'spoils the deck, and most slides have none. At most {MOST_CHANGES}, the gravest first. For each: slide, its id alone; '
    'kind; sentence, the whole faulty sentence, line or headline exactly as it stands; fault, in a few words; corrected, '
    'that sentence as it should stand, in the plain Uzbek of a school or university textbook and the Latin alphabet: true, '
    'as long as it was, nothing else in it changed, and no percentage, article of a law or quotation that researched_facts '
    'does not give. It gives the right '
    'name, year, place, order or condition, says "taxminan" or "rivoyatga ko‘ra" where the books do, and never remarks that '
    'something is not known, proved or shown. "" when the sentence should simply go. What is wrong in several places is '
    'corrected in each.'
)

CLAIMED = 'A headline stays a claim with its verb ("Muz suvdan yengil", never "Muzning yengilligi"), and “Xulosa: ” stays at its head; '
# The slides of a report or a company go by names. Told the line above, the proofreader made “Mijozlarimiz” into “Bular —
# mijozlarimiz” (25 December 2026).
NAMED = 'A headline here may be a name ("Narxlarimiz") and stays one: only its spelling and its endings are yours; '
PROOF = (
    'You are the proofreader (musahhih) of an Uzbek publishing house, a native speaker who reads every sentence before it '
    'is printed. slides are finished slides of a talk: lines, the headline first, then what stands under it (labels of '
    'a list and terms among them; a row of a table is one line with | between its cells, — for an empty one, and stays '
    'so), and notes, what the speaker says; test, where there is one, is a question of the deck\'s own test. Read each '
    'sentence by itself, '
    'slowly, as if aloud. Stop where a well-read Uzbek would stumble, and mend that sentence. Look for:\n'
    '- a relation left open: a noun with a possessive ending whose owner has no -ning ("o‘quvchi darsga kechikish '
    'sababi" → "o‘quvchining darsga kechikish sababi"), or an owner with -ning where the doer of a participle stands '
    'bare ("bolalarning o‘ynaydigan maydoncha" → "bolalar o‘ynaydigan maydoncha"). The doer of a clause in -gani uchun, '
    '-gani sababli, -gach, -ganda, -guncha or -sa stands bare too: "qor erigani uchun daryo toshdi" is right, and so is '
    '"yomg‘ir yog‘gach yo‘l yopildi"; so does an owner spoken of in general: "dengiz tubi", "inson umri", "maktab '
    'hovlisi"; and so does the doer of the sentence itself, whatever noun comes next: "Ona qiziga kitob berdi", never '
    '"Onaning qiziga". Of owners in a row the last alone has it: "shahar maktablarining hovlisi";\n'
    '- the wrong case after a verb, a missing bo‘lgan, a causative whose doer is not in -ga ("o‘quvchilardan yozdiring" '
    '→ "o‘quvchilarga yozdiring");\n'
    '- predicates that do not go together: clauses joined by -ib whose doers differ, unless the second simply follows from '
    'the first ("quyosh botib, atrof qorong‘ilashdi" is right), a sentence that begins one way and ends another, a verb '
    'that its subject cannot do;\n'
    '- a word taken from Russian or English in its first dictionary sense: a verb Uzbek does not use with that noun '
    '("qaror qabul qildi" is right, "qarorni oldi" is not; prices "o‘zgaradi", not "almashadi"), an idiom put over word '
    'for word;\n'
    '- an abstraction or a thing doing what people do ("Qoida tanlaydi", "Davr yaratdi"): say who did it or how it '
    'happened; what nature or a thing really does is no such fault ("suv toshni yemiradi");\n'
    '- two words or endings of one meaning side by side, one word twice in a sentence for two things, a chain of three '
    'or more nouns;\n'
    '- a question asked twice in one ("kelganmi yoki kelmaganmi ekan"), a sentence broken off before its end (one that rests '
    'on a noun or an adjective is whole: "Ikkala javob to‘g‘ri"), a comma where a semicolon or a full stop belongs;\n'
    '- a sentence that says nothing when it is read again: a circle ("bog‘liqlik bog‘liqdir"), an empty link to '
    'another slide.\n'
    'noted, where a slide has it, is what a program found there: read those places first. A sentence of the notes that '
    'only says again what the slide shows or, by noted, what another slide tells, a closing sentence that only says what the rest shows or helps with, and one '
    'that only says what is not proved, not shown or to be checked are struck (corrected ""), unless they can say in the '
    'same words why or how, answer what the slide asks, name the limits of a study the talk reports on, or hold what the '
    'next sentence takes up with u, ular or bu.\n'
    f'{CLAIMED}one marked heading_fixed is not yours to change. A slide marked title_page has the name of the whole talk, no '
    'claim: only its spelling and its endings are yours.\n'
    'Leave alone what is right: no synonym for its own sake, no Uzbek word for a loanword everybody uses (grafik, plakat), no '
    'other style, no other tense or form of a verb because the sentences beside it close alike, no fact, name, number or '
    'term changed, '
    'nothing added but a word the sentence lacks, words in “ ”, a poem, a proverb and words in another language untouched; '
    '____ is a place the customer '
    'fills in. For each sentence to mend: slide, its id; sentence, '
    'the whole sentence exactly as it stands; fault, in a few words; corrected, the sentence as it should be printed, in '
    'Uzbek in the Latin alphabet, saying the same in about the same length. [] when every sentence is sound.'
)
# Over the language block, which tells how a text is written from nothing: "as tightly as an editor leaves it after cutting a
# fifth" stood beside "in about the same length".
# And its "never close three sentences in a row on the same kind of predicate" cost good sentences their verb: "chekindi"
# became "chekingan", "olib keladi" "olib keluvchi omillardir" (24 December 2026). The editor, who can join two, sees to that.
BY_ITS_RULES = ('How Uzbek is written. Mend by it; nothing is written anew or cut for its sake, and what it says of how '
                'neighbouring sentences open and close is for who writes them, not for you.')
# A lesson's notes had their directions "put right" into statements by a proofreader who was not told what they were; a class
# hour's and a holiday's are such a script too.
SCRIPT = (
    'The notes of this deck are the script of whoever leads the lesson or the event: what to do and what to say. "so‘rang", '
    '"yozdiring", "misol keltiring" are right there and stay instructions. A slide\'s headline may name its part of the '
    'lesson or its task.'
)
# To the calls that mark or correct a sentence here and there. The whole language block, half of what they were told, asked
# them to write every field of a deck well.
SPELLING = (
    'What you write in Uzbek is in the Latin alphabet, never with a Cyrillic letter: o‘ and g‘ with ‘, the tutuq belgisi '
    'with ʼ (maʼlumot), dates and ordinals with a hyphen (2024-yil, 15-mart), decimals with a comma.'
)

_NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
# What an edit may never bring in by itself: a share, an article of a law, a quotation. A range or a list of numbers
# before the word is read whole ("10–15 foiz", "353- va 363-moddalar"); each run of digits is tried from its head alone.
_MORE = r'(?:\s*(?:-\s*)?(?:[–—,-]|va|yoki|dan)\s*\d+(?:[.,]\d+)?){0,6}'
_SHARE = re.compile(r'(?<![\d.,])(\d+(?:[.,]\d+)?' + _MORE + r')\s*(?:-\s*)?(?:%|foiz|protsent)')
# "2 modda birikib" is two substances, "335 moddasi" an article.
_ARTICLE = re.compile(rf'(?<![\d.,-])(\d+[{RAISED}]*(?:-\d+)?' + _MORE + r')(?:\s*-\s*modda|\s+modda(?:si|sida|siga|sini|sining|sidan)\b|-m\.)')
# An article in words ("birinchi modda" is a substance) or in Roman figures, and an act by its code ("PF-60").
_NAMED_SO = re.compile(r"\b((?:[^\W\d_]+ )?[^\W\d_]+nchi)\s+moddasi|\b([IVXLC]+(?:-?chi)?)\s+modda"
                       r"|\b((?:PF|PQ|UP|PP|O[‘ʻ’']RQ|FK)\s?-\s?\d+)\b")
_PLACE = re.compile(rf'\d+[{RAISED}]*(?:-\d+)?')
# Where a share may stand in words: "o‘n besh foiz", "uchdan ikki qismi".
_PERCENT = re.compile(r'\s*(?:foiz|protsent)')
_PARTS = re.compile(r'[^\W\d_]\s+(?:foiz|protsent)|\w(?:dan|tdan) (?:bir|ikki|uch|to|besh)', re.IGNORECASE)
# A year, not a price of a worked example ("narxi 1000 so‘mdan 1200 so‘mga chiqdi").
_YEAR = re.compile(r'(?<![\d.,])(?:1[0-9]|20)\d\d(?=\s*(?:-\s*yil|yil|[-–—]\s*(?:1[0-9]|20)\d\d|\)))')
_QUOTED = re.compile(r'[“«"]([^”»"]{12,})[”»"]')


_STRING = {'type': 'string'}
FLOW_SCHEMA = obj({'findings': {'type': 'array', 'items': obj({
    'slide': _STRING, 'kind': {'type': 'string', 'enum': ['repeated', 'refrain', 'conflict', 'astray', 'headline',
                                                          'unprepared', 'outline', 'conclusion', 'missing']},
    'quote': _STRING, 'told_on': _STRING, 'instead': _STRING})}})
FACTS_SCHEMA = obj({'recalled': {'type': 'array', 'items': obj({
    'slide': _STRING, 'asks': _STRING, 'known': _STRING})}, 'changes': {'type': 'array', 'items': obj({
    'slide': _STRING, 'kind': {'type': 'string', 'enum': ['wrong', 'conflict', 'unsupported']},
    'sentence': _STRING, 'fault': _STRING, 'corrected': _STRING})}})
PROOF_SCHEMA = obj({'changes': {'type': 'array', 'items': obj({
    'slide': _STRING, 'sentence': _STRING, 'fault': _STRING, 'corrected': _STRING})}})
EDIT_SCHEMA = obj({'slides': {'type': 'array', 'items': obj({
    'id': _STRING, 'known': {'type': 'array', 'items': _STRING}, 'faults': {'type': 'array', 'items': _STRING},
    'heading': _STRING, 'body': _STRING,
    'items': {'type': 'array', 'items': obj({'label': _STRING, 'text': _STRING, 'value': _STRING})},
    'columns': {'type': 'array', 'items': _STRING}, 'notes': _STRING})}})


# ---------------------------------------------------------------- what is reviewed


# The counted faults (deck_checks.read) that are none: on a slide of the customer's own facts all but how it is worded, on
# one that asks, names aims or sums a lesson up what its kind is made of, and in a deck whose category has no version for
# Uzbek decks what that category's rules ask for.
THEIRS = deck_checks.CODES - {'script'}
ASKING = frozenset(('labels', 'tail', 'endings', 'thin', 'restated', 'block', 'repeated', 'copied', 'opening', 'echoed'))
OF_FORM = frozenset(('labels', 'thin', 'block', 'undated', 'note_thin', 'announced', 'advice', 'directed'))
PLAIN = {'fixed': False, 'theirs': False, 'practice': False, 'form': False, 'silent': False, 'holds': '', 'signed': False,
         'unsigned': '', 'given': False}


def _category(data):
    """(the entry of the deck's category, {section id: its Use}); (None, {}) without one, or where nothing of its decks
    is to be written anew."""
    if (data.get('options') or {}).get('category') is None:
        return None, {}
    from .categories import catalogue, finish
    entry = catalogue.of(data)
    if entry is None or entry.service != 'slides' or entry.raw.get('quality') == 'fixed':
        return None, {}
    return entry, finish._uses(entry, data)


def reviewed(data, content, typed=()):
    """{section id: what the review is to know of it} of the slides it reads, in order.

    Not the title page, the sources or the thanks, which are the customer's words or the template's. `fixed`: the
    headline is the category's or the customer's (`typed`: those of the outline they wrote or passed; or named in their
    request) and stays. `theirs`: the slide states the customer's own facts, so only its Uzbek is mended (a company's
    figures, a school's results). `practice`: it names a lesson's aims, asks, sets tasks or sums up, so it goes back to
    what other slides taught and answers nothing itself. `form`: its category sets how its slides are built, in any
    language. `holds`: what the category wants of it; `silent`: no notes; `given`: what stands under its headline is the
    customer's own text (`_given`). A slide with nothing under its headline is among them: a writer left one so, and no
    other check looks for it.
    """
    from . import uzbek_deck
    sections, found = content['sections'], {}
    typed = {*typed, *_dictated(data, content)}
    if (data.get('options') or {}).get('category') is not None:
        from .categories import finish
        entry, uses = _category(data)
        teaches = entry.raw.get('teaches') if entry else None
        for index, section in enumerate(sections if entry else ()):
            use = uses.get(section['id'])
            role = finish._role(index, section, use, False, 'uz')
            if use is None or role in ('cover', 'template', 'sources') or section.get('layout') == 'section' \
                    or (role == 'customer' and not deck_checks.shown(section)):
                continue
            holds, notes = (' '.join(str(use.part.get(key) or '').split()) for key in ('write', 'notes'))
            found[section['id']] = {
                **PLAIN, 'fixed': use.part.get('heading_mode') == 'fixed' or section['id'] in typed, 'theirs': role == 'customer',
                'practice': (use.part['id'] not in teaches and section.get('layout') != 'agenda' if teaches else
                             deck_checks.asks(section)),
                'form': not entry.locale or uzbek_deck.customers(data), 'silent': bool(_SILENT.search(f'{holds} {notes}')),
                'holds': holds + (f' Speaker notes: {notes}' if notes else '')}
        return found
    last = len(sections) - 1
    for index, section in enumerate(sections):
        thanks = index == last > 1 and (section.get('layout') == 'closing' and not deck_checks.concludes(section)
                                        or len(' '.join(deck_checks.shown(section)).split()) < 12)
        if section.get('layout') != 'section' and not (index == 0 < last) and not thanks and not deck_checks.sources(section):
            found[section['id']] = {**PLAIN, 'fixed': section['id'] in typed, 'practice': deck_checks.asks(section)}
    return found


# A slide whose category wants nothing said over it.
_SILENT = re.compile(r'\bno (?:speaker )?notes\b', re.IGNORECASE)
# Where one entry of a list in a request ends: a line, a semicolon, a quotation mark, or what the next one opens with, the
# name of its slide or its number ("2-slayd: Kirish", "1. Kirish", "1)Kirish", "1- Kirish", but "5-sinf" is none).
_ENTRY = re.compile(r"\n|;|[“”«»\"]|(?<!\d)\d{1,2}\s*[-–]?\s*(?:slayd|slide|слайд)\w*\s*[:.)–—-]*\s*"
                    r"|(?<![^\s(:,])\d{1,2}\s?(?:[.)]\s*(?=[^\W\d_])|[-–—]\s+)", re.IGNORECASE)
# What else a line of a plan opens with, over held text: a Roman figure, a letter, a number set against its word.
_NUMERAL = re.compile(r'^(?:[ivxlc]{1,5}|[^\W\d_]|\d{1,2})[ -]+')


def _dictated(data, content):
    """The ids of the slides whose headline the customer's request gives, as a line of it, an entry of a numbered list or
    in quotation marks, or between commas where three of the deck's stand so: "Kirish" they asked for by name was called
    a slot, not a point, and written anew. A title is one with its own dash, colon and commas, too."""
    def bare(text):
        return deck_checks.held(text).replace('‘', '')

    def entered(pieces):
        pieces = set(map(bare, pieces))
        return pieces | {_NUMERAL.sub('', piece) for piece in pieces}
    entries = [entry for entry in _ENTRY.split(_both(str(data.get('prompt') or ''))) if entry.strip()]
    whole = entered(entries)
    named = whole | entered(piece for entry in entries for piece in (*re.split('[,:]', entry), *re.split(r'\s[-–—•*]\s', f' {entry}')))
    said = {section['id']: bare(section.get('heading')) for section in content['sections'][1:]}
    listed = {name for name, heading in said.items() if heading and heading in named}
    return listed if len(listed) >= 3 else {name for name in listed if said[name] in whole}


def _spared(one):
    """The counted faults that are none on a slide `reviewed` says `one` of."""
    return THEIRS if one['theirs'] or one['given'] else frozenset().union(
        ASKING if one['practice'] else (), OF_FORM if one['form'] else (), ('note_thin',) if one['silent'] else ())


def _ends(data, content, brief, slides):
    """The id of the slide that gives the deck's answer, or None: without a category the last one that concludes, or
    simply the last, for the customer's sources may stand after it."""
    from . import uzbek_deck
    planned = uzbek_deck.ending(data, brief)
    if planned is None or (data.get('options') or {}).get('category') is not None:
        return planned
    concluding = [section['id'] for section in content['sections'] if section['id'] in slides and deck_checks.concludes(section)]
    return (concluding or list(slides) or [None])[-1]


def budget(data):
    """Seconds a job's lease is given for the review of its deck, over what its writing takes (domain.generation_quote)."""
    from . import uzbek_deck
    return FLOW_SECONDS + EDIT_SECONDS + LAST_SECONDS if uzbek_deck.applies(data) else 0


def _named(said, ids):
    """The slide of `ids` an answer is about, or None: one wrote "s7 — notes" for s7 and its corrections were lost."""
    if said in ids:
        return said
    found = {word for word in re.findall(r'[\w-]+', str(said)) if word in ids}
    return found.pop() if len(found) == 1 else None


# The layouts whose items are rows of cells.
GRID = ('table', 'comparison')


def _grid(section):
    """(the header's cells, the fields of a row in the order of its cells, [a row as one line]) of a table or a
    comparison; None of any other slide. A comparison's header has no word over what is compared."""
    kind = deck_checks.drawn(section) if section.get('items') and section.get('layout') in GRID else ''
    columns = [str(column).strip() for column in section.get('columns') or [] if str(column).strip()]
    if kind not in GRID or not columns:
        return None
    order = ('label', 'text', 'value') if kind == 'comparison' else ('label', 'text', 'value')[:len(columns)]
    header = [EMPTY, *columns[:2]] if kind == 'comparison' else columns[:len(order)]
    return header, order, [CELL.join(str(item.get(key) or '').strip() or EMPTY for key in order) for item in section['items']]


def _heard(section):
    """The slide as its listeners have it: without what its notes tell the customer alone, which a listener who was shown
    it called astray."""
    return {**section, 'notes': _TOLD_THEM.sub('', section.get('notes') or '').strip()}


def _outline(section, notes=False):
    """A slide as the calls that see the whole deck are shown it."""
    grid = _grid(section)
    row = {'id': section['id'], 'heading': section.get('heading') or '',
           'shows': [CELL.join(grid[0]), *grid[2]] if grid else deck_checks.shown(section)}
    if notes and section.get('notes'):
        row['notes'] = section['notes']
    return row


def _instructions(rules, brief, *, writes=False):
    """A call's rules with what it is told of the language and of the subject, a sample too where it `writes` slides."""
    from . import language
    return '\n'.join((rules, language.instructions('uz').strip() if writes else SPELLING,
                      strategies.for_review(brief, sample=writes)))


def _name(job):
    """What the calls and the log lines of a job's review go by; a check of the provider has no job (ai_smoke.py)."""
    return getattr(job, 'id', None) or 'ai-smoke'


def _call(config, key, name, instructions, user, schema, *, tokens, seconds, stage, job, deadline, effort='low'):
    """One review call's answer, a kept one where this job is a retry; raises when there is none (research._ask records
    why)."""
    from . import checkpoints, tuning
    from .domain import SLIDES
    from .research import _ask
    body = {'model': config['model'], 'store': False, 'instructions': instructions,
            'input': json.dumps(user, ensure_ascii=False, separators=(',', ':')), 'max_output_tokens': tokens,
            'text': {'format': {'type': 'json_schema', 'name': name, 'strict': True, 'schema': schema}}}
    tuning.apply(body, config, 'writing')
    if effort:
        tuning.at(body, effort)
    until = time.monotonic() + seconds
    if deadline is not None:
        until = min(until, deadline - LEFT_SECONDS / 2)
    return checkpoints.recalled(job, body, stage, lambda: _ask(
        config, body, key, schema, stage=stage, feature_id=SLIDES, job=job, locale='uz', until=until, most=seconds)[1])


def _judged(config, key, ask, job, effort, seconds, by=None):
    """ask(key, config, effort, seconds) by the deck's own model at `effort`, or by a stronger one (`by`), which need think
    little. A call that gave no answer is asked once more, of the deck's own model and to think little: most of those lost
    thought until they were cut off. Both share `seconds`, which the job's lease counts once. None when neither
    answered."""
    by, started = by or config, time.monotonic()
    for name, one, much in ((key, by, effort if by['model'] == config['model'] else 'low'), (f'{key}-again', config, 'low')):
        left = seconds - (time.monotonic() - started)
        if left < LEAST_SECONDS:
            break
        try:
            return ask(name, one, much, left)
        except Exception as failure:
            logger.warning('Job %s: %s got no answer (%s)', _name(job), name.partition('-deck-')[2], type(failure).__name__)
    return None


# ---------------------------------------------------------------- the talk as a whole


def _flow(config, data, content, brief, slides, planned, *, job, deadline):
    """[{slide, kind, quote, told_on, instead}]: what somebody who hears the whole talk marks in it; [] when it could not
    be asked."""
    from . import research, uzbek_deck
    from .scripts import to_script
    told = [section for section in content['sections'] if section['id'] in slides]
    user = {'request': data.get('prompt') or '', 'title': content.get('title') or '',
            'slides': [_outline(_heard(section), notes=True) for section in told]}
    # A comma inside a number parts nothing: "3,2 km" was two things nobody had told.
    index, rules = re.split(r',(?!\d)', str(planned.get('scope') or '')), _instructions(FLOW, brief)
    if uzbek_deck.from_text(data):
        rules += '\n' + TOLD_FROM
        if source := uzbek_deck.source(data):
            user['source_text'] = uzbek_deck._steps(source)
    else:
        index += [fact['fact'] for fact in research.for_writer(data)]
    untold = deck_checks.untold(index, {'sections': told})
    if untold:
        user['untold'] = untold[:MOST_UNTOLD]
    answer = _judged(config, f'{_name(job)}-deck-flow', lambda key, by, effort, seconds: _call(
        by, key, 'deck_flow', rules, user, FLOW_SCHEMA, tokens=FLOW_TOKENS, seconds=seconds,
        stage=FLOW_STAGE, job=job, deadline=deadline, effort=effort), job, FLOW_EFFORT, FLOW_SECONDS)
    layout = {section['id']: section.get('layout') for section in told}
    found, missing = [], 0
    for finding in (answer or {'findings': []})['findings'][:MOST_FINDINGS]:
        name, kind = _named(finding['slide'], slides), finding['kind']
        missing += kind == 'missing'
        # The customer's own facts are not the review's to add to, a category's headline is not its to change, and an
        # outline has nothing of its own to tell. What a slide says twice its own editor sees, and a lesson goes back to
        # what it taught: told that its summary repeated the rule, an editor took the rule out of it.
        if (name is None or slides[name]['theirs'] or kind == 'headline' and slides[name]['fixed']
                or (layout[name] == 'agenda') != (kind == 'outline') or kind == 'missing' and missing > MOST_MISSING
                or kind in ('repeated', 'refrain') and finding['told_on'].strip() == name
                or kind in _AGAIN and slides[name]['practice']):
            continue
        if kind == 'astray':
            # The editor of the slide it belongs on is told of it too, where that slide is one that tells something.
            home = _named(finding['told_on'], slides)
            finding = {**finding, 'told_on': '' if home in (None, name) or slides[home]['theirs'] or layout[home] == 'agenda'
                       else home}
        found.append({**finding, 'slide': name, 'instead': to_script(finding['instead'], 'uz')})
    return found


# What says that a slide tells something again: found by the listener, and by the count.
_AGAIN = ('repeated', 'refrain', 'conclusion', 'copied')


def _marked(findings, counted):
    """{section id: [what the editor is told of it]}: what the talk's listener found, then what code counted."""
    told = {}
    for finding in findings:
        about = {'conflict': 'against', 'astray': 'belongs on'}.get(finding['kind'], 'told on')
        line = finding['kind'] + (f" ({about} {finding['told_on']})" if finding['told_on'].strip() else '')
        if finding['kind'] == 'astray' and finding['told_on'].strip() and finding['quote'].strip():
            told.setdefault(finding['told_on'], []).append(
                f"belongs here (now on {finding['slide']}): “{finding['quote'].strip()}”")
        if finding['quote'].strip():
            line += f": “{finding['quote'].strip()}”"
        if finding['instead'].strip():
            line += f" → {finding['instead'].strip()}"
        told.setdefault(finding['slide'], []).append(line)
    for section_id, entries in counted.items():
        told.setdefault(section_id, []).extend(said for _, said in entries)
    return told


# ---------------------------------------------------------------- the edit


def batches(ids, size=1):
    """The slides each call of one round takes: `size` neighbours at most, or more where that is over SIDE_CALLS calls."""
    return [ids[start:end] for start, end in parallel_spans(len(ids), size=size, most=SIDE_CALLS)]


def _material(planned, content):
    """{section id: [what it was to tell, what to add aloud]}: the plan's notes, each with the slide written from them.

    Writers move a slide on now and then: a lesson was planned to teach on its slide of questions, its writer taught that
    a slide earlier, and the editor, shown the plan's order, brought back on each slide what stood on the next. Notes
    whose words are nearly all on another slide than theirs, which has few of its own, go with that slide.
    """
    notes = {name: entry for name, entry in (planned.get('materials') or {}).items() if entry[0]}
    words = {name: deck_checks.stems(entry[0]) for name, entry in notes.items()}
    told = {section['id']: deck_checks.stems(_whole(section)) for section in content['sections']}

    def share(name, on):
        return len(words[name] & told[on]) / max(1, len(words[name]))
    found, gone = {}, {}
    for on in told:
        own = share(on, on) if on in words else 1
        best = max(words, key=lambda name: share(name, on), default=on)
        if own < 0.45 and best != on and share(best, on) >= 0.75:
            found[on] = notes[best]
            gone[best] = max(gone.get(best, 0), share(best, on))
    for name in notes:
        if name in told and name not in found and share(name, name) >= gone.get(name, 0):
            found[name] = notes[name]
    return found


def _room(section, one, most=ROOM[1]):
    """The most words the slide may show once it is edited: `one`, what `reviewed` says of it."""
    had = len(' '.join(deck_checks.shown(section)).split())
    if one['practice'] or one['theirs'] or one['form']:
        return max(had, 20)
    return had if had > most else max(ROOM[0], min(most, had + 5))


def _edit(config, data, content, brief, ids, slides, told, planned, ends, *, number, job, deadline, tried=None,
          effort=EDIT_EFFORT, seconds=EDIT_SECONDS):
    """{section id: the edited fields} of a few slides, `ends` the deck's conclusion; {} when the call gave nothing to
    use. `tried`: {section id: the slide as its editor left it}, where it is asked to mend that."""
    from . import uzbek_deck
    by_id = {section['id']: section for section in content['sections']}
    wanted, material, most, theirs = [], _material(planned, content), _most(brief), planned.get('theirs') or Theirs('')
    for section_id in ids:
        draft, one = by_id[section_id], slides[section_id]
        section = (tried or by_id)[section_id]
        row = {'id': section_id, 'layout': section.get('layout') or '', 'heading': section.get('heading') or ''}
        if one['fixed']:
            row['heading_fixed'] = True
        if one['given']:
            row['text_fixed'] = True
        if one['practice']:
            row['practice'] = True
        if section_id == ends:
            row['ends_deck'] = True
        if one['holds']:
            row['holds'] = one['holds']
        if section.get('layout') != 'agenda':
            row['words'] = _room(draft, one, most)
        row.update({key: section[key] for key in ('body', 'items', 'columns') if section.get(key)})
        row['notes'] = section.get('notes') or ''
        # A slide that asks was shown what its lesson was to teach, and answered its own questions with it.
        if section_id in material and not one['practice']:
            row.update({key: said for key, said in zip(('planned', 'aloud'), material[section_id]) if said})
        facts = [fact['fact'] + (f" “{fact['own_words']}”" if fact.get('own_words') else '')
                 for fact in (planned.get('facts') or {}).get(section_id, ())]
        if facts:
            row['researched_facts'] = facts
        given = theirs.on(_whole(draft), THEIR_CHARS)
        if given:
            row['source_text'] = given
        if told.get(section_id):
            row['findings'] = told[section_id]
        wanted.append(row)
    user = {'request': data.get('prompt') or '', 'deck': [_outline(section, notes=True) for section in content['sections']],
            'slides': wanted}
    rules, entry = _instructions(EDIT, brief, writes=True), _category(data)[0]
    if uzbek_deck.from_text(data):
        rules += '\n' + OF_THEIRS
    if entry is not None:
        # The editor of a lesson that was not told its rules made its lines twice as long as pupils can read.
        from .categories.prompting import block
        rules += '\n' + OF_ITS_KIND + block(entry)
    if tried:
        rules += '\n' + AGAIN
    answer = _judged(config, f'{_name(job)}-deck-edit{number}', lambda key, by, effort, seconds: _call(
        by, key, 'deck_edit', rules, user, EDIT_SCHEMA, tokens=EDIT_BASE_TOKENS + EDIT_SLIDE_TOKENS * len(ids),
        seconds=seconds, stage=EDIT_STAGE, job=job, deadline=deadline, effort=effort), job, effort, seconds)
    slides_said = (answer or {'slides': []})['slides']
    found = {name: slide for name, slide in ((_named(slide['id'], ids), slide) for slide in slides_said) if name}
    # One slide in answer to one is that slide whatever it is called, but never another slide of the deck.
    if not found and len(slides_said) == len(ids) == 1 and not _named(slides_said[0]['id'], by_id):
        found = {ids[0]: slides_said[0]}
    return found


def _most(brief):
    """The words a slide may be filled to: pupils read less at once than students."""
    return 55 if brief['purpose'] == 'lesson' else ROOM[1]


def _numbers(text):
    """The numbers of a text, 12.5 and 12,5 one."""
    return {number.replace('.', ',') for number in _NUMBER.findall(text)}


def _claims(text):
    """What only the customer, a source or the first draft may bring in, beside a quotation: shares, in figures or in
    words, and articles of laws."""
    from .categories import numbers
    found = {('share', value) for said in _SHARE.findall(text) for value in _numbers(said)}
    found |= {('article', value) for said in _ARTICLE.findall(text) for value in _PLACE.findall(said)}
    found |= {('article', ''.join(match.group(match.lastindex).lower().split())) for match in _NAMED_SO.finditer(text)}
    if _PARTS.search(text):
        found |= {('share', number.value) for number in numbers.found(text, words=True)
                  if number.kind == 'fraction' or number.kind == 'spelled' and _PERCENT.match(text, number.end)}
    return found


class Given:
    """The text a deck's claims may come from, read once: a customer's own may run to 130 000 characters, and every
    sentence of a deck is held to it. `own`: the customer's part of it; `other`: the letters of another language the deck
    has words of (deck_checks.tongue)."""

    def __init__(self, text, own='', other=None):
        self.text, self.claims, self.other = text, _claims(text), other
        self.numbers, self.theirs = _numbers(text), _numbers(own)

    @functools.cached_property
    def held(self):
        return deck_checks.held(self.text)


def _slide_text(section):
    return '\n'.join([section.get('heading') or '', *deck_checks.shown(section)])


def _whole(section):
    return _slide_text(section) + '\n' + (section.get('notes') or '')


def _brought(now, given, subject, beside=''):
    """Whether `now` brings in a share, an article of a law or a quotation that neither `given` nor `beside` has. In a
    deck about a language a sentence in quotation marks is an example, unless somebody is named as having said it."""
    from .categories.facts import sayings
    if subject in ('economics', 'mathematics'):
        # A worked example has its shares; one in a sentence with a year is a claim about the world.
        said = {claim for claim in _claims(now) if claim[0] != 'share'} | _claims(
            '\n'.join(sentence for sentence in deck_checks._sentences(now) if _YEAR.search(sentence)))
    else:
        said = _claims(now)
    brought = {kind for kind, _ in said - given.claims - _claims(beside)}
    if any(said not in given.held and said not in deck_checks.held(beside) for said in map(deck_checks.held, (
            sayings(now) if subject == 'language' else deck_checks.quotations(now, attributed=False)))):
        brought.add('quote')
    return brought


def _refused(was, now, *, known, subject, corrected, beside=''):
    """Why edited words may not stand in for the draft's, as a code; '' when they may.

    `known`: the text its claims may come from (`Given`). `corrected`: whether the slide was faulted for what it tells,
    the only reason for a number of the draft's to go, but from the notes to the slide they are said over (`beside`).
    """
    if deck_checks.foreign(now, known.other):
        # Put into Latin letters letter by letter, half a Cyrillic word is no word at all ("belgilэв").
        return 'script'
    if was.count(BLANK) > now.count(BLANK):
        return 'blanks'
    numbers, others = _numbers(was), _numbers(now)
    if not corrected and len(numbers - others - _numbers(beside)) > max(1, len(numbers) / 3):
        return 'numbers'
    if (numbers - others) & known.theirs and others - numbers - known.numbers:
        # A figure the customer gave is gone and one nobody gave stands there: "1998" became "1996" by an editor's memory.
        return 'theirs'
    return 'claims' if _brought(now, known, subject) else ''


def _over(section):
    """How many words of a slide its layout leaves out when it is drawn, its picture there: the end of a definition of 35
    words was cut off in the middle of its equation (December 2026)."""
    from .slide_fit import measure_deck
    try:
        return measure_deck({'title': '', 'questions': [], 'sections': [section]}, 'uz', photos={section['id']})[0]['words_over']
    except Exception:
        return 0


def _under_term(section):
    """A definition's slide with as many whole sentences of its body as it draws: the last was cut off in its middle."""
    if section.get('layout') != 'definition' or len(str(section.get('body') or '').split()) <= UNDER_TERM:
        return section
    kept = deck_checks._sentences(section['body'])
    while len(kept) > 1 and len(' '.join(kept).split()) > UNDER_TERM:
        kept.pop()
    return {**section, 'body': ' '.join(kept)}


def _new_slide(before, edited, *, fixed, holds=''):
    """The slide with the editor's words in it, notes too, each where its layout draws it (deck_checks.settled): its
    layout, its picture and a fixed headline are the draft's, and a headline that sets a task stays one."""
    said = {**before, 'body': edited['body'].strip(), 'notes': edited['notes'].strip(),
            'items': [{key: item[key].strip() for key in ('label', 'text', 'value')} for item in edited['items']],
            'columns': [column.strip() for column in edited['columns']]}
    task = deck_checks.orders(before.get('heading')) and not deck_checks.orders(edited['heading'])
    if not fixed and not task and edited['heading'].strip():
        said['heading'] = edited['heading'].strip().rstrip('.')[:160]
    layout, lines = before.get('layout'), deck_checks.body_lines(said)
    said = _under_term(said)
    asked = deck_checks.body_lines(before)[-1:]
    if 'question' in holds and asked and asked[0].endswith('?') and lines and '?' not in said['body']:
        # The question a talk opens with is what its conclusion answers: half the editors took it for one left open.
        said['body'] += (' ' if layout in deck_checks.PROSE else '\n') + deck_checks._sentences(asked[0])[-1]
    paragraphs = deck_checks.body_lines(said)
    if layout == 'image_text' and len(paragraphs) > 2:
        # Formulas on lines of their own between two sentences: the layout sets two paragraphs, and refused them all.
        said['body'] = f'{paragraphs[0]}\n' + ' '.join(
            line if _STOP.search(line) or line[-1] in ',;:' else line + '.' for line in paragraphs[1:])
    if layout == 'comparison' and len([column for column in said['columns'] if column]) == 3:
        # Shown the header with a mark over the names of the rows, an editor gave that a word too.
        said['columns'] = [column for column in said['columns'] if column][1:]
    return deck_checks.settled(
        {**said, **{key: value for key, value in layouts.clean_slide_fields(said).items() if key in ('items', 'columns')}})


# The greeting the notes of a talk open with: to somebody, or called out ("Azizov bu tajribani 1970-yilda o‘tkazgan" is none).
_GREETING = re.compile(
    r'\s*((?:assalomu alaykum\b[^.!?]*[.!?]|(?:hurmatli|aziz|qadrli)\s(?:[^.!?]*!|[^.!?]*\b(?:tinglovchi|ustoz|do[‘ʻ’\']st|talaba'
    r'|o[‘ʻ’\']quvchi|mehmon|hamkasb|kursdosh|sinfdosh|yig[‘ʻ’\']ilgan|komissiya|domla|jamoa|hamyurt|ota-ona|bola)[^.!?]*[.!?])))\s*',
    re.IGNORECASE)


# What a category has the notes tell the customer, not the listeners: that a slide is only a draft, or what to fill in.
_TOLD_THEM = re.compile(r"\[(Qoralama|To[‘ʻ’']ldiring)\b[^\]\n]*\]", re.IGNORECASE)


def _still_told(was, now):
    """The slides of `now` with the marks that stood in the notes of `was` ("[Qoralama: …]"): who edits notes as speech
    takes them out, and the customer would hand a draft in as their own."""
    marks = {section['id']: list(_TOLD_THEM.finditer(section.get('notes') or '')) for section in was['sections']}
    sections = []
    for section in now['sections']:
        notes = section.get('notes') or ''
        still = {match.group(1).lower() for match in _TOLD_THEM.finditer(notes)}
        lost = [match.group(0) for match in marks.get(section['id'], ()) if match.group(1).lower() not in still]
        sections.append({**section, 'notes': ' '.join([*lost, notes]).strip()} if lost else section)
    return {**now, 'sections': sections}


def taken(before, edited, *, one=PLAIN, index, total, known, subject, corrected, room, lesson=False):
    """(the slide with what can be used of its edit, the codes of what cannot): a slide and its notes are judged apart.

    `one`: what `reviewed` says of the slide; `room`: the words it was given. What asked its listeners something still
    does, and somebody's words on a slide of their own stay theirs. Tasks and the notes that answer them are one: the notes
    of an edit that was not taken explained sentences that stood nowhere.
    """
    section, codes = before, []
    if one['signed'] or one['given']:
        edited = {**edited, **({'columns': list(before.get('columns') or [])} if one['given'] else {}), 'body': before.get('body') or '', 'items': [
            {key: str(item.get(key) or '') for key in ('label', 'text', 'value')} for item in before.get('items') or []]}
    after = _new_slide(before, edited, fixed=one['fixed'], holds=one['holds'])
    layout = before.get('layout') or layouts.AUTO
    was, now = deck_checks.body_lines(before), deck_checks.body_lines(after)
    old, new = (len(' '.join(deck_checks.shown(slide)).split()) for slide in (before, after))
    # What of the draft was cut off when it was drawn is no length to keep.
    least = _least(before)
    if not new:
        code = 'empty'
    elif (layout in layouts.CATALOGUE and layouts.accepts(layout, before, was, index, total, True)
            and not layouts.accepts(layout, after, now, index, total, True)):
        code = 'layout'
    elif new > max(MOST_WORDS, old) or new > max(OVER * room, room + MISSED, old) or new < least:
        code = 'length'
    elif deck_checks.asks(before) and not deck_checks.asks(after):
        code = 'answered'
    elif one['practice'] and len(_worn(before)) > 1 and _worn(before) - _worn(after):
        code = 'labels'
    elif lesson and layout in ('bullets', 'image_split') and _longest(after) > max(LESSON_LINE, _longest(before)):
        code = 'lines'
    else:
        code = (_refused(_slide_text(before), _slide_text(after), known=known, subject=subject, corrected=corrected)
                or ('cut' if _over(after) > _over(before) else ''))
    if code:
        codes.append(code)
    else:
        section = {**after, 'notes': before.get('notes') or ''}
    notes, said = str(before.get('notes') or ''), (edited['notes'] if code else after['notes']).strip()
    greeting = _GREETING.match(notes)
    if greeting and said and not _GREETING.match(said):
        said = f'{greeting.group(1)} {said}'
    old, new = len(notes.split()), len(said.split())
    if old or new and not one['silent']:
        code = ('empty' if not new else 'length' if new > max(130, 1.5 * old) or new < (min(0.6 * old, 35) if old else 20) else
                _refused(notes, said, known=known, subject=subject, corrected=corrected, beside=_slide_text(section)))
        if code:
            codes.append('notes_' + code)
        else:
            section = {**section, 'notes': said}
    return (before if codes and one['practice'] else section), codes


def _least(section):
    """The fewest words an edit may leave a slide: what of the draft was cut off when it was drawn is no length to keep."""
    return min(0.6 * (len(' '.join(deck_checks.shown(section)).split()) - _over(section)), 45)


def _why(before, after, codes, *, known, room):
    """What the editor of a slide that was not `taken` is told of it, a line for each of its `codes`: `after` is the slide as
    they left it."""
    def words(section):
        return len(' '.join(deck_checks.shown(section)).split())

    def form(section):
        items = len(section.get('items') or ())
        return f'{items} items' if items else f'{len(deck_checks.body_lines(section))} lines, {words(section)} words'

    def told(code, was, now, size, wanted):
        numbers = _numbers(was) - _numbers(now)
        return {
            'empty': 'nothing stands there',
            'length': f'{size} words: {wanted}',
            'layout': f"{form(after)} do not fit its layout ({before.get('layout')}): as many as the draft has ({form(before)})"
                      + (f", each with its {', '.join(filled[:-1])} and {filled[-1]}" if (filled := deck_checks.filled(before))[1:]
                         else ''),
            'answered': 'it asked its listeners something and no longer does: the questions and tasks stay on the slide, their '
                        'answers stand in the notes',
            'labels': 'words that stood before a colon at the head of its lines are gone: '
                      + ', '.join(sorted(f'“{label}”' for label in _worn(before) - _worn(after))),
            'lines': f'a line of {_longest(after)} characters: pupils read at most {LESSON_LINE}',
            'cut': f'its last {_over(after)} words are cut off when it is drawn: say it in fewer',
            'script': 'not Uzbek in Latin letters: ' + ', '.join(f'“{run}”' for run in deck_checks.foreign(now, known.other)[:4]),
            'blanks': f'{BLANK} is gone: it stays wherever the draft has it',
            'numbers': 'numbers nobody found wrong are gone: ' + ', '.join(sorted(numbers)[:6]),
            'theirs': 'a figure the customer gave is gone: ' + ', '.join(sorted(numbers & known.theirs)[:6]),
            'claims': 'a percentage, an article of a law or a quotation stands there that nothing given has: tell it without',
        }[code]
    wanted = f'at most {room}' if words(after) > room else f'at least {round(_least(before)) + 1}, from planned and what you know'
    notes = [str(section.get('notes') or '') for section in (before, after)]
    return ['the notes: ' + told(code.removeprefix('notes_'), *notes, len(notes[1].split()), '45 to 75') if code.startswith('notes_')
            else 'the slide: ' + told(code, _slide_text(before), _slide_text(after), words(after), wanted) for code in codes]


def _worn(section):
    """The words that stand before a colon at the head of a slide's lines."""
    return {deck_checks.held(match.group(1)) for match in map(deck_checks._LABEL.match, deck_checks.body_lines(section)) if match}


def _longest(section):
    return max(map(len, deck_checks.shown(section)), default=0)


# An order to put a text on the slides as it is, over folded text; "Iqlim o‘zgarishi" and "aynan 7-sinf uchun" are none.
_UNCHANGED = re.compile(r"o'zgar(?:tir)?(?:ma(?:ng(?:iz)?|y|sdan|sin)\b|ish(?:lar)?\s*(?:siz|kiritma))|holicha|(?:shu|asl|o'z)\s+holida\b"
                        r"|shundayligicha|aslicha|(?:teg|qisqartir)ma(?:ng(?:iz)?|y|sdan)\b|so'zma-so'z|qanday\s+bo'lsa\s+shunday"
                        r"|без\s+измен|не\s+(?:меня|сокраща)|как\s+есть|дословно|слово\s+в\s+слово"
                        r"|word\s+for\s+word|unchanged|verbatim|as\s+is\b|don'?t\s+change")


def _typed(data):
    """(what a slide may be given in of the customer's own words, what an outline may), as held: their request, and a text
    of theirs, sent beside it or standing in it, only where they ask for that unchanged or say slide by slide what the deck
    holds. A chapter to make a deck from is there to be told, not copied."""
    from . import uzbek_deck
    from .language import normalised
    asked = str(data.get('prompt') or '')
    if _UNCHANGED.search(normalised(_both(asked)).casefold()):
        return (f' {deck_checks.held(_own(data))} ',) * 2
    request = f' {deck_checks.held(_both(asked))} '
    return request if len(asked) <= uzbek_deck.PASTED or uzbek_deck.dictated(data) else ' ', request


def _given(section, typed):
    """Whether most of what a slide shows under its headline stands word for word in what the customer gave (`_typed`): the
    text they asked to have "put on the slides unchanged", or the plan their teacher set, on the outline. Two thirds of
    such lines came back in other words, and an outline with other parts."""
    outline = section.get('layout') == 'agenda'
    lines, own = [deck_checks.held(line) for line in deck_checks.shown(section)], typed[outline]
    if not outline:
        lines = [line for line in lines if len(line.split()) >= SENTENCE]
    words = [len(line.split()) for line in lines]
    theirs = sum(count for line, count in zip(lines, words) if line and f' {line} ' in own)
    return len(lines) > outline and theirs >= 0.6 * sum(words)


def _signed(section, one, data, quotable):
    """What `reviewed` says of a slide (`one`), and of a quotation's whether its words can be traced: `signed` when they
    stand in the customer's text or on a page that prints them, else `unsigned`, how they begin."""
    if section.get('layout') != 'quote':
        return one
    said = deck_checks.held(section.get('body'))
    if one['theirs'] or said in deck_checks.held(quotable) or deck_checks.told_by(section.get('body'), data.get('prompt') or ''):
        return {**one, 'signed': True}
    return {**one, 'unsigned': ' '.join(str(section.get('body') or '').split()[:12])}


def _unsigned(section):
    """A quotation's slide nobody can trace, as one that says the thing itself: a name under words that may not be its
    owner's is the one thing no editor has to be asked about."""
    return {**section, 'layout': 'paragraph', 'items': [], 'body': re.sub('[“”«»"]', '', section.get('body') or '').strip()}


# ---------------------------------------------------------------- the last reading


def _cells(text):
    """The cells of a table's row given as one line; a bar inside a cell ("|x| = 0") has no space on both its sides."""
    return ['' if cell == EMPTY else cell for cell in map(str.strip, f' {text} '.split(CELL))]


def _page(section, fixed=False):
    """A finished slide as its fact check and its proofreader are shown it: each piece of its text by itself, in the order
    it is drawn, so that a sentence they quote is found where it stands; a table's row is one piece, for two of its cells
    may say the same."""
    lines, rows = deck_checks.drawing(section)
    grid = _grid(section)
    pieces = ([CELL.join(grid[0]), *grid[2]] if grid else
              [str(column) for column in section.get('columns') or [] if rows]
              + [str(item[key]).strip() for item, keys in rows for key in keys])
    return {'id': section['id'], **({'heading_fixed': True} if fixed else {}),
            'lines': [line for line in (section.get('heading') or '', *lines, *pieces) if line],
            'notes': section.get('notes') or ''}


def _test(content):
    """{id: a test question} of the deck, as its fact check and its proofreader are shown it: the key kept a wrong figure the
    check had put right on the slide."""
    return {TEST_ID.format(number): {'id': TEST_ID.format(number), 'question': one.get('stem') or '',
                                     'options': list(one.get('options') or []), 'answer': one.get('answer') or '',
                                     'why': one.get('explanation') or ''}
            for number, one in enumerate(content.get('questions') or [], 1)}


def _beside(parts, content):
    """`parts`, the slides each call takes, with every test question in the call of the slide it asks about."""
    told = [set().union(*(deck_checks.stems(_whole(section)) for section in content['sections'] if section['id'] in part))
            for part in parts]
    made = [list(part) for part in parts]
    for name, one in _test(content).items() if parts else ():
        words = deck_checks.stems(' '.join((one['question'], one['answer'], one['why'])))
        # The least laden of two calls that know as much of it.
        best = max(range(len(parts)), key=lambda at: (len(words & told[at]), -len(made[at])))
        made[best].append(name)
    return made


def _facts(config, data, content, brief, ids, theirs, *, number, job, deadline):
    """[{slide, sentence, corrected}]: the sentences of the slides and test questions `ids` that are not true, and what
    each should say; and of the other slides it was shown, where two do not agree and the wrong one is there."""
    from . import research, uzbek_deck
    # Shown the headlines alone, it took the sums of a case laid down two slides earlier for invented ones and struck them
    # from the conclusion that answers it (24 December 2026).
    others = [{key: value for key, value in _page(section).items() if key != 'notes'}
              for section in deck_checks.content_slides(content) if section['id'] not in ids]
    user = {'request': data.get('prompt') or '', **({'deck': others} if others else {}),
            'slides': [_page(section) for section in content['sections'] if section['id'] in ids]}
    tests = [one for name, one in _test(content).items() if name in ids]
    if tests:
        user['test'] = tests
    own = theirs.on('\n'.join(_whole(section) for section in content['sections'] if section['id'] in ids), SOURCE_CHARS)
    if own:
        user['source_text'] = own
    facts = research.for_writer(data)
    if facts:
        user['researched_facts'] = facts
    answer = _judged(config, f'{_name(job)}-deck-facts{number}', lambda key, by, effort, seconds: _call(
        by, key, 'deck_facts', _instructions(FACTS, brief), user, FACTS_SCHEMA,
        tokens=FACTS_BASE_TOKENS + FACTS_SLIDE_TOKENS * len(ids), seconds=seconds, stage=FACTS_STAGE, job=job,
        deadline=deadline, effort=effort), job, FACTS_EFFORT, LAST_SECONDS, uzbek_deck.expert(config))
    given = [fact['fact'] for fact in facts] + _own(data).split('\n')
    # Asked about one slide, whatever it answers is about that one (`_of`).
    seen = ids if len(ids) == 1 else [*ids, *(row['id'] for row in others)]
    return [change for change in _of(answer, seen)[:MOST_CHANGES] if not _borne_out(change, given)]


def _of(answer, ids):
    """The changes of an answer that name one of the slides it was asked about, each with that slide's id; asked about
    one slide it is about that one, and a sentence that does not stand there changes nothing (`mended`)."""
    alone = ids[0] if len(ids) == 1 else None
    named = [{**change, 'slide': _named(change['slide'], ids) or alone} for change in (answer or {'changes': []})['changes']]
    return [change for change in named if change['slide']]


def _borne_out(change, given):
    """Whether what a check calls unsupported stands in `given`, the looked-up facts and the lines of the customer's
    text: asked to think little, it doubted an article of a code it had just been shown (December 2026)."""
    numbers, words = _numbers(change['sentence']), deck_checks.stems(change['sentence'])
    return change['kind'] == 'unsupported' and bool(numbers) and any(
        numbers <= _numbers(text) and len(words & deck_checks.stems(text)) >= 2 for text in given)


def _proof(config, data, content, brief, ids, slides, noted, *, number, job, deadline, titled=None):
    """[{slide, sentence, corrected}]: the sentences of a few slides and test questions a proofreader would not print, and
    what they would. `titled`: the title page (`_titled`), shown with the first of them."""
    from . import language
    user = {'topic': content.get('title') or '', 'slides': [
        *([{'id': titled['id'], 'title_page': True, 'lines': [titled['heading']], 'notes': ''}] if titled else []),
        *({**_page(section, slides[section['id']]['fixed']), **({'noted': noted[section['id']]} if noted.get(section['id']) else {})}
          for section in content['sections'] if section['id'] in ids)]}
    tests = [one for name, one in _test(content).items() if name in ids]
    if tests:
        user['test'] = tests
    entry = _category(data)[0]
    scripted = brief['purpose'] == 'lesson' or entry is not None and bool(entry.raw.get('teaches'))
    rules = '\n'.join([PROOF.replace(CLAIMED, NAMED) if brief['own'] else PROOF, BY_ITS_RULES,
                       language.instructions('uz').strip()] + ([SCRIPT] if scripted else []))
    answer = _judged(config, f'{_name(job)}-deck-proof{number}', lambda key, by, effort, seconds: _call(
        by, key, 'deck_proof', rules, user, PROOF_SCHEMA, tokens=PROOF_BASE_TOKENS + PROOF_SLIDE_TOKENS * len(ids),
        seconds=seconds, stage=PROOF_STAGE, job=job, deadline=deadline, effort=effort), job, PROOF_EFFORT, LAST_SECONDS)
    # On the customer's own slides a headline is what they or their category call it, whatever is made of it here.
    named = {section['id']: str(section.get('heading') or '') for section in content['sections']
             if brief['own'] or slides.get(section['id'], PLAIN)['theirs']}
    return [change for change in _of(answer, [titled['id'], *ids] if titled else ids)
            if deck_checks.held(change['sentence']) != deck_checks.held(named.get(change['slide']))
            or _same_words(change['sentence'], change['corrected'])]


def _same_words(old, new):
    """Whether `new` says `old` in its own words, with other endings at most."""
    return [word[:4] for word in deck_checks.held(new).split()] == [word[:4] for word in deck_checks.held(old).split()]


def _titled(data, content, typed=()):
    """The title page whose headline the model worded, or None: what the customer wrote is theirs, in their request, in the
    field for a title or over the first slide of an outline (`typed`). Nobody read the largest line of a deck again, and one
    in twenty lacked an ending ("… huquqiy keys tahlil")."""
    first, *others = content['sections']
    heading = str(first.get('heading') or '').strip()
    theirs = (_both(data.get('prompt')), _own(data), _both(data['content'].get('title')))
    asked = ''.join(f' {deck_checks.held(text)} ' for text in theirs)
    return (first if others and first['id'] not in typed and len(heading.split()) > 1
            and f' {deck_checks.held(heading)} ' not in asked else None)


def _retitled(content, titled, changes):
    """`content` with the title its proofreader mended, on the title page and in its name: the same words, for all else a
    name may say is its customer's."""
    old = str(titled['heading']).strip()
    new = next((change['corrected'].strip() for change in changes if change['slide'] == titled['id']
                and change['sentence'].strip().rstrip('.') == old.rstrip('.')), '').rstrip('.')
    if not new or not _same_words(old, new):
        return content
    named = {'title': new} if deck_checks.held(content.get('title')) == deck_checks.held(old) else {}
    return {**content, **named, 'sections': [{**titled, 'heading': new}, *content['sections'][1:]]}


def _spots(text, old):
    """Where `old` stands in `text` word for word and whole: 12 does not stand in 12,5 or in 1200."""
    def goes_on(near, far, edge):
        # The number a held correction goes by (`_HELD`) is no part of the text.
        return near in ('\ue000', '\ue001') or near.isalnum() and edge.isalnum() or near in '.,' and near != '' and far.isdigit() and edge.isdigit()
    found, at = [], text.find(old)
    while at >= 0:
        end = at + len(old)
        if not goes_on(text[at - 1:at] if at else '', text[at - 2:at - 1] if at > 1 else '', old[0]) \
                and not goes_on(text[end:end + 1], text[end + 1:end + 2], old[-1]):
            found.append(at)
        at = text.find(old, end)
    return found


def _texts(section):
    """{where: text} of every piece of a slide that is shown or said: a field, or the place of an item's or a column's."""
    rows = deck_checks.drawing(section)[1]
    found = {(field,): section.get(field) for field in ('heading', 'body', 'notes')}
    for position, item in enumerate(section.get('items') or []):
        found.update({('items', position, key): item[key] for one, keys in rows if one is item for key in keys})
    found.update({('columns', position): column for position, column in enumerate(section.get('columns') or [])})
    return {where: str(text) for where, text in found.items() if str(text or '').strip()}


def _put(section, where, text):
    field, *place = where
    if not place:
        return {**section, field: text}
    row = list(section[field])
    row[place[0]] = {**row[place[0]], place[1]: text} if len(place) > 1 else text
    return {**section, field: row}


# What may stand before a line or a sentence and what after it, when it is a whole one.
_LINE_HEAD = re.compile(r'(?:^|\n)[ \t]*(?:[-–—•*][ \t]*|\d{1,2}[.)][ \t]*)?$')
_HEAD = re.compile(_LINE_HEAD.pattern + r'|[.!?…]["”»’)\]]*\s+$')
_LINE_FOOT = re.compile(r'[ \t]*[.!?…:;]?[ \t]*(?=\n|$)')
_FOOT = re.compile(r'["”»)\]]*[.!?…]+["”»)\]]*(?=\s|$)|[ \t]*(?=\n|$)')


def _placed(section, old, new, *, hold, fixed=False, still=(), tied=None, sparing=False):
    """`section` with one sentence of it put right, or None where it does not stand on the slide, could be any of several
    or may not go. `hold` keeps the new words until every correction is in (_HELD); `still`: the fields to leave alone;
    `tied`: None, or what reads a text as it will stand, for a sentence the next one points back to stays; `sparing`: as
    `_struck` has it.

    A whole line, label or cell is meant before a piece of a sentence that reads the same: a date put right in the notes
    that quoted it left the wrong one standing on the slide.
    """
    grid = _grid(section)
    if grid and CELL.strip() in old and 'items' not in still:
        return _rowed(section, grid, _cells(old), _cells(new), hold)
    texts = {where: text for where, text in _texts(section).items() if where[0] not in still}
    if texts.get(('heading',), '').strip() == old.rstrip('.') != '':
        old, new = old.rstrip('.'), new.rstrip('.')
    if fixed:
        texts.pop(('heading',), None)
    if not new:
        return _struck(section, texts, old, tied, sparing)
    spots = [(where, at) for where, text in texts.items() for at in _spots(text, old)]
    if len(old.split()) < SENTENCE:
        spots = [(where, at) for where, at in spots if _LINE_HEAD.search(texts[where][:at])
                 and _LINE_FOOT.match(texts[where], at + len(old))] or spots
        if len(spots) > 1:
            return None
    for where, at in reversed(spots):
        texts[where] = texts[where][:at] + hold(new) + texts[where][at + len(old):]
        section = _put(section, where, texts[where])
    return section if spots else None


# What a sentence opens with that lives off the one before it: "Ular …" came to stand after a sentence on somebody else.
_BACK = re.compile(r'\s*(?:(?:U|Bu|Shu)(?:n(?:ing|i|ga|dan|da|day)|lar(?:ning|ni|ga|dan|da)?)?|Ushbu|Biroq|Ammo|Lekin|Natijada'
                   r'|Aksincha|Demak|Chunki|Masalan|(?:[^\s.!?]+\s+){1,4}esa)\b')


# What only says that the work's papers lack something, over folded text: “Ishda qo‘llangan metodlar haqida maʼlumot berilmagan.”
_LACKING = re.compile(r'\bma‘lumot(?:\w*(?: [\w‘]+){0,3} (?:beril|keltiril|ko‘rsatil)magan|lar(?:im|imiz)?da(?: [\w‘]+){0,3} yo‘q)\b')


def _struck(section, texts, old, tied=None, sparing=False):
    """`section` without a sentence of its body or notes, or None: a piece of one leaves half a sentence standing, a cell or
    a label left empty is a hole, and a question on the slide is there for its listeners. `tied`: nor one the next takes
    up.

    What is not true goes from both. A proofreader (`tied`) strikes what the notes say again of their slide, and it goes
    from the notes alone: a thesis defence lost the first line of its slide with it (25 December 2026). `sparing`: only
    so, for what stands in one place may be said nowhere else (“Ish uch bobdan iborat.”).
    """
    fields = [field for field in (('notes', 'body') if tied else ('body', 'notes')) if _spots(texts.get((field,), ''), old)]
    if sparing and (fields[:1] != ['notes'] or not any(_spots(text, old) for where, text in texts.items() if where != ('notes',))):
        return None
    for field in fields[:1] if tied else fields:
        text = texts[(field,)]
        for at in reversed(_spots(text, old)):
            end = at + len(old)
            foot = re.compile(r'(?=\s|$)').match(text, end) if re.search(r'[.!?…]["”»)\]]*$', old) else _FOOT.match(text, end)
            if (not _HEAD.search(text[:at]) or not foot or field == 'body' and old.endswith('?')
                    or tied and _BACK.match(tied(text[foot.end():]))):
                return None
            # The number it stood under goes with it.
            head = re.sub(r'((?:^|\n)[ \t]*|[.!?…]["”»’)\]]*\s+)\d{1,2}[.)]\s*$', r'\1', text[:at])
            lines = (' '.join(line.split()) for line in (head + text[foot.end():]).split('\n'))
            text = '\n'.join(line for line in lines if line.strip('-–—•* '))
        section = {**section, field: text}
    return section if fields else None


def _rowed(section, grid, old, new, hold):
    """`section` with one row of its table, or its header, put right cell by cell; None where the row is not one of its,
    or a cell would be left empty."""
    header, order, rows = grid
    if len(old) != len(new) or any(was and not now for was, now in zip(old, new)):
        return None
    if old == _cells(CELL.join(header)):
        columns = [column for column in section['columns'] if str(column).strip()]
        names = list(zip(old, new))[1:] if header[0] == EMPTY else list(zip(old, new))
        return {**section, 'columns': [hold(_ended(was, now)) for was, now in names] + columns[len(names):]}
    places = [position for position, row in enumerate(rows) if _cells(row) == old]
    if len(places) != 1:
        return None
    return {**section, 'items': [
        {**item, **{key: hold(_ended(was, now) if was else now) if now else '' for key, was, now in zip(order, old, new)}}
        if position == places[0] else item
        for position, item in enumerate(section['items'])]}


# A sentence put right is held apart until all are, so that no later correction takes it for the draft's: of two cells
# told to change places the second would put the first back.
_HELD = re.compile('\ue000(\\d+)\ue001')


def _filled(section, held):
    def fill(value):
        return _HELD.sub(lambda match: held[int(match.group(1))], value) if isinstance(value, str) else value
    return deck_checks._mapped({'sections': [section]}, fill)['sections'][0]


_STOP = re.compile(r'[.!?…]["”»)\]]*$')


def _ended(old, new):
    """`new` with the end mark of the text it stands for: a headline or a label has no full stop, and a sentence keeps its
    own."""
    if _STOP.search(old) and not _STOP.search(new):
        return new + _STOP.search(old).group(0)[0]
    return new[:-1] if not _STOP.search(old) and new.endswith('.') and not new.endswith('..') else new


# A headline that only names a thing by its owner ("Choyning Yevropaga yo‘li").
_LABEL = re.compile(r'\w{3,}ning\b.*\w(?:i|si|lari)$')


def _unfit(section, old, new, *, known, subject, facts):
    """Whether a corrected sentence may not stand for the one it corrects.

    `facts`: whether it corrects what the sentence says. A proofreader corrects how it is said: the numbers and the words
    quoted stay as they were, and a headline that claims something does not become a label.
    """
    was, now = len(old.split()), len(new.split())
    if re.search(r'\?["”»)]*$', old) and '?' not in new:
        return True  # a question is not put right by its answer, which the slide must not show
    # A fact check that had more to say than the sentence it corrected put a rule, a proof or six answers into it.
    if (deck_checks.foreign(new, known.other) or old.count(BLANK) != new.count(BLANK) or not 0.5 * was - 2 <= now <= 1.35 * was + 4
            or _brought(new, known, subject, old)):
        return True
    # A fact put right stands however it is worded ("Yurak to‘rt kamerali"): the wrong one stood in the largest letters.
    if old.rstrip('.') == str(section.get('heading') or '').strip() and (
            old.startswith(ENDING) and not new.startswith(ENDING)
            or not facts and any(kind(old) and not kind(new) for kind in (deck_checks.claims, deck_checks.orders))
            or _LABEL.search(deck_checks.held(new)) and not _LABEL.search(deck_checks.held(old)) and not deck_checks.claims(new)):
        return True
    return not facts and (_numbers(old) != _numbers(new)
                          or any(quoted not in new for quoted in _QUOTED.findall(old)))


def mended(section, corrections, *, one=PLAIN, index, total, known, subject, own='', limited=False):
    """(`section` with each sentence put right where it stands, how many of each kind were).

    `corrections`: {'facts': [...], 'proof': [...]}, what the fact check and the proofreader answered of this slide; a
    sentence both correct is the fact check's. A sentence goes only while enough is left to show and to say. `one`: what
    `reviewed` says of the slide: nothing of the customer's own is struck, and a sentence of theirs (`own`) stays as they
    wrote it; so do a quotation's words and the name under them. `limited`: a deck of the customer's own facts, where a
    proofreader takes from the notes only what their slide shows too and what tells the listeners nothing was given.
    """
    layout, holding, made = section.get('layout') or layouts.AUTO, [], {kind: 0 for kind in corrections}

    def hold(text):
        # Its end mark stays in sight: the sentence after it was no whole one, and could not be struck.
        end = _STOP.search(text)
        holding.append(text[:end.start()] if end else text)
        return f'\ue000{len(holding) - 1}\ue001' + (end.group() if end else '')

    def standing(text):
        return _HELD.sub(lambda match: holding[int(match.group(1))], text)

    def fits(slide):
        return layout not in layouts.CATALOGUE or layouts.accepts(layout, slide, deck_checks.body_lines(slide), index, total, True)

    def sizes(slide):
        return len(' '.join(deck_checks.shown(slide)).split()), len(str(slide.get('notes') or '').split())
    before, still = section, ('body', 'items') if one['signed'] or layout == 'quote' else ()

    def order(change):
        # What goes goes last, from the end on: of two that go the second may open with "Ular".
        return (0, 0) if change['corrected'].strip() else (1, -_whole(before).rfind(change['sentence'].strip()))
    for kind, changes in corrections.items():
        for change in sorted(changes, key=order):
            old, new = change['sentence'].strip(), change['corrected'].strip()
            theirs = deck_checks.held(old) in own
            typed = theirs and len(old.split()) >= SENTENCE
            # A remark to the customer is no sentence of the talk: put in other words, it stood there twice (`_still_told`).
            if not old or _TOLD_THEM.fullmatch(old) or (one['theirs'] or one['given']) and (not new or theirs) or kind == 'facts' and typed:
                continue
            if new and _unfit(before, old, new, known=known, subject=subject, facts=kind == 'facts'):
                continue
            new = new if CELL.strip() in old else new and _ended(old, new)
            # What is not true goes whatever stands after it.
            then = _placed(section, old, new, hold=hold, fixed=one['fixed'], still=still,
                           **({'tied': standing, 'sparing': typed or limited and not _LACKING.search(deck_checks._fold(old))}
                              if kind == 'proof' else {})) if new != old else None
            if then is None:
                continue
            now, was = _filled(then, holding), _filled(section, holding)
            if fits(was) and not fits(now) or len(new) > len(old) and _over(now) > _over(was):
                continue
            if not new:
                least = (20, 25) if kind == 'facts' else (30, deck_checks.NOTES)
                if any(left < min(floor, had) for left, floor, had in zip(sizes(now), least, sizes(was))):
                    continue
            section, made[kind] = then, made[kind] + 1
    return _filled(section, holding), made


def _lettered(option):
    """(the letter an option of a test stands under, with what follows it; the option itself)."""
    head = re.match(r'\s*\(?[A-Za-z][).]\s+', option)
    return (option[:head.end()], option[head.end():]) if head else ('', option)


def answered(question, corrections, *, known, subject):
    """(a test question with each piece put right, how many of each kind were). The right answer is one of the options: put
    right together with its option, or only marked anew where the corrected one is another of them."""
    question, made = {**question, 'options': list(question.get('options') or [])}, {kind: 0 for kind in corrections}
    for kind, changes in corrections.items():
        for change in changes:
            old, new = change['sentence'].strip(), change['corrected'].strip()
            if not old or not new or _unfit({}, old, new, known=known, subject=subject, facts=kind == 'facts'):
                continue
            new, options, before = _ended(old, new), question['options'], question
            right = str(question.get('answer') or '').strip()
            (_, was), (_, now), (_, said) = map(_lettered, (old, new, right))
            bare = [_lettered(option)[1] for option in options]
            if now in bare:
                if was == said and kind == 'facts':
                    question = {**question, 'answer': options[bare.index(now)] if right in options else now}
            elif was == said or was in bare:
                question = {**question, 'options': [_lettered(option)[0] + now if _lettered(option)[1] == was else option for option in options],
                            'answer': _lettered(right)[0] + now if was == said else question.get('answer')}
            else:
                places = [(key, at) for key in ('stem', 'explanation') for at in _spots(str(question.get(key) or ''), old)]
                if len(places) == 1:
                    key, at = places[0]
                    question = {**question, key: question[key][:at] + new + question[key][at + len(old):]}
            made[kind] += question != before
    return question, made


# ---------------------------------------------------------------- the review


def _known(data, content, brief):
    from . import research
    return Given('\n'.join([_own(data), *(f"{fact['fact']} {fact['quote']}" for fact in research.kept(data)),
                            *(_whole(section) for section in content['sections']),
                            *(' '.join((one['question'], *one['options'], one['answer'], one['why']))
                              for one in _test(content).values())]), _own(data), brief.get('other'))


def _own(data):
    """The customer's own words, the request and what they attached, in the deck's alphabet too: of an order typed in Cyrillic
    nothing was known for theirs, and the supervisor's name it gave for the last slide was taken off it."""
    from .uzbek_deck import source
    return _read('\n'.join(filter(None, (data.get('prompt') or '', source(data)))))


def _both(text):
    """`text`, and after it the same in Latin letters where it has Cyrillic ones."""
    from .scripts import CYRILLIC, to_script
    return f"{text}\n{to_script(text, 'uz')}" if CYRILLIC.search(text) else text


# The whole of what a customer gave is asked for a dozen times in one review.
_read = functools.lru_cache(maxsize=2)(_both)


class Theirs:
    """The text a customer gave to make their deck from, read once for what it says of each slide: it may run to a book's
    chapter, and an editor of one slide needs the page that slide is about."""

    def __init__(self, text):
        self.text, self.pieces = text, []
        for line in filter(None, map(str.strip, text.split('\n'))):
            for said in (deck_checks._sentences(line) if len(line) > PIECE else [line]):
                if self.pieces and len(self.pieces[-1]) + len(said) < PIECE:
                    self.pieces[-1] += '\n' + said
                else:
                    self.pieces.append(said)

    @functools.cached_property
    def words(self):
        return [_about(piece) for piece in self.pieces]

    def on(self, told, most):
        """What it says of `told`, in at most `most` characters and in its own order: all of a short one, else the pieces
        that share most with it, a word or a number counting for less the more pieces have it."""
        if len(self.text) <= most:
            return self.text
        about, common = _about(told), {}
        for words in self.words:
            for word in words & about:
                common[word] = common.get(word, 0) + 1
        score = [sum(1 / common[word] for word in words & about) for words in self.words]
        kept, left = [], most
        for at in sorted(range(len(self.pieces)), key=lambda at: -score[at]):
            if not score[at] or len(self.pieces[at]) > left:
                break
            kept.append(at)
            left -= len(self.pieces[at])
        return '\n…\n'.join(self.pieces[at] for at in sorted(kept))


def _about(text):
    """What a piece of text and a slide have alike when they tell of one thing: words, whichever alphabet they stand in,
    and numbers."""
    text = _both(text)
    return deck_checks.stems(text) | _numbers(text)


def _set(data, content, brief, slides, ends):
    """`content` as an Uzbek deck is set on its slides: each text where its layout draws it, an outline of labels alone, a
    thank-you that only thanks, prose in paragraphs, not one block, a lesson's example sentences each on a line, one
    apostrophe and one kind of quotation marks.

    What a category without a version for Uzbek decks, or one of the customer's own facts, says of its outline and its last
    slide stands, and so does what the customer gave for either: a speaker, a performer, a way to reach them. `ends`
    answers and does not thank.
    """
    from . import uzbek
    own, entry = _own(data), _category(data)[0]
    plain = ((data.get('options') or {}).get('category') is None
             or entry is not None and bool(entry.locale) and not brief['own'])

    def one(section):
        section = deck_checks.settled(section)
        if slides.get(section['id'], PLAIN)['theirs']:
            return section
        if brief['subject'] == 'language':
            section = deck_checks.paired(section)
        if plain:
            section = deck_checks.plain_outline(section, own)
            if section.get('layout') == 'closing' and section['id'] != ends:
                section = deck_checks.plain_closing(
                    section, own, '\n'.join(_whole(other) for other in content['sections'] if other['id'] != section['id']))
        return deck_checks.opened(_under_term(section))
    content = {**content, 'sections': [one(section) for section in content['sections']]}
    return deck_checks.one_quote(uzbek.polish(content)[0], own, straight=brief['subject'] != 'technology')


def _quotable(data):
    """The text a quotation may come from: the customer's, and what a page that was looked up prints as a work's own
    words or in quotation marks."""
    from . import research
    return '\n'.join([_own(data), *(quoted for fact in research.kept(data)
                                    for quoted in [fact.get('words') or '', *_QUOTED.findall(fact['quote'])])])


def review(config, data, content, planned, *, job, deadline=None):
    """`content` with its slides edited, checked and proofread, or as it was written where that could not be done.

    `planned` is what the deck was written from (provider.generate's 'deck_plan'): {'brief', 'scope', 'facts',
    'materials', 'typed'}; None when it had no plan. Never raises, and logs codes and counts only.
    """
    from . import uzbek_deck
    if config.get('mode', 'openai') != 'openai' or config.get('uzbek_review') is False or not uzbek_deck.applies(data):
        return content
    planned = {**(planned or {}), 'theirs': Theirs(uzbek_deck.source(data))}
    brief = strategies.known(planned.get('brief'))
    try:
        brief.update(own=uzbek_deck.customers(data),
                     topic=uzbek_deck.topic({**data, 'content': content}, planned.get('scope')),
                     other=deck_checks.tongue(data.get('prompt'), brief['subject']))
        settled = {**content, 'sections': [deck_checks.settled(section) for section in content['sections']]}
        slides, quotable = reviewed(data, settled, planned.get('typed') or ()), _quotable(data)
        ends, lesson = _ends(data, settled, brief, slides), brief['subject'] == 'language'
        if not lesson:
            slides.update({section['id']: _signed(section, slides[section['id']], data, quotable)
                           for section in settled['sections'] if section['id'] in slides})
        typed = _typed(data)
        slides.update({section['id']: {**slides[section['id']], 'given': _given(section, typed)}
                       for section in settled['sections'] if section['id'] in slides})
        settled = {**settled, 'sections': [_unsigned(section) if slides.get(section['id'], PLAIN)['unsigned'] else section
                                           for section in settled['sections']]}
        if len(slides) == 1 and uzbek_deck.shape(data).telling == 1:
            slides = {name: one if one['theirs'] or one['practice'] else {**one, 'holds': WHOLE} for name, one in slides.items()}
        content = _set(data, settled, brief, slides, ends)
        counting = {'fixed': {name for name, one in slides.items() if one['fixed']}, 'ends': ends,
                    'lesson': brief['purpose'] == 'lesson', 'dated': brief['subject'] == 'history', 'rights': brief['subject'] == 'law',
                    'warnings': deck_checks.LIMITS if brief['purpose'] == 'research' else deck_checks.CAVEATS,
                    'known': quotable, 'taught': lesson, 'other': brief['other'],
                    'spared': {section['id']: _spared(slides[section['id']]) if section['id'] in slides else deck_checks.CODES
                               for section in content['sections']}}
        # The few slides of a deck of the customer's own facts that are not theirs are framed by them: edited beside the rest,
        # a thesis lost from its first slide the law and the share of the economy it stood on.
        for stage in () if not slides else (_finished,) if brief['own'] else (_edited, _finished):
            if deadline is not None and deadline - time.monotonic() < LEFT_SECONDS + 30:
                logger.warning('Job %s: deck review stopped before %s, too little time left', _name(job), stage.__name__)
                break
            content = _still_told(content, _set(data, stage(config, data, content, planned, brief, slides, counting, job=job,
                                                            deadline=deadline), brief, slides, ends))
    except Exception as failure:  # a deck is never lost to its review
        logger.warning('Job %s: deck review failed: %s', _name(job), type(failure).__name__)
    return content


def _edited(config, data, content, planned, brief, slides, counting, *, job, deadline):
    """The draft read as a talk, then each of its slides edited but those of the customer's own facts, which only the
    proofreader sees: told to add nothing, an editor still turned a form left for them to fill in into claims. An edit that
    is not `taken` goes back to its editor once, with why, in what is left of the round's time."""
    from .provider import side_by_side
    ours = [name for name, one in slides.items() if not one['theirs']]
    if not ours:
        return content
    findings = _flow(config, data, content, brief, slides, planned, job=job, deadline=deadline)
    counted = {name: entries for name, entries in deck_checks.read(content, **counting).items() if name in ours}
    told = _marked(findings, counted)
    for name in ours:
        if slides[name]['unsigned']:
            told.setdefault(name, []).insert(0, f"quoted: “{slides[name]['unsigned']} …” was given as somebody's words and "
                                                'nobody can trace it; tell its sense and whose view it is')
    corrected = ({finding['slide'] for finding in findings}
                 | {name for name, entries in counted.items()
                    if any(code in ('repeated', 'copied', 'novel', 'quoted') for code, _ in entries)})
    known, total = _known(data, content, brief), len(content['sections'])
    places = {section['id']: (index, section) for index, section in enumerate(content['sections'])}

    def judged(answer):
        """{section id: (the slide with what can be used of its edit, the codes of what cannot)}"""
        return {name: taken(places[name][1], said, one=slides[name], index=places[name][0], total=total, known=known,
                            subject=brief['subject'], corrected=name in corrected,
                            room=_room(places[name][1], slides[name], _most(brief)), lesson=counting['lesson'])
                for name, said in answer.items()}

    def edit(number, ids):
        started = time.monotonic()
        ask = functools.partial(_edit, config, data, content, brief, slides=slides, planned=planned, ends=counting['ends'],
                                job=job, deadline=deadline)
        answer = ask(ids, told=told, number=number)
        made, why, tried = judged(answer), {}, {}
        for name, (_, codes) in made.items():
            if codes:
                one, before = slides[name], places[name][1]
                tried[name] = _new_slide(before, answer[name], fixed=one['fixed'], holds=one['holds'])
                why[name] = _why(before, tried[name], codes, known=known, room=_room(before, one, _most(brief)))
        if tried:
            again = judged(ask(list(tried), told=why, number=f'{number}b', tried=tried, effort='low',
                               seconds=EDIT_SECONDS - (time.monotonic() - started)))
            # What is on the slide weighs more than its notes, and of two alike the first was thought over.
            made.update({name: min(made[name], then, key=lambda one: (
                sum(not code.startswith('notes_') for code in one[1]), len(one[1]))) for name, then in again.items()})
        return made, len(tried)
    edited, asked = {}, 0
    for made, tried in side_by_side([functools.partial(edit, number, ids) for number, ids in enumerate(batches(ours))], SIDE_CALLS):
        edited.update(made)
        asked += tried
    put_back = {}
    for code in (code for _, codes in edited.values() for code in codes):
        put_back[code] = put_back.get(code, 0) + 1
    sections = [edited.get(section['id'], (section,))[0] for section in content['sections']]
    after = {**content, 'sections': [deck_checks.unsaid(section) if section['id'] in ours else section for section in sections]}
    logger.info('Job %s deck edit: %s findings, %s of %s slides edited, %s of them twice, put back %s, counted %s -> %s',
                _name(job), len(findings), len(edited), len(ours), asked, put_back, deck_checks.summary(content, **counting),
                deck_checks.summary(after, **counting))
    return after


# What of the count a single sentence can put right: shown to the proofreader beside its slide. How sentences in a row end
# is none of it (BY_ITS_RULES).
_SENTENCES = ('restated', 'labels', 'tail', 'stock', 'hedged', 'given', 'caveat', 'advice', 'echoed', 'announced', 'directed',
              'script')


def _finished(config, data, content, planned, brief, slides, counting, *, job, deadline):
    """The edited deck with what its fact check and its proofreader corrected, both asked about the same text at once;
    where they differ on a sentence, the facts are put right. The customer's own facts are theirs to know."""
    from . import uzbek_deck
    from .provider import side_by_side
    noted = {name: [said for code, said in entries if code in _SENTENCES or said.startswith(deck_checks.IN_NOTES)]
             for name, entries in deck_checks.read(content, **counting).items() if name in slides}
    titled = _titled(data, content, planned.get('typed') or ())
    ids, ours = list(slides), [name for name, one in slides.items() if not one['theirs']]
    expert = uzbek_deck.expert(config)['model'] != config['model']
    checked = _beside(([ours] if expert else batches(ours, FACTS_SLIDES)) if ours else [], content)
    answers = side_by_side(
        [functools.partial(_facts, config, data, content, brief, part, planned['theirs'], number=number, job=job, deadline=deadline)
         for number, part in enumerate(checked)]
        + [functools.partial(_proof, config, data, content, brief, part, slides, noted, number=number, job=job, deadline=deadline,
                             titled=None if number else titled)
           for number, part in enumerate(_beside(batches(ids), content))], SIDE_CALLS + len(checked))
    found = {kind: [change for part in parts for change in part]
             for kind, parts in (('facts', answers[:len(checked)]), ('proof', answers[len(checked):]))}
    known, own = _known(data, content, brief), deck_checks.held(_own(data))
    total, made = len(content['sections']), {kind: 0 for kind in found}

    def of(name):
        # The title page is mended by its own rule (`_retitled`), its deck's name with it; what a fact check says of a slide
        # it was not asked about never touches one of the customer's.
        if titled and name == titled['id']:
            return {kind: [] for kind in found}
        return {kind: [change for change in changes if change['slide'] == name]
                if kind == 'proof' or not slides.get(name, PLAIN)['theirs'] else [] for kind, changes in found.items()}

    def counted(count):
        made.update({kind: made[kind] + count[kind] for kind in made})
    sections, questions = [], []
    for index, section in enumerate(content['sections']):
        section, count = mended(section, of(section['id']), one=slides.get(section['id'], PLAIN), index=index, total=total,
                                known=known, subject=brief['subject'], own=own, limited=brief['own'])
        sections.append(section)
        counted(count)
    for name, question in zip(_test(content), content.get('questions') or []):
        question, count = answered(question, of(name), known=known, subject=brief['subject'])
        questions.append(question)
        counted(count)
    after = {**content, 'sections': sections, **({'questions': questions} if questions else {})}
    if titled:
        after = _retitled(after, titled, found['proof'])
    logger.info('Job %s deck proof: %s of %s facts and %s of %s sentences put right, counted -> %s', _name(job),
                made['facts'], len(found['facts']), made['proof'], len(found['proof']), deck_checks.summary(after, **counting))
    return after
