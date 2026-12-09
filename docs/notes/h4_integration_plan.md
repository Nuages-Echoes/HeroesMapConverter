# H4 integration plan — parsing Heroes IV maps and converting them to Olden Era

Goal: teach HeroesMapConverter to read Heroes of Might and Magic IV scenario
files and convert them to Olden Era `.map` files through the existing unified
JSON pipeline.

## Where the H4 format knowledge lives

This repo currently has **no** H4 format documentation. The authoritative
source is the ReHoMM4 project ([evilHazzarD/ReHoMM4](https://github.com/evilHazzarD/ReHoMM4)):

- `h4/src/` in ReHoMM4 is mostly the porting layer (UI, install, random-map
  UI); the game logic is **not** there.
- The real decompiled Heroes IV code — including scenario/map loading,
  terrain, objects, heroes, towns, quests — is in the git submodule
  `third_party/game-recomp`, i.e. [GameRecomp/HoMM4Recomp](https://github.com/GameRecomp/HoMM4Recomp).
- ReHoMM4's own `converter/` (Rust + JS) only repackages game *assets* for
  verified GOG builds (see `converter/h4/game.toml`); it is not a map parser.

So step 0 of the integration is studying the map/scenario loaders in
HoMM4Recomp (adventure-map reader, object placement, script/event VM) and
turning them into a written spec, the same way the H3 spec
(`docs/specs/h3m_description.english.txt`, originally from h3m2json) was
produced.

## Steps

1. **Format research and spec.**
   - Read the H4 scenario/campaign file loaders in HoMM4Recomp (binary layout,
     compression, version differences between H4, Equilibris/Gathering Storm
     and Winds of War).
   - Write `docs/specs/h4m_description.english.txt` (binary format) and
     `docs/specs/h4m_json_description.english.txt` (detailed JSON schema),
     mirroring the existing `h3m_*` spec files.

2. **Decoder.**
   - Add `src/h4decoder.py` with `parse_h4m()` (standard library only:
     `struct`, `zlib`, `gzip`, per `AGENTS.md`), producing the detailed JSON
     written to `outputjson/<name>.json`, plus a matching writer for
     round-trip verification.
   - decoder will work in order on terrain/river/road tiles, landscape items, 
     towns and mines, heroes, dwellings, resources, artefact, roaming creatures, 
     other items and finally events 

3. **Pipeline wiring.**
   - Extend `src/main.py` to accept the H4 file extensions in `input/` and
     route them through `parse_h4m()` → unified JSON → outputs.
   - Add `convert_h4_to_unified()` in `src/unified.py`, following the pattern
     of `convert_h3_to_unified()` / `convert_hommoe_to_unified()`.

4. **Field and object mapping.**
   - Map in order terrain/river/road tiles, landscape items, 
     towns and mines, heroes, dwellings, resources, artefact, roaming creatures, 
     other items and finally events onto the unified JSON schema.
   - Extend the runtime tables in `data/` (`oe_object_correspondence.json`,
     `oe_object_footprints.json`, etc.) with H4 object IDs and their Olden
     Era equivalents.

5. **Olden Era output.**
   - Reuse the existing `unified_to_hommoe()` path; H4-specific concepts
     (karma, town alignment, per-town mage guilds, H4 quests/scripts) need
     either an OE equivalent or an explicit, documented drop listed in
     `docs/reports/no_olden_era_equivalent.english.txt`.

6. **Verification.**
   - Add a real H4 map to `input/` (per `AGENTS.md`, sample maps must come from
     the user — none are available in the repo yet).
   - Make `python src/verify_roundtrip.py` pass for H4 (parse(input) ==
     parse(output)) and run `python src/oe_loop_check.py` for the
     H4 → `.map` loop.

7. **Docs and housekeeping.**
   - Update `README.md`, `docs/notes/progress.md` and `AGENTS.md` to list H4
     as a supported input format.

## Known open questions

- Which H4 file variants to support first (single scenario vs `.h4c`
  campaigns, Equilibris vs Winds of War versions).
- How much of the H4 event/script system can be expressed as OE quest
  triggers (same problem already solved for H2/H3 events).
- Sample H4 maps are needed for testing; none are bundled with this repo.
