import DBus 1.0
import QtQuick
import Quickshell

// One retained D-Bus interface: its properties as facts, its signals as events.
// Explicit watchers attach before the one seed. Automatic proxy subscriptions
// and cache reads are disabled: exactly one layer owns invalidations/revisions.
// `owner` is a unique bus name, so a record never outlives the peer it describes.
Scope {
  id: record
  required property string owner
  required property string path
  required property string iface
  // Names the peer in the errors that callers show.
  property string label: iface
  property var fields: []
  property var signatures: ({})
  // Turns one property's wire value into the fact that is kept.
  property var normalize: (name, value) => value
  property bool autoSeed: true
  property bool live: true
  property bool ready: false
  property string errorText: ""
  property var facts: ({})
  property int revision: 0
  property bool reading: false
  property bool dirtyAgain: false
  property alias readRetry: readRetry
  property var _versions: ({})
  property var _memberships: ({})
  property var _pending: ({})
  property var _invalidAgain: ({})
  signal eventReceived(string member, var args)
  signal failed(string message)
  signal seeded

  // Only failed reads arm this one-shot. Healthy retained records stay idle;
  // the record's owner lifetime also owns every recovery attempt.
  DBusReadRetry {
    id: readRetry
    live: record.live
    onRetryRequested: record.reconcile()
  }

  DBus {
    id: endpoint
    service: record.owner
    path: record.path
    iface: record.iface
    connection: SystemBus
    propertiesEnabled: false
    signalsEnabled: false
    callTimeout: 10000
    _signatures: record.signatures
  }
  DBusSignalWatcher {
    connection: SystemBus
    service: record.owner
    path: record.path
    iface: record.iface
    enabled: record.live
    onReceived: function (member, args) {
      if (record && record.live)
        record.eventReceived(member, args);
    }
  }
  DBusSignalWatcher {
    connection: SystemBus
    service: record.owner
    path: record.path
    iface: "org.freedesktop.DBus.Properties"
    member: "PropertiesChanged"
    enabled: record.live
    onReceived: function (member, args) {
      if (!record || !record.live || args[0] !== record.iface)
        return;
      record.apply(args[1] || {});
      for (var name of args[2] || [])
        if (record.fields.indexOf(name) !== -1)
          record.invalidate(name);
    }
  }
  Component.onCompleted: Qt.callLater(function () {
    if (record && record.live && record.autoSeed)
      record.reconcile();
  })

  function _error(message) {
    errorText = message;
    failed(message);
  }
  function apply(changed) {
    if (!live)
      return;
    var next = Object.assign({}, facts), touched = false;
    for (var name of fields) {
      if (changed[name] === undefined)
        continue;
      _versions[name] = ++revision;
      next[name] = normalize(name, changed[name]);
      touched = true;
    }
    if (touched)
      facts = next;
  }
  function membership(name, memberPath, present) {
    if (!live)
      return;
    memberPath = String(memberPath);
    revision++;
    if (reading) {
      if (!_memberships[name])
        _memberships[name] = {};
      _memberships[name][memberPath] = {
        present: present,
        revision: revision
      };
    }
    var paths = (facts[name] || []).filter(p => p !== memberPath);
    if (present)
      paths.push(memberPath);
    var next = Object.assign({}, facts);
    next[name] = paths;
    facts = next;
  }
  function reconcile() {
    if (!live)
      return;
    if (reading) {
      dirtyAgain = true;
      return;
    }
    readRetry.cancelPending();
    reading = true;
    var started = revision;
    // One GetAll, with explicit signature, independent of introspection. No
    // new proxy is created and no dbusqml cache can race this record's state.
    var reply = SystemBus.asyncCall({
                                      service: owner,
                                      path: path,
                                      iface: "org.freedesktop.DBus.Properties",
                                      member: "GetAll",
                                      arguments: [iface],
                                      signature: "s",
                                      timeout: 10000
                                    });
    reply.finished.connect(function () {
      if (!record || !record.live)
        return;
      record.reading = false;
      if (reply.isError) {
        var retained = Object.assign({}, record.facts);
        for (var field of record.fields)
          if ((record._versions[field] || 0) <= started)
            delete retained[field];
        record.facts = retained;
        record.ready = false;
        record._error(reply.error.message);
        readRetry.schedule();
      } else {
        var next = Object.assign({}, record.facts), values = reply.value || {};
        for (var name of record.fields) {
          if ((record._versions[name] || 0) > started)
            continue;
          if (values[name] === undefined) {
            delete next[name];
            continue;
          }
          var value = record.normalize(name, values[name]), events = record._memberships[name];
          if (events) {
            value = Array.from(value || []);
            for (var memberPath in events)
              if (events[memberPath].revision > started) {
                value = value.filter(p => p !== memberPath);
                if (events[memberPath].present)
                  value.push(memberPath);
              }
          }
          next[name] = value;
        }
        record.facts = next;
        record.ready = true;
        record.errorText = "";
        readRetry.resetBackoff();
      }
      // Membership events only protect an in-flight read. Do not accumulate
      // a history of every removed AP/device across a long-running session.
      record._memberships = ({});
      record.seeded();
      if (record.dirtyAgain) {
        record.dirtyAgain = false;
        record.reconcile();
      }
    });
  }
  function invalidate(name) {
    _versions[name] = ++revision;
    var next = Object.assign({}, facts);
    delete next[name];
    facts = next;
    if (_pending[name]) {
      _invalidAgain[name] = true;
      return;
    }
    _readProperty(name);
  }
  function _readProperty(name) {
    if (!live)
      return;
    _pending[name] = true;
    var started = _versions[name];
    var reply = endpoint.getProperty(name);
    reply.finished.connect(function () {
      if (!record || !record.live)
        return;
      delete record._pending[name];
      if (record._versions[name] === started) {
        if (reply.isError) {
          record._error(reply.error.message);
          readRetry.schedule();
        } else {
          var next = Object.assign({}, record.facts);
          next[name] = record.normalize(name, reply.value);
          record.facts = next;
        }
      }
      if (record._invalidAgain[name]) {
        delete record._invalidAgain[name];
        record._readProperty(name);
      }
    });
  }
  function invoke(member, args, done) {
    if (!live) {
      done({
             ok: false,
             error: record.label + " owner unavailable"
           });
      return;
    }
    var reply = endpoint.call(member, args);
    if (!reply) {
      done({
             ok: false,
             error: record.label + " request unavailable"
           });
      return;
    }
    reply.finished.connect(function () {
      if (!record || !record.live)
        return;
      done(reply.isError ? {
                             ok: false,
                             error: reply.error.message,
                             errorName: reply.error.name
                           } : {
             ok: true,
             value: reply.value,
             values: reply.values
           });
    });
  }
  function retire() {
    live = false;
    facts = ({});
    ready = false;
  }
}
