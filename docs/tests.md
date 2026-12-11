# Suite de tests

fwsbom-stm32 est testé à deux niveaux :

| Niveau | Où | Ce qu'il vérifie | Durée |
|---|---|---|---|
| Tests unitaires (31) | `tests/test_*.py` | Chaque règle de détection, sur de petites arborescences et des `.map` écrits à la main | < 1 s |
| Tests d'intégration (15 exemples × 9 tests) | `tests/integration/test_stm32_builds.py` | Le SBOM de **vrais firmwares STM32 compilés**, comparé à ce qui est réellement dans le binaire | 1 à 3 min par exemple |

Les tests unitaires ne peuvent pas voir qu'un composant est oublié dans un vrai projet : leurs arborescences
sont inventées. Les tests d'intégration, si.

## Tests d'intégration

### Le principe

Pour chaque exemple officiel de ST, la suite :

1. **récupère le package STM32Cube** de la famille, figé sur une version, en ne téléchargeant que ce qui
   sert à l'exemple (`tools/ci/fetch_cube.py`) ;
2. **compile le projet** avec arm-none-eabi-gcc comme le ferait l'IDE (`tools/ci/build_cubeide.py`). Le
   constructeur lit le `.project` et le `.cproject` : sources, chemins d'include, defines, bibliothèques,
   et le MCU, d'où il déduit le cœur (`-mcpu`), le FPU et l'ABI flottante. Il accepte les projets
   STM32CubeIDE et les anciens projets System Workbench (SW4STM32) ;
3. **génère le SBOM** avec fwsbom, en ligne de commande, comme un utilisateur ;
4. **le compare à deux sources indépendantes de fwsbom** :
   - les **infos DWARF** du `.elf` (`arm-none-eabi-nm -l`) : de quel fichier source vient chaque octet
     placé dans le binaire ;
   - les **fichiers `.d`** du compilateur : chaque en-tête et chaque fichier réellement lu.

Si fwsbom oublie un composant, en invente un, ou se trompe de version, un test échoue.

### Les exemples

15 exemples, 6 familles, 4 cœurs différents. La liste est dans
[`tests/integration/examples.json`](../tests/integration/examples.json), avec le dépôt et la version de
chaque package.

| Exemple | Package | Cœur | Code fournisseur placé | Composants principaux |
|---|---|---|---|---|
| `F4_SSL_Server` | STM32CubeF4 1.29.0 | Cortex-M4F | 215 ko, 277 fichiers | Mbed TLS 2.16.2, lwIP 2.1.2, FreeRTOS 10.3.1, LCD |
| `F4_LwIP_HTTP_Server_Socket_RTOS` | STM32CubeF4 1.29.0 | Cortex-M4F | 143 ko, 201 fichiers | lwIP 2.1.2, FreeRTOS 10.3.1, PHY dp83848 |
| `F4_USBH_DynamicSwitch` | STM32CubeF4 1.29.0 | Cortex-M4F | 70 ko, 109 fichiers | USB Host 3.5.5, FatFs R0.12c |
| `F4_LibJPEG_Decoding` | STM32CubeF4 1.29.0 | Cortex-M4F | 64 ko, 112 fichiers | LibJPEG 8d, FatFs R0.12c |
| `F4_FatFs_USBDisk_MultipleAccess_RTOS` | STM32CubeF4 1.29.0 | Cortex-M4F | 46 ko, 93 fichiers | FatFs, FreeRTOS, USB Host |
| `F4_FatFs_USBDisk` | STM32CubeF4 1.29.0 | Cortex-M4F | 24 ko, 67 fichiers | FatFs, USB Host |
| `F4_HID_Standalone` | STM32CubeF4 1.29.0 | Cortex-M4F | 16 ko, 53 fichiers | USB Device 2.11.6 |
| `F7_LwIP_HTTP_Server_Socket_RTOS` | STM32CubeF7 1.18.0 | Cortex-M7 | 133 ko, 205 fichiers | lwIP 2.1.2, FreeRTOS 10.2.0 (projet SW4STM32) |
| `G0_FatFs_MultiAccess_RTOS` | STM32CubeG0 1.6.3 | Cortex-M0+ (sans FPU) | 37 ko, 73 fichiers | FatFs R0.12c, FreeRTOS 10.3.1 |
| `H7_SSL_Server` | STM32CubeH7 1.13.1 | Cortex-M7 | 305 ko, 343 fichiers | Mbed TLS 2.16.2, lwIP 2.2.1, FreeRTOS 10.6.2 |
| `H7_LibJPEG_Decoding` | STM32CubeH7 1.13.1 | Cortex-M7 | 72 ko, 148 fichiers | LibJPEG 8d, FatFs R0.12c |
| `L4_FatFs_uSD_DMA_RTOS` | STM32CubeL4 1.18.2 | Cortex-M4F | 38 ko, 82 fichiers | FatFs R0.12c, FreeRTOS 10.3.1 |
| `L4_USBD_MSC_Standalone` | STM32CubeL4 1.18.2 | Cortex-M4F | 26 ko, 76 fichiers | USB Device 2.11.5 |
| `U5_Nx_MQTT_Client` | STM32CubeU5 1.9.0 | Cortex-M33 | 140 ko, 508 fichiers | ThreadX 6.4.0, NetX Duo 6.4.0, Wi-Fi mx_wifi |
| `U5_Ux_Device_HID_CDC_ACM` | STM32CubeU5 1.9.0 | Cortex-M33 | 60 ko, 271 fichiers | ThreadX, USBX 6.4.0, USB-PD (bibliothèque précompilée) |

