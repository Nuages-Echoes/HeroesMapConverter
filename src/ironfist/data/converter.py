"""Bridge between the UI and the existing HeroesMapConverter conversion logic.

This module wraps the parse/convert/write pipeline from src/ so the UI can
invoke conversions on arbitrary file paths (not just the input/ directory).
"""

import json
import os
import shutil
import sys

_SRC_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "src")
_SRC_DIR = os.path.abspath(_SRC_DIR)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from h2decoder import parse_fh2m, write_fh2m
from h3decoder import parse_h3m, write_h3m
from hommoedecoder import parse_hommoe, write_hommoe, write_hommoe_sidecar
from mp2decoder import parse_mp2
from unified import convert_to_unified, convert_from_unified

from file_types import (
    FORMAT_FH2M,
    FORMAT_H3M,
    FORMAT_MAP,
    FORMAT_MP2,
    FORMAT_TO_TARGET,
    ALL_TARGETS,
    get_format_for_path,
)


class ConversionError(Exception):
    """Raised when a conversion fails."""


def _parse_file(file_path):
    """Parse a map file into detailed JSON dict."""
    fmt = get_format_for_path(file_path)
    if fmt == FORMAT_FH2M:
        return parse_fh2m(file_path), "fh2m"
    if fmt == FORMAT_MP2:
        return parse_mp2(file_path), "mp2"
    if fmt == FORMAT_MAP:
        return parse_hommoe(file_path), "hommoe"
    if fmt == FORMAT_H3M:
        return parse_h3m(file_path), "h3m"
    raise ConversionError(f"Unsupported file type: {file_path}")


def _write_target(unified_data, detailed_data, target_game, base_name, output_dir, source_path):
    """Write a single target format. Returns the output file path."""
    os.makedirs(output_dir, exist_ok=True)

    if target_game == "hommoe":
        output_path = os.path.join(output_dir, f"{base_name}.map")
        if detailed_data is not None:
            write_hommoe(detailed_data, output_path)
            input_sidecar = os.path.splitext(source_path)[0] + ".json"
            output_sidecar = os.path.splitext(output_path)[0] + ".json"
            if os.path.exists(input_sidecar):
                shutil.copyfile(input_sidecar, output_sidecar)
            else:
                write_hommoe_sidecar(detailed_data, output_path)
        else:
            map_data = convert_from_unified(unified_data, "hommoe")
            write_hommoe(map_data, output_path)
            write_hommoe_sidecar(map_data, output_path)
        return output_path

    map_data = convert_from_unified(unified_data, target_game)
    if target_game == "fh2m":
        output_path = os.path.join(output_dir, f"{base_name}.fh2m")
        write_fh2m(map_data, output_path)
    else:
        output_path = os.path.join(output_dir, f"{base_name}.h3m")
        write_h3m(map_data, output_path)
    return output_path


def convert_file(file_path, output_format, output_dir):
    """Convert a single map file to the specified output format(s).

    Args:
        file_path: Path to the source map file.
        output_format: One of FORMAT_H3M, FORMAT_FH2M, FORMAT_MAP, FORMAT_ALL.
        output_dir: Directory where output files will be written.

    Returns:
        (written, errors) — tuple of (list of output paths, list of error strings).

    Raises:
        ConversionError: If parsing or unified conversion fails.
    """
    from file_types import FORMAT_ALL

    detailed_data, source_game = _parse_file(file_path)
    base_name = os.path.splitext(os.path.basename(file_path))[0]

    if source_game == "hommoe":
        unified_data = convert_to_unified(detailed_data, "hommoe")
    else:
        unified_data = convert_to_unified(detailed_data, source_game)

    if output_format == FORMAT_ALL:
        targets = list(ALL_TARGETS)
    else:
        targets = [FORMAT_TO_TARGET[output_format]]

    written = []
    errors = []
    for target in targets:
        try:
            detailed = detailed_data if target == "hommoe" and source_game == "hommoe" else None
            path = _write_target(unified_data, detailed, target, base_name, output_dir, file_path)
            written.append(path)
        except Exception as e:
            errors.append(f"{target}: {e}")

    return written, errors
