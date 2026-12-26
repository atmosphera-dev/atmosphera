.pragma library

// What the value of a manifest entry point means, for the shell and the
// standalone locker. The part before the first "?" or "#" is the literal name
// of a file inside the plugin; the rest belongs to the URL it is loaded from.
// Scripts/python/plugin_entry_path.py is the same rule for the install store
// and the plugin checks, tested with the same examples.

const SCHEME = /^[A-Za-z][A-Za-z0-9+.-]*:/;
const CONTROL = /[\x00-\x1f\x7f]/;

// Whether a literal file name, such as one from an icon list, stays inside the
// folder it is put behind. Every other character is part of the name.
function staysInside(name) {
    return typeof name === "string" && name.trim() !== "" && !CONTROL.test(name) && !name.split("/").includes("..");
}

// {path, suffix}, or null when the entry doesn't name a file inside the plugin.
function parse(entry) {
    if (typeof entry !== "string" || CONTROL.test(entry))
        return null;
    const end = entry.search(/[?#]/);
    const path = end < 0 ? entry : entry.substring(0, end);
    if (!staysInside(path) || path.startsWith("/") || SCHEME.test(path))
        return null;
    return {path: path, suffix: entry.substring(path.length)};
}

// The file of an entry in a plugin's folder. An entry that parse() refuses is
// kept as it is, so that reading it reports the name from the manifest.
function filePath(dir, entry) {
    const parsed = parse(entry);
    return dir + "/" + (parsed ? parsed.path : entry);
}

function url(dir, entry) {
    const parsed = parse(entry);
    return fileUrl(filePath(dir, entry)) + (parsed ? parsed.suffix : "");
}

// The URL of a file. Only the characters that mean something else in a URL are
// encoded; Qt handles the others, and plugins that strip "file://" from the
// URL of their folder still get its path.
function fileUrl(path) {
    return "file://" + path.replace(/[%?#]/g, character => encodeURIComponent(character));
}

// The file a file URL loads: file:///x/Main.qml?v=3 -> /x/Main.qml
function pathForUrl(value) {
    let path = String(value);
    const end = path.search(/[?#]/);
    if (end >= 0)
        path = path.substring(0, end);
    if (path.startsWith("file://"))
        path = path.substring("file://".length);
    try {
        return decodeURIComponent(path);
    } catch (error) {
        return path;
    }
}
