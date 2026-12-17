import csv
import hashlib
import io
import json
from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Group
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.middleware.csrf import rotate_token
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateformat import format as date_format
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.models import Account, Job
from .auth import COOKIE, allowed, audit, begin_session, development_access, require_staff, staff_user
from .i18n import CATALOGS, EN, get_locale
from .metrics import DEFINITIONS_VERSION, Filters, report, system_snapshot
from .middleware import viewer_zone
from .models import AuditLog, LoginAttempt, StaffSession

PAGE_ROLES = {
    'today':['Analyst','Operations','Finance','Support','Content manager'],
    'overview':['Analyst','Operations','Finance'], 'users':['Support'],
    'analytics/acquisition':['Analyst'], 'analytics/engagement':['Analyst'],
    # Who looks at the plans and who pays after: Finance follows it as well.
    'analytics/plans':['Analyst','Finance'],
    'analytics/features':['Analyst','Operations'], 'analytics/revenue':['Analyst','Finance'],
    'analytics/ai-usage':['Analyst','Operations','Finance'],
    'jobs':['Operations','Support'], 'generations':['Support','Operations'], 'posts':[], 'plans':['Finance','Content manager'],
    'payments':['Finance'], 'audit':[], 'system':['Operations'],
    'localization':['Content manager'], 'integrations':[], 'staff':[], 'editor':['Operations'],
    # Who may turn the AI categories on: the same people as the editors' switches.
    'categories':['Operations'],
    # How customers rated each service: product (Analyst, Operations) and the people who answer them (Support).
    'ratings':['Analyst','Operations','Support'],
    # The IELTS practice bank: the people who read content before customers see it (operations/ielts_views.py).
    'ielts':['Content manager','Operations'],
}
PAGE_KEYS = {'today':'today','overview':'overview','users':'users','analytics/acquisition':'acquisition',
             'analytics/engagement':'engagement','analytics/plans':'plans_screen','analytics/features':'features','analytics/revenue':'revenue','analytics/ai-usage':'ai_usage',
             'jobs':'nav_tasks','generations':'generations','posts':'posts','plans':'plans','payments':'payments','audit':'audit','system':'system','localization':'localization','editor':'editor','categories':'categories','ratings':'ratings','ielts':'ielts'}
# Sidebar: (group label key, [(page, label key, icon)]). The analytics reports
# share one entry; their own tabs switch between them.
NAV = [
    ('', [('today','today','today')]),
    ('customers', [('users','users','users'),('generations','generations','sparkle'),('posts','posts','send')]),
    ('money', [('payments','payments','card'),('analytics/revenue','revenue','trending')]),
    ('product', [('overview','nav_analytics','chart'),('jobs','nav_tasks','list'),('ratings','ratings','star'),('ielts','ielts','graduation'),('analytics/ai-usage','ai_usage','cpu'),('plans','plans','layers')]),
    ('settings', [('integrations','integrations','plug'),('staff','staff','shield'),('audit','audit','history'),('system','system','activity'),('editor','editor','file'),('categories','categories','tag'),('localization','localization','globe')]),
]
ANALYTICS = ['overview','analytics/acquisition','analytics/engagement','analytics/plans','analytics/features']
# Each report page() renders lays itself out in one partial.
SECTIONS = {'today':'today','overview':'analytics','analytics/acquisition':'analytics','analytics/engagement':'analytics',
            'analytics/plans':'analytics',
            'analytics/features':'analytics','users':'users','jobs':'jobs','audit':'audit',
            'plans':'plans','system':'system','localization':'localization','editor':'editor','categories':'categories'}
JOB_STATES = ['queued','running','succeeded','failed','canceled']
# The audit list's kinds: an action code, or every code under a prefix ending in a dot.
AUDIT_KINDS = {'signin':['staff.login','staff.development_login'],
               'customers':['account.','file.','generation.','job.','quota.','report.'],
               'money':['payment.'],
               'settings':['plan.','integration.','editor.','categories.','ielts.','staff.created','staff.access_changed'],
               'posts':['post.']}
