"""Owner-scoped domain services shared by HTTP, bot and durable workers."""
import hashlib
import json
import os
import shutil
import stat
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.db import transaction
from django.core.exceptions import ValidationError
from django.db.models import F
from django.utils import timezone
from .models import Account, FileAsset, Quote, Job, Artifact, OutboxEvent, AnalyticsEvent, SecretHandle
from .errors import DomainError
from .policy import page_cap, plan_limits, require_feature, usage_snapshot, payload_bytes, EDITOR_PARAMETER_BYTES, PARAMETER_BYTES, POLICY_VERSION

TERMINAL = ('succeeded', 'failed', 'canceled', 'no_op', 'expired')

# Where a job's result goes back to the customer's chat: the bot's own, and the Mini App's Send to chat.
TELEGRAM_ORIGINS = ('bot', 'mini_app')

def record_event(account, event_type, job=None, properties=None, channel='web', feature_id=''):
    return AnalyticsEvent.objects.create(account=account, event_type=event_type, feature_id=job.feature_id if job else feature_id, job=job, channel=channel, locale=account.locale, plan_at_event=account.plan, environment='development' if settings.DEBUG or account.is_test else 'production', properties=properties or {})

def storage_path(key):
    root = settings.PRIVATE_STORAGE_ROOT.resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root): raise DomainError('invalid_file', 400)
    return path

def engine_inspect(path, password=None, allow_links=False, sources=False):
    from processors.sandbox import inspect_file_sandbox as inspect_file
    try: return inspect_file(path, password=password, **({'allow_links': True} if allow_links else {}), **({'sources': True} if sources else {}))
    except Exception as exc:
        from processors import ProcessorError
        if isinstance(exc, ProcessorError): raise DomainError(exc.code) from None
        raise

# What a file may be uploaded for, beside any tool: 'cv_source' is a file a CV
# is made from (apps/studio/cv/sources.py), whose text is read, by the reader,
# and never converted. 'ai_source' is a file an AI PDF or AI Slides of a chosen
# category is made from (apps/studio/categories/sources.py): read, never
# converted, and it may also be a .txt or an old Word .doc. The bot and the
# web's category screen upload one; the public endpoint takes
# PUBLIC_UPLOAD_PURPOSES, as its published contract says. 'ielts_essay' is a
# photo, scan or file of an IELTS essay or question, read to text for the
# student to confirm (apps/ielts/reads.py), never converted.
UPLOAD_PURPOSES = ('', 'cv_source', 'ai_source', 'ielts_essay')
PUBLIC_UPLOAD_PURPOSES = ('', 'cv_source', 'ai_source', 'ielts_essay')
# Read, never converted: a Word file's clickable links are harmless in these.
READ_ONLY_PURPOSES = ('cv_source', 'ai_source', 'ielts_essay')
UPLOAD_SUFFIXES = ('.pdf','.png','.jpg','.jpeg','.webp','.tif','.tiff','.docx','.xlsx','.pptx','.txt','.odt','.ods','.odp')
# A category's sources are the owner's list and nothing else: the reader has
# text for these alone, and an image is never a source (there is no OCR).
AI_SOURCE_SUFFIXES = ('.pdf','.docx','.doc','.txt')
# An essay is handwriting on paper (photos, a scan) or typed (Word, text, a PDF).
IELTS_SUFFIXES = ('.pdf','.png','.jpg','.jpeg','.webp','.docx','.txt')

def upload_file(account, uploaded, channel='web', password=None, purpose=''):
    if purpose not in UPLOAD_PURPOSES: raise DomainError('invalid_parameters')
    # A refused file is counted by its reason alone, never its name or
    # contents, so the admin shows how often each refusal happens
    # (operations/analytics_extra.upload_refusals).
    try: asset = _stored_upload(account, uploaded, channel, password, purpose)
    except DomainError as exc:
        record_event(account, 'upload.refused', properties={'code': exc.code}, channel=channel)
        raise
    if purpose == 'cv_source':
        # Queued for the reader as it arrives, so the CV made from it seldom
        # waits (apps/studio/cv/reads.py). The file is kept whatever happens here.
        from apps.studio.cv.reads import enqueue
        enqueue(asset)
    return asset

