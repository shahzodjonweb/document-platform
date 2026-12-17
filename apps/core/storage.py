"""Where the platform's files live.

With object storage connected (Admin → Integrations), every file — uploads,
task results, page previews, payment receipts, AI review copies — is kept in
the bucket, and the database holds only its key. The shared volume keeps a
working copy while something needs the bytes on disk (the document engines
work on files), and lets it go once it has sat unused for a while.

Without object storage the volume is where files live, exactly as before.

Writing never waits on the bucket inside a database transaction: a file is
registered first and uploaded once the transaction commits. A file written in
dozens by one job (a deck's pictures, its drawn slides) is not uploaded by the
job at all: the cleanup container's sender (`keep_sending`) sends it within a
minute, several files at once. If the bucket cannot be reached, the file stays
on the volume and a later pass uploads it — the sender's, or the cleanup run's
sync, which also moves files kept on the volume before object storage was
connected.
"""
import itertools
import logging
import os
import shutil
import threading
import time
from datetime import timedelta
from pathlib import Path

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

# Prefixes this module manages in the bucket; the sweep touches nothing else.
# `ielts/` holds the IELTS bank's PDFs and charts (apps/ielts), kept while their item is.
PREFIXES = ('ielts/', 'inputs/', 'outputs/', 'posts/', 'previews/', 'receipts/', 'review/')
# How long one pass over files (expiry's deletes, an upload pass) goes on before
# moving on. A bucket that stopped answering costs about 45 s a call, and the
# loop still has expiry to do and the health check that reports the outage.
PASS_SECONDS = 120
# Files uploaded at once. An upload is mostly a wait on the bucket (about a
# second a picture), and each costs a few milliseconds of CPU (3 ms measured for
# a 150 kB picture through boto3), so eight at a time go about eight times as
# fast on the cleanup container's quarter of a CPU. Sent one at a time by the
# cleanup run alone, every five minutes or more, a busy afternoon's deck pictures
# waited past the 15 minute alert, for over two hours on 2026-12-06.
UPLOADS_AT_ONCE = 8
# How soon the sender looks for files to upload, and how long it waits at most
# while the bucket is not answering (twice as long after each pass that failed).
SEND_SECONDS = 15
SEND_BACKOFF_SECONDS = 300
# A file the API or a job uploads itself once its transaction commits is left
# to it this long before the sender takes it too.
SEND_SETTLED_SECONDS = 30
# Held by the pass that is uploading, so the sender and the cleanup run's sync,
# which share a process, never upload the same files side by side.
_sending = threading.Lock()
WORKING_COPY_HOURS = 2
CONFIG_SECONDS = 30
_config_cache = {'at': 0.0, 'value': None}
# Tests put a fake bucket here.
client_factory = None


def storage_path(key):
    from .services import storage_path as resolve
    return resolve(key)


def config():
    """The object storage settings, read at most every CONFIG_SECONDS per process."""
    now = time.monotonic()
    if _config_cache['value'] is None or now - _config_cache['at'] > CONFIG_SECONDS:
        try:
            from operations.integrations import object_storage_config
            _config_cache['value'] = object_storage_config()
        except Exception:
            logger.exception('Could not read the object storage settings')
            _config_cache['value'] = {'enabled': False, 'configured': False, 'ready': False}
        _config_cache['at'] = now
    return _config_cache['value']


def forget_config():
    _config_cache['value'] = None
    _buckets.clear()


class Slice:
    """So many bytes of an open file or a bucket's answer, read a block at a time."""

    def __init__(self, source, left):
        self.source, self.left = source, left

    def read(self, size=-1):
        data = self.source.read(self.left if size < 0 else min(size, self.left)) if self.left else b''
        self.left -= len(data)
        return data

    def close(self):
        self.source.close()


