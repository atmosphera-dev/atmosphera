.pragma library

// For compositors that take a command as text and hand it to sh -c (Hyprland,
// Sway, mangowc). Before the shell sees it, that text also passes the
// compositor's own syntax: commas and line ends (mangowc), separators,
// variables and quotes (Sway), rules, Lua strings and hyprctl keywords
// (Hyprland). So everything but plain characters travels as octal bytes, and
// the shell restores the exact words.

function quote(word) {
  return "'" + String(word).replace(/'/g, "'\\''") + "'";
}

function octalBytes(text) {
  return encodeURIComponent(text).replace(/%([0-9A-F]{2})|[^]/g, (character, hex) => {
    const byte = hex ? parseInt(hex, 16) : character.charCodeAt(0);
    return "\\0" + byte.toString(8).padStart(3, "0");
  });
}

// One sh command that runs argv with every word unchanged.
function fromArgv(argv) {
  const script = "exec " + Array.from(argv).map(quote).join(" ");
  return 'eval "$(printf %b "' + script.replace(/[^A-Za-z0-9_.-]+/g, octalBytes) + '")"';
}
