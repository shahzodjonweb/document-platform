import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from .kinds import KINDS, MODULES

STATUSES = ('review', 'published', 'rejected', 'retired')


class IeltsItem(models.Model):
    """One practice item of the bank: a reading set, a writing question, a speaking topic, a word list.

    The content is ours (generated offline and approved by staff), not a
    customer's, so it is kept as plain JSON. Its PDFs are drawn once, when it
    is published, and kept under `ielts/<id>/` in apps.core.storage; the keys
    here are what keeps them from the storage prune (storage.unreferenced).

    Status: `review` (passed every check, waiting for a person), `rejected`
    (failed a check, or a person said no), `published` (in the library),
    `retired` (taken out; its files stay so it can come back).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=120, unique=True)
    kind = models.CharField(max_length=24, choices=[(kind, kind) for kind in KINDS])
    module = models.CharField(max_length=12, choices=[(module, module) for module in MODULES])
    band_low = models.DecimalField(max_digits=2, decimal_places=1)
    band_high = models.DecimalField(max_digits=2, decimal_places=1)
    topic = models.CharField(max_length=80)
    title = models.CharField(max_length=200)
    content = models.JSONField(default=dict)
    status = models.CharField(max_length=12, choices=[(status, status) for status in STATUSES], default='review')
    # What the checks found: {'problems': [...], 'warnings': [...], 'solver': {...}, 'words': {...}}.
    checks = models.JSONField(default=dict)
    note = models.CharField(max_length=1000, blank=True, default='')
    model = models.CharField(max_length=100, blank=True, default='')
    pdf_key = models.CharField(max_length=255, blank=True, default='')
    key_pdf_key = models.CharField(max_length=255, blank=True, default='')
    image_key = models.CharField(max_length=255, blank=True, default='')
    # The bot sends an item's files by the id Telegram gave them the first
    # time, not by uploading them again: {'bot': <bot id>, 'sheet': …, 'key': …,
    # 'picture': …}. An id is good only for the bot that got it, so a new bot
    # token starts afresh; files drawn again clear it (bank.publish).
    telegram_file_ids = models.JSONField(default=dict, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=['kind', 'status', 'module'])]
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.kind} · {self.title}'

    @property
    def band(self):
        # The database gives 6.0 back for 6; normalize() reads 6, and 6.5 stays 6.5.
        low, high = (f'{Decimal(value).normalize():f}' for value in (self.band_low, self.band_high))
        return low if low == high else f'{low}–{high}'

    def keys(self):
        return [key for key in (self.pdf_key, self.key_pdf_key, self.image_key) if key]


class IeltsProfile(models.Model):
    """What a student told us once: module, target band, when the exam is, which language explanations come in.

    Every field may be left empty (each onboarding question has Skip). The
    feedback language '' means the account's own language.
    """
    MODULES = [('academic', 'academic'), ('general', 'general')]
    WINDOWS = [('month', 'within a month'), ('quarter', '1–3 months'), ('later', 'later'), ('unbooked', 'not booked')]
    LANGUAGES = [('en', 'en'), ('uz', 'uz'), ('ru', 'ru')]
    account = models.OneToOneField('core.Account', on_delete=models.CASCADE, primary_key=True, related_name='ielts_profile')
    module = models.CharField(max_length=8, choices=MODULES, blank=True, default='')
    target_band = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    exam_window = models.CharField(max_length=8, choices=WINDOWS, blank=True, default='')
    feedback_language = models.CharField(max_length=2, choices=LANGUAGES, blank=True, default='')
    onboarded_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class IeltsEssayRead(models.Model):
    """A photo, scan or file of a student's essay (or of their question), read to text by `runreader`.

    Up to four files (handwriting runs to two pages, often more photos than
    that is a mistake). The text read is the customer's, encrypted as drafts
    are; the student sees it whole and confirms or corrects it before it is
    checked, so a misread word is never marked as their mistake. Reads are
    free and limited per day (reads.DAILY). A read is kept a day.
    """
    STATUSES = [('queued', 'queued'), ('reading', 'reading'), ('done', 'done'), ('failed', 'failed')]
    PURPOSES = [('essay', 'essay'), ('question', 'question')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey('core.Account', on_delete=models.CASCADE, related_name='+')
    purpose = models.CharField(max_length=8, choices=PURPOSES, default='essay')
    input_ids = models.JSONField(default=list)
    status = models.CharField(max_length=8, choices=STATUSES, default='queued')
    # {'text', 'unreadable', 'not_an_essay', 'words'}; empty until done.
    encrypted_result = models.BinaryField(null=True)
    words = models.PositiveIntegerField(default=0)
    unreadable = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=40, blank=True, default='')
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    lease_expires_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=['status', 'created_at'], name='ielts_read_queue')]


class IeltsAttempt(models.Model):
    """One essay checked (or about to be): the task, what was written, and the bands and feedback it got.

    Made when the check is quoted (`quoted`), so the job carries only this
    row's id, never the essay; `scoring` while the job runs, then `done` or
    `failed`. The question (when the student wrote it), the essay and the
    feedback are the customer's, encrypted; the bands are ours and plain, so
    progress can be listed without opening anything. Deleted with "Delete my
    IELTS history", and with the account.
    """
    STATUSES = [('quoted', 'quoted'), ('scoring', 'scoring'), ('done', 'done'), ('failed', 'failed')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey('core.Account', on_delete=models.CASCADE, related_name='ielts_attempts')
    kind = models.CharField(max_length=10, default='writing')
    task = models.CharField(max_length=20)
    item = models.ForeignKey(IeltsItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    status = models.CharField(max_length=8, choices=STATUSES, default='quoted')
    # {'question', 'essay', 'question_source'}: what the job reads.
    encrypted_input = models.BinaryField()
    words = models.PositiveIntegerField(default=0)
    target_band = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    feedback_language = models.CharField(max_length=2, default='en')
    previous = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    job = models.ForeignKey('core.Job', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    overall = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    # {'task': 6, 'coherence': 6, 'lexical': 5, 'grammar': 6}: whole bands.
    scores = models.JSONField(default=dict, blank=True)
    # The whole report as written: reasons, issues, rewrite, flags.
    encrypted_feedback = models.BinaryField(null=True)
    error = models.CharField(max_length=40, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['account', 'status', 'created_at'], name='ielts_attempt_history')]
        ordering = ['-created_at']


class IeltsRequest(models.Model):
    """One bank item staff asked for, made in the background by the cleanup container (apps/ielts/making.py).

    Admin → IELTS queues requests: a few from its form, or the whole launch
    bank (apps/ielts/launch.py), whose entries carry a `plan_key` so the plan
    is never queued twice. One request is made at a time, away from every
    customer's work: `queued`, `making` (leased, so one left by a stopped
    container is taken again), then `made` with its item (which may itself be
    `rejected` by the checks), or `failed` after MAX_ATTEMPTS. `stopped` is a
    queued request staff took back.
    """
    STATUSES = [('queued', 'queued'), ('making', 'making'), ('made', 'made'), ('failed', 'failed'),
                ('stopped', 'stopped')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=24, choices=[(kind, kind) for kind in KINDS])
    module = models.CharField(max_length=12, choices=[(module, module) for module in MODULES])
    band_low = models.DecimalField(max_digits=2, decimal_places=1)
    band_high = models.DecimalField(max_digits=2, decimal_places=1)
    topic = models.CharField(max_length=80)
    # One more line for the model ("Essay type: discussion"); empty for most requests.
    brief = models.CharField(max_length=200, blank=True, default='')
    plan_key = models.CharField(max_length=80, null=True, blank=True, unique=True)
    status = models.CharField(max_length=8, choices=STATUSES, default='queued')
    attempts = models.PositiveSmallIntegerField(default=0)
    # What went wrong last, for staff: an exception's name and short reason, never content.
    error = models.CharField(max_length=200, blank=True, default='')
    item = models.ForeignKey(IeltsItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='+')
    created_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['status', 'created_at'], name='ielts_request_queue')]
        ordering = ['created_at']

    def __str__(self):
        return f'{self.kind} · {self.topic} · {self.status}'


class IeltsDownload(models.Model):
    """One library PDF a student took this week: each is one of the week's file tasks (apps/core/allowance.py).

    The sheet and the answer key are two files. Taking the same file again in
    the same week makes no new row, so a retried or repeated download is not
    counted twice; the next week it counts again. Chart pictures shown on a
    screen are not downloads.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey('core.Account', on_delete=models.CASCADE, related_name='+')
    item = models.ForeignKey(IeltsItem, on_delete=models.CASCADE, related_name='+')
    part = models.CharField(max_length=8)
    channel = models.CharField(max_length=12, default='web')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=['account', 'created_at'], name='ielts_download_week')]


