#!/usr/bin/env python3

import asyncio
import os
import re
import stat
import sys
import shutil
import tempfile
from pathlib import Path
from urllib.parse import unquote


async def run_command(*args):
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        print(f"Error running {' '.join(args)}: {stderr.decode().strip()}", file=sys.stderr)
    return stdout.decode().strip()


def theme_exists(theme_name: str) -> bool:
    """Check if a GTK theme exists in common locations."""
    search_paths = [
        Path.home() / ".themes",
        Path.home() / ".local/share/themes",
        Path("/usr/share/themes"),
        Path("/usr/local/share/themes"),
    ]

    # Add paths from XDG_DATA_DIRS
    xdg_data_dirs = os.environ.get("XDG_DATA_DIRS", "")
    if xdg_data_dirs:
        for path in xdg_data_dirs.split(":"):
            if path:
                search_paths.append(Path(path) / "themes")

    for base_path in search_paths:
        if (base_path / theme_name).is_dir():
            return True

    return False


# The file the GTK templates in TemplateRegistry.qml write, and the name it had before.
GTK_COLORS_FILE = "atmosphera.css"
OLD_GTK_COLORS_FILE = "noctalia.css"
GTK_IMPORT = f'@import url("{GTK_COLORS_FILE}");'

# Comments, quoted strings and unquoted url() arguments are single pieces, so
# nothing inside them is mistaken for a statement. GTK ignores the case of keywords.
CSS_PIECE = re.compile(
    r"""(?P<space>[\s\ufeff]+|/\*.*?\*/)
      | (?P<text>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|url\(\s*[^\s"'()]+\s*\))
      | (?P<unclosed>/\*|["'])
      | (?P<mark>[{};])
      | (?P<other>\\.|.)""",
    re.DOTALL | re.VERBOSE | re.IGNORECASE,
)
# A comment here can only end at its first "*/", so a failed match is not retried in other splits.
CSS_GAP = r"(?:\s|/\*(?:[^*]|\*(?!/))*\*/)*"
CSS_QUOTED = r"""(?:"([^"]*)"|'([^']*)')"""
CSS_IMPORT = re.compile(
    rf"""@import{CSS_GAP}(?:{CSS_QUOTED}|url\(\s*(?:{CSS_QUOTED}|([^\s"'()]+))\s*\)){CSS_GAP};""",
    re.IGNORECASE,
)


def css_imports(css: str) -> list[tuple[int, int, str]]:
    """Find the unconditional top-level imports as (start, end, target).

    Raises ValueError if the text ends inside a comment, a string or a rule,
    because a line added after it would not be read as a statement.
    """
    imports = []
    depth = 0
    start = None
    for piece in CSS_PIECE.finditer(css):
        if piece["unclosed"]:
            raise ValueError("unclosed comment or string")
        if piece["space"]:
            continue
        if start is None:
            start = piece.start()
        mark = piece["mark"]
        if mark == "{":
            depth += 1
        elif mark == "}":
            depth = max(depth - 1, 0)
        if mark in ("}", ";") and depth == 0:
            statement = CSS_IMPORT.fullmatch(css, start, piece.end())
            if statement:
                target = next(group for group in statement.groups() if group is not None)
                imports.append((start, piece.end(), target))
            start = None
    if start is not None:
        raise ValueError("unfinished rule at the end")
    return imports


def is_import_of(target: str, gtk_dir: Path, name: str) -> bool:
    """Whether an import target written in gtk_dir/gtk.css is the file `name` beside it."""
    if target.startswith("file://"):
        target = unquote(target.removeprefix("file://"))
    return os.path.normpath(gtk_dir / target) == os.path.normpath(gtk_dir / name)


def import_gtk_colors(css: str, gtk_dir: Path) -> str:
    """Return the CSS with one import of the generated colors, all else unchanged.

    An import of the old file name becomes the new import where it stands, or is
    dropped if the new one is there already.
    """
    imports = css_imports(css)
    has_import = any(is_import_of(target, gtk_dir, GTK_COLORS_FILE) for _, _, target in imports)
    # From the end, so earlier positions stay valid and the last, which wins, is kept.
    for start, end, target in reversed(imports):
        if not is_import_of(target, gtk_dir, OLD_GTK_COLORS_FILE):
            continue
        rest = css[end:]
        if has_import and (start == 0 or css[start - 1] == "\n"):
            # The import had the line to itself; take the line with it.
            rest = re.sub(r"\A[ \t]*\r?\n", "", rest)
        css = css[:start] + ("" if has_import else GTK_IMPORT) + rest
        has_import = True
    if has_import:
        return css
    newline = "\r\n" if "\r\n" in css else "\n"
    gap = newline if css.endswith("\n") else newline * 2
    return (css + gap if css else "") + GTK_IMPORT + newline


