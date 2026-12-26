.pragma library
.import "KeysymNames.js" as KeysymNames

// What a generated input method bind can say in the config of each compositor.
// grammar: "niri", "hyprland" or "mango"; "" for a compositor without such binds.

// Names the shortcut recorder stores that aren't key names of the compositors.
const recorded = {
    "esc": "Escape", "enter": "KP_Enter", "del": "Delete", "ins": "Insert", "pgup": "Page_Up", "pgdn": "Page_Down",
    "!": "exclam", "\"": "quotedbl", "#": "numbersign", "$": "dollar", "%": "percent", "&": "ampersand",
    "'": "apostrophe", "(": "parenleft", ")": "parenright", "*": "asterisk", ",": "comma", "-": "minus",
    ".": "period", "/": "slash", ":": "colon", ";": "semicolon", "<": "less", "=": "equal", ">": "greater",
    "?": "question", "@": "at", "[": "bracketleft", "\\": "backslash", "]": "bracketright", "^": "asciicircum",
    "_": "underscore", "`": "grave", "{": "braceleft", "|": "bar", "}": "braceright", "~": "asciitilde"
};

// Keys a compositor knows besides the key names.
const extraKeys = {
    "niri": [/^(mouse(left|right|middle|back|forward)|(wheel|touchpad)scroll(down|up|left|right)|tabletstylusbutton[123])$/i],
    "hyprland": [/^code:\d{1,9}$/, /^mouse:\d{1,9}$/, /^mouse_(up|down|left|right)$/, /^switch:[\w.:-]+$/],
    "mango": [/^code:\d{1,9}$/]
};

function keyName(key) {
    const name = String(key).toLowerCase();
    return Object.prototype.hasOwnProperty.call(recorded, name) ? recorded[name] : String(key);
}

// libxkbcommon's lookup: a name, a code point (U263A) or a number (0x100263a).
function isKeysym(name) {
    if (KeysymNames.has(name) || KeysymNames.has(name.replace(/^xf86_/i, "XF86")))
        return true;
    const point = /^u([0-9a-f]{1,8})$/i.exec(name);
    if (point) {
        const value = parseInt(point[1], 16);
        return value >= 0x20 && value <= 0x10ffff && !(value >= 0x7f && value < 0xa0);
    }
    const number = /^0x([0-9a-f]{1,8})$/i.exec(name);
    const value = number ? parseInt(number[1], 16) : 0;
    return value > 0 && value <= 0x1fffffff;
}

// The key as this compositor's config spells it, or "" when it has no way to.
function spelledKey(key, grammar) {
    const name = keyName(key);
    if (!grammar || isKeysym(name) || extraKeys[grammar].some(pattern => pattern.test(name)))
        return name;
    // Hyprland's own syntax reads a number above 9 as a key code; its Lua syntax wants this spelling.
    return grammar === "hyprland" && /^[1-9]\d{1,8}$/.test(name) ? "code:" + name : "";
}

// The combo with its key spelled for this compositor, or "".
function spelledCombo(combo, grammar) {
    const parts = String(combo).split("+");
    const key = spelledKey(parts.pop(), grammar);
    return key ? parts.concat(key).join("+") : "";
}

// Whether an input method's name reaches the shell's IPC unchanged. niri passes
// arguments on as they are. Hyprland and mangowc split and expand the line like a shell,
// after their config parser took out comments and variables.
function carriesTarget(target, grammar) {
    const text = String(target);
    if (/[\x00-\x1f\x7f]/.test(text))
        return false;
    return grammar === "niri" || !/[\s,#$;&|<>()`"'\\*?\[\]{}]|^~/.test(text);
}

// Text for the title field of Hyprland's own syntax. What would end the field, the line or
// be replaced there becomes a blank; "##" stands for "#".
function hyprlangTitle(text) {
    return String(text).replace(/[,\r\n$\\{}]/g, " ").replace(/#/g, "##");
}

// A KDL node name: one that starts like a number has to be quoted.
function kdlNode(name) {
    return /^\d/.test(name) ? '"' + name + '"' : name;
}
