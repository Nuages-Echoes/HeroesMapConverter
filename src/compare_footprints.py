#!/usr/bin/env python3
"""
Compare object footprints between MP2 source and Olden Era output.

Usage: python3 src/compare_footprints.py [input.mp2] [output.map]
"""

import sys
import os
import json
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mp2decoder import parse_mp2
from hommoedecoder import parse_hommoe


def mp2_object_footprints(mp2):
    """Extract object footprints from MP2: UID -> list of (x, y) tiles."""
    footprints = {}
    for block in mp2.get("dataBlocks", []):
        tile_idx = block.get("tileIndex")
        if tile_idx is None:
            continue
        tile = mp2["tiles"][tile_idx]
        uid = tile.get("level1ObjectUID", 0) or tile.get("level2ObjectUID", 0)
        if not uid:
            continue
        # Collect all tiles sharing this UID
        tiles = []
        for t in mp2["tiles"]:
            if t.get("level1ObjectUID") == uid or t.get("level2ObjectUID") == uid:
                tiles.append((t["x"], t["y"]))
        block_type = block.get("blockType", "unknown")
        name = ""
        if block.get("parsed"):
            name = block["parsed"].get("castleName") or block["parsed"].get("name") or ""
        footprints[uid] = {
            "type": block_type,
            "name": name,
            "anchor": (tile["x"], tile["y"]),
            "tiles": sorted(tiles),
            "bbox": (
                min(t[0] for t in tiles), min(t[1] for t in tiles),
                max(t[0] for t in tiles), max(t[1] for t in tiles),
            ) if tiles else None,
        }
    return footprints


def oe_object_positions(oe):
    """Extract object positions from OE output."""
    result = {}
    for block in oe.get("blocks", []):
        if isinstance(block, dict) and isinstance(block.get("data"), dict):
            data = block["data"]
            if "objects" not in data:
                continue
            sizeX = data.get("sizeX_", 0)
            sizeZ = data.get("sizeZ_", 0)
            for group in data.get("objects", []):
                sid = group.get("sid", "")
                ids = group.get("ids", [])
                nodes = group.get("nodes", [])
                for obj_id, node in zip(ids, nodes):
                    x = node % sizeX
                    y = node // sizeX
                    result[obj_id] = {"sid": sid, "x": x, "y": y}
            return result, sizeX, sizeZ
    return result, 0, 0


