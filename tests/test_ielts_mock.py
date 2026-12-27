"""IELTS mock exams (apps/ielts/mocks.py, marking.py) and counted library downloads: the paper, the clocks, the
marking, the result and what each takes from the week."""
import copy
import io
import json
import uuid
from datetime import timedelta
from decimal import Decimal

import pdfplumber
import pytest
from django.utils import timezone

from apps.core import storage
from apps.core.allowance import ai_documents_this_week, file_jobs_this_week, week_bounds
from apps.core.errors import DomainError
from apps.core.models import Job
from apps.core.services import cancel_job, execute_job, settle_job
from apps.ielts import execution, marking, mocks, student, validate
from apps.ielts.features import MOCK
from apps.ielts.kinds import CHART, LETTER, READING, TASK2
from apps.ielts.models import IeltsDownload, IeltsItem, IeltsMock, IeltsProfile
from apps.studio.domain import unpack
from tests.test_ielts_bank import chart, letter, question, reading, task2
from tests.test_ielts_writing import ESSAY, account, answer, criterion, issue, login, model, post, shown  # noqa: F401 (fixtures)

pytestmark = pytest.mark.django_db

LEVELS = ((Decimal('5'), Decimal('6')), (Decimal('6'), Decimal('7')), (Decimal('7'), Decimal('8')))
KEYS = ['TRUE', 'FALSE', 'NOT GIVEN', 'TRUE', 'FALSE', 'i', 'ii', 'iii', 'iv', 'hydroponic', 'tonnes', 'nutrition',
        'uncertain']


def bank_item(kind, module, content, band=LEVELS[1], picture=False, slug=None):
    content = validate.clean(kind, content)
    key = f'ielts/{uuid.uuid4()}/sheet.pdf'
    storage.write(key, b'%PDF-1.4 practice sheet', 'application/pdf')
    answers = f'ielts/{uuid.uuid4()}/key.pdf'
    storage.write(answers, b'%PDF-1.4 answer key', 'application/pdf')
    image = ''
    if picture:
        image = f'ielts/{uuid.uuid4()}/chart.png'
        storage.write(image, b'\x89PNG chart', 'image/png')
    return IeltsItem.objects.create(slug=slug or f'{kind}-{module}-{IeltsItem.objects.count()}', kind=kind, module=module,
                                    band_low=band[0], band_high=band[1], topic=content['topic'], title=content['title'],
                                    content=content, status='published', pdf_key=key, key_pdf_key=answers, image_key=image,
                                    published_at=timezone.now())


@pytest.fixture
def bank():
    """A whole mock's bank for Academic: a set at each level, a chart and a Task 2; and a letter for General."""
    sets = [bank_item(READING, 'academic', {**reading(), 'title': f'Farms {n}'}, band=level) for n, level in enumerate(LEVELS)]
    return {'sets': sets, 'chart': bank_item(CHART, 'academic', chart(), picture=True),
            'task2': bank_item(TASK2, 'both', task2()), 'letter': bank_item(LETTER, 'general', letter())}


def student_account(uid=6300, module='academic'):
    owner = account(uid)
    IeltsProfile.objects.create(account=owner, module=module, feedback_language='en')
    return owner


def started(client):
    response = post(client, '/api/v1/ielts/mocks', {})
    assert response.status_code == 201, response.json()
    return response.json()


def put(client, path, data):
    return client.put(path, json.dumps(data), content_type='application/json')


def reading_answers(right=13 * 3):
    """Answers for the paper: the first `right` questions answered with the key, the rest wrongly."""
    given = {}
    for number in range(1, 40):
        key = KEYS[(number - 1) % 13]
        given[str(number)] = key if number <= right else 'wrong words'
    return given


# ------------------------------------------------------------------ marking


