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

## Ajouts

- BSP de la carte et pilotes `Drivers/BSP/Components`, `Utilities` (Log, Fonts…), version du package
  depuis `package.xml`.
- Code inclus dans un autre objet : les pilotes LCD de ST font `#include "font24.c"`, Fonts était oublié.
- Composants faits d'en-têtes (CMSIS, pilotes BSP) : présents seulement si une source liée les inclut.

- CMSIS Device, LibJPEG, packs X-CUBE du `.ioc`, newlib et libgcc.
- Bibliothèque USB de ST signalée même sans numéro de version.
- Bibliothèques précompilées (`.a`) présentes dans le binaire.
- `fwsbom:st-modified` : date de la dernière modification de ST, lue dans `st_readme.txt`.
- `fwsbom:cve-lookup` : indique si une recherche de CVE est possible. `not-possible` ne veut pas dire « aucune CVE ».
- `fwsbom:linked-bytes` : taille du composant dans le binaire.
- Liste des objets qui ne correspondent à aucun composant connu.

## Tests

Voir [docs/tests.md](docs/tests.md).

- `tests/` : tests unitaires, sur des arborescences et des `.map` minimaux.
- `tests/integration/test_stm32_builds.py` : suite d'intégration lancée par la CI. Elle compile 7 exemples
  officiels de STM32CubeF4 v1.29.0 (SSL_Server, LwIP_HTTP_Server_Socket_RTOS, USBH_DynamicSwitch,
  LibJPEG_Decoding, FatFs_USBDisk_MultipleAccess_RTOS, FatFs_USBDisk, HID_Standalone). Elle compare le SBOM
  et le fichier CycloneDX produit par la ligne de commande à deux sources indépendantes de l'outil : les
  infos DWARF du `.elf` et les fichiers `.d` du compilateur. Elle échoue si du code fournisseur placé dans
  le binaire n'est couvert par aucun composant, si un composant est déclaré présent sans rien livrer, si
  la liste ou les versions diffèrent de `tests/integration/<exemple>.json`, ou si le CycloneDX est invalide
  ou incohérent.
- Vérifié par mutation : réintroduire l'oubli de Fonts, l'ancien bug « compilé = présent », l'oubli du
  BSP ou le comptage des simples en-têtes fait échouer ce test.

En local (Linux ou WSL, avec arm-none-eabi-gcc) :

```bash
tools/ci/fetch_cubef4.sh cubef4
python3 -m unittest -v tests/integration/test_stm32_builds.py
```

## Limites

- `.map` GNU ld uniquement : Keil et IAR ne sont pas gérés.
- LTO : testé seulement avec un fichier `.map` simulé.
- `--scan` n'a pas été testé en ligne.
- LibJPEG, HAL, CMSIS et USB n'ont pas de CPE : aucune recherche de CVE automatique.
- Les tests d'intégration ne couvrent que STM32F4 et des exemples ST, pas encore un projet CubeMX utilisateur.
- Sans fichiers `.d`, le suivi des `#include` ignore les `#if` : il peut lister un composant en trop.
