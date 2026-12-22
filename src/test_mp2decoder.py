#!/usr/bin/env python3
"""
Test script for MP2 decoder - generates a synthetic MP2 file and parses it.
"""

import struct
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mp2decoder import (
    parse_mp2, MP2_MAGIC, MP2OFFSETDATA, SIZEOFMP2TILE, SIZEOFMP2ADDON,
    MAP_SIZES, MP2_OBJECT_TYPES
)
from io import BytesIO


def create_synthetic_mp2(width=36):
    """Create a minimal synthetic MP2 file for testing."""
    height = width
    tile_count = width * height

    data = bytearray()

    # Magic (big-endian)
    data += struct.pack(">I", MP2_MAGIC)

    # Map info block (416 bytes of zeros for now)
    data += b"\x00" * 416

    # Width and height (little-endian)
    data += struct.pack("<I", width)
    data += struct.pack("<I", height)

    # Verify we're at the right offset
    assert len(data) == MP2OFFSETDATA, f"Expected {MP2OFFSETDATA}, got {len(data)}"

    # Tiles (20 bytes each)
    for i in range(tile_count):
        tile = struct.pack(
            "<HBBBBBBBBHII",
            30,      # terrainImageIndex (Grass)
            0,       # objectName1
            0xFF,    # bottomIcnImageIndex (empty)
            0,       # quantity1
            0,       # quantity2
            0,       # objectName2
            0xFF,    # topIcnImageIndex (empty)
            0,       # terrainFlags
            0,       # mapObjectType (OBJ_ZERO)
            0,       # nextAddonIndex
            0,       # level1ObjectUID
            0,       # level2ObjectUID
        )
        assert len(tile) == SIZEOFMP2TILE
        data += tile

    # Addon count (0)
    data += struct.pack("<I", 0)

    # Castle positions (72 * 3 bytes, all empty)
    for _ in range(72):
        data += bytes([0xFF, 0xFF, 0x00])

    # Capture object positions (144 * 3 bytes, all empty)
    for _ in range(144):
        data += bytes([0xFF, 0xFF, 0x00])

    # Obelisk count
    data += bytes([0])

    # Block count terminator (0, 0)
    data += bytes([0, 0])

    # Unique ID (last 4 bytes)
    data += struct.pack("<I", 12345)

    return bytes(data)


def create_mp2_with_castle(width=36):
    """Create an MP2 file with a castle at position (5, 5)."""
    height = width
    tile_count = width * height

    data = bytearray()

    # Magic
    data += struct.pack(">I", MP2_MAGIC)
    data += b"\x00" * 416
    data += struct.pack("<I", width)
    data += struct.pack("<I", height)

    # Tiles
    castle_tile_index = 5 + 5 * width  # (5, 5)
    for i in range(tile_count):
        if i == castle_tile_index:
            # Castle tile
            tile = struct.pack(
                "<HBBBBBBBBHII",
                30,      # terrainImageIndex (Grass)
                0x8C,    # objectName1 (castle ICN)
                0x00,    # bottomIcnImageIndex
                0x08,    # quantity1 (block 1)
                0x00,    # quantity2
                0,       # objectName2
                0xFF,    # topIcnImageIndex
                0,       # terrainFlags
                0x23,    # mapObjectType (OBJN_CASTLE)
                0,       # nextAddonIndex
                1000,    # level1ObjectUID
                0,       # level2ObjectUID
            )
        else:
            tile = struct.pack(
                "<HBBBBBBBBHII",
                30, 0, 0xFF, 0, 0, 0, 0xFF, 0, 0, 0, 0, 0,
            )
        data += tile

    # Addon count (0)
    data += struct.pack("<I", 0)

    # Castle positions - one castle at (5, 5), race Knight (0x80 = castle)
    for i in range(72):
        if i == 0:
            data += bytes([5, 5, 0x80])  # Knight castle at (5, 5)
        else:
            data += bytes([0xFF, 0xFF, 0x00])

    # Capture object positions (all empty)
    for _ in range(144):
        data += bytes([0xFF, 0xFF, 0x00])

    # Obelisk count
    data += bytes([0])

    # Block count: 1 block (encoded as lo=2, hi=0 -> count = 2-1 = 1)
    data += bytes([2, 0])
    data += bytes([0, 0])  # terminator

    # Castle data block (70 bytes)
    castle_data = struct.pack(
        "<BBHHBB5B5HBB13sBBB29s",
        0,       # color (Blue)
        0,       # customBuilding
        0x0002,  # buildings (Tavern)
        0x0008,  # dwellings (dwelling1)
        0,       # magicTower
        1,       # customTroops
        0, 1, 2, 3, 4,  # monster types
        10, 20, 30, 40, 50,  # monster counts
        0,       # captain
        1,       # customCastleName
        b"Test Castle\x00\x00\x00",  # castle name (13 bytes)
        0,       # type (Knight)
        1,       # isCastle
        0,       # allowCastle
        b"\x00" * 29,  # unknown
    )
    assert len(castle_data) == 70, f"Castle data size: {len(castle_data)}"
    data += struct.pack("<H", len(castle_data))
    data += castle_data

    # Unique ID
    data += struct.pack("<I", 12345)

    return bytes(data)


