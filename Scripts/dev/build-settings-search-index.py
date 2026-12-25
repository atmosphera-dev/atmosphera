#!/usr/bin/env python3
"""
Build settings search index from QML source files.

Parses settings tab QML files to extract searchable metadata
(i18n keys, widget types, tab/sub-tab locations, visibility conditions).

Output: Assets/settings-search-index.json

Usage:
  python Scripts/dev/build-settings-search-index.py
"""

import json
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SETTINGS_DIR = ROOT / "Modules" / "Panels" / "Settings"
TABS_DIR = SETTINGS_DIR / "Tabs"
OUTPUT = ROOT / "Assets" / "settings-search-index.json"

# Widget types that have searchable label/description
WIDGET_TYPES = (
    "NToggle",
    "NComboBox",
    "NValueSlider",
    "NSpinBox",
    "NSearchableComboBox",
    "NTextInputButton",
    "NTextInput",
    "NCheckbox",
    "NLabel",
    "NColorChoice",
    "HookRow",
)

# Regex patterns
RE_WIDGET_OPEN = re.compile(
    r"^\s*(" + "|".join(WIDGET_TYPES) + r")\s*\{", re.MULTILINE
)
RE_LABEL = re.compile(r'label:\s*I18n\.tr\("([^"]+)"')
RE_DESCRIPTION = re.compile(r'description:\s*I18n\.tr\("([^"]+)"')
RE_VISIBLE = re.compile(r'^\s*visible:\s*(.+?)(?:\s*;)?\s*$')

# Prefixes that indicate externally-resolvable conditions (singleton services or globals).
# Conditions referencing local variables (root., parent., model, index, etc.) are skipped.
RESOLVABLE_PREFIXES = (
    "CompositorService.",
    "Settings.data.",
    "Quickshell.",
    "IdleService.",
    "SystemStatService.",
    "SoundService.",
    "BluetoothService.",
    "LocationService.",
    "false",
)


def parse_component_declarations(content: str) -> dict[str, str]:
    """
    Parse Component declarations from SettingsContent.qml.

    Returns: component_id -> QML type name (e.g. "generalTab" -> "GeneralTab")
    """
    components = {}
    # Match patterns like:
    #   Component {
    #     id: generalTab
    #     GeneralTab {}
    #   }
    pattern = re.compile(
        r"Component\s*\{\s*\n\s*id:\s*(\w+)\s*\n\s*(\w+)\s*\{",
        re.MULTILINE,
    )
    for m in pattern.finditer(content):
        comp_id = m.group(1)
        type_name = m.group(2)
        components[comp_id] = type_name

    return components


def parse_tab_ids(content: str) -> dict[str, int]:
    """Parse the SettingsPanel.Tab enum: tab name -> value."""
    match = re.search(r"\benum Tab \{([^{}]*)\}", content)
    names = [name.strip() for name in match.group(1).split(",")] if match else []
    if not names or not all(name.isidentifier() for name in names):
        raise ValueError("Cannot parse the Tab enum in SettingsPanel.qml")
    return {name: value for value, name in enumerate(names)}


def parse_tabs_model(content: str) -> list[dict[str, str]]:
    """
    Parse the entries of updateTabsModel(), in display order.

    Returns: one {"id", "label", "source"} per tab, with the QML condition as
    "available" when the tab is not always shown.
    """
    match = re.search(r"function updateTabsModel\(\)\s*\{(.*?)\n\s*\];", content, re.DOTALL)
    if not match:
        return []

    fields = {
        "id": r'"id":\s*SettingsPanel\.Tab\.(\w+)',
        "label": r'"label":\s*"([^"]+)"',
        "source": r'"source":\s*(\w+)',
        "available": r'"available":\s*([^,\n]+)',
    }
    entries = []
    for block in re.finditer(r"\{([^{}]*)\}", match.group(1)):
        found = {name: re.search(pattern, block.group(1)) for name, pattern in fields.items()}
        entry = {name: value.group(1).strip() for name, value in found.items() if value}
        if not {"id", "label", "source"} <= entry.keys():
            raise ValueError(f"Cannot parse settings tab: {block.group(0)}")
        if "available" in entry and not is_resolvable_condition(entry["available"]):
            raise ValueError(f"Search cannot evaluate the availability of {entry['id']}: {entry['available']}")
        entries.append(entry)

    return entries


