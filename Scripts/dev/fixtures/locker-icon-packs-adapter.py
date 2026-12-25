"""Stand-in lock adapter: records the client's reports and never grants a lock."""
import json
import os
import sys

job = json.load(sys.stdin)
with open(os.environ['ICON_PACKS_REPORTS'], 'a', encoding='utf-8') as reports:
    reports.write(json.dumps(job.get('status', {})) + '\n')
print(json.dumps({'ok': True, 'value': {'generation': '', 'grant': False}}))
