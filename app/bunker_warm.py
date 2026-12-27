"""Reads ahead what the first opening of a page would otherwise wait for.

The services answer as soon as they are served, and the game takes longer than that to start: in between, a
thread compiles the pages' templates and reads what the slowest first openings read (the language packs, the
tables of Content), so the Bunker menu's first pages come as fast as its later ones. Each step is one a page
would do itself, and a step that fails is left to that page.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

import bunker_language
import bunker_text

_more: list[Callable[[], object]] = []


def also(step: Callable[[], object]) -> None:
    """A host's own step (reincomp starts the Archive), run after Bunker's."""
    _more.append(step)


def _content():
    import android_content  # noqa: PLC0415 - reads the runtime's configured paths

    android_content.warm()


def _memory() -> tuple[int, int]:
    """Return the memory of this process now and at its most, in MB; zeros where the system does not say (off Linux)."""
    try:
        with Path("/proc/self/status").open(encoding="ascii") as status:
            kb = {line.split(":")[0]: int(line.split()[1]) for line in status if line.startswith(("VmRSS:", "VmHWM:"))}
    except (OSError, ValueError, IndexError):
        return 0, 0
    return kb.get("VmRSS", 0) // 1024, kb.get("VmHWM", 0) // 1024


def start(config) -> threading.Thread:
    """Start reading ahead for the services configured by config; returns the thread, which ends by itself."""
    steps = [
        ("templates", bunker_text.compile_templates),
        ("language packs", lambda: bunker_language.for_config(config).packs()),
        ("content", _content),
        *((getattr(step, "__name__", "more"), step) for step in _more),
    ]

    def run():
        log = logging.getLogger(__name__)
        for name, step in steps:
            began = time.perf_counter()
            try:
                step()
            except Exception:  # reading ahead never stops a service: the page reads it again
                log.warning("Reading ahead failed", exc_info=True)
            now, most = _memory()
            log.info("Read ahead %s in %d ms; memory %d MB, at most %d MB", name, (time.perf_counter() - began) * 1000, now, most)
            time.sleep(0.01)  # a page asked for meanwhile goes first

    thread = threading.Thread(target=run, name="bunker-warm", daemon=True)
    thread.start()
    return thread
