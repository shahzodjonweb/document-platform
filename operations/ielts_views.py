"""Admin → IELTS: the practice bank waiting for review, what is published, and who sees the section.

An administrator queues items here (a few at a time, or the whole launch
bank); the server makes them, a few at once (apps/ielts/making.py). Each one that
passed the checks waits here for a person: read it, then publish it (its PDFs
are drawn then) or reject it with a note, and the next one waiting opens. A
published item can be retired, and published again later.

The switch at the top says who sees IELTS in the bot and the app: nobody, the owner alone, or everyone (apps/ielts/access.py).
Only an administrator changes it; content managers and operations review.
"""
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import FileResponse, Http404, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST

from apps.core import storage
from apps.ielts import access, bank, making
from apps.ielts.features import CRITERIA
from apps.ielts.kinds import KINDS, LABELS, MODULES
from apps.ielts.models import STATUSES, IeltsItem
from .auth import allowed, require_staff
from .i18n import get_locale
from .views import PAGE_ROLES, context, finish_render

PAGE_SIZE = 30
# Admin filters follow the reader to other pages (views.context), so these names are
# the bank's own: a plain `status` would filter Tasks to nothing.
FILTERS = ('bank_status', 'bank_kind', 'bank_module')
# Each status in the Admin's existing badge colours.
TONES = {'review': 'attention', 'published': 'good', 'rejected': 'bad', 'retired': 'info'}
FILES = {'sheet': ('pdf_key', 'application/pdf', 'sheet.pdf'), 'answers': ('key_pdf_key', 'application/pdf', 'answers.pdf'),
         'chart': ('image_key', 'image/png', 'chart.png')}
# What the list page says after an action: the catalogue key of each.
DONE = {'settings': 'saved', 'make': 'ielts_done_make', 'stop': 'ielts_done_stop'}


def _choice(request, name, values, default=''):
    value = request.GET.get(name, default)
    return value if value in values else default


def _back(request, item_id=None, **params):
    query = '&'.join([f'lang={get_locale(request)}', *[f'{key}={value}' for key, value in params.items()]])
    return redirect(f'/ops/ielts/{item_id}?{query}' if item_id else f'/ops/ielts?{query}')


def _done(t, request):
    saved = request.GET.get('saved', '')
    if saved == 'launch':
        queued = request.GET.get('n', '')
        return t['ielts_done_launch'].format(n=int(queued)) if queued.isdigit() and int(queued) else t['ielts_done_launch_none']
    return t[DONE[saved]] if saved in DONE else ''


def _making(t, can_make, form=None, error=''):
    state = making.progress()
    left = state['launch']['missing']
    total = state['launch']['total']
    return {'counts': [(t['ielts_request_' + status], state['counts'][status]) for status, _ in making.IeltsRequest.STATUSES],
            'queued': state['counts']['queued'],
            'now': state['making'] and f'{LABELS[state["making"].kind]} · {state["making"].topic}',
            'failures': [(f'{LABELS[row.kind]} · {row.topic}', row.error) for row in state['failures']],
            'launch': state['launch'], 'launch_note': t['ielts_launch_note'].format(total=total),
            'launch_label': (t['ielts_launch_button'] if left == total else t['ielts_launch_rest']).format(n=left),
            'note': t['ielts_making_note'].format(makers=making.MAKERS), 'can_make': can_make, 'form': form or {'count': 1}, 'error': error}


@require_staff(*PAGE_ROLES['ielts'])
@require_GET
def bank_page(request):
    return _bank(request)


def _bank(request, form=None, error='', http_status=200):
    data = context(request, 'ielts')
    t = data['t']
    kind = _choice(request, 'bank_kind', KINDS)
    status = _choice(request, 'bank_status', (*STATUSES, 'all'), 'review')
    module = _choice(request, 'bank_module', MODULES)
    rows = IeltsItem.objects.all()
    if kind:
        rows = rows.filter(kind=kind)
    if status != 'all':
        rows = rows.filter(status=status)
    if module:
        rows = rows.filter(module=module)
    pagination = Paginator(rows.order_by('-created_at'), PAGE_SIZE).get_page(request.GET.get('p'))
    counted = {(entry['kind'], entry['status']): entry['n']
               for entry in IeltsItem.objects.values('kind', 'status').annotate(n=Count('id'))}
    counts = [{'kind': name, 'label': LABELS[name], 'cells': [counted.get((name, state), 0) for state in STATUSES]}
              for name in KINDS]
    keep = '&'.join(f'{key}={value}' for key, value in zip(FILTERS, (status, kind, module)) if value)
    data.update(
        pagination=pagination, q=f'lang={data["lang"]}' + (f'&{keep}' if keep else ''),
        rows=[{'item': item, 'label': LABELS[item.kind], 'status': t['ielts_status_' + item.status], 'tone': TONES[item.status],
               'problems': len(item.checks.get('problems', [])), 'warnings': len(item.checks.get('warnings', []))}
              for item in pagination],
        counts=counts, statuses=[(state, t['ielts_status_' + state]) for state in STATUSES],
        kinds=[(name, LABELS[name]) for name in KINDS], modules=MODULES, kind=kind, status=status, module=module,
        audience=access.audience(), audiences=[(value, t['ielts_audience_' + value]) for value in access.AUDIENCES],
        can_switch=allowed(request.ops_user, []), done=_done(t, request),
        making=_making(t, allowed(request.ops_user, []), form, error))
    response = finish_render(request, 'ops/ielts.html', data)
    response.status_code = http_status
    return response