def _stored_upload(account, uploaded, channel, password, purpose):
    limit = plan_limits(account)['max_file_mib'] * 1024 * 1024
    if uploaded.size > limit: raise DomainError('file_too_large', 413, {'max_bytes':limit})
    suffix = Path(uploaded.name.replace('\\','/')).suffix.lower()
    # An old Word .doc is only ever a category's source, read as text.
    if suffix not in {'ai_source': AI_SOURCE_SUFFIXES, 'ielts_essay': IELTS_SUFFIXES}.get(purpose, UPLOAD_SUFFIXES):
        raise DomainError('unsupported_file')
    key = f'inputs/{account.id}/{uuid.uuid4().hex}{suffix}'
    path = storage_path(key)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    hasher, size = hashlib.sha256(), 0
    try:
        with path.open('xb') as output:
            os.chmod(path, 0o600)
            for chunk in uploaded.chunks():
                size += len(chunk)
                if size > limit: raise DomainError('file_too_large', 413)
                hasher.update(chunk)
                output.write(chunk)
        # One file longer than a task may be is refused here, before any tool
        # is picked, as 'page_limit' with the figure: no tool could take it, so
        # the way past it is to split it before uploading. 'page_limit_exceeded'
        # is a task's files together, which fewer files or pages put right.
        # A Word or PowerPoint file with a clickable link in it (an email, a
        # LinkedIn address) is refused for the file tools, as it always was:
        # only a CV's or a category's own files take one, as they are read and
        # never converted. A category's source may also be a .txt or an old
        # .doc, counted in parts of the text (processors/source_text.pages).
        try: metadata = engine_inspect(path, password=password, **({'allow_links': True} if purpose in READ_ONLY_PURPOSES else {}),
                                       **({'sources': True} if purpose in ('ai_source','ielts_essay') else {}))
        except DomainError as exc:
            if exc.code == 'page_limit': raise DomainError('page_limit', 413, {'limit': page_cap(account)}) from None
            raise
        # The bytes decide the kind, not the name: a picture named .pdf is still no source.
        if purpose == 'ai_source' and metadata.get('kind') not in ('pdf','docx','doc','text'): raise DomainError('unsupported_file')
        if purpose == 'ielts_essay' and metadata.get('kind') not in ('pdf','docx','text','image'): raise DomainError('unsupported_file')
        if metadata.get('password_required'): raise DomainError('password_required')
        if metadata.get('page_count') is None: raise DomainError('conversion_preflight_unavailable')
        pages = int(metadata['page_count'])
        if pages <= 0: raise DomainError('invalid_file')
        if pages > page_cap(account): raise DomainError('page_limit', 413, {'limit': page_cap(account)})
        name = Path(uploaded.name.replace('\\','/')).name[:255]
        name = ''.join(c for c in name if ord(c) >= 32) or f'document{suffix}'
        asset = FileAsset.objects.create(account=account, name=name, object_key=key, mime_type=metadata['mime_type'], sha256=hasher.hexdigest(), size_bytes=size, page_count=pages, metadata=metadata, expires_at=timezone.now()+timedelta(hours=24))
        if metadata.get('encrypted') and password:
            from .secrets import create_secret
            handle = create_secret(account,password,asset)
            asset.metadata['password_secret_id'] = str(handle.id)
            asset.save(update_fields=['metadata'])
        from . import storage
        storage.save(key, metadata['mime_type'])
        record_event(account, 'upload.accepted', properties={'bytes':size,'pages':pages}, channel=channel)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return asset

def owned_assets(account, input_ids):
    if not isinstance(input_ids, list) or not input_ids or len(input_ids) > 50 or len(set(map(str,input_ids))) != len(input_ids):
        raise DomainError('invalid_inputs')
    try:
        ids = [str(uuid.UUID(str(v))) for v in input_ids]
        assets = {str(a.pk):a for a in FileAsset.objects.filter(account=account,id__in=ids,state='ready',expires_at__gt=timezone.now())}
    except (TypeError, ValueError): raise DomainError('invalid_inputs') from None
    if len(assets) != len(ids): raise DomainError('file_unavailable', 404)
    return [assets[v] for v in ids]

