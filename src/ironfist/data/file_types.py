"""Supported map file types for HeroesMapConverter UI."""

FORMAT_H3M = "h3m"
FORMAT_FH2M = "fh2m"
FORMAT_MP2 = "mp2"
FORMAT_MAP = "map"
FORMAT_ALL = "all"

INPUT_EXTENSIONS = {
    ".h3m": FORMAT_H3M,
    ".fh2m": FORMAT_FH2M,
    ".mp2": FORMAT_MP2,
    ".mx2": FORMAT_MP2,
    ".map": FORMAT_MAP,
}

OUTPUT_FORMATS = [
    (FORMAT_ALL, "All formats"),
    (FORMAT_H3M, "Heroes 3 (.h3m)"),
    (FORMAT_FH2M, "fheroes2 (.fh2m)"),
    (FORMAT_MAP, "Olden Era (.map)"),
]

FORMAT_TO_TARGET = {
    FORMAT_H3M: "h3m",
    FORMAT_FH2M: "fh2m",
    FORMAT_MAP: "hommoe",
}

ALL_TARGETS = ["h3m", "fh2m", "hommoe"]


def get_format_for_path(path):
    """Return the internal format key for a file path, or None if unsupported."""
    lower = path.lower()
    for ext, fmt in INPUT_EXTENSIONS.items():
        if lower.endswith(ext):
            return fmt
    return None


def is_supported_file(path):
    """Return True if the file extension is a supported map format."""
    return get_format_for_path(path) is not None
