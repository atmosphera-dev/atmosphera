.pragma library

// One line of the thermal history. It says only what was read since the line
// before it; a value nobody could read is left empty, never repeated.
function nothing() {
    return {cpu: null, hottest: null, fan: null, load: null};
}

function known(value) {
    return typeof value === "number" && Number.isFinite(value);
}

// 0 is what a failed temperature read looks like.
function withCpu(seen, celsius) {
    return Object.assign({}, seen, {cpu: known(celsius) && celsius > 0 ? celsius : null});
}

function withLoad(seen, load) {
    return Object.assign({}, seen, {load: known(load) ? load : null});
}

// `hottest` and `fan` are the highest valid readings of one poll, or null.
function withSensors(seen, hottest, fan) {
    return Object.assign({}, seen, {hottest: hottest, fan: fan});
}

function line(time, seen, battery) {
    const text = value => value === null ? "" : String(value);
    const fields = [
        ["pkg", seen.cpu],
        // Only Intel reports cores; elsewhere the CPU itself is the hottest.
        ["hottest", seen.hottest ?? seen.cpu],
        ["fan", seen.fan],
        ["load", seen.load],
        ["ac", battery ? Number(battery.pluggedIn) : null],
        ["bat", battery ? Math.round(battery.percentage) : null]
    ];
    return time.toISOString() + " " + fields.map(field => field[0] + "=" + text(field[1])).join(" ");
}
