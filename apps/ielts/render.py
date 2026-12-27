"""The PDFs of a bank item, drawn once when it is published (bank.publish), never on a request.

Every kind has a sheet (what the student works on) and most have a second
one: the reading answer key, or the model answers. A chart question also
gives a PNG of its chart, for the bot to send as a picture.

Set in the CV's Noto Sans faces (apps/studio/cv/fonts.py), which draw Latin,
Cyrillic and the Uzbek apostrophes. Every page carries the line that says the
material is ours and not affiliated with the owners of IELTS.
"""
import io
import math
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.linecharts import HorizontalLineChart
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.graphics.widgets.markers import makeMarker
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.core.brand import PRODUCT_NAME
from apps.studio.cv import fonts

from .kinds import (ACADEMIC, CHART, CUE_CARD, GENERAL, HEADINGS, LABELS, LETTER, MCQ, PART1, READING, TASK2,
                    VOCABULARY, WITH_KEY)
from .validate import figure, words

SANS, BOLD, ITALIC = 'CVSans', 'CVSans-Bold', 'CVSans-Italic'
# How each kind is drawn now, counted up when its published files must be drawn again (bank.redraw does it).
# 2, charts: names beside a pie ran off the picture and across its title, and axes ended below the highest value.
VERSIONS = {CHART: 2}
INK, MUTED, ACCENT = colors.HexColor('#1A1A1A'), colors.HexColor('#5F6368'), colors.HexColor('#1F4E79')
RULE, SOFT = colors.HexColor('#D0D5DD'), colors.HexColor('#F2F4F7')
SERIES = [colors.HexColor(code) for code in ('#1F4E79', '#C55A11', '#548235', '#7F6000', '#7030A0', '#2E75B6',
                                              '#BF9000', '#A9A9A9')]
DISCLAIMER = (f'Practice material by {PRODUCT_NAME}. Not affiliated with or endorsed by the owners of IELTS. '
              'Bands are estimates.')
MODULE_NAMES = {ACADEMIC: 'Academic', GENERAL: 'General Training'}
WIDTH = A4[0] - 36 * mm


def _styles():
    fonts.register()
    base = dict(fontName=SANS, textColor=INK, fontSize=10.5, leading=15)
    return {
        'title': ParagraphStyle('title', **{**base, 'fontName': BOLD, 'fontSize': 17, 'leading': 22, 'spaceAfter': 2}),
        'meta': ParagraphStyle('meta', **{**base, 'fontSize': 9, 'leading': 12, 'textColor': MUTED, 'spaceAfter': 10}),
        'h2': ParagraphStyle('h2', **{**base, 'fontName': BOLD, 'fontSize': 12, 'leading': 16, 'textColor': ACCENT,
                                      'spaceBefore': 10, 'spaceAfter': 4}),
        'body': ParagraphStyle('body', **{**base, 'spaceAfter': 6}),
        'tight': ParagraphStyle('tight', **base),
        'italic': ParagraphStyle('italic', **{**base, 'fontName': ITALIC, 'spaceAfter': 6}),
        'small': ParagraphStyle('small', **{**base, 'fontSize': 9, 'leading': 12.5}),
        'muted': ParagraphStyle('muted', **{**base, 'fontSize': 9, 'leading': 12.5, 'textColor': MUTED}),
        'boxed': ParagraphStyle('boxed', **{**base, 'spaceAfter': 4}),
        'centre': ParagraphStyle('centre', **{**base, 'fontName': BOLD, 'alignment': TA_CENTER}),
    }


def _text(value):
    return escape(value or '').replace('\n', '<br/>')


def _p(value, style):
    return Paragraph(_text(value), style)


def _box(flowables, background=SOFT):
    table = Table([[flowables]], colWidths=[WIDTH])
    table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), background), ('BOX', (0, 0), (-1, -1), 0.6, RULE),
                               ('LEFTPADDING', (0, 0), (-1, -1), 10), ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                               ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8)]))
    return table


def _box_rows(flowables, background=SOFT):
    """_box with a row for each flowable, so what does not fit on the page goes on to the next."""
    table = Table([[flowable] for flowable in flowables], colWidths=[WIDTH])
    table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), background), ('BOX', (0, 0), (-1, -1), 0.6, RULE),
                               ('LEFTPADDING', (0, 0), (-1, -1), 10), ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                               ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
                               ('TOPPADDING', (0, 0), (-1, 0), 8), ('BOTTOMPADDING', (0, -1), (-1, -1), 8)]))
    return table


