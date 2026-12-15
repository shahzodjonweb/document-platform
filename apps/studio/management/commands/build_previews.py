"""Draw every preview picture into static/previews: run by the image build (infra/Dockerfile).

Production never draws one (apps/studio/previews.py); this is the only place they are made.
"""
import time

from django.core.management.base import BaseCommand

from apps.studio import previews


class Command(BaseCommand):
    help = 'Draw every design card, design thumbnail and CV template preview into PREVIEWS_ROOT.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--root', help='Folder to write into (default: settings.PREVIEWS_ROOT).')
        parser.add_argument('--workers', type=int, help='Processes to draw with (default: every CPU).')

    def handle(self, *args, root=None, workers=None, **options):
        started = time.monotonic()
        count = previews.build(root=root, workers=workers)
        self.stdout.write(f'Built {count} previews in {time.monotonic() - started:.0f} s.')
