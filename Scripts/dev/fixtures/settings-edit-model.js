.pragma library
.import "Helpers/SettingsListCommands.js" as Lists
.import "Helpers/SettingsEditQueue.js" as Queue

// Random editors on a stand-in for the settings store, compared with a reference that
// makes the same intents one after the other on rows it knows by identity (uid).
// The stand-in follows ConfigQml 0.5.7: inputs are fenced and covered as in
// configrecordlistcommands.cpp, published and installed as in configworker.cpp and
// configstore.cpp. Every step of it is a separate event, in random order.
var SHARED = ["left", "center", "right"].map(function (section) { return ["bar", "widgets", section]; });
var SCREENS = ["bar", "screenOverrides"];
var PATHS = SHARED.concat([SCREENS]);
var POLICY = {"bar-left": SHARED[0], "bar-center": SHARED[1], "bar-right": SHARED[2], "bar-screens": SCREENS,
              "screen-left": SCREENS, "screen-center": SCREENS, "screen-right": SCREENS};
var MONITORS = ["A", "B", "C"];

function key(path) { return path.join("."); }
function clone(value) { return value === undefined ? undefined : JSON.parse(JSON.stringify(value)); }
// A monitor's record that the store made for a copy has only a name.
function identity(row) { return row.uid || "m" + row.name; }
function canonical(value) {
    if (Array.isArray(value))
        return "[" + value.map(canonical).join() + "]";
    if (value === null || typeof value !== "object")
        return JSON.stringify(value);
    return "{" + Object.keys(value).sort().map(function (name) { return name + ":" + canonical(value[name]); }).join() + "}";
}
function random(seed) {
    var state = seed * 7919 + 13 | 0;
    function next(limit) {
        state = state + 0x6D2B79F5 | 0;
        var t = Math.imul(state ^ state >>> 15, 1 | state);
        t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
        return ((t ^ t >>> 14) >>> 0) % limit;
    }
    return {below: next, chance: function (percent) { return next(100) < percent; },
            of: function (list) { return list[next(list.length)]; }};
}

// The list at an address, null when it isn't there. With ensure it is made.
function listAt(value, address, ensure) {
    for (var part of address) {
        var next;
        if (part.index !== undefined) {
            next = value[part.index];
        } else if (part.field !== undefined) {
            next = value.find(function (row) { return row[part.field] === part.equals; });
            if (!next && ensure)
                value.push(next = {name: part.equals});
        } else {
            next = value[part.key];
            if (!next && ensure)
                next = value[part.key] = part.key === "widgets" ? {} : [];
        }
        if (!next)
            return null;
        value = next;
    }
    return value;
}

