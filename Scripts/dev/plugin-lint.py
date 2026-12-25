#!/usr/bin/env python3
"""Read-only Atmosphera plugin compatibility checks. Run in a VM or CI.

Uses the target shell's string/comment/template/regex-aware QML lexer. This is
a targeted compatibility gate, not a substitute for qmllint or runtime tests.
"""
import argparse
import plugin_spin_contract
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import action_catalog
import lease_owner_lint
from plugin_entry_points import entry_file, relative_path

VERSION = re.compile(r"^\d+\.\d+\.\d+$")
MINIMUM_FIELDS = ("minAtmospheraVersion", "minNoctaliaVersion")
NOCTALIA_CATALOG_MAJOR = 4
SHELL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SHELL_ROOT / "Scripts/python"))
from plugin_source_policy import assess

RETIRED_ROUTE_MODE = "warn"  # Default for 0.14; switch to "enforce" in 0.15.

PUBLIC_QUICKSHELL = {"Quickshell", "Quickshell.Io", "Quickshell.Widgets", "Quickshell.Wayland"}
QUICKSHELL_GRANTS = {
    "Quickshell.Hyprland": {"clipper", "hermes-ssh-chat", "screen-shot-and-record", "special-workspaces", "workspace-overview"},
    "Quickshell.Services.Pipewire": {"niri-windows-map", "privacy-indicator"},
    "Quickshell.Services.UPower": {"battery-actions", "battery-monitor-plus", "custom-battery"},
    "Quickshell.Services.Mpris": {"mpris-lyric", "niri-windows-map"},
    "Quickshell.Services.Notifications": {"niri-urgent-on-notification", "noctalia-supergfxctl"},
    "Quickshell.Services.Polkit": {"polkit-agent"},
}
RETIRED = {
    "NIcon": "AtmoIcon", "NIconButton": "AtmoIconButton",
    "NIconButtonHot": "AtmoIconButtonHot", "NIconPicker": "AtmoIconPicker",
    "NAppIcon": "AtmoAppIcon", "NWallpaperBackground": "AtmoWallpaperBackground",
    "NFilePicker": "PortalFilePicker", "NWidgetAppearance": "AtmoWidgetAppearance",
}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_lexer(shell):
    return load_module("qml_identifiers", shell / "Scripts/dev/qml-identifiers.py")


def settings_errors(folder, manifest, compiler, overlays):
    """Why the shell would refuse the plugin's settings description, and with it the plugin.

    The shell's own compiler decides. The paths of the user's files only end up
    in its output, which isn't used here.
    """
    try:
        compiler.compile_store(manifest, overlays, folder, *("/unused",) * 3)
    except Exception as error:  # The shell takes no plugin whose compiler run fails, for whatever reason.
        yield f"the shell can't load it: {error}; see metadata.settingsSchema in docs/plugins"


def code_only(source, lexer):
    _, spans = lexer.lex(source)
    chars = list(source)
    for _, start, end in spans:
        for index in range(start, end):
            if chars[index] != "\n":
                chars[index] = " "
    return "".join(chars)


def root_members(path, lexer):
    """Only declarations on the root object, never nested implementation objects."""
    source = code_only(path.read_text(), lexer)
    depths = []
    depth = 0
    for char in source:
        depths.append(depth)
        depth += (char == "{") - (char == "}")
    pattern = re.compile(
        r"\b(?:property\s+(?:list\s*<[^>]+>|[\w.]+)\s+|"
        r"function\s+|signal\s+)([A-Za-z_$][\w$]*)")
    return {m.group(1) for m in pattern.finditer(source) if depths[m.start()] == 1}


