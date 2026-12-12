# Démos

Ce dossier montre fwsbom au travail sur un vrai projet, de la compilation au SBOM, avec la vérification du
résultat et la recherche des failles connues. Rien n'y est simulé : les fichiers sont les sorties réelles
d'une compilation faite par la CI.

| Démo | Projet | Ce qu'elle montre |
|---|---|---|
| [`smartpendant/`](smartpendant/README.md) | [SmartPendant](https://github.com/nickshl/SmartPendant) : boîtier de commande CNC, STM32F411, STM32CubeIDE, C++, FreeRTOS, FatFs, USB | Les 7 étapes internes de fwsbom, le SBOM CycloneDX, la vérification contre le binaire (100 % du code tiers couvert), 3 failles connues et comment les trier |

## Les outils

- [`run_demo.sh`](run_demo.sh) : rejoue la démo (récupère le projet à un commit figé, le compile, lance
  fwsbom, vérifie, cherche les failles). Linux ou WSL, avec la chaîne Arm GNU Toolchain dans le `PATH`.
- [`explain_sbom.py`](explain_sbom.py) : affiche chaque étape de fwsbom sur n'importe quel projet compilé.
  Il appelle les mêmes fonctions que la commande `fwsbom` et produit le même SBOM :

  ```bash
  python demo/explain_sbom.py <dossier-du-projet> <dossier-de-build>/<projet>.map
  ```

## Dans la CI

Le job `demo` de [`.github/workflows/test.yml`](../.github/workflows/test.yml) rejoue la démo à chaque push
et joint ses sorties au run (artefact `demo-smartpendant`). Si fwsbom change de comportement, la différence
se voit en comparant cet artefact aux fichiers de `smartpendant/`.
