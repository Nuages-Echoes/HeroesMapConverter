"""
MP2 File Parser for original Heroes of Might and Magic II maps.

This module reads original .mp2/.mx2 map files from Heroes of Might and Magic II
(The Succession Wars / The Price of Loyalty) and extracts information into a
structured dictionary format.

The MP2 format uses LITTLE-ENDIAN for multi-byte integers and is NOT compressed.
Reference: fheroes2 engine source code (src/fheroes2/maps/mp2.h, world_loadmap.cpp).

File layout:
  - Offset 0:      4 bytes magic (0x5C000000 read as big-endian)
  - Offset 420:    4 bytes width (LE32)  - one of 36/72/108/144
  - Offset 424:    4 bytes height (LE32) - must equal width
  - Offset 428:    tiles (width * height * 20 bytes each)
  - After tiles:   4 bytes addon count (LE32), then addons (15 bytes each)
  - After addons:  72 * 3 bytes castle positions (cx, cy, id)
  - Then:          144 * 3 bytes capture object positions (cx, cy, id)
  - Then:          1 byte obelisk count
  - Then:          variable-length data blocks (castles, heroes, events, etc.)
  - Last 4 bytes:  unique ID (LE32)
"""

import struct
from collections import OrderedDict
from io import BytesIO

# Format constants
MP2_MAGIC = 0x5C000000
MP2OFFSETDATA = 428
SIZEOFMP2TILE = 20
SIZEOFMP2ADDON = 15
SIZEOFMP2CASTLE = 0x46   # 70
SIZEOFMP2HEROES = 0x4C   # 76
SIZEOFMP2SIGN = 0x0A     # 10 (minimum, text follows)
SIZEOFMP2RUMOR = 0x09    # 9 (minimum, text follows)
SIZEOFMP2EVENT = 0x32    # 50 (minimum, text follows)
SIZEOFMP2RIDDLE = 0x8A   # 138 (minimum, text follows)

MP2_CASTLE_COUNT = 72
MP2_CAPTURE_OBJECT_COUNT = 144

# Map sizes
MAP_SIZES = {36: "Small", 72: "Medium", 108: "Large", 144: "XLarge"}
MAP_SIZE_VALUES = {v: k for k, v in MAP_SIZES.items()}

# Difficulty codes from the map info block (LE16 at offset 4)
MP2_DIFFICULTY_MAP = {0: "Easy", 1: "Normal", 2: "Hard", 3: "Expert"}

# Map info block string fields (fheroes2 Maps::FileInfo::readMP2Map)
MP2_INFO_NAME_OFFSET = 58
MP2_INFO_NAME_LENGTH = 16
MP2_INFO_DESC_OFFSET = 118
MP2_INFO_DESC_LENGTH = 200

# Player colors (MP2 order)
PLAYER_COLOR_NAMES = ["Blue", "Green", "Red", "Yellow", "Orange", "Purple"]

# Race codes from castle position IDs
RACE_MAP = {
    0x00: "Knight", 0x80: "Knight",
    0x01: "Barbarian", 0x81: "Barbarian",
    0x02: "Sorceress", 0x82: "Sorceress",
    0x03: "Warlock", 0x83: "Warlock",
    0x04: "Wizard", 0x84: "Wizard",
    0x05: "Necromancer", 0x85: "Necromancer",
    0x06: "Random", 0x86: "Random",
}

# Capture object position IDs
CAPTURE_OBJECT_MAP = {
    0x00: "Sawmill",
    0x01: "AlchemistLab",
    0x02: "Mines",  # ore
    0x03: "Mines",  # sulfur
    0x04: "Mines",  # crystal
    0x05: "Mines",  # gems
    0x06: "Mines",  # gold
    0x64: "Lighthouse",
    0x65: "DragonCity",
    0x67: "AbandonedMine",
}

