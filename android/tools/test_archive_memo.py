"""Tests for archive.memo's per-instance memoisation."""

import gc
import weakref

from archive.memo import memo


class Counter:
    def __init__(self):
        self.calls = 0

    @memo
    def value(self, key="x"):
        self.calls += 1
        return [key, self.calls]


class TestMemo:
    def test_remembers_per_instance_and_arguments(self):
        a, b = Counter(), Counter()
        assert a.value() is a.value()
        assert a.value("y") == ["y", 2]
        assert a.calls == 2
        assert b.value() == ["x", 1]

    def test_results_go_with_the_instance(self):
        c = Counter()
        result = c.value()
        gone = weakref.ref(c)
        del c
        gc.collect()
        assert gone() is None
        assert result == ["x", 1]
