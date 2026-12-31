"""Literal/raw filename twins for every chooser location consumer."""
import os
from pathlib import Path
import runpy
from urllib.parse import quote_from_bytes, unquote_to_bytes


def value(path):
    try:
        return path.decode("utf-8")
    except UnicodeDecodeError:
        return "file://" + quote_from_bytes(path, safe="/")


def prepare(root, png):
    cases = []
    for scenario in ("literal", "raw", "both"):
        folder = root / scenario
        folder.mkdir(parents=True)
        variants = (["literal"] if scenario != "raw" else []) + (["raw"] if scenario != "literal" else [])
        for variant in variants:
            name = b"twin" + (b"\xef\xbf\xbd" if variant == "literal" else b"\xff")
            parent = os.fsencode(folder) + b"/"
            for suffix, data in ((b".txt", variant.encode()), (b".png", png),
                                 (b".mp4", b"unused"), (b".wav", b"unused"), (b".pdf", b"unused"),
                                 (b"-rename.txt", variant.encode()), (b"-trash.txt", variant.encode()),
                                 (b"-delete.txt", variant.encode())):
                with open(parent + name + suffix, "wb") as stream:
                    stream.write(data)
            directory = parent + name
            os.mkdir(directory)
            with open(directory + b"/inside.txt", "wb") as stream:
                stream.write(variant.encode())
            cases.append(dict(label=scenario + "-" + variant, raw=variant == "raw", text=variant,
                              folder=str(folder), path=value(parent + name + b".txt"),
                              directory=value(directory), uri="file://" + quote_from_bytes(parent + name + b".txt", safe="/"),
                              directoryUri="file://" + quote_from_bytes(directory, safe="/")))
    return cases


def decoder_cases(source, cases):
    """Exercise the shared reader codec independently of its QML callers."""
    module = source / "Scripts/python/src/filechooser/locations.py"
    if not module.exists():
        return [{"case": "locations.python-decoder", "pass": False}]
    codec = runpy.run_path(str(module))
    results = []
    for case in cases:
        for key in ("path", "directory"):
            path = codec["path_bytes"](case[key])
            results.append({"case": "locations.python-" + case["label"] + "-" + key,
                            "pass": codec["path_value"](path) == case[key] and os.path.exists(path)})
    for at, invalid in enumerate((None, "https://remote/x", "file://remote/x", "/x\0", "file:///x%00")):
        try:
            codec["path_bytes"](invalid)
        except ValueError:
            passed = True
        else:
            passed = False
        results.append({"case": "locations.python-invalid-" + str(at), "pass": passed})
    return results


def disk_cases(cases, data):
    results = []
    for case in cases:
        path = unquote_to_bytes(case["uri"][7:])
        parent = os.path.dirname(path)
        directory = unquote_to_bytes(case["directoryUri"][7:])
        renamed = parent + b"/" + case["text"].encode() + b"-renamed.txt"
        trash_path = path[:-4] + b"-trash.txt"
        metadata = data / "Trash/info"
        trashed = []
        for info in metadata.glob("*.trashinfo") if metadata.exists() else []:
            lines = info.read_text().splitlines()
            original = next((unquote_to_bytes(line[5:]) for line in lines if line.startswith("Path=")), None)
            if original == trash_path:
                trashed.append((data / "Trash/files" / info.name[:-10]).read_bytes())
        results.append({"case": "locations.disk-" + case["label"], "pass": (
            Path(os.fsdecode(path)).read_bytes() == case["text"].encode()
            and Path(os.fsdecode(renamed)).read_bytes() == case["text"].encode()
            and not os.path.exists(path[:-4] + b"-rename.txt")
            and not os.path.exists(trash_path)
            and not os.path.exists(path[:-4] + b"-delete.txt")
            and trashed == [case["text"].encode()]
            and os.path.isdir(directory + b"/new #%.folder")
            and not os.path.exists(directory + b"/new.txt")
            and not os.path.exists(parent + b"/chosen.txt"))})
    return results