# MP2 object types (from mp2.h enum)
MP2_OBJECT_TYPES = {
    0x00: "OBJ_ZERO",
    0x01: "OBJN_ALCHEMYLAB",
    0x02: "OBJ_UNKNW_02",
    0x03: "OBJ_UNKNW_03",
    0x04: "OBJN_SKELETON",
    0x05: "OBJN_DAEMONCAVE",
    0x06: "OBJ_UNKNW_06",
    0x07: "OBJN_FAERIERING",
    0x08: "OBJ_UNKNW_08",
    0x09: "OBJ_UNKNW_09",
    0x0A: "OBJN_GAZEBO",
    0x0B: "OBJ_UNKNW_0B",
    0x0C: "OBJN_GRAVEYARD",
    0x0D: "OBJN_ARCHERHOUSE",
    0x0E: "OBJ_UNKNW_0E",
    0x0F: "OBJN_DWARFCOTT",
    0x10: "OBJN_PEASANTHUT",
    0x11: "OBJ_UNKNW_11",
    0x12: "OBJ_UNKNW_12",
    0x13: "OBJ_UNKNW_13",
    0x14: "OBJN_DRAGONCITY",
    0x15: "OBJN_LIGHTHOUSE",
    0x16: "OBJN_WATERWHEEL",
    0x17: "OBJN_MINES",
    0x18: "OBJ_UNKNW_18",
    0x19: "OBJN_OBELISK",
    0x1A: "OBJN_OASIS",
    0x1B: "OBJ_UNKNW_1B",
    0x1C: "OBJ_COAST",
    0x1D: "OBJN_SAWMILL",
    0x1E: "OBJN_ORACLE",
    0x1F: "OBJ_UNKNW_1F",
    0x20: "OBJN_SHIPWRECK",
    0x21: "OBJ_UNKNW_21",
    0x22: "OBJN_DESERTTENT",
    0x23: "OBJN_CASTLE",
    0x24: "OBJN_STONELIGHTS",
    0x25: "OBJN_WAGONCAMP",
    0x26: "OBJ_UNKNW_26",
    0x27: "OBJ_UNKNW_27",
    0x28: "OBJN_WINDMILL",
    0x29: "OBJ_UNKNW_29",
    0x2A: "OBJ_UNKNW_2A",
    0x2B: "OBJ_UNKNW_2B",
    0x2C: "OBJ_UNKNW_2C",
    0x2D: "OBJ_UNKNW_2D",
    0x2E: "OBJ_UNKNW_2E",
    0x2F: "OBJ_UNKNW_2F",
    0x30: "OBJN_RNDTOWN",
    0x31: "OBJN_RNDCASTLE",
    0x32: "OBJ_UNKNW_32",
    0x33: "OBJ_UNKNW_33",
    0x34: "OBJ_UNKNW_34",
    0x35: "OBJ_UNKNW_35",
    0x36: "OBJ_UNKNW_36",
    0x37: "OBJ_UNKNW_37",
    0x38: "OBJ_SHRUB2",
    0x39: "OBJ_NOTHINGSPECIAL",
    0x3A: "OBJN_WATCHTOWER",
    0x3B: "OBJN_TREEHOUSE",
    0x3C: "OBJN_TREECITY",
    0x3D: "OBJN_RUINS",
    0x3E: "OBJN_FORT",
    0x3F: "OBJN_TRADINGPOST",
    0x40: "OBJN_ABANDONEDMINE",
    0x41: "OBJ_UNKNW_41",
    0x42: "OBJ_UNKNW_42",
    0x43: "OBJ_UNKNW_43",
    0x44: "OBJN_TREEKNOWLEDGE",
    0x45: "OBJN_DOCTORHUT",
    0x46: "OBJN_TEMPLE",
    0x47: "OBJN_HILLFORT",
    0x48: "OBJN_HALFLINGHOLE",
    0x49: "OBJN_MERCENARYCAMP",
    0x4A: "OBJ_UNKNW_4A",
    0x4B: "OBJ_UNKNW_4B",
    0x4C: "OBJN_PYRAMID",
    0x4D: "OBJN_CITYDEAD",
    0x4E: "OBJN_EXCAVATION",
    0x4F: "OBJN_SPHINX",
    0x50: "OBJ_UNKNW_50",
    0x51: "OBJ_TARPIT",
    0x52: "OBJN_ARTESIANSPRING",
    0x53: "OBJN_TROLLBRIDGE",
    0x54: "OBJN_WATERINGHOLE",
    0x55: "OBJN_WITCHSHUT",
    0x56: "OBJN_XANADU",
    0x57: "OBJN_CAVE",
    0x58: "OBJ_UNKNW_58",
    0x59: "OBJN_MAGELLANMAPS",
    0x5A: "OBJ_UNKNW_5A",
    0x5B: "OBJN_DERELICTSHIP",
    0x5C: "OBJ_UNKNW_5C",
    0x5D: "OBJ_UNKNW_5D",
    0x5E: "OBJN_MAGICWELL",
    0x5F: "OBJ_UNKNW_5F",
    0x60: "OBJN_OBSERVATIONTOWER",
    0x61: "OBJN_FREEMANFOUNDRY",
    0x62: "OBJ_UNKNW_62",
    0x63: "OBJ_TREES",
    0x64: "OBJ_MOUNTS",
    0x65: "OBJ_VOLCANO",
    0x66: "OBJ_FLOWERS",
    0x67: "OBJ_STONES",
    0x68: "OBJ_WATERLAKE",
    0x69: "OBJ_MANDRAKE",
    0x6A: "OBJ_DEADTREE",
    0x6B: "OBJ_STUMP",
    0x6C: "OBJ_CRATER",
    0x6D: "OBJ_CACTUS",
    0x6E: "OBJ_MOUND",
    0x6F: "OBJ_DUNE",
    0x70: "OBJ_LAVAPOOL",
    0x71: "OBJ_SHRUB",
    0x72: "OBJN_ARENA",
    0x73: "OBJN_BARROWMOUNDS",
    0x74: "OBJN_MERMAID",
    0x75: "OBJN_SIRENS",
    0x76: "OBJN_HUTMAGI",
    0x77: "OBJN_EYEMAGI",
    0x78: "OBJN_TRAVELLERTENT",
    0x79: "OBJ_UNKNW_79",
    0x7A: "OBJ_UNKNW_7A",
    0x7B: "OBJN_JAIL",
    0x7C: "OBJN_FIREALTAR",
    0x7D: "OBJN_AIRALTAR",
    0x7E: "OBJN_EARTHALTAR",
    0x7F: "OBJN_WATERALTAR",
    0x80: "OBJ_WATERCHEST",
    0x81: "OBJ_ALCHEMYLAB",
    0x82: "OBJ_SIGN",
    0x83: "OBJ_BUOY",
    0x84: "OBJ_SKELETON",
    0x85: "OBJ_DAEMONCAVE",
    0x86: "OBJ_TREASURECHEST",
    0x87: "OBJ_FAERIERING",
    0x88: "OBJ_CAMPFIRE",
    0x89: "OBJ_FOUNTAIN",
    0x8A: "OBJ_GAZEBO",
    0x8B: "OBJ_ANCIENTLAMP",
    0x8C: "OBJ_GRAVEYARD",
    0x8D: "OBJ_ARCHERHOUSE",
    0x8E: "OBJ_GOBLINHUT",
    0x8F: "OBJ_DWARFCOTT",
    0x90: "OBJ_PEASANTHUT",
    0x91: "OBJ_UNKNW_91",
    0x92: "OBJ_UNKNW_92",
    0x93: "OBJ_EVENT",
    0x94: "OBJ_DRAGONCITY",
    0x95: "OBJ_LIGHTHOUSE",
    0x96: "OBJ_WATERWHEEL",
    0x97: "OBJ_MINES",
    0x98: "OBJ_MONSTER",
    0x99: "OBJ_OBELISK",
    0x9A: "OBJ_OASIS",
    0x9B: "OBJ_RESOURCE",
    0x9C: "OBJ_UNKNW_9C",
    0x9D: "OBJ_SAWMILL",
    0x9E: "OBJ_ORACLE",
    0x9F: "OBJ_SHRINE1",
    0xA0: "OBJ_SHIPWRECK",
    0xA1: "OBJ_UNKNW_A1",
    0xA2: "OBJ_DESERTTENT",
    0xA3: "OBJ_CASTLE",
    0xA4: "OBJ_STONELIGHTS",
    0xA5: "OBJ_WAGONCAMP",
    0xA6: "OBJ_UNKNW_A6",
    0xA7: "OBJ_WHIRLPOOL",
    0xA8: "OBJ_WINDMILL",
    0xA9: "OBJ_ARTIFACT",
    0xAA: "OBJ_UNKNW_AA",
    0xAB: "OBJ_BOAT",
    0xAC: "OBJ_RNDULTIMATEARTIFACT",
    0xAD: "OBJ_RNDARTIFACT",
    0xAE: "OBJ_RNDRESOURCE",
    0xAF: "OBJ_RNDMONSTER",
    0xB0: "OBJ_RNDTOWN",
    0xB1: "OBJ_RNDCASTLE",
    0xB2: "OBJ_UNKNW_B2",
    0xB3: "OBJ_RNDMONSTER1",
    0xB4: "OBJ_RNDMONSTER2",
    0xB5: "OBJ_RNDMONSTER3",
    0xB6: "OBJ_RNDMONSTER4",
    0xB7: "OBJ_HEROES",
    0xB8: "OBJ_UNKNW_B8",
    0xB9: "OBJ_UNKNW_B9",
    0xBA: "OBJ_WATCHTOWER",
    0xBB: "OBJ_TREEHOUSE",
    0xBC: "OBJ_TREECITY",
    0xBD: "OBJ_RUINS",
    0xBE: "OBJ_FORT",
    0xBF: "OBJ_TRADINGPOST",
    0xC0: "OBJ_ABANDONEDMINE",
    0xC1: "OBJ_THATCHEDHUT",
    0xC2: "OBJ_STANDINGSTONES",
    0xC3: "OBJ_IDOL",
    0xC4: "OBJ_TREEKNOWLEDGE",
    0xC5: "OBJ_DOCTORHUT",
    0xC6: "OBJ_TEMPLE",
    0xC7: "OBJ_HILLFORT",
    0xC8: "OBJ_HALFLINGHOLE",
    0xC9: "OBJ_MERCENARYCAMP",
    0xCA: "OBJ_SHRINE2",
    0xCB: "OBJ_SHRINE3",
    0xCC: "OBJ_PYRAMID",
    0xCD: "OBJ_CITYDEAD",
    0xCE: "OBJ_EXCAVATION",
    0xCF: "OBJ_SPHINX",
    0xD0: "OBJ_WAGON",
    0xD1: "OBJ_UNKNW_D1",
    0xD2: "OBJ_ARTESIANSPRING",
    0xD3: "OBJ_TROLLBRIDGE",
    0xD4: "OBJ_WATERINGHOLE",
    0xD5: "OBJ_WITCHSHUT",
    0xD6: "OBJ_XANADU",
    0xD7: "OBJ_CAVE",
    0xD8: "OBJ_LEANTO",
    0xD9: "OBJ_MAGELLANMAPS",
    0xDA: "OBJ_FLOTSAM",
    0xDB: "OBJ_DERELICTSHIP",
    0xDC: "OBJ_SHIPWRECKSURVIROR",
    0xDD: "OBJ_BOTTLE",
    0xDE: "OBJ_MAGICWELL",
    0xDF: "OBJ_MAGICGARDEN",
    0xE0: "OBJ_OBSERVATIONTOWER",
    0xE1: "OBJ_FREEMANFOUNDRY",
    0xE2: "OBJ_UNKNW_E2",
    0xE3: "OBJ_UNKNW_E3",
    0xE4: "OBJ_UNKNW_E4",
    0xE5: "OBJ_UNKNW_E5",
    0xE6: "OBJ_UNKNW_E6",
    0xE7: "OBJ_UNKNW_E7",
    0xE8: "OBJ_UNKNW_E8",
    0xE9: "OBJ_REEFS",
    0xEA: "OBJN_ALCHEMYTOWER",
    0xEB: "OBJN_STABLES",
    0xEC: "OBJ_MERMAID",
    0xED: "OBJ_SIRENS",
    0xEE: "OBJ_HUTMAGI",
    0xEF: "OBJ_EYEMAGI",
    0xF0: "OBJ_ALCHEMYTOWER",
    0xF1: "OBJ_STABLES",
    0xF2: "OBJ_ARENA",
    0xF3: "OBJ_BARROWMOUNDS",
    0xF4: "OBJ_RNDARTIFACT1",
    0xF5: "OBJ_RNDARTIFACT2",
    0xF6: "OBJ_RNDARTIFACT3",
    0xF7: "OBJ_BARRIER",
    0xF8: "OBJ_TRAVELLERTENT",
    0xF9: "OBJ_UNKNW_F9",
    0xFA: "OBJ_UNKNW_FA",
    0xFB: "OBJ_JAIL",
    0xFC: "OBJ_FIREALTAR",
    0xFD: "OBJ_AIRALTAR",
    0xFE: "OBJ_EARTHALTAR",
    0xFF: "OBJ_WATERALTAR",
}