Tous contiennent aussi la HAL, CMSIS-Core, CMSIS Device et le BSP de la carte de leur famille, plus newlib
(et libgcc quand elle est utilisée). Dans les 15 exemples, **100 % des octets de code fournisseur** du
binaire sont couverts par le SBOM. La liste exacte attendue est dans `tests/integration/<exemple>.json`.

### Les tests, pour chaque exemple

| Test | Échoue si… |
|---|---|
| `test_build_outputs` | la compilation n'a pas produit `firmware.elf`, `firmware.map` et les fichiers `.d` |
| `test_expected_file_is_committed` | l'exemple n'a pas encore de fichier de référence (voir « Ajouter un exemple ») |
| `test_sbom_matches_binary_with_depfiles` | avec les fichiers `.d` : du code fournisseur placé dans le binaire n'est couvert par aucun composant, un fichier utilisé par le compilateur n'est couvert par aucun composant, un composant est déclaré présent sans rien livrer, ou la liste diffère de la référence |
| `test_sbom_matches_binary_with_include_estimate` | la même chose, sans fichiers `.d` (fwsbom suit alors les `#include`) |
| `test_cyclonedx_schema` | le fichier CycloneDX n'est pas valide selon le schéma officiel 1.5 |
| `test_cyclonedx_components_and_versions` | les composants ou les versions du **fichier CycloneDX** diffèrent de la référence ; newlib ou libgcc n'ont pas de version |
| `test_cyclonedx_package` | le package STM32Cube de l'exemple (nom et version de `examples.json`) manque |
| `test_cyclonedx_entries_are_consistent` | `bom-ref` en double, dépendances incomplètes, version différente dans le purl ou le CPE, composant non lié gardé malgré `--linked-only`, composant sans preuve (`fwsbom:evidence`) |
| `test_relative_and_absolute_package_path_agree` | `fwsbom cube/F4 ...` et `fwsbom /chemin/absolu/cube/F4 ...` ne donnent pas le même SBOM |

### Bugs trouvés par cette suite

| Trouvé sur | Problème | Corrigé dans |
|---|---|---|
| F4 (chemin relatif) | Avec `fwsbom cubef4 ...`, les composants faits d'en-têtes ou inclus (CMSIS, BSP Common, Fonts) disparaissaient du SBOM | 0.4.0+stm32.3 |
| H7, L4, G0 | Version du package fausse sur les versions correctives : `Patch="FW.H7.1.13.1"` était ignoré, le SBOM disait 1.13.0 | 0.4.0+stm32.4 |
| U5 | Release notes récentes en minuscule (`v1.2.2 / 21-Jan-2022`) : la version du compilateur IAR (`V8.32.3`) était lue à la place | 0.4.0+stm32.4 |
| U5 | Eclipse ThreadX USBX non détecté (8 ko non attribués) ; FileX et LevelX ajoutés au passage | 0.4.0+stm32.4 |
| U5 | Bibliothèque USB-PD de ST absente ; son archive précompilée `USBPDCORE_*.a` apparaissait comme un fichier anonyme | 0.4.0+stm32.4 |

### Lancer la suite en local

Il faut Linux (ou WSL) avec arm-none-eabi-gcc, git et Python 3.9+.

