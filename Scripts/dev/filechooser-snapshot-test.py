#!/usr/bin/env python3
"""The wire has one record per entry; test clients retain all observations."""
import json
import sys

from filechooser_snapshot import decode_snapshot, thumbnail_tiles


def cases():
    entries = [{"path": "visible", "active": True, "visibleInViewport": True},
               {"path": "buffered", "active": True, "visibleInViewport": False},
               {"path": "outside", "active": False, "source": ""}]
    report = {"entries": entries}
    decoded = decode_snapshot(json.dumps({"count": 3, "thumbnails": report}))
    rows = [
        ("active-range", [tile["path"] for tile in thumbnail_tiles(report)] == ["visible", "buffered"]),
        ("no-mutation", report == {"entries": entries} and "tiles" not in report),
        ("same-records", thumbnail_tiles(report)[0] is entries[0]),
        ("decoded-entries", decoded["thumbnails"]["entries"] == entries),
        ("decoded-tiles", decoded["thumbnails"]["tiles"] == entries[:2]),
        ("decoded-unrelated", decoded["count"] == 3),
        ("empty-window", decode_snapshot('{"thumbnails":{}}')["thumbnails"]["tiles"] == []),
        ("no-window-field", decode_snapshot('{"ready":false}') == {"ready": False}),
    ]
    return [{"case": "snapshot." + name, "pass": passed} for name, passed in rows]


if __name__ == "__main__":
    result = cases()
    print(json.dumps(result))
    sys.exit(0 if all(row["pass"] for row in result) else 1)
