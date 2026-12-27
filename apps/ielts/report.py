"""The report of an essay check, as a PDF: the bands, what to fix first, the marked essay, and a better version.

Laid out for a phone first (the bot sends it as a file): one column, large
bands, short headings in the student's language. The essay is shown as the
student wrote it, each quoted mistake underlined in its criterion's colour
and numbered in the order it appears; the notes below say what each is and
how to write it. Set in the bank's faces (render.py), with every page's
footer saying the band is an estimate and not an official IELTS score.
"""
import io
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.core.brand import PRODUCT_NAME
from apps.studio.cv import fonts

from .features import TASKS
from .render import ACCENT, BOLD, INK, ITALIC, MUTED, RULE, SANS, SOFT, WIDTH, _box, _box_rows

FOOTER = f'{PRODUCT_NAME} · Estimated band. Not an official IELTS score. Not affiliated with the owners of IELTS.'
COLOURS = {'task': '#1F4E79', 'coherence': '#548235', 'lexical': '#C55A11', 'grammar': '#7030A0'}
NAMES = {
    'task_response': 'Task Response', 'task_achievement': 'Task Achievement', 'coherence': 'Coherence and Cohesion',
    'lexical': 'Lexical Resource', 'grammar': 'Grammatical Range and Accuracy',
}
# Noto Sans has no arrows, and few signs of mathematics: what it lacks is drawn in Liberation Sans, which the
# processors ship.
ARROW_FACE = 'IeltsArrow'
ARROW = f'<font name="{ARROW_FACE}">→</font>'
SHORT = {'task_response': 'TR', 'task_achievement': 'TA', 'coherence': 'CC', 'lexical': 'LR', 'grammar': 'GRA'}
FLAG_KEYS = ('off_topic', 'memorised', 'not_english')

LABELS = {
    'en': {
        'title': 'Essay check', 'estimated': 'Estimated band', 'target': 'Your target', 'before': 'Last time',
        'words': '{words} words', 'under': 'Under {minimum} words: Task {criterion} is one band lower ({cut}).',
        'under2': 'Well under {minimum} words: Task {criterion} is two bands lower.',
        'fix_first': 'Fix these first', 'question': 'The question', 'essay': 'Your essay, marked',
        'notes': 'Notes', 'criteria': 'Why these bands', 'vocabulary': 'Better words', 'used': 'You wrote',
        'better': 'Try', 'example': 'Example', 'rewrite': 'Your essay at band 7.5–8',
        'rewrite_note': 'Your ideas, written at a higher band. Compare it with yours; do not learn it by heart.',
        'progress': 'Better than last time', 'none': 'No marked mistakes for this criterion.',
        'off_topic': 'This answer does not respond to the question asked. In the test that limits Task {criterion}, whatever the language.',
        'memorised': 'This reads like a prepared text. Examiners mark down answers that ignore the question’s details.',
        'not_english': 'Much of this is not in English, so the bands are low.',
        'gap': '{gap} to your target',
    },
    'uz': {
        'title': 'Insho tekshiruvi', 'estimated': 'Taxminiy ball', 'target': 'Maqsadingiz', 'before': 'Oldingi safar',
        'words': '{words} so‘z', 'under': '{minimum} so‘zdan kam: Task {criterion} bahosi bir ballga past ({cut}).',
        'under2': '{minimum} so‘zdan ancha kam: Task {criterion} bahosi ikki ballga past.',
        'fix_first': 'Avval shularni tuzating', 'question': 'Savol', 'essay': 'Inshongiz, belgilangan',
        'notes': 'Izohlar', 'criteria': 'Nega aynan shu ballar', 'vocabulary': 'Yaxshiroq so‘zlar', 'used': 'Siz yozgansiz',
        'better': 'Bunisi yaxshiroq', 'example': 'Misol', 'rewrite': 'Inshongiz 7.5–8 ball darajasida',
        'rewrite_note': 'Sizning fikrlaringiz, yuqoriroq darajada yozilgan. O‘zingiznikiga solishtiring, yod olmang.',
        'progress': 'Oldingisidan yaxshiroq', 'none': 'Bu mezon bo‘yicha belgilangan xato yo‘q.',
        'off_topic': 'Bu javob berilgan savolga javob emas. Imtihonda bu Task {criterion} bahosini cheklaydi.',
        'memorised': 'Bu oldindan tayyorlangan matnga o‘xshaydi. Savol tafsilotlariga e’tibor bermagan javob past baholanadi.',
        'not_english': 'Matnning ko‘p qismi ingliz tilida emas, shuning uchun ballar past.',
        'gap': 'Maqsadgacha {gap}',
    },
    'ru': {
        'title': 'Проверка эссе', 'estimated': 'Примерный балл', 'target': 'Ваша цель', 'before': 'В прошлый раз',
        'words': '{words} слов', 'under': 'Меньше {minimum} слов: Task {criterion} на балл ниже ({cut}).',
        'under2': 'Намного меньше {minimum} слов: Task {criterion} на два балла ниже.',
        'fix_first': 'Исправьте в первую очередь', 'question': 'Задание', 'essay': 'Ваше эссе с пометками',
        'notes': 'Пояснения', 'criteria': 'Почему такие баллы', 'vocabulary': 'Слова точнее', 'used': 'У вас',
        'better': 'Лучше', 'example': 'Пример', 'rewrite': 'Ваше эссе на 7.5–8',
        'rewrite_note': 'Ваши мысли, написанные на более высоком уровне. Сравните со своим текстом, но не заучивайте.',
        'progress': 'Лучше, чем в прошлый раз', 'none': 'По этому критерию отмеченных ошибок нет.',
        'off_topic': 'Ответ не отвечает на заданный вопрос. На экзамене это ограничивает Task {criterion}.',
        'memorised': 'Текст похож на заранее заученный. Ответы, не учитывающие детали вопроса, оцениваются ниже.',
        'not_english': 'Большая часть текста не на английском, поэтому баллы низкие.',
        'gap': 'До цели {gap}',
    },
}


