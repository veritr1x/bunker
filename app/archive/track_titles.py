"""The titles official soundtrack albums give the game's music.

The game numbers its music and names none of it. Its three soundtrack albums name 52 pieces, and the
music it borrows for crossover events and their battles is named on the albums of those games. Each
piece was matched to the game's tracks by sound: the album's recording against every track. A track
listed here is that recording, or a variation built from the same recording (other layers, another
cut). One album piece, Anei, is a second mix of track 2136 (Futō) and has no track of its own. Track
2147 plays four pieces one after another and is listed as their medley. Every other track keeps its
number: short cues and music no album names.
"""

from __future__ import annotations

import unicodedata

# (album, the game its music is from, that game in Japanese, its pieces); the game is "" for this game's own albums.
# The last two are no albums: "Ambience" holds background sound, "" what is titled here and on no album.
# A piece: (title, the English meaning of a romanised one, Japanese title, the game's tracks), in album order.
ALBUMS = (
    (
        "NieR Re[in]carnation Original Soundtrack",
        "",
        "",
        (
            ("Hajimari", "Beginning", "始マリ", "4050 6020 6040"),
            ("Inori", "Prayers", "祈リ", "4020 6024"),
            ("Toki no Shizuku", "Droplets of Time", "時ノ雫", "1030 1075 6023 6064 6094 6098"),
            ("Kaze no Koe", "Voice of the Wind", "風ノ声", "1010 1040 6052 6061 6063 6065 6097 6103"),
            (
                "Kaikyō",
                "Homesick",
                "懐郷",
                "1085 2010 2011 2012 2013 2014 2015 2016 2017 2018 2148 3087 3088 6010 6021 6076 6077 6079 6099 6115 6128",
            ),
            ("Tōriame", "Fleeting Shower", "通リ雨", "2020 6019 6117"),
            ("Kyōchō", "Ill Omen", "凶兆", "3001 3053 3089 3128 6006 6026 6101 6104"),
            ("Ikō", "Authority", "威光", "3002 3054 3056 3085 6007 6009 6022"),
            ("Shinpan", "Judgment", "審判", "3003 3055 3070 3084 3086 3098 3127 6005 6008"),
            ("Ruten", "Flux", "流転", "3008 3125 4030 4040 4041"),
            ("Hoshi no Mebuki", "Nature's Blessing", "星ノ芽吹キ", "1020 6025 6078 6111"),
            ("Sabigoe", "Dignified Voice", "寂声", "2030 2031 3129 6014 6114"),
            ("Toki no Kane", "Bell of Time", "時ノ鐘", "4060 6012 6120"),
            ("Shikku", "Dashing Forth", "疾駆", "3005 3126 6016 6070 6145"),
            ("Aun", "Breathe", "阿吽", "4010 6011 6100"),
            ("Omokage", "Vestige", "面影", "4090 6013 6039 6116"),
            ("Gōgan", "Arrogance", "傲岸", "3004"),
            ("Kyūsai", "Aid", "救済", "4080 6053"),
        ),
    ),
    (
        "NieR Re[in]carnation Original Soundtrack: The Sun and the Moon",
        "",
        "",
        (
            ("Kizuna", "Bonds", "姉弟", "4100"),
            ("Komorebi", "Dappled Sunlight", "木漏レ日", "1050 1051 6041 6062 6095"),
            ("Yoi no Tobari", "Evening's Pall", "宵ノ帳", "1060 1061 1062 1063 3094 6106 6107"),
            ("Madoromi", "Forty Winks", "微睡", "2040 6036"),
            ("Madan", "Magic Bullets", "魔弾", "3052 3057 3060 3067 3121 6049 6050 6137"),
            ("Jigi", "Children at Play", "児戯", "2080 6060"),
            ("Deinei", "Quagmire", "泥濘", "3059 3061 3062 3122 6072"),
            ("Normandy", "", "ノルマンディー", "2110 2111 2112 2113 2114 3071"),
            ("Mizukagami", "Water Mirror", "水鏡", "2050 2051 2052 6042 6051 6058 6059 6075 6105"),
            ("Sōheki", "Peerless Duo", "双璧", "3058 3063 3064 3065 3066 3068 3069 3072 3074 3075"),
            ("Unei no Tsubomi", "Overcast Bloom", "雲翳ノ蕾", "1070 1071 1072 1073 1074 6066 6074"),
            ("Hakuhyō no Tsuki", "Verglas Moon", "薄氷ノ月", "2070 6073 6124"),
            ("Sekiryō", "Desolation", "寂寥", "2060 2061 2062 3073 3104 3119 6037 6038"),
            ("Kagerō", "Heat Shimmer", "陽炎", "2100 6096"),
            ("Sajin", "Dust Cloud", "砂塵", "3076 3077 3078 3095 3120 3123"),
            ("Shūu", "Downpour", "驟雨", "2090 6112"),
            ("Kusabi", "Wedge", "楔", "2143 3079 3080 3081 3082 3083 6108"),
            ("Mama no Otsukai", "Mama's Errand", "ママノオツカイ", "5020 6113"),
        ),
    ),
    (
        "NieR Re[in]carnation Original Soundtrack: The People and the World",
        "",
        "",
        (
            ("Chigiri", "Promise", "契リ", "2146 4101 4102 4103 4104"),
            ("Kimyōna Michi", "Strange Path", "奇妙ナ路", "3097 3107 3110 3111"),
            ("Yugamu Kotowari", "Distorted Logic", "歪ム理", "1077 1078 1080 1084 6133"),
            ("Nayokaze", "Soft Wind", "柔風", "2115 2116 2117 2118 2144"),
            ("Shūshō", "Agitation", "周章", "3099 3100 3101 3103"),
            ("Kokkai", "Confession", "告解", "1099 1100 2119 2121 2122 2123 2124 2125 2145 6131 6132"),
            ("Kikkyō", "Surprise", "吃驚", "1098 3090 3092 3096 3114"),
            ("Tsuikai no Toki", "A Moment of Reflection", "追懐ノ時", "1086 1087 1089"),
            ("Kyōshū", "Homesick", "イニシエノウタ/郷愁", "2126"),
            ("Kasukana Hikari", "Faint Light", "偽書ト世界/幽カナ光", "1090 1092 1095"),
            ("Sokuin", "Sympathy", "惻隠", "3124 3130 3131 6134 6138"),
            ("Kanjaku", "Tranquillity", "穏ヤカナ眠リ/閑寂", "2130 2131 2132"),
            ("Futō", "Tenacity", "不撓", "2136 6125 6130"),
            ("Hengai", "Endless Beyond", "辺涯", "3115 3118"),
            ("Kuon", "Eternity", "祈リ/久遠", "2149"),
        ),
    ),
    (
        "NieR:Automata Original Soundtrack",
        "NieR:Automata",
        "NieR:Automata",
        (
            ("Grandma - Destruction", "", "オバアチャン/破壊", "3006"),
            ("Bipolar Nightmare", "", "双極ノ悪夢", "3007"),
            ("Possessed by Disease", "", "取リ憑イタ業病", "3009"),
            ("Birth of a Wish", "", "生マレ出ヅル意思", "3010"),
            ("Emil - Despair", "", "エミール/絶望", "3011"),
            ("The Sound of the End", "", "終ワリノ音", "3012 6003"),
            ("Dependent Weakling", "", "依存スル弱者", "3013"),
            ("A Beautiful Song", "", "美シキ歌", "3014"),
            ("Wretched Weaponry: Quiet", "", "愚カシイ兵器:丙", "6001"),
            ("Wretched Weaponry: Medium/Dynamic", "", "愚カシイ兵器:乙:甲", "6002"),
            ("Vague Hope - Cold Rain", "", "曖昧ナ希望/氷雨", "6004"),
        ),
    ),
    (
        "NieR Gestalt & Replicant Original Soundtrack",
        "NieR Replicant",
        "NieR Replicant",
        (
            ("Cold Steel Coffin", "", "心閉ザセシ鉄棺", "3015 6027"),
            ("Hills of Radiant Winds", "", "光ノ風吹ク丘", "3016"),
            ("Blu-Bird", "", "青イ鳥", "3017"),
            ("Temple of Drifting Sands", "", "流砂ノ神殿", "3018"),
            ("Gods Bound by Rules", "", "掟ニ囚ワレシ神", "3019"),
            ("Shadowlord's Castle", "", "魔王ノ城", "3020 3030"),
            ("Snow in Summer", "", "夏ノ雪", "3021"),
            ("Deep Crimson Foe", "", "深紅ノ敵", "3022"),
            ("The Ultimate Weapon", "", "最終兵器", "3023"),
            ("Emil (Karma)", "", "エミール/業苦", "3024"),
            ("The Wretched Automatons", "", "愚カシイ機械", "3025"),
            ("Dance of the Evanescent", "", "儚キ者達ノ舞踏", "3026"),
            ("Song of the Ancients (Fate)", "", "イニシエノウタ/運命", "3027"),
            ("The Incomplete Stone", "", "不完全ナ石", "3028"),
            ("The Dark Colossus Destroys All", "", "全テヲ破壊スル黒キ巨人", "3029"),
            ("Kainé (Salvation)", "", "カイネ/救済", "1076 6028"),
            ("This Dream", "", "此ノ夢", "6029"),
            ("Repose", "", "休息", "6030"),
        ),
    ),
    (
        "NieR Replicant ver.1.22474487139... Original Soundtrack",
        "NieR Replicant",
        "NieR Replicant",
        (
            ("Analogous Memories", "", "相似スル記憶", "2150"),
            ("Kaine / Escape (ver.1.22474487139...)", "", "カイネ/逃避 (ver.1.22474487139...)", "2151"),
        ),
    ),
    (
        "Drakengard 3 Original Soundtrack",
        "Drakengard 3",
        "ドラッグ オン ドラグーン3",
        (
            ("Voidscape", "", "忘彼", "6031"),
            ("Descendeus", "", "神降", "6032"),
            ("Blissade / Battleground", "", "踊祝/戦場", "3037 6033"),
            ("Iniquitus", "", "偏罪", "6034"),
            ("Nethernox", "", "底闇", "6035"),
            ("Corroscience / Battleground", "", "侵贖/戦場", "3033"),
            ("Prevolt / Battleground", "", "防来/戦場", "3041"),
            ("Exvulsion / Battleground", "", "出蠢/戦場", "3045"),
            ("Companthem / Battleground", "", "友歌/戦場", "3049"),
            ("Exvulsion / Phanuel", "", "出蠢/ファヌエル", "3032"),
            ("Prevolt / Armaros", "", "防来/アルマロス", "3034"),
            ("Corroscience / Almisael", "", "侵贖/アルミサエル", "3036"),
            ("Blissade / Egregori", "", "踊祝/エグリゴリ", "3038"),
            ("Companthem / Gabriel", "", "友歌/ガブリエル", "3040"),
            ("Blissade / Raphael", "", "踊祝/ラファエル", "3042"),
            ("Companthem / Abdiel", "", "友歌/アブディエル", "3044"),
            ("Prevolt / Zophiel", "", "防来/ゾフィエル", "3046"),
            ("Exvulsion / Galgaliel", "", "出蠢/ガルガリエル", "3048"),
            ("Corroscience / Ezrael", "", "侵贖/イズライール", "3050"),
            ("The Last Song", "", "最後の歌", "3051"),
        ),
    ),
    (
        "Persona 5 Original Soundtrack",
        "Persona 5",
        "ペルソナ5",
        (
            ("Last Surprise", "", "Last Surprise", "6067"),
            ("Life Will Change", "", "Life Will Change", "6068"),
            ("Regret", "", "Regret", "6069"),
        ),
    ),
    (
        "SINoALICE Original Soundtrack",
        "SINoALICE",
        "シノアリス",
        (
            ("Banquet of Massacre", "", "鏖殺ノ饗宴", "6080"),
            ("Curses and Enrichment", "", "呪縛ト蓄積", "6081"),
            ("Labyrinth of Idleness", "", "無為ナ迷路", "6082"),
            ("Last Days of Idleness", "", "無為ナ末路", "6083"),
            ("Battle Chorus", "", "決戦ノ斉歌", "6084"),
            ("Last Days of Delusion", "", "妄想の末路", "6085"),
        ),
    ),
    (
        "SINoALICE Original Soundtrack Vol.2",
        "SINoALICE",
        "シノアリス",
        (
            ("Survivor's Premonition", "", "残殺ノ予感", "6088"),
            ("Death's Feast", "", "滅殺ノ饗宴", "6089"),
            ("Raid and Rivalry", "", "共闘ト競争", "6090"),
            ("Labyrinth of Desire", "", "欲情乃迷路", "6091"),
            ("Labyrinth of Grace", "", "温情乃迷路", "6092"),
            ("Trampling's Feast", "", "轢殺ノ饗宴", "6086"),
            ("Strangling's Feast", "", "扼殺ノ饗宴", "6087"),
            ("Hope's End", "", "希望ノ末路", "6093"),
        ),
    ),
    (
        "SHADOWBRINGERS: FINAL FANTASY XIV Original Soundtrack",
        "Final Fantasy XIV",
        "ファイナルファンタジーXIV",
        (
            ("Invincible", "", "砕けぬ思い 〜ハーデス討滅戦〜", "6043"),
            ("Mortal Instants", "", "死の刻 〜終末幻想 アーモロート〜", "6044"),
            ("Tears in the Rain", "", "雨の中の涙", "6045"),
            ("Neath Dark Waters", "", "冥き水底 〜テンペスト:深部〜", "6046"),
        ),
    ),
    (
        "ENDWALKER: FINAL FANTASY XIV Original Soundtrack",
        "Final Fantasy XIV",
        "ファイナルファンタジーXIV",
        (
            ("What Comes of Despair", "", "絶望の果て", "6047"),
            ("Stars Long Dead", "", "古の星空 〜エルピス:夜〜", "6048"),
        ),
    ),
    # Not an album and not music: the background sound some scenes loop. Five were recognised as sound-effect
    # recordings (a fire, voices in a room, waves); the others are as noise-like when measured. The titles say what
    # is heard, where that is known.
    (
        "Ambience",
        "",
        "",
        (
            ("Ambience", "", "環境音", "1088 6071 6102 6109 6110 6136 6141 6142"),
            ("Ambience", "Campfire", "環境音 (焚き火)", "6118 6119"),
            ("Ambience", "Voices", "環境音 (話し声)", "6121"),
        ),
    ),
    # On no album: the game's own medley of four of its pieces, named after them in the order they play.
    (
        "",
        "",
        "",
        (
            (
                "Medley",
                "Kimyōna Michi / Yugamu Kotowari / Kokkai / Nayokaze",
                "メドレー (奇妙ナ路 / 歪ム理 / 告解 / 柔風)",
                "2147",
            ),
        ),
    ),
)
_BY_TRACK = {track: (*piece[:3], game, game_ja) for _, game, game_ja, pieces in ALBUMS for piece in pieces for track in piece[3].split()}