def version(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        return None
    return tuple(map(int, value.split(".")))


def catalog_errors(path, manifests):
    entries = json.loads(path.read_text())["plugins"]
    ids = [entry["id"] for entry in entries]
    if len(ids) != len(set(ids)):
        yield f"{path}: duplicate plugin IDs"
    for missing in sorted(set(manifests) ^ set(ids)):
        yield f"{path}: {missing}: manifest/catalog membership mismatch"
    for entry in entries:
        plugin = entry["id"]
        manifest = manifests.get(plugin)
        for key in ("version", *MINIMUM_FIELDS):
            if manifest is not None and ((key in entry) != (key in manifest) or entry.get(key) != manifest.get(key)):
                yield f"{path}: {plugin}: {key} differs from manifest"
        for key in MINIMUM_FIELDS:
            if key not in entry:
                continue
            minimum = version(entry[key])
            if minimum is None:
                yield f"{path}: {plugin}: {key} must be plain x.y.z"
            elif key == "minNoctaliaVersion" and minimum[0] > NOCTALIA_CATALOG_MAJOR:
                yield f"{path}: {plugin}: {key} major {minimum[0]} exceeds {NOCTALIA_CATALOG_MAJOR}"


def directory_types(directory, lexer):
    """A directory's declared exports, or filename exports without qmldir."""
    qmldir = directory / "qmldir"
    if not qmldir.is_file():
        return set(lexer.atmosphera_names(str(directory), str(directory), "local"))
    names = set()
    for line in qmldir.read_text(errors="replace").splitlines():
        parts = line.split()
        if parts and parts[0] == "singleton":
            parts = parts[1:]
        if parts and parts[0][:1].isupper():
            names.add(parts[0])
    return names


def object_types(tokens):
    """Unqualified names instantiated as QML objects: `Name {` and `Name on prop {`."""
    for index, token in enumerate(tokens):
        if not token.text[:1].isupper() or (token.prev_char == "." and not token.spread):
            continue
        if token.prev_token is not None and token.prev_token.text == "enum":
            continue  # enum declaration, not an object
        if token.next_char == "{":
            yield token
        elif (index + 2 < len(tokens) and tokens[index + 1].text == "on"
              and tokens[index + 1].prev_token is token and tokens[index + 2].next_char == "{"):
            yield token


def unresolved_types(path, source, masked, tokens, shell, lexer, foreign, accessible):
    """Object types that none of the file's imports provide at this shell.

    A plugin naming a shell type the paired shell no longer has does not load;
    this reports it statically. Returns (findings, missing foreign modules); a
    file importing a module absent from the lint environment is not judged.
    """
    known = set(accessible)
    missing = []
    for module in lexer.file_imports(source):
        if module == "qs" or module.startswith("qs."):
            continue
        if not Path(foreign.qml_dir, *module.split(".")).is_dir():
            missing.append(module)
        known.update(foreign.exports(module))
    for match in re.finditer(r'^\s*import\s+"([^"]+)"\s*(as\s+\w+)?\s*;?\s*$', masked_imports(source, lexer), re.M):
        target, alias = match.groups()
        directory = (path.parent / target)
        if not alias and directory.is_dir():
            known.update(directory_types(directory, lexer))
    known.update(re.findall(r"\bcomponent\s+([A-Z][\w$]*)\s*:", masked))
    if missing:
        return [], missing
    return [t for t in object_types(tokens) if t.text not in known], []


def masked_imports(source, lexer):
    """Source with comments blanked and strings kept (import declarations)."""
    text = list(source)
    for kind, start, end in lexer.lex(source)[1]:
        if kind == "comment":
            for i in range(start, end):
                if text[i] != "\n":
                    text[i] = " "
    return "".join(text)


def lint_source(path, shell, lexer, api, foreign, unchecked=None):
    source = path.read_text()
    masked = code_only(source, lexer)
    tokens, spans = lexer.lex(source)
    errors = []

    def error(offset, message):
        errors.append(f"{path}:{lexer.line_of(source, offset)}: {message}")

    if path.suffix == ".qml":
        errors.extend(f"{path}:{line}: {message}" for line, message in plugin_spin_contract.lint(source))

    # Keep strings for import declarations, blank comments so commented imports
    # cannot accidentally grant access to a service or trigger an error.
    imports_text = list(source)
    for kind, start, end in spans:
        if kind == "comment":
            for i in range(start, end):
                if imports_text[i] != "\n":
                    imports_text[i] = " "
    imports = []
    for match in re.finditer(r"^\s*import\s+(qs(?:\.[\w]+)*)(?:\s+[\d.]+)?(?:\s+as\s+(\w+))?\s*;?\s*$",
                             "".join(imports_text), re.M):
        module, alias = match.groups()
        directory = shell.joinpath(*module.split(".")[1:])
        if not directory.is_dir():
            error(match.start(), f"missing shell module {module}")
        imports.append((module, alias, directory))

    accessible = {}
    for module, alias, directory in imports:
        if not alias:
            accessible.update(lexer.atmosphera_names(str(shell), str(directory), module))
    # The document's own directory also supplies private sibling types; an
    # explicit directory import exposes only qmldir's public names when present.
    accessible.update(lexer.atmosphera_names(str(shell), str(path.parent), "local"))
    accessible.update({name: ("type", "local") for name in directory_types(path.parent, lexer)})
    shadows = {}
    for module in lexer.file_imports(source):
        if not module.startswith("qs.") and module != "qs":
            for name in foreign.exports(module):
                if name in accessible:
                    shadows[name] = module

    aliases = {alias: directory for _, alias, directory in imports if alias}
    for token in tokens:
        name = token.text
        if token.prev_char == "." and not token.spread:
            continue
        if name in shadows:
            error(token.start, f"{name} is shadowed by imported {shadows[name]}")
        if name == "Color" and "AtmoColor" in accessible and token.next_char in ".[":
            error(token.start, "bare Color resolves to QtQuick's utility; use pluginApi.theme for shell colors")
        if name in RETIRED and name not in accessible and RETIRED[name] in accessible:
            error(token.start, f"retired widget {name}; use {RETIRED[name]}")
        if name in api and name in accessible:
            member = re.match(r"\s*\.\s*([A-Za-z_$][\w$]*)", masked[token.end:])
            if member and member.group(1) not in api[name]:
                error(token.start, f"{name}.{member.group(1)} is not a root API member")
        if name in aliases:
            member = re.match(r"\s*\.\s*([A-Za-z_$][\w$]*)", masked[token.end:])
            if member and member.group(1) in RETIRED:
                retired = member.group(1)
                directory = aliases[name]
                if not (directory / (retired + ".qml")).exists():
                    error(token.start, f"retired widget {name}.{retired}; use {name}.{RETIRED[retired]}")
    if path.suffix == ".qml":
        findings, missing = unresolved_types(path, source, masked, tokens, shell, lexer, foreign, accessible)
        for token in findings:
            if token.text in RETIRED and RETIRED[token.text] in accessible:
                continue  # reported above as a retired widget
            error(token.start, f"unknown type {token.text}: no import provides it at this shell")
        if missing and unchecked is not None:
            unchecked.append((path, missing))
    return errors


def source_policy_errors(root, plugin_id, files, retired_warnings=None):
    assessment = assess(root, files)
    retired = {(hit.path, hit.line, f"retired plugin route {hit.route}; use {hit.replacement}")
               for hit in assessment.retired}
    if retired_warnings is not None:
        retired_warnings.extend(f"{root / path}:{line}: {message}" for path, line, message in sorted(retired))
        retired.clear()
    findings = retired
    findings.update((item.path, item.line, f"local import {item.target!r} must stay inside the plugin")
                    for item in assessment.unsafe)
    for item in assessment.imports:
        uri = item.target
        if (uri.startswith("Quickshell.") and uri not in PUBLIC_QUICKSHELL
                and plugin_id not in QUICKSHELL_GRANTS.get(uri, ())):
            findings.add((item.path, item.line, f"Quickshell import {uri} is not allowed for {plugin_id}"))
    return [f"{root / path}:{line}: {message}" for path, line, message in sorted(findings)]


def discover_inventory(root):
    """The manifests of the plugins in root. A root without any is an input error, not a clean result."""
    found = []
    for folder in sorted(Path(root).iterdir()):  # raises for a missing, unreadable or non-directory root
        try:
            (folder / "manifest.json").lstat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        found.append(folder / "manifest.json")
    if not found:
        raise ValueError(f"no plugins in {root}")
    return found


def checked_scope(inventory, changes):
    """How many plugins had their sources checked, and how many there are."""
    if changes is None:
        return f"{len(inventory)} plugin(s)"
    selected = {path.parent.name for path in inventory}.intersection(changes["checked_plugins"])
    return f"{len(selected)} changed of {len(inventory)} plugin(s)"


def lint(root, shell=SHELL_ROOT, changes=None, qml_dir="/usr/lib/qt6/qml", paths=None, catalog=None, unchecked=None,
         *, retired_warnings=None):
    inventory = discover_inventory(root)
    lexer = load_lexer(shell)
    compiler = load_module("plugin_schema", shell / "Scripts/python/src/settings/plugin-schema.py")
    overlays = json.loads((shell / "Configs/plugin-settings-overlays.json").read_text())
    foreign = lexer.ForeignModules(qml_dir)
    api = {name: root_members(shell / f"Commons/{name}.qml", lexer)
           for name in ("AtmoColor", "Style")}
    errors = []
    manifests = {}
    selected = None if changes is None else set(changes.get("checked_plugins", changes.get("previous_versions", {})))
    for path in inventory:
        try:
            manifest = json.loads(path.read_text())
        except (ValueError, OSError) as exc:
            errors.append(f"{path}: cannot read manifest: {exc}")
            continue
        if not isinstance(manifest, dict):
            errors.append(f"{path}: manifest must be an object")
            continue
        manifests[path.parent.name] = manifest
        if manifest.get("id") != path.parent.name:
            errors.append(f"{path}: id must equal directory name {path.parent.name!r}")
        if version(manifest.get("version")) is None:
            errors.append(f"{path}: version must be plain x.y.z")
        else:
            # Also for unchanged plugins: one like this never starts.
            errors.extend(f"{path}: {error}" for error in settings_errors(path.parent, manifest, compiler, overlays))
        entries = manifest.get("entryPoints", {})
        if not isinstance(entries, dict):
            errors.append(f"{path}: entryPoints must be an object")
            continue
        for name, entry in entries.items():
            relative = relative_path(entry)
            if relative is None:
                errors.append(f"{path}: unsafe {name} entry point {entry!r}")
            elif name == "wallpapers" and relative.suffix != ".qml":
                errors.append(f"{path}: wallpapers entry point must name a QML view: {entry}")
            elif entry_file(path.parent, entry) is None:
                errors.append(f"{path}: {name} entry point missing: {entry}")
        # Declarative action metadata is a full-catalog contract, including in a
        # changed-plugin run. Unchanged manifests cannot hide broken actions.
        errors.extend(f"{path}: {error}" for error in action_catalog.check_plugin(manifest, path.parent, shell))
        candidates = sorted(path.parent.rglob("*.qml")) + sorted(path.parent.rglob("*.js"))
        files = [file for file in candidates if not file.is_symlink() and file.is_file()]
        uses_actions = any(re.search(r"^\s*import\s+qs\.Services\.Actions(?:[;\s]|$)",
                                     code_only(file.read_text(), lexer), re.M)
                           for file in files)
        minimum = version(manifest.get("minAtmospheraVersion"))
        if uses_actions and (minimum is None or minimum < (0, 10, 0)):
            errors.append(f"{path}: qs.Services.Actions requires minAtmospheraVersion >= 0.10.0")
        if selected is not None and path.parent.name not in selected:
            continue
        uses_palette = False
        policy_files = []
        for file in sorted(candidates + list(path.parent.rglob("*.mjs")) + list(path.parent.rglob("qmldir"))):
            if file.is_symlink():
                errors.append(f"{file}: symlink source is not supported by the lint snapshot")
                continue
            if not file.is_file():
                continue
            policy_files.append(file.relative_to(path.parent))
        # A path-filtered compatibility probe does not narrow the policy's
        # dependency graph. Changed mode selects entire plugins above.
        plugin_id = manifest.get("id") if manifest.get("id") == path.parent.name else "<invalid manifest id>"
        errors.extend(source_policy_errors(path.parent, plugin_id, policy_files, retired_warnings))
        errors.extend(f"{path.parent / file}:{line}: {message}"
                      for file, line, message in lease_owner_lint.scan(path.parent.resolve()))
        for file in files:
            if paths is None or file.relative_to(root).as_posix() in paths:
                errors.extend(lint_source(file, shell, lexer, api, foreign, unchecked))
            uses_palette |= any(t.text == "AtmoColor" and (t.prev_char != "." or t.spread)
                                for t in lexer.lex(file.read_text())[0])
        minimum = version(manifest.get("minAtmospheraVersion"))
        if uses_palette and (minimum is None or minimum < (0, 8, 0)):
            errors.append(f"{path}: AtmoColor requires minAtmospheraVersion >= 0.8.0")

    registry_path = catalog if catalog is not None else root / "registry.json"
    if catalog is not None or registry_path.exists():
        errors.extend(catalog_errors(registry_path, manifests))

    for plugin, old in (changes or {}).get("previous_versions", {}).items():
        if plugin in manifests:
            current = version(manifests[plugin].get("version"))
            previous = version(old)
            if previous is None or current is None or current <= previous:
                errors.append(f"{root / plugin / 'manifest.json'}: changed plugin needs a version bump above {old}")
    return errors


def changes_from_snapshot(root, base):
    """Compare plugin content, not mtimes, and ignore documentation-only edits."""
    selected, previous = set(), {}
    for manifest in discover_inventory(root):
        plugin = manifest.parent.name
        def contents(directory):
            return {p.relative_to(directory).as_posix(): (p.read_bytes(), p.stat().st_mode & 0o111)
                    for p in directory.rglob("*") if p.is_file() and p.suffix not in (".md", ".txt")}
        old = base / plugin
        if contents(manifest.parent) != contents(old):
            selected.add(plugin)
            if (old / "manifest.json").is_file():
                previous[plugin] = json.loads((old / "manifest.json").read_text())["version"]
    return {"checked_plugins": sorted(selected), "previous_versions": previous}


def changes_from_git(root, base):
    repo = Path(subprocess.check_output(["git", "-C", str(root), "rev-parse", "--show-toplevel"], text=True, timeout=30).strip())
    prefix = root.resolve().relative_to(repo.resolve()).as_posix()
    prefix = "" if prefix == "." else prefix + "/"
    if not base or set(base) == {"0"}:
        return None
    names = subprocess.check_output(["git", "-C", str(repo), "diff", "--name-only", "-z", base, "HEAD", "--"], timeout=30)
    selected, previous = set(), {}
    for raw in names.split(b"\0"):
        name = raw.decode("utf-8", "surrogateescape")
        if not name.startswith(prefix):
            continue
        relative = name[len(prefix):]
        if "/" not in relative or relative.endswith((".md", ".txt")):
            continue
        plugin = relative.split("/", 1)[0]
        if not (root / plugin / "manifest.json").is_file():
            continue
        selected.add(plugin)
        old = subprocess.run(["git", "-C", str(repo), "show", base + ":" + prefix + plugin + "/manifest.json"], capture_output=True, timeout=30)
        if old.returncode == 0:
            previous[plugin] = json.loads(old.stdout)["version"]
    return {"checked_plugins": sorted(selected), "previous_versions": previous}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, help="required catalog JSON (default: check ROOT/registry.json if present)")
    base = parser.add_mutually_exclusive_group()
    base.add_argument("--base-root", type=Path, help="base plugin snapshot for changed-plugin/version checks")
    base.add_argument("--base-ref", help="CI: lint changed plugins and require version bumps relative to this Git commit")
    parser.add_argument("--qml-dir", default="/usr/lib/qt6/qml")
    parser.add_argument("--retired-route-mode", choices=("warn", "enforce"), default=RETIRED_ROUTE_MODE,
                        help="how to report retired plugin routes (default: %(default)s)")
    args = parser.parse_args()
    try:
        inventory = discover_inventory(args.root)
        changes = (changes_from_snapshot(args.root, args.base_root) if args.base_root is not None else
                   changes_from_git(args.root, args.base_ref) if args.base_ref is not None else None)
        unchecked, warnings = [], []
        errors = lint(args.root.resolve(), changes=changes, qml_dir=args.qml_dir, catalog=args.catalog,
                      unchecked=unchecked, retired_warnings=warnings if args.retired_route_mode == "warn" else None)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"plugin lint: configuration/input error: {exc}")
        return 2
    for path, modules in unchecked:
        print(f"{path}: types not checked, module not installed here: {', '.join(modules)}")
    for error in errors:
        print(error)
    for warning in warnings:
        print(f"Warning: {warning}")
    warning_count = f", {len(warnings)} warning(s)" if warnings else ""
    print(f"plugin compatibility: {len(errors)} problem(s){warning_count} in {checked_scope(inventory, changes)}")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
