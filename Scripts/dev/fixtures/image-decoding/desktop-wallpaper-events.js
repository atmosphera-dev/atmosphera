.pragma library

function acknowledgment(completions, floor, path) {
    // Keep stale or duplicate observations for the final sequence assertion.
    for (let i = floor; i < completions.length; ++i) {
        if (completions[i].path === path)
            return completions[i];
    }
    return null;
}

function overviewReady(ack, path, cached, source, imageReady) {
    return ack.path === path && ack.cached === cached &&
        (ack.cached === "" || (source === ack.cached && imageReady));
}

function failed(reason, transitioning, ack) {
    return !!reason && !transitioning && ack === null;
}

function inOrder(completions, expectedPaths) {
    return completions.length === expectedPaths.length &&
        completions.every((row, i) => row.path === expectedPaths[i]);
}