# Object types that have associated data blocks
OBJECTS_WITH_DATA_BLOCKS = {
    0x23: "castle",       # OBJN_CASTLE
    0x30: "random_town",  # OBJN_RNDTOWN
    0x31: "random_castle", # OBJN_RNDCASTLE
    0x82: "sign",         # OBJ_SIGN
    0x93: "event",        # OBJ_EVENT
    0xB7: "heroes",       # OBJ_HEROES
    0xCF: "sphinx",       # OBJ_SPHINX
    0xDD: "bottle",       # OBJ_BOTTLE
    0xFB: "jail",         # OBJ_JAIL
    0xA3: "castle",       # OBJ_CASTLE (action)
    0xB0: "random_town",  # OBJ_RNDTOWN (action)
    0xB1: "random_castle", # OBJ_RNDCASTLE (action)
}

# Resource names in MP2 order
RESOURCE_NAMES = ["wood", "mercury", "ore", "sulfur", "crystal", "gems", "gold"]


def read_u8(buffer):
    data = buffer.read(1)
    if len(data) < 1:
        raise ValueError("Unexpected end of file")
    return data[0]


def read_u16(buffer):
    data = buffer.read(2)
    if len(data) < 2:
        raise ValueError("Unexpected end of file")
    return struct.unpack("<H", data)[0]


