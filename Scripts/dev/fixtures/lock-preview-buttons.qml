import QtQuick
import QtQuick.Window
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.LockScreen
import qs.Scripts.dev.fixtures
import qs.Services.Theming

// The session buttons of both bundled lock screens, in an ordinary window: with
// the preview's context, and with one that looks like the locker's. The programs
// they would run are recorders.
ShellRoot {
  id: root

  property Item view: null

  LockPreviewContext {
    id: previewContext
  }
  QtObject {
    id: lockerContext
    property string passwordText: ""
    readonly property bool passwordEditable: true
    readonly property bool unlockInProgress: false
    readonly property bool showFailure: false
    readonly property bool showInfo: false
    readonly property string errorMessage: ""
    readonly property string infoMessage: ""
    signal unlocked
    signal failed
    function tryUnlock() {
    }
  }

  NativePluginTheme {
    id: pluginTheme
  }
  Component {
    id: builtIn
    BuiltInLockScreen {}
  }
  Component {
    id: passwordEditor
    LockPasswordInput {
      ownsInput: false
    }
  }

  function closesPreview(context: var, key: int, modifiers: int): bool {
    const input = passwordEditor.createObject(window.contentItem, {
                                                lockContext: context
                                              });
    const answer = input.closesPreview({
                                         key: key,
                                         modifiers: modifiers
                                       });
    input.destroy();
    return answer;
  }

  FileView {
    id: calls
    path: Quickshell.env("LOCK_PREVIEW_CALLS")
    watchChanges: true
    onFileChanged: reload()
  }

  // The lock owner asks its adapter about the session at startup. That is no button.
  function ran(): var {
    return calls.text().split("\n").filter(line => line !== "" && !line.startsWith("locker "));
  }

  function show(name: string, context: var): void {
    view?.destroy();
    const properties = {
      lockContext: context,
      screen: Quickshell.screens[0],
      lockScreenApi: {
        showHibernate: true
      }
    };
    if (name === "built-in") {
      properties.passwordInput = password;
      view = builtIn.createObject(window.contentItem, properties);
    } else {
      properties.pluginApi = {
        theme: pluginTheme.theme
      };
      const component = Qt.createComponent(Quickshell.shellDir + "/builtin/plugins/demo-custom-lockscreen/LockScreenView.qml");
      if (component.status !== Component.Ready)
        throw new Error(component.errorString());
      view = component.createObject(window.contentItem, properties);
    }
    view.anchors.fill = window.contentItem;
  }

  function collect(item: var, matches: var): var {
    let found = [];
    for (const child of item.children) {
      if (child.visible && matches(child))
        found.push(child);
      found = found.concat(collect(child, matches));
    }
    return found;
  }

  // In the order they are shown: the built-in one starts with logout, the demo with suspend.
  function buttons(): var {
    const demo = collect(view, item => item.baseSize !== undefined && item.parent.hoverLabel !== undefined);
    return demo.length > 0 ? demo : collect(view, item => item.clicked !== undefined && item.buttonRadius !== undefined);
  }

  function pressAll(name: string, expected: int): void {
    show(name, previewContext);
    const found = buttons();
    if (found.length !== expected)
      throw new Error(`${found.length} session buttons, expected ${expected}`);
    for (const button of found)
      button.clicked();
  }

  Loader {
    active: Settings.isLoaded && I18n.isLoaded
    sourceComponent: QtObject {
      Component.onCompleted: steps.start(root.cases)
    }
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

  FixtureSteps {
    id: steps
  }

  readonly property var cases: [
    {
      name: "only a plain Escape in the preview is left to its shortcut",
      until: () => [root.closesPreview(previewContext, Qt.Key_Escape, Qt.NoModifier), root.closesPreview(previewContext, Qt.Key_Escape, Qt.ShiftModifier), root.closesPreview(previewContext, Qt.Key_Return, Qt.NoModifier), root.closesPreview(lockerContext, Qt.Key_Escape, Qt.NoModifier)].join() === "true,false,false,false"
},
{
  name: "the built-in lock screen's buttons do nothing in the preview",
  settle: 10,
  act: () => root.pressAll("built-in", 5),
  until: () => root.ran().length === 0,
  detail: () => root.ran()
},
{
  name: "the demo's buttons do nothing in the preview",
  settle: 10,
  act: () => root.pressAll("demo", 4),
  until: () => root.ran().length === 0,
  detail: () => root.ran()
},
{
  name: "a countdown in the preview starts",
  act: () => {
    Settings.data.general.lockScreenCountdownDuration = 1000;
    Settings.data.general.enableLockScreenCountdown = true;
    root.show("built-in", previewContext);
    root.buttons()[1].clicked();
  },
  until: () => root.view.countdownActive,
  detail: () => root.ran()
},
{
  name: "it ends without suspending",
  until: () => !root.view.countdownActive && root.ran().length === 0,
  detail: () => root.ran()
},
{
  name: "the built-in lock screen still suspends in the locker",
  act: () => {
    Settings.data.general.enableLockScreenCountdown = false;
    root.show("built-in", lockerContext);
    root.buttons()[1].clicked();
  },
  until: () => root.ran().join() === "systemctl suspend",
  detail: () => root.ran()
},
{
  name: "the demo still suspends in the locker",
  act: () => {
    root.show("demo", lockerContext);
    root.buttons()[0].clicked();
  },
  until: () => root.ran().join() === "systemctl suspend,systemctl suspend",
  detail: () => root.ran()
}
]
}
