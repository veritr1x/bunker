"""Split downloads of the game on the command line (game_apk.py). web/test_build_site.py checks the page with the same files."""

import sys
import zlib

import build
import game_apk
import pytest
from game_apk_testlib import ARM64, BASE, BEFORE, CHOSEN, COMPLETE, LIBRARIES, MISSING, OTHER

ONE_PART = "This is only one part of the game."


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A checkout that knows the made-up game, as the Japanese one."""
    monkeypatch.setattr(game_apk, "REGIONS", {"global": (1, 1), "jp": (zlib.crc32(BEFORE[1][1]), zlib.crc32(LIBRARIES[0][1]))})
    for name in ("chosen", "work", "web/originals"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "web/originals/jp.bin").write_bytes(MISSING)
    return tmp_path


def choose(folder, files):
    """The first of the files is passed to a build, the others are beside it."""
    for number, data in enumerate(files):
        (folder / f"chosen/{number}.apk").write_bytes(data)
    return folder / "chosen/0.apk"


class TestCompleteApk:
    def result(self, folder, files):
        chosen = choose(folder, files)
        try:
            apk = game_apk.complete_apk(chosen, folder / "work", {"jp": MISSING}.get)
        except ValueError as error:
            return str(error)
        finally:
            assert len(list((folder / "chosen").iterdir())) == len(files)
            assert {path.name for path in (folder / "work").iterdir()} <= {"game.apk"}
        assert (apk == chosen) == (apk.read_bytes() == files[0])  # Rebuilt only if it has to be.
        return apk.read_bytes()

    # The size of one part is wrong in that .apkm, but the part itself is whole.
    @pytest.mark.parametrize("name", [*list(CHOSEN)[:7], "an .apkm with a part of the wrong size"])
    def test_gives_the_original_byte_for_byte(self, folder, name):
        assert self.result(folder, CHOSEN[name]) == COMPLETE

    @pytest.mark.parametrize("beside", [[OTHER, b"PK", ARM64], [COMPLETE]], ids=["other files", "the complete APK"])
    def test_finds_the_other_part_beside_it(self, folder, beside):
        assert self.result(folder, [BASE, *beside]) == COMPLETE

    @pytest.mark.parametrize(
        ("name", "message"),
        [
            ("only the arm64 part", ONE_PART),
            ("only the base part", ONE_PART),
            ("an .apkm without the arm64 part", ONE_PART),
            ("parts of two versions", ONE_PART),
            ("a part cut short", "0.apk is damaged."),
            ("an .apkm cut short", "0.apk is damaged."),
        ],
    )
    def test_says_what_to_choose_instead(self, folder, name, message):
        assert self.result(folder, CHOSEN[name]).startswith(message)

    @pytest.mark.parametrize("chosen", [OTHER, *CHOSEN["another APK"], *CHOSEN["another file"]], ids=["a part", "an APK", "a file"])
    def test_leaves_other_games_to_the_check_of_the_build(self, folder, chosen):
        assert self.result(folder, [chosen, BASE, ARM64]) == chosen


class TestBuild:
    """scripts/build.py works with the complete APK."""

    @pytest.fixture
    def start(self, folder, monkeypatch):
        """Start it with the chosen file. Returns the game it builds with."""
        seen = []
        monkeypatch.setattr(build, "ROOT", folder)
        monkeypatch.setattr(build, "build", lambda _parser, args: seen.append(args.apk.read_bytes()))
        monkeypatch.setattr(sys, "path", sys.path[:])

        def run(files):
            monkeypatch.setattr(sys, "argv", ["build.py", "--apk", str(choose(folder, files)), "--master", "master.bin.e"])
            try:
                build.main()
            finally:
                assert list((folder / ".build").iterdir()) == []
            return seen.pop()

        return run

    @pytest.mark.parametrize("files", [[BASE, ARM64], CHOSEN["an .apkm"], [COMPLETE]], ids=["a part", "an .apkm", "the complete APK"])
    def test_takes_every_kind(self, start, files):
        assert start(files) == COMPLETE

    def test_stops_at_one_part(self, start, capsys):
        with pytest.raises(SystemExit):
            start([ARM64])
        assert ONE_PART in capsys.readouterr().err
