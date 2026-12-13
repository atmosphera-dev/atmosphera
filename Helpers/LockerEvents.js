.pragma library

function committedBegin(pending, descriptor) {
    return !!descriptor && descriptor.generation !== pending.previousGeneration && descriptor.beginAttempt === pending.attempt;
}

function restartDelay(failures) {
    return 250 * Math.pow(2, Math.min(failures - 1, 5));
}

function decode(line, generation) {
    try {
        const event = JSON.parse(line);
        if (event.generation !== generation)
            return null;
        if (event.event === "closing")
            return event;
        if (event.event === "snapshot" && event.value?.descriptor?.generation === generation
            && Number.isFinite(event.value.now) && event.value.units && typeof event.value.units === "object")
            return event;
    } catch (error) {
        return null;
    }
    return null;
}

function merge(current, event, awaiting) {
    const view = event?.value;
    if (!view || (awaiting && event.sync !== awaiting) || (current && view.now < current.now))
        return null;
    return view;
}

function nextDeadline(view) {
    const d = view.descriptor;
    if (!d || d.phase === "settled")
        return 0;
    const times = [d.emergencyAt, d.deadline];
    if (d.units.emergency)
        times.push(d.units.emergency.startedAt + 1);
    if (d.handoverCommitted) {
        times.push(d.handoverAt + 2);
        times.push((d.units.real?.grantedAt ?? d.handoverAt) + d.emergencyAt - d.requestedAt);
    }
    if (d.units.unlockhook)
        times.push(d.units.unlockhook.startedAt + 5);
    const future = times.filter(t => t > view.now);
    return future.length ? Math.min(...future) : 0;
}
