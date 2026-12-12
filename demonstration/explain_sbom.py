# SPDX-License-Identifier: Apache-2.0
"""Montre, étape par étape, ce que fait fwsbom pour produire le SBOM d'un firmware.

Le script appelle les mêmes fonctions que la commande `fwsbom` et affiche ce qu'elles trouvent entre deux
étapes. Le SBOM final est identique à celui de `fwsbom ROOT --map MAP --linked-only`.

usage: python demonstration/explain_sbom.py RACINE_DU_PROJET FICHIER.map [DOSSIER_DES_.d]
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from fwsbom import cli, cyclonedx, detectors, mapfile  # noqa: E402

LINKED = {True: "oui", False: "non", None: "?"}


def rel(path, root):
    return os.path.relpath(path, root).replace("\\", "/")


def title(n, text):
    print("\n" + "=" * 100)
    print("ÉTAPE {} — {}".format(n, text))
    print("=" * 100)


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    root, map_path = os.path.abspath(argv[0]), os.path.abspath(argv[1])
    deps = argv[2] if len(argv) > 2 else "auto"

    title(1, "Recherche des composants dans les sources (sans le .map)")
    print("fwsbom parcourt l'arborescence et reconnaît chaque composant à un fichier marqueur, puis lit sa")
    print("version dans ce fichier : macros de version, release notes de ST, fichier VERSION, package.xml, .ioc.\n")
    comps = detectors.detect(root)
    print("{:<32} {:<10} {:<9} {}".format("COMPOSANT", "VERSION", "GENRE", "VERSION LUE DANS"))
    for c in comps:
        print("{:<32} {:<10} {:<9} {}".format(c.name, c.version or "(aucune)", c.kind, c.evidence[0]))
    print("\n{} composant(s) trouvé(s) dans l'arborescence. À ce stade, on ne sait pas lesquels sont dans le "
          "binaire.".format(len(comps)))

    title(2, "Lecture du fichier .map de l'éditeur de liens")
    placed = mapfile.placed_objects(map_path)
    total = sum(p.size for p in placed)
    print("Le .map liste chaque objet (.o) dont des octets ont été PLACÉS dans l'image, avec leur taille.")
    print("Les sections jetées par --gc-sections et les lignes LOAD ne comptent pas.\n")
    print("{} objets placés, {} octets au total.".format(len(placed), total))
    print("Les plus gros :")
    for p in sorted(placed, key=lambda p: -p.size)[:8]:
        print("  {:>8} octets  {}".format(p.size, p.path))

    title(3, "Attribution de chaque objet à un composant")
    print("Chaque objet est rattaché au fichier source du même nom dont le chemin ressemble le plus au sien,")
    print("puis au composant qui contient ce fichier. Les archives de la chaîne de compilation donnent newlib")
    print("(libc, libm), libgcc et, pour un projet C++, libstdc++.\n")
    src = [c for c in comps if c.linkable]
    link, has_sources = mapfile.analyse(root, map_path, [c.root for c in src], detectors.SKIP_DIRS)
    print("{:<32} {:>10}  {}".format("COMPOSANT", "OCTETS", "VERDICT D'APRÈS LE .map SEUL"))
    for i, c in enumerate(src):
        v = None if c.header_only else mapfile.verdict(i, link, has_sources)
        why = {True: "présent (octets placés)", False: "absent (compilable, mais rien de placé)",
               None: "inconnu (fait d'en-têtes, ou nom ambigu)"}[v]
        print("{:<32} {:>10}  {}".format(c.name, link.sizes.get(i, 0), why))
    for archive, n in sorted(link.toolchain.items(), key=lambda x: -x[1]):
        print("{:<32} {:>10}  chaîne de compilation : {}".format("", n, os.path.basename(archive)))

    title(4, "Composants faits d'en-têtes ou inclus par #include : fichiers .d du compilateur")
    print("CMSIS, les en-têtes de pilotes ou une police incluse par #include ne laissent aucun objet dans le")
    print(".map. Les fichiers .d écrits par le compilateur listent chaque fichier réellement lu : un composant")
    print("dont un fichier a été lu par une source liée est présent.\n")
    top = os.path.dirname(map_path) if deps == "auto" else (deps or "")
    n_d = sum(1 for _, _, fs in os.walk(top) for f in fs if f.endswith(".d")) if top else 0
    if n_d:
        # relative to the working directory: the output does not depend on where the repository sits
        print("Mode : {} fichiers .d trouvés dans {} (résultat exact).\n".format(
            n_d, os.path.relpath(top).replace(os.sep, "/")))
    else:
        print("Mode : pas de fichiers .d, estimation en suivant les #include depuis les sources liées\n"
              "(les #if ne sont pas évalués : un composant peut apparaître en trop).\n")
    final, link = cli._apply_map(root, map_path, detectors.detect(root), depfiles=deps)
    by_include = [c for c in final if any(e.startswith("included-by:") for e in c.evidence)]
    if by_include:
        for c in by_include:
            via = next(e for e in c.evidence if e.startswith("included-by:"))[len("included-by:"):]
            kind = "fichier .d qui le cite" if via.endswith(".d") else "source liée qui l'inclut"
            print("  {:<30} présent ; preuve ({}) : {}".format(c.name, kind, os.path.basename(via)))
    else:
        print("  (aucun composant confirmé de cette façon)")

    title(5, "Filtre --linked-only")
    print("Ne restent dans le SBOM que les composants présents (oui) ou indécidables (?).\n")
    for c in final:
        mark = "garde " if c.linked is not False else "RETIRE"
        print("  {}  {:<32} {:<10} présent : {}".format(mark, c.name, c.version or "(aucune)", LINKED[c.linked]))
    kept = [c for c in final if c.linked is not False]

    title(6, "Ce que le SBOM ne décrit pas : objets non attribués")
    rest = sum(link.unattributed.values())
    print("{} des {} octets du binaire viennent d'objets qu'aucun composant connu ne réclame : le code du".format(
        rest, link.total))
    print("projet lui-même, ou une bibliothèque que fwsbom ne connaît pas. À relire sur chaque projet.\n")
    for d, n in sorted(link.unattributed.items(), key=lambda x: -x[1])[:12]:
        print("  {:>8} octets  {}".format(n, d))

    title(7, "Le fichier CycloneDX")
    bom = cyclonedx.render(kept, "demo", "1.0.0", "Demo")
    print("{} composants, format CycloneDX {}. Exemple d'entrée :\n".format(len(bom["components"]),
                                                                          bom["specVersion"]))
    sample = next((c for c in bom["components"] if c.get("cpe")), bom["components"][0])

    print(json.dumps(sample, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
