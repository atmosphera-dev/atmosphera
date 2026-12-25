.pragma library

// What `cb` commands do to custom buttons. A loaded widget and its saved settings have
// the same fields, so both can be passed here.

const wheelCommands = {
    up: {mode: "separate", field: "wheelUpExec"},
    down: {mode: "separate", field: "wheelDownExec"},
    wheel: {mode: "unified", field: "wheelExec"}
};

// Compared with the name each button has now, so a rename needs no bookkeeping.
function named(buttons, identifier) {
    return identifier.trim() === "" ? [] : Array.from(buttons).filter(button => button.ipcIdentifier === identifier);
}

// The command an action runs, or "" if the button has none for it.
function command(action, button) {
    const wheel = wheelCommands[action];
    if (wheel)
        return button.wheelMode === wheel.mode ? button[wheel.field] || "" : "";
    return button[action + "ClickExec"] || "";
}

// 1 or -1 for the wheel actions, 0 for the others.
function wheelDelta(action) {
    return wheelCommands[action] ? (action === "down" ? -1 : 1) : 0;
}

function refreshable(button) {
    return !!button.textCommand && !button.textStream;
}

// A left click also reaches a button that only shows the output of a command.
function accepts(action, button) {
    return command(action, button) !== "" || (action === "left" && !!button.textCommand);
}

// Saved settings hold only what was changed from the defaults.
function withDefaults(config, defaults) {
    const fields = Object.assign({}, defaults);
    for (const field of Object.keys(defaults ?? {}))
        fields[field] = config[field] || defaults[field];
    return fields;
}

// The custom buttons in the widget lists of the given bars.
function configured(bars) {
    const found = [];
    for (const widgets of bars)
        for (const section of ["left", "center", "right"])
            found.push(...Array.from(widgets?.[section] ?? []).filter(widget => widget.id === "CustomButton"));
    return found;
}