def _rows(rows, widths, header=False):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 3),
             ('RIGHTPADDING', (0, 0), (-1, -1), 6), ('TOPPADDING', (0, 0), (-1, -1), 3),
             ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]
    if header:
        style += [('LINEBELOW', (0, 0), (-1, 0), 0.8, ACCENT), ('LINEBELOW', (0, 1), (-1, -1), 0.3, RULE)]
    table.setStyle(TableStyle(style))
    return table


def _bullets(items, style):
    return [Paragraph('•&nbsp;&nbsp;' + _text(item), style) for item in items]


def _pages(label):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont(SANS, 8)
        canvas.setFillColor(MUTED)
        top, bottom = A4[1] - 11 * mm, 10 * mm
        canvas.drawString(18 * mm, top, f'{PRODUCT_NAME} · IELTS practice')
        canvas.drawRightString(A4[0] - 18 * mm, top, label)
        canvas.setFont(SANS, 7)
        canvas.drawString(18 * mm, bottom, DISCLAIMER)
        canvas.drawRightString(A4[0] - 18 * mm, bottom, str(doc.page))
        canvas.restoreState()
    return draw


def _build(story, title, label):
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                                 bottomMargin=17 * mm, title=title, author=PRODUCT_NAME, subject='IELTS practice',
                                 creator=PRODUCT_NAME)
    decorate = _pages(label)
    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()


def _heading(item, styles, title, meta):
    return [_p(title, styles['title']), _p(meta, styles['meta'])]


# ---------------------------------------------------------------- reading


def _numbers(content):
    numbers = [question['number'] for group in content['groups'] for question in group['questions']]
    return (numbers[0], numbers[-1]) if numbers else (0, 0)


def _reading_sheet(item, styles):
    content = item.content
    first, last = _numbers(content)
    story = _heading(item, styles, content['passage']['title'] or item.title,
                     f'{MODULE_NAMES.get(item.module, "")} Reading · band {item.band} · about 20 minutes · '
                     f'Questions {first}–{last}')
    story.append(_p(f'You should spend about 20 minutes on Questions {first}–{last}, which are based on the '
                    'reading passage below.', styles['italic']))
    rows = [[_p(paragraph['label'], styles['centre']), _p(paragraph['text'], styles['body'])]
            for paragraph in content['passage']['paragraphs']]
    story.append(_rows(rows, [9 * mm, WIDTH - 9 * mm]))
    story.append(PageBreak())
    for group in content['groups']:
        numbers = [question['number'] for question in group['questions']]
        part = [_p(f'Questions {numbers[0]}–{numbers[-1]}' if numbers else 'Questions', styles['h2']),
                _p(group['instructions'], styles['italic'])]
        if group['options']:
            part.append(_box([_rows([[_p(option['label'], styles['tight']), _p(option['text'], styles['tight'])]
                                     for option in group['options']], [12 * mm, WIDTH - 34 * mm])]))
            part.append(Spacer(1, 6))
        story.append(KeepTogether(part))
        for question in group['questions']:
            cell = [_p(question['text'], styles['tight'])]
            if group['type'] == MCQ:
                cell += [_p(f'{option["label"]}   {option["text"]}', styles['small']) for option in question['options']]
            story.append(_rows([[_p(str(question['number']), styles['centre']), cell]], [9 * mm, WIDTH - 9 * mm]))
    return story


def _reading_key(item, styles):
    content = item.content
    story = _heading(item, styles, 'Answer key', f'{content["passage"]["title"] or item.title} · band {item.band}')
    rows = [[_p('No.', styles['small']), _p('Answer', styles['small']), _p('Why', styles['small'])]]
    for group in content['groups']:
        for question in group['questions']:
            answer = [_p(question['answer'], styles['tight'])]
            if question['accepted']:
                answer.append(_p('also: ' + ', '.join(question['accepted']), styles['muted']))
            why = [_p(question['explanation'], styles['small'])]
            if question['evidence']:
                why.append(Paragraph(f'<i>“{_text(question["evidence"])}”</i>', styles['muted']))
            if group['type'] == HEADINGS:
                heading = next((option['text'] for option in group['options']
                                if option['label'].lower() == question['answer']), '')
                if heading:
                    answer.append(_p(heading, styles['muted']))
            rows.append([_p(str(question['number']), styles['tight']), answer, why])
    story.append(_rows(rows, [12 * mm, 46 * mm, WIDTH - 58 * mm], header=True))
    return story