def read_u32(buffer):
    data = buffer.read(4)
    if len(data) < 4:
        raise ValueError("Unexpected end of file")
    return struct.unpack("<I", data)[0]


def read_i16(buffer):
    data = buffer.read(2)
    if len(data) < 2:
        raise ValueError("Unexpected end of file")
    return struct.unpack("<h", data)[0]


def read_i32(buffer):
    data = buffer.read(4)
    if len(data) < 4:
        raise ValueError("Unexpected end of file")
    return struct.unpack("<i", data)[0]


def read_be32(buffer):
    data = buffer.read(4)
    if len(data) < 4:
        raise ValueError("Unexpected end of file")
    return struct.unpack(">I", data)[0]


def read_bytes(buffer, count):
    data = buffer.read(count)
    if len(data) < count:
        raise ValueError("Unexpected end of file")
    return data


def read_cstring(buffer, max_length=None):
    """Read a null-terminated string from the buffer."""
    chars = []
    while True:
        if max_length is not None and len(chars) >= max_length:
            break
        b = buffer.read(1)
        if not b or b == b"\x00":
            break
        chars.append(b)
    raw = b"".join(chars)
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def read_fixed_string(buffer, length):
    """Read a fixed-length null-padded string."""
    raw = read_bytes(buffer, length)
    cleaned = raw.rstrip(b"\x00")
    try:
        return cleaned.decode("cp1252")
    except UnicodeDecodeError:
        return cleaned.decode("latin-1", errors="replace")