@pytest.mark.parametrize('kind,key,given,expected', [
    ('tfng', 'NOT GIVEN', 'ng', True), ('tfng', 'NOT GIVEN', 'Not given', True), ('tfng', 'TRUE', 't', True),
    ('tfng', 'TRUE', 'YES', False), ('ynng', 'NO', 'n', True), ('headings', 'iv', ' IV ', True),
    ('mcq', 'B', 'b', True), ('matching_information', 'C', 'D', False),
    ('sentence_completion', 'hydroponic systems', 'Hydroponic  systems.', True),
    ('sentence_completion', 'tonnes', 'the tonnes', True),
    ('sentence_completion', 'colour', 'color', True), ('sentence_completion', 'centre', 'center', True),
    ('sentence_completion', 'organised groups', 'organized groups', True),
    ('sentence_completion', 'two weeks', '2 weeks', True), ('sentence_completion', 'four', '4', True), ('sentence_completion', 'four', 'for', False),
    ('sentence_completion', 'hydroponic systems', 'hydroponic system', False),
    ('sentence_completion', 'hydroponic', '', False),
])
def test_an_answer_is_marked_as_an_examiner_reads_it(kind, key, given, expected):
    group = {'type': kind, 'word_limit': 2 if kind == 'sentence_completion' else 0}
    assert marking.right(group, {'answer': key, 'accepted': []}, given) is expected


def test_a_written_answer_over_the_word_limit_is_wrong_and_accepted_forms_are_right():
    group = {'type': 'sentence_completion', 'word_limit': 2}
    item = {'answer': 'packed lunch', 'accepted': ['lunch']}
    assert marking.right(group, item, 'lunch') and marking.right(group, item, 'the lunch')
    # "NO MORE THAN TWO WORDS": an article is a word too.
    assert not marking.right(group, item, 'a packed lunch')
    assert marking.key_text(group, item) == 'packed lunch (lunch)'


@pytest.mark.parametrize('raw,total,module,band', [
    (30, 40, 'academic', '7.0'), (29, 40, 'academic', '6.5'), (23, 40, 'academic', '6.0'), (39, 41, 'academic', '8.5'),
    (40, 40, 'general', '9.0'), (30, 40, 'general', '6.0'), (34, 40, 'general', '7.0'), (0, 39, 'general', '0.0'),
    (15, 39, 'academic', '5.0'),
])
def test_the_raw_score_is_scaled_to_40_and_read_off_the_modules_table(raw, total, module, band):
    assert marking.band(raw, total, module) == band


# ------------------------------------------------------------------ the paper


def test_a_mock_takes_three_sets_easiest_first_and_holds_a_weekly_ai_document(shown, bank):
    owner = student_account()
    client = login(owner)
    listed = client.get('/api/v1/ielts/mocks').json()
    # General Training has a letter but no reading sets here.
    assert listed['ready'] == {'academic': True, 'general': False} and listed['open'] is None
    assert listed['week']['used'] == 0
    data = started(client)
    mock = IeltsMock.objects.get(pk=data['id'])
    assert mock.items['reading'] == [str(item.pk) for item in bank['sets']]
    assert mock.items['task1'] == str(bank['chart'].pk) and mock.items['task2'] == str(bank['task2'].pk)
    assert data['sections']['reading']['state'] == 'ready' and data['sections']['writing']['state'] == 'waiting'
    # Nothing of the paper before its clock starts.
    assert data['reading'] is None and data['questions'] == 39
    assert ai_documents_this_week(owner) == 1
    # Starting again opens the same mock and takes nothing more.
    again = post(client, '/api/v1/ielts/mocks', {})
    assert again.status_code == 200 and again.json()['id'] == data['id'] and ai_documents_this_week(owner) == 1


