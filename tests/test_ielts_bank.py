"""The IELTS practice bank (apps/ielts): checks, generation, publishing, files and who sees it."""
import copy
import io
from decimal import Decimal

import pdfplumber
import pytest
from django.contrib.auth import get_user_model

from apps.core import storage
from apps.core.models import Account
from apps.ielts import access, bank, generate, model_call, render, validate
from apps.ielts.kinds import (ACCEPTED_SCHEMA, CHART, CUE_CARD, KINDS, LETTER, PART1, READING, SCHEMAS, SOLVER_SCHEMA,
                              TASK2, VOCABULARY)
from apps.ielts.models import IeltsItem
from operations.models import AuditLog

pytestmark = pytest.mark.django_db

FILLER = ('Urban agriculture has drawn attention from planners, residents and researchers who study how '
          'growing cities manage to feed themselves.')
KEYS = {
    'A': 'Rooftop farms first appeared in Tokyo in the late 1990s.',
    'B': 'Most rooftop farms rely on hydroponic systems rather than soil.',
    'C': 'Critics argue that the farms use more energy than traditional fields.',
    'D': 'The largest farm in Montreal produces two tonnes of vegetables each week.',
    'E': 'Local schools often visit the farms to learn about nutrition.',
    'F': 'Investors remain cautious because profits are still uncertain.',
}


def text_of(count, word='steady'):
    """`count` words of plain text."""
    return ' '.join(['Cities'] + [word] * (count - 2) + ['grow.'])


def question(number, text, answer, evidence='', options=(), accepted=()):
    return {'number': number, 'text': text, 'options': list(options), 'answer': answer, 'accepted': list(accepted),
            'explanation': 'The passage says so directly.', 'evidence': evidence}


def reading():
    paragraphs = [{'label': label, 'text': ' '.join([key] + [FILLER] * 7)} for label, key in KEYS.items()]
    tfng = {'type': 'tfng', 'word_limit': 0, 'options': [],
            'instructions': 'Do the following statements agree with the information given in the passage?',
            'questions': [question(1, 'Rooftop farms began in Tokyo.', 'TRUE', KEYS['A']),
                          question(2, 'Most rooftop farms use soil.', 'FALSE', KEYS['B']),
                          question(3, 'Rooftop farms are popular in Brazil.', 'NOT GIVEN'),
                          question(4, 'Some people say the farms use a lot of energy.', 'TRUE', KEYS['C']),
                          question(5, 'Investors are confident about profits.', 'FALSE', KEYS['F'])]}
    headings = {'type': 'headings', 'word_limit': 0,
                'instructions': 'Choose the correct heading for each paragraph from the list of headings below.',
                'options': [{'label': label, 'text': text} for label, text in (
                    ('i', 'Where it started'), ('ii', 'Growing without earth'), ('iii', 'An energy question'),
                    ('iv', 'Weekly harvests'), ('v', 'A political battle'), ('vi', 'Prices in shops'))],
                'questions': [question(6, 'Paragraph A', 'i', KEYS['A']), question(7, 'Paragraph B', 'ii', KEYS['B']),
                              question(8, 'Paragraph C', 'iii', KEYS['C']), question(9, 'Paragraph D', 'iv', KEYS['D'])]}
    completion = {'type': 'sentence_completion', 'word_limit': 2, 'options': [],
                  'instructions': 'Complete the sentences. Choose NO MORE THAN TWO WORDS from the passage for each answer.',
                  'questions': [question(10, 'Most farms use ______ systems.', 'hydroponic', KEYS['B']),
                                question(11, 'The Montreal farm produces two ______ a week.', 'tonnes', KEYS['D']),
                                question(12, 'Schools visit to learn about ______.', 'nutrition', KEYS['E']),
                                question(13, 'Profits are still ______.', 'uncertain', KEYS['F'])]}
    return {'title': 'Farms on the roof', 'topic': 'urban farming',
            'passage': {'title': 'Farms on the roof', 'paragraphs': paragraphs}, 'groups': [tfng, headings, completion]}


def writing_extras():
    return {'notes': [{'point': f'Point {n}', 'why': 'It is clear.'} for n in range(3)],
            'vocabulary': [{'phrase': f'phrase {n}', 'meaning': 'a meaning'} for n in range(8)]}


def task2():
    return {'title': 'Cars in city centres', 'topic': 'transport', 'essay_type': 'opinion',
            'question': 'Some people believe cities should ban private cars from their centres. To what extent do '
                        'you agree or disagree?',
            'planning_tips': ['Decide your position.', 'Plan two reasons.', 'Give an example for each.'],
            'model_answer': [text_of(60), text_of(80), text_of(80), text_of(70)], **writing_extras()}


def chart():
    return {'title': 'Travel to work', 'topic': 'transport',
            'question': 'The chart below shows how people travelled to work. Summarise the information by selecting '
                        'and reporting the main features, and make comparisons where relevant.',
            'chart': {'type': 'bar', 'title': 'Travel to work in Leeds, 2000–2015', 'unit': '%',
                      'categories': ['2000', '2005', '2010', '2015'],
                      'series': [{'name': 'Car', 'values': [40, 35, 30, 25]},
                                 {'name': 'Bicycle', 'values': [10, 15, 20, 30]}]},
            'model_answer': [text_of(30), 'Overall, ' + text_of(30), 'Cars fell from 40 to 25. ' + text_of(60),
                             'Bicycles rose from 10 to 30 in 2015. ' + text_of(60)], **writing_extras()}


def letter():
    return {'title': 'A broken heater', 'topic': 'housing', 'tone': 'formal',
            'situation': 'The heater in your flat has stopped working. Write to the letting agent.',
            'bullets': ['describe the problem', 'say how it affects you', 'say what you want them to do'],
            'model_answer': ['Dear Sir or Madam,', text_of(60), text_of(60), text_of(55), 'Yours faithfully, Ali'],
            **writing_extras()}


def part1():
    return {'title': 'Hometown', 'topic': 'hometown',
            'questions': [{'text': f'Question {n} about your hometown?', 'sample_answer': text_of(40),
                           'phrases': ['to be honest', 'I would say']} for n in range(5)]}


def cue_card():
    return {'title': 'A park', 'topic': 'places',
            'card': {'prompt': 'Describe a park you enjoy visiting.',
                     'points': ['where it is', 'how often you go', 'what you do there'],
                     'closing': 'and explain why you like it.'},
            'sample_answer': text_of(230),
            'part3': [{'text': f'Why do cities need parks, part {n}?', 'sample_answer': text_of(70)} for n in range(4)]}


