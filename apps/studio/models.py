import uuid
from django.db import models
from django.db.models.functions import Now
from django.utils import timezone

class GenerationDraft(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE)
    feature_id=models.CharField(max_length=100)
    version=models.PositiveIntegerField(default=1)
    encrypted_data=models.BinaryField()
    provider_mode=models.CharField(max_length=24,default='local_fixture')
    created_at=models.DateTimeField(default=timezone.now)
    expires_at=models.DateTimeField()

class SavedDefinition(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE)
    kind=models.CharField(max_length=20)
    name=models.CharField(max_length=160)
    version=models.PositiveIntegerField(default=1)
    definition=models.JSONField(default=dict)
    created_at=models.DateTimeField(default=timezone.now)

class EducationProject(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE)
    title=models.CharField(max_length=160)
    encrypted_content=models.BinaryField()
    version=models.PositiveIntegerField(default=1)
    created_at=models.DateTimeField(default=timezone.now)
    expires_at=models.DateTimeField()

class PracticeAttempt(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    project=models.ForeignKey(EducationProject,on_delete=models.CASCADE,related_name='attempts')
    idempotency_key=models.CharField(max_length=128)
    request_hash=models.CharField(max_length=64)
    result=models.JSONField(default=dict)
    created_at=models.DateTimeField(default=timezone.now)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['project','idempotency_key'],name='one_practice_submission')]

class ShareGrant(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE)
    artifact=models.ForeignKey('core.Artifact',on_delete=models.CASCADE)
    token_hash=models.CharField(max_length=64,unique=True)
    expires_at=models.DateTimeField()
    revoked_at=models.DateTimeField(null=True)
    created_at=models.DateTimeField(default=timezone.now)

class EditorDocument(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE)
    file=models.ForeignKey('core.FileAsset',on_delete=models.CASCADE)
    version=models.PositiveIntegerField(default=1)
    # The draft's marks, through editor_policy only: stored_commands reads them, store_commands writes
    # them. `commands` is kept beside encrypted_commands, for the image before this one, until 0012.
    commands=models.JSONField(default=list)
    encrypted_commands=models.BinaryField(null=True)
    # What the editor container read from the file, encrypted as field labels are customer text.
    encrypted_inspection=models.BinaryField(null=True)
    inspection_sha256=models.CharField(max_length=64,blank=True,default='',db_default='')
    input_ids=models.JSONField(default=list)
    created_at=models.DateTimeField(default=timezone.now)
    # When and from which device the draft last changed: what a version conflict tells the other one.
    updated_at=models.DateTimeField(null=True)
    device=models.CharField(max_length=40,blank=True,default='',db_default='')
    class Meta:
        constraints=[models.UniqueConstraint(fields=['account','file'],name='editor_one_draft_per_file')]

