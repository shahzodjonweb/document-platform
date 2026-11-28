from datetime import timedelta
from dataclasses import replace
from django.db.models import Count,Min
from django.utils import timezone
from apps.core.models import AnalyticsEvent,Job

def engagement(filters):
    start,end=filters.bounds;as_of=min(end,timezone.now())
    # Activity is filtered by event channel, independent of the signup channel.
    accounts=replace(filters,channel='').accounts(False)
    events=AnalyticsEvent.objects.filter(account__in=accounts,occurred_at__lt=as_of,event_type__in=('job.accepted','practice.completed'))
    if filters.channel:events=events.filter(channel=filters.channel)
    cohort=list(filters.accounts().values('id','created_at'))
    stages=[]
    for name in ('account.created','upload.accepted','quote.created','job.succeeded'):
        count=AnalyticsEvent.objects.filter(account_id__in=[a['id'] for a in cohort],occurred_at__gte=start,occurred_at__lt=end,event_type=name).values('account_id').distinct().count()
        stages.append({'event':name,'count':len(cohort) if name=='account.created' else count})
    retention=[]
    # Small first-stage reporting queries; mature buckets only, never count future windows as zero.
    for day in (1,7,30):
        mature=[a for a in cohort if a['created_at']+timedelta(days=day+1)<=as_of]
        retained=0
        for a in mature:
            retained+=events.filter(account_id=a['id'],occurred_at__gte=a['created_at']+timedelta(days=day),occurred_at__lt=a['created_at']+timedelta(days=day+1)).exists()
        retention.append({'day':day,'eligible':len(mature),'retained':retained,'percent':round(retained*100/len(mature),1) if mature else None})
    activity=[{'days':days,'users':events.filter(occurred_at__gte=as_of-timedelta(days=days)).values('account_id').distinct().count()} for days in (1,7,30)]
    return {'funnel':stages,'retention':retention,'activity':activity,'as_of':as_of,'bot_funnel':bot_funnel(filters)}


# What each step of the bot funnel is called, in the admin's three languages.
FUNNEL_LABELS={
    'bot.start':('Opened the bot','Botni ochdi','Открыли бота'),
    'bot.language':('Chose a language','Til tanladi','Выбрали язык'),
    'bot.verified':('Passed the one-tap check','Tekshiruvdan o‘tdi','Прошли проверку'),
    'bot.home':('Saw the menu','Menyuni ko‘rdi','Увидели меню'),
    'service.chosen':('Chose a service','Xizmat tanladi','Выбрали сервис'),
    'gate.shown':('Were asked to join the channel','Kanalga a’zo bo‘lish so‘raldi','Попросили подписаться'),
    'gate.joined':('Joined the channel','Kanalga a’zo bo‘ldi','Подписались'),
    'ai.described':('Described a document','Hujjatni tasvirladi','Описали документ'),
    'job.accepted':('Started a task','Vazifani boshladi','Запустили задачу'),
    'job.succeeded':('Got a result','Natija oldi','Получили результат'),
}


def bot_funnel(filters):
    """How many people reached each step in the bot in the period, and the share who went on.

    A step is counted once per person: before an account exists a person is a
    hashed visitor, after it their account.
    """
    from apps.core.funnel import BEFORE_ACCOUNT,STEPS
    start,end=filters.bounds
    events=AnalyticsEvent.objects.filter(occurred_at__gte=start,occurred_at__lt=end,channel='bot',
                                         environment=filters.environment)
    rows=[];previous=None
    for name in STEPS:
        found=events.filter(event_type=name)
        if name in BEFORE_ACCOUNT:
            count=len({(properties or {}).get('visitor') for properties in found.values_list('properties',flat=True)}-{None})
        else:
            count=found.exclude(account=None).values('account_id').distinct().count()
        share=round(count*100/previous) if previous else None
        en,uz,ru=FUNNEL_LABELS[name]
        rows.append({'event':name,'count':count,'share':share,'label_en':en,'label_uz':uz,'label_ru':ru})
        previous=count
    return rows if any(row['count'] for row in rows) else []


