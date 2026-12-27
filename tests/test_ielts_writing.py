"""The IELTS essay check (apps/ielts): band maths, scoring checks, the report, reads, the API and its counting."""
import copy
import io
import json
import uuid
from datetime import timedelta
from decimal import Decimal

import pdfplumber
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone
from PIL import Image

from apps.core import storage
from apps.core.allowance import ai_documents_this_week, quote_kind
from apps.core.errors import DomainError
from apps.core.identity import resolve_account
from apps.core.models import Job
from apps.core.services import cancel_job, cleanup_expired, execute_job, settle_job, upload_file
from apps.ielts import access, bands, bench, model_call, reads, report, validate, writing
from apps.ielts.features import AI_IDS, WRITING
from apps.ielts.kinds import TASK2
from apps.ielts.models import IeltsAttempt, IeltsEssayRead, IeltsItem, IeltsProfile
from apps.ielts.validate import words
from apps.studio.domain import unpack

pytestmark = pytest.mark.django_db

QUESTION = ('Some people believe that university education should be free for all students. Others think students '
            'should pay. Discuss both views and give your own opinion.')
ESSAY = (
    'Nowadays many people think that university education should be free for everyone. In my opinion, goverment '
    'should pay for it because it is benefit for the society and for the people who live in it.\n\n'
    'Firstly, educated people can find better jobs and they pays more taxes. For example in my country many '
    'graduates works in banks and IT companies, and they help the economy to grow every year.\n\n'
    'Secondly, some students cannot afford to study. If the education is free, more poor students can go to '
    'university and change there life. This is fair because talent does not depend on money.\n\n'
    'On the other hand, some people say that students should pay because they get the most benefit. They also '
    'think that free places make universities crowded and the quality of teaching becomes lower. In addition, '
    'taxpayers who never studied at a university would pay for other people, which some of them see as unfair. '
    'These arguments are serious, and a government that pays for education must also make sure that the money is '
    'spent well, that teachers are paid properly and that buildings and libraries are good enough for every student. '
    'Without this, free education could become cheap education, and nobody would benefit from that.\n\n'
    'In conclusion, I strongly believe that the government should pay for university education, because it helps '
    'both students and the country, although the number of places should be planned carefully. A fair system would '
    'also ask graduates who earn high salaries to give something back later.')


def account(uid=6100, locale='en'):
    return resolve_account({'id': uid, 'first_name': 'Student', 'language_code': locale}, is_test=True)


def login(owner):
    client = Client()
    session = client.session
    session['customer_account_id'] = str(owner.id)
    session.save()
    return client


def post(client, path, data, **headers):
    return client.post(path, json.dumps(data), content_type='application/json', **headers)


def criterion(band, issues=()):
    return {'band': band, 'reasons': ['A clear reason.', 'Another reason.'], 'issues': list(issues)}


def issue(quote, correction='better words', explanation='Why it is wrong.'):
    return {'quote': quote, 'correction': correction, 'explanation': explanation}


def answer(task=6, coherence=6, lexical=6, grammar=7, **changes):
    value = {
        'criteria': {
            'task': criterion(task, [issue('In my opinion, goverment should pay for it', 'Discuss both views first')]),
            'coherence': criterion(coherence, [issue('This is fair because talent does not depend on money.')]),
            'lexical': criterion(lexical, [issue('goverment', 'government'), issue('change there life', 'change their lives'),
                                           issue('words the student never wrote')]),
            'grammar': criterion(grammar, [issue('they pays more taxes', 'they pay more taxes'),
                                           issue('many graduates works', 'many graduates work')]),
        },
        'fix_first': ['Discuss the other view fully.', 'Check subject–verb agreement.', 'Develop each example.'],
        'vocabulary': [{'used': 'poor students', 'better': 'students from low-income families',
                        'example': 'Free tuition helps students from low-income families.'},
                       {'used': 'never in the essay', 'better': 'x', 'example': 'x'}],
        'rewrite': ['It is often argued that tuition should be free.', 'Those who favour fees point out...'],
        'summary': 'A clear position held back by agreement errors.',
        'progress': [], 'flags': {'off_topic': False, 'memorised': False, 'not_english': False},
    }
    value.update(changes)
    return value


@pytest.fixture
def shown(monkeypatch):
    """IELTS shown to everyone."""
    monkeypatch.setattr(access, 'available', lambda account: account is not None)


@pytest.fixture
def model(monkeypatch):
    """The model's answers, in order (an exception is raised); every call recorded."""
    calls, answers = [], []
    monkeypatch.setattr(model_call, 'config', lambda: {'mode': 'openai', 'model': 'test-model', 'api_key': 'test-key'})

    def call(settings, **kwargs):
        calls.append(kwargs)
        reply = answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return copy.deepcopy(reply)
    monkeypatch.setattr(model_call, 'call', call)
    return calls, answers


