# SBOM du firmware SmartPendant 1.0.0

Ce run a **compilé un vrai projet STM32** puis en a produit le **SBOM** avec fwsbom 0.4.0+stm32.10, au format CycloneDX 1.5. Tout ce qui suit vient des fichiers produits par ce run (artefact `demonstration-smartpendant`).

- **9 composants** dans le binaire, issus de STM32Cube FW_F4 1.28.3
- **505 513 octets** placés dans le binaire, dont **180 132** de code tiers identifié
- vérification contre le binaire : **aucun écart** ✅
- **3 faille(s) connue(s)** dans le NVD ⚠️

<details><summary><b>Un SBOM, c'est quoi ?</b> (30 secondes)</summary>

Un **SBOM** (*Software Bill of Materials*, nomenclature logicielle) est la **liste des ingrédients** d'un logiciel : chaque bibliothèque tierce qu'il contient, avec sa version, son fournisseur, sa licence et un identifiant standard. Il sert à répondre en quelques secondes à la question « mon produit contient-il la version de FreeRTOS touchée par cette faille ? », et il devient une obligation : le *Cyber Resilience Act* européen l'exige pour les produits avec des éléments numériques.

Pour un firmware, il n'y a pas de gestionnaire de paquets à interroger : les bibliothèques sont copiées dans le projet et leur version est écrite dans une macro ou des notes de version. Et tout ce qui est dans le dossier n'est pas dans le binaire. fwsbom lit donc les sources **et** le fichier `.map` de l'éditeur de liens, pour ne déclarer que ce qui est réellement embarqué.

Le tutoriel complet : [docs/tutoriel-sbom.md](../../docs/tutoriel-sbom.md).

</details>

## Les composants du binaire

| Composant | Version | Fournisseur | Licence | Dans le binaire | Identifiant (purl) | Failles connues |
|---|---|---|---|---|---|---|
| **CMSIS-Core** | 5.6 | Arm | Apache-2.0 | en-têtes lus par le compilateur | `pkg:generic/cmsis-core@5.6` | impossible : pas de CPE |
| **FatFs** | R0.12c | ChaN | FatFs (BSD-1-Clause-style) | 16 741 octets | `pkg:generic/fatfs@R0.12c` | aucune ✅ |
| **FreeRTOS-Kernel** | 10.3.1 | Amazon / FreeRTOS | MIT | 84 795 octets | `pkg:github/FreeRTOS/FreeRTOS-Kernel@V10.3.1` | **2** ⚠️ |
| **STM32 USB Device Library** | *inconnue* | STMicroelectronics | SLA0044 / Apache-2.0 (see package) | 8 287 octets | `pkg:github/STMicroelectronics/stm32-mw-usb-device` | impossible : version inconnue |
| **STM32Cube FW_F4** | 1.28.3 | STMicroelectronics | See package | ensemble livré | `pkg:github/STMicroelectronics/STM32CubeF4@v1.28.3` | impossible : pas de CPE |
| **STM32F4xx CMSIS Device** | 2.6.11 | STMicroelectronics | Apache-2.0 | en-têtes lus par le compilateur | `pkg:github/STMicroelectronics/cmsis-device-f4@v2.6.11` | impossible : pas de CPE |
| **STM32F4xx HAL Driver** | 1.8.5 | STMicroelectronics | BSD-3-Clause | 51 069 octets | `pkg:github/STMicroelectronics/stm32f4xx-hal-driver@v1.8.5` | impossible : pas de CPE |
| **newlib** | 4.4.0 | newlib project | See toolchain | 15 756 octets | `pkg:generic/newlib@4.4.0` | **1** ⚠️ |
| **libgcc** | 13.3.1 | GNU Project | GPL-3.0-or-later WITH GCC-exception-3.1 | 3 256 octets | `pkg:generic/libgcc@13.3.1` | impossible : pas de CPE |
| **libstdc++** | 13.3.1 | GNU Project | GPL-3.0-or-later WITH GCC-exception-3.1 | 31 octets | `pkg:generic/libstdc++@13.3.1` | impossible : pas de CPE |

*Dans le binaire* : octets que le composant occupe dans l'image, d'après le `.map`. Les composants faits d'en-têtes (CMSIS) n'y placent pas d'objet : fwsbom sait qu'ils sont utilisés par les fichiers `.d` du compilateur. *Le package STM32Cube* est l'ensemble livré par ST dont le projet a été généré.

## La vérification : ce SBOM est-il juste ?

