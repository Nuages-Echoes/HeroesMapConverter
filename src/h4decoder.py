"""
H4C File Parser/Writer for Heroes of Might and Magic IV

This module reads and writes .h4c scenario files and converts them to/from a
structured dictionary format based on the specification in
docs/specs/h4m_description.english.txt.

The H4C format uses LITTLE-ENDIAN for multi-byte integers.

Container layout:
    10 bytes  magic "H4CAMPAIGN"
     4 bytes  container version (u32, 22 observed)
     1 byte   reserved (0)
    rest      gzip stream of the map body

The body is, in order: the scenario rules header, the object list, then the
tile records followed by the heightmap (so the tile section can also be
located from the end of the body).

Format reverse-engineered from:
- evilHazzarD/ReHoMM4 h4/src/random_map/ (port of tishonator's
  homm4-random-map-generator)
- tishonator/homm4-random-map-generator tools/h4map.py, h4objects.py,
  h4tiles.py
- demen1n/h4r (decomp/h4c.md, map_body.rs)

Object bodies and the middle of the rules section (global events, obelisk
rewards, per-player data) are preserved as raw hex so a parsed map
re-encodes byte for byte.
"""

import gzip
import struct

MAGIC = b"H4CAMPAIGN"

TERRAINS = ["water", "grass", "rough", "swamp", "volcanic", "snow", "sand",
            "dirt", "subterranean", "river", "lava_river", "ice_river",
            "magic_all", "magic_life", "magic_order", "magic_death",
            "magic_chaos", "magic_nature", "special_combat"]
TERRAIN_SUBTYPES = [2] * 9 + [1] * 10
ROADS = ["none", "gravel", "dirt", "cobblestone"]
DEFAULT_VISIBILITY = 0x80000

VALID_SIZES = (76, 152, 228, 304)


class _Reader:
    def __init__(self, data, pos=0):
        self.d = data
        self.pos = pos

    def take(self, n):
        if self.pos + n > len(self.d):
            raise ValueError(f"read past end at {self.pos:#x}")
        b = self.d[self.pos:self.pos + n]
        self.pos += n
        return b

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack("<H", self.take(2))[0]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def string(self):
        return self.take(self.u16()).decode("cp1252")

    def zero(self, what):
        v = self.u16()
        if v != 0:
            raise ValueError(f"{what}: version {v} at {self.pos - 2:#x}")


def _row_ranges(size):
    """Column [start, end) of each tile row; the map is a diamond in size x size."""
    half = size // 2
    return [(half - 1 - (r if r < half else size - 1 - r),
             half + 1 + (r if r < half else size - 1 - r)) for r in range(size)]


def _vertex_row_ranges(size):
    t = _row_ranges(size)
    rows = [(t[0][0], t[0][1] + 1)]
    for i in range(1, size):
        rows.append((min(t[i - 1][0], t[i][0]), max(t[i - 1][1], t[i][1]) + 1))
    rows.append((t[-1][0], t[-1][1] + 1))
    return rows


def _counts(size, levels):
    tiles = sum(e - s for s, e in _row_ranges(size)) * levels
    verts = sum(e - s for s, e in _vertex_row_ranges(size)) * levels
    return tiles, verts


def diamond_width(size, y):
    """Width of diamond row y: 2*(1+min(y, size-1-y)). In the unified
    grid the diamond is left-justified - row y occupies x in [0, width) -
    so the top tile of the H4 map (row 0, first cell) is the unified
    grid's NW tile (0, 0)."""
    if not size or not (0 <= y < size):
        return 0
    return 2 * (1 + min(y, size - 1 - y))


def diamond_col0(size, y):
    """Absolute column of the first cell of diamond row y in the file's
    size x size bounding square (inverse of the left-justified re-base:
    absolute_col = x + diamond_col0(size, y))."""
    return _row_ranges(size)[y][0]


def in_diamond(size, x, y):
    """Whether the left-justified diamond cell (x, y) is inside the H4
    diamond: 0 <= y < size and 0 <= x < diamond_width(size, y)."""
    return 0 <= y < size and 0 <= x < diamond_width(size, y)


def diamond_cells(size, z=0):
    """Yield the (x, y, z) diamond cells of one level in file order
    (row-major, left-justified: x in [0, diamond_width(size, y)))."""
    for y in range(size):
        for x in range(diamond_width(size, y)):
            yield (x, y, z)


def in_diamond_abs(size, col, y):
    """Whether the absolute bounding-square column col of row y is inside
    the H4 diamond: c0(y) <= col < c0(y) + diamond_width(y)."""
    if not (0 <= y < size):
        return False
    c0, c1 = _row_ranges(size)[y]
    return c0 <= col < c1


def diamond_rotation_bounds(size):
    """Bounding box of the 45-degree-rotated diamond: u = col + row,
    v = col - row. The four diamond tips become the four corners."""
    rows = _row_ranges(size)
    u_min = rows[0][0]                      # top tip: (c0(0), 0)
    u_max = rows[-1][1] - 1 + (size - 1)    # bottom tip, last cell + last row
    v_min = rows[-1][0] - (size - 1)        # left tip at the bottom row
    v_max = rows[0][1] - 1                  # right tip at the top row
    return u_min, u_max, v_min, v_max


def diamond_to_rotated(size, col, y):
    """The 45-degree rotation the H4 game applies to show the diamond map
    as a square (thumbnail): u = col + row, v = col - row, normalized into
    the [0, size-1] x [0, size-1] unified square. The diamond keeps its
    original shape (rotation, not stretch) and becomes an axis-aligned
    square silhouette. The square indexes are then FLIPPED 180 degrees
    (x -> size-1-x, y -> size-1-y), so the tile at the NW corner before
    the flip ends up at the SE corner. Returns (x, y)."""
    u, v = col + y, col - y
    u_min, u_max, v_min, v_max = diamond_rotation_bounds(size)
    x = int(round((u - u_min) * (size - 1) / float(u_max - u_min))) if u_max > u_min else 0
    yy = int(round((v - v_min) * (size - 1) / float(v_max - v_min))) if v_max > v_min else 0
    x = max(0, min(size - 1, x))
    yy = max(0, min(size - 1, yy))
    return size - 1 - x, size - 1 - yy


def diamond_to_square(cells, size, fill=None):
    """Materialize a sparse grid into the full size x size square used by
    the other games. cells: dict {(x, y, z): cell} (z optional, defaults
    to 0) with cells already at their final (rotated) square coordinates
    (for h4c, after diamond_to_rotated). The 45-degree rotation lands on
    a checkerboard (u+v = 2*col is always even), so roughly half of the
    square cells are empty: they are filled from the nearest occupied
    cell of the same row (ties -> left), which gives the solid square
    silhouette the H4 thumbnail shows. Rows with no cell at all get the
    `fill` cell (default: blocked rock). Filled clones lose the
    sourceCol/sourceRow markers so the h4c round-trip lookup keeps a
    single cell per original diamond position. Returns {(x, y, z): cell}."""
    by_level = {}
    for key, cell in cells.items():
        x, y = key[0], key[1]
        z = key[2] if len(key) > 2 else 0
        by_level.setdefault(z, {})[(x, y)] = cell
    if fill is None:
        fill = {"x": 0, "y": 0, "z": 0, "terrain": "Rock",
                "sourceTerrain": "special_combat", "sourceTerrainSubtype": 0,
                "sourceRoad": "none", "sourceRock": 2,
                "sourceRockTransition": 0, "sourceVisibility": 0x80000,
                "sourceTerrainTransitions": [], "sourceRoadTransitions": []}
    out = {}
    for z, grid in by_level.items():
        for y in range(size):
            row = {x: c for (x, yy), c in grid.items() if yy == y}
            for x in range(size):
                if (x, y) in grid:
                    out[(x, y, z)] = grid[(x, y)]
                    continue
                if row:
                    sx = min(row, key=lambda cx: (abs(cx - x), cx))
                    clone = dict(row[sx])
                    clone["x"], clone["y"], clone["z"] = x, y, z
                    clone.pop("sourceCol", None)
                    clone.pop("sourceRow", None)
                    out[(x, y, z)] = clone
                else:
                    clone = dict(fill)
                    clone["x"], clone["y"], clone["z"] = x, y, z
                    out[(x, y, z)] = clone
    return out