def published_task2(slug='free-university'):
    key = f'ielts/{uuid.uuid4()}/sheet.pdf'
    storage.write(key, b'%PDF-1.4 practice sheet', 'application/pdf')
    return IeltsItem.objects.create(slug=slug, kind=TASK2, module='both', band_low=Decimal('6'), band_high=Decimal('7'),
                                    topic='education', title='Free university', status='published',
                                    content={'question': QUESTION}, pdf_key=key, published_at=timezone.now())


# ------------------------------------------------------------------ bands


@pytest.mark.parametrize('values,expected', [
    ((6, 6, 6, 6), '6.0'), ((6, 6, 6, 7), '6.5'), ((6, 6, 7, 7), '6.5'), ((6, 7, 7, 7), '7.0'),
    ((5, 6, 6, 6), '6.0'), ((5, 5, 5, 6), '5.5'), ((4, 5, 5, 5), '5.0'), ((9, 9, 9, 8), '9.0'), ((0, 0, 0, 1), '0.5'),
])
def test_a_tasks_band_is_the_mean_rounded_to_the_half_band_up(values, expected):
    assert bands.text(bands.mean(values)) == expected


def test_a_full_paper_counts_task_2_twice():
    # (6 + 2 × 8) / 3 = 7.33 and (8 + 2 × 6) / 3 = 6.67: the same bands, a band apart.
    assert bands.text(bands.paper(6, 8)) == '7.5' and bands.text(bands.paper(8, 6)) == '6.5'


def test_only_whole_bands_from_0_to_9_are_taken_from_the_model():
    assert [bands.whole(value) for value in (0, 6, 9, 10, -1, 6.5, '6', True)] == [0, 6, 9, None, None, None, None, None]


# ------------------------------------------------------------------ the checks after the model


def settled(raw=None, essay=ESSAY, task='task2', language='en', **extra):
    return writing.settle(raw or answer(), task=task, essay=essay, words=words(essay), language=language,
                          question=QUESTION, **extra)


def test_quotes_must_be_in_the_essay_and_each_mistake_is_marked_once():
    result = settled()
    notes = [issue for criterion in result['criteria'] for issue in criterion['issues']]
    for note in notes:
        assert ESSAY[note['start']:note['end']] == note['quote']
    # A quote the essay does not hold is dropped, and so is the clause around "goverment": the narrower note wins.
    assert result['quotes'] == {'kept': 5, 'dropped': 2}
    assert 'goverment' in [note['quote'] for note in notes]
    assert sorted(note['n'] for note in notes) == [1, 2, 3, 4, 5]
    ordered = sorted(notes, key=lambda note: note['n'])
    assert [note['start'] for note in ordered] == sorted(note['start'] for note in notes)
    assert [entry['used'] for entry in result['vocabulary']] == ['poor students']


def test_quotes_are_found_across_spaces_quote_marks_and_case():
    essay = 'It’s  clear that\nthe GOVERMENT should act.'
    assert writing.find(essay, "it's clear that the goverment") == (0, 30)
    assert writing.find(essay, 'not there') is None


def test_the_overall_band_is_computed_never_taken():
    result = settled(answer(task=6, coherence=6, lexical=6, grammar=7))
    assert result['overall'] == '6.5' and [c['band'] for c in result['criteria']] == [6, 6, 6, 7]


def test_a_band_outside_0_to_9_fails_the_check():
    with pytest.raises(DomainError) as refused:
        settled(answer(task=11))
    assert refused.value.code == 'provider_failed'


@pytest.mark.parametrize('count,cut,task_band', [(250, 0, 6), (210, 1, 5), (150, 2, 4)])
def test_an_answer_under_the_tasks_words_loses_task_bands(count, cut, task_band):
    essay = ' '.join(['Universities'] + ['should'] * (count - 2) + ['grow.'])
    result = writing.settle(answer(task=6), task='task2', essay=essay, words=count, language='en', question=QUESTION)
    assert result['under_length'] == cut and result['criteria'][0]['band'] == task_band


def test_explanations_come_in_the_students_language_and_uzbek_in_latin():
    raw = answer()
    raw['criteria']['grammar']['issues'][0]['explanation'] = 'Ega va kesim moslashmagan: «they pay» бўлиши керак.'
    raw['summary'] = 'Яхши иш.'
    result = settled(raw, language='uz')
    grammar = result['criteria'][3]['issues']
    assert all('бўл' not in note['explanation'] for note in grammar)
    assert result['summary'] == 'Yaxshi ish.'


def test_english_only_fields_drop_cyrillic():
    raw = answer()
    raw['rewrite'] = ['A good paragraph.', 'Плохой абзац.']
    assert settled(raw)['rewrite'] == ['A good paragraph.']


def test_english_is_told_from_other_languages():
    assert writing.english(ESSAY)
    assert not writing.english('Bugun men universitetga bordim va u yerda ko‘p narsalarni o‘rgandim.')
    assert not writing.english('Сегодня я ходил в университет и узнал много нового.')


# ------------------------------------------------------------------ the report


