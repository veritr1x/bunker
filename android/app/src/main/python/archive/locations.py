"""Self-contained backgrounds with a tested floor, view direction and light preset.

The first section uses CharacterViewerFieldAssetId for translated titles.
Coordinates are in the exported GLB (Unity X mirrored), yaw in radians.
"""

# key: (English fallback, field title number, lighting, x, floor y, z, yaw)
LOCATIONS = {
    # Original Character Viewer
    "fd002008": ("Desolate Town", 1, "sun", -37.33, -0.25, 50.18, 1.323),
    "fd003001": ("Village Streets", 3, "sun", -0, -0.1, 0, 2.985),
    "fd003003": ("Zashiki", 4, "interior", -0.175, 0.02, 0.161, 0),
    "fd001001": ("Craggy Peak", 5, "snow", 15.81, 6.774, 39.35, 1.423),
    "fd007006": ("Mirror Swarm", 6, "dusk", -0.35, 0.08, 1.48, 3.109),
    "fd004001": ("Urban Metropolis", 7, "cool", -0, 0, 7.55, -3.141),
    "fd005002": ("Battlefield", 8, "dust", 1.41, 0.019, 6.61, 3.029),
    "fd005001": ("Army Camp (Day)", 9, "dust", -0, -0.479, -13.26, -2.906),
    "fd005005": ("Army Camp (Night)", 10, "night", 0.24, -0.481, -13.16, 0),
    "fd006002": ("Research Facility", 11, "cool", -3.83, -0.038, -3.33, -0.796),
    "fd007010": ("Stagnant City", 12, "mist", -0, -0, 0, -1.585),
    "fd021002": ("Mystic School", 13, "sun", -0, 0, 0, 0),
    "fd022001": ("Misty Forest", 14, "forest", 13.52, 0, 41.58, 1.641),
    "fd022002": ("Forest Ruins", 15, "forest", -0.18, 0, 38.67, -1.742),
    "fd030002": ("Palace at Night", 16, "night", -48.34, 0, 0, 1.613),
    "fd027002": ("Starry Village", 18, "night", -37.5, 0, -16.1, -2.473),
    "fd007008": ("Training Grounds", 21, "sun", 20, 0, -0.16, -1.579),
    "fd021001": ("Avowal Plaza", 22, "sun", -20.17, 0, 0.11, 1.276),
    "fd004003": ("Underground Passage", 23, "cool", 0, 0.01, 0, -0.004),
    "fd002004": ("Underground Storeroom", 24, "interior", -0.41, 0.018, 1.06, 3.103),
    "fd006001": ("Before the Lift", 25, "cool", -0, 0, 90.18, 0),
    "fd007003": ("Dismal Wasteland", 26, "dusk", 0.03, 0.051, -3.2, 0.155),
    "fd001002": ("Frozen Sanctuary", 0, "snow", 25.69, 6.793, 37.59, -2.219),
    "fd002002": ("Fortress Gate", 0, "dust", 2.7, -0.086, -0.04, 2.699),
    "fd002005": ("Ranch Outskirts", 0, "dust", -1.3, -0.369, -14.43, 0.001),
    "fd002006": ("Woodland Road", 0, "forest", 48.93, -0.15, -30.24, -2.739),
    "fd002007": ("Frontier Town", 0, "dust", -0, -0.341, 29.95, 0.947),
    "fd002607": ("Frontier Church", 0, "dusk", -0, -0.342, 13, -3.141),
    "fd003002": ("Manor Courtyard", 0, "sun", -10.7, 0, 15.03, 0.598),
    "fd004004": ("White Corridor", 0, "cool", -0, 0, -7.62, -2.182),
    "fd004005": ("Metropolis · Gardens", 0, "forest", -0.08, 0, 9.49, -2.009),
    "fd004006": ("Overgrown Passage", 0, "mist", -0.74, -0.007, -0.42, 2.793),
    "fd004007": ("Metropolis · Gate", 0, "mist", -0.08, 0, 9.49, 0.958),
    "fd004601": ("Metropolis · Ruins", 0, "dusk", -0.1, 0, 9.5, -0.349),
    "fd005004": ("Wartime Ruins", 0, "dusk", -0.53, 0.095, -18.21, 2.785),
    "fd007005": ("Crystal Wastes", 0, "moon", -6.89, -0.078, -10, -1.215),
    "fd007009": ("Market Square", 0, "sun", -8.62, -0.009, 1.39, -1.94),
    "fd011001": ("Ivy Viaduct", 0, "sun", 296.136, 252.24, 217.397, -2.182),
    "fd011002": ("Ivy Plaza", 0, "ivory", -0, -0, 0, 0),
    "fd011003": ("Stone Arch", 0, "ivory", -0, 0.196, 2.28, 2.793),
    "fd011004": ("High Pillars", 0, "mist", -0, 0, 0, -2.182),
    "fd011005": ("Sky Platform", 0, "cool", -0, 0, 0, -2.182),
    "fd011007": ("Pillar Steps", 0, "ivory", -0, 0, 5.18, 2.53),
    "fd011008": ("Inlaid Circle", 0, "ivory", -1.55, 179.258, -2.44, 2.574),
    "fd011009": ("Suspended Bridge", 0, "snow", 35.519, 155, -153.083, -0.785),
    "fd011010": ("Lower Stairs", 0, "dust", -0.23, 154.92, -271.1, 3.127),
    "fd011011": ("Walled Staircase", 0, "ivory", 17.73, 222.48, -562.84, 0.495),
    "fd011012": ("Upper Gallery", 0, "ivory", 0.26, 232.62, -589.57, -0.359),
    "fd011013": ("Vermilion Balcony", 0, "sun", -170.2, 10, -13.9, 2.007),
    "fd011014": ("Temple Walk", 0, "dusk", 71.95, 10, -28.57, -3.141),
    "fd011015": ("Vermilion Steps", 0, "dust", -81.28, 5.677, 96.56, 1.221),
    "fd011016": ("Temple Stairs", 0, "sun", 316.71, 1.391, 0, 1.571),
    "fd011017": ("Garden Terrace", 0, "forest", -21.63, 10.782, -149.15, -2.007),
    "fd011018": ("Green Arches", 0, "forest", 0.05, 8.3, -506.37, -3.141),
    "fd011019": ("Stone Ramparts", 0, "dust", -22.91, 22.5, 280.11, 0.093),
    "fd011020": ("Shattered Stair", 0, "dusk", 13.03, 6.79, 163.37, -2.007),
    "fd011021": ("Floating Blocks", 0, "sun", -41.53, 29.85, 137.63, -0.349),
    "fd011022": ("Spiral Columns", 0, "ivory", -3.99, 0.058, -1.34, -2.918),
    "fd011023": ("Sealed Circle", 0, "moon", -0.42, 179.248, -2.62, 2.705),
    "fd011025": ("Pillars in Sand", 0, "dust", 33, 0.171, 0, -1.92),
    "fd011026": ("Veiled Halls", 0, "mist", 152.68, 14.531, -0, -1.92),
    "fd012001": ("Scarlet Leaves", 0, "sun", -0, -0.085, 2.57, 3.124),
    "fd012002": ("Sandstone", 0, "dust", -0, -0.09, 2.57, 3.124),
    "fd012003": ("Frosted Stone", 0, "cool", -0, -0.09, 0, -3.141),
    "fd012004": ("Snowdrift", 0, "snow", -0, -0.09, 0, -3.141),
    "fd012005": ("Dark Slate", 0, "mist", -0, -0.09, 0, -3.141),
    "fd021003": ("Plaza Arcade", 0, "dust", -49.47, 0, -0.16, -0.559),
    "fd021602": ("School Library", 0, "interior", -0, 0, -19, -2.182),
    "fd022003": ("Forest Clearing", 0, "sun", 28.33, 0, 42.86, 1.031),
    "fd024001": ("Transit Concourse", 0, "cool", -0, 0, 85.18, 0.96),
    "fd025001": ("Transit Tunnel", 0, "cool", -0, 0, 85.18, -0.349),
    "fd025002": ("Elevated Walkway", 0, "dusk", -0, 0, 85.18, 0.96),
    "fd026002": ("Network Platforms", 0, "moon", 42.79, -7.14, 67.48, 0.785),
    "fd027001": ("Desert Village", 0, "dust", -29.2, 0, -34.34, -2.235),
    "fd027601": ("Village Market", 0, "sun", -37, 0, -16.5, 1.396),
    "fd028001": ("Stone Passage", 0, "ivory", 133.81, 265.761, 174.173, 1.571),
    "fd029003": ("Open Sea · Boat", 0, "sea", 22.82, 0.24, -4.56, -0.786),
    "fd030001": ("Sunlit Palace", 0, "sun", -13, 0, 0, 2.499),
    "fd032001": ("Pale City", 0, "mist", 51.22, 9.906, -47.24, 1.378),
    "fd032002": ("Uprooted Buildings", 0, "snow", 33.56, 9.906, -31.26, -0.747),
    "fd032003": ("White Tree", 0, "silver", 33.54, 9.906, -30.83, -3.104),
    "fd032004": ("Leaning Towers", 0, "ivory", 33.55, 10.346, -31.51, -3.047),
    "fd032005": ("Distant Mountains", 0, "mist", 31.54, 9.906, -29.83, -1.533),
    "fd900001": ("Celestial Platform", 0, "moon", -0, 0, 0, -0.785),
    "fd900004": ("Astral Dial", 0, "night", -0, 0, -10, -0.785),
    # Tower routes
    "tw001001": ("Causeway · 1-1", 0, "ivory", 69.833, 174.4, -531.167, 0.698),
    "tw001002": ("First Ascent · 1-2", 0, "ivory", 0, 0, 0, 3.054),
    "tw001003": ("Pillar Court · 1-3", 0, "ivory", 0, 0, 0, 1.396),
    "tw001004": ("Colonnade · 1-4", 0, "ivory", 0, 0, 0, 0),
    "tw001005": ("Passage · 1-5", 0, "ivory", 16.392, -62.477, -57.58, 3.054),
    "tw001006": ("Glass Walk · 1-6", 0, "ivory", -11.595, 27.298, -253.56, -0.698),
    "tw001007": ("Library · 1-7", 0, "ivory", -6.095, -15.027, -40.046, 1.396),
    "tw001008": ("Broken Stairs · 1-8", 0, "ivory", -12.304, -1.503, 4.343, 0.698),
    "tw001009": ("Fallen Towers · 1-9", 0, "ivory", 0, 0.05, 0, -1.571),
    "tw001010": ("Pale Arcade · 1-10", 0, "ivory", 705.983, -46.3, -241.238, -0.698),
    "tw001011": ("Sandstone Steps · 1-11", 0, "ivory", -429.3, 269.24, -632.952, -0.698),
    "tw001012": ("Sand Sea · 1-12", 0, "ivory", 218.783, -1, 102.025, -0.262),
    "tw002001": ("Sun Gate · 2-1", 0, "dust", 78, 70.05, -383.82, -0.262),
    "tw002002": ("Broken Bridge · 2-2", 0, "dust", 0, 0, 0, 0),
    "tw002003": ("Stone Arch · 2-3", 0, "dust", 72.021, 60, -379.646, 1.396),
    "tw002004": ("Desert Ruins · 2-4", 0, "dust", 0, 0, 0, 0.698),
    "tw002005": ("High Gallery · 2-5", 0, "dust", 72.021, 60, -379.646, 3.054),
    "tw002006": ("Aqueduct · 2-6", 0, "dust", -0, 0, 0, 0),
    "tw002007": ("Walled Court · 2-7", 0, "dust", -0, -0, 0, -1.571),
    "tw002008": ("Iron Gate · 2-8", 0, "dust", -414.333, 112.5, 340.333, 0),
    "tw003001": ("Waterway · 3-1", 0, "mist", 0, 0, 0, -0.262),
    "tw003002": ("Sky Walk · 3-2", 0, "mist", 56.024, 0, -54.49, -1.571),
    "tw003003": ("Steel Platform · 3-3", 0, "mist", -332.948, 137.321, -604.64, -0.698),
    "tw003004": ("Steel Bridge · 3-4", 0, "mist", -94.693, -34.434, 113.443, 1.396),
    "tw004001": ("Red Walk · 4-1", 0, "sun", 346.729, 555.8, -650.445, -1.571),
    "tw004002": ("Red Courtyard · 4-2", 0, "sun", -0, -4.486, -69.99, -0.698),
    "tw004003": ("Red Garden · 4-3", 0, "sun", 77.948, 114.1, -578.152, -1.571),
    "tw004004": ("Blue Passage · 4-4", 0, "snow", 0, 0.47, 0, 3.054),
    "tw004005": ("Blue Garden · 4-5", 0, "snow", -0, 0, 0, 0),
    "tw005001": ("Snowbound City · 5-1", 0, "snow", 0, -0.5, 0, 1.396),
    "tw801001": ("Moonlit Halls · 801-1", 0, "moon", 0, 0, 0, 0),
    "tw801002": ("Lunar Steps · 801-2", 0, "moon", 7.833, 0, -4.793, -0.262),
    "tw801003": ("Holding Cells · 801-3", 0, "moon", 0, 0, 0, 0),
    "tw801004": ("Moon Circle · 801-4", 0, "moon", 0, 0, 0, 3.054),
    "tw801005": ("Cathedral · 801-5", 0, "moon", 0, -0.09, 0, 0),
}


