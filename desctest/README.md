# Description-display test variants (HEROES.MP2 -> Olden Era)

Four variants of the converted HEROES map, each isolating one hypothesis for
why the scenario description does not show in-game while the name does.
All four have distinct titles and fresh map hashes, so they can all sit in
the map folder at the same time next to the original HEROES.map.

Copy the .map files into the same folder where you put HEROES.map, start the
game, open the map list, and select each variant to see its details screen.

| File | Title in list | What it tests |
|------|---------------|----------------|
| HEROES_V1.map | Heroes V1 | Adds `descBlocks` (same structure as stock maps Beltway/Broken_Alliance) with the description as literal text in the `text` row. Localization flags unchanged (False), version 0.72.30. |
| HEROES_V2.map | Heroes V2 | Same as V1, but `descFromLocalization` / `mapDescFromLoc` set to True. |
| HEROES_V3.map | Heroes V3 | No `descBlocks`; only `descFromLocalization` / `mapDescFromLoc` set to True. |
| HEROES_V4.map | Heroes V4 | Same as V1, but container version bumped 0.72.30 -> 0.82.08. |

How to read the results:

- V1 shows the description -> emitting `descBlocks` with literal text is the fix.
- V2 shows it but V1 does not -> the localization flags gate the `descBlocks` text row.
- V3 shows it -> the flags alone were the problem; no `descBlocks` needed.
- V4 shows it but V1 does not -> the old container version (0.72.30) was the blocker.
- Any variant shows `LOC:...` instead of the text -> the game looks the text up
  as a localization SID; the fix then requires shipping a Lang sidecar ZIP.
- None show it -> the mechanism is elsewhere (next suspects: `previewOverride`,
  `mapPreviewSid`, `availableInMultiplayer`).

Note: the non-text rows (win condition, size, difficulty, time, players, tags)
use stock game localization tokens copied from Beltway.map; only the `text`
row carries the HEROES description. Size/players rows were adjusted to the
HEROES map (112x112, 5 players).

`build_variants.py` regenerates all four from `output/HEROES.map` (run
`python src/main.py` first, then `python desctest/build_variants.py` from the
repo root; outputs land in /tmp/desctest).
