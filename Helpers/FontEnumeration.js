.pragma library

const LIMIT = "60";
const FIRST_RETRY = 250;
const LONGEST_RETRY = 30000;

// A pattern such as ":mono" narrows the list.
function command(patterns) {
  return ["timeout", LIMIT, "fc-list"].concat(patterns, ["--format", "%{family}\\n"]);
}

// Every family name once. A line holds the names of one font, split by commas.
function families(text) {
  const names = new Set();
  for (const line of text.split("\n")) {
    for (const name of line.split(",")) {
      if (name.trim())
        names.add(name.trim());
    }
  }
  return names;
}

function choices(allText, monoText) {
  const mono = families(monoText);
  const all = Array.from(families(allText)).sort((a, b) => a.localeCompare(b)).map(name => ({ "key": name, "name": name }));
  return {
    all: all,
    mono: all.filter(font => mono.has(font.name) || font.name.toLowerCase().includes("mono"))
  };
}

// Joins the two listings of one attempt. `complete` runs once, when both have ended.
function attempt(complete) {
  const results = {};
  return function settle(part, result) {
    if (results[part])
      return;
    results[part] = result;
    if (results.all && results.mono)
      complete(results.all, results.mono);
  };
}

function failure(all, mono) {
  const failed = [all, mono].find(result => !result.success);
  return failed ? failed.stderr.trim() || failed.error : "";
}

function nextRetry(previous) {
  return Math.min(LONGEST_RETRY, previous ? previous * 2 : FIRST_RETRY);
}
