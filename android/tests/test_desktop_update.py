"""A computer builds its game data again once after an update (desktop_runtime.update_game_data).

The phones' launchers do it before their server starts. A computer kept the data it had, so a Content patcher fix
reached only new installations.

Needs fastapi (the uv environment) and the prepared Tools sources (scripts/prepare.py).
"""

import android_patcher
import desktop_runtime
import pytest


@pytest.fixture
def calls(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(android_patcher, "update_for", lambda version: seen.append(version) or True)
    monkeypatch.setattr(android_patcher, "updated_file", lambda: tmp_path / "data.updated")
    monkeypatch.setattr(desktop_runtime, "_live", lambda: False)
    monkeypatch.setattr(desktop_runtime, "_result", lambda path, body=None: seen.append(path) or "")
    return seen


class TestVersion:
    def test_reads_the_file_beside_the_app_folder(self, tmp_path, monkeypatch):
        (tmp_path / "app").mkdir()
        (tmp_path / "VERSION").write_text("Bunker 2.14.0\nanyio-4.16.0\n", encoding="utf-8")
        monkeypatch.setattr(desktop_runtime, "__file__", str(tmp_path / "app" / "desktop_runtime.py"))
        assert desktop_runtime._version() == "2.14.0"

    def test_a_missing_or_empty_file_is_no_version(self, tmp_path, monkeypatch):
        (tmp_path / "app").mkdir()
        monkeypatch.setattr(desktop_runtime, "__file__", str(tmp_path / "app" / "desktop_runtime.py"))
        assert desktop_runtime._version() == ""
        (tmp_path / "VERSION").write_text("", encoding="utf-8")
        assert desktop_runtime._version() == ""


class TestUpdate:
    def test_the_data_is_built_again_for_this_version(self, calls):
        assert desktop_runtime.update_game_data("2.14.0")
        assert calls == ["2.14.0"]

    def test_a_running_server_stops_for_it_and_starts_again(self, calls, monkeypatch):
        monkeypatch.setattr(desktop_runtime, "_live", lambda: True)
        assert desktop_runtime.update_game_data("2.14.0")
        assert calls == ["/pause", "2.14.0", "/resume?title=1"]

    def test_a_server_that_does_not_stop_keeps_its_data(self, calls, monkeypatch, capsys):
        monkeypatch.setattr(desktop_runtime, "_live", lambda: True)
        monkeypatch.setattr(desktop_runtime, "_result", lambda path, body=None: "busy")
        assert not desktop_runtime.update_game_data("2.14.0")
        assert calls == []
        assert "Game data not updated: busy" in capsys.readouterr().err

    def test_a_version_already_done_leaves_the_server_alone(self, calls, tmp_path, monkeypatch):
        monkeypatch.setattr(desktop_runtime, "_live", lambda: True)
        (tmp_path / "data.updated").write_text("2.14.0")
        assert not desktop_runtime.update_game_data("2.14.0")
        assert calls == []

    def test_not_without_a_version(self, calls, monkeypatch):
        monkeypatch.setattr(desktop_runtime, "_version", lambda: "")
        assert not desktop_runtime.update_game_data()
        assert calls == []

    def test_a_failed_build_starts_the_server_again_and_leaves_pod_programs_to_open(self, calls, monkeypatch, capsys):
        def fail(version):
            raise ValueError("no original")

        monkeypatch.setattr(android_patcher, "update_for", fail)
        monkeypatch.setattr(desktop_runtime, "_live", lambda: True)
        assert not desktop_runtime.update_game_data("2.14.0")
        assert calls == ["/pause", "/resume?title=1"]
        assert "Game data not updated: no original" in capsys.readouterr().err

    def test_pod_programs_runs_it_as_it_starts(self):
        source = desktop_runtime.Path(desktop_runtime.__file__).read_text(encoding="utf-8")
        start = source.split("def start(", 1)[1]
        assert start.index("android_runtime.prepare_data()") < start.index("update_game_data()") < start.index("sock = _bind(")
