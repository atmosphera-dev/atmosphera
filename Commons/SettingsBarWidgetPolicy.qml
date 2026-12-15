import ConfigQml 1.0

// Global and inherited monitor lists must project the same raw bar rows.
ConfigRecordListPolicy {
  keyField: "id"
  preservedFields: ["instanceSettings"]
  pruneUnknown: true
  normalizeFields: true
}
