.pragma library

// Volume and mute kept for live application streams. A stream is its node object:
// metadata and numeric ids are shared or reused, so they never name one. `field`
// is "volume" or "muted".
//
// An edit made while an app has one stream is that app's preference and outlives
// the stream. With several streams an edit belongs to the edited stream alone.
function create() {
    let streams = [];
    const preferences = new Map(); // app => {volume, muted}
    let issued = 0;

    function find(node) {
        return streams.find(stream => stream.node === node) ?? null;
    }

    function siblings(app) {
        return streams.filter(stream => stream.shown && stream.app === app);
    }

    // `nodes` are all live streams, `shown` those playing to the default output.
    // Streams that are gone lose everything but their app's preference.
    function update(nodes, shown, appOf) {
        streams = streams.filter(stream => nodes.includes(stream.node));
        for (const node of nodes) {
            let stream = find(node);
            if (stream === null) {
                stream = {"node": node, "key": "stream-" + (++issued), "locks": {}, "observed": null, "writing": ""};
                streams.push(stream);
            }
            const app = appOf(node);
            // An edit stays behind as the old app's preference. The stream goes on
            // from what it plays at now, not from what was seen before that edit.
            if (stream.app !== app)
                stream.observed = null;
            stream.app = app;
            stream.shown = shown.includes(node);
            // Changes are only followed while a stream is shown.
            if (!stream.shown)
                stream.observed = null;
            else if (stream.observed === null && node.audio)
                stream.observed = {"volume": node.audio.volume, "muted": node.audio.muted};
        }
        sharePreferences();
    }

    // A second stream of an app ends the shared preference: each stream takes a
    // copy, except where it already has a value of its own.
    function sharePreferences() {
        for (const [app, preference] of Array.from(preferences)) {
            const several = siblings(app);
            if (several.length < 2)
                continue;
            for (const stream of several)
                stream.locks = Object.assign({}, preference, stream.locks);
            preferences.delete(app);
        }
    }

    // The value the user chose for this stream, if any.
    function chosen(stream, field) {
        return stream.locks[field] ?? preferences.get(stream.app)?.[field];
    }

    function target(node, field) {
        const stream = find(node);
        return stream === null ? undefined : chosen(stream, field) ?? stream.observed?.[field];
    }

    function edit(node, field, value) {
        const stream = find(node);
        if (stream === null)
            return false;
        if (stream.app !== "" && siblings(stream.app).length < 2) {
            preferences.set(stream.app, Object.assign({}, preferences.get(stream.app), {[field]: value}));
            delete stream.locks[field];
        } else {
            stream.locks[field] = value;
        }
        return true;
    }

    // Something else changed the stream. A value the user chose here stands.
    function observe(node, field, value) {
        const stream = find(node);
        if (stream === null || stream.observed === null || stream.writing === field || chosen(stream, field) !== undefined)
            return false;
        stream.observed[field] = value;
        return true;
    }

    // Run our own write to a stream, so its echo is not taken for an outside one.
    function write(node, field, assign) {
        const stream = find(node);
        if (stream === null)
            return;
        stream.writing = field;
        try {
            assign();
        } finally {
            stream.writing = "";
        }
    }

    function keyOf(node) {
        return find(node)?.key ?? "";
    }

    function overrides() {
        const result = {};
        for (const stream of streams) {
            if (stream.observed !== null)
                result[stream.key] = {"volume": target(stream.node, "volume"), "muted": target(stream.node, "muted")};
        }
        return result;
    }

    return {
        "update": update,
        "target": target,
        "edit": edit,
        "observe": observe,
        "write": write,
        "keyOf": keyOf,
        "overrides": overrides
    };
}
