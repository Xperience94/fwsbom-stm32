# Fork STM32 de fwsbom

Base : fwsbom 0.4.0, commit `c14013d`, Chen Embedded Software LLC, licence Apache 2.0.

## Utilisation

```bash
python3 -m fwsbom CHEMIN_PROJET --map Debug/projet.map --linked-only \
    --name mon-produit --version 1.0.0 --supplier "Ma société" -o sbom.cdx.json
```

Les fichiers `.d` du compilateur (écrits par défaut par STM32CubeIDE à côté du `.map`) sont lus
automatiquement. Ils rendent exacte la détection des composants faits d'en-têtes ou inclus avec
`#include "x.c"`. Sans eux (`--no-deps`), l'outil suit les `#include` depuis les sources liées.
Avec un build CMake, ajouter `--compile-commands build/compile_commands.json`.
Ajouter `--scan` pour chercher les CVE dans le NVD (accès internet requis).

## Corrections

| Problème dans la version 0.4.0 | Correction |
|---|---|
| Un composant compilé mais absent du binaire était marqué « yes » (lignes `LOAD` et sections vides du `.map`) | Seuls les octets réellement placés dans l'image comptent |
| SBOM invalide dès qu'un fichier `.ioc` est présent (licence `See package`) | Identifiant SPDX, expression SPDX ou nom libre selon le cas |
| HAL non détecté sur L4, L5, H7RS, WBA et N6 | Toutes les écritures des macros ST sont lues, dans le `.c` ou le `.h` |
| Fichiers de même nom confondus entre bibliothèques (`md5.c` de LwIP et de mbedTLS) | Comparaison des chemins, et « ? » si le doute subsiste |
| CMSIS-Core 5.6 présenté comme la version 5.6 du dépôt CMSIS_5 | purl générique : ce sont deux numérotations différentes |
| (0.4.0+stm32.2) Avec un chemin de projet relatif (`fwsbom cubef4 ...`), les composants faits d'en-têtes ou inclus par `#include` (CMSIS-Core, CMSIS Device, BSP Common, Fonts…) disparaissaient du SBOM : les `.d` contiennent des chemins absolus | Chemins comparés en absolu. Corrigé dans 0.4.0+stm32.3 |
| (0.4.0+stm32.3) Version du package fausse sur les versions correctives : `package.xml` dit `Release="FW.H7.1.13.0" Patch="FW.H7.1.13.1"`, seul `Release` était lu | `Patch` prioritaire. Corrigé dans 0.4.0+stm32.4 |
| (0.4.0+stm32.3) Release notes récentes de ST en minuscule (`v1.2.2 / 21-Jan-2022`) : la version du compilateur IAR citée plus bas (`V8.32.3`) était lue à la place | Entrée « version / date » prioritaire, sans tenir compte de la casse. Corrigé dans 0.4.0+stm32.4 |
| (0.4.0+stm32.3) Archive précompilée rangée dans un composant connu (`USBPDCORE_*.a` de la bibliothèque USB-PD) présentée comme un fichier anonyme | Comptée avec le composant. Corrigé dans 0.4.0+stm32.4 |
| (0.4.0+stm32.4) Macro de version de la HAL ou de CMSIS Device que ST n'a pas mise à jour (STM32U0 1.3.0 : HAL à 1.0.0, CMSIS Device à 1.2.0) | Les release notes du pilote font foi ; les deux sources sont citées. Corrigé dans 0.4.0+stm32.5 |
| (0.4.0+stm32.4) `Utilities` rangés un niveau plus bas (`Utilities/lpm/tiny_lpm` du STM32WB) non détectés | Détectés. Corrigé dans 0.4.0+stm32.5 |
| (0.4.0+stm32.5) Release notes encodées en UTF-16 (LoRaWAN et SubGHz_Phy du STM32WL) lues comme du texte illisible : les deux piles (85 ko) manquaient | Encodage reconnu par sa marque d'ordre d'octets. Corrigé dans 0.4.0+stm32.6 |
| (0.4.0+stm32.5) Composant sans aucun fichier de code (dossier Sigfox du STM32CubeWL 1.6.0, documentation seule), ou fait uniquement d'archives `.a` inutilisées : « ? » au lieu de « non lié », donc gardé par `--linked-only` | « non lié ». Corrigé dans 0.4.0+stm32.6 |
| (0.4.0+stm32.5) HAL et CMSIS Device des familles à un seul `x` (`stm32wb0x_hal.c`, STM32WB0) non détectés | Détectés. Corrigé dans 0.4.0+stm32.6 |
| (0.4.0+stm32.5) `Utilities` avec du code mais sans release notes (CoproSync, ResourcesManager du STM32MP2) absents | Listés sans version. Corrigé dans 0.4.0+stm32.6 |
| (0.4.0+stm32.5) Estimation par `#include` : un en-tête système (`<unistd.h>`, `<io.h>`) résolu vers un fichier de même nom de l'arborescence, d'où un composant en trop | En-têtes système ignorés. Corrigé dans 0.4.0+stm32.6 |
| (0.4.0+stm32.6) FreeRTOS 10.2.1 garde `tskKERNEL_VERSION_NUMBER "V10.2.0"` : la version lue était 10.2.0 (écart trouvé en comparant au SBOM de ST) | L'en-tête « FreeRTOS Kernel V10.2.1 » fait foi. Corrigé dans 0.4.0+stm32.7 |
| (0.4.0+stm32.6) Release notes sans « V » (`2.1.1 / 13-March-2026`, STM32Cube 2) : la version d'IAR citée (`V9.60.3`) était lue à la place ; versions précédées d'un nom d'outil retenues en dernier recours | Entrées sans « V » reconnues, versions des outils ignorées. Corrigé dans 0.4.0+stm32.7 |
| (0.4.0+stm32.7) Une pile USB tierce (CherryUSB) prise pour la bibliothèque USB de ST, à cause de son fichier `usbd_core.c` | Les détecteurs de repli de ST exigent la mention « STMicroelectronics ». Corrigé dans 0.4.0+stm32.8 |
| (0.4.0+stm32.7) CMSIS-Core 4.x (sans `cmsis_version.h`) non détecté | Version lue dans `core_cmX.h`. Corrigé dans 0.4.0+stm32.8 |
| (0.4.0+stm32.8) Projets C++ : `libstdc++` liée au binaire mais absente du SBOM (vu dans la démo SmartPendant) | Déclarée, avec la version de GCC de libgcc. Corrigé dans 0.4.0+stm32.9 |
| (0.4.0+stm32.9) Pilote BSP copié par CubeMX sans ses release notes (`Drivers/BSP/Components/lan8742`, projet MESC) absent du SBOM | Listé sans version quand le fichier est d'ST. Corrigé dans 0.4.0+stm32.10 |
| (0.4.0+stm32.9) Bibliothèques d'en-têtes lues hors du projet (Boost dans `/usr/include`, Blaze ; projet TNC4) absentes du SBOM | Trouvées par les fichiers `.d`, en remontant jusqu'au fichier de version. Corrigé dans 0.4.0+stm32.10 |
| (0.4.0+stm32.9) CMSIS-DSP précompilée listée sous le nom de son archive (`libarm_cortexM4lf_math.a`), sans version | Composant CMSIS-DSP, version lue dans `arm_math.h`. Corrigé dans 0.4.0+stm32.10 |
| Deux fichiers de même nom que le chemin ne départage pas (le `main.c` d'un exemple et celui de la suite de tests de CMSIS-DSP) : le composant devenait « ? » | Les fichiers `.d` disent lequel a été compilé. 0.4.0+stm32.10 |

## Ajouts

- BSP de la carte et pilotes `Drivers/BSP/Components`, `Utilities` (Log, Fonts…), version du package
  depuis `package.xml`.
- Code inclus dans un autre objet : les pilotes LCD de ST font `#include "font24.c"`, Fonts était oublié.
- Composants faits d'en-têtes (CMSIS, pilotes BSP) : présents seulement si une source liée les inclut.

- CMSIS Device, LibJPEG, packs X-CUBE du `.ioc`, newlib et libgcc.
- Eclipse ThreadX USBX, FileX et LevelX ; bibliothèque USB-PD de ST (cœur et partie propre au composant).
- Piles sans fil de ST : `STM32_WPAN` (WB, WBA), `STM32_BLE` (WB0), LoRaWAN et SubGHz_Phy (WL).
- OpenAMP et libmetal (coprocesseurs des MPU), intégration OpenAMP de ST, Sigfox (WL).
- CherryUSB, Dhara, bibliothèque cryptographique de ST (X-CUBE-CRYPTOLIB) ; CMSIS-Core 4.x ; libstdc++.
- CMSIS-DSP ; Boost et Blaze, y compris installés hors du projet (vus par les fichiers `.d`).
- `demonstration/` (anciennement `demo/`) : démonstration complète sur un vrai projet (SmartPendant) ; comment
  obtenir son SBOM (STM32CubeIDE, une commande, CI) et le faire analyser par le portail ESP32 PSIRT
  (formulaire ou API) ; script `explain_sbom.py` qui affiche chaque étape de fwsbom. Le dossier `examples/`
  d'origine (un SBOM d'exemple isolé, référencé nulle part) est supprimé.