def _register():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    fonts.register()
    if ARROW_FACE not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(ARROW_FACE, str(fonts.FOLDER / 'LiberationSans-Regular.ttf')))


def _styles():
    _register()
    base = dict(fontName=SANS, textColor=INK, fontSize=11, leading=16)
    return {
        'title': ParagraphStyle('title', **{**base, 'fontName': BOLD, 'fontSize': 18, 'leading': 23}),
        'meta': ParagraphStyle('meta', **{**base, 'fontSize': 9.5, 'leading': 13, 'textColor': MUTED, 'spaceAfter': 8}),
        'h2': ParagraphStyle('h2', **{**base, 'fontName': BOLD, 'fontSize': 13, 'leading': 17, 'textColor': ACCENT,
                                      'spaceBefore': 12, 'spaceAfter': 5, 'keepWithNext': 1}),
        # Over a table that may run on to the next page (_over_table): kept together, the two would move there whole.
        'h2_table': ParagraphStyle('h2_table', **{**base, 'fontName': BOLD, 'fontSize': 13, 'leading': 17,
                                                  'textColor': ACCENT, 'spaceBefore': 12, 'spaceAfter': 5}),
        'body': ParagraphStyle('body', **{**base, 'spaceAfter': 6}),
        'lead': ParagraphStyle('lead', **{**base, 'spaceAfter': 2, 'keepWithNext': 1}),
        'essay': ParagraphStyle('essay', **{**base, 'fontSize': 11.5, 'leading': 19, 'spaceAfter': 8}),
        'small': ParagraphStyle('small', **{**base, 'fontSize': 9.5, 'leading': 13.5}),
        'muted': ParagraphStyle('muted', **{**base, 'fontSize': 9.5, 'leading': 13.5, 'textColor': MUTED}),
        'italic': ParagraphStyle('italic', **{**base, 'fontName': ITALIC, 'fontSize': 9.5, 'leading': 13.5,
                                              'textColor': MUTED, 'spaceAfter': 6}),
        'band': ParagraphStyle('band', **{**base, 'fontName': BOLD, 'fontSize': 40, 'leading': 44, 'textColor': ACCENT,
                                          'alignment': TA_CENTER}),
        'centre': ParagraphStyle('centre', **{**base, 'fontSize': 9.5, 'leading': 13, 'textColor': MUTED,
                                              'alignment': TA_CENTER}),
    }


def _signs():
    """The characters only ARROW_FACE can draw: arrows, ≠, ≈, ≥ and the like."""
    from reportlab.pdfbase import pdfmetrics
    _register()
    own, other = (pdfmetrics.getFont(name).face.charToGlyph for name in (SANS, ARROW_FACE))
    return frozenset(chr(code) for code in other if code not in own and 0x2190 <= code <= 0x25FF)


def _esc(value):
    """Text as Paragraph markup, each character the main face lacks set in the one that has it."""
    text = escape(value)
    signs = _signs()
    if signs.isdisjoint(text):
        return text
    return ''.join(f'<font name="{ARROW_FACE}">{char}</font>' if char in signs else char for char in text)


def _t(value):
    return _esc(str(value or '')).replace('\n', '<br/>')


def _p(value, style):
    return Paragraph(_t(value), style)


def _over_table(value, styles, room=45 * mm):
    """A heading over a long table: on the next page only when there is no room for a few of its rows here."""
    return [CondPageBreak(room), _p(value, styles['h2_table'])]


