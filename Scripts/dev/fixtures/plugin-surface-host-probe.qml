import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  readonly property string fixtureRoot: Quickshell.env("M8_FIXTURE_ROOT")
  readonly property string good: fixtureRoot + '/good %?# "\u00e9"'
  readonly property var edges: ["top", "left", "bottom", "right"]
  property var hosts: []
  property var released: []
  property var nativeApi: null
  property string phase: "setup"
  property var callbacks: ({})
  property int delivered: 0
  property bool closedPresentation: false
  property var unitChecks: null
  property bool nativeSelectionChecked: true
  property var localFolderSafe: null
  property bool releaseUnitChecked: false
  property string removedViewId: ""
  property var firstTheme: null
  property color firstPrimary: "#123456"
  readonly property var localHooks: ({
                                       showContextMenu: function menu(origin, model, action) {
                                         root.check(model()[0].id === "one", "local menu model evaluated");
                                         root.callbacks.menu = action;
                                         return true;
                                       },
                                       openSettings: function settings(origin) {
                                         return origin.objectName === "preview-content";
                                       },
                                       showToast: function toast(origin, request) {
                                         root.callbacks.toast = request.action.onTriggered;
                                         return true;
                                       },
                                       showTooltip: function tooltip(origin, content) {
                                         return content === "local";
                                       },
                                       updateTooltip: function update(origin, content) {
                                         return content === "updated";
                                       },
                                       hideTooltip: function hide(origin) {
                                         return true;
                                       },
                                       requestShellPanel: function panel(origin, destination, request) {
                                         return destination === "battery" && request.action === "toggle";
                                       },
                                       isShellPanelOpen: function panelState(origin, destination) {
                                         return destination === "battery";
                                       },
                                       requestLauncher: function launcher(origin, request, closed) {
                                         root.callbacks.launcher = closed;
                                         return request.query === "local";
                                       },
                                       prepareCapture: function capture(origin, settled) {
                                         root.callbacks.capture = settled;
                                         return true;
                                       },
                                       closePresentations: function close(revision) {
                                         root.closedPresentation = revision.revisionId === "good";
                                       }
                                     })

  SettingsBootstrap {}

  Window {
    id: window
    width: 750
    height: 450
    visible: true
    title: "Plugin surface host regression"
  }

  Component.onCompleted: Service.pluginContainer = window.contentItem

  function check(ok, message) {
    if (ok)
      return;
    console.error("M8_ASSERT|" + message);
    Qt.exit(2);
    throw new Error(message);
  }

  function pass(name) {
    console.log("M8_PASS|" + name);
  }

  function rendered(item) {
    if (item.objectName === "preview-content" && item.visible)
      return item;
    for (const child of item.children) {
      const content = rendered(child);
      if (content)
        return content;
    }
    return null;
  }

  function previewPalette(primary) {
    const white = Qt.color("white"), black = Qt.color("black");
    return {
      mPrimary: primary,
      mOnPrimary: white,
      mSecondary: white,
      mOnSecondary: black,
      mTertiary: white,
      mOnTertiary: black,
      mStandout: white,
      mOnStandout: black,
      mError: white,
      mOnError: black,
      mSurface: black,
      mOnSurface: white,
      mSurfaceVariant: black,
      mOnSurfaceVariant: white,
      mOutline: white,
      mShadow: black,
      mHover: white,
      mOnHover: black,
      isTransitioning: false,
      colorKeyModel: []
    };
  }

  function mount(factory, key, entry, placement, context, x, y, width, height) {
    const host = factory.createObject(window.contentItem, {
                                        pluginKey: key,
                                        entryPoint: entry,
                                        hostId: "mock-window",
                                        placement,
                                        context,
                                        settingsSnapshot: {
                                          nested: {
                                            value: "preview"
                                          }
                                        },
                                        stateSnapshot: {
                                          nested: {
                                            value: "preview"
                                          }
                                        },
                                        requestHooks: hosts.length === 1 ? localHooks : null,
                                        x,
                                        y,
                                        width,
                                        height
                                      });
    check(host !== null, "host construction: " + factory.errorString());
    const index = hosts.length;
    if ("themePalette" in host && index < 2) {
      host.themePalette = index === 0 ? Qt.binding(() => root.previewPalette(root.firstPrimary)) : previewPalette(Qt.color("#234567"));
      host.hostLayout = {
        barHeight: 31 + index,
        capsuleHeight: 19 + index,
        barFontSize: 13 + index
      };
    }
    hosts.push(host);
    submit(host, good, "good");
  }

  function submit(host, directory, revision) {
    host.requestRevision({
                           root: directory,
                           revisionId: revision,
                           requestId: revision
                         }, function (lease) {
                           console.log("M8_RELEASED|" + lease.revisionId);
                           if (root.phase === "release" && lease.revisionId === "new")
                             root.check(!window.contentItem.children.some(candidate => candidate.viewId === root.removedViewId), "folder-safe acknowledgement follows scene removal");
                           if (host === root.hosts[1] && lease.revisionId === "good") {
                             root.check(typeof root.localFolderSafe === "function", "release unit: folder-safe callback did not run during acknowledgement");
                             root.localFolderSafe();
                             root.releaseUnitChecked = true;
                           }
                           root.released.push(lease.revisionId);
                         });
  }

  function start() {
    nativeApi = Service.getPluginAPI("surface-control");
    check(nativeApi?.mainInstance && window.visible, "native control and editor window mounted");
    check(Registry.getPluginManifest("surface-a")?.entryPoints?.barWidget === "Parts/Strip.qml", "installed entry is non-conventional");
    DesktopWidgetRegistry.editMode = true;
    const factory = Qt.createComponent("Services/Plugins/PluginSurfaceHost.qml");
    if (factory.status === Component.Error && /PluginSurfaceHost\.qml.*(not found|No such file)/i.test(factory.errorString()) && !rendered(window.contentItem)) {
      console.log("M8_MISSING|the shell did not render a preview Item");
      Qt.exit(3);
      return;
    }
    check(factory.status === Component.Ready, "preview factory ready: " + factory.errorString());
    const units = Qt.createComponent("Scripts/dev/fixtures/plugin-surface-host-units.qml");
    check(units.status === Component.Ready, "unit fixture imports: " + units.errorString());
    unitChecks = units.createObject(root);
    unitChecks.run(root.check);
    unitChecks.runLeasePlacement(root.check, window);
    nativeSelectionChecked = false;
    unitChecks.runNativeSelection(root.check, Registry.getInstalledPluginDir("surface-a"), fixtureRoot + "/new", function nativeSelectionDone() {
      root.nativeSelectionChecked = true;
    });
    units.destroy();
    for (const [index, edge] of edges.entries()) {
      const vertical = edge === "left" || edge === "right";
      for (const [slot, key] of ["surface-a", "surface-b"].entries())
        mount(factory, key, "barWidget", {
                id: edge + slot,
                edge
              }, {
                widgetId: "plugin:" + key,
                section: "left",
                sectionWidgetIndex: slot,
                sectionWidgetsCount: 2
              }, 20 + index * 165 + slot * 78, 20, vertical ? 24 : 70, vertical ? 50 : 24);
    }
    mount(factory, "surface-a", "panel", {
            id: "panel"
          }, {
            panelWorkArea: Qt.rect(0, 0, 260, 190)
          }, 20, 100, 165, 100);
    mount(factory, "surface-a", "desktopWidget", {
            id: "tile"
          }, {
            widgetData: {
              id: "plugin:surface-a",
              scale: 1
            },
            widgetIndex: 0
          }, 220, 100, 70, 50);
    mount(factory, "surface-b", "controlCenterWidget", {
            id: "shortcut",
            group: "right"
          }, {
            section: "quickSettings",
            widgetSettings: {
              sample: "local"
            }
          }, 340, 100, 70, 50);
    phase = "initial";
  }

  function previewRow(host) {
    return Service.pluginSurfaces(host.pluginKey, host.surfaceOwner).find(row => row.viewId === host.viewId);
  }

  function checkInventory() {
    const host = hosts[0];
    check(!Service.pluginSurfaces(host.pluginKey).some(row => row.viewId === host.viewId), "preview excluded from default inventory");
    check(previewRow(host)?.revisionId === "good" && previewRow(host)?.visible, "owner sees rendered preview");
    window.visible = false;
    check(previewRow(host)?.visible === false, "window hide changes rendered visibility");
    window.visible = true;
    host.visible = false;
    check(previewRow(host)?.visible === false, "delegate hide changes rendered visibility");
    host.visible = true;
    check(previewRow(host)?.visible === true, "rendered visibility restores");
    const releasedHost = hosts[1];
    releasedHost.release();
    check(!previewRow(releasedHost), "released preview absent from inventory");
  }

  function checkImplicitFallback(host) {
    const item = rendered(host);
    const width = item.implicitWidth;
    const height = item.implicitHeight;
    item.implicitWidth = NaN;
    item.implicitHeight = NaN;
    check(Number.isNaN(item.implicitWidth) && Number.isNaN(item.implicitHeight), "fixture item exposes NaN implicit dimensions");
    check(host.preferredWidth === 0 && host.preferredHeight === 0, "NaN implicit dimensions must publish zero on both axes");
    item.implicitWidth = width;
    item.implicitHeight = height;
  }

  function checkGeometry() {
    for (const [index, host] of hosts.entries()) {
      const item = rendered(host);
      check(item.marker === "good:good" && item.pluginApi.pluginDir === good && item.imageReady, "revision resolves sibling QML, JS and image");
      for (const entry of ["main", "settings", "desktopWidgetSettings", "lockScreen", "launcherProvider"])
        check(host.receipt.entries.some(report => report.entryPoint === entry && report.status === "not-attempted"), "nonvisual entry not attempted: " + entry);
      const edge = edges[Math.floor(index / 2)];
      if (edge) {
        const vertical = edge === "left" || edge === "right";
        check(item.hostLayout.barPosition === edge && item.hostLayout.barIsVertical === vertical, "each bar has its own edge/orientation");
        check((vertical ? item.width : item.height) === 24 && item.sectionWidgetIndex === index % 2, "cross-axis geometry and initial context");
      }
    }
    const panel = hosts[8];
    const body = rendered(panel);
    check(body.panelWorkArea.width === 260, "panel receives local work area");
    check(body.hostLayout.workArea.width === 260, "panel facade layout is local");
    check(panel.preferredWidth === 210 && panel.preferredHeight === 140, "panel declares its preferred size rather than its implicit size");
    check(body.width === 165 && body.height === 100, "panel body uses preferred size within host bounds");
    body.contentPreferredWidth = 0;
    body.contentPreferredHeight = -1;
    check(panel.preferredWidth === 70 && panel.preferredHeight === 50 && body.width === 70 && body.height === 50, "invalid panel dimensions fall back independently to live implicit size");
    for (const host of [hosts[0], panel, hosts[9], hosts[10]])
      checkImplicitFallback(host);
    check(rendered(hosts[9]).hostLayout === null && rendered(hosts[10]).hostLayout === null, "no invented bar layout for desktop or CC");
    const desktop = rendered(hosts[9]);
    check(desktop.widgetIndex === 0 && !desktop._editMode && DesktopWidgetRegistry.editMode, "island desktop keeps local context with native edit paths off");
    const context = {
      section: "quickSettings",
      widgetSettings: {
        sample: "edited"
      }
    };
    hosts[10].context = context;
    context.widgetSettings.sample = "external";
    check(rendered(hosts[10]).widgetSettings.sample === "edited", "inherited control center context updates from a copy");
    pass("geometry");
  }

  function checkThemeConstruction() {
    const a = rendered(hosts[0]), b = rendered(hosts[1]);
    const nativeColor = nativeApi.theme.mPrimary;
    const screen = Quickshell.screens[0].name;
    const themes = new Set();
    for (const host of hosts) {
      const item = rendered(host);
      const api = item.pluginApi;
      const theme = api?.theme;
      check(api?.boundary?.parent === host && item.constructionMatches(api, theme), "theme facade supplied before binding and completion: " + host.entryPoint);
      check(theme !== nativeApi.theme && !themes.has(theme), "preview has one distinct host projection");
      themes.add(theme);
    }
    firstTheme = a.pluginApi.theme;
    check(a.swatchColor === firstPrimary && b.swatchColor === Qt.color("#234567"), "first preview swatches use local providers");
    check(String(a.constructionColor) === "#123456" && String(b.constructionColor) === "#234567", "initial binding saw each provider");
    check(firstTheme.getBarHeightForScreen(screen) === 31 && firstTheme.getCapsuleHeightForScreen(screen) === 19 && firstTheme.getBarFontSizeForScreen(screen) === 13 && b.pluginApi.theme.getBarHeightForScreen(screen) === 32, "real connector resolves to independent local layouts");
    firstPrimary = "#345678";
    check(rendered(hosts[0]) === a && a.pluginApi.theme === firstTheme && String(a.swatchColor) === "#345678", "live local palette change keeps renderer and projection");
    check(String(b.swatchColor) === "#234567" && nativeApi.theme.mPrimary === nativeColor, "live palette change does not reach other hosts");
    unitChecks.runTheme(root.check, screen);
    pass("theme-construction");
  }

  function checkLocalRoutes() {
    const item = rendered(hosts[1]);
    const api = item.pluginApi;
    const outside = rendered(hosts[0]);
    function action(id) {
      root.check(id === "one", "local menu result");
      ++root.delivered;
    }
    function delivered() {
      ++root.delivered;
    }
    check(api.showContextMenu(item, function rows() {
      return [
            {
              id: "one"
            }
          ];
    }, action), "local menu admitted");
    check(!api.showContextMenu(item, [], action, {
                                 anchor: outside
                               }), "cross-island anchor refused");
    check(api.openSettings(item) && !api.openSettings(outside), "Settings request stays local");
    check(api.showToast(item, {
                          kind: "notice",
                          title: "local",
                          action: {
                            label: "ok",
                            onTriggered: delivered
                          }
                        }), "local toast admitted");
    check(!api.showToast(outside, {
                           kind: "notice",
                           title: "outside"
                         }) && !api.showToast({
                                                kind: "notice",
                                                title: "detached"
                                              }), "outside and detached toast refused even with hook");
    check(api.showTooltip(item, "local") && api.updateTooltip(item, "updated") && api.hideTooltip(item), "local tooltip lifecycle");
    check(!api.showTooltip(outside, "local") && !api.showTooltip(item, "local", {
                                                                   anchor: outside
                                                                 }), "outside tooltip refused");
    check(api.requestShellPanel(item, "battery", {
                                  action: "toggle"
                                }) && api.isShellPanelOpen(item, "battery"), "local shell panel request and readback");
    check(api.requestLauncher(item, {
                                action: "open",
                                query: "local"
                              }, delivered) && api.prepareCapture(item, delivered), "local launcher and capture admitted");
    callbacks.menu("one");
    callbacks.toast();
    callbacks.toast();
    check(root.delivered === 2, "callbacks fire once while current");
    localFolderSafe = unitChecks.runReleaseOrder(hosts[1], root.rendered, root.check, function duringAcknowledgement() {
      callbacks.launcher();
      callbacks.capture(true);
      check(root.delivered === 2, "pending callbacks already revoked at host acknowledgement");
    });
    check(closedPresentation, "retired local presentations closed");
    callbacks.launcher();
    callbacks.capture(true);
    check(root.delivered === 2, "pending callbacks revoked on retirement");
  }

  function checkIsolation() {
    const item = rendered(hosts[0]);
    const api = item.pluginApi;
    const unexpected = function () {
      root.check(false, "refused request called back");
    };
    const screen = Quickshell.screens[0];
    check(!api.openPanel(screen, item) && !api.togglePanel(screen, item) && !api.closePanel(screen), "own panel aliases refuse");
    check(!api.showContextMenu(item, unexpected, unexpected) && !api.openSettings(item), "menu and Settings refuse");
    check(!api.showToast(item, {
                           kind: "notice",
                           title: "must not reach shell"
                         }) && !api.showToast({
                                                kind: "notice",
                                                title: "detached"
                                              }), "mounted and detached toasts refuse");
    check(!api.showTooltip(item, "pending") && !api.updateTooltip(item, "late") && !api.hideTooltip(item), "tooltip operations refuse");
    check(!api.requestShellPanel(item, "battery", {
                                   action: "toggle"
                                 }) && !api.isShellPanelOpen(item, "battery"), "shell panels refuse");
    check(!api.requestLauncher(item, {
                                 action: "open"
                               }, unexpected) && !api.prepareCapture(item, unexpected), "mounted requests refuse");
    check(!api.requestLauncher({
                                 action: "open"
                               }, unexpected) && !api.prepareCapture(unexpected), "itemless requests refuse");
    check(!api.openLauncher(screen) && !api.toggleLauncher(screen) && !api.closeLauncher(screen), "legacy launcher routes refuse");
    check(!api.saveSettings() && !api.resetSettings() && !api.saveState() && !api.createSettingsEditor(), "persistence refuses");
    check(!api.dataDir && !api.mainInstance && !api.withCurrentScreen(unexpected), "native identity unavailable");
    const native = Service.getPluginAPI("surface-a");
    check(native?.mainInstance && native.pluginDir !== api.pluginDir, "same-key native runtime remains installed");
    const settingsBefore = JSON.stringify(native.pluginSettings);
    const stateBefore = JSON.stringify(native.state);
    api.pluginSettings.nested.value = "edited";
    api.state.nested.value = "edited";
    check(JSON.stringify(native.pluginSettings) === settingsBefore && JSON.stringify(native.state) === stateBefore && native.panelOpenScreen === null, "preview settings, state and panel calls leave same-key native values alone");
    check(Service.getPluginAPI("surface-control") === nativeApi && !Service.getPluginAPI("surface-b"), "unrelated native runtime selection unchanged");
    pass("isolation");
  }

  function advance() {
    if (phase === "setup") {
      if (Service.canPresentPlugin("surface-control") && Service.canPresentPlugin("surface-a") && Registry.getPluginManifest("surface-b"))
        start();
      return;
    }
    const host = hosts[0];
    const receipt = host?.receipt;
    if (phase === "initial")
      check(!hosts.some(candidate => candidate.receipt?.outcome === "failed"), "initial preview failed construction");
    if (phase === "initial" && nativeSelectionChecked && hosts.every(candidate => candidate.receipt?.outcome === "loaded" && rendered(candidate)?.imageReady)) {
      checkThemeConstruction();
      checkGeometry();
      checkLocalRoutes();
      checkIsolation();
      checkInventory();
      phase = "bad";
      submit(host, fixtureRoot + "/bad", "bad");
    } else if (phase === "bad" && receipt?.requestedRevisionId === "bad" && receipt.outcome === "failed") {
      check(receipt.servingRevisionId === "good" && rendered(host).marker === "good:good", "failure leaves last good visible");
      check(previewRow(host)?.revisionId === "good" && previewRow(host)?.visible, "candidate failure leaves serving inventory row");
      check(receipt.entries.some(entry => entry.errors.some(error => error.relativeFile === "Parts/Label.qml" && error.line === 3)), "nested diagnostic maps to edited line");
      check(!Service.hasPluginError("surface-a"), "preview diagnostics did not enter native errors");
      pass("last-good");
      phase = "creation";
      submit(host, fixtureRoot + "/creation", "creation");
    } else if (phase === "creation" && receipt?.requestedRevisionId === "creation" && receipt.outcome === "failed") {
      check(receipt.entries.some(entry => entry.entryPoint === "barWidget" && entry.phase === "create" && entry.status === "failed"), "creation failure distinguished from compiler errors");
      check(receipt.servingRevisionId === "good" && rendered(host).marker === "good:good", "creation failure preserves visible last good");
      pass("creation-failed");
      phase = "rapid";
      submit(host, fixtureRoot + "/skipped", "skipped");
      submit(host, fixtureRoot + "/new", "new");
    } else if (phase === "rapid" && receipt?.servingRevisionId === "new" && released.includes("skipped")) {
      check(rendered(host).marker === "new:new", "newest generation visible and superseded generation released");
      const item = rendered(host);
      check(item.constructionMatches(item.pluginApi, firstTheme) && String(item.swatchColor) === "#345678", "replacement uses same host theme at construction");
      pass("newest");
      phase = "escape";
      submit(host, fixtureRoot + "/escape", "escape");
    } else if (phase === "escape" && receipt?.requestedRevisionId === "escape" && receipt.outcome === "refused") {
      check(receipt.servingRevisionId === "new" && rendered(host).marker === "new:new", "symlink escape rejected before replacing live content");
      pass("containment");
      phase = "release";
      removedViewId = host.viewId;
      host.releaseAcknowledged.connect(function observeHostAcknowledged() {
        check(window.contentItem.children.some(candidate => candidate.viewId === root.removedViewId) && rendered(host)?.marker === "new:new" && !released.includes("new"), "host release acknowledged while still mounted");
        console.log("M8_ACKNOWLEDGED|new");
      });
      host.release();
      host.destroy();
    } else if (phase === "release" && released.includes("new")) {
      check(releaseUnitChecked, "release ordering unit ran to completion");
      check(!window.contentItem.children.some(candidate => candidate.viewId === root.removedViewId), "released host absent from scene");
      pass("release");
      Qt.quit();
    }
  }

  Timer {
    interval: 30
    running: true
    repeat: true
    onTriggered: root.advance()
  }
}
