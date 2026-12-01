"""Ratings: how customers rated the service that made their file.

A customer gives a finished task 1 to 5 stars and, below five, may say what to
improve (apps/core/ratings.py). This page sums them up: the average and spread
of the stars by service (an AI service's categories under it), how many of
the people asked answered, and the newest ratings with what was written.

A rating is counted in the period it was given, a question in the period it
was asked: "answered" is of the questions asked in the period, whenever the
answer came. Everything is counted by the database; only the page of the list
on screen is read row by row.
"""
import re

from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.http import HttpResponseBadRequest
from django.views.decorators.http import require_GET

from apps.core.models import ServiceRating
from apps.core.ratings import stars_line
from .auth import require_staff
from .metrics import Filters, category_label
from .templatetags.ops_ui import since
from .views import PAGE_ROLES, context, finish_render

STARS = (1, 2, 3, 4, 5)
LOW = (1, 2)
# Where a rating was asked (and given): the names the filter bar uses for them.
CHANNELS = {'bot': 'Telegram Bot', 'web': 'Web'}
STAR_FILTERS = {'low': Q(stars__in=LOW), **{str(n): Q(stars=n) for n in STARS}}
# A service id as the catalogue writes them (`pdf.compress`, `ai.pdf_topic`).
SERVICE_ID = re.compile(r'[a-z0-9_.]{1,100}')
PAGE_SIZE = 30
ACCOUNT_ROWS = 10


def service_label(service, lang='en'):
    """A service's name as the bot's menu writes it, without its symbol; else the catalogue's English name; else its id."""
    from apps.core.policy import FEATURES
    from telegram.ux_copy import TOOL_NAMES
    name = TOOL_NAMES.get(service, {}).get(lang, '')
    symbol, _, words = name.partition(' ')
    if words and not symbol[:1].isalnum():
        return words
    return name or FEATURES.get(service, {}).get('name') or service


def _category(category, lang, t):
    """An AI category's label; its id when the catalogue no longer holds it; "No category" for none."""
    if not category:
        return t['rating_no_category']
    return category_label(category, lang) or category


def scoped(filters):
    """The ratings of the report's environment, account language and channel."""
    rows = ServiceRating.objects.filter(account__is_test=filters.environment == 'development')
    if filters.locale:
        rows = rows.filter(account__locale=filters.locale)
    if filters.channel == 'mini_app':
        # A task sent from the Mini App is asked about on its web page.
        rows = rows.filter(job__origin_channel='mini_app')
    elif filters.channel:
        rows = rows.filter(channel=filters.channel)
    return rows


def _within(field, bounds):
    if bounds is None:
        return Q(**{field + '__isnull': False})
    return Q(**{field + '__gte': bounds[0], field + '__lt': bounds[1]})


def _measures(rated, asked):
    """What is counted for a group of rows: the ratings given and their stars, the questions asked and answered."""
    return {'ratings': Count('id', filter=rated), 'average': Avg('stars', filter=rated),
            'people': Count('account', filter=rated, distinct=True),
            'low': Count('id', filter=rated & Q(stars__in=LOW)),
            'below': Count('id', filter=rated & Q(stars__lt=5)),
            'comments': Count('id', filter=rated & ~Q(comment='')),
            'asked': Count('id', filter=asked), 'answered': Count('id', filter=asked & Q(stars__isnull=False)),
            **{f'stars_{n}': Count('id', filter=rated & Q(stars=n)) for n in STARS}}


def _percent(part, whole):
    return round(100 * part / whole) if whole else None


def _figures(row, t):
    """An aggregate row as the page shows it: the average to two decimals, the shares, and the stars' spread."""
    top = max([row[f'stars_{n}'] for n in STARS] + [1])
    answer_rate = _percent(row['answered'], row['asked'])
    return {**row, 'average_text': f'{row["average"]:.2f}' if row['average'] is not None else '—',
            'low_share': _percent(row['low'], row['ratings']), 'answer_rate': answer_rate,
            'answered_text': t['rating_answered'].format(percent=answer_rate) if answer_rate is not None else '',
            'spread': [{'stars': n, 'count': row[f'stars_{n}'], 'height': round(100 * row[f'stars_{n}'] / top)}
                       for n in STARS],
            'spread_text': ' · '.join(f'{n} ★: {row[f"stars_{n}"]}' for n in STARS)}


def report(rows, bounds, t, lang):
    """The summary and the by-service table of these ratings in the period (None: all time)."""
    rated = _within('rated_at', bounds) & Q(stars__isnull=False)
    asked = _within('asked_at', bounds)
    counted = rows.filter(rated | asked).order_by()
    measures = _measures(rated, asked)
    summary = _figures(counted.aggregate(**measures), t)
    services = [{**_figures(row, t), 'label': service_label(row['service'], lang), 'categories': []}
                for row in counted.values('service').annotate(**measures).order_by('-ratings', '-asked', 'service')]
    # An AI service's categories under it, when any of its rows has one.
    by_service = {row['service']: row for row in services}
    split = {}
    for row in counted.values('service', 'category').annotate(**measures).order_by('-ratings', '-asked', 'category'):
        split.setdefault(row['service'], []).append(row)
    for service, parts in split.items():
        if service in by_service and any(part['category'] for part in parts):
            by_service[service]['categories'] = [{**_figures(part, t), 'label': _category(part['category'], lang, t)}
                                                 for part in parts]
    return summary, services