USER_SORTS = {'new':'-created_at','old':'created_at','name':'display_name','plan':'-plan'}
PLAN_GROUPS = [('group_price',['price_uzs','discount_price_uzs','discount_until','yearly_price_uzs']),
               ('group_weekly',['weekly_ai_documents','weekly_file_jobs','edits_per_file']),
               ('group_task',['max_file_mib','max_pages_per_job','concurrent_jobs']),
               ('group_ai',['max_ai_source_pages','max_ai_source_files','max_ai_input_tokens',
                            'max_generated_pdf_pages','max_generated_slides']),
               ('group_saved',['saved_workflows','saved_teacher_templates'])]


def role_check(user):
    """allowed() for one request, with the staff member's groups read once."""
    if not user:
        return lambda roles: False
    names = set(user.groups.values_list('name', flat=True))
    return lambda roles: bool(user.is_superuser or names & (set(roles) | {'Administrator'}))


def landing(user):
    return next(('/ops/'+path for path, roles in PAGE_ROLES.items() if allowed(user, roles)), '/ops/login')


def context(request, page='overview'):
    lang = get_locale(request)
    labels = CATALOGS[lang]
    user = getattr(request, 'ops_user', None)
    # Replace old repeated language values rather than appending another one.
    # Filters survive navigation; pagination restarts on the destination page.
    params = request.GET.copy()
    params['lang'] = lang
    # A page number or a one-time message is not carried to other pages.
    for key in ('p', 'saved', 'error'):
        params.pop(key, None)
    query = params.urlencode()
    ok = role_check(user)
    nav = []
    if user:
        # Work waiting for someone shows as a count beside its page.
        badges = {}
        if ok(PAGE_ROLES['payments']):
            from apps.commerce.models import ManualPayment
            badges['payments'] = ManualPayment.objects.filter(status='submitted').count()
        for group, items in NAV:
            permitted = [{'path':path,'url':'/ops/'+path+'?'+query,'label':labels[key],'icon':icon,
                          'active':page==path or (path=='overview' and page in ANALYTICS),'badge':badges.get(path,0)}
                         for path,key,icon in items if ok(PAGE_ROLES[path])]
            if permitted:
                nav.append({'label':labels[group] if group else '','items':permitted})
    params = request.GET.copy()
    locale_links = []
    for locale, name in [('en','English'),('uz','O‘zbekcha'),('ru','Русский')]:
        params['lang'] = locale
        locale_links.append({'label':name,'locale':locale,'url':'?'+params.urlencode()})
    return {'t':labels,'lang':lang,'query':query,'page':page,'page_key':PAGE_KEYS.get(page,page),
            'title':labels.get(PAGE_KEYS.get(page,page),page),'nav':nav,'staff':user,
            'staff_role':user.groups.first().name if user and user.groups.exists() else labels['staff'],
            'locale_links':locale_links,'dev_enabled':development_access(request),'zone':viewer_zone(),
            'can_inspect_jobs':ok(['Operations','Support']),'can_search_users':ok(PAGE_ROLES['users']),'ok':ok}


def finish_render(request, template, data, status=200):
    response = render(request,template,data,status=status)
    response.set_cookie('ops_locale',data['lang'],max_age=31536000,samesite='Lax',secure=not settings.DEBUG,path='/ops/')
    response['Cache-Control']='no-store'
    response['X-Robots-Tag']='noindex, nofollow'
    return response


@require_http_methods(['GET','POST'])
def login(request):
    data=context(request)
    existing_user = staff_user(request)
    if existing_user:
        return redirect(landing(existing_user))
    if request.method=='POST':
        key=hashlib.sha256((request.META.get('REMOTE_ADDR','')+':'+request.POST.get('username','')[:150]).encode()).hexdigest()
        recent=LoginAttempt.objects.filter(key=key,created_at__gte=timezone.now()-timedelta(minutes=15))
        if recent.count() >= 5:
            data['error']=data['t']['rate_limit']
            return finish_render(request,'ops/login.html',data,429)
        LoginAttempt.objects.create(key=key)
        user=authenticate(request,username=request.POST.get('username','')[:150],password=request.POST.get('password','')[:1024])
        if user and user.is_active and user.is_staff:
            recent.delete()
            rotate_token(request)
            audit(user,'staff.login',user.pk,'Password verified')
            return begin_session(redirect(landing(user)),user)
        data['error']=data['t']['invalid_login']
    return finish_render(request,'ops/login.html',data)


