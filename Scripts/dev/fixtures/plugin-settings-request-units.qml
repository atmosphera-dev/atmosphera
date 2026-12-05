import QtQuick
import Quickshell
import "../../../Services/Plugins/PluginViewLayout.js" as Layout

ShellRoot {
  id: root
  property int failed: 0
  property var calls: []
  property var panel: null
  property bool current: true
  property bool ready: true
  property bool accepted: true
  property var owner: ({
                         _feedbackCurrent: () => root.current,
                         settingsContext: {
                           current: () => root.ready
                         },
                         manifest: {
                           entryPoints: {
                             settings: "Settings.qml"
                           }
                         }
                       })

  function findPanel(requester) {
    calls.push(requester === owner ? "lookup-own" : "lookup-foreign");
    return panel;
  }

  function openOnCurrentScreen(requester) {
    calls.push(requester === owner ? "open-current" : "open-foreign");
    return accepted;
  }

  function check(name, options, result, expected) {
    calls = [];
    const actual = Layout.openSettingsWithoutItem(owner, options, findPanel, openOnCurrentScreen);
    const passed = actual === result && JSON.stringify(calls) === JSON.stringify(expected);
    console.log("SETTINGS_REQUEST_UNIT|" + JSON.stringify({
                                                            name,
                                                            passed,
                                                            actual,
                                                            calls
                                                          }));
    if (!passed)
      failed++;
  }

  Component.onCompleted: Qt.callLater(function run() {
    if (typeof Layout.openSettingsWithoutItem !== "function") {
      console.error("SETTINGS_REQUEST_MISSING|no itemless route");
      Qt.exit(1);
      return;
    }
    const request = {
      closeSource: true
    };
    check("missing options", null, false, []);
    check("explicit opt-out", {
            closeSource: false
          }, false, []);
    check("closed panel", request, true, ["lookup-own", "open-current"]);
    accepted = false;
    check("current screen refused", request, false, ["lookup-own", "open-current"]);
    panel = {
      view: {},
      openSettings: (view, options) => {
        calls.push(view === panel.view && options === request ? "open-source" : "wrong-source");
        return accepted;
      }
    };
    check("refused panel route never falls back", request, false, ["lookup-own", "open-source"]);
    accepted = true;
    check("open own panel uses the existing source route", request, true, ["lookup-own", "open-source"]);
    current = false;
    check("retired revision", request, false, []);
    current = true;
    ready = false;
    check("settings session not current", request, false, []);
    ready = true;
    owner.manifest.entryPoints = {};
    check("no settings entry point", request, false, []);
    Qt.exit(failed ? 1 : 0);
  })
}