class Bucket:
    """The few S3 calls the platform makes, against one bucket."""

    def __init__(self, settings):
        self.name = settings['bucket']
        if client_factory:
            self.client = client_factory(settings)
            return
        import boto3
        from botocore.config import Config
        self.client = boto3.client(
            's3', endpoint_url=settings['endpoint'], region_name=settings.get('region') or None,
            aws_access_key_id=settings['access_key'], aws_secret_access_key=settings['secret_key'],
            config=Config(signature_version='s3v4', s3={'addressing_style': 'path'},
                          retries={'max_attempts': 4, 'mode': 'standard'},
                          connect_timeout=10, read_timeout=120, max_pool_connections=UPLOADS_AT_ONCE + 2))

    def put(self, key, path, content_type=''):
        """Upload one file. The bucket refuses it unless the bytes it received
        match the MD5 sent with them, and the ETag it returns is checked too."""
        import base64
        import hashlib
        digest = hashlib.md5(usedforsecurity=False)
        with open(path, 'rb') as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(chunk)
        extra = {'ContentType': content_type} if content_type else {}
        with open(path, 'rb') as source:
            response = self.client.put_object(Bucket=self.name, Key=key, Body=source,
                                              ContentMD5=base64.b64encode(digest.digest()).decode(), **extra)
        etag = str((response or {}).get('ETag', '')).strip('"')
        if len(etag) == 32 and etag != digest.hexdigest():
            raise IOError(f'Object storage stored different bytes for {key}')

    def get(self, key, path):
        response = self.client.get_object(Bucket=self.name, Key=key)
        expected, written = response.get('ContentLength'), 0
        with open(path, 'wb') as target:
            for chunk in iter(lambda: response['Body'].read(1024 * 1024), b''):
                target.write(chunk)
                written += len(chunk)
        if expected is not None and written != expected:
            raise IOError(f'Object storage returned {written} of {expected} bytes for {key}')

    def part(self, key, first, last):
        """These bytes of an object as they arrive, or None if the bucket would send something else."""
        response = self.client.get_object(Bucket=self.name, Key=key, Range=f'bytes={first}-{last}')
        if response.get('ContentLength') != last - first + 1:
            response['Body'].close()
            return None
        return Slice(response['Body'], last - first + 1)

    def delete(self, key):
        self.client.delete_object(Bucket=self.name, Key=key)

    def listing(self, prefix):
        token = None
        while True:
            page = self.client.list_objects_v2(Bucket=self.name, Prefix=prefix,
                                               **({'ContinuationToken': token} if token else {}))
            yield from page.get('Contents', [])
            if not page.get('IsTruncated'):
                return
            token = page.get('NextContinuationToken')


_buckets = {}


def bucket(for_writing=True):
    """The bucket to use, or None. Reading works whenever credentials are saved,
    so switching uploads off never strands files already in the bucket."""
    import hashlib
    settings = config()
    if not settings.get('configured') or (for_writing and not settings.get('ready')):
        return None
    fingerprint = hashlib.sha256(repr(sorted((k, str(v)) for k, v in settings.items())).encode()).hexdigest()
    if client_factory or fingerprint not in _buckets:
        made = Bucket(settings)
        if client_factory:
            return made
        _buckets.clear()
        _buckets[fingerprint] = made
    return _buckets[fingerprint]


def save(key, content_type='', later=False):
    """Register a file just written at its key, and send it to the bucket.

    `later` leaves the sending to the cleanup container's sender, within a
    minute: a job keeping dozens of small files must not wait on a slow bucket
    file by file until its lease runs out.
    """
    from .models import StoredObject
    path = storage_path(key)
    StoredObject.objects.update_or_create(key=key, defaults={
        'size': path.stat().st_size, 'content_type': content_type, 'remote': False,
        'uploaded_at': None, 'used_at': timezone.now()})
    if not later:
        transaction.on_commit(lambda: upload(key))


def write(key, data, content_type='', later=False):
    """Keep these bytes at a key, private to the platform, and register them (`save`)."""
    path = storage_path(key)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    partial = path.with_name(f'.{path.name}.{os.getpid()}.part')
    try:
        partial.touch(mode=0o600)
        partial.write_bytes(data)
        os.replace(partial, path)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    save(key, content_type, later=later)


def upload(key):
    """Send one registered file to the bucket; on failure the sync tries again."""
    from .models import StoredObject
    target = bucket()
    row = StoredObject.objects.filter(key=key).first()
    path = storage_path(key)
    if not target or not row or row.remote or not path.is_file():
        return False
    try:
        target.put(key, path, row.content_type)
    except Exception:
        logger.warning('Upload of %s to object storage failed; the sync will retry', key, exc_info=True)
        return False
    StoredObject.objects.filter(key=key).update(remote=True, uploaded_at=timezone.now())
    return True


