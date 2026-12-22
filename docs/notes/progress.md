# Progress.md — Fonctionnement actuel de HeroesMapConverter

Document décrivant l'état actuel du projet (branche `main`, commit `a3880e8`) :
quelles sont les entrées, les sorties, et ce qui se passe entre les deux.

## Objectif

Outil en ligne de commande (Python, sans UI) qui convertit des cartes entre
jeux *Heroes of Might and Magic*. Le passage par un format JSON unifié doit
permettre à terme de convertir n'importe quel format vers n'importe quel autre
(premier objectif : Olden Era / fheroes2, puis d'autres jeux Heroes).

## Entrées

`main.py` scanne le dossier `input/` et traite tout fichier dont l'extension
est `.h3m`, `.fh2m`, `.mp2`, `.mx2` ou `.map` (par ordre alphabétique). Quatre formats
binaires sont supportés :

- **H3M (Heroes III)** — fichier gzip ; les variantes d'en-tête RoE (`0x0E`),
  AB (`0x15`) et SoD (`0x1C`) sont reconnues. Parsing : `h3decoder.parse_h3m()`.
- **FH2M (fheroes2)** — magic `h2map\0`, versions de format 2 à 13 ; entiers
  en big-endian ; paramètres de base en clair, puis une unique section
  compressée zlib. Parsing : `h2decoder.parse_fh2m()`.
- **MP2 / MX2 (Heroes II original)** — magic `0x5C000000`, entiers en
  little-endian, non compressé ; tailles fixes (36/72/108/144) ; modèle
  tuile + addons. Parsing : `mp2decoder.parse_mp2()`. **Entrée uniquement** —
  pas d'écriture MP2 ; la sortie se fait en `.fh2m`/`.h3m`/`.map`.
  Spécification : `docs/specs/mp2_description.english.txt`.

Cartes de référence embarquées dans `input/` : 1 carte `.h3m` (`all for one`),
4 cartes H2 (`4_dimensions.fh2m`, `5Kings1Ring.fh2m`, `Full Backpack.fh2m`,
`Tetra_conflict.fh2m`) et 2 cartes Olden Era : `olden_era_template.map`
(vrai échantillon, version 0.80.47, séparateur `05 00`, 3 blocs, copié depuis
les références locales `src-tauri/resources/template.map` de map-editor-json-tool)
et `synthetic_oemap_4blocks.map` (carte synthétique générée par
`hommoedecoder.write_hommoe` pour couvrir la variante `0d 00` / 4 blocs, aucun
échantillon 0.82.08 public n'étant disponible).

## Fonctionnement entre les deux (pipeline)

Pour chaque fichier de `input/`, `src/main.py` applique trois étapes :

1. **Binaire → JSON détaillé.** `parse_h3m()`, `parse_fh2m()` ou `parse_hommoe()` produit un
   dictionnaire fidèle au format source, écrit dans `outputjson/<nom>.json`.
   Les schémas de ces JSON sont documentés dans `docs/specs/h3m_json_description.english.txt`
   et `docs/specs/h2m_json_description.english.txt` (les formats binaires eux-mêmes dans
   `docs/specs/h3m_description.english.txt` et `docs/specs/h2m_description.english.txt`).
2. **JSON détaillé → JSON unifié.** `unified.convert_to_unified()` normalise la
   carte vers un schéma commun (`convert_h3m_to_unified()` /
   `convert_fh2m_to_unified()`), écrit dans `outputunified/<nom>.json`. Schéma
   documenté dans `docs/specs/heroes_json_description.english.txt`, exemple dans
   `data/example_unified.json`. Les identifiants spécifiques à chaque jeu (monstres,
   artefacts, sorts, héros, villes, mines, objets de paysage…) sont traduits
   via les tables de `src/correspondence.py`, dont les équivalences sont listées
   dans `docs/specs/heroes_field_correspondence.english.txt`.
3. **JSON unifié → formats cibles.** `convert_from_unified()` produit `.h3m`, `.fh2m`
   et `.map` (`unified_to_hommoe()` : les événements H2/H3 deviennent des quêtes
   Olden Era avec déclencheurs `ObjectInteractionAfter`/`StartTurn`). Pour les
   sources `.map`, le JSON unifié est produit (`convert_hommoe_to_unified`) mais la
   carte binaire est régénérée depuis le JSON détaillé dans `output/<nom>.map`. Pour les autres sources, le JSON unifié est relu, puis
   `convert_from_unified()` le retransforme en structure propre à chaque jeu
   (`unified_to_h3m()` / `unified_to_fh2m()`) et `write_h3m()` / `write_fh2m()`
   sérialisent le binaire dans `output/`. Par défaut, chaque carte est produite
   dans **les deux** formats (`<nom>.h3m` et `<nom>.fh2m`) ; l'option
   `--target h3m|fh2m` restreint la conversion à une seule cible.

En résumé :

```
input/*.{h3m,fh2m,mp2}
   → outputjson/<nom>.json     (JSON détaillé, fidèle au format source)
   → outputunified/<nom>.json  (JSON unifié, commun aux deux jeux)
   → output/<nom>.h3m + output/<nom>.fh2m   (cartes régénérées/converties)
```

## Sorties

- `outputjson/<nom>.json` — représentation détaillée du fichier source
  (dossier créé à l'exécution, non versionné).
- `outputunified/<nom>.json` — format unifié commun (idem).
- `output/<nom>.h3m` et `output/<nom>.fh2m` — cartes produites dans les deux
  formats, régénérées à chaque exécution (le dossier n'est plus versionné :
  seul `.gitkeep` y est suivi).

## Vérification

- Plus de CI (le workflow GitHub Actions a été retiré) : vérifications manuelles —
  `python -m compileall` sur les modules de `src/`, `python src/main.py`, contrôle de la
  présence de chaque JSON dans `outputjson/`, puis `python src/verify_roundtrip.py`.
- `src/verify_roundtrip.py` : pour chaque carte, compare `parse(input)` et
  `parse(output)` de la même extension — égalité binaire quand c'est possible,
  sinon égalité du contenu logique (section zlib décompressée pour fh2m,
  contenu gzip décompressé pour h3m) et des structures parsées.
- `src/make_variant.py` : outil de test qui génère des variantes `.h3m` d'une carte
  convertie (ex. suppression de classes d'objets) à partir de
  `outputunified/<nom>.json`, pour isoler des problèmes de chargement.
- `src/oe_loop_check.py` : boucle complète input → `.map` (Olden Era) → format
  d'origine (sorties dans `outputloop/`), avec le rapport des types d'objets
  perdus au passage ; les objets sans équivalent OE sont listés dans
  `docs/reports/no_olden_era_equivalent.english.txt`.

## Points de fonctionnement notables

- Conversion fh2m → h3m des tuiles côtières, routes et rivières : les sprites
  (bordures de mer, routes, rivières) sont choisis via les tables
  `data/coastal_link.json`, `data/road_link.json` et `data/river_link.json`, apprises des
  cartes de référence `input/*.h3m` et documentées dans
  `docs/notes/coastal_tiles_h2_h3.md` (Tableau 3, référencé par les commentaires
  de `src/unified.py`).
- Pour les sources fh2m, la ville principale d'un joueur est pointée sur la
  case d'entrée de la ville.
- Événements temporisés h3m (table globale en fin de fichier, après les
  objets) : parsés dans la section `Events` du JSON détaillé
  (`h3decoder.parse_h3m_events`, détection robuste de l'offset de la table)
  et remontés dans `dailyEvents` du JSON unifié (champ `name` renseigné,
  `firstOccurrenceDay` rendu 1-based comme en fh2m) ; `unified_to_h3m()`
  reconstruit la table (re-encodage octet-identique vérifié sur
  `all for one.h3m`, RoE : pas d'octet applies-to-human avant SoD).
- Limites connues (README) : une carte H3 avec souterrain ne peut pas être
  convertie en H2 (pas de souterrain en H2) ; les héros neutres H3 disparaissent
  dans les cartes H2.
- Boucle complète vers Olden Era (`src/oe_loop_check.py`) : les objets H2/H3 sont
  résolus en classe h3m puis en sid OE via `data/oe_object_correspondence.json`
  (copie normalisée de la référence locale : `resolveObjectSid`, tables scène/biome,
  suppléments 155/158) ; au retour, le sid retrouve son groupe/index h3m/fh2m
  (index de représentation pour la décoration). Monstres : `propSquads` /
  `propRandomSquads` via les équivalents d'unités ; routes/rivières restent dans la
  couche terrain. Les types sans équivalent OE sont dans
  `docs/reports/no_olden_era_equivalent.english.txt`.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `src/main.py` | CLI et orchestration du pipeline (input → outputjson → outputunified → output) |
| `src/h2decoder.py` | lecture/écriture binaire `.fh2m` (big-endian, zlib) |
| `src/mp2decoder.py` | lecture binaire `.mp2` / `.mx2` (little-endian, non compressé, Heroes II original) |
| `src/h3decoder.py` | lecture/écriture binaire `.h3m` (gzip, RoE/AB/SoD) |
| `src/hommoedecoder.py` | lecture/écriture binaire `.map` (Olden Era : gzip, blocs JSON préfixés par varint LEB128) |
| `src/unified.py` | conversions vers/depuis le JSON unifié |
| `src/correspondence.py` | tables de correspondance H2 ↔ H3 (ID et noms) |
| `src/verify_roundtrip.py` | vérification aller-retour parse → convert → write → parse |
| `src/make_variant.py` | génération de variantes de test |
| `src/oe_loop_check.py` | boucle complète input → `.map` → format d'origine + rapport des pertes |
| `data/oe_object_correspondence.json` | correspondance objets h3m → sid Olden Era (référence locale `map-editor-json-tool`) |
| `docs/reports/no_olden_era_equivalent.english.txt` | objets H2/H3 sans équivalent Olden Era |
| `docs/specs/*_description.english.txt`, `docs/specs/heroes_field_correspondence.english.txt` | spécifications des formats binaires, des JSON et des équivalences de valeurs (`hommoe_*` pour Olden Era) |
| `data/coastal_link.json`, `data/road_link.json`, `data/river_link.json` | tables de lien H2→H3 apprises des cartes de référence (côtes, routes, rivières) |
| `docs/notes/coastal_tiles_h2_h3.md` | doc du lien tuiles côtières H2→H3 (Tableau 3) |
