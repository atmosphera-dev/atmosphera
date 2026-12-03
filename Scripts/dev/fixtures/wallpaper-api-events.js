.pragma library

function phaseReady(results, names) {
  for (const name of names) {
    if (!results[name]?.length)
      return false;
  }
  return true;
}

function settlementMatches(results, reason) {
  return results?.length === 1 && results[0].ok === (reason === "") && results[0].reason === reason;
}

// The native writer publishes the change and then settles in the same call
// stack. A different settlement must not lend its notification to this ticket.
function notifiedBefore(events, name, screen, path) {
  const index = events.findIndex(event => event[0] === "settled" && event[1] === name);
  const previous = events[index - 1];
  return previous?.[0] === "changed" && previous[1] === screen && previous[2] === path;
}

function persistedSlots(contents, expected) {
  let wallpapers;
  try {
    wallpapers = JSON.parse(contents)?.wallpapers;
  } catch (_) {
    return false;
  }
  for (const screen of Object.keys(expected)) {
    const paths = wallpapers?.[screen];
    if (paths?.light !== expected[screen].light || paths?.dark !== expected[screen].dark)
      return false;
  }
  return true;
}
