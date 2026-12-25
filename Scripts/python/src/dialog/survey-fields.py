#!/usr/bin/env python3
"""Encode survey field arguments for the shell's dialog IPC call.

Arguments are label/default pairs; "-" means an empty default. Prints one line of
base64 JSON. The JSON is ASCII, so decoding it needs no text encoding.
"""

import base64
import json
import sys


def encode_fields(arguments):
    if len(arguments) % 2:
        raise ValueError("Every survey field needs a label and a default")
    fields = [{"label": label, "default": "" if default == "-" else default}
              for label, default in zip(arguments[::2], arguments[1::2])]
    return base64.b64encode(json.dumps(fields, ensure_ascii=True).encode("ascii")).decode("ascii")


if __name__ == "__main__":
    print(encode_fields(sys.argv[1:]))
