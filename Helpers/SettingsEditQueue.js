.pragma library

// Orders the edits that need a settled setting. The store refuses such an edit
// while an earlier input of the same setting is on its way, for example during
// a save. Here it waits for that input and then has its turn, in the order
// asked. Values and saves stay with the store; this only knows whose turn it is.
//
// The owner calls advance() after every completion and status change of the store.
// unheard(code) gets the refusal of an edit whose editor was closed in between.
function create(store, settled, later, unheard) {
    var waiting = [];
    var running = Object.create(null);
    var steps = Object.create(null);
    var scheduled = false;

    function key(path) {
        return JSON.stringify(path);
    }
    function unsettled(path) {
        return running[key(path)] > 0 || !settled(store.info(path));
    }
    function askedFor(paths) {
        return paths.some(function (path) {
            return waiting.some(function (entry) { return entry.keys.indexOf(key(path)) !== -1; });
        });
    }
    function pending(paths) {
        return paths.some(unsettled) || askedFor(paths);
    }
    // Not from inside a completion: its own callback still has to read the
    // state it completed with, and to ask for its save.
    function advance() {
        if (scheduled || (!waiting.length && !Object.keys(steps).length))
            return;
        scheduled = true;
        later(takeTurns);
    }
    function takeTurns() {
        scheduled = false;
        var blocked = [];
        for (var i = 0; i < waiting.length;) {
            var entry = waiting[i];
            var free = !store.ready || !entry.paths.some(function (path) {
                return blocked.indexOf(key(path)) !== -1 || unsettled(path);
            });
            if (free) {
                waiting.splice(i, 1);
                entry.run(store.ready);
            } else {
                blocked = blocked.concat(entry.keys);
                ++i;
            }
        }
        // Only an entry that still waits can ask what happened before its turn.
        if (!waiting.length && !Object.keys(running).length)
            steps = Object.create(null);
    }

    return {
        unheard: unheard,
        pending: pending,
        // Whether an edit of one of these settings still waits for its turn.
        askedFor: askedFor,
        advance: advance,
        // run(ready) is called once: with true when it is this entry's turn,
        // with false when the store has closed or failed.
        whenSettled: function (paths, run) {
            waiting.push({paths: paths, keys: paths.map(key), run: run});
            advance();
        },
        started: function (paths) {
            paths.forEach(function (path) {
                running[key(path)] = (running[key(path)] || 0) + 1;
            });
        },
        // made: [{path, from, to, kept, copies}], the content revisions around an
        // admitted edit, and whether every row it found is still at its index.
        finished: function (paths, made) {
            paths.forEach(function (path) {
                if (--running[key(path)] === 0)
                    delete running[key(path)];
            });
            made.forEach(function (step) {
                (steps[key(step.path)] = steps[key(step.path)] || []).push(step);
            });
            advance();
        },
        // The list copies made between two revisions, or null when anything else
        // than row-keeping edits of this queue lies between them.
        rowsKept: function (path, from, to) {
            var copies = [];
            var kept = (steps[key(path)] || []).every(function (step) {
                if (from === to || step.from !== from)
                    return true;
                from = step.to;
                copies = copies.concat(step.copies);
                return step.kept;
            });
            return kept && from === to ? copies : null;
        }
    };
}

// Edits name rows by the index they were shown at. Moves them onto lists that
// have since grown at the end: a row keeps its index, and what was meant for the
// end goes to the new end.
//   lists         [{shown, grown}], rows shown when captured and added since
//   targetOf      (endpoint or undefined) -> index in lists
//   alreadyCopied (from, to) -> whether an earlier edit has made this very copy
function moveEdits(edits, lists, targetOf, alreadyCopied) {
    var sizes = lists.map(function (list) {
        return {kept: list.shown, total: list.shown, grown: list.grown};
    });
    function sizeOf(endpoint) {
        var size = sizes[targetOf(endpoint)];
        if (!size)
            throw new Error("list-edit-operation");
        return size;
    }
    function place(size, index, inserting) {
        if (!Number.isSafeInteger(index) || index < 0 || index > size.total || (!inserting && index === size.total))
            throw new Error("list-edit-operation");
        return index < size.kept ? index : index + size.grown;
    }
    function take(size, index) {
        var moved = place(size, index, false);
        if (index < size.kept)
            size.kept--;
        size.total--;
        return moved;
    }
    function put(size, index) {
        var moved = place(size, index, true);
        if (index < size.kept)
            size.kept++;
        size.total++;
        return moved;
    }
    return edits.filter(function (edit) {
        if (edit.op === "copy") {
            var from = targetOf(edit.from);
            var to = targetOf(edit.to);
            var source = sizeOf(edit.from);
            var done = alreadyCopied(from, to);
            var grown = done ? lists[to].shown + lists[to].grown - source.total : source.grown;
            if (grown < 0)
                throw new Error("list-edit-conflict");
            sizes[to] = {kept: source.kept, total: source.total, grown: grown};
            return !done;
        }
        if (edit.op === "transfer") {
            edit.from.index = take(sizeOf(edit.from), edit.from.index);
            edit.to.index = put(sizeOf(edit.to), edit.to.index);
            return true;
        }
        var size = sizeOf(edit.at);
        if (edit.op === "insert") {
            edit.index = put(size, edit.index);
        } else if (edit.op === "remove") {
            edit.index = take(size, edit.index);
        } else if (edit.op === "move") {
            edit.index = take(size, edit.index);
            edit.to = put(size, edit.to);
        } else {
            edit.index = place(size, edit.index, false);
        }
        return true;
    });
}
