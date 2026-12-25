.pragma library

// One look at the radios. A state that can't be read now is null, never "off":
// NetworkManager is away, there is no adapter, or the adapter is between on and off.
function observe(wifiKnown, wifiEnabled, bluetooth) {
    const wifi = wifiKnown ? wifiEnabled : null;
    const settled = bluetooth.adapter !== "" && !bluetooth.changing;
    return {
        wifi: wifi,
        adapter: bluetooth.adapter,
        bluetooth: settled ? bluetooth.enabled : null,
        airplane: wifi !== null && settled ? !wifi && bluetooth.blocked : null
    };
}

function unknown() {
    return observe(false, false, {adapter: ""});
}

function changed(before, now) {
    return before !== null && now !== null && before !== now;
}

// Compare a settled look with the one before it. Airplane mode speaks for both
// radios. "seen" is what to compare the next look with: the last known states.
function compare(seen, now) {
    const otherAdapter = now.adapter !== "" && now.adapter !== seen.adapter;
    const before = otherAdapter ? Object.assign({}, seen, {bluetooth: null}) : seen;
    const radios = changed(before.airplane, now.airplane) ? ["airplane"]
        : ["wifi", "bluetooth"].filter(radio => changed(before[radio], now[radio]));
    return {
        notices: radios.map(radio => ({radio: radio, on: now[radio]})),
        seen: {
            wifi: now.wifi ?? before.wifi,
            adapter: now.adapter || before.adapter,
            bluetooth: now.bluetooth ?? before.bluetooth,
            airplane: now.airplane ?? before.airplane
        }
    };
}
