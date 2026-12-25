#!/usr/bin/env python3
"""Answer each request line {"id": n} on stdin with one line of disk usage."""

import json
import sys

import disk_records


def answer(line):
    request = json.loads(line)['id']
    try:
        return {'id': request, **disk_records.sample()}
    except (disk_records.DiskError, OSError) as error:
        return {'id': request, 'error': str(error)}


def main():
    for line in iter(sys.stdin.readline, ''):
        print(json.dumps(answer(line), separators=(',', ':')), flush=True)


if __name__ == '__main__':
    main()