def vocabulary():
    words = [f'sustain{n}' for n in range(30)]
    return {'title': 'Environment words', 'topic': 'environment',
            'words': [{'word': word, 'part_of_speech': 'noun', 'definition': 'a meaning',
                       'example': f'The {word} matters.', 'collocations': ['a', 'b'],
                       'uz': "barqarorlik, o'zgarish", 'ru': 'устойчивость'} for word in words]}


CONTENT = {READING: reading, TASK2: task2, CHART: chart, LETTER: letter, PART1: part1, CUE_CARD: cue_card,
           VOCABULARY: vocabulary}
MODULE = {READING: 'academic', TASK2: 'both', CHART: 'academic', LETTER: 'general', PART1: 'both', CUE_CARD: 'both',
          VOCABULARY: 'both'}


def item_of(kind, status='review', content=None):
    content = validate.clean(kind, content or CONTENT[kind]())
    return IeltsItem.objects.create(slug=f'{kind}-test-{IeltsItem.objects.count()}', kind=kind, module=MODULE[kind],
                                    band_low=Decimal('6'), band_high=Decimal('7'), topic=content['topic'],
                                    title=content['title'], content=content, status=status,
                                    checks=validate.check(kind, content))


def staff(name='reviewer'):
    return get_user_model().objects.create_user(username=name, password='long-staff-password', is_staff=True)


# ---------------------------------------------------------------- checks


@pytest.mark.parametrize('kind', KINDS)
def test_a_well_made_item_of_every_kind_passes_the_checks(kind):
    content = validate.clean(kind, CONTENT[kind]())
    found = validate.check(kind, content)
    assert found['problems'] == []


@pytest.mark.parametrize('kind', KINDS)
def test_every_fixture_matches_its_strict_schema(kind):
    from apps.studio.provider import _validate
    _validate(CONTENT[kind](), SCHEMAS[kind])


def test_reading_answers_must_be_held_by_the_passage():
    content = reading()
    content['groups'][0]['questions'][0]['evidence'] = 'Rooftop farms were invented in Paris.'
    content['groups'][2]['questions'][0]['answer'] = 'aeroponic'
    content['groups'][2]['questions'][1]['answer'] = 'two whole tonnes'
    content['groups'][1]['questions'][0]['answer'] = 'ix'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Q1: the evidence is not words of the passage.' in problems
    assert 'Q10: the answer is not words of the passage.' in problems
    assert 'Q11: "two whole tonnes" is over the 2-word limit.' in problems
    assert 'Q6: the answer is not one of the headings.' in problems
    # A completion question without a gap is a direct question under "Complete the sentences".
    content = reading()
    content['groups'][2]['questions'][0]['text'] = 'What kind of systems do most farms use?'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Q10: a completion question is a sentence with a gap (______).' in problems
    assert not any(line.startswith('Q11: a completion') for line in problems)
    # A direct question with a gap after it is still not a sentence to complete.
    content['groups'][2]['questions'][0]['text'] = 'What kind of systems do most farms use? ______'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Q10: a completion question is a sentence with a gap (______).' in problems


def test_reading_numbering_counts_and_answer_words_are_checked():
    content = reading()
    content['groups'][0]['questions'][2]['number'] = 9
    content['groups'][0]['questions'][1]['answer'] = 'Maybe'
    content['passage']['paragraphs'][1]['label'] = 'C'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Questions must be numbered 1, 2, 3… in order.' in problems
    assert any(line.startswith('Q2: answer must be one of TRUE') for line in problems)
    assert 'Paragraphs must be labelled A, B, C… in order.' in problems


def test_a_statement_about_the_passage_itself_is_a_problem():
    content = reading()
    # About the text and NOT GIVEN: the guide never giving it makes the statement FALSE, so the key is wrong.
    content['groups'][0]['questions'][2]['text'] = 'The guidance specifies how many years to keep payslips.'
    # About a named document but TRUE: answerable, only worth a look.
    content['groups'][0]['questions'][0]['text'] = 'The guide says rooftop farms began in Tokyo.'
    # About the passage or its writer: never a fact about the subject, whatever the key.
    content['groups'][0]['questions'][1]['text'] = 'The passage identifies the soil most rooftop farms use.'
    content['groups'][0]['questions'][4]['text'] = 'The writer recommends investing in rooftop farms.'
    found = validate.check(READING, validate.clean(READING, content))
    about = 'the statement is about the passage itself; it must be about the subject.'
    assert {f'Q3: {about}', f'Q2: {about}', f'Q5: {about}'} <= set(found['problems'])
    assert f'Q1: {about}' in found['warnings'] and f'Q1: {about}' not in found['problems']
    # Something the passage describes or makes up, wherever it sits in the statement.
    for text in ('The team described in the guide meets weekly.', 'The example trial lasted three weeks.',
                 "Workers in the passage's example share desks."):
        content = reading()
        content['groups'][0]['questions'][0]['text'] = text
        assert f'Q1: {about}' in validate.check(READING, validate.clean(READING, content))['problems'], text


def test_a_marker_adds_only_shorter_forms_of_the_key():
    content = reading()
    content['groups'][2]['questions'][0].update(text='Rooftop farms mostly rely on ______ systems.',
                                                answer='hydroponic systems')
    content = validate.clean(READING, content)
    request = validate.accepted_request(content)
    assert '10. Rooftop farms mostly rely on ______ systems.  (word limit: 2)' in request
    assert 'Key: hydroponic systems' in request and 'Rooftop farms began in Tokyo.' not in request
    found = {'answers': [
        # Kept: the key with a word left out. Dropped: words of the question itself ("systems"), other words of
        # the passage ("soil"), a form the passage never writes ("hydroponic system"), the key again.
        {'number': 10, 'accepted': ['hydroponic', 'systems', 'soil', 'hydroponic system', 'Hydroponic Systems']},
        # Never other words of the passage, however near the key.
        {'number': 12, 'accepted': ['farms', 'schools']},
        # Only written answers take forms.
        {'number': 3, 'accepted': ['TRUE']},
    ]}
    added = validate.add_accepted(content, found)
    assert added == [(10, 'hydroponic')]
    completion = content['groups'][2]['questions']
    assert completion[0]['accepted'] == ['hydroponic'] and completion[2]['accepted'] == []
    assert content['groups'][0]['questions'][2]['accepted'] == []
    assert validate.accepted_note(added) == 'Accepted forms added by the marker: Q10 "hydroponic".'
    # Plural and singular compare equal: "kit" is a shorter form of "spill kits".
    assert validate._shorter('kit', 'marked spill kits') and not validate._shorter('marked kits', 'marked spill kits')


