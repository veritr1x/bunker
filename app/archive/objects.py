"""Validated object models. IDs can collide between the actor and scenery trees."""

from bunker_text import t

# URL key -> group, label. Keep the two sources separate all the way to the cache.
OBJECTS = {
    "prop-ef001001": ("Birds", "Black bird I"),
    "prop-ef001002": ("Birds", "Black bird II"),
    "prop-ef002001": ("Birds", "Round black bird"),
    "prop-oa001001": ("Scarecrows", "Scarecrow 01"),
    "prop-oa001002": ("Scarecrows", "Scarecrow 02"),
    "prop-oa001003": ("Scarecrows", "Scarecrow 03"),
    "prop-oa001004": ("Scarecrows", "Scarecrow 04"),
    "prop-oa001005": ("Scarecrows", "Scarecrow 05"),
    "prop-oa001006": ("Scarecrows", "Scarecrow 06"),
    "prop-oa001007": ("Scarecrows", "Scarecrow 07"),
    "prop-oa001008": ("Scarecrows", "Scarecrow 08"),
    "prop-oa001009": ("Scarecrows", "Scarecrow 09"),
    "prop-oa001010": ("Scarecrows", "Scarecrow 10"),
    "prop-oa001011": ("Scarecrows", "Scarecrow 11"),
    "prop-oa001012": ("Scarecrows", "Scarecrow 12"),
    "prop-oa001013": ("Scarecrows", "Scarecrow 13"),
    "prop-oa001014": ("Scarecrows", "Scarecrow 14"),
    "prop-oa001015": ("Scarecrows", "Scarecrow 15"),
    "prop-oa001016": ("Scarecrows", "Scarecrow 16"),
    "prop-oa001017": ("Scarecrows", "Scarecrow 17"),
    "prop-oa001018": ("Scarecrows", "Scarecrow 18"),
    "prop-oa001019": ("Scarecrows", "Shattered scarecrow"),
    "prop-oa001021": ("Devices", "Triple bell I"),
    "prop-oa001022": ("Devices", "Triple bell II"),
    "prop-oa001023": ("Devices", "Floating spindle"),
    "prop-oa001024": ("Devices", "Antenna"),
    "prop-oa001025": ("Figures", "Huddled figure"),
    "prop-oa006001": ("Gates", "Lattice gate"),
    "prop-oa007001": ("Gates", "Barred gate"),
    "prop-oa019001": ("Gates", "Oak door"),
    "prop-oa019002": ("Gates", "Gilded door"),
    "prop-oa019003": ("Gates", "Pale door"),
    "prop-oa020001": ("Coffins", "Black coffin"),
    "prop-oa020002": ("Coffins", "Amber coffin"),
    "prop-oa020003": ("Coffins", "Violet coffin"),
    "prop-oa051001": ("Gates", "Oak double door"),
    "prop-oa051002": ("Gates", "Gilded double door"),
    "prop-oa051003": ("Gates", "Pale double door"),
    "prop-oa062001": ("Phones", "Phone I"),
    "prop-oa062002": ("Phones", "Phone II"),
    "prop-oa062003": ("Phones", "Phone III"),
    "prop-oa062004": ("Phones", "Phone IV"),
    "prop-oa119001": ("Devices", "Winged antenna"),
    "scenery-gm018001": ("Architecture", "Arched wall"),
    "scenery-oa003001": ("Architecture", "Winding drum"),
    "scenery-oa004001": ("Architecture", "Stone lift"),
    "scenery-oa007001": ("Gates", "Iron gate"),
    "scenery-oa013001": ("Architecture", "Spiral staircase"),
    "scenery-oa014001": ("Architecture", "Lift doors"),
    "scenery-oa033001": ("Architecture", "Twin columns"),
    "scenery-oa035001": ("Architecture", "Fractured floor"),
    "scenery-oa045001": ("Gates", "Wooden arch"),
    "scenery-oa046001": ("Gates", "Iron grille"),
    "scenery-oa046002": ("Gates", "Broken grille"),
    "scenery-oa047001": ("Gates", "Black sun gate"),
    "scenery-oa048001": ("Gates", "White sun gate"),
    "scenery-oa049001": ("Gates", "Stone arch"),
    "scenery-oa050001": ("Architecture", "Lift shaft"),
    "scenery-oa059001": ("Architecture", "Broken walkway"),
    "scenery-oa067001": ("Devices", "Inverted pyramid"),
    "scenery-oa069001": ("Devices", "Winged effigy"),
    "scenery-oa071001": ("Devices", "Black blade"),
    "scenery-oa071002": ("Devices", "White blade"),
    "scenery-oa073001": ("Architecture", "Spire"),
    "scenery-oa074001": ("Architecture", "Suspended lift I"),
    "scenery-oa074002": ("Architecture", "Suspended lift II"),
    "scenery-oa075001": ("Architecture", "Metal ramp"),
    "scenery-oa076001": ("Architecture", "Timber fence"),
    "scenery-oa077001": ("Gates", "Vault entrance"),
    "scenery-oa078001": ("Architecture", "Stepping stones"),
    "scenery-oa079001": ("Gates", "Carved gate"),
    "scenery-oa080001": ("Gates", "Tall gate"),
    "scenery-oa082001": ("Architecture", "Pillar lift"),
    "scenery-oa085001": ("Devices", "Stone coffin"),
    "scenery-oa088001": ("Gates", "White doors"),
    "scenery-oa089001": ("Devices", "Triangular device"),
    "scenery-oa090001": ("Devices", "Control panel I"),
    "scenery-oa090002": ("Devices", "Control panel II"),
    "scenery-oa093001": ("Devices", "Floor switch"),
    "scenery-oa098001": ("Gates", "Panelled gate"),
    "scenery-oa099001": ("Gates", "Narrow gate"),
    "scenery-oa108001": ("Gates", "Sealed hatch"),
    "scenery-oa116001": ("Gates", "White arch"),
    "scenery-oa117001": ("Devices", "Terminal"),
    "scenery-oa902001": ("Gates", "Cage gate"),
    "scenery-to001001": ("Weapons", "Forked spear"),
    "scenery-to001002": ("Weapons", "Curved sword"),
    "scenery-to001003": ("Weapons", "Wooden baton"),
    "scenery-to001004": ("Weapons", "Long blade"),
    "scenery-to001005": ("Weapons", "Winged spear"),
    "scenery-to001006": ("Weapons", "Black gauntlets"),
    "scenery-to001007": ("Weapons", "Greatsword"),
    "scenery-to001008": ("Weapons", "Crystal staff"),
    "scenery-to001009": ("Weapons", "Rapier"),
    "scenery-to001010": ("Weapons", "Arm cannon"),
    "scenery-to001011": ("Weapons", "Iron lance"),
    "scenery-to001012": ("Weapons", "White gauntlets"),
    "scenery-to001013": ("Weapons", "Crooked staff"),
    "scenery-to001014": ("Weapons", "Gold gauntlets"),
    "scenery-to001015": ("Weapons", "Ring blade"),
    "scenery-to001016": ("Weapons", "Black cannon"),
    "scenery-to001017": ("Weapons", "Saber"),
    "scenery-to001018": ("Weapons", "Throwing spear"),
}


def object_tabs():
    """The object tab labels and their translation keys."""
    return (("props", t("archive.viewer.props")), ("scenery", t("archive.viewer.scenery")))


def object_tab(asset):
    """Whether an object asset belongs to the props or scenery tab."""
    return "props" if asset.startswith("prop-") else "scenery"


def object_rows(tab, available):
    """The available object rows for one tab."""
    keys = [key for key in OBJECTS if object_tab(key) == tab]
    present = available(keys)
    return [{"asset": key, "group": OBJECTS[key][0], "name": OBJECTS[key][1], "code": key.split("-")[1]} for key in keys if key in present]


def model_id(asset):
    """The object model name without Bunker's asset prefix."""
    return asset.split("-")[1] if asset in OBJECTS else asset


def actor_folder(actors, asset):
    """The asset folder holding an actor or scenery model."""
    if asset in OBJECTS:
        root = actors if asset.startswith("prop-") else actors.parent / "background" / "common"
        return root / model_id(asset)
    return actors / asset
