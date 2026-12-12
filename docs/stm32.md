# Guide d'utilisation : SBOM d'un projet STM32

Ce guide explique comment produire le SBOM d'un firmware STM32 avec ce fork de fwsbom, et comment lire
le résultat. Pour la façon dont l'outil est testé, voir [tests.md](tests.md). Pour découvrir les SBOM
(ce que c'est, à quoi ça sert, comment les lire), commencer par le [tutoriel](tutoriel-sbom.md).

## 1. Installer

Ce fork n'est pas publié sur PyPI (`pip install fwsbom` installe la version d'origine). Installer
depuis GitHub :

```bash
pip install "git+https://github.com/Xperience94/fwsbom-stm32@main"
fwsbom -V          # doit afficher 0.4.0+stm32.x
```

Python 3.9 ou plus, aucune dépendance. Sous Windows, si `fwsbom` n'est pas reconnu, utiliser
`python -m fwsbom ...`.

## 2. Compiler le projet

fwsbom lit le **fichier `.map`** produit par l'éditeur de liens pour savoir ce qui est réellement dans le
binaire. Il faut donc d'abord compiler le projet.

| Outil | Ce qu'il faut |
|---|---|
| STM32CubeIDE | Rien à régler : le `.map` et les fichiers `.d` sont écrits dans `Debug/` ou `Release/` |
| STM32Cube 2 (G5, projets CMake générés par STM32CubeMX2) | Le `.map` est déjà demandé par le projet. Compiler avec `cmake -G "Unix Makefiles"` pour garder les `.d` (Ninja, le générateur par défaut des préréglages, les supprime) |
| Makefile CubeMX | Vérifier la présence de `-Wl,-Map=build/projet.map` et de `-MMD` (présents par défaut) |
| CMake | Ajouter `-Wl,-Map=...` et générer `compile_commands.json` (`-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`) |

Seul le format `.map` de GNU ld (arm-none-eabi-gcc) est pris en charge, pas Keil ni IAR.

## 3. Générer le SBOM

Depuis le dossier du projet (celui qui contient `Drivers/`, `Middlewares/`, `Core/`…) :

```bash
fwsbom . --map Release/projet.map --linked-only \
    --name mon-produit --version 1.2.0 --supplier "Ma société" \
    -o sbom.cdx.json --summary
```

| Option | Rôle |
|---|---|
| `--map` | Fichier `.map` : indique quels composants sont réellement dans le binaire |
| `--linked-only` | Ne garde que les composants présents dans le binaire (recommandé) |
| `--deps DIR` | Dossier des fichiers `.d` du compilateur. Par défaut : le dossier du `.map` |
| `--no-deps` | Ignorer les `.d` et suivre les `#include` à la place (moins précis) |
| `--compile-commands` | Pour CMake : départage deux copies d'une même bibliothèque |
| `--summary` | Affiche un tableau lisible en plus du fichier |
| `--scan` / `--fail-on` | Recherche des CVE dans le NVD, et échec si une gravité est atteinte |

Le chemin du projet peut être relatif ou absolu : le résultat est le même.

### Pourquoi les fichiers `.d` comptent

Certains composants ne laissent aucune trace dans le `.map` :

- les composants faits uniquement d'en-têtes (CMSIS-Core, CMSIS Device, en-têtes des pilotes BSP) ;
- le code inclus dans un autre fichier : les pilotes LCD de ST font `#include "font24.c"`.

Les fichiers `.d` listent chaque fichier réellement lu par le compilateur : avec eux, la détection de ces
composants est exacte. Sans eux, fwsbom suit les `#include` depuis les sources liées, sans évaluer les
`#if`, et peut lister un composant en trop.

## 4. Lire le résultat

Le fichier est au format **CycloneDX 1.5** (JSON). Chaque composant contient :