def test_an_accepted_form_reads_correctly_in_its_gap():
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Each hydroponic system is checked daily.'
    content['groups'][2]['questions'][0].update(text='Rooftop farms mostly rely on ______ rather than soil.',
                                                answer='hydroponic systems')
    content = validate.clean(READING, content)
    # The key is plural, so a form ending on its last word stays plural.
    found = {'answers': [{'number': 10, 'accepted': ['hydroponic system', 'systems']}]}
    assert validate.add_accepted(content, found) == [(10, 'systems')]
    # A shorter form the passage also uses for something else names nothing in particular.
    content = reading()
    content['passage']['paragraphs'][4]['text'] += (' Visitors wait in the staff area, never in patient areas.'
                                                    ' Keys go in a wooden box; the box is by the door.')
    content['groups'][2]['questions'][2].update(text='Where do visitors wait?', answer='staff area')
    content['groups'][2]['questions'][3].update(text='Where do keys go?', answer='wooden box')
    content = validate.clean(READING, content)
    # "area" names the patient areas too; "staff" leaves out what the key names; "the box" is the key's own box.
    found = {'answers': [{'number': 12, 'accepted': ['area', 'staff']}, {'number': 13, 'accepted': ['box', 'wooden']}]}
    assert validate.add_accepted(content, found) == [(13, 'box')]


def test_a_question_that_names_the_key_s_noun_accepts_the_key_without_it():
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Clocks kept Greenwich time; Greenwich lies in London.'
    content['groups'][2]['questions'][0].update(text='Which time standard were the clocks set to?', answer='Greenwich time')
    content['groups'][2]['questions'][1].update(text='Where do visitors wait?', answer='staff area')
    content = validate.clean(READING, content)
    # Even with no marker answer, and though "Greenwich" alone comes more often than the key.
    assert validate.add_accepted(content, {'answers': []}) == [(10, 'Greenwich')]
    assert validate.named_in_question({'text': 'Clocks there kept ______ time.', 'answer': 'Greenwich time'}) == ['Greenwich']
    # A noun the question mentions elsewhere is not what it asks for: "dried" is no answer here.
    assert validate.named_in_question({'text': 'What is shelved near the pasta sauce?', 'answer': 'dried pasta'}) == []
    assert validate.named_in_question({'text': 'What number do members use?', 'answer': 'card number'}) == ['card']


def test_another_passage_name_for_the_same_thing_is_accepted():
    content = reading()
    content['passage']['paragraphs'][1]['text'] += (' Birds near the middle stay warm; the centre is the warmest '
                                                    'place, and a tent stands at the edge.')
    content['groups'][2]['questions'][0].update(text='Birds move towards the warm ______.', answer='centre')
    content = validate.clean(READING, content)
    found = {'answers': [{'number': 10, 'accepted': [], 'same_thing': [
        'middle', 'edge',  # a passage word, kept; the guards cannot tell a wrong one, so Admin shows it
        'middle place', 'warm', 'centre place', 'igloo', 'hydroponic']}]}
    # Not passage words ("middle place", "igloo"), words of the question ("warm"), forms of the key ("centre
    # place"), another question's key ("hydroponic" is Q11's).
    content['groups'][2]['questions'][1]['answer'] = 'hydroponic'
    assert validate.add_accepted(content, found) == [(10, 'middle'), (10, 'edge')]
    content = reading()
    content['groups'][2]['questions'][0].update(text='Pick up an ______ form.', answer='application')
    content['passage']['paragraphs'][1]['text'] += ' Use the registration form.'
    content = validate.clean(READING, content)
    assert validate.add_accepted(content, {'answers': [{'number': 10, 'accepted': [], 'same_thing': ['registration']}]}) == []
    # Where the question asks for a name, another description of the thing is no answer.
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Rings join into a longer record, often called a chronology.'
    content['groups'][2]['questions'][0].update(text='The joined record is often called a ______.', answer='chronology')
    content = validate.clean(READING, content)
    assert validate.add_accepted(content, {'answers': [{'number': 10, 'accepted': [], 'same_thing': ['record']}]}) == []


def test_the_key_s_noun_is_accepted_without_its_describing_words():
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Ask the reception staff; the staff keep a list of required materials.'
    content['groups'][2]['questions'][0].update(text='Who can patients ask?', answer='reception staff')
    content['groups'][2]['questions'][1].update(text='What kind of materials are listed?', answer='required materials')
    content = validate.clean(READING, content)
    # Whatever the marker answers. Where the question asks what kind of thing, the describing word is the
    # answer, never the noun alone.
    assert validate.add_accepted(content, {'answers': []}) == [(10, 'staff'), (11, 'required')]
    assert validate.head_forms({'text': 'Where?', 'answer': 'east car park'}) == ['car park']
    # "adequate reserves" is the key's own thing; "patient areas" (above) is another kind.
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Animals store fat reserves; without adequate reserves they wake.'
    content['groups'][2]['questions'][0].update(text='Animals build up ______ before winter.', answer='fat reserves')
    assert validate.add_accepted(validate.clean(READING, content), {'answers': []})[:1] == [(10, 'reserves')]
    for key in ("three months' service", 'once each week', 'during the night', '15 minutes'):
        assert validate.head_forms({'text': 'When?', 'answer': key}) == []
    assert validate.named_in_question({'text': 'Staff wear ______ over their shoes.', 'answer': 'safety shoes'}) == []
    # "an ______" takes a vowel sound, "a ______" a consonant sound.
    assert validate.article_fits('choose an ______ that serves', 'alternative')
    assert not validate.article_fits('choose an ______ that serves', 'response')
    assert validate.article_fits('a ______ card', 'university') and validate.article_fits('an ______ wait', 'hour')
    assert validate.article_fits('Profits are still ______.', 'response')
    content = reading()
    content['groups'][2]['questions'][3].update(text='Investors see an ______ future.', accepted=['doubtful'])
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Q13: "doubtful" does not fit the "a" or "an" before the gap.' in problems
    assert not any(line.startswith('Q13: "uncertain"') for line in problems)