def object_type_name(obj_type):
    return MP2_OBJECT_TYPES.get(obj_type, "OBJ_UNKNOWN_{:02X}".format(obj_type))


def parse_mp2_tile(buffer):
    """Parse a single 20-byte MP2 tile structure."""
    tile = OrderedDict()
    tile["terrainImageIndex"] = read_u16(buffer)
    tile["objectName1"] = read_u8(buffer)
    tile["bottomIcnImageIndex"] = read_u8(buffer)
    tile["quantity1"] = read_u8(buffer)
    tile["quantity2"] = read_u8(buffer)
    tile["objectName2"] = read_u8(buffer)
    tile["topIcnImageIndex"] = read_u8(buffer)
    tile["terrainFlags"] = read_u8(buffer)
    tile["mapObjectType"] = read_u8(buffer)
    tile["mapObjectTypeName"] = object_type_name(tile["mapObjectType"])
    tile["nextAddonIndex"] = read_u16(buffer)
    tile["level1ObjectUID"] = read_u32(buffer)
    tile["level2ObjectUID"] = read_u32(buffer)
    return tile


def parse_mp2_addon(buffer):
    """Parse a single 15-byte MP2 addon structure."""
    addon = OrderedDict()
    addon["nextAddonIndex"] = read_u16(buffer)
    addon["objectNameN1"] = read_u8(buffer)
    addon["bottomIcnImageIndex"] = read_u8(buffer)
    addon["quantityN"] = read_u8(buffer)
    addon["objectNameN2"] = read_u8(buffer)
    addon["topIcnImageIndex"] = read_u8(buffer)
    addon["level1ObjectUID"] = read_u32(buffer)
    addon["level2ObjectUID"] = read_u32(buffer)
    return addon


def parse_mp2_castle_data(data):
    """Parse a 70-byte MP2 castle data block."""
    buffer = BytesIO(data)
    castle = OrderedDict()
    castle["color"] = read_u8(buffer)
    castle["colorName"] = PLAYER_COLOR_NAMES[castle["color"]] if castle["color"] < len(PLAYER_COLOR_NAMES) else "Unknown"
    castle["customBuilding"] = read_u8(buffer) != 0
    castle["buildings"] = read_u16(buffer)
    castle["dwellings"] = read_u16(buffer)
    castle["magicTower"] = read_u8(buffer)
    castle["customTroops"] = read_u8(buffer) != 0
    castle["monsterTypes"] = [read_u8(buffer) for _ in range(5)]
    castle["monsterCounts"] = [read_u16(buffer) for _ in range(5)]
    castle["captain"] = read_u8(buffer) != 0
    castle["customCastleName"] = read_u8(buffer) != 0
    castle["castleName"] = read_fixed_string(buffer, 13)
    castle["type"] = read_u8(buffer)
    castle["race"] = RACE_MAP.get(castle["type"], "Unknown")
    castle["isCastle"] = read_u8(buffer) != 0
    castle["allowCastle"] = read_u8(buffer)
    castle["unknown"] = read_bytes(buffer, 29).hex()
    return castle