def test_the_report_draws_the_bands_the_essay_and_the_disclaimer():
    result = settled(previous={'overall': '5.5', 'scores': {}}, target=Decimal('7.0'))
    pdf, pages, missing = report.draw(result, ESSAY)
    assert missing == [] and pages >= 2
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        assert len(document.pages) == pages
        text = '\n'.join(page.extract_text() for page in document.pages)
    assert 'Estimated band. Not an official IELTS score.' in text
    assert '6.5' in text and 'Task Response' in text and 'goverment' in text and 'government' in text
    assert '5.5 → 6.5' in text


def test_characters_the_fonts_cannot_draw_are_shown_as_question_marks_keeping_offsets():
    essay = ESSAY.replace('Nowadays', 'Nowadays 😀')
    result = settled(essay=essay)
    _, essay_safe, missing = report.safe(result, essay)
    assert missing == ['😀'] and len(essay_safe) == len(essay)
    pdf, _, missing = report.draw(result, essay)
    assert missing == ['😀'] and pdf.startswith(b'%PDF')


@pytest.mark.parametrize('language', ['uz', 'ru'])
def test_the_report_heads_are_in_the_students_language(language):
    pdf, _, _ = report.draw(settled(language=language), ESSAY)
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        text = document.pages[0].extract_text()
    assert report.LABELS[language]['fix_first'] in text


# ------------------------------------------------------------------ quoting and running a check


def test_nothing_answers_unless_ielts_is_shown(monkeypatch):
    owner = account()
    client = login(owner)
    assert client.get('/api/v1/ielts/config').json() == {'available': False}
    refused = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY})
    assert refused.status_code == 409 and refused.json()['error']['code'] == 'feature_unavailable'
    assert client.get('/api/v1/ielts/library').status_code == 409


@pytest.mark.parametrize('essay,code', [
    ('Too short to check, only a few words here.', 'ielts_essay_too_short'),
    ('Bugun men universitetga bordim va u yerda ko‘p narsalarni o‘rgandim. ' * 8, 'ielts_essay_not_english'),
    ('', 'ielts_essay_required'),
])
def test_an_essay_that_cannot_be_checked_is_refused_before_anything_is_counted(shown, model, essay, code):
    owner = account()
    response = post(login(owner), '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': essay})
    assert response.json()['error']['code'] == code
    assert not IeltsAttempt.objects.exists() and model[0] == []


def test_a_check_is_quoted_then_run_as_a_job_and_counted_as_an_ai_document(shown, model):
    calls, answers = model
    owner = account()
    IeltsProfile.objects.create(account=owner, target_band=Decimal('7.0'), feedback_language='ru')
    client = login(owner)
    quoted = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY})
    assert quoted.status_code == 201, quoted.json()
    data = quoted.json()
    assert data['feature_id'] == WRITING and data['words'] == words(ESSAY) and data['warnings'] == []
    attempt = IeltsAttempt.objects.get(pk=data['attempt_id'])
    assert attempt.status == 'quoted' and attempt.feedback_language == 'ru' and attempt.target_band == Decimal('7.0')
    # The essay is held encrypted and never in the quote.
    assert b'goverment' not in bytes(attempt.encrypted_input) and 'goverment' not in json.dumps(data)
    answers.append(answer())
    ran = post(client, '/api/v1/jobs', {'quote_id': data['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-check-0001')
    assert ran.status_code == 201, ran.json()
    job = Job.objects.get(pk=ran.json()['id'])
    assert job.status == 'succeeded', job.error_code
    [artifact] = job.artifacts.select_related('file')
    assert artifact.file.name.startswith('IELTS-Writing-Task-2-band-6') and artifact.file.name.endswith('.pdf')
    assert 'goverment' not in json.dumps(artifact.file.metadata)
    attempt.refresh_from_db()
    assert attempt.status == 'done' and attempt.overall == Decimal('6.5') and attempt.job_id == job.id
    assert attempt.scores == {'task': 6, 'coherence': 6, 'lexical': 6, 'grammar': 7}
    assert calls[0]['feature'] == WRITING
    assert calls[0]['job'] == job
    assert 'Russian' in calls[0]['instructions']
    assert ESSAY in calls[0]['text']
    assert quote_kind(job.quote) == 'ai_document' and ai_documents_this_week(owner) == 1
    detail = client.get(f'/api/v1/ielts/attempts/{attempt.pk}').json()
    assert detail['overall'] == '6.5' and detail['essay'] == ESSAY and detail['feedback']['criteria'][0]['band'] == 6
    listed = client.get('/api/v1/ielts/attempts').json()['attempts']
    assert [row['id'] for row in listed] == [str(attempt.pk)] and 'essay' not in listed[0]


def test_a_failed_check_is_not_counted_and_says_so(shown, model):
    calls, answers = model
    owner = account()
    client = login(owner)
    data = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY}).json()
    answers.extend([answer(task=12), answer(task=12)])
    job = Job.objects.get(pk=post(client, '/api/v1/jobs', {'quote_id': data['quote_id']},
                                  HTTP_IDEMPOTENCY_KEY='ielts-check-0002').json()['id'])
    assert job.status == 'failed' and job.error_code == 'provider_failed' and len(calls) == 2
    assert IeltsAttempt.objects.get(pk=data['attempt_id']).status == 'failed'
    assert ai_documents_this_week(owner) == 0


