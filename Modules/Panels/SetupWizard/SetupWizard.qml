pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import "../../../Helpers/WallpaperSelection.js" as WallpaperSelection
import qs.Commons
import qs.Modules.MainScreen
import qs.Services
import qs.Services.Keyboard
import qs.Services.System
import qs.Services.UI
import qs.Widgets

SmartPanel {
  id: root

  preferredWidth: Math.round(preferredWidthRatio * 2560 * Style.uiScaleRatio)
  preferredHeight: Math.round(preferredHeightRatio * 1440 * Style.uiScaleRatio)
  preferredWidthRatio: 0.4
  preferredHeightRatio: 0.6

  panelAnchorHorizontalCenter: true
  panelAnchorVerticalCenter: true

  closeWithEscape: false

  property string selectedBindingEnvironment: "none"
  property string selectedWallpaperDirectory: Settings.defaultWallpapersDirectory
  property string selectedWallpaper: ""
  // The automatic choice the wallpaper step shows. Only Finish applies it, and
  // only while no output has a wallpaper.
  property string suggestedWallpaper: ""
  property real selectedScaleRatio: 1.0
  property string selectedBarPosition: "top"
  property string _submittedId: ""
  property var _submittedWork: null
  property int _seenAttempt: 0
  readonly property string submissionContext: "setup-wizard:" + (root.screen ? root.screen.name : "default")
  readonly property var submittedStatus: BindingsService.requestStatus(root._submittedId)
  readonly property bool workOutstanding: root.submittedStatus?.outstanding ?? false
  readonly property bool failed: root.workOutstanding && BindingsService.state === "Stopped"
  // Something else has failed before it. The other choices don't wait for that.
  readonly property bool heldUp: root.failed && root.submittedStatus.status === "Waiting"
  onHeldUpChanged: {
    if (root.heldUp)
      SetupService.saveAhead(root._submittedWork, root._submittedId);
  }
  // A system service can take minutes, and the deployment waits without a limit for
  // other programs that change the session's helpers.
  property int patience: 20000
  property bool slow: false
  readonly property bool busy: root.workOutstanding && !root.failed
  onBusyChanged: {
    root.slow = false;
    if (root.busy)
      patienceTimer.restart();
    else
      patienceTimer.stop();
  }

  signal wallpaperReset

  function restoreSelection() {
    root.suggestedWallpaper = "";
    var existing = BindingsService.latestRequestForContext(root.submissionContext);
    var status = existing ? BindingsService.requestStatus(existing) : null;
    if (status?.outstanding) {
      root._submittedId = existing;
      root._submittedWork = status.work;
      root.selectedBindingEnvironment = status.environment;
      root.selectedWallpaperDirectory = status.work.wallpaperDirectory;
      root.selectedWallpaper = status.work.automaticWallpaper ? "" : status.work.wallpaper;
      root.selectedScaleRatio = status.work.scaleRatio;
      root.selectedBarPosition = status.work.barPosition;
    } else {
      root._submittedId = "";
      root._submittedWork = null;
      root._seenAttempt = 0;
      root.selectedWallpaper = "";
      root.selectedBindingEnvironment = Settings.data.bindings.environment || "none";
      root.selectedScaleRatio = Settings.data.general.scaleRatio;
      root.selectedBarPosition = Settings.data.bar.position;
      root.selectedWallpaperDirectory = Settings.data.wallpaper.directory || Settings.defaultWallpapersDirectory;
    }
  }

  function consumeResult(success, error, requestId, attemptId) {
    if (!root._submittedId && root._submittedWork)
      root._submittedId = requestId;
    if (requestId !== root._submittedId || attemptId <= root._seenAttempt)
      return;
    root._seenAttempt = attemptId;
    if (success) {
      Logger.i("SetupWizard", "Captured setup saved/deployed; niri handoff accepted where applicable");
      root.close();
      // It can also finish after the wizard was closed.
      if (!root.isPanelOpen)
        root.restoreSelection();
    } else {
      Logger.e("SetupWizard", "Captured setup retained after stopped attempt", requestId, error);
    }
  }

  function prepareCapturedSetup(work, complete, requestId) {
    SetupService.prepareCapturedSetup(work, complete, requestId);
  }

  function retryRetainedHead() {
    if (BindingsService.state !== "Stopped")
      return;
    // requestFinished is lifetime-bound and filters this wizard's request.
    BindingsService.retryHead();
  }

  function capturedWork(withSuggestion) {
    const choice = WallpaperSelection.setupChoice(root.selectedWallpaper, root.suggestedWallpaper, withSuggestion && SetupService.suggestionAllowed());
    return {
      "scaleRatio": root.selectedScaleRatio,
      "barPosition": root.selectedBarPosition,
      "wallpaperDirectory": root.selectedWallpaperDirectory,
      "wallpaper": choice.path,
      "automaticWallpaper": choice.automatic
    };
  }

  function completeSetup() {
    if (root.workOutstanding) {
      root.retryRetainedHead();
      return;
    }
    root._seenAttempt = 0;
    root._submittedWork = root.capturedWork(true);
    root._submittedId = BindingsService.requestEnvironment(root.selectedBindingEnvironment, null, {
                                                             "context": root.submissionContext,
                                                             "work": root._submittedWork,
                                                             "prepare": SetupService.prepareCapturedSetup
                                                           });
  }

  // Leaves the wizard, also after a failure and while a step takes too long.
  function skipSetup() {
    const given = root.workOutstanding;
    const work = given ? root._submittedWork : root.capturedWork(false);
    SetupService.skip(work, given ? root.submittedStatus.environment : root.selectedBindingEnvironment, given ? root._submittedId : "");
    root.close();
  }

  // Back to the steps after a failure. What is chosen then replaces this request.
  function withdrawRequest() {
    BindingsService.withdraw(root._submittedId);
    root._submittedId = "";
    root._submittedWork = null;
    root._seenAttempt = 0;
  }

  function applyWallpaperSettings() {
    if (root.workOutstanding)
      return;
    if (root.selectedWallpaperDirectory !== Settings.data.wallpaper.directory) {
      Settings.data.wallpaper.directory = root.selectedWallpaperDirectory;
    }
    if (root.selectedWallpaper !== "")
      WallpaperLibrary.apply(WallpaperLibrary.entry(root.selectedWallpaper), {
                               restoreFavoriteTheme: false
                             });
  }

  // Settings publishes a reset later, so its result cannot be read back here.
  function resetWallpaper() {
    if (root.workOutstanding)
      return;
    Settings.resetSection("wallpaper");
    root.selectedWallpaper = "";
    root.selectedWallpaperDirectory = Settings.getDefaultValue("wallpaper.directory") || Settings.defaultWallpapersDirectory;
    // The gallery lists the configured folder.
    Settings.data.wallpaper.directory = root.selectedWallpaperDirectory;
    root.wallpaperReset();
  }

  function applyUISettings() {
    if (root.workOutstanding)
      return;
    Settings.data.general.scaleRatio = root.selectedScaleRatio;
    Settings.data.bar.position = root.selectedBarPosition;
  }

  Component.onCompleted: root.restoreSelection()
  onOpened: root.restoreSelection()
  // The next run creates its steps before it is opened. It must not start with this run's pick.
  onClosed: root.restoreSelection()
  Connections {
    target: BindingsService
    function onRequestFinished(requestId, attemptId, environment, success, error) {
      if (requestId === root._submittedId)
        root.consumeResult(success, error, requestId, attemptId);
    }
  }

  Timer {
    id: patienceTimer
    interval: root.patience
    onTriggered: root.slow = true
  }

  panelContent: Item {
    id: panelContent

    ColumnLayout {
      id: wizardContent
      anchors.fill: parent
      anchors.margins: Style.marginXL
      spacing: Style.marginL

      WizardPanel {
        id: wizard
        tooltipApi: root.panelFeedback
        Layout.fillWidth: true
        Layout.fillHeight: true
        controlsLocked: root.workOutstanding
        retryAvailable: root.failed
        skipAvailable: root.slow

        steps: [
          {
            "icon": "featured",
            "label": "",
            "content": welcomeContent
          },
          {
            "icon": "image",
            "label": I18n.tr("setup.wallpaper.header"),
            "description": I18n.tr("setup.wallpaper.subheader"),
            "resetKey": "wallpaper",
            "reset": root.resetWallpaper,
            "content": wallpaperContent
          },
          {
            "icon": "palette",
            "label": I18n.tr("common.appearance"),
            "description": I18n.tr("setup.appearance.subheader"),
            "resetKey": "colorSchemes",
            "content": appearanceContent
          },
          {
            "icon": "settings",
            "label": I18n.tr("setup.customize.header"),
            "description": I18n.tr("setup.customize.subheader"),
            "content": customizeContent
          },
          {
            "icon": "keyboard",
            "label": I18n.tr("setup.bindings.title"),
            "description": I18n.tr("setup.bindings.subtitle"),
            "resetKey": "bindings",
            "reset": function () {
              if (!root.workOutstanding)
                root.selectedBindingEnvironment = "none";
            },
            "content": bindingsContent
          },
          {
            "icon": "device-desktop",
            "label": I18n.tr("panels.dock.title"),
            "description": I18n.tr("setup.dock.subheader"),
            "resetKey": "dock",
            "content": dockContent
          }
        ]

        // The buttons can still be pressed while the wizard closes.
        onFinished: {
          if (root.interactionActive)
            root.completeSetup();
        }
        onSkipped: {
          if (root.interactionActive)
            root.skipSetup();
        }
        onWithdrawn: root.withdrawRequest()
      }
      // As high as its text; where there is no room for that it scrolls.
      NScrollView {
        id: statusView
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredHeight: queueStatus.implicitHeight
        Layout.maximumHeight: queueStatus.implicitHeight
        visible: root.workOutstanding
        horizontalPolicy: ScrollBar.AlwaysOff
        contentWidth: availableWidth

        NBindingsQueueStatus {
          id: queueStatus
          width: statusView.availableWidth
          queueStatus: BindingsService.status
          reason: BindingsService.reasonText(BindingsService.status.stage, BindingsService.status.error)
          slow: root.slow
        }
      }
    }

    Component {
      id: welcomeContent
      SetupWelcomeStep {}
    }

    Component {
      id: wallpaperContent
      SetupWallpaperStep {
        id: wallpaperStep
        feedback: root.panelFeedback
        selectedDirectory: root.selectedWallpaperDirectory
        selectedWallpaper: root.selectedWallpaper
        onDirectoryChanged: function (d) {
          root.selectedWallpaperDirectory = d;
          root.applyWallpaperSettings();
        }
        onWallpaperChanged: function (w) {
          root.selectedWallpaper = w;
          root.applyWallpaperSettings();
        }
        onSuggestionChanged: function (w) {
          root.suggestedWallpaper = w;
        }

        Connections {
          target: root
          function onWallpaperReset() {
            wallpaperStep.restart(root.selectedWallpaperDirectory);
          }
        }
      }
    }

    Component {
      id: appearanceContent
      SetupAppearanceStep {}
    }

    Component {
      id: customizeContent
      SetupCustomizeStep {
        feedback: root.panelFeedback
        selectedScaleRatio: root.selectedScaleRatio
        selectedBarPosition: root.selectedBarPosition
        onScaleRatioChanged: function (r) {
          root.selectedScaleRatio = r;
          root.applyUISettings();
        }
        onBarPositionChanged: function (p) {
          root.selectedBarPosition = p;
          root.applyUISettings();
        }
      }
    }

    Component {
      id: bindingsContent
      SetupBindingsStep {
        selection: root.selectedBindingEnvironment
        selectionEnabled: !root.workOutstanding
        select: function (choice) {
          if (!root.workOutstanding)
            root.selectedBindingEnvironment = choice;
        }
      }
    }

    Component {
      id: dockContent
      SetupDockStep {
        feedback: root.panelFeedback
      }
    }
  }
}
