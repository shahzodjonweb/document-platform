import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections,connection
from apps.core.shutdown import graceful_stop
from apps.studio.cv.reads import next_read
from apps.ielts.reads import next_read as next_essay
class Command(BaseCommand):
    help='Read the files CVs are made from and IELTS essays, one at a time, the accounts taking turns (apps/studio/cv/reads.py, apps/ielts/reads.py).'
    def add_arguments(self,parser):parser.add_argument('--once',action='store_true',help='Read what is queued, then stop.')
    def handle(self,*args,**options):
        # SIGTERM (a deploy) finishes the read in hand and takes no new one;
        # one left by a reader that died is read again once its lease lapses.
        with graceful_stop() as stop:
            # The two queues take turns, so neither waits behind a backlog of the other.
            essays_first=False
            while not stop:
                # A connection the database dropped is opened again; never one a caller's transaction holds.
                if not connection.in_atomic_block:close_old_connections()
                read=(next_essay() or next_read()) if essays_first else (next_read() or next_essay())
                essays_first=not essays_first
                if options['once'] and not read:return
                if not read and not stop:time.sleep(1)