@require_POST
def development_login(request):
    if not development_access(request):
        return HttpResponseForbidden('Local development only')
    user,created=get_user_model().objects.get_or_create(username='local-operator',defaults={'is_staff':True,'is_active':True})
    if created:
        user.set_unusable_password();user.save()
    if not user.is_staff or not user.is_active:
        return HttpResponseForbidden('Local staff disabled')
    user.groups.add(Group.objects.get_or_create(name='Administrator')[0])
    rotate_token(request)
    audit(user,'staff.development_login',user.pk,'Explicit loopback development sign-in')
    return begin_session(redirect('/ops/today?environment=development'),user)


@require_POST
def logout(request):
    token=request.COOKIES.get(COOKIE,'')
    StaffSession.objects.filter(token_hash=hashlib.sha256(token.encode()).hexdigest()).delete()
    response=redirect('/ops/login'); response.delete_cookie(COOKIE,path='/ops/')
    return response


@require_staff('Analyst','Support','Operations','Finance','Content manager')
def page(request, section='overview'):
    if request.path in {'/ops','/ops/'}:
        return redirect(landing(request.ops_user))
    if section not in SECTIONS or not allowed(request.ops_user,PAGE_ROLES[section]):
        return HttpResponseForbidden('Staff permission required')
    data=context(request,section)
    try:
        filters=Filters.from_request(request)
    except ValueError as error:
        return HttpResponseBadRequest(str(error))
    data['filters']=filters
    data['export_url']='/ops/export/'+ ('features' if section=='analytics/features' else 'jobs' if section=='jobs' else 'users')+'?'+data['query']
    data['can_export']=section in {'users','jobs','analytics/features'}
    if section in {'overview','analytics/acquisition','analytics/engagement','analytics/features'}:
        summary=report(filters)
        data.update(summary)
        data['metric_cards']=[
            {'label':data['t'][key],'value':summary['totals'][key], 'definition':data['t'][definition], 'suffix':'%' if key=='success_rate' else '', 'href':href}
            for key,definition,href in [('new_users','new_definition','/ops/analytics/acquisition'),('active_users','active_definition','/ops/analytics/engagement'),('completed','completed_definition','/ops/analytics/features'),('success_rate','success_definition','/ops/analytics/features')]
        ]
        data['recent_jobs']=filters.jobs().order_by('-created_at')[:6]
        data['chart_total']=summary['totals']['new_users']
    if section=='analytics/features':
        # A refused upload blocks every tool, so it is counted beside them.
        from .analytics_extra import upload_refusals
        data['upload_refusals']=upload_refusals(filters,data['t'])
        # AI PDF and AI Slides by category: made, picked, and how the documents fared.
        from .metrics import category_report
        data['category_report']=category_report(filters,data['t'],data['lang'])
        data['category_export_url']='/ops/export/categories?'+data['query']
    if section in {'analytics/acquisition','analytics/engagement'}:
        from .analytics_extra import engagement,services,sources
        data['cohorts']=cohorts=engagement(filters)
        label_cohorts(cohorts,data['t'])
        # Which ad link brought the newcomers, and which service people stopped at.
        if section=='analytics/acquisition':data['acquisition_sources']=sources(filters)
        else:data['service_steps']=services(filters)
    if section=='analytics/plans':
        from .analytics_extra import plans_screen
        # Its own tab, so it is found without scrolling past the funnel. Its
        # list names customers, so it is made only for staff who may open
        # their accounts.
        data['plans_screen']=plans_screen(filters,data['t'],with_viewers=data['can_search_users'])
    if section=='today':
        from .today import summary as today_summary
        data.update(today_summary(request,filters,data['t'],data['ok']))
        # Today's cards lead to the same day on the pages behind them.
        params=request.GET.copy();params.pop('p',None)
        params['lang']=data['lang']
        for key in ('date_from','date_to','timezone'):params[key]=getattr(data['today_filters'],key)
        data['today_query']=params.urlencode()
    if section in ANALYTICS:
        data['analytics_tabs']=[{'label':data['t'][PAGE_KEYS[path]],'url':'/ops/'+path+'?'+data['query'],'active':path==section}
                                for path in ANALYTICS if data['ok'](PAGE_ROLES[path])]
    if section in {'users','jobs','audit'}:
        if section=='users':
            search=request.GET.get('q','').strip()[:150]
            # A search looks through every account; the plain list shows who joined in the period.
            sort=request.GET.get('sort','new')
            rows=account_search(filters,search).order_by(USER_SORTS.get(sort,'-created_at'),'id')
            plan=request.GET.get('plan','')
            if plan in {'free','plus','premium'}:rows=rows.filter(plan=plan)
            data.update(search=search,plan_filter=plan,plan_tabs=['','free','plus','premium'],sort=sort if sort in USER_SORTS else 'new')
        elif section=='jobs':
            rows=filters.jobs().select_related('account').order_by('-created_at')
            state=request.GET.get('status','')
            if state:rows=rows.filter(status=state)
            data.update(status_filter=state,job_states=JOB_STATES)
        else:
            rows=AuditLog.objects.select_related('actor').filter(created_at__gte=filters.bounds[0],created_at__lt=filters.bounds[1]).order_by('-created_at')
            # Sign-ins outnumber everything else: a kind narrows the list to what was done.
            kind=request.GET.get('kind','')
            if kind in AUDIT_KINDS:
                match=Q()
                for code in AUDIT_KINDS[kind]:match|=Q(action__startswith=code) if code.endswith('.') else Q(action=code)
                rows=rows.filter(match)
            data.update(audit_kind=kind if kind in AUDIT_KINDS else '',
                        audit_kinds=[(key,data['t']['audit_kind_'+(key or 'all')]) for key in ['',*AUDIT_KINDS]])
        data['pagination']=Paginator(rows,30).get_page(request.GET.get('p'))
        if section=='audit':
            from .auth import DESCRIPTIONS
            for row in data['pagination']:
                row.changes=audit_changes(row.before,row.after)
                # The reason is shown only when it says more than the action's own words.
                row.described=DESCRIPTIONS.get(row.action,'')
    if section=='plans':
        from . import plans as plan_settings
        defaults=plan_settings.seed()['plans'];changed=plan_settings.overrides()
        data['plan_rows']=[plan_row(key,plan_settings.limits_for(key,value),bool(changed.get(key)),data['t'],data['lang'])
                           for key,value in defaults.items()]
        # Each field carries its seed value so an operator can see what they
        # are changing it from, and its bounds so the form refuses nonsense.
        data['plan_fields']=[{'name':name,'low':low,'high':high} for name,(low,high) in plan_settings.FIELDS.items()]
        # Fields are grouped the way an operator thinks about a plan.
        # A shared field is one value on every plan (plan_settings.SHARED): the
        # form says so beside it, since saving it here changes all three.
        data['plan_edit_rows']=[{'id':row['id'],'title':row['title'],'edited':row['edited'],
                                 'groups':[{'label':data['t'][group],
                                            'shared':all(name in plan_settings.SHARED for name in names),
                                            'fields':[{'name':name,'label':data['t'].get('field_'+name,name),
                                                       'low':plan_settings.FIELDS[name][0],'high':plan_settings.FIELDS[name][1],
                                                       'nullable':name in plan_settings.NULLABLE,
                                                       'shared':name in plan_settings.SHARED,
                                                       'date':name in plan_settings.DATES,'discount':name in plan_settings.DISCOUNT,
                                                       'yearly':name=='yearly_price_uzs',
                                                       'value':row.get(name),'seed':defaults[row['id']].get(name)}
                                                      for name in names if name in plan_settings.FIELDS and name in defaults[row['id']]]}
                                           for group,names in PLAN_GROUPS]}
                               for row in data['plan_rows']]
        data['can_edit_plans']=allowed(request.ops_user,['Finance','Content manager'])
    if section=='editor':
        from . import editor_settings
        from .integrations import EDITOR_BUDGETS,EDITOR_FLAGS,editor_config
        config=editor_config()
        data['editor_switches']=[{'name':name,'label':data['t']['editor_flag_'+name],'value':config[name]} for name in EDITOR_FLAGS]
        data['editor_budgets']=[{'name':name,'label':data['t']['editor_budget_'+name],'value':config[name],'low':editor_settings.BOUNDS[name][0],'high':editor_settings.BOUNDS[name][1]} for name in EDITOR_BUDGETS]
        data['can_edit_editor']=allowed(request.ops_user,['Operations'])
    if section=='categories':
        data.update(category_page(data['t'],data['lang']))
        data['can_edit_categories']=allowed(request.ops_user,['Operations'])
    if section=='system':data.update(system_page(system_snapshot(filters),data['t']))
    if section=='localization':data['locale_rows']=[{'id':key,'label':{'en':'English','uz':'O‘zbekcha','ru':'Русский'}.get(key,key),'count':len(value),'coverage':'100%'} for key,value in CATALOGS.items()]
    data['now']=timezone.now()
    data['section_template']='ops/sections/'+SECTIONS[section]+'.html'
    return finish_render(request,'ops/page.html',data)