# ---------------------------------------------------------------- writing


def _letter_opening(tone):
    return 'Dear Sir or Madam,' if tone == 'formal' else 'Dear ……………,'


def _writing_task(item, styles):
    content, kind = item.content, item.kind
    if kind == TASK2:
        return ([_p('You should spend about 40 minutes on this task. Write about the following topic:',
                    styles['italic']), _box([_p(content['question'], styles['boxed'])]), Spacer(1, 6),
                 _p('Write at least 250 words.', styles['body'])])
    if kind == LETTER:
        inside = [_p(content['situation'], styles['boxed']), _p('In your letter', styles['boxed'])]
        inside += _bullets(content['bullets'], styles['boxed'])
        return ([_p('You should spend about 20 minutes on this task.', styles['italic']), _box(inside), Spacer(1, 6),
                 _p('Write at least 150 words. You do NOT need to write any addresses.', styles['body']),
                 _p('Begin your letter as follows:', styles['body']),
                 _p(_letter_opening(content['tone']), styles['italic'])])
    return ([_p('You should spend about 20 minutes on this task.', styles['italic']),
             _box([_p(content['question'], styles['boxed'])]), Spacer(1, 8), chart_flowable(content['chart'], styles),
             Spacer(1, 8), _p('Write at least 150 words.', styles['body'])])


WRITING_META = {TASK2: 'Writing Task 2 · about 40 minutes', LETTER: 'Writing Task 1 · General Training · about 20 minutes',
                CHART: 'Writing Task 1 · Academic · about 20 minutes'}


def _writing_sheet(item, styles):
    story = _heading(item, styles, item.title, f'{WRITING_META[item.kind]} · band {item.band}')
    story += _writing_task(item, styles)
    if item.kind == TASK2 and item.content['planning_tips']:
        story.append(_p('Before you write', styles['h2']))
        story += _bullets(item.content['planning_tips'], styles['body'])
    return story


def _writing_key(item, styles):
    content = item.content
    story = _heading(item, styles, f'Model answer: {item.title}', f'{WRITING_META[item.kind]} · band 8 level')
    if item.kind == LETTER:
        story.append(_box([_p(content['situation'], styles['small'])] + _bullets(content['bullets'], styles['small'])))
    else:
        story.append(_box([_p(content['question'], styles['small'])]))
    story.append(Spacer(1, 8))
    for paragraph in content['model_answer']:
        story.append(_p(paragraph, styles['body']))
    story.append(_p(f'{words(" ".join(content["model_answer"]))} words', styles['muted']))
    if content['notes']:
        story.append(_p('Why it works', styles['h2']))
        story += [Paragraph(f'<b>{_text(note["point"])}</b> {_text(note["why"])}', styles['body'])
                  for note in content['notes']]
    if content['vocabulary']:
        story.append(_p('Useful language', styles['h2']))
        story.append(_rows([[_p(entry['phrase'], styles['tight']), _p(entry['meaning'], styles['small'])]
                            for entry in content['vocabulary']], [WIDTH * 0.42, WIDTH * 0.58]))
    return story


# ---------------------------------------------------------------- charts


def _decimals(chart):
    """How many decimal places the chart's figures are shown with: the most any of them has, so 5 beside 4.6 is 5.0."""
    figures = [_short(value) for series in chart['series'] for value in series['values']]
    return max((len(text.partition('.')[2]) for text in figures), default=0)


def _figure(value, places):
    return f'{value:.{places}f}' if places else _short(value)


def chart_flowable(chart, styles, width=WIDTH):
    """The chart as the question shows it: a drawing, or a table for a table chart."""
    if chart['type'] == 'table':
        return _chart_table(chart, styles, width)
    return chart_drawing(chart, width)