def test_the_reading_paper_is_numbered_on_and_never_shows_its_answers(shown, bank):
    owner = student_account()
    client = login(owner)
    data = started(client)
    opened = post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/start', {}).json()
    assert opened['sections']['reading']['state'] == 'open'
    passages = opened['reading']['passages']
    assert [passage['part'] for passage in passages] == [1, 2, 3]
    numbers = [q['number'] for passage in passages for group in passage['groups'] for q in group['questions']]
    assert numbers == list(range(1, 40))
    assert passages[1]['groups'][0]['first'] == 14 and passages[2]['groups'][2]['last'] == 39
    raw = json.dumps(opened)
    for hidden in ('"answer"', 'explanation', 'evidence', 'accepted', 'The passage says so directly'):
        assert hidden not in raw
    # Opening again changes nothing.
    deadline = opened['sections']['reading']['deadline']
    assert post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/start', {}).json()['sections']['reading']['deadline'] == deadline


def test_instructions_name_the_papers_numbers():
    assert mocks._numbered('Write your answers in boxes 1–5 on your answer sheet.', 1, 5, 13) == \
        'Write your answers in boxes 14–18 on your answer sheet.'
    assert mocks._numbered('Questions 6-9', 6, 9, 0) == 'Questions 6-9'


def test_writing_waits_for_reading_and_answers_are_kept_encrypted(shown, bank):
    owner = student_account()
    client = login(owner)
    data = started(client)
    refused = post(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/start', {})
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'ielts_mock_closed'
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/start', {})
    saved = put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'1': 'TRUE', '10': 'hydroponic'}})
    assert saved.status_code == 200, saved.json()
    put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'2': 'FALSE'}})
    mock = IeltsMock.objects.get(pk=data['id'])
    assert b'hydroponic' not in bytes(mock.encrypted_answers)
    assert unpack(mock.encrypted_answers)['reading'] == {'1': 'TRUE', '10': 'hydroponic', '2': 'FALSE'}
    assert client.get(f'/api/v1/ielts/mocks/{data["id"]}').json()['reading']['answers']['10'] == 'hydroponic'
    bad = put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'99': 'x'}})
    assert bad.status_code == 400
    handed = post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/submit', {'answers': {'3': 'NOT GIVEN'}}).json()
    assert handed['status'] == 'writing' and handed['sections']['reading']['state'] == 'done'
    assert handed['sections']['writing']['state'] == 'ready'
    late = put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'4': 'TRUE'}})
    assert late.status_code == 409 and late.json()['error']['code'] == 'ielts_mock_closed'
    opened = post(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/start', {}).json()
    tasks = opened['writing']['tasks']
    assert [task['key'] for task in tasks] == ['task1', 'task2'] and tasks[0]['task'] == 'task1_academic'
    assert tasks[0]['has_picture'] and tasks[0]['item_slug'] == bank['chart'].slug
    # The chart is read off its picture, as in the test: its numbers are only the picture's text, for a screen reader.
    assert tasks[0]['question'] == chart()['question'] + '\n\nWrite at least 150 words.'
    assert 'Travel to work' in tasks[0]['picture_text'] and 'Car: 2000 40, 2005 35' in tasks[0]['picture_text']
    assert tasks[1]['picture_text'] == ''


def test_answers_after_the_deadline_and_its_grace_are_refused_and_the_section_closes(shown, bank):
    owner = student_account()
    client = login(owner)
    data = started(client)
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/start', {})
    put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'1': 'TRUE'}})
    IeltsMock.objects.filter(pk=data['id']).update(reading_deadline=timezone.now() - timedelta(minutes=1))
    # Within the two minutes' grace: still taken.
    assert put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'2': 'FALSE'}}).status_code == 200
    IeltsMock.objects.filter(pk=data['id']).update(reading_deadline=timezone.now() - timedelta(minutes=3))
    late = put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'3': 'TRUE'}})
    assert late.status_code == 409 and late.json()['error']['code'] == 'ielts_mock_closed'
    mock = IeltsMock.objects.get(pk=data['id'])
    assert mock.status == 'writing' and mock.reading_done_at == mock.reading_deadline
    assert unpack(mock.encrypted_answers)['reading'] == {'1': 'TRUE', '2': 'FALSE'}


# ------------------------------------------------------------------ marking a mock


def take_whole_mock(client, data, task1_essay=ESSAY, task2_essay=ESSAY, right=39):
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/start', {})
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/submit', {'answers': reading_answers(right)})
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/start', {})
    return post(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/submit',
                {'answers': {'task1': task1_essay, 'task2': task2_essay}})


