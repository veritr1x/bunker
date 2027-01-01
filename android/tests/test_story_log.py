"""The story's dialogue as the game's process keeps it for the log in the game.

story_log_format.c makes a line of JSON of the game's text; story_log.c takes each line once from the game's text
players, here stand-ins in memory (fake_il2cpp.h). Needs a host C compiler (cc).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "native"
pytestmark = pytest.mark.skipif(not shutil.which("cc"), reason="needs cc")


def build(tmp_path, source, *modules):
    main, exe = tmp_path / "main.c", tmp_path / "story"
    main.write_text(source, encoding="utf-8")
    command = [
        "cc",
        "-std=gnu11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wno-unused-function",
        "-Wno-unused-variable",
        "-I",
        CPP / "ui",
        "-I",
        Path(__file__).parent,
    ]
    subprocess.run([*map(str, command), "-o", str(exe), str(main), *(str(CPP / m) for m in modules)], check=True)  # noqa: S603  # fixed test command
    return exe


def run(exe, *args):
    return subprocess.run([str(exe), *map(str, args)], check=True, capture_output=True, timeout=30).stdout  # noqa: S603  # fixed test command


def units(text):
    """The text as a C array of the UTF-16 units the game keeps."""
    data = text.encode("utf-16-le", "surrogatepass")
    return "{" + ",".join(str(int.from_bytes(data[i : i + 2], "little")) for i in range(0, len(data), 2)) + "}"


def formatted(tmp_path, text, who="", size="sizeof out"):
    source = (
        '#include <stdio.h>\n#ifdef _WIN32\n#include <fcntl.h>\n#include <io.h>\n#endif\n#include "story_log_format.h"\n'
        "int main(void) {\n#ifdef _WIN32\n_setmode(1, _O_BINARY);\n#endif\n"
        f"static const uint16_t text[] = {units(text)}, who[] = {units(who or ' ')};\n"
        "static StoryLine l; static char out[STORY_LOG_JSON]; l.t = 1796218061416LL;\n"
        "l.text_length = story_log_take(l.text, STORY_LOG_TEXT, text, sizeof text / 2);\n"
        f"l.who_length = {len(who)} ? story_log_take(l.who, STORY_LOG_NAME, who, sizeof who / 2) : 0;\n"
        f"int n = story_log_format(&l, out, {size});\n"
        'printf("%d %d\\n", n, story_log_worth(l.text, l.text_length)); if (n > 0) fwrite(out, 1, n, stdout); return 0; }\n'
    )
    head, _, line = run(build(tmp_path, source, "ui/story_log_format.c")).partition(b"\n")
    length, worth = map(int, head.split())
    return length, worth, line


@pytest.mark.parametrize(
    "text",
    [
        "To be honest, a great deal\nof The Cage is a mystery.",
        'She said "no" \\ and left\t—',
        "<i>…ほら、行くよ</i> été",
        "\x01\x7f 🙂 end",
    ],
)
def test_line_is_one_line_of_json_with_the_text_unchanged(tmp_path, text):
    length, worth, line = formatted(tmp_path, text, "Mama")
    assert worth == 1
    assert length == len(line)
    assert line.endswith(b"}\n")
    assert line.count(b"\n") == 1
    assert json.loads(line) == {"t": 1796218061416, "who": "Mama", "text": text}


def test_half_a_character_is_replaced_and_a_cut_never_makes_one(tmp_path):
    assert json.loads(formatted(tmp_path, "a\ud83d b\ude42")[2])["text"] == "a\ufffd b\ufffd"
    cut = json.loads(formatted(tmp_path, "x" * 2047 + "🙂")[2])["text"]
    assert cut == "x" * 2047


def test_longest_line_fits_and_a_small_buffer_is_refused(tmp_path):
    length, _, line = formatted(tmp_path, "\x01" * 3000, "\x01" * 90)
    assert length == len(line)
    assert json.loads(line) == {"t": 1796218061416, "who": "\x01" * 64, "text": "\x01" * 2048}
    assert formatted(tmp_path, "a line longer than the room there is", size="60")[0] == -1


@pytest.mark.parametrize(("text", "worth"), [("<TAP>", 0), (" \n\u3000", 0), ("<PAGE> <i></i>", 0), ("<3", 1), ("a < b", 1), ("…", 1)])
def test_only_markup_and_spaces_is_nothing_to_read(tmp_path, text, worth):
    assert formatted(tmp_path, text)[1] == worth


GAME = r"""
#include "fake_il2cpp.h"
#include "story_log.h"
enum { LIST = 88, NEXT = 100, SPEAKER = 40, INNER = 16, ACTOR = 32, TEXT = 16, LABEL = 24, M_TEXT = 48, VIEW_PLAYER = 32, VIEW_LABEL = 48 };
FakeField fields[] = {
    {"EventMessageTextPlayer", "_playingTextParameters", LIST}, {"EventMessageTextPlayer", "_nextTextParameterIndex", NEXT},
    {"EventMessageTextPlayer", "_eventMessageSpeaker", SPEAKER}, {"EventMessageTextParameter", "TextParameter", INNER},
    {"EventMessageTextParameter", "SpeakerActorId", ACTOR}, {"TextParameter", "Text", TEXT}, {"EventMessageSpeaker", "_speakerNameText", LABEL},
    {"TMP_Text", "m_text", M_TEXT}, {"TowerRadioMessageView", "_eventMessageTextPlayer", VIEW_PLAYER},
    {"TowerRadioMessageView", "_speakerNameText", VIEW_LABEL}, {"Object", "m_CachedPtr", 16}, {0}};