def _chart_table(chart, styles, width):
    """The table, its columns wide enough that no heading breaks inside a word (smaller type when they must be)."""
    small, padding = styles['small'], 10
    names, columns = [series['name'] for series in chart['series']], chart['categories']

    def longest(texts, size):
        return max((stringWidth(word, SANS, size) for text in texts for word in text.split()), default=0) + padding
    size = small.fontSize
    while True:
        # The first column holds the rows' names on one line when there is room, and never less than their longest word.
        whole = max((stringWidth(name, SANS, size) for name in names), default=0) + padding
        first = max(longest(names, size), min(whole, width * 0.3))
        rest = (width - first) / max(1, len(columns))
        if rest >= longest(columns, size) or size <= 6:
            break
        size -= 0.5
    style = ParagraphStyle('cell', parent=small, fontSize=size, leading=size * 1.4)
    places = _decimals(chart)
    rows = [[_p('', style)] + [_p(category, style) for category in columns]]
    rows += [[_p(series['name'], style)] + [_p(_figure(value, places), style) for value in series['values']]
             for series in chart['series']]
    caption = chart['title'] + (f' ({chart["unit"]})' if chart['unit'] else '')
    return KeepTogether([_p(caption, styles['centre']), Spacer(1, 4),
                         _rows(rows, [first] + [rest] * len(columns), header=True)])


def _short(value):
    return figure(value)


def _axis(values, unit):
    """(top, step) of a value axis from 0 that covers every value, in steps a reader counts easily (1, 2, 2.5 or 5)."""
    highest = max(values, default=0)
    if highest <= 0:
        return 1, 1
    size = 10 ** math.floor(math.log10(highest / 5))
    step = next(size * unit_step for unit_step in (1, 2, 2.5, 5, 10) if highest / (size * unit_step) <= 6)
    top = math.ceil(round(highest / step, 9)) * step
    # A share stops at the whole.
    return (100, step) if unit.strip().startswith('%') and highest <= 100 < top else (top, step)


TITLE_SIZE = 9.5


def _title_lines(title, width):
    return simpleSplit(title, BOLD, TITLE_SIZE, width)[:3]


def _pie_labels(chart):
    """What each slice stands for, with the sign its unit gives it: ('Coal', '18%')."""
    unit = chart['unit'].strip().lower()
    sign = '%' if unit.startswith(('%', 'per cent', 'percent')) else ''
    places = _decimals(chart)
    return [(name, _figure(value, places) + sign)
            for name, value in zip(chart['categories'], chart['series'][0]['values'])]


def _draw_pie(drawing, chart, width, room):
    """The pie at the left, each slice's figure beside it, and what every colour is, with its figure, at the right.

    Names are never written around the pie: long ones ran off the page and
    those at the top across the title, and a question's figures must all be read.
    """
    labels = _pie_labels(chart)
    size = min(room - 40, width * 0.42)
    pie = Pie()
    pie.x, pie.y, pie.width, pie.height = 40, (room - size) / 2, size, size
    pie.data = list(chart['series'][0]['values'])
    pie.labels = [shown for _, shown in labels]
    pie.simpleLabels, pie.sideLabels = True, False
    pie.slices.labelRadius = 1.14
    pie.slices.fontName, pie.slices.fontSize = SANS, 8.5
    pie.slices.strokeColor, pie.slices.strokeWidth = colors.white, 1
    for index in range(len(pie.data)):
        pie.slices[index].fillColor = SERIES[index % len(SERIES)]
    drawing.add(pie)
    left = pie.x + size + 52
    lines = [simpleSplit(f'{name} – {shown}', SANS, 8.5, width - left - 14) for name, shown in labels]
    leading, gap = 11, 5
    y = room / 2 + (sum(len(entry) for entry in lines) * leading + gap * (len(lines) - 1)) / 2 - leading + 2
    for index, entry in enumerate(lines):
        drawing.add(Rect(left, y - 0.5, 8, 8, fillColor=SERIES[index % len(SERIES)], strokeColor=None))
        for line in entry:
            drawing.add(String(left + 14, y, line, fontName=SANS, fontSize=8.5, fillColor=INK))
            y -= leading
        y -= gap


