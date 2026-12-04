pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Services.Pam
import Quickshell.Wayland
import "../../Services/Plugins/PluginContract.js" as PluginContract
import qs.Commons
import qs.Services.Compositor
import qs.Services.Hardware
import qs.Services.Keyboard
import qs.Services.Locker
import qs.Services.Media
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

Loader {
  id: root
  active: false

  // Track if the visualizer should be shown (lockscreen active + media playing + non-compact mode)
  readonly property bool needsSpectrum: root.active && !Settings.data.general.compactLockScreen && Settings.data.audio.visualizerType !== "" && Settings.data.audio.visualizerType !== "none"

  onActiveChanged: {
    // This loader is presentation-only. Legacy callers setting active to lock
    // are forwarded to the owner and never acquire an in-shell session lock.
    if (root.active && !root.previewMode) {
      LockOwnerService.requestLock("panel", false);
      root.active = false;
      return;
    }
    // Suppress fcitx5 IME composition while locked — prevents CJK IME
    // leaks (JP mozc unmasked) and lock-client crashes on focus handoff
    // (noctalia#2212). Restore previous IM state on unlock.
    if (root.active) {
      InputMethodService.enterSecureMode();
    } else {
      InputMethodService.exitSecureMode();
    }

    if (!root.active) {
      root.previewMode = false;
    }

    if (root.active && root.needsSpectrum) {
      SpectrumService.registerComponent("lockscreen");
    } else {
      SpectrumService.unregisterComponent("lockscreen");
    }

    if (root.active) {
      LockKeysService.registerComponent("lockscreen");
    } else {
      LockKeysService.unregisterComponent("lockscreen");
    }
  }

  onNeedsSpectrumChanged: {
    if (root.needsSpectrum) {
      SpectrumService.registerComponent("lockscreen");
    } else {
      SpectrumService.unregisterComponent("lockscreen");
    }
  }

  Component.onCompleted: {
    PanelService.lockScreen = this;
    Qt.callLater(function () {
      var builtInComp = Qt.createComponent("BuiltInLockScreen.qml");
      if (builtInComp.status === Component.Ready) {
        LockScreenRegistry.register("default", builtInComp, "Built-in");
      }
    });
  }

  Component.onDestruction: {
    InputMethodService.exitSecureMode();
    SpectrumService.unregisterComponent("lockscreen");
    LockKeysService.unregisterComponent("lockscreen");
  }

  property bool previewMode: false

  function showPreview() {
    if (LockOwnerService.state !== "unlocked")
      return;
    previewMode = true;
    active = true;
  }

  function _previewSelection() {
    const id = Settings.data.general.lockScreenPlugin || "default";
    if (id === "external")
      return null;
    const builtin = LockScreenRegistry.plugins["default"];
    const selected = LockScreenRegistry.plugins[id];
    const record = id !== "default" ? Service.loadedPlugins[id] : null;
    if (selected && selected !== builtin && selected.status === Component.Ready && record?.lockScreen === selected && Service.canPresentPlugin(id) && PluginContract.acceptsApi("lockScreen", record.api))
      return {
        component: selected,
        api: record.api
      };
    return builtin?.status === Component.Ready ? {
                                                   component: builtin,
                                                   api: null
                                                 } : null;
  }

  Timer {
    id: unloadAfterUnlockTimer
    interval: 250
    repeat: false
    onTriggered: root.active = false
  }

  function scheduleUnloadAfterUnlock() {
    unloadAfterUnlockTimer.start();
  }

  sourceComponent: Component {
    Item {
      id: lockContainer

      LockContext {
        id: previewAuth
        onUnlocked: {
          root.scheduleUnloadAfterUnlock();
          previewAuth.passwordText = "";
        }
        onFailed: {
          previewAuth.passwordText = "";
        }
      }
      readonly property LockContext authContext: previewAuth

      // Whether any monitor from the user's lockScreenMonitors list is currently connected.
      readonly property bool anyConfiguredMonitorConnected: {
        const configured = Settings.data.general.lockScreenMonitors;
        if (!configured || configured.length === 0)
          return false;
        return (Quickshell.screens || []).some(s => configured.includes(s.name));
      }

      Variants {
        model: Quickshell.screens
        delegate: PanelWindow {
          id: lockSurface
          required property var modelData
          screen: modelData
          anchors {
            top: true
            bottom: true
            left: true
            right: true
          }
          WlrLayershell.layer: WlrLayer.Overlay
          WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive

          NScopedShortcut {
            scope: lockSurface.contentItem
            sequence: "Escape"
            enabled: root.active && root.previewMode
            onActivated: root.active = false
          }

          Loader {
            id: uiLoader
            anchors.fill: parent
            active: true
            sourceComponent: (!lockContainer.anyConfiguredMonitorConnected || Settings.data.general.lockScreenMonitors.includes(lockSurface.screen?.name)) ? pluginLockScreenComponent : blackScreenComponent
          }

          Component {
            id: pluginLockScreenComponent

            Item {
              id: pluginWrapper
              anchors.fill: parent
              property Item view: null
              property bool builtin: false

              Component.onCompleted: {
                const selected = root._previewSelection();
                if (selected) {
                  var lockScreenApi = {
                    compactMode: Settings.data.general.compactLockScreen,
                    animationsEnabled: Settings.data.general.lockScreenAnimations,
                    clockStyle: Settings.data.general.clockStyle,
                    clockFormat: Settings.data.general.clockFormat,
                    passwordChars: Settings.data.general.passwordChars,
                    showSessionButtons: Settings.data.general.showSessionButtonsOnLockScreen,
                    showHibernate: Settings.data.general.showHibernateOnLockScreen,
                    showMediaControls: Settings.data.general.enableLockScreenMediaControls,
                    showCountdown: Settings.data.general.enableLockScreenCountdown,
                    countdownDuration: Settings.data.general.lockScreenCountdownDuration,
                    lockBlur: Settings.data.general.lockScreenBlur,
                    lockTint: Settings.data.general.lockScreenTint
                  };
                  const context = {
                    lockContext: lockContainer.authContext,
                    screen: lockSurface.screen,
                    lockScreenApi: lockScreenApi
                  };
                  builtin = !selected.api;
                  const props = builtin ? context : PluginContract.initialProperties("lockScreen", selected.api, context, PluginContract.contextNames("lockScreen"));
                  if (builtin)
                    props.passwordInput = previewInput;
                  var inst = selected.component.createObject(pluginWrapper, props) as Item;
                  if (inst) {
                    inst.screen = Qt.binding(function () {
                      return lockSurface.screen;
                    });
                    inst.anchors.fill = pluginWrapper;
                    view = inst;
                  }
                }
              }
            }
          }

          LockPasswordInput {
            id: previewInput
            lockContext: lockContainer.authContext
            ownsInput: (!uiLoader.item?.view || uiLoader.item.builtin) && !lockContainer.authContext.unlockInProgress
            countdownActive: uiLoader.item?.view?.countdownActive ?? false
            onCancelCountdown: uiLoader.item?.view?.cancelCountdown()
          }

          Component {
            id: blackScreenComponent

            // Black surface for disabled monitors — still captures keyboard for password entry
            Rectangle {
              anchors.fill: parent
              color: "black"
            }
          }
        }
      }

      Timer {
        id: previewTimer
        interval: 30000
        running: root.active && root.previewMode
        onTriggered: {
          root.active = false;
        }
      }
    }
  }
}
