.pragma library
.import Fio 1.0 as Fio
.import "../../Helpers/PortalPaths.js" as PortalPaths

// One location value: text when it round-trips, otherwise the exact URI.
function pathString(location) {
    var text = location.text;
    return !text.includes("\ufffd") || Fio.Files.location(text).uri === location.uri ? text : location.uri;
}

function isText(path) { return path.startsWith("/"); }

function nameIsText(path) {
    var location = Fio.Files.location(path);
    return location.valid && location.parent.child(location.name).uri === location.uri;
}

// Image/media libraries require a text path; our own text reader does not.
function canDecode(path) { return isText(path); }

function uri(path) {
    if (isText(path)) return PortalPaths.pathToUri(path);
    var decoded = PortalPaths.uriToPath(path);
    var location = Fio.Files.location(path);
    return (decoded.ok || decoded.error === "invalid UTF-8") && location.valid
        ? {ok: true, uri: location.uri} : {ok: false, error: "local-path-only"};
}

function readerCode(shellDir, code) {
    return "import sys\nsys.path.insert(0, " + JSON.stringify(shellDir + "/Scripts/python/src/filechooser")
        + ")\nfrom locations import path_bytes, path_value\n" + code;
}

function comparePriorityPaths(paths, lhs, rhs) {
    return Number(paths.has(rhs)) - Number(paths.has(lhs));
}

function names(text, multiple) {
    if (typeof text !== "string" || !text || text.includes("\u0000"))
        return {ok: false, error: "invalid-name"};
    if (!text.startsWith('"'))
        return {ok: true, values: [text]};
    var values = [], value = "", quoted = false, closed = false;
    for (var i = 0; i < text.length; i++) {
        var c = text[i];
        if (quoted) {
            if (c === "\\" && ['"', "\\"].includes(text[i + 1])) value += text[++i];
            else if (c === '"') { quoted = false; closed = true; }
            else value += c;
        } else if (c === '"' && !closed) quoted = true;
        else if (/\s/.test(c) && closed) {
            if (value) values.push(value);
            value = ""; closed = false;
        } else return {ok: false, error: "invalid-name"};
    }
    if (quoted || !closed || !value) return {ok: false, error: "invalid-name"};
    values.push(value);
    return values.length > 1 && !multiple ? {ok: false, error: "invalid-name"} : {ok: true, values: values};
}

function local(text, base, home) {
    if (!text || text.includes("\u0000")) return {ok: false, error: "invalid-name"};
    if (/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) {
        var converted = uri(text);
        if (!converted.ok) return {ok: false, error: "local-path-only"};
        return {ok: true, path: pathString(Fio.Files.location(converted.uri))};
    }
    if (text === "~" || text.startsWith("~/")) text = home + text.slice(1);
    else if (text.startsWith("~")) return {ok: false, error: "local-path-only"};
    if (!text.startsWith("/")) text = join(base, text);
    if (!text) return {ok: false, error: "invalid-name"};
    if (!isText(text)) return {ok: true, path: text};
    var parts = [];
    for (var part of text.split("/")) {
        if (!part) continue;
        // Dot components have filesystem semantics: file/. is invalid, and
        // link/.. traverses a physical parent. Only the filesystem owner can
        // validate them before normalization.
        parts.push(part);
    }
    return {ok: true, path: "/" + parts.join("/")};
}

function completionQuery(value, base, home) {
    var uri = /^[a-z][a-z0-9+.-]*:\/\//i.test(value);
    if (uri) {
        var decoded = local(value, base, home);
        if (!decoded.ok) return decoded;
        // Location strips trailing separators. Preserve the typed "inside"
        // intent, but split folder and stem only after decoding the whole URI.
        var inside = /(?:\/|%2f)$/i.test(value);
        return {ok: true, uri: true, head: "", folder: inside ? decoded.path : parent(decoded.path),
            stem: inside ? "" : leaf(decoded.path)};
    }
    var slash = value.lastIndexOf("/");
    var head = slash >= 0 ? value.slice(0, slash + 1) : "";
    var stem = value.slice(slash + 1);
    if (value === "~") { head = "~/"; stem = ""; }
    var folder = local(head || base, base, home);
    return folder.ok ? {ok: true, uri: false, head: head, folder: folder.path, stem: stem} : folder;
}

function quote(values) {
    if (values.length <= 1 && (!values.length || !values[0].startsWith('"'))) return values[0] || "";
    return values.map(value => '"' + value.replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"').join(" ");
}

function parent(path) { return pathString(Fio.Files.location(path).parent); }
function leaf(path) {
    return path.startsWith("file://") ? Fio.Files.location(path).name : path.slice(path.lastIndexOf("/") + 1);
}
function join(folder, name) {
    var encoded = isText(folder) ? null : PortalPaths.pathToUri("/" + name);
    return encoded && !encoded.ok ? "" : (folder === "/" ? "" : folder) + "/" + (encoded ? encoded.uri.slice(8) : name);
}

function folderDisplayName(paths, currentPath) {
    return quote((paths.length ? paths : [currentPath]).map(path => leaf(path) || "/"));
}

function breadcrumbs(path, home) {
    if (!path) return [];
    if (!isText(path)) {
        var location = Fio.Files.location(path);
        return location.ancestors.concat([location]).map(part => ({
            name: part.isRoot ? "/" : part.name, path: pathString(part)
        }));
    }
    var inside = path === home || path.startsWith(home === "/" ? "/" : home + "/");
    var result = [{name: inside ? "Home" : "/", path: inside ? home : "/"}];
    var current = inside ? home : "";
    for (var part of (inside ? path.slice(home.length) : path).split("/")) {
        if (!part) continue;
        current = (current === "/" ? "" : current) + "/" + part;
        result.push({name: part, path: current});
    }
    return result;
}