def local(key):
    """A path on the volume holding the file, fetched from the bucket if needed.

    The path is returned even when the file is gone everywhere; callers check
    `is_file()` as they always have.
    """
    from .models import StoredObject
    path = storage_path(key)
    now = timezone.now()
    if path.is_file():
        StoredObject.objects.filter(key=key, used_at__lt=now - timedelta(minutes=10)).update(used_at=now)
        return path
    row = StoredObject.objects.filter(key=key, remote=True).first()
    source = bucket(for_writing=False) if row else None
    if not source:
        return path
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    partial = path.with_name(f'.{path.name}.{os.getpid()}.part')
    try:
        source.get(key, partial)
        os.chmod(partial, 0o600)
        os.replace(partial, path)
    except Exception:
        partial.unlink(missing_ok=True)
        logger.warning('Could not fetch %s from object storage', key, exc_info=True)
        return path
    StoredObject.objects.filter(key=key).update(used_at=now)
    return path


def read_bytes(key):
    return local(key).read_bytes()


def size(key):
    """How long a stored file is wherever it lives, or None when it is gone everywhere."""
    from .models import StoredObject
    path = storage_path(key)
    if path.is_file():
        return path.stat().st_size
    row = StoredObject.objects.filter(key=key, remote=True).first()
    return row.size if row else None


def open_range(key, first, last):
    """These bytes of a file, both ends included, to read a block at a time; None when it is gone.

    A file that is only in the bucket stays there and only this part travels.
    If the bucket answers but will not send a part, the file comes to the volume
    as in `local`. A bucket that does not answer is not asked a second time: that
    would wait out its retries twice before the same refusal.
    """
    from .models import StoredObject
    if not storage_path(key).is_file() and StoredObject.objects.filter(key=key, remote=True).exists():
        try:
            source = bucket(for_writing=False)
            part = source.part(key, first, last) if source else None
        except Exception:
            logger.warning('Could not read part of %s from object storage', key, exc_info=True)
            return None
        if part:
            return part
    path = local(key)
    if not path.is_file():
        return None
    source = path.open('rb')
    source.seek(first)
    return Slice(source, last - first + 1)


def exists(key):
    from .models import StoredObject
    return storage_path(key).is_file() or StoredObject.objects.filter(key=key, remote=True).exists()


def delete(key):
    """Remove a file everywhere. A bucket copy that cannot be removed now is
    caught by the sweep, which deletes objects no row refers to."""
    from .models import StoredObject
    if not key:
        return
    storage_path(key).unlink(missing_ok=True)
    row = StoredObject.objects.filter(key=key).first()
    if row and row.remote:
        target = bucket(for_writing=False)
        if target:
            try:
                target.delete(key)
            except Exception:
                logger.warning('Could not delete %s from object storage; the sweep will', key, exc_info=True)
    StoredObject.objects.filter(key=key).delete()


def delete_prefix(prefix):
    from .models import StoredObject
    for key in list(StoredObject.objects.filter(key__startswith=prefix).values_list('key', flat=True)):
        delete(key)
    shutil.rmtree(storage_path(prefix.rstrip('/')), ignore_errors=True)


def _legacy_keys():
    """Files kept on the volume from before object storage, by the records that use them."""
    from apps.commerce.models import ManualPayment
    from apps.studio.models import GenerationRecord
    from .models import FileAsset
    yield from FileAsset.objects.filter(state='ready', expires_at__gt=timezone.now()).values_list('object_key', 'mime_type')
    yield from ((k, '') for k in ManualPayment.objects.exclude(receipt_key='').values_list('receipt_key', flat=True))
    yield from GenerationRecord.objects.exclude(output_key='').values_list('output_key', 'output_mime')


def time_limit(seconds=PASS_SECONDS):
    """A test that stays true for this many seconds from now."""
    stop = time.monotonic() + seconds
    return lambda: time.monotonic() < stop


