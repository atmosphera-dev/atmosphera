import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts
import Quickshell
import "../../../../Helpers/ViewportGeometry.js" as Viewport
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

Popup {
  id: root
  property var feedback: null
  property Item feedbackOrigin: null
  readonly property var tooltipApi: feedback || screen ? popupFeedback : null

  PluginViewFeedback {
    id: popupFeedback
    view: root.contentItem
    api: root
    screen: root.feedback?.screen ?? root.screen
    available: root.visible && (!root.feedback || root.feedback.current)
  }

  property int widgetIndex: -1
  property var widgetData: null
  property string widgetId: ""
  property string sectionId: "" // Not used for desktop widgets, but required by NSectionEditor
  property var screen: null
  property bool barIsVertical: false
  property var settingsEditor: null
  readonly property bool saveBusy: liveEdits.busy
  readonly property bool saveFailed: liveEdits.failed
  readonly property bool settingsDirty: liveEdits.dirty
  readonly property bool discardPending: discardDialog.visible
  property var settingsCache: ({})
  // Plugin settings page currently loaded through PluginLoader (empty for core pages)
  property string _pluginEntry: ""
  property bool _pluginLoading: false
  property var _releasePluginPresentation: null
  property string _retiringPlugin: ""

  function _finishPluginPresentation() {
    if (_pluginEntry) {
      settingsLoader.clearPage();
      _pluginLoading = false;
      _pluginEntry = "";
    }
    const release = _releasePluginPresentation;
    _releasePluginPresentation = null;
    _retiringPlugin = "";
    if (release)
      release();
  }

  onVisibleChanged: popupFeedback.generation = (popupFeedback.generation ?? 0) + 1
  onClosed: _finishPluginPresentation()
  Component.onDestruction: {
    if (_releasePluginPresentation)
      _releasePluginPresentation();
  }
  onSaveBusyChanged: {
    if (!saveBusy && !saveFailed && _retiringPlugin && visible)
      requestClose();
  }
  // Optional anchor rect — if set, dialog positions itself beside this rect
  // (so it doesn't cover the widget being edited).
  property real anchorX: -1
  property real anchorY: -1
  property real anchorW: 0
  property real anchorH: 0
  property bool hasAnchor: anchorX >= 0

  readonly property real maxHeight: (screen ? screen.height : (parent ? parent.height : 800)) * 0.8

  signal updateWidgetSettings(string section, int index, var settings)
  signal settingsSaveCompleted(var result)

  width: Math.max(content.implicitWidth + padding * 2, 500)
  height: Math.min(content.implicitHeight + padding * 2, maxHeight)
  padding: Style.marginXL
  modal: true
  closePolicy: Popup.NoAutoClose
  dim: false

  // Position: if anchor rect is set, place beside the widget without covering it.
  // Try right → left → above → below → clamped fallback.
  readonly property real _parentW: parent ? parent.width : 0
  readonly property real _parentH: parent ? parent.height : 0
  readonly property real _gap: Style.marginM

  // Preferred candidate positions computed once per size/anchor change
  readonly property var _positioned: positionDialog()

  function positionDialog() {
    if (!root.hasAnchor) {
      // No anchor — center in parent
      return {
        "x": Math.round((_parentW - width) / 2),
        "y": Math.round((_parentH - height) / 2)
      };
    }

    var minX = Style.marginM;
    var maxX = _parentW - width - Style.marginM;
    var minY = Style.marginM;
    var maxY = _parentH - height - Style.marginM;
    const anchor = Viewport.fitViewportRect(Qt.rect(root.anchorX, root.anchorY, root.anchorW, root.anchorH), Qt.size(_parentW, _parentH), {
                                              policy: "recover"
                                            });

    // Try right of widget
    var rx = anchor.x + anchor.width + _gap;
    if (rx + width <= _parentW - Style.marginM) {
      var ry = Math.max(minY, Math.min(anchor.y, maxY));
      return {
        "x": rx,
        "y": ry
      };
    }

    // Try left of widget
    var lx = anchor.x - width - _gap;
    if (lx >= Style.marginM) {
      var ly = Math.max(minY, Math.min(anchor.y, maxY));
      return {
        "x": lx,
        "y": ly
      };
    }

    // Try below widget
    var by = anchor.y + anchor.height + _gap;
    if (by + height <= _parentH - Style.marginM) {
      var bx = Math.max(minX, Math.min(anchor.x, maxX));
      return {
        "x": bx,
        "y": by
      };
    }

    // Try above widget
    var ay = anchor.y - height - _gap;
    if (ay >= Style.marginM) {
      var ax = Math.max(minX, Math.min(anchor.x, maxX));
      return {
        "x": ax,
        "y": ay
      };
    }

    // Fallback — no space to avoid covering. Clamp on-screen.
    return {
      "x": Math.max(minX, Math.min(anchor.x, maxX)),
      "y": Math.max(minY, Math.min(anchor.y, maxY))
    };
  }

  x: _positioned.x
  y: _positioned.y

  onOpened: {
    if (widgetData && widgetId && !settingsLoader.item && !_pluginLoading) {
      loadWidgetSettings();
    }
    forceActiveFocus();
  }

  background: Rectangle {
    id: bgRect
    color: AtmoColor.mSurface
    radius: Style.radiusL
    border.color: AtmoColor.mPrimary
    border.width: Style.borderM
  }

  contentItem: FocusScope {
    id: focusScope
    focus: true

    ColumnLayout {
      id: content
      anchors.fill: parent
      spacing: Style.marginM

      RowLayout {
        id: titleRow
        Layout.fillWidth: true
        Layout.preferredHeight: implicitHeight

        NText {
          text: I18n.tr("system.widget-settings-title", {
                          "widget": DesktopWidgetRegistry.getWidgetDisplayName(root.widgetId)
                        })
          pointSize: Style.fontSizeL
          font.weight: Style.fontWeightBold
          color: AtmoColor.mPrimary
          Layout.fillWidth: true
        }

        AtmoIconButton {
          tooltipApi: root.tooltipApi
          icon: Icon.close
          tooltipText: I18n.tr("common.close")
          visible: !root.saveBusy
          onClicked: saveAndClose()
        }
      }

      Rectangle {
        id: separator
        Layout.fillWidth: true
        Layout.preferredHeight: 1
        color: AtmoColor.mOutline
      }

      RowLayout {
        visible: root.saveFailed
        Layout.fillWidth: true
        NText {
          text: I18n.tr("common.editor-save-failed")
          color: AtmoColor.mError
          wrapMode: Text.WordWrap
          Layout.fillWidth: true
        }
        NButton {
          text: I18n.tr("common.discard")
          visible: !root.saveBusy
          onClicked: root.requestDiscard()
        }
      }

      // Scrollable settings area
      NScrollView {
        id: scrollView
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 100
        gradientColor: AtmoColor.mSurface

        ColumnLayout {
          width: scrollView.availableWidth
          spacing: Style.marginM

          NPluginSettingsPageLoader {
            id: settingsLoader
            Layout.fillWidth: true
            Layout.preferredWidth: 500
            onLoaded: {
              if (!root._pluginEntry)
                focusPage(item);
            }

            function focusPage(page) {
              Qt.callLater(() => {
                if (item !== page || !root.visible)
                  return;
                var firstInput = findFirstFocusable(page);
                (firstInput || focusScope).forceActiveFocus();
              });
            }

            function findFirstFocusable(item) {
              if (!item)
                return null;
              if (item.focus !== undefined && item.focus === true)
                return item;
              if (item.children) {
                for (var i = 0; i < item.children.length; i++) {
                  var child = item.children[i];
                  if (child && child.focus !== undefined && child.focus === true)
                    return child;
                  var found = findFirstFocusable(child);
                  if (found)
                    return found;
                }
              }
              return null;
            }
          }
        }
      }
    }
  }

  // Mouse area for a draggable popup
  MouseArea {
    x: titleRow.x
    y: titleRow.y
    width: titleRow.width
    height: titleRow.height
    z: -1

    cursorShape: Qt.OpenHandCursor

    property real pressX: 0
    property real pressY: 0

    onPressed: mouse => {
      pressX = mouse.x;
      pressY = mouse.y;
      cursorShape = Qt.ClosedHandCursor;
    }

    onReleased: {
      cursorShape = Qt.OpenHandCursor;
    }

    onPositionChanged: mouse => {
      if (pressed) {
        var deltaX = mouse.x - pressX;
        var deltaY = mouse.y - pressY;

        root.x += deltaX;
        root.y += deltaY;
      }
    }
  }

  NLiveSettingsEditSession {
    id: liveEdits
    inputGuard: inputEdits
    // The caller owns the captured session through post-close cleanup. This
    // component receives submission only; its owner detaches after closed.
    editor: ({
               submit: function (fields, callback) {
                 if (root.settingsEditor)
                   return root.settingsEditor.submit(fields, callback);
                 root.updateWidgetSettings(root.sectionId, root.widgetIndex, fields);
                 Settings.saveSelected([["desktopWidgets", "monitorWidgets"]], callback);
               }
             })
    onCompleted: result => root.settingsSaveCompleted(result)
    onCloseRequested: root.close()
  }

  NSettingsDiscardDialog {
    id: discardDialog
    parent: root.parent
    onDiscard: root.confirmDiscard()
    onKeepEditing: root.keepEditing()
  }

  NSettingsInputGuard {
    id: inputEdits
    target: settingsLoader
    active: root.visible
  }

  function requestDiscard() {
    if (!saveBusy && (settingsDirty || saveFailed))
      discardDialog.open();
  }

  function keepEditing() {
    discardDialog.close();
  }

  function confirmDiscard() {
    if (saveBusy || !discardDialog.visible)
      return false;
    discardDialog.close();
    return liveEdits.confirmDiscard();
  }

  function queueSettings(fields) {
    return liveEdits.queue(fields);
  }

  Connections {
    target: settingsLoader.item
    ignoreUnknownSignals: true
    function onSettingsChanged(newSettings) {
      root.queueSettings(newSettings);
    }

    function onSettingsSaved(newSettings) {
      root.queueSettings(newSettings);
    }
  }

  function saveAndClose() {
    if (saveBusy)
      return;
    inputEdits.commit();
    if (settingsLoader.item && typeof settingsLoader.item.saveSettings === 'function') {
      var newSettings = settingsLoader.item.saveSettings();
      if (newSettings) {
        root.queueSettings(newSettings);
      }
    }
    liveEdits.saveAndClose();
  }

  function requestClose() {
    if (!visible && !saveBusy && !settingsDirty && !saveFailed)
      return true;
    saveAndClose();
    return !visible && !saveBusy && !settingsDirty && !saveFailed;
  }

  // Build one editing object per load. Registry metadata refreshes must not
  // replace the plugin page's data and discard its unsaved edits.
  function _desktopSettingsContext() {
    var widgetSettings = {};
    widgetSettings.data = widgetData || {};
    widgetSettings.metadata = DesktopWidgetRegistry.widgetMetadata[widgetId] || {};
    widgetSettings.save = function () {
      var newSettings = Object.assign({}, widgetSettings.data);
      root.queueSettings(newSettings);
    };
    return {
      "widgetSettings": widgetSettings
    };
  }

  function loadPluginSettings(entryPoint, url, api, context) {
    _pluginEntry = entryPoint;
    _pluginLoading = true;
    const generation = popupFeedback.generation;
    const hostGeneration = feedback?.generation;
    settingsLoader.loadPage(entryPoint, url, api, context, function (page, error) {
      root._pluginLoading = false;
      if (page)
        settingsLoader.focusPage(page);
      else
        root._pluginOpeningFailed(api.pluginId, error, root.shouldReportOpeningFailure(generation, hostGeneration));
    });
  }

  function shouldReportOpeningFailure(generation, hostGeneration): bool {
    return visible && popupFeedback.generation === generation && feedback?.generation === hostGeneration;
  }

  function _pluginOpeningFailed(pluginId, error, report = true) {
    Service.recordPluginError(pluginId, "desktopWidgetSettings", error);
    if (report) {
      const title = I18n.tr("panels.plugins.title");
      const description = I18n.tr("panels.plugins.settings-error-not-loaded");
      if (feedback)
        feedback.showToast(feedbackOrigin, {
                             kind: "error",
                             title: title,
                             description: description
                           });
      else
        ToastService.showError(title, description);
    }
    // Let the live editor decide when it is safe to close, as on user Close.
    root.requestClose();
  }

  function loadWidgetSettings() {
    Logger.d("DesktopWidgetSettingsDialog", "loadWidgetSettings:", widgetId, "widgetIndex:", widgetIndex, "sectionId:", sectionId);

    // Handle plugin widgets
    if (DesktopWidgetRegistry.isPluginWidget(widgetId)) {
      var pluginId = widgetId.replace("plugin:", "");
      var api = Service.getPluginAPI(pluginId);
      var pluginDir = api?.pluginDir;

      const entry = api?.manifest?.entryPoints?.desktopWidgetSettings;
      if (Service.canPresentPlugin(pluginId) && api && pluginDir && typeof entry === "string" && entry.trim()) {
        var settingsUrl = Registry.pluginEntryUrl(pluginId, entry, pluginDir);

        _releasePluginPresentation = Service.registerPluginPresentation(pluginId, function () {
          root._retiringPlugin = pluginId;
          root.requestClose();
        });
        loadPluginSettings("desktopWidgetSettings", settingsUrl, api, _desktopSettingsContext());
      } else {
        _pluginOpeningFailed(pluginId, "No dedicated settings entry for the selected plugin");
      }

      return;
    }

    // Handle core widgets
    const source = DesktopWidgetRegistry.widgetSettingsMap[widgetId];
    Logger.d("DesktopWidgetSettingsDialog", "core widget source:", source);
    if (source) {
      var fullPath = Qt.resolvedUrl(Quickshell.shellDir + "/Modules/Panels/Settings/DesktopWidgets/" + source);
      Logger.d("DesktopWidgetSettingsDialog", "fullPath:", fullPath);
      _pluginEntry = "";
      const properties = {
        "widgetData": widgetData,
        "widgetMetadata": DesktopWidgetRegistry.widgetMetadata[widgetId]
      };
      if (widgetId === "AppShortcut")
        properties.tooltipApi = Qt.binding(() => root.tooltipApi);
      settingsLoader.setSource(fullPath, properties);
    } else {
      Logger.w("DesktopWidgetSettingsDialog", "No settings source for widget:", widgetId);
    }
  }
}
