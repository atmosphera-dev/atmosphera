.pragma library

function allowed(locked, ownershipState) {
    return !locked && ownershipState === "unlocked";
}