def verify_input_files(job, assets):
    """Verify quoted bytes with bounded reads before any engine/provider work.

    Database fingerprints alone cannot detect an accidentally replaced private
    object. Refuse non-regular files and size changes before reading; never hash
    an unbounded stream or trust mutable database metadata over the quote.
    """
    from .policy import SEED
    expected = job.quote.input_fingerprints
    if [{'id':str(a.pk),'sha256':a.sha256} for a in assets] != expected:
        raise DomainError('file_changed',409)
    if not assets: return []
    limits = job.policy.get('limits',{})
    caps = {}
    for key in ('max_file_mib','max_aggregate_input_mib'):
        value = limits.get(key)
        if type(value) is not int or value <= 0: raise DomainError('file_changed',409)
        caps[key] = min(value,max(plan[key] for plan in SEED['plans'].values()))*1024*1024
    if sum(a.size_bytes for a in assets) > caps['max_aggregate_input_mib']:
        raise DomainError('file_changed',409)
    paths = []
    for asset, fingerprint in zip(assets,expected):
        if not 0 < asset.size_bytes <= caps['max_file_mib']:
            raise DomainError('file_changed',409)
        from . import storage
        path = storage.local(asset.object_key)
        try:
            flags = os.O_RDONLY | getattr(os,'O_NONBLOCK',0) | getattr(os,'O_NOFOLLOW',0)
            with os.fdopen(os.open(path,flags),'rb') as source:
                before = os.fstat(source.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size != asset.size_bytes:
                    raise DomainError('file_changed',409)
                digest, remaining = hashlib.sha256(), asset.size_bytes
                while remaining:
                    chunk = source.read(min(1024*1024,remaining))
                    if not chunk: raise DomainError('file_changed',409)
                    digest.update(chunk); remaining -= len(chunk)
                if source.read(1): raise DomainError('file_changed',409)
                after = os.fstat(source.fileno())
                current = path.stat()
                identity = lambda value:(value.st_dev,value.st_ino,value.st_size,value.st_mtime_ns,value.st_ctime_ns)
                if identity(before) != identity(after) or identity(after) != identity(current) or digest.hexdigest() != fingerprint['sha256']:
                    raise DomainError('file_changed',409)
        except OSError:
            raise DomainError('file_changed',409) from None
        paths.append(path)
    return paths

def validate_inputs(account, feature_id, input_ids):
    require_feature(account, feature_id)
    assets = owned_assets(account, input_ids)
    # A kept draft's upload past its own day is held for a change of that draft, never a file tool's or the editor's
    # input: its result would serve it again (apps/studio/keeping.py). Said as a download of it says it: kept for the document.
    from apps.studio.keeping import held_past_its_day, held_refusal
    if any(held_past_its_day(a) for a in assets): raise held_refusal()
    limits = plan_limits(account)
    multi = feature_id in ('pdf.merge','pdf.images_to_pdf') or feature_id.startswith('editor.')
    cap = limits['max_merge_input_files'] if multi else 1
    if len(assets) > cap: raise DomainError('input_count_exceeded')
    if feature_id == 'pdf.merge' and len(assets) < 2: raise DomainError('merge_needs_two_files')
    if sum(a.size_bytes for a in assets) > limits['max_aggregate_input_mib']*1024*1024: raise DomainError('aggregate_size_exceeded', 413)
    if any(a.size_bytes > limits['max_file_mib']*1024*1024 for a in assets): raise DomainError('file_too_large', 413)
    if sum(a.page_count for a in assets) > page_cap(account): raise DomainError('page_limit_exceeded', 413)
    kinds = [a.metadata.get('kind') for a in assets]
    # A file uploaded for a CV may carry links (upload_file): never a file tool's.
    if any(a.metadata.get('external_hyperlinks') for a in assets): raise DomainError('external_content_unsupported')
    if feature_id.startswith('editor.') and (kinds[0]!='pdf' or any(k!='image' for k in kinds[1:])): raise DomainError('unsupported_file')
    if feature_id.startswith('ocr.') and any(k not in ('pdf','image') for k in kinds): raise DomainError('unsupported_file')
    if feature_id in ('convert.pdf_to_docx','convert.pdf_to_xlsx') and kinds != ['pdf']: raise DomainError('unsupported_file')
    if feature_id == 'convert.word_to_pdf' and kinds != ['docx']: raise DomainError('unsupported_file')
    if feature_id == 'convert.pptx_to_pdf' and kinds != ['pptx']: raise DomainError('unsupported_file')
    if feature_id == 'pdf.images_to_pdf' and any(k != 'image' for k in kinds): raise DomainError('unsupported_file')
    if feature_id.startswith('pdf.') and feature_id != 'pdf.images_to_pdf' and any(k != 'pdf' for k in kinds): raise DomainError('unsupported_file')
    return assets

# Images to PDF had two scan switches from 6 to 11 October 2026. Core 0018
# removed them from stored drafts, buttons, quotes and jobs, and the processor
# now rejects them. A web tab opened before 11 October and never reloaded still
# sends them; create_quote drops them and logs it. Delete this once that log
# line has been quiet for a few weeks.
RETIRED_IMAGE_SWITCHES = ('auto_crop', 'enhance_text')

def create_quote(account, feature_id, input_ids, parameters, secret_id=None):
    from processors import normalize_parameters, ProcessorError
    if not isinstance(parameters,dict) or payload_bytes(parameters) > (EDITOR_PARAMETER_BYTES if str(feature_id).startswith('editor.') else PARAMETER_BYTES): raise DomainError('invalid_parameters')
    retired = [key for key in RETIRED_IMAGE_SWITCHES if key in parameters] if feature_id == 'pdf.images_to_pdf' else []
    if retired:
        import logging
        logging.getLogger(__name__).warning('Quote for account %s: dropped retired images-to-PDF settings (%s) sent by an out-of-date client', account.pk, ', '.join(retired))
        parameters = {k: v for k, v in parameters.items() if k not in retired}
    if any(k.lower() in ('password','owner_password','user_password') for k in parameters): raise DomainError('feature_unavailable',409)
    # The combined job is a stored draft's (apps/studio/editor_domain.py), never a caller's to ask for.
    if str(feature_id).startswith('editor.') and 'combined' in parameters: raise DomainError('invalid_parameters')
    # A free account joins the owner's channels before using a service; asking
    # here tells them before they have set the task up, not after.
    from .channel_gate import require as require_channels
    require_channels(account)
    assets = validate_inputs(account,feature_id,input_ids)
    if feature_id.startswith('editor.'):
        from apps.studio.editor_policy import require_text_edit,validate_commands_access
        validate_commands_access(account,parameters.get('commands',[]))
        require_text_edit(parameters.get('commands',[]))
    if feature_id in ('pdf.protect','pdf.unlock_known'):
        from .secrets import get_secret
        if feature_id == 'pdf.unlock_known':
            if not assets[0].metadata.get('encrypted'): raise DomainError('not_encrypted')
            secret_id = secret_id or assets[0].metadata.get('password_secret_id')
        if not secret_id: raise DomainError('password_required')
        handle = get_secret(account,secret_id,asset=assets[0] if feature_id=='pdf.unlock_known' else None)
        secret_id = handle.id
    elif any(a.metadata.get('encrypted') for a in assets):
        raise DomainError('unlock_first')
    try: normalized = normalize_parameters(feature_id,parameters,[a.metadata for a in assets])
    except ProcessorError as exc: raise DomainError(exc.code) from None
    # Selection/removal can reduce output; split/merge/reorder preserve at most the input page total.
    pages = sum(a.page_count for a in assets)
    if feature_id == 'pdf.split' and normalized.get('ranges'):
        from processors.engine import parse_pages
        pages = max(pages, sum(len(parse_pages(r, assets[0].page_count)) for r in normalized['ranges']))
    if pages > page_cap(account): raise DomainError('page_limit_exceeded',413)
    quote = Quote.objects.create(account=account,feature_id=feature_id,secret_id=secret_id,parameters=normalized,input_ids=[str(a.pk) for a in assets],input_fingerprints=[{'id':str(a.pk),'sha256':a.sha256} for a in assets],policy={'plan':account.plan,'version':POLICY_VERSION,'tariff_version':'file-v1','limits':plan_limits(account)},expires_at=timezone.now()+timedelta(minutes=10))
    record_event(account,'quote.created',properties={'pages':pages},feature_id=feature_id)
    return quote

def quote_affordable(account, quote, count=1):
    """Whether this week's allowance still has room for the quote (and `count` file tasks)."""
    from .allowance import LIMIT_CODES, require_quote
    usage = usage_snapshot(account)
    try:
        require_quote(account, quote, count)
    except DomainError as exc:
        if exc.code in LIMIT_CODES: return False, usage
        raise
    return True, usage

@transaction.atomic
def submit_job(account, quote_id, idempotency_key, origin='web'):
    if not isinstance(idempotency_key,str) or not 8<=len(idempotency_key)<=128: raise DomainError('idempotency_key_required')
    # The channel rule is checked before the row lock (it may ask Telegram), and
    # never against a retry of a submission that already became a job, or was answered with one.
    answered = Quote.objects.filter(account=account,policy__reused__key=idempotency_key).exists()
    if not answered and not Job.objects.filter(account=account,idempotency_key=idempotency_key).exists():
        from .channel_gate import require as require_channels
        require_channels(account)
    # Row lock serializes quota and concurrency decisions per canonical account.
    account = Account.objects.select_for_update().get(pk=account.pk)
    request_hash = hashlib.sha256(json.dumps({'quote_id':str(quote_id)},sort_keys=True).encode()).hexdigest()
    existing = Job.objects.filter(account=account,idempotency_key=idempotency_key).first()
    if existing:
        if existing.request_hash != request_hash: raise DomainError('idempotency_conflict',409)
        return existing,False
    try: quote = Quote.objects.select_for_update().get(pk=quote_id,account=account)
    except (Quote.DoesNotExist,ValueError,ValidationError): raise DomainError('not_found',404) from None
    if Job.objects.filter(quote=quote).exists(): raise DomainError('quote_already_submitted',409)
    # A send answered with a job already there has no job of its own: its quote remembers it, as a Job row would.
    reused = quote.policy.get('reused')
    if reused:
        if reused['key'] != idempotency_key: raise DomainError('quote_already_submitted',409)
        return Job.objects.get(account=account,pk=reused['job']),False
    if answered: raise DomainError('idempotency_conflict',409)
    if quote.expires_at <= timezone.now(): raise DomainError('quote_expired',409)
    # Sent to the chat: asked for now, or when the send was reviewed.
    if origin == 'web' and quote.parameters.get('deliver') == 'chat': origin = 'mini_app'
    if origin == 'mini_app' and account.telegram_user_id is None: raise DomainError('telegram_link_required',409)
    from .allowance import draft_pointer, quote_kind, require_quote
    # An AI document also names its draft, and writing it again is the point of it.
    pointer = draft_pointer(quote.parameters) if quote_kind(quote) == 'file' else None
    if pointer:
        # What a send points at, read under its own lock, and the job it need not repeat if nothing has changed.
        from apps.studio.editor_domain import check_send
        reused = check_send(account,quote,idempotency_key,origin)
        if reused: return reused,False
    from apps.studio.domain import GENERATION_IDS, RENDER_IDS, validate_generation_quote
    from apps.ielts.features import AI_IDS as IELTS_IDS
    # Counted under the account lock, so quick repeated submissions cannot
    # each see room for one more.
    require_quote(account, quote)
    if quote.feature_id in GENERATION_IDS: assets = validate_generation_quote(account,quote)
    elif quote.feature_id in IELTS_IDS:
        # An essay check reads its essay from its attempt, never from files (apps/ielts/writing.py); a mock's job is never sent.
        from apps.ielts.execution import validate_quote as validate_ielts_quote
        assets = validate_ielts_quote(account,quote)
    elif quote.feature_id in RENDER_IDS:
        from apps.studio.render_export import validate_render_quote
        assets = validate_render_quote(account,quote)
    else: assets = validate_inputs(account,quote.feature_id,quote.input_ids)
    if quote.feature_id.startswith('editor.') and not pointer:
        from apps.studio.editor_policy import validate_commands_access
        validate_commands_access(account,quote.parameters.get('commands',[]))
    if quote.policy['plan'] != account.plan or quote.policy['version'] != POLICY_VERSION: raise DomainError('quote_policy_changed',409)
    if [{'id':str(a.pk),'sha256':a.sha256} for a in assets] != quote.input_fingerprints: raise DomainError('file_changed',409)
    if Job.objects.filter(account=account,status__in=('queued','running','finalizing')).count() >= plan_limits(account)['concurrent_jobs']: raise DomainError('concurrency_limit',409,retryable=True)
    if pointer:
        from apps.studio.editor_domain import require_send_room
        require_send_room(account,pointer)
    job = Job.objects.create(account=account,quote=quote,feature_id=quote.feature_id,parameters=quote.parameters,input_ids=quote.input_ids,policy=quote.policy,idempotency_key=idempotency_key,request_hash=request_hash,origin_channel=origin)
    if quote.secret_id:
        from .secrets import get_secret
        handle=get_secret(account,quote.secret_id)
        handle.job=job
        handle.save(update_fields=['job'])
    if quote.feature_id in IELTS_IDS:
        from apps.ielts.writing import submitted as ielts_submitted
        ielts_submitted(job)
    OutboxEvent.objects.create(job=job)
    # The runners are woken once this commits instead of finding it at their next look.
    from . import wakeups
    wakeups.notify_on_commit(wakeups.JOBS,*([wakeups.AI_JOBS] if quote.feature_id in GENERATION_IDS|IELTS_IDS else []))
    if quote.feature_id in GENERATION_IDS:
        from apps.studio.review import record_request
        record_request(job)
    # A send accepted in a draft's last minutes must find it, and all it draws, when its turn comes.
    if quote.feature_id in RENDER_IDS: _extend_draft(job, timezone.now()+timedelta(hours=1))
    record_event(account,'job.accepted',job=job,channel=origin)
    return job,True

def _extend_draft(job, deadline):
    """A result's draft, the deck pictures its pins name and its slides as last drawn, last as long as the result; never less than they already would.

    Only those: a picture from pins since replaced, or from an attempt that left none, goes by its own clock.
    The files the draft stands on (its sources and logo) go with it unless already expired, as a save or a change
    of it asks for them: a generation's result carries them on as its inputs, and a send has only its pictures.
    A draft a file was made from is kept for good instead (apps/studio/keeping.py): nothing here shortens it, and
    a send of one holds what it needs as it now stands, the files it stands on served to the send's end while their
    own day lasts (keeping.used).
    """
    from apps.studio import keeping
    from apps.studio.branding import generation_inputs
    from apps.studio.domain import unpack
    from apps.studio.models import GenerationDraft
    draft_id = (job.parameters or {}).get('generation_draft_id')
    draft = GenerationDraft.objects.filter(pk=draft_id,account=job.account).first() if draft_id else None
    if not draft: return
    data = unpack(draft.encrypted_data)
    if keeping.is_kept(draft.expires_at):
        keeping.hold(draft,data)
        # What it stands on is served to the end of the file's day, as below, unless its own day is over.
        return keeping.used(job.account.pk,generation_inputs(data),deadline)
    GenerationDraft.objects.filter(pk=draft.pk,expires_at__lt=deadline).update(expires_at=deadline)
    photos = (data.get('_render') or {}).get('photos') or {}
    pinned = [asset_id for photo in photos.values() for asset_id in (photo.get('asset_id'),*(c.get('asset_id') for c in photo.get('candidates') or [])) if asset_id]
    FileAsset.objects.filter(account=job.account,state='ready',metadata__kind='deck_photo',pk__in=pinned,expires_at__lt=deadline).update(expires_at=deadline)
    FileAsset.objects.filter(account=job.account,state='ready',pk__in=generation_inputs(data),expires_at__gt=timezone.now(),expires_at__lt=deadline).update(expires_at=deadline)
    from apps.studio.tasks import current_pictures
    FileAsset.objects.filter(account=job.account,state='ready',pk__in=current_pictures(draft),expires_at__lt=deadline).update(expires_at=deadline)

def _keep_draft(job):
    """The draft a document, deck or CV was just made from, kept for good: its ✏️ Make changes works however late (keeping.py)."""
    from apps.studio import keeping
    from apps.studio.models import GenerationDraft
    draft_id = (job.parameters or {}).get('generation_draft_id')
    draft = GenerationDraft.objects.filter(pk=draft_id,account=job.account).first() if draft_id else None
    if draft: keeping.keep(draft)

@transaction.atomic
def settle_job(job_id, status, error_code='', outputs=None, warnings=None, engine=''):
    job = Job.objects.select_for_update().select_related('account').get(pk=job_id)
    if job.status in TERMINAL: return job
    deadline = timezone.now()+timedelta(hours=24)
    from .naming import result_name
    for index,output in enumerate(outputs or []):
        path = Path(output['path'])
        key = str(path.relative_to(settings.PRIVATE_STORAGE_ROOT.resolve()))
        # The name the customer sees is made here, from what they gave; the key keeps the processor's fixed name.
        # Which draft made it: Edit under a result reopens that draft.
        source = {name:(job.parameters or {})[name] for name in ('editor_document_id','generation_draft_id') if (job.parameters or {}).get(name)}
        asset = FileAsset.objects.create(account=job.account,name=result_name(job,output,index,len(outputs)),object_key=key,mime_type=output['mime_type'],sha256=hashlib.sha256(path.read_bytes()).hexdigest(),size_bytes=path.stat().st_size,page_count=output.get('page_count',0),metadata={**output.get('metadata',{}),**source,'kind':{'application/pdf':'pdf','application/zip':'archive','application/vnd.openxmlformats-officedocument.wordprocessingml.document':'docx','application/vnd.openxmlformats-officedocument.presentationml.presentation':'pptx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':'xlsx','text/plain':'text','application/json':'text'}.get(output['mime_type'],'image'),'mime_type':output['mime_type'],'page_count':output.get('page_count',0),'encrypted':job.feature_id=='pdf.protect'},expires_at=deadline)
        artifact = Artifact.objects.create(account=job.account,job=job,file=asset,role=output.get("role","user_document"))
        from . import storage
        storage.save(key, output['mime_type'])
        if status == 'succeeded' and job.origin_channel in TELEGRAM_ORIGINS and job.account.telegram_user_id is not None:
            # Persist delivery in the settlement transaction: a worker can finish
            # after the initiating bot update returns, or while the bot restarts.
            # This only writes an outbox row; Telegram is contacted by the bot.
            from telegram.delivery import enqueue
            enqueue(artifact, f'job:{job.id}:{artifact.id}')
    from apps.studio.domain import GENERATION_IDS, RENDER_IDS
    # A send's inputs are its deck's pictures: they go with the deck, and only a file delivered moves it (_extend_draft).
    # An input a kept draft holds (its source, its logo) is never brought down to the task's day: its own day, which
    # serves it, is carried to the task's end instead, as long as it is not over (keeping.used).
    if job.feature_id not in RENDER_IDS:
        FileAsset.objects.filter(account=job.account,id__in=job.input_ids,expires_at__lt=deadline).update(expires_at=deadline)
        from apps.studio.keeping import used
        used(job.account_id,job.input_ids,deadline)
    if status == 'succeeded' and outputs:
        # An outline is a plan, not a file: its draft keeps its own day (allowance.file_made).
        if job.feature_id in GENERATION_IDS and (job.parameters or {}).get('stage') != 'outline': _keep_draft(job)
        elif job.feature_id in GENERATION_IDS|RENDER_IDS: _extend_draft(job,deadline)
        from apps.studio.review import keep_output
        keep_output(job)
    job.status,job.error_code,job.completed_at = status,error_code,timezone.now()
    job.warnings,job.engine,job.lease_expires_at = warnings or [],engine,None
    job.save(update_fields=['status','error_code','completed_at','warnings','engine','lease_expires_at'])
    if status == 'succeeded':
        # The bot asks how the service did once the files are in the chat (apps/core/ratings.py).
        from .ratings import offer_after_settle
        offer_after_settle(job)
    if not settings.LOCAL_SYNC_JOBS:
        from telegram.notifications import enqueue_notice
        enqueue_notice(job)
    if job.origin_channel in TELEGRAM_ORIGINS and job.account.telegram_user_id is not None:
        # The bot sends the file, or the notice, as soon as this commits (wakeups.py).
        from . import wakeups
        wakeups.notify_on_commit(wakeups.DELIVERIES)
    record_event(job.account,f'job.{status}',job=job,properties={'pages':sum(int(o.get('page_count') or 0) for o in outputs or [])},channel=job.origin_channel)
    OutboxEvent.objects.filter(job=job,topic='job.execute').update(delivered_at=timezone.now())
    SecretHandle.objects.filter(job=job).delete()
    return job

def _is_our_deck(job):
    """A PowerPoint → PDF of a deck this service drew, known by the job that made the file: it is drawn in the faces it was measured in. An upload has no such job, whatever it holds."""
    from apps.studio.domain import EXPORT, SLIDES
    return job.feature_id=='convert.pptx_to_pdf' and Artifact.objects.filter(account=job.account,file_id__in=job.input_ids,job__feature_id__in=(SLIDES,EXPORT)).exists()

def execute_job(job_id):
    from processors.sandbox import execute_sandbox as execute
    from processors import ProcessorError
    with transaction.atomic():
        job = Job.objects.select_for_update().select_related('account').get(pk=job_id)
        if job.status!='queued': return job
        job.status,job.started_at = 'running',timezone.now()
        # Ten minutes suits a file task. Work that knows it needs longer — a
        # document written in several provider calls — says so on its quote, and
        # the bounds keep a bad value from parking a worker or losing a job.
        requested = job.quote.policy.get('lease_seconds') if job.quote_id else None
        lease = min(2400,max(600,int(requested))) if isinstance(requested,(int,float)) else 600
        job.lease_expires_at = timezone.now()+timedelta(seconds=lease)
        job.attempt_count += 1
        job.save(update_fields=['status','started_at','lease_expires_at','attempt_count'])
    output_dir = storage_path(f'outputs/{job.account_id}/{job.id}')
    output_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    # Only a send of a stored draft reports in numbers. Other rows stay strings, which the image before this one can read.
    pointed = (job.parameters or {}).get('editor_document_id')
    try:
        from apps.studio.domain import GENERATION_IDS, RENDER_IDS
        if job.feature_id in RENDER_IDS:
            from apps.studio.render_export import pinned_files
            input_paths = pinned_files(job)
        else:
            assets = owned_assets(job.account,job.input_ids) if job.input_ids else []
            input_paths = verify_input_files(job,assets)
        secret=None
        if job.quote.secret_id:
            from .secrets import get_secret,decrypt
            secret=decrypt(get_secret(job.account,job.quote.secret_id,job=job))
        from apps.ielts.features import AI_IDS as IELTS_IDS
        if job.feature_id in GENERATION_IDS:
            from apps.studio.execution import execute_generation
            result = execute_generation(job,output_dir)
        elif job.feature_id in IELTS_IDS:
            from apps.ielts.execution import execute as execute_ielts
            result = execute_ielts(job,output_dir)
        elif job.feature_id in RENDER_IDS:
            from apps.studio.render_export import execute_render
            result = execute_render(job,output_dir)
        else:
            from processors.sandbox import execution_timeout
            from operations.integrations import editor_flags
            parameters = job.parameters
            if pointed:
                from apps.studio.editor_domain import parameters_to_run
                parameters = parameters_to_run(job,assets)
            elif job.feature_id.startswith('editor.'):
                # A job that carries its changes itself (a quote without a stored draft) waits for the switch as a draft's send does.
                from apps.studio.editor_policy import require_text_edit
                require_text_edit(parameters.get('commands',[]))
            # Whether edit_text may ask PdfCraft: the switch as it stands when the job runs.
            flags = editor_flags()
            pdfcraft = job.feature_id.startswith('editor.') and flags['pdfcraft']
            # Black-out keeps a page's words only with its own switch too, as the check that asked about the pages had it.
            vector_blackout = pdfcraft and flags['vector_blackout']
            result = execute(job.feature_id,input_paths,parameters,output_dir,secret=secret,timeout=execution_timeout(job.feature_id,len(input_paths)),deck_fonts=_is_our_deck(job),pdfcraft=pdfcraft,vector_blackout=vector_blackout)
        secret=None
        # A photo whose scan failed is kept as uploaded and the job succeeds;
        # the child's own log is discarded, so the worker log records it.
        scan_failures = result.get('metadata',{}).get('image_processing',{}).get('scan_failures',0)
        if scan_failures:
            import logging
            errors = sorted({row['scan_error'] for row in result['metadata']['image_processing']['pages'] if 'scan_error' in row})
            logging.getLogger(__name__).warning('Job %s: %s photo scan(s) failed (%s), kept as uploaded',job.id,scan_failures,', '.join(errors))
        no_op = result.get('no_op',False)
        outputs = result.get('artifacts',[]) if not no_op else []
        if not outputs and not no_op: raise DomainError('invalid_output')
        for output in outputs:
            path = Path(output['path']).resolve()
            if not path.is_relative_to(output_dir) or not path.is_file() or path.stat().st_size == 0: raise DomainError('invalid_output')
            if output['mime_type']=='application/pdf' and job.feature_id!='pdf.protect':
                checked=engine_inspect(path)
                if checked['page_count']!=output.get('page_count'):raise DomainError('invalid_output')
                output['metadata']={**output.get('metadata',{}),**checked}
        details = result.get('metadata',{})
        # Numbers only, beside the codes: which change went how, and which pages became pictures.
        notes = [*details.get('warnings',[]),*({name:details[name]} for name in ('per_command','rasterized_pages') if pointed and name in details)]
        job = settle_job(job.id,'no_op' if no_op else 'succeeded',outputs=outputs,warnings=notes,engine=details.get('engine','pypdf'))
        if no_op: shutil.rmtree(output_dir,ignore_errors=True)
        return job
    except (DomainError,ProcessorError) as exc:
        shutil.rmtree(output_dir,ignore_errors=True)
        index = getattr(exc,'index',None)
        if pointed and index is not None and exc.code=='rasterization_consent_required':
            # A page a check had found would keep its words did not: the next quote asks about it. Never in the way of settling.
            try:
                from apps.studio.editor_blackout import refused_at_send
                refused_at_send(job,index)
            except Exception as error:
                import logging
                logging.getLogger(__name__).error('Keeping a black-out page refused at send failed: %s',type(error).__name__)
        return settle_job(job.id,'failed',error_code=exc.code,warnings=[{'failed_command':index}] if pointed and index is not None else None)
    except Exception:
        # No exception text: engine errors may contain private paths or document data.
        shutil.rmtree(output_dir,ignore_errors=True)
        return settle_job(job.id,'failed',error_code='processing_failed')

@transaction.atomic
def cancel_job(account, job_id):
    try: job = Job.objects.select_for_update().get(account=account,pk=job_id)
    except Job.DoesNotExist: raise DomainError('not_found',404)
    if job.status=='queued': return settle_job(job.id,'canceled')
    if job.status in TERMINAL: return job
    raise DomainError('job_already_running',409)

def cleanup_expired():
    from . import storage
    now = timezone.now()
    count = 0
    # First, before anything expires: drafts a file was made from before drafts were kept are kept now, with their
    # files; kept files whose drafts went some way other than being deleted get their own clock back; and an account
    # that asked to be deleted has every draft deleted and every file revoked, should its delete have been cut off.
    # None ever stops the cleanup: one that fails is logged, and files still expire after it.
    import logging
    from apps.studio.keeping import backfill, delete_leaving, release_orphans
    for name, step in (('backfill', backfill), ('orphans', lambda: release_orphans(now)), ('leaving', lambda: delete_leaving(now))):
        try:
            step()
        except Exception:
            logging.getLogger(__name__).exception('Keeping drafts: the %s step failed', name)
    time_left = storage.time_limit()
    for asset in FileAsset.objects.filter(expires_at__lte=now).exclude(state='deleted').iterator():
        # What is left waits for the next run: expired, it can no longer be opened.
        if not time_left(): break
        if any(str(asset.pk) in j.input_ids for j in Job.objects.filter(account=asset.account,status__in=('running','queued','finalizing'))):
            continue
        asset.state = 'expired'
        asset.save(update_fields=['state'])
        storage.delete(asset.object_key)
        # A deck's kept pictures and drawn slides leave no row: up to sixty a deck, every key is read back below, and nothing asks after one that has gone.
        if asset.metadata.get('kind') in ('deck_photo', 'deck_slide'):
            asset.delete()
        else:
            asset.state = 'deleted'
            asset.save(update_fields=['state'])
        count += 1
    SecretHandle.objects.filter(expires_at__lte=now).delete()
    from .models import EmailChallenge, GoogleChallenge, AuthRateLimit, AuthChallenge, BotCallback, BotConversation, AuthReceipt
    from apps.studio.models import PhotoSearch
    PhotoSearch.objects.filter(expires_at__lte=now).delete()
    from apps.studio.checkpoints import cleanup_expired as cleanup_provider_checkpoints
    cleanup_provider_checkpoints(now)
    from apps.studio.provider_usage import cleanup_attempts
    cleanup_attempts()
    # IELTS essays read a day ago, and checks quoted but never run: the customer's text goes with them.
    from apps.ielts.writing import cleanup as cleanup_ielts
    cleanup_ielts(now)
    for model in (EmailChallenge, GoogleChallenge, AuthRateLimit, AuthChallenge, BotCallback):
        model.objects.filter(expires_at__lte=now).delete()
    # Both Telegram and Turnstile proofs expire after five minutes. Keep receipt
    # hashes for a day, then discard them so failed verification spam cannot grow
    # the replay table indefinitely.
    AuthReceipt.objects.filter(created_at__lte=now-timedelta(days=1)).delete()
    from telegram.verification import cleanup_expired_pending
    cleanup_expired_pending(now)
    # An IELTS question stays open for as long as its essay takes to write (telegram/ielts.py).
    from telegram.ielts import LIFETIME as IELTS_LIFETIME, STATES as IELTS_STATES
    BotConversation.objects.filter(updated_at__lte=now-timedelta(minutes=30)).exclude(state='').exclude(state__in=IELTS_STATES).update(state='',prompt={})
    BotConversation.objects.filter(updated_at__lte=now-IELTS_LIFETIME,state__in=IELTS_STATES).update(state='',prompt={})
    expired_uploads = BotConversation.objects.filter(language_expires_at__lte=now, pending__has_key='uploads')
    for conversation_id in expired_uploads.values_list('pk', flat=True).iterator():
        # Recheck under the same row lock as language choice: cleanup must not
        # overwrite newly selected language state or a freshly opened picker.
        with transaction.atomic():
            conversation = BotConversation.objects.select_for_update().filter(
                pk=conversation_id, language_expires_at__lte=now, pending__has_key='uploads',
            ).first()
            if conversation is None:
                continue
            pending = dict(conversation.pending)
            pending.pop('uploads')
            pending['resend_file'] = True
            conversation.pending = pending
            conversation.save(update_fields=['pending'])
    from apps.studio.models import CvSourceRead, GenerationDraft, EducationProject, EditorDocument, ShareGrant
    GenerationDraft.objects.filter(expires_at__lte=now).delete()
    # What a CV's file gave is the customer's text: it goes when the file does.
    CvSourceRead.objects.filter(asset__expires_at__lte=now).delete()
    from apps.studio.review import cleanup as cleanup_review
    cleanup_review(now)
    EducationProject.objects.filter(expires_at__lte=now).delete()
    EditorDocument.objects.filter(file__expires_at__lte=now).delete()
    # A file kept for an AI document's changes never reaches its expiry: its editor draft and what a CV's reader took
    # from it go when its own day ends instead, as nothing opens them after it (keeping.forget_past_day).
    from apps.studio.keeping import forget_past_day
    forget_past_day(now)
    from apps.studio.tasks import prune as prune_editor_tasks
    prune_editor_tasks(now)
    ShareGrant.objects.filter(expires_at__lte=now).delete()
    # Crash backstop: delete unregistered private binaries older than retention.
    registered=set(FileAsset.objects.values_list('object_key',flat=True))
    cutoff=(now-timedelta(hours=24)).timestamp()
    for prefix in ('inputs','outputs','previews','scratch'):
        root=storage_path(prefix)
        if root.exists():
            for path in root.rglob('*'):
                if path.is_symlink() or not path.is_file() or path.stat().st_mtime>cutoff: continue
                key=str(path.relative_to(settings.PRIVATE_STORAGE_ROOT.resolve()))
                if key not in registered: path.unlink(missing_ok=True)
    for job in Job.objects.filter(status__in=('failed','canceled','no_op','expired')):
        shutil.rmtree(storage_path(f'outputs/{job.account_id}/{job.id}'),ignore_errors=True)
    # Card transfers: stale requests expire, renewals are reminded, and a
    # receipt is deleted once its decision is old enough. Receipts live under
    # their own prefix, outside the backstop above.
    from apps.commerce.manual import housekeeping
    housekeeping(now)
    # Automatic payments: inPAY is asked about the ones still open, in case a
    # webhook never arrived, and renewals are reminded. A failure here (inPAY
    # away) never stops the cleanup.
    try:
        from apps.commerce.checkout import housekeeping as checkout_housekeeping
        checkout_housekeeping(now)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Checking inPAY payments failed; the next cleanup tries again')
    # Saved cards and monthly renewal: cards being saved are finished, renewals
    # due are charged, and the next ones announced. Never stops the cleanup.
    try:
        from apps.commerce.autopay import housekeeping as autopay_housekeeping
        autopay_housekeeping(now)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Saved cards and renewals failed; the next cleanup tries again')
    # Invitations: friends who finished a first task are counted, and the Plus
    # months they earn are given. A failure here never stops the cleanup.
    try:
        from apps.commerce.referrals import qualify_referrals
        qualify_referrals(now=now)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Counting invitations failed; the next cleanup tries again')
    # Object storage: upload what is still only on the volume (new files whose
    # upload failed, and files kept there before the bucket was connected),
    # let go of working copies nobody is using, and remove bucket objects that
    # nothing refers to any more.
    # Each step stands alone: one that fails is logged and the rest still run,
    # so the health check always gets its turn to report the trouble.
    import logging
    from .storage_health import monitor
    for name, step in (('prune', lambda: storage.prune(now)), ('sync', storage.sync), ('evict', lambda: storage.evict(now)),
                       ('sweep', lambda: storage.sweep_if_due(now)), ('health', lambda: monitor(now))):
        try:
            step()
        except Exception:
            logging.getLogger(__name__).exception('Storage %s step failed', name)
    return count