def plans_screen(filters,t,with_viewers=False):
    """Who opened the plans screen in the bot in the period, how often, from where, and what they did next.

    A person is an account; every opening is a view, repeats included. What
    after: a card-transfer request opened, and a payment made, which is a card
    transfer the owner approved. Money given back is not a payment: a refunded
    card transfer is no longer 'approved'. Days are counted in the report's
    zone, the viewer's own unless they pick another.

    `t` is the admin's labels in the viewer's language. The list of who looked
    names customers, so it is only made when `with_viewers` says the viewer may
    open their accounts.
    """
    from zoneinfo import ZoneInfo
    from datetime import date
    from django.db.models import CharField,Exists,OuterRef,Subquery,Value
    from django.db.models.fields.json import KT
    from django.db.models.functions import Coalesce,TruncDate
    from apps.commerce.models import ManualPayment
    from apps.core.models import Account
    start,end=filters.bounds
    # Every view is the bot's, so a web or Mini App channel filter leaves none.
    events=AnalyticsEvent.objects.filter(event_type='plans.viewed',occurred_at__gte=start,occurred_at__lt=end,
                                         channel=filters.channel or 'bot',environment=filters.environment)
    if filters.locale:events=events.filter(locale=filters.locale)
    # A view from before sources were kept says nothing: it is 'other' too.
    def source():return Coalesce(KT('properties__source'),Value('other'),output_field=CharField())
    def label(key):return t.get('plans_from_'+str(key),t['plans_from_other'])
    def share(part,whole):return round(part*100/whole) if whole else None
    views=events.count()
    people=events.exclude(account=None).values('account_id').distinct().count()
    result={'views':views,'people':people,'daily':[],'by_source':[],'by_plan':[],'started':0,'paid':0,
            'started_share':None,'paid_share':None,'started_note':'','paid_note':'','viewers':[],'with_viewers':with_viewers}
    if not views:return result
    per_day={str(row['day']):row for row in events.annotate(day=TruncDate('occurred_at',tzinfo=ZoneInfo(filters.timezone)))
             .values('day').annotate(views=Count('id'),people=Count('account_id',distinct=True)).order_by('day')}
    day,stop=date.fromisoformat(filters.date_from),date.fromisoformat(filters.date_to)
    while day<stop:
        row=per_day.get(str(day),{})
        result['daily'].append({'date':str(day),'label':day.strftime('%d.%m'),'views':row.get('views',0),'people':row.get('people',0)})
        day+=timedelta(days=1)
    highest=max([row['views'] for row in result['daily']]+[1])
    for row in result['daily']:row['height']=round(100*row['views']/highest,1)
    result['by_source']=[{'source':row['source'],'label':label(row['source']),'views':row['views'],'people':row['people']}
                         for row in events.annotate(source=source()).values('source')
                         .annotate(views=Count('id'),people=Count('account_id',distinct=True)).order_by('-views','source')]
    order={'free':0,'plus':1,'premium':2}
    result['by_plan']=sorted(events.values('plan_at_event').annotate(views=Count('id'),people=Count('account_id',distinct=True)).order_by(),
                             key=lambda row:(order.get(row['plan_at_event'],3),row['plan_at_event']))
    # One row per person, worked out in the database: when they first looked
    # in the period, and whether a card request or a payment came after that.
    mine=events.filter(account_id=OuterRef('pk'))
    viewers=Account.objects.filter(pk__in=events.values('account_id')).annotate(
        first_view=Subquery(mine.order_by('occurred_at').values('occurred_at')[:1]))
    requested=ManualPayment.objects.filter(account_id=OuterRef('pk'),created_at__gte=OuterRef('first_view'))
    # An inPAY payment is started once its page exists, and paid when real money came (a test key's payments are neither).
    from apps.commerce.models import Checkout
    online=Checkout.objects.filter(account_id=OuterRef('pk'),created_at__gte=OuterRef('first_view'),livemode=True).exclude(status='created')
    viewers=viewers.annotate(started=Exists(requested)|Exists(online),paid=Exists(requested.filter(status='approved'))|Exists(online.filter(status='paid')))
    result['started']=viewers.filter(started=True).count()
    result['paid']=viewers.filter(paid=True).count()
    result['started_share'],result['paid_share']=share(result['started'],people),share(result['paid'],people)
    # "50% of the people who looked", worded for each language.
    for key in ('started','paid'):
        part=result[key+'_share']
        result[key+'_note']=t['plans_of_people'].format(n=part) if part is not None else t[f'plans_{key}_definition']
    if with_viewers:
        latest=mine.order_by('-occurred_at')
        recent=viewers.annotate(
            last_view=Subquery(latest.values('occurred_at')[:1]),
            last_source=Subquery(latest.annotate(source=source()).values('source')[:1]),
            last_plan=Subquery(latest.values('plan_at_event')[:1]),
            view_count=Subquery(mine.order_by().values('account_id').annotate(n=Count('id')).values('n')[:1]),
        ).only('id','display_name','username','telegram_user_id').order_by('-last_view','pk')[:50]
        result['viewers']=[{'id':row.pk,'name':row.display_name or row.username or str(row.pk),'username':row.username,
                            'telegram_user_id':row.telegram_user_id,'plan':row.last_plan,'views':row.view_count,
                            'last_view':row.last_view,'source':label(row.last_source),'started':row.started,
                            'paid':row.paid} for row in recent]
    return result