| Champ | Exemple | Signification |
|---|---|---|
| `name`, `version` | `Mbed TLS`, `2.16.2` | Lus dans les sources du projet (en-têtes, release notes ST) |
| `supplier` | `STMicroelectronics` | Fournisseur du composant |
| `purl` | `pkg:github/STMicroelectronics/stm32f4xx-hal-driver@v1.8.6` | Identifiant de paquet (le tag GitHub quand le composant en a un) |
| `cpe` | `cpe:2.3:a:arm:mbed_tls:2.16.2:...` | Identifiant NVD, quand il existe : permet la recherche de CVE |
| `fwsbom:kind` | `source`, `toolchain`, `package` | Code du projet, bibliothèque du compilateur, ou package STM32Cube |
| `fwsbom:linked` | `true` | Le composant est dans le binaire |
| `fwsbom:linked-bytes` | `1373` | Octets du composant placés dans le binaire |
| `fwsbom:evidence` | `Drivers/BSP/.../Release_Notes.html`, `included-by:...` | Fichier d'où vient la version, et preuve de présence |
| `fwsbom:cve-lookup` | `cpe` ou `not-possible:no-cpe` | Une recherche de CVE est-elle possible ? `not-possible` ne veut pas dire « aucune CVE » |
| `fwsbom:st-modified` | date | Dernière modification du composant par ST (`st_readme.txt`) |

Composants typiques d'un projet STM32 : HAL, CMSIS-Core, CMSIS Device, BSP de la carte et de ses
pilotes (`Drivers/BSP/Components`), `Utilities`, middlewares, newlib et libgcc, et le package
`STM32Cube FW_xx` lui-même (avec son numéro de version corrective, par exemple `FW_H7 1.13.1`).

Pour la HAL et CMSIS Device, la version vient des macros du code (`__STM32U0xx_HAL_VERSION_MAIN`…). Si
les release notes du pilote annoncent une autre version, ce sont elles qui comptent : ST oublie parfois
de mettre la macro à jour (HAL du STM32U0 1.3.0 restée à 1.0.0). Le champ `fwsbom:evidence` cite alors
les deux fichiers.

Middlewares reconnus dans les packages STM32Cube :

| Packages « classiques » (F0 à F7, G0, G4, H7, L0 à L5…) | Packages Eclipse ThreadX / Azure RTOS (C0, U0, U3, U5, H5…) | Packages sans fil (WB, WBA, WB0, WL) |
|---|---|---|
| FreeRTOS, lwIP, Mbed TLS, FatFs, LibJPEG, bibliothèques USB Device, USB Host et USB-PD de ST | ThreadX, NetX Duo (et NX Secure), USBX, FileX, LevelX | `STM32_WPAN` (BLE, Thread, Zigbee), `STM32_BLE`, LoRaWAN, SubGHz_Phy, Sigfox |

Sur les MPU (MP1, MP2), le firmware du coprocesseur Cortex-M ajoute OpenAMP, libmetal et l'intégration OpenAMP de ST.

**Packages STM32Cube 2 (STM32G5).** L'arborescence change (`stm32g5xx_drivers/` pour la HAL2,
`stm32g5xx_dfp/`, `middleware/`, `part_drivers/`, `utilities/`, `arch/cmsis`) et chaque composant est un
pack CMSIS décrit par `STMicroelectronics.<nom>.pdsc`. fwsbom lit :

- la HAL2 et le DFP par leurs macros de version, comme pour les autres familles ;
- les middlewares tiers (FreeRTOS, FileX, LevelX, USBX, Mbed TLS) par leur propre version d'origine, et
  non par celle du pack ST qui les emballe (le pack `freertos` 2.2.0 contient FreeRTOS 11.3.1) ;
- les composants propres à ST sans autre source (USB-PD, STCryptoLib, STFCF, Open Bootloader, pilotes de
  composants) par leur `.pdsc` ;
- la version du package dans le `sbom_cdx.json` que ST livre à la racine.

Exemple, depuis le dossier `cmake/` d'un projet :

```bash
cmake -S . -B build -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=release_GCC_NUCLEO-G564RE -DTOOLCHAIN_FILE=GCC.14.3.1.cmake
cmake --build build
fwsbom ../../../../../.. --map build/<projet>.map --linked-only -o sbom.cdx.json --summary
```

(`../../../../../..` : la racine du package vue depuis `examples/<catégorie>/<exemple>/<carte>/cmake`, comme
dans les chemins d'include du projet ; les `.d` sont trouvés à côté du `.map`.)

Une bibliothèque précompilée (`.a`) rangée dans le dossier d'un composant connu est comptée avec ce
composant : par exemple l'archive `USBPDCORE_*.a` avec la bibliothèque USB-PD. Une archive hors de tout
composant connu apparaît sous son nom de fichier, avec `fwsbom:kind` = `prebuilt`. Un composant dont aucune
archive ni source n'apparaît dans le `.map` est « non lié », et un dossier sans aucun fichier de code (une
documentation seule) aussi.

