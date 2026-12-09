import QtQuick
import "PluginSettingsRead.js" as Read
import "PluginViewLayout.js" as ViewLayout
import qs.Commons
import qs.Services.Plugins

// The plugin api of one placed or invocation-created instance.
// Every member of the plugin api is forwarded from `base`; the instance differs
// in its settings (plugin settings with this placement's instanceSettings on
// top) and in opening its panels with this api.
QtObject {
  id: root

  // Plugin api of the plugin this instance belongs to
  property var base: null
  // Where the instance is drawn; see PluginInstances.entryFor
  property var placement: null

  readonly property string pluginId: base ? base.pluginId : ""
  readonly property string pluginDir: base ? base.pluginDir : ""
  readonly property string dataDir: base ? base.dataDir : ""
  readonly property var globalBarEdge: base?.globalBarEdge
  readonly property var theme: base?.theme ?? null
  property var manifest: base ? base.manifest : ({})

  // Instance references (the plugin's own pieces, set by the shell)
  property var mainInstance: base ? base.mainInstance : null
  property var barWidget: base ? base.barWidget : null
  property var desktopWidget: base ? base.desktopWidget : null
  property var launcherProvider: base ? base.launcherProvider : null
  property var controlCenterWidget: base ? base.controlCenterWidget : null

  // The exact slot owns this state; closing a different slot cannot clear it.
  property var panelHost: null
  readonly property var panelOpenScreen: panelHost?.screen ?? null
  property var ipcHandlers: base ? base.ipcHandlers : ({})

  property var pluginTranslations: base ? base.pluginTranslations : ({})
  property var pluginFallbackTranslations: base ? base.pluginFallbackTranslations : ({})
  property string currentLanguage: base ? base.currentLanguage : ""
  property int translationVersion: base ? base.translationVersion : 0

  // Shared plugin state: the same object for every instance of the plugin
  property var state: base ? base.state : ({})
  property bool stateLoaded: base ? base.stateLoaded : false
  property var saveState: base ? base.saveState : null

  property var getConfig: base ? base.getConfig : null
  property PluginWallpaperApi wallpaperOverride: null
  readonly property PluginWallpaperApi wallpaper: wallpaperOverride ?? base?.wallpaper ?? null
  readonly property Component folderBrowser: base?.folderBrowser ?? null
  property var openLauncher: base ? base.openLauncher : null
  property var closeLauncher: base ? base.closeLauncher : null
  property var toggleLauncher: base ? base.toggleLauncher : null
  property var withCurrentScreen: base ? base.withCurrentScreen : null
  property var tr: base ? base.tr : null
  property var trp: base ? base.trp : null
  property var hasTranslation: base ? base.hasTranslation : null

  property var runtime: null
  // One API belongs to the native mapping observed at open, not a reusable
  // displayed address. Member/override/base edits keep this handle-local token.
  property string _placementToken: ""
  readonly property bool _placementReplaced: runtime !== null && runtime.placementToken !== _placementToken
  property bool _retired: false
  property int _pendingSettingsSaves: 0
  property var _lastSettingsSave: null
  property var _settingsSaveWaiters: []
  property string _openError: ""
  property var _lifetime: ({
                             alive: true
                           })
  property var _cancelOpen: null
  property var _cancelPreviewOpen: null
  property var _inheritedPreview: null
  property var _previewGeneration: null
  property bool _constructed: false
  readonly property var _sharedPreviewBase: base && base.settingsPreviewOwner ? base.settingsPreviewOwner.baseScope : null
  readonly property bool settingsReady: !_retired && (placement ? runtime !== null && runtime.ready && !_placementReplaced : !!base?.settingsReady)
  readonly property string settingsError: _openError || (_placementReplaced || (_retired && placement) ? "overlay-identity" : (runtime ? runtime.error : ""))
  readonly property var pluginSettings: placement ? (runtime && !_placementReplaced && !_retired ? runtime.values : null) : base?.pluginSettings ?? null
  readonly property var settingsView: placement ? settingsPreviewOwner.values : base?.settingsView ?? null
  readonly property var settingsReadOwner: placement ? settingsPreviewOwner.readOwner : base?.settingsReadOwner ?? null
  function readContextValues(source) {
    var owner = root.base ? root.base.settingsOwner : null;
    return Read.values(source, owner && !owner.closed && owner.store ? owner.store.settingsKeys : [], function (value) {
      return Settings.store.copyValue(value);
    });
  }
  readonly property var settingsContext: Read.context(_lifetime, function () {
    return root.readContextValues(root.settingsView);
  }, function () {
    return root.readContextValues(root.pluginSettings);
  }, function () {
    return !root._placementReplaced && !root._retired && Service.getPluginAPI(root.pluginId) === root.base && root.settingsReady;
  })
  // Feedback belongs to the mounted view's revision, not to an open settings overlay.
  function _feedbackCurrent(): bool {
    return !_placementReplaced && !_retired && !_openError && (base?._feedbackCurrent() ?? false);
  }

  readonly property PluginDetachedFeedback _detachedFeedback: PluginDetachedFeedback {
    owner: root
    revision: root.base
    pluginId: root.pluginId
    ownerCurrent: root._feedbackCurrent
  }

  property PluginSettingsPreview settingsPreviewOwner: PluginSettingsPreview {
    draftFactory: function () {
      return root.createSettingsEditor();
    }
    sourceValue: root._inheritedPreview && root._inheritedPreview.ready ? root._inheritedPreview.values : root.pluginSettings
    sourceReadOwner: root._inheritedPreview && root._inheritedPreview.ready ? root._inheritedPreview : root.runtime
    currentOwner: function () {
      return root.settingsReady && root.runtime ? root.runtime.placementToken : null;
    }
  }

  function createSettingsPreview(editor) {
    if (!placement)
      return base?.createSettingsPreview(editor);
    return settingsPreviewOwner.open(editor);
  }

  function _refreshPreviewView() {
    if (!_constructed || !placement)
      return;
    var token = {};
    var lifetime = _lifetime;
    _previewGeneration = token;
    if (_cancelPreviewOpen) {
      _cancelPreviewOpen();
      _cancelPreviewOpen = null;
    }
    if (_inheritedPreview) {
      _inheritedPreview.detach();
      _inheritedPreview = null;
    }
    if (!_sharedPreviewBase || _placementReplaced || _retired)
      return;
    _cancelPreviewOpen = PluginInstances.openPreviewView(base, placement, _sharedPreviewBase, function (result) {
      if (!lifetime.alive || root._previewGeneration !== token) {
        if (result.editor)
          result.editor.detach();
        return;
      }
      if (result.status === "opened")
        root._inheritedPreview = result.editor;
    });
  }
  on_SharedPreviewBaseChanged: _refreshPreviewView()
  on_RetiredChanged: _refreshPreviewView()

  Component.onCompleted: {
    if (!placement)
      return;
    _constructed = true;
    var lifetime = _lifetime;
    _cancelOpen = PluginInstances.openRuntime(base, placement, function (result) {
      if (!lifetime.alive) {
        if (result.editor)
          result.editor.detach();
        return;
      }
      if (result.status === "opened") {
        root._placementToken = result.editor.placementToken;
        root.runtime = result.editor;
      } else
        root._openError = result.error?.code || "overlay-open";
    });
    _refreshPreviewView();
  }
  Component.onDestruction: {
    _lifetime.alive = false;
    if (_cancelOpen)
      _cancelOpen();
    if (_cancelPreviewOpen)
      _cancelPreviewOpen();
    if (_inheritedPreview)
      _inheritedPreview.detach();
    if (runtime)
      runtime.detach();
  }

  // Stores only the values that differ from the plugin settings, in this
  // placement's entry. The plugin settings file is never written.
  function saveSettings(callback) {
    if (!placement)
      return base?.saveSettings(callback);
    return Service.savePluginSettings(root, runtime, callback);
  }

  // Drops every instance override of this placement.
  function resetSettings(callback) {
    var editor = createSettingsEditor();
    if (!editor) {
      var lifetime = _lifetime;
      Qt.callLater(function () {
        if (lifetime.alive && typeof callback === "function")
          callback({
                     status: "failed",
                     refreshState: "not_refreshed",
                     error: {
                       code: "overlay-owner"
                     }
                   });
      });
      return false;
    }
    editor.whenReady(function (opened) {
      if (opened.status !== "opened") {
        editor.discard();
        if (typeof callback === "function")
          callback(opened);
        return;
      }
      editor.resetOverrides(function (result) {
        // Only current acknowledged success closes this one-shot editor.
        // Failed/stale work stays owned by the returned editor for retry.
        if (result.status !== "failed" && result.refreshState === "current")
          editor.discard();
        if (typeof callback === "function")
          callback(result);
      });
    });
    return editor;
  }

  function createSettingsEditor(fieldIntent) {
    if (!placement)
      return base?.createSettingsEditor(fieldIntent);
    if (_placementReplaced || _retired || _openError)
      return null;
    return PluginInstances.createSettingsEditor(pluginId, placement, base, fieldIntent === true);
  }

  function layoutFor(item: Item): var {
    return ViewLayout.layoutFor(item);
  }

  function barPlacementFor(screenName: string): var {
    return base?.barPlacementFor(screenName);
  }

  function showContextMenu(item: Item, itemsOrBuilder, onTriggered, options): bool {
    return ViewLayout.showContextMenu(root, item, itemsOrBuilder, onTriggered, options);
  }

  function openSettings(item: Item, options = null): bool {
    return ViewLayout.openSettings(root, item, options);
  }

  function showToast(item: Item, request): bool {
    return ViewLayout.showToast(root, item, request, _detachedFeedback);
  }

  function showTooltip(item: Item, content, options = null): bool {
    return ViewLayout.showTooltip(root, item, content, options, _detachedFeedback);
  }

  function updateTooltip(item: Item, content, anchor = null): bool {
    return ViewLayout.updateTooltip(root, item, content, anchor, _detachedFeedback);
  }

  function hideTooltip(item: Item, anchor = null, options = null): bool {
    return ViewLayout.hideTooltip(root, item, anchor, options, _detachedFeedback);
  }

  function _ownLauncherQuery(): var {
    return base?._ownLauncherQuery?.();
  }

  function requestShellPanel(item: Item, destination: string, options): bool {
    return ViewLayout.requestShellPanel(root, item, destination, options, _detachedFeedback);
  }

  function isShellPanelOpen(item: Item, destination: string): bool {
    return ViewLayout.isShellPanelOpen(root, item, destination, _detachedFeedback);
  }

  function requestLauncher(item: Item, request, onClosed = undefined): bool {
    return ViewLayout.requestLauncher(root, item, request, onClosed, _detachedFeedback);
  }

  function prepareCapture(item: Item, callback): bool {
    return ViewLayout.prepareCapture(root, item, callback, _detachedFeedback);
  }

  function requestCalendarMonth(item: Item, options, callback): bool {
    return ViewLayout.requestCalendarMonth(root, item, options, callback);
  }

  function openPanel(screen, buttonItem) {
    return Service.invokePluginPanel(pluginId, "open", screen, buttonItem, root);
  }

  function togglePanel(screen, buttonItem) {
    return Service.invokePluginPanel(pluginId, "toggle", screen, buttonItem, root);
  }

  function closePanel(screen) {
    return Service.invokePluginPanel(pluginId, "close", screen, null, root);
  }
}
