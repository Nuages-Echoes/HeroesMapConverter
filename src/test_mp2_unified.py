#!/usr/bin/env python3
"""
Test script for MP2 to unified conversion.
"""

import struct
import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mp2decoder import parse_mp2, MP2_MAGIC, MP2OFFSETDATA, SIZEOFMP2TILE
from unified import convert_to_unified
from test_mp2decoder import create_mp2_with_castle, create_synthetic_mp2


def test_mp2_to_unified_basic():
    """Test basic MP2 to unified conversion."""
    print("Test 1: Basic MP2 -> unified...")
    mp2_data = create_synthetic_mp2(36)

    test_path = "/tmp/test_unified_basic.mp2"
    with open(test_path, "wb") as f:
        f.write(mp2_data)

    try:
        parsed = parse_mp2(test_path)
        unified = convert_to_unified(parsed, "mp2")

        assert unified["sourceGame"] == "mp2", f"sourceGame: {unified['sourceGame']}"
        assert unified["mapSize"]["width"] == 36
        assert unified["mapSize"]["height"] == 36
        assert unified["hasUnderground"] == False
        assert len(unified["terrain"]["levels"][0]["grid"]) == 36 * 36
        assert "players" in unified
        assert "playerDetails" in unified
        assert "objects" in unified
        print("  PASSED")
        return True, unified
    except Exception as e:
        print(f"  FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, None
    finally:
        os.unlink(test_path)


def test_mp2_to_unified_castle():
    """Test MP2 with castle to unified conversion."""
    print("Test 2: MP2 with castle -> unified...")
    mp2_data = create_mp2_with_castle(36)

    test_path = "/tmp/test_unified_castle.mp2"
    with open(test_path, "wb") as f:
        f.write(mp2_data)

    try:
        parsed = parse_mp2(test_path)
        unified = convert_to_unified(parsed, "mp2")

        # Check castle metadata
        objects = unified.get("objects", {})
        castle_meta = objects.get("castleMetadata", {})
        assert len(castle_meta) > 0, "No castle metadata"

        # Find the castle entry
        for obj_id, meta in castle_meta.items():
            assert meta["customName"] == "Test Castle", f"Name: {meta['customName']}"
            assert meta["mp2Color"] == "Blue", f"Color: {meta['mp2Color']}"
            assert meta["mp2Race"] == "Knight", f"Race: {meta['mp2Race']}"
            assert meta["x"] == 5, f"X: {meta['x']}"
            assert meta["y"] == 5, f"Y: {meta['y']}"
            # Check FH2M-compatible fields exist
            assert "builtBuildings" in meta, "Missing builtBuildings"
            assert "defenderMonsterType" in meta, "Missing defenderMonsterType"
            assert "defenderMonsterCount" in meta, "Missing defenderMonsterCount"

        # Check player details
        player_details = unified.get("playerDetails", [])
        blue_player = next((p for p in player_details if p["color"] == "Blue"), None)
        assert blue_player is not None, "Blue player not found"
        assert blue_player["available"] == True
        assert blue_player["sourceRace"] == "Knight"

        # Check objects tiles
        tiles = objects.get("tiles", {})
        # The town object follows the unified (h3m) anchor convention:
        # entrance (the MP2 data block tile, 5,5) + (2, 0), with the
        # applied shift stored so the writers restore the source tile.
        castle_tile_key = "7_5_0"
        assert castle_tile_key in tiles, f"Castle tile {castle_tile_key} not in {list(tiles.keys())}"
        castle_objs = tiles[castle_tile_key]
        assert len(castle_objs) > 0, "No objects on castle tile"
        assert castle_objs[0]["group"] == "KINGDOM_TOWNS", f"Group: {castle_objs[0]['group']}"
        assert castle_objs[0].get("anchorShift") == [2, 0], \
            f"anchorShift: {castle_objs[0].get('anchorShift')}"

        print("  PASSED")
        return True, unified
    except Exception as e:
        print(f"  FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False, None
    finally:
        os.unlink(test_path)


def test_unified_json_serializable():
    """Test that the unified output is JSON-serializable."""
    print("Test 3: Unified JSON serializable...")
    mp2_data = create_mp2_with_castle(36)

    test_path = "/tmp/test_unified_json.mp2"
    with open(test_path, "wb") as f:
        f.write(mp2_data)

    try:
        parsed = parse_mp2(test_path)
        unified = convert_to_unified(parsed, "mp2")

        # Try to serialize to JSON
        json_str = json.dumps(unified, indent=2, default=str)
        assert len(json_str) > 0

        # Try to parse it back
        parsed_json = json.loads(json_str)
        assert parsed_json["sourceGame"] == "mp2"

        print("  PASSED")
        return True
    except Exception as e:
        print(f"  FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        os.unlink(test_path)


def main():
    print("MP2 -> Unified Conversion Tests")
    print("=" * 40)

    results = []
    ok, unified = test_mp2_to_unified_basic()
    results.append(ok)

    ok, unified = test_mp2_to_unified_castle()
    results.append(ok)

    # Print sample output if we have it
    if unified:
        print("\nSample unified output (truncated):")
        print("-" * 40)
        sample = {
            "sourceGame": unified.get("sourceGame"),
            "mapSize": unified.get("mapSize"),
            "players": unified.get("players"),
            "playerDetails": unified.get("playerDetails", [])[:2],
            "terrain_cells": len(unified.get("terrain", {}).get("levels", [{}])[0].get("grid", [])),
            "object_tiles": len(unified.get("objects", {}).get("tiles", {})),
        }
        print(json.dumps(sample, indent=2, default=str))

    results.append(test_unified_json_serializable())

    print("=" * 40)
    if all(results):
        print("All tests PASSED")
        return 0
    else:
        print("Some tests FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())
