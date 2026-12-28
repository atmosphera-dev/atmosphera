"""Answers a fixture's questions about the decoder, one per line on stdin: "QUESTION PICTURE".

held      wait until a helper holds a request for the picture
release   let it go on
works     whether every helper that held it still runs
cancelled let the request go on, and see whether the helpers were stopped before that or still reply.
          A forgotten request would otherwise end too, at ImvQml's own time limit.
"""
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from image_decoding_observer import alive, image_key, requests_in  # noqa: E402

pictures = json.loads(os.environ['IMAGE_PICTURES'])
hold = Path(os.environ['IMAGE_DECODER_HOLD'])
for line in sys.stdin:
    question, name = line.split()
    path = pictures[name]

    def seen(event):
        return {row['pid'] for row in requests_in(os.environ['IMAGE_DECODER_LOG'], path) if row['event'] == event}

    answer = True
    if question == 'held':
        while not seen('held'):
            time.sleep(.01)
    elif question == 'works':
        answer = all(map(alive, seen('held')))
    else:
        (hold / image_key(path)).unlink()
    if question == 'cancelled':
        while any(map(alive, seen('held'))) and not seen('reply'):
            time.sleep(.01)
        answer = not seen('reply')
    print(json.dumps(answer), flush=True)
