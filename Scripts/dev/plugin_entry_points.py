"""Parse manifest entry points for the static plugin checks."""
from pathlib import Path
from urllib.parse import urlsplit


def relative_path(entry):
    """Return a relative payload path, without the runtime query or fragment."""
    if not isinstance(entry, str) or any(ord(char) < 32 or ord(char) == 127 for char in entry):
        return None
    try:
        url = urlsplit(entry)
    except ValueError:
        return None
    path = Path(url.path)
    if not url.path or url.scheme or url.netloc or path.is_absolute() or ".." in path.parts:
        return None
    return path
