import argparse
import json
import os

from h2decoder import parse_fh2m, write_fh2m
from h3decoder import parse_h3m, write_h3m
from mp2decoder import parse_mp2
import shutil

from hommoedecoder import parse_hommoe, write_hommoe, write_hommoe_sidecar
from unified import convert_to_unified, convert_from_unified

INPUT_DIR = "input"
OUTPUT_DIR = "output"
OUTPUT_JSON_DIR = "outputjson"
OUTPUT_UNIFIED_DIR = "outputunified"

SKIP_DISPLAY_KEYS = {"Surface Map", "Underground Map", "Objects"}

FH2M_EXTENSIONS = (".fh2m",)
MP2_EXTENSIONS = (".mp2", ".mx2")
H2_EXTENSIONS = FH2M_EXTENSIONS + MP2_EXTENSIONS
OE_EXTENSIONS = (".map",)
MAP_EXTENSIONS = (".h3m",) + H2_EXTENSIONS + OE_EXTENSIONS


def write_target(unified_data, target_game, base_name):
    """Convertit le JSON unifié vers le format cible et écrit le fichier.

    Retourne le chemin du fichier écrit, ou None avec un message
    d'erreur affiché.
    """
    map_data = convert_from_unified(unified_data, target_game)

    if target_game == "fh2m":
        output_path = os.path.join(OUTPUT_DIR, f"{base_name}.fh2m")
        write_fh2m(map_data, output_path)
        print(f"FH2M file written to {output_path}")
    elif target_game == "hommoe":
        output_path = os.path.join(OUTPUT_DIR, f"{base_name}.map")
        write_hommoe(map_data, output_path)
        print(f"HOMMOE file written to {output_path}")
        sidecar = write_hommoe_sidecar(map_data, output_path)
        if sidecar:
            print(f"HOMMOE sidecar written to {sidecar}")
    else:
        output_path = os.path.join(OUTPUT_DIR, f"{base_name}.h3m")
        write_h3m(map_data, output_path)

    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Convertit les cartes Heroes vers le format unifié puis vers tous les formats cibles.")
    parser.add_argument("--target", choices=["h3m", "fh2m"], default=None,
                        help="Format cible unique de la conversion. Par défaut, "
                             "toutes les cartes sont converties vers les deux formats (H2 et H3).")
    parser.add_argument("--overlap-filter", choices=["auto", "on", "off"], default="auto",
                        help="Filtre de chevauchement des footprints pour la conversion OE. "
                             "auto: activé pour MP2 uniquement (défaut). "
                             "on: activé pour toutes les sources. "
                             "off: désactivé pour toutes les sources.")
    args = parser.parse_args()

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_JSON_DIR, exist_ok=True)
    os.makedirs(OUTPUT_UNIFIED_DIR, exist_ok=True)

    map_files = sorted(f for f in os.listdir(INPUT_DIR) if f.lower().endswith(MAP_EXTENSIONS))

    if not map_files:
        print(f"Aucun fichier .h3m, .fh2m, .mp2 ou .map trouvé dans le dossier '{INPUT_DIR}'.")
        return

    for file_name in map_files:
        map_file_path = os.path.join(INPUT_DIR, file_name)
        print(f"\n=== Conversion de '{file_name}' ===")

        try:
            # Étape 1 : lecture de la carte et écriture du JSON dans le dossier outputjson
            is_fh2m_map = file_name.lower().endswith(FH2M_EXTENSIONS)
            is_mp2_map = file_name.lower().endswith(MP2_EXTENSIONS)
            is_h2_map = is_fh2m_map or is_mp2_map
            is_oe_map = file_name.lower().endswith(OE_EXTENSIONS)
            if is_mp2_map:
                result = parse_mp2(map_file_path)
            elif is_fh2m_map:
                result = parse_fh2m(map_file_path)
            elif is_oe_map:
                result = parse_hommoe(map_file_path)
            else:
                result = parse_h3m(map_file_path)

            base_name = os.path.splitext(file_name)[0]
            json_file_path = os.path.join(OUTPUT_JSON_DIR, f"{base_name}.json")
            with open(json_file_path, "w", encoding="utf-8") as json_file:
                json.dump(result, json_file, indent=4, ensure_ascii=False)
            print(f"JSON écrit dans '{json_file_path}'")

            if is_oe_map:
                # Olden Era (.map) maps go through the unified JSON like the
                # other formats; the binary output is still regenerated from
                # the detailed JSON. Cross-format conversion (.map -> h3m/fh2m)
                # is NOT supported: the h3m object encoder and fh2m writer
                # assume fh2m-style object indices and castleMetadata, which
                # hommoe sources don't have (they use sequential indices and
                # OE properties for ownership). Enabling it produces files
                # that crash the game on load.
                unified_result = convert_to_unified(result, "hommoe")
                unified_file_path = os.path.join(OUTPUT_UNIFIED_DIR, f"{base_name}.json")
                with open(unified_file_path, "w", encoding="utf-8") as json_file:
                    json.dump(unified_result, json_file, indent=4, ensure_ascii=False)
                print(f"JSON unifié écrit dans '{unified_file_path}'")
                output_path = os.path.join(OUTPUT_DIR, f"{base_name}.map")
                write_hommoe(result, output_path)
                # The scenario sidecar .json is the editor's own file, kept
                # verbatim when the input has one (the game ignores it; it
                # only needs to match the input byte-for-byte); otherwise
                # it is regenerated from block 4, when it has content.
                input_sidecar = os.path.splitext(map_file_path)[0] + ".json"
                output_sidecar = os.path.splitext(output_path)[0] + ".json"
                if os.path.exists(input_sidecar):
                    shutil.copyfile(input_sidecar, output_sidecar)
                    print(f"HOMMOE sidecar copied verbatim to {output_sidecar}")
                else:
                    sidecar = write_hommoe_sidecar(result, output_path)
                    if sidecar:
                        print(f"HOMMOE sidecar written to {sidecar}")
                print(f"HOMMOE file written to {output_path}")
                continue

            # Étape 1b : conversion au format unifié dans le dossier outputunified
            if is_mp2_map:
                source_game = "mp2"
            elif is_fh2m_map:
                source_game = "fh2m"
            else:
                source_game = "h3m"
            unified_result = convert_to_unified(result, source_game)
            unified_file_path = os.path.join(OUTPUT_UNIFIED_DIR, f"{base_name}.json")
            with open(unified_file_path, "w", encoding="utf-8") as json_file:
                json.dump(unified_result, json_file, indent=4, ensure_ascii=False)
            print(f"JSON unifié écrit dans '{unified_file_path}'")

            # Étape 2 : lecture du JSON unifié et écriture des fichiers cibles
            with open(unified_file_path, "r", encoding="utf-8") as json_file:
                unified_data = json.load(json_file)

            # Inject the overlap filter option if explicitly set via CLI
            if args.overlap_filter != "auto":
                if "options" not in unified_data:
                    unified_data["options"] = {}
                unified_data["options"]["overlapFilter"] = (
                    args.overlap_filter == "on"
                )

            if args.target is not None:
                targets = [{"map": "hommoe"}.get(args.target, args.target)]
            elif is_mp2_map:
                # MP2 is input-only: convert to fh2m, h3m and hommoe
                targets = ["h3m", "fh2m", "hommoe"]
            else:
                targets = ["h3m", "fh2m", "hommoe"]

            for target_game in targets:
                try:
                    write_target(unified_data, target_game, base_name)
                except Exception as e:
                    print(f"Erreur lors de la conversion de '{file_name}' "
                          f"vers {target_game.upper()}: {e}")
        except Exception as e:
            print(f"Erreur lors de la conversion de '{file_name}': {e}")
            continue


if __name__ == "__main__":
    main()
