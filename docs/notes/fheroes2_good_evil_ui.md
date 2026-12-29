# fheroes2 Good/Evil interface assets (1.1.19)

Source: [fheroes2 release 1.1.19](https://github.com/ihhub/fheroes2/releases/tag/1.1.19), commit `9efe2c0e9c28559e0f93430e39ad9878e007b710`.

The second interface style is called **Evil** in the source, not “Bad”. A source-wide scan found 79 direct Good/Evil ICN pairs; the tables below cover the option itself, the main adventure HUD, and common dialogs.

## Selecting the theme

- `InterfaceType` has three values: `GOOD`, `EVIL`, and `DYNAMIC` ([settings.h:69-75](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/system/settings.h#L69-L75)).
- The **Interface Type** option is in Interface Settings. Clicking it cycles **Dynamic → Good → Evil → Dynamic** ([dialog_interface_settings.cpp:231-234](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/dialog/dialog_interface_settings.cpp#L231-L234), [settings.cpp:1057-1069](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/system/settings.cpp#L1057-L1069)).
- Dynamic uses the Evil theme for an evil-race human player and Good otherwise; AI turns retain the last human player's theme ([settings.cpp:1014-1054](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/system/settings.cpp#L1014-L1054)).
- `fheroes2.cfg` stores `interface type = good`, `evil`, or `dynamic` ([settings.cpp:505-515](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/system/settings.cpp#L505-L515)).

### Option icons

`drawInterfaceType()` uses these frames from `SPANEL.ICN` ([ui_option_item.cpp:101-122](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/gui/ui_option_item.cpp#L101-L122)):

| Value | ICN | Frame/index |
|---|---|---:|
| Dynamic | `SPANEL.ICN` | 15 |
| Good | `SPANEL.ICN` | 16 |
| Evil | `SPANEL.ICN` | 17 |

The filename mapping is in [icn.cpp:166](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/agg/icn.cpp#L166).

## Main in-game elements

| Element | Good asset | Evil asset | Source |
|---|---|---|---|
| Adventure command buttons: Next Hero, Hero Movement, Kingdom, Spell, End Turn, Adventure, File, System | `ADVBTNS.ICN` | `ADVEBTNS.ICN` | [interface_buttons.cpp:61-69](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/gui/interface_buttons.cpp#L61-L69) |
| Adventure borders and window scrollbars | `ADVBORD.ICN` | `ADVBORDE.ICN` | [interface_border.cpp:121](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/gui/interface_border.cpp#L121), [ui_window.cpp:402](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/gui/ui_window.cpp#L402) |
| Status-panel stone background | `STONBACK.ICN` | `STONBAKE.ICN` | [interface_status.cpp:114](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/gui/interface_status.cpp#L114) |
| Day/week/month indicator | `SUNMOON.ICN` | `SUNMOONE.ICN` | [interface_status.cpp:262-280](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/gui/interface_status.cpp#L262-L280) |
| Radar logo | `HEROLOGO.ICN` | `HEROLOGE.ICN` | [interface_radar.cpp:234](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/gui/interface_radar.cpp#L234) |
| Control-panel buttons | `CPANEL.ICN` | `CPANELE.ICN` | [game_assets.cpp:1027-1050](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/game/game_assets.cpp#L1027-L1050) |
| Adventure-panel background | `APANEL.ICN` | `APANELE.ICN` | [game_assets.cpp:1600](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/game/game_assets.cpp#L1600) |
| Settings small buttons | `SPANBTN.ICN` | `SPANBTNE.ICN` | [game_assets.cpp:1049-1050](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/game/game_assets.cpp#L1049-L1050) |

The original filename mappings for these assets are collected in [icn.cpp:47-49](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/agg/icn.cpp#L47-L49), [icn.cpp:82](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/agg/icn.cpp#L82), and [icn.cpp:163-170](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/agg/icn.cpp#L163-L170).

## Common dialog elements

| Element | Good asset | Evil asset | Source |
|---|---|---|---|
| Hero dialog background | `HEROEXTG.ICN` | `HEROEXTE.ICN` | [heroes_dialog.cpp:115](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/heroes/heroes_dialog.cpp#L115) |
| Army dialog | `VIEWARMY.ICN` | `VIEWARME.ICN` | [dialog_armyinfo.cpp:524-527](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/dialog/dialog_armyinfo.cpp#L524-L527) |
| Marketplace | `TRADPOST.ICN` | `TRADPOSE.ICN` | [dialog_marketplace.cpp:124](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/dialog/dialog_marketplace.cpp#L124) |
| Game-information background | `SCENIBKG.ICN` | `SCENIBKG_EVIL` | [dialog_gameinfo.cpp:92-104](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/dialog/dialog_gameinfo.cpp#L92-L104) |
| Random-map generator background | `STONEBAK.ICN` | `STONEBAK_EVIL` | [dialog_random_map_generator.cpp:94-102](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/dialog/dialog_random_map_generator.cpp#L94-L102) |
| File-dialog list and scrollbar | `CELLWIN` / `SCROLL` | `CELLWIN_EVIL` / `SCROLLE` | [dialog_selectfile.cpp:383-389](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/dialog/dialog_selectfile.cpp#L383-L389), [dialog_resolution.cpp:227-235](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/dialog/dialog_resolution.cpp#L227-L235) |
| Editor command panel | `EDITBTNS` | `EDITBTNS_EVIL` | [editor_interface_panel.cpp:339](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/editor/editor_interface_panel.cpp#L339) |

Many buttons use explicit enum pairs such as `BUTTON_SMALL_OKAY_GOOD` / `BUTTON_SMALL_OKAY_EVIL`, `BUTTON_SMALL_CANCEL_GOOD` / `BUTTON_SMALL_CANCEL_EVIL`, `BUTTON_SMALL_YES_GOOD` / `BUTTON_SMALL_YES_EVIL`, and `BUTTON_SMALL_NO_GOOD` / `BUTTON_SMALL_NO_EVIL`.

## Generated Evil variants and colors

Not every Evil asset is a separate file. fheroes2 also recolors Good sprites with two 256-entry palettes:

- `GOOD_TO_EVIL_INTERFACE` and `GOOD_TO_EVIL_BUTTON` are declared in [pal.h:41-42](https://github.com/ihhub/fheroes2/blob/1.1.19/src/engine/pal.h#L41-L42); their tables are in [pal.cpp:130-151](https://github.com/ihhub/fheroes2/blob/1.1.19/src/engine/pal.cpp#L130-L151).
- `convertToEvilButtonBackground()` applies the button palette to released and pressed Good sprites ([game_assets.cpp:536-543](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/game/game_assets.cpp#L536-L543)).
- Okay/Cancel and several other generated buttons use these conversions in [game_assets.cpp:1020-1050](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/game/game_assets.cpp#L1020-L1050) and [game_assets.cpp:2298-2389](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/game/game_assets.cpp#L2298-L2389).
- Generated button fill colors are Good released `(216, 184, 152)`, Good pressed `(184, 136, 96)`, Evil released `(180, 180, 180)`, and Evil pressed `(144, 144, 144)` ([game_assets.cpp:520-528](https://github.com/ihhub/fheroes2/blob/1.1.19/src/fheroes2/game/game_assets.cpp#L520-L528)).

The source repository contains the code and ICN filename mappings, but no `.icn` image files. The images themselves come from the original Heroes II game data.