def stage_group(key):
    """The viewer group a stage key belongs to."""
    if key == "fd002003" or (key in LOCATIONS and LOCATIONS[key][1]):
        return "viewer"
    if key.startswith("tw"):
        return "tower"
    return "field" if key in LOCATIONS else "studio"


# The different skies among the sets. The sets on one line share a picture and its tint (compared by content).
SKIES = tuple(
    line.split()
    for line in """
bg002001 bg007001 bg007003 fd012001 tw801002 tw801003
bg007002 bg007004 bg007005 fd012002 fd012003 fd012004 fd012005
fd002003
fd011008 fd011022 fd011023 tw801004
fd028001 tw801001
fd021001 fd021002 fd022001 fd022002 bg005001 fd003002 fd021003 fd021602 fd026002 tw801005 fd026001
fd006002
fd001001 fd002002
fd001002
fd002004 fd007007
fd002008 fd002006 fd002007
fd007010 fd007009
fd002005
fd002607 fd011026 tw001011 tw001012
fd004601
fd011009 fd011010 fd011011 fd011012 tw001004
fd003001
fd003003
fd004001
fd004005 fd004007
fd005001
fd005002
fd005004 fd005003
fd025001 fd025002
fd005005
fd022003
fd007003
fd007004
fd007005
fd007006 fd007008 fd011002 fd011004 tw004001 tw004003
fd011001 tw004002 tw005001
fd011003 tw002005
fd011005 tw003003
fd011007 tw001003
fd011013 fd011014 fd011015 fd011016 tw001005
fd011017 fd011018 tw001006
fd011019 fd011020 fd011021 tw001008
fd011025 fd032001 fd032002 fd032003 fd032004 fd032005 tw001007 tw002007
fd024001
fd027001 fd027601
fd027002
fd029003
fd030001
fd030002
fd900001
fd900004
tw001009
tw001001 tw004004
tw002006 tw002008
tw004005
tw001002
tw001010
tw002001 tw002002 tw002003 tw002004
tw003001 tw003002
tw003004
""".strip().splitlines()
)


def skies(installed):
    """One installed set for each sky."""
    have = set(installed)
    return [found for line in SKIES if (found := next((key for key in line if key in have), None))]
