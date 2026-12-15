"""Every preview picture the app shows, drawn once when the release image is built.

Drawing one takes a server process up to seconds of CPU (the bot's 1920 px design
card most), so production never draws them. The image build runs
`python manage.py build_previews`, which writes every one under
settings.PREVIEWS_ROOT (static/previews). The init container's collectstatic copies
them to the gateway: nginx serves the bot's design cards itself
(telegram/generation.design_picture), and the picker routes the web and Mini App
use only read the saved file (apps/studio/views). A missing file is a 404, never a
drawing.
"""
import logging
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

LOCALES = ('en', 'uz', 'ru')
# Folder (under PREVIEWS_ROOT and the static URL) -> (file type, what draws one).
KINDS = {
    'deck-design-cards': ('jpg', 'apps.studio.deck_designs:card'),
    'deck-designs': ('png', 'apps.studio.deck_designs:thumbnail'),
    'cv-templates': ('png', 'apps.studio.cv.templates:thumbnail'),
}
CONTENT_TYPES = {'jpg': 'image/jpeg', 'png': 'image/png'}


def keys(kind):
    """Every design or template a picture of `kind` is made for."""
    if kind == 'cv-templates':
        from .cv.templates import TEMPLATES
        return tuple(TEMPLATES)
    from .deck_designs import DESIGNS
    return tuple(DESIGNS)


def name(kind, key, locale):
    return f'{kind}/{key}-{locale}.{KINDS[kind][0]}'


def path(kind, key, locale, root=None):
    return Path(root or settings.PREVIEWS_ROOT) / name(kind, key, locale)


def address(kind, key, locale):
    """Where the gateway serves it once collectstatic has copied it: no Python on the way."""
    return f'{settings.STATIC_URL}previews/{name(kind, key, locale)}'


def saved(kind, key, locale):
    """The picture made at build time, or None. Never draws one."""
    try:
        return path(kind, key, locale).read_bytes()
    except OSError:
        logger.warning('Preview %s was not built into this image.', name(kind, key, locale))
        return None


def jobs():
    return [(kind, key, locale) for kind in KINDS for key in keys(kind) for locale in LOCALES]


def _drawer(kind):
    import importlib
    module, function = KINDS[kind][1].split(':')
    drawn = getattr(importlib.import_module(module), function)
    return getattr(drawn, '__wrapped__', drawn)  # no per-process cache while building


def _draw(job):
    kind, key, locale = job
    return job, _drawer(kind)(key, locale)


def _setup():
    import django
    django.setup()


def build(root=None, only=None, workers=None):
    """Draw `only` (default: every picture) into `root` across `workers` processes; returns how many.

    Raises on the first picture that cannot be drawn, so a broken design fails the image build.
    """
    root = Path(root or settings.PREVIEWS_ROOT)
    wanted = list(only if only is not None else jobs())
    workers = max(1, min(workers or os.cpu_count() or 1, len(wanted) or 1))
    started = time.monotonic()

    def keep(job, body):
        target = path(*job, root=root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)

    if workers == 1:
        for job in wanted:
            keep(*_draw(job))
    else:
        # Forked, not spawned: a spawned child re-runs manage.py as its main module, and with it this command.
        import multiprocessing
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('fork'),
                                 initializer=_setup) as pool:
            for job, body in pool.map(_draw, wanted, chunksize=4):
                keep(job, body)
    missing = [name(*job) for job in wanted if not path(*job, root=root).is_file()]
    if missing:
        raise RuntimeError(f'Previews not written: {missing[:5]}')
    logger.info('Built %d previews in %.0f s with %d processes.', len(wanted), time.monotonic() - started, workers)
    return len(wanted)