def test_multiple_choice_answers_are_spread_over_the_letters():
    content = reading()
    options = [{'label': label, 'text': text} for label, text in (('A', 'Tokyo'), ('B', 'Paris'), ('C', 'Lima'))]
    content['groups'].append({'type': 'mcq', 'word_limit': 0, 'options': [],
                              'instructions': 'Choose the correct letter, A, B or C.',
                              'questions': [question(n, f'Question {n} about where farms began?', 'A', KEYS['A'],
                                                     options=options) for n in (14, 15, 16)]})
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Questions 14–16: every answer is the same letter.' in problems
    content['groups'][3]['questions'][1]['answer'] = 'B'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert not any('same letter' in line for line in problems)


def test_a_question_that_gives_away_another_answer_is_a_problem():
    content = reading()
    content['groups'][0]['questions'][1]['text'] = 'Most rooftop farms use hydroponic systems.'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Q2 gives away the answer to Q10: "hydroponic".' in problems
    # A one-word key printed with its gap's neighbour ("service history" for "service ______") gives it away,
    # whatever sentence the other question is about.
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Keep the service history.'
    content['groups'][2]['questions'][0].update(text='Keep the vehicle\'s service ______.', answer='history',
                                                evidence='Keep the service history.')
    content['groups'][0]['questions'][0]['text'] = 'A full service history proves rooftop farms began in Tokyo.'
    assert 'Q1 gives away the answer to Q10: "history".' in validate.check(
        READING, validate.clean(READING, content))['problems']
    assert validate._stems('prices boxes kits policies glass') == ['price', 'box', 'kit', 'policy', 'glass']
    # Singular or plural alike.
    content = reading()
    content['groups'][0]['questions'][1]['text'] = 'Most rooftop farms use hydroponics.'
    content['groups'][2]['questions'][0].update(text='Most farms use ______.', answer='hydroponic')
    assert 'Q2 gives away the answer to Q10: "hydroponic".' in validate.check(
        READING, validate.clean(READING, content))['problems']
    # A form the marker added counts like the key.
    content = reading()
    content['groups'][2]['questions'][0].update(answer='hydroponic systems', accepted=['systems'])
    content['groups'][0]['questions'][1]['text'] = 'Most rooftop farms use soil systems.'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Q2 gives away the answer to Q10: "systems".' in problems
    # About another sentence, a one-word key is only worth a look.
    content = reading()
    content['groups'][0]['questions'][0].update(text='Hydroponic farms began in Tokyo.')
    found = validate.check(READING, validate.clean(READING, content))
    assert 'Q1 gives away the answer to Q10: "hydroponic".' in found['warnings']
    assert not any(line.startswith('Q1 gives away') for line in found['problems'])
    # A heading holding a written key gives it away too (one word: worth a look; more: a problem), and two
    # questions never share one answer.
    content = reading()
    content['groups'][1]['options'][-1]['text'] = 'Why hydroponic growing spread'
    content['groups'][2]['questions'][1]['answer'] = 'hydroponic'
    found = validate.check(READING, validate.clean(READING, content))
    label = content['groups'][1]['options'][-1]['label']
    assert f'Heading {label} gives away the answer to Q10: "hydroponic".' in found['warnings']
    assert any(line.startswith('Q10 and Q11 have the same answer') for line in found['problems'])
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Most use hydroponic systems.'
    content['groups'][1]['options'][-1]['text'] = 'Why hydroponic systems spread'
    content['groups'][2]['questions'][0].update(text='Most farms use ______.', answer='hydroponic systems')
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert f'Heading {label} gives away the answer to Q10: "hydroponic systems".' in problems
    # Nor does a question hold its own answer: "A light-level logger records changing ______" → light levels.
    content = reading()
    content['passage']['paragraphs'][1]['text'] += ' Loggers record light levels.'
    content['groups'][2]['questions'][0].update(text='A light-level logger records changing ______.', answer='light levels')
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    assert 'Q10 holds its own answer: "light levels".' in problems



def test_a_heading_its_own_explanation_calls_the_nearest_is_a_problem():
    content = reading()
    content['groups'][1]['questions'][0]['explanation'] = 'Heading ii is the closest of the remaining headings.'
    content['groups'][0]['questions'][0]['explanation'] = 'Clicks are an imperfect measure, so this is TRUE.'
    problems = validate.check(READING, validate.clean(READING, content))['problems']
    number = content['groups'][1]['questions'][0]['number']
    assert f'Q{number}: the explanation says the heading does not fully fit its paragraph.' in problems
    assert not any(line.startswith('Q1: the explanation') for line in problems)


def test_cleaning_puts_answers_in_the_tests_own_words():
    content = reading()
    content['groups'][0]['questions'][0]['answer'] = ' true '
    content['groups'][0]['questions'][2]['answer'] = 'ng'
    content['groups'][1]['questions'][0]['answer'] = 'I'
    cleaned = validate.clean(READING, content)
    assert [cleaned['groups'][0]['questions'][index]['answer'] for index in (0, 2)] == ['TRUE', 'NOT GIVEN']
    assert cleaned['groups'][1]['questions'][0]['answer'] == 'i'
    assert content['groups'][0]['questions'][0]['answer'] == ' true '


def test_the_solver_request_never_shows_the_key():
    content = reading()
    sent = validate.solver_request(content)
    assert 'Paragraph A' in sent and KEYS['A'] in sent
    assert 'The passage says so directly.' not in sent
    assert 'hydroponic' not in sent.split('Questions 10')[1]


def test_a_solver_answer_differing_from_the_key_is_a_problem():
    content = validate.clean(READING, reading())
    answers = [{'number': n, 'answer': a} for n, a in enumerate(
        ['true', 'F', 'NOT GIVEN', 'TRUE', 'NOT GIVEN', 'i', 'ii', 'iii', 'iv', 'Hydroponic', 'the tonnes',
         'nutrition.', 'uncertain'], 1)]
    result = validate.compare(content, {'answers': answers})
    assert (result['agreed'], result['asked']) == (12, 13)
    assert result['disagreements'] == [{'number': 5, 'key': 'FALSE', 'solver': 'NOT GIVEN'}]
    assert validate.solver_problems(result) == ['Q5: an independent reader answered "NOT GIVEN", the key says "FALSE".']


