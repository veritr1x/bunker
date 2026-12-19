#!/usr/bin/env python3
"""Stat-keyed file/JSON/fingerprint caches shared by Pod Programs."""
from dataclasses import dataclass
from pathlib import Path
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
import pod_file_cache  # noqa: E402


@dataclass
class DerivedInfo:
    source: str
    language: str
    name: str
    texts: int
    path: Path


@dataclass(slots=True)
class SlotDerivedInfo:
    source: str
    name: str
    payload: str


class MixedDictSlots:
    __slots__ = ("__dict__", "slot_payload")

    def __init__(self, slot_payload: str, dict_payload: str):
        self.slot_payload = slot_payload
        self.dict_payload = dict_payload


class SlotBase:
    __slots__ = ("base_payload",)

    def __init__(self, base_payload: str):
        self.base_payload = base_payload


class SlotChild(SlotBase):
    __slots__ = ("child_payload",)

    def __init__(self, base_payload: str, child_payload: str):
        super().__init__(base_payload)
        self.child_payload = child_payload


class RaisingAttributes:
    def __getattribute__(self, name):
        raise RuntimeError(f"unexpected attribute access: {name}")


class FileCache(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.call = 0
        pod_file_cache.clear()

    def test_read_json_hits_and_invalidates_on_overwrite_and_atomic_replace(self):
        path = self.dir / "data.json"
        path.write_text(json.dumps({"value": 1}))
        first = pod_file_cache.read_json(path, {})
        self.assertEqual(first, {"value": 1})
        self.assertIs(pod_file_cache.read_json(path, {}), first)
        # Same-size in-place overwrite changes mtime/ctime and invalidates.
        path.write_text(json.dumps({"value": 2}))
        self.assertEqual(pod_file_cache.read_json(path, {}), {"value": 2})
        # Atomic replacement changes the inode and invalidates.
        pending = path.with_suffix(".tmp")
        pending.write_text(json.dumps({"value": 3}))
        os.replace(pending, path)
        self.assertEqual(pod_file_cache.read_json(path, {}), {"value": 3})

    def test_read_json_missing_and_damaged_files_return_default_and_drop_stale(self):
        path = self.dir / "data.json"
        self.assertEqual(pod_file_cache.read_json(path, {"fallback": True}), {"fallback": True})
        path.write_text('{"ok": true}')
        self.assertEqual(pod_file_cache.read_json(path, {}), {"ok": True})
        path.write_text("{broken")
        self.assertEqual(pod_file_cache.read_json(path, {"fallback": True}), {"fallback": True})
        path.unlink()
        self.assertEqual(pod_file_cache.read_json(path, {"fallback": True}), {"fallback": True})

    def test_file_key_includes_resolved_path_and_stat_and_tracks_missing_files(self):
        path = self.dir / "item.bin"
        missing = pod_file_cache.file_key(path)
        self.assertEqual(missing[0], str(path.resolve()))
        self.assertIsNone(missing[1])
        path.write_bytes(b"one")
        present = pod_file_cache.file_key(path)
        self.assertIsNotNone(present[1])
        self.assertNotEqual(present, missing)
        path.write_bytes(b"two")
        self.assertNotEqual(pod_file_cache.file_key(path), present)

    def test_fingerprint_is_cached_per_snapshot(self):
        path = self.dir / "master.bin"
        path.write_bytes(b"alpha")
        first = pod_file_cache.fingerprint(path)
        self.assertEqual(first, pod_file_cache.fingerprint(path))
        path.write_bytes(b"bravo")
        self.assertNotEqual(pod_file_cache.fingerprint(path), first)
        with self.assertRaises(OSError):
            pod_file_cache.fingerprint(self.dir / "missing.bin")

    def test_read_json_is_thread_safe(self):
        path = self.dir / "data.json"
        path.write_text(json.dumps({"items": list(range(200))}))
        values = []
        lock = threading.Lock()

        def read():
            value = pod_file_cache.read_json(path, {})
            with lock:
                values.append(value)

        threads = [threading.Thread(target=read) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(len(values), 8)
        self.assertTrue(all(value == {"items": list(range(200))} for value in values))

    def test_symlink_loops_are_invalid_missing_snapshots(self):
        loop = self.dir / "loop"
        loop.symlink_to(loop)
        self.assertEqual(pod_file_cache.file_key(loop)[1], None)
        self.assertEqual(pod_file_cache.read_json(loop, {"fallback": True}), {"fallback": True})
        with self.assertRaises(OSError):
            pod_file_cache.fingerprint(loop)

    def test_json_cache_respects_byte_budget_evicts_and_skips_oversized_entries(self):
        first, second = self.dir / "first.json", self.dir / "second.json"
        first.write_text(json.dumps({"value": "a" * 40}))
        second.write_text(json.dumps({"value": "b" * 40}))
        with mock.patch.object(pod_file_cache, "_JSON_BUDGET_BYTES", 300), \
                mock.patch.object(pod_file_cache, "_JSON_ENTRY_MAX_BYTES", 220), \
                mock.patch.object(pod_file_cache.json, "loads", wraps=json.loads) as loads:
            self.assertEqual(pod_file_cache.read_json(first, {}), {"value": "a" * 40})
            self.assertEqual(pod_file_cache.read_json(second, {}), {"value": "b" * 40})
            self.assertEqual(loads.call_count, 2)
            # Both entries together exceed the budget: the least recently used one was evicted.
            self.assertEqual(pod_file_cache.read_json(first, {}), {"value": "a" * 40})
            self.assertEqual(loads.call_count, 3)
        third = self.dir / "too-big.json"
        third.write_text(json.dumps({"value": "c" * 80}))
        with mock.patch.object(pod_file_cache, "_JSON_BUDGET_BYTES", 1 << 20), \
                mock.patch.object(pod_file_cache, "_JSON_ENTRY_MAX_BYTES", 100), \
                mock.patch.object(pod_file_cache.json, "loads", wraps=json.loads) as loads:
            self.assertEqual(pod_file_cache.read_json(third, {}), {"value": "c" * 80})
            self.assertEqual(pod_file_cache.read_json(third, {}), {"value": "c" * 80})
            self.assertEqual(loads.call_count, 2)  # oversized entries are never cached
        # A cached snapshot is replaced and stale per-path entries dropped on overwrite.
        overwrite = self.dir / "overwrite.json"
        overwrite.write_text(json.dumps({"value": "one"}))
        self.assertEqual(pod_file_cache.read_json(overwrite, {}), {"value": "one"})
        overwrite.write_text(json.dumps({"value": "two!"}))
        self.assertEqual(pod_file_cache.read_json(overwrite, {}), {"value": "two!"})
        self.assertEqual(pod_file_cache.read_json(overwrite, {}), {"value": "two!"})
        self.assertEqual(pod_file_cache._json_bytes, sum(weight for weight, _ in pod_file_cache._json_values.values()))

    def test_read_cache_budget_skips_and_evicts_values(self):
        calls = []

        def reader(value):
            def read(stream):
                calls.append(value)
                return b"x" * value
            return read

        paths = [self.dir / f"raw-{i}.bin" for i in range(3)]
        for path in paths:
            path.write_bytes(b"x" * 10)
        r30, r60, r100 = reader(30), reader(60), reader(100)
        with mock.patch.object(pod_file_cache, "_VALUE_BUDGET_BYTES", 70), \
                mock.patch.object(pod_file_cache, "_VALUE_ENTRY_MAX_BYTES", 100):
            pod_file_cache.read(paths[0], r30)
            pod_file_cache.read(paths[0], r30)
            self.assertEqual(calls, [30])  # cached hit
            pod_file_cache.read(paths[1], r60)
            pod_file_cache.read(paths[1], r60)
            self.assertEqual(calls, [30, 60])  # newest still cached after evicting 30 bytes
            pod_file_cache.read(paths[0], r30)
            self.assertEqual(calls, [30, 60, 30])  # evicted LRU entry is recomputed
        with mock.patch.object(pod_file_cache, "_VALUE_BUDGET_BYTES", 1 << 20), \
                mock.patch.object(pod_file_cache, "_VALUE_ENTRY_MAX_BYTES", 50):
            pod_file_cache.read(paths[2], r100)
            pod_file_cache.read(paths[2], r100)
            self.assertEqual(calls, [30, 60, 30, 100, 100])  # oversized value skipped
        self.assertEqual(sum(weight for weight, _ in pod_file_cache._values.values()), pod_file_cache._values_bytes)

    def test_read_cache_weights_small_derived_results_not_source_file_size(self):
        tuple_path = self.dir / "large-pack.json"
        with tuple_path.open("wb") as stream:
            stream.truncate(16 * 1024 * 1024)
        info_path = self.dir / "large-builder.bin"
        with info_path.open("wb") as stream:
            stream.truncate(8 * 1024 * 1024)
        calls = []

        def tuple_reader(stream):
            calls.append("tuple")
            return ("en", 3, ["shipped", "loaded"])

        def info_reader(stream):
            calls.append("info")
            return DerivedInfo("shipped", "en", "English", 3, self.dir / "en.json")

        with mock.patch.object(pod_file_cache, "_VALUE_BUDGET_BYTES", 4096), \
                mock.patch.object(pod_file_cache, "_VALUE_ENTRY_MAX_BYTES", 4096):
            first_tuple = pod_file_cache.read(tuple_path, tuple_reader)
            self.assertEqual(pod_file_cache.read(tuple_path, tuple_reader), first_tuple)
            first_info = pod_file_cache.read(info_path, info_reader)
            self.assertIs(pod_file_cache.read(info_path, info_reader), first_info)
            self.assertEqual(calls, ["tuple", "info"])
            self.assertLess(pod_file_cache._values_bytes, 4096)
            self.assertEqual(sum(weight for weight, _ in pod_file_cache._values.values()), pod_file_cache._values_bytes)

    def test_read_cache_weights_sha256_digest_from_large_file_cheaply(self):
        path = self.dir / "large-master.bin"
        with path.open("wb") as stream:
            stream.truncate(4 * 1024 * 1024)
        calls = []

        def sha_reader(stream):
            calls.append(1)
            return pod_file_cache.sha256(stream)

        with mock.patch.object(pod_file_cache, "_VALUE_BUDGET_BYTES", 4096), \
                mock.patch.object(pod_file_cache, "_VALUE_ENTRY_MAX_BYTES", 4096):
            first = pod_file_cache.read(path, sha_reader)
            second = pod_file_cache.read(path, sha_reader)
            self.assertEqual(first, second)
            self.assertEqual(len(first), 32)
            self.assertEqual(len(calls), 1)
            self.assertEqual(pod_file_cache._values_bytes, 32)

    def test_read_cache_estimates_large_retained_objects_and_fields(self):
        path = self.dir / "small-source.bin"
        path.write_bytes(b"x")
        container = ("meta", ["y" * (1000 + i) for i in range(80)])
        self.assertGreaterEqual(pod_file_cache._value_weight(container), 80_000)
        heavy = DerivedInfo("shipped", "en", "z" * 40_000, 1, self.dir / "p")
        self.assertGreaterEqual(pod_file_cache._value_weight(heavy), 40_000)
        calls = []

        def reader(stream):
            calls.append(1)
            return heavy

        with mock.patch.object(pod_file_cache, "_VALUE_BUDGET_BYTES", 1 << 20), \
                mock.patch.object(pod_file_cache, "_VALUE_ENTRY_MAX_BYTES", 10_000):
            pod_file_cache.read(path, reader)
            pod_file_cache.read(path, reader)
            self.assertEqual(len(calls), 2)  # oversized retained objects are still skipped
            self.assertEqual(pod_file_cache._values_bytes, 0)

    def test_read_cache_counts_mixed_dict_and_slots_and_inherited_slots(self):
        path = self.dir / "mixed.bin"
        path.write_bytes(b"x")
        mixed = MixedDictSlots("s" * 40_000, "d" * 40_000)
        self.assertGreaterEqual(pod_file_cache._value_weight(mixed), 80_000)
        self.assertGreaterEqual(pod_file_cache._value_weight(MixedDictSlots("s" * 40_000, "")), 40_000)
        inherited = SlotChild("b" * 40_000, "c" * 40_000)
        self.assertGreaterEqual(pod_file_cache._value_weight(inherited), 80_000)
        calls = []

        def reader(stream):
            calls.append(1)
            return mixed

        with mock.patch.object(pod_file_cache, "_VALUE_BUDGET_BYTES", 1 << 20), \
                mock.patch.object(pod_file_cache, "_VALUE_ENTRY_MAX_BYTES", 10_000):
            pod_file_cache.read(path, reader)
            pod_file_cache.read(path, reader)
            self.assertEqual(len(calls), 2)  # mixed __dict__+slots heavy object exceeds cap
            self.assertEqual(pod_file_cache._values_bytes, 0)

    def test_read_cache_counts_slot_only_dataclass_heavy_field(self):
        slot_info = SlotDerivedInfo("shipped", "English", "p" * 40_000)
        self.assertGreaterEqual(pod_file_cache._value_weight(slot_info), 40_000)
        path = self.dir / "slot-dataclass.bin"
        path.write_bytes(b"x")
        calls = []

        def reader(stream):
            calls.append(1)
            return slot_info

        with mock.patch.object(pod_file_cache, "_VALUE_BUDGET_BYTES", 1 << 20), \
                mock.patch.object(pod_file_cache, "_VALUE_ENTRY_MAX_BYTES", 10_000):
            pod_file_cache.read(path, reader)
            pod_file_cache.read(path, reader)
            self.assertEqual(len(calls), 2)
            self.assertEqual(pod_file_cache._values_bytes, 0)

    def test_value_weight_counts_shared_references_once(self):
        shared = "x" * 100_000
        weight = pod_file_cache._value_weight([shared] * 100)
        self.assertGreaterEqual(weight, 100_000)
        self.assertLess(weight, 200_000)  # not ~10 MB from counting the shared string 100 times
        nested = pod_file_cache._value_weight([[shared] * 10] * 100)
        self.assertGreaterEqual(nested, 100_000)
        self.assertLess(nested, 200_000)

    def test_value_weight_terminates_on_cyclic_graphs(self):
        cyclic_list: list[object] = []
        cyclic_list.append(cyclic_list)
        self.assertGreaterEqual(pod_file_cache._value_weight(cyclic_list), 1)
        cyclic_dict: dict[str, object] = {}
        cyclic_dict["self"] = cyclic_dict
        self.assertGreaterEqual(pod_file_cache._value_weight(cyclic_dict), 1)

        class CycleNode:
            pass

        node = CycleNode()
        node.other = node
        self.assertGreaterEqual(pod_file_cache._value_weight(node), 1)

    def test_read_cache_survives_raising_getattribute_and_skips_cache(self):
        path = self.dir / "hostile.bin"
        path.write_bytes(b"x")
        self.assertEqual(pod_file_cache._object_attrs(RaisingAttributes()), ())
        calls = []

        def reader(stream):
            calls.append(1)
            return RaisingAttributes()

        first = pod_file_cache.read(path, reader)
        second = pod_file_cache.read(path, reader)
        self.assertIs(type(first), RaisingAttributes)
        self.assertIs(type(second), RaisingAttributes)
        self.assertEqual(len(calls), 2)  # estimation failed, so the cache was skipped
        self.assertEqual(pod_file_cache._values_bytes, 0)

    def test_read_cache_survives_unexpected_estimator_failure(self):
        path = self.dir / "estimator-failure.bin"
        path.write_bytes(b"x")
        calls = []

        def reader(stream):
            calls.append(1)
            return b"value"

        with mock.patch.object(pod_file_cache, "_value_weight", side_effect=ValueError("bad estimate")):
            self.assertEqual(pod_file_cache.read(path, reader), b"value")
            self.assertEqual(pod_file_cache.read(path, reader), b"value")
        self.assertEqual(len(calls), 2)
        self.assertEqual(pod_file_cache._values_bytes, 0)

    def test_stable_value_hash_is_key_order_independent_and_nested_sensitive(self):
        first = pod_file_cache.stable_value_hash({"b": [1, {"y": 2, "x": 3}], "a": "text"})
        second = pod_file_cache.stable_value_hash({"a": "text", "b": [1, {"x": 3, "y": 2}]})
        changed = pod_file_cache.stable_value_hash({"a": "text", "b": [1, {"x": 4, "y": 2}]})
        self.assertEqual(first, second)
        self.assertNotEqual(changed, first)
        self.assertEqual(len(first), 64)


if __name__ == "__main__":
    unittest.main()
