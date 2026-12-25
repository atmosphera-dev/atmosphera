.pragma library

// Which folder of an installed plugin is in use, for the shell and for the
// standalone locker. The install store (Scripts/python/plugin-install-store.py)
// owns the layout: .versions.json names the active version. A plugin it has not
// versioned yet runs from its flat folder, or from the .flat- folder that an
// interrupted move left behind. Neither has a .versions.json yet: one without
// an active version means that the plugin was removed.

const VERSION = /^[0-9]+\.[0-9]+\.[0-9]+$/;
const KEY = /^(?:(?:[a-f0-9]{6}|builtin):)?[a-zA-Z0-9_-]+$/;
const HEADER = /^@([0-9]+) ([a-z0-9.]+)$/;

// Prints every file the choice can depend on. "@INDEX NAME" starts a file and
// every line of its contents gets a space in front, so contents can never pass
// for a header. INDEX is the position of the key in the arguments. Only regular
// files are read, so a damaged install cannot block it.
const LIST_SCRIPT = `
emit() {
  [ -e "$2" ] || return 0
  printf '\\n@%s %s\\n' "$index" "$1"
  [ ! -f "$2" ] || LC_ALL=C sed 's/^/ /' < "$2"
}
root=$1
shift
index=-1
for key do
  index=$((index + 1))
  folder=$root/$key
  [ -L "$folder" ] && continue
  emit selection "$folder/.versions.json"
  for version in "$folder"/[0-9]*; do
    name=\${version##*/}
    case $name in *[!0-9.]*) continue ;; esac
    [ -L "$version" ] || emit "$name" "$version/manifest.json"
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

// The selected version, or null when none is selected or the text is damaged.
function selectedVersion(text) {
    const data = parseObject(text);
    if (!data || !isVersion(data.active) || data.previous === undefined || data.cleanupPending !== undefined)
        return null;
    for (const field of ["previous", "bundled"]) {
        if (data[field] !== undefined && data[field] !== null && !isVersion(data[field]))
            return null;
    }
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
    if (files.selection !== undefined) {
        const active = selectedVersion(files.selection);
        const selected = active !== null ? readManifest(files[active], key, active) : null;
        return selected ? {key: key, dir: versionDirectory(pluginsDir, key, active), manifest: selected} : null;
    }
    const moving = files.moving !== undefined;
    const manifest = readManifest(moving ? files.moving : files.flat, key, null);
    return manifest ? {key: key, dir: pluginsDir + (moving ? "/.flat-" : "/") + key, manifest: manifest} : null;
}

function installKeys(keys) {
    return keys.filter(key => KEY.test(key));
}

function listCommand(pluginsDir, keys) {
    return ["sh", "-c", LIST_SCRIPT, "sh", pluginsDir].concat(keys);
}

// The plugins in LIST_SCRIPT's output that have a folder in use. keys are the
// ones given to listCommand.
function installed(pluginsDir, keys, output) {
    const plugins = keys.map(() => Object.create(null));
    let lines = [];
    for (const line of String(output || "").split("\n")) {
        if (line.startsWith(" ")) {
            lines.push(line.substring(1));
            continue;
        }
        const header = HEADER.exec(line);
        if (header && plugins[header[1]])
            plugins[header[1]][header[2]] = lines = [];
    }
    return plugins.map((files, index) => {
        for (const name of Object.keys(files))
            files[name] = files[name].join("\n");
        return inUse(pluginsDir, keys[index], files);
    }).filter(plugin => plugin !== null);
}

// The install store's rule for the files a manifest names.
function isInnerPath(file) {
    return typeof file === "string" && file.trim() !== "" && !file.includes("\0") && !file.startsWith("/") && !file.split("/").includes("..");
}

function readCommand(dir, file) {
    return ["sh", "-c", READ_SCRIPT, "sh", dir, file];
}