# What each health check counts and when it needs someone: (key, state past
# the limit, limit). Files the bot has not sent are the one that is urgent.
SYSTEM_CHECKS=[('deliveries_waiting','bad',0),('outbox_pending','warn',20),('expired_pending','warn',0),('glyphs_dropped','warn',0)]


def system_page(snapshot,t):
    """The system checks with their state (ok, warn, bad), and what is stored."""
    checks=[{'key':key,'label':t[key],'value':snapshot[key],'hint':t['system_hint_'+key],
             'state':state if snapshot[key]>limit else 'ok'} for key,state,limit in SYSTEM_CHECKS]
    return {'system_checks':checks,'system_attention':sum(check['state']!='ok' for check in checks),
            'system_storage':[{'key':key,'label':t[key],'value':snapshot[key]} for key in ('stored_files','storage')]}


def label_cohorts(cohorts,t):
    """The engagement report in words, with the bars the tables draw.

    Signup steps are shares of everyone who joined. The bot's steps are counted
    in the period, not as one cohort: people already in the bot skip its first
    steps, so a step can count more than the one before. Its bar is of the
    busiest step, and the page says why a share over 100 is shown as a dash.
    """
    for item in cohorts['activity']:item['window']=t.get('window_%d'%item['days'],item['days'])
    first=cohorts['funnel'][0]['count'] if cohorts['funnel'] else 0
    for step in cohorts['funnel']:
        step['label']=t.get('step_'+step['event'].replace('.','_'),step['event'])
        step['share']=round(step['count']*100/first) if first else None
        step['width']=min(100,step['share'] or 0)
    top=max((row['count'] for row in cohorts['bot_funnel']),default=0)
    for row in cohorts['bot_funnel']:row['width']=round(row['count']*100/top) if top else 0
    cohorts['funnel_skips']=any(row['share'] is not None and row['share']>100 for row in cohorts['bot_funnel'])


