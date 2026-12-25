// One deferred backend call, FileRequest and window per portal handle.
pragma Singleton
import DBus 1.0
import DBus 1.0 as DBusQML
import QtQuick
import Quickshell
import "FileChooserPresentation.js" as Presentation
import qs.Commons
import qs.Modules.FileChooser
import qs.Services.Compositor
import qs.Services.Files

Singleton {
  id: root
  property var activeRequests: ({})

  function init() {
    Logger.i("FileChooserPortal", "Interface exported");
  }

  DBusAdaptor {
    id: adaptor
    path: "/org/freedesktop/portal/desktop"
    captureSubtree: true
    iface: "org.freedesktop.impl.portal.FileChooser"
    connection: SessionBus

    function openFile(handle, appId, parentWindow, title, options) {
      root.beginRequest(handle, appId, parentWindow, title, options, "open", adaptor.holdReply());
    }
    function saveFile(handle, appId, parentWindow, title, options) {
      root.beginRequest(handle, appId, parentWindow, title, options, "save", adaptor.holdReply());
    }
    function saveFiles(handle, appId, parentWindow, title, options) {
      root.beginRequest(handle, appId, parentWindow, title, options, "saveFiles", adaptor.holdReply());
    }
  }

  function beginRequest(handle, appId, parentWindow, title, options, method, reply) {
    if (activeRequests[handle]) {
      reply.sendError("org.freedesktop.portal.Error.InvalidArgument", "Request handle already exists");
      return;
    }
    var screen = outputFor(null, []);
    // Parent identifiers and modal are accepted. The overlay is focused, stays
    // above the app and is centred on its focused output (best effort).
    var entry = requestFactory.createObject(root, {
                                              handle: handle,
                                              appId: appId,
                                              parentWindow: parentWindow,
                                              method: method,
                                              options: Object.assign({}, options || {}, {
                                                                       title: title
                                                                     }),
                                              reply: reply,
                                              caller: reply.callerService(),
                                              output: screen
                                            });
    if (!entry) {
      reply.send([2,
                  {}
                 ]);
      return;
    }
    activeRequests = Object.assign({}, activeRequests, {
                                     [handle]: entry
                                   });
    if (!screen)
      entry.request.fail("No output available");
  }

  function outputFor(current, lost) {
    return Presentation.outputFor(Array.from(Quickshell.screens), current, CompositorService.getFocusedScreen(), lost);
  }

  // Handles can be used again. Only the entry that is registered now replies.
  function finish(entry, response, results) {
    if (activeRequests[entry.handle] !== entry || entry.replied)
      return;
    entry.replied = true;
    var payload = {};
    if (response === 0) {
      payload.uris = new DBusQML.variant(results.uris, "as");
      payload.writable = new DBusQML.variant(results.writable, "b");
      payload.choices = new DBusQML.variant(results.choices, "a(ss)");
      if (results.current_filter)
        payload.current_filter = new DBusQML.variant(results.current_filter, "(sa(us))");
    }
    entry.reply.send([response, payload]);
    var remaining = Object.assign({}, activeRequests);
    delete remaining[entry.handle];
    activeRequests = remaining;
    // destroy() is deferred: FileRequest finishes its success/memory transition
    // before its owner and the per-handle adaptor disappear.
    entry.destroy();
  }

  function cancelAll() {
    for (var handle of Object.keys(activeRequests))
      activeRequests[handle].request.cancel();
  }

  Component {
    id: requestFactory
    Scope {
      id: entry
      required property string handle
      required property string appId
      required property string parentWindow
      required property string method
      required property var options
      required property var reply
      required property string caller
      required property var output
      property bool replied: false
      property var lostOutputs: []
      property bool windowLost: false
      readonly property FileRequest request: fileRequest

      // Name, folder, selection and choices live in the request, so a new
      // window on another output continues where the old one stopped.
      function present() {
        if (replied)
          return;
        var next = root.outputFor(output, lostOutputs);
        if (next === output && !windowLost)
          return;
        windowLost = false;
        output = null;
        if (next)
          output = next;
        else
          fileRequest.cancel();
      }
      // The compositor closes the window before or after it removes the output.
      // Decide once both could have been reported.
      function presentationLost(window) {
        if (window !== presentation.item || windowLost)
          return;
        windowLost = true;
        lostOutputs = lostOutputs.concat([output]);
        Qt.callLater(entry.present);
      }

      FileRequest {
        id: fileRequest
        method: entry.method
        appId: entry.appId
        options: entry.options
        onFinished: (response, results) => root.finish(entry, response, results)
      }
      DBusAdaptor {
        path: entry.handle
        iface: "org.freedesktop.impl.portal.Request"
        connection: SessionBus
        allowedSender: entry.caller
        function close() {
          fileRequest.cancel();
        }
      }
      DBusServiceWatcher {
        connection: SessionBus
        service: entry.caller
        onOwnerChanged: (oldOwner, newOwner) => {
          if (oldOwner && oldOwner !== newOwner)
            fileRequest.cancel();
        }
      }
      Connections {
        target: Quickshell
        function onScreensChanged() {
          entry.present();
        }
      }
      Loader {
        id: presentation
        active: entry.output !== null
        sourceComponent: FileChooserWindow {
          id: window
          request: fileRequest
          screen: entry.output
          onClosed: entry.presentationLost(window)
          onResourcesLost: entry.presentationLost(window)
        }
      }
      Component.onDestruction: fileRequest.cancel()
    }
  }
}
