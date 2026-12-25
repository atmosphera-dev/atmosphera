pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import "../../../Services/Plugins/PluginViewLayout.js" as ViewLayout
import "../../MainScreen/CornerPanelPlacement.js" as Corner
import qs.Commons
import qs.Modules.MainScreen
import qs.Services.Plugins
import qs.Services.UI

/**
* Generic plugin panel slot that can be reused for different plugins
*/
SmartPanel {
  id: root

  // Which plugin slot this is (1 or 2)
  property int slotNumber: 1
  property bool frameVisible: false

  // Currently loaded plugin ID (empty if no plugin using this slot)
  property string currentPluginId: ""

  // The instance that owns this slot, including while it is closed.
  property var currentPluginApi: null

  // Plugin instance
  property var pluginInstance: null
  property var _openRequest: null
  signal openSettled(string pluginId, string result)
  panelBehaviorReady: currentPluginId === "" || pluginInstance !== null

  Connections {
    target: Service
    function onPluginLifecycleChanged(pluginId) {
      if (root.currentPluginId !== pluginId || Service.isPluginCurrent(pluginId, root._runtimeGeneration))
        return;
      root.unloadPluginPanel();
      root.close();
    }
  }
  property real _runtimeGeneration: 0

  readonly property var _pluginContext: ({
                                           "screen": root.screen,
                                           "panelWorkArea": root.panelWorkArea
                                         })
  on_PluginContextChanged: {
    PluginLoader.applyLateContext(pluginInstance, "panel", _pluginContext, {});
  }

  readonly property QtObject _pluginViewLayout: QtObject {
    readonly property rect workArea: root.panelWorkArea
    readonly property string barPosition: root.hasBar ? root.barPosition : "none"
    readonly property real capsuleHeight: barPosition === "none" ? 0 : Style.getCapsuleHeightForScreen(root.screen?.name)
    readonly property string tooltipDirection: ViewLayout.tooltipDirection(barPosition)
  }

  readonly property PluginViewPresentation _pluginPresentation: PluginViewPresentation {
    view: root.pluginInstance as Item
    api: root.currentPluginApi
    screen: root.screen
    available: root.isPanelVisible && !root.isClosing
    placementKey: root.presentationGeneration
    workArea: root.panelInsetWorkArea
    closeSourcePanel: () => root.close()
  }

  // Pass through anchor properties from plugin panel content.
  // If the plugin exposes a single `corner` position string, derive all
  // four anchors from it (same pattern as ControlCenter/Dock/Launcher —
  // one atomic value, four consistent reads, no torn intermediate state).
  readonly property string _corner: pluginInstance?.corner ?? ""
  panelAnchorHorizontalCenter: _corner !== "" ? _corner.endsWith("Center") : (pluginInstance?.panelAnchorHorizontalCenter ?? false)
  panelAnchorVerticalCenter: pluginInstance?.panelAnchorVerticalCenter ?? false
  panelAnchorTop: _corner !== "" ? _corner.startsWith("top") : (pluginInstance?.panelAnchorTop ?? false)
  panelAnchorBottom: _corner !== "" ? _corner.startsWith("bottom") : (pluginInstance?.panelAnchorBottom ?? false)
  panelAnchorLeft: _corner !== "" ? _corner.endsWith("Left") : (pluginInstance?.panelAnchorLeft ?? false)
  panelAnchorRight: _corner !== "" ? _corner.endsWith("Right") : (pluginInstance?.panelAnchorRight ?? false)

  cornerPlacement: Corner.placementForAnchors({
                                                horizontalCenter: panelAnchorHorizontalCenter,
                                                verticalCenter: panelAnchorVerticalCenter,
                                                left: panelAnchorLeft,
                                                right: panelAnchorRight,
                                                top: panelAnchorTop,
                                                bottom: panelAnchorBottom
                                              }, Settings.data.ui.panelsAttachedToBar, frameVisible, barPosition)
  onCornerPlacementChanged: {
    if (!cornerPlacement || !Settings.isDebug)
      return;
    const flags = Corner.takeDeprecatedFlags(currentPluginId, pluginInstance);
    if (flags.length > 0)
      Logger.d("PluginPanelSlot", currentPluginId, "corner panel ignores deprecated placement flags:", flags.join(", "));
  }

  // Pass through SmartPanel behavior opt-outs when the plugin declares them
  // (defaults preserve the standard modal panel behavior)
  dimEnabled: pluginInstance?.dimEnabled ?? true
  closeOnClickOutside: pluginInstance?.closeOnClickOutside ?? true
  exclusiveKeyboard: pluginInstance?.exclusiveKeyboard ?? true
  flattenScreenCorners: !cornerPlacement && (pluginInstance?.flattenScreenCorners ?? false)
  exclusiveOpen: pluginInstance?.exclusiveOpen ?? true
  respectPanelWorkArea: !cornerPlacement && (pluginInstance?.respectPanelWorkArea ?? false)
  blurEnabled: pluginInstance?.blurEnabled ?? true

  // Panel background color
  panelBackgroundColor: pluginInstance?.panelBackgroundColor ?? AtmoColor.mSurface

  // Panel content is dynamically loaded
  panelContent: Component {
    Item {
      id: panelContainer

      // Required by SmartPanel for background rendering geometry
      readonly property var geometryPlaceholder: pluginContentItem

      // Panel properties expected by SmartPanel
      // SmartPanel owns corner attachment; only legacy placements read this flag.
      readonly property bool allowAttach: {
        var globalAllow = Settings.data.ui.panelsAttachedToBar || root.forceAttachToBar;
        if (root.cornerPlacement || !globalAllow)
          return false;
        if (pluginContentLoader.item && pluginContentLoader.item.allowAttach !== undefined)
          return pluginContentLoader.item.allowAttach;
        return globalAllow;
      }
      readonly property var contentPreferredWidth: ViewLayout.panelPreferredDimension(pluginContentLoader.item, "contentPreferredWidth")
      readonly property var contentPreferredHeight: ViewLayout.panelPreferredDimension(pluginContentLoader.item, "contentPreferredHeight")

      anchors.fill: parent

      // Dynamic plugin content
      Item {
        id: pluginContentItem
        anchors.fill: parent

        Loader {
          id: pluginContentLoader
          anchors.fill: parent
          property var request: null
          PluginSurfaceObservation {
            registry: Service._surfaceRegistry
            pluginKey: pluginContentLoader.request?.pluginKey ?? ""
            entryPoint: "panel"
            hostKind: "panel"
            hostId: "plugin-panel:" + (root.screen?.name ?? "") + ":" + root.slotNumber
            placement: ({
                          output: root.screen?.name ?? "",
                          slot: root.slotNumber
                        })
            revisionId: pluginContentLoader.request?.revisionId ?? null
            mounted: root.isPanelOpen && (root._openRequest === pluginContentLoader.request || !!root.pluginInstance) && revisionId !== null
            status: pluginContentLoader.status === Loader.Error ? "failed" : root.pluginInstance ? "instantiated" : "loading"
            visible: status === "instantiated" && root.isPanelVisible && !!root.pluginInstance?.visible && !!pluginContentLoader.Window.window?.visible
          }
          onLoaded: root._contentReady(request, item)
          onStatusChanged: {
            if (status === Loader.Error && root._isPending(request))
              root._failOpen(request, PluginLoader.failureMessage(request.probe, request.url));
          }
        }
      }

      Component.onCompleted: root._scheduleLoad(pluginContentLoader)
    }
  }

  function _isPending(request) {
    return request && _openRequest === request && isPanelOpen && !isClosing;
  }

  function _invocationCurrent(request) {
    const id = request.api.pluginId;
    return request.api === currentPluginApi && Service.isPluginCurrent(id, request.generation) && Service.canPresentPlugin(id) && PluginInstances.ownsInvocationApi(request.api.base, request.api);
  }

  function _scheduleLoad(loader) {
    const request = _openRequest;
    if (!request)
      return;
    loader.request = request;
    // Leave the outer Loader's creation stack before a failure can reset it.
    Qt.callLater(function () {
      if (root._isPending(request))
        root._loadPanel(request, loader);
    });
  }

  function _loadPanel(request, loader) {
    if (!_invocationCurrent(request)) {
      _settleOpen(request, "cancelled", true);
      return;
    }
    const id = request.pluginKey;
    const entry = request.entryFile;
    if (!entry) {
      _failOpen(request, "No panel entry for the selected plugin");
      return;
    }
    request.url = Registry.pluginEntryUrl(id, entry, request.revisionId);
    const probe = Qt.createComponent(request.url, Component.PreferSynchronous, root);
    request.probe = probe;
    function probeReady() {
      if (!root._isPending(request) || probe?.status === Component.Loading)
        return;
      if (!root._invocationCurrent(request)) {
        root._settleOpen(request, "cancelled", true);
        return;
      }
      if (probe?.status !== Component.Ready) {
        root._failOpen(request, PluginLoader.failureMessage(probe, request.url));
        return;
      }
      try {
        loader.setSource(probe.url, PluginLoader.initialProperties("panel", probe.url, request.api, root._pluginContext));
      } catch (error) {
        root._failOpen(request, String(error));
      }
    }
    if (probe?.status === Component.Loading)
      probe.statusChanged.connect(probeReady);
    else
      probeReady();
  }

  function _contentReady(request, item) {
    if (!_isPending(request) || !_invocationCurrent(request))
      return;
    PluginLoader.applyLateContext(item, "panel", _pluginContext, {});
    if (_isPending(request) && _invocationCurrent(request))
      pluginInstance = item;
  }

  function _failOpen(request, error) {
    if (!_isPending(request) || request.failure)
      return;
    request.failure = error;
    // Loader status callbacks can be synchronous with creation. Don't unload
    // the outer Loader from inside the inner Loader's status handler.
    Qt.callLater(function () {
      if (!root._isPending(request))
        return;
      root._settleOpen(request, "failed", true);
      Service.recordPluginError(request.api.pluginId, "panel", error);
    });
  }

  function _settleOpen(request, result, abort) {
    if (!request || _openRequest !== request)
      return;
    const generation = presentationGeneration;
    _openRequest = null;
    const id = request.api.pluginId;
    if (request.probe)
      request.probe.destroy();
    if (result !== "opened")
      _releaseInstance();
    if (abort)
      abortPendingOpen(generation);
    openSettled(id, result);
  }

  function presentInstance(api, buttonItem) {
    const record = Service.lifecycleFor(api.pluginId);
    if (!record.api || !PluginInstances.ownsInvocationApi(record.api, api))
      return false;
    if (currentPluginApi !== api)
      unloadPluginPanel();
    _runtimeGeneration = record.generation;
    currentPluginApi = api;
    currentPluginId = api.pluginId;
    const request = {
      api: api,
      pluginKey: api.pluginId,
      entryFile: api.manifest?.entryPoints?.panel,
      generation: record.generation,
      revisionId: record.directory,
      url: "",
      probe: null,
      failure: ""
    };
    _openRequest = request;
    api.panelHost = root;
    open(buttonItem);
    if (!isPanelOpen)
      _settleOpen(request, "cancelled", false);
    // True means the request was accepted. A late admission check may still
    // refuse it once the plugin content declares its panel behavior.
    return isPanelOpen;
  }

  function _releaseInstance() {
    if (currentPluginApi?.panelHost === root)
      currentPluginApi.panelHost = null;
  }

  // Unload current plugin panel
  function unloadPluginPanel() {
    _settleOpen(_openRequest, "cancelled", false);
    root._releaseInstance();
    if (root.currentPluginId === "") {
      return;
    }

    Logger.i("PluginPanelSlot", "Unloading panel from slot", root.slotNumber);

    root.pluginInstance = null;
    root.currentPluginId = "";
    root.currentPluginApi = null;
  }

  // Register with PanelService
  Component.onCompleted: {
    PanelService.registerPanel(root);
  }
  Component.onDestruction: _releaseInstance()

  onOpened: _settleOpen(_openRequest, "opened", false)
  onIsClosingChanged: {
    if (isClosing)
      _settleOpen(_openRequest, "cancelled", false);
  }
  onIsPanelOpenChanged: {
    if (!isPanelOpen) {
      _settleOpen(_openRequest, "cancelled", false);
      _releaseInstance();
      pluginInstance = null;
    }
  }
}