def square_to_diamond(cells, size):
    """Reduce a full square grid to the left-justified H4 diamond: keep
    only the in-diamond cells. cells: dict {(x, y, z): cell}. Returns
    {(x, y, z): cell}."""
    out = {}
    for key, cell in cells.items():
        x, y = key[0], key[1]
        z = key[2] if len(key) > 2 else 0
        if in_diamond(size, x, y):
            out[(x, y, z)] = cell
    return out


def _read_tile(d, p):
    """Return (tile_dict, new_pos) or (None, p) if the bytes cannot be a tile."""
    if p + 11 > len(d):
        return None, p
    terrain, sub, road, rock, rtr, vis = struct.unpack_from("<5BI", d, p)
    if (terrain >= len(TERRAINS) or sub >= TERRAIN_SUBTYPES[terrain] or road > 3
            or rock > 2 or rtr > 1 or vis & ~0x3FFFF != DEFAULT_VISIBILITY):
        return None, p
    p += 9
    n = d[p]
    p += 1
    if n > 12 or p + 5 * n >= len(d):
        return None, p
    trans = [struct.unpack_from("<BBHB", d, p + 5 * k) for k in range(n)]
    p += 5 * n
    m = d[p]
    p += 1
    if m > 12 or p + 4 * m > len(d):
        return None, p
    roads = [struct.unpack_from("<BHB", d, p + 4 * k) for k in range(m)]
    p += 4 * m
    tile = {"terrain": terrain, "subtype": sub, "road": road, "rock": rock,
            "rock_transition": rtr, "visibility": vis,
            "terrain_transitions": [{"terrain": t, "subtype": s, "mask": i, "mask_set": mm}
                                    for t, s, i, mm in trans],
            "road_transitions": [{"road": rd, "mask": i, "mask_set": mm}
                                 for rd, i, mm in roads]}
    return tile, p


def _find_tiles(body, size, levels, search_from=0):
    """Locate the tile section from the end of the body. Returns (tiles, heights)."""
    n_tiles, n_verts = _counts(size, levels)
    end = len(body) - n_verts
    dist = {end: 0}
    best = None
    for p in range(end - 11, search_from - 1, -1):
        t, q = _read_tile(body, p)
        if t is None or q > end:
            continue
        d = dist.get(q)
        if d is None:
            continue
        dist[p] = d + 1
        if d + 1 == n_tiles:
            best = p
            break
    if best is None:
        raise ValueError("tile section not found")
    tiles, p = [], best
    for _ in range(n_tiles):
        t, p = _read_tile(body, p)
        if t is None:
            raise ValueError("tile section did not re-read")
        tiles.append(t)
    if len(body) - p != n_verts:
        raise ValueError("heightmap size mismatch")
    return tiles, list(body[p:])


# ---------------------------------------------------------------- scripts
# Grammar ported from tishonator/homm4-random-map-generator tools/h4objects.py
# (itself following demen1n/h4r decomp/h4c.md, map_script.rs). Only used to
# skip the rules middle section and find the exact object-count offset.

ARTIFACTS_WITH_SPELL = (0x7C, 0xA6)


def _artifact(r):
    t = r.u16()
    if t >= 249:
        raise ValueError(f"artifact type {t} at {r.pos - 2:#x}")
    if t in ARTIFACTS_WITH_SPELL:
        r.u16()


def _artifact_list(r):
    for _ in range(r.u16()):
        _artifact(r)


def _spell_set(r):
    v = r.u8()
    if v not in (0, 1, 2):
        raise ValueError(f"spell set version {v} at {r.pos - 1:#x}")
    r.take(23 if v == 0 else 24)


def _skill_set(r):
    if r.u8() != 0:
        raise ValueError(f"skill set version at {r.pos - 1:#x}")
    r.take(5)


def _i32(r):
    return struct.unpack("<i", r.take(4))[0]


def _script(r):
    _action(r, r.u16())


def _sequence(r, version):
    for _ in range(r.u16()):
        _action(r, version)


def _action(r, version):
    kind = r.string()
    if kind in ("build", "change_owner", "clear_lc_text", "clear_l_msg", "clear_vc_text",
                "clear_v_msg", "disable_vc", "enable_vc", "lose", "win"):
        r.u8()
    elif kind == "combat":
        r.u8()
        _army(r)
        _action(r, version)
        _action(r, version)
    elif kind == "if":
        _boolean(r)
        _action(r, version)
        _action(r, version)
    elif kind in ("dec_mana", "inc_mana", "dec_pop", "inc_pop", "give_spell"):
        r.u8()
        r.u16()
    elif kind in ("dec_damage", "dec_max_hp", "dec_max_mana", "dec_speed", "inc_damage",
                  "inc_max_hp", "inc_max_mana", "inc_speed"):
        r.u8()
        r.u16()
        r.u8()
    elif kind in ("dec_luck", "dec_morale", "inc_luck", "inc_morale", "inc_move", "inc_level"):
        r.u8()
        r.u8()
    elif kind in ("detonate", "gosub"):
        r.string()
    elif kind == "text":
        r.string()
        if version >= 1:
            _sequence(r, version)
    elif kind in ("give_artifact", "rem_artifact"):
        r.u8()
        _artifact_list(r)
    elif kind in ("give_creature", "take_creature"):
        r.u8()
        r.u16()
        r.u16()
    elif kind in ("give_material", "take_material"):
        r.u8()
        r.take(28)
    elif kind in ("give_skill", "inc_skill"):
        r.take(3)
    elif kind == "inc_exp":
        r.u8()
        r.u32()
    elif kind in ("no_op", "rem_event", "rem_this"):
        pass
    elif kind == "ask":
        r.string()
        _action(r, version)
        _action(r, version)
    elif kind == "seq":
        _sequence(r, version)
    elif kind == "set_bool":
        r.string()
        _boolean(r)
    elif kind == "set_num":
        r.string()
        _numeric(r)
    elif kind in ("set_lc_text", "set_l_msg", "set_vc_text", "set_v_msg"):
        r.u8()
        r.string()
    else:
        raise ValueError(f"unknown script action {kind!r} at {r.pos:#x}")


def _numeric(r):
    kind = r.string()
    if kind in ("day", "dow", "month", "week", "wom"):
        pass
    elif kind in ("/", "-", "+", "%", "*"):
        _numeric(r)
        _numeric(r)
    elif kind == "neg":
        _numeric(r)
    elif kind == "creatures":
        r.u8()
        r.u16()
    elif kind in ("exp_level", "player", "total_creatures", "total_heroes"):
        r.u8()
    elif kind in ("mastery", "materials"):
        r.take(2)
    elif kind == "lit":
        r.take(4)
    elif kind == "rand":
        r.take(8)
    elif kind == "var":
        r.string()
    else:
        raise ValueError(f"unknown numeric expression {kind!r} at {r.pos:#x}")