def category_page(t,lang):
    """The switch and one row per category of each service, in the bot's order.

    Every entry but a retired one is listed, so the owner sees what is coming;
    only a ready one can be ticked. Each row says how it is drawn (a deck, or
    its PDF templates) and what a person must check before it is ready.
    """
    from apps.studio import categories
    from . import categories_settings
    switch=categories_settings.get()
    ticked=set(switch['live'])
    services=[]
    for feature,key in (('ai.pdf_topic','categories_service_pdf'),('ai.pptx','categories_service_slides')):
        shown={entry.id for entry in categories.live(feature)}
        rows=[{'id':entry.id,'label':entry.label(lang),'status':entry.status,'ready':entry.status=='ready',
               'ticked':entry.id in ticked,'live':entry.id in shown,
               'renderer':t['categories_deck'] if entry.service=='slides' else t['categories_template'],
               'renderer_detail':', '.join(entry.look.get('designs',()) if entry.service=='slides' else entry.templates),
               'gates':entry.raw.get('gates') or []}
              for entry in categories.for_feature(feature)]
        services.append({'feature':feature,'label':t[key],'rows':rows})
    return {'category_switch':switch,'category_services':services}


def plan_row(key,limits,edited,t,lang='en'):
    """One plan's card: its limits, what it costs today, and whether a stored discount has run out.

    An expired discount is left in the panel (it never blocks another edit) and
    the card says so, so the owner can tell "ended" from "none". The last day
    is written as the bot and the web write it (pricing.day_label).
    """
    from apps.commerce import pricing
    offer=pricing.plan_price(key,limits)
    until=pricing.parse_until(limits.get('discount_until'))
    label=''
    if offer and offer['discount']:
        label=t['discount_until'].format(date=pricing.day_label(until,lang))
    # The year paid at once, as customers are shown it: a discount never changes it.
    year=offer['yearly'] if offer else None
    def spaced(amount): return f'{amount:,}'.replace(',','\u00a0')
    yearly_label=t['yearly_line'].format(price=spaced(year['price']),per_month=spaced(year['per_month']),percent=year['percent']) if year else ''
    return {'id':key,'title':key.capitalize(),'edited':edited,**limits,'offer':offer,'discount_label':label,'yearly_label':yearly_label,
            'discount_ended':until is not None and pricing.ends_at(until)<=timezone.now()}