def build_tab_mappings(content: str, tab_ids: dict[str, int]) -> tuple[dict[str, int], dict[str, str], dict[int, str]]:
    """
    Build mappings from QML type name to tab ID, label key and availability.

    The ID is the tab's SettingsPanel.Tab value. A position in tabsModel is not
    stable: tabs unavailable in the session are left out of the model.
    Returns: (type_to_id, type_to_label, id_to_condition)
      - type_to_id: e.g. {"GeneralTab": 10, ...}
      - type_to_label: e.g. {"GeneralTab": "common.general", ...}
      - id_to_condition: e.g. {23: "CompositorService.isNiri"}, for tabs that can be unavailable
    """
    components = parse_component_declarations(content)
    type_to_id = {}
    type_to_label = {}
    id_to_condition = {}
    for entry in parse_tabs_model(content):
        type_name = components.get(entry["source"])
        if type_name:
            type_to_id[type_name] = tab_ids[entry["id"]]
            type_to_label[type_name] = entry["label"]
            if "available" in entry:
                id_to_condition[tab_ids[entry["id"]]] = entry["available"]

    return type_to_id, type_to_label, id_to_condition


def get_subtab_info(parent_tab_file: Path) -> tuple[list[str], list[str | None]]:
    """
    Parse a parent tab file to get subtab order and labels.

    Returns: (subtab_type_names, subtab_label_keys)
      - subtab_type_names: list of component names like ["VolumesSubTab", ...]
      - subtab_label_keys: list of i18n keys like ["common.volumes", ...] (same order)
    """
    content = parent_tab_file.read_text()

    # Extract NTabButton labels in order from NTabBar
    labels = []
    in_tabbar = False
    tabbar_depth = 0

    for line in content.splitlines():
        stripped = line.strip()

        if not in_tabbar:
            if re.match(r"NTabBar\s*\{", stripped):
                in_tabbar = True
                tabbar_depth = 1
                continue
            continue

        tabbar_depth += stripped.count("{") - stripped.count("}")

        if tabbar_depth <= 0:
            break

        # Match text: I18n.tr("...") inside NTabButton
        m = re.search(r'text:\s*I18n\.tr\("([^"]+)"', stripped)
        if m:
            labels.append(m.group(1))

    # Extract subtab component names from NTabView
    subtabs = []
    in_tabview = False
    tabview_depth = 0

    for line in content.splitlines():
        stripped = line.strip()

        if not in_tabview:
            if re.match(r"NTabView\s*\{", stripped):
                in_tabview = True
                tabview_depth = 1
                continue
            continue

        tabview_depth += stripped.count("{") - stripped.count("}")

        if tabview_depth <= 0:
            break

        # Match component instantiations like "VolumesSubTab {}" or "VolumesSubTab {"
        m = re.match(r"(\w+SubTab)\s*\{", stripped)
        if m:
            subtabs.append(m.group(1))

    # Pad labels list if shorter than subtabs (shouldn't happen, but safety)
    while len(labels) < len(subtabs):
        labels.append(None)

    return subtabs, labels[:len(subtabs)]