def _boolean(r):
    kind = r.string()
    if kind in ("and", "or"):
        _boolean(r)
        _boolean(r)
    elif kind == "not":
        _boolean(r)
    elif kind in ("==", ">", ">=", "<", "<="):
        _numeric(r)
        _numeric(r)
    elif kind in ("true", "false"):
        pass
    elif kind in ("has_alignment", "is_alignment", "is_color"):
        r.take(2)
    elif kind in ("has_hero", "owns_hero", "owns_town"):
        r.u8()
        r.string()
    elif kind == "give_skill?":
        r.take(3)
    elif kind == "has_artifact":
        r.take(2)
        _artifact(r)
    elif kind in ("is_dead", "is_imprisoned", "var"):
        r.string()
    elif kind in ("is_computer", "is_eliminated", "is_human"):
        r.u8()
    else:
        raise ValueError(f"unknown boolean expression {kind!r} at {r.pos:#x}")


def _versioned_boolean(r):
    r.u16()
    _boolean(r)


def _discrete(r):
    _script(r)
    r.string()
    r.take(28)


def _timed_base(r):
    _discrete(r)
    r.string()
    r.u16()
    r.u16()


def _global_events(r):
    for _ in range(r.u16()):
        r.zero("timed event")
        _timed_base(r)
        r.take(2)
    for _ in range(r.u16()):
        r.zero("triggerable event")
        _discrete(r)
        r.string()
    for _ in range(r.u16()):
        r.zero("continuous event")
        _script(r)
        r.string()
    for _ in range(r.u16()):
        v = r.u16()
        if v > 1:
            raise ValueError("placed event version")
        _discrete(r)
        if v >= 1:
            r.take(2)
        r.string()


def _army(r):
    r.zero("army")
    for _ in range(7):
        slot = r.u8()
        if slot == 0xFF:
            continue
        if slot == 0:
            v = r.u16()
            if v > 1:
                raise ValueError(f"creature stack version {v}")
            r.take(4)
            if v >= 1:
                _artifact_list(r)
        elif slot == 1:
            _hero(r)
        else:
            raise ValueError(f"army slot {slot} at {r.pos - 1:#x}")


def _hero(r):
    v = r.u16()
    if not 8 <= v <= 10:
        raise ValueError(f"hero version {v}")
    r.take(5)
    r.take(4 if v < 10 else 2)
    r.take(2)
    r.string()
    r.string()
    if r.u8():
        r.take(36)
    _spell_set(r)
    for _ in range(14):
        if r.u8():
            _artifact(r)
    _artifact_list(r)
    _owned_events(r, 3)
    if v >= 9:
        r.u8()


def _built_in(r):
    r.zero("built-in event")
    _discrete(r)
    r.take(2)


def _owned_timed(r):
    for _ in range(r.u16()):
        r.zero("owned timed event")
        _timed_base(r)
        r.take(2)


def _owned_triggerable(r):
    for _ in range(r.u16()):
        r.zero("owned triggerable event")
        _discrete(r)
        r.string()
        r.take(2)


def _owned_continuous(r):
    for _ in range(r.u16()):
        r.zero("owned continuous event")
        _script(r)
        r.string()
        r.take(3)


def _owned_events(r, n_built_in):
    for _ in range(n_built_in):
        _built_in(r)
    _owned_timed(r)
    _owned_triggerable(r)
    _owned_continuous(r)