def sync():
    """Upload what is not in the bucket yet, files kept on the volume from
    before object storage included; returns how many arrived."""
    from .models import StoredObject
    try:
        if not bucket():
            return 0
    except Exception:
        logger.warning('Object storage is not usable; files stay on the volume', exc_info=True)
        return 0
    known = set(StoredObject.objects.values_list('key', flat=True))
    for key, content_type in _legacy_keys():
        if key and key not in known:
            path = storage_path(key)
            if path.is_file():
                StoredObject.objects.get_or_create(key=key, defaults={'size': path.stat().st_size,
                                                                      'content_type': content_type or ''})
                known.add(key)
    return send_waiting()[0]


def _put(target, key, path, content_type):
    try:
        target.put(key, path, content_type)
        return True
    except Exception:
        logger.warning('Upload of %s to object storage failed; the next pass will retry', key, exc_info=True)
        return False


def send_waiting(limit=2000, seconds=PASS_SECONDS, settled=0):
    """Upload registered files not in the bucket yet, oldest first, UPLOADS_AT_ONCE
    at a time, those registered `settled` seconds ago or more; returns how many
    arrived and how many failed.

    What one pass has no time for goes in the next. The time is looked at
    between batches, so a bucket that stopped answering holds a pass for one
    call's wait a batch, not one a file. A row whose file has gone takes no
    place in a batch: there is nothing to send. Returns (0, 0) at once while
    another pass in this process is uploading.
    """
    from concurrent.futures import ThreadPoolExecutor
    from .models import StoredObject
    if not _sending.acquire(blocking=False):
        return 0, 0
    try:
        target = bucket()
        if not target:
            return 0, 0
        rows = StoredObject.objects.filter(remote=False, created_at__lte=timezone.now() - timedelta(seconds=settled))
        rows = rows.order_by('created_at').values_list('key', 'content_type')[:limit]
        waiting = ((key, path, content_type) for key, content_type in rows if (path := storage_path(key)).is_file())
        sent = failed = 0
        time_left = time_limit(seconds)
        # The pool's threads only talk to the bucket; the database is written here, once a batch.
        with ThreadPoolExecutor(UPLOADS_AT_ONCE, thread_name_prefix='upload') as pool:
            while batch := list(itertools.islice(waiting, UPLOADS_AT_ONCE)):
                if not time_left():
                    logger.warning('Object storage upload pass reached its time limit; the next pass goes on')
                    break
                arrived = [key for (key, _, _), ok in zip(batch, pool.map(lambda item: _put(target, *item), batch)) if ok]
                StoredObject.objects.filter(key__in=arrived).update(remote=True, uploaded_at=timezone.now())
                sent, failed = sent + len(arrived), failed + len(batch) - len(arrived)
        return sent, failed
    finally:
        _sending.release()


def keep_sending(stop=None):
    """Upload files kept for later within a minute of their writing, for as long as the process runs.

    Run in a thread of its own beside the cleanup loop (scripts/cleanup_loop.py),
    so a long cleanup run never holds the files up. A pass in which files only
    failed means the bucket is not answering: the next waits twice as long, up to
    SEND_BACKOFF_SECONDS, and the first file that arrives brings it back to
    SEND_SECONDS. Nothing it meets stops it; the health check reports an outage.
    """
    from django.db import close_old_connections
    stop = stop or threading.Event()
    pause = SEND_SECONDS
    while not stop.wait(pause):
        close_old_connections()
        try:
            sent, failed = send_waiting(settled=SEND_SETTLED_SECONDS)
        except Exception:
            logger.exception('Uploading to object storage failed; the next pass tries again')
            sent, failed = 0, 1
        pause = SEND_SECONDS if sent or not failed else min(pause * 2, SEND_BACKOFF_SECONDS)


def evict(now=None, hours=WORKING_COPY_HOURS):
    """Let go of working copies that are safe in the bucket and unused for a while."""
    from .models import StoredObject
    if not bucket(for_writing=False):
        return 0
    now = now or timezone.now()
    gone = 0
    for key in StoredObject.objects.filter(remote=True, used_at__lt=now - timedelta(hours=hours)).values_list('key', flat=True).iterator():
        path = storage_path(key)
        if path.is_file():
            path.unlink(missing_ok=True)
            gone += 1
    return gone