def resolve_tab_info(
    qml_file: Path,
    type_to_id: dict[str, int],
    type_to_label: dict[str, str],
) -> tuple[int | None, str | None, int | None, str | None]:
    """
    Determine the tab ID, tab label, sub-tab index, and sub-tab label for a QML file.

    Returns (tab_id, tab_label_key, sub_tab_index, sub_tab_label_key)
    """
    parent = qml_file.parent
    stem = qml_file.stem

    # Top-level tab files (directly in Tabs/)
    if parent == TABS_DIR:
        tab_id = type_to_id.get(stem)
        tab_label = type_to_label.get(stem)
        return tab_id, tab_label, None, None

    # Sub-directory files
    dir_name = parent.name  # e.g. "Audio", "Bar"
    parent_type = f"{dir_name}Tab"  # e.g. "AudioTab"
    tab_id = type_to_id.get(parent_type)
    tab_label = type_to_label.get(parent_type)

    if tab_id is None:
        return None, None, None, None

    # Skip the parent tab file itself (e.g. AudioTab.qml) — still scan for widgets
    if stem.endswith("Tab") and not stem.endswith("SubTab"):
        return tab_id, tab_label, None, None

    # Determine sub-tab index and label from parent tab's NTabBar/NTabView
    parent_tab_file = parent / f"{dir_name}Tab.qml"
    if not parent_tab_file.exists():
        parent_tab_file = TABS_DIR / f"{dir_name}Tab.qml"
    if not parent_tab_file.exists():
        return tab_id, tab_label, None, None

    subtab_names, subtab_labels = get_subtab_info(parent_tab_file)
    try:
        idx = subtab_names.index(stem)
        sub_label = subtab_labels[idx] if idx < len(subtab_labels) else None
        return tab_id, tab_label, idx, sub_label
    except ValueError:
        # File doesn't map to any subtab (e.g. a dialog). If the parent tab
        # has subtabs, the focus ring can't reach widgets inside dialogs, so
        # exclude them from the index.
        if subtab_names:
            return None, None, None, None
        return tab_id, tab_label, None, None


def is_resolvable_condition(cond: str) -> bool:
    """Check if a visibility condition can be resolved at runtime by the shell."""
    # Strip negation for prefix checking
    check = cond.lstrip("!").lstrip(" ").lstrip("(").lstrip(" ")
    return any(check.startswith(p) for p in RESOLVABLE_PREFIXES)


def build_scope_visibility(content: str) -> dict[int, list[str]]:
    """
    For each line number, compute the list of inherited visibility conditions
    from all enclosing QML scopes.

    Tracks brace-depth to maintain a scope stack. When a ``visible:`` property
    is found, it is associated with the innermost scope. The conditions are
    inherited by all lines within that scope.

    Returns: line_number -> list of condition strings
    """
    lines = content.splitlines()
    # Each entry: visibility condition string or None
    scope_stack: list[str | None] = []
    result: dict[int, list[str]] = {}

    for line_num, raw_line in enumerate(lines):
        stripped = raw_line.strip()

        # Record inherited conditions BEFORE processing this line's braces.
        # This means a widget opening on this line inherits from parent scopes,
        # not from its own scope (which hasn't been populated yet).
        result[line_num] = [c for c in scope_stack if c is not None]

        # Process opening braces — push new scopes
        n_opens = stripped.count("{")
        for _ in range(n_opens):
            scope_stack.append(None)

        # Check for visible: property — assign to the innermost scope
        vis_match = RE_VISIBLE.match(stripped)
        if vis_match and scope_stack:
            cond = vis_match.group(1).strip()
            if cond != "true":
                scope_stack[-1] = cond

        # Process closing braces — pop scopes
        n_closes = stripped.count("}")
        for _ in range(n_closes):
            if scope_stack:
                scope_stack.pop()

    return result


def extract_widget_blocks(content: str) -> list[tuple[str, str, int]]:
    """
    Extract (widget_type, block_text, start_line) tuples from QML content.

    Uses brace-depth tracking to capture the full widget block.
    """
    results = []
    lines = content.splitlines()
    i = 0

    while i < len(lines):
        m = RE_WIDGET_OPEN.match(lines[i])
        if m:
            widget_type = m.group(1)
            depth = 0
            block_lines = []
            start_line = i
            j = i

            while j < len(lines):
                line = lines[j]
                block_lines.append(line)
                depth += line.count("{") - line.count("}")
                if depth <= 0:
                    break
                j += 1

            block_text = "\n".join(block_lines)
            results.append((widget_type, block_text, start_line))
            i = j + 1
        else:
            i += 1

    return results