def test_a_reader_answer_holding_the_key_in_passage_words_is_accepted():
    content = reading()
    content['passage']['paragraphs'][2]['text'] += ' Each farm sells about 30 tonnes a year.'
    content = validate.clean(READING, content)
    keys = ['TRUE', 'FALSE', 'NOT GIVEN', 'TRUE', 'FALSE', 'i', 'ii', 'iii', 'iv',
            # Passage words around the key, within the limit: the same answer, accepted. The stem's own word
            # after the gap ("______ systems"): the key found, nothing added. Not passage words: a problem.
            'hydroponic systems', '30 tonnes', 'good nutrition', 'uncertain']
    answers = [{'number': n, 'answer': key} for n, key in enumerate(keys, 1)]
    result = validate.compare(copy.deepcopy(content), {'answers': answers})
    assert result['longer'] == [(11, '30 tonnes')]
    assert (result['agreed'], [entry['number'] for entry in result['disagreements']]) == (12, [12])
    # A word the question already has before the gap is no part of the answer either.
    content['groups'][2]['questions'][1]['text'] = 'Each farm sells 30 ______ a year.'
    result = validate.compare(content, {'answers': answers})
    assert result['longer'] == [] and result['agreed'] == 12
    assert 'hydroponic systems' not in content['groups'][2]['questions'][0]['accepted']


def test_another_answer_as_good_as_the_key_is_a_problem():
    """The solver also names answers it finds equally correct: a second wording of the passage, another heading
    or flag. A shorter or longer form of the key is the same answer, and the key's own accepted forms are fine."""
    content = validate.clean(READING, reading())
    content['groups'][2]['questions'][1]['accepted'] = ['tons']
    also = {2: ['NOT GIVEN'], 3: ['not given'], 6: ['i'], 7: ['v'], 10: ['hydroponic systems'],
            11: ['tons', 'kilograms'], 12: ['Nutrition.'], 13: ['unclear']}
    keys = ['TRUE', 'FALSE', 'NOT GIVEN', 'TRUE', 'FALSE', 'i', 'ii', 'iii', 'iv', 'hydroponic', 'tonnes',
            'nutrition', 'uncertain']
    answers = [{'number': n, 'answer': key, 'also': also.get(n, [])} for n, key in enumerate(keys, 1)]
    result = validate.compare(content, {'answers': answers})
    assert (result['agreed'], result['disagreements']) == (13, [])
    assert [entry['number'] for entry in result['alternatives']] == [2, 7, 11, 13]
    assert validate.solver_problems(result) == [
        'Q2: an independent reader found another answer as good as the key "FALSE": "NOT GIVEN".',
        'Q7: an independent reader found another answer as good as the key "ii": "v".',
        'Q11: an independent reader found another answer as good as the key "tonnes": "kilograms".',
        'Q13: an independent reader found another answer as good as the key "uncertain": "unclear".']
    # A check saved before the solver named other answers still reads.
    assert validate.solver_problems({'disagreements': []}) == []


def test_chart_data_must_be_whole_and_the_model_answer_true_to_it():
    content = chart()
    content['chart']['series'][1]['values'] = [10, 15, 20]
    content['model_answer'][2] = 'Cars fell from 40 to 22. ' + text_of(60)
    found = validate.check(CHART, content)
    assert 'Series "Bicycle" has 3 values for 4 categories.' in found['problems']
    assert 'Figures in the model answer the chart does not hold: 22.' in found['warnings']
    pie = chart()
    pie['chart'].update(type='pie', categories=['Car', 'Bus', 'Bicycle'], series=[{'name': 'Share', 'values': [50, 30, 10]}])
    assert 'A pie chart in per cent adds up to 90, not 100.' in validate.check(CHART, pie)['problems']
    # The chart never says its place is made up, so the answer may not either.
    invented = chart()
    assert not any('calls the chart' in line for line in validate.check(CHART, invented)['problems'])
    invented['model_answer'][0] = 'The chart shows how people travelled in the Fictional city of Norland. ' + text_of(30)
    assert ('The model answer calls the chart "Fictional"; a Task 1 answer reports only what the chart shows.'
            in validate.check(CHART, invented)['problems'])



def test_a_line_chart_may_follow_a_year_month_by_month():
    months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    content = chart()
    content['chart'].update(type='line', categories=months, unit='thousands',
                            series=[{'name': 'Visitors', 'values': [10, 12, 15, 20, 28, 40, 55, 60, 35, 20, 12, 9]}])
    # A chart in thousands: "60,000" and "60" are both its figure; "61,000" is not.
    content['model_answer'][2] = 'Visitors peaked at 60,000 in August, about 60 thousand. ' + text_of(60)
    content['model_answer'][3] = 'Numbers then fell back. ' + text_of(60)
    found = validate.check(CHART, content)
    assert not any(line.startswith('Chart categories') for line in found['problems'] + found['warnings'])
    assert not any(line.startswith('Figures in the model answer') for line in found['warnings'])
    content['model_answer'][2] = 'Visitors peaked at 61,000 in August. ' + text_of(60)
    assert 'Figures in the model answer the chart does not hold: 61,000.' in validate.check(CHART, content)['warnings']
    content['chart']['type'] = 'bar'
    assert 'Chart categories: 12 (needs 3–8).' in validate.check(CHART, content)['problems']
    content['chart'].update(type='line', categories=months[:3])
    content['chart']['series'][0]['values'] = [10, 12, 15]
    assert 'Chart categories: 3 (needs 4–12).' in validate.check(CHART, content)['problems']
    item = item_of(CHART, content=dict(content, chart=dict(content['chart'], categories=months, series=[
        {'name': 'Visitors', 'values': [10, 12, 15, 20, 28, 40, 55, 60, 35, 20, 12, 9]}])))
    assert render.chart_png(item).startswith(b'\x89PNG')


def test_writing_lengths_are_held_to_the_task():
    content = task2()
    content['model_answer'] = [text_of(60), text_of(60), text_of(60)]
    problems = validate.check(TASK2, content)['problems']
    assert 'Model answer words: 180 (needs 250–380).' in problems
    # A tip may ask for a position, but must leave the student free to disagree.
    content = task2()
    content['planning_tips'] = ['Decide whether you agree fully or partly.', 'Decide how far you agree.',
                                'Decide whether you agree fully, partly or not at all.']
    problems = validate.check(TASK2, content)['problems']
    assert problems == ['A planning tip offers only agreeing positions: "Decide whether you agree fully or partly".']
    content = letter()
    content['bullets'] = content['bullets'][:2]
    content['model_answer'][0] = 'Hello,'
    problems = validate.check(LETTER, content)['problems']
    assert 'A letter question has 3 points to cover, not 2.' in problems
    assert 'The model letter must open with "Dear …".' in problems


