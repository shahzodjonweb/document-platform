"""Admin → IELTS: reviewing the practice bank and the switch for who sees it."""
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client

from apps.ielts import access
from apps.ielts.kinds import CHART, READING, TASK2
from apps.ielts.models import IeltsItem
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
        for action in ('settings', 'publish', 'reject', 'retire'):
            assert CATALOGS[locale][f'audit_ielts_{action}']
    assert not IeltsItem.objects.exists()
