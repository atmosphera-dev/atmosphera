"""Static source assessment of an installed plugin payload (stdlib only).

Track definite, literal references and direct forwarding, not arbitrary JS
execution. Import observations are separate from confirmed retired routes;
the catalog owns URI admission. This module neither loads nor runs a plugin.
"""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from qml_lexer import CONTROL_HEADERS, IDENT, NUMBER, REGEX_KEYWORDS, lex


THEME = "pluginApi.theme"
LAYOUT = "pluginApi.layoutFor(item)"
PANEL = "pluginApi.requestShellPanel / pluginApi.isShellPanelOpen"
LAUNCHER = "pluginApi.requestLauncher"
CONTEXT = "pluginApi.showContextMenu(item, ...)"
SETTINGS = "pluginApi.openSettings(item, ...)"
COMMONS = "qs.Commons"
UI = "qs.Services.UI"
DENSITY = (COMMONS, "Settings", "data", "bar", "density")
ROUTES = {
    (COMMONS, "AtmoColor"): THEME,
    (COMMONS, "Style"): THEME,
    (UI, "ToastService"): "pluginApi.showToast",
    (UI, "TooltipService"): "pluginApi.showTooltip / pluginApi.updateTooltip / pluginApi.hideTooltip",
    **{(COMMONS, "Settings", member): LAYOUT for member in (
        "getBarPositionForScreen", "getBarDensityForScreen",
    )},
    **{(COMMONS, "Settings", "data", "bar", member): LAYOUT for member in (
        "position", "density", "barType", "marginHorizontal", "showCapsule", "showOutline",
    )},
    **{(UI, "BarService", member): LAYOUT for member in (
        "getTooltipDirection", "getPillDirection", "pillTooltipSide",
    )},
    **{(UI, "BarService", member): SETTINGS for member in (
        "openPluginSettings", "openPluginSettingsIn", "openWidgetSettings",
    )},
    **{(UI, "PanelService", member): CONTEXT for member in (
        "showContextMenu", "closeContextMenu", "getPopupMenuWindow", "getPluginPopupMenuWindow", "popupMenuWindows",
    )},
    **{(UI, "PanelService", member): PANEL for member in (
        "getPanel", "exactPanel", "registeredPanels", "openedPanel", "closingPanel", "coexistingPanel", "closePanel",
    )},
    **{(UI, "PanelService", member): LAUNCHER for member in (
        "openLauncher", "toggleLauncher", "closeLauncher", "isLauncherOpen", "getLauncherSearchText",
        "setLauncherSearchText", "openLauncherWithSearch", "showOverlayLauncher", "closeOverlayLauncher",
        "closeOverlayLauncherImmediately", "overlayLauncherOpen", "overlayLauncherScreen", "overlayLauncherCore",
        "registerOverlayCore", "unregisterOverlayCore",
    )},
}
PREFIXES = {route[:n] for route in ROUTES for n in range(1, len(route) + 1)}
OPERATORS = ("...", "===", "!==", "??=", "&&=", "||=", "?.", "??", "&&", "||", "=>", "==",
             "!=", ">=", "<=", "+=", "-=", "*=", "/=", "++", "--")
PAIRS = {"(": ")", "[": "]", "{": "}"}
# Tokens that can continue an expression across a newline rather than
# triggering automatic semicolon insertion.
CONTINUATIONS = {".", "?.", "(", "[", "`", "?", "??", "||", "&&", "=", "+", "-", "*", "/", "%", "&", "|", "^",
                 "==", "===", "!=", "!==", "<", ">", "<=", ">=", "in", "instanceof"}


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    route: str
    replacement: str


@dataclass(frozen=True)
class Import:
    path: Path
    line: int
    target: str
    local: bool = False
    # Pairs of remote name and locally bound or re-exported name. "*" denotes a namespace.
    names: tuple = ()
    mode: str = "import"
    version: tuple = ()


@dataclass
class Assessment:
    retired: set = field(default_factory=set)
    imports: list = field(default_factory=list)
    unsafe: list = field(default_factory=list)


