#!/usr/bin/env python3
"""Read a one-shot EDS snapshot or subscribe to calendar changes."""

import argparse
import json
import sys

from calendar_rows import ECal, EDataServer, calendar_record, enabled_sources, range_query, rows_for


def read_snapshot(start, end):
    registry = EDataServer.SourceRegistry.new_sync(None)
    query = range_query(start, end)
    events = []
    for source in enabled_sources(registry):
        client = ECal.Client.connect_sync(source, ECal.ClientSourceType.EVENTS, 5, None)
        ok, components = client.get_object_list_sync(query, None)
        if not ok:
            raise RuntimeError("Calendar query failed")
        events.extend(rows_for(client, components, calendar_record(source), start, end))
    return sorted(events, key=lambda event: event["start"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("range", metavar="UNIX_SECONDS", type=int, nargs="*")
    args = parser.parse_args()
    if args.watch and not args.range:
        from calendar_watch import watch
        return watch(sys.stdin.fileno())
    if len(args.range) != 2 or args.watch:
        parser.error("provide START END or --watch")
    print(json.dumps(read_snapshot(*args.range)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