def test_a_rewrite_is_compared_with_the_last_check(shown, model):
    calls, answers = model
    owner = account()
    client = login(owner)
    first = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY}).json()
    answers.append(answer(task=5, coherence=5, lexical=6, grammar=6))
    post(client, '/api/v1/jobs', {'quote_id': first['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-check-0003')
    second = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY,
                                                          'previous_attempt_id': first['attempt_id']}).json()
    answers.append(answer())
    post(client, '/api/v1/jobs', {'quote_id': second['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-check-0004')
    assert 'Earlier attempt at this answer: overall 5.5' in calls[1]['text']


def test_a_library_question_is_used_as_the_bank_wrote_it(shown, model):
    owner = account()
    item = published_task2()
    data = post(login(owner), '/api/v1/ielts/writing/quote', {'task': 'task2', 'item_slug': item.slug, 'essay_text': ESSAY}).json()
    attempt = IeltsAttempt.objects.get(pk=data['attempt_id'])
    assert attempt.item == item and unpack(attempt.encrypted_input)['question'] == QUESTION
    wrong = post(login(owner), '/api/v1/ielts/writing/quote', {'task': 'task1_general', 'item_slug': item.slug,
                                                                'essay_text': ESSAY}).json()
    assert wrong['error']['code'] == 'not_found'


def test_a_quote_whose_attempt_changed_is_refused_at_submission(shown, model):
    owner = account()
    client = login(owner)
    data = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY}).json()
    IeltsAttempt.objects.filter(pk=data['attempt_id']).delete()
    refused = post(client, '/api/v1/jobs', {'quote_id': data['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-check-0005')
    assert refused.json()['error']['code'] == 'version_conflict'


def test_the_essay_check_and_the_mock_exam_run_on_the_ai_lane():
    from apps.core.management.commands.runworker import lane_features
    from apps.ielts.features import MOCK
    assert {WRITING, MOCK} <= set(lane_features('ai')) and AI_IDS == {WRITING, MOCK}


# ------------------------------------------------------------------ reads


def jpeg():
    stream = io.BytesIO()
    Image.new('RGB', (900, 1200), 'white').save(stream, 'JPEG')
    return stream.getvalue()


def test_a_typed_file_is_read_without_the_model(shown, model):
    owner = account()
    asset = upload_file(owner, SimpleUploadedFile('essay.txt', ESSAY.encode()), 'web', purpose='ielts_essay')
    response = post(login(owner), '/api/v1/ielts/essay-reads', {'input_ids': [str(asset.pk)]})
    assert response.status_code == 201, response.json()
    data = response.json()
    assert data['status'] == 'done' and data['text'] == ESSAY and data['words'] == words(ESSAY) and model[0] == []
    assert b'goverment' not in bytes(IeltsEssayRead.objects.get().encrypted_result)


def test_photos_are_copied_by_the_model_and_confirmed_by_the_student(shown, model):
    calls, answers = model
    owner = account()
    pages = [upload_file(owner, SimpleUploadedFile(f'page-{n}.jpg', jpeg()), 'web', purpose='ielts_essay') for n in (1, 2)]
    answers.append({'text': 'My first page of [?] writing.\n\n\n\nSecond   page.  ', 'not_writing': False})
    client = login(owner)
    data = post(client, '/api/v1/ielts/essay-reads', {'input_ids': [str(page.pk) for page in pages]}).json()
    assert data['status'] == 'done' and data['text'] == 'My first page of [?] writing.\n\nSecond   page.' and data['unreadable'] == 1
    images = [part for part in calls[0]['content'] if part['type'] == 'input_image']
    assert len(images) == 2 and images[0]['detail'] == 'high' and calls[0]['stage'] == 'ielts_read'
    assert calls[0]['account'] == owner and 'Never correct' in calls[0]['instructions']
    assert client.get(f'/api/v1/ielts/essay-reads/{data["id"]}').json()['text'] == data['text']
    # The student's corrected text is what is checked, never the read itself.
    corrected = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'read_id': data['id'],
                                                             'essay_text': ESSAY}).json()
    assert unpack(IeltsAttempt.objects.get(pk=corrected['attempt_id']).encrypted_input)['essay'] == ESSAY


def test_a_picture_without_writing_fails_its_read(shown, model):
    owner = account()
    photo = upload_file(owner, SimpleUploadedFile('cat.jpg', jpeg()), 'web', purpose='ielts_essay')
    model[1].append({'text': '', 'not_writing': True})
    data = post(login(owner), '/api/v1/ielts/essay-reads', {'input_ids': [str(photo.pk)]}).json()
    assert data['status'] == 'failed' and data['error'] == 'ielts_not_writing' and data['text'] is None