def _bar(band, colour, width=62 * mm, height=4.2 * mm):
    """A criterion's band as a bar out of 9."""
    drawing = Drawing(width, height)
    drawing.add(Rect(0, 0, width, height, fillColor=SOFT, strokeColor=None))
    drawing.add(Rect(0, 0, width * max(0, min(9, band)) / 9, height, fillColor=colors.HexColor(colour), strokeColor=None))
    for step in range(1, 9):
        drawing.add(Rect(width * step / 9 - 0.25, 0, 0.5, height, fillColor=colors.white, strokeColor=None))
    return drawing


def _score_card(report, styles, words):
    overall = report['overall']
    side = [_p(words['estimated'], styles['centre']), Paragraph(_t(overall), styles['band'])]
    if report.get('target'):
        gap = float(report['target']) - float(overall)
        line = f"{words['target']}: {report['target']}"
        if gap > 0:
            line += ' · ' + words['gap'].format(gap=f'{gap:.1f}')
        side.append(_p(line, styles['centre']))
    if report.get('previous'):
        side.append(Paragraph(f"{_t(words['before'])}: {report['previous']['overall']} {ARROW} {overall}", styles['centre']))
    rows = []
    for criterion in report['criteria']:
        colour = COLOURS[criterion['key']]
        name = Paragraph(f'<font color="{colour}"><b>{SHORT[criterion["name"]]}</b></font> '
                         f'{_t(NAMES[criterion["name"]])}', styles['small'])
        rows.append([name, _bar(criterion['band'], colour), Paragraph(f'<b>{criterion["band"]}</b>', styles['body'])])
    bars = Table(rows, colWidths=[WIDTH * 0.62 - 75 * mm, 64 * mm, 11 * mm])
    bars.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 2),
                              ('RIGHTPADDING', (0, 0), (-1, -1), 2), ('TOPPADDING', (0, 0), (-1, -1), 4),
                              ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]))
    card = Table([[side, bars]], colWidths=[WIDTH * 0.38, WIDTH * 0.62])
    card.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BOX', (0, 0), (-1, -1), 0.6, RULE),
                              ('LINEAFTER', (0, 0), (0, 0), 0.6, RULE), ('BACKGROUND', (0, 0), (0, 0), SOFT),
                              ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8)]))
    return card


def _marked(essay, issues):
    """The essay as paragraphs of markup: each issue's words underlined in its colour, its number raised after them."""
    spans = sorted(issues, key=lambda issue: issue['start'])
    paragraphs, start = [], 0
    for piece in essay.split('\n\n'):
        end = start + len(piece)
        out, at = [], start
        for issue in spans:
            # Words quoted across a paragraph's end are underlined in both, and numbered where they end.
            first, last = max(issue['start'], at), min(issue['end'], end)
            if first >= last:
                continue
            colour = COLOURS[issue['criterion']]
            out.append(_esc(essay[at:first]))
            out.append(f'<u><font color="{colour}">{_esc(essay[first:last])}</font></u>')
            if issue['end'] <= end:
                out.append(f'<super><font color="{colour}" size="8"><b>{issue["n"]}</b></font></super>')
            at = last
        out.append(_esc(essay[at:end]))
        if piece.strip():
            paragraphs.append(''.join(out).replace('\n', '<br/>'))
        start = end + 2
    return paragraphs