def account_search(filters,search):
    """Accounts matching a name, username, Telegram ID or account ID; or, with no search, those who joined in the period."""
    rows=filters.accounts(in_period=not search)
    if search:
        query=Q(id__icontains=search)|Q(username__icontains=search.lstrip('@'))|Q(display_name__icontains=search)
        if search.isdigit():query |= Q(telegram_user_id=int(search))
        rows=rows.filter(query)
    return rows


def audit_changes(before,after):
    """What an audited action changed, field by field, for the audit table."""
    before=before if isinstance(before,dict) else {}
    after=after if isinstance(after,dict) else {}
    def short(value):
        text=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,default=str)
        # Saved times are UTC ISO strings: show them like every other time on the page.
        try:moment=parse_datetime(text)
        except ValueError:moment=None
        if moment and timezone.is_aware(moment):text=date_format(timezone.localtime(moment),'d M Y · H:i')
        return text if len(text)<=60 else text[:57]+'…'
    rows=[]
    for key in list(dict.fromkeys([*before,*after]))[:8]:
        if key in before and key in after and before[key]==after[key]:continue
        rows.append({'key':key,'before':short(before[key]) if key in before else None,'after':short(after[key]) if key in after else None})
    return rows


@require_staff('Support')
def user_detail(request, pk):
    from apps.core.models import FileAsset
    from apps.core.policy import limits_for_plan,usage_snapshot
    from apps.commerce.services import active_period,staff_plan
    account=get_object_or_404(Account,pk=pk)
    data=context(request,'users');data.update({'account':account,'detail_type':'user','recent_jobs':account.jobs.order_by('-created_at')[:20]})
    # The browser tab names the customer, so several open ones can be told apart.
    data['title']=account.display_name or account.username or data['title']
    data['can_assign_plan']=allowed(request.ops_user,[])
    # This week as the customer sees it: used against the limit, as the bot and
    # the web say it, then what is left ("14 / 15" alone was read as fourteen
    # used). There is nothing to top up: support helps a customer who ran out
    # by assigning a plan.
    usage=usage_snapshot(account)
    data['week_resets_at']=usage['resets_at']
    def used_text(block):
        if block['limit'] is None:return data['t']['week_used'].format(n=block['used'])
        return data['t']['week_used_of'].format(used=block['used'],limit=block['limit'],left=block['remaining'])
    data['week_rows']=[{'label':data['t'][label],'used_text':used_text(usage[key]),**usage[key]}
                       for key,label in (('ai_documents','field_weekly_ai_documents'),('file_jobs','field_weekly_file_jobs'))]
    data['edits_per_file']=usage['edits_per_file']
    from apps.studio.tasks import lane_rows
    data['lane_rows']=[{'label':data['t']['editor_budget_'+row['kind']],'used_text':data['t']['lane_used'].format(seconds=row['seconds'],budget=row['budget']),'used':row['seconds'],'limit':row['budget']} for row in lane_rows(account)]
    data['plan_options']=['free','plus','premium']
    data['staff_plan']=staff_plan(account)
    period=active_period(account)
    data['paid_plan']=period.plan if period else ''
    # A blank price or discount is "none", not "unlimited" as a blank limit is.
    data['plan_limits']=[{'label':data['t'].get('field_'+key,key.replace('_',' ')),
                          'value':'—' if value is None and key.startswith(('price_','discount_')) else value}
                         for key,value in limits_for_plan(account.plan).items()]
    # Customer documents, newest first. Opening one is a separate audited act.
    # A deck's kept pictures and drawn slides are not documents: one deck has dozens of them. Spelled
    # out, because exclude() on a JSON key also drops every file with no such key.
    data['files']=FileAsset.objects.filter(Q(metadata__kind__isnull=True)|~Q(metadata__kind__in=('deck_photo','deck_slide')),account=account).order_by('-created_at')[:50]
    data['can_open_files']=allowed(request.ops_user,['Support','Operations'])
    # Their AI documents, counted and never shown: kept for changes until deleted, here when the customer asks.
    from apps.studio.keeping import KEPT_UNTIL
    from apps.studio.models import GenerationDraft
    drafts=GenerationDraft.objects.filter(account=account)
    data['documents']={'all':drafts.count(),'kept':drafts.filter(expires_at__gte=KEPT_UNTIL).count()}
    data['documents']['text']=data['t']['documents_count'].format(**data['documents'])
    if data['can_open_files']:
        from .generation_views import _rows
        data['generation_rows']=_rows(account.generation_records.select_related('job').order_by('-created_at')[:10],data['t'],data['lang'])
    # Card transfers are Finance's to see.
    if data['ok'](PAGE_ROLES['payments']):
        from apps.commerce.models import ManualPayment
        from .commerce_views import LABELS as MONEY_LABELS
        money=MONEY_LABELS[data['lang']]
        data['payment_rows']=[{'payment':row,'status':money.get('status_'+row.status,row.status)}
                              for row in ManualPayment.objects.filter(account=account).order_by('-created_at')[:20]]
    # Invitations: what the customer sees in the bot and on the web, and the
    # Plus months they were given. Read only; nothing is counted from here.
    from apps.commerce.referrals import progress as invite_progress
    from apps.commerce.models import ReferralReward
    invites=invite_progress(account)
    invites['before']=invites['qualified_total']-invites['counted']
    invites['next_days']=30*invites['next_reward']['months']
    invites['next_text']=data['t']['invites_next_value'].format(have=invites['next_reward']['have'],step=invites['step'],days=invites['next_days'])
    invites['reward_rows']=ReferralReward.objects.filter(inviter=account).select_related('period').order_by('tier')
    data['invites']=invites
    # How they rated our services: counted, and the newest few with their words.
    from .rating_views import account_ratings
    data['ratings']=account_ratings(account,data['t'],data['lang'])
    audit(request.ops_user,'account.metadata_view',pk,'Staff inspected account metadata')
    return finish_render(request,'ops/user.html',data)


