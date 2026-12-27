"""A mock exam's result as one PDF: a band per skill, Reading by question type and question by question, then each essay's report.

The first page says what the mock was and what it was not (no Listening or
Speaking yet), with a band for each skill taken. Reading lists every
question with the answer given and the key, an explanation under each one
missed. Each Writing task follows as the essay check draws it (report.story),
so the student reads the same marked essay and better version. Labels come in
the student's feedback language; every page says the bands are estimates.
"""
import io

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.core.brand import PRODUCT_NAME

from . import report as essay_report
from .features import TASKS
from .render import ACCENT, RULE, SOFT, WIDTH

TYPE_NAMES = {
    'en': {'tfng': 'True / False / Not Given', 'ynng': 'Yes / No / Not Given', 'headings': 'Matching headings',
           'mcq': 'Multiple choice', 'sentence_completion': 'Sentence completion', 'summary_completion': 'Summary completion',
           'matching_information': 'Matching information', 'short_answer': 'Short answers'},
    'uz': {'tfng': 'True / False / Not Given', 'ynng': 'Yes / No / Not Given', 'headings': 'Sarlavhani topish',
           'mcq': 'Variantli savollar', 'sentence_completion': 'Gapni to‘ldirish', 'summary_completion': 'Xulosani to‘ldirish',
           'matching_information': 'Ma’lumotni topish', 'short_answer': 'Qisqa javoblar'},
    'ru': {'tfng': 'True / False / Not Given', 'ynng': 'Yes / No / Not Given', 'headings': 'Подбор заголовков',
           'mcq': 'Выбор ответа', 'sentence_completion': 'Дополнение предложений', 'summary_completion': 'Дополнение резюме',
           'matching_information': 'Поиск информации', 'short_answer': 'Краткие ответы'},
}
LABELS = {
    'en': {'title': 'IELTS mock exam', 'academic': 'Academic', 'general': 'General Training',
           'estimated': 'Estimated band', 'reading': 'Reading', 'writing': 'Writing', 'listening_speaking':
           'Listening and Speaking are not in this mock yet, so there is no overall band.',
           'type': 'Question type', 'right_count': 'Right', 'raw': '{raw} of {total} right', 'not_taken': 'Not taken', 'by_type': 'Reading by question type',
           'answers': 'Reading, question by question', 'number': 'No.', 'yours': 'Your answer', 'key': 'Answer',
           'right': 'right', 'wrong': 'wrong', 'blank': '(blank)', 'writing_tasks': 'Writing tasks',
           'paper': 'Task 2 counts twice as much as Task 1.', 'too_short': 'Under {minimum} words: not enough to mark.',
           'empty': 'Not answered.', 'words': '{words} words'},
    'uz': {'title': 'IELTS sinov imtihoni', 'academic': 'Academic', 'general': 'General Training',
           'estimated': 'Taxminiy ball', 'reading': 'Reading', 'writing': 'Writing', 'listening_speaking':
           'Listening va Speaking hozircha bu sinovda yo‘q, shuning uchun umumiy ball chiqarilmaydi.',
           'type': 'Savol turi', 'right_count': 'To‘g‘ri', 'raw': '{total} tadan {raw} tasi to‘g‘ri', 'not_taken': 'Topshirilmagan', 'by_type': 'Reading: savol turlari bo‘yicha',
           'answers': 'Reading: har bir savol', 'number': '№', 'yours': 'Javobingiz', 'key': 'To‘g‘ri javob',
           'right': 'to‘g‘ri', 'wrong': 'xato', 'blank': '(bo‘sh)', 'writing_tasks': 'Writing topshiriqlari',
           'paper': 'Task 2 Task 1 dan ikki baravar og‘irroq hisoblanadi.',
           'too_short': '{minimum} so‘zdan kam: baholash uchun yetarli emas.', 'empty': 'Javob yozilmagan.',
           'words': '{words} so‘z'},
    'ru': {'title': 'Пробный экзамен IELTS', 'academic': 'Academic', 'general': 'General Training',
           'estimated': 'Примерный балл', 'reading': 'Reading', 'writing': 'Writing', 'listening_speaking':
           'Listening и Speaking пока не входят в пробный экзамен, поэтому общего балла нет.',
           'type': 'Тип вопроса', 'right_count': 'Верно', 'raw': 'Верно {raw} из {total}', 'not_taken': 'Не сдавался', 'by_type': 'Reading по типам вопросов',
           'answers': 'Reading по вопросам', 'number': '№', 'yours': 'Ваш ответ', 'key': 'Ответ',
           'right': 'верно', 'wrong': 'неверно', 'blank': '(пусто)', 'writing_tasks': 'Задания Writing',
           'paper': 'Task 2 весит вдвое больше, чем Task 1.', 'too_short': 'Меньше {minimum} слов: оценить нельзя.',
           'empty': 'Нет ответа.', 'words': '{words} слов'},
}
GREEN, RED = '#2E7D32', '#C62828'


def texts(result, review):
    """Every piece of text the result draws besides the essays' reports, for the glyph check."""
    found = []
    for entry in (review.get('reading') or {}).get('review', []):
        found += [entry['given'], entry['key'], entry['explanation'], entry.get('text', '')]
    return found


