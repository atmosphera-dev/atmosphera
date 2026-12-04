.pragma library
.import "PluginSurface.js" as Surface

function row(viewId, hostKind, hostId, entryPoint, revisionId, placement, status, visible) {
  return {viewId, hostKind, hostId, entryPoint, revisionId, placement: Surface.valueCopy(placement) ?? {}, status, visible};
}

function rowsFor(records, key, owner) {
  return Object.values(records).filter(record => record.key === key && (record.owner === null || record.owner === owner)).map(record => Surface.valueCopy(record.row));
}