def _bitset(r):
    r.zero("bit set")
    n = r.u16()
    r.take((n + 7) // 8)


def _skip_middle(r, rules):
    """Skip the rules middle section; r.pos ends at the u32 object count."""
    version = rules["format"]
    rules["global_events"] = _s_global_events(r)
    for _ in range(12):  # obelisk rewards
        r.zero("obelisk")
        has = r.u8()
        r.u16()
        if has:
            for _ in range(r.u16()):
                r.zero("obelisk reward")
                kind = r.string()
                if kind == "artifact":
                    _artifact(r)
                    r.u32()
                elif kind == "material":
                    r.u8()
                    r.u32()
                else:
                    raise ValueError(f"obelisk reward {kind!r}")
    for _ in rules["players"]:
        r.u8()
        if r.u8():
            r.u16()
        if version >= 23:
            r.u8()
    if version > 17:
        if r.u8():
            _bitset(r)
        if r.u8():
            r.take(r.u16())
    if version >= 18 and r.u8():
        if r.u8() != 0:
            raise ValueError("skill set version")
        r.take(5)
    if version > 17 and r.u8():
        n = r.u16()
        r.take((n + 7) // 8)
    if version >= 22:
        _bitset(r)
        _bitset(r)
    if version >= 23:  # AI importance tables: artifacts, spells, spells
        for _ in range(3):
            r.zero("AI importance")
            r.take(3 * r.u16())


def _parse_rules(body):
    """Parse the rules header. Returns (rules_dict, objects_offset)."""
    r = _Reader(body)
    rules = {}
    rules["format"] = r.u16()
    rules["expansion"] = r.u16() if rules["format"] >= 28 else 0
    rules["size"] = r.u16()
    if rules["size"] not in VALID_SIZES:
        raise ValueError(f"unsupported map size {rules['size']}")
    rules["levels"] = r.u8()
    rules["terrain_seed"] = r.u32()
    players = []
    for _ in range(r.u8()):
        color, playable, unknown = r.u8(), r.u8(), r.u8()
        if r.u8() != 0:
            raise ValueError("town type set version")
        players.append({"color": color, "playable": playable,
                        "unknown": unknown, "town_mask": r.u8()})
    rules["players"] = players
    rules["title"] = r.string()
    rules["difficulty"] = r.u8()
    rules["description"] = r.string()
    r.zero("teams")
    rules["teams"] = list(r.take(r.u8()))
    rules["loss_text"] = r.string() if r.u8() else None
    rules["victory_text"] = r.string() if r.u8() else None
    version = rules["format"]
    if version >= 25:
        rules["flag_a"] = r.u8()
    if version >= 24:
        scenes = []
        for _ in range(2):
            if r.u8():
                r.zero("cut scene")
                scenes.append({"text": r.string(), "first": r.string(), "second": r.string()})
            else:
                scenes.append(None)
        rules["cut_scenes"] = scenes
    if version >= 27:
        rules["notes"] = r.string()
    if version >= 29:
        rules["flag_b"] = r.u8()
    # The rules middle (global event lists, obelisk rewards, per-player data,
    # artifact/skill/spell sets, AI importance tables) is skipped with the
    # script grammar to find the exact object-count offset; it is kept as raw
    # hex in rules["middle_raw"] for byte-faithful re-encoding.
    rules["_header_end"] = r.pos
    _skip_middle(r, rules)
    return rules, r.pos


PLAIN_TYPES = {
    "academy", "arena", "artifact_pile", "blacksmith", "blattner_stone", "border_gate",
    "border_guard", "bridge", "buoy", "campfire", "cartographer", "chain", "clover_field",
    "coliseum", "corpse", "creature_bank", "decorative", "dolphin_school", "exhausted_mine",
    "eye_of_the_magi", "faerie_ring", "flotsam", "fountain", "hut_of_the_magi", "idol_of_fortune",
    "kelp_beds", "keymaster_tent", "magic_gem", "mana_recharger", "material_pile",
    "medicine_wagon", "mercenary_camp", "movement_booster", "nothing", "obelisk", "oyster",
    "path_arrow", "pathfinder", "port", "rainbow", "random_artifact", "random_material_pile",
    "random_potion", "random_staff", "random_tome", "sacred_grove", "sanctuary", "selection_ring",
    "ship", "shipwreck_survivor", "sphinx", "stagecoach", "system_object", "tavern", "temple",
    "tower", "trading_post", "training_grounds", "treasure", "tree_of_knowledge", "vein",
    "victory_flag",
}
NAMED_TYPES = {"deletion_marker", "event_trigger", "ferry", "gateway", "ocean_bottle",
               "pandoras_box", "sign", "subterranean_gate", "teleporter_entrance",
               "teleporter_exit", "whirlpool"}
SCRIPTABLE_TYPES = {"creature_dwelling", "lighthouse", "random_weekly_material_generator",
                    "shipyard", "weekly_material_generator", "windmill"}


def _version(r, top, what):
    v = r.u16()
    if v > top:
        raise ValueError(f"{what}: version {v} at {r.pos - 2:#x}")
    return v


def _random_kind(r):
    r.zero("random kind")
    k = r.string()
    if k == "player":
        r.u8()
    elif k == "town":
        r.string()
    elif k != "none":
        raise ValueError(f"random kind {k!r}")


def _owned_scriptable(r, v):
    if v >= 1:
        r.u8()
    if v >= 2:
        _owned_triggerable(r)


def _town_data(r):
    v = r.u16()
    if not 6 <= v <= 8:
        raise ValueError(f"town data version {v}")
    r.u8()
    r.string()
    if r.u8():
        _army(r)
    if r.u8():
        r.take(12)
    else:
        r.u8()
    for _ in range(4):
        _built_in(r)
    _owned_timed(r)
    _owned_triggerable(r)
    _owned_continuous(r)
    if v >= 7 and r.u8():
        _skill_set(r)
        _skill_set(r)
    if v >= 8:
        r.u8()


def _map_army(r):
    v = r.u16()
    if not 3 <= v <= 9:
        raise ValueError(f"map army version {v}")
    r.u8()
    _army(r)
    if v == 4 or (v >= 5 and r.u8()):
        r.take(2)
    if v >= 6:
        _owned_events(r, 3)
    for k in (7, 8, 9):
        if v >= k:
            r.u8()


def _object_body(r, t):
    """Skip one object body of type t (the first kind name)."""
    if t in PLAIN_TYPES:
        r.zero(t)
    elif t in NAMED_TYPES:
        if _version(r, 1, t) >= 1:
            r.string()
    elif t in SCRIPTABLE_TYPES:
        _owned_scriptable(r, _version(r, 2, t))
    elif t in ("school", "teacher"):
        if _version(r, 1, t) >= 1:
            _skill_set(r)
            _skill_set(r)
    elif t in ("mine", "garrison"):
        v = _version(r, 2, t)
        owner = r.u8() if v >= 1 else 6
        if v >= 2 and owner != 6:
            r.u8()
        if v >= 2:
            for _ in range(4):
                _built_in(r)
        _owned_continuous(r)
        _owned_timed(r)
        _owned_triggerable(r)
        if v >= 2 and r.u8():
            _army(r)
    elif t == "abandoned_mine":
        v = _version(r, 1, t)
        if v >= 1:
            for _ in range(4):
                _built_in(r)
        _owned_continuous(r)
        _owned_timed(r)
        _owned_triggerable(r)
        if v >= 1 and r.u8():
            _army(r)
    elif t == "artifact":
        if _version(r, 1, t) >= 1:
            r.u32()
    elif t == "conservatory":
        if _version(r, 1, t) >= 1:
            _spell_set(r)
            _spell_set(r)
    elif t == "obelisk_marker":
        if _version(r, 1, t) >= 1:
            r.u16()
    elif t == "outpost":
        if _version(r, 1, t) >= 1:
            r.u8()
    elif t == "prison":
        if _version(r, 1, t) >= 1:
            _hero(r)
    elif t == "carryover_hero":
        v = _version(r, 2, t)
        if v >= 1:
            r.u8()
            r.string()
            if v >= 2 and r.u8():
                r.take(2)
            _owned_events(r, 3)
    elif t == "random_creature_dwelling":
        v = _version(r, 3, t)
        _owned_scriptable(r, {0: 0, 1: 1, 2: 1}.get(v, 2))
        if v >= 2:
            _random_kind(r)
    elif t == "random_conservatory":
        v = _version(r, 2, t)
        if v == 2:
            _spell_set(r)
            _spell_set(r)
        if v >= 1:
            _random_kind(r)
    elif t in ("random_monster", "random_random_monster"):
        v = _version(r, 4, t)
        if v >= 3 and r.u8():
            r.take(2)
        if v >= 2:
            _owned_events(r, 3)
        if v >= 1:
            _random_kind(r)
        if v >= 4 and _i32(r) >= 0:
            r.take(4)
    elif t == "random_shrine":
        v = _version(r, 3, t)
        if v == 1:
            r.take(23)
        elif v >= 2:
            _spell_set(r)
        if v >= 3:
            _random_kind(r)
    elif t == "shrine":
        v = _version(r, 2, t)
        if v == 1:
            r.take(23)
        elif v == 2:
            _spell_set(r)
    elif t == "random_teacher":
        if _version(r, 1, t) >= 1:
            r.u16()
            _random_kind(r)
    elif t == "random_temple":
        if _version(r, 1, t) >= 1:
            _random_kind(r)
    elif t in ("quest_gate", "quest_guard", "seers_hut"):
        v = _version(r, 1 if t == "quest_gate" else 2, t)
        if v:
            for _ in range(4):
                r.string()
            _script(r)
            _versioned_boolean(r)
            if t == "quest_guard":
                r.string()
                if v >= 2:
                    _script(r)
            elif t == "seers_hut":
                r.string()
                if v >= 2:
                    _script(r)
                r.string()
                if v < 2:
                    _script(r)
    elif t == "random_town":
        if r.u16() != 7:
            raise ValueError("random town version")
        _random_kind(r)
        _town_data(r)
    elif t == "town":
        if r.u16() != 4:
            raise ValueError("town version")
        _spell_set(r)
        _spell_set(r)
        _town_data(r)
    else:
        raise ValueError(f"object type {t!r} has no reader")


def _parse_objects(body, pos, tiles_start):
    """Parse the object list between pos and tiles_start. Returns (objects, end)."""
    r = _Reader(body, pos)
    objects = []
    for _ in range(r.u32()):
        x, y, lv, is_army = struct.unpack("<iiiB", r.take(13))
        start = r.pos
        if is_army:
            _map_army(r)
            model, kinds = "", []
        else:
            model = r.string()
            r.zero("object type")
            kinds = [{"id": r.u16(), "name": r.string()} for _ in range(3)]
            _object_body(r, kinds[0]["name"])
        objects.append({"row": x, "column": y, "level": lv, "army": bool(is_army),
                        "model": model, "kinds": kinds,
                        "raw": body[start:r.pos].hex()})
    return objects, r.pos


def parse_h4m(path):
    """Parse a .h4c file into the detailed dictionary format."""
    with open(path, "rb") as f:
        packed = f.read()
    if packed[:len(MAGIC)] != MAGIC:
        raise ValueError("Not an H4 map file: expected H4CAMPAIGN magic")
    version, reserved = struct.unpack_from("<IB", packed, len(MAGIC))
    body = gzip.decompress(packed[len(MAGIC) + 5:])

    rules, pos = _parse_rules(body)
    size, levels = rules["size"], rules["levels"]
    tiles, heights = _find_tiles(body, size, levels)
    tiles_start = len(body) - sum(11 + 5 * len(t["terrain_transitions"])
                                  + 4 * len(t["road_transitions"]) for t in tiles) - len(heights)
    objects, objects_end = _parse_objects(body, pos, tiles_start)
    if objects_end != pos + 4 + sum(13 + len(bytes.fromhex(o["raw"])) for o in objects):
        raise ValueError("object section length mismatch")
    if objects_end > tiles_start:
        raise ValueError("object section overlaps tile section")
    rules["middle_raw"] = body[rules.pop("_header_end"):pos].hex()
    return {
        "container": {"magic": MAGIC.decode("ascii"), "version": version, "reserved": reserved},
        "rules": rules,
        "objects": objects,
        "tiles": tiles,
        "heights": heights,
    }


def write_h4m(data, path):
    """Write the detailed dictionary format back to a .h4c file."""
    rules = data["rules"]
    w = bytearray()
    version = rules["format"]
    w += struct.pack("<H", version)
    if version >= 28:
        w += struct.pack("<H", rules["expansion"])
    w += struct.pack("<H", rules["size"])
    w.append(rules["levels"])
    w += struct.pack("<I", rules["terrain_seed"])
    w.append(len(rules["players"]))
    for p in rules["players"]:
        w += bytes((p["color"], p["playable"], p["unknown"], 0, p["town_mask"]))
    raw = rules["title"].encode("cp1252")
    w += struct.pack("<H", len(raw)) + raw
    w.append(rules["difficulty"])
    raw = rules["description"].encode("cp1252")
    w += struct.pack("<H", len(raw)) + raw
    w += struct.pack("<H", 0) + bytes((len(rules["teams"]),)) + bytes(rules["teams"])
    for text in (rules["loss_text"], rules["victory_text"]):
        w.append(1 if text is not None else 0)
        if text is not None:
            raw = text.encode("cp1252")
            w += struct.pack("<H", len(raw)) + raw
    if version >= 25:
        w.append(rules.get("flag_a", 1))
    if version >= 24:
        for s in rules.get("cut_scenes", [None, None]):
            w.append(1 if s is not None else 0)
            if s is not None:
                w += struct.pack("<H", 0)
                for key in ("text", "first", "second"):
                    raw = s[key].encode("cp1252")
                    w += struct.pack("<H", len(raw)) + raw
    if version >= 27:
        raw = rules.get("notes", "").encode("cp1252")
        w += struct.pack("<H", len(raw)) + raw
    if version >= 29:
        w.append(rules.get("flag_b", 0))
    w += bytes.fromhex(rules["middle_raw"])
    w += struct.pack("<I", len(data["objects"]))
    for o in data["objects"]:
        w += struct.pack("<iiiB", o["row"], o["column"], o["level"], 1 if o["army"] else 0)
        w += bytes.fromhex(o["raw"])
    for t in data["tiles"]:
        w += struct.pack("<5BI", t["terrain"], t["subtype"], t["road"], t["rock"],
                         t["rock_transition"], t["visibility"])
        w.append(len(t["terrain_transitions"]))
        for tr in t["terrain_transitions"]:
            w += struct.pack("<BBHB", tr["terrain"], tr["subtype"], tr["mask"], tr["mask_set"])
        w.append(len(t["road_transitions"]))
        for rd in t["road_transitions"]:
            w += struct.pack("<BHB", rd["road"], rd["mask"], rd["mask_set"])
    w += bytes(data["heights"])

    container_version = data["container"]["version"]
    packed = MAGIC + struct.pack("<IB", container_version, data["container"].get("reserved", 0))
    packed += gzip.compress(bytes(w), compresslevel=9, mtime=0)
    with open(path, "wb") as f:
        f.write(packed)


# ---------------------------------------------------------------- structured bodies
# Structured decoding of the object bodies that carry gameplay data
# (owners, garrisons, heroes, monsters, artifacts). Types not listed here
# keep only their raw hex. Layouts follow tishonator's h4objects.py.

def _read_army_structured(r):
    r.zero("army")
    creatures = []
    hero = None
    for _ in range(7):
        slot = r.u8()
        if slot == 0xFF:
            continue
        if slot == 0:
            v = r.u16()
            if v > 1:
                raise ValueError(f"creature stack version {v}")
            creature_type, count = struct.unpack("<hh", r.take(4))
            if v >= 1:
                _artifact_list(r)
            creatures.append({"creature": creature_type, "count": count})
        elif slot == 1:
            hero = _read_hero_structured(r)
        else:
            raise ValueError(f"army slot {slot}")
    return {"creatures": creatures, "hero": hero}


def _read_hero_structured(r):
    v = r.u16()
    if not 8 <= v <= 10:
        raise ValueError(f"hero version {v}")
    portrait, cls, gender, _extra, _b5 = r.take(5)
    r.take(4 if v < 10 else 2)
    r.take(2)
    name = r.string()
    biography = r.string()
    skills = None
    if r.u8():
        skills = list(r.take(36))
    _spell_set(r)
    artifacts = []
    for _ in range(14):
        if r.u8():
            artifacts.append(_artifact(r))
    _artifact_list(r)
    _owned_events(r, 3)
    if v >= 9:
        r.u8()
    return {"version": v, "portrait": portrait, "class": cls, "gender": gender,
            "name": name, "biography": biography, "skillsRaw": skills,
            "artifacts": artifacts}


def _read_map_army_structured(r):
    v = r.u16()
    if not 3 <= v <= 9:
        raise ValueError(f"map army version {v}")
    owner = r.u8()
    army = _read_army_structured(r)
    if v == 4 or (v >= 5 and r.u8()):
        r.take(2)
    if v >= 6:
        _owned_events(r, 3)
    for k in (7, 8, 9):
        if v >= k:
            r.u8()
    army["owner"] = owner
    return army


def _read_town_data_structured(r):
    v = r.u16()
    if not 6 <= v <= 8:
        raise ValueError(f"town data version {v}")
    town = {"owner": r.u8()}
    town["name"] = r.string()
    if r.u8():
        town["garrison"] = _read_army_structured(r)
    if r.u8():
        town["buildingSets"] = list(r.take(12))
    else:
        r.u8()
    for _ in range(4):
        _built_in(r)
    _owned_timed(r)
    _owned_triggerable(r)
    _owned_continuous(r)
    if v >= 7 and r.u8():
        _skill_set(r)
        _skill_set(r)
    if v >= 8:
        r.u8()
    return town


def decode_object_body(obj):
    """Decode the structured fields of one parsed object's body.

    Returns a dict of gameplay fields (owner, name, creatures, ...) for the
    types that carry them; empty dict for plain/decorative types. The raw
    hex in obj["raw"] remains the source of truth for round-tripping.
    """
    raw = bytes.fromhex(obj.get("raw", ""))
    r = _Reader(raw)
    if obj.get("army"):
        return _read_map_army_structured(r)
    model = r.string()
    r.zero("object type")
    kinds = [(r.u16(), r.string()) for _ in range(3)]
    t = kinds[0][1]
    out = {"model": model, "kinds": [{"id": i, "name": n} for i, n in kinds]}
    if t in ("mine", "garrison"):
        v = r.u16()
        owner = r.u8() if v >= 1 else 6
        if v >= 2 and owner != 6:
            r.u8()
        if v >= 2:
            for _ in range(4):
                _built_in(r)
        _owned_continuous(r)
        _owned_timed(r)
        _owned_triggerable(r)
        garrison = None
        if v >= 2 and r.u8():
            garrison = _read_army_structured(r)
        out["owner"] = owner
        if garrison:
            out["garrison"] = garrison
    elif t == "abandoned_mine":
        v = r.u16()
        if v >= 1:
            for _ in range(4):
                _built_in(r)
        _owned_continuous(r)
        _owned_timed(r)
        _owned_triggerable(r)
        if v >= 1 and r.u8():
            out["garrison"] = _read_army_structured(r)
    elif t == "prison":
        if r.u16() >= 1:
            out["hero"] = _read_hero_structured(r)
    elif t == "carryover_hero":
        v = r.u16()
        if v >= 1:
            out["owner"] = r.u8()
            out["name"] = r.string()
            if v >= 2 and r.u8():
                r.take(2)
            _owned_events(r, 3)
    elif t in ("random_monster", "random_random_monster"):
        v = r.u16()
        if v >= 3 and r.u8():
            r.take(2)
        if v >= 2:
            _owned_events(r, 3)
        if v >= 1:
            _random_kind(r)
        if v >= 4:
            strength = _i32(r)
            if strength >= 0:
                out["strength"] = strength
                r.take(4)
    elif t == "artifact":
        if r.u16() >= 1:
            out["artifact"] = r.u32()
    elif t == "random_creature_dwelling":
        v = r.u16()
        if v >= 1:
            out["owner"] = r.u8()
        if v >= 2:
            _owned_triggerable(r)
            _random_kind(r)
    elif t in SCRIPTABLE_TYPES:
        v = r.u16()
        if v >= 1:
            out["owner"] = r.u8()
        if v >= 2:
            _owned_triggerable(r)
    elif t in ("quest_gate", "quest_guard", "seers_hut"):
        v = r.u16()
        if v:
            out["questTexts"] = [r.string() for _ in range(4)]
            out["questScript"] = _s_script(r)
            out["questCondition"] = _s_versioned_boolean(r)
            if t == "quest_guard":
                out["rewardText"] = r.string()
                if v >= 2:
                    out["rewardScript"] = _s_script(r)
            elif t == "seers_hut":
                out["rewardText"] = r.string()
                if v >= 2:
                    out["rewardScript"] = _s_script(r)
                out["questText2"] = r.string()
                if v < 2:
                    out["questScript"] = _s_script(r)
    elif t == "random_town":
        if r.u16() != 7:
            raise ValueError("random town version")
        _random_kind(r)
        out["town"] = _read_town_data_structured(r)
    elif t == "town":
        if r.u16() != 4:
            raise ValueError("town version")
        _spell_set(r)
        _spell_set(r)
        out["town"] = _read_town_data_structured(r)
    else:
        _object_body(r, t)
    return out


# ---------------------------------------------------------------- structured events/scripts
# Same grammar as the skip parsers above, but building dicts. Used for
# the global event lists (rules middle) and quest objects; the raw bytes
# stay in middle_raw / sourceRaw for the round-trip.

def _s_artifact(r):
    t = r.u16()
    if t in ARTIFACTS_WITH_SPELL:
        return {"artifact": t, "spell": r.u16()}
    return {"artifact": t}


def _s_artifact_list(r):
    return [_s_artifact(r) for _ in range(r.u16())]


def _s_action(r, version):
    kind = r.string()
    a = {"action": kind}
    if kind in ("build", "change_owner", "clear_lc_text", "clear_l_msg", "clear_vc_text",
                "clear_v_msg", "disable_vc", "enable_vc", "lose", "win"):
        a["player"] = r.u8()
    elif kind == "combat":
        a["player"] = r.u8()
        a["army"] = _s_army(r)
        a["win"] = _s_action(r, version)
        a["lose"] = _s_action(r, version)
    elif kind == "if":
        a["condition"] = _s_boolean(r)
        a["then"] = _s_action(r, version)
        a["else"] = _s_action(r, version)
    elif kind in ("dec_mana", "inc_mana", "dec_pop", "inc_pop", "give_spell"):
        a["player"] = r.u8()
        a["value"] = r.u16()
    elif kind in ("dec_damage", "dec_max_hp", "dec_max_mana", "dec_speed", "inc_damage",
                  "inc_max_hp", "inc_max_mana", "inc_speed"):
        a["target"] = r.u8()
        a["value"] = r.u16()
        a["player"] = r.u8()
    elif kind in ("dec_luck", "dec_morale", "inc_luck", "inc_morale", "inc_move", "inc_level"):
        a["target"] = r.u8()
        a["value"] = r.u8()
    elif kind in ("detonate", "gosub"):
        a["label"] = r.string()
    elif kind == "text":
        a["text"] = r.string()
        if version >= 1:
            a["then"] = _s_sequence(r, version)
    elif kind in ("give_artifact", "rem_artifact"):
        a["player"] = r.u8()
        a["artifacts"] = _s_artifact_list(r)
    elif kind in ("give_creature", "take_creature"):
        a["player"] = r.u8()
        a["creature"] = r.u16()
        a["count"] = r.u16()
    elif kind in ("give_material", "take_material"):
        a["player"] = r.u8()
        a["materials"] = list(r.take(28))
    elif kind in ("give_skill", "inc_skill"):
        a["skill"] = list(r.take(3))
    elif kind == "inc_exp":
        a["target"] = r.u8()
        a["value"] = r.u32()
    elif kind in ("no_op", "rem_event", "rem_this"):
        pass
    elif kind == "ask":
        a["text"] = r.string()
        a["yes"] = _s_action(r, version)
        a["no"] = _s_action(r, version)
    elif kind == "seq":
        a["actions"] = _s_sequence(r, version)
    elif kind == "set_bool":
        a["name"] = r.string()
        a["value"] = _s_boolean(r)
    elif kind == "set_num":
        a["name"] = r.string()
        a["value"] = _s_numeric(r)
    elif kind in ("set_lc_text", "set_l_msg", "set_vc_text", "set_v_msg"):
        a["player"] = r.u8()
        a["text"] = r.string()
    else:
        raise ValueError(f"unknown script action {kind!r} at {r.pos:#x}")
    return a


def _s_numeric(r):
    kind = r.string()
    n = {"numeric": kind}
    if kind in ("/", "-", "+", "%", "*"):
        n["left"] = _s_numeric(r)
        n["right"] = _s_numeric(r)
    elif kind == "neg":
        n["value"] = _s_numeric(r)
    elif kind == "creatures":
        n["player"] = r.u8()
        n["creature"] = r.u16()
    elif kind in ("exp_level", "player", "total_creatures", "total_heroes"):
        n["player"] = r.u8()
    elif kind in ("mastery", "materials"):
        n["value"] = list(r.take(2))
    elif kind == "lit":
        n["value"] = r.take(4).hex()
    elif kind == "rand":
        n["value"] = r.take(8).hex()
    elif kind == "var":
        n["name"] = r.string()
    return n


def _s_boolean(r):
    kind = r.string()
    b = {"boolean": kind}
    if kind in ("and", "or"):
        b["left"] = _s_boolean(r)
        b["right"] = _s_boolean(r)
    elif kind == "not":
        b["value"] = _s_boolean(r)
    elif kind in ("==", ">", ">=", "<", "<="):
        b["left"] = _s_numeric(r)
        b["right"] = _s_numeric(r)
    elif kind in ("has_alignment", "is_alignment", "is_color"):
        b["value"] = list(r.take(2))
    elif kind in ("has_hero", "owns_hero", "owns_town"):
        b["player"] = r.u8()
        b["name"] = r.string()
    elif kind == "give_skill?":
        b["value"] = list(r.take(3))
    elif kind == "has_artifact":
        b["value"] = list(r.take(2))
        b["artifact"] = _s_artifact(r)
    elif kind in ("is_dead", "is_imprisoned", "var"):
        b["name"] = r.string()
    elif kind in ("is_computer", "is_eliminated", "is_human"):
        b["player"] = r.u8()
    return b


def _s_versioned_boolean(r):
    v = r.u16()
    return {"version": v, "value": _s_boolean(r)}


def _s_sequence(r, version):
    return [_s_action(r, version) for _ in range(r.u16())]


def _s_script(r):
    return _s_action(r, r.u16())


def _s_army(r):
    r.zero("army")
    army = {"slots": []}
    for _ in range(7):
        slot = r.u8()
        if slot == 0xFF:
            army["slots"].append(None)
        elif slot == 0:
            v = r.u16()
            creature_type, count = struct.unpack("<hh", r.take(4))
            entry = {"creature": creature_type, "count": count}
            if v >= 1:
                entry["artifacts"] = _s_artifact_list(r)
            army["slots"].append(entry)
        elif slot == 1:
            army["slots"].append({"hero": _read_hero_structured(r)})
        else:
            raise ValueError(f"army slot {slot}")
    return army


def _s_discrete(r):
    return {
        "script": _s_script(r),
        "message": r.string(),
        "resources": list(struct.unpack("<7i", r.take(28))),
    }


def _s_timed_base(r):
    e = _s_discrete(r)
    e["name"] = r.string()
    e["first_day"] = r.u16()
    e["repeat_days"] = r.u16()
    return e


def _s_global_events(r):
    """Parse the four global event lists into a structured dict."""
    out = {"timed": [], "triggerable": [], "continuous": [], "placed": []}
    for _ in range(r.u16()):
        r.zero("timed event")
        e = _s_timed_base(r)
        r.take(2)
        out["timed"].append(e)
    for _ in range(r.u16()):
        r.zero("triggerable event")
        e = _s_discrete(r)
        e["name"] = r.string()
        out["triggerable"].append(e)
    for _ in range(r.u16()):
        r.zero("continuous event")
        e = {"script": _s_script(r), "message": r.string()}
        out["continuous"].append(e)
    for _ in range(r.u16()):
        v = r.u16()
        if v > 1:
            raise ValueError("placed event version")
        e = _s_discrete(r)
        if v >= 1:
            r.take(2)
        e["name"] = r.string()
        out["placed"].append(e)
    return out


# ---------------------------------------------------------------- object body synthesis (non-h4c sources)

# Primary kind id per kind name, as observed in the real .h4c maps (the
# game resolves the object type through this id, so 0 is not always valid)
H4_KIND_IDS = {
    "abandoned_mine": 0, "academy": 2, "arena": 3, "artifact": 4,
    "blacksmith": 6, "blattner_stone": 7, "border_gate": 8, "border_guard": 9,
    "bridge": 10, "buoy": 11, "campfire": 12, "cartographer": 14,
    "clover_field": 16, "corpse": 17, "creature_bank": 18,
    "creature_dwelling": 19, "decorative": 20, "deletion_marker": 21,
    "dolphin_school": 22, "event_trigger": 23, "eye_of_the_magi": 25,
    "faerie_ring": 28, "flotsam": 28, "fountain": 31, "gateway": 31,
    "garrison": 32, "hut_of_the_magi": 32, "keymaster_tent": 35,
    "lighthouse": 36, "magic_gem": 37, "mana_recharger": 38,
    "material_pile": 39, "medicine_wagon": 40, "mercenary_camp": 41,
    "mine": 42, "movement_booster": 43, "nothing": 44, "oyster": 49,
    "pathfinder": 52, "port": 53, "prison": 54, "quest_gate": 55,
    "quest_guard": 56, "rainbow": 57, "random_artifact": 58,
    "random_creature_dwelling": 59, "random_material_pile": 60,
    "random_monster": 61, "random_potion": 62, "random_shrine": 64,
    "random_staff": 65, "random_teacher": 66, "random_temple": 67,
    "random_town": 69, "random_weekly_material_generator": 70,
    "sacred_grove": 71, "sanctuary": 72, "school": 73, "seers_hut": 74,
    "shipwreck_survivor": 77, "shipyard": 78, "shrine": 81, "sphinx": 81,
    "subterranean_gate": 83, "system_object": 84, "tavern": 85, "teacher": 88,
    "temple": 91, "tower": 91, "town": 92, "trading_post": 93,
    "training_grounds": 94, "treasure": 95, "tree_of_knowledge": 96,
    "vein": 97, "weekly_material_generator": 99, "windmill": 100,
    "whirlpool": 103,
}

# decorative secondary kinds: category + terrain, from the model name
# (fallback only - the real (id, name) triplets per model are in
# data/h4_model_kinds.json and take precedence, because the game resolves
# the object type through the kind ID: id 0 is 'autumn' for trees, etc.)
_H4_DECOR_CATEGORY = {"trees.": (37, "tree"), "mountains.": (26, "mountain"),
                      "rocks.": (31, "rock"), "shrubs.": (34, "shrub")}
_H4_DECOR_TERRAIN = {"Grass": (0, "grass"), "Snow": (1, "snow"),
                     "Rough": (1, "rough"), "Swamp": (9, "swamp"),
                     "Lava": (3, "lava"), "Subterranean": (8, "subterranean"),
                     "Water": (10, "water"), "Sand": (5, "sand"),
                     "Desert": (3, "desert")}

_H4_MODEL_KINDS = None


def h4_model_kinds(model):
    """Exact [[id, name] x 3] kind entries for an object model, extracted
    from the real .h4c maps (data/h4_model_kinds.json), or None."""
    global _H4_MODEL_KINDS
    if _H4_MODEL_KINDS is None:
        import json as _json
        import os as _os
        path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                             "..", "data", "h4_model_kinds.json")
        with open(path, "r", encoding="utf-8") as f:
            _H4_MODEL_KINDS = _json.load(f)
    return _H4_MODEL_KINDS.get(model) if model else None


_H4_BODY_TEMPLATES = None


def h4_body_template(kind_name):
    """Raw hex of one real object of this primary kind (data/
    h4_object_body_templates.json), or None. The body bytes after the
    model/type/kind header are cloned verbatim by encode_h4_object_raw."""
    global _H4_BODY_TEMPLATES
    if _H4_BODY_TEMPLATES is None:
        import json as _json
        import os as _os
        path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                             "..", "data", "h4_object_body_templates.json")
        with open(path, "r", encoding="utf-8") as f:
            _H4_BODY_TEMPLATES = _json.load(f)
    return _H4_BODY_TEMPLATES.get(kind_name)


