import QtQuick
import "../../Helpers/ObjectsInUse.js" as ObjectsInUse
import "PluginSurfaceInventory.js" as Inventory
import qs.Services.Plugins as Plugins

QtObject {
  id: root

  required property PluginSurfaceRegistry registry
  required property string pluginKey
  required property string entryPoint
  required property string hostId
  required property var placement
  required property string hostKind
  property QtObject previewOwner: null
  property string viewId: _observationId
  property var revisionId: null
  property string status: "loading"
  property bool mounted: false
  property bool visible: false
  property string _observationId: ""
  readonly property var _record: mounted ? {
                                             key: pluginKey,
                                             owner: previewOwner,
                                             row: Inventory.row(viewId, hostKind, hostId, entryPoint, revisionId, placement, status, visible)
                                           } : null
  property bool _complete: false

  function publish() {
    if (_complete)
      registry?.observe(_observationId, _record?.key, _record?.owner, _record?.row);
  }

  on_RecordChanged: publish()
  Component.onCompleted: {
    ObjectsInUse.hold(root);
    _observationId = Plugins.PluginLoader.nextSurfaceId();
    _complete = true;
    publish();
  }
  Component.onDestruction: {
    ObjectsInUse.release(root);
    _complete = false;
    registry?.observe(_observationId, "", null, null);
  }
}