static void *views;
static int searches;
void static_value(const char *name, void *value) { (void)name; (void)value; }
void *invoked(const char *klass, const char *name, void *object, void **args, void **exception) {
    (void)klass; (void)object; (void)args; (void)exception;
    if (strcmp(name, "FindObjectsOfType")) abort();
    searches++;
    return views;
}
static void *make(void) { return calloc(1, 256); }
static void *string(const char *text) {
    uint8_t *s = calloc(1, 24 + 2 * strlen(text));
    AT(s, 16, int32_t) = (int)strlen(text);
    for (size_t i = 0; text[i]; i++) AT(s, 20 + 2 * i, uint16_t) = (uint8_t)text[i];
    return s;
}
static void *line(const char *text, int actor) {
    void *l = make(), *inner = make();
    AT(inner, TEXT, void *) = string(text);
    AT(l, INNER, void *) = inner;
    AT(l, ACTOR, int) = actor;
    return l;
}
static void *list(int count, void **lines) {
    void *l = make(), *items = make();
    memcpy((uint8_t *)items + 32, lines, sizeof *lines * count);
    AT(l, 16, void *) = items;
    AT(l, 24, int) = count;
    return l;
}
static void show(void *player, void *list, int next) { AT(player, LIST, void *) = list; AT(player, NEXT, int) = next; }
static void *label(const char *name) { void *l = make(); AT(l, M_TEXT, void *) = string(name); return l; }
// Frames of the game: its text players update, then the desktop frame ticks.
static void frames(int count, void *a, void *b) {
    while (count--) { story_log_text(a); if (b) story_log_text(b); story_log_tick(); }
}
int main(int argc, char **argv) {
    (void)argc;
    if (story_log_init(resolve, said, argv[1])) return 1;
    void *player = make(), *other = make();
    story_log_text(player);  // before the classes are found
    story_log_tick();
"""


def played(tmp_path, body, before=None):
    log = tmp_path / "dialogue.log"
    if before is not None:
        log.write_bytes(before)
    out = run(build(tmp_path, GAME + body + "\nreturn 0; }\n", "ui/story_log.c", "ui/story_log_format.c"), log)
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return [(line["who"], line["text"]) for line in lines], out


def test_each_radio_line_is_taken_once_with_the_name_on_its_box(tmp_path):
    """The Cage gives each line a new list of one, so the index stays 1."""
    said, out = played(
        tmp_path,
        """
    void *view = make(), *gone = make(), *all[] = {gone, view};
    AT(view, 16, void *) = view; AT(view, VIEW_PLAYER, void *) = player; AT(view, VIEW_LABEL, void *) = label("Mama");
    AT(gone, VIEW_PLAYER, void *) = player; AT(gone, VIEW_LABEL, void *) = label("nobody");  // Unity destroyed this one
    views = make(); AT(views, 24, size_t) = 2; memcpy((uint8_t *)views + 32, all, sizeof all);
    void *first = line("It is massive.", 0), *second = line("A mystery.", 0);
    show(player, list(1, &first), 1); frames(40, player, NULL);
    show(player, list(1, &second), 1); frames(40, player, NULL);
    printf("%d", searches);""",
    )
    assert said == [("Mama", "It is massive."), ("Mama", "A mystery.")]
    assert out == b"2"


def test_cutscene_names_its_speaker_and_narration_has_none(tmp_path):
    said, _ = played(
        tmp_path,
        """
    void *speaker = make(); AT(player, SPEAKER, void *) = speaker;
    AT(speaker, LABEL, void *) = label("");
    void *first = line("Look who's up.", 2), *second = line("The gate opened.", 0);
    show(player, list(1, &first), 1); frames(2, player, NULL);
    AT(speaker, LABEL, void *) = label("Mama");  // the label comes after the text
    frames(20, player, NULL);
    show(player, list(1, &second), 1); frames(20, player, NULL);  // the label still says Mama""",
    )
    assert said == [("Mama", "Look who's up."), ("", "The gate opened.")]