function makeStore(rng, values) {
    var gui = {values: clone(values), info: {}};
    var worker = {values: clone(values), intent: {}, gens: {}, inputs: {}, content: {}, prev: {}, prefix: 0, generation: 1};
    var commands = [], packets = [], history = [];
    var sequence = 0, request = 0, saving = null;
    PATHS.forEach(function (path) {
        var k = key(path);
        worker.intent[k] = worker.gens[k] = worker.inputs[k] = 0;
        worker.content[k] = JSON.stringify([values[k], 0]);
        worker.prev[k] = {latestInput: 0, workerCovered: 0, pathGeneration: 0, contentRevision: 1, intentRevision: 0, publicationGeneration: 1};
        gui.info[k] = clone(worker.prev[k]);
    });
    function publish(result, callback) {
        worker.generation++;
        var packet = {info: {}, values: {}, result: result, callback: callback};
        PATHS.forEach(function (path) {
            var k = key(path), before = worker.prev[k];
            var content = JSON.stringify([worker.values[k], worker.intent[k]]);
            var same = content === worker.content[k];
            worker.content[k] = content;
            var changed = !same || worker.gens[k] !== before.pathGeneration;
            var state = {latestInput: worker.inputs[k], workerCovered: Math.max(worker.prefix, worker.inputs[k]),
                         pathGeneration: worker.gens[k], contentRevision: before.contentRevision + (same ? 0 : 1),
                         intentRevision: worker.intent[k], publicationGeneration: changed ? worker.generation : before.publicationGeneration};
            worker.prev[k] = state;
            if (changed) {
                packet.info[k] = clone(state);
                packet.values[k] = clone(worker.values[k]);
            }
        });
        packets.push(packet);
    }
    function cover(command) {
        worker.prefix = command.sequence;
        Object.keys(command.gens).forEach(function (k) {
            worker.gens[k] = command.gens[k];
            worker.inputs[k] = command.sequence;
        });
    }
    function endpoints(command) {
        var all = [{policyId: command.id, listAddress: command.options.listAddress, generation: command.options.generation}];
        command.options.edits.forEach(function (edit) {
            [edit.from, edit.to && typeof edit.to === "object" ? edit.to : null, edit.at].forEach(function (value) { if (value) all.push(value); });
        });
        return all;
    }
    function edited(command) {
        var next = clone(worker.values);
        var need = function (ok) { if (!ok) throw new Error("list-edit-operation"); };
        command.options.edits.forEach(function (edit) {
            var find = function (end) { return listAt(next[key(POLICY[end.policyId])], end.listAddress, end.ensure); };
            if (edit.op === "copy") {
                need(!edit.from.ensure && !listAt(next[key(POLICY[edit.to.policyId])], edit.to.listAddress, false) && find(edit.from));
                var rows = clone(find(edit.from));
                var made = find(Object.assign({}, edit.to, {ensure: true}));
                rows.forEach(function (row) { made.push(row); });
                return;
            }
            if (edit.op === "transfer") {
                var from = find(edit.from), row = from && from[edit.from.index];
                need(row);
                from.splice(edit.from.index, 1);
                var to = find(edit.to);
                need(to && edit.to.index <= to.length);
                to.splice(edit.to.index, 0, row);
                return;
            }
            var list = find(edit.at || {policyId: command.id, listAddress: command.options.listAddress, ensure: command.options.ensure});
            need(list && edit.index >= 0 && edit.index <= list.length - (edit.op === "insert" ? 0 : 1));
            if (edit.op === "insert") list.splice(edit.index, 0, clone(edit.value));
            else if (edit.op === "remove") list.splice(edit.index, 1);
            else if (edit.op === "set") list[edit.index][edit.field] = clone(edit.value);
            else if (edit.op === "unset") delete list[edit.index][edit.field];
            else {
                need(edit.to < list.length);
                list.splice(edit.to, 0, list.splice(edit.index, 1)[0]);
            }
        });
        return next;
    }
    function finish(command, status, code) {
        publish({requestId: String(command.request), status: status, error: code ? {code: code} : undefined}, command.callback);
    }
    function accept(command, next) {
        Object.keys(command.gens).forEach(function (k) { worker.intent[k]++; });
        worker.values = next;
    }
    var store = {
        ready: true, completed: function () {}, history: history, gui: gui, worker: worker,
        info: function (path) {
            var info = gui.info[key(path)], text = {declared: true};
            Object.keys(info).forEach(function (name) { text[name] = String(info[name]); });
            return text;
        },
        copyValue: clone,
        get values() {
            return {bar: {widgets: {left: gui.values["bar.widgets.left"], center: gui.values["bar.widgets.center"], right: gui.values["bar.widgets.right"]},
                          screenOverrides: gui.values["bar.screenOverrides"]}};
        },
        ask: function (command, written) {
            command.sequence = ++sequence;
            command.request = ++request;
            command.gens = {};
            written.forEach(function (k) {
                command.gens[k] = ++gui.info[k].pathGeneration;
                gui.info[k].latestInput = sequence;
            });
            commands.push(command);
            return String(command.request);
        },
        editRecordList: function (id, options, callback) {
            var command = {kind: "edit", id: id, options: clone(options), callback: callback, fences: {}};
            var written = {};
            store.sent(command.options.edits[0].tag, command.options.edits);
            endpoints(command).forEach(function (end) { command.fences[key(POLICY[end.policyId])] = clone(gui.info[key(POLICY[end.policyId])]); });
            command.options.edits.forEach(function (edit) {
                if (edit.op === "transfer" || edit.op === "copy") {
                    written[key(POLICY[edit.to.policyId])] = true;
                    if (edit.op === "transfer") written[key(POLICY[edit.from.policyId])] = true;
                } else written[key(POLICY[edit.at ? edit.at.policyId : id])] = true;
            });
            return store.ask(command, Object.keys(written));
        },
        write: function (k, value) {
            store.ask({kind: "write", key: k, value: clone(value)}, [k]);
            gui.values[k] = clone(value);
        },
        save: function () { commands.push({kind: "save", request: ++request}); },
        // Someone else's change to the file
        external: function (k, value) {
            if (saving) return;
            worker.values[k] = clone(value);
            history.push({key: k, value: clone(value)});
            publish(null, null);
        },
        work: function () {
            if (saving) {
                finish(saving, "saved");
                saving = null;
                return true;
            }
            var command = commands.shift();
            if (!command) return false;
            if (command.kind === "save") {
                saving = command;
                return true;
            }
            if (!store.ready) {
                cover(command);
                finish(command, "failed", "store-closed");
                return true;
            }
            if (command.kind === "write") {
                cover(command);
                var written = clone(worker.values);
                written[command.key] = clone(command.value);
                accept(command, written);
                history.push({key: command.key, value: clone(command.value)});
                finish(command, "accepted");
                return true;
            }
            var stale = endpoints(command).some(function (end) {
                var k = key(POLICY[end.policyId]), fence = command.fences[k], now = worker.prev[k];
                return end.generation !== String(now.publicationGeneration) || fence.latestInput > fence.workerCovered
                        || fence.pathGeneration !== worker.gens[k] || fence.contentRevision !== now.contentRevision;
            });
            var next = null, code = stale ? "list-edit-conflict" : rng.chance(6) ? "schema" : "";
            if (!code)
                try { next = edited(command); } catch (error) { code = error.message; }
            cover(command);
            if (next) {
                accept(command, next);
                history.push({tag: command.options.edits[0].tag, values: clone(next), keys: Object.keys(command.fences)});
            }
            finish(command, next ? "admitted" : "failed", code);
            return true;
        },
        deliver: function () {
            var packet = packets.shift();
            if (!packet) return false;
            Object.keys(packet.info).forEach(function (k) {
                var state = gui.info[k], next = packet.info[k];
                if (next.workerCovered < state.latestInput || next.pathGeneration !== state.pathGeneration || next.workerCovered < state.workerCovered)
                    return;
                gui.info[k] = Object.assign({}, next, {latestInput: Math.max(state.latestInput, next.latestInput)});
                gui.values[k] = packet.values[k];
            });
            if (packet.result) {
                store.completed();
                if (packet.callback) packet.callback(packet.result);
            }
            return true;
        }
    };
    return store;
}