# The game's own picture for each borrowed album: the banner of the crossover event its music came with ("upper":
# upright, the event's name low on it) or the picture of that crossover's summons ("middle": words above and below).
_ART = {
    "NieR:Automata Original Soundtrack": ("upper", "ui/quest/{}/banner/event_banner_500"),
    "NieR Gestalt & Replicant Original Soundtrack": ("middle", "ui/gacha/{}/limited_08/appeal/0001"),
    "NieR Replicant ver.1.22474487139... Original Soundtrack": ("upper", "ui/quest/{}/banner/event_banner_561"),
    "Drakengard 3 Original Soundtrack": ("upper", "ui/quest/{}/banner/event_banner_506"),
    "Persona 5 Original Soundtrack": ("upper", "ui/quest/{}/banner/event_banner_536"),
    "SINoALICE Original Soundtrack": ("upper", "ui/quest/{}/banner/event_banner_317"),
    "SINoALICE Original Soundtrack Vol.2": ("upper", "ui/quest/{}/banner/event_banner_324"),
    "SHADOWBRINGERS: FINAL FANTASY XIV Original Soundtrack": ("upper", "ui/quest/{}/banner/event_banner_526"),
    "ENDWALKER: FINAL FANTASY XIV Original Soundtrack": ("middle", "ui/gacha/{}/limited_159/appeal/0001"),
}
# The cover of each album's disc, a picture among this section's own files: the game has none of them.
_COVER = {
    "NieR Re[in]carnation Original Soundtrack": "reincarnation",
    "NieR Re[in]carnation Original Soundtrack: The Sun and the Moon": "reincarnation-sun-and-moon",
    "NieR Re[in]carnation Original Soundtrack: The People and the World": "reincarnation-people-and-world",
    "NieR:Automata Original Soundtrack": "automata",
    "NieR Gestalt & Replicant Original Soundtrack": "gestalt-replicant",
    "NieR Replicant ver.1.22474487139... Original Soundtrack": "replicant-ver-1-22",
    "Drakengard 3 Original Soundtrack": "drakengard-3",
    "Persona 5 Original Soundtrack": "persona-5",
    "SINoALICE Original Soundtrack": "sinoalice",
    "SINoALICE Original Soundtrack Vol.2": "sinoalice-vol-2",
    "SHADOWBRINGERS: FINAL FANTASY XIV Original Soundtrack": "ffxiv-shadowbringers",
    "ENDWALKER: FINAL FANTASY XIV Original Soundtrack": "ffxiv-endwalker",
}
_ALBUM = {track: album for album, _, _, pieces in ALBUMS for piece in pieces for track in piece[3].split()}
_ORDER = {track: place for place, track in enumerate(_ALBUM)}


