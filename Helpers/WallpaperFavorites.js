.pragma library

// A linked wallpaper can move its favorite to the other appearance. An
// unlinked favorite stars the path globally, regardless of the active slot.
function favoriteIntent(previousSlot, slot, linked) {
    return !previousSlot || (linked && previousSlot !== slot);
}
