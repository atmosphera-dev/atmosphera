"""Chooser path-or-URI values at the Python filesystem boundary."""
import os
from urllib.parse import quote_from_bytes, unquote_to_bytes, urlsplit


def path_bytes(value):
    """Decode a chooser location without replacing invalid UTF-8."""
    if not isinstance(value, str) or "\0" in value:
        raise ValueError("not a local path")
    if value.startswith("/"):
        return os.fsencode(value)
    uri = urlsplit(value)
    if (uri.scheme != "file" or uri.netloc or not uri.path.startswith("/")
            or uri.query or uri.fragment):
        raise ValueError("not a local path")
    path = unquote_to_bytes(uri.path)
    if b"\0" in path:
        raise ValueError("embedded NUL")
    return path


def path_value(path):
    """Keep ordinary paths as text, and byte-valued paths as canonical URIs."""
    try:
        return path.decode("utf-8")
    except UnicodeDecodeError:
        return "file://" + quote_from_bytes(path, safe="/")