// ---- The reference: one intent on rows that have an identity ----
function place(rows, before, row) {
    var at = before === null ? rows.length : rows.findIndex(function (other) { return identity(other) === before; });
    if (at < 0) throw new Error("the row to stand before is gone");
    rows.splice(at, 0, row);
}
function rowIn(rows, uid) {
    var at = rows.findIndex(function (row) { return identity(row) === uid; });
    if (at < 0) throw new Error("its row " + uid + " is gone");
    return at;
}
function applyIntent(values, steps) {
    function find(list, ensure) {
        var rows = listAt(values[list.key], list.address, ensure);
        if (!rows) throw new Error("its list is gone");
        return rows;
    }
    steps.forEach(function (step) {
        if (step.op === "copy") {
            if (!listAt(values[step.to.key], step.to.address, false)) {
                var made = find(step.to, true);
                find(step.from).forEach(function (row) { made.push(clone(row)); });
            }
            return;
        }
        if (step.op === "field" || step.op === "clear") {
            var records = values[key(SCREENS)];
            var at = records.findIndex(function (record) { return record.name === step.name; });
            if (step.op === "field") {
                if (at < 0) records.push({name: step.name, uid: step.uid, [step.field]: step.value});
                else records[at][step.field] = step.value;
            } else if (at >= 0) records.splice(at, 1);
            return;
        }
        var rows = find(step.list, step.op === "insert");
        if (step.op === "insert") return place(rows, step.before, clone(step.row));
        var index = rowIn(rows, step.uid);
        if (step.op === "set") rows[index][step.field] = step.value;
        else if (step.op === "unset") delete rows[index][step.field];
        else {
            var row = rows.splice(index, 1)[0];
            if (step.op === "move") place(rows, step.before, row);
            else if (step.op === "transfer") place(find(step.to, true), step.before, row);
        }
    });
}