def upload_refusals(filters,t):
    """How many uploads were refused in the period, why, and what share of all uploads that is.

    A refusal is kept with its reason code alone (apps/core/services.upload_file),
    never the file's name or contents. The share is of every upload tried,
    accepted and refused, counted only from when refusals began to be kept, so
    a period that starts earlier does not make it look smaller than it is. That
    moment is the first refusal recorded, not the date this shipped, which a
    late deploy would have made wrong.
    """
    from django.db.models import CharField,Value
    from django.db.models.fields.json import KT
    from django.db.models.functions import Coalesce
    start,end=filters.bounds
    since=(AnalyticsEvent.objects.filter(event_type='upload.refused',environment=filters.environment)
           .order_by('occurred_at').values_list('occurred_at',flat=True).first())
    events=AnalyticsEvent.objects.filter(occurred_at__gte=max(start,since) if since else start,occurred_at__lt=end,
                                         environment=filters.environment,event_type__in=('upload.accepted','upload.refused'))
    if filters.channel:events=events.filter(channel=filters.channel)
    if filters.locale:events=events.filter(locale=filters.locale)
    refused=events.filter(event_type='upload.refused')
    tried=events.count()
    def share(part):return round(part*100/tried,1) if tried else None
    rows=[{'code':row['code'],'label':t.get('refused_'+row['code'],''),'refusals':row['refusals'],'people':row['people'],
           'share':share(row['refusals'])}
          for row in refused.annotate(code=Coalesce(KT('properties__code'),Value('unknown'),output_field=CharField()))
          .values('code').annotate(refusals=Count('id'),people=Count('account_id',distinct=True)).order_by('-refusals','code')]
    count=sum(row['refusals'] for row in rows)
    people=refused.values('account_id').distinct().count()
    return {'tried':tried,'refused':count,'share':share(count),'people':people,'rows':rows,
            'people_note':t['refusals_people'].format(n=people),'tried_note':t['refusals_tried'].format(n=tried),
            'since':since if since and start<since else None}


# More tags than this and the smallest share one row, so a typo'd or one-off
# tag cannot push the real ads off the page.
SOURCE_ROWS = 30


