"""Decode the chooser's report without duplicating tile records on its IPC wire."""
import json


def thumbnail_tiles(report):
    """The active range includes its buffered lines, not only painted tiles."""
    return [entry for entry in report.get("entries", []) if entry["active"]]


def decode_snapshot(text):
    """Restore the test-side convenience view from each entry's active flag."""
    state = json.loads(text)
    if "thumbnails" in state:
        state["thumbnails"]["tiles"] = thumbnail_tiles(state["thumbnails"])
    return state
