#!/usr/bin/env python3
"""Deliver a release over strict host-pinned SSH. No credentials in argv/logs.

The archive travels in small checked parts over a few connections, and
receive.py keeps the parts on the server. On 2026-12-28 a copy that normally
takes a minute crawled at 0.4 MB/s without ever disconnecting; twice it ran into
the job's time limit and began again from nothing. Now a connection that drops
or crawls costs one part, and a re-run sends only what is missing.
"""
import argparse
from collections import deque
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

from receive import PART, extent, part_count
from server import digest

CONNECTIONS = 3
# One part in this time is 0.05 MB/s: a whole copy at that speed would not
# finish, so a slower connection is closed and its part goes over a new one.
PART_SECONDS = 90
# With nothing arriving on any connection for this long, the link is down.
QUIET_SECONDS = 300
# The copy and the deployment (25 minutes) both fit the job's 60 minutes
# (deploy.yml), so the limit cannot cut a deployment that is switching releases.
COPY_SECONDS = 1800
DEPLOY_SECONDS = 1500
REPORT_SECONDS = 30
# Between attempts to connect again, doubling up to a minute.
PAUSE_SECONDS = 5


def say(text):
    print(text, file=sys.stderr, flush=True)


def megabytes(size):
    return size // 1048576


class Copy:
    """Brings the missing parts of the archive over a few connections at once."""

    def __init__(self, connect, bundle, missing):
        self.connect, self.bundle, self.size = connect, bundle, bundle.stat().st_size
        self.waiting, self.missing = deque(missing), set(missing)
        self.lock, self.stopped = threading.Lock(), threading.Event()
        self.processes = set()
        self.refused = False
        self.moved = time.monotonic()

    def left(self):
        with self.lock:
            return sum(extent(index, self.size)[1] for index in self.missing)

    def send(self, process, archive, index):
        offset, length = extent(index, self.size)
        archive.seek(offset)
        data = archive.read(length)
        # Writing blocks for as long as the connection is stuck; ending the
        # process is what frees this thread.
        timer = threading.Timer(PART_SECONDS, process.kill)
        timer.start()
        try:
            process.stdin.write(f'{index} {hashlib.sha256(data).hexdigest()}\n'.encode() + data)
            process.stdin.flush()
            reply = process.stdout.readline()
        finally:
            timer.cancel()
        if reply.decode().strip() != f'ok {index}':
            raise ConnectionError('the part was not confirmed')
        with self.lock:
            self.missing.discard(index)
            self.moved = time.monotonic()

    def carry(self):
        """One connection's work, connecting again whenever it is lost."""
        failures = 0
        while self.waiting and not self.stopped.is_set():
            before = len(self.missing)
            if self.parts_over(self.connect()) or self.stopped.is_set():
                return
            say('A connection was lost or too slow; its part goes again over a new one.')
            failures = failures + 1 if len(self.missing) == before else 0
            self.stopped.wait(min(60, PAUSE_SECONDS * 2 ** failures))

    def parts_over(self, process):
        """Send waiting parts until none are left; False when the connection is lost."""
        with self.lock:
            self.processes.add(process)
        try:
            with self.bundle.open('rb') as archive:
                while not self.stopped.is_set():
                    try:
                        index = self.waiting.popleft()
                    except IndexError:
                        break
                    try:
                        self.send(process, archive, index)
                    except OSError:
                        self.waiting.appendleft(index)
                        self.refused = self.refused or self.said_no(process)
                        if self.refused:
                            self.stop()
                        return False
            return True
        finally:
            with self.lock:
                self.processes.discard(process)
            process.kill()
            process.wait()
            with contextlib.suppress(OSError):
                process.stdin.close()
            process.stdout.close()

    @staticmethod
    def said_no(process):
        """Whether the server itself ended the connection, with a full disk for one.

        ssh ends with 255 when the connection is lost and a killed one with a
        negative code; any other code is the server's.
        """
        try:
            return process.wait(timeout=2) not in (0, 255) and process.returncode > 0
        except subprocess.TimeoutExpired:
            return False

    def stop(self):
        self.stopped.set()
        with self.lock:
            for process in self.processes:
                process.kill()

    def run(self):
        """Whether the whole archive arrived."""
        threads = [threading.Thread(target=self.carry, daemon=True)
                   for _ in range(min(CONNECTIONS, len(self.missing)))]
        started = reported = time.monotonic()
        for thread in threads:
            thread.start()
        try:
            while any(thread.is_alive() for thread in threads):
                time.sleep(0.2)
                now = time.monotonic()
                if now - reported >= REPORT_SECONDS:
                    reported = now
                    say(f'{megabytes(self.size - self.left())} of {megabytes(self.size)} MB delivered.')
                if now - self.moved > QUIET_SECONDS or now - started > COPY_SECONDS:
                    break
        finally:
            self.stop()
            for thread in threads:
                thread.join()
        return not self.missing


def scripts():
    """The server's own steps, delivered with every release."""
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode='w') as archive:
        for name in ('server.py', 'receive.py', 'init_environment.py'):
            archive.add(Path(__file__).with_name(name), arcname=name, recursive=False)
    return packed.getvalue()


