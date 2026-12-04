import QtQuick
import "PluginSurfaceInventory.js" as Inventory

QtObject {
  property var _rows: Object.create(null)

  function observe(id, key, owner, row) {
    if (!row && !Object.prototype.hasOwnProperty.call(_rows, id))
      return;
    const next = Object.assign(Object.create(null), _rows);
    if (row)
      next[id] = {
        key,
        owner,
        row
      };
    else
    delete next[id];
    _rows = next;
  }

  function pluginSurfaces(key, owner = null) {
    return Inventory.rowsFor(_rows, key, owner);
  }
}