- `docs/tutoriel-sbom.md` : tutoriel sur les SBOM (définition, lecture champ par champ, production, tri des failles). `demonstration/ci_summary.py` écrit le résumé lisible de la démo, affiché sur la page de chaque run de la CI.
- Packages STM32Cube 2 (STM32G5) : HAL2, DFP, packs CMSIS de ST (`.pdsc`) pour les composants sans autre source de version, `part_drivers/`, version du package lue dans le `sbom_cdx.json` de ST.
- Bibliothèque USB de ST signalée même sans numéro de version.
- Bibliothèques précompilées (`.a`) présentes dans le binaire.
- `fwsbom:st-modified` : date de la dernière modification de ST, lue dans `st_readme.txt`.
- `fwsbom:cve-lookup` : indique si une recherche de CVE est possible. `not-possible` ne veut pas dire « aucune CVE ».
- `fwsbom:linked-bytes` : taille du composant dans le binaire.
- Liste des objets qui ne correspondent à aucun composant connu.

## Tests

Voir [docs/tests.md](docs/tests.md).

- `tests/` : tests unitaires, sur des arborescences et des `.map` minimaux.
- `tests/integration/test_stm32_builds.py` : suite d'intégration lancée par la CI. Elle compile des exemples
  officiels de ST de plusieurs familles STM32 (liste : `tests/integration/examples.json`) et compare le
  SBOM et le fichier CycloneDX produit par la ligne de commande à deux sources indépendantes de l'outil :
  les infos DWARF du `.elf` et les fichiers `.d` du compilateur. Elle échoue si du code fournisseur placé
  dans le binaire n'est couvert par aucun composant, si un composant est déclaré présent sans rien livrer,
  si la liste ou les versions diffèrent de `tests/integration/<exemple>.json`, ou si le CycloneDX est
  invalide ou incohérent.