Certains composants n'ont aucune version publiée (utilitaires de ST sans release notes, intégration
OpenAMP de ST) : ils figurent dans le SBOM sans version plutôt que d'en être absents.

## Ce qu'il faut savoir sur un vrai projet

fwsbom a été testé sur de vrais projets d'utilisateurs (voir [tests.md](tests.md)), et une démo détaillée
montre chaque étape sur l'un d'eux : [demonstration/smartpendant](../demonstration/smartpendant/README.md). Ce qu'on y
rencontre :

- **Bibliothèques USB de ST sans version.** CubeMX copie leur code sans les release notes : le composant
  apparaît, mais sans numéro (le `.ioc` donne la version du package, qui permet de la retrouver).
- **Vos propres bibliothèques.** fwsbom reconnaît les bibliothèques connues où qu'elles soient rangées
  (`Lib/littlefs`, `Lib/CherryUSB-1.5.2`, `Drivers/Dhara`). Une bibliothèque qu'il ne connaît pas, comme
  votre code, n'apparaît pas dans le SBOM : elle figure dans la liste des objets « non attribués » que
  `--summary` affiche, avec leur taille. **Relisez cette liste** : c'est elle qui montre ce que le SBOM ne
  décrit pas.
- **Vieux projets.** CMSIS-Core 4.x, FreeRTOS 9, FatFs R0.11 : les versions sont lues dans les fichiers
  d'époque, sans dépendre de leur format actuel.
- **Bibliothèques prises hors du projet.** Une bibliothèque d'en-têtes installée sur le poste (Boost dans
  `/usr/include`, Blaze par un lien symbolique) n'est pas dans le dossier du projet. fwsbom la trouve grâce
  aux fichiers `.d` : il remonte depuis chaque fichier lu hors du projet jusqu'au fichier de version de la
  bibliothèque, et l'ajoute au SBOM avec le chemin où il l'a lue. Sans les `.d`, elle est invisible. Sa
  version est celle **du poste qui a compilé** : produire le SBOM sur la machine de build du produit.
- **Pilotes BSP copiés par CubeMX.** Le pilote du PHY Ethernet d'un projet lwIP (`lan8742`) est copié sans
  ses release notes : il apparaît comme `BSP lan8742`, sans version.
- **CMSIS-DSP précompilée.** CubeMX copie `arm_math.h` et l'archive `libarm_cortexM4lf_math.a` : le
  composant s'appelle CMSIS-DSP, avec la version d'`arm_math.h`.

## 5. Exploiter le SBOM

- **Recherche de CVE immédiate** : ajouter `--scan`, ou passer le fichier à Grype
  (`grype sbom:sbom.cdx.json`), OSV-Scanner ou Dependency-Track.
- **Dans la CI GitHub** : l'action de ce dépôt génère le SBOM à chaque build.

```yaml
- uses: Xperience94/fwsbom-stm32@main
  with:
    root: .
    map: Release/projet.map
    name: mon-produit
    version: ${{ github.ref_name }}
    supplier: Ma société
    output: sbom.cdx.json
    scan: "true"
    fail-on: critical
```

## 6. Limites connues

- `.map` GNU ld uniquement (pas Keil, pas IAR).
- LTO : quand l'éditeur de liens fait de la LTO, la présence des composants est « inconnue » (`?`).
- HAL, CMSIS, LibJPEG, LevelX, les bibliothèques USB, USB-PD et sans fil de ST, OpenAMP et libmetal
  n'ont pas de CPE utilisable : pas de recherche de CVE automatique pour eux.
- Testé sur de vrais builds de 28 familles : toutes les familles STM32 qui ont un package STM32Cube
  public, STM32G5 (STM32Cube 2) compris. STM32V8 n'a pas de package public. Voir [tests.md](tests.md).
- Sans fichiers `.d`, l'estimation par `#include` peut lister un composant en trop quand un `#if` l'écarte
  à la compilation (cas connu : `BSP Common` sur l'exemple BLE du STM32WBA). Avec les `.d` de
  STM32CubeIDE, le résultat est exact.
