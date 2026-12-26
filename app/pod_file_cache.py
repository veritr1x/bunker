"""Reuse derived Pod Programs data while its source file is unchanged."""

import hashlib
import os
from collections import OrderedDict
from threading import Lock

_values = OrderedDict()
_lock = Lock()


def _version(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def version(path):
    """Return the file identity tuple for path, or None when it cannot be read."""
    try:
        return _version(path.stat())
    except OSError:
        return None


def read(path, reader):
    """Return the cached or freshly computed reader result for path."""
    # An open handle identifies the snapshot even if another process replaces it.
    try:
        with path.open("rb") as stream:
            stamp = _version(os.fstat(stream.fileno()))
            key = path, stamp, reader
            with _lock:
                if key in _values:
                    _values.move_to_end(key)
                    return _values[key]
            value = reader(stream)
            if _version(os.fstat(stream.fileno())) == stamp:
                with _lock:
                    _values[key] = value
                    if len(_values) > 128:
                        _values.popitem(last=False)
            return value
    except OSError:
        return None


def sha256(stream):
    """Return the SHA-256 digest of the open binary stream."""
    return hashlib.file_digest(stream, "sha256").digest()
