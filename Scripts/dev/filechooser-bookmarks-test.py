#!/usr/bin/env python3
"""Real GTK-bookmark edits in the caller's disposable guest directory."""
import json
import os
from pathlib import Path
import subprocess
import sys

base = Path(sys.argv[1])
base.mkdir()
config = base / "config"
target = config / "gtk-3.0/bookmarks"
target.parent.mkdir(parents=True)
folders = [base / name for name in ("hash#literal", "second", "third")]
for folder in folders: folder.mkdir()
rows = ["smb://server/share Keep network label\n", folders[0].as_uri() + " First label\n", "file:///missing Keep missing\n", folders[1].as_uri() + " Second label\n"]
target.write_text("".join(rows))
worker = Path(__file__).resolve().parents[1] / "python/file-bookmarks.py"
cases = []


def check(name, value):
    cases.append({"case": "bookmarks." + name, "pass": bool(value)})
    assert value, name


def edit(kind, path, **extra):
    process = subprocess.run([sys.executable, "-B", str(worker)], input=json.dumps(dict(kind=kind, path=str(path), **extra)),
                             env=dict(os.environ, XDG_CONFIG_HOME=str(config)), capture_output=True, text=True, timeout=10, check=True)
    return json.loads(process.stdout)


check("add", edit("add", folders[2])["ok"] and target.read_text().splitlines()[-1] == folders[2].as_uri())
before = target.read_bytes()
check("dedup", edit("add", folders[2])["ok"] and target.read_bytes() == before)
check("reorder", edit("move", folders[1], direction=-1)["ok"] and target.read_text().splitlines()[1] == rows[3].rstrip())
check("preserve-foreign-labels", rows[0] in target.read_text() and rows[2] in target.read_text() and rows[1] in target.read_text())
check("remove", edit("remove", folders[0])["ok"] and rows[1] not in target.read_text())
# Read the file again for every action, retaining an external editor's updates.
with target.open("a") as stream: stream.write("sftp://server/new External editor\n")
edit("move", folders[2], direction=-1)
check("external-edits", "sftp://server/new External editor\n" in target.read_text())
before = target.read_bytes()
check("invalid-no-write", not edit("add", base / "missing")["ok"] and target.read_bytes() == before)
target.parent.chmod(0o555)
check("permission-no-write", not edit("remove", folders[1])["ok"] and target.read_bytes() == before)
target.parent.chmod(0o755)
stored = target.with_name("stored-bookmarks")
target.rename(stored)
target.symlink_to(stored)
check("symlink-preserved", edit("add", folders[0])["ok"] and target.is_symlink() and folders[0].as_uri() in stored.read_text())
trailing = folders[0].as_uri() + "/ Trailing slash label\n"
stored.write_text(rows[0] + trailing + rows[3])
check("trailing-reorder", edit("move", str(folders[0]) + "/", direction=1)["ok"] and stored.read_text().endswith(trailing))
check("trailing-remove", edit("remove", str(folders[0]) + "/")["ok"] and stored.read_text() == rows[0] + rows[3])
# Path-addressed insertion re-reads identities after an external edit. Its
# destination is never an index into the chooser's older visible snapshot.
a = folders[0].as_uri() + "/ First label\n"
b = folders[1].as_uri() + " Second label\n"
c = folders[2].as_uri() + " Third label\n"
foreign = "smb://server/share Keep network label\n"
missing = "file:///missing Keep missing\n"
duplicate = folders[1].as_uri() + " Duplicate label\n"
initial = foreign + a + missing + b + c
stored.write_text(initial)
check("before-up", edit("move", folders[2], before=str(folders[0]))["ok"]
      and stored.read_bytes() == (foreign + c + a + missing + b).encode())