class ProviderUsage(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    # A free editor task spends provider calls with no job to charge them to: one of the two is set.
    job=models.ForeignKey('core.Job',on_delete=models.CASCADE,null=True)
    task=models.ForeignKey('studio.EditorTask',on_delete=models.SET_NULL,null=True)
    provider=models.CharField(max_length=24)
    model=models.CharField(max_length=100,blank=True)
    input_tokens=models.PositiveIntegerField(default=0)
    output_tokens=models.PositiveIntegerField(default=0)
    outcome=models.CharField(max_length=24)
    created_at=models.DateTimeField(default=timezone.now)


class ProviderAttemptQuerySet(models.QuerySet):
    # Calls whose failure never ends a job: the photo choice, the expand call,
    # a quality repair and a deck's review each leave the document as it was,
    # and a failed plan only means the parts are written one after another.
    BEST_EFFORT = ('photo_pick', 'expand', 'repair', 'plan', 'research', 'deck_study', 'deck_flow', 'deck_edit', 'deck_facts',
                   'deck_proof')

    def final_rejection(self):
        """Why the reply that ended these attempts was refused, or ''; shown beside a job's error.

        Only the newest attempt counts, whatever its status. A long document is
        written in several calls, so an earlier rejection may have been put
        right by its corrected try, and a job can then fail on a timeout: that
        rejection did not end it, and naming it would send the reader the
        wrong way.
        """
        last = (self.exclude(stage__in=self.BEST_EFFORT).order_by('-created_at')
                .values_list('status', 'rejection').first())
        return last[1] if last is not None and last[0] == 'rejected' else ''


class ProviderAttempt(models.Model):
    """Content-free provider accounting, retained independently of customer jobs.

    Missing usage is unknown, never zero. A provider response may be replayed
    by idempotency: every network attempt remains visible, but only the first
    response has a response_key and contributes to token totals.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey('core.Job', on_delete=models.SET_NULL, null=True, related_name='provider_attempts')
    request_key = models.CharField(max_length=64, db_index=True)
    provider = models.CharField(max_length=24, default='openai')
    feature_id = models.CharField(max_length=100)
    requested_model = models.CharField(max_length=100)
    resolved_model = models.CharField(max_length=100, blank=True)
    stage = models.CharField(max_length=24, default='generate')
    span_start = models.PositiveIntegerField(null=True)
    span_end = models.PositiveIntegerField(null=True)
    environment = models.CharField(max_length=16, default='unknown')
    locale = models.CharField(max_length=2, blank=True)
    origin_channel = models.CharField(max_length=16, blank=True)
    status = models.CharField(max_length=16, default='started')
    # Why a received reply was rejected: one of provider_usage.REJECTIONS, never its text.
    # The database default lets code from before this column insert rows
    # while a deploy migrates, and after a rollback.
    rejection = models.CharField(max_length=24, blank=True, default='', db_default='')
    provider_status = models.CharField(max_length=24, blank=True)
    response_id = models.CharField(max_length=255, blank=True)
    response_key = models.CharField(max_length=64, unique=True, null=True)
    duplicate_response = models.BooleanField(default=False)
    duplicate_of = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, related_name='+')
    input_tokens = models.PositiveBigIntegerField(null=True)
    output_tokens = models.PositiveBigIntegerField(null=True)
    total_tokens = models.PositiveBigIntegerField(null=True)
    cached_input_tokens = models.PositiveBigIntegerField(null=True)
    cache_write_input_tokens = models.PositiveBigIntegerField(null=True)
    reasoning_output_tokens = models.PositiveBigIntegerField(null=True)
    latency_ms = models.PositiveBigIntegerField(null=True)
    # Web searches a research call made (apps/studio/research.py), each billed apart from its tokens; null elsewhere.
    web_searches = models.PositiveIntegerField(null=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    received_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)

    objects = ProviderAttemptQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=['environment', 'created_at'], name='provider_attempt_env_date')]


class ProviderCheckpoint(models.Model):
    """Encrypted successful provider parts for safe reuse after worker retries."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey('core.Account', on_delete=models.CASCADE)
    root_job = models.ForeignKey('core.Job', on_delete=models.CASCADE, related_name='provider_checkpoints')
    draft = models.ForeignKey(GenerationDraft, on_delete=models.CASCADE)
    request_hash = models.CharField(max_length=64)
    stage = models.CharField(max_length=24)
    span_start = models.PositiveIntegerField()
    span_end = models.PositiveIntegerField()
    status = models.CharField(max_length=16, default='pending')
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    encrypted_result = models.BinaryField(default=bytes)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['account', 'root_job', 'request_hash'], name='unique_provider_checkpoint')]

class PhotoSearch(models.Model):
    """A stock-photo search result, kept for the 24 hours Pixabay requires.

    Keyed by a hash of the query so the search words themselves are never
    stored. Empty results are cached too: asking again within the day would
    only spend the rate limit on the same answer.
    """
    key=models.CharField(max_length=64,primary_key=True)
    hits=models.JSONField(default=list)
    expires_at=models.DateTimeField(db_index=True)


class WorkflowRun(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE)
    definition=models.ForeignKey(SavedDefinition,on_delete=models.SET_NULL,null=True)
    idempotency_key=models.CharField(max_length=128)
    request_hash=models.CharField(max_length=64)
    job_ids=models.JSONField(default=list)
    status=models.CharField(max_length=24,default='running')
    created_at=models.DateTimeField(default=timezone.now)
    snapshot=models.JSONField(default=dict)
    lease_token=models.UUIDField(null=True)
    lease_until=models.DateTimeField(null=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['account','idempotency_key'],name='one_workflow_run')]

from .batch_models import BatchQuote,BatchRun,BatchItem


class GenerationRecord(models.Model):
    """What a customer asked the AI for and what it made, kept for staff review.

    The customer's own copies expire with the rest of their files after 24
    hours. This copy is the team's: kept for `review.REVIEW_DAYS` so staff can
    check the quality of what was made and stop misuse, then deleted. The
    request is encrypted like the draft it came from; the document is copied
    under its own storage prefix, outside the customer-file backstop.
    """
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE,related_name='generation_records')
    job=models.OneToOneField('core.Job',on_delete=models.CASCADE,related_name='generation_record')
    feature_id=models.CharField(max_length=100)
    channel=models.CharField(max_length=16,blank=True,default='')
    encrypted_request=models.BinaryField()
    output_key=models.CharField(max_length=500,blank=True,default='')
    output_name=models.CharField(max_length=255,blank=True,default='')
    output_mime=models.CharField(max_length=120,blank=True,default='')
    output_size=models.PositiveBigIntegerField(default=0)
    output_pages=models.PositiveIntegerField(default=0)
    created_at=models.DateTimeField(default=timezone.now,db_index=True)
    expires_at=models.DateTimeField(db_index=True)

def keep_picture_tasks(collector, field, sub_objs, using):
    """A deleted draft takes its editor tasks with it, but for its picture tasks: those stay, emptied, as the day's caps count them.

    Deleting a deck must not give an account its day's fills and searches back
    (deck_photos.used_today). What they held of the deck goes with it.
    """
    kept = [task for task in sub_objs if task.kind == 'photos']
    if kept:
        for name in ('draft', 'encrypted_payload', 'encrypted_result'):
            collector.add_field_update(EditorTask._meta.get_field(name), None, kept)
    gone = [task for task in sub_objs if task.kind != 'photos']
    if gone:
        models.CASCADE(collector, field, gone, using)


