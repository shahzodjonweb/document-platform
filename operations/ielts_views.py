"""Admin → IELTS: the practice bank waiting for review, what is published, and who sees the section.

Items are made by staff with `manage.py ielts_generate` (apps/ielts/generate.py).
Each one that passed the checks waits here for a person: read it, then
publish it (its PDFs are drawn then) or reject it with a note. A published
item can be retired, and published again later.

The switch at the top says who sees IELTS in the bot and the app once those
screens ship: nobody, the owner alone, or everyone (apps/ielts/access.py).
Only an administrator changes it; content managers and operations review.
"""
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import FileResponse, Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST

from apps.core import storage
from apps.ielts import access, bank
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
GENERATE_HINT = 'python manage.py ielts_generate --kind reading_set --module academic --band 6-7 --topic "urban farming" --count 3'


def _choice(request, name, values, default=''):
    value = request.GET.get(name, default)
    return value if value in values else default


def _back(request, item_id=None, **params):
    query = '&'.join([f'lang={get_locale(request)}', *[f'{key}={value}' for key, value in params.items()]])
    return redirect(f'/ops/ielts/{item_id}?{query}' if item_id else f'/ops/ielts?{query}')


@require_staff(*PAGE_ROLES['ielts'])
@require_GET
def bank_page(request):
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
        can_switch=allowed(request.ops_user, []), generate_hint=GENERATE_HINT,
        saved=request.GET.get('saved') == 'settings')
    return finish_render(request, 'ops/ielts.html', data)


@require_staff(*PAGE_ROLES['ielts'])
@require_GET
def item_page(request, pk):
    data = context(request, 'ielts')
    t = data['t']
    item = get_object_or_404(IeltsItem.objects.select_related('reviewed_by'), pk=pk)
    code = request.GET.get('error', '')
    data.update(item=item, label=LABELS[item.kind], status=t['ielts_status_' + item.status], tone=TONES[item.status],
                problems=item.checks.get('problems', []), warnings=item.checks.get('warnings', []),
                solver=item.checks.get('solver'), dropped=(item.checks.get('render') or {}).get('dropped', []),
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