def test_reads_are_limited_and_typed_files_go_alone(shown, model):
    owner = account()
    typed = upload_file(owner, SimpleUploadedFile('essay.txt', ESSAY.encode()), 'web', purpose='ielts_essay')
    photo = upload_file(owner, SimpleUploadedFile('page.jpg', jpeg()), 'web', purpose='ielts_essay')
    client = login(owner)
    mixed = post(client, '/api/v1/ielts/essay-reads', {'input_ids': [str(typed.pk), str(photo.pk)]}).json()
    assert mixed['error']['code'] == 'ielts_read_mixed'
    for _ in range(reads.DAILY):
        IeltsEssayRead.objects.create(account=owner, input_ids=[str(typed.pk)], status='done')
    limited = post(client, '/api/v1/ielts/essay-reads', {'input_ids': [str(typed.pk)]})
    assert limited.status_code == 429 and limited.json()['error']['code'] == 'ielts_read_limit'


def test_a_read_left_by_a_stopped_reader_is_queued_again_then_failed():
    owner = account()
    row = IeltsEssayRead.objects.create(account=owner, input_ids=[], status='reading', attempts=1,
                                        lease_expires_at=timezone.now() - timedelta(seconds=1))
    assert reads.sweep() == 1 and IeltsEssayRead.objects.get(pk=row.pk).status == 'queued'
    IeltsEssayRead.objects.filter(pk=row.pk).update(status='reading', attempts=reads.MAX_ATTEMPTS,
                                                     lease_expires_at=timezone.now() - timedelta(seconds=1))
    reads.sweep()
    row.refresh_from_db()
    assert row.status == 'failed' and row.error == 'reader_interrupted'


def test_the_queue_serves_the_account_waiting_longest_first():
    first, second = account(6201), account(6202)
    old = timezone.now() - timedelta(minutes=1)
    IeltsEssayRead.objects.create(account=first, input_ids=[], status='done', started_at=timezone.now())
    a = IeltsEssayRead.objects.create(account=first, input_ids=[], created_at=old)
    b = IeltsEssayRead.objects.create(account=second, input_ids=[], created_at=old + timedelta(seconds=1))
    order, reading = reads.queue()
    assert [row.pk for row in order] == [b.pk, a.pk] and reading == 0
    assert reads.claim().pk == b.pk


def test_an_essay_upload_takes_photos_and_text_and_no_file_tool_takes_it():
    owner = account()
    assert upload_file(owner, SimpleUploadedFile('page.webp', jpeg()), 'web', purpose='ielts_essay').metadata['kind'] == 'image'
    with pytest.raises(DomainError) as refused:
        upload_file(owner, SimpleUploadedFile('slides.pptx', b'PK\x03\x04'), 'web', purpose='ielts_essay')
    assert refused.value.code in ('unsupported_file', 'unsupported_type')


# ------------------------------------------------------------------ profile, library, history


def test_the_profile_keeps_what_the_student_answered(shown):
    owner = account()
    client = login(owner)
    assert client.get('/api/v1/ielts/profile').json()['onboarded'] is False
    saved = client.put('/api/v1/ielts/profile', json.dumps({'module': 'academic', 'target_band': 7, 'exam_window': 'quarter',
                                                            'onboarded': True}), content_type='application/json').json()
    assert saved == {'module': 'academic', 'target_band': '7.0', 'exam_window': 'quarter', 'feedback_language': None,
                     'onboarded': True}
    refused = client.put('/api/v1/ielts/profile', json.dumps({'target_band': 7.3}), content_type='application/json')
    assert refused.json()['error']['code'] == 'invalid_parameters'
    config = client.get('/api/v1/ielts/config').json()
    assert config['available'] and config['profile']['target_band'] == '7.0' and '6.5' in config['targets']


def test_the_library_lists_published_items_and_serves_their_files(shown):
    owner = account()
    item = published_task2()
    IeltsItem.objects.create(slug='under-review', kind=TASK2, module='both', band_low=6, band_high=7, topic='t',
                             title='Waiting', status='review', content={'question': QUESTION})
    client = login(owner)
    listed = client.get('/api/v1/ielts/library?skill=writing').json()
    assert [row['slug'] for row in listed['items']] == [item.slug] and listed['items'][0]['task'] == 'task2'
    assert client.get(f'/api/v1/ielts/library/{item.slug}').json()['question'] == QUESTION
    sheet = client.get(f'/api/v1/ielts/library/{item.slug}/sheet')
    assert sheet.status_code == 200 and b''.join(sheet.streaming_content).startswith(b'%PDF')
    assert client.get(f'/api/v1/ielts/library/{item.slug}/key').status_code == 404
    assert client.get('/api/v1/ielts/library/under-review').status_code == 404
    assert client.get('/api/v1/ielts/questions/random?task=task2').json()['slug'] == item.slug
    # Only one question: "Another question" still gives it rather than nothing.
    assert client.get(f'/api/v1/ielts/questions/random?task=task2&exclude={item.slug}').json()['slug'] == item.slug