@require_staff('Operations','Support')
def job_detail(request, pk):
    job=get_object_or_404(Job.objects.select_related('account'),pk=pk)
    data=context(request,'jobs');data['can_cancel']=allowed(request.ops_user,['Operations']) and job.status=='queued';data.update({'job':job,'detail_type':'job'})
    from .rating_views import service_label
    data['title']=service_label(job.feature_id,data['lang'])
    # Why the model's reply was refused, in the page's language, when that ended the job.
    from .provider_usage import failure_reason
    data['failure_reason']=failure_reason(job,data['lang'])
    # The customer's rating of this task, once they were asked or rated it.
    from .rating_views import job_rating
    data['rating']=job_rating(job,data['t'],data['lang'])
    # How long it took, and the AI request behind it for staff who may open one.
    if job.completed_at and job.created_at:
        minutes,seconds=divmod(max(0,round((job.completed_at-job.created_at).total_seconds())),60)
        unit_min,unit_s={'uz':('daq','son'),'ru':('мин','с')}.get(data['lang'],('min','s'))
        data['job_took']=' '.join(part for part in (f'{minutes} {unit_min}' if minutes else '',f'{seconds} {unit_s}' if seconds or not minutes else '') if part)
    from apps.studio.models import GenerationRecord
    if data['ok'](PAGE_ROLES['generations']):data['generation_id']=GenerationRecord.objects.filter(job=job).values_list('pk',flat=True).first()
    return finish_render(request,'ops/job.html',data)