def main():
    mp2_path = sys.argv[1] if len(sys.argv) > 1 else "input/HEROES.MP2"
    oe_path = sys.argv[2] if len(sys.argv) > 2 else "output/HEROES.map"

    print("=" * 70)
    print("FOOTPRINT COMPARISON: MP2 vs Olden Era")
    print("=" * 70)
    print()

    mp2 = parse_mp2(mp2_path)
    oe = parse_hommoe(oe_path)

    mp2_fps = mp2_object_footprints(mp2)
    oe_objs, oe_w, oe_h = oe_object_positions(oe)

    print(f"MP2 map size: {mp2['width']}x{mp2['height']}")
    print(f"OE map size: {oe_w}x{oe_h} (sector-aligned padding)")
    print(f"MP2 data-block objects: {len(mp2_fps)}")
    print(f"OE total objects: {len(oe_objs)}")
    print()

    # Atlas offset (sector alignment padding)
    atlas_ox = (oe_w - mp2["width"]) // 2
    atlas_oy = (oe_h - mp2["height"]) // 2
    print(f"Atlas offset: ({atlas_ox}, {atlas_oy})")
    print()

    # Compare data-block objects (castles, heroes)
    print("-" * 70)
    print("DATA-BLOCK OBJECTS (castles, heroes)")
    print("-" * 70)
    print()

    for uid, fp in sorted(mp2_fps.items()):
        if fp["type"] not in ("castle", "heroes", "random_town", "random_castle"):
            continue
        ax, ay = fp["anchor"]
        bbox = fp["bbox"]
        name = fp["name"] or f"UID={uid}"

        # Expected OE position: atlas offset + Y-flip
        # OE uses footprint NW alignment, so the anchor may shift
        exp_x = ax + atlas_ox
        exp_y = oe_h - 1 - (ay + atlas_oy)

        # Find corresponding OE object
        oe_obj = oe_objs.get(uid)
        if oe_obj:
            actual = f"({oe_obj['x']}, {oe_obj['y']}) sid={oe_obj['sid']}"
        else:
            actual = "NOT FOUND"

        print(f"{name} (UID={uid}):")
        print(f"  MP2 anchor: ({ax}, {ay})")
        print(f"  MP2 footprint: {len(fp['tiles'])} tiles, bbox={bbox}")
        print(f"  Expected OE (no shift): ({exp_x}, {exp_y})")
        print(f"  Actual OE: {actual}")

        if oe_obj:
            dx = oe_obj["x"] - exp_x
            dy = oe_obj["y"] - exp_y
            if dx or dy:
                print(f"  Shift: ({dx:+d}, {dy:+d}) — footprint NW alignment")
        print()

    # Landscape object summary
    print("-" * 70)
    print("LANDSCAPE OBJECTS SUMMARY")
    print("-" * 70)
    print()

    # Count MP2 landscape UIDs
    landscape_uids = defaultdict(int)
    for tile in mp2["tiles"]:
        obj_type = tile.get("mapObjectType", 0)
        if obj_type in (0x63, 0x64, 0x65, 0x67, 0x68, 0x71):  # trees, mountains, etc.
            uid = tile.get("level1ObjectUID", 0) or tile.get("level2ObjectUID", 0)
            if uid:
                landscape_uids[obj_type] += 1

    type_names = {
        0x63: "Trees", 0x64: "Mountains", 0x65: "Volcano",
        0x67: "Rocks", 0x68: "Water Lake", 0x71: "Shrub",
    }
    print("MP2 landscape tile counts (by object type):")
    for obj_type, count in sorted(landscape_uids.items()):
        name = type_names.get(obj_type, f"0x{obj_type:02X}")
        print(f"  {name}: {count} tiles")

    print()

    # Count OE landscape objects
    oe_landscape = defaultdict(int)
    for obj_id, obj in oe_objs.items():
        sid = obj["sid"]
        if any(k in sid for k in ("tree", "mountain", "rock", "pool", "stone")):
            oe_landscape[sid] += 1

    print("OE landscape object counts (top 10):")
    for sid, count in sorted(oe_landscape.items(), key=lambda x: -x[1])[:10]:
        print(f"  {sid}: {count}")

    print()
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)

    # Key metrics
    castle_count = sum(1 for fp in mp2_fps.values() if fp["type"] == "castle")
    hero_count = sum(1 for fp in mp2_fps.values() if fp["type"] == "heroes")
    oe_city = sum(1 for o in oe_objs.values() if o["sid"] == "city-spawner")
    oe_hero = sum(1 for o in oe_objs.values() if o["sid"] == "random-hero")
    oe_random_city = sum(1 for o in oe_objs.values() if o["sid"] == "random-city")

    print(f"Castles: MP2={castle_count}, OE city-spawner={oe_city}, OE random-city={oe_random_city}")
    print(f"Heroes: MP2={hero_count}, OE random-hero={oe_hero}")
    print(f"Total OE objects: {len(oe_objs)}")

    # Status
    issues = []
    if castle_count != oe_city + oe_random_city:
        issues.append(f"Castle count mismatch: MP2={castle_count}, OE={oe_city + oe_random_city}")
    if hero_count != oe_hero:
        issues.append(f"Hero count mismatch: MP2={hero_count}, OE={oe_hero}")

    if issues:
        print()
        print("ISSUES DETECTED:")
        for issue in issues:
            print(f"  - {issue}")
    else:
        print()
        print("Object counts match. Footprint alignment shifts are expected")
        print("(OE uses NW-corner footprint alignment vs H3M SE-corner convention).")


if __name__ == "__main__":
    main()