def test_a_library_link_serves_one_file_without_the_session_for_a_few_minutes(shown, monkeypatch):
    from django.core import signing
    from django.test import Client
    owner = account()
    item = published_task2()
    client = login(owner)
    link = post(client, f'/api/v1/ielts/library/{item.slug}/sheet/link', {}).json()
    assert link['name'] == f'{item.slug}.pdf' and link['expires_in'] == 300
    assert link['url'].startswith(f'/api/v1/ielts/library/{item.slug}/sheet?link=')
    anonymous = Client()
    sheet = anonymous.get(link['url'])
    assert sheet.status_code == 200 and b''.join(sheet.streaming_content).startswith(b'%PDF')
    # Telegram Web fetches it from its own page; a download with the session needs no such header.
    assert sheet['Access-Control-Allow-Origin'] == 'https://web.telegram.org'
    assert 'Access-Control-Allow-Origin' not in client.get(link['url'].split('?')[0])
    # That file alone: not the key, not without the link, not a changed link.
    token = link['url'].split('link=')[1]
    assert anonymous.get(f'/api/v1/ielts/library/{item.slug}/key?link={token}').status_code == 401
    assert anonymous.get(f'/api/v1/ielts/library/{item.slug}/sheet').status_code == 401
    assert anonymous.get(link['url'] + 'x').status_code == 401
    assert post(client, f'/api/v1/ielts/library/{item.slug}/key/link', {}).status_code == 404
    assert post(client, '/api/v1/ielts/library/under-review/sheet/link', {}).status_code == 404
    # It stops when old, and when the account signs out everywhere.
    later = timezone.now().timestamp() + 301
    monkeypatch.setattr(signing.time, 'time', lambda: later)
    assert anonymous.get(link['url']).status_code == 401
    monkeypatch.undo()
    owner.auth_version += 1
    owner.save(update_fields=['auth_version'])
    assert anonymous.get(link['url']).status_code == 401


