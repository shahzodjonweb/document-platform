#!/usr/bin/env python3
"""Server side of a release delivery: keeps the parts of the archive that arrived.

Runs from ~/docmaster/<component>/incoming/<delivery>/, where client.py puts it.
The parts wait in incoming/partial-<sha256>/, named after the archive itself, so
a re-run that brings the same archive only sends what is still missing.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sys

from server import MAX_BUNDLE, digest

PART = 4 * 1024**2
# Longer than client.py waits for a part: only a connection it has already given
# up on gets this far, and its receiver must not wait here for ever.
ABANDONED_SECONDS = 120


def part_count(size):
    return -(-size // PART)


def extent(index, size):
    return index * PART, min(PART, size - index * PART)


def start(folder, size):
    """Make room for this archive and say which of its parts are already here."""
    for other in list(folder.parent.glob('partial-*')):
        # Without its archive file, a folder's marks are of no use either.
        if other != folder or not (folder / 'archive').is_file():
            shutil.rmtree(other, ignore_errors=True)
    # The site's database lives on this disk too: refuse rather than fill it.
    if shutil.disk_usage(folder.parent).free < 2 * size:
        raise SystemExit('Not enough free disk space on the server for this release.')
    folder.mkdir(exist_ok=True)
    with (folder / 'archive').open('ab') as archive:
        archive.truncate(size)
    return sorted(int(mark.stem) for mark in folder.glob('*.ok'))


def receive(folder, size, source):
    """Store each part that arrives whole, and confirm it.

    Two connections may bring the same part when one was given up on: both write
    the same checked bytes to the same place, so neither can harm the other.
    """
    with (folder / 'archive').open('r+b') as archive:
        while True:
            signal.alarm(ABANDONED_SECONDS)
            header = source.readline(100)
            if not header.endswith(b'\n'):
                return
            index, expected = header.decode().split()
            index = int(index)
            if not 0 <= index < part_count(size):
                raise SystemExit('The delivery named a part this release does not have.')
            offset, length = extent(index, size)
            data = source.read(length)
            if len(data) != length:
                return
            whole = hashlib.sha256(data).hexdigest() == expected
            if whole:
                archive.seek(offset)
                archive.write(data)
                archive.flush()
                (folder / f'{index}.ok').touch()
            print('ok' if whole else 'bad', index, flush=True)


def finish(folder, sha256):
    """Hand the complete archive to server.py, or nothing at all."""
    if digest(folder / 'archive') != sha256:
        shutil.rmtree(folder, ignore_errors=True)
        raise SystemExit('The delivered release does not match its checksum and was removed. Re-run the failed job.')
    os.replace(folder / 'archive', Path(__file__).with_name('release.tar.gz'))
    shutil.rmtree(folder, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'parts', 'finish'))
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--size', required=True, type=int)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-f0-9]{64}', args.sha256) or not 0 < args.size <= MAX_BUNDLE:
        raise SystemExit('Invalid release archive.')
    folder = Path(__file__).resolve().parent.parent / f'partial-{args.sha256}'
    try:
        if args.action == 'start':
            print(json.dumps(start(folder, args.size)))
        elif args.action == 'parts':
            receive(folder, args.size, sys.stdin.buffer)
        else:
            finish(folder, args.sha256)
    except OSError as error:
        # Most likely a full disk, which the parts must not keep full.
        shutil.rmtree(folder, ignore_errors=True)
        raise SystemExit(f'The server could not store the release: {error.strerror}.') from None


if __name__ == '__main__':
    main()
