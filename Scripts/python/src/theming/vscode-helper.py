#!/usr/bin/env python3
# Finds all installed Atmosphera theme extensions for VSCode/VSCodium.


import sys
from pathlib import Path


def find_all_atmosphera_themes(extensions_dir: Path, prefix: str) -> list[str]:
    # Without the directory there are no extensions. Any other error is not an answer, so it is raised.
    try:
        entries = list(extensions_dir.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
    # Collect all directories matching the extension prefix
    candidates = [d for d in entries if d.is_dir() and d.name.startswith(prefix)]
    # Return theme file paths for all matching extensions
    return [str(d / "themes" / "AtmospheraTheme-color-theme.json") for d in candidates]


if __name__ == "__main__":
    # Resolve ~ in the provided extensions directory path
    extensions_dir = Path(sys.argv[1]).expanduser()
    prefix = sys.argv[2] if len(sys.argv) > 2 else "atmosphera.atmospheratheme-"

    # Print the resolved paths to stdout for the QML Process to capture
    for path in find_all_atmosphera_themes(extensions_dir, prefix):
        print(path)
