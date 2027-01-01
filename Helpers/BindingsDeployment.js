.pragma library

// Why the deployment script left the user's Zed keymap alone, "" if it didn't.
// The rest of the style is applied all the same, so this is not a failure.
function zedKeymapProblem(output) {
    const match = /^\[bindings-apply\] zed keymap left unchanged: (.*)$/m.exec(output);
    return match ? match[1] : "";
}

// Why the deployment script failed: what it said last, or how it ended.
function problem(result) {
    const lines = result.stderr.split("\n").map(line => line.replace(/^\[bindings-apply\] /, "").trim()).filter(line => line);
    return lines.pop() ?? result.error;
}
