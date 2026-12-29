# AGENTS.md — Rules for AI agents working on HeroesMapConverter

Instructions for AI coding agents (Codex, Copilot, Cursor, Claude Code, Vibe, …).
Rules apply to files in this directory only.

## Project overview

- Python 3.12, **standard library only** (no `pip install`): `struct`, `zlib`,
  `gzip`, `json`, `argparse`, `os`.
- Repository layout: Each UI personalisation will have its own directory in this
  directory.  

## Directory structure

- `data/` — technical data shared across all UI variants. Not visual.
  - `file_types.py` — supported formats (h3m, fh2m, mp2, map), extensions,
    output format labels, format-to-target mapping.
  - `converter.py` — bridge to the existing conversion pipeline (parse →
    unified → write). Exposes `convert_file(path, format, output_dir)`.
  - `drop_target.py` — Windows OS-level file drag-and-drop via OLE
    IDropTarget (RegisterDragDrop / IDataObject / CF_HDROP). Uses a
    thread-safe queue + poll to marshal paths to the tkinter main thread.
    No-op on non-Windows. Window procedure subclassing was tried and
    rejected — it is incompatible with tkinter's event loop (fatal GIL
    crashes).
  - `themes.py` — interface menu choices and JSON color-theme loading. The
    built-in Default colors preserve the original UI appearance.
- `default/` — the first UI variant (tkinter, two-panel layout).
  - `app.py` — main application. Left panel: drop zone + file list.
    Right panel: interface selector, format selector, output directory,
    convert button, log.
- `Roland/` — Good interface data in `theme.json`: tkinter colors, exact
  fheroes2 button RGB values, and Good ICN asset references.
- `Archibald/` — Evil interface data in `theme.json`: tkinter colors, exact
  fheroes2 button RGB values, and Evil ICN asset references.
- `<variant>/` — one subdirectory per personalized interface, containing all
  visual elements (styles, themes, layouts, assets) specific to that variant.

## UI layout (default variant)

- **Left panel**: drop zone (OS drag-and-drop on Windows, click-to-browse
  everywhere) + listbox of added files (also a drop target on Windows) +
  buttons (Add files, Add folder, Remove selected, Clear all).
- **Right panel**: interface menu (Default, Roland/Good, Archibald/Evil) +
  radio buttons for output format (All, H3M, FH2M, MAP) + output directory
  picker + Convert button + scrolling log.
- Run with: `python src/ironfist/default/app.py` from the repo root.
- Interface JSON files contain toolkit colors and fheroes2 asset references.
  The original `.ICN` images are not bundled; switching interfaces currently
  changes the tkinter colors, not the game sprites.

## Platform notes

- **Windows**: full drag-and-drop from Explorer onto the drop zone or the
  file list. Directories are walked recursively for supported map files.
- **Linux/macOS**: click-to-browse only (ctypes DnD is Windows-specific).
  Cross-platform DnD would require an external library (e.g. tkinterdnd2),
  which violates the standard-library-only rule.

## Golden rule

- `data/` holds the technical data common to every UI variant
- a new sub directory is created for each personalized interface, with all
  visual elements pertaining to this interface included in the directory
- visual variants depend on `data/`, never the other way around
 

## Workflow

- Commit messages: conventional style, short, English — `fix:`, `docs:`,
  `test:`, `chore:`, `feat:`.
- One logical change per commit.
- Unless specified otherwise, merge into the current working branch. When starting
  a new session ask what branch to use


## House rules

This directory will include all data pertaining Tool UI.