class EditorTask(models.Model):
    """A short piece of editor work done in the editor container, never in a request.

    Claimed and leased as CvSourceRead is. Only one of a draft's renders waits
    at a time: a newer payload replaces the queued one. Payload and result are
    the customer's, encrypted as drafts are.
    """
    KINDS=[('inspect','inspect'),('text_check','text_check'),('preview','preview'),('render_deck','render_deck'),('photos','photos')]
    STATUSES=[('queued','queued'),('running','running'),('done','done'),('failed','failed')]
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE,related_name='+')
    kind=models.CharField(max_length=12,choices=KINDS)
    document=models.ForeignKey(EditorDocument,on_delete=models.CASCADE,null=True,related_name='+')
    draft=models.ForeignKey(GenerationDraft,on_delete=keep_picture_tasks,null=True,related_name='+')
    status=models.CharField(max_length=8,choices=STATUSES,default='queued',db_default='queued')
    encrypted_payload=models.BinaryField(null=True)
    encrypted_result=models.BinaryField(null=True)
    error=models.CharField(max_length=40,blank=True,default='',db_default='')
    attempts=models.PositiveSmallIntegerField(default=0,db_default=0)
    lease_expires_at=models.DateTimeField(null=True)
    created_at=models.DateTimeField(default=timezone.now,db_default=Now())
    started_at=models.DateTimeField(null=True)
    finished_at=models.DateTimeField(null=True)
    # All its attempts' seconds, which the row's times cannot say: what the day's budget counts.
    spent_seconds=models.FloatField(default=0,db_default=0)
    # A picture task's action (fill, next, upload, search), never the customer's words: what the day's caps count.
    action=models.CharField(max_length=12,blank=True,default='',db_default='')
    class Meta:
        indexes=[models.Index(fields=['status','created_at'],name='editor_task_queue'),models.Index(fields=['account','status'],name='editor_task_account')]
        constraints=[models.UniqueConstraint(fields=['draft','kind'],condition=models.Q(status='queued'),name='editor_task_one_queued')]

class SlideRender(models.Model):
    """One slide of a draft as last drawn: the stored PNG and thumbnail, and where its layout's zones fall."""
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    draft=models.ForeignKey(GenerationDraft,on_delete=models.CASCADE,related_name='+')
    key=models.CharField(max_length=64)
    file=models.OneToOneField('core.FileAsset',on_delete=models.CASCADE,related_name='+')
    thumb=models.OneToOneField('core.FileAsset',on_delete=models.CASCADE,related_name='+')
    frames=models.JSONField(default=list)
    created_at=models.DateTimeField(default=timezone.now)
    # When a render last used it, drawn or reused. Every slide of one render has the same time, so the latest time says which are current.
    used_at=models.DateTimeField(default=timezone.now,db_default=Now())
    class Meta:
        constraints=[models.UniqueConstraint(fields=['draft','key'],name='slide_render_once')]

class CvSourceRead(models.Model):
    """One file a CV is made from, waiting to be read or read: its place in the queue and what it gave.

    Queued when the file is uploaded for a CV (purpose 'cv_source'), or when
    a draft first asks for a file uploaded before reads were queued, and read
    by `runreader`, never in a request (cv/reads.py). What the file gave is
    the customer's text, encrypted as drafts are. It goes with its file:
    deleted with the asset, and when the file expires (cleanup_expired), or
    for a file kept for an AI document's changes when its own day ends
    (keeping.forget_past_day).
    """
    STATUSES=[('queued','queued'),('reading','reading'),('done','done'),('failed','failed')]
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    account=models.ForeignKey('core.Account',on_delete=models.CASCADE,related_name='+')
    asset=models.OneToOneField('core.FileAsset',on_delete=models.CASCADE,related_name='cv_read')
    status=models.CharField(max_length=8,choices=STATUSES,default='queued',db_default='queued')
    # {'pages', 'names', 'ocr_pages', 'ocr_skipped'} as cv/sources.py takes them; empty until done.
    encrypted_result=models.BinaryField(null=True)
    # Pages with text and pages read by OCR: what the web shows while it waits, without the text.
    pages=models.PositiveSmallIntegerField(default=0,db_default=0)
    ocr_pages=models.PositiveSmallIntegerField(default=0,db_default=0)
    error=models.CharField(max_length=40,blank=True,default='',db_default='')
    attempts=models.PositiveSmallIntegerField(default=0,db_default=0)
    created_at=models.DateTimeField(default=timezone.now,db_default=Now())
    started_at=models.DateTimeField(null=True)
    finished_at=models.DateTimeField(null=True)
    lease_expires_at=models.DateTimeField(null=True)
    class Meta:
        indexes=[models.Index(fields=['status','created_at'],name='cv_read_queue')]