def sources(filters):
    """Where the people who joined in the period came from, and how far each group got.

    A row for each tag on a bot link (t.me/<bot>?start=<tag>, Account.source),
    one for invite links, and one for neither. "Opened the bot" counts the
    people whose first message that day carried the tag, before any account
    exists; the rest is about the accounts made in the period, by now: who got
    a document, who got one again on another day, who paid real money.
    """
    from collections import defaultdict
    from zoneinfo import ZoneInfo
    from apps.commerce.models import Payment, Referral
    from apps.core import funnel
    start,end=filters.bounds
    cohort=filters.accounts();accounts=list(cohort.values_list('id','source'))
    # Subqueries, not lists of ids: a busy month must not run into the database's limit on parameters.
    invited=set(Referral.objects.filter(invitee__in=cohort).values_list('invitee_id',flat=True))
    groups=defaultdict(list)
    for pk,source in accounts:groups[source or (funnel.INVITE if pk in invited else '')].append(pk)
    zone=ZoneInfo(filters.timezone);days=defaultdict(set)
    for pk,created in Job.objects.filter(account__in=cohort,status='succeeded').values_list('account_id','created_at'):
        days[pk].add(created.astimezone(zone).date())
    # Plus months earned by inviting friends are zero-amount 'referral' payments: never money.
    paid=set(Payment.objects.filter(account__in=cohort,currency='UZS',sandbox=filters.environment=='development')
             .exclude(provider='referral').values_list('account_id',flat=True))
    # Who opened the bot is known only in the bot, before an account (and so a language) exists.
    opened=defaultdict(set);count_opened=filters.channel in ('','bot') and not filters.locale
    if count_opened:
        for properties in AnalyticsEvent.objects.filter(event_type='bot.start',channel='bot',environment=filters.environment,
                                                        occurred_at__gte=start,occurred_at__lt=end).values_list('properties',flat=True):
            properties=properties or {}
            if properties.get('visitor'):opened[properties.get('source') or ''].add(properties['visitor'])
    def share(part,whole):return round(part*100/whole) if whole else None
    def row(key,members,visitors):
        made=sum(1 for pk in members if days.get(pk));back=sum(1 for pk in members if len(days.get(pk,()))>1)
        return {'tag':key if key not in ('',funnel.INVITE) else '','invite':key==funnel.INVITE,'none':key=='','other':False,
                'opened':len(visitors) if count_opened else None,'accounts':len(members),'made':made,'made_share':share(made,len(members)),
                'back':back,'back_share':share(back,len(members)),'paid':sum(1 for pk in members if pk in paid)}
    tags=sorted({key for key in set(groups)|set(opened) if key not in ('',funnel.INVITE)},
                key=lambda key:(-len(groups.get(key,())),-len(opened.get(key,())),key))
    rows=[row(key,groups.get(key,[]),opened.get(key,set())) for key in tags[:SOURCE_ROWS]]
    rest=tags[SOURCE_ROWS:]
    if rest:
        other=row('~',[pk for key in rest for pk in groups.get(key,[])],set().union(*(opened.get(key,set()) for key in rest)))
        other.update(tag='',other=True);rows.append(other)
    for key in (funnel.INVITE,''):
        if groups.get(key) or opened.get(key):rows.append(row(key,groups.get(key,[]),opened.get(key,set())))
    from operations.integrations import telegram_config
    return {'rows':rows,'tagged':sum(len(groups[key]) for key in tags),'accounts':len(accounts),'bot':telegram_config()['username'] or 'bot'}


def services(filters):
    """Which service people chose in the bot in the period, and how many went on with it.

    Each person counts once per service, from the first time they chose it in
    the period. Described (AI services only), started and got a result are
    counted up to now, for that same service, from that first choice on.
    """
    start,end=filters.bounds
    accounts=filters.accounts(False)
    events=AnalyticsEvent.objects.filter(channel='bot',environment=filters.environment,account__in=accounts)
    first={}
    for pk,feature,at in (events.filter(event_type='service.chosen',occurred_at__gte=start,occurred_at__lt=end)
                          .exclude(feature_id='').values_list('account_id','feature_id','occurred_at')):
        if (pk,feature) not in first or at<first[(pk,feature)]:first[(pk,feature)]=at
    if not first:return []
    features={feature for _,feature in first}
    def after(rows):
        seen=set()
        for pk,feature,at in rows:
            if (pk,feature) in first and at>=first[(pk,feature)]:seen.add((pk,feature))
        return seen
    described=after(events.filter(event_type='ai.described',occurred_at__gte=start,feature_id__in=features)
                    .values_list('account_id','feature_id','occurred_at'))
    jobs=Job.objects.filter(created_at__gte=start,account__in=accounts,feature_id__in=features)
    started=after(jobs.values_list('account_id','feature_id','created_at'))
    succeeded=after(jobs.filter(status='succeeded').values_list('account_id','feature_id','created_at'))
    rows=[]
    for feature in features:
        chose=[key for key in first if key[1]==feature]
        count=lambda found:sum(1 for key in chose if key in found)
        went=count(started)
        rows.append({'feature_id':feature,'chose':len(chose),
                     # Only an AI service asks for a description; a file tool goes straight to its files.
                     'described':count(described) if feature.startswith('ai.') else None,
                     'started':went,'succeeded':count(succeeded),'share':round(went*100/len(chose))})
    return sorted(rows,key=lambda row:(-row['chose'],row['feature_id']))
