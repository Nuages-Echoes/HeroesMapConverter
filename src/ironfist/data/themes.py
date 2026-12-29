"""Interface choices and color-theme loading for the ironfist UI."""

import json
import os

INTERFACE_CHOICES = (
    ("Default", ""),
    ("Roland (Good)", "Roland"),
    ("Archibald (Evil)", "Archibald"),
)

DEFAULT_COLORS = {
    "window": "#f0f0f0",
    "panel": "#f0f0f0",
    "foreground": "#000000",
    "accent": "#0078d7",
    "button": "#f0f0f0",
    "buttonActive": "#e0e0e0",
    "buttonForeground": "#000000",
    "convert": "#0078d7",
    "convertActive": "#0063b1",
    "convertForeground": "#ffffff",
    "input": "#ffffff",
    "inputForeground": "#000000",
    "log": "#1e1e1e",
    "logForeground": "#d4d4d4",
    "logInsert": "#ffffff",
    "drop": "#f0f0f0",
    "dropHover": "#e0e0e0",
    "dropBorder": "#999999",
    "dropText": "#555555",
    "select": "#0078d7",
    "selectForeground": "#ffffff",
}


def load_interface_colors(directory):
    """Return colors for Default or a named interface-data directory."""
    if not directory:
        return dict(DEFAULT_COLORS)

    path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", directory, "theme.json"
    ))
    with open(path, "r", encoding="utf-8") as theme_file:
        theme = json.load(theme_file)
    return theme["colors"]
