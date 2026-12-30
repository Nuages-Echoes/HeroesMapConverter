# HeroesMapConverter
Tool used to convert maps from different Heroes of Might and Magic. Objective first is to be able to convert maps to Olden Era, and then to other Heroes games.

File AGENTS.md will give you links to the projects I had the AI use to understand how to parse the map files.
I am using this project as test for vibe coding, so bug may abound.

How it works :
- the project reads the files in the `input/` directory (`.h3m`, `.fh2m`, `.mp2`/`.mx2`, `.map`)
- each file is parsed to a detailed JSON stored in the `outputjson/` directory
- the detailed JSON is converted to a common unified JSON stored in the `outputunified/` directory
- the unified JSON is then converted to each target format and written to the `output/` directory (`.h3m`, `.fh2m` and `.map` by default; use `--target h3m|fh2m|map` to pick a single one)
- Olden Era `.map` files are parsed by `hommoedecoder.py` into `outputjson/`, converted to the unified JSON in `outputunified/`, and regenerated as-is into `output/`; H2/H3 maps are also converted to `.map` via `unified_to_hommoe()` (which turns H2/H3 events and daily events into Olden Era quest triggers)

Why all the bother ?
Because by using the unified JSON format, a map from any supported Heroes game can be converted to any other through the common JSON file, instead of writing a direct converter for every pair of formats (heroesX -> heroesY).

## Usage

Run from the repository root:

```bash
python src/main.py                  # convert every map in input/ to .h3m, .fh2m and .map
python src/main.py --target fh2m    # convert only to fheroes2 (.fh2m) maps
python src/main.py --target map     # convert only to Olden Era (.map) maps
python src/verify_roundtrip.py      # check that each output/ file round-trips with its input/
python src/oe_loop_check.py         # full loop input -> .map (Olden Era) -> original format, with the lost-object-types report (outputs in outputloop/)
python src/test_mp2decoder.py       # test MP2 parser with synthetic files
python src/test_mp2_unified.py      # test MP2 -> unified conversion
```

Note: `.mp2`/`.mx2` (original Heroes II) files are **input-only** — they are
parsed by `mp2decoder.py` and converted to the unified format, then output as
`.fh2m`/`.h3m`/`.map`. There is no MP2 writer. See
`docs/specs/mp2_description.english.txt` for the format specification.

Layout: Python code in `src/`, runtime data tables (JSON correspondences) in `data/`, format specs and notes in `docs/` (`docs/specs/`, `docs/notes/`, `docs/reports/`, `docs/inventories/`).

See [docs/notes/progress.md](docs/notes/progress.md) for a description of the current inputs, outputs and pipeline, and the `docs/specs/*_description.english.txt` files for the binary and JSON format specifications.

## UI (ironfist)

There is an experimental desktop UI in `src/ironfist/`, built with tkinter (standard library only, nothing to install).

Launch it from the repository root:

```bash
python src/ironfist/default/app.py
```

- **Left panel**: drag and drop map files or folders onto the drop zone (Windows only), or click it / use the buttons to browse. Folders are scanned recursively for `.h3m`, `.fh2m`, `.mp2` and `.map` files.
- **Right panel**: pick the output format (All, Heroes 3 `.h3m`, fheroes2 `.fh2m`, Olden Era `.map`), choose the output directory, then click **Convert**. Results show up in the log at the bottom.

Drag-and-drop currently works on Windows only (OLE API through `ctypes`); on Linux/macOS use click-to-browse. To build your own interface variant, read `src/ironfist/UIrules.md` first — each variant gets its own subdirectory in `src/ironfist/`.

## FAQ

- Can I help ?
Yes you can, it's a pet project feel free to modify or clone it. Just don't sell it or make money out of it.

- Known Limitations
Converting maps with subterranean map to H2 ends in failure (no underground in H2)
Neutral heroes from H3 disappear in H2 maps (no neutral heroes in the game)
Gates and Gatekeepers are dropped in Olden Era
More info on limitations in the `docs/specs/*_description.english.txt` files.
H2/H3 objects with no Olden Era equivalent are listed in `docs/reports/no_olden_era_equivalent.english.txt`
(OE object correspondence table: `data/oe_object_correspondence.json`).
