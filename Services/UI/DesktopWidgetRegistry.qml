pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import "../../Helpers/DesktopWidgetGeometry.js" as Geometry
import "../../Helpers/RecordListEditor.js" as Lists
import "../../Helpers/SectionWidgetCommands.js" as SectionCommands
import qs.Commons
import qs.Modules.DesktopWidgets.Widgets
import qs.Services.Plugins
import qs.Services.Theming
import qs.Services.UI

Singleton {
  id: root

  // Transient state - not persisted, resets on shell restart
  property bool editMode: false

  // Legacy layouts remain under their original record addresses. This key is
  // for a new main layout when there is no connector record to adopt.
  readonly property string _mainRole: "@main"
  property string _legacyMain: ""
  property string _logicalMainScreen: ""

  function _isBuiltIn(name) {
    return /^(eDP|LVDS|DSI)(-|$)/i.test(name);
  }

  // Legacy settings did not record a primary. Prefer the built-in panel's
  // saved layout, or the first saved layout when no panel can be identified.
  // Use the same attribution on a cold start with the lid already closed.
  function _rememberMain() {
    if (_legacyMain || !Settings.isLoaded || Quickshell.screens.length === 0)
      return;
    const monitors = Settings.data.desktopWidgets.monitorWidgets || [];
    const forPanel = monitors.find(monitor => _isBuiltIn(monitor.name));
    const first = forPanel || monitors.find(monitor => monitor.name && monitor.name !== _mainRole);
    if (first)
      _legacyMain = first.name;
    else if (Quickshell.screens.length > 1)
      _legacyMain = Quickshell.screens[0].name;
  }

  Connections {
    target: Settings
    function onIsLoadedChanged() {
      root._rememberMain();
    }
  }
  Connections {
    target: Quickshell
    function onScreensChanged() {
      root._rememberMain();
    }
  }

  function ownerForScreen(screenName: string): string {
    if (!screenName)
      return "";
    const screens = Quickshell.screens;
    const monitors = Settings.data.desktopWidgets.monitorWidgets || [];
    const hasMainRole = monitors.some(monitor => monitor.name === _mainRole);
    if (screens.length === 1 && screens[0].name === screenName) {
      return hasMainRole ? _mainRole : (_legacyMain || _mainRole);
    }
    if (hasMainRole) {
      // Never cover a previously saved connector layout. In a mixed profile,
      // the connector records are secondary, not candidates for the main role.
      const unclaimed = Array.from(screens, screen => screen.name).filter(name => !monitors.some(monitor => monitor.name === name));
      const main = unclaimed.find(name => name === _logicalMainScreen) || unclaimed.find(_isBuiltIn) || unclaimed[0];
      if (main === screenName)
        return _mainRole;
    }
    return screenName;
  }

  // Signal emitted when plugin widgets are registered/unregistered
  signal pluginWidgetRegistryUpdated

  // Component definitions
  readonly property PluginThemeSource.Values coreTheme: Service.nativeTheme
  property Component clockComponent: Component {
    DesktopClock {
      theme: root.coreTheme
    }
  }
  property Component mediaPlayerComponent: Component {
    DesktopMediaPlayer {
      theme: root.coreTheme
    }
  }
  property Component weatherComponent: Component {
    DesktopWeather {
      theme: root.coreTheme
    }
  }
  property Component systemStatComponent: Component {
    DesktopSystemStat {
      theme: root.coreTheme
    }
  }
  property Component audioVisualizerComponent: Component {
    DesktopAudioVisualizer {
      theme: root.coreTheme
    }
  }
  property Component appShortcutComponent: Component {
    DesktopAppShortcut {
      theme: root.coreTheme
    }
  }

  // Widget registry object mapping widget names to components
  // Created in Component.onCompleted to ensure Components are ready
  property var widgets: ({})

  // Explicit URLs for core widgets. Inline Component.url returns the parent
  // file's URL, so we need these for Loader.setSource() with initial properties.
  // Plugin widgets use their Component.url directly (loaded from actual files).
  readonly property string _widgetsDir: Quickshell.shellDir + "/Modules/DesktopWidgets/Widgets/"
  property var widgetUrls: ({})

  Component.onCompleted: {
    _rememberMain();
    // Initialize widgets object after Components are ready
    var widgetsObj = {};
    widgetsObj["Clock"] = clockComponent;
    widgetsObj["MediaPlayer"] = mediaPlayerComponent;
    widgetsObj["Weather"] = weatherComponent;
    widgetsObj["SystemStat"] = systemStatComponent;
    widgetsObj["AudioVisualizer"] = audioVisualizerComponent;
    widgetsObj["AppShortcut"] = appShortcutComponent;
    widgets = widgetsObj;

    var urlsObj = {};
    urlsObj["Clock"] = _widgetsDir + "DesktopClock.qml";
    urlsObj["MediaPlayer"] = _widgetsDir + "DesktopMediaPlayer.qml";
    urlsObj["Weather"] = _widgetsDir + "DesktopWeather.qml";
    urlsObj["SystemStat"] = _widgetsDir + "DesktopSystemStat.qml";
    urlsObj["AudioVisualizer"] = _widgetsDir + "DesktopAudioVisualizer.qml";
    urlsObj["AppShortcut"] = _widgetsDir + "DesktopAppShortcut.qml";
    widgetUrls = urlsObj;

    Logger.i("DesktopWidgetRegistry", "Service started");
  }

  property var widgetSettingsMap: ({
                                     "Clock": "WidgetSettings/ClockSettings.qml",
                                     "MediaPlayer": "WidgetSettings/MediaPlayerSettings.qml",
                                     "Weather": "WidgetSettings/WeatherSettings.qml",
                                     "SystemStat": "WidgetSettings/SystemStatSettings.qml",
                                     "AudioVisualizer": "WidgetSettings/AudioVisualizerSettings.qml",
                                     "AppShortcut": "WidgetSettings/AppShortcutSettings.qml"
                                   })

  property var widgetMetadata: ({
                                  "Clock": {
                                    "showBackground": true,
                                    "roundedCorners": true,
                                    "clockStyle": "digital",
                                    "clockColor": "none",
                                    "useCustomFont": false,
                                    "customFont": "",
                                    "format": "HH:mm\\nd MMMM yyyy"
                                  },
                                  "MediaPlayer": {
                                    "showBackground": true,
                                    "roundedCorners": true,
                                    "visualizerType": "linear",
                                    "hideMode": "visible",
                                    "showButtons": true,
                                    "showAlbumArt": true,
                                    "showVisualizer": true
                                  },
                                  "Weather": {
                                    "showBackground": true,
                                    "roundedCorners": true
                                  },
                                  "SystemStat": {
                                    "showBackground": true,
                                    "roundedCorners": true,
                                    "statType": "CPU",
                                    "diskPath": "/",
                                    "layout": "bottom"
                                  },
                                  "AudioVisualizer": {
                                    "showBackground": true,
                                    "roundedCorners": true,
                                    "width": 320,
                                    "height": 72,
                                    "visualizerType": "linear",
                                    "hideWhenIdle": false,
                                    "colorName": "primary"
                                  },
                                  "AppShortcut": {
                                    "showBackground": false,
                                    "roundedCorners": true,
                                    "appId": "",
                                    "customLabel": "",
                                    "showLabel": false,
                                    "singleClick": true,
                                    "environmentVars": [],
                                    "params": [],
                                    "iconSource": "",
                                    "iconType": "auto"
                                  }
                                })

  property var cpuIntensiveWidgets: ["SystemStat", "AudioVisualizer"]

  // Plugin widget storage (mirroring BarWidgetRegistry pattern)
  property var _pluginSelections: ({})
  property var pluginWidgetMetadata: ({})

  function init() {
    Logger.i("DesktopWidgetRegistry", "Service started");
  }

  // Helper function to get widget component by name
  function getWidget(id) {
    return widgets[id] || null;
  }

  // Helper function to check if widget exists
  function hasWidget(id) {
    return id in widgets;
  }

  // Get list of available widget ids
  function getAvailableWidgets() {
    var keys = Object.keys(widgets);
    Logger.d("DesktopWidgetRegistry", "getAvailableWidgets() called, returning:", keys);
    return keys;
  }

  // Helper function to check if widget has user settings
  function widgetHasUserSettings(id) {
    return widgetMetadata[id] !== undefined;
  }

  function isCpuIntensive(id) {
    if (pluginWidgetMetadata[id]?.cpuIntensive)
      return true;
    return cpuIntensiveWidgets.indexOf(id) >= 0;
  }

  // Check if a widget is a plugin widget
  function isPluginWidget(id) {
    return id.startsWith("plugin:");
  }

  // Get list of plugin widget IDs
  function getPluginWidgets() {
    return Object.keys(_pluginSelections);
  }

  // Get display name for a widget ID
  function getWidgetDisplayName(widgetId) {
    if (widgetId.startsWith("plugin:")) {
      var pluginId = widgetId.replace("plugin:", "");
      var manifest = Registry.getPluginManifest(pluginId);
      return manifest ? manifest.name : pluginId;
    }
    // Core widgets - return as-is (Clock, MediaPlayer, Weather, SystemStat)
    return widgetId;
  }

  // Register a plugin desktop widget
  function registerPluginWidget(pluginId, component, metadata) {
    return registerPluginSelection(pluginId, {
                                     component,
                                     revisionId: null
                                   }, metadata);
  }

  function getPluginSelection(id) {
    return _pluginSelections[id] ?? null;
  }

  function registerPluginSelection(pluginId, selection, metadata) {
    if (!pluginId || !selection?.component) {
      Logger.e("DesktopWidgetRegistry", "Cannot register plugin widget: invalid parameters");
      return false;
    }

    var widgetId = "plugin:" + pluginId;

    // Create new objects to trigger QML property change detection.
    // Metadata is assigned before the component map.
    var newPluginMetadata = Object.assign({}, pluginWidgetMetadata);
    newPluginMetadata[widgetId] = metadata || {};
    pluginWidgetMetadata = newPluginMetadata;

    var newMetadata = Object.assign({}, widgetMetadata);
    newMetadata[widgetId] = Object.assign({}, {
                                            "showBackground": true
                                          }, metadata || {});
    widgetMetadata = newMetadata;

    var newPluginSelections = Object.assign({}, _pluginSelections);
    newPluginSelections[widgetId] = selection;
    _pluginSelections = newPluginSelections;

    // Also add to main widgets object for unified access - reassign to trigger change
    var newWidgets = Object.assign({}, widgets);
    newWidgets[widgetId] = selection.component;
    widgets = newWidgets;

    Logger.i("DesktopWidgetRegistry", "Registered plugin widget:", widgetId);
    root.pluginWidgetRegistryUpdated();
    return true;
  }

  // Unregister a plugin desktop widget
  function unregisterPluginWidget(pluginId) {
    var widgetId = "plugin:" + pluginId;

    if (!_pluginSelections[widgetId]) {
      Logger.w("DesktopWidgetRegistry", "Plugin widget not registered:", widgetId);
      return false;
    }

    // Create new objects without the widget to trigger QML property change detection.
    // Metadata is assigned before the component map.
    var newPluginMetadata = Object.assign({}, pluginWidgetMetadata);
    delete newPluginMetadata[widgetId];
    pluginWidgetMetadata = newPluginMetadata;

    var newMetadata = Object.assign({}, widgetMetadata);
    delete newMetadata[widgetId];
    widgetMetadata = newMetadata;

    var newPluginSelections = Object.assign({}, _pluginSelections);
    delete newPluginSelections[widgetId];
    _pluginSelections = newPluginSelections;

    var newWidgets = Object.assign({}, widgets);
    delete newWidgets[widgetId];
    widgets = newWidgets;

    Logger.i("DesktopWidgetRegistry", "Unregistered plugin widget:", widgetId);
    root.pluginWidgetRegistryUpdated();
    return true;
  }

  function getWidgetsForMonitor(monitorName) {
    var monitors = Settings.data.desktopWidgets.monitorWidgets;
    for (var i = 0; i < monitors.length; ++i) {
      if (monitors[i].name === monitorName)
        return monitors[i].widgets || [];
    }
    return [];
  }

  function _widgetAddress(monitorName) {
    return [
          {
            field: "name",
            equals: monitorName
          },
          {
            key: "widgets"
          }
        ];
  }

  function _createListEditor(path, address, additionalLists) {
    return Settings.createRecordListEditor(path, address, additionalLists, {
                                             ensure: true
                                           });
  }

  // Version 65's placement migration requires a measured desktop mount. The
  // list editor fences these measurements against the captured owner/rows;
  // the settings worker itself has no knowledge of connected outputs.
  function migrateMountedPlacement(owner, output, measurements, viewport) {
    if (root.placementMigrationBlocked || !Settings.isLoaded || owner !== root.ownerForScreen(output) || !Geometry.legacyMountValid(owner, output, measurements, viewport))
      return false;
    const edits = Geometry.legacyPlacementEdits(measurements, viewport);
    if (edits.length === 0)
      return false;
    const path = ["desktopWidgets", "monitorWidgets"];
    const commands = Settings.createRecordListEditor(path, root._widgetAddress(owner));
    if (!commands)
      return false;
    // These positions were measured from the rows on screen. Behind another edit
    // they may already be old; the mount after that edit measures again.
    if (commands.waited) {
      commands.detach();
      return false;
    }
    if (commands.initialValue.length !== measurements.length || edits.some(edit => Lists.stamp(commands.initialValue[edit.index]) !== Lists.stamp(measurements[edit.index].row))) {
      commands.detach();
      return false;
    }
    return commands.submit(edits, function (result) {
      commands.detach();
      if (result.status === "admitted" && result.refreshState === "current")
        Settings.saveSelected([path], function (receipt) {
          if (receipt.status === "failed")
            Logger.e("DesktopWidgetRegistry", "Could not save migrated desktop widget placement:", owner, receipt.error?.code || "settings-save");
        });
    });
  }

  // New rows are explicit input. Existing rows only cross field/transfer commands.
  function addWidget(monitorName, widgetData, callback) {
    const mainScreen = monitorName === _mainRole && Quickshell.screens.length === 1 ? Quickshell.screens[0].name : "";
    var commands = root._createListEditor(["desktopWidgets", "monitorWidgets"], root._widgetAddress(monitorName));
    if (!commands)
      return false;
    var added = Settings.store.copyValue(widgetData);
    var index = -1;
    return commands.submit(function (rows) {
      index = rows.length;
      return [
            {
              op: "insert",
              index: index,
              value: added
            }
          ];
    }, function (result) {
      commands.detach();
      if (index === 0 && mainScreen && result.status === "admitted" && result.refreshState === "current")
        root._logicalMainScreen = mainScreen;
      if (typeof callback === "function")
        callback(result, index);
    });
  }

  function captureWidgetInteraction(monitorName, index, monitorNames) {
    var names = [monitorName].concat(monitorNames || []).filter(function (name, i, all) {
      return all.indexOf(name) === i;
    });
    var sections = names.map(function (name) {
      return {
        id: name,
        path: ["desktopWidgets", "monitorWidgets"],
        listAddress: root._widgetAddress(name),
        ensure: true,
        length: root.getWidgetsForMonitor(name).length
      };
    });
    const pos = Geometry.position(100, 100, Settings.data.desktopWidgets.gridSnap, 0, 0, Infinity, Infinity);
    return SectionCommands.capture({
                                     sections: sections,
                                     createEditor: root._createListEditor,
                                     transferFields: {
                                       x: pos.x,
                                       y: pos.y,
                                       scale: 1.0
                                     },
                                     transferUnsetFields: ["screenPlacement"],
                                     later: function (callback) {
                                       Qt.callLater(callback);
                                     },
                                     onChanged: function () {}
                                   }, monitorName, index);
  }

  // Every monitor publishes the same leaf. Give an admitted placement gesture
  // first use of its press-time capture; a drop writes its own anchor. Keep the
  // hold through the save even if publication replaces the delegate.
  property int _placementGestures: 0
  readonly property bool placementMigrationBlocked: settingsEditing || _placementGestures > 0

  function capturePlacementGesture(monitorName, index) {
    const editor = root.createWidgetSettingsEditor(monitorName, index);
    if (!editor)
      return null;
    let submitted = false;
    let released = false;
    root._placementGestures++;
    function release() {
      if (released)
        return;
      released = true;
      editor.detach();
      root._placementGestures--;
    }
    return {
      submit: function (fields) {
        if (submitted || released)
          return false;
        submitted = true;
        const accepted = root.updateWidgetData(monitorName, index, fields, release, editor);
        if (!accepted)
          release();
        return accepted;
      },
      cancel: function () {
        if (!submitted)
          release();
      }
    };
  }

  // Retain this editor through component loading, saves, Retry and close cleanup.
  function createWidgetSettingsEditor(monitorName, index) {
    var ownerPath = ["desktopWidgets", "monitorWidgets"];
    var commands = Settings.createRecordListEditor(ownerPath, root._widgetAddress(monitorName));
    if (!commands || !Number.isSafeInteger(index) || index < 0 || index >= commands.initialValue.length) {
      if (commands)
        commands.detach();
      return null;
    }
    function setField(key, value) {
      return {
        op: "set",
        index: index,
        field: key,
        value: value
      };
    }
    function submitAndSave(edits, callback) {
      return commands.submit(edits, function (result) {
        if (result.status === "admitted" && result.refreshState === "current") {
          Settings.saveSelected([ownerPath], callback);
        } else if (typeof callback === "function") {
          callback({
                     status: "failed",
                     error: result.error || {
                       code: "list-edit-conflict"
                     }
                   });
        }
      });
    }
    return {
      layoutOwner: monitorName,
      initialValue: Settings.store.copyValue(commands.initialValue[index]),
      submit: function (fields, callback) {
        var edits = fields && typeof fields === "object" && !Array.isArray(fields) ? Object.keys(fields).filter(function (key) {
          return key !== "id";
        }).map(function (key) {
          return setField(key, fields[key]);
        }) : [];
        return submitAndSave(edits, callback);
      },
      resetPlacement: function (position, callback) {
        const edits = [setField("x", position.x), setField("y", position.y), setField("scale", 1)];
        // The mounted widget will anchor from its actual reset footprint, not
        // the prior scale or a prediction about a plugin's implicit size.
        if (Object.prototype.hasOwnProperty.call(commands.initialValue[index], "screenPlacement"))
          edits.push({
                       op: "unset",
                       index: index,
                       field: "screenPlacement"
                     });
        return submitAndSave(edits, callback);
      },
      removeIfUnassigned: function (callback) {
        var row = commands.initialValue[index];
        if (!row || row.id !== "AppShortcut" || row.appId)
          return false;
        // The command fence, not a later row lookup, decides whether cleanup is safe.
        return commands.submit([
                                 {
                                   op: "remove",
                                   index: index
                                 }
                               ], callback);
      },
      detach: function () {
        commands.detach();
      }
    };
  }

  function updateWidgetData(monitorName, widgetIndex, properties, callback, capturedEditor) {
    var editor = capturedEditor || root.createWidgetSettingsEditor(monitorName, widgetIndex);
    if (!editor)
      return false;
    return editor.submit(properties, function (result) {
      if (!capturedEditor)
        editor.detach();
      if (typeof callback === "function")
        callback(result);
    });
  }

  property var currentSettingsDialog: null
  property bool _settingsOpening: false
  readonly property bool settingsEditing: _settingsOpening || currentSettingsDialog !== null

  function openWidgetSettings(screen, widgetIndex, widgetId, widgetData, onCloseCallback, anchorX, anchorY, anchorW, anchorH, capturedEditor, presentationHost) {
    // Capture before any presentation refusal: insert-and-open callers also
    // need their row's cleanup owner when they did not inject an editor.
    var editor = capturedEditor || (widgetId && screen ? root.createWidgetSettingsEditor(root.ownerForScreen(screen.name), widgetIndex) : null);
    var editorReleased = false;
    function releaseEditor(value) {
      if (!value || editorReleased)
        return;
      editorReleased = true;
      try {
        if (typeof onCloseCallback === "function")
          onCloseCallback(screen, widgetIndex, widgetId, value);
      } finally {
        value.detach();
      }
    }
    function refused(value) {
      releaseEditor(value);
      return false;
    }
    if (!widgetId || !screen || !editor) {
      return refused(editor);
    }

    if (root.settingsEditing) {
      if (root.currentSettingsDialog)
        root.currentSettingsDialog.forceActiveFocus();
      return refused(editor);
    }

    var hasSettings = false;
    var genericManifest = null;
    var genericApi = null;
    var genericEditor = null;
    if (root.isPluginWidget(widgetId)) {
      var pluginId = widgetId.replace("plugin:", "");
      var manifest = Registry.getPluginManifest(pluginId);
      if (manifest && manifest.entryPoints && (manifest.entryPoints.desktopWidgetSettings || manifest.entryPoints.settings)) {
        hasSettings = true;
        if (!manifest.entryPoints.desktopWidgetSettings) {
          genericManifest = manifest;
          genericApi = PluginInstances.apiFor(pluginId, {
                                                kind: "desktop",
                                                screenName: editor.layoutOwner,
                                                index: widgetIndex
                                              });
          // Native selection begins before component loading or any callback.
          genericEditor = genericApi ? genericApi.createSettingsEditor(true) : null;
          if (!genericEditor)
            return refused(editor);
        }
      }
    } else {
      hasSettings = root.widgetSettingsMap[widgetId] !== undefined;
    }

    if (!hasSettings) {
      Logger.w("DesktopWidgetRegistry", "Widget does not have settings:", widgetId);
      return refused(editor);
    }

    // A composed menu already owns a screen-local host, even where legacy menus are unavailable.
    var popupMenuWindow = presentationHost ?? PanelService.getPopupMenuWindow(screen);
    if (!popupMenuWindow) {
      if (genericEditor)
        genericEditor.release();
      Logger.e("DesktopWidgetRegistry", "No popup menu window found for screen");
      return refused(editor);
    }

    if (popupMenuWindow.close() === false) {
      if (genericEditor)
        genericEditor.release();
      return refused(editor);
    }
    var generation = popupMenuWindow.requestPresentation();

    root._settingsOpening = true;
    var component = Qt.createComponent(Quickshell.shellDir + (genericManifest ? "/Widgets/NPluginSettingsPopup.qml" : "/Modules/Panels/Settings/DesktopWidgets/DesktopWidgetSettingsDialog.qml"));

    function instantiateAndOpen() {
      var dialogProps = genericManifest ? {
                                            screen: screen
                                          } : {
        "widgetIndex": widgetIndex,
        "widgetData": editor.initialValue,
        "settingsEditor": editor,
        "widgetId": widgetId,
        "sectionId": screen.name,
        "screen": screen
      };
      if (!genericManifest && Number.isFinite(anchorX)) {
        dialogProps.hasAnchor = true;
        dialogProps.anchorX = anchorX;
        dialogProps.anchorY = anchorY !== undefined ? anchorY : 0;
        dialogProps.anchorW = anchorW !== undefined ? anchorW : 0;
        dialogProps.anchorH = anchorH !== undefined ? anchorH : 0;
      }
      var dialog = component.createObject(popupMenuWindow.dialogParent, dialogProps);
      if (dialog) {
        if (popupMenuWindow.showDialog(dialog, generation) === false) {
          if (genericEditor)
            genericEditor.release();
          dialog.destroy();
          refused(editor);
          root._settingsOpening = false;
          return;
        }
        root.currentSettingsDialog = dialog;
        root._settingsOpening = false;
        function finish() {
          dialog.destroy();
          try {
            releaseEditor(editor);
          } finally {
            if (root.currentSettingsDialog === dialog)
              root.currentSettingsDialog = null;
          }
        }
        if (genericManifest) {
          dialog.presentationClosed.connect(finish);
          dialog.openInstanceSettings(genericManifest, genericApi, "settings", genericEditor);
        } else {
          dialog.closed.connect(finish);
          dialog.open();
        }
      } else {
        if (genericEditor)
          genericEditor.release();
        refused(editor);
        root._settingsOpening = false;
        Logger.e("DesktopWidgetRegistry", "Failed to create widget settings dialog");
      }
    }

    if (component.status === Component.Ready) {
      instantiateAndOpen();
    } else if (component.status === Component.Error) {
      if (genericEditor)
        genericEditor.release();
      refused(editor);
      root._settingsOpening = false;
      Logger.e("DesktopWidgetRegistry", "Error loading settings dialog component:", component.errorString());
    } else {
      component.statusChanged.connect(() => {
        if (component.status === Component.Ready) {
          instantiateAndOpen();
        } else if (component.status === Component.Error) {
          if (genericEditor)
            genericEditor.release();
          refused(editor);
          root._settingsOpening = false;
          Logger.e("DesktopWidgetRegistry", "Error loading settings dialog component:", component.errorString());
        }
      });
    }
  }
}
