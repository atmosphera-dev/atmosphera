.pragma library

// Reads and edits bar.monitors, the outputs that show a bar. An empty list means
// all of them, so "none" needs an entry of its own.
var NONE = "<none>";

function includes(list, name) {
    var monitors = list || [];
    return monitors.length === 0 || (name !== NONE && monitors.includes(name));
}

// Every output already has a bar while the list is empty.
function turnOn(list, name) {
    var monitors = list || [];
    if (monitors.length === 0)
        return [];
    var chosen = monitors.filter(function (entry) {
        return entry !== NONE;
    });
    return chosen.includes(name) ? chosen : chosen.concat([name]);
}

// Turning one of all outputs off keeps the other connected ones. Names of
// outputs that are not connected stay in the list.
function turnOff(list, name, connected) {
    var monitors = list && list.length > 0 ? list : connected;
    var chosen = monitors.filter(function (entry) {
        return entry && entry !== name && entry !== NONE;
    });
    return chosen.length > 0 ? chosen : [NONE];
}

// Whether an output may show panels. The setting that keeps them to outputs with a
// bar counts only while a connected one has a bar, so Settings can always be opened.
function allowsPanels(list, name, connected, withoutBar) {
    return withoutBar || includes(list, name) || !connected.some(function (output) {
        return includes(list, output);
    });
}
