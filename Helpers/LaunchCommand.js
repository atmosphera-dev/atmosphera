.pragma library

// What to run for an application: its own words, its environment and folder,
// the configured terminal and the configured launch prefix. Always a list;
// nothing is joined into shell text.

// Terminal and prefix settings are plain words separated by spaces.
function words(text) {
  return String(text || "").split(/\s+/).filter(word => word !== "");
}

function withEnvironment(argv, rows) {
  const assignments = Array.from(rows || [])
    .filter(row => row && String(row.key || "").trim() !== "")
    .map(row => String(row.key).trim() + "=" + String(row.value ?? ""));
  return assignments.length > 0 ? ["env"].concat(assignments, argv) : argv;
}

// No compositor takes a folder with a launch. A missing one doesn't stop the app.
function inDirectory(argv, directory) {
  return directory ? ["sh", "-c", 'cd -- "$1" 2>/dev/null; shift; exec "$@"', "sh", String(directory)].concat(argv) : argv;
}

// Environment and folder stay next to the application: a terminal or prefix
// may hand it to a server that has neither. No words means nothing to run.
function compose(request) {
  const own = Array.from(request.command || []).map(String);
  if (own.length === 0)
    return [];
  const app = inDirectory(withEnvironment(own.concat(Array.from(request.arguments || []).map(String)), request.environment), request.directory);
  return words(request.prefix).concat(request.terminal ? words(request.terminalCommand) : [], app);
}
