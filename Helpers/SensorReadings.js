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

function pollCommand(sensors, fans) {
    return ["sh", "-c", POLL_PROGRAM, "sh", String(sensors.length)].concat(sensors.map(row => row.tempPath), fans.map(row => row.rpmPath));
}

// Merges one complete poll into the sensor lists. `readings` has a row for
// every temperature sensor, whether its value changed or not. A row is valid
// only if this poll read it; the lists keep the last value for display.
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
        readings: newSensors.map((row, index) => Object.assign({}, row, {valid: index in temps}))
    };
}

function fastestFan(fans) {
    return fans.reduce((fastest, fan) => Math.max(fastest, fan.rpm), 0);
}

function hottestCore(sensors) {
    return sensors.filter(row => row.chip === "coretemp" && row.label.indexOf("Core") === 0)
        .reduce((hottest, row) => Math.max(hottest, row.temp), 0);
}

// What is known about the sensors when nobody reads them.
function unavailable(sensors) {
    return sensors.map(row => Object.assign({}, row, {valid: false}));
}
