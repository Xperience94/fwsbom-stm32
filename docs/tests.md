# Suite de tests

fwsbom est testé à deux niveaux :

| Niveau | Où | Ce qu'il vérifie | Durée |
|---|---|---|---|
| Tests unitaires | `tests/test_*.py` | Chaque règle de détection, sur de petites arborescences et des `.map` écrits à la main | < 1 s |
| Tests d'intégration | `tests/integration/test_stm32_builds.py` | Le SBOM de **vrais firmwares STM32 compilés**, comparé à ce qui est réellement dans le binaire | ~1-2 min par exemple |

Les tests unitaires ne peuvent pas voir qu'un composant est oublié dans un vrai projet : leurs arborescences
sont inventées. Les tests d'intégration, si.

## Tests d'intégration

### Le principe

Pour chaque exemple officiel de ST, la suite :

1. **compile le projet** avec arm-none-eabi-gcc, comme le ferait STM32CubeIDE en Release
   (`tools/ci/build_cubeide.py` lit le `.project` et le `.cproject` de l'exemple) ;
2. **génère le SBOM** avec fwsbom ;
3. **le compare à deux sources indépendantes de fwsbom** :
   - les **infos DWARF** du `.elf` (`arm-none-eabi-nm -l`) : de quel fichier source vient chaque octet
     placé dans le binaire ;
   - les **fichiers `.d`** du compilateur : chaque en-tête et chaque fichier réellement lu.

Si fwsbom oublie un composant, en invente un, ou se trompe de version, un test échoue.

### Les exemples

Tous viennent de **STM32CubeF4 v1.29.0**, carte STM324x9I_EVAL (STM32F429/439). La liste est dans
[`tests/integration/examples.json`](../tests/integration/examples.json).

| Exemple | Code fournisseur placé | Composants principaux |
|---|---|---|
| `SSL_Server` | 215 ko, 277 fichiers | Mbed TLS 2.16.2, lwIP 2.1.2, FreeRTOS 10.3.1, LCD |
| `LwIP_HTTP_Server_Socket_RTOS` | 143 ko, 201 fichiers | lwIP 2.1.2, FreeRTOS 10.3.1, PHY Ethernet dp83848, LCD |
| `USBH_DynamicSwitch` | 70 ko, 109 fichiers | USB Host 3.5.5 (plusieurs classes), FatFs R0.12c, LCD |
| `LibJPEG_Decoding` | 64 ko, 112 fichiers | LibJPEG 8d, FatFs R0.12c, carte SD, LCD |
| `FatFs_USBDisk_MultipleAccess_RTOS` | 46 ko, 93 fichiers | FatFs R0.12c, FreeRTOS 10.3.1, USB Host 3.5.5 |
| `FatFs_USBDisk` | 24 ko, 67 fichiers | FatFs R0.12c, USB Host 3.5.5 |
| `HID_Standalone` | 16 ko, 53 fichiers | USB Device 2.11.6 |

Tous contiennent aussi la HAL 1.8.6, CMSIS-Core 5.6, CMSIS Device 2.6.12, le BSP de la carte, newlib et
libgcc. La liste exacte attendue pour chaque exemple est dans `tests/integration/<exemple>.json`.

### Les tests, pour chaque exemple

| Test | Échoue si… |
|---|---|
| `test_build_outputs` | la compilation n'a pas produit `firmware.elf`, `firmware.map` et les fichiers `.d` |
| `test_expected_file_is_committed` | l'exemple n'a pas encore de fichier de référence (voir « Ajouter un exemple ») |
| `test_sbom_matches_binary_with_depfiles` | avec les fichiers `.d` : du code fournisseur placé dans le binaire n'est couvert par aucun composant, un fichier utilisé par le compilateur n'est couvert par aucun composant, un composant est déclaré présent sans rien livrer, ou la liste diffère de la référence |
| `test_sbom_matches_binary_with_include_estimate` | la même chose, sans fichiers `.d` (fwsbom suit alors les `#include`) |
| `test_cyclonedx_schema` | le fichier CycloneDX n'est pas valide selon le schéma officiel 1.5 |
| `test_cyclonedx_components_and_versions` | les composants ou les versions du **fichier CycloneDX** diffèrent de la référence ; newlib ou libgcc n'ont pas de version |
| `test_cyclonedx_package` | le package `STM32Cube FW_F4 1.29.0` manque |
| `test_cyclonedx_entries_are_consistent` | `bom-ref` en double, dépendances incomplètes, version différente dans le purl ou le CPE, composant non lié gardé malgré `--linked-only`, composant sans preuve (`fwsbom:evidence`) |
| `test_relative_and_absolute_package_path_agree` | `fwsbom cubef4 ...` et `fwsbom /chemin/absolu/cubef4 ...` ne donnent pas le même SBOM |

Le fichier CycloneDX est produit par la ligne de commande, exactement comme un utilisateur la lance, avec
un chemin relatif. C'est ce test qui a révélé un bug : avec un chemin relatif, les composants faits
d'en-têtes (CMSIS, BSP Common…) disparaissaient du fichier (corrigé dans 0.4.0+stm32.3).

### Lancer la suite en local

Il faut Linux (ou WSL) avec arm-none-eabi-gcc et Python 3.9+.

```bash
sudo apt-get install gcc-arm-none-eabi libnewlib-arm-none-eabi
pip install "cyclonedx-python-lib[json-validation]"   # pour le test du schéma (sinon : ignoré)
tools/ci/fetch_cubef4.sh cubef4                        # télécharge les parties utiles de STM32CubeF4 v1.29.0
python -m unittest -v tests/integration/test_stm32_builds.py
```

Sans compilateur ARM ou sans `cubef4/`, la suite est ignorée (`skipped`), sans échec.

Variables d'environnement :

| Variable | Rôle | Défaut |
|---|---|---|
| `FWSBOM_EXAMPLES` | Exemples à lancer, séparés par des virgules | tous |
| `FWSBOM_CUBEF4` | Dossier de STM32CubeF4 | `cubef4` |
| `FWSBOM_BUILD` | Dossier des compilations (réutilisées d'un lancement à l'autre) | `build-integration` |
| `FWSBOM_UPDATE=1` | Réécrire les fichiers de référence à partir de ce lancement | non |

Exemple, un seul projet :

```bash
FWSBOM_EXAMPLES=SSL_Server python -m unittest -v tests/integration/test_stm32_builds.py
```

Pour recompiler, supprimer `build-integration/<exemple>/`.

### Dans la CI GitHub

Le job `stm32-integration` de [`.github/workflows/test.yml`](../.github/workflows/test.yml) lance chaque
exemple en parallèle. STM32CubeF4 est mis en cache entre les lancements. Pour chaque exemple, la page du
run propose en téléchargement (« Artifacts ») le SBOM CycloneDX, le fichier `.map` et, pour un nouvel
exemple, la référence générée.

Le journal affiche une ligne de bilan par mode :

```
[SSL_Server | auto] 277 vendor files used, 215209 bytes placed, 215209 covered by 13 linked components
```

« 215209 bytes placed, 215209 covered » : tous les octets de code fournisseur du binaire appartiennent à un
composant du SBOM.

### Ajouter un exemple

1. Ajouter son nom et son chemin dans `tests/integration/examples.json`, et son nom dans la matrice du job
   `stm32-integration` de `.github/workflows/test.yml`.
2. Pousser. Le test `test_expected_file_is_committed` échoue et la référence générée
   (`<exemple>.json`) est jointe au run.
3. **Relire** cette référence (composants et versions plausibles), la copier dans `tests/integration/`,
   pousser à nouveau.

Seuls les projets STM32CubeIDE de STM32CubeF4 compilés depuis les sources sont pris en charge par
`build_cubeide.py`. Les exemples qui lient des bibliothèques précompilées (STemWin…) ne le sont pas.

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
  ou un vrai `.map` (lignes `LOAD`, `md5.c` en double, polices incluses par `#include`, CMSIS en
  en-têtes, LTO, chemin relatif…).

Ils tournent dans la CI sur Linux et Windows, avec Python 3.10 et 3.13.

## Ce que la suite ne couvre pas

- Une seule famille (STM32F4) et une seule carte ; pas encore de projet CubeMX d'utilisateur.
- `.map` GNU ld uniquement.
- La LTO n'est testée qu'avec un `.map` simulé.
- `--scan` n'est testé qu'avec des réponses NVD simulées.
- Les versions sont figées par les fichiers de référence, mais leur exactitude a été relue à la main une
  fois, pas vérifiée par une source indépendante.