def test_vocabulary_glosses_are_in_the_right_script():
    content = vocabulary()
    content['words'][0]['uz'] = 'барқарорлик'
    content['words'][1]['ru'] = 'ustoychivost'
    content['words'][2]['word'] = content['words'][3]['word']
    cleaned = validate.clean(VOCABULARY, content)
    assert cleaned['words'][4]['uz'] == 'barqarorlik, o‘zgarish'
    problems = validate.check(VOCABULARY, cleaned)['problems']
    assert '"sustain0": the Uzbek gloss must be in Latin script.' not in problems
    assert '"sustain1": the Russian gloss must be in Cyrillic.' in problems
    assert 'Listed twice: sustain3.' in problems


def test_a_band_reads_as_people_write_it_after_the_database():
    item = item_of(TASK2)
    item.refresh_from_db()
    assert item.band == '6–7'
    item.band_low = item.band_high = Decimal('6.5')
    item.save()
    item.refresh_from_db()
    assert item.band == '6.5'


def test_words_are_counted_as_an_examiner_counts_them():
    assert validate.words("It's a well-known fact: 1,200 people (40%) agreed.") == 8


# ---------------------------------------------------------------- generating


@pytest.fixture
def model(monkeypatch):
    """The model's answers, in order; every call recorded."""
    calls = []
    answers = []
    settings = {'mode': 'openai', 'model': 'test-model', 'api_key': 'test-key'}
    monkeypatch.setattr(model_call, 'config', lambda: settings)

    def call(sent_settings, **kwargs):
        calls.append(kwargs)
        return copy.deepcopy(answers.pop(0))
    monkeypatch.setattr(model_call, 'call', call)
    return calls, answers


def examined(band=8, flags=(), quote='steady steady steady'):
    """The examiner's answer about a model answer: every criterion `band`, one note on words the answer holds."""
    def criterion(issues=()):
        return {'band': band, 'reasons': ['Clear and well developed.'], 'issues': list(issues)}
    return {'criteria': {'task': criterion([{'quote': quote, 'correction': 'steady and constant',
                                             'explanation': 'Repetition.'}]),
                         'coherence': criterion(), 'lexical': criterion(), 'grammar': criterion()},
            'fix_first': ['Vary the words.'], 'vocabulary': [], 'rewrite': ['A rewrite.'], 'summary': 'A strong answer.',
            'progress': [], 'flags': {name: name in flags for name in ('off_topic', 'memorised', 'not_english')}}


def test_generated_items_wait_for_review_or_are_kept_as_rejected(model):
    calls, answers = model
    broken = task2()
    broken['model_answer'] = [text_of(50)]
    answers += [task2(), examined(8), broken]
    made = generate.generate(TASK2, 'both', '6-7', 'transport', 2, brief='Essay type: opinion', report=lambda line: None)
    assert [item.status for item in made] == ['review', 'rejected']
    assert made[0].band_low == Decimal('6') and made[0].band_high == Decimal('7') and made[0].model == 'test-model'
    assert made[1].checks['problems'] and 'examiner' not in made[1].checks
    assert calls[0]['schema'] == SCHEMAS[TASK2] and 'Band range: 6–7' in calls[0]['text']
    assert 'Essay type: opinion' in calls[0]['text']
    assert 'never reproduce' in calls[0]['instructions']
    # The model answer is marked by the essay examiner, on the bank's account, not a customer's check.
    assert calls[1]['stage'] == 'ielts_score' and calls[1]['feature'] == model_call.FEATURE
    assert task2()['question'] in calls[1]['text']
    assert made[0].checks['examiner'] == {
        'overall': '8.0', 'criteria': {'task': 8, 'coherence': 8, 'lexical': 8, 'grammar': 8},
        'notes': ['"steady steady steady" → steady and constant (Repetition.)'], 'summary': 'A strong answer.'}
    assert 'Cars in city centres' in calls[2]['text']


@pytest.mark.parametrize('band, flags, problem', [
    (7, (), 'The examiner marked the model answer 7.0; a model answer needs 7.5 or more.'),
    (9, ('memorised',), 'The examiner flagged the model answer: memorised.'),
])
def test_a_model_answer_the_examiner_marks_down_is_rejected(model, band, flags, problem):
    calls, answers = model
    answers += [letter(), examined(band, flags)]
    item = generate.generate(LETTER, 'general', '5-8', 'housing', report=lambda line: None)[0]
    assert item.status == 'rejected' and item.checks['problems'] == [problem]


def test_a_charts_model_answer_is_read_against_its_data(model):
    calls, answers = model
    wrong = {'errors': [{'quote': 'Cars fell from 40 to 25.', 'why': 'the data shows cars fell to 25 only in 2015.'}]}
    answers += [chart(), wrong, chart(), {'errors': []}, examined(8)]
    made = generate.generate(CHART, 'academic', '5-8', 'transport', 2, brief='Chart type: bar', report=lambda line: None)
    assert [item.status for item in made] == ['rejected', 'review']
    assert made[0].checks['problems'] == [
        'The model answer says "Cars fell from 40 to 25.", but the data shows cars fell to 25 only in 2015.']
    assert calls[1]['stage'] == 'ielts_chart_facts' and calls[1]['instructions'] == validate.CHART_FACTS_INSTRUCTIONS
    assert 'Car: 2000 40, 2005 35, 2010 30, 2015 25' in calls[1]['text'] and 'Bicycles rose from 10' in calls[1]['text']
    # A wrong answer is not marked; a right one is.
    assert [call['stage'] for call in calls] == ['ielts_generate', 'ielts_chart_facts', 'ielts_generate',
                                                 'ielts_chart_facts', 'ielts_score']


