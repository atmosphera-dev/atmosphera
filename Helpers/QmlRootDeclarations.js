.pragma library

// Names declared on the root object of a QML file (shared-loader design,
// section 3.2). Declaration tokens don't depend on line layout. Comments
// are trivia; string, template and regex literals are opaque tokens.
var KEYWORDS_BEFORE_REGEX = ["return", "typeof", "instanceof", "in", "of", "new", "delete", "void", "throw", "case", "do", "else", "yield", "await"];
var PUNCTUATORS_BEFORE_REGEX = "(,=:[!&|?{};+-*%<>~^";
var MODIFIERS = ["default", "required", "readonly"];
var IDENTIFIER_RE = /^[A-Za-z_]\w*$/;
var LINE_BREAK_RE = /[\r\n\u2028\u2029]/;
var LITERAL = "<literal>";

function isIdentifier(token) {
    return !!token && IDENTIFIER_RE.test(token.text);
}

function tokenize(text) {
    var tokens = [];
    var previous = "";
    var lineBreak = false;
    // Each backtick opens a frame: 0 for template text, positive for the
    // brace depth of ${...}. Even its interpolation stays inside the literal.
    var templates = [];

    for (var i = 0; i < text.length;) {
        var c = text[i++];
        var next = text[i];
        var frame = templates.length - 1;
        if (templates[frame] === 0) {
            if (c === "\\") {
                i++;
            } else if (c === "`") {
                templates.pop();
                previous = LITERAL;
            } else if (c === "$" && next === "{") {
                i++;
                templates[frame] = 1;
                previous = "{";
            }
            continue;
        }

        if (/\s/.test(c)) {
            lineBreak = lineBreak || LINE_BREAK_RE.test(c);
            continue;
        }
        if (c === "/" && next === "/") {
            while (i < text.length && !LINE_BREAK_RE.test(text[i]))
                i++;
            continue;
        }
        if (c === "/" && next === "*") {
            var end = text.indexOf("*/", i + 1);
            end = end < 0 ? text.length : end + 2;
            lineBreak = lineBreak || LINE_BREAK_RE.test(text.slice(i, end));
            i = end;
            continue;
        }

        var token = c;
        if (c === "\"" || c === "'") {
            while (i < text.length && !LINE_BREAK_RE.test(text[i])) {
                var quoted = text[i++];
                if (quoted === c)
                    break;
                if (quoted === "\\")
                    i += text[i] === "\r" && text[i + 1] === "\n" ? 2 : 1;
            }
            token = LITERAL;
        } else if (c === "`") {
            templates.push(0);
            token = LITERAL;
        } else if (c === "/" && (previous === "" || (previous.length === 1 && PUNCTUATORS_BEFORE_REGEX.indexOf(previous) >= 0) || KEYWORDS_BEFORE_REGEX.indexOf(previous) >= 0)) {
            // As before, distinguish a regex from division by its preceding token.
            var inClass = false;
            while (i < text.length && !LINE_BREAK_RE.test(text[i])) {
                var regexChar = text[i++];
                if (regexChar === "\\") {
                    i++;
                } else if (regexChar === "/" && !inClass) {
                    while (i < text.length && /\w/.test(text[i]))
                        i++;
                    break;
                } else if (regexChar === "[" || regexChar === "]") {
                    inClass = regexChar === "[";
                }
            }
            token = LITERAL;
        } else if (/\w/.test(c)) {
            var start = i - 1;
            while (i < text.length && /\w/.test(text[i]))
                i++;
            token = text.slice(start, i);
        } else if ((c === "+" || c === "-") && next === c) {
            i++;
            token = c + c;
        } else if (frame >= 0 && (c === "{" || c === "}")) {
            templates[frame] += c === "{" ? 1 : -1;
        }

        if (frame < 0)
            tokens.push({text: token, lineBreak: lineBreak});
        previous = token;
        lineBreak = false;
    }
    return tokens;
}

// Return the index after a dotted or generic property type. Alias is an
// ordinary identifier here, so property alias follows the same token shape.
function afterType(tokens, i) {
    if (!isIdentifier(tokens[i]))
        return i;
    i++;
    while (tokens[i]?.text === "." && isIdentifier(tokens[i + 1]))
        i += 2;
    if (tokens[i]?.text !== "<")
        return i;

    var depth = 1;
    while (++i < tokens.length) {
        var token = tokens[i];
        if (token.text === "<")
            depth++;
        else if (token.text === ">") {
            if (--depth === 0)
                return i + 1;
        } else if (!isIdentifier(token) && token.text !== ".") {
            break;
        }
    }
    return -1;
}

function declarationNameIndex(tokens, start) {
    var i = start;
    while (MODIFIERS.indexOf(tokens[i]?.text) >= 0)
        i++;
    if (tokens[i]?.text === "property" && isIdentifier(tokens[i + 1])) {
        var name = afterType(tokens, i + 1);
        return isIdentifier(tokens[name]) ? name : -1;
    }

    // QML also allows making an inherited property required without repeating
    // its type. A line break can terminate this statement, not a typed one.
    if (i === start + 1 && tokens[start].text === "required" && isIdentifier(tokens[i]) && tokens[i].text !== "property") {
        var next = tokens[i + 1];
        if (next && (next.text === ";" || next.text === "}" || (next.lineBreak && next.text !== ":")))
            return i;
    }
    return -1;
}

// Sorted unique names declared on the root object of `text`.
function rootPropertyNames(text) {
    var tokens = tokenize(String(text));
    var names = [];
    var depth = 0;
    var groups = 0;
    for (var i = 0; i < tokens.length; i++) {
        var token = tokens[i].text;
        if (token === "{") {
            depth++;
        } else if (token === "}") {
            if (--depth === 0)
                break;
        } else if (depth === 1) {
            if (token === "(" || token === "[")
                groups++;
            else if (token === ")" || token === "]")
                groups--;
            else if (groups === 0 && (token === "property" || MODIFIERS.indexOf(token) >= 0) && tokens[i - 1]?.text !== ".") {
                var name = declarationNameIndex(tokens, i);
                if (name >= 0) {
                    i = name;
                    if (names.indexOf(tokens[i].text) < 0)
                        names.push(tokens[i].text);
                }
            }
        }
    }
    return names.sort();
}
