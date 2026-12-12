# Démos

Ce dossier montre fwsbom au travail sur un vrai projet, de la compilation au SBOM, avec la vérification du
résultat et la recherche des failles connues. Rien n'y est simulé : les fichiers sont les sorties réelles
d'une vraie compilation.

Pour comprendre ce qu'est un SBOM et comment le lire, commencez par le
[**tutoriel**](../docs/tutoriel-sbom.md) : il s'appuie sur cette démo.

| Démo | Projet | Ce qu'elle montre |
|---|---|---|
| [`smartpendant/`](smartpendant/README.md) | [SmartPendant](https://github.com/nickshl/SmartPendant) : boîtier de commande CNC, STM32F411, STM32CubeIDE, C++, FreeRTOS, FatFs, USB | Les 7 étapes internes de fwsbom, le SBOM CycloneDX, la vérification contre le binaire (100 % du code tiers couvert), 3 failles connues et comment les trier. Le résumé lisible : [`smartpendant/resume.md`](smartpendant/resume.md) |

## Les outils

- [`run_demo.sh`](run_demo.sh) : rejoue la démo (récupère le projet à un commit figé, le compile, lance
  fwsbom, vérifie, cherche les failles, écrit le résumé). Linux ou WSL, avec la chaîne Arm GNU Toolchain
  dans le `PATH`.
- [`explain_sbom.py`](explain_sbom.py) : affiche chaque étape de fwsbom sur n'importe quel projet compilé.
  Il appelle les mêmes fonctions que la commande `fwsbom` et produit le même SBOM :

  ```bash
  python demo/explain_sbom.py <dossier-du-projet> <dossier-de-build>/<projet>.map
  ```

- [`ci_summary.py`](ci_summary.py) : écrit le résumé lisible d'une démo en Markdown (composants, octets dans
  le binaire, vérification, failles, ce que le SBOM ne décrit pas, un composant expliqué champ par champ) :

  ```bash
  python demo/ci_summary.py demo/smartpendant > resume.md
  ```

## Dans la CI

Le job `demo` de [`.github/workflows/test.yml`](../.github/workflows/test.yml) rejoue la démo à chaque push.
Sur la page du run, l'onglet **Summary** affiche le SBOM produit par ce run, expliqué (le contenu de
`resume.md`), et les fichiers sont joints au run (artefact `demo-smartpendant`). Si fwsbom change de
comportement, la différence se voit en comparant cet artefact aux fichiers de `smartpendant/`.