def chart_drawing(chart, width=WIDTH, height=95 * mm):
    fonts.register()
    drawing = Drawing(width, height)
    title = _title_lines(chart['title'], width - 20)
    for index, line in enumerate(title):
        drawing.add(String(width / 2, height - 12 - index * 12, line, fontName=BOLD, fontSize=TITLE_SIZE,
                           textAnchor='middle', fillColor=INK))
    # What is left under the title.
    room = height - 12 * max(1, len(title)) - 4
    series = chart['series']
    if chart['type'] == 'pie':
        _draw_pie(drawing, chart, width, room)
        return drawing
    legend_room = 38 * mm if len(series) > 1 else 0
    long_names = max((len(name) for name in chart['categories']), default=0) > 8 or len(chart['categories']) > 6
    plot = VerticalBarChart() if chart['type'] == 'bar' else HorizontalLineChart()
    plot.x, plot.y = 42, 34 if long_names else 24
    plot.width, plot.height = width - plot.x - 12 - legend_room, room - plot.y - 18
    plot.data = [list(entry['values']) for entry in series]
    plot.categoryAxis.categoryNames = list(chart['categories'])
    plot.categoryAxis.labels.fontName = plot.valueAxis.labels.fontName = SANS
    plot.categoryAxis.labels.fontSize = plot.valueAxis.labels.fontSize = 7.5
    if long_names:
        plot.categoryAxis.labels.angle, plot.categoryAxis.labels.boxAnchor = 30, 'ne'
    plot.valueAxis.valueMin = 0
    plot.valueAxis.valueMax, plot.valueAxis.valueStep = _axis([value for entry in series for value in entry['values']],
                                                              chart['unit'])
    plot.valueAxis.strokeColor = plot.categoryAxis.strokeColor = MUTED
    plot.valueAxis.visibleGrid, plot.valueAxis.gridStrokeColor = True, RULE
    for index in range(len(series)):
        colour = SERIES[index % len(SERIES)]
        if chart['type'] == 'bar':
            plot.bars[index].fillColor, plot.bars[index].strokeColor = colour, colour
        else:
            plot.lines[index].strokeColor, plot.lines[index].strokeWidth = colour, 1.6
            plot.lines[index].symbol = makeMarker('FilledCircle', size=3.5, fillColor=colour, strokeColor=colour)
    if chart['type'] == 'bar':
        plot.groupSpacing, plot.barSpacing = 8, 1
    drawing.add(plot)
    if chart['unit']:
        drawing.add(String(plot.x, plot.y + plot.height + 6, f'({chart["unit"]})', fontName=SANS, fontSize=7.5,
                           fillColor=MUTED))
    if legend_room:
        legend = Legend()
        legend.x, legend.y = width - legend_room + 6, plot.y + plot.height
        legend.fontName, legend.fontSize, legend.alignment = SANS, 7.5, 'right'
        legend.columnMaximum, legend.dx, legend.dy, legend.deltay = 8, 7, 7, 11
        legend.colorNamePairs = [(SERIES[index % len(SERIES)],
                                  '\n'.join(simpleSplit(entry['name'], SANS, 7.5, legend_room - 24)))
                                 for index, entry in enumerate(series)]
        drawing.add(legend)
    return drawing


def chart_png(item, scale=2.0):
    """The chart alone as a PNG (bytes), cropped to what is drawn; for the bot."""
    import pypdfium2
    from PIL import Image, ImageChops
    styles = _styles()
    buffer = io.BytesIO()
    page = (WIDTH + 12 * mm, 140 * mm)
    document = SimpleDocTemplate(buffer, pagesize=page, leftMargin=6 * mm, rightMargin=6 * mm, topMargin=6 * mm,
                                 bottomMargin=6 * mm, title=item.title, author=PRODUCT_NAME)
    document.build([chart_flowable(item.content['chart'], styles)])
    pdf = pypdfium2.PdfDocument(buffer.getvalue())
    try:
        image = pdf[0].render(scale=scale).to_pil().convert('RGB')
    finally:
        pdf.close()
    blank = Image.new('RGB', image.size, (255, 255, 255))
    box = ImageChops.difference(image, blank).getbbox()
    if box:
        pad = round(8 * scale)
        image = image.crop((max(0, box[0] - pad), max(0, box[1] - pad), min(image.width, box[2] + pad),
                            min(image.height, box[3] + pad)))
    out = io.BytesIO()
    image.save(out, 'PNG', optimize=True)
    return out.getvalue()


# ---------------------------------------------------------------- speaking and vocabulary


def _part1_sheet(item, styles):
    content = item.content
    story = _heading(item, styles, item.title, f'Speaking Part 1 · {content["topic"] or item.topic}')
    story.append(_p('In Part 1 the examiner asks about familiar topics. Answer each question in two to four '
                    'sentences, with a reason or an example.', styles['italic']))
    story.append(_rows([[_p(str(number), styles['centre']), _p(question['text'], styles['tight'])]
                        for number, question in enumerate(content['questions'], 1)], [9 * mm, WIDTH - 9 * mm]))
    return story