- Vérifié par mutation : réintroduire l'oubli de Fonts, l'ancien bug « compilé = présent », l'oubli du
  BSP ou le comptage des simples en-têtes fait échouer ce test.

En local (Linux ou WSL, avec arm-none-eabi-gcc) :

```bash
python3 tools/ci/fetch_cube.py cube F4_SSL_Server
FWSBOM_EXAMPLES=F4_SSL_Server python3 -m unittest -v tests/integration/test_stm32_builds.py
```

## Limites

- `.map` GNU ld uniquement : Keil et IAR ne sont pas gérés.
- LTO : testé seulement avec un fichier `.map` simulé.
- `--scan` n'a pas été testé en ligne.
- LibJPEG, HAL, CMSIS, LevelX, USB, USB-PD, piles sans fil de ST, OpenAMP et libmetal n'ont pas de CPE utilisable : aucune recherche de CVE automatique (pour OpenAMP, le NVD utilise des noms de version datés, 2021.10.0, que le fichier VERSION ne donne pas).
- Les tests d'intégration couvrent 28 familles avec des exemples de ST et 6 vrais projets d'utilisateurs, et comparent les versions au SBOM publié par ST ; pas STM32V8 (pas de package public). Voir docs/tests.md.
- Sans fichiers `.d`, le suivi des `#include` ignore les `#if` : il peut lister un composant en trop.