def parse_mp2_hero_data(data):
    """Parse a 76-byte MP2 hero data block."""
    buffer = BytesIO(data)
    hero = OrderedDict()
    hero["unknown"] = read_u8(buffer)
    hero["customTroops"] = read_u8(buffer) != 0
    hero["monsterTypes"] = [read_u8(buffer) for _ in range(5)]
    hero["monsterCounts"] = [read_u16(buffer) for _ in range(5)]
    hero["customPortrait"] = read_u8(buffer)
    hero["portrait"] = read_u8(buffer)
    hero["artifact1"] = read_u8(buffer)
    hero["artifact2"] = read_u8(buffer)
    hero["artifact3"] = read_u8(buffer)
    hero["unknown2"] = read_u8(buffer)
    hero["experience"] = read_u32(buffer)
    hero["customSkill"] = read_u8(buffer) != 0
    hero["skills"] = [read_u8(buffer) for _ in range(8)]
    hero["skillLevels"] = [read_u8(buffer) for _ in range(8)]
    hero["unknown3"] = read_u8(buffer)
    hero["customName"] = read_u8(buffer) != 0
    hero["name"] = read_fixed_string(buffer, 13)
    hero["patrol"] = read_u8(buffer) != 0
    hero["patrolRadius"] = read_u8(buffer)
    hero["unknown4"] = read_bytes(buffer, 15).hex()
    return hero


def parse_mp2_sign_data(data):
    """Parse an MP2 sign/bottle data block (minimum 10 bytes + text)."""
    buffer = BytesIO(data)
    sign = OrderedDict()
    sign["id"] = read_u8(buffer)
    sign["zero"] = read_bytes(buffer, 8).hex()
    sign["message"] = read_cstring(buffer)
    return sign


def parse_mp2_event_data(data):
    """Parse an MP2 adventure map event data block (minimum 50 bytes + text)."""
    buffer = BytesIO(data)
    event = OrderedDict()
    event["id"] = read_u8(buffer)
    event["resources"] = OrderedDict()
    for name in RESOURCE_NAMES:
        event["resources"][name] = read_u32(buffer)
    event["artifact"] = read_u16(buffer)
    event["allowComputer"] = read_u8(buffer) != 0
    event["cancelAfterFirstVisit"] = read_u8(buffer) != 0
    event["zero"] = read_bytes(buffer, 10).hex()
    event["blue"] = read_u8(buffer) != 0
    event["green"] = read_u8(buffer) != 0
    event["red"] = read_u8(buffer) != 0
    event["yellow"] = read_u8(buffer) != 0
    event["orange"] = read_u8(buffer) != 0
    event["purple"] = read_u8(buffer) != 0
    event["message"] = read_cstring(buffer)
    return event


def parse_mp2_daily_event_data(data):
    """Parse an MP2 daily event data block."""
    buffer = BytesIO(data)
    event = OrderedDict()
    event["id"] = read_u8(buffer)
    event["resources"] = OrderedDict()
    for name in RESOURCE_NAMES:
        event["resources"][name] = read_u32(buffer)
    event["artifact"] = read_u16(buffer)
    event["allowComputer"] = read_u16(buffer)
    event["firstOccurrenceDay"] = read_u16(buffer)
    event["repeatPeriodDays"] = read_u16(buffer)
    event["zero"] = read_bytes(buffer, 6).hex()
    event["blue"] = read_u8(buffer) != 0
    event["green"] = read_u8(buffer) != 0
    event["red"] = read_u8(buffer) != 0
    event["yellow"] = read_u8(buffer) != 0
    event["orange"] = read_u8(buffer) != 0
    event["purple"] = read_u8(buffer) != 0
    event["message"] = read_cstring(buffer)
    return event


def parse_mp2_rumor_data(data):
    """Parse an MP2 rumor data block (minimum 9 bytes + text)."""
    buffer = BytesIO(data)
    rumor = OrderedDict()
    rumor["id"] = read_u8(buffer)
    rumor["zero"] = read_bytes(buffer, 7).hex()
    rumor["text"] = read_cstring(buffer)
    return rumor


def parse_mp2_sphinx_data(data):
    """Parse an MP2 sphinx/riddle data block (minimum 138 bytes + text)."""
    buffer = BytesIO(data)
    sphinx = OrderedDict()
    sphinx["id"] = read_u8(buffer)
    sphinx["resources"] = OrderedDict()
    for name in RESOURCE_NAMES:
        sphinx["resources"][name] = read_u32(buffer)
    sphinx["artifact"] = read_u16(buffer)
    sphinx["answerCount"] = read_u8(buffer)
    sphinx["answers"] = []
    for _ in range(8):
        sphinx["answers"].append(read_fixed_string(buffer, 13))
    # Trim to actual count
    sphinx["answers"] = sphinx["answers"][:sphinx["answerCount"]]
    sphinx["riddle"] = read_cstring(buffer)
    return sphinx


