.pragma library

// What is known to be in the generated bind files: path -> content confirmed by
// a finished write. A path that is absent has unknown content.

// The outputs ({path, content}) that still have to be written.
function pending(written, outputs) {
    return outputs.filter(output => written[output.path] !== output.content);
}

// Before a write: a failed one can have replaced some of its files.
function forget(written, outputs) {
    const next = Object.assign({}, written);
    for (const output of outputs)
        delete next[output.path];
    return next;
}

// After a write that confirmed every file.
function confirm(written, outputs) {
    const next = Object.assign({}, written);
    for (const output of outputs)
        next[output.path] = output.content;
    return next;
}

// How long to wait before the next try, and the wait after that one. limit
// bounds both, also when an earlier failure of another kind waited longer.
function retryWaits(delay, limit) {
    return {now: Math.min(delay, limit), next: Math.min(delay * 2, limit)};
}
