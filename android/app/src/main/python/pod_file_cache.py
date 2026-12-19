"""Reuse derived Pod Programs data while its source file is unchanged."""
from __future__ import annotations

import errno
import hashlib
import json
import os
import sys
import types
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from typing import Any

# Values from reader callbacks are kept with a bounded estimate of the memory
# they retain; parsed JSON is weighted from its raw size (roughly 4x for Python
# objects).
_values: OrderedDict[Any, tuple[int, Any]] = OrderedDict()
_values_bytes = 0
_lock = Lock()
_json_values: OrderedDict[Any, tuple[int, Any]] = OrderedDict()
_json_bytes = 0
_json_lock = Lock()
_fingerprints: OrderedDict[Any, Any] = OrderedDict()
_fingerprint_lock = Lock()
_CACHE_SIZE = 128
_JSON_CACHE_SIZE = 128
_FINGERPRINT_CACHE_SIZE = 64
_VALUE_BUDGET_BYTES = 48 * 1024 * 1024
_JSON_BUDGET_BYTES = 48 * 1024 * 1024
_VALUE_ENTRY_MAX_BYTES = 16 * 1024 * 1024
_JSON_ENTRY_MAX_BYTES = 16 * 1024 * 1024
_JSON_SIZE_FACTOR = 4
_ESTIMATE_NODES = 20_000
_CONTAINER_TYPES = (dict, list, tuple, set, frozenset)
# Opaque runtime objects (types, modules, functions/methods) are only
# approximated by their own object size, never by walking their internals.
_OPAQUE_TYPES = (type, types.ModuleType, types.FunctionType, types.MethodType, types.BuiltinFunctionType)