def parse_mp2_info_block(buffer):
    """Parse the 416-byte map info block (file offset 4..420).

    Offsets per fheroes2 Maps::FileInfo::readMP2Map (maps_fileinfo.cpp):
    difficulty LE16 @4, victory/loss conditions @29-47 (victory type,
    applies-to-AI flag, allow-normal-victory flag, LE16 param, loss type,
    LE16 param, start-with-hero flag, 6 race bytes, two more LE16 params),
    name @58 (16 bytes), description @118 (200 bytes). Strings are
    null-terminated within their fixed field (StreamFile::getString stops
    at the first null byte, so read_cstring matches it).
    """
    info = OrderedDict()
    buffer.seek(4)
    difficulty = read_u16(buffer)
    info["difficulty"] = MP2_DIFFICULTY_MAP.get(difficulty, "Normal")
    info["difficultyRaw"] = difficulty
    buffer.seek(29)
    info["victoryConditionType"] = read_u8(buffer)
    info["victoryConditionAppliesToAI"] = read_u8(buffer) != 0
    info["allowNormalVictory"] = read_u8(buffer) != 0
    victory_param0 = read_u16(buffer)
    info["lossConditionType"] = read_u8(buffer)
    loss_param0 = read_u16(buffer)
    info["startWithHeroInFirstCastle"] = read_u8(buffer) == 0
    info["racesRaw"] = [read_u8(buffer) for _ in range(6)]
    victory_param1 = read_u16(buffer)
    loss_param1 = read_u16(buffer)
    info["victoryConditionParams"] = [victory_param0, victory_param1]
    info["lossConditionParams"] = [loss_param0, loss_param1]
    buffer.seek(MP2_INFO_NAME_OFFSET)
    info["name"] = read_cstring(buffer, MP2_INFO_NAME_LENGTH)
    buffer.seek(MP2_INFO_DESC_OFFSET)
    info["description"] = read_cstring(buffer, MP2_INFO_DESC_LENGTH)
    return info


