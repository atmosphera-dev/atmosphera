"""Publish complete snapshots for the currently subscribed EDS range."""

import json
import os
import sys

from calendar_rows import ECal, EDataServer, calendar_record, enabled_sources, range_query, rows_for
from gi.repository import Gio, GLib, GObject


class RangeSubscription:
    def __init__(self, owner, request, sources):
        self.owner = owner
        self.request_id, self.start, self.end = request
        self.query = range_query(self.start, self.end)
        self.cancellable = Gio.Cancellable()
        self.calendars = [calendar_record(source) for source in sources]
        self.clients = {}
        self.views = []
        self.waiting = len(sources)
        self.remaining = 0
        self.refresh_id = 0
        self.dirty = False
        self.events = []
        for source, calendar in zip(sources, self.calendars):
            ECal.Client.connect(source, ECal.ClientSourceType.EVENTS, 5,
                                self.cancellable, self.client_ready, calendar)
        self.invalidate()

    def client_ready(self, _source, result, calendar):
        if self.cancellable.is_cancelled():
            return
        try:
            client = ECal.Client.connect_finish(result)
            # ECal.Client.connect is the async constructor, shadowing GObject.connect.
            GObject.Object.connect(client, "backend-died", self.backend_died)
            self.clients[calendar["uid"]] = client
            client.get_view(self.query, self.cancellable, self.view_ready, None)
        except (GLib.Error, RuntimeError) as error:
            self.owner.fail(error)

    def view_ready(self, client, result, _data):
        if self.cancellable.is_cancelled():
            return
        try:
            ok, view = client.get_view_finish(result)
            if not ok:
                raise RuntimeError("Could not subscribe to calendar changes")
            for signal in ("objects-added", "objects-modified", "objects-removed"):
                view.connect(signal, self.invalidate)
            view.connect("complete", self.view_complete)
            self.views.append(view)
            view.start()
        except (GLib.Error, RuntimeError) as error:
            self.owner.fail(error)

    def backend_died(self, _client):
        if not self.cancellable.is_cancelled():
            self.owner.fail("Calendar backend disconnected")

    def view_complete(self, view, error):
        if self.cancellable.is_cancelled():
            return
        view.disconnect_by_func(self.view_complete)
        if error:
            self.owner.fail(error)
            return
        self.waiting -= 1
        self.invalidate()

    def invalidate(self, *_args):
        if self.cancellable.is_cancelled():
            return
        self.dirty = True
        if not (self.waiting or self.remaining or self.refresh_id):
            self.refresh_id = GLib.timeout_add(150, self.refresh)

    def refresh(self):
        self.refresh_id = 0
        self.dirty = False
        self.events = []
        self.remaining = len(self.clients)
        for calendar in self.calendars:
            self.clients[calendar["uid"]].get_object_list(self.query, self.cancellable,
                                                           self.snapshot_ready, calendar)
        if not self.remaining:
            self.publish()
        return GLib.SOURCE_REMOVE

    def snapshot_ready(self, client, result, calendar):
        if self.cancellable.is_cancelled():
            return
        try:
            # The async finish API returns false for an empty GSList.
            # D-Bus and query errors arrive as GLib.Error, independently.
            _, components = client.get_object_list_finish(result)
            self.events.extend(rows_for(client, components, calendar,
                                        self.start, self.end, self.cancellable))
        except (GLib.Error, RuntimeError, ValueError) as error:
            self.owner.fail(error)
            return
        self.remaining -= 1
        if not self.remaining:
            self.publish()
            if self.dirty:
                self.invalidate()

    def publish(self):
        if self.owner.registry_refresh_id:
            return  # A new roster is already scheduled.
        print(json.dumps({"id": self.request_id, "calendars": self.calendars,
                          "events": sorted(self.events, key=lambda event: event["start"])}), flush=True)

    def close(self):
        self.cancellable.cancel()
        if self.refresh_id:
            GLib.source_remove(self.refresh_id)
        for view in self.views:
            try:
                view.stop()
            except GLib.Error:
                pass  # The backend may already have vanished.


class CalendarWatch:
    def __init__(self, fd):
        self.loop = GLib.MainLoop()
        self.fd = fd
        self.registry = None
        self.cancellable = Gio.Cancellable()
        self.buffer = b""
        self.request = None
        self.subscription = None
        self.registry_refresh_id = 0
        self.failed = False

    def run(self):
        EDataServer.SourceRegistry.new(self.cancellable, self.registry_ready, None)
        watch_id = GLib.io_add_watch(self.fd, GLib.PRIORITY_DEFAULT,
                                     GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.read)
        try:
            self.loop.run()
        finally:
            if self.loop.get_context().find_source_by_id(watch_id):
                GLib.source_remove(watch_id)
            if self.registry_refresh_id:
                GLib.source_remove(self.registry_refresh_id)
            if self.subscription:
                self.subscription.close()
            self.cancellable.cancel()
        return int(self.failed)

    def registry_ready(self, _source, result, _data):
        try:
            self.registry = EDataServer.SourceRegistry.new_finish(result)
            for action in ("added", "removed", "enabled", "disabled", "changed"):
                self.registry.connect("source-" + action, self.registry_changed)
            self.subscribe()
        except GLib.Error as error:
            self.fail(error)

    def registry_changed(self, _registry, source):
        relevant = (source.has_extension(EDataServer.SOURCE_EXTENSION_CALENDAR)
                    or source.has_extension(EDataServer.SOURCE_EXTENSION_COLLECTION))
        if relevant and self.request and not self.registry_refresh_id:
            self.registry_refresh_id = GLib.timeout_add(150, self.subscribe)

    def subscribe(self):
        if self.registry_refresh_id:
            GLib.source_remove(self.registry_refresh_id)
            self.registry_refresh_id = 0
        if self.registry and self.request:
            if self.subscription:
                self.subscription.close()
            self.subscription = RangeSubscription(self, self.request, enabled_sources(self.registry))
        return GLib.SOURCE_REMOVE

    def read(self, _channel, _condition):
        chunk = os.read(self.fd, 65536)
        if not chunk:
            self.loop.quit()
            return GLib.SOURCE_REMOVE
        lines = (self.buffer + chunk).split(b"\n")
        self.buffer = lines.pop()
        try:
            for line in lines:
                self.request = parse_request(line)
            if lines:
                self.subscribe()
        except (KeyError, ValueError, OverflowError, OSError) as error:
            self.fail(error)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def fail(self, error):
        self.failed = True
        print(f"Calendar watcher: {error}", file=sys.stderr, flush=True)
        self.loop.quit()


def parse_request(line):
    message = json.loads(line)
    if not isinstance(message, dict):
        raise ValueError("Expected a calendar range object")
    request_id, start, end = (message[key] for key in ("id", "start", "end"))
    if any(type(value) is not int for value in (request_id, start, end)) or start >= end:
        raise ValueError("Expected integer id, start and end for a nonempty range")
    return request_id, start, end


def watch(fd):
    return CalendarWatch(fd).run()