def _version(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _resolve(path) -> Path:
    try:
        return Path(path).resolve()
    except RuntimeError as exc:
        raise OSError(errno.ELOOP, str(exc), os.fspath(path)) from exc


def version(path):
    try:
        return _version(path.stat())
    except (OSError, RuntimeError):
        return None


def file_key(path):
    """(resolved path string, stat version) identifying one exact file snapshot.

    Missing/unreadable paths still key by their path with ``None`` as the
    stamp, so a later file appears as a new key. Atomic replacement changes
    the inode/mtime, and in-place writes change mtime/ctime/size. Symlink
    loops and other resolution failures are treated as missing snapshots.
    """
    try:
        resolved = _resolve(path)
    except (OSError, RuntimeError):
        try:
            fallback = os.path.abspath(os.fspath(path))
        except OSError:
            fallback = os.fspath(path)
        return fallback, None
    try:
        stamp = _version(resolved.stat())
    except OSError:
        stamp = None
    return os.fspath(resolved), stamp


def _drop_path(cache, lock, path):
    with lock:
        for old in [old for old in cache if old[0] == path]:
            del cache[old]


def _drop_json_path(path):
    global _json_bytes
    with _json_lock:
        for old in [old for old in _json_values if old[0] == path]:
            _json_bytes -= _json_values.pop(old)[0]


def _drop_values_path(path):
    global _values_bytes
    with _lock:
        for old in [old for old in _values if old[0] == path]:
            _values_bytes -= _values.pop(old)[0]


def _object_attrs(item: Any) -> tuple[Any, ...]:
    """Retained attribute values of a plain instance (dataclasses included).

    Collects both ``__dict__`` contents and slot values across the MRO so mixed
    ``__dict__`` + ``__slots__`` classes and inherited slots are covered. Failing
    attribute/``vars`` access is ignored instead of breaking estimation; special
    slots and repeated slot names are skipped.
    """
    try:
        if isinstance(item, _OPAQUE_TYPES):
            return ()
    except Exception:
        return ()
    attrs: list[Any] = []
    try:
        namespace = vars(item)
    except Exception:
        namespace = None
    if namespace is not None:
        try:
            if isinstance(namespace, dict):
                attrs.append(namespace)
        except Exception:
            pass
    seen_slots: set[str] = set()
    try:
        mro = type(item).__mro__
    except Exception:
        mro = ()
    for cls in mro:
        try:
            slots = cls.__dict__.get("__slots__", ())
            if isinstance(slots, str):
                slots = (slots,)
            names = tuple(slots)
        except Exception:
            continue
        for name in names:
            if not isinstance(name, str) or name in seen_slots:
                continue
            seen_slots.add(name)
            if name in ("__dict__", "__weakref__") or name.startswith("__"):
                continue
            try:
                attrs.append(getattr(item, name))
            except Exception:
                continue
    return tuple(attrs)


def _value_weight(value: Any, raw_size: int = 0) -> int:
    """A bounded, rough retained-memory estimate for a reader callback result.

    Top-level byte/string results keep their length. Containers, plain objects
    and dataclasses are walked recursively with each shared object counted once
    (cycles terminate), bounded by ``_ESTIMATE_NODES`` and the entry cap. Opaque
    types (types, modules, functions/methods) contribute only their own object
    size. ``raw_size`` is accepted for compatibility but ignored: a small
    derived result does not retain the source file's bytes.
    """
    if isinstance(value, (str, bytes, bytearray)):
        return max(1, len(value))
    total = 0
    stack = [value]
    seen: set[int] = set()
    visited = 0
    while stack and total <= _VALUE_ENTRY_MAX_BYTES and visited < _ESTIMATE_NODES:
        item = stack.pop()
        visited += 1
        marker = id(item)
        if marker in seen:
            continue
        seen.add(marker)
        total += sys.getsizeof(item)
        if total > _VALUE_ENTRY_MAX_BYTES:
            break
        if isinstance(item, dict):
            for key, child_value in item.items():
                stack.append(key)
                stack.append(child_value)
        elif isinstance(item, _CONTAINER_TYPES):
            stack.extend(item)
        else:
            stack.extend(_object_attrs(item))
    return max(1, total)


def _store_value(key, weight, value):
    global _values_bytes
    with _lock:
        for old in [old for old in _values if old[0] == key[0] and old != key]:
            _values_bytes -= _values.pop(old)[0]
        if weight > _VALUE_ENTRY_MAX_BYTES:
            return
        if key in _values:
            _values_bytes -= _values.pop(key)[0]
        _values[key] = (weight, value)
        _values.move_to_end(key)
        _values_bytes += weight
        while len(_values) > _CACHE_SIZE or _values_bytes > _VALUE_BUDGET_BYTES:
            _, (old_weight, _) = _values.popitem(last=False)
            _values_bytes -= old_weight


def read(path, reader):
    # An open handle identifies the snapshot even if another process replaces it.
    try:
        with path.open("rb") as stream:
            stat = os.fstat(stream.fileno())
            stamp = _version(stat)
            key = path, stamp, reader
            with _lock:
                entry = _values.get(key)
                if entry is not None:
                    _values.move_to_end(key)
                    return entry[1]
            value = reader(stream)
            try:
                weight = _value_weight(value)
            except Exception:
                return value
            if _version(os.fstat(stream.fileno())) == stamp:
                _store_value(key, weight, value)
            return value
    except OSError:
        return None


def read_json(path, default=None):
    """Parse a JSON file once per exact file snapshot (shared read-only value).

    Returns ``default`` when the file is missing, unreadable or damaged, and
    drops any stale entries for that path so later calls cannot keep an old
    parse. The parsed-value cache is bounded both by entry count and a rough
    byte budget based on raw file size; oversized entries are returned without
    caching. Callers must not mutate the returned object in place.
    """
    try:
        resolved = _resolve(path)
    except (OSError, RuntimeError):
        return default
    path_text = os.fspath(resolved)
    try:
        with resolved.open("rb") as stream:
            stamp = _version(os.fstat(stream.fileno()))
            key = path_text, stamp
            with _json_lock:
                entry = _json_values.get(key)
                if entry is not None:
                    _json_values.move_to_end(key)
                    return entry[1]
            raw = stream.read()
            value = json.loads(raw.decode("utf-8"))
            if _version(os.fstat(stream.fileno())) == stamp:
                _store_json(key, max(1, len(raw) * _JSON_SIZE_FACTOR), value)
            return value
    except (OSError, ValueError, UnicodeError):
        _drop_json_path(path_text)
        return default


def _store_json(key, weight, value):
    global _json_bytes
    with _json_lock:
        for old in [old for old in _json_values if old[0] == key[0] and old != key]:
            _json_bytes -= _json_values.pop(old)[0]
        if weight > _JSON_ENTRY_MAX_BYTES:
            return
        if key in _json_values:
            _json_bytes -= _json_values.pop(key)[0]
        _json_values[key] = (weight, value)
        _json_values.move_to_end(key)
        _json_bytes += weight
        while len(_json_values) > _JSON_CACHE_SIZE or _json_bytes > _JSON_BUDGET_BYTES:
            _, (old_weight, _) = _json_values.popitem(last=False)
            _json_bytes -= old_weight


def fingerprint(path):
    """SHA-256 hex digest of a file, reused while its snapshot is unchanged."""
    resolved: Path | None = None
    try:
        resolved = _resolve(path)
        with resolved.open("rb") as stream:
            stamp = _version(os.fstat(stream.fileno()))
            key = os.fspath(resolved), stamp
            with _fingerprint_lock:
                if key in _fingerprints:
                    _fingerprints.move_to_end(key)
                    return _fingerprints[key]
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if _version(os.fstat(stream.fileno())) == stamp:
                with _fingerprint_lock:
                    for old in [old for old in _fingerprints if old[0] == key[0] and old != key]:
                        del _fingerprints[old]
                    _fingerprints[key] = digest
                    _fingerprints.move_to_end(key)
                    while len(_fingerprints) > _FINGERPRINT_CACHE_SIZE:
                        _fingerprints.popitem(last=False)
            return digest
    except RuntimeError as exc:
        raise OSError(errno.ELOOP, str(exc), os.fspath(path)) from exc
    except OSError:
        if resolved is not None:
            _drop_path(_fingerprints, _fingerprint_lock, os.fspath(resolved))
        raise


def stable_value_hash(value: object) -> str:
    """Deterministic SHA-256 of a configuration/value, for cache keys."""
    try:
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        canonical = repr(value)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def clear():
    """Drop every cached snapshot (tests and long-lived processes)."""
    global _values_bytes, _json_bytes
    with _lock:
        _values.clear()
        _values_bytes = 0
    with _json_lock:
        _json_values.clear()
        _json_bytes = 0
    with _fingerprint_lock:
        _fingerprints.clear()


def sha256(stream):
    return hashlib.file_digest(stream, "sha256").digest()
