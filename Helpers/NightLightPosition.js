.pragma library

// The weather service publishes the centre of its forecast cell after each
// fetch, a few kilometres from the place itself. Restarting wlsunset for that
// would flash the screen to move sunset by seconds.
const NEAR_DEGREES = 0.25;

function near(a, b) {
    return Math.abs(Number(a) - Number(b)) < NEAR_DEGREES;
}

// Returns the position to schedule for: the one in use until the place changes.
function follow(used, latitude, longitude) {
    if (used && near(used.latitude, latitude) && near(used.longitude, longitude))
        return used;
    return {latitude: String(latitude), longitude: String(longitude)};
}
