import QtQuick
import "PluginLoadReceipt.js" as Receipts
import "PluginSurface.js" as Surface
import qs.Services.Plugins as Plugins

// One editor-owned view. Native plugin loading and placement are not involved.
Item {
  id: root

  required property string pluginKey
  required property string entryPoint
  required property string hostId
  property QtObject surfaceOwner: root
  property var placement: ({})
  property var context: ({})
  property var hostLayout: ({})
  property var themePalette: null
  property var themeStyleValues: null
  property var settingsSnapshot: undefined
  property var stateSnapshot: undefined
  property var translationsSnapshot: undefined
  property var requestHooks: null

  readonly property string viewId: _viewId
  readonly property string status: _candidate ? "loading" : _receipt?.outcome ?? "idle"
  readonly property var receipt: _receipt
  readonly property real preferredWidth: _serving?.implicitWidth ?? 0
  readonly property real preferredHeight: _serving?.implicitHeight ?? 0
  readonly property var _contextValues: Surface.previewContext(entryPoint, context, width, height)
  property PluginSurfaceLease _candidate: null
  property PluginSurfaceLease _serving: null
  property var _receipt: null
  property bool _receiptIsFile: false
  property string _viewId: ""
  property string _releasePhase: "idle"
  // The host owns one projection for the candidate and serving plugin leases.
  property var _themeSource: null

  // Host acknowledgement is not the revision's folder-safe callback.
  signal releaseAcknowledged

  implicitWidth: preferredWidth
  implicitHeight: preferredHeight
  clip: true

  PluginSurfaceObservation {
    registry: Plugins.Service._surfaceRegistry
    pluginKey: root._serving?.pluginKey ?? root._candidate?.pluginKey ?? root.pluginKey
    entryPoint: root._serving?.entryPoint ?? root._candidate?.entryPoint ?? root.entryPoint
    hostKind: "playground"
    hostId: root.hostId
    previewOwner: root.surfaceOwner ?? root
    viewId: root.viewId
    placement: root.placement
    revisionId: root._serving?.revision.revisionId ?? root._candidate?.revision.revisionId ?? root.receipt?.requestedRevisionId ?? null
    mounted: !(root._serving?.fileEntry ?? root._candidate?.fileEntry ?? root._receiptIsFile) && (!!root._serving || !!root._candidate || root.status === "failed" || root.status === "refused")
    status: root._serving ? "instantiated" : root.status
    visible: status === "instantiated" && !!root._serving.contentItem?.visible && root._serving.contentItem.opacity > 0 && !!root.Window.window?.visible
  }

  function requestRevision(revision, onReleased = undefined): bool {
    return _requestRevision(revision, false, onReleased);
  }

  function requestFileRevision(revision, onReleased = undefined): bool {
    return _requestRevision(revision, true, onReleased);
  }

  function _validFileRequest(request, relativeFile): bool {
    return entryPoint === "desktopWidget" && typeof relativeFile === "string" && relativeFile.endsWith(".qml") && Surface.isRevisionId(request.revisionId) && Surface.validPaths(request.root, relativeFile);
  }

  function _requestRevision(revision, fileEntry, onReleased): bool {
    const request = {
      pluginKey,
      root: revision?.root,
      revisionId: revision?.revisionId ?? null,
      requestId: revision?.requestId ?? revision?.revisionId ?? null
    };
    if (_releasePhase !== "idle") {
      if (typeof onReleased === "function")
        Qt.callLater(onReleased, request);
      return false;
    }
    const previous = _candidate;
    _candidate = null;
    _receipt = null;
    previous?.retire();

    _receiptIsFile = fileEntry;
    const manifest = fileEntry ? null : Plugins.Registry.getPluginManifest(pluginKey);
    const relativeFile = fileEntry ? revision?.relativeFile : Surface.relativeEntry(manifest, entryPoint);
    const entries = Receipts.notAttemptedEntries(manifest);
    const valid = fileEntry ? _validFileRequest(request, relativeFile) : Surface.isVisualEntry(entryPoint) && !!relativeFile && Surface.isRevisionId(request.revisionId) && Surface.validPaths(request.root, relativeFile);
    if (!valid) {
      releaseUnusedTheme();
      const refused = Receipts.entry(entryPoint, relativeFile, "admission", "failed", [
                                       {
                                         relativeFile,
                                         message: "Invalid preview revision, entry path or host"
                                       }
                                     ]);
      publishReceipt(request, "refused", Surface.isVisualEntry(entryPoint) ? Receipts.withEntry(entries, refused) : entries);
      if (typeof onReleased === "function")
        Qt.callLater(onReleased, request);
      return false;
    }

    if (!fileEntry && !_themeSource) {
      _themeSource = Plugins.PluginLoader.createPreviewTheme(root, {
                                                               palette: Qt.binding(() => root.themePalette),
                                                               styleValues: Qt.binding(() => root.themeStyleValues),
                                                               layout: Qt.binding(() => root.hostLayout),
                                                               placement: Qt.binding(() => root.placement),
                                                               entryPoint: Qt.binding(() => root.entryPoint),
                                                               width: Qt.binding(() => root.width),
                                                               height: Qt.binding(() => root.height)
                                                             });
    }
    _candidate = Plugins.PluginLoader.createPreviewLease(root, {
                                                           pluginKey,
                                                           entryPoint,
                                                           manifest,
                                                           fileEntry,
                                                           relativeFile,
                                                           revision: request,
                                                           themeSource: fileEntry ? null : _themeSource,
                                                           width: Qt.binding(function bindWidth() {
                                                             return root.width;
                                                           }),
                                                           height: Qt.binding(function bindHeight() {
                                                             return root.height;
                                                           }),
                                                           placement: Qt.binding(function bindPlacement() {
                                                             return root.placement;
                                                           }),
                                                           context: Qt.binding(function bindContext() {
                                                             return root._contextValues;
                                                           }),
                                                           hostLayout: Qt.binding(function bindLayout() {
                                                             return root.hostLayout;
                                                           }),
                                                           hooks: fileEntry ? null : requestHooks,
                                                           settingsSnapshot: fileEntry ? null : settingsSnapshot ?? manifest.metadata?.defaultSettings ?? {},
                                                           stateSnapshot: fileEntry ? null : stateSnapshot ?? {},
                                                           translationsSnapshot: fileEntry ? null : translationsSnapshot ?? {},
                                                           onResult: finishCandidate,
                                                           onReleased
                                                         });
    releaseUnusedTheme();
    _candidate.begin();
    return true;
  }

  function finishCandidate(candidate, outcome, entry) {
    if (_releasePhase !== "idle" || _candidate !== candidate || candidate.retired)
      return;
    _candidate = null;
    const entries = Receipts.withEntry(Receipts.notAttemptedEntries(candidate.manifest), entry);
    const previous = _serving;
    if (outcome === "loaded") {
      _serving = candidate;
      candidate.promoted = true;
    }
    try {
      publishReceipt(candidate.revision, outcome, entries);
    } finally {
      try {
        if (outcome === "loaded")
          previous?.retire();
        else
          candidate.retire();
      } finally {
        releaseUnusedTheme();
      }
    }
  }

  function releaseUnusedTheme() {
    if (!_themeSource || _candidate?.fileEntry === false || _serving?.fileEntry === false)
      return;
    const source = _themeSource;
    _themeSource = null;
    source.palette = null;
    source.styleValues = null;
    source.destroy();
  }

  function publishReceipt(revision, outcome, entries) {
    _receipt = Receipts.receipt(revision.pluginKey, revision.requestId, revision.revisionId, _serving?.revision.revisionId ?? null, outcome, entries, viewId);
  }

  function release() {
    if (_releasePhase !== "idle")
      return;
    _releasePhase = "requested";
    _candidate?.revoke();
    _serving?.revoke();
    _releasePhase = "acknowledged";
    try {
      releaseAcknowledged();
    } finally {
      teardownReleasedLeases();
    }
  }

  function teardownReleasedLeases() {
    _releasePhase = "teardown";
    const pending = _candidate;
    const serving = _serving;
    _candidate = null;
    _serving = null;
    if (pending)
      publishReceipt(pending.revision, "cancelled", Receipts.notAttemptedEntries(pending.manifest));
    else
      _receipt = null;
    try {
      pending?.retire();
    } finally {
      try {
        serving?.retire();
      } finally {
        releaseUnusedTheme();
        _releasePhase = "idle";
      }
    }
  }

  Component.onCompleted: _viewId = Plugins.PluginLoader.nextSurfaceId()
  Component.onDestruction: teardownReleasedLeases()
}