def test_basic_parse():
    """Test basic MP2 parsing."""
    print("Test 1: Basic MP2 parse...")
    mp2_data = create_synthetic_mp2(36)

    # Write to temp file
    test_path = "/tmp/test_basic.mp2"
    with open(test_path, "wb") as f:
        f.write(mp2_data)

    try:
        result = parse_mp2(test_path)
        assert result["width"] == 36, f"Width: {result['width']}"
        assert result["height"] == 36, f"Height: {result['height']}"
        assert result["mapSize"] == "Small", f"MapSize: {result['mapSize']}"
        assert len(result["tiles"]) == 36 * 36, f"Tile count: {len(result['tiles'])}"
        assert result["uniqueId"] == 12345, f"UniqueId: {result['uniqueId']}"
        print("  PASSED")
        return True
    except Exception as e:
        print(f"  FAILED: {e}")
        return False
    finally:
        os.unlink(test_path)


def test_castle_parse():
    """Test MP2 parsing with a castle."""
    print("Test 2: MP2 with castle...")
    mp2_data = create_mp2_with_castle(36)

    test_path = "/tmp/test_castle.mp2"
    with open(test_path, "wb") as f:
        f.write(mp2_data)

    try:
        result = parse_mp2(test_path)
        assert result["width"] == 36
        assert len(result["castlePositions"]) == 1, f"Castles: {len(result['castlePositions'])}"
        castle_pos = result["castlePositions"][0]
        assert castle_pos["x"] == 5, f"Castle X: {castle_pos['x']}"
        assert castle_pos["y"] == 5, f"Castle Y: {castle_pos['y']}"
        assert castle_pos["race"] == "Knight", f"Race: {castle_pos['race']}"
        assert castle_pos["isCastle"] == True

        # Check data blocks
        assert len(result["dataBlocks"]) == 1, f"Data blocks: {len(result['dataBlocks'])}"
        block = result["dataBlocks"][0]
        assert block.get("blockType") == "castle", f"Block type: {block.get('blockType')}"
        parsed = block.get("parsed")
        assert parsed is not None, "No parsed data"
        assert parsed["castleName"] == "Test Castle", f"Name: {parsed['castleName']}"
        assert parsed["colorName"] == "Blue", f"Color: {parsed['colorName']}"
        assert parsed["race"] == "Knight", f"Race: {parsed['race']}"
        print("  PASSED")
        return True
    except Exception as e:
        print(f"  FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        os.unlink(test_path)


def test_all_map_sizes():
    """Test all valid map sizes."""
    print("Test 3: All map sizes...")
    for size, name in MAP_SIZES.items():
        mp2_data = create_synthetic_mp2(size)
        test_path = f"/tmp/test_size_{size}.mp2"
        with open(test_path, "wb") as f:
            f.write(mp2_data)
        try:
            result = parse_mp2(test_path)
            assert result["width"] == size
            assert result["mapSize"] == name
            print(f"  {name} ({size}x{size}): PASSED")
        except Exception as e:
            print(f"  {name} ({size}x{size}): FAILED: {e}")
            return False
        finally:
            os.unlink(test_path)
    return True


def test_invalid_magic():
    """Test that invalid magic is rejected."""
    print("Test 4: Invalid magic rejection...")
    data = bytearray(create_synthetic_mp2(36))
    data[0:4] = b"\xDE\xAD\xBE\xEF"  # Wrong magic

    test_path = "/tmp/test_bad_magic.mp2"
    with open(test_path, "wb") as f:
        f.write(bytes(data))

    try:
        parse_mp2(test_path)
        print("  FAILED: Should have raised ValueError")
        return False
    except ValueError as e:
        if "magic" in str(e).lower():
            print("  PASSED")
            return True
        print(f"  FAILED: Wrong error: {e}")
        return False
    except Exception as e:
        print(f"  FAILED: Wrong exception type: {e}")
        return False
    finally:
        os.unlink(test_path)


def main():
    print("MP2 Decoder Tests")
    print("=" * 40)

    results = []
    results.append(test_basic_parse())
    results.append(test_castle_parse())
    results.append(test_all_map_sizes())
    results.append(test_invalid_magic())

    print("=" * 40)
    if all(results):
        print("All tests PASSED")
        return 0
    else:
        print("Some tests FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())
