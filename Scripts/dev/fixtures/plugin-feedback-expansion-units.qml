import QtQuick
import Quickshell
import "../../../Modules/Panels/Launcher/Helpers/LauncherResults.js" as LauncherResults
import qs.Commons
import qs.Modules.FileChooser
import qs.Modules.Panels.Launcher
import qs.Modules.Panels.Settings.Tabs.ColorScheme
import qs.Services.Files
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root
  property int failed: 0
  property bool launcherCasesStarted: false
  property var submitted: []
  property var closingReceipt: null
  readonly property var sample: ({
                                   kind: "notice",
                                   title: "Unit receipt"
                                 })
  readonly property var actionSample: ({
                                         kind: "notice",
                                         title: "Unit action",
                                         action: {
                                           label: "Run",
                                           onTriggered: () => {}
                                         }
                                       })

  function same(name, actual, expected): void {
    const passed = JSON.stringify(actual) === JSON.stringify(expected);
    if (!passed)
      failed++;
    console.log("FEEDBACK_UNIT|" + JSON.stringify({
                                                    name,
                                                    passed,
                                                    actual,
                                                    expected
                                                  }));
  }

  Window {
    id: window
    visible: true
    width: 900
    height: 650

    LauncherCore {
      id: launcher
      visible: false
      screen: Quickshell.screens[0] ?? null
    }
    ChooserMenu {
      id: menu
      parent: window.contentItem
    }
    SchemeDownloader {
      id: downloader
      parent: window.contentItem
      feedback: origin
    }
  }

  PluginViewFeedback {
    id: origin
    view: window.contentItem
    api: window.contentItem
    screen: launcher.screen
    generation: 1
  }
  PluginViewFeedback {
    id: otherOrigin
    view: window.contentItem
    api: window.contentItem
    screen: origin.screen
    generation: origin.generation
  }

  FileRequest {
    id: fileRequest
  }
  Loader {
    id: chooser
    active: false
    sourceComponent: FileChooserWindow {
      request: fileRequest
    }
  }

  Connections {
    target: ToastService.host
    function onRequested(toast) {
      root.submitted.push(toast);
    }
  }

  function launcherCases(): void {
    launcherCasesStarted = true;
    const plugin = {};
    LauncherProviderRegistry.providerInstances = {
      "plugin:expansion-unit": plugin
    };
    launcher.pluginProviderInstances = {
      "plugin:expansion-unit": plugin
    };
    launcher.setSearchText("2+3");
    const result = launcher.results.find(row => row.name === "5" && row.provider);
    same("real calculator result", !!result, true);
    const calculator = result?.provider;
    ownerCases(plugin, calculator);

    // The explicit provider wins even when a different provider is active.
    launcher.activeProvider = calculator;
    let explicit;
    let fallback;
    launcher.invokeResultAction({
                                  provider: plugin
                                }, capability => explicit = capability);
    launcher.invokeResultAction({}, capability => fallback = capability);
    function send(capability, request) {
      const start = submitted.length;
      if (capability?.showToast(request) === true && submitted.length === start + 1)
        return submitted[start];
      return null;
    }
    const pluginAction = send(explicit, actionSample);
    const pluginNotice = send(explicit, sample);
    const calcReceipt = send(fallback, sample);
    const calcAction = send(fallback, actionSample);
    const calcActionObject = send(fallback, {
                                    kind: "notice",
                                    title: "No callback",
                                    action: {}
                                  });
    same("explicit plugin action follows invoking output", [!!pluginAction, pluginAction?.output === launcher.screen, pluginAction?.current()], [true, true, true]);
    same("plugin notice follows invoking output", [!!pluginNotice, pluginNotice?.output === launcher.screen, pluginNotice?.current()], [true, true, true]);
    same("active calculator fallback uses native output policy", [!!calcReceipt, calcReceipt?.output, calcReceipt?.current()], [true, null, true]);
    same("calculator action also uses native output policy", [!!calcAction, calcAction?.output, calcAction?.current()], [true, null, true]);
    same("non-callable result action is ignored", launcher.invokeResultAction({
                                                                                provider: plugin
                                                                              }, {}), undefined);
    launcher.isOpen = false;
    let invokedWhileClosed = false;
    launcher.invokeResultAction({
                                  provider: plugin
                                }, () => invokedWhileClosed = true);
    same("closed launcher ignores callable result action", invokedWhileClosed, false);
    same("close retires plugin actions and notices but not calculator receipt", [pluginAction?.current(), pluginNotice?.current(), calcReceipt?.current()], [false, false, true]);
    same("close retires calculator actions even without a callback", [calcAction?.current(), calcActionObject?.current()], [false, false]);
    same("closed calculator capability cannot issue new receipts", fallback?.showToast(sample), false);
    launcher.isOpen = true;
    same("reopen does not revive the previous calculator capability", fallback?.showToast(sample), false);
    launcher.isOpen = false;
    LauncherProviderRegistry.providerInstances = {};
  }

  function ownerCases(plugin, calculator): void {
    const action = () => {};
    const bare = Object.freeze({
                                 name: ">refresh",
                                 onActivate: action
                               });
    const explicit = {
      name: ">other",
      provider: calculator
    };
    const provider = {
      commands: () => [bare, explicit]
  };
  const collected = LauncherResults.collect(provider, "commands");
  same("collection preserves command order and callback", [collected.map(row => row.name), collected[0].onActivate === action], [[">refresh", ">other"], true]);
  same("owner comes from collection rather than the current provider", LauncherResults.ownerOf(collected[0], plugin) === provider, true);
  same("explicit provider is preserved", [collected[1] === explicit, LauncherResults.ownerOf(collected[1], plugin) === calculator], [true, true]);
  same("collection leaves the provider's source row untouched", bare.sourceProvider === undefined, true);
  same("uncollected row retains current-provider fallback", LauncherResults.ownerOf(bare, plugin) === plugin, true);
}

  function chooserCases(): void {
                             chooser.active = true;
                             const win = chooser.item;
                             same("visible chooser with a live request is eligible", win?.isTooltipAvailable(), true);
                             win.visible = false;
                             same("hidden chooser is ineligible before settle", [fileRequest.settled, win.isTooltipAvailable()], [false, false]);
                             // Keep the window visible to exercise the settled branch independently.
                             win.visible = true;
                             fileRequest.cancel();
                             same("settled request revokes even a visible chooser", [win.visible, fileRequest.settled, win.isTooltipAvailable()], [true, true, false]);
                             win.visible = false;
                             menu.tooltipApi = origin;
                             same("hidden chooser menu refuses live origin", menu.isTooltipAvailable(), false);
                             menu.open();
                           }

  Connections {
    target: menu
    function onOpened() {
      root.same("open chooser menu admits live origin", menu.isTooltipAvailable(), true);
      origin.available = false;
      root.same("open chooser menu refuses retired origin", menu.isTooltipAvailable(), false);
      origin.available = true;
      menu.tooltipApi = null;
      root.same("open chooser menu without capability keeps legacy route", menu.isTooltipAvailable(), false);
      Qt.callLater(menu.close);
    }
    function onClosed() {
      Qt.callLater(downloader.open);
    }
  }

  function downloaderCases(): void {
    const receipt = downloader.captureReceipt();
    const start = submitted.length;
    receipt(sample);
    const toast = submitted[start];
    same("matching visible downloader emits a hosted receipt", [submitted.length - start, toast?.title, toast?.output, toast?.current()], [1, sample.title, null, true]);
    same("visible downloader admits its live tooltip host", downloader.isTooltipAvailable(), true);
    origin.available = false;
    same("retired settings host revokes tooltip eligibility", downloader.isTooltipAvailable(), false);
    origin.available = true;
    downloader.feedback = otherOrigin;
    receipt(sample);
    same("same-generation replacement host cannot receive a captured receipt", submitted.length - start, 1);
    downloader.feedback = origin;
    origin.generation++;
    receipt(sample);
    same("advanced generation on the same host rejects the receipt", submitted.length - start, 1);
    const fresh = downloader.captureReceipt();
    downloader.presentationGeneration++;
    fresh(sample);
    same("advanced popup generation rejects the receipt and retires its toast", [submitted.length - start, toast?.current()], [1, false]);
    closingReceipt = downloader.captureReceipt();
    Qt.callLater(downloader.close);
  }

  Connections {
    target: downloader
    function onOpened() {
      root.downloaderCases();
    }
    function onClosed() {
      const start = root.submitted.length;
      // Check visibility with all three captured identities matching.
      root.same("hidden downloader is not current even with matching identities", downloader.isReceiptCurrent(downloader.presentationGeneration, origin, origin.generation), false);
      root.closingReceipt(root.sample);
      root.same("close rejects captured receipt and revokes tooltip eligibility", [root.submitted.length - start, downloader.isTooltipAvailable()], [0, false]);
      console.log("FEEDBACK_UNITS_DONE|" + root.failed);
      Qt.quit();
    }
  }

  Connections {
    target: launcher
    function onOpenReadyChanged() {
      if (launcher.openReady && !root.launcherCasesStarted) {
        // Let prepareOpenResults finish syncing providers before injecting one.
        Qt.callLater(() => {
          root.launcherCases();
          root.chooserCases();
        });
      }
    }
  }

  Component.onCompleted: Qt.callLater(() => {
    launcher.isOpen = true;
  })
}