def _admin_only(request):
    """Queuing spends the AI balance, so it is an administrator's, as the switch is."""
    return None if allowed(request.ops_user, []) else HttpResponseForbidden()


@require_staff(*PAGE_ROLES['ielts'])
@require_POST
def make_items(request):
    refused = _admin_only(request)
    if refused:
        return refused
    form = {name: request.POST.get(name, '').strip() for name in ('kind', 'module', 'band', 'topic', 'brief', 'count')}
    try:
        count = int(form['count'] or 1)
    except ValueError:
        count = 0
    try:
        making.queue(form['kind'], form['module'], form['band'], form['topic'], count, form['brief'], request.ops_user)
    except making.MakingError as error:
        t = context(request, 'ielts')['t']
        return _bank(request, form, f'{t["ielts_make_invalid"]}: {error}', http_status=400)
    return _back(request, saved='make')


@require_staff(*PAGE_ROLES['ielts'])
@require_POST
def make_launch(request):
    refused = _admin_only(request)
    if refused:
        return refused
    return _back(request, saved='launch', n=making.queue_launch(request.ops_user))


@require_staff(*PAGE_ROLES['ielts'])
@require_POST
def stop_making(request):
    refused = _admin_only(request)
    if refused:
        return refused
    making.stop(request.ops_user)
    return _back(request, saved='stop')


@require_staff(*PAGE_ROLES['ielts'])
@require_GET
def item_page(request, pk):
    data = context(request, 'ielts')
    t = data['t']
    item = get_object_or_404(IeltsItem.objects.select_related('reviewed_by'), pk=pk)
    code = request.GET.get('error', '')
    examiner = item.checks.get('examiner')
    data.update(item=item, label=LABELS[item.kind], status=t['ielts_status_' + item.status], tone=TONES[item.status],
                problems=item.checks.get('problems', []), warnings=item.checks.get('warnings', []),
                solver=item.checks.get('solver'), dropped=(item.checks.get('render') or {}).get('dropped', []),
                # In the report's order: the database keeps JSON keys sorted.
                examiner=examiner and {**examiner, 'marks': ' · '.join(
                    f'{key} {examiner["criteria"][key]}' for key in CRITERIA if key in examiner['criteria'])},
                blocks=bank.preview(item), files=[name for name, (field, _, _) in FILES.items() if getattr(item, field)],
                error=t.get('ielts_error_' + code, t['ielts_error_generic']) if code else '',
                done=t.get('ielts_done_' + request.GET.get('saved', ''), ''))
    return finish_render(request, 'ops/ielts_item.html', data)


@require_staff(*PAGE_ROLES['ielts'])
@require_POST
def item_action(request, pk, action):
    note = request.POST.get('note', '')
    try:
        if action == 'publish':
            bank.publish(pk, request.ops_user, note)
        elif action == 'reject':
            bank.reject(pk, request.ops_user, note)
        elif action == 'retire':
            bank.retire(pk, request.ops_user)
        else:
            raise Http404
    except bank.BankError as error:
        if error.code == 'not_found':
            raise Http404 from None
        return _back(request, pk, error=error.code)
    if action in ('publish', 'reject'):
        # A batch is reviewed one item after another: the next one waiting opens.
        waiting = IeltsItem.objects.filter(status='review').exclude(pk=pk).order_by('created_at', 'id').first()
        if waiting:
            return _back(request, waiting.pk, saved=f'{action}_next')
    return _back(request, pk, saved=action)


@require_staff(*PAGE_ROLES['ielts'])
@require_GET
def item_file(request, pk, name):
    if name not in FILES:
        raise Http404
    field, content_type, filename = FILES[name]
    item = get_object_or_404(IeltsItem, pk=pk)
    key = getattr(item, field)
    path = storage.local(key) if key else None
    if not path or not path.is_file():
        raise Http404
    response = FileResponse(path.open('rb'), content_type=content_type, as_attachment=False,
                            filename=f'{item.slug}-{filename}')
    response['Cache-Control'] = 'no-store'
    return response


@require_staff()
@require_POST
def save_access(request):
    try:
        access.save(request.POST.get('audience', ''), request.ops_user)
    except access.AccessError as error:
        return HttpResponseBadRequest(str(error))
    return _back(request, saved='settings')
