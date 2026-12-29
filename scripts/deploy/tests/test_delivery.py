"""The release copy over connections that drop, crawl, corrupt or never come back.

`ssh` is a stand-in that runs the real remote commands in a temporary home and
spoils the connections a test asks it to; only server.py's deployment is replaced,
by a note of the archive it was given.
"""
import contextlib
import errno
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

DIRECTORY = Path(__file__).resolve().parents[1]
with mock.patch.object(sys, 'path', [str(DIRECTORY), *sys.path]):
    spec = importlib.util.spec_from_file_location('deployment_client', DIRECTORY / 'client.py')
    client = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client)

MB = 1024**2
SSH = '''#!{python}
import json, os, pathlib, subprocess, sys, time
lab, command = pathlib.Path({lab!r}), sys.argv[-1]
kind = 'parts' if 'receive.py parts' in command else 'deploy' if 'server.py deploy' in command else 'start'
number = 0
while True:
    try:
        (lab / 'connections' / f'{{kind}}-{{number}}').open('x').close()
        break
    except FileExistsError:
        number += 1
faults = json.loads((lab / 'faults.json').read_text()).get(kind, [])
fault = faults[min(number, len(faults) - 1)] if faults and (number < len(faults) or faults[-1] == 'refuse') else None
if fault == 'refuse':
    sys.exit(255)
environment = dict(os.environ, HOME=str(lab / 'home'), PATH=str(lab / 'bin') + os.pathsep + os.environ['PATH'])
if not fault:
    os.execvpe('sh', ['sh', '-c', command], environment)
remote = subprocess.Popen(['sh', '-c', command], env=environment, stdin=subprocess.PIPE, bufsize=0)
what, after = fault
while after:
    block = os.read(0, min(after, 65536))
    if not block:
        break
    remote.stdin.write(block)
    after -= len(block)
if what == 'stall':
    time.sleep(60)
if what == 'corrupt':
    remote.stdin.write(bytes([os.read(0, 1)[0] ^ 1]))
    while block := os.read(0, 65536):
        remote.stdin.write(block)
remote.stdin.close()
remote.wait()
sys.exit(255)
'''
PYTHON = '''#!/bin/sh
if [ "$1" = server.py ]; then
  '{python}' -c 'import hashlib; print(hashlib.sha256(open("release.tar.gz", "rb").read()).hexdigest())' >> '{lab}/deployed'
  echo 'DEPLOY +0s a stand-in' >&2; echo '{{"status": "deployed"}}'; exit 0
fi
if [ "$2" = parts ] && [ -e '{lab}/disk-full' ]; then echo 'The server could not store the release.' >&2; exit 1; fi
exec '{python}' "$@"
'''


