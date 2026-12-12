pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import "PluginLoadReceipt.js" as Receipt
import "PluginSurface.js" as Surface
import "PluginViewLayout.js" as Layout
import qs.Services.Plugins as Plugins

Item {
  id: root

  required property string pluginKey
  required property string entryPoint
  required property var manifest
  property bool fileEntry: false
  // The creation context supplies a null name even without a root declaration.
  readonly property var pluginApi: fileEntry ? null : undefined
  required property var revision
  required property string relativeFile
  required property var onResult
  required property var onReleased
  required property var settingsSnapshot
  required property var stateSnapshot
  required property var translationsSnapshot
  required property var hooks
  required property var themeSource
  property var context: ({})
  property var hostLayout: ({})
  property var placement: ({})
  readonly property bool _pluginSurfaceIsland: true
  readonly property bool vertical: barLayout.barIsVertical
  readonly property bool bar: entryPoint === "barWidget"
  property bool promoted: false
  property bool retired: false
  property bool revoked: false
  property string sourceUrl: ""
  property string checkedRoot: ""
  property Component compiled: null
  property Item contentItem: null
  readonly property bool panel: entryPoint === "panel"
  visible: promoted
  implicitWidth: (panel ? Layout.panelPreferredDimension(contentItem, "contentPreferredWidth") : undefined) ?? (contentItem?.implicitWidth || 0)
  implicitHeight: (panel ? Layout.panelPreferredDimension(contentItem, "contentPreferredHeight") : undefined) ?? (contentItem?.implicitHeight || 0)

  Component {
    id: apiFactory

    PluginSurfaceApi {
      pluginId: root.pluginKey
      pluginDir: root.checkedRoot
      manifest: Surface.valueCopy(root.manifest)
      pluginSettings: Surface.valueCopy(root.settingsSnapshot) ?? ({})
      _themeSource: root.themeSource
      _themeLayout: root.bar ? barLayout : null
      state: Surface.valueCopy(root.stateSnapshot) ?? ({})
      translations: Surface.valueCopy(root.translationsSnapshot) ?? ({})
      layout: root.bar ? barLayout : root.entryPoint === "panel" ? panelLayout : null
      hooks: root.hooks
      boundary: root
      active: root.promoted && !root.revoked && root.visible && !!root.Window.window?.visible
    }
  }

  QtObject {
    id: panelLayout
    readonly property rect workArea: root.context.panelWorkArea ?? Qt.rect(0, 0, 0, 0)
    readonly property string barPosition: root.hostLayout?.barPosition ?? "none"
    readonly property real capsuleHeight: barPosition === "none" ? 0 : root.hostLayout?.capsuleHeight ?? 0
    readonly property string tooltipDirection: Layout.tooltipDirection(barPosition)
  }

  QtObject {
    id: barLayout
    readonly property string barPosition: root.hostLayout?.barPosition ?? root.placement?.edge ?? "none"
    readonly property bool barIsVertical: barPosition === "left" || barPosition === "right"
    readonly property string barDensity: root.hostLayout?.barDensity ?? "default"
    readonly property real barHeight: root.hostLayout?.barHeight ?? (barIsVertical ? root.width : root.height)
    readonly property real capsuleHeight: root.hostLayout?.capsuleHeight ?? barHeight
    readonly property real barFontSize: root.hostLayout?.barFontSize ?? 12
    readonly property real availableWidth: root.hostLayout?.availableWidth ?? (barIsVertical ? root.height : root.width)
    readonly property string tooltipDirection: Layout.tooltipDirection(barPosition)
    readonly property bool pillOppositeDirection: root.context.section === "right" || (root.context.section === "center" && root.context.sectionWidgetIndex < root.context.sectionWidgetsCount / 2)
    readonly property bool showCapsule: !!root.hostLayout?.showCapsule
    readonly property bool showOutline: !!root.hostLayout?.showOutline
    readonly property int capsuleBorderWidth: root.hostLayout?.capsuleBorderWidth ?? 0
  }

  Process {
    id: admission
    command: ["timeout", "5", "python3", "-c", `
import json, os, sys
try:
    root = os.path.realpath(sys.argv[1], strict=True)
    entry = os.path.realpath(os.path.join(root, sys.argv[2]), strict=True)
    if os.path.isdir(root) and os.path.isfile(entry) and os.path.commonpath((root, entry)) == root:
        print(json.dumps(root))
except (ValueError, OSError):
    pass
`, root.revision.root, root.relativeFile]
    stdout: StdioCollector {
      id: admissionOutput
    }
    onExited: code => root.finishAdmission(code, admissionOutput.text)
  }

  Connections {
    target: root.compiled
    function onStatusChanged() {
      root.finishCompile();
    }
  }

  Binding {
    target: root.contentItem
    property: "width"
    when: !!root.contentItem && (!root.bar || root.vertical)
    value: root.bar ? root.width : Math.min(root.width, root.implicitWidth || root.width)
  }

  Binding {
    target: root.contentItem
    property: "height"
    when: !!root.contentItem && (!root.bar || !root.vertical)
    value: root.bar ? root.height : Math.min(root.height, root.implicitHeight || root.height)
  }

  function begin() {
    admission.running = true;
  }

  function finishAdmission(code, output) {
    if (revoked)
      return;
    if (code !== 0 || !output.trim()) {
      report("refused", "admission", "failed", "Entry is not a regular file contained by the revision directory");
      return;
    }
    checkedRoot = JSON.parse(output);
    sourceUrl = Surface.entryUrl(checkedRoot, relativeFile);
    Plugins.PluginLoader.retainPreviewDeclarations(sourceUrl);
    compiled = Qt.createComponent(sourceUrl, Component.Asynchronous, root);
    finishCompile();
  }

  function finishCompile() {
    if (revoked || !compiled || compiled.status === Component.Loading || contentItem)
      return;
    if (compiled.status !== Component.Ready) {
      report("failed", "compile", "failed", Plugins.PluginLoader.failureMessage(compiled, sourceUrl));
      return;
    }
    try {
      const properties = initialProperties();
      const object = compiled.createObject(root, properties);
      contentItem = object as Item;
      if (object && !contentItem)
        object.destroy();
      if (contentItem) {
        syncContext();
        report("loaded", "create", "instantiated");
        return;
      }
      report("failed", "create", "failed", Plugins.PluginLoader.failureMessage(compiled, sourceUrl));
    } catch (error) {
      report("failed", "create", "failed", String(error));
    }
  }

  function initialProperties(): var {
    if (fileEntry)
      return Plugins.PluginLoader.declaredNames(sourceUrl).includes("pluginApi") ? {
                                                                                     pluginApi: null
                                                                                   } : {};
    return Plugins.PluginLoader.initialProperties(entryPoint, sourceUrl, apiFactory.createObject(root), context);
  }

  function syncContext() {
    if (!fileEntry && !revoked && contentItem)
      Plugins.PluginLoader.assignContext(contentItem, entryPoint, context);
  }

  function report(outcome, phase, status, message = "") {
    const errors = message ? Receipt.diagnostics(message, checkedRoot || revision.root, relativeFile) : [];
    onResult(root, outcome, Receipt.entry(entryPoint, relativeFile, phase, status, errors));
  }

  function revoke() {
    revoked = true;
  }

  function retire() {
    if (retired)
      return;
    retired = true;
    revoke();
    // Even a retired lease retains its facade until deferred destruction.
    themeSource = null;
    const wasPromoted = promoted;
    promoted = false;
    try {
      if (wasPromoted)
        hooks?.closePresentations?.(revision);
    } finally {
      destroy();
    }
  }

  function acknowledgeAfterDestruction() {
    const callback = onReleased;
    const request = revision;
    const url = sourceUrl;
    const loader = Plugins.PluginLoader;
    Qt.callLater(function releaseAfterStack() {
      if (url)
        loader.releasePreviewDeclarations(url);
      if (typeof callback === "function")
        callback(request);
    });
  }

  onContextChanged: syncContext()
  Component.onDestruction: acknowledgeAfterDestruction()
}
