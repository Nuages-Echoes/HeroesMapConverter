"""
Round-trip verification for the conversion pipeline.

For every map in input/, checks that the file regenerated in output/
carries the exact same data as the input:

- binary equality (byte-to-byte) when both files were produced by the
  same zlib build;
- otherwise, equality of the logical content: the fh2m base section and
  the decompressed zlib section must be identical byte-to-byte (the
  deflate stream itself depends on the zlib version that wrote it);
- for h3m, the gzipped content must be identical byte-to-byte;
- for hommoe (.map), the gunzipped content must be identical
  byte-to-byte.

Additionally the parsed structures must be equal: for fh2m they cover
the whole file; for h3m the Objects > Raw Data reference bytes are
compared through the regenerated file itself.
"""

import gzip
import json
import os
import re
import sys
import zlib

from h2decoder import parse_fh2m
from h3decoder import parse_h3m
from hommoedecoder import parse_hommoe
from mp2decoder import parse_mp2


def normalize_h3m(data):
    data = json.loads(json.dumps(data, sort_keys=True))
    data.pop("Objects", None)
    return data


def normalize_fh2m(data):
    return json.loads(json.dumps(data, sort_keys=True))


def normalize_hommoe(data):
    return json.loads(json.dumps(data, sort_keys=True))


def check_hommoe_ids(output_path):
    """The game rejects a .map with duplicate ids inside one namespace
    (ArgumentException at load, Hex.Map.MapObjects.pvc). Returns a failure
    message or None."""
    data = parse_hommoe(output_path)
    adventure = None
    for block in data.get("blocks", []):
        if isinstance(block, dict) and isinstance(block.get("data"), dict) \
                and "objects" in block["data"]:
            adventure = block["data"]
            break
    if adventure is None:
        return None
    for key in ("objects", "squads"):
        ids = [i for g in adventure.get(key) or [] for i in (g.get("ids") or [])]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            return f"{os.path.basename(output_path)} : duplicate {key} ids {dup[:8]}"
    markers = [m.get("id") for m in adventure.get("markers") or []]
    dup = sorted({i for i in markers if i is not None and markers.count(i) > 1})
    if dup:
        return f"{os.path.basename(output_path)} : duplicate markers ids {dup[:8]}"
    return None


def content_equal_fh2m(input_path, output_path):
    """Compare the logical content of two .fh2m files."""
    with open(input_path, "rb") as f:
        a = f.read()
    with open(output_path, "rb") as f:
        b = f.read()
    if a == b:
        return True, "binary identical"
    # Locate the zlib stream (header 78 9c) in both files.
    pa = [m.start() for m in re.finditer(b"\x78\x9c", a)]
    pb = [m.start() for m in re.finditer(b"\x78\x9c", b)]
    if not pa or not pb:
        return False, "zlib stream not found"
    if a[:pa[0]] != b[:pb[0]]:
        return False, "base section differs"
    ca = zlib.decompress(a[pa[0]:])
    cb = zlib.decompress(b[pb[0]:])
    if ca != cb:
        return False, "decompressed section differs"
    return True, "logical content identical (zlib streams differ)"


def content_equal_h3m(input_path, output_path):
    """Compare the gzipped content of two .h3m files."""
    with gzip.open(input_path, "rb") as f:
        a = f.read()
    with gzip.open(output_path, "rb") as f:
        b = f.read()
    if a == b:
        return True, "content identical"
    return False, "decompressed content differs"


def content_equal_hommoe(input_path, output_path):
    """Compare the gunzipped content of two .map files."""
    with open(input_path, "rb") as f:
        a = f.read()
    with open(output_path, "rb") as f:
        b = f.read()
    if a == b:
        return True, "binary identical"
    try:
        if gzip.decompress(a) == gzip.decompress(b):
            return True, "content identical (gzip streams differ)"
    except OSError:
        pass
    return False, "decompressed content differs"


def main():
    input_dir = "input"
    output_dir = "output"
    failures = []

    for file_name in sorted(os.listdir(input_dir)):
        if file_name.lower().endswith(".h3m"):
            kind = "h3m"
            parse = parse_h3m
            normalize = normalize_h3m
            content_equal = content_equal_h3m
        elif file_name.lower().endswith(".fh2m"):
            kind = "fh2m"
            parse = parse_fh2m
            normalize = normalize_fh2m
            content_equal = content_equal_fh2m
        elif file_name.lower().endswith((".mp2", ".mx2")):
            # MP2 is input-only: verify the parse succeeds and the
            # converted .fh2m output is valid (no byte-level round-trip
            # since the formats are fundamentally different).
            kind = "mp2"
            parse = parse_mp2
            normalize = normalize_fh2m
            content_equal = None
        elif file_name.lower().endswith(".map"):
            kind = "hommoe"
            parse = parse_hommoe
            normalize = normalize_hommoe
            content_equal = content_equal_hommoe
        else:
            continue

        input_path = os.path.join(input_dir, file_name)
        base_name = os.path.splitext(file_name)[0]

        if kind == "mp2":
            # For MP2, just verify the input parses and the fh2m output exists
            try:
                parse(input_path)
            except Exception as e:
                failures.append(f"{file_name}: MP2 parse failed: {e}")
                continue
            output_path = os.path.join(output_dir, base_name + ".fh2m")
            if not os.path.exists(output_path):
                failures.append(f"{file_name}: missing .fh2m output file")
                continue
            try:
                parse_fh2m(output_path)
                print(f"{file_name} : MP2 parse OK, .fh2m output valid")
            except Exception as e:
                failures.append(f"{file_name}: .fh2m output invalid: {e}")
            continue

        output_ext = {"h3m": ".h3m", "fh2m": ".fh2m", "hommoe": ".map"}[kind]
        output_path = os.path.join(output_dir, base_name + output_ext)
        if not os.path.exists(output_path):
            failures.append(f"{file_name}: missing output file")
            continue

        try:
            before = normalize(parse(input_path))
            after = normalize(parse(output_path))
        except Exception as e:
            failures.append(f"{file_name}: {e}")
            continue

        if before != after:
            diff_keys = [k for k in set(before) | set(after) if before.get(k) != after.get(k)]
            failures.append(f"{file_name} : parsed data differs ({', '.join(sorted(diff_keys))})")
            continue

        ok, message = content_equal(input_path, output_path)
        if not ok:
            failures.append(f"{file_name} : {message}")
            continue
        # Every generated .map (including from h2/h3 inputs) must carry
        # unique object ids per namespace - the game throws on duplicates.
        map_output = os.path.join(output_dir, base_name + ".map")
        if os.path.exists(map_output):
            id_failure = check_hommoe_ids(map_output)
            if id_failure:
                failures.append(id_failure)
                continue
        # The scenario sidecar .json of a .map input is copied verbatim
        # when present and must round-trip byte-identical.
        if kind == "hommoe":
            input_sidecar = os.path.splitext(input_path)[0] + ".json"
            output_sidecar = os.path.splitext(output_path)[0] + ".json"
            if os.path.exists(input_sidecar):
                if not os.path.exists(output_sidecar):
                    failures.append(f"{file_name} : missing sidecar {output_sidecar}")
                    continue
                with open(input_sidecar, "rb") as f:
                    sidecar_in = f.read()
                with open(output_sidecar, "rb") as f:
                    sidecar_out = f.read()
                if sidecar_in != sidecar_out:
                    failures.append(f"{file_name} : sidecar .json differs from input")
                    continue
                message += " + sidecar identical"
        print(f"{file_name} : round-trip OK ({message})")

    if failures:
        print()
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