def extract_entries(
    qml_file: Path,
    type_to_id: dict[str, int],
    type_to_label: dict[str, str],
    id_to_condition: dict[int, str],
) -> list[dict]:
    """Extract all searchable settings entries from a QML file."""
    tab_id, tab_label, sub_tab, sub_tab_label = resolve_tab_info(
        qml_file, type_to_id, type_to_label
    )
    if tab_id is None:
        return []

    content = qml_file.read_text()
    scope_vis = build_scope_visibility(content)
    entries = []

    for widget_type, block, start_line in extract_widget_blocks(content):
        label_match = RE_LABEL.search(block)
        if not label_match:
            continue

        label_key = label_match.group(1)
        desc_match = RE_DESCRIPTION.search(block)
        desc_key = desc_match.group(1) if desc_match else None

        # Collect visibility conditions: ancestor scopes + widget's own visible:
        conditions = list(scope_vis.get(start_line, []))
        widget_vis = re.search(
            r'^\s*visible:\s*(.+?)(?:\s*;)?\s*$', block, re.MULTILINE
        )
        if widget_vis:
            cond = widget_vis.group(1).strip()
            if cond != "true" and cond not in conditions:
                conditions.append(cond)

        # Keep only externally-resolvable conditions
        conditions = [c for c in conditions if is_resolvable_condition(c)]

        # A setting cannot be reached while its tab is unavailable
        tab_condition = id_to_condition.get(tab_id)
        if tab_condition and tab_condition not in conditions:
            conditions.insert(0, tab_condition)

        entry = {
            "labelKey": label_key,
            "descriptionKey": desc_key,
            "widget": widget_type,
            "tab": tab_id,
            "tabLabel": tab_label,
            "subTab": sub_tab,
        }
        if sub_tab_label is not None:
            entry["subTabLabel"] = sub_tab_label
        if conditions:
            entry["visibleWhen"] = conditions

        entries.append(entry)

    return entries


def entry_key(entry: dict) -> tuple:
    """
    What makes a search result its own control: the page it is on and its label there.

    The label alone is not enough, since several pages have a "Position". Within
    one page it is, because opening a result finds the control by its label.
    """
    return entry["tab"], entry["subTab"], entry["labelKey"]


def unique_entries(entries: list[dict]) -> list[dict]:
    """Keep the first entry of every control, in order."""
    kept = {}
    for entry in entries:
        kept.setdefault(entry_key(entry), entry)
    return list(kept.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail on stale output without writing')
    args = parser.parse_args()
    if not TABS_DIR.exists():
        print(f"Error: Tabs directory not found: {TABS_DIR}", file=sys.stderr)
        sys.exit(1)

    settings_content = SETTINGS_DIR / "SettingsContent.qml"
    if not settings_content.exists():
        print(f"Error: SettingsContent.qml not found: {settings_content}", file=sys.stderr)
        sys.exit(1)

    # Build type -> tab ID/label mappings from the tab enum and SettingsContent.qml
    content = settings_content.read_text()
    tab_ids = parse_tab_ids((SETTINGS_DIR / "SettingsPanel.qml").read_text())
    type_to_id, type_to_label, id_to_condition = build_tab_mappings(content, tab_ids)

    if not type_to_id:
        print("Error: Could not parse tab model from SettingsContent.qml", file=sys.stderr)
        sys.exit(1)

    print(f"Parsed {len(type_to_id)} tab types from SettingsContent.qml")

    # Scan all QML files in Tabs/ (recursive)
    all_entries = unique_entries([
        entry
        for qml_file in sorted(TABS_DIR.rglob("*.qml"))
        for entry in extract_entries(qml_file, type_to_id, type_to_label, id_to_condition)
    ])

    # Write output
    generated = json.dumps(all_entries, indent=2)
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != generated.encode():
            parser.exit(1, 'Stale settings search index: regenerate and stage Assets/settings-search-index.json\n')
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(generated)

    print(f"Generated {len(all_entries)} entries -> {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