function run(seed) {
    var rng = random(seed);
    var names = 0, tags = 0, unheard = 0, problem = "";
    var stats = {asked: 0, admitted: 0, afterWait: 0, ontoGrown: 0, copiedBefore: 0, refused: 0, unheard: 0};
    function row() { return {id: "W", uid: "w" + ++names}; }
    function rows(limit) { var made = []; for (var i = rng.below(limit + 1); i > 0; --i) made.push(row()); return made; }
    function record(name, own) {
        var made = {name: name, uid: "m" + name};
        if (own) made.widgets = {left: rows(3), center: rows(2), right: rows(2)};
        return made;
    }
    var start = {"bar.widgets.left": rows(4), "bar.widgets.center": rows(3), "bar.widgets.right": rows(2),
                 "bar.screenOverrides": MONITORS.slice(0, rng.below(4)).map(function (name) { return record(name, rng.chance(60)); })};
    var store = makeStore(rng, start);
    var laters = [];
    var queue = Queue.create(store, Lists.settled, function (callback) { laters.push(callback); }, function () { unheard++; });
    store.completed = queue.advance;
    store.sent = function (tag, edits) { intents[tag].sent = edits; };
    var editors = [], intents = {};
    function report(text) { if (!problem) problem = "seed " + seed + ": " + text; }
    function shown(target) { return clone(listAt(store.gui.values[target.key], target.address, false) || []); }

    function open(wantedKind, wantedName) {
        var kind = wantedKind === undefined ? rng.below(4) : wantedKind, targets = [], inherits = false, screens = store.gui.values["bar.screenOverrides"];
        if (kind === 0) {
            targets = SHARED.slice().sort(function () { return rng.below(3) - 1; }).slice(0, 1 + rng.below(3))
                .map(function (path) { return {path: path, address: []}; });
        } else if (kind === 1) {
            var at = screens.findIndex(function (one) { return !!one.widgets; });
            if (at < 0) return;
            targets = ["left", "center", "right"].slice(0, 1 + rng.below(3)).map(function (section) {
                return {path: SCREENS, address: [{index: at}, {key: "widgets"}, {key: section}], name: screens[at].name};
            });
        } else if (kind === 2) {
            var name = wantedName || rng.of(MONITORS);
            inherits = !screens.some(function (one) { return one.name === name && one.widgets; });
            targets = ["left", "center", "right"].map(function (section) {
                return {path: SCREENS, address: [{field: "name", equals: name}, {key: "widgets"}, {key: section}], ensure: true};
            });
            if (inherits) targets = targets.concat(SHARED.map(function (path) { return {path: path, address: []}; }));
        } else targets = [{path: SCREENS, address: []}];
        targets.forEach(function (target) { target.key = key(target.path); });
        var session = Lists.create(store, targets[0].path, targets[0].address, targets.slice(1).map(function (target) {
            return {path: target.path, listAddress: target.address, ensure: target.ensure === true};
        }), {ensure: targets[0].ensure === true}, function (callback) { laters.push(callback); }, queue);
        if (!session) return report("no editor for a list that is shown");
        // What the reference looks for: the list of a monitor, not of an index
        targets.forEach(function (target) {
            target.list = {key: target.key, address: target.name === undefined ? target.address
                                                                               : [{field: "name", equals: target.name}].concat(target.address.slice(1))};
        });
        var views = targets.map(shown);
        if (inherits) for (var i = 0; i < 3; ++i) views[i] = shown(targets[3 + i]);
        editors.push({session: session, targets: targets, views: views, inherits: inherits, waited: session.waited, open: true,
                      ends: targets.map(function (target, index) { return session.target(index); }), usesOld: rng.chance(50)});
    }

    function ask(editor, make, callback) {
        var intent = {tag: ++tags, results: [], editor: editor, steps: []};
        intents[intent.tag] = intent;
        stats.asked++;
        make(intent);
        return intent;
    }
    function settle(intent, result) {
        intent.results.push(result.status);
        intent.code = result.error ? result.error.code : "";
        var editor = intent.editor;
        if (result.status !== "admitted" || !editor.targets) return;
        if (editor.waited && intent.waited) stats.afterWait++;
        if (result.refreshState !== "current") return;
        var used = {};
        intent.keys.forEach(function (k) { used[k] = true; });
        editor.targets.forEach(function (target, index) { if (used[target.key]) editor.views[index] = shown(target); });
        editor.waited = false;
        editor.inherits = false;
        editor.usesOld = false;
    }
    function submit(editor) {
        ask(editor, function (intent) {
            var session = editor.session, edits = [], keys = {}, view = editor.views.map(clone);
            var lists = editor.inherits ? 3 : Math.min(editor.targets.length, 3);
            var end = function (index, ensure) {
                keys[editor.targets[index].key] = true;
                var value = editor.usesOld ? clone(editor.ends[index]) : session.target(index);
                if (ensure === false) delete value.ensure;
                return value;
            };
            keys[editor.targets[0].key] = true;
            if (editor.inherits)
                for (var i = 0; i < 3; ++i) {
                    edits.push({op: "copy", from: end(3 + i, false), to: end(i)});
                    intent.steps.push({op: "copy", from: editor.targets[3 + i].list, to: editor.targets[i].list});
                }
            for (var count = 1 + rng.below(3); count > 0; --count) {
                var t = rng.below(lists), list = editor.targets[t].list, sim = view[t];
                var records = list.address.length === 0 && list.key === "bar.screenOverrides";
                var op = sim.length ? rng.of(["set", "set", "unset", "remove", "insert", "insert", "move", lists > 1 ? "transfer" : "set"]) : "insert";
                var index = op === "insert" ? rng.chance(60) ? sim.length : rng.below(sim.length + 1) : rng.below(sim.length || 1);
                var edit = {op: op, index: index}, step = {op: op, list: list, uid: sim[index] && identity(sim[index])};
                if (op === "insert") {
                    edit.value = records ? record("X" + ++names, rng.chance(30)) : row();
                    step.row = clone(edit.value);
                    step.before = step.uid === undefined ? null : step.uid;
                    sim.splice(index, 0, clone(edit.value));
                } else if (op === "set") {
                    edit.field = step.field = records && rng.chance(60) ? "widgets" : "f" + rng.below(3);
                    edit.value = step.value = edit.field === "widgets" ? {left: rows(4), center: rows(3), right: rows(3)} : intent.tag * 10 + count;
                } else if (op === "unset") {
                    edit.field = step.field = "f" + rng.below(3);
                } else {
                    var taken = sim.splice(index, 1)[0];
                    if (op === "move") {
                        edit.to = rng.below(sim.length + 1);
                        step.before = edit.to < sim.length ? identity(sim[edit.to]) : null;
                        sim.splice(edit.to, 0, taken);
                    } else if (op === "transfer") {
                        var other = (t + 1 + rng.below(lists - 1)) % lists, goal = view[other];
                        var to = rng.chance(60) ? goal.length : rng.below(goal.length + 1);
                        step.to = editor.targets[other].list;
                        step.before = to < goal.length ? identity(goal[to]) : null;
                        goal.splice(to, 0, taken);
                        edit = {op: op, from: Object.assign(end(t, false), {index: index}), to: Object.assign(end(other), {index: to})};
                    }
                }
                if (op !== "transfer" && (t !== 0 || rng.chance(30))) edit.at = end(t);
                edits.push(edit);
                intent.steps.push(step);
            }
            edits.forEach(function (edit) { edit.tag = intent.tag; });
            intent.keys = Object.keys(keys);
            intent.waited = queue.pending(editor.targets.map(function (target) { return target.path; }));
            intent.asked = clone(edits);
            session.submit(edits, function (result) { settle(intent, result); });
            // Nothing the caller does to its own copy afterwards may count.
            edits.forEach(function (edit) { edit.index = 77; });
        });
    }
    // Two editors for the same rows, used right after each other
    function quickPair() {
        var kind = rng.chance(50) ? 2 : rng.below(4), name = rng.of(MONITORS);
        for (var i = 0; i < 2; ++i) {
            var before = editors.length;
            open(kind, name);
            if (editors.length > before) submit(editors[before]);
        }
    }
    // One change that is worked out from the rows at its turn
    function oneShot() {
        ask({}, function (intent) {
            var name = rng.of(MONITORS), field = "f" + rng.below(3), clear = rng.chance(20), list = rng.chance(40) ? rng.of(SHARED) : null;
            var session = Lists.create(store, list || SCREENS, [], undefined, undefined, function (callback) { laters.push(callback); }, queue);
            var added = row();
            intent.keys = [key(list || SCREENS)];
            intent.steps.push(list ? {op: "insert", list: {key: key(list), address: []}, row: added, before: null}
                                   : {op: clear ? "clear" : "field", name: name, uid: "m" + name, field: field, value: intent.tag});
            session.submit(function (now) {
                var at = now.findIndex(function (one) { return one.name === name; });
                if (list) return [{op: "insert", index: now.length, value: added, tag: intent.tag}];
                if (clear) return at < 0 ? [] : [{op: "remove", index: at, tag: intent.tag}];
                return at < 0 ? [{op: "insert", index: now.length, value: {name: name, uid: "m" + name, [field]: intent.tag}, tag: intent.tag}]
                              : [{op: "set", index: at, field: field, value: intent.tag, tag: intent.tag}];
            }, function (result) { settle(intent, result); });
        });
    }
    function outside(values) {
        var k = key(rng.of(PATHS)), list = clone(values[k]);
        if (list.length && rng.chance(70)) {
            var at = rng.below(list.length), kind = rng.below(4);
            if (kind === 0) list[at].outside = ++names;
            else if (kind === 1) list.splice(at, 1);
            else if (kind === 2) list.unshift(list.splice(at, 1)[0]);
            else list = list.reverse();
        } else list = k === "bar.screenOverrides" ? [record(rng.of(MONITORS), true)] : rows(3);
        return [k, list];
    }
    function indices(edits) {
        return JSON.stringify(edits.map(function (edit) { return edit.from ? [edit.from.index, edit.to.index] : [edit.index, edit.to]; }));
    }
    function laterOne() { var next = laters.shift(); if (next) next(); return !!next; }

    for (var event = 20 + rng.below(50); event > 0 && !problem; --event) {
        var what = rng.below(100);
        var live = editors.filter(function (editor) { return editor.open; });
        if (what < 4) quickPair();
        else if (what < 13) { if (live.length < 5) open(); }
        else if (what < 33) { if (live.length) submit(rng.of(live)); }
        else if (what < 41) oneShot();
        else if (what < 44) { if (live.length) { var gone = rng.of(live); gone.session.detach(); gone.open = false; } }
        else if (what < 60) store.work();
        else if (what < 76) store.deliver();
        else if (what < 92) laterOne();
        else if (what < 95) store.save();
        else if (what < 97) store.write.apply(null, outside(store.gui.values));
        else if (what < 99) store.external.apply(null, outside(store.worker.values));
        else if (rng.chance(15)) { store.ready = false; queue.advance(); break; }
    }
    for (var idle = 0; !problem && (store.work() || store.deliver() || laterOne());)
        if (++idle > 5000) report("never comes to rest");
    if (!problem) judge();
    return {problem: problem, stats: stats};

    function judge() {
        var values = clone(start), made = {}, last = {};
        store.history.forEach(function (entry) {
            if (problem) return;
            if (entry.key) { values[entry.key] = clone(entry.value); return; }
            var intent = intents[entry.tag];
            if (made[entry.tag]) return report("edit " + entry.tag + " was made twice");
            made[entry.tag] = true;
            stats.admitted++;
            if (intent.asked && intent.asked.length > intent.sent.length) stats.copiedBefore++;
            else if (intent.asked && indices(intent.asked) !== indices(intent.sent)) stats.ontoGrown++;
            entry.keys.forEach(function (k) {
                if (last[k] > entry.tag) report("edit " + entry.tag + " came after " + last[k] + " in " + k);
                last[k] = Math.max(last[k] || 0, entry.tag);
            });
            try { applyIntent(values, intent.steps); }
            catch (error) { return report("edit " + entry.tag + " was made although " + error.message); }
            if (canonical(values) !== canonical(entry.values))
                report("edit " + entry.tag + " " + JSON.stringify(intent.steps) + " gave " + canonical(entry.values) + " instead of " + canonical(values));
        });
        var silent = 0;
        Object.keys(intents).forEach(function (tag) {
            var intent = intents[tag], results = intent.results, closed = intent.editor.open === false;
            if (results.length > 1) report("edit " + tag + " was answered twice");
            else if (results.length === 0 && !made[tag]) closed ? silent++ : report("edit " + tag + " was lost without an answer");
            else if (results.length === 0 && !closed) report("edit " + tag + " was made without an answer");
            else if (results.length === 1 && (results[0] === "admitted") !== !!made[tag]) report("edit " + tag + " was answered with " + results[0]);
            if (!made[tag]) stats.refused++;
        });
        if (silent !== unheard) report(silent + " edits of closed editors were refused, " + unheard + " reported");
        stats.unheard += unheard;
        if (canonical(store.gui.values) !== canonical(store.worker.values)) report("the store's own two sides differ");
    }
}

// Runs seeds from..to and returns the first problems and the totals.
function runAll(from, to) {
    var problems = [], totals = {};
    for (var seed = from; seed < to; ++seed) {
        var result;
        try { result = run(seed); }
        catch (error) { result = {problem: "seed " + seed + ": " + error + " " + error.stack, stats: {}}; }
        if (result.problem) problems.push(result.problem.slice(0, 1500));
        Object.keys(result.stats).forEach(function (name) { totals[name] = (totals[name] || 0) + result.stats[name]; });
    }
    return JSON.stringify({problems: problems.length, first: problems.slice(0, 2), totals: totals});
}