check("before-down", edit("move", folders[2], before=None)["ok"] and stored.read_bytes() == initial.encode())
before = stored.read_bytes()
check("before-noop", edit("move", folders[0], before=str(folders[0]))["ok"] and stored.read_bytes() == before)
stored.write_text(foreign + b + missing + a + duplicate + c)
check("before-external-edit", edit("move", folders[2], before=str(folders[0]))["ok"]
      and stored.read_bytes() == (foreign + b + missing + c + a + duplicate).encode())
stored.write_text(foreign + a + missing + c)
before = stored.read_bytes()
check("before-target-gone-no-write", not edit("move", folders[2], before=str(folders[1]))["ok"] and stored.read_bytes() == before)
check("before-source-gone-no-write", not edit("move", folders[1], before=str(folders[0]))["ok"] and stored.read_bytes() == before)
check("before-invalid-no-write", not edit("move", folders[2], before=0)["ok"] and stored.read_bytes() == before)
stored.write_text(foreign + a + missing + b + c.rstrip("\n"))
check("before-unterminated-up", edit("move", folders[2], before=str(folders[0]))["ok"]
      and stored.read_bytes() == (foreign + c + a + missing + b).encode())
check("before-unterminated-down", edit("move", folders[2], before=None)["ok"]
      and stored.read_bytes() == (foreign + a + missing + b + c).encode())
stored.write_bytes((foreign + a + b + c).replace("\n", "\r\n").encode())
check("before-CRLF-preserved", edit("move", folders[2], before=str(folders[0]))["ok"]
      and stored.read_bytes() == (foreign + c + a + b).replace("\n", "\r\n").encode())
# Interleaved records belong to one visible place. Match URI aliases too, and
# never replace the first label with a duplicate after either kind of move.
aa = folders[0].as_uri() + " Duplicate first\r\n"
bb = folders[1].as_uri() + "/ Duplicate second\n"
cc = folders[2].as_uri() + " Duplicate third\r\n"
network = "sftp://server/other Foreign label\r\n"
interleaved = foreign + a + b + aa + missing + c + bb + network + cc
for name, source, action, expected in (
    ("duplicates-before-up", folders[2], {"before": str(folders[0])},
     foreign + c + cc + a + b + aa + missing + bb + network),
    ("duplicates-before-down", folders[0], {"before": str(folders[2])},
     foreign + b + missing + a + aa + c + bb + network + cc),
    ("duplicates-before-first-target", folders[1], {"before": str(folders[0])},
     foreign + b + bb + a + aa + missing + c + network + cc),
    ("duplicates-before-end", folders[0], {"before": None},
     foreign + b + missing + c + bb + network + cc + a + aa),
    ("duplicates-arrow-up", folders[2], {"direction": -1},
     foreign + a + c + cc + b + aa + missing + bb + network),
    ("duplicates-arrow-down", folders[0], {"direction": 1},
     foreign + b + missing + a + aa + c + bb + network + cc),
    ("duplicates-arrow-last", folders[1], {"direction": 1},
     foreign + a + aa + missing + c + network + cc + b + bb),
    ("duplicates-arrow-first-noop", folders[0], {"direction": -1}, interleaved),
    ("duplicates-arrow-last-noop", folders[2], {"direction": 1}, interleaved),
    ("duplicates-before-self-noop", folders[0], {"before": str(folders[0])}, interleaved),
):
    stored.write_bytes(interleaved.encode())
    check(name, edit("move", source, **action)["ok"] and stored.read_bytes() == expected.encode())
unterminated = foreign + a + b + aa + missing + c + bb + network + cc.rstrip("\r\n")
stored.write_bytes(unterminated.encode())
check("duplicates-unterminated-up", edit("move", folders[2], direction=-1)["ok"]
      and stored.read_bytes() == (foreign + a + c + cc.rstrip("\r\n") + "\n" + b + aa + missing + bb + network).encode())
stored.write_bytes(unterminated.encode())
check("duplicates-unterminated-end", edit("move", folders[0], before=None)["ok"]
      and stored.read_bytes() == (foreign + b + missing + c + bb + network + cc.rstrip("\r\n") + "\n" + a + aa).encode())
print(json.dumps(cases))