def test_a_handed_in_mock_is_marked_by_its_job_and_counted_once(shown, model, bank):
    calls, answers = model
    owner = student_account()
    client = login(owner)
    data = started(client)
    answers.extend([answer(task=6, coherence=6, lexical=6, grammar=6), answer(task=7, coherence=7, lexical=7, grammar=7)])
    done = take_whole_mock(client, data, right=30).json()
    assert done['status'] == 'done', done
    mock = IeltsMock.objects.get(pk=data['id'])
    job = Job.objects.get(pk=mock.job_id)
    assert job.feature_id == MOCK and job.status == 'succeeded'
    # The held place became the job: one AI document in all.
    assert ai_documents_this_week(owner) == 1
    reading_result = done['result']['reading']
    assert reading_result['raw'] == 30 and reading_result['total'] == 39 and reading_result['band'] == '7.0'
    assert {entry['type'] for entry in reading_result['by_type']} == {'tfng', 'headings', 'sentence_completion'}
    review = reading_result['review']
    assert review[0]['right'] and review[0]['key'] == 'TRUE' and review[38]['given'] == 'wrong words' and not review[38]['right']
    writing = done['result']['writing']
    assert [task['overall'] for task in writing['tasks']] == ['6.0', '7.0']
    # Task 2 counts twice: (6 + 14) / 3 = 6.67, to the half band 6.5.
    assert writing['band'] == '6.5' and done['reading_band'] == '7.0' and done['writing_band'] == '6.5'
    assert writing['tasks'][1]['essay'] == ESSAY and writing['tasks'][1]['feedback']['criteria']
    assert len(calls) == 2 and all(call['feature'] == MOCK and call['job'] == job for call in calls)
    assert 'Travel to work' in calls[0]['text']
    [artifact] = job.artifacts.select_related('file')
    assert artifact.file.name.startswith('IELTS-mock-exam-Reading-7-0-Writing-6-5')
    assert 'goverment' not in json.dumps(artifact.file.metadata) and 'goverment' not in json.dumps(job.parameters)
    pdf = pdfplumber.open(io.BytesIO(storage.read_bytes(artifact.file.object_key)))
    text = '\n'.join(page.extract_text() or '' for page in pdf.pages)
    assert 'IELTS mock exam' in text and '30 of 39 right' in text and 'Listening and Speaking are not in this mock' in text
    assert 'Matching headings' in text and 'Writing Task 2' in text
    listed = client.get('/api/v1/ielts/mocks').json()
    assert listed['mocks'][0]['reading_band'] == '7.0' and listed['open'] is None


def test_an_empty_task_is_band_0_and_is_not_sent_to_the_examiner(shown, model, bank):
    calls, answers = model
    owner = student_account()
    client = login(owner)
    data = started(client)
    answers.append(answer(task=6, coherence=6, lexical=6, grammar=6))
    done = take_whole_mock(client, data, task1_essay='', task2_essay=ESSAY).json()
    writing = done['result']['writing']
    assert [task['overall'] for task in writing['tasks']] == ['0.0', '6.0'] and writing['tasks'][0]['feedback'] is None
    # (0 + 2 × 6) / 3 = 4.0.
    assert writing['band'] == '4.0' and len(calls) == 1


