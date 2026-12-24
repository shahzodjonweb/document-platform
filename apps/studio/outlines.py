"""Separately confirmed outline authoring before the full document generation."""
import copy
import json
from django.db.models import F
from apps.core.errors import DomainError
from apps.core.policy import plan_limits
from operations.integrations import ai_config
from .models import GenerationDraft,ProviderUsage
from .domain import generation_quote,unpack,pack,validate_content



def _payload(data):
    value=copy.deepcopy(data)
    value['prompt']='Create a concise reviewable outline, not the full document. Each section body must be at most 500 characters describing what to cover. No questions or speaker notes. Preserve section IDs. Original request: '+data['prompt']
    # A deck's outline chooses its layouts, photos included, so the customer can
    # review them before the paid run keeps them.
    value['options']={'question_count':0,'length':len(data['content']['sections']),'outline_only':True,
                      'image_cap':data['options'].get('image_cap',0),
                      # A document's look and layouts are planned with its outline.
                      **{key:data['options'][key] for key in ('wants_layouts','wants_design','template_style')
                         if key in data['options']},
                      # A category deck is planned on its slots, as it is written, in the version it is made from.
                      **{key:data['options'][key] for key in ('category','category_locale')
                         if data['options'].get(key) is not None}}
    value['content']['questions']=[]
    value.pop('revision',None)
    # The brief as the customer wrote it, for what it lists (topics.required).
    value['_brief']=data['prompt']
    return value


def create_outline_quote(account,draft_id,version):
    from .domain import allowed
    plan_limits(account)
    if not allowed(account,'ai.outline'):raise DomainError('feature_not_in_plan',403)
    # The quote is returned only once its stage is set: an outline is checked
    # against the week's documents but never counted as one (apps/core/allowance.py).
    from django.db import transaction
    with transaction.atomic():
        quote=generation_quote(account,draft_id,version)
        draft=GenerationDraft.objects.get(id=draft_id,account=account);data=unpack(draft.encrypted_data)
        # A change request is planned from the document it changes, not from an
        # outline of the request: an outline would replace the document's text
        # with one-line summaries that the paid change is then told to keep.
        # A CV has nothing to plan: its eight sections are fixed and it is
        # written from the customer's facts in one call. Nor has a category
        # paper: its parts are its catalogue entry's, and a one-line plan of
        # them would replace what each part is told to hold (the bot never
        # offers one; a category deck is planned like any deck).
        from .domain import CV,_bounds
        if data.get('revision') or draft.feature_id==CV or _bounds(data) is not None:
            raise DomainError('invalid_parameters')
        cfg=ai_config()
        if cfg['mode']!=quote.policy['provider_mode'] or cfg['model']!=quote.policy['provider_model']:raise DomainError('provider_changed',409)
        if cfg['mode']=='openai':
            from .provider import enforce_input_budget
            enforce_input_budget(cfg,_payload(data),'ai.outline',plan_limits(account)['max_ai_input_tokens'])
        quote.parameters={**quote.parameters,'stage':'outline'}
        quote.policy={**quote.policy,'tariff_version':'outline-draft-staging-v1'}
        quote.save(update_fields=['parameters','policy'])
        return quote


def execute_outline(job,draft,data,original,config,output_dir,deadline=None):
    from .provider import generate
    warnings=[]
    if config['mode']=='openai':
        try:
            raw,usage=generate(config,_payload(data),'ai.outline',job.id,token_limit=job.policy['generation_bounds']['input_tokens'],
                               deadline=deadline)
            content=validate_content(job.account,raw,data['output_format'])
            # The plan is in the document's language and alphabet, like the document.
            from .quality import normalise
            content=normalise(content,data['output_locale'])
            # A deck's look is chosen while it is planned; the paid run keeps it.
            from . import deck_designs,doc_designs
            (deck_designs if data['output_format']=='pptx' else doc_designs).remember(data,raw,replace=True)
            # An outline is headings and a sentence each. A model that writes more
            # than that, or adds questions nobody asked for, is cut back to the
            # shape of an outline — it does not cost the customer the job.
            expected=data['content']['sections']
            if content['questions']:content['questions']=[];warnings.append('questions_trimmed')
            if len(content['sections'])>len(expected):
                content['sections']=content['sections'][:len(expected)];warnings.append('sections_trimmed')
            content['sections']=[{**s,'body':s['body'][:500],'notes':''} for s in content['sections']]
            # Identity is not negotiable: a confirmed outline's sections may be
            # rewritten but never replaced, reordered or dropped.
            if [s['id'] for s in content['sections']]!=[s['id'] for s in expected]:raise DomainError('invalid_parameters')
            for ref in content['citations']:
                source=next((s for s in data['excerpts'] if s['asset_id']==ref.get('asset_id') and s['page']==ref.get('page')),None)
                if not source or not ref.get('quote') or ref['quote'] not in source['text']:raise DomainError('invalid_source_citation')
            ProviderUsage.objects.create(job=job,provider='openai_outline',model=config['model'],outcome='succeeded',**usage)
        except Exception:
            ProviderUsage.objects.create(job=job,provider='openai_outline',model=config['model'],outcome='failed')
            raise
    else:
        content={'title':data['content']['title'],'sections':[{**s,'body':s['body'][:500],'notes':''} for s in data['content']['sections']],'questions':[],'citations':data['content'].get('citations',[])}
        warnings.append('local_fixture_not_ai_generated')
    # The plan the customer reviews already carries their title-slide lines, as the deck will.
    from . import title_lines
    content=title_lines.apply(data,content)
    path=output_dir/'outline.json';path.write_text(json.dumps(content,ensure_ascii=False,indent=2),encoding='utf-8')
    data['content']={**content,'questions':data['content']['questions']}
    data.pop('_source_seed',None)
    data.pop('_worded_in',None)
    # A new plan: the deck drawn before it is gone, and the document made from this draws its own.
    data.pop('_render',None)
    GenerationDraft.objects.filter(pk=draft.pk,version=draft.version,encrypted_data=original).update(encrypted_data=pack(data),version=F('version')+1)
    return {'artifacts':[{'path':str(path),'name':path.name,'title':content['title'],'mime_type':'application/json','page_count':1,'role':'user_document','metadata':{'kind':'text'}}],'metadata':{'engine':'outline-'+config['mode'],'warnings':warnings}}
