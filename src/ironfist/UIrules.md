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
- `default/` — the first UI variant (tkinter, two-panel layout) and the
  interface selector.
  - `app.py` — main application. Left panel: drop zone + file list.
    Right panel: format selector, output directory, convert button, log.
    The Interface menu switches between Default, Roland, and Archibald while
    preserving files, format, output directory, and log history.
  - `sprite_ui.py` — shared sprite-widget and manifest-loading code. It contains
    no variant-specific artwork or style values.
- `Roland/` — the Good Heroes II interface.
- `Archibald/` — the Evil Heroes II interface.
- `<variant>/` — one subdirectory per personalized interface, containing all
  visual elements (styles, layouts, manifests, and assets) specific to that
  variant. Each sprite variant has an `interface.json` manifest, PNG assets,
  and `ASSETS.md` documenting their original ICN frames. Variants must use the
  actual interface sprites, not only a different color scheme.

## UI layout

- **Interface menu**: Default preserves the original Tk appearance. Roland
  (Good) and Archibald (Evil) load the sprite manifest and PNGs from their own
  directories. Switching destroys the old widgets only after the new manifest
  and images load successfully, cleans up old OLE drop targets, and registers
  targets on the new widgets.
- **Left panel**: drop zone (OS drag-and-drop on Windows, click-to-browse
  everywhere) + listbox of added files (also a drop target on Windows) +
  buttons (Add files, Add folder, Remove selected, Clear all).
- **Right panel**: radio buttons for output format (All, H3M, FH2M, MAP) +
  output directory picker + Convert button + scrolling log.
- **Roland/Archibald**: the same two panels with a sprite header, Heroes logo,
  Good/Evil interface icon, stone-textured ornate drop zone, section frames,
  and released/pressed sprite buttons. Their manifests contain only supporting
  fonts and colors needed for text legibility; the distinguishing artwork is
  in the variant's PNG files.
- Run with: `python src/ironfist/default/app.py` from the repo root.

## Platform notes

- **Windows**: full drag-and-drop from Explorer onto the drop zone or the
  file list in every interface. The sprite drop zone registers its Tk canvas
  with the same OLE `IDropTarget` implementation. Directories are walked
  recursively for supported map files.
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

