import QtQuick
import Quickshell
import Quickshell.Io
import "Helpers/PortalPaths.js" as PortalPaths
import qs.Commons
import qs.Modules.FileChooser
import qs.Portals
import qs.Services.Files

// Real chooser services and window, driven one expression at a time by
// filechooser-reliability-regression.py. No product behavior is replaced here.
ShellRoot {
  id: root
  property var request: null
  property var replies: []
  readonly property var window: presentation.item
  property int probes: 0
  property var statuses: []
  property var published: []

  function open(method, options, appId) {
    close();
    replies = [];
    var bytes = {};
    for (var key of ["current_folder", "current_file"])
      if (options[key] !== undefined)
        bytes[key] = PortalPaths.encodeBytePath(options[key]).bytes;
    request = requests.createObject(root, {
                                      method: method,
                                      options: Object.assign({}, options, bytes),
                                      appId: appId || "dev.reliability"
                                    });
    request.finished.connect((response, results) => {
      root.replies = root.replies.concat([[response, results]]);
    });
  }
  // One backend call, with the held D-Bus reply replaced by a record of it.
  property var portalReplies: []
  function call(handle, method, folder, name) {
    FileChooserPortal.beginRequest(handle, "dev.reliability", "", "Reliability", {
                                     current_folder: PortalPaths.encodeBytePath(folder).bytes,
                                     current_name: name
                                   }, method, {
                                     callerService: () => ":1.424242",
                                     send: reply => root.portalReplies.push([handle, reply[0]]),
                                     sendError: (error, message) => root.portalReplies.push([handle, error])
                                   });
  }
  function close() {
    presentation.active = false;
    if (request)
      request.destroy();
    request = null;
  }
  function show() {
    presentation.active = true;
  }
  function names(browser) {
    return Array.from({
                        length: browser.count
                      }, (_, index) => browser.entry(index)).filter(entry => entry).map(entry => entry.name);
  }
  function find(object, accepts) {
    for (var child of Array.from(object.children || [])) {
      if (accepts(child))
        return child;
      var found = find(child, accepts);
      if (found)
        return found;
    }
    return null;
  }
  function uri(path) {
    return PortalPaths.pathToUri(path).uri;
  }
  // Records every status a browser publishes, so a passing state is not
  // mistaken for one that was never entered.
  function watch(browser) {
    statuses = [];
    browser.statusChanged.connect(() => root.statuses.push(browser.status));
  }

  // Accepted requests landing a moment apart overlap each other's writes
  // without any knowledge of how those writes are carried out. Qt never fires
  // a repeating timer whose interval is 0.
  property var _burst: []
  readonly property int pendingBurst: _burst.length
  function rememberEach(entries) {
    _burst = entries;
  }
  Timer {
    interval: 1
    repeat: true
    running: root._burst.length > 0
    onTriggered: {
      var next = root._burst[0];
      root._burst = root._burst.slice(1);
      FileChooserMemory.remember(next[0], next[1], next[2]);
    }
  }

  Component {
    id: requests
    FileRequest {}
  }
  Loader {
    id: presentation
    active: false
    sourceComponent: FileChooserWindow {
      request: root.request
    }
  }
  Process {
    id: probe
    command: ["true"]
    onExited: root.probes++
  }
  // A process that starts and ends after another one has gone is reported
  // after it: once this is seen, the earlier completion was delivered.
  function startProbe() {
    probe.running = true;
  }

  IpcHandler {
    target: "reliability"
    function run(code: string): string {
      try {
        var value = eval(code);
        return JSON.stringify({
                                value: value === undefined ? null : value
                              });
      } catch (error) {
        return JSON.stringify({
                                error: String(error)
                              });
      }
    }
  }
}