def _channel(code):
    return CHANNELS.get(code, code or '—')


def rating_row(rating, t, lang):
    """One rating as the lists show it."""
    answered = rating.stars is not None
    return {'rating': rating, 'service': service_label(rating.service, lang),
            'category': _category(rating.category, lang, t) if rating.category else '',
            'stars': stars_line(rating.stars) if answered else '', 'low': rating.stars in LOW,
            'channel': _channel(rating.channel),
            'via': t['rating_via'].format(channel=_channel(rating.rated_via))
                   if answered and rating.rated_via and rating.rated_via != rating.channel else '',
            'unasked': rating.asked_at is None,
            'ago': t['rating_ago'].format(time=since(rating.rated_at, lang)) if rating.rated_at else ''}


def _cards(summary, t):
    return [
        {'key': 'ratings', 'label': t['rating_count'], 'value': summary['ratings'],
         'note': t['rating_count_note'].format(people=summary['people'])},
        {'key': 'average', 'label': t['rating_average'], 'value': summary['average_text'],
         'note': stars_line(int(summary['average'] + 0.5)) if summary['average'] is not None else ''},
        {'key': 'answer_rate', 'label': t['rating_answer_rate'],
         'value': f'{summary["answer_rate"]}%' if summary['answer_rate'] is not None else '—',
         'note': t['rating_answer_note'].format(answered=summary['answered'], asked=summary['asked'])},
        {'key': 'low', 'label': t['rating_low'],
         'value': f'{summary["low_share"]}%' if summary['low_share'] is not None else '—',
         'note': t['rating_low_note'].format(low=summary['low'])},
        {'key': 'comments', 'label': t['rating_comments'], 'value': summary['comments'],
         'note': t['rating_comments_note'].format(below=summary['below'])},
    ]


@require_staff(*PAGE_ROLES['ratings'])
@require_GET
def ratings_page(request):
    data = context(request, 'ratings')
    t, lang = data['t'], data['lang']
    try:
        filters = Filters.from_request(request)
    except ValueError as error:
        return HttpResponseBadRequest(str(error))
    everything = request.GET.get('period') == 'all'
    bounds = None if everything else filters.bounds
    service = request.GET.get('service', '')
    service = service if SERVICE_ID.fullmatch(service) else ''
    stars = request.GET.get('stars', '')
    stars = stars if stars in STAR_FILTERS else ''
    with_comments = request.GET.get('comments') == '1'

    rows = scoped(filters)
    # The service filter offers every service rated or asked about, whatever the period.
    choices = list(rows.order_by('service').values_list('service', flat=True).distinct())
    if service:
        rows = rows.filter(service=service)
        if service not in choices:
            choices.append(service)
    summary, services = report(rows, bounds, t, lang)

    listed = rows.filter(_within('rated_at', bounds), stars__isnull=False)
    if stars:
        listed = listed.filter(STAR_FILTERS[stars])
    if with_comments:
        listed = listed.exclude(comment='')
    pagination = Paginator(listed.select_related('account', 'job').order_by('-rated_at', '-id'),
                           PAGE_SIZE).get_page(request.GET.get('p'))
    # The service form keeps every other filter.
    keep = [(key, value) for key, value in request.GET.items() if key not in {'service', 'p', 'lang'}]
    data.update(filters=filters, everything=everything, summary=summary, cards=_cards(summary, t),
                service_rows=services, pagination=pagination, rows=[rating_row(r, t, lang) for r in pagination],
                services=[(key, service_label(key, lang)) for key in choices], selected_service=service,
                service_name=service_label(service, lang) if service else '',
                channels=list(CHANNELS.items()), star_filter=stars, star_values=[str(n) for n in STARS],
                with_comments=with_comments, keep=keep)
    return finish_render(request, 'ops/ratings.html', data)


def job_rating(job, t, lang):
    """The job page's rating block, or None when the customer was never asked and did not rate."""
    rating = ServiceRating.objects.filter(job=job).first()
    if rating is None:
        return None
    row = rating_row(rating, t, lang)
    if rating.stars is None:
        row['state'] = (t['rating_dismissed'] if rating.dismissed_at else
                        t['rating_prompt_failed'] if rating.prompt_status == 'failed' else t['rating_waiting'])
    return row


def account_ratings(account, t, lang):
    """A customer's ratings on their page: how many, the average, and the newest few."""
    given = account.ratings.filter(stars__isnull=False)
    totals = given.aggregate(count=Count('id'), average=Avg('stars'))
    rows = [rating_row(rating, t, lang) for rating in given.select_related('job').order_by('-rated_at', '-id')[:ACCOUNT_ROWS]]
    text = (t['rating_user_summary'].format(count=totals['count'], average=f'{totals["average"]:.2f}')
            if totals['count'] else t['rating_user_none'])
    return {'count': totals['count'], 'rows': rows, 'text': text}