def story(report, essay):
    """The report's flowables. `essay` is the text the issues' offsets point into."""
    styles = _styles()
    words = LABELS.get(report['language'], LABELS['en'])
    spec = TASKS[report['task']]
    parts = [_p(f"{spec['label']} · {words['title']}", styles['title']),
             _p(words['words'].format(words=report['words']), styles['meta']),
             _score_card(report, styles, words)]
    if report.get('summary'):
        parts += [Spacer(1, 6), _p(report['summary'], styles['body'])]
    criterion = 'Response' if spec['criterion'] == 'task_response' else 'Achievement'
    notices = [words[key].format(criterion=criterion) for key in FLAG_KEYS if report['flags'].get(key)]
    if report['under_length']:
        template = words['under'] if report['under_length'] == 1 else words['under2']
        notices.append(template.format(minimum=report['min_words'], criterion=criterion,
                                       cut=f"{report['words']}/{report['min_words']}"))
    if notices:
        parts += [Spacer(1, 4), _box([_p(line, styles['small']) for line in notices], colors.HexColor('#FFF4E5'))]
    if report['fix_first']:
        parts.append(_p(words['fix_first'], styles['h2']))
        parts += [Paragraph(f'<b>{index}.</b>&nbsp;&nbsp;{_t(line)}', styles['body'])
                  for index, line in enumerate(report['fix_first'], 1)]
    if report.get('progress'):
        parts.append(_p(words['progress'], styles['h2']))
        parts += [Paragraph('•&nbsp;&nbsp;' + _t(line), styles['body']) for line in report['progress']]
    # A row a line, so a long question (a table pasted into it) runs on to the next page.
    parts += [*_over_table(words['question'], styles),
              _box_rows([_p(line, styles['small']) if line.strip() else Spacer(1, 6) for line in report['question'].split('\n')])]
    issues = [{**issue, 'criterion': criterion['key'], 'name': criterion['name']}
              for criterion in report['criteria'] for issue in criterion['issues']]
    parts.append(_p(words['essay'], styles['h2']))
    parts += [Paragraph(paragraph, styles['essay']) for paragraph in _marked(essay, issues)]
    if issues:
        parts.append(_p(words['notes'], styles['h2']))
        for issue in sorted(issues, key=lambda issue: issue['n']):
            colour = COLOURS[issue['criterion']]
            head = (f'<font color="{colour}"><b>{issue["n"]}. {SHORT[issue["name"]]}</b></font>&nbsp;&nbsp;'
                    f'<strike>{_t(issue["quote"])}</strike>')
            if issue['correction']:
                head += f'&nbsp;{ARROW}&nbsp;<b>{_t(issue["correction"])}</b>'
            parts += [Paragraph(head, styles['lead']), Paragraph(_t(issue['explanation']), styles['muted']), Spacer(1, 6)]
    parts.append(_p(words['criteria'], styles['h2']))
    for criterion in report['criteria']:
        colour = COLOURS[criterion['key']]
        parts.append(Paragraph(f'<font color="{colour}"><b>{_t(NAMES[criterion["name"]])} · {criterion["band"]}</b></font>',
                               styles['lead']))
        parts += [Paragraph('•&nbsp;&nbsp;' + _t(reason), styles['small']) for reason in criterion['reasons']]
        parts.append(Spacer(1, 6))
    if report['vocabulary']:
        parts += _over_table(words['vocabulary'], styles)
        rows = [[_p(words['used'], styles['muted']), _p(words['better'], styles['muted']), _p(words['example'], styles['muted'])]]
        rows += [[_p(entry['used'], styles['small']), Paragraph(f'<b>{_t(entry["better"])}</b>', styles['small']),
                  _p(entry['example'], styles['small'])] for entry in report['vocabulary']]
        table = Table(rows, colWidths=[WIDTH * 0.24, WIDTH * 0.26, WIDTH * 0.5], repeatRows=1)
        table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, 0), 0.8, ACCENT),
                                   ('LINEBELOW', (0, 1), (-1, -1), 0.3, RULE), ('LEFTPADDING', (0, 0), (-1, -1), 3),
                                   ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 5)]))
        parts.append(table)
    if report['rewrite']:
        parts += [_p(words['rewrite'], styles['h2']), _p(words['rewrite_note'], styles['italic'])]
        parts += [_p(paragraph, styles['essay']) for paragraph in report['rewrite']]
    return parts


def _decorate(label):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont(SANS, 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, A4[1] - 11 * mm, f'{PRODUCT_NAME} · IELTS practice')
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 11 * mm, label)
        canvas.setFont(SANS, 7)
        canvas.drawString(18 * mm, 10 * mm, FOOTER)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, str(doc.page))
        canvas.restoreState()
    return draw


def texts(report, essay):
    """Every piece of text the report draws, for the glyph check."""
    found = [essay, report['question'], report.get('summary') or '', *report['fix_first'], *report['rewrite'],
             *report.get('progress', [])]
    for criterion in report['criteria']:
        found += criterion['reasons']
        for issue in criterion['issues']:
            found += [issue['correction'], issue['explanation']]
    for entry in report['vocabulary']:
        found += [entry['used'], entry['better'], entry['example']]
    return found


def safe(report, essay):
    """(report, essay) with each character the faces cannot draw (an emoji, a Chinese word) shown as '?', and what was replaced.

    One character for one, so the issues' offsets into the essay still hold.
    """
    from apps.studio.rendering import undrawable
    _register()
    missing = [char for char in undrawable(texts(report, essay), fonts.path(SANS)) if char not in _signs()]
    if not missing:
        return report, essay, []
    table = str.maketrans({char: '?' for char in missing})

    def clean(value):
        if isinstance(value, str):
            return value.translate(table)
        if isinstance(value, list):
            return [clean(entry) for entry in value]
        if isinstance(value, dict):
            return {key: clean(entry) for key, entry in value.items()}
        return value
    return clean(report), essay.translate(table), missing


def draw(report, essay):
    """(PDF bytes, pages, characters shown as '?') for an essay check's report."""
    report, essay, missing = safe(report, essay)
    buffer = io.BytesIO()
    label = TASKS[report['task']]['label']
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                                 bottomMargin=17 * mm, title=f'IELTS {label}: band {report["overall"]}',
                                 author=PRODUCT_NAME, subject='IELTS essay check', creator=PRODUCT_NAME)
    decorate = _decorate(label)
    document.build(story(report, essay), onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue(), document.page, missing
