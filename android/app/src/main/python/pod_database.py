"""SQLite file URIs for the desktop tools and Archive."""

from pathlib import Path
from urllib.request import pathname2url


def database_uri(path, options):
    """Encode the Windows filename before appending SQLite's connection options."""
    encoded = pathname2url(str(Path(path).resolve()))
    if encoded.startswith("//") and not encoded.startswith("///"):
        # SQLite expects the UNC server in the path, with an empty URI authority.
        encoded = "//" + encoded
    return f"file:{encoded}?{options}"
