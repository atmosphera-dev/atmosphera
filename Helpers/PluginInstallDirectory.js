.pragma library

// Which folder of an installed plugin is in use, for the shell and for the
// standalone locker. The install store (Scripts/python/plugin-install-store.py)
// owns the layout: .versions.json names the active version. A plugin it has not
// versioned yet runs from its flat folder, or from the .flat- folder that an
// interrupted move left behind.

const RECORD = "@@PLUGIN_FILE@@";
const VERSION = /^[0-9]+\.[0-9]+\.[0-9]+$/;
const KEY = /^(?:(?:[a-f0-9]{6}|builtin):)?[a-zA-Z0-9_-]+$/;

// Prints every file the choice can depend on, each after a "RECORD key/name"
// line. Only regular files are read, so a damaged install cannot block it.
const LIST_SCRIPT = `
emit() {
  [ -f "$2" ] || return 0
  printf '\\n${RECORD}%s/%s\\n' "$key" "$1"
  cat -- "$2"
}
root=$1
shift
for key do
  folder=$root/$key
  [ -L "$folder" ] && continue
  emit selection "$folder/.versions.json"
  for version in "$folder"/[0-9]*; do
    [ -L "$version" ] || emit "\${version##*/}" "$version/manifest.json"
  done
  emit moving "$root/.flat-$key/manifest.json"
  emit flat "$folder/manifest.json"
done
`;

// Prints a file of a plugin, unless links lead it out of the plugin's folder.
const READ_SCRIPT = `
root=$(realpath -e -- "$1") || exit 1
file=$(realpath -e -- "$1/$2") || exit 1
case $file in "$root"/*) ;; *) exit 1 ;; esac
[ -f "$file" ] || exit 1
exec cat -- "$file"
`;

function versionDirectory(pluginsDir, key, version) {
    return pluginsDir + "/" + key + "/" + version;
}

function parseObject(text) {
    try {
        const value = JSON.parse(text);
        return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
    } catch (error) {
        return null;
    }
}

function isVersion(value) {
    return typeof value === "string" && VERSION.test(value);
}

// The selected version, null when none is selected, undefined when the
// selection is damaged and says nothing about the folders beside it.
function activeVersion(text) {
    if (text === undefined)
        return null;
    const data = parseObject(text);
    if (!data || data.active === undefined || data.previous === undefined)
        return undefined;
    for (const field of ["active", "previous", "bundled"]) {
        if (data[field] !== undefined && data[field] !== null && !isVersion(data[field]))
            return undefined;
    }
    if (data.cleanupPending !== undefined && (data.cleanupPending !== true || data.active !== null || data.previous !== null))
        return undefined;
    return data.active;
}

function readManifest(text, key, version) {
    const manifest = parseObject(text);
    if (!manifest || manifest.id !== key.split(":").pop() || !isVersion(manifest.version))
        return null;
    if (version !== null && manifest.version !== version)
        return null;
    const entries = manifest.entryPoints;
    const complete = manifest.name && manifest.author && manifest.description
        && entries !== null && typeof entries === "object" && !Array.isArray(entries);
    return complete ? manifest : null;
}

// files: text by name, as LIST_SCRIPT names them. Returns null when the plugin
// has no usable folder. It never falls back to another version.
function inUse(pluginsDir, key, files) {
    const active = activeVersion(files.selection);
    if (active === undefined)
        return null;
    const moving = active === null && files.moving !== undefined;
    const manifest = readManifest(files[active !== null ? active : moving ? "moving" : "flat"], key, active);
    if (!manifest)
        return null;
    const dir = active !== null ? versionDirectory(pluginsDir, key, active) : pluginsDir + (moving ? "/.flat-" : "/") + key;
    return {key: key, dir: dir, manifest: manifest};
}

function listCommand(pluginsDir, keys) {
    return ["sh", "-c", LIST_SCRIPT, "sh", pluginsDir].concat(keys.filter(key => KEY.test(key)));
}

// The plugins in LIST_SCRIPT's output that have a folder in use.
function installed(pluginsDir, output) {
    const plugins = new Map();
    for (const record of String(output || "").split("\n" + RECORD).slice(1)) {
        const end = record.indexOf("\n");
        const slash = record.indexOf("/");
        if (slash < 0 || end < slash)
            continue;
        const key = record.substring(0, slash);
        if (!plugins.has(key))
            plugins.set(key, Object.create(null));
        plugins.get(key)[record.substring(slash + 1, end)] = record.substring(end + 1);
    }
    return Array.from(plugins.keys()).map(key => inUse(pluginsDir, key, plugins.get(key))).filter(plugin => plugin !== null);
}

// The install store's rule for the files a manifest names.
function isInnerPath(file) {
    return typeof file === "string" && file.trim() !== "" && !file.includes("\0") && !file.startsWith("/") && !file.split("/").includes("..");
}

function readCommand(dir, file) {
    return ["sh", "-c", READ_SCRIPT, "sh", dir, file];
}
