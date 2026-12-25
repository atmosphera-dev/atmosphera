.pragma library

// The usable checks of a saved stateChecksJson, in order. report(message) is called
// for text that is not a list and for rows that are not records. A row without a
// command is an unfinished entry in the editor: it is skipped without a report.
function parseChecks(json, report) {
  let rows;
  try {
    rows = JSON.parse(json || "[]");
  } catch (e) {
    report("Failed to parse stateChecksJson: " + e.message);
    return [];
  }
  if (!Array.isArray(rows)) {
    report("stateChecksJson is not a list");
    return [];
  }
  const checks = [];
  rows.forEach((row, index) => {
    if (!row || typeof row !== "object" || Array.isArray(row))
      report("Invalid state check at index " + index);
    else if (row.command)
      checks.push({command: String(row.command), icon: String(row.icon || "")});
  });
  return checks;
}
