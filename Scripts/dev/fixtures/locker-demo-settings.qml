import QtQuick
import QtQuick.Window
import Quickshell

// Placed beside the installed LockSession, which is loaded unchanged. Shows the
// lock UI it selected in an ordinary window, created with the locker's own
// properties, and prints what is on it each time that changes.
ShellRoot {
  id: root
  readonly property var session: loader.item
  property Item view: null
  property string printed: ""

  Loader {
    id: loader
    source: Quickshell.shellDir + "/LockSession.qml"
  }

  // The visible buttons by the first word of what they say when pointed at.
  // Their icons say nothing here: this profile has no icon pack.
  function buttons(item) {
    let found = [];
    for (const child of item.children) {
      if (item.hoverLabel !== undefined && child.visible && child.baseSize !== undefined) {
        child.entered();
        found.push(item.hoverLabel.split(" ")[0]);
        child.exited();
      }
      found = found.concat(buttons(child));
    }
    return found;
  }

  // What a typed password looks like.
  function mask(item) {
    if (item.passwordCharacter === undefined)
      return Array.from(item.children).reduce((found, child) => found || mask(child), "");
    item.text = "ab";
    const shown = item.displayText;
    item.text = "";
    return shown;
  }

  function look() {
    if (!session?.ready)
      return;
    if (!view) {
      view = session._uiComponent.createObject(window.contentItem, session.uiProperties({
                                                                                          lockContext: session.authContext,
                                                                                          screen: Quickshell.screens[0],
                                                                                          lockScreenApi: session._buildLockScreenApi(),
                                                                                          passwordInput: password
                                                                                        }));
      view.anchors.fill = window.contentItem;
    }
    const settings = view.pluginApi?.pluginSettings;
    const now = JSON.stringify({
                                 builtin: session._defaultUi,
                                 media: settings?.showMediaControls ?? null,
                                 session: settings?.showSessionButtons ?? null,
                                 mask: session._defaultUi ? "" : mask(view),
                                 buttons: session._defaultUi ? [] : buttons(view)
                               });
    if (now === printed)
      return;
    printed = now;
    console.info("DEMO_LOCK " + now);
  }

  Window {
    id: window
    width: 1280
    height: 720
    visible: true
    TextInput {
      id: password
    }
  }
  Timer {
    interval: 50
    repeat: true
    running: true
    onTriggered: root.look()
  }
}
