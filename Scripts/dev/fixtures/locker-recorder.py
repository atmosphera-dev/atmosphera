"""Stand-in lock adapter: notes each operation and refuses to begin a lock."""
import json
import os
import sys

REPLIES = {'discover': {'session': 'fixture', 'takeover': False, 'now': 0}, 'inspect': {'descriptor': None, 'now': 0}}
operation = json.load(sys.stdin)['operation']
with open(os.environ['LOCK_PREVIEW_CALLS'], 'a', encoding='utf-8') as calls:
    calls.write(f'locker {operation}\n')
if operation in REPLIES:
    print(json.dumps({'ok': True, 'value': REPLIES[operation]}))
else:
    print(json.dumps({'ok': False, 'error': 'refused by the test'}))