def test_lines_between_two_updates_and_two_players_at_once(tmp_path):
    said, _ = played(
        tmp_path,
        """
    void *many[] = {line("one", 0), line("two", 0), line("three", 0), line("<TAP>", 0), line("four", 0)}, *balloon = line("hey", 0);
    void *l = list(5, many);
    show(player, l, 1); frames(10, player, NULL);
    show(player, l, 3); show(other, list(1, &balloon), 1); frames(10, player, other);
    show(player, l, 5); frames(10, player, other);
    show(player, l, 0); frames(3, player, other);
    show(player, NULL, 1); frames(3, player, NULL);""",
    )
    assert said == [("", "one"), ("", "two"), ("", "three"), ("", "hey"), ("", "four")]


def test_more_lines_at_once_than_there_is_room_for_are_all_kept_in_order(tmp_path):
    said, _ = played(
        tmp_path,
        """
    void *many[12]; char name[12][4];
    for (int i = 0; i < 12; i++) { sprintf(name[i], "%d", i); many[i] = line(name[i], 0); }
    show(player, list(12, many), 12); frames(10, player, NULL);""",
    )
    assert [text for _, text in said] == [str(i) for i in range(12)]


def test_a_reused_address_with_another_text_is_a_new_line(tmp_path):
    said, _ = played(
        tmp_path,
        """
    void *l = line("first", 0); show(player, list(1, &l), 1); frames(10, player, NULL);
    AT(AT(l, INNER, void *), TEXT, void *) = string("again"); frames(10, player, NULL);""",
    )
    assert said == [("", "first"), ("", "again")]


def test_a_grown_file_keeps_its_newest_whole_lines(tmp_path):
    old = b"".join(json.dumps({"t": i, "who": "", "text": "x" * 80}).encode() + b"\n" for i in range(4000))
    played(tmp_path, "", before=old)
    kept = (tmp_path / "dialogue.log").read_bytes()
    assert 100_000 < len(kept) <= 128 * 1024
    assert old.endswith(kept)
    assert kept.startswith(b'{"t": ')
    small = b"".join(old.splitlines(keepends=True)[:100])
    played(tmp_path, "", before=small)
    assert (tmp_path / "dialogue.log").read_bytes() == small