def parse_mp2(file_path):
    """
    Parse an original Heroes II MP2 map file.

    Args:
        file_path: Path to the .mp2/.mx2 file

    Returns:
        OrderedDict: A structured dictionary containing map information.
    """
    with open(file_path, "rb") as f:
        all_data = f.read()

    if len(all_data) < MP2OFFSETDATA:
        raise ValueError("File too small to be a valid MP2 map")

    buffer = BytesIO(all_data)

    # Check magic (read as big-endian)
    magic = read_be32(buffer)
    if magic != MP2_MAGIC:
        raise ValueError("Not an MP2 map file: invalid magic 0x{:08X}".format(magic))

    data = OrderedDict()
    data["format"] = "mp2"

    # Map info block: name, description, difficulty, victory/loss conditions
    data.update(parse_mp2_info_block(buffer))

    # Read unique ID from end of file
    buffer.seek(len(all_data) - 4)
    data["uniqueId"] = read_u32(buffer)

    # Read width and height
    buffer.seek(MP2OFFSETDATA - 8)
    width = read_u32(buffer)
    height = read_u32(buffer)

    if width not in MAP_SIZES or height != width:
        raise ValueError("Invalid map size: {}x{}".format(width, height))

    data["width"] = width
    data["height"] = height
    data["mapSize"] = MAP_SIZES[width]

    # Read tiles
    buffer.seek(MP2OFFSETDATA)
    tile_count = width * height
    data["tiles"] = []
    object_tile_indices = []  # Tiles with data blocks

    for i in range(tile_count):
        tile = parse_mp2_tile(buffer)
        tile["index"] = i
        tile["x"] = i % width
        tile["y"] = i // width
        data["tiles"].append(tile)

        # Check if this tile has an associated data block
        obj_type = tile["mapObjectType"]
        if obj_type in OBJECTS_WITH_DATA_BLOCKS:
            object_tile_indices.append(i)

    # Read addons
    addon_count = read_u32(buffer)
    data["addons"] = []
    for _ in range(addon_count):
        data["addons"].append(parse_mp2_addon(buffer))

    # Link addons to tiles
    for tile in data["tiles"]:
        tile["addons"] = []
        addon_index = tile["nextAddonIndex"]
        while addon_index and addon_index < len(data["addons"]):
            addon = data["addons"][addon_index]
            tile["addons"].append(addon)
            addon_index = addon["nextAddonIndex"]

    endof_addons = buffer.tell()

    # Read castle positions (72 * 3 bytes)
    data["castlePositions"] = []
    for _ in range(MP2_CASTLE_COUNT):
        cx = read_u8(buffer)
        cy = read_u8(buffer)
        cid = read_u8(buffer)
        if cx == 0xFF and cy == 0xFF:
            continue
        data["castlePositions"].append(OrderedDict([
            ("x", cx),
            ("y", cy),
            ("id", cid),
            ("race", RACE_MAP.get(cid, "Unknown")),
            ("isCastle", cid >= 0x80),
        ]))

    # Read capture object positions (144 * 3 bytes)
    data["captureObjectPositions"] = []
    for _ in range(MP2_CAPTURE_OBJECT_COUNT):
        cx = read_u8(buffer)
        cy = read_u8(buffer)
        cid = read_u8(buffer)
        if cx == 0xFF and cy == 0xFF:
            continue
        data["captureObjectPositions"].append(OrderedDict([
            ("x", cx),
            ("y", cy),
            ("id", cid),
            ("type", CAPTURE_OBJECT_MAP.get(cid, "Unknown")),
        ]))

    # Read obelisk count
    data["obeliskCount"] = read_u8(buffer)

    # Read data blocks
    # First, determine block count by scanning
    block_count = 0
    while True:
        lo = read_u8(buffer)
        hi = read_u8(buffer)
        if lo == 0 and hi == 0:
            break
        block_count = 256 * hi + lo - 1

    data["blockCount"] = block_count
    data["dataBlocks"] = []

    for block_idx in range(block_count):
        block_size = read_u16(buffer)
        block_data = read_bytes(buffer, block_size)

        # Find which tile this block belongs to
        # The block order is determined by quantity1/quantity2 fields
        found_tile = None
        for tile_idx in object_tile_indices:
            tile = data["tiles"][tile_idx]
            orders = (tile["quantity2"] << 8) | tile["quantity1"]
            if orders and orders % 0x08 == 0 and (block_idx + 1 == orders // 0x08):
                found_tile = tile
                break

        block_entry = OrderedDict([
            ("index", block_idx),
            ("size", block_size),
            ("rawData", block_data.hex()),
        ])

        if found_tile:
            block_entry["tileIndex"] = found_tile["index"]
            block_entry["x"] = found_tile["x"]
            block_entry["y"] = found_tile["y"]
            obj_type = found_tile["mapObjectType"]
            block_entry["objectType"] = object_type_name(obj_type)
            block_type = OBJECTS_WITH_DATA_BLOCKS.get(obj_type, "unknown")
            block_entry["blockType"] = block_type

            # Parse the block based on its type
            try:
                if block_type in ("castle", "random_town", "random_castle"):
                    block_entry["parsed"] = parse_mp2_castle_data(block_data)
                elif block_type in ("heroes", "jail"):
                    block_entry["parsed"] = parse_mp2_hero_data(block_data)
                elif block_type in ("sign", "bottle"):
                    block_entry["parsed"] = parse_mp2_sign_data(block_data)
                elif block_type == "event":
                    block_entry["parsed"] = parse_mp2_event_data(block_data)
                elif block_type == "sphinx":
                    block_entry["parsed"] = parse_mp2_sphinx_data(block_data)
            except Exception as e:
                block_entry["parseError"] = str(e)

        data["dataBlocks"].append(block_entry)

    # After data blocks, there may be daily events and rumors
    # These are stored as additional blocks after the object blocks
    data["dailyEvents"] = []
    data["rumors"] = []

    # Try to parse remaining data as daily events and rumors
    remaining = buffer.read()
    if remaining:
        data["trailingData"] = remaining.hex()
        rem_buffer = BytesIO(remaining)
        try:
            while rem_buffer.tell() < len(remaining):
                pos = rem_buffer.tell()
                block_id = read_u8(rem_buffer)
                if block_id == 0x00:
                    # Could be a daily event or rumor
                    rem_buffer.seek(pos)
                    # Peek at structure to determine type
                    remaining_bytes = len(remaining) - pos
                    if remaining_bytes >= SIZEOFMP2EVENT:
                        try:
                            event = parse_mp2_daily_event_data(remaining[pos:])
                            data["dailyEvents"].append(event)
                            # Advance past this event
                            rem_buffer.seek(pos + SIZEOFMP2EVENT + len(event["message"]) + 1)
                            continue
                        except Exception:
                            pass
                    if remaining_bytes >= SIZEOFMP2RUMOR:
                        try:
                            rumor = parse_mp2_rumor_data(remaining[pos:])
                            data["rumors"].append(rumor)
                            rem_buffer.seek(pos + SIZEOFMP2RUMOR + len(rumor["text"]) + 1)
                            continue
                        except Exception:
                            pass
                break
        except Exception:
            pass

    return data
