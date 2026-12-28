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
- `default/` — the first UI variant (tkinter, two-panel layout).
  - `app.py` — main application. Left panel: drop zone + file list.
    Right panel: format selector, output directory, convert button, log.
- `<variant>/` — one subdirectory per personalized interface, containing all
  visual elements (styles, themes, layouts, assets) specific to that variant.

## UI layout (default variant)

- **Left panel**: clickable drop zone (browse files or folders) + listbox of
  added files + buttons (Add files, Add folder, Remove selected, Clear all).
- **Right panel**: radio buttons for output format (All, H3M, FH2M, MAP) +
  output directory picker + Convert button + scrolling log.
- Run with: `python src/ironfist/default/app.py` from the repo root.

## Known limitations

- tkinter (standard library) has no native OS-level file drag-and-drop.
  The drop zone currently supports click-to-browse only. True DnD would
  require platform-specific code (e.g. ctypes/WM_DROPFILES on Windows)
  or an external library.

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

