# fwsbom-stm32

[![test](https://github.com/Xperience94/fwsbom-stm32/actions/workflows/test.yml/badge.svg)](https://github.com/Xperience94/fwsbom-stm32/actions/workflows/test.yml)

**Le SBOM d'un firmware STM32, limité à ce qui est réellement dans le binaire.**

Un SBOM (*Software Bill of Materials*) est la liste des composants logiciels d'un produit, avec leur
version. Il sert à savoir en quelques minutes si une nouvelle faille (CVE) vous concerne. Il devient
obligatoire en Europe avec le Cyber Resilience Act (voir plus bas).

Les outils SBOM habituels (Syft, Trivy…) cherchent des fichiers de gestionnaire de paquets. Un projet
STM32 n'en a pas : la HAL, CMSIS, FreeRTOS, lwIP ou Mbed TLS sont copiés directement dans
l'arborescence, et l'éditeur de liens jette ce qui ne sert pas. Résultat : des SBOM vides ou faux.

fwsbom-stm32 lit la version de chaque composant **dans ses propres sources**, puis s'appuie sur le
fichier `.map` de l'éditeur de liens et sur les fichiers `.d` du compilateur pour ne garder que ce qui a
réellement atterri dans le firmware.

C'est un fork de [fwsbom](https://github.com/chen-embedded/fwsbom) 0.4.0 (Chen Embedded Software LLC,
Apache 2.0), corrigé et complété pour les projets STM32Cube. Il n'est ni publié ni soutenu par l'auteur
d'origine.

## Démarrage rapide

```bash
pip install "git+https://github.com/Xperience94/fwsbom-stm32@main"

# depuis le dossier du projet, après avoir compilé (STM32CubeIDE : Debug/ ou Release/)
fwsbom . --map Release/projet.map --linked-only \
    --name mon-produit --version 1.2.0 --supplier "Ma société" \
    -o sbom.cdx.json --summary
```

Python 3.9 ou plus, aucune dépendance. Sous Windows, si la commande `fwsbom` est introuvable :
`python -m fwsbom ...`. Attention : `pip install fwsbom` installe la version d'origine, pas ce fork.

Exemple de résumé (`--summary`) pour l'exemple SSL_Server de STM32CubeF4 :

```
COMPONENT                    VERSION        LINKED  EVIDENCE
BSP STM324x9I_EVAL           3.0.4          yes     Drivers/BSP/STM324x9I_EVAL/Release_Notes.html
BSP stmpe811                 2.0.3          yes     Drivers/BSP/Components/stmpe811/Release_Notes.html
CMSIS-Core                   5.6            yes     Drivers/CMSIS/Include/cmsis_version.h
FreeRTOS-Kernel              10.3.1         yes     Middlewares/Third_Party/FreeRTOS/Source/include/task.h
lwIP                         2.1.2          yes     Middlewares/Third_Party/LwIP/src/include/lwip/init.h
Mbed TLS                     2.16.2         yes     Middlewares/Third_Party/mbedTLS/include/mbedtls/version.h
STM32Cube FW_F4              1.29.0         ?       package.xml
STM32F4xx CMSIS Device       2.6.12         yes     Drivers/CMSIS/Device/ST/STM32F4xx/Include/stm32f4xx.h
STM32F4xx HAL Driver         1.8.6          yes     Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal.c
Utilities Fonts              1.0.3          yes     Utilities/Fonts/Release_Notes.html
newlib                       4.4.0          yes     libc_nano.a
libgcc                       13.2.1         yes     libgcc.a
...                          (16 composants au total)
```

Le fichier produit est au format **CycloneDX 1.5** (JSON), lisible par Dependency-Track, Grype,
OSV-Scanner… Chaque composant a un purl, un CPE quand le NVD en a un, et des propriétés `fwsbom:*` qui
disent d'où vient la version et combien d'octets il occupe dans le binaire.

## Ce qui est détecté

| Catégorie | Composants |
|---|---|
| ST | HAL et CMSIS Device (toutes familles, HAL2 du STM32Cube 2 compris), CMSIS-Core, BSP de la carte et de ses composants (`part_drivers` en STM32Cube 2), `Utilities`, packs CMSIS de ST (`.pdsc`), version du package STM32Cube (`package.xml`, `.ioc`, `sbom_cdx.json`) |
| RTOS | FreeRTOS, Eclipse ThreadX (Azure RTOS) |
| Réseau / sécurité | lwIP, FreeRTOS-Plus-TCP, NetX Duo, coreMQTT, Mbed TLS 2/3/4, wolfSSL |
| USB | Bibliothèques USB Device, USB Host et USB-PD de ST, Eclipse ThreadX USBX, TinyUSB, CherryUSB |
| Sans fil | Piles `STM32_WPAN` (BLE, Thread, Zigbee : WB, WBA) et `STM32_BLE` (WB0), LoRaWAN, SubGHz_Phy et Sigfox (WL) |
| Multiprocesseur | OpenAMP, libmetal et intégration OpenAMP de ST (coprocesseurs des MPU MP1 / MP2) |
| Stockage / données | FatFs, Eclipse ThreadX FileX et LevelX, littlefs, Dhara, cJSON, nanopb, LibJPEG |
| Calcul | CMSIS-DSP (sources ou archive précompilée), Boost et Blaze (bibliothèques C++ d'en-têtes, même installées hors du projet, dans `/usr/include`) |
| Sécurité ST | Bibliothèque cryptographique (X-CUBE-CRYPTOLIB), STCryptoLib et STFCF (STM32Cube 2) |
| Démarrage | MCUboot |
| Chaîne de compilation | newlib, libgcc, libstdc++ (projets C++), bibliothèques précompilées (`.a`) |

La colonne `LINKED` vaut `yes` (dans le binaire), `no` (présent dans l'arborescence mais écarté par
l'éditeur de liens ; retiré avec `--linked-only`) ou `?` (impossible à dire, par exemple avec la LTO).

## Recherche de failles : `--scan`

```bash
fwsbom . --map Release/projet.map --linked-only --scan --fail-on critical
```

`--scan` interroge le [NVD](https://nvd.nist.gov/) pour chaque composant **présent dans le binaire**, ajoute
les CVE trouvées au fichier CycloneDX et signale celles du catalogue CISA KEV (failles activement
exploitées). `--fail-on` fait échouer la commande (code 1) au-delà d'une gravité : pratique en CI. Une
clé d'API NVD gratuite dans `NVD_API_KEY` accélère la recherche d'environ 10 fois.

Une CVE listée signifie que la *version* est concernée selon le NVD ; l'exploitabilité dépend de votre
configuration. HAL, CMSIS, LibJPEG, les bibliothèques USB et sans fil de ST, OpenAMP et libmetal n'ont
pas de CPE utilisable : pas de recherche automatique pour eux.

## Fiabilité : comment c'est testé

En plus de 54 tests unitaires, la CI **compile 40 exemples officiels de ST couvrant 28 familles STM32, et 9 vrais
projets d'utilisateurs publiés sur GitHub**,
avec la chaîne officielle Arm GNU Toolchain, puis compare le SBOM au binaire obtenu :

| Catégorie ST | Familles testées sur de vrais builds | Cœurs |
|---|---|---|
| Usage général | C0, F0, F1, F3, G0, G4, G5 | Cortex-M0, M0+, M3, M4F, M33 |
| Ultra-basse consommation | L0, L1, L4, L5, U0, U3, U5 | Cortex-M0+, M3, M4F, M33 |
| Haute performance | F2, F4, F7, H5, H7, H7RS, N6 | Cortex-M3, M4F, M7, M33, M55 |
| Sans fil | WB, WB0, WBA, WL | Cortex-M0+, M4, M4F, M33 |
| Microprocesseurs (firmware hors Linux) | MP1, MP2 (coprocesseurs Cortex-M), MP13 (Cortex-A7 sans OS) | Cortex-M4, M33, A7 |

Les exemples couvrent FreeRTOS, ThreadX, lwIP, NetX Duo, Mbed TLS, FatFs, FileX, LibJPEG, USB Device /
Host / PD, USBX, les piles BLE et LoRaWAN de ST et OpenAMP. Pour chacun, la suite vérifie avec des
sources indépendantes de l'outil (infos de débogage DWARF du `.elf`, fichiers `.d` du compilateur) que :

- **rien n'est oublié** : chaque octet de code fournisseur du binaire appartient à un composant du SBOM
  (100 % dans les 40 exemples, 2,82 Mo au total) ;
- **rien n'est en trop** : chaque composant du SBOM livre réellement du code ;
- **les versions sont stables** : composants et versions identiques aux références relues à la main ;
- **les versions sont confirmées par ST** : 214 versions comparées au SBOM que ST publie dans 26 des
  packages ; chaque écart est vérifié dans les fichiers livrés et justifié (le SBOM de ST est parfois en
  retard sur ses propres fichiers) ;
- **le fichier CycloneDX est correct** : schéma officiel, purl et CPE cohérents, même résultat avec un
  chemin relatif ou absolu.

**Projets d'utilisateurs.** Les exemples de ST sont propres ; un vrai projet, non : pilotes copiés sans
release notes, bibliothèques ajoutées n'importe où, C++, projets STM32CubeIDE, SW4STM32, TrueSTUDIO ou CMake.
La CI teste 9 projets STM32CubeMX publiés sur GitHub (contrôleur de pendant CNC, LCR-mètre, rejeu de
manettes, clé USB sur QSPI, coffre de clés, tutoriel ThreadX, contrôleur de moteur, modem radio amateur en C++,
serveur lwIP), figés sur un commit, en lançant fwsbom sur le dossier du projet comme un utilisateur : 755 ko
de code tiers, couvert à 100 %. Elle reproduit aussi ce que le poste du développeur fournissait sans le dire :
un système de fichiers insensible à la casse (Windows), des bibliothèques installées dans `/usr/include`
(Boost, Blaze), une chaîne de compilation de l'époque du projet (GCC 7.3 pour un package F4 de 2016).

Ces tests ont trouvé et fait corriger **27 bugs de détection**, par exemple : composants perdus avec un
chemin relatif, version du compilateur IAR lue à la place de celle du composant, macros de version que ST
a oublié de mettre à jour (U0, et FreeRTOS 10.2.1), release notes en UTF-16 illisibles (WL), la pile
CherryUSB d'un projet prise pour la bibliothèque USB de ST, et des composants absents (USBX, USB-PD,
STM32_WPAN, LoRaWAN, OpenAMP, Dhara, CMSIS-Core 4.x, Boost et Blaze hors du projet…). La liste complète est dans
[docs/tests.md](docs/tests.md).

**Pas testables :** **STM32V8**, sans package public ; la partie Linux des **MP1 / MP2**, qui relève des
outils Yocto.

## Documentation

- [**Tutoriel : comprendre et produire le SBOM d'un firmware STM32**](docs/tutoriel-sbom.md) : ce qu'est un
  SBOM, à quoi il sert, comment le lire champ par champ, puis le faire sur son projet et trier les failles.
- [**Démonstration sur un vrai projet**](demonstration/README.md) : comment obtenir le SBOM de SmartPendant
  (STM32F411, C++, FreeRTOS, FatFs, USB), avec STM32CubeIDE, en une commande ou dans la CI, puis le faire
  analyser par le portail [ESP32 PSIRT](https://esp32-psirt.online/fr/sbom). Chaque étape interne de fwsbom
  y est [expliquée](demonstration/smartpendant/README.md) avec ses vraies sorties, et le
  [résumé lisible](demonstration/smartpendant/resume.md) est affiché sur la page de chaque run de la CI.
- [Guide d'utilisation](docs/stm32.md) : installer, compiler, générer, lire chaque champ, utiliser en CI.
- [Suite de tests](docs/tests.md) : principe, exemples, ce que vérifie chaque test, lancement en local.
- [Différences avec fwsbom 0.4.0](CHANGES-STM32.md) : corrections et ajouts de ce fork.

## Dans une CI GitHub

```yaml
- uses: Xperience94/fwsbom-stm32@main
  with:
    map: Release/projet.map      # active --linked-only
    name: mon-produit
    supplier: Ma société
    scan: "true"
    fail-on: critical
```

## Limites

- Fichiers `.map` de GNU ld (arm-none-eabi-gcc) uniquement : pas Keil, pas IAR.
- Avec la LTO, la présence des composants n'est pas déterminable (`?`).
- Sans fichiers `.d`, les composants faits d'en-têtes sont estimés en suivant les `#include`, sans
  évaluer les `#if` : un composant peut apparaître en trop (cas connu : `BSP Common` sur l'exemple BLE
  du WBA). Sans eux non plus, deux fichiers de même nom (le `main.c` du projet et celui de la suite de tests
  de CMSIS-DSP) peuvent rendre un composant « ? ». STM32CubeIDE écrit les `.d` par défaut, et le résultat
  est alors exact.
- Testé sur les exemples de ST de 28 familles et sur 9 projets d'utilisateurs. Une bibliothèque tierce que
  fwsbom ne connaît pas, et votre propre code, apparaissent dans la liste des objets « non attribués » du
  résumé (`--summary`) : à vérifier sur chaque projet. Pour les projets à deux images (TrustZone,
  boot + application), chaque image a son propre SBOM.
- Projets CMake (STM32Cube 2) : avec le générateur Ninja, les fichiers `.d` sont supprimés après la
  compilation ; préférer « Unix Makefiles » ou passer `--compile-commands` (voir le guide).

## Pourquoi maintenant : le Cyber Resilience Act

- **Depuis le 11 septembre 2026**, les fabricants de produits numériques vendus dans l'UE doivent signaler
  les failles activement exploitées à l'ENISA sous **24 heures**. Sans inventaire des composants, impossible
  de savoir à temps si une CVE vous concerne.
- **À partir du 11 décembre 2027**, un SBOM lisible par machine fait partie de la documentation technique
  obligatoire.

## Licence

Apache 2.0. © 2026 Chen Embedded Software LLC pour fwsbom ; modifications de ce fork sous la même licence.
Voir [LICENSE](LICENSE) et [NOTICE](NOTICE).