def deliver(ssh, component, relative, bundle, archive):
    """Bring the whole archive to the server; everything here can be repeated."""
    # A server still on the pre-rename ~/pdf-master layout has not run the rename
    # migration (scripts/operations/rename_internals.py): refuse before anything is
    # written, or this would create ~/docmaster and initialize an empty second stack.
    prepare = (f'set -eu; umask 077; if [ -e "$HOME/pdf-master/{component}" ]; then '
               'echo "This server still uses ~/pdf-master: run the rename-migrate server operation first." >&2; exit 1; fi; '
               f'mkdir -p "$HOME/{relative}"; cd "$HOME/{relative}"; tar -xf -; python3 receive.py start {archive}')
    size = bundle.stat().st_size
    say(f'Delivering the release ({megabytes(size)} MB) to the server.')
    started = time.monotonic()
    for attempt in range(3):
        if attempt:
            time.sleep(2)
        ready = subprocess.run([*ssh, prepare], input=scripts(), stdout=subprocess.PIPE)
        if ready.returncode != 255:
            break
    if ready.returncode == 255:
        raise SystemExit('SSH connection closed before release delivery. Check the SSH authentication error above and authorize the deployment public key on the server.')
    if ready.returncode:
        raise SystemExit('SSH deployment failed. Review the server-side error above.')
    here = set(json.loads(ready.stdout.splitlines()[-1]))
    if here:
        say(f'{megabytes(sum(extent(index, size)[1] for index in here))} MB of it arrived in an earlier attempt.')
    receive = f'set -eu; umask 077; cd "$HOME/{relative}"; exec python3 receive.py parts {archive}'
    copy = Copy(lambda: subprocess.Popen([*ssh, receive], stdin=subprocess.PIPE, stdout=subprocess.PIPE),
                bundle, [index for index in range(part_count(size)) if index not in here])
    if not copy.run():
        if copy.refused:
            raise SystemExit('The server could not take the release. Review the server-side error above.')
        raise SystemExit(f'The connection to the server is lost or too slow: {megabytes(size - copy.left())} of '
                         f'{megabytes(size)} MB arrived and nothing was deployed. Re-run the failed job; it continues from there.')
    say(f'Release delivered in {time.monotonic() - started:.0f} s; the server is deploying it.')


def deploy(ssh, component, relative, archive):
    """Started once and never repeated: only the server knows how far it got."""
    command = (f'set -eu; umask 077; cd "$HOME/{relative}"; trap \'rm -f release.tar.gz\' EXIT; '
               f'python3 receive.py finish {archive}; '
               f'if [ ! -e "$HOME/docmaster/{component}/.env" ]; then '
               f'python3 init_environment.py --component {component} --enable-document-tools; fi; '
               f'python3 server.py deploy --component {component} --bundle release.tar.gz')
    # A file cannot fill up and block the server's output the way a pipe can. The
    # server's own steps follow on stderr as DEPLOY lines (server.py progress).
    with tempfile.TemporaryFile() as output:
        try:
            code = subprocess.run([*ssh, command], stdin=subprocess.DEVNULL, stdout=output,
                                  timeout=DEPLOY_SECONDS).returncode
        except subprocess.TimeoutExpired:
            raise SystemExit(f'The server did not finish within {DEPLOY_SECONDS // 60} minutes. See its last DEPLOY step above.') from None
        if code == 255:
            raise SystemExit('The connection was lost after the release was delivered. If DEPLOY steps are listed above, '
                             'the server finishes them on its own. Re-run the failed job to see the result.')
        if code:
            raise SystemExit('SSH deployment failed. Review the server-side error above.')
        output.seek(0)
        return json.loads(output.read(1024 * 1024).decode().strip().splitlines()[-1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("component", choices=("platform", "web"))
    parser.add_argument("--bundle", type=Path, default=Path("release.tar.gz"))
    args = parser.parse_args()
    host, user = os.environ["DEPLOY_HOST"].strip(), os.environ["DEPLOY_USER"].strip()
    port = os.environ.get("DEPLOY_PORT", "22")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]{0,253}", host) or not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user):
        raise SystemExit("Invalid deployment hostname/user")
    if not port.isdigit() or not 1 <= int(port) <= 65535:
        raise SystemExit("Invalid SSH port")
    sha, run, attempt = os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]
    if not re.fullmatch(r"[a-f0-9]{40}", sha) or not run.isdigit() or not attempt.isdigit():
        raise SystemExit("Invalid release metadata")
    relative = f"docmaster/{args.component}/incoming/{sha}-{run}-{attempt}"
    with tempfile.TemporaryDirectory(prefix="docmaster-ssh-") as folder:
        key = Path(folder) / "key"
        known = Path(folder) / "known_hosts"
        key.write_text(os.environ["DEPLOY_SSH_KEY"].rstrip() + "\n")
        known.write_text(os.environ["DEPLOY_KNOWN_HOSTS"].rstrip() + "\n")
        key.chmod(0o600); known.chmod(0o600)
        name = host if port == "22" else f"[{host}]:{port}"
        if subprocess.run(["ssh-keygen", "-F", name, "-f", str(known)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            raise SystemExit("DEPLOY_KNOWN_HOSTS has no verified key for this host/port.")
        if subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", str(key)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            raise SystemExit("DEPLOY_SSH_KEY must be a valid deployment key usable without an interactive passphrase.")
        ssh = ["ssh", "-F", "/dev/null", "-i", str(key), "-p", port,
               "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
               "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known}",
               "-o", "GlobalKnownHostsFile=/dev/null", "-o", "ClearAllForwardings=yes",
               "-o", "ConnectTimeout=15", "-o", "ConnectionAttempts=3",
               "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=6", f"{user}@{host}"]
        # Only validated identifiers enter the remote shell. User/host stay local argv.
        archive = f"--sha256 {digest(args.bundle)} --size {args.bundle.stat().st_size}"
        deliver(ssh, args.component, relative, args.bundle, archive)
        result = deploy(ssh, args.component, relative, archive)
    summary = Path(os.environ.get("GITHUB_STEP_SUMMARY", "/dev/null"))
    with summary.open("a") as stream:
        stream.write("\n## Server result\n\n" + result["status"].replace("_", " ") + "\n")

    print(json.dumps(result))


if __name__ == "__main__":
    main()