def test_a_reading_set_is_answered_again_before_review(model):
    calls, answers = model
    solved = [{'number': n, 'answer': a} for n, a in enumerate(
        ['TRUE', 'FALSE', 'NOT GIVEN', 'TRUE', 'FALSE', 'i', 'ii', 'iii', 'iv', 'systems', 'tonnes', 'nutrition',
         'uncertain'], 1)]
    wrong = copy.deepcopy(solved)
    wrong[2]['answer'] = 'FALSE'
    longer = reading()
    longer['groups'][2]['questions'][0].update(text='Rooftop farms mostly rely on ______ rather than soil.',
                                               answer='hydroponic systems')
    marked = {'answers': [{'number': 10, 'accepted': ['systems']}]}
    answers += [longer, marked, {'answers': solved}, reading(), {'answers': []}, {'answers': wrong}]
    made = generate.generate(READING, 'academic', '6.5', 'urban farming', 2, report=lambda line: None)
    assert [item.status for item in made] == ['review', 'rejected']
    assert [call['stage'] for call in calls] == ['ielts_generate', 'ielts_accept', 'ielts_solve'] * 2
    assert calls[1]['schema'] == ACCEPTED_SCHEMA and calls[1]['instructions'] == validate.ACCEPTED_INSTRUCTIONS
    # The marker's form is kept, shown to the reviewer, and the solver checks the key with it.
    assert made[0].content['groups'][2]['questions'][0]['accepted'] == ['systems']
    assert 'Accepted forms added by the marker: Q10 "systems".' in made[0].checks['warnings']
    assert made[0].checks['solver']['agreed'] == 13
    assert calls[2]['schema'] == SOLVER_SCHEMA and calls[2]['instructions'] == validate.SOLVER_INSTRUCTIONS
    assert 'Q3: an independent reader answered "FALSE"' in made[1].checks['problems'][0]


def test_a_failed_call_is_reported_and_the_next_one_tried(model, monkeypatch):
    calls, answers = model
    lines = []
    answers += [part1()]
    real = model_call.call

    def flaky(settings, **kwargs):
        if not calls:
            calls.append(kwargs)
            raise TimeoutError('slow')
        return real(settings, **kwargs)
    monkeypatch.setattr(model_call, 'call', flaky)
    made = generate.generate(PART1, 'both', '6', 'hometown', 2, report=lines.append)
    assert len(made) == 1 and lines[0].startswith('1/2: the model call failed (TimeoutError')


@pytest.mark.parametrize('kind, module, band, error', [
    (CHART, 'general', '6', 'A writing_t1_chart is made for: academic.'),
    (TASK2, 'both', '6-5', 'Bands go from 4 to 9, the lower first.'),
    (TASK2, 'both', '6.3', 'Give the band as 6 or 6-7 or 5.5-6.5.'),
    ('listening', 'both', '6', "Unknown kind 'listening'"),
])
def test_a_bad_request_makes_nothing(kind, module, band, error, model):
    with pytest.raises(generate.GenerateError, match=error):
        generate.generate(kind, module, band, 'a topic')
    assert not IeltsItem.objects.exists()


def test_without_an_openai_key_the_command_says_what_to_set():
    from django.core.management import CommandError, call_command
    with pytest.raises(CommandError, match='Admin → Integrations → AI'):
        call_command('ielts_generate', kind=TASK2, module='both', band='6', topic='transport')


# ---------------------------------------------------------------- drawing


@pytest.mark.parametrize('kind', KINDS)
def test_every_kind_draws_its_sheet_and_answers(kind):
    item = item_of(kind)
    sheet = render.sheet(item)
    with pdfplumber.open(io.BytesIO(sheet)) as pdf:
        text = ' '.join(page.extract_text() or '' for page in pdf.pages)
    assert 'Not affiliated with or endorsed by the owners of IELTS' in ' '.join(text.split())
    answers = render.key(item)
    assert (answers is None) == (kind == VOCABULARY)
    if answers:
        assert answers.startswith(b'%PDF')
    assert render.dropped(item) == []


def test_a_reading_sheet_holds_the_passage_and_its_key_the_evidence():
    item = item_of(READING)
    with pdfplumber.open(io.BytesIO(render.sheet(item))) as pdf:
        sheet = ' '.join(' '.join((page.extract_text() or '').split()) for page in pdf.pages)
    with pdfplumber.open(io.BytesIO(render.key(item))) as pdf:
        key = ' '.join(' '.join((page.extract_text() or '').split()) for page in pdf.pages)
    assert 'Questions 1–13' in sheet and KEYS['D'] in sheet and 'Growing without earth' in sheet
    assert 'NOT GIVEN' in key and 'hydroponic' in key and 'Answer key' in key


def test_a_chart_is_drawn_as_a_picture_too():
    png = render.chart_png(item_of(CHART))
    assert png.startswith(b'\x89PNG')
    from PIL import Image
    width, height = Image.open(io.BytesIO(png)).size
    assert width > 600 and 200 < height < width


def test_characters_the_fonts_cannot_draw_are_named():
    content = part1()
    content['questions'][0]['sample_answer'] += ' 你好'
    assert render.dropped(item_of(PART1, content=content)) == ['你', '好']


# ---------------------------------------------------------------- publishing


def test_publishing_draws_the_files_once_and_keeps_them():
    user = staff()
    item = item_of(CHART)
    bank.publish(item.id, user, 'Checked the figures.')
    item.refresh_from_db()
    assert item.status == 'published' and item.reviewed_by == user and item.note == 'Checked the figures.'
    assert item.keys() == [f'ielts/{item.id}/sheet-2.pdf', f'ielts/{item.id}/answers-2.pdf', f'ielts/{item.id}/chart-2.png']
    assert all(storage.local(key).is_file() for key in item.keys())
    assert item.checks['render'] == {'dropped': [], 'version': 2}
    assert AuditLog.objects.filter(action='ielts.publish', target=item.slug).count() == 1
    # Retired, then published again: the files it had are kept, not drawn again.
    bank.retire(item.id, user)
    stamp = storage.local(item.pdf_key).stat().st_mtime_ns
    bank.publish(item.id, user)
    item.refresh_from_db()
    assert item.status == 'published' and storage.local(item.pdf_key).stat().st_mtime_ns == stamp


