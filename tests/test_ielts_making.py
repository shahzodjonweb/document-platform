"""Making the IELTS bank in the background: the queue Admin fills, the launch plan, and the cleanup container's thread."""
import threading
from collections import Counter
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.ielts import generate, launch, making, model_call
from apps.ielts.kinds import CHART, CUE_CARD, KIND_MODULES, LETTER, PART1, READING, TASK2, VOCABULARY
from apps.ielts.models import IeltsItem, IeltsRequest
from operations.models import AuditLog
from tests.test_ielts_bank import examined, part1, staff, task2

pytestmark = pytest.mark.django_db


@pytest.fixture
def model(monkeypatch):
    """The model's answers, in order, as tests/test_ielts_bank.py's; a call with none left fails."""
    calls, answers = [], []
    settings = {'mode': 'openai', 'model': 'test-model', 'api_key': 'test-key'}
    monkeypatch.setattr(model_call, 'config', lambda: settings)

    def call(sent_settings, **kwargs):
        calls.append(kwargs)
        if not answers:
            raise TimeoutError('the model did not answer')
        return answers.pop(0)
    monkeypatch.setattr(model_call, 'call', call)
    return calls, answers


# ---------------------------------------------------------------- the launch plan


def test_the_launch_plan_holds_the_banks_first_items():
    entries = launch.entries()
    assert Counter(entry.kind for entry in entries) == {
        READING: 120, TASK2: 120, CHART: 30, LETTER: 20, PART1: 30, CUE_CARD: 60, VOCABULARY: 24}
    assert len({entry.key for entry in entries}) == len(entries) == 404
    assert len({(entry.kind, entry.topic) for entry in entries}) == len(entries)
    for entry in entries:
        assert len(entry.key) <= 80 and entry.module in KIND_MODULES[entry.kind]
        assert generate.request(entry.kind, entry.module, entry.band, entry.topic, 1, entry.brief)[4] == entry.topic
    reading = [entry for entry in entries if entry.kind == READING]
    assert Counter((entry.module, entry.band) for entry in reading) == {
        (module, band): 20 for module in ('academic', 'general') for band in ('5-6', '6-7', '7-8')}
    # Every essay type in every family, every chart type and every tone, as the plan spreads them.
    assert Counter(entry.brief for entry in entries if entry.kind == TASK2) == {
        brief: 24 for _, brief in launch.ESSAY_BRIEFS}
    assert Counter(entry.brief for entry in entries if entry.kind == CHART) == {
        'Chart type: bar': 8, 'Chart type: line': 8, 'Chart type: pie': 7, 'Chart type: table': 7}
    assert Counter(entry.brief for entry in entries if entry.kind == LETTER) == {
        'Tone: formal': 7, 'Tone: semi_formal': 7, 'Tone: informal': 6}


def test_the_launch_bank_is_queued_once_and_only_what_is_missing_again():
    user = staff()
    assert making.queue_launch(user) == 404
    assert making.queue_launch(user) == 0
    rows = list(IeltsRequest.objects.order_by('created_at'))
    assert [row.plan_key for row in rows] == [entry.key for entry in launch.entries()]
    assert rows[0].kind == READING and rows[0].band_low == Decimal('5') and rows[0].requested_by == user
    assert AuditLog.objects.filter(action='ielts.launch').count() == 1
    # A made item a reviewer rejected, and a request that failed, are made again; the rest stay.
    first, second, third = rows[:3]
    rejected = IeltsItem.objects.create(slug='rejected-one', kind=READING, module='academic', band_low=5, band_high=6,
                                        topic='x', title='x', status='rejected')
    kept = IeltsItem.objects.create(slug='kept-one', kind=READING, module='academic', band_low=5, band_high=6,
                                    topic='y', title='y', status='review')
    IeltsRequest.objects.filter(pk=first.pk).update(status='made', item=rejected)
    IeltsRequest.objects.filter(pk=second.pk).update(status='made', item=kept)
    IeltsRequest.objects.filter(pk=third.pk).update(status='failed', attempts=3, error='TimeoutError')
    assert [entry.key for entry in making.launch_missing()] == [first.plan_key, third.plan_key]
    assert making.queue_launch(user) == 2
    first.refresh_from_db()
    third.refresh_from_db()
    assert (first.status, first.item, third.status, third.attempts, third.error) == ('queued', None, 'queued', 0, '')
    state = making.progress()
    assert state['counts']['queued'] == 403 and state['counts']['made'] == 1
    assert state['launch'] == {'total': 404, 'missing': 0, 'made': 1, 'waiting': 1, 'rejected': 0, 'published': 0}