@dataclass
class Write:
    start: int
    end: int
    block: int
    execution: int
    replaces: bool
    facts: set = field(default_factory=set)


def string_value(text):
    """Decode a static QML/JS string token (not a template or expression)."""
    result = []
    i = 1
    while i < len(text) - 1:
        ch = text[i]
        i += 1
        if ch == "\\" and i < len(text) - 1:
            ch = text[i]
            i += 1
            if ch in "xu":
                width = 2 if ch == "x" else 4
                try:
                    ch = chr(int(text[i:i + width], 16))
                    i += width
                except ValueError:
                    pass  # malformed JS; not an interpreted path or member
            elif ch in "\r\n":
                if ch == "\r" and text[i:i + 1] == "\n":
                    i += 1
                continue
            else:
                ch = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "f": "\f", "v": "\v", "b": "\b"}.get(ch, ch)
        result.append(ch)
    return "".join(result)


def local_target(root, importer, specifier):
    """Qt-relative path, with a manifest-root fallback; never follow an escape."""
    try:
        url = urlsplit(specifier)
        decoded = unquote(url.path)
        if (url.scheme or url.netloc or not decoded or decoded.startswith(("/", ":"))
                or "\\" in decoded or any(ord(ch) < 32 for ch in decoded)):
            return None
        first = (root / importer.parent / decoded).resolve()
        if not first.is_relative_to(root):
            return None
        if first.exists():
            return first.relative_to(root)
        fallback = (root / decoded).resolve()
        return fallback.relative_to(root) if fallback.is_relative_to(root) and fallback.exists() else first.relative_to(root)
    except (OSError, ValueError, RuntimeError):
        return None


def source_tokens(source, *, javascript=True):
    """Augment the shared lexer's identifiers/spans with structural punctuation."""
    words, spans = lex(source, javascript=javascript)
    items = {word.start: (word.text, word.end) for word in words}
    items.update({start: (source[start:end] if kind == "string" else
                          "<regex>" if kind == "regex" else "", end)
                  for kind, start, end in spans})
    lines = [i for i, ch in enumerate(source) if ch == "\n"]
    i = 0
    while i < len(source):
        start = i
        if i in items:
            text, i = items[i]
        elif source[i].isspace():
            i += 1
            continue
        else:
            number = NUMBER.match(source, i)
            if number:
                text = number.group()
            else:
                text = next((op for op in OPERATORS if source.startswith(op, i)), source[i])
            i += len(text)
        if text:
            yield text, bisect_right(lines, start) + 1


def groups(tokens):
    """Return paired delimiter positions and each token's enclosing delimiter."""
    pair, outside, stack = {}, [], []
    for i, token in enumerate(tokens):
        outside.append(stack[-1] if stack else -1)
        if token in PAIRS:
            stack.append(i)
        elif stack and token == PAIRS[tokens[stack[-1]]]:
            start = stack.pop()
            pair[start] = i
    return pair, outside


def imported_names(tokens):
    """Bindings from ES default, namespace and named import/export clauses."""
    names = []
    brace = False
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == "{":
            brace = True
        elif token == "*" or IDENT.fullmatch(token):
            if tokens[i + 1:i + 2] == ["as"] and i + 2 < len(tokens):
                names.append((token, tokens[i + 2]))
                i += 2
            else:
                names.append((token if brace or token == "*" else "default", token))
        i += 1
    return tuple(names)


