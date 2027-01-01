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


def formatted(tmp_path, text, who="", size="sizeof out", voice=""):
    source = (
        '#include <stdio.h>\n#ifdef _WIN32\n#include <fcntl.h>\n#include <io.h>\n#endif\n#include "story_log_format.h"\n'
        "int main(void) {\n#ifdef _WIN32\n_setmode(1, _O_BINARY);\n#endif\n"
        f"static const uint16_t text[] = {units(text)}, who[] = {units(who or ' ')};\n"
        "static StoryLine l; static char out[STORY_LOG_JSON]; l.t = 1796218061416LL;\n"
        "l.text_length = story_log_take(l.text, STORY_LOG_TEXT, text, sizeof text / 2);\n"
        f"l.who_length = {len(who)} ? story_log_take(l.who, STORY_LOG_NAME, who, sizeof who / 2) : 0;\n"
        f"static const uint16_t voice[] = {units(voice or ' ')};\n"
        f"if (story_log_take_voice(l.voice, voice, {len(voice)}) != !!l.voice[0]) return 1;\n"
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


VOICE = "voice)en)main)season01)mid_a000_0040)mid_a000_0040_00100_01060_1"


def test_line_has_the_path_of_its_voice(tmp_path):
    length, _, line = formatted(tmp_path, "Hello.", "Mama", voice=VOICE)
    assert length == len(line)
    assert json.loads(line) == {"t": 1796218061416, "who": "Mama", "text": "Hello.", "voice": VOICE}
    longest = formatted(tmp_path, "\x01" * 3000, "\x01" * 90, voice="v" * 127)[2]
    assert json.loads(longest)["voice"] == "v" * 127


@pytest.mark.parametrize("voice", ["v" * 128, 'voice)"', "voice\\n", "voice)<b>", "voix é", "a b", ""])
def test_what_is_no_path_of_a_voice_is_left_out(tmp_path, voice):
    assert json.loads(formatted(tmp_path, "Hello.", voice=voice)[2]) == {"t": 1796218061416, "who": "", "text": "Hello."}


@pytest.mark.parametrize(("text", "worth"), [("<TAP>", 0), (" \n\u3000", 0), ("<PAGE> <i></i>", 0), ("<3", 1), ("a < b", 1), ("…", 1)])
def test_only_markup_and_spaces_is_nothing_to_read(tmp_path, text, worth):
    assert formatted(tmp_path, text)[1] == worth


GAME = r"""
#define FAKE_CLASS_OF
#include "fake_il2cpp.h"
#include "story_log.h"
enum { CLIP = 32, VALUES = 48, IDS = 56, MAP = 16, ENTRIES = 24, COUNT = 32 };
enum { LIST = 88, NEXT = 100, SPEAKER = 40, INNER = 16, ACTOR = 32, TEXT = 16, LABEL = 24, M_TEXT = 48, VIEW_PLAYER = 32, VIEW_LABEL = 48 };
FakeField fields[] = {
    {"EventMessageTextPlayer", "_playingTextParameters", LIST}, {"EventMessageTextPlayer", "_nextTextParameterIndex", NEXT},
    {"EventMessageTextPlayer", "_eventMessageSpeaker", SPEAKER}, {"EventMessageTextParameter", "TextParameter", INNER},
    {"EventMessageTextParameter", "SpeakerActorId", ACTOR}, {"TextParameter", "Text", TEXT}, {"EventMessageSpeaker", "_speakerNameText", LABEL},
    {"TMP_Text", "m_text", M_TEXT}, {"TowerRadioMessageView", "_eventMessageTextPlayer", VIEW_PLAYER},
    {"TowerRadioMessageView", "_speakerNameText", VIEW_LABEL}, {"Object", "m_CachedPtr", 16},
    {"TextParameter", "<VoiceClip>k__BackingField", CLIP}, {"FactoryAudioClip", "_instance", 0}, {"FactoryAudioClip", "_values", VALUES},
    {"FactoryAudioClip", "_ids", IDS}, {"Container", "_map", MAP}, {"Dictionary", "entries", ENTRIES}, {"Dictionary", "count", COUNT}, {0}};
static void *views, *sounds;  // FactoryAudioClip, once the game has made it
static int searches;
void static_value(const char *name, void *value) { if (strcmp(name, "_instance")) abort(); *(void **)value = sounds; }
void *class_of(void *object) {
    if (object == sounds) return (void *)"FactoryAudioClip";
    return object == AT(sounds, VALUES, void *) || object == AT(sounds, IDS, void *) ? (void *)"Container" : (void *)"Dictionary";
}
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
// The game's loaded sounds: a key for each clip, and for each key its path. The first entry of both is a free one.
static void *container(void) {
    void *c = make(), *map = make(), *entries = calloc(1, 32 + 24 * 8);
    AT(c, MAP, void *) = map;
    AT(map, ENTRIES, void *) = entries;
    AT(entries, 24, size_t) = 8;
    AT(entries, 32, int) = -1;
    AT(map, COUNT, int) = 1;
    return c;
}
static void add(void *container, const char *key, void *value) {
    void *map = AT(container, MAP, void *);
    uint8_t *entry = (uint8_t *)AT(map, ENTRIES, void *) + 32 + 24 * AT(map, COUNT, int)++;
    AT(entry, 8, void *) = string(key);
    AT(entry, 16, void *) = value;
}
static void load_sounds(void) { sounds = make(); AT(sounds, VALUES, void *) = container(); AT(sounds, IDS, void *) = container(); }
static void *spoken(const char *text, const char *key, const char *path) {
    void *l = line(text, 0), *clip = make();
    AT(AT(l, INNER, void *), CLIP, void *) = clip;
    if (key) add(AT(sounds, VALUES, void *), key, clip);
    if (path) add(AT(sounds, IDS, void *), key, string(path));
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


def played(tmp_path, body, before=None, game=GAME):
    log = tmp_path / "dialogue.log"
    if before is not None:
        log.write_bytes(before)
    out = run(build(tmp_path, game + body + "\nreturn 0; }\n", "ui/story_log.c", "ui/story_log_format.c"), log)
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


SPOKEN = """
    load_sounds(); story_log_tick();
    void *many[] = {spoken("one", "mid_1", "voice)en)one"), line("two", 0), spoken("three", "mid_3", "voice)en)three"), spoken("four", NULL, NULL),
        spoken("five", "mid_5", NULL)};
    show(player, list(5, many), 5); frames(10, player, NULL);
    fputs("done", stdout);"""


def voices(tmp_path):
    return [json.loads(line).get("voice") for line in (tmp_path / "dialogue.log").read_text(encoding="utf-8").splitlines()]


def test_spoken_line_keeps_the_path_its_voice_was_loaded_by(tmp_path):
    said, out = played(tmp_path, SPOKEN)
    assert (out, [text for _, text in said]) == (b"done", ["one", "two", "three", "four", "five"])
    assert voices(tmp_path) == ["voice)en)one", None, "voice)en)three", None, None]


@pytest.mark.parametrize("field", ["<VoiceClip>k__BackingField", "_instance", "_ids", "_map", "entries"])
def test_lines_come_without_voices_when_the_game_keeps_them_otherwise(tmp_path, field):
    _, out = played(tmp_path, SPOKEN, game=GAME.replace(f'"{field}", ', '"renamed", '))
    assert (out, voices(tmp_path)) == (b"done", [None] * 5)


RICH = r"""
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include "story_log_format.h"
int main(int argc, char **argv) {
#ifdef _WIN32
    _setmode(1, _O_BINARY);
#endif
    static char file[65536], out[65536];
    FILE *from = fopen(argv[1], "rb");
    size_t length = fread(file, 1, sizeof file, from);
    fclose(from);
    char *exact = malloc(length);  // a read past the end is one past the block's
    for (size_t i = 0; i < length; i++) exact[i] = file[i];
    static StoryVoices voices = {.count = 9};
    int marks = argc > 4;
    printf("%d\n", story_log_rich(exact, length, atoi(argv[2]), out, (size_t)atoi(argv[3]), marks ? &voices : NULL));
    for (int i = 0; marks && i < voices.count; i++) printf("%s\n", voices.path[i]);
    if (marks) printf("-\n");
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

    def read(data, most=100, size=65536, voices=False):
        (folder / "log").write_bytes(data)
        count, _, text = run(exe, folder / "log", most, size, *(["voices"] if voices else [])).partition(b"\n")
        if voices:
            paths, _, text = text.partition(b"-\n")
            return int(count), paths.decode().split(), text.decode("utf-8")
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


def spoken(*lines):
    rows = [{"t": 1, "who": who, "text": text} | ({"voice": voice} if voice else {}) for who, text, voice in lines]
    return "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows).encode("utf-8")


def test_log_in_the_game_links_the_lines_with_a_voice(rich):
    data = spoken(("Mama", "One.", "v)1"), ("", "Two.", ""), ("", "<TAP>", "v)x"), ("", "Three.", "v)3"))
    linked = ['<link="v">' + named("Mama", "One.") + "</link>", "Two.", '<link="v">Three.</link>']
    assert rich(data, voices=True) == (3, ["v)1", "v)3"], GAP.join(linked))
    assert rich(data) == (3, GAP.join([named("Mama", "One."), "Two.", "Three."]))
    # Fewer lines: only their voices.
    assert rich(data, most=2, voices=True) == (1, ["v)3"], linked[2])
    assert rich(data, size=60, voices=True) == (2, ["v)3"], GAP.join(linked[1:]))
    assert rich(data, size=5, voices=True) == (0, [], "")


@pytest.mark.parametrize(
    "rest", ['","voice":""}', '","voice":"v)1}', '","voice":"v 1"}', '","voice":"' + "v" * 128 + '"}', '","voice":"v)1', '","other":1}']
)
def test_log_in_the_game_takes_no_broken_voice(rich, rest):
    assert rich(b'{"t":1,"who":"","text":"One.' + rest.encode() + b"\n", voices=True) == (1, [], "One.")


def test_log_in_the_game_has_room_for_a_voice_on_every_line(rich):
    count, paths, _ = rich(spoken(*((("", f"{n}", f"v){n}")) for n in range(200))), most=120, voices=True)
    assert (count, paths) == (120, [f"v){n}" for n in range(80, 200)])
    count, paths, text = rich(spoken(*((("", f"{n}", f"v){n}")) for n in range(200))), most=150, voices=True)
    assert (count, len(paths), text.count("<link"), paths[0]) == (150, 120, 120, "v)50")