def test_a_bank_call_is_counted_as_production_spending(monkeypatch):
    """Staff make the bank for no one's account; Admin → AI usage still shows what it cost."""
    import io
    import json as jsonlib

    from apps.studio.models import ProviderAttempt
    reply = {'id': 'resp_bank', 'model': 'gpt-test', 'status': 'completed',
             'usage': {'input_tokens': 120, 'output_tokens': 30},
             'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': '{"ok": true}'}]}]}

    class Sent(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(model_call, '_post', lambda request, timeout: Sent(jsonlib.dumps(reply).encode()))
    schema = {'type': 'object', 'properties': {'ok': {'type': 'boolean'}}, 'required': ['ok'],
              'additionalProperties': False}
    settings = {'mode': 'openai', 'api_key': 'test-key', 'model': 'gpt-test'}
    assert model_call.call(settings, stage='reading', name='bank', instructions='x', text='y', schema=schema,
                           max_output_tokens=100) == {'ok': True}
    row = ProviderAttempt.objects.get()
    assert (row.feature_id, row.environment, row.input_tokens) == ('ielts.bank', 'production', 120)


def test_the_bank_is_made_by_several_makers_each_with_its_own_request():
    assert making.MAKERS >= 2
    user = staff()
    making.queue(TASK2, 'both', '5-8', 'cities', 3, '', user)
    taken = [making.take(), making.take(), making.take()]
    assert len({row.pk for row in taken}) == 3 and making.take() is None


# ---------------------------------------------------------------- the queue


def test_staff_queue_a_few_items_of_one_kind():
    user = staff()
    rows = making.queue(TASK2, 'both', '6-7', '  remote   work ', 3, 'Essay type: discussion', user)
    assert len(rows) == 3 and IeltsRequest.objects.filter(status='queued', topic='remote work').count() == 3
    assert rows[0].brief == 'Essay type: discussion' and rows[0].band_high == Decimal('7')
    assert AuditLog.objects.get(action='ielts.make').after['count'] == 3
    for kind, module, band, count in ((CHART, 'general', '6', 1), (TASK2, 'both', '6.3', 1), (TASK2, 'both', '6', 21)):
        with pytest.raises(making.MakingError):
            making.queue(kind, module, band, 'a topic', count, '', user)
    assert IeltsRequest.objects.count() == 3


def test_the_oldest_request_is_made_and_saved_with_its_item(model):
    calls, answers = model
    user = staff()
    first = making.queue(PART1, 'both', '5-8', 'hometown', 1, '', user)[0]
    making.queue(TASK2, 'both', '5-8', 'transport', 1, 'Essay type: opinion', user)
    answers += [part1(), task2(), examined(8)]
    done = making.run_one()
    assert done.pk == first.pk and done.status == 'made' and done.attempts == 1 and done.item.status == 'review'
    assert 'Topic: hometown' in calls[0]['text']
    second = making.run_one()
    assert second.item.kind == TASK2 and 'Essay type: opinion' in calls[1]['text']
    assert second.item.checks['examiner']['overall'] == '8.0'
    assert making.run_one() is None
    assert IeltsItem.objects.count() == 2


def test_a_failed_call_is_tried_again_then_the_request_fails(model):
    making.queue(PART1, 'both', '5-8', 'hometown', 1, '', staff())
    for attempt in (1, 2):
        row = making.run_one()
        assert (row.status, row.attempts, row.error) == ('queued', attempt, 'TimeoutError: the model did not answer')
    row = making.run_one()
    assert (row.status, row.attempts) == ('failed', 3) and row.finished_at
    assert making.run_one() is None and not IeltsItem.objects.exists()
    assert making.progress()['failures'][0].pk == row.pk


def test_without_an_openai_key_the_queue_waits_untouched():
    row = making.queue(PART1, 'both', '5-8', 'hometown', 1, '', staff())[0]
    assert making.run_one() == 'unset'
    row.refresh_from_db()
    assert (row.status, row.attempts) == ('queued', 0)
    IeltsRequest.objects.all().delete()
    assert making.run_one() is None


def test_a_request_left_by_a_stopped_container_is_taken_again(model):
    calls, answers = model
    row = making.queue(PART1, 'both', '5-8', 'hometown', 1, '', staff())[0]
    now = timezone.now()
    IeltsRequest.objects.filter(pk=row.pk).update(status='making', attempts=1, started_at=now - timedelta(minutes=5))
    assert making.take(now) is None
    taken = making.take(now + making.LEASE)
    assert taken.pk == row.pk and taken.attempts == 2
    IeltsRequest.objects.filter(pk=row.pk).update(attempts=making.MAX_ATTEMPTS, started_at=now - making.LEASE * 2)
    assert making.take(now) is None
    row.refresh_from_db()
    assert row.status == 'failed' and row.error == 'Stopped while being made, too often.'


def test_stopping_takes_back_what_is_not_started():
    user = staff()
    rows = making.queue(PART1, 'both', '5-8', 'hometown', 3, '', user)
    IeltsRequest.objects.filter(pk=rows[0].pk).update(status='making', started_at=timezone.now())
    assert making.stop(user) == 2 and making.stop(user) == 0
    assert Counter(IeltsRequest.objects.values_list('status', flat=True)) == {'making': 1, 'stopped': 2}
    assert AuditLog.objects.filter(action='ielts.stop').count() == 1


def test_the_cleanup_containers_thread_makes_until_it_is_stopped(monkeypatch):
    stopping = threading.Event()
    results = iter([object(), 'unset', None])
    slept = []

    def run_one():
        result = next(results, None)
        if result is None:
            stopping.set()
        return result
    monkeypatch.setattr(making, 'run_one', run_one)
    monkeypatch.setattr(making.time, 'sleep', slept.append)
    making.keep_making(stopping)
    assert slept == [making.UNSET_SECONDS, making.IDLE_SECONDS]
