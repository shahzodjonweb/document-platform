"""Admin → IELTS: reviewing the practice bank and the switch for who sees it."""
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client

from apps.ielts import access
from apps.ielts.kinds import CHART, PART1, READING, TASK2
from apps.ielts.models import IeltsItem, IeltsRequest
from operations.i18n import CATALOGS
from operations.models import AuditLog
from tests.test_ielts_bank import KEYS, item_of
from tests.test_operations import staff_client

pytestmark = pytest.mark.django_db


def test_only_content_managers_operations_and_administrators_open_it():
    assert Client().get('/ops/ielts').url == '/ops/login'
    item = item_of(TASK2)
    for role in ('Analyst', 'Finance', 'Support'):
        client, _ = staff_client(role)
        assert client.get('/ops/ielts').status_code == 403, role
        assert client.get(f'/ops/ielts/{item.id}').status_code == 403, role
        assert client.post(f'/ops/ielts/{item.id}/publish').status_code == 403, role
        nav = client.get('/ops/today').context['nav']
        assert 'ielts' not in {entry['path'] for group in nav for entry in group['items']}
    client, _ = staff_client('Content manager')
    assert client.get('/ops/ielts').status_code == 200
    nav = client.get('/ops/today').context['nav']
    assert 'ielts' in {entry['path'] for group in nav for entry in group['items']}


@pytest.mark.parametrize('locale', ['en', 'uz', 'ru'])
def test_the_list_shows_what_waits_for_review_in_every_language(locale):
    waiting = item_of(READING)
    published = item_of(TASK2, status='published')
    client, _ = staff_client('Operations')
    page = client.get(f'/ops/ielts?lang={locale}')
    html = page.content.decode()
    assert page.status_code == 200
    assert waiting.title in html and published.title not in html
    assert CATALOGS[locale]['ielts_status_review'] in html
    every = client.get(f'/ops/ielts?lang={locale}&bank_status=all')
    assert published.title in every.content.decode()
    # The bank's filters travel with the sidebar links, but never as a filter other pages read.
    tasks = next(entry['url'] for group in every.context['nav'] for entry in group['items'] if entry['path'] == 'jobs')
    assert parse_qs(urlsplit(tasks).query) == {'lang': [locale], 'bank_status': ['all']}
    counts = {row['kind']: row['cells'] for row in page.context['counts']}
    assert counts[READING] == [1, 0, 0, 0] and counts[TASK2] == [0, 1, 0, 0]


def test_the_item_page_shows_the_checks_and_the_content():
    item = item_of(READING)
    item.checks = {**item.checks, 'warnings': ['Passage words: 860 (best 700–900).'],
                   'solver': {'agreed': 13, 'asked': 13, 'disagreements': []}}
    item.save()
    client, _ = staff_client('Content manager')
    html = client.get(f'/ops/ielts/{item.id}').content.decode()
    assert 'Passage words: 860' in html and '13 / 13' in html
    assert KEYS['C'] in html and 'Growing without earth' in html and 'hydroponic' in html


def test_publishing_from_the_page_draws_the_files_and_serves_them_to_staff():
    item = item_of(CHART)
    client, user = staff_client('Content manager')
    response = client.post(f'/ops/ielts/{item.id}/publish?lang=en', {'note': 'Figures checked.'})
    assert response.status_code == 302 and response.url.endswith('saved=publish')
    item.refresh_from_db()
    assert item.status == 'published' and item.reviewed_by == user
    html = client.get(response.url).content.decode()
    assert CATALOGS['en']['ielts_done_publish'] in html and f'/ops/ielts/{item.id}/files/chart' in html
    sheet = client.get(f'/ops/ielts/{item.id}/files/sheet')
    assert sheet.status_code == 200 and sheet['Content-Type'] == 'application/pdf'
    assert b''.join(sheet.streaming_content).startswith(b'%PDF')
    assert client.get(f'/ops/ielts/{item.id}/files/elsewhere').status_code == 404
    assert Client().get(f'/ops/ielts/{item.id}/files/sheet').url == '/ops/login'


def test_a_rejection_needs_a_note_and_a_wrong_step_says_why():
    item = item_of(TASK2)
    client, _ = staff_client('Operations')
    response = client.post(f'/ops/ielts/{item.id}/reject?lang=uz', {'note': ' '})
    assert response.url.endswith('error=note_required')
    assert CATALOGS['uz']['ielts_error_note_required'] in client.get(response.url).content.decode()
    client.post(f'/ops/ielts/{item.id}/reject', {'note': 'Too close to a published question.'})
    item.refresh_from_db()
    assert item.status == 'rejected'
    response = client.post(f'/ops/ielts/{item.id}/retire')
    assert response.url.endswith('error=not_retirable')
    assert client.post(f'/ops/ielts/{item.id}/delete').status_code == 404
    assert AuditLog.objects.filter(action='ielts.reject').count() == 1


