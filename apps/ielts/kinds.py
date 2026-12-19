"""The kinds of practice item the bank holds, and the shape each one's content takes.

Each kind's content is the JSON the generator asks the model for (strict
JSON schema), so the schema here is also the contract the validator and the
renderer read. Every object lists all its fields and nothing else, as strict
structured output requires; "none" is an empty string, list or 0.

Skills group kinds the way the library shows them: Reading, Writing, Speaking,
Vocabulary. Listening comes with recorded audio in Phase 3.
"""

READING = 'reading_set'
TASK2 = 'writing_t2'
CHART = 'writing_t1_chart'
LETTER = 'writing_t1_letter'
PART1 = 'speaking_topic'
CUE_CARD = 'cue_card'
VOCABULARY = 'vocab_list'
KINDS = (READING, TASK2, CHART, LETTER, PART1, CUE_CARD, VOCABULARY)

SKILLS = {'reading': (READING,), 'writing': (TASK2, CHART, LETTER), 'speaking': (PART1, CUE_CARD),
          'vocabulary': (VOCABULARY,)}
SKILL_OF = {kind: skill for skill, kinds in SKILLS.items() for kind in kinds}

ACADEMIC, GENERAL, BOTH = 'academic', 'general', 'both'
MODULES = (ACADEMIC, GENERAL, BOTH)
# Which modules an item of a kind may be made for: a chart is Academic Task 1,
# a letter General Training Task 1; a reading passage differs by module; the
# rest serve both.
KIND_MODULES = {READING: (ACADEMIC, GENERAL), TASK2: (BOTH,), CHART: (ACADEMIC,), LETTER: (GENERAL,),
                PART1: (BOTH,), CUE_CARD: (BOTH,), VOCABULARY: (BOTH,)}

# Kinds whose answers have a second sheet: the answer key or the model answers.
WITH_KEY = (READING, TASK2, CHART, LETTER, PART1, CUE_CARD)

# Reading question types, as the test names them.
TFNG, YNNG, HEADINGS, MCQ = 'tfng', 'ynng', 'headings', 'mcq'
SENTENCE, SUMMARY, MATCHING, SHORT = 'sentence_completion', 'summary_completion', 'matching_information', 'short_answer'
QUESTION_TYPES = (TFNG, YNNG, HEADINGS, MCQ, SENTENCE, SUMMARY, MATCHING, SHORT)
# Types answered with words the reader writes (from the passage, or from the
# group's box of options when it has one), and so held to the word limit.
WRITTEN = (SENTENCE, SUMMARY, SHORT)

ESSAY_TYPES = ('opinion', 'discussion', 'advantages_disadvantages', 'problem_solution', 'two_part')
TONES = ('formal', 'semi_formal', 'informal')
CHART_TYPES = ('bar', 'line', 'pie', 'table')

STR = {'type': 'string'}
INT = {'type': 'integer'}
NUM = {'type': 'number'}


def obj(**properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


def arr(item):
    return {'type': 'array', 'items': item}


def enum(values):
    return {'type': 'string', 'enum': list(values)}


OPTION = obj(label=STR, text=STR)
NOTE = obj(point=STR, why=STR)
PHRASE = obj(phrase=STR, meaning=STR)

SCHEMAS = {
    READING: obj(
        title=STR, topic=STR,
        passage=obj(title=STR, paragraphs=arr(obj(label=STR, text=STR))),
        groups=arr(obj(
            type=enum(QUESTION_TYPES), instructions=STR, word_limit=INT, options=arr(OPTION),
            questions=arr(obj(number=INT, text=STR, options=arr(OPTION), answer=STR, accepted=arr(STR),
                              explanation=STR, evidence=STR))))),
    TASK2: obj(title=STR, topic=STR, essay_type=enum(ESSAY_TYPES), question=STR, planning_tips=arr(STR),
               model_answer=arr(STR), notes=arr(NOTE), vocabulary=arr(PHRASE)),
    CHART: obj(title=STR, topic=STR, question=STR,
               chart=obj(type=enum(CHART_TYPES), title=STR, unit=STR, categories=arr(STR),
                         series=arr(obj(name=STR, values=arr(NUM)))),
               model_answer=arr(STR), notes=arr(NOTE), vocabulary=arr(PHRASE)),
    LETTER: obj(title=STR, topic=STR, tone=enum(TONES), situation=STR, bullets=arr(STR),
                model_answer=arr(STR), notes=arr(NOTE), vocabulary=arr(PHRASE)),
    PART1: obj(title=STR, topic=STR, questions=arr(obj(text=STR, sample_answer=STR, phrases=arr(STR)))),
    CUE_CARD: obj(title=STR, topic=STR, card=obj(prompt=STR, points=arr(STR), closing=STR), sample_answer=STR,
                  part3=arr(obj(text=STR, sample_answer=STR))),
    VOCABULARY: obj(title=STR, topic=STR, words=arr(obj(word=STR, part_of_speech=STR, definition=STR, example=STR,
                                                        collocations=arr(STR), uz=STR, ru=STR))),
}

# What the solver answers: the reading questions alone, without the key.
SOLVER_SCHEMA = obj(answers=arr(obj(number=INT, answer=STR, also=arr(STR))))
# What the marker adds to a reading set's written answers: other forms a fair examiner accepts.
ACCEPTED_SCHEMA = obj(answers=arr(obj(number=INT, accepted=arr(STR), same_thing=arr(STR))))
# What the chart checker finds: the model answer's statements the chart's data does not support.
CHART_FACTS_SCHEMA = obj(errors=arr(obj(quote=STR, why=STR)))

# Staff-facing names (Admin is English-first; operations/i18n.py has the three languages).
LABELS = {READING: 'Reading set', TASK2: 'Writing Task 2', CHART: 'Writing Task 1 · chart',
          LETTER: 'Writing Task 1 · letter', PART1: 'Speaking Part 1', CUE_CARD: 'Speaking Part 2 + 3',
          VOCABULARY: 'Vocabulary list'}