def _raw_body(raw):
    """Body bytes of a raw object = everything after model/type/kinds."""
    r = _Reader(raw)
    r.string()
    r.u16()
    for _ in range(3):
        r.u16()
        r.string()
    return raw[r.pos:]


def _owner_field_offset(kind_name, body):
    """Body offset of the owner byte (mine/garrison/town/random_town) or
    of the artifact u32 (artifact), walked with the real grammar."""
    r = _Reader(body)
    try:
        if kind_name in ("mine", "garrison"):
            r.u16()
            return r.pos
        if kind_name == "random_town":
            r.u16()          # version 7
            r.u16()          # random kind zero
            r.string()       # random kind name
            r.u16()          # town data version
            return r.pos
        if kind_name == "town":
            r.u16()          # version 4
            for _ in range(2):
                v = r.u8()
                r.take(23 if v == 0 else 24)
            r.u16()          # town data version
            return r.pos
        if kind_name == "artifact":
            r.u16()          # version
            return r.pos     # u32 artifact id
    except ValueError:
        return None
    return None


def _w_string(s):
    raw = (s or "").encode("cp1252", errors="replace")
    return struct.pack("<H", len(raw)) + raw


def _w_noop_script():
    # u16 version 0 + one "no_op" action
    return struct.pack("<H", 0) + _w_string("no_op")