def _part1_key(item, styles):
    content = item.content
    story = _heading(item, styles, f'Sample answers: {item.title}', 'Speaking Part 1 · band 7–8 level')
    for number, question in enumerate(content['questions'], 1):
        part = [Paragraph(f'<b>{number}. {_text(question["text"])}</b>', styles['body']),
                _p(question['sample_answer'], styles['body'])]
        if question['phrases']:
            part.append(_p('Useful: ' + '; '.join(question['phrases']), styles['muted']))
        part.append(Spacer(1, 6))
        story.append(KeepTogether(part))
    return story


def _cue_card_sheet(item, styles):
    content, card = item.content, item.content['card']
    story = _heading(item, styles, item.title, 'Speaking Part 2 and Part 3')
    inside = [Paragraph(f'<b>{_text(card["prompt"])}</b>', styles['boxed']), _p('You should say:', styles['boxed'])]
    inside += _bullets(card['points'], styles['boxed'])
    inside.append(_p(card['closing'], styles['boxed']))
    story += [_box(inside), Spacer(1, 6),
              _p('You will have to talk about the topic for one to two minutes. You have one minute to think about '
                 'what you are going to say. You can make some notes to help you if you wish.', styles['italic']),
              _p('Part 3: discussion', styles['h2'])]
    story.append(_rows([[_p(str(number), styles['centre']), _p(question['text'], styles['tight'])]
                        for number, question in enumerate(content['part3'], 1)], [9 * mm, WIDTH - 9 * mm]))
    return story


def _cue_card_key(item, styles):
    content = item.content
    story = _heading(item, styles, f'Sample answers: {item.title}', 'Speaking Part 2 and Part 3 · band 7–8 level')
    story += [_p('Part 2: a two-minute talk', styles['h2']), _p(content['sample_answer'], styles['body']),
              _p(f'{words(content["sample_answer"])} words', styles['muted']), _p('Part 3', styles['h2'])]
    for number, question in enumerate(content['part3'], 1):
        story.append(KeepTogether([Paragraph(f'<b>{number}. {_text(question["text"])}</b>', styles['body']),
                                   _p(question['sample_answer'], styles['body']), Spacer(1, 4)]))
    return story


def _vocabulary_sheet(item, styles):
    content = item.content
    story = _heading(item, styles, item.title, f'Vocabulary · {content["topic"] or item.topic} · band {item.band}')
    for entry in content['words']:
        part = [Paragraph(f'<b>{_text(entry["word"])}</b> <i>{_text(entry["part_of_speech"])}</i> — '
                          f'{_text(entry["definition"])}', styles['tight']),
                Paragraph(f'<i>{_text(entry["example"])}</i>', styles['small'])]
        if entry['collocations']:
            part.append(_p('Goes with: ' + '; '.join(entry['collocations']), styles['muted']))
        part.append(_p(f'uz: {entry["uz"]}   ·   ru: {entry["ru"]}', styles['muted']))
        part.append(Spacer(1, 7))
        story.append(KeepTogether(part))
    return story


SHEETS = {READING: _reading_sheet, TASK2: _writing_sheet, CHART: _writing_sheet, LETTER: _writing_sheet,
          PART1: _part1_sheet, CUE_CARD: _cue_card_sheet, VOCABULARY: _vocabulary_sheet}
KEYS = {READING: _reading_key, TASK2: _writing_key, CHART: _writing_key, LETTER: _writing_key, PART1: _part1_key,
        CUE_CARD: _cue_card_key}


def sheet(item):
    """The item's sheet, as PDF bytes."""
    return _build(SHEETS[item.kind](item, _styles()), item.title, LABELS[item.kind])


def key(item):
    """The answer key or model answers, as PDF bytes; None for a kind without one."""
    if item.kind not in WITH_KEY:
        return None
    return _build(KEYS[item.kind](item, _styles()), f'{item.title}: answers', LABELS[item.kind])


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for entry in value:
            yield from _texts(entry)
    elif isinstance(value, dict):
        for entry in value.values():
            yield from _texts(entry)


def version(item):
    return VERSIONS.get(item.kind, 1)


def dropped(item):
    """The characters of the item's content the faces cannot draw (they would be left off the page)."""
    from apps.studio.rendering import undrawable
    return undrawable(list(_texts(item.content)), fonts.path(SANS))
