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