@require_staff('Analyst','Operations','Finance')
def api_summary(request):
    try:filters=Filters.from_request(request)
    except ValueError as error:return JsonResponse({'error':str(error)},status=400)
    return JsonResponse(report(filters))


def csv_cell(value):
    text=str(value if value is not None else '')
    return "'"+text if text.lstrip().startswith(('=','+','-','@','\t','\r','\n')) else text


@require_staff('Analyst','Support','Operations')
def export(request, kind):
    roles={'users':['Support'],'jobs':['Operations','Support'],'features':['Analyst','Operations'],'categories':['Analyst','Operations']}
    if kind not in roles or not allowed(request.ops_user,roles[kind]):return HttpResponseForbidden('Staff permission required')
    try:filters=Filters.from_request(request)
    except ValueError as error:return HttpResponseBadRequest(str(error))
    output=io.StringIO();writer=csv.writer(output)
    # Times are in the viewer's zone, like on the page, and carry their UTC offset.
    local=lambda value:timezone.localtime(value) if isinstance(value,datetime) and timezone.is_aware(value) else value
    writer.writerow(['definitions_version',DEFINITIONS_VERSION]);writer.writerow(['generated_at',timezone.localtime().isoformat()]);writer.writerow(['times_timezone',viewer_zone()])
    for key,value in filters.__dict__.items():writer.writerow([key,csv_cell(value)])
    if kind=='users':
        fields=['id','telegram_user_id','display_name','locale','plan','first_verified_channel','source','created_at']
        records=account_search(filters,request.GET.get('q','').strip()[:150]).order_by('-created_at')
        if request.GET.get('plan','') in {'free','plus','premium'}:records=records.filter(plan=request.GET['plan'])
        if records.count()>10000:return HttpResponseBadRequest('Narrow filters to at most 10000 rows')
        rows=records.values_list(*fields)
    elif kind=='jobs':
        fields=['id','account_id','feature_id','status','origin_channel','created_at','completed_at','error_code']
        records=filters.jobs().order_by('-created_at')
        if request.GET.get('status'):records=records.filter(status=request.GET['status'])
        if records.count()>10000:return HttpResponseBadRequest('Narrow filters to at most 10000 rows')
        rows=records.values_list(*fields)
    elif kind=='categories':
        # Ids, counts and shares only, as on the tools page: never a request or who made it.
        from .metrics import CATEGORY_CODES,category_report
        fields=['category','chosen','choosers','attempts','succeeded','failed','canceled','no_op','users','failure_rate',*CATEGORY_CODES]
        rows=([row['id' if f=='category' else f] for f in fields] for row in category_report(filters,CATALOGS['en'])['rows'])
    else:
        fields=['feature_id','attempts','succeeded','failed','canceled','no_op','users'];rows=([row[f] for f in fields] for row in report(filters)['feature_rows'])
    writer.writerow(fields)
    for row in rows:writer.writerow([csv_cell(local(value)) for value in row])
    audit(request.ops_user,'report.export',kind,'User-requested filtered CSV export',after=filters.__dict__)
    response=HttpResponse('\ufeff'+output.getvalue(),content_type='text/csv; charset=utf-8')
    response['Content-Disposition']=f'attachment; filename="docmaster-{kind}.csv"'
    return response