def test_a_mock_whose_day_ends_is_marked_with_what_was_saved(shown, model, bank):
    calls, answers = model
    owner = student_account()
    client = login(owner)
    data = started(client)
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/start', {})
    put(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/answers', {'answers': {'1': 'TRUE', '2': 'FALSE'}})
    past = timezone.now() - timedelta(hours=1)
    IeltsMock.objects.filter(pk=data['id']).update(reading_deadline=past, expires_at=past)
    assert mocks.finish_due() == 1
    mock = IeltsMock.objects.get(pk=data['id'])
    assert mock.status == 'done' and mock.result['reading']['raw'] == 2 and mock.result.get('writing') is None
    # Writing was never opened: not taken, and the examiner was never asked.
    assert calls == []
    shown_mock = client.get(f'/api/v1/ielts/mocks/{data["id"]}').json()
    assert shown_mock['sections']['writing']['state'] == 'not_taken' and shown_mock['result']['writing'] is None
    assert ai_documents_this_week(owner) == 1


def test_a_failed_marking_gives_the_document_back_and_can_be_marked_again(shown, model, bank):
    calls, answers = model
    owner = student_account()
    client = login(owner)
    data = started(client)
    answers.extend([answer(task=12), answer(task=12)])
    take_whole_mock(client, data)
    mock = IeltsMock.objects.get(pk=data['id'])
    assert mock.status == 'failed' and mock.error == 'provider_failed' and ai_documents_this_week(owner) == 0
    answers.extend([answer(), answer()])
    again = post(client, f'/api/v1/ielts/mocks/{data["id"]}/again', {}).json()
    assert again['status'] == 'done' and ai_documents_this_week(owner) == 1


def test_a_mock_needs_a_weekly_ai_document_and_a_module(shown, bank, monkeypatch):
    owner = account(6310)
    client = login(owner)
    refused = post(client, '/api/v1/ielts/mocks', {})
    assert refused.status_code == 400 and refused.json()['error']['code'] == 'ielts_module_required'
    from apps.core import policy
    limits = policy.plan_limits(owner)
    monkeypatch.setattr(policy, 'plan_limits', lambda account: {**limits, 'weekly_ai_documents': 0})
    full = post(client, '/api/v1/ielts/mocks', {'module': 'general'})
    assert full.status_code == 429 and full.json()['error']['code'] == 'weekly_ai_limit'
    assert not IeltsMock.objects.exists()


def test_without_a_whole_bank_no_mock_is_made(shown, bank):
    bank['letter'].delete()
    owner = student_account(6320, module='general')
    client = login(owner)
    assert client.get('/api/v1/ielts/mocks').json()['ready']['general'] is False
    refused = post(client, '/api/v1/ielts/mocks', {})
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'ielts_mock_unavailable'
    assert ai_documents_this_week(owner) == 0


def test_a_later_mock_takes_sets_the_student_has_not_met(shown, model, bank):
    calls, answers = model
    extra = [bank_item(READING, 'academic', {**reading(), 'title': f'More farms {n}'}, band=level)
             for n, level in enumerate(LEVELS)]
    owner = student_account()
    client = login(owner)
    first = started(client)
    answers.extend([answer(), answer()])
    take_whole_mock(client, first)
    second = IeltsMock.objects.get(pk=started(client)['id'])
    met = set(IeltsMock.objects.get(pk=first['id']).items['reading'])
    assert len(second.items['reading']) == 3 and not set(second.items['reading']) & met
    assert set(second.items['reading']) | met == {str(item.pk) for item in [*bank['sets'], *extra]}


def test_history_deletes_finished_mocks_and_keeps_one_being_taken(shown, model, bank):
    calls, answers = model
    owner = student_account()
    client = login(owner)
    first = started(client)
    answers.extend([answer(), answer()])
    take_whole_mock(client, first)
    busy = post(client, '/api/v1/ielts/mocks', {}).json()
    refused = client.delete(f'/api/v1/ielts/mocks/{busy["id"]}')
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'ielts_mock_busy'
    assert client.delete('/api/v1/ielts/attempts').status_code == 200
    assert list(IeltsMock.objects.values_list('id', flat=True)) == [uuid.UUID(busy['id'])]
    from apps.ielts.writing import forget
    forget(owner)
    assert not IeltsMock.objects.exists()


# ------------------------------------------------------------------ library downloads


def test_each_library_pdf_is_a_file_task_once_a_week(shown, bank):
    owner = student_account(6330)
    client = login(owner)
    item = bank['sets'][0]
    linked = post(client, f'/api/v1/ielts/library/{item.slug}/sheet/link', {})
    assert linked.status_code == 200, linked.json()
    assert file_jobs_this_week(owner) == 1
    # The link's own fetch counts nothing more, and taking the same file again this week is free.
    from django.test import Client
    assert Client().get(linked.json()['url']).status_code == 200
    assert client.get(f'/api/v1/ielts/library/{item.slug}/sheet').status_code == 200
    assert file_jobs_this_week(owner) == 1
    # The answer key is another file; a chart picture is not a download.
    assert client.get(f'/api/v1/ielts/library/{item.slug}/key').status_code == 200
    assert client.get(f'/api/v1/ielts/library/{bank["chart"].slug}/picture').status_code == 200
    assert file_jobs_this_week(owner) == 2 and IeltsDownload.objects.count() == 2
    assert ai_documents_this_week(owner) == 0
    # Last week's download counts again this week.
    IeltsDownload.objects.update(created_at=timezone.now() - timedelta(days=8))
    assert file_jobs_this_week(owner) == 0
    post(client, f'/api/v1/ielts/library/{item.slug}/sheet/link', {})
    assert file_jobs_this_week(owner) == 1


def test_a_download_is_refused_when_the_weeks_file_tasks_are_used(shown, bank, monkeypatch):
    owner = student_account(6340)
    client = login(owner)
    from apps.core import policy
    limits = policy.plan_limits(owner)
    monkeypatch.setattr(policy, 'plan_limits', lambda account: {**limits, 'weekly_file_jobs': 1})
    item, other = bank['sets'][0], bank['sets'][1]
    assert post(client, f'/api/v1/ielts/library/{item.slug}/sheet/link', {}).status_code == 200
    # The same file again is still free.
    assert post(client, f'/api/v1/ielts/library/{item.slug}/sheet/link', {}).status_code == 200
    refused = post(client, f'/api/v1/ielts/library/{other.slug}/sheet/link', {})
    assert refused.status_code == 429 and refused.json()['error']['code'] == 'weekly_file_limit'
    direct = client.get(f'/api/v1/ielts/library/{other.slug}/key')
    assert direct.status_code == 429 and IeltsDownload.objects.count() == 1


def test_downloads_go_with_the_account(shown, bank):
    owner = student_account(6350)
    student.take_file(owner, bank['sets'][0], 'sheet')
    from apps.ielts.writing import forget
    forget(owner)
    assert not IeltsDownload.objects.exists()


# ------------------------------------------------------------------ what went wrong once


def writing_opened(client, data):
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/start', {})
    post(client, f'/api/v1/ielts/mocks/{data["id"]}/reading/submit', {'answers': {'1': 'TRUE'}})
    return post(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/start', {}).json()


def handed_in(client, data):
    writing_opened(client, data)
    return post(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/submit', {'answers': {'task1': ESSAY, 'task2': ESSAY}}).json()


@pytest.mark.parametrize('key,given', [
    ('3 pm', '3pm'), ('3 pm', '3 p.m.'), ('6.30 pm', '6:30 PM'), ('24 hours', 'twenty-four hours'), ('twenty-five', '25'),
    ('250 people', 'two hundred and fifty people'), ('31 March', '31st March'), ('31 March', 'March 31'), ('1,200', '1200'),
    ('1,200', '1 200'), ('two million', '2,000,000'), ('25%', '25 per cent'), ('25 per cent', '25%'),
    ('programme coordinator', 'program co-ordinator'), ('light-coloured roofs', 'light colored roofs'), ('travelling', 'traveling'),
])
def test_the_same_answer_written_another_way_is_right(key, given):
    assert marking.written(key) == marking.written(given)
    assert marking.right({'type': 'short_answer', 'word_limit': 2}, {'answer': key, 'accepted': []}, given)


@pytest.mark.parametrize('key,given', [
    ('3 pm', '3 am'), ('24 hours', '20 hours'), ('two hours', 'twenty hours'), ('31 March', '30 March'), ('3.4', '34'),
    ('3.4', '3-4'), ('£50', '$50'), ('20%', '20'), ('hour', 'our'), ('staff area', 'staff areas'), ('12 13', '25'),
])
def test_another_answer_is_still_wrong(key, given):
    assert not marking.right({'type': 'short_answer', 'word_limit': 3}, {'answer': key, 'accepted': []}, given)


def test_a_second_open_page_never_blanks_what_was_written(shown, model, bank):
    client = login(student_account())
    data = started(client)
    writing_opened(client, data)
    assert put(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/answers', {'answers': {'task1': ESSAY, 'task2': ESSAY}}).status_code == 200
    # Cleared on purpose while the section is open: kept as cleared. Blank at the end from a page left idle: not.
    put(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/answers', {'answers': {'task1': ''}})
    model[1].append(answer())
    done = post(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/submit', {'answers': {'task1': '', 'task2': ''}}).json()
    assert [task['words'] > 0 for task in done['result']['writing']['tasks']] == [False, True]


def test_an_essay_past_the_limit_is_cut_and_the_other_task_saved(shown, model, bank):
    client = login(student_account())
    data = started(client)
    writing_opened(client, data)
    saved = put(client, f'/api/v1/ielts/mocks/{data["id"]}/writing/answers', {'answers': {'task1': ESSAY, 'task2': 'word ' * 2500}})
    kept = unpack(IeltsMock.objects.get(pk=data['id']).encrypted_answers)['writing']
    assert saved.status_code == 200 and kept['task1'] == ESSAY and len(kept['task2']) == mocks.MAX_ESSAY_CHARS


def test_a_mock_never_opened_is_let_go_and_takes_no_document(shown, model, bank):
    owner = student_account()
    client = login(owner)
    first = started(client)
    assert ai_documents_this_week(owner) == 1
    IeltsMock.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    assert mocks.finish_due() == 1
    assert not IeltsMock.objects.exists() and not Job.objects.exists() and ai_documents_this_week(owner) == 0
    assert client.get(f'/api/v1/ielts/mocks/{first["id"]}').status_code == 404
    # Looked at, listed, opened or answered after its day, it is let go the same way.
    for path, method in (('', 'get'), ('/reading/start', 'post'), ('/reading/submit', 'post')):
        data = started(client)
        IeltsMock.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        url = f'/api/v1/ielts/mocks/{data["id"]}{path}'
        assert (client.get(url) if method == 'get' else post(client, url, {})).status_code in (404, 409)
        assert not IeltsMock.objects.exists()
    started(client)
    IeltsMock.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    assert client.get('/api/v1/ielts/mocks').json()['mocks'] == [] and started(client)['status'] == 'reading'


def test_a_mock_over_the_weeks_end_is_counted_once_in_its_own_week(shown, model, bank):
    owner = student_account()
    client = login(owner)
    data = started(client)
    monday, _ = week_bounds()
    # Started two hours before this week began, still being taken now.
    IeltsMock.objects.update(created_at=monday - timedelta(hours=2), expires_at=timezone.now() + timedelta(hours=1))
    last_week = monday - timedelta(hours=1)
    assert ai_documents_this_week(owner) == 0 and ai_documents_this_week(owner, last_week) == 1
    model[1].extend([answer(), answer()])
    assert handed_in(client, data)['status'] == 'done'
    assert ai_documents_this_week(owner) == 0 and ai_documents_this_week(owner, last_week) == 1


@pytest.mark.parametrize('how', ['worker_interrupted', 'canceled'])
def test_a_mock_whose_marking_stopped_can_be_marked_again_at_once(shown, model, bank, settings, how):
    settings.LOCAL_SYNC_JOBS = False
    owner = student_account()
    client = login(owner)
    data = started(client)
    waiting = handed_in(client, data)
    assert waiting['status'] == 'scoring'
    cancel_job(owner, waiting['job_id']) if how == 'canceled' else settle_job(waiting['job_id'], 'failed', error_code=how)
    if how == 'canceled':
        assert client.get(f'/api/v1/ielts/mocks/{data["id"]}').json()['status'] == 'failed'
    again = post(client, f'/api/v1/ielts/mocks/{data["id"]}/again', {})
    assert again.status_code == 200 and again.json()['status'] == 'scoring' and ai_documents_this_week(owner) == 1
    # The first job, still running somewhere, cannot finish the mock under the second.
    with pytest.raises(DomainError, match='version_conflict'):
        execution.execute(Job.objects.get(pk=waiting['job_id']), settings.PRIVATE_STORAGE_ROOT)
    model[1].extend([answer(), answer()])
    assert execute_job(again.json()['job_id']).status == 'succeeded'
    assert client.get(f'/api/v1/ielts/mocks/{data["id"]}').json()['status'] == 'done'


def test_mocks_waiting_for_their_writing_never_hold_back_one_that_is_due(shown, model, bank):
    owner = student_account()
    data = started(login(owner))
    now = timezone.now()
    row = IeltsMock.objects.get(pk=data['id'])
    IeltsMock.objects.bulk_create([IeltsMock(
        account=owner, module='academic', items=row.items, encrypted_answers=row.encrypted_answers, status='writing',
        created_at=now - timedelta(hours=3), expires_at=now + timedelta(hours=21), reading_started_at=now - timedelta(hours=3),
        reading_deadline=now - timedelta(hours=2), reading_done_at=now - timedelta(hours=2)) for _ in range(201)])
    IeltsMock.objects.filter(pk=row.pk).update(status='writing', reading_started_at=now - timedelta(hours=30),
                                               reading_deadline=now - timedelta(hours=29), reading_done_at=now - timedelta(hours=29),
                                               created_at=now - timedelta(hours=30), expires_at=now - timedelta(hours=6))
    assert mocks.finish_due() == 1
    row.refresh_from_db()
    assert row.status == 'done'


def test_a_mocks_chart_is_shown_after_its_item_is_retired(shown, model, bank):
    client = login(student_account())
    data = started(client)
    slug = writing_opened(client, data)['writing']['tasks'][0]['item_slug']
    IeltsItem.objects.filter(slug=slug).update(status='retired')
    assert client.get(f'/api/v1/ielts/library/{slug}/picture').status_code == 200
    assert client.get(f'/api/v1/ielts/library/{slug}/sheet').status_code == 404
    assert login(student_account(6399)).get(f'/api/v1/ielts/library/{slug}/picture').status_code == 404


def test_a_library_file_that_is_missing_is_not_counted(shown, bank):
    owner = student_account()
    item = bank['task2']
    storage.delete(item.pdf_key)
    answered = post(login(owner), f'/api/v1/ielts/library/{item.slug}/sheet/link', {})
    assert answered.status_code == 404 and answered.json()['error']['code'] == 'file_unavailable'
    assert not IeltsDownload.objects.exists() and file_jobs_this_week(owner) == 0


def test_the_result_lists_reading_from_its_first_page_and_holds_a_note_across_paragraphs(shown, model, bank):
    client = login(student_account())
    data = started(client)
    raw = answer()
    raw['criteria']['coherence'] = criterion(6, [issue('who live in it. Firstly, educated people')])
    model[1].extend([raw, answer()])
    done = handed_in(client, data)
    assert done['status'] == 'done', done['error']
    file = Job.objects.get(pk=done['job_id']).artifacts.get().file
    with pdfplumber.open(io.BytesIO(storage.read_bytes(file.object_key))) as document:
        assert 'Reading, question by question' in document.pages[0].extract_text()


def test_deleting_the_history_takes_a_mocks_result_away(shown, model, bank):
    client = login(student_account())
    data = started(client)
    model[1].extend([answer(), answer()])
    done = handed_in(client, data)
    assert client.delete('/api/v1/ielts/attempts').json() == {'deleted': 1}
    assert Job.objects.get(pk=done['job_id']).artifacts.get().file.expires_at <= timezone.now()
