# Tutoriel : comprendre et produire le SBOM d'un firmware STM32

Ce tutoriel part de zéro : ce qu'est un SBOM, à quoi il sert, comment le lire champ par champ, puis comment
produire celui de votre propre projet STM32 et y chercher les failles connues. Comptez 20 minutes.

Tout s'appuie sur un **vrai projet**, [SmartPendant](https://github.com/nickshl/SmartPendant) (boîtier de
commande CNC, STM32F411, C++, FreeRTOS, FatFs, USB), et sur les **vrais fichiers** que la CI produit en le
compilant : ils sont dans [`demonstration/smartpendant/`](../demonstration/smartpendant/README.md), et chaque run de la CI les
refait (job `demonstration`, voir [le chapitre 9](#9-dans-la-ci)).

**Sommaire**

1. [Un SBOM, c'est quoi ?](#1-un-sbom-cest-quoi-)
2. [À quoi ça sert](#2-à-quoi-ça-sert)
3. [Ce que doit contenir un SBOM](#3-ce-que-doit-contenir-un-sbom)
4. [Lire un vrai SBOM, champ par champ](#4-lire-un-vrai-sbom-champ-par-champ)
5. [Pourquoi c'est difficile pour un firmware, et comment fwsbom s'y prend](#5-pourquoi-cest-difficile-pour-un-firmware-et-comment-fwsbom-sy-prend)
6. [Pas à pas : le SBOM de votre projet](#6-pas-à-pas--le-sbom-de-votre-projet)
7. [Chercher les failles connues et les trier](#7-chercher-les-failles-connues-et-les-trier)
8. [Comment savoir si un SBOM est juste](#8-comment-savoir-si-un-sbom-est-juste)
9. [Dans la CI](#9-dans-la-ci)
10. [Bonnes pratiques et limites](#10-bonnes-pratiques-et-limites)
11. [Glossaire](#11-glossaire)

---

## 1. Un SBOM, c'est quoi ?

Vous connaissez la **nomenclature** (BOM, *Bill of Materials*) d'une carte électronique : chaque composant,
avec sa référence fabricant, son fabricant et sa quantité. Elle permet de répondre tout de suite à « quelles
cartes utilisent ce régulateur dont le fabricant vient de publier un erratum ? ».

Le **SBOM** (*Software Bill of Materials*, nomenclature logicielle) est la même chose pour le logiciel : la
liste des composants logiciels d'un produit, chacun avec sa version, son fournisseur, sa licence et un
identifiant standard.

| Nomenclature d'une carte | SBOM d'un firmware |
|---|---|
| un composant : le microcontrôleur, un régulateur | un composant : FreeRTOS, la HAL de ST, FatFs |
| la référence fabricant : `STM32F411CEU6` | la version : `10.3.1` |
| le fabricant : STMicroelectronics | le fournisseur : Amazon / FreeRTOS |
| l'erratum du fabricant | la faille publiée (CVE) |
| le format d'export de la CAO | le format du fichier : **CycloneDX** ou **SPDX** |

Ce n'est pas un document écrit à la main : c'est un **fichier JSON** lisible par des outils, produit à
chaque version du firmware.

## 2. À quoi ça sert

**Réagir à une faille en minutes, pas en semaines.** Une faille est publiée dans FreeRTOS. Sans SBOM, il faut
ouvrir chaque projet, retrouver quelle copie de FreeRTOS il contient et quelle version est écrite dans
`task.h`. Avec un SBOM par version de firmware, on cherche « FreeRTOS-Kernel 10.3.1 » dans les fichiers, ou
un outil comme Dependency-Track le fait tout seul et prévient.

**Connaître ses licences.** Chaque composant y porte sa licence : on voit d'un coup d'œil une bibliothèque
GPL arrivée dans un produit fermé.

**Répondre aux obligations.**

- **Europe, Cyber Resilience Act** (règlement (UE) 2024/2847). Depuis le **11 septembre 2026**, les fabricants
  doivent signaler à l'ENISA sous 24 heures les failles activement exploitées dans leurs produits : il faut
  donc savoir vite ce que contient chaque produit. À partir du **11 décembre 2027**, l'annexe I impose
  d'identifier et de documenter les composants du produit, notamment par un SBOM dans un format courant et
  lisible par machine, couvrant au moins les dépendances de premier niveau.
- **États-Unis** : le décret présidentiel 14028 (2021) a fait du SBOM une pièce que l'administration fédérale
  peut exiger de ses fournisseurs de logiciels. La NTIA a défini les éléments minimaux qu'il doit contenir
  (chapitre suivant).
- **Clients industriels** : de plus en plus de cahiers des charges (automobile, médical, énergie) demandent
  le SBOM avec chaque livraison de firmware.

## 3. Ce que doit contenir un SBOM

La NTIA (agence américaine des télécommunications) a fixé sept **éléments minimaux**. Voici où ils se
trouvent dans un fichier CycloneDX, avec les valeurs du SBOM de SmartPendant :

| Élément minimal | Champ CycloneDX | Dans le SBOM de SmartPendant |
|---|---|---|
| Nom du fournisseur | `components[].supplier.name` | `Amazon / FreeRTOS` |
| Nom du composant | `components[].name` | `FreeRTOS-Kernel` |
| Version du composant | `components[].version` | `10.3.1` |
| Autres identifiants uniques | `components[].purl`, `components[].cpe` | `pkg:github/FreeRTOS/FreeRTOS-Kernel@V10.3.1` |
| Relations de dépendance | `dependencies[]` | le firmware `root-firmware` dépend des 10 composants |
| Auteur des données du SBOM | `metadata.tools`, `metadata.component.supplier` | l'outil `fwsbom`, le fournisseur du firmware |
| Horodatage | `metadata.timestamp` | `2026-12-12T13:33:59+00:00` |

**Deux formats** existent. **CycloneDX** (projet OWASP, normalisé par Ecma sous le nom ECMA-424) vient de la
sécurité et sait porter les failles et leur analyse. **SPDX** (Linux Foundation, norme ISO/IEC 5962) vient du
monde des licences. Les deux sont acceptés partout ; fwsbom écrit du **CycloneDX 1.5**.

## 4. Lire un vrai SBOM, champ par champ

Ouvrez [`demonstration/smartpendant/sbom.cdx.json`](../demonstration/smartpendant/sbom.cdx.json). Sa structure :

```text
sbom.cdx.json
├── bomFormat: "CycloneDX", specVersion: "1.5"   le format et sa version
├── serialNumber: "urn:uuid:…"                   identifiant unique de CE document
├── metadata
│   ├── timestamp                                quand il a été produit
│   ├── tools: fwsbom 0.4.0+stm32.10             qui l'a produit
│   └── component: SmartPendant 1.0.0 (firmware) le produit décrit
├── components[10]                               les ingrédients (détail ci-dessous)
├── dependencies                                 « SmartPendant contient ces 10 composants »
└── vulnerabilities                              seulement avec --scan : les failles trouvées
```

Un composant, celui de FreeRTOS :

```json
{
  "type": "library",
  "bom-ref": "pkg:github/FreeRTOS/FreeRTOS-Kernel@V10.3.1",
  "name": "FreeRTOS-Kernel",
  "version": "10.3.1",
  "supplier": { "name": "Amazon / FreeRTOS" },
  "purl": "pkg:github/FreeRTOS/FreeRTOS-Kernel@V10.3.1",
  "licenses": [ { "license": { "id": "MIT" } } ],
  "cpe": "cpe:2.3:o:amazon:freertos:10.3.1:*:*:*:*:*:*:*",
  "properties": [
    { "name": "fwsbom:evidence", "value": "Middlewares/Third_Party/FreeRTOS/Source/include/task.h" },
    { "name": "fwsbom:kind", "value": "source" },
    { "name": "fwsbom:cve-lookup", "value": "cpe" },
    { "name": "fwsbom:linked", "value": "true" },
    { "name": "fwsbom:linked-bytes", "value": "84795" }
  ]
}
```

| Champ | Ce qu'il dit |
|---|---|
| `type` | `library` pour une bibliothèque ; le produit lui-même est de type `firmware` |
| `bom-ref` | identifiant du composant **dans ce fichier** (utilisé par `dependencies` et `vulnerabilities`) |
| `name`, `version`, `supplier` | ce qu'est le composant et qui le fournit |
| `licenses` | la licence, par son identifiant [SPDX](https://spdx.org/licenses/) (`MIT`, `BSD-3-Clause`…) quand il existe |
| `purl` | le **package URL** : identifiant universel du paquet, de la forme `pkg:<type>/<espace>/<nom>@<version>`. Ici : sur GitHub, dépôt `FreeRTOS/FreeRTOS-Kernel`, étiquette `V10.3.1`. Les outils d'analyse s'en servent pour reconnaître le composant |
| `cpe` | l'identifiant que le **NVD** (la base américaine des failles) utilise pour rattacher les CVE aux produits : `cpe:2.3:<o/a/h>:<éditeur>:<produit>:<version>:…`. Sans CPE, pas de recherche automatique de failles |
| `fwsbom:evidence` | **la preuve** : le fichier où la version a été lue. On peut aller vérifier |
| `fwsbom:kind` | `source` (code dans le projet), `toolchain` (newlib, libgcc, libstdc++ fournis par le compilateur), `prebuilt` (bibliothèque `.a` livrée compilée), `package` (le package STM32Cube dont le projet est issu) |
| `fwsbom:linked`, `fwsbom:linked-bytes` | le composant est-il **dans le binaire**, et combien d'octets il y occupe |
| `fwsbom:cve-lookup` | `cpe` si la recherche de failles est possible ; sinon pourquoi elle ne l'est pas (pas de CPE, version inconnue) |

Les dix composants de SmartPendant :

| Composant | Version | Dans le binaire | Pourquoi il est là |
|---|---|---|---|
| FreeRTOS-Kernel | 10.3.1 | 84 795 octets | le système temps réel |
| STM32F4xx HAL Driver | 1.8.5 | 51 069 octets | les pilotes de périphériques de ST |
| FatFs | R0.12c | 16 741 octets | le système de fichiers de la carte SD |
| newlib | 4.4.0 | 15 756 octets | la bibliothèque C, fournie par le compilateur |
| STM32 USB Device Library | *inconnue* | 8 287 octets | la pile USB de ST (CubeMX l'a copiée sans ses notes de version) |
| libgcc | 13.3.1 | 3 256 octets | les fonctions d'aide de GCC (divisions 64 bits…) |
| libstdc++ | 13.3.1 | 31 octets | la bibliothèque C++ (le projet est en C++) |
| CMSIS-Core | 5.6 | en-têtes | l'accès au cœur Cortex-M, d'Arm |
| STM32F4xx CMSIS Device | 2.6.11 | en-têtes | les registres du STM32F4 |
| STM32Cube FW_F4 | 1.28.3 | package | le package de ST dont le projet a été généré (lu dans le `.ioc`) |

## 5. Pourquoi c'est difficile pour un firmware, et comment fwsbom s'y prend

Pour une application Python ou JavaScript, le SBOM se déduit du fichier des dépendances
(`requirements.txt`, `package-lock.json`). Un projet STM32 n'en a pas, et les outils SBOM habituels (Syft,
Trivy) y trouvent… rien. Les difficultés :

1. **Le code tiers est copié dans le projet.** STM32CubeMX recopie la HAL, CMSIS, FreeRTOS, FatFs dans
   `Drivers/` et `Middlewares/`. Personne ne les « installe ».
2. **Les versions sont éparpillées.** Une macro (`tskKERNEL_VERSION_NUMBER` dans `task.h`), des notes de
   version HTML, le fichier `.ioc`, parfois rien du tout.
3. **Ce qui est dans le dossier n'est pas forcément dans le binaire.** L'éditeur de liens jette ce qui ne sert
   pas (`--gc-sections`). Un SBOM qui liste tout le dossier déclare des composants absents… et leurs failles.
4. **Certains composants ne sont que des en-têtes** (CMSIS, Boost) : ils ne laissent aucune trace dans le
   `.map`.
5. **Une partie vient du compilateur** : newlib, libgcc, libstdc++ sont liés dans le binaire sans être dans le
   projet.

fwsbom combine trois sources, toutes produites par une compilation normale :

```mermaid
flowchart LR
    S["Sources du projet<br/>Drivers/, Middlewares/, .ioc"] -->|"1. reconnaître chaque composant<br/>et lire sa version"| C["Composants trouvés<br/>dans le dossier"]
    M["firmware.map<br/>de l'éditeur de liens"] -->|"2-3. octets placés,<br/>rattachés à un composant"| B["Composants<br/>dans le binaire"]
    D["fichiers .d<br/>du compilateur"] -->|"4. en-têtes réellement lus"| B
    C --> B
    B -->|"5-7. --linked-only"| X["sbom.cdx.json<br/>CycloneDX 1.5"]
    X -->|"--scan"| N["NVD :<br/>failles connues"]
```

Le détail de chaque étape, avec les vraies sorties de SmartPendant, est dans
[`demonstration/smartpendant/README.md`](../demonstration/smartpendant/README.md), et le script
[`demonstration/explain_sbom.py`](../demonstration/explain_sbom.py) l'affiche sur n'importe quel projet compilé.

## 6. Pas à pas : le SBOM de votre projet

**Ce qu'il faut** : Python 3.9 ou plus, et votre projet **compilé** (fwsbom ne compile rien). STM32CubeIDE
écrit le `.map` et les fichiers `.d` par défaut, dans `Debug/` ou `Release/`.

**Étape 1. Installer**

```bash
pip install "git+https://github.com/Xperience94/fwsbom-stm32@main"
```

(Sous Windows, si la commande `fwsbom` est introuvable, utiliser `python -m fwsbom`.)

**Étape 2. Compiler** le projet comme d'habitude (STM32CubeIDE : *Project > Build Project*), dans la
configuration que vous livrez.

**Étape 3. Produire le SBOM**, depuis le dossier du projet :

```bash
fwsbom . --map Release/mon-projet.map --linked-only \
    --name mon-produit --version 1.2.0 --supplier "Ma société" \
    -o sbom.cdx.json --summary
```

| Option | Rôle |
|---|---|
| `.` | le dossier du projet (là où sont `Drivers/`, `Middlewares/`, le `.ioc`) |
| `--map` | le `.map` de la compilation : sans lui, fwsbom ne sait pas ce qui est dans le binaire |
| `--linked-only` | ne garder que les composants présents dans le binaire (recommandé) |
| `--name`, `--version`, `--supplier` | votre produit : ce qui sera écrit dans `metadata.component` |
| `-o` | le fichier à écrire |
| `--summary` | afficher en plus un tableau lisible |

Les fichiers `.d` sont pris automatiquement dans le dossier du `.map`. Sans eux (`--no-deps`), les composants
faits d'en-têtes sont estimés en suivant les `#include`.

**Étape 4. Lire le résumé.** Celui de SmartPendant ([`3-resume.txt`](../demonstration/smartpendant/3-resume.txt)) :

```text
COMPONENT                    VERSION        LINKED  EVIDENCE
CMSIS-Core                   5.6            yes     Drivers/CMSIS/Include/cmsis_version.h
FatFs                        R0.12c         yes     Middlewares/Third_Party/FatFs/src/ff.h
FreeRTOS-Kernel              10.3.1         yes     Middlewares/Third_Party/FreeRTOS/Source/include/task.h
STM32 USB Device Library     unknown        yes     Middlewares/ST/STM32_USB_Device_Library/Core/Src/usbd_core.c
STM32Cube FW_F4              1.28.3         ?       SmartPendant.ioc
...
325381 of 505513 bytes come from objects not tied to any known component (your code, or a library fwsbom does not know):
    241460  ./Application
     26510  ./DevCore/Display/Fonts
     ...
```

- `LINKED` : `yes` dans le binaire, `no` absent (retiré par `--linked-only`), `?` indéterminable (le package,
  ou une compilation avec LTO).
- `VERSION unknown` : le composant est là, mais sa version n'est écrite nulle part dans le projet. À
  compléter à la main si vous la connaissez (ici, celle de la bibliothèque USB du package F4 1.28.3).

**Étape 5. Relire la liste des octets non attribués.** C'est l'étape qu'on oublie. Ces octets viennent de
votre propre code… ou d'une bibliothèque tierce que fwsbom ne connaît pas. Ici, `Application/` et `Src/`
sont le code de l'auteur, et `DevCore/` sa propre bibliothèque : rien ne manque. Si vous y voyez un pilote
copié d'Internet, il faut l'ajouter au SBOM.

**Étape 6. Archiver le SBOM avec la version livrée.** Un SBOM décrit **un binaire précis** : on en produit
un par version, on le garde avec le binaire, et on le donne à ses clients avec la livraison.

## 7. Chercher les failles connues et les trier

```bash
fwsbom . --map Release/mon-projet.map --linked-only --scan
```

fwsbom interroge le NVD pour chaque composant qui a un CPE et une version (environ 7 secondes par composant ;
avec une clé gratuite du NVD dans la variable `NVD_API_KEY`, c'est bien plus rapide). Pour SmartPendant
([`5-failles.txt`](../demonstration/smartpendant/5-failles.txt)) :

| Faille | Composant | Gravité |
|---|---|---|
| [CVE-2021-43997](https://nvd.nist.gov/vuln/detail/CVE-2021-43997) | FreeRTOS-Kernel 10.3.1 | élevée (7,8) |
| [CVE-2021-27504](https://nvd.nist.gov/vuln/detail/CVE-2021-27504) | FreeRTOS-Kernel 10.3.1 | élevée (7,4) |
| [CVE-2024-30949](https://nvd.nist.gov/vuln/detail/CVE-2024-30949) | newlib 4.4.0 | critique (9,8) |

**Une faille listée n'est pas une faille exploitable.** Le NVD rattache une faille à des versions ; il reste
à voir si le produit utilise la partie touchée. C'est le **tri** :

| Faille | Question à se poser | Pour SmartPendant |
|---|---|---|
| CVE-2021-43997 | Le projet utilise-t-il un port FreeRTOS **avec MPU** (`xPortRaisePrivilege`) ? | Non, port `ARM_CM4F` sans MPU : a priori non concerné |
| CVE-2021-27504 | `malloc` peut-il recevoir une très grande taille ? | Allocateur `heap_4` : à examiner |
| CVE-2024-30949 | Le firmware appelle-t-il `_gettimeofday` ? Et quel newlib a lié **le binaire livré** ? | À vérifier sur la machine de build du produit |

Notez la décision pour chaque faille, avec sa justification : CycloneDX prévoit pour cela le champ
`vulnerabilities[].analysis` (`state` : `not_affected`, `exploitable`, `in_triage`… et `justification` :
`code_not_reachable`, `requires_configuration`…). C'est ce qu'on appelle un **VEX**.

Les composants sans CPE (la HAL, CMSIS, la bibliothèque USB de ST) ne peuvent pas être vérifiés
automatiquement : pour eux, il faut suivre les bulletins de sécurité de l'éditeur.

`--fail-on critical` (ou `high`, `medium`, `low`, `exploited`) fait échouer la commande quand une faille au
moins aussi grave est trouvée : pratique pour bloquer une CI.

## 8. Comment savoir si un SBOM est juste

Un SBOM peut être faux de deux façons : **oublier** un composant présent, ou **déclarer** un composant absent
(et donc des failles qui n'en sont pas). Ce dépôt le vérifie sur de vrais binaires, avec des moyens
indépendants de fwsbom :

- les **informations de débogage** du `.elf` (`arm-none-eabi-nm -l`) disent de quel fichier source vient
  chaque octet placé ;
- les **fichiers `.d`** disent quels fichiers le compilateur a lus.

Pour SmartPendant ([`4-verification.txt`](../demonstration/smartpendant/4-verification.txt)) : 95 fichiers de code
tiers utilisés, 160 828 octets placés, **160 828 couverts** par les composants du SBOM. Rien n'est oublié,
rien n'est en trop. La même vérification tourne sur les exemples de ST de 28 familles de STM32 et sur des
projets d'utilisateurs : voir [tests.md](tests.md).

Sur votre projet, la vérification à faire vous-même est celle de l'étape 5 : la liste des octets non
attribués ne doit contenir que votre code.

## 9. Dans la CI

**Dans votre propre CI**, l'action GitHub de ce dépôt produit le SBOM à chaque compilation :

```yaml
- uses: Xperience94/fwsbom-stm32@main
  with:
    map: Release/projet.map      # active --linked-only
    name: mon-produit
    supplier: Ma société
    scan: "true"
    fail-on: critical
```

**Dans la CI de ce dépôt**, le job `demonstration` refait toute la démo SmartPendant à chaque push : récupération du
projet à un commit figé, compilation, fwsbom, vérification, recherche des failles. Il affiche le résultat sur
la page du run (onglet *Summary*) : les composants et leurs versions, la vérification, les failles, ce que
le SBOM ne décrit pas, et un composant expliqué champ par champ. Les fichiers sont joints au run (artefact
`demonstration-smartpendant`). Ce résumé est écrit par [`demonstration/ci_summary.py`](../demonstration/ci_summary.py), qu'on peut
lancer en local sur les fichiers d'une démo :

```bash
python demonstration/ci_summary.py demonstration/smartpendant > resume.md
```

**Pour aller plus loin**, un portail d'analyse comme [ESP32 PSIRT](https://esp32-psirt.online/fr/sbom) prend
le SBOM CycloneDX tel quel, le croise avec les bases NVD et OSV et suit les nouvelles failles dans le temps,
à la main ou depuis la CI : la marche à suivre est dans
[`demonstration/README.md`](../demonstration/README.md#étape-suivante--faire-analyser-le-sbom-par-le-portail-esp32-psirt).

## 10. Bonnes pratiques et limites

- **Un SBOM par binaire livré**, produit par la machine qui a compilé ce binaire : newlib et libgcc sont ceux
  de *sa* chaîne de compilation.
- **Toujours `--map`** : sans lui, le SBOM décrit le dossier, pas le produit.
- **Garder les `.d`** (c'est le réglage par défaut de STM32CubeIDE). Avec CMake et Ninja, ils sont supprimés :
  préférer « Unix Makefiles », ou passer `--compile-commands`.
- **Relire les octets non attribués** à chaque nouvelle bibliothèque ajoutée au projet.
- **Bibliothèques hors du projet** : une bibliothèque d'en-têtes prise dans `/usr/include` (Boost, Blaze…)
  n'est vue que grâce aux fichiers `.d`.
- **Limites** : `.map` de GNU ld uniquement (pas Keil, pas IAR) ; avec la LTO, la présence des composants
  n'est pas déterminable (`?`) ; un firmware à deux images (TrustZone, bootloader + application) a un SBOM
  par image.

## 11. Glossaire

| Terme | Définition |
|---|---|
| **SBOM** | *Software Bill of Materials* : la liste des composants logiciels d'un produit |
| **CycloneDX** | format de SBOM de l'OWASP (JSON ou XML), celui qu'écrit fwsbom |
| **SPDX** | autre format de SBOM, de la Linux Foundation (norme ISO/IEC 5962) |
| **CVE** | identifiant public d'une faille (`CVE-2021-43997`) |
| **NVD** | *National Vulnerability Database* : la base américaine qui décrit chaque CVE et les produits touchés |
| **CPE** | identifiant d'un produit dans le NVD ; c'est lui qui relie un composant à ses CVE |
| **purl** | *package URL* : identifiant standard d'un paquet logiciel (`pkg:github/…@version`) |
| **CVSS** | note de gravité d'une faille, de 0 à 10 |
| **VEX** | la décision documentée « ce produit est / n'est pas touché par cette faille, parce que… » |
| **`.map`** | fichier écrit par l'éditeur de liens : ce qui a été placé dans le binaire, et où |
| **`.d`** | fichier écrit par le compilateur pour chaque source : les en-têtes qu'il a lus |
| **CRA** | *Cyber Resilience Act* : le règlement européen qui rend le SBOM obligatoire |