def test_published_files_are_drawn_again_once_when_their_drawing_was_mended(monkeypatch):
    user = staff()
    item, other = item_of(CHART), item_of(READING)
    monkeypatch.setattr(render, 'VERSIONS', {})
    bank.publish(item.id, user)
    bank.publish(other.id, user)
    IeltsItem.objects.filter(pk=item.pk).update(telegram_file_ids={'77:picture': 'old'})
    item.refresh_from_db()
    # Items published before the drawing had a version say nothing of one.
    item.checks['render'].pop('version')
    item.save(update_fields=['checks'])
    before = item.keys()
    monkeypatch.setattr(render, 'VERSIONS', {CHART: 2})
    assert bank.redraw() == 1
    item.refresh_from_db()
    assert item.image_key == f'ielts/{item.id}/chart-2.png' and all(storage.local(key).is_file() for key in item.keys())
    assert item.telegram_file_ids == {} and item.status == 'published'
    # The old files are on no item now, so the prune takes them; nothing is drawn a third time.
    assert storage.unreferenced(before + item.keys()) == before
    assert bank.redraw() == 0
    other.refresh_from_db()
    assert other.pdf_key == f'ielts/{other.id}/sheet.pdf'


def drawn_text(chart_):
    """The words of a chart's picture, read from the PDF page it is made of."""
    from reportlab.platypus import SimpleDocTemplate
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=(render.WIDTH + 12 * render.mm, 140 * render.mm), leftMargin=0, rightMargin=0,
                      topMargin=0, bottomMargin=0).build([render.chart_flowable(chart_, render._styles())])
    with pdfplumber.open(buffer) as pdf:
        page = pdf.pages[0]
        return page.extract_words(), page.width


def test_every_name_and_figure_of_a_pie_is_inside_the_picture_and_off_the_title():
    names = ['Food passed its use-by date', 'Buying too much', 'Cooking too much', 'Uneaten leftovers',
             'Incorrect storage', 'Damage during preparation']
    pie = {'type': 'pie', 'title': 'Main reported causes of household food waste in Bellmere, 2024',
           'unit': '% of total waste', 'categories': names, 'series': [{'name': 'Share', 'values': [32, 24, 18, 14, 8, 4]}]}
    found, width = drawn_text(pie)
    text = ' '.join(word['text'] for word in found)
    for name, value in zip(names, pie['series'][0]['values']):
        assert f'{name} – {value}%' in text
        assert [word['text'] for word in found].count(f'{value}%') == 2  # at the slice and in the key
    assert all(0 <= word['x0'] and word['x1'] <= width for word in found)
    title = max(word['bottom'] for word in found if word['text'] in ('reported', 'Bellmere,'))
    assert all(word['top'] >= title - 1 for word in found if word['text'].endswith('%'))


def test_a_long_pie_name_and_a_long_title_take_more_lines():
    pie = {'type': 'pie', 'title': 'How the people of a small coastal town and its three neighbouring villages spent '
                                   'an average weekday in the spring of 2024', 'unit': '%',
           'categories': ['Travelling between home, work and the shops, waiting included', 'Work'],
           'series': [{'name': 'Share', 'values': [12.5, 87.5]}]}
    found, width = drawn_text(pie)
    assert all(0 <= word['x0'] and word['x1'] <= width for word in found)
    assert 'included – 12.5%' in ' '.join(word['text'] for word in found)


def test_an_axis_covers_the_highest_value_in_round_steps():
    assert render._axis([18, 102], 'thousands of visitors') == (120, 20)
    assert render._axis([42, 8], '%') == (50, 10) and render._axis([92, 8], '% of sales') == (100, 20)
    assert render._axis([3.1, 0.8], 'hours') == (4, 1) and render._axis([310, 150], '£ thousands') == (400, 100)
    assert render._axis([9.6], 'visits') == (10, 2) and render._axis([0.3], 'litres')[0] >= 0.3
    for highest in (1, 7, 12, 19.7, 48, 99, 101, 560, 5100, 0.04):
        top, step = render._axis([highest], '')
        assert top >= highest and 2 <= round(top / step) <= 6 and top - highest < step + 1e-9


def test_a_table_never_breaks_a_word_and_shows_its_figures_alike():
    table = {'type': 'table', 'title': 'Average weekly working hours', 'unit': 'hours per week',
             'categories': ['Australia', 'Canada', 'France', 'Japan', 'Mexico', 'Netherlands'],
             'series': [{'name': 'Men', 'values': [40.1, 40.4, 39.3, 43.2, 45, 39]},
                        {'name': 'Women', 'values': [38.2, 38.6, 37.8, 40.1, 41.7, 36.8]}]}
    words = [word['text'] for word in drawn_text(table)[0]]
    assert 'Netherlands' in words and '45.0' in words and '39.0' in words and '45' not in words
    wide = {**table, 'categories': ['Switzerland', 'Netherlands', 'Australia', 'Kazakhstan', 'Uzbekistan', 'Philippines', 'Azerbaijan',
                                     'Turkmenistan'],
            'series': [{'name': 'Men', 'values': list(range(8))}]}
    assert all(name in [word['text'] for word in drawn_text(wide)[0]] for name in wide['categories'])


def test_the_storage_prune_never_takes_a_bank_file():
    item = item_of(READING)
    bank.publish(item.id, staff())
    item.refresh_from_db()
    assert storage.unreferenced(item.keys() + ['ielts/gone/sheet.pdf']) == ['ielts/gone/sheet.pdf']
    assert 'ielts/' in storage.PREFIXES


def test_actions_fit_the_items_status():
    user = staff()
    item = item_of(TASK2)
    with pytest.raises(bank.BankError, match='note_required'):
        bank.reject(item.id, user, '   ')
    with pytest.raises(bank.BankError, match='not_retirable'):
        bank.retire(item.id, user)
    bank.reject(item.id, user, 'The question is too close to a published one.')
    item.refresh_from_db()
    assert item.status == 'rejected' and item.note.startswith('The question')
    with pytest.raises(bank.BankError, match='not_publishable'):
        bank.publish(item.id, user)
    assert not item.keys()


# ---------------------------------------------------------------- who sees it


def test_nobody_sees_ielts_until_the_owner_says_so(monkeypatch):
    owner = Account.objects.create(telegram_user_id=7001)
    other = Account.objects.create(telegram_user_id=7002)
    monkeypatch.setattr(access, '_owner_telegram_id', lambda: 7001)
    assert access.audience() == 'off' and not access.available(owner)
    user = staff('owner-admin')
    access.save('owner', user)
    assert access.available(owner) and not access.available(other)
    access.save('everyone', user)
    assert access.available(other) and not access.available(None)
    access.save('everyone', user)
    assert AuditLog.objects.filter(action='ielts.settings').count() == 2
    with pytest.raises(access.AccessError):
        access.save('friends', user)