def _w_discrete():
    # script + empty message + 28 zero resource bytes
    return _w_noop_script() + _w_string("") + b"\x00" * 28


def _w_built_in():
    # zero u16 + discrete + 2 trailing bytes
    return b"\x00\x00" + _w_discrete() + b"\x00\x00"


def _w_owned_lists():
    # owned_continuous + owned_timed + owned_triggerable: three empty counts
    return b"\x00\x00" * 3


def _w_owned_events_full():
    # 3 built-in events + 3 empty owned lists
    return _w_built_in() * 3 + _w_owned_lists()


def _w_spell_set():
    # spell set version 0 + 23 bytes
    return b"\x00" + b"\x00" * 23


def _w_skill_set():
    # skill set version 0 + 5 bytes
    return b"\x00" + b"\x00" * 5


def _w_artifact_list():
    return b"\x00\x00"


def _w_random_kind_none():
    # zero u16 + "none"
    return b"\x00\x00" + _w_string("none")


def _w_hero():
    # hero version 10 with an empty hero (as inside real prisons)
    return (struct.pack("<H", 10) + b"\x00" * 5 + b"\x00" * 2 + b"\x00" * 2
            + _w_string("") + _w_string("") + b"\x00"
            + _w_spell_set() + b"\x00" * 14 + _w_artifact_list()
            + _w_owned_events_full() + b"\x00")