def _skill_cards(result, words, styles):
    p = essay_report._p
    cells = []
    reading, writing = result.get('reading'), result.get('writing')
    for name, part, line in (
            ('reading', reading, words['raw'].format(raw=reading['raw'], total=reading['total']) if reading else ''),
            ('writing', writing, words['paper'] if writing else '')):
        band = part['band'] if part else '–'
        cell = [p(words[name], styles['centre']), Paragraph(essay_report._t(band), styles['band']),
                p(line if part else words['not_taken'], styles['centre'])]
        cells.append(cell)
    card = Table([cells], colWidths=[WIDTH / 2, WIDTH / 2])
    card.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BOX', (0, 0), (-1, -1), 0.6, RULE),
                              ('LINEAFTER', (0, 0), (0, 0), 0.6, RULE), ('BACKGROUND', (0, 0), (-1, -1), SOFT),
                              ('TOPPADDING', (0, 0), (-1, -1), 10), ('BOTTOMPADDING', (0, 0), (-1, -1), 10)]))
    return card


def _table(rows, widths):
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, 0), 0.8, ACCENT),
                               ('LINEBELOW', (0, 1), (-1, -1), 0.3, RULE), ('LEFTPADDING', (0, 0), (-1, -1), 3),
                               ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]))
    return table


def story(result, review, module, language):
    styles = essay_report._styles()
    p, t = essay_report._p, essay_report._t
    words = LABELS.get(language, LABELS['en'])
    types = TYPE_NAMES.get(language, TYPE_NAMES['en'])
    parts = [p(words['title'], styles['title']), p(words[module], styles['meta']),
             _skill_cards(result, words, styles), Spacer(1, 6), p(words['listening_speaking'], styles['muted'])]
    reading = review.get('reading')
    if reading:
        parts.append(p(words['by_type'], styles['h2']))
        parts.append(_table([[p(words['type'], styles['muted']), p(words['right_count'], styles['muted'])]] +
                            [[p(types.get(entry['type'], entry['type']), styles['small']),
                              Paragraph(f'<b>{entry["right"]} / {entry["total"]}</b>', styles['small'])]
                             for entry in reading['by_type']], [WIDTH * 0.75, WIDTH * 0.25]))
        parts += essay_report._over_table(words['answers'], styles)
        rows = [[p(words['number'], styles['muted']), p(words['yours'], styles['muted']), p(words['key'], styles['muted']),
                 p('', styles['muted'])]]
        for entry in reading['review']:
            colour = GREEN if entry['right'] else RED
            mark = f'<font color="{colour}"><b>{t(words["right" if entry["right"] else "wrong"])}</b></font>'
            yours = [p(entry['given'] or words['blank'], styles['small'])]
            if not entry['right'] and entry['explanation']:
                yours.append(p(entry['explanation'], styles['muted']))
            rows.append([p(str(entry['number']), styles['small']), yours, p(entry['key'], styles['small']),
                         Paragraph(mark, styles['small'])])
        parts.append(_table(rows, [WIDTH * 0.08, WIDTH * 0.52, WIDTH * 0.25, WIDTH * 0.15]))
    tasks = (review.get('writing') or {}).get('tasks', [])
    if tasks:
        parts.append(p(words['writing_tasks'], styles['h2']))
        for task in tasks:
            line = f'{TASKS[task["task"]]["label"]}: <b>{t(task["overall"])}</b> · ' + t(words['words'].format(words=task['words']))
            parts.append(Paragraph(line, styles['body']))
            if task['report'] is None:
                parts.append(p(words['empty'] if not task['words'] else
                               words['too_short'].format(minimum=task['min_marked']), styles['muted']))
        for task in tasks:
            if task['report'] is not None:
                parts += [PageBreak(), *essay_report.story(task['report'], task['essay'])]
    return parts


def draw(result, review, module, language):
    """(PDF bytes, pages, characters shown as '?') for a marked mock."""
    from apps.studio.rendering import undrawable
    from apps.studio.cv import fonts
    from .render import SANS
    essay_report._register()
    tasks = (review.get('writing') or {}).get('tasks', [])
    safe_tasks, missing = [], set()
    for task in tasks:
        if task['report'] is not None:
            cleaned, essay, lost = essay_report.safe(task['report'], task['essay'])
            missing |= set(lost)
            task = {**task, 'report': cleaned, 'essay': essay}
        safe_tasks.append(task)
    review = {**review, 'writing': {**(review.get('writing') or {}), 'tasks': safe_tasks}}
    lost = [char for char in undrawable(texts(result, review), fonts.path(SANS)) if char not in essay_report._signs()]
    if lost:
        table = str.maketrans({char: '?' for char in lost})
        missing |= set(lost)
        reading = review.get('reading')
        if reading:
            review = {**review, 'reading': {**reading, 'review': [
                {**entry, **{key: str(entry.get(key) or '').translate(table) for key in ('given', 'key', 'explanation', 'text')}}
                for entry in reading['review']]}}
    buffer = io.BytesIO()
    label = LABELS.get(language, LABELS['en'])['title']
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                                 bottomMargin=17 * mm, title=label, author=PRODUCT_NAME, subject='IELTS mock exam',
                                 creator=PRODUCT_NAME)
    decorate = essay_report._decorate(label)
    document.build(story(result, review, module, language), onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue(), document.page, sorted(missing)
