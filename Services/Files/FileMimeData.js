.pragma library

// Shared MIME data as text in, one snapshot out, and the filename patterns that
// data and portal filters use. Reading files stays in FileTypes.
var tables = ["globs2", "aliases", "subclasses"];

function rows(text) {
    return (text || "").split("\n").filter(line => line !== "" && line[0] !== "#");
}

function pairs(text) {
    return rows(text).map(line => line.trim().split(/\s+/)).filter(pair => pair.length === 2);
}

function parseGlobs(text) {
    return rows(text).map(line => line.split(":")).filter(fields => fields.length >= 3).map(fields => ({
        "mime": fields[1], "pattern": fields[2], "sensitive": fields[3] === "cs"
    }));
}

// roots: one {globs2, aliases, subclasses} per data folder, most important
// first. A folder can replace a type's patterns from less important folders by
// listing __NOGLOBS__ for it. Names are data, so no map has a prototype.
function merge(roots) {
    var globs = [], seen = new Set(), replaced = new Set();
    var aliases = Object.create(null), parents = Object.create(null);
    for (var root of roots) {
        var entries = parseGlobs(root.globs2);
        for (var entry of entries) {
            var key = [entry.mime, entry.pattern, entry.sensitive].join("\n");
            if (entry.pattern === "__NOGLOBS__" || replaced.has(entry.mime) || seen.has(key))
                continue;
            seen.add(key);
            globs.push(entry);
        }
        for (var marker of entries)
            if (marker.pattern === "__NOGLOBS__")
                replaced.add(marker.mime);
        for (var alias of pairs(root.aliases))
            if (aliases[alias[0]] === undefined)
                aliases[alias[0]] = alias[1];
        for (var edge of pairs(root.subclasses))
            if (!(parents[edge[0]] || []).includes(edge[1]))
                parents[edge[0]] = (parents[edge[0]] || []).concat([edge[1]]);
    }
    return { "globs": globs, "aliases": aliases, "parents": parents };
}

// Shell-style patterns, including bracket expressions. A wildcard stands for
// any filename character, and a filename may contain line breaks.
function globExpression(pattern) {
    var expression = "^";
    for (var i = 0; i < pattern.length; i++) {
        var ch = pattern[i];
        if (ch === "*")
            expression += "[\\s\\S]*";
        else if (ch === "?")
            expression += "[\\s\\S]";
        else if (ch === "[" && pattern.indexOf("]", i + 1) > i + 1) {
            var end = pattern.indexOf("]", i + 1);
            var range = pattern.slice(i + 1, end);
            expression += "[" + (range[0] === "!" ? "^" + range.slice(1) : range) + "]";
            i = end;
        } else
            expression += ch.replace(/[\\^$.*+?()[\]{}|]/g, "\\$&");
    }
    return expression + "$";
}

// Never executes a caller's pattern as a regular expression of its own.
function matchesGlob(name, pattern, sensitive) {
    try {
        return new RegExp(globExpression(pattern), sensitive ? "" : "i").test(name);
    } catch (error) {
        return false;
    }
}

function matchesMime(data, actual, requested, seen) {
    actual = data.aliases[actual] || actual;
    requested = data.aliases[requested] || requested;
    if (matchesGlob(actual, requested, true))
        return true;
    if (seen.includes(actual))
        return false;
    var visited = seen.concat([actual]);
    return (data.parents[actual] || []).some(parent => matchesMime(data, parent, requested, visited));
}