class Source:
    """One tokenized QML/JS document and its local declaration/reference edges."""

    def __init__(self, path, text, contextual=False):
        self.path = path
        self.export_key = self if contextual else path
        if path.name == "qmldir":
            text = "\n".join("" if line.lstrip().startswith("#") else line for line in text.split("\n"))
        stream = list(source_tokens(text, javascript=path.name != "qmldir"))
        self.tokens = [word for word, _ in stream]
        self.lines = [line for _, line in stream]
        self.pairs, self.outside = groups(self.tokens)
        self.openings = {end: start for start, end in self.pairs.items()}
        self.skip = set()
        self.imports = []
        self.exports = []
        self.declared = defaultdict(dict)
        self.objects = {}
        self.inline_types = set()
        self.parameters = {}
        self.function_bodies = set()
        self.initializers = []
        self.mutable = set()
        self.initializer_heads = {}
        self.writes = {}
        self.globals = defaultdict(set)
        self.facts = defaultdict(set)
        self.scope = []
        for i, parent in enumerate(self.outside):
            self.scope.append(parent if self.token(parent) == "{" else self.scope[parent] if parent >= 0 else -1)
        self.read_imports()
        self.read_declarations()
        self.read_writes()

    def inherits_qml_imports(self):
        return (self.path.suffix == ".js" and not self.imports
                and self.tokens[:3] != [".", "pragma", "library"])

    def token(self, index):
        return self.tokens[index] if 0 <= index < len(self.tokens) else ""

    def arguments(self, opening):
        """Top-level slices of a parenthesized comma list."""
        end = self.pairs.get(opening, opening)
        start = opening + 1
        for i in range(start, end):
            if self.outside[i] == opening and self.token(i) == ",":
                yield start, i
                start = i + 1
        if start < end:
            yield start, end

    def read_imports(self):
        for i, token in enumerate(self.tokens):
            if self.outside[i] != -1 or i in self.skip or token not in ("import", "export", "depends"):
                continue
            if self.token(i - 1) in ("?", "?.") or self.token(i + 1) in ("(", "."):
                continue
            suffix = self.path.suffix
            directive = self.token(i - 1) == "." or suffix == ".qml" or self.path.name == "qmldir"
            mode = "export" if token == "export" else token
            version = ()
            if directive:
                j = i + 1
                while j < len(self.tokens) and self.lines[j] == self.lines[i] and self.token(j) != ";":
                    j += 1
                args = self.tokens[i + 1:j]
                if not args:
                    continue
                end = 1
                while args[end:end + 1] == ["."] and end + 1 < len(args):
                    end += 2
                target = "".join(args[:end])
                local = target.startswith(("'", '"'))
                if local:
                    target = string_value(target)
                names = (("*", args[-1]),) if args[-2:-1] == ["as"] else ()
                if end < len(args) and all(piece.isdecimal() for piece in args[end].split(".")):
                    version = tuple(map(int, args[end].split(".")))
                if self.path.name == "qmldir" and self.token(i - 1) == "optional":
                    mode = "optional"
            else:
                first = self.token(i + 1)
                if first.startswith(("'", '"')):
                    j, names = i + 2, ()
                else:
                    k = i + 1
                    while IDENT.fullmatch(self.token(k)) or self.token(k) in ("{", "*", ","):
                        if self.token(k) == "from":
                            break
                        k = self.pairs.get(k, k) + 1
                    if self.token(k) != "from":
                        # Local export list (or a declaration handled below).
                        if mode == "export" and first == "{" and i + 1 in self.pairs:
                            j = self.pairs[i + 1] + 1
                            self.exports.extend(imported_names(self.tokens[i + 1:j]))
                            self.skip.update(range(i, j))
                        continue
                    j = k + 2
                    names = imported_names(self.tokens[i + 1:k])
                specifier = self.token(j - 1)
                if not specifier.startswith(("'", '"')):
                    continue
                target = string_value(specifier)
                # ES imports normally name a URL; recognize explicit QML URI
                # spellings for the native and Qt module families, never paths.
                pieces = target.split(".")
                local = target.endswith(".mjs") or not (all(IDENT.fullmatch(part) for part in pieces)
                             and (pieces[0] in {"qs", "Quickshell", "ImvQml"} or pieces[0].startswith("Qt")))
            self.imports.append(Import(self.path, self.lines[i], target, local, names, mode, version))
            self.skip.update(range(i, j))

    def declare(self, index, scope, value=None):
        if not IDENT.fullmatch(self.token(index)):
            return
        self.skip.add(index)
        binding = (scope, self.token(index))
        self.declared[scope][binding[1]] = binding
        if value is not None:
            self.initializers.append((binding, value))

    def read_declarations(self):
        qml = self.path.suffix == ".qml"
        for i, token in enumerate(self.tokens):
            if i in self.skip or self.token(i - 1) in (".", "?."):
                continue
            scope = self.scope[i]
            if token in ("function", "catch"):
                name = i + 1 if token == "function" and IDENT.fullmatch(self.token(i + 1)) else None
                opening = name + 1 if name is not None else i + 1
                closing = self.pairs.get(opening)
                if self.token(opening) != "(" or closing is None:
                    continue
                body = closing + 1
                if qml and self.token(body) == ":":
                    body += 2
                if self.token(body) != "{":
                    continue
                if token == "function":
                    self.function_bodies.add(body)
                params = []
                for start, _ in self.arguments(opening):
                    self.declare(start, body)
                    params.append((body, self.token(start)))
                    self.mutable.add(params[-1])
                if name is not None:
                    self.declare(name, scope)
                    binding = (scope, self.token(name))
                    self.facts[binding].add(("function", self, body))
                    if (self.token(i - 1) in ("export", "default") or
                            scope == -1 and self.path.suffix == ".js"):
                        public = "default" if self.token(i - 1) == "default" else binding[1]
                        self.exports.append((binding[1], public))
                self.parameters[body] = params
            elif token == "=>":
                # Expression arrows terminate at the containing argument/binding;
                # keep their parameter names out of the enclosing QML object.
                opening = self.outside[i - 1] if i else -1
                params = ([start for start, _ in self.arguments(opening)] if self.token(i - 1) == ")"
                          else [i - 1])
                end = self.pairs.get(i + 1) if self.token(i + 1) == "{" else self.expression_end(i + 1)
                if end is not None:
                    self.function_bodies.add(i)
                    for param in params:
                        self.declare(param, i)
                        self.mutable.add((i, self.token(param)))
                    for j in range(i + 1, end):
                        if self.scope[j] == scope or self.scope[j] == i + 1:
                            self.scope[j] = i
            elif token in ("const", "let", "var"):
                if qml and self.token(i - 1) == "property":
                    continue
                binding_scope = scope
                if token == "var":
                    while binding_scope >= 0 and binding_scope not in self.function_bodies:
                        binding_scope = self.scope[binding_scope]
                    if qml and binding_scope == -1:
                        binding_scope = scope  # QML handler, not the document's global scope
                j = i + 1
                while IDENT.fullmatch(self.token(j)):
                    equals = self.token(j + 1) == "="
                    self.declare(j, binding_scope, j + 2 if equals else None)
                    if token != "const":
                        self.mutable.add((binding_scope, self.token(j)))
                        if equals:
                            self.initializer_heads[j + 2] = i
                    if self.token(i - 1) == "export":
                        self.exports.append((self.token(j), self.token(j)))
                    end = self.expression_end(j + 2) if equals else j + 1
                    if self.token(end) != ",":
                        break
                    j = end + 1
            elif qml and token == "property":
                j = i + 2
                while self.token(j) in (".", "<"):
                    j += 2
                    if self.token(j) == ">":
                        j += 1
                self.skip.update(range(i, j))
                self.declare(j, scope, j + 2 if self.token(j + 1) == ":" else None)
            elif qml and token == "id" and self.token(i + 1) == ":":
                self.skip.add(i + 2)
                self.objects[self.token(i + 2)] = scope
            elif qml and token in ("component", "enum", "signal"):
                self.declare(i + 1, scope)
                if token == "component":
                    self.inline_types.add(self.token(i + 1))

    def expression_end(self, start):
        i = start
        while i < len(self.tokens):
            if self.token(i) in (",", ";", ")", "]", "}"):
                break
            if i > start and self.lines[i] > self.lines[i - 1] and self.token(i) not in CONTINUATIONS:
                break
            i = self.pairs.get(i, i) + 1
        return i

    def binding(self, scope, name):
        while scope >= 0:
            if name in self.declared[scope]:
                return self.declared[scope][name]
            scope = self.scope[scope]
        return self.declared[-1].get(name)

    def execution(self, index):
        scope = self.scope[index]
        while scope >= 0 and scope not in self.function_bodies:
            scope = self.scope[scope]
        return scope

    def header_ending(self, index):
        opening = self.openings.get(index, -1)
        owner = opening - 1
        if self.token(owner) == "await" and self.token(owner - 1) == "for":
            owner -= 1
        name = self.token(owner)
        return name if name in CONTROL_HEADERS and self.token(owner - 1) not in (".", "?.") else ""

    def statement_head(self, index):
        block = self.outside[index]
        if block >= 0 and (self.token(block) != "{" or self.header_ending(block - 1) == "switch"):
            return False
        previous = self.token(index - 1)
        if index == 0 or previous in ("{", "}", ";"):
            return True
        # A newline may terminate a statement, but not a control header or
        # an unfinished expression (e.g. `condition &&\n alias = local`).
        return (self.lines[index] > self.lines[index - 1] and not self.header_ending(index - 1)
                and (previous in (")", "]", "++", "--", "<regex>") or previous.startswith(("'", '"'))
                     or NUMBER.fullmatch(previous)
                     or IDENT.fullmatch(previous) and previous not in REGEX_KEYWORDS))

    def write(self, head, start):
        end = self.expression_end(start)
        first = self.token(start)
        # Only the forms understood by the literal resolver can replace old
        # facts. An unmodelled call or expression could return the old value.
        literal = (first in ("{", "[") and self.pairs.get(start, -1) + 1 == end
                   or first.startswith(("'", '"')) and start + 1 == end
                   or NUMBER.fullmatch(first) and start + 1 == end)
        direct = IDENT.fullmatch(first) and self.chain(start)[1] == end
        return Write(start, end, self.outside[head], self.execution(head),
                     bool((literal or direct) and self.statement_head(head)))

    def read_writes(self):
        """Version lexical mutable aliases, not runtime QML property bindings."""
        writes = defaultdict(list)
        for i in self.references():
            if self.token(i + 1) != "=":
                continue
            binding = self.binding(self.scope[i], self.token(i))
            if binding in self.mutable:
                writes[binding].append(self.write(i, i + 2))
                self.skip.add(i)  # this use replaces the binding, it does not read it
        for binding, start in self.initializers:
            if binding in writes and start in self.initializer_heads:
                writes[binding].append(self.write(self.initializer_heads[start], start))
        self.writes = writes

    def loop_body(self, region, index):
        """Find the braced loop shared by a body or a repeated header clause."""
        end = self.pairs.get(region)
        if end is None:
            return None
        if self.token(region) == "{" and (self.token(region - 1) == "do"
                                             or self.header_ending(region - 1) in ("for", "while")):
            return region
        owner = self.header_ending(end)
        body = end + 1
        if self.token(region) != "(" or self.token(body) != "{" or body not in self.pairs:
            return None
        if owner == "while":
            return body
        if owner == "for":
            # The initializer (or a for-in/of iterable) runs once. Only
            # the classic for test and update can see writes from the body.
            separator = next((i for i in range(region + 1, end)
                              if self.outside[i] == region and self.token(i) == ";"), end)
            if index > separator:
                return body
        return None

    def reaching_facts(self, binding, index):
        writes = self.writes.get(binding, ())
        seed = self.facts[binding]
        if not writes:
            return seed
        if index is None:
            return seed.union(*(write.facts for write in writes))
        blocks = {-1}
        parent = self.outside[index]
        while parent >= 0:
            blocks.add(parent)
            parent = self.outside[parent]
        execution = self.execution(index)
        # An earlier write in this statement list or an enclosing list is
        # definite. Branches outside that path and other functions may add
        # candidate facts but cannot kill it. No interprocedural ordering.
        cutoff = max((write.end for write in writes if write.replaces and write.execution == execution
                      and write.block in blocks and write.end <= index), default=-1)
        # A write later in a braced loop can reach its repeated header or the
        # next visit to its body unless replaced before the use.
        loops = {body for region in blocks if (body := self.loop_body(region, index)) is not None and cutoff <= body}
        return (set() if cutoff >= 0 else set(seed)).union(*(
            write.facts for write in writes if write.execution != execution or cutoff <= write.end <= index
            or any(body < write.end <= self.pairs[body] for body in loops)))

    def lookup(self, scope, name, index=None):
        binding = self.binding(scope, name)
        if binding is not None:
            return self.reaching_facts(binding, index)
        if name in self.objects:
            return {("object", self, self.objects[name])}
        return self.globals[name]

    def chain(self, start):
        """Literal member chain with trailing index (before any invocation)."""
        names, i = [], start + 1
        while i < len(self.tokens):
            separator = self.token(i)
            at = i + (separator in (".", "?."))
            if separator in (".", "?.") and IDENT.fullmatch(self.token(at)):
                names.append(self.token(at))
                i = at + 1
            elif self.token(at) == "[" and self.token(at + 1).startswith(("'", '"')) and self.token(at + 2) == "]":
                names.append(string_value(self.token(at + 1)))
                i = at + 3
            else:
                break
        return names, i

    def references(self):
        for i, token in enumerate(self.tokens):
            if (i not in self.skip and IDENT.fullmatch(token) and self.token(i - 1) not in (".", "?.")
                    and not (self.token(i + 1) == ":" and self.token(i - 1) in ("{", ";", ","))):
                yield i


