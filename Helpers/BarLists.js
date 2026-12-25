.pragma library

// Names the widget list a bar shows: the one all outputs share, or an output's own.
// An output can have any name, also the one that stands for the shared list.
var SHARED = "global";
var OWN = "output:";

function ownList(output) {
    return output === SHARED || output.indexOf(OWN) === 0 ? OWN + output : output;
}

// The output whose own list this is
function outputOf(list) {
    return typeof list === "string" && list.indexOf(OWN) === 0 ? list.slice(OWN.length) : list;
}
