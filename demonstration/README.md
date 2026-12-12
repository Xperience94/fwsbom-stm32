# Démonstration : le SBOM d'un vrai projet STM32, de A à Z

Ce dossier montre, sur un **vrai projet d'utilisateur**, comment obtenir son SBOM avec fwsbom, puis comment
le faire analyser par le portail [ESP32 PSIRT](https://esp32-psirt.online/fr/sbom). Rien n'y est simulé : les
fichiers de [`smartpendant/`](smartpendant/README.md) sont les sorties réelles d'une vraie compilation.

Vous découvrez les SBOM ? Lisez d'abord le [tutoriel](../docs/tutoriel-sbom.md) (20 minutes) : il explique ce
qu'est un SBOM et comment le lire, avec ce même projet.

**Le résultat, tout de suite** : [`smartpendant/sbom.cdx.json`](smartpendant/sbom.cdx.json) (le SBOM, format
CycloneDX 1.5) et [`smartpendant/resume.md`](smartpendant/resume.md) (le même, expliqué en clair).

## Le projet

[**SmartPendant**](https://github.com/nickshl/SmartPendant/tree/008bbd55427a) (nickshl, licence BSD-3-Clause) :
un boîtier de commande pour machines CNC, un vrai produit publié sur GitHub.

| | |
|---|---|
| Microcontrôleur | STM32F411CEU6 (Cortex-M4F) |
| Outil | projet **STM32CubeIDE** généré par STM32CubeMX (package STM32Cube FW_F4 1.28.3) |
| Logiciel | application en C++, FreeRTOS, FatFs, bibliothèque USB Device de ST, HAL ; bibliothèque de l'auteur DevCore (sous-module Git) |
| Version utilisée | commit `008bbd55427a`, figé : le résultat est toujours le même |

## Obtenir le SBOM

Trois façons, du plus manuel au plus automatique. Elles donnent le même SBOM.

### A. Sur votre PC, avec STM32CubeIDE (le chemin d'un développeur)

C'est ce que ferait l'équipe qui développe le produit.

**1. Récupérer le projet**, avec son sous-module DevCore :

```bash
git clone --recurse-submodules https://github.com/nickshl/SmartPendant.git
cd SmartPendant
git checkout 008bbd55427a
git submodule update --init --recursive
```

**2. Le compiler dans STM32CubeIDE** : *File > Import > General > Existing Projects into Workspace*, choisir
le dossier `SmartPendant`, puis *Project > Build Project* (configuration **Debug**, celle du projet).
STM32CubeIDE écrit dans `Debug/` le binaire `SmartPendant.elf`, le fichier **`SmartPendant.map`** de
l'éditeur de liens et un fichier **`.d`** par source compilée. fwsbom a besoin des deux derniers : le `.map`
dit ce qui est dans le binaire, les `.d` disent quels en-têtes ont été lus.

**3. Installer fwsbom** (Python 3.9 ou plus, aucune autre dépendance) :

```bash
pip install "git+https://github.com/Xperience94/fwsbom-stm32@main"
```

**4. Produire le SBOM**, depuis le dossier `SmartPendant` :

```bash
fwsbom . --map Debug/SmartPendant.map --linked-only \
    --name SmartPendant --version 1.0.0 --supplier "Ma société" \
    -o sbom.cdx.json --summary
```

(Sous Windows, si la commande `fwsbom` est introuvable : `python -m fwsbom ...`.)

| Option | Rôle |
|---|---|
| `.` | le dossier du projet |
| `--map Debug/SmartPendant.map` | ce que l'éditeur de liens a mis dans le binaire ; les `.d` voisins sont lus automatiquement |
| `--linked-only` | ne garder que ce qui est réellement dans le binaire |
| `--name`, `--version`, `--supplier` | votre produit, tel qu'il apparaîtra dans le SBOM |
| `-o sbom.cdx.json` | le fichier SBOM à écrire |
| `--summary` | afficher en plus un tableau lisible |

**5. Vérifier le résultat.** Le tableau affiché doit lister ces 10 composants
(comparez avec [`smartpendant/3-resume.txt`](smartpendant/3-resume.txt)) :

| Composant | Version | D'où vient la version |
|---|---|---|
| FreeRTOS-Kernel | 10.3.1 | `task.h` |
| STM32F4xx HAL Driver | 1.8.5 | `stm32f4xx_hal.c` |
| STM32F4xx CMSIS Device | 2.6.11 | `stm32f4xx.h` |
| CMSIS-Core | 5.6 | `cmsis_version.h` |
| FatFs | R0.12c | `ff.h` |
| STM32 USB Device Library | *inconnue* | CubeMX a copié le code sans ses notes de version |
| STM32Cube FW_F4 | 1.28.3 | `SmartPendant.ioc` (le package dont le projet est issu) |
| newlib, libgcc, libstdc++ | celle de votre compilateur | les bibliothèques de la chaîne de compilation |

Sous le tableau, fwsbom liste les octets qu'il n'a rattachés à aucun composant : `Application/`, `Src/`,
`Startup/` et `DevCore/`, le code de l'auteur. **C'est la liste à relire** : une bibliothèque tierce qui s'y
trouverait manquerait au SBOM.

Les versions de newlib, libgcc et libstdc++ sont celles du compilateur qui a lié le binaire : produisez le SBOM
sur la machine qui compile le firmware livré.

### B. En une commande, sous Linux ou WSL (sans STM32CubeIDE)

Le script [`run_demo.sh`](run_demo.sh) fait tout : il récupère le projet au commit figé, le compile comme
STM32CubeIDE (réglages lus dans son `.cproject`), lance fwsbom, vérifie le SBOM contre le binaire, cherche les
failles connues et écrit le résumé. Il faut la chaîne
[Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) (13.3, comme la CI)
dans le `PATH`, git et Python 3.9+.

```bash
demonstration/run_demo.sh                    # écrit dans demonstration/smartpendant/
demonstration/run_demo.sh /tmp/ma-demo       # ou ailleurs
```

| Fichier produit | Contenu |
|---|---|
| `1-compilation.txt` | la compilation : chaîne, options lues dans le projet, taille du binaire |
| `2-etapes.txt` | les 7 étapes internes de fwsbom, une à une |
| `3-resume.txt` | le tableau de `fwsbom --summary` |
| **`sbom.cdx.json`** | **le SBOM** |
| `4-verification.txt` | la vérification du SBOM contre le binaire, indépendante de fwsbom |
| `5-failles.txt`, `sbom-avec-failles.cdx.json` | les failles connues du NVD (`--scan`) |
| `resume.md` | tout cela expliqué en clair |

Chaque étape est expliquée dans [`smartpendant/README.md`](smartpendant/README.md).

### C. Dans la CI GitHub

Le job `demonstration` de [`.github/workflows/test.yml`](../.github/workflows/test.yml) lance le script B à
chaque push. Sur la page du run, l'onglet **Summary** affiche le SBOM produit, expliqué (composants, octets
dans le binaire, vérification, failles), et les fichiers sont joints au run (artefact
`demonstration-smartpendant`).

Pour votre propre projet, l'action de ce dépôt fait la même chose en quelques lignes :

```yaml
- uses: Xperience94/fwsbom-stm32@main
  with:
    map: Debug/SmartPendant.map   # active --linked-only
    name: SmartPendant
    supplier: Ma société
```

## Étape suivante : faire analyser le SBOM par le portail ESP32 PSIRT

Le SBOM dit **ce que contient** le firmware. L'étape suivante est de savoir **quelles failles connues**
touchent ces composants, et de le revérifier dans le temps, car de nouvelles failles sont publiées chaque
semaine.

Le portail [**ESP32 PSIRT**](https://esp32-psirt.online/fr/sbom) fait cette analyse. Il croise chaque composant
du SBOM avec les bases **NVD** et **OSV** et produit un **rapport privé** :
- le niveau de risque, la note CVSS maximale et les failles confirmées ou possibles ;
- les failles du catalogue **KEV**, celles qu'on sait activement exploitées ;
- la **couverture**, c'est-à-dire la part des composants qu'il a pu vérifier ;
- des exports JSON et CSV.

Il accepte le **CycloneDX 1.4 à 1.6** en JSON ou XML : le fichier `sbom.cdx.json` de fwsbom (CycloneDX 1.5,
JSON) s'y dépose tel quel.

### À la main : le formulaire

Sur [esp32-psirt.online/fr/sbom](https://esp32-psirt.online/fr/sbom), sans compte :

| Champ | Pour SmartPendant |
|---|---|
| Société, Nom du contact | les vôtres |
| Email de contact | le vôtre : **le lien du rapport est envoyé à cette adresse** |
| Nom du produit | `SmartPendant` |
| Version du firmware | `1.0.0`, celle donnée à `--version` (elle est dans le SBOM, `metadata.component.version`) |
| Cible matérielle | **Autre / carte custom** : le portail est pensé pour l'ESP32 et ne propose pas de STM32 |
| Version ESP-IDF | **laisser vide** : ce n'est pas un projet ESP32 |
| Fichier SBOM | `sbom.cdx.json` |
| Case de consentement | à cocher : le fichier est transmis au PSIRT et conservé 90 jours au plus |

Puis *Lancer l'analyse*. Le rapport arrive par email.

Trois points à surveiller dans le rapport :

- **ESP-IDF.** Le portail indique qu'il ajoute ESP-IDF à l'analyse quand le SBOM ne le contient pas. Un
  firmware STM32 n'en contient pas : si ESP-IDF apparaît dans le rapport, ses failles ne concernent pas
  SmartPendant.
- **La couverture ne sera pas de 100 %.** La HAL, CMSIS et la bibliothèque USB de ST n'ont pas d'identifiant
  CPE dans le NVD, et la bibliothèque USB n'a pas de version dans le projet. fwsbom le signale déjà
  (`fwsbom:cve-lookup` dans le SBOM). Pour ces composants, suivez les bulletins de sécurité de ST.
- **Le lien du rapport donne accès au rapport sans mot de passe.** Gardez-le, et ne le partagez qu'avec ceux
  qui doivent le voir.

Les failles que fwsbom a déjà trouvées dans le NVD sont dans [`smartpendant/5-failles.txt`](smartpendant/5-failles.txt) :
2 pour FreeRTOS 10.3.1, 1 pour newlib 4.4.0. Le portail interroge aussi OSV et peut en trouver d'autres. Dans
tous les cas, **une faille listée n'est pas forcément exploitable**. Le tri de ces trois failles pour
SmartPendant est expliqué dans [`smartpendant/README.md`](smartpendant/README.md#les-failles-connues--5-faillestxt).

### Automatiquement : depuis la CI, à chaque version

Le portail a une API et un modèle de workflow GitHub Actions
([guide](https://esp32-psirt.online/fr/help/ci)). La mise en place :

1. créer un compte sur le portail (*Espace client*) ;
2. créer un **projet** du même nom que le dépôt Git, et sa *policy* (par exemple : échec sur les failles
   critiques et celles du catalogue KEV) ;
3. créer un **jeton d'API** (droits `reports:write` et `reports:read`) ;
4. l'enregistrer dans les secrets du dépôt GitHub (*Settings > Secrets and variables > Actions*) :
   `PSIRT_API_URL` (l'adresse du portail) et `PSIRT_API_TOKEN`. Jamais dans un fichier du dépôt.

Puis, dans le workflow, après la production du SBOM :

```yaml
- name: Envoyer le SBOM au portail PSIRT
  env:
    PSIRT_API_URL: ${{ secrets.PSIRT_API_URL }}
    PSIRT_API_TOKEN: ${{ secrets.PSIRT_API_TOKEN }}
  run: |
    curl -sS --fail-with-body -X POST "$PSIRT_API_URL/api/v1/reports" \
      -H "Authorization: Bearer $PSIRT_API_TOKEN" \
      -F "sbom_file=@sbom.cdx.json" \
      --form-string "project=${{ github.event.repository.name }}" \
      --form-string "version=${{ github.ref_name }}" \
      --form-string "commit=${{ github.sha }}" \
      --form-string "hardware_target=other"
```

La réponse donne une adresse de suivi ; le modèle du portail (`psirt.yml`) attend la fin de l'analyse, publie
les résultats dans l'onglet *Security* de GitHub (SARIF) et fait échouer la CI si la *policy* n'est pas
respectée. Ce modèle cherche un fichier `sbom.json` ou `sbom.spdx` : copier `sbom.cdx.json` en `sbom.json`
avant ses étapes.

Ce dépôt ne le fait pas encore : il faut d'abord un compte et un jeton sur le portail.

## Les outils de ce dossier

- [`run_demo.sh`](run_demo.sh) : la démonstration complète (façon B ci-dessus).
- [`explain_sbom.py`](explain_sbom.py) : affiche chaque étape de fwsbom sur n'importe quel projet compilé ; il
  appelle les mêmes fonctions que la commande `fwsbom` et produit le même SBOM :

  ```bash
  python demonstration/explain_sbom.py <dossier-du-projet> <dossier-de-build>/<projet>.map
  ```

- [`ci_summary.py`](ci_summary.py) : écrit le résumé lisible d'une démonstration en Markdown (celui de la page
  du run dans la CI) :

  ```bash
  python demonstration/ci_summary.py demonstration/smartpendant > resume.md
  ```