class Payload:
    """Resolve local import/export and forwarding edges inside a manifest root."""

    def __init__(self, root, files):
        texts = {path: (root / path).read_text(encoding="utf-8") for path in files}
        self.documents = {path: Source(path, text) for path, text in texts.items()}
        self.script_contexts = {}
        self.result = Assessment()
        self.modules = {}
        self.singletons = defaultdict(lambda: defaultdict(set))
        self.public = defaultdict(lambda: defaultdict(set))
        self.edges = []
        for doc in self.documents.values():
            if doc.path.name == "qmldir" and doc.tokens[:1] == ["module"]:
                self.modules["".join(token for token, line in zip(doc.tokens[1:], doc.lines[1:])
                                     if line == doc.lines[0])] = doc.path.parent
            if doc.path.name != "qmldir":
                continue
            for i, token in enumerate(doc.tokens):
                if token != "singleton" or (i and doc.lines[i - 1] == doc.lines[i]):
                    continue
                end = bisect_right(doc.lines, doc.lines[i])
                name, version = doc.token(i + 1), doc.token(i + 2).split(".")
                if not IDENT.fullmatch(name) or not all(piece.isdecimal() for piece in version):
                    continue
                source = self.documents.get(doc.path.parent / "".join(doc.tokens[i + 3:end]))
                if source and source.tokens[:2] == ["pragma", "Singleton"]:
                    self.singletons[doc.path.parent][name].add(tuple(map(int, version)))
        for doc in self.documents.values():
            for entry in doc.imports:
                if entry.local:
                    target = local_target(root, doc.path, entry.target)
                    if target is None:
                        self.result.unsafe.append(entry)
                        continue
                else:
                    self.result.imports.append(entry)
                    target = self.modules.get(entry.target, entry.target)
                self.edges.append((doc, entry, target))
                script = self.documents.get(target)
                if doc.path.suffix == ".qml" and entry.mode == "import" and script and script.inherits_qml_imports():
                    key = doc, target
                    if key not in self.script_contexts:
                        self.script_contexts[key] = Source(target, texts[target], contextual=True)

    def exported(self, target, name):
        if isinstance(target, str):
            route = (target, name)
            return {("native", route)} if route in PREFIXES else set()
        return self.public[target][name]

    def qml_exported(self, imports, name):
        """Find the first known value binding in one ordered QML import namespace."""
        for target, version in imports:
            if isinstance(target, Path) and any(
                not version or declared[0] == version[0] and declared <= (version + (0,))[:2]
                for declared in self.singletons.get(target, {}).get(name, ())
            ):
                # A declared private singleton is decisive but has no native facts.
                return {("private",)}
            facts = self.exported(target, name)
            if facts:
                return facts
        return set()

    def seed_qml_imports(self):
        """Seed explicit type bindings before propagating JS reference facts."""
        namespaces = defaultdict(lambda: defaultdict(list))
        for doc, entry, target in reversed(self.edges):
            if doc.path.suffix == ".qml" and entry.mode == "import":
                alias = entry.names[0][1] if entry.names else None
                script = self.script_contexts.get((doc, target))
                namespaces[doc][alias].append((script if script is not None else target, entry.version))
        for doc, imports_by_alias in namespaces.items():
            for alias, imports in imports_by_alias.items():
                if alias is not None:
                    doc.globals[alias].add(("qml-namespace", tuple(imports)))
            # Inline declarations win; the implicit sibling directory does not
            # displace an explicit value binding. Only seed known route roots.
            for name in {route[1] for route in ROUTES} - doc.inline_types - imports_by_alias.keys():
                doc.globals[name].update(self.qml_exported(imports_by_alias.get(None, ()), name))
        # Keep each importing document's namespace and each script instance's
        # forwarded arguments separate. QML locals are not import bindings.
        for (importer, _), script in self.script_contexts.items():
            script.globals.update({name: set(facts) for name, facts in importer.globals.items()})

    def member(self, value, name):
        kind, *key = value
        if kind == "native":
            route = key[0] + (name,)
            return {("native", route)} if route in PREFIXES else set()
        if kind == "namespace":
            return self.exported(key[0], name)
        if kind == "qml-namespace":
            return self.qml_exported(key[0], name)
        if kind == "object":
            doc, scope = key
            return doc.facts[(scope, name)]
        return set()

    def resolve(self, doc, start):
        """Facts for a literal chain, and any retired prefix it reaches."""
        values = set(doc.lookup(doc.scope[start], doc.token(start), start))
        names, end = doc.chain(start)
        routes = {value[1] for value in values if value[0] == "native" and value[1] in ROUTES}
        for name in names:
            values = {child for value in values for child in self.member(value, name)}
            routes.update(value[1] for value in values if value[0] == "native" and value[1] in ROUTES)
        return values, end, routes

    def link(self):
        """Copy definite direct edges to a fixed point, including re-export cycles."""
        documents = (*self.documents.values(), *self.script_contexts.values())
        references = [(doc, list(doc.references())) for doc in documents if doc.path.name != "qmldir"]

        def add(bucket, facts):
            nonlocal changed
            before = len(bucket)
            bucket.update(facts)
            changed |= len(bucket) != before

        def link_imports(edges):
            for doc, entry, target in edges:
                if entry.mode in ("depends", "optional"):
                    continue
                destination = doc.path.parent if doc.path.name == "qmldir" else doc.path
                buckets = self.public[destination] if entry.mode == "export" or doc.path.name == "qmldir" else doc.globals
                if isinstance(target, Path):
                    names = set(self.public[target])
                else:
                    names = {route[1] for route in PREFIXES if route[0] == target and len(route) == 2}
                bindings = entry.names or (tuple((name, name) for name in names) if not entry.local else ())
                if bindings == (("*", "*"),):
                    bindings = tuple((name, name) for name in names if name != "default")
                for remote, local in bindings:
                    if remote == "*":
                        add(buckets[local], {("namespace", target)})
                    else:
                        add(buckets[local], self.exported(target, remote))

        directory_edges = [edge for edge in self.edges if edge[0].path.name == "qmldir"]
        script_edges = [edge for edge in self.edges if edge[0].path.suffix in (".js", ".mjs")]
        changed = True
        while changed:
            changed = False
            link_imports(directory_edges)
        self.seed_qml_imports()

        changed = True
        while changed:
            changed = False
            link_imports(script_edges)
            for doc, indices in references:
                for name, public in doc.exports:
                    add(self.public[doc.export_key][public], doc.lookup(-1, name))
                for binding, start in doc.initializers:
                    if binding not in doc.writes and start < len(doc.tokens):
                        facts, end, _ = self.resolve(doc, start)
                        if end == doc.expression_end(start):
                            add(doc.facts[binding], facts)
                for writes in doc.writes.values():
                    for write in writes:
                        if write.start < len(doc.tokens):
                            facts, end, _ = self.resolve(doc, write.start)
                            if end == write.end:
                                add(write.facts, facts)
                for i in indices:
                    facts, end, _ = self.resolve(doc, i)
                    opening = end + (doc.token(end) == "?.")
                    if doc.token(opening) != "(":
                        continue
                    for kind, *key in facts:
                        if kind != "function":
                            continue
                        destination, body = key
                        for (start, stop), binding in zip(doc.arguments(opening), destination.parameters[body]):
                            values, end, _ = self.resolve(doc, start)
                            if end == stop:
                                add(destination.facts[binding], values)

    def retired_routes(self):
        for doc in (*self.documents.values(), *self.script_contexts.values()):
            if doc.path.name == "qmldir":
                continue
            hits = [(i, end, route) for i in doc.references()
                    for _, end, routes in [self.resolve(doc, i)] for route in routes]
            allowed_density = density_policy(doc, hits, self.resolve)
            for i, _, route in hits:
                if route == DENSITY and i in allowed_density:
                    continue
                self.result.retired.add(Finding(doc.path, doc.lines[i], ".".join(route), ROUTES[route]))


