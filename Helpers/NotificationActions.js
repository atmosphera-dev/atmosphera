.pragma library

// Only an action the producer still offers can reach it. Saved identifiers and
// earlier action objects belong to a revision that may be gone.
function currentAction(notification, actionId) {
    const actions = notification?.actions;
    for (let i = 0; actions && i < actions.length; ++i) {
        if (actions[i].identifier === actionId)
            return actions[i];
    }
    return null;
}