Le SBOM est comparé au binaire par des moyens **indépendants de fwsbom** : les informations de débogage du `.elf` (d'où vient chaque octet) et les fichiers `.d` (quels fichiers le compilateur a lus).

- avec les fichiers .d : **95** fichiers de code tiers utilisés, **160 828** octets placés, **160 828** couverts par les 6 composants
- sans les .d (estimation par #include) : **95** fichiers de code tiers utilisés, **160 828** octets placés, **160 828** couverts par les 6 composants

Résultat : **aucun octet de code tiers oublié, aucun composant en trop.** ✅

## Les failles connues (NVD)

| Faille | Composant | Gravité | Score CVSS | Résumé |
|---|---|---|---|---|
| [CVE-2021-43997](https://nvd.nist.gov/vuln/detail/CVE-2021-43997) | FreeRTOS-Kernel 10.3.1 | élevée | 7.8 | FreeRTOS versions 10.2.0 through 10.4.5 do not prevent non-kernel code from calling the xPortRaisePrivilege internal function to raise privilege. FreeRTOS versi… |
| [CVE-2021-27504](https://nvd.nist.gov/vuln/detail/CVE-2021-27504) | FreeRTOS-Kernel 10.3.1 | élevée | 7.4 | Texas Instruments devices running FREERTOS, malloc returns a valid pointer to a small buffer on extremely large values, which can trigger an integer overflow vu… |
| [CVE-2024-30949](https://nvd.nist.gov/vuln/detail/CVE-2024-30949) | newlib 4.4.0 | critique | 9.8 | An issue in newlib v.4.3.0 allows an attacker to execute arbitrary code via the time unit scaling in the _gettimeofday function. |

**Une faille listée n'est pas forcément exploitable** : le NVD la rattache à des versions, il faut ensuite vérifier si le produit utilise la partie touchée. Le tri de ces failles pour ce projet est expliqué dans [demonstration/smartpendant/README.md](README.md).

Non vérifiables automatiquement : CMSIS-Core, STM32 USB Device Library, STM32Cube FW_F4, STM32F4xx CMSIS Device, STM32F4xx HAL Driver, libgcc, libstdc++. Ils n'ont pas d'identifiant CPE dans le NVD, ou pas de version dans le projet. Pour eux, il faut suivre les bulletins de l'éditeur.

## Ce que le SBOM ne décrit pas

325 381 des 505 513 octets ne viennent d'aucun composant connu. Ce n'est pas une erreur : c'est le code du projet lui-même. C'est la liste à relire : une bibliothèque tierce qui s'y trouverait manquerait au SBOM.

| Dossier | Octets |
|---|---|
| `./Application` | 241 460 |
| `./DevCore/Display/Fonts` | 26 510 |
| `./DevCore/Display` | 25 071 |
| `./Src` | 15 800 |
| `./DevCore/Drivers` | 5 200 |
| `./DevCore/FreeRtosWrapper` | 2 926 |
| `./DevCore/UiEngine` | 2 506 |
| `./DevCore/Framework` | 2 157 |

<details><summary><b>Lire le fichier : un composant, champ par champ</b></summary>

```json
{
  "type": "library",
  "bom-ref": "pkg:generic/fatfs@R0.12c",
  "name": "FatFs",
  "version": "R0.12c",
  "supplier": {
    "name": "ChaN"
  },
  "purl": "pkg:generic/fatfs@R0.12c",
  "licenses": [
    {
      "license": {
        "name": "FatFs (BSD-1-Clause-style)"
      }
    }
  ],
  "cpe": "cpe:2.3:a:elm-chan:fatfs:r0.12c:*:*:*:*:*:*:*",
  "properties": [
    {
      "name": "fwsbom:evidence",
      "value": "Middlewares/Third_Party/FatFs/src/ff.h"
    },
    {
      "name": "fwsbom:kind",
      "value": "source"
    },
    {
      "name": "fwsbom:cve-lookup",
      "value": "cpe"
    },
    {
      "name": "fwsbom:linked",
      "value": "true"
    },
    {
      "name": "fwsbom:linked-bytes",
      "value": "16741"
    }
  ]
}
```

- `name`, `version`, `supplier`, `licenses` : ce qu'est le composant et qui le fournit.
- `purl` (*package URL*) : identifiant standard du paquet, que comprennent les outils d'analyse.
- `cpe` : l'identifiant que le **NVD** utilise pour rattacher les failles ; sans lui, pas de recherche automatique.
- `fwsbom:evidence` : le fichier où la version a été lue (la preuve) ; `fwsbom:linked-bytes` : la place dans le binaire ; `fwsbom:cve-lookup` : si la recherche de failles est possible.

</details>

<details><summary><b>La compilation de ce run</b></summary>

```
Compilateur : arm-none-eabi-gcc (Arm GNU Toolchain 13.3.Rel1 (Build arm-13.24)) 13.3.1 20240614
Cœur et FPU (lus dans le .cproject) : -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
Optimisation (celle du projet) : -O0
Dossiers sources déclarés : Application, DevCore, Startup, Src, Middlewares, Drivers
158 fichiers compilés, édition de liens faite : firmware.elf, firmware.map, 158 fichiers .d
   text	   data	    bss	    dec	    hex	filename
 375600	    888	 129944	 506432	  7ba40	firmware.elf
```

</details>

## Aller plus loin

- [Tutoriel : comprendre et produire le SBOM d'un firmware STM32](../../docs/tutoriel-sbom.md)
- [La démo pas à pas : les 7 étapes de fwsbom sur ce projet](README.md)
- Les fichiers de ce run : artefact **`demonstration-smartpendant`** en bas de cette page (SBOM, étapes, vérification, failles)
