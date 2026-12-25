.pragma library

// Which backlight belongs to which output. A backlight is a plain record:
// {device: "/sys/class/backlight/x", connector: "eDP-1" or "", identity}.

// Prints every usable backlight with the place it hangs in the device tree, and
// the I2C bus of every connector. $1 is the class directory.
const SCAN = `for device in "$1"/backlight/*; do
  if [ -f "$device/brightness" ] && [ -f "$device/max_brightness" ]; then
    printf 'backlight\\t%s\\t%s\\t%s\\n' "$device" "$(readlink -f "$device")" "$(stat -L -c %i "$device")"
  fi
done
for bus in "$1"/drm/card*-*/ddc; do
  if [ -e "$bus" ]; then
    printf 'ddc\\t%s\\t%s\\n' "$bus" "$(readlink -f "$bus")"
  fi
done`;

function scanCommand() {
    return ["sh", "-c", SCAN, "sh", "/sys/class"];
}

// ".../drm/card1/card1-eDP-1/intel_backlight" hangs off connector eDP-1.
function connectorIn(path) {
    const names = path.split("/").map(part => /^card\d+-(.+)$/.exec(part)).filter(match => match !== null);
    return names.length > 0 ? names[names.length - 1][1] : "";
}

// The identity changes when a device is replaced, also by one of the same name.
function parseScan(text) {
    const rows = String(text).split("\n").map(line => line.split("\t"));
    const buses = rows.filter(row => row[0] === "ddc" && row.length === 3);
    return rows.filter(row => row[0] === "backlight" && row.length === 4).map(row => {
        const place = row[2];
        // The backlight of an external display can hang off its connector's bus.
        const bus = buses.find(candidate => place.startsWith(candidate[2] + "/"));
        return {
            device: row[1],
            connector: connectorIn(place) || (bus ? connectorIn(bus[1]) : ""),
            identity: place + "#" + row[3]
        };
    });
}

function deviceName(device) {
    return String(device).split("/").filter(part => part !== "").pop() || "";
}

function isInternal(output) {
    return /^(eDP|LVDS|DSI)(-|$)/i.test(output);
}

// The backlight of the only internal panel when none is named for it: the first
// that names no connector, else the first on an internal connector that no output
// uses. With two GPUs, the panel can be on one and its backlight on the other.
function panelFallback(outputs, backlights) {
    const unused = connector => isInternal(connector) && !outputs.includes(connector);
    return backlights.find(backlight => backlight.connector === "") || backlights.find(backlight => unused(backlight.connector));
}

// Returns {output: backlight}. `usesBacklight(output)` is false for an output that
// is controlled another way: it owns none, also not one the user picked for it.
// `chosenFor(output)` is the name of the backlight the user picked, or "". The
// user's choice wins, then the connector. Of two outputs with the same choice
// the internal panel gets it, else the first.
// Only a single internal panel has a fallback. Every other output has none;
// another output's backlight is never used.
function assign(outputs, backlights, usesBacklight, chosenFor) {
    const owned = {};
    const internal = outputs.filter(isInternal);
    const users = internal.concat(outputs.filter(output => !isInternal(output))).filter(usesBacklight);
    const free = () => backlights.filter(backlight => !Object.values(owned).includes(backlight));
    const claim = (output, backlight) => {
        if (backlight && !owned[output])
            owned[output] = backlight;
    };
    for (const output of users)
        claim(output, free().find(candidate => deviceName(candidate.device) === chosenFor(output)));
    for (const output of users)
        claim(output, free().find(candidate => candidate.connector === output));
    if (internal.length === 1 && users.includes(internal[0]))
        claim(internal[0], panelFallback(outputs, free()));
    return owned;
}