def albums() -> tuple[tuple[str, str], ...]:
    """The albums and the game each one's music is from ("" for this game's own), in the order of the table."""
    return tuple((album, game) for album, game, _, _ in ALBUMS if album)


def art(album: str) -> tuple[str, tuple[str, ...]]:
    """The part of an album's crossover picture to show, and the game files that may hold it: one for each language."""
    part, path = _ART.get(album, ("", ""))
    return part, tuple(path.format(language) + ".assetbundle" for language in ("en", "ja", "ko")) if path else ()


def cover(album: str) -> str:
    """Where an album's cover is among this section's own files, or "" for what is no album."""
    name = _COVER.get(album)
    return f"albums/{name}.jpg" if name else ""


def album(track: str) -> str:
    """The album that names a track, or "" for a track on none."""
    return _ALBUM.get(track, "")


def order(track: str) -> int:
    """Where a track comes in album order: album after album, piece after piece; a track on none comes last."""
    return _ORDER.get(track, len(_ORDER))


def title(track: str, language: str = "en") -> str:
    """A track's title in a language (a BCP 47 tag), or "" for one no album names."""
    if track not in _BY_TRACK:
        return ""
    name, meaning, japanese, _, _ = _BY_TRACK[track]
    if language.partition("-")[0] == "ja":
        return japanese
    return f"{name} ({meaning})" if meaning else name


def source(track: str, language: str = "en") -> str:
    """The game a track's music is from, or "" for this game's own music and for a track no album names."""
    if track not in _BY_TRACK:
        return ""
    return _BY_TRACK[track][4 if language.partition("-")[0] == "ja" else 3]


def names(track: str) -> tuple[str, ...]:
    """Every way a track's title is written, to find it by: also without the long-vowel marks, and by its game."""
    if track not in _BY_TRACK:
        return ()
    name, meaning, japanese, game, game_ja = _BY_TRACK[track]
    written = (name, meaning)
    plain = tuple("".join(c for c in unicodedata.normalize("NFD", v) if not unicodedata.combining(c)) for v in written)
    return tuple(dict.fromkeys(v for v in (name, plain[0], meaning, plain[1], japanese, game, game_ja) if v))
