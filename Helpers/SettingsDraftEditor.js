.pragma library

// Selected scalar UI adapter. The native draft owns the baseline, intent and
// ABA/conflict fences; this object contains only UI lifetime and callbacks.
// The store refuses a draft while an earlier input of this setting is on its
// way. With a queue the draft is then opened as soon as that input has settled,
// and a change made until then waits for it.
function create(store, path, later, queue) {
    var parts = typeof path === "string" ? path.split(".") : path.slice();
    var draft = null;
    var opening = !!queue && store.ready && queue.pending([parts]);
    var waitingApply = null;
    var error = "";
    var closed = false;
    function node(values) {
        var value = values;
        for (var i = 0; i < parts.length - 1; ++i)
            value = value[parts[i]];
        return value;
    }
    function read(values) {
        return node(values)[parts[parts.length - 1]];
    }
    function open() {
        try { draft = store.draft([parts]); }
        catch (failure) { draft = null; }
        return !!draft;
    }
    function fail(code, callback) {
        later(function () {
            if (typeof callback === "function")
                callback({status: "failed", error: {code: code}});
        });
        return false;
    }
    if (!opening && !open())
        return null;
    var editor = {
        initialValue: read(opening ? store.values : draft.values),
        apply: function (value, callback) {
            if (closed || opening || draft?.busy) {
                if (closed || waitingApply || !opening)
                    return fail(closed ? "editor-closed" : "editor-busy", callback);
                waitingApply = {value: store.copyValue([value])[0], callback: callback};
                return true;
            }
            if (error)
                return fail(error, callback);
            try {
                node(draft.values)[parts[parts.length - 1]] = value;
                return draft.apply(function (result) {
                    if (result.status !== "failed")
                        editor.initialValue = read(draft.values);
                    if (typeof callback === "function")
                        callback(result);
                });
            } catch (failure) {
                return fail("editor-input", callback);
            }
        },
        discard: function () {
            if (closed || waitingApply || draft?.busy)
                return false;
            if (draft)
                draft.detach();
            closed = true;
            return true;
        }
    };
    if (opening)
        queue.whenSettled([parts], function (ready) {
            opening = false;
            if (closed)
                return;
            // The value shown was the one on its way. Anything else is another writer's.
            if (!ready || !open())
                error = "settings-owner";
            else if (JSON.stringify(read(draft.values)) !== JSON.stringify(editor.initialValue))
                error = "editor-conflict";
            var next = waitingApply;
            waitingApply = null;
            if (next)
                editor.apply(next.value, next.callback);
        });
    return editor;
}