def test_history_is_the_students_own_and_deleted_with_one_request(shown, model):
    owner, other = account(6301), account(6302)
    data = post(login(owner), '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY}).json()
    model[1].append(answer())
    post(login(owner), '/api/v1/jobs', {'quote_id': data['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-check-0006')
    assert login(other).get(f'/api/v1/ielts/attempts/{data["attempt_id"]}').status_code == 404
    assert login(other).get('/api/v1/ielts/attempts').json()['attempts'] == []
    response = login(owner).delete('/api/v1/ielts/attempts')
    assert response.json() == {'deleted': 1} and not IeltsAttempt.objects.exists()


def test_an_account_being_deleted_takes_its_ielts_history(shown, model):
    owner = account()
    data = post(login(owner), '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY}).json()
    IeltsProfile.objects.create(account=owner, module='general')
    assert IeltsAttempt.objects.filter(pk=data['attempt_id']).exists()
    login(owner).delete('/api/v1/me')
    assert not IeltsAttempt.objects.exists() and not IeltsProfile.objects.exists()


def test_old_reads_and_unsent_checks_are_cleaned_up():
    owner = account()
    old = timezone.now() - timedelta(days=2)
    IeltsEssayRead.objects.create(account=owner, input_ids=[], created_at=old)
    IeltsEssayRead.objects.create(account=owner, input_ids=[])
    IeltsAttempt.objects.create(account=owner, task='task2', encrypted_input=b'x', created_at=old)
    IeltsAttempt.objects.create(account=owner, task='task2', encrypted_input=b'x', status='done', created_at=old)
    cleanup_expired()
    assert IeltsEssayRead.objects.count() == 1 and list(IeltsAttempt.objects.values_list('status', flat=True)) == ['done']


# ------------------------------------------------------------------ the bench


def test_word_error_rate_counts_edits_over_the_truth():
    assert bench.word_error_rate('I has a cat .', 'I has a cat .') == 0
    assert bench.word_error_rate('I has a cat .', 'I have a cat') == pytest.approx(2 / 5)
    assert bench.word_error_rate('one two three', 'one [?] three') == pytest.approx(1 / 3)


def test_the_writing_bench_passes_only_inside_every_bar():
    teacher = {'overall': 6.5, 'task': 6, 'coherence': 7, 'lexical': 6, 'grammar': 7}
    close = {'overall': '6.5', 'task': 6, 'coherence': 7, 'lexical': 6, 'grammar': 7}
    rows = [{'teacher': teacher, 'model': close, 'kept': 10, 'dropped': 0} for _ in range(9)]
    rows.append({'teacher': teacher, 'model': {**close, 'overall': '5.5', 'task': 5}, 'kept': 10, 'dropped': 0})
    summary = bench.writing_summary(rows, [Decimal('6.5'), Decimal('6.5'), Decimal('7.0')])
    assert summary['within_half_band'] == 0.9 and summary['passed']
    assert not bench.writing_summary(rows, [Decimal('5.5'), Decimal('6.5')])['passed']
    drops = [{**row, 'dropped': 1} for row in rows]
    assert not bench.writing_summary(drops)['checks']['quote_drops']


# ------------------------------------------------------------------ what went wrong once


def essay_pdf(paragraphs, scan=False):
    """A PDF a student typed: each paragraph as a word processor sets it; `scan` adds a page that is only a picture."""
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    stream = io.BytesIO()
    style = ParagraphStyle('typed', fontName='Times-Roman', fontSize=12, leading=18, spaceAfter=12)
    SimpleDocTemplate(stream).build([Paragraph(text, style) for text in paragraphs])
    if not scan:
        return stream.getvalue()
    page = io.BytesIO()
    Image.new('RGB', (800, 1100), 'white').save(page, 'PDF')
    writer, out = PdfWriter(), io.BytesIO()
    for raw in (stream, page):
        for one in PdfReader(raw).pages:
            writer.add_page(one)
    writer.write(out)
    return out.getvalue()


def read_of(owner, *files):
    ids = [str(upload_file(owner, SimpleUploadedFile(name, raw), 'web', purpose='ielts_essay').pk) for name, raw in files]
    return post(login(owner), '/api/v1/ielts/essay-reads', {'input_ids': ids}).json()


def quoted_check(client, essay=ESSAY, **data):
    response = post(client, '/api/v1/ielts/writing/quote', {'task': 'task2', 'question_text': QUESTION, 'essay_text': essay, **data})
    assert response.status_code == 201, response.json()
    return response.json()


def test_words_a_student_ran_together_are_counted_apart():
    count = validate.essay_words
    assert count('I was happy,but they think.They left') == 8
    assert count('In 2020, 1,200 people (3.5 % of them) paid e.g. 40 dollars') == 11
    assert count("I don't, don’t, don`t and don´t") == 6
    assert count('A well-known café in O‘zbekiston, naïve [?] people') == 8
    # The bank's own texts are counted as they were.
    assert words('happy,but') == 1


def test_a_note_is_put_on_the_words_it_quotes():
    essay = 'It will strengthen this important issue, more then before. I think so. But i think not, and it is important.'
    assert essay[slice(*writing.find(essay, 'then'))] == 'then' and writing.find(essay, 'then')[0] == essay.index('then before')
    assert writing.find(essay, 'is important')[0] == essay.rindex('is important')
    assert writing.find(essay, 'i think')[0] == essay.index('i think')
    assert writing.find(essay, 'IT WILL') == (0, 7) and writing.find(essay, 'strength') is None


def test_a_mistake_quoted_across_two_paragraphs_is_marked_in_both():
    raw = answer()
    raw['criteria']['coherence'] = criterion(6, [issue('who live in it. Firstly, educated people', 'Link the two ideas')])
    result = settled(raw)
    [found] = result['criteria'][1]['issues']
    assert '\n\n' in found['quote']
    marked = report._marked(ESSAY, [{**found, 'criterion': 'coherence'}])
    assert len(marked) == ESSAY.count('\n\n') + 1
    assert marked[0].count('<u>') == marked[1].count('<u>') == 1 and '<super>' not in marked[0] and '<super>' in marked[1]
    pdf, _, _ = report.draw(result, ESSAY)
    assert pdf.startswith(b'%PDF')


def test_a_word_the_reader_could_not_read_is_never_the_students_mistake():
    essay = ESSAY.replace('goverment', '[?]')
    assert validate.essay_words(essay) == validate.essay_words(ESSAY)
    raw = answer()
    raw['criteria']['lexical'] = criterion(6, [issue('In my opinion, [?] should', 'x')])
    result = settled(raw, essay)
    assert result['criteria'][2]['issues'] == []
    assert writing.UNREAD in writing.request_text('task2', QUESTION, essay, 250, None, None)
    assert writing.UNREAD not in writing.request_text('task2', QUESTION, ESSAY, 250, None, None)


def test_the_report_holds_a_long_question_arrows_and_the_tasks_own_criterion():
    table = 'The table shows sales.\n' + '\n'.join(f'{year}: {year % 97}' for year in range(1900, 1990))
    raw = answer(flags={'off_topic': True, 'memorised': False, 'not_english': False})
    raw['criteria']['grammar'] = criterion(7, [issue('they pays more taxes', 'they pay', 'pays → pay, since people ≥ 2')])
    result = {**settled(raw, task='task1_academic'), 'question': table}
    pdf, pages, missing = report.draw(result, ESSAY)
    assert missing == []
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        text = '\n'.join(page.extract_text() for page in document.pages)
    assert '1900: ' in text and '1989: ' in text and '→' in text and '≥' in text
    assert 'limits Task Achievement' in ' '.join(text.split()) and 'Task Response' not in text


@pytest.mark.parametrize('raw', [ESSAY.encode('utf-16'), b'\xef\xbb\xbf' + ESSAY.encode(),
                                 ESSAY.replace('free for everyone', 'free, some don’t agree').encode('cp1252')])
def test_a_text_file_is_read_in_the_encoding_it_was_saved_in(shown, model, raw):
    data = read_of(account(), ('essay.txt', raw))
    assert data['status'] == 'done' and data['text'].startswith('Nowadays many people')
    assert '\ufffd' not in data['text'] and '\x00' not in data['text'] and data['text'].count('\n\n') == 4


def test_a_typed_pdf_keeps_its_paragraphs(shown, model):
    data = read_of(account(), ('essay.pdf', essay_pdf(ESSAY.split('\n\n'))))
    assert data['status'] == 'done' and data['text'] == ESSAY and model[0] == []


def test_every_page_sent_is_read(shown, model):
    calls, answers = model
    owner = account()
    first, second = ESSAY.split('\n\n')[:3], ESSAY.split('\n\n')[3:]
    both = read_of(owner, ('1.pdf', essay_pdf(first)), ('2.pdf', essay_pdf(second)))
    assert both['text'] == ESSAY and calls == []
    # With a picture among them, every page goes to be read as a picture, in the order sent.
    for files, pages in (((('1.pdf', essay_pdf(first)), ('2.jpg', jpeg())), 2), ((('all.pdf', essay_pdf(first, scan=True)),), 2)):
        answers.append({'text': ESSAY, 'not_writing': False})
        assert read_of(owner, *files)['status'] == 'done'
        assert len([part for part in calls[-1]['content'] if part['type'] == 'input_image']) == pages


def test_too_many_photos_are_said_to_be_too_many(shown, model):
    data = read_of(account(), *[(f'{n}.jpg', jpeg()) for n in range(5)])
    assert data['error']['code'] == 'ielts_read_pages'


def test_reads_that_failed_on_our_side_are_free_and_deleting_the_history_buys_no_more(shown, model):
    owner = account()
    for _ in range(reads.DAILY):
        IeltsEssayRead.objects.create(account=owner, input_ids=[], status='failed', error='provider_failed')
    assert read_of(owner, ('essay.txt', ESSAY.encode()))['status'] == 'done'
    for _ in range(reads.DAILY - 1):
        IeltsEssayRead.objects.create(account=owner, input_ids=['x'], status='done', words=5, encrypted_result=b'secret')
    assert login(owner).delete('/api/v1/ielts/attempts').status_code == 200
    assert not IeltsEssayRead.objects.filter(encrypted_result__isnull=False).exists()
    assert read_of(owner, ('essay.txt', ESSAY.encode()))['error']['code'] == 'ielts_read_limit'


@pytest.mark.parametrize('band', ['Infinity', 'NaN', 'sNaN', '1e999'])
def test_a_band_that_is_no_number_is_refused(shown, model, band):
    client = login(account())
    assert client.post('/api/v1/ielts/writing/quote', json.dumps({'task': 'task2', 'question_text': QUESTION, 'essay_text': ESSAY,
                       'target_band': band}), content_type='application/json').json()['error']['code'] == 'invalid_parameters'


def test_a_check_waiting_for_its_turn_is_listed_and_not_deleted(shown, model, settings):
    settings.LOCAL_SYNC_JOBS = False
    client = login(account())
    data = quoted_check(client)
    assert client.get('/api/v1/ielts/attempts').json()['attempts'] == []
    job = post(client, '/api/v1/jobs', {'quote_id': data['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-queued-01').json()
    [row] = client.get('/api/v1/ielts/attempts').json()['attempts']
    assert row['status'] == 'scoring' and row['job_id'] == job['id']
    path = f'/api/v1/ielts/attempts/{data["attempt_id"]}'
    assert client.delete(path).json()['error']['code'] == 'ielts_attempt_busy'
    assert client.delete('/api/v1/ielts/attempts').json() == {'deleted': 0}
    model[1].append(answer())
    assert execute_job(job['id']).status == 'succeeded' and client.get(path).json()['status'] == 'done'


@pytest.mark.parametrize('code', ['worker_interrupted', 'canceled'])
def test_a_check_whose_job_stopped_can_be_checked_again_and_deleted(shown, model, settings, code):
    settings.LOCAL_SYNC_JOBS = False
    owner = account()
    client = login(owner)
    data = quoted_check(client)
    job = post(client, '/api/v1/jobs', {'quote_id': data['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-stopped-1').json()
    if code == 'canceled':
        cancel_job(owner, job['id'])
    else:
        IeltsAttempt.objects.filter(pk=data['attempt_id']).update(status='scoring')
        settle_job(job['id'], 'failed', error_code=code)
    _, again, _ = writing.requote(owner, data['attempt_id'])
    assert again.status == 'quoted' and IeltsAttempt.objects.get(pk=data['attempt_id']).status == 'failed'
    assert client.delete(f'/api/v1/ielts/attempts/{data["attempt_id"]}').json() == {'deleted': 1}


def test_deleting_a_check_takes_its_report_away(shown, model):
    client = login(account())
    data = quoted_check(client)
    model[1].append(answer())
    job = Job.objects.get(pk=post(client, '/api/v1/jobs', {'quote_id': data['quote_id']}, HTTP_IDEMPOTENCY_KEY='ielts-deleted-1').json()['id'])
    [artifact] = job.artifacts.select_related('file')
    assert client.delete(f'/api/v1/ielts/attempts/{data["attempt_id"]}').json() == {'deleted': 1}
    artifact.file.refresh_from_db()
    assert artifact.file.expires_at <= timezone.now()
    cleanup_expired()
    assert not storage.local(artifact.file.object_key).is_file()
