.pragma library

// Why the deployment script left the user's Zed keymap alone, "" if it didn't.
// The rest of the style is applied all the same, so this is not a failure.
function zedKeymapProblem(output) {
    const match = /^\[bindings-apply\] zed keymap left unchanged: (.*)$/m.exec(output);
    return match ? match[1] : "";
}
