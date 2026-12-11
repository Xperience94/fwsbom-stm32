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

## Ajouts

- BSP de la carte et pilotes `Drivers/BSP/Components`, `Utilities` (Log, Fonts…), version du package
  depuis `package.xml`.
- Code inclus dans un autre objet : les pilotes LCD de ST font `#include "font24.c"`, Fonts était oublié.
- Composants faits d'en-têtes (CMSIS, pilotes BSP) : présents seulement si une source liée les inclut.

- CMSIS Device, LibJPEG, packs X-CUBE du `.ioc`, newlib et libgcc.
- Eclipse ThreadX USBX, FileX et LevelX ; bibliothèque USB-PD de ST (cœur et partie propre au composant).
- Piles sans fil de ST : `STM32_WPAN` (WB, WBA), `STM32_BLE` (WB0), LoRaWAN et SubGHz_Phy (WL).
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
- LibJPEG, HAL, CMSIS, LevelX, USB et USB-PD n'ont pas de CPE : aucune recherche de CVE automatique.
- Les tests d'intégration couvrent 19 familles avec des exemples de ST ; pas encore de projet CubeMX utilisateur, ni de projet à deux images (TrustZone, FSBL) ou double cœur. Voir docs/tests.md pour les familles en cours et celles qui ne sont pas testables.
- Sans fichiers `.d`, le suivi des `#include` ignore les `#if` : il peut lister un composant en trop.
