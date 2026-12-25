.pragma library

// Answers each "poll" line on stdin. $1 is the number of temperature files that
// follow; the remaining arguments are fan files. An unreadable file answers empty.
const POLL_PROGRAM = `temps=$1
shift
while IFS= read -r line; do
  [ "$line" = poll ] || continue
  i=0
  for f in "$@"; do
    if [ "$i" -lt "$temps" ]; then name=T$i; else name=F$((i - temps)); fi
    printf '%s=%s\\n' "$name" "$(cat "$f" 2>/dev/null)"
    i=$((i + 1))
  done
  echo @@HW_END@@
done`;

function degrees(text) {
    return /^-?\d+$/.test(text) ? Math.round(Number(text) / 1000) : 0;
}

// Two devices of one kind share a chip name, so a sensor's id names its device.
// Sensors that would still share one are told apart by the file they are read from.
function identify(sensors) {
    const seen = {};
    const base = sensors.map(row => row.device + "/" + row.chip + ":" + row.input);
    base.forEach(id => seen[id] = (seen[id] || 0) + 1);
    return sensors.map((row, index) => Object.assign({id: seen[base[index]] > 1 ? base[index] + "@" + row.tempPath : base[index]}, row));
}

function parseInventory(text) {
    const sensors = [];
    const fans = [];
    for (const line of text.split("\n")) {
        const parts = line.split("|");
        // The label comes last because it may hold anything.
        if (parts[0] === "T" && parts.length >= 8)
            sensors.push({
                device: parts[1], chip: parts[2], input: parts[3], label: parts.slice(7).join("|"),
                tempPath: parts[6], temp: 0, crit: degrees(parts[4]), max: degrees(parts[5])
            });
        else if (parts[0] === "F" && parts.length >= 6)
            fans.push({chip: parts[2], label: parts.slice(5).join("|"), rpmPath: parts[4], rpm: 0});
    }
    return {sensors: identify(sensors), fans: fans};
}

function pollCommand(sensors, fans) {
    return ["sh", "-c", POLL_PROGRAM, "sh", String(sensors.length)].concat(sensors.map(row => row.tempPath), fans.map(row => row.rpmPath));
}

// Merges one complete poll into the sensor lists. `readings` has a row for
// every temperature sensor and `fanReadings` one for every fan, whether its value
// changed or not. A row is valid only if this poll read it; the lists keep the
// last value for display.
function merge(sensors, fans, data) {
    const temps = {};
    const rpms = {};
    for (const line of data.split("\n")) {
        const match = /^([TF])(\d+)=(-?\d+)\s*$/.exec(line);
        if (match)
            (match[1] === "T" ? temps : rpms)[match[2]] = Number(match[3]);
    }
    let changed = false;
    function updated(rows, values, key, convert) {
        return rows.map((row, index) => {
            const value = index in values ? convert(values[index]) : row[key];
            if (value === row[key])
                return row;
            changed = true;
            return Object.assign({}, row, {[key]: value});
        });
    }
    const newSensors = updated(sensors, temps, "temp", value => Math.round(value / 1000));
    const newFans = updated(fans, rpms, "rpm", value => value);
    return {
        sensors: newSensors, fans: newFans, changed: changed,
        readings: newSensors.map((row, index) => Object.assign({}, row, {valid: index in temps})),
        fanReadings: newFans.map((row, index) => Object.assign({}, row, {valid: index in rpms}))
    };
}

function fastestFan(fans) {
    return fans.reduce((fastest, fan) => Math.max(fastest, fan.rpm), 0);
}

function hottestCore(sensors) {
    return sensors.filter(row => row.chip === "coretemp" && row.label.indexOf("Core") === 0)
        .reduce((hottest, row) => Math.max(hottest, row.temp), 0);
}

// What is known about sensors or fans when nobody reads them.
function unavailable(rows) {
    return rows.map(row => Object.assign({}, row, {valid: false}));
}

// The highest reading of one poll, or null when the poll read none. A machine
// without fans has a known speed of 0, as before.
function hottestReading(readings) {
    return hottestCore(readings.filter(row => row.valid)) || null;
}

function fastestReading(fanReadings) {
    const read = fanReadings.filter(row => row.valid);
    return read.length > 0 || fanReadings.length === 0 ? fastestFan(read) : null;
}
