"""A character no font in the file can draw is left off the page: the file says so, and the admin counts it.

The fonts a PDF is set in have no Korean, Chinese, Arabic or Armenian, no
emoji, and Noto Sans not even the arrow → or ≤ ≥. ReportLab draws nothing for
such a character: a test page with a Korean greeting and an Arabic phrase came
out blank where they stood. A category paper already left them out and said
so (`glyphs_dropped` in its file's metadata); now an AI document and a CV say
so too, with the characters, and System health counts the documents of the
period that carry it. The code stays in the file: the web shows a job's codes
to the customer, and nothing they can do brings a character back.
"""
import datetime

import pytest
from django.utils import timezone

from apps.studio.rendering import GLYPHS_DROPPED, render_pdf, undrawable


def document(body, title='Yozuvlar'):
    return {'title': title, 'sections': [{'id': 's1', 'heading': 'Bo‘lim', 'body': body, 'notes': ''}],
            'questions': [], 'citations': []}


def test_a_document_says_which_characters_no_font_could_draw(tmp_path):
    made = render_pdf(document('Koreyscha salom: 안녕. Arabcha: بسم. Arman harfi: պ. Reaksiya: A → B.'),
                      tmp_path / 'scripts.pdf', 'uz')
    assert made['metadata']['warnings'] == [GLYPHS_DROPPED]
    assert {'안', '녕', 'ب', 'պ', '→'} <= set(made['metadata']['dropped_chars'])


@pytest.mark.parametrize('body', [
    'O‘zbekcha matn: taʼlim, g‘oya — № 5, 3,5 foiz, “iqtibos”, «qo‘shtirnoq»…',
    'Русский текст с ё, узбекская кириллица: ҳ қ ғ ў.',
    'Greek letters λ, Δ, π, CO₂ and H₂O, 25 °C, x² × 3 ± 1.',
], ids=['uzbek-latin', 'cyrillic', 'greek-and-science'])
def test_what_the_font_draws_raises_nothing(tmp_path, body):
    made = render_pdf(document(body), tmp_path / 'plain.pdf', 'uz')
    assert 'warnings' not in made['metadata'] and 'dropped_chars' not in made['metadata']


def test_the_brand_line_is_read_too_and_only_twenty_characters_are_kept(tmp_path):
    made = render_pdf(document('Oddiy matn.'), tmp_path / 'brand.pdf', 'uz', style={'brand_name': '한국 학원'})
    assert made['metadata']['warnings'] == [GLYPHS_DROPPED]
    many = render_pdf(document(''.join(chr(code) for code in range(0x4E00, 0x4E40))), tmp_path / 'many.pdf', 'en')
    assert len(many['metadata']['dropped_chars']) == 20


@pytest.mark.parametrize('text', ['안' * 60000, 'a' * 60000, '​  \t\n' * 10000])
def test_reading_a_long_text_for_undrawable_characters_takes_linear_time(text):
    import time
    start = time.perf_counter()
    undrawable([text])
    assert time.perf_counter() - start < 0.5


def test_spaces_and_control_characters_are_never_counted():
    assert undrawable(['a​b c⁠d﻿e\t\nf']) == []


def test_a_cv_file_says_so(tmp_path):
    from apps.studio.cv.content import SECTION_IDS
    from apps.studio.cv.render import render_cv
    from tests.test_cv_content import written
    sections = written('en')
    sections['skills'] = {'items': [{'label': 'Languages at work', 'text': 'Korean (한국어), English', 'value': ''}]}
    content = {'title': 'Dilnoza Karimova', 'questions': [], 'citations': [],
               'sections': [{'id': sid, 'heading': '', 'body': '', 'items': [], **sections.get(sid, {})}
                            for sid in SECTION_IDS]}
    made = render_cv(content, tmp_path / 'cv.pdf', 'en')
    assert GLYPHS_DROPPED in made['metadata']['warnings']
    assert '한' in made['metadata']['dropped_chars']


@pytest.mark.django_db
def test_a_cv_job_keeps_the_code_in_its_file_and_system_health_counts_it(settings, monkeypatch):
    """The customer is never shown the code; staff see the document counted on System health."""
    from apps.studio.domain import CV, create_draft
    from operations.i18n import CATALOGS
    from operations.integrations import save_config
    from operations.metrics import glyph_documents, system_snapshot
    from tests.test_cv_content import made, reply, written
    from tests.test_operations import filters, staff_client
    from tests.test_platform import account
    from tests.test_provider_contract import CONFIG
    from tests.test_provider_optimization import transport
    from tests.test_studio import paid
    settings.DEBUG = True
    customer = paid(settings, account())
    save_config('ai', {'mode': 'openai', 'model': CONFIG['model'], 'api_key': 'sk-offline-test-only'})
    sections = written('en')
    sections['skills'] = {'items': [{'label': 'Languages at work', 'text': 'Korean (한국어), English', 'value': ''}]}
    transport(monkeypatch, lambda body, number: reply(body, sections, design='classic_navy'))
    brief = ('Dilnoza Karimova, data analyst in Tashkent. Phone +998 90 123 45 67. Senior analyst at Example Retail '
             'since 03.2022. Languages: Korean (한국어), English.')
    draft = create_draft(customer, {'feature_id': CV, 'prompt': brief, 'output_locale': 'en'})
    job = made(customer, draft)
    assert GLYPHS_DROPPED not in (job.warnings or [])
    assert GLYPHS_DROPPED in job.artifacts.get(role='user_document').file.metadata['warnings']
    today = timezone.now().date()
    period = {'environment': 'development', 'date_from': str(today - datetime.timedelta(days=1)),
              'date_to': str(today + datetime.timedelta(days=2))}
    assert glyph_documents(filters(**period)) == 1
    assert system_snapshot(filters(**period))['glyphs_dropped'] == 1
    assert glyph_documents(filters(**{**period, 'environment': 'production'})) == 0
    client, _ = staff_client()
    page = client.get('/ops/system').content.decode()
    assert any(CATALOGS[locale]['glyphs_dropped'] in page for locale in CATALOGS)
