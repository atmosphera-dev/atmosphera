.pragma library

// Commands and replies for one way of controlling a display. A backend is a
// plain snapshot: {method: "apple"|"ddcutil"|"internal", bus, mapped, device}.
// Replies are decoded by the backend that was asked, never by the current one.

const DDC_FAST = ["--enable-dynamic-sleep", "--sleep-multiplier=0.05"];
// Prints the chosen device, its level and its maximum. $1 is the user's choice.
const PROBE = `preferred=$1
if [ -n "$preferred" ] && [ ! -d "$preferred" ]; then preferred="/sys/class/backlight/$preferred"; fi
for dev in "$preferred" /sys/class/backlight/*; do
  if [ -n "$dev" ] && [ -f "$dev/brightness" ] && [ -f "$dev/max_brightness" ]; then
    printf '%s\\n' "$dev"
    cat "$dev/brightness" "$dev/max_brightness"
    break
  fi
done`;

// Changes exactly when an earlier reply or request no longer applies.
function key(method, bus, mapped) {
    return JSON.stringify([method, method === "ddcutil" ? bus : "", method === "internal" ? mapped : ""]);
}

// The first reading. For an internal panel it also finds the device.
function probeCommand(backend) {
    if (backend.method === "internal")
        return ["sh", "-c", PROBE, "sh", backend.mapped];
    return readCommand(backend);
}

function readCommand(backend) {
    if (backend.method === "apple")
        return ["asdbctl", "get"];
    if (backend.method === "ddcutil")
        return backend.bus === "" ? null : ["ddcutil", "-b", backend.bus].concat(DDC_FAST, ["getvcp", "10", "--brief"]);
    return backend.device === "" ? null : ["cat", backend.device + "/brightness", backend.device + "/max_brightness"];
}

function writeCommand(backend, value, maximum, enforceMinimum) {
    const percent = Math.round(value * 100);
    if (backend.method === "apple")
        return ["asdbctl", "set", String(percent)];
    if (backend.method === "ddcutil")
        return backend.bus === "" ? null : ["ddcutil", "-b", backend.bus, "--noverify", "--async"].concat(DDC_FAST, ["setvcp", "10", String(Math.round(value * maximum))]);
    const name = backend.device.split("/").filter(part => part !== "").pop();
    return ["brightnessctl"].concat(name ? ["-d", name] : [], ["s", percent + "%"], enforceMinimum ? ["-n"] : []);
}

function level(current, maximum) {
    if (!/^\d+$/.test(current || "") || !/^\d+$/.test(maximum || "") || Number(maximum) === 0)
        return null;
    return {value: Number(current) / Number(maximum), maximum: Number(maximum)};
}

// Returns {value, maximum}, or null when the reply holds no reading.
function parseReading(backend, text) {
    const reply = String(text).trim();
    if (backend.method === "apple")
        return level(reply, "101");
    if (backend.method === "ddcutil") {
        // "VCP 10 C 50 100"
        const parts = reply.split(/\s+/);
        return level(parts[3], parts[4]);
    }
    const lines = reply.split("\n");
    return level(lines[0], lines[1]);
}

// As parseReading, plus the device an internal panel's reply names.
function parseProbe(backend, text) {
    if (backend.method !== "internal")
        return parseReading(backend, text);
    const lines = String(text).trim().split("\n");
    const reading = level(lines[1], lines[2]);
    return reading ? Object.assign(reading, {device: lines[0]}) : null;
}