RICH = r"""
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include "story_log_format.h"
int main(int argc, char **argv) {
    (void)argc;
#ifdef _WIN32
    _setmode(1, _O_BINARY);
#endif
    static char file[65536], out[65536];
    FILE *from = fopen(argv[1], "rb");
    size_t length = fread(file, 1, sizeof file, from);
    fclose(from);
    char *exact = malloc(length);  // a read past the end is one past the block's
    for (size_t i = 0; i < length; i++) exact[i] = file[i];
    printf("%d\n", story_log_rich(exact, length, atoi(argv[2]), out, (size_t)atoi(argv[3])));
    fputs(out, stdout);
    free(exact);
    return 0;
}
"""
GAP = "\n<size=55%> </size>\n"


def named(name, text):
    return f"<size=78%><color=#C7B684>{name}</color></size>\n{text}"


@pytest.fixture(scope="module")
def rich(tmp_path_factory):
    folder = tmp_path_factory.mktemp("rich")
    exe = build(folder, RICH, "ui/story_log_format.c")

    def read(data, most=100, size=65536):
        (folder / "log").write_bytes(data)
        count, _, text = run(exe, folder / "log", most, size).partition(b"\n")
        return int(count), text.decode("utf-8")

    return read


def logged(*lines):
    rows = [json.dumps({"t": 1796218061416, "who": who, "text": text}, ensure_ascii=False, separators=(",", ":")) for who, text in lines]
    return "".join(row + "\n" for row in rows).encode("utf-8")


def test_log_in_the_game_shows_speakers_and_the_newest_line_last(rich):
    count, text = rich(logged(("", "A man walks."), ("Mama", 'Hello. "You" \\ there?'), ("少女", "ここは…")))
    assert count == 3
    assert text == GAP.join(["A man walks.", named("Mama", 'Hello. "You" \\ there?'), named("少女", "ここは…")])


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Hmm. I suppose I should \ntell you about\nThe Cage.\nIt is old.", "Hmm. I suppose I should tell you about The Cage.\nIt is old."),
        ("One.<PAGE>Two.\\nThree.", "One.\nTwo.\nThree."),
        ("<i>Soft</i> <color=#fff>words</color>", "Soft words"),
        ("I <3 you", "I <noparse><</noparse>3 you"),
        ("\x01bell\x7f", "bell\x7f"),
        ("雨が\n降る", "雨が\n降る"),
        ("  \n \n end \n ", "end"),
    ],
)
def test_log_in_the_game_has_no_markup_and_breaks_lines_by_itself(rich, text, shown):
    assert rich(logged(("", text))) == (1, shown)


def test_log_in_the_game_takes_the_newest_lines_that_fit(rich):
    data = logged(*((("", f"Line {n}.")) for n in range(30)))
    assert rich(data, most=2) == (2, "Line 28." + GAP + "Line 29.")
    assert rich(data, size=70) == (3, GAP.join(f"Line {n}." for n in (27, 28, 29)))
    assert rich(data, size=5) == (0, "")
    assert rich(data, size=9) == (1, "Line 29.")


def test_log_in_the_game_leaves_out_what_is_no_whole_line(rich):
    data = logged(("Mama", "First."), ("", "Second."))
    for cut in range(len(data) + 1):  # the file's end is read from anywhere in a line, and may still be written
        count, text = rich(data[cut:]) if cut % 7 == 0 else (1, "Second.")
        assert text == {2: named("Mama", "First.") + GAP + "Second.", 1: "Second.", 0: ""}[count]
    assert rich(data + b'{"t":1,"who":"","text":"Thi')[0] == 2
    assert rich(b'nonsense\n{"t":1}\n{"t":1,"who":"a\n{"t":1,"who":"","text":"\\u00\n\n{"t":1,"who":"x","text":"<TAP>"}\n') == (0, "")
    assert rich(b"") == (0, "")


def test_log_in_the_game_reads_what_the_game_writes(rich, tmp_path):
    line = formatted(tmp_path, 'She said\n"no" \\ \x01and left\t—', "Mama")[2]
    assert rich(line) == (1, named("Mama", 'She said\n"no" \\ and left —'))