def density_policy(doc, hits, resolve):
    """Allow a density write, its own comparison guard, and a confined snapshot.

    A snapshot helper must only be called to store a previous value within a
    density-writing function, with evidence that the stored key feeds a write
    back. An additional display binding is still reported, even in that file.
    """
    density = {i: end for i, end, route in hits if route == DENSITY}
    writes = {i: end for i, end in density.items() if doc.token(end) == "="}
    allowed = set(writes)
    restore_keys = set()
    write_bodies = set()
    for i, end in writes.items():
        body = doc.scope[i]
        while body >= 0 and body not in doc.function_bodies:
            body = doc.scope[body]
        write_bodies.add(body)
        rhs = end + 1
        # Follow the simple variable holding a saved value (possibly with a fallback).
        start = next((start for (scope, name), start in doc.initializers
                      if name == doc.token(rhs) and scope == body), rhs)
        names, _ = doc.chain(start)
        restore_keys.add(names[-1] if names else doc.token(start))
    for i, end in density.items():
        if i in allowed:
            continue
        condition = doc.outside[i]
        if (doc.token(condition) == "(" and doc.token(condition - 1) == "if"
                and doc.token(end) in ("!==", "!=", "===", "==")):
            closing = doc.pairs.get(condition, condition)
            body = closing + 1
            if doc.token(body) == "{":
                body += 1
            write = writes.get(body)
            if write is not None and doc.tokens[end + 1:closing] == doc.tokens[write + 1:doc.expression_end(write + 1)]:
                allowed.add(i)
                continue
        body = doc.scope[i]
        if doc.token(i - 1) != "return" or body not in doc.function_bodies:
            continue
        target = ("function", doc, body)
        calls = []
        for start in doc.references():
            values, end, _ = resolve(doc, start)
            if target not in values:
                continue
            call = end + (doc.token(end) == "?.")
            inside = doc.scope[start]
            while inside >= 0 and inside not in doc.function_bodies:
                inside = doc.scope[inside]
            key = ""
            bound = doc.pairs.get(call)
            # Either savedProperty = helper() or save("savedProperty", helper()).
            if bound == call + 1:
                if doc.token(start - 1) == "=":
                    key = doc.token(start - 2)
                parent = doc.outside[start]
                prior = list(doc.arguments(parent)) if doc.token(parent) == "(" else []
                if len(prior) == 2 and prior[1] == (start, bound + 1) and prior[0][1] == prior[0][0] + 1:
                    literal = doc.token(prior[0][0])
                    if literal.startswith(("'", '"')):
                        key = string_value(literal)
            calls.append(inside in write_bodies and key in restore_keys)
        if calls and all(calls):
            allowed.add(i)
    return allowed


def assess(root, files=None):
    """Assess QML/JS/MJS/qmldir throughout a plugin, including nested helpers.

    Paths in the result are relative to the manifest. A caller can supply a
    prechecked list of relative source paths instead of enumerating the tree.
    """
    root = Path(root).resolve()
    if files is None:
        files = [path.relative_to(root) for path in root.rglob("*")
                 if (path.suffix in (".qml", ".js", ".mjs") or path.name == "qmldir")
                 and path.is_file() and not path.is_symlink()]
    payload = Payload(root, sorted(files))
    payload.link()
    payload.retired_routes()
    return payload.result