def test_only_an_administrator_changes_who_sees_ielts():
    client, _ = staff_client('Content manager')
    page = client.get('/ops/ielts').content.decode()
    assert 'name="audience"' in page and 'disabled' in page.split('data-testid="ielts-switch"')[1].split('</fieldset>')[0]
    assert client.post('/ops/ielts/settings', {'audience': 'everyone'}).status_code == 403
    assert access.audience() == 'off'
    admin, _ = staff_client('Administrator')
    response = admin.post('/ops/ielts/settings?lang=en', {'audience': 'owner'})
    assert response.status_code == 302 and access.audience() == 'owner'
    assert admin.post('/ops/ielts/settings', {'audience': 'friends'}).status_code == 400
    assert AuditLog.objects.filter(action='ielts.settings').count() == 1


def test_the_audit_list_names_ielts_actions():
    for locale in ('en', 'uz', 'ru'):
        for action in ('settings', 'publish', 'reject', 'retire', 'make', 'launch', 'stop'):
            assert CATALOGS[locale][f'audit_ielts_{action}']
    assert not IeltsItem.objects.exists()


def test_only_an_administrator_queues_items_and_a_wrong_request_says_why():
    form = {'kind': TASK2, 'module': 'both', 'band': '6-7', 'topic': 'remote work', 'brief': '', 'count': '2'}
    client, _ = staff_client('Content manager')
    page = client.get('/ops/ielts').content.decode()
    assert CATALOGS['en']['ielts_admin_only'] in page and 'data-testid="ielts-make"' not in page
    for path in ('/ops/ielts/make', '/ops/ielts/launch', '/ops/ielts/stop'):
        assert client.post(path, form).status_code == 403
    assert not IeltsRequest.objects.exists()
    admin, user = staff_client('Administrator')
    response = admin.post('/ops/ielts/make?lang=en', form)
    assert response.status_code == 302 and response.url.endswith('saved=make')
    assert IeltsRequest.objects.filter(kind=TASK2, status='queued', requested_by=user).count() == 2
    page = admin.get(response.url).content.decode()
    assert CATALOGS['en']['ielts_done_make'] in page and 'Queued: <strong>2</strong>' in page
    wrong = admin.post('/ops/ielts/make?lang=uz', {**form, 'kind': CHART, 'topic': 'trains'})
    html = wrong.content.decode()
    assert wrong.status_code == 400 and CATALOGS['uz']['ielts_make_invalid'] in html and 'made for: academic' in html
    assert 'value="trains"' in html and IeltsRequest.objects.count() == 2


def test_the_launch_bank_is_queued_from_the_page_and_the_queue_stopped():
    admin, _ = staff_client('Administrator')
    page = admin.get('/ops/ielts?lang=ru').content.decode()
    assert CATALOGS['ru']['ielts_launch_button'].format(n=308) in page
    response = admin.post('/ops/ielts/launch?lang=ru')
    assert response.url.endswith('saved=launch&n=308')
    page = admin.get(response.url).content.decode()
    assert CATALOGS['ru']['ielts_done_launch'].format(n=308) in page and 'data-testid="ielts-launch"' not in page
    response = admin.post('/ops/ielts/launch?lang=ru')
    assert CATALOGS['ru']['ielts_done_launch_none'] in admin.get(response.url).content.decode()
    response = admin.post('/ops/ielts/stop?lang=ru')
    assert CATALOGS['ru']['ielts_done_stop'] in admin.get(response.url).content.decode()
    assert IeltsRequest.objects.filter(status='stopped').count() == 308
    # Nothing was made, so the whole bank is offered again.
    assert CATALOGS['ru']['ielts_launch_button'].format(n=308) in admin.get('/ops/ielts?lang=ru').content.decode()
    IeltsRequest.objects.filter(plan_key__isnull=False).exclude(
        pk=IeltsRequest.objects.order_by('created_at').first().pk).update(status='queued')
    assert CATALOGS['ru']['ielts_launch_rest'].format(n=1) in admin.get('/ops/ielts?lang=ru').content.decode()


def test_reviewing_goes_on_to_the_next_item_waiting():
    first, second = item_of(TASK2), item_of(PART1)
    client, _ = staff_client('Content manager')
    response = client.post(f'/ops/ielts/{first.id}/publish?lang=en', {'note': ''})
    assert response.url == f'/ops/ielts/{second.id}?lang=en&saved=publish_next'
    assert CATALOGS['en']['ielts_done_publish_next'] in client.get(response.url).content.decode()
    response = client.post(f'/ops/ielts/{second.id}/reject?lang=en', {'note': 'Too easy.'})
    assert response.url == f'/ops/ielts/{second.id}?lang=en&saved=reject'


def test_the_item_page_shows_the_examiners_mark_of_the_model_answer():
    item = item_of(TASK2)
    item.checks = {**item.checks, 'examiner': {'overall': '8.0', 'criteria': {'task': 8, 'coherence': 8, 'lexical': 8,
                                                                              'grammar': 9},
                                               'notes': ['"steady steady" → steady (Repetition.)'], 'summary': 'Strong.'}}
    item.save()
    client, _ = staff_client('Content manager')
    html = client.get(f'/ops/ielts/{item.id}').content.decode()
    assert '<strong>8.0</strong>' in html and 'task 8 · coherence 8 · lexical 8 · grammar 9' in html
    assert 'steady (Repetition.)' in html and CATALOGS['en']['ielts_examiner_notes'] in html
