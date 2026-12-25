import QtQuick
import QtQuick.Window
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.LockScreen
import qs.Modules.Panels.Settings.Tabs.LockScreen
import qs.Scripts.dev.fixtures
import qs.Services.Compositor
import qs.Services.Locker
import qs.Services.UI

// The real preview and the real settings page with its Preview button.
ShellRoot {
  id: root

  readonly property var preview: PanelService.lockScreen
  readonly property var button: find(page.item, item => item.text === "Preview" && item.clicked !== undefined)
  // The preview's lockContext is a direct child of what it loads.
  readonly property var context: find(preview?.item, item => item.passwordText !== undefined && item.tryUnlock !== undefined)

  // What the recorders wrote.
  FileView {
    id: calls
    path: Quickshell.env("LOCK_PREVIEW_CALLS")
    watchChanges: true
    onFileChanged: reload()
  }

  function lockAsked(): bool {
    return calls.text().includes("locker begin");
  }

  function find(object: var, matches: var): var {
    if (!object)
      return null;
    if (matches(object))
      return object;
    const children = object.data ?? [];
    for (let i = 0; i < children.length; ++i) {
      const found = find(children[i], matches);
      if (found)
        return found;
    }
    return null;
  }

  function state(): var {
    return {
      preview: root.preview.active,
      button: root.button?.enabled ?? null,
      owner: LockOwnerService.state,
      lockAsked: root.lockAsked(),
      context: root.context ? {
                                pam: root.context.pamConfig ?? null,
                                text: root.context.passwordText,
                                waiting: root.context.waitingForPassword,
                                busy: root.context.unlockInProgress,
                                failed: root.context.showFailure
                              } : null
    };
  }

  function press(): void {
    if (!button.enabled)
      throw new Error("the Preview button is disabled");
    button.clicked();
  }

  function unlockedPreview(): bool {
    return preview.active && preview.previewMode && !!context && LockOwnerService.state === "unlocked";
  }

  // Each output has a window with its own password input and lock screen.
  property bool sawSelection: false
  function inWindows(matches: var): var {
    const windows = find(preview.item, item => item.instances !== undefined)?.instances ?? [];
    return Array.from(windows).map(window => find(window.contentItem, matches)).filter(item => item !== null);
  }

  // Real keys from a virtual keyboard. Its first key can get lost, so that is a Shift.
  function type(keys: var): void {
    Quickshell.execDetached(["wtype", "-s", "500", "-k", "Shift_L", "-s", "200"].concat(keys));
  }

  // Nothing asked for authentication, and the context has none to offer.
  function noAuthentication(): bool {
    return context.pamConfig === undefined && !context.waitingForPassword && !context.unlockInProgress && !context.showFailure;
  }

  SettingsBootstrap {
    id: bootstrap
  }

  Loader {
    active: bootstrap.ready && Settings.isLoaded && I18n.isLoaded
    sourceComponent: LockScreen {}
  }

  Window {
    width: 840
    height: 910
    visible: true
    Loader {
      id: page
      anchors.fill: parent
      active: !!root.preview
      sourceComponent: AppearanceSubTab {}
      onLoaded: steps.start(root.cases)
    }
  }

  FixtureSteps {
    id: steps
  }

  readonly property var cases: [
    {
      name: "the button opens the preview, and the session stays unlocked",
      act: () => root.press(),
      until: () => root.unlockedPreview(),
      detail: () => root.state()
    },
    {
      name: "with automatic authentication on, the preview starts none",
      settle: 10,
      until: () => root.unlockedPreview() && root.noAuthentication(),
      detail: () => root.state()
    },
    {
      name: "submitting a password does nothing",
      settle: 10,
      act: () => {
        root.context.passwordText = "typed";
        root.context.tryUnlock();
      },
      until: () => root.unlockedPreview() && root.noAuthentication() && root.context.passwordText === "typed",
      detail: () => root.state()
    },
    {
      name: "a lock screen can close its preview",
      act: () => root.context.unlocked(),
      until: () => !root.preview.active && root.button.enabled,
      detail: () => root.state()
    },
    {
      name: "a close asked for in one preview doesn't close the next one",
      settle: 10,
      act: () => {
        root.preview.showPreview();
        root.context.unlocked();
        root.preview.active = false;
        root.preview.showPreview();
      },
      until: () => root.unlockedPreview(),
      detail: () => root.state()
    },
    {
      name: "the first Escape closes the preview while the password is selected",
      act: () => {
        const inputs = root.inWindows(item => item.selectedText !== undefined && item.lockContext !== undefined);
        if (inputs.length === 0)
          throw new Error("no password input");
        for (const input of inputs)
          input.selectedTextChanged.connect(() => root.sawSelection = root.sawSelection || input.selectedText !== "");
        root.context.passwordText = "typed";
        root.type(["-M", "ctrl", "a", "-m", "ctrl", "-s", "200", "-k", "Escape"]);
      },
      until: () => root.sawSelection && !root.preview.active,
      detail: () => [root.sawSelection, root.state()]
},
{
  name: "the first Escape closes the preview during a countdown",
  act: () => {
    root.preview.active = false;
    Settings.data.general.enableLockScreenCountdown = true;
    Settings.data.general.lockScreenCountdownDuration = 100000;
    root.preview.showPreview();
    const panels = root.inWindows(item => item.startTimer !== undefined && item.timerActive !== undefined);
    for (const panel of panels)
      panel.startTimer("logout");
    if (panels.length === 0 || !panels.every(panel => panel.timerActive))
      throw new Error("no countdown");
    root.type(["-k", "Escape"]);
  },
  until: () => !root.preview.active,
  detail: () => root.state()
},
{
  name: "an external lock command has no preview",
  act: () => {
    root.preview.active = false;
    Settings.data.general.lockScreenPlugin = "external";
  },
  until: () => root.preview.showPreview() === false && !root.preview.active && !root.button.enabled,
  detail: () => root.state()
},
{
  name: "the preview is back with the built-in lock screen",
  act: () => Settings.data.general.lockScreenPlugin = "",
  until: () => root.button.enabled,
  detail: () => root.state()
},
{
  name: "a real lock still goes to its owner, and there is no preview meanwhile",
  act: () => {
    if (root.lockAsked())
      throw new Error("something locked before this step");
    CompositorService.lock();
  },
  until: () => root.lockAsked() && LockOwnerService.state === "starting" && !root.button.enabled && root.preview.showPreview() === false && !root.preview.active,
  detail: () => root.state()
}
]
}