def replace_file(path: Path, data: bytes, mode: int):
    """Put a complete new file at path, or leave what is there if that fails."""
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}-", dir=path.parent)
    staged = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
            file.flush()
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def ensure_gtk_css_import(gtk_css: Path, colors_file: Path, label: str) -> bool:
    """
    Make gtk.css import the generated colors, keeping the user's own CSS.
    If gtk.css doesn't exist, create it with the import.
    """
    if not colors_file.exists():
        print(f"Error: {label} {colors_file.name} not found at {colors_file}", file=sys.stderr)
        return False

    if gtk_css.exists() or gtk_css.is_symlink():
        # Bytes, so that line endings and any other encoding survive the round trip
        content = gtk_css.read_bytes().decode("utf-8", "surrogateescape")
        try:
            new_content = import_gtk_colors(content, gtk_css.parent)
        except ValueError as error:
            print(f"Error: {label} gtk.css left unchanged: {error} in {gtk_css}", file=sys.stderr)
            return False
        if new_content == content:
            return True
        # Need to modify — handle symlinks carefully
        target = gtk_css.resolve()
        mode = stat.S_IMODE(target.stat().st_mode)
        if not os.access(target, os.W_OK):
            if not gtk_css.is_symlink():
                print(f"Error: {label} gtk.css left unchanged: {gtk_css} is read-only", file=sys.stderr)
                return False
            # Read-only symlink (e.g. NixOS): the link itself becomes a local file
            target = gtk_css
            mode |= stat.S_IWUSR
        # Otherwise a symlink (e.g. dotfiles) stays, and the file it names is replaced
        try:
            replace_file(target, new_content.encode("utf-8", "surrogateescape"), mode)
        except OSError as error:
            print(f"Error: {label} gtk.css left unchanged: {error}", file=sys.stderr)
            return False
        print(f"Added {label} {colors_file.name} import to gtk.css")
    else:
        gtk_css.write_text(GTK_IMPORT + "\n")
        print(f"Created {label} gtk.css with {colors_file.name} import")
    return True


async def apply_gtk3_colors(config_dir: Path):
    gtk3_dir = config_dir / "gtk-3.0"
    return ensure_gtk_css_import(gtk3_dir / "gtk.css", gtk3_dir / GTK_COLORS_FILE, "GTK3")


async def apply_gtk4_colors(config_dir: Path):
    gtk4_dir = config_dir / "gtk-4.0"
    return ensure_gtk_css_import(gtk4_dir / "gtk.css", gtk4_dir / GTK_COLORS_FILE, "GTK4")


async def sync_system_appearance(mode: str, *, update_gtk_theme: bool = True) -> None:
    """
    Push light/dark to org.gnome.desktop.interface (gsettings or dconf fallback).
    Used by the GTK template post-hook and ColorSchemeService when "Sync system theme"
    is on (both set color-scheme and gtk-theme when themes exist). --appearance-only
    skips CSS and only updates color-scheme for narrow tooling use.
    """
    has_gsettings = shutil.which("gsettings")
    has_dconf = shutil.which("dconf")

    if not has_gsettings and not has_dconf:
        print("No gsettings or dconf found, skip system appearance sync")
        return

    target_theme = "adw-gtk3" if mode == "light" else "adw-gtk3-dark"
    theme_available = update_gtk_theme and theme_exists(target_theme)
    if update_gtk_theme and not theme_available:
        print(f"Theme '{target_theme}' not found, skipping GTK theme set")

    if has_gsettings:
        schemas = await run_command("gsettings", "list-schemas")
        if schemas and "org.gnome.desktop.interface" in schemas:
            await run_command("gsettings", "set", "org.gnome.desktop.interface", "color-scheme", f"prefer-{mode}")
            if theme_available:
                await run_command("gsettings", "set", "org.gnome.desktop.interface", "gtk-theme", f"{target_theme}")
            return

    if has_dconf:
        await run_command("dconf", "write", "/org/gnome/desktop/interface/color-scheme", f"'prefer-{mode}'")
        if theme_available:
            await run_command("dconf", "write", "/org/gnome/desktop/interface/gtk-theme", f"'{target_theme}'")


async def get_config_dir() -> Path:
    # Returns the XDG config home (e.g. ~/.config)
    # GTK config lives at ~/.config/gtk-3.0/ and ~/.config/gtk-4.0/.

    # 1. XDG standard
    if value := os.environ.get("XDG_CONFIG_HOME"):
        return Path(value).expanduser()

    # 2. fallback
    return Path.home() / ".config"


def parse_args():
    argv = sys.argv[1:]
    appearance_only = False
    if argv and argv[0] == "--appearance-only":
        appearance_only = True
        argv = argv[1:]
    if len(argv) != 1 or argv[0] not in ("dark", "light"):
        print(
            "Usage: gtk-refresh.py [--appearance-only] (dark|light)",
            file=sys.stderr,
        )
        sys.exit(1)
    return appearance_only, argv[0]


async def main():
    appearance_only, mode = parse_args()

    if appearance_only:
        await sync_system_appearance(mode, update_gtk_theme=False)
        return

    config_dir = await get_config_dir()

    if not config_dir.is_dir():
        print(f"Error: Config directory not found: {config_dir}", file=sys.stderr)
        sys.exit(1)

    (config_dir / "gtk-3.0").mkdir(parents=True, exist_ok=True)
    (config_dir / "gtk-4.0").mkdir(parents=True, exist_ok=True)

    results = await asyncio.gather(apply_gtk3_colors(config_dir), apply_gtk4_colors(config_dir))

    if all(results):
        await sync_system_appearance(mode, update_gtk_theme=True)
        print("GTK colors applied successfully")
    else:
        # Still push light/dark preference so portal/GTK apps follow the shell even when
        # gtk.css / atmosphera.css setup failed.
        await sync_system_appearance(mode, update_gtk_theme=False)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