def _w_town_data(owner=6, name=""):
    # town data version 8 (the version real maps use): owner, name,
    # no garrison, no buildingSets, 4 empty built-ins, 3 empty owned
    # event lists, no skill sets (v>=7 flag), trailing byte (v>=8)
    return (struct.pack("<H", 8) + bytes((owner & 0xFF,)) + _w_string(name)
            + b"\x00" + b"\x00" + b"\x00" + _w_built_in() * 4 + _w_owned_lists()
            + b"\x00" + b"\x00")


def encode_h4_object_raw(model, kind_name, artifact_id=0, owner=6):
    """Synthesize the raw bytes of one h4c object (model string, type
    byte, 3 kind entries, body) for sources that have no passthrough raw
    (h3m/fh2m/hommoe -> h4c). Bodies are minimal but parse back exactly.
    The primary kind id comes from H4_KIND_IDS (the game resolves the
    object type through it)."""
    w = bytearray()
    w += _w_string(model)
    w += b"\x00\x00"  # object type (zero u16)
    # kind entries: reuse the exact (id, name) triplet observed for this
    # model in real maps - the game resolves the type through the kind id,
    # so a guessed id (e.g. 0 = 'autumn' for trees) is rejected
    real_kinds = h4_model_kinds(model)
    if real_kinds and real_kinds[0][1] == kind_name:
        for kid, kname in real_kinds:
            w += struct.pack("<H", kid) + _w_string(kname)
    else:
        kind_id = H4_KIND_IDS.get(kind_name, 0)
        w += struct.pack("<H", kind_id) + _w_string(kind_name)  # kind 0 drives the body
        # secondary kinds: decorative gets category + terrain from the model,
        # everything else gets empty entries like most real objects
        if kind_name == "decorative":
            cat = (0, "")
            for prefix, c in _H4_DECOR_CATEGORY.items():
                if model.startswith(prefix):
                    cat = c
                    break
            terrain = (0, "grass")
            parts = model.split(".")
            if len(parts) > 1:
                terrain = _H4_DECOR_TERRAIN.get(parts[1], (0, "grass"))
            w += struct.pack("<H", cat[0]) + _w_string(cat[1])
            w += struct.pack("<H", terrain[0]) + _w_string(terrain[1])
        else:
            w += struct.pack("<H", 0) + _w_string("")           # kind 1
            w += struct.pack("<H", 0) + _w_string("")           # kind 2
    t = kind_name
    tmpl = h4_body_template(t)
    if tmpl:
        # clone the body of a real object of this kind byte-for-byte, then
        # patch the owner / artifact id so the object belongs to the right
        # player
        body = _raw_body(bytes.fromhex(tmpl))
        off = _owner_field_offset(t, body)
        if off is not None:
            if t == "artifact":
                body = body[:off] + struct.pack("<I", artifact_id) + body[off + 4:]
            else:
                body = body[:off] + bytes((owner & 0xFF,)) + body[off + 1:]
        w += body
        return bytes(w).hex()
    if t in PLAIN_TYPES:
        w += b"\x00\x00"  # zero u16
    elif t in NAMED_TYPES:
        w += struct.pack("<H", 1) + _w_string("")
    elif t == "artifact":
        w += struct.pack("<H", 1) + struct.pack("<I", artifact_id)
    elif t in ("random_monster", "random_random_monster"):
        # version 4 (as in real maps): flag byte, 3 built-ins + 3 owned
        # lists, random kind, i32 (>=0) + 4 trailing bytes
        w += (struct.pack("<H", 4) + b"\x00" + _w_owned_events_full()
              + _w_random_kind_none() + struct.pack("<i", 0) + b"\x00" * 4)
    elif t == "prison":
        # version 1: contains a full (empty) hero, as in real maps
        w += struct.pack("<H", 1) + _w_hero()
    elif t == "carryover_hero":
        w += (struct.pack("<H", 2) + b"\x00" + _w_string("")
              + b"\x00" + _w_owned_events_full())
    elif t in ("mine", "garrison"):
        # version 2 (as in real maps): owner, 4 built-ins, 3 owned lists,
        # garrison flag
        w += struct.pack("<H", 2) + bytes((owner & 0xFF,))
        if owner != 6:
            w += b"\x00"
        w += _w_built_in() * 4 + _w_owned_lists() + b"\x00"
    elif t == "abandoned_mine":
        w += struct.pack("<H", 1) + _w_built_in() * 4 + _w_owned_lists() + b"\x00"
    elif t == "random_creature_dwelling":
        # version 2: scriptable flag + empty triggerable list + random kind
        w += struct.pack("<H", 2) + b"\x00" + b"\x00\x00" + _w_random_kind_none()
    elif t in SCRIPTABLE_TYPES:
        # version 2: scriptable flag + empty triggerable list
        w += struct.pack("<H", 2) + b"\x00" + b"\x00\x00"
    elif t in ("school", "teacher"):
        w += struct.pack("<H", 1) + _w_skill_set() + _w_skill_set()
    elif t == "random_town":
        w += struct.pack("<H", 7) + _w_random_kind_none() + _w_town_data(owner=owner)
    elif t == "town":
        w += struct.pack("<H", 4) + _w_spell_set() + _w_spell_set()
        w += _w_town_data(owner=owner)
    else:
        w += b"\x00\x00"
    return bytes(w).hex()