class IeltsMock(models.Model):
    """A mock exam made of bank items: a Reading paper (three sets) and a Writing paper (Task 1 + Task 2).

    `reading` and `writing` are the section being taken; while in either, the
    mock holds one of the week's AI documents (allowance.ai_documents_this_week),
    as a confirmed batch holds its file places. When it is marked (`scoring`)
    its job counts instead, and a failed marking gives the place back. Each
    section's clock starts when it is opened and the deadline is the server's.
    The student's answers and essays are theirs, encrypted; the bands are ours
    and plain. Deleted with "Delete my IELTS history", and with the account.
    """
    STATUSES = [('reading', 'reading'), ('writing', 'writing'), ('scoring', 'scoring'), ('done', 'done'),
                ('failed', 'failed')]
    # The sections being taken: such a mock holds a place among the week's AI documents.
    HOLDING = ('reading', 'writing')
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey('core.Account', on_delete=models.CASCADE, related_name='ielts_mocks')
    module = models.CharField(max_length=8)
    # Where it was started: its result goes to the chat from the bot and the mini-app.
    channel = models.CharField(max_length=12, default='web')
    status = models.CharField(max_length=8, choices=STATUSES, default='reading')
    # The bank items it is made of: {'reading': [id, id, id], 'task1': id, 'task2': id}.
    items = models.JSONField(default=dict)
    reading_started_at = models.DateTimeField(null=True, blank=True)
    reading_deadline = models.DateTimeField(null=True, blank=True)
    reading_done_at = models.DateTimeField(null=True, blank=True)
    writing_started_at = models.DateTimeField(null=True, blank=True)
    writing_deadline = models.DateTimeField(null=True, blank=True)
    writing_done_at = models.DateTimeField(null=True, blank=True)
    # {'reading': {'<number>': answer}, 'writing': {'task1': text, 'task2': text}}.
    encrypted_answers = models.BinaryField(null=True)
    # The bands and counts, plain: {'reading': {...}, 'writing': {...}}.
    result = models.JSONField(default=dict, blank=True)
    # What the student reads after: each reading question's answer and key, each essay's feedback.
    encrypted_review = models.BinaryField(null=True)
    job = models.ForeignKey('core.Job', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    marking_tries = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=40, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['account', 'status', 'created_at'], name='ielts_mock_history'),
                   models.Index(fields=['status', 'expires_at'], name='ielts_mock_due')]
        ordering = ['-created_at']
