# Démo : le SBOM d'un vrai projet STM32, étape par étape

Ce dossier montre tout ce qui se passe quand fwsbom produit le SBOM d'un **vrai projet d'utilisateur**,
compilé pour de vrai. Tous les fichiers ici sont les sorties réelles de [`../run_demo.sh`](../run_demo.sh),
le script que rejoue le job `demonstration` de la CI, sans retouche (version actuelle : produite sous Linux, avec la
même chaîne Arm GNU Toolchain 13.3 que la CI).

Nouveau sur les SBOM ? Commencez par le [tutoriel](../../docs/tutoriel-sbom.md), puis lisez
[`resume.md`](resume.md) : la page que la CI affiche pour ce projet.

| Fichier | Contenu |
|---|---|
| [`resume.md`](resume.md) | **Le résumé lisible** : composants, vérification, failles, ce que le SBOM ne couvre pas (c'est la page *Summary* du run dans la CI) |
| [`1-compilation.txt`](1-compilation.txt) | La compilation du projet : chaîne, options lues dans le projet, taille du binaire |
| [`2-etapes.txt`](2-etapes.txt) | Les 7 étapes internes de fwsbom, affichées une à une (script [`../explain_sbom.py`](../explain_sbom.py)) |
| [`3-resume.txt`](3-resume.txt) | Ce qu'affiche la commande `fwsbom ... --summary` |
| [`sbom.cdx.json`](sbom.cdx.json) | **Le SBOM**, au format CycloneDX 1.5 |
| [`4-verification.txt`](4-verification.txt) | La vérification indépendante du SBOM contre le binaire |
| [`5-failles.txt`](5-failles.txt) et [`sbom-avec-failles.cdx.json`](sbom-avec-failles.cdx.json) | La recherche des failles connues (`--scan`) |

## Le projet

[**SmartPendant**](https://github.com/nickshl/SmartPendant/tree/008bbd55427a), de l'utilisateur GitHub nickshl
(licence BSD-3-Clause) : un boîtier de commande pour machines CNC. Ce n'est pas un exemple de ST, c'est un vrai
produit, avec ce qu'on trouve dans les vrais projets :

- microcontrôleur **STM32F411CEU6** (Cortex-M4F), projet **STM32CubeIDE** généré par STM32CubeMX
  (package `STM32Cube FW_F4 1.28.3`, d'après son `.ioc`) ;
- FreeRTOS, FatFs, bibliothèque USB Device de ST, HAL ;
- l'application en **C++** (`Application/`), et une bibliothèque de l'auteur, **DevCore**, ajoutée comme
  sous-module Git ;
- un dossier `Tests/` de tests sur PC, qui ne fait pas partie du firmware.

Le projet est récupéré à un commit figé (`008bbd55427a`, déclaré dans
[`tests/integration/examples.json`](../../tests/integration/examples.json)) : la démo donne toujours le même
résultat.

## Ce qui se passe, étape par étape

### 0. Compiler le projet — [`1-compilation.txt`](1-compilation.txt)

fwsbom ne compile rien : il travaille sur le résultat d'une compilation. La démo compile donc le projet
comme le ferait STM32CubeIDE, avec les réglages lus dans son `.cproject` :

- **Arm GNU Toolchain 13.3** (celle dont dérive la chaîne de STM32CubeIDE) ;
- cœur et FPU du projet : `-mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard` ;
- optimisation du projet : `-O0` (sa configuration Debug) ;
- seulement les **dossiers sources déclarés** : `Application, DevCore, Startup, Src, Middlewares, Drivers`
  (pas `Tests/`) ;
- 158 fichiers compilés. Le binaire fait 375 600 octets de code et 888 octets de données initialisées.

Deux sous-produits de la compilation servent à fwsbom :

- le **`.map`** de l'éditeur de liens : la liste de chaque morceau de code placé dans le binaire ;
- les **158 fichiers `.d`** du compilateur : pour chaque fichier compilé, la liste des en-têtes lus.

### 1. Trouver les composants dans les sources — [`2-etapes.txt`](2-etapes.txt), étape 1

fwsbom parcourt le projet et reconnaît chaque composant à un fichier caractéristique, dans lequel il lit sa
version :

| Composant | Version | Lue dans |
|---|---|---|
| CMSIS-Core | 5.6 | `Drivers/CMSIS/Include/cmsis_version.h` (macros) |
| FatFs | R0.12c | `Middlewares/Third_Party/FatFs/src/ff.h` |
| FreeRTOS-Kernel | 10.3.1 | `Middlewares/Third_Party/FreeRTOS/Source/include/task.h` |
| STM32 USB Device Library | *(aucune)* | `usbd_core.c` : CubeMX a copié le code sans les release notes |
| STM32Cube FW_F4 | 1.28.3 | `SmartPendant.ioc` |
| STM32F4xx CMSIS Device | 2.6.11 | `stm32f4xx.h` (macros) |
| STM32F4xx HAL Driver | 1.8.5 | `stm32f4xx_hal.c` (macros) |

À ce stade, fwsbom sait ce qui est **dans le dossier**, pas ce qui est **dans le binaire**.

### 2. Lire le `.map` — étape 2

Le `.map` liste **185 objets** qui ont placé des octets dans l'image, **505 513 octets** au total. Les
fonctions jetées par l'éditeur de liens (`--gc-sections`) n'y comptent pas. Le plus gros objet est l'allocateur
de FreeRTOS (`heap_4.o`, 69 988 octets, essentiellement le tas réservé en RAM).

### 3. Attribuer chaque octet à un composant — étape 3

Chaque objet du `.map` est rattaché au fichier source dont le chemin lui ressemble le plus, donc au composant
qui contient ce fichier :

| Composant | Octets dans le binaire |
|---|---|
| FreeRTOS-Kernel | 84 795 |
| STM32F4xx HAL Driver | 51 069 |
| FatFs | 16 741 |
| STM32 USB Device Library | 8 287 |
| CMSIS-Core, CMSIS Device | 0 : ce sont des en-têtes, le `.map` ne peut pas trancher (étape 4) |

Les archives de la chaîne de compilation donnent **newlib** (`libc_nano.a`, `libm.a` : 15 756 octets),
**libgcc** (3 256 octets) et **libstdc++** (31 octets : le projet est en C++).

### 4. Les composants faits d'en-têtes — étape 4

CMSIS ne contient presque que des en-têtes : rien de lui n'apparaît comme objet dans le `.map`. Les 158
fichiers `.d` disent quels en-têtes le compilateur a réellement lus : `DevCfg.d` cite les en-têtes de
CMSIS-Core et de CMSIS Device. Ils sont donc **présents**. Avec les `.d`, ce résultat est exact.

### 5. Garder ce qui est dans le binaire (`--linked-only`) — étape 5

Les composants absents du binaire sont retirés. Ici, il n'y en a aucun : CubeMX n'a copié que ce que le
projet utilise. Restent **10 composants** : les 7 trouvés dans les sources, plus newlib, libgcc et libstdc++.
Le package STM32Cube reste avec « ? » : c'est l'ensemble livré par ST, pas un morceau de code.

### 6. Ce que le SBOM ne décrit pas — étape 6

**325 381 des 505 513 octets** n'appartiennent à aucun composant connu. Ce n'est pas une erreur : c'est le code
du projet lui-même.

| Dossier | Octets | Ce que c'est |
|---|---|---|
| `Application/` | 241 460 | l'application C++ de l'auteur |
| `DevCore/...` | 67 453 au moins | DevCore, la bibliothèque de l'auteur (polices, affichage, interface…) |
| `Src/` | 15 800 | le code généré par CubeMX (`main.c`, interruptions, MSP) |
| `Startup/` | 490 | le code de démarrage |

C'est la liste à relire sur chaque projet. Si une bibliothèque tierce y apparaît, le SBOM ne la décrit pas
et il faut l'ajouter (fwsbom reconnaît par exemple littlefs, CherryUSB ou Dhara où qu'ils soient rangés).

### 7. Écrire le SBOM — étape 7 et [`sbom.cdx.json`](sbom.cdx.json)

Le fichier est au format **CycloneDX 1.5**, lisible par Dependency-Track, Grype ou OSV-Scanner. Pour chaque
composant : nom, version, fournisseur, licence, **purl**, **CPE** quand le NVD en a un, et des propriétés
`fwsbom:*` : d'où vient la version (`fwsbom:evidence`), combien d'octets il occupe (`fwsbom:linked-bytes`),
si une recherche de failles est possible (`fwsbom:cve-lookup`).

C'est exactement ce que produit la commande :

```bash
fwsbom <projet> --map firmware.map --linked-only --name SmartPendant --version 1.0.0 \
    --supplier "Démo fwsbom-stm32" -o sbom.cdx.json --summary
```

Son affichage est dans [`3-resume.txt`](3-resume.txt).

## La vérification : ce SBOM est-il juste ? — [`4-verification.txt`](4-verification.txt)

Le SBOM est comparé au binaire par des moyens **indépendants de fwsbom** :

- les **informations de débogage** du `.elf` disent de quel fichier source vient chaque octet ;
- les **fichiers `.d`** disent quels fichiers le compilateur a lus.

Résultat : **95 fichiers de code tiers utilisés, 160 828 octets placés, 160 828 couverts** par les 6 composants
liés, dans les deux modes (avec et sans `.d`). Aucun octet de code tiers n'est oublié, aucun composant n'est
en trop.

## Les failles connues — [`5-failles.txt`](5-failles.txt)

```bash
fwsbom <projet> --map firmware.map --linked-only --scan
```

fwsbom interroge le NVD pour les 3 composants présents qui ont un CPE et une version :

| Composant | Résultat du NVD |
|---|---|
| FatFs R0.12c | aucune faille connue |
| FreeRTOS-Kernel 10.3.1 | 2 failles élevées ; versions corrigées : 10.4.6 et suivantes |
| newlib 4.4.0 | 1 faille critique |

Les 7 autres ne peuvent pas être vérifiés automatiquement : la HAL, CMSIS et la bibliothèque USB de ST n'ont
pas de CPE dans le NVD, et la bibliothèque USB n'a pas de version dans le projet.

**Une faille listée n'est pas une faille exploitable.** Le NVD rattache une faille à des versions ; il faut
ensuite vérifier si le produit est concerné. Pour ce projet :

- **CVE-2021-43997** (FreeRTOS) vise les ports **avec MPU** (`xPortRaisePrivilege`). SmartPendant utilise le
  port `ARM_CM4F`, sans MPU : a priori non concerné.
- **CVE-2021-27504** (FreeRTOS) : dépassement d'entier dans `malloc` pour de très grandes tailles. Le projet
  utilise l'allocateur `heap_4` : à examiner.
- **CVE-2024-30949** (newlib) vise `_gettimeofday`. Attention : newlib, libgcc et libstdc++ sont ceux de la
  chaîne de compilation **qui a lié le binaire**, ici celle de la CI. Sur un vrai produit, lancer fwsbom sur
  la machine de build du produit.

Les failles trouvées sont aussi écrites dans [`sbom-avec-failles.cdx.json`](sbom-avec-failles.cdx.json)
(section `vulnerabilities`), avec le lien vers chaque fiche du NVD.

## Ce que la démo a appris à fwsbom

En construisant cette démo, l'étape 3 a montré que le binaire contenait `libstdc++_nano.a`, la bibliothèque
C++ de GCC, que fwsbom ne déclarait pas. Elle est maintenant dans le SBOM des projets C++ (version de
fwsbom `0.4.0+stm32.9`).

## Refaire la démo

Sous Linux ou WSL, avec la chaîne [Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads)
dans le `PATH` :

```bash
demonstration/run_demo.sh                     # écrit dans demonstration/smartpendant/
demonstration/run_demo.sh /tmp/ma-demo        # ou ailleurs
```

Sur votre propre projet, l'explication étape par étape s'obtient avec :

```bash
python demonstration/explain_sbom.py <dossier-du-projet> <Debug>/<projet>.map
```
