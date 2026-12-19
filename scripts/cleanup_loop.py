"""Container scheduler; run as a separate service, never in an HTTP request."""
import os
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
import logging
import threading
from django.core.management import call_command
from django.db import close_old_connections
from apps.core.storage import keep_sending
from apps.ielts.making import MAKERS, keep_making
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
# Files kept for later (a deck's pictures, its drawn slides) go to the bucket
# within a minute, from a thread of their own: a cleanup run, which can take
# minutes, never holds them up.
threading.Thread(target=keep_sending, name='storage-sender', daemon=True).start()
# IELTS bank items staff asked for in Admin are made here, MAKERS at a time
# (apps/ielts/making.py): never beside a customer's job, never in a request.
for maker in range(MAKERS):
    threading.Thread(target=keep_making, name=f'ielts-making-{maker + 1}', daemon=True).start()
# One failed run is logged and the next one comes five minutes later, rather
# than the process dying and every scheduled job (file expiry, the storage
# sync and its health check) stopping until the container restarts.
while True:
    close_old_connections()
    try:
        call_command('cleanupfiles')
        call_command('clearsessions')
    except Exception:
        logging.getLogger('cleanup').exception('Cleanup run failed; the next run is in five minutes')
    time.sleep(300)