def sweep(now=None, grace=timedelta(hours=24)):
    """Delete bucket objects no row refers to, once they are old enough that no
    upload can still be on its way. Only this module's prefixes are touched."""
    from .models import StoredObject
    target = bucket(for_writing=False)
    if not target:
        return 0
    now = now or timezone.now()
    removed = 0
    for prefix in PREFIXES:
        for item in target.listing(prefix):
            key = item['Key']
            if item['LastModified'] > now - grace or StoredObject.objects.filter(key=key).exists():
                continue
            try:
                target.delete(key)
                removed += 1
            except Exception:
                logger.warning('Sweep could not delete %s', key, exc_info=True)
    return removed


def unreferenced(keys):
    """Which of these stored files no record uses any more."""
    from apps.commerce.models import ManualPayment
    from apps.studio.models import GenerationRecord
    from .models import FileAsset, Post
    keys = list(keys)
    used = set(FileAsset.objects.filter(object_key__in=keys).values_list('object_key', flat=True))
    used |= set(ManualPayment.objects.filter(receipt_key__in=keys).values_list('receipt_key', flat=True))
    used |= set(Post.objects.filter(image_key__in=keys).values_list('image_key', flat=True))
    bank = [key for key in keys if key.startswith('ielts/')]
    if bank:
        from apps.ielts.models import IeltsItem
        for field in ('pdf_key', 'key_pdf_key', 'image_key'):
            used |= set(IeltsItem.objects.filter(**{field + '__in': bank}).values_list(field, flat=True))
    records = {key: key.split('/')[2] for key in keys if key.startswith('review/') and len(key.split('/')) > 2}
    alive = {str(pk) for pk in GenerationRecord.objects.filter(pk__in=set(records.values())).values_list('pk', flat=True)} if records else set()
    used |= {key for key, record in records.items() if record in alive}
    return [key for key in keys if key not in used]


def prune(now=None, grace=timedelta(hours=24), batch=500):
    """Delete stored files no record uses, once they are a day old (so a file
    written just before its record is committed is never taken)."""
    from .models import StoredObject
    now = now or timezone.now()
    removed = 0
    old = StoredObject.objects.filter(created_at__lt=now - grace).order_by('key').values_list('key', flat=True)
    start = ''
    while True:
        keys = list(old.filter(key__gt=start)[:batch])
        if not keys:
            return removed
        for key in unreferenced(keys):
            delete(key)
            removed += 1
        start = keys[-1]


_last_sweep = {'at': 0.0}
SWEEP_SECONDS = 3600


def sweep_if_due(now=None):
    """The sweep lists the whole bucket, so the cleanup loop runs it hourly."""
    moment = time.monotonic()
    if _last_sweep['at'] and moment - _last_sweep['at'] < SWEEP_SECONDS:
        return 0
    _last_sweep['at'] = moment
    try:
        return sweep(now)
    except Exception:
        logger.warning('Object storage sweep failed', exc_info=True)
        return 0


def health():
    """Counts for the admin page."""
    from django.db.models import Count, Sum
    from .models import StoredObject
    totals = {row['remote']: row for row in StoredObject.objects.values('remote').annotate(n=Count('key'), bytes=Sum('size'))}
    there, waiting = totals.get(True, {}), totals.get(False, {})
    return {'remote_files': there.get('n', 0), 'remote_bytes': there.get('bytes') or 0,
            'waiting_files': waiting.get('n', 0), 'waiting_bytes': waiting.get('bytes') or 0}


def check(settings):
    """Write, read back and delete a small object with these settings."""
    import tempfile
    import uuid
    target = Bucket(settings)
    key = f'healthcheck/{uuid.uuid4().hex}.txt'
    payload = b'DocMaster storage check'
    with tempfile.TemporaryDirectory() as scratch:
        source, back = Path(scratch) / 'out.txt', Path(scratch) / 'in.txt'
        source.write_bytes(payload)
        target.put(key, source, 'text/plain')
        try:
            target.get(key, back)
            if back.read_bytes() != payload:
                raise ValueError('The object read back differs from the one written.')
        finally:
            target.delete(key)
