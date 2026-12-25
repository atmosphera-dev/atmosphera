"""The install store's rule for manifest entry points, for the static plugin checks."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from plugin_entry_path import entry_file, relative_path  # noqa: E402,F401