class Delivery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.lab = Path(temp.name)
        for name in ('local', 'bin', 'home', 'connections'):
            (self.lab / name).mkdir()
        self.executable('local/ssh', SSH)
        self.executable('local/ssh-keygen', '#!/bin/sh\nexit 0\n')
        self.executable('bin/python3', PYTHON)
        self.component = self.lab / 'home/docmaster/platform'
        self.component.mkdir(parents=True)
        (self.component / '.env').touch()
        self.bundle = self.lab / 'release.tar.gz'
        # Six parts, the last one short.
        self.bundle.write_bytes(os.urandom(21 * MB + 5))
        self.sha256 = hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        self.sent = []
        send = client.Copy.send

        def recorded(copy, process, archive, index):
            send(copy, process, archive, index)
            self.sent.append(index)
        self.patch(client.Copy, 'send', recorded)
        self.patch(client, 'PAUSE_SECONDS', 0.05)

    def patch(self, *args):
        patcher = mock.patch.object(*args)
        patcher.start()
        self.addCleanup(patcher.stop)

    def executable(self, name, text):
        path = self.lab / name
        path.write_text(text.format(python=sys.executable, lab=str(self.lab)) if '{' in text else text)
        path.chmod(0o700)

    def release(self, attempt=1, **faults):
        """One run of client.py: its result, or its words when it gives up."""
        (self.lab / 'faults.json').write_text(json.dumps(faults))
        for path in (self.lab / 'connections').iterdir():
            path.unlink()
        self.sent.clear()
        environment = {'PATH': str(self.lab / 'local') + os.pathsep + os.environ['PATH'],
                       'DEPLOY_HOST': 'server.example', 'DEPLOY_USER': 'deploy', 'DEPLOY_PORT': '22',
                       'DEPLOY_SSH_KEY': 'sentinel-private-value', 'DEPLOY_KNOWN_HOSTS': 'sentinel-host-value',
                       'GITHUB_SHA': 'a' * 40, 'GITHUB_RUN_ID': '20', 'GITHUB_RUN_ATTEMPT': str(attempt),
                       'GITHUB_STEP_SUMMARY': os.devnull}
        out, self.log = io.StringIO(), io.StringIO()
        with (mock.patch.dict(os.environ, environment), contextlib.redirect_stdout(out),
              contextlib.redirect_stderr(self.log),
              mock.patch.object(sys, 'argv', ['client.py', 'platform', '--bundle', str(self.bundle)])):
            try:
                client.main()
                result = json.loads(out.getvalue())
            except SystemExit as stopped:
                result = str(stopped)
        self.assertNotIn('sentinel', out.getvalue() + self.log.getvalue() + str(result))
        return result

    def connections(self, kind):
        return len(list((self.lab / 'connections').glob(kind + '-*')))

    def deployed(self):
        path = self.lab / 'deployed'
        return path.read_text().split() if path.exists() else []

    def leftovers(self):
        incoming = self.component / 'incoming'
        return [p.name for p in incoming.rglob('*') if p.name.startswith('partial-') or p.name == 'release.tar.gz']

    def assert_delivered(self, result):
        self.assertEqual(result, {'status': 'deployed'})
        self.assertEqual(self.deployed(), [self.sha256], 'deployed once, from the exact archive')
        self.assertEqual(self.connections('deploy'), 1)
        self.assertEqual(self.leftovers(), [])

    def test_a_good_connection_carries_every_part_once(self):
        self.assert_delivered(self.release())
        self.assertEqual(sorted(self.sent), list(range(6)))
        self.assertLessEqual(self.connections('parts'), client.CONNECTIONS)
        self.assertNotIn('lost', self.log.getvalue())

    def test_connections_cut_half_way_lose_only_the_part_they_carried(self):
        self.assert_delivered(self.release(parts=[['cut', 5 * MB], ['cut', 100], ['cut', 3 * MB]]))
        self.assertEqual(sorted(self.sent), list(range(6)))
        self.assertGreater(self.connections('parts'), client.CONNECTIONS)

    def test_a_connection_that_stops_moving_is_replaced(self):
        self.patch(client, 'PART_SECONDS', 2)
        started = time.monotonic()
        self.assert_delivered(self.release(parts=[['stall', 5 * MB], ['stall', 0], ['stall', 2 * MB]]))
        self.assertLess(time.monotonic() - started, 30)

    def test_a_part_that_arrives_damaged_is_sent_again(self):
        self.assert_delivered(self.release(parts=[['corrupt', 2 * MB]]))

    def test_a_lost_link_deploys_nothing_and_a_rerun_sends_only_the_rest(self):
        self.patch(client, 'QUIET_SECONDS', 5)
        result = self.release(parts=[['cut', 9 * MB], ['cut', 5 * MB], 'refuse'])
        self.assertIn('Re-run the failed job; it continues from there.', result)
        self.assertEqual((self.deployed(), self.connections('deploy')), ([], 0))
        first = set(self.sent)
        self.assertTrue(first)

        self.assert_delivered(self.release(attempt=2))
        self.assertIn('MB of it arrived in an earlier attempt', self.log.getvalue())
        self.assertEqual(first | set(self.sent), set(range(6)))
        self.assertFalse(first & set(self.sent), 'a part that had arrived was sent again')

    def test_a_copy_that_would_outlast_the_job_stops_in_time(self):
        self.patch(client, 'COPY_SECONDS', 1)
        started = time.monotonic()
        self.assertIn('Re-run the failed job', self.release(parts=[['stall', 0]] * 3))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(self.deployed(), [])

    def test_the_parts_of_an_older_release_are_cleared(self):
        old = self.component / 'incoming' / ('partial-' + 'b' * 64)
        old.mkdir(parents=True)
        (old / 'archive').write_bytes(b'old')
        self.assert_delivered(self.release())
        self.assertFalse(old.exists())

    def test_marks_without_their_archive_are_not_believed(self):
        folder = self.component / 'incoming' / ('partial-' + self.sha256)
        folder.mkdir(parents=True)
        (folder / '3.ok').touch()
        self.assert_delivered(self.release())
        self.assertIn(3, self.sent)

    def test_an_archive_that_fails_its_checksum_is_never_deployed(self):
        folder = self.component / 'incoming' / ('partial-' + self.sha256)
        folder.mkdir(parents=True)
        (folder / 'archive').write_bytes(b'not what the marks say')
        for index in range(6):
            (folder / f'{index}.ok').touch()
        self.assertIn('SSH deployment failed', self.release())
        self.assertEqual((self.deployed(), self.leftovers()), ([], []))
        self.assert_delivered(self.release(attempt=2))

    def test_a_server_that_cannot_store_it_is_not_asked_again(self):
        (self.lab / 'disk-full').touch()
        self.assertIn('The server could not take the release', self.release())
        self.assertLessEqual(self.connections('parts'), client.CONNECTIONS)
        self.assertEqual(self.deployed(), [])

    def test_a_full_disk_is_refused_first_and_never_kept_full(self):
        receive = sys.modules['receive']
        incoming = self.component / 'incoming'
        folder = incoming / ('partial-' + self.sha256)
        folder.mkdir(parents=True)
        size = self.bundle.stat().st_size

        def server_says(action):
            with (mock.patch.object(receive, '__file__', str(incoming / 'delivery/receive.py')),
                  mock.patch.object(sys, 'argv', ['receive.py', action, '--sha256', self.sha256, '--size', str(size)]),
                  self.assertRaises(SystemExit) as stopped):
                receive.main()
            return str(stopped.exception)
        with mock.patch.object(receive.shutil, 'disk_usage', return_value=mock.Mock(free=size)):
            self.assertIn('Not enough free disk space', server_says('start'))
        self.assertEqual(self.leftovers(), [])
        folder.mkdir()
        with mock.patch.object(receive, 'receive', side_effect=OSError(errno.ENOSPC, 'No space left on device')):
            self.assertIn('No space left on device', server_says('parts'))
        self.assertEqual(self.leftovers(), [])

    def test_a_deployment_is_never_started_twice(self):
        self.assertIn('the server finishes them on its own', self.release(deploy=['refuse']))
        self.assertEqual(self.connections('deploy'), 1)
        self.assertEqual(self.release(attempt=2), {'status': 'deployed'})
        self.assertEqual(self.sent, [], 'the archive was already there')

    def test_a_first_connection_that_fails_is_tried_again(self):
        self.assert_delivered(self.release(start=[['cut', 10], None]))
        self.assertEqual(self.connections('start'), 2)

    def test_a_server_on_the_old_layout_is_left_alone(self):
        (self.lab / 'home/pdf-master/platform').mkdir(parents=True)
        self.assertIn('SSH deployment failed', self.release())
        self.assertFalse((self.component / 'incoming').exists())


if __name__ == '__main__':
    unittest.main()
