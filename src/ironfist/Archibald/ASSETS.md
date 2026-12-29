# Archibald interface assets

These PNG files are extracted from the user-supplied Heroes II `Evil` interface resources, not recolored Tk themes.

- `header.png`, `drop.png`, `section.png`: `STONBAKE.ICN` frame 0 textured with the ornate `ADVBORDE.ICN` frame 0 border.
- `logo.png`: `HEROLOGE.ICN` frame 0, subsampled 2×.
- `interface.png` and the drop-zone icon: `SPANEL.ICN` frame 17.
- `button*.png`: `ADVEBTNS.ICN` frames 2 and 3. The original icon centers are cleared using the same rectangles as fheroes2's `EMPTY_INTERFACE_BUTTON_GOOD`/`EMPTY_INTERFACE_BUTTON_EVIL` construction, then the original borders and centers are 9-slice resized.

Source archive: `HEROES2.AGG`, SHA-256 `7a11c86db8ec8fbf19d810c1f7ebf9d8520f63fbdc42d6f51f7538654004315d`.
Palette: `KB.PAL`, with 6-bit channels expanded by `value << 2` as in fheroes2.
The archives are not bundled; only the interface PNGs needed by this variant are included.