```bash
sudo apt-get install gcc-arm-none-eabi libnewlib-arm-none-eabi
pip install "cyclonedx-python-lib[json-validation]"     # pour le test du schéma (sinon : ignoré)
python3 tools/ci/fetch_cube.py cube F4_SSL_Server        # récupère cube/F4 pour cet exemple
FWSBOM_EXAMPLES=F4_SSL_Server python3 -m unittest -v tests/integration/test_stm32_builds.py
```

Un exemple dont le package n'a pas été récupéré est ignoré (`skipped`), sans échec ; sans compilateur ARM,
toute la suite l'est. `fetch_cube.py` accepte plusieurs exemples d'un même package.

| Variable | Rôle | Défaut |
|---|---|---|
| `FWSBOM_EXAMPLES` | Exemples à lancer, séparés par des virgules | tous |
| `FWSBOM_CUBE` | Dossier qui contient les packages (`cube/F4`, `cube/H7`…) | `cube` |
| `FWSBOM_BUILD` | Dossier des compilations (réutilisées d'un lancement à l'autre) | `build-integration` |
| `FWSBOM_UPDATE=1` | Réécrire les fichiers de référence à partir de ce lancement | non |

Pour recompiler, supprimer `build-integration/<exemple>/`.

### Dans la CI GitHub

Dans [`.github/workflows/test.yml`](../.github/workflows/test.yml), le job `examples` lit
`tests/integration/examples.json` et en fait la matrice du job `stm32-integration` : un job par exemple,
en parallèle (`stm32 F4_SSL_Server`, `stm32 H7_SSL_Server`…). Chaque package récupéré est mis en cache.
Pour chaque exemple, la page du run propose en téléchargement (« Artifacts ») le SBOM CycloneDX, le
fichier `.map` et, pour un nouvel exemple, la référence générée.

Le journal affiche une ligne de bilan par mode :

```
[H7_SSL_Server | auto] 343 vendor files used, 305395 bytes placed, 305395 covered by 15 linked components
```

« 305395 bytes placed, 305395 covered » : tous les octets de code fournisseur du binaire appartiennent à un
composant du SBOM.

### Ajouter un exemple

1. Ajouter une entrée dans `tests/integration/examples.json` : nom, package, chemin du dossier qui
   contient `.project` et `.cproject`. Pour une nouvelle famille, ajouter aussi le package (dépôt GitHub de
   ST, tag, nom et version attendus). Le workflow n'a pas à être modifié.
2. Pousser. Le test `test_expected_file_is_committed` échoue et la référence générée (`<exemple>.json`)
   est jointe au run.
3. **Relire** cette référence : chaque version doit correspondre aux release notes ou aux en-têtes du
   composant. Puis la copier dans `tests/integration/` et pousser à nouveau.

`build_cubeide.py` ne gère que les projets STM32CubeIDE et SW4STM32 compilables par arm-none-eabi-gcc,
pour un seul cœur. Les projets TrustZone (deux projets sécurisé et non sécurisé) et double cœur (H7x5/x7,
WL, MP1) ne sont pas encore pris en charge.

### Quand une référence change

Si une modification de fwsbom change volontairement le résultat, régénérer les références avec
`FWSBOM_UPDATE=1`, puis relire le diff de `tests/integration/*.json` avant de committer.

## Tests unitaires

```bash
python -m unittest discover -s tests -v
```

- `tests/test_fwsbom.py` : détecteurs de composants, CycloneDX, ligne de commande (projet d'origine) ;
- `tests/test_scan.py` : recherche de CVE dans le NVD, avec des réponses simulées ;
- `tests/test_stm32.py` : règles propres au fork, chacune reproduisant un cas vu sur de vraies sources ST
  ou un vrai `.map` (lignes `LOAD`, `md5.c` en double, polices incluses par `#include`, CMSIS en en-têtes,
  LTO, chemin relatif, version corrective du package, release notes en minuscule, USBX/FileX/LevelX,
  archive USB-PD…).

Ils tournent dans la CI sur Linux et Windows, avec Python 3.10 et 3.13.

## Ce que la suite ne couvre pas

- Familles F0, F1, F2, F3, G4, L0, L1, L5, WB, WL, H5, C0, U0, N6 ; projets TrustZone et double cœur.
- Projets CubeMX d'utilisateur (seulement les exemples de ST).
- `.map` GNU ld uniquement ; la LTO n'est testée qu'avec un `.map` simulé.
- `--scan` n'est testé qu'avec des réponses NVD simulées.
- Les versions sont figées par les fichiers de référence, relus à la main une fois, pas vérifiées par une
  source indépendante.
