# SPDX-License-Identifier: Apache-2.0
"""Résumé lisible d'une démo fwsbom, en Markdown, pour la page d'un run GitHub Actions.

Le job `demonstration` de la CI l'ajoute au résumé du run ($GITHUB_STEP_SUMMARY) : on y lit le SBOM produit par ce run
(composants, versions, octets dans le binaire), sa vérification contre le binaire et les failles connues,
avec une courte explication de ce qu'est un SBOM et des liens vers le tutoriel complet.

usage: python demonstration/ci_summary.py DOSSIER_DE_SORTIE_DE_LA_DEMO   (celui de demonstration/run_demo.sh)
"""
import json
import os
import re
import sys

KIND = {"source": "code source", "toolchain": "chaîne de compilation", "prebuilt": "bibliothèque précompilée",
        "package": "package livré"}
LOOKUP = {"cpe": "recherchée", "not-possible:no-cpe": "impossible : pas de CPE",
          "not-possible:unknown-version": "impossible : version inconnue"}
SEVERITY = {"critical": "critique", "high": "élevée", "medium": "moyenne", "low": "faible", "none": "aucune"}


def n(x):
    """12345 -> '12 345' (espace fine insécable, à la française)."""
    return "{:,}".format(int(x)).replace(",", " ")


def props(c):
    out = {}
    for p in c.get("properties", []):
        out.setdefault(p["name"], []).append(p["value"])
    return out


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = "."  # dossier de la démo lu par main(), pour les liens relatifs


def link(path):
    """Lien vers un fichier du dépôt : à la version de ce run dans GitHub Actions, sinon relatif au dossier de
    la démo (demonstration/smartpendant/resume.md se lit tel quel sur GitHub)."""
    env = os.environ
    if env.get("GITHUB_REPOSITORY") and env.get("GITHUB_SHA"):
        return "{}/{}/blob/{}/{}".format(env.get("GITHUB_SERVER_URL", "https://github.com"),
                                         env["GITHUB_REPOSITORY"], env["GITHUB_SHA"], path)
    # the repository the output folder sits in (demonstration/smartpendant/), else this script's
    top = OUT_DIR
    while not os.path.isfile(os.path.join(top, "docs", "tutoriel-sbom.md")):
        if os.path.dirname(top) == top:
            top = REPO
            break
        top = os.path.dirname(top)
    return os.path.relpath(os.path.join(top, path), OUT_DIR).replace(os.sep, "/")


def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def licence(c):
    for entry in c.get("licenses", []):
        lic = entry.get("license", {})
        return lic.get("id") or lic.get("name") or ""
    return ""


def main(out_dir):
    global OUT_DIR
    OUT_DIR = os.path.abspath(out_dir)
    bom = json.loads(read(os.path.join(out_dir, "sbom.cdx.json")) or "{}")
    if not bom:
        print("## SBOM\n\nLa démo n'a pas produit de SBOM : voir le journal du job.")
        return 0  # le job a déjà échoué à l'étape de la démo
    scanned = json.loads(read(os.path.join(out_dir, "sbom-avec-failles.cdx.json")) or "{}")
    vulns = scanned.get("vulnerabilities") if scanned else None
    resume, verif = read(os.path.join(out_dir, "3-resume.txt")), read(os.path.join(out_dir, "4-verification.txt"))
    compilation = read(os.path.join(out_dir, "1-compilation.txt"))
    meta = bom["metadata"]["component"]
    tool = bom["metadata"]["tools"]["components"][0]
    comps = bom["components"]
    by_ref = {c["bom-ref"]: c for c in comps}
    found = {}  # bom-ref -> [vulnérabilités]
    for v in vulns or []:
        for a in v.get("affects", []):
            found.setdefault(a["ref"], []).append(v)
    m = re.search(r"(\d+) of (\d+) bytes come from objects not tied", resume)
    other, total = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    w = []
    out = w.append

    out("# SBOM du firmware {} {}\n".format(meta["name"], meta["version"]))
    out("Ce run a **compilé un vrai projet STM32** puis en a produit le **SBOM** avec fwsbom {}, au format "
        "CycloneDX {}. Tout ce qui suit vient des fichiers produits par ce run (artefact `demonstration-smartpendant`)."
        "\n".format(tool["version"], bom["specVersion"]))
    ok = verif and "ÉCART" not in verif
    packages = [c for c in comps if (props(c).get("fwsbom:kind") or [""])[0] == "package"]
    facts = ["**{} composants** dans le binaire".format(len(comps) - len(packages))
             + (", issus de {}".format(", ".join("{} {}".format(c["name"], c.get("version", "")) for c in packages))
                if packages else "")]
    if total:
        facts.append("**{} octets** placés dans le binaire, dont **{}** de code tiers identifié".format(
            n(total), n(total - other)))
    facts.append("vérification contre le binaire : " + ("**aucun écart** ✅" if ok else "**écarts trouvés** ⚠️"))
    if vulns is None:
        facts.append("failles connues : recherche non faite (NVD injoignable)")
    else:
        facts.append("**{} faille(s) connue(s)** dans le NVD".format(len(vulns)) + (" ⚠️" if vulns else " ✅"))
    out("".join("- {}\n".format(f) for f in facts))

    out("<details><summary><b>Un SBOM, c'est quoi ?</b> (30 secondes)</summary>\n")
    out("Un **SBOM** (*Software Bill of Materials*, nomenclature logicielle) est la **liste des ingrédients** "
        "d'un logiciel : chaque bibliothèque tierce qu'il contient, avec sa version, son fournisseur, sa licence "
        "et un identifiant standard. Il sert à répondre en quelques secondes à la question « mon produit "
        "contient-il la version de FreeRTOS touchée par cette faille ? », et il devient une obligation : le "
        "*Cyber Resilience Act* européen l'exige pour les produits avec des éléments numériques.\n")
    out("Pour un firmware, il n'y a pas de gestionnaire de paquets à interroger : les bibliothèques sont copiées "
        "dans le projet et leur version est écrite dans une macro ou des notes de version. Et tout ce qui est "
        "dans le dossier n'est pas dans le binaire. fwsbom lit donc les sources **et** le fichier `.map` de "
        "l'éditeur de liens, pour ne déclarer que ce qui est réellement embarqué.\n")
    out("Le tutoriel complet : [{}]({}).\n".format("docs/tutoriel-sbom.md", link("docs/tutoriel-sbom.md")))
    out("</details>\n")

    out("## Les composants du binaire\n")
    out("| Composant | Version | Fournisseur | Licence | Dans le binaire | Identifiant (purl) | Failles connues |")
    out("|---|---|---|---|---|---|---|")
    for c in comps:
        p = props(c)
        kind = (p.get("fwsbom:kind") or [""])[0]
        if p.get("fwsbom:linked-bytes"):
            size = "{} octets".format(n(p["fwsbom:linked-bytes"][0]))
        elif kind == "package":
            size = "ensemble livré"
        elif kind == "source":
            size = "en-têtes lus par le compilateur"
        else:
            size = "oui"
        lookup = (p.get("fwsbom:cve-lookup") or [""])[0]
        if lookup == "cpe" and vulns is not None:
            hits = found.get(c["bom-ref"], [])
            fail = "aucune ✅" if not hits else "**{}** ⚠️".format(len(hits))
        else:
            fail = LOOKUP.get(lookup, lookup or "—")
        out("| **{}** | {} | {} | {} | {} | `{}` | {} |".format(
            c["name"], c.get("version") or "*inconnue*", c.get("supplier", {}).get("name", ""), licence(c) or "—",
            size, c.get("purl", ""), fail))
    out("\n*Dans le binaire* : octets que le composant occupe dans l'image, d'après le `.map`. Les composants "
        "faits d'en-têtes (CMSIS) n'y placent pas d'objet : fwsbom sait qu'ils sont utilisés par les fichiers "
        "`.d` du compilateur. *Le package STM32Cube* est l'ensemble livré par ST dont le projet a été généré.\n")

    out("## La vérification : ce SBOM est-il juste ?\n")
    out("Le SBOM est comparé au binaire par des moyens **indépendants de fwsbom** : les informations de débogage "
        "du `.elf` (d'où vient chaque octet) et les fichiers `.d` (quels fichiers le compilateur a lus).\n")
    for line in verif.splitlines():
        r = re.match(r"\[(.+?)\] (\d+) vendor files used, (\d+) bytes placed, (\d+) covered by (\d+) linked", line)
        if r:
            mode = "avec les fichiers .d" if ".d" in r.group(1) else "sans les .d (estimation par #include)"
            out("- {} : **{}** fichiers de code tiers utilisés, **{}** octets placés, **{}** couverts par les {} "
                "composants".format(mode, r.group(2), n(r.group(3)), n(r.group(4)), r.group(5)))
        elif "ÉCART" in line:
            out("  - ⚠️ " + line.strip())
    out("\nRésultat : " + ("**aucun octet de code tiers oublié, aucun composant en trop.** ✅\n" if ok
                           else "**des écarts sont à examiner** (voir `4-verification.txt`). ⚠️\n"))

    out("## Les failles connues (NVD)\n")
    if vulns is None:
        out("La recherche n'a pas pu se faire (NVD injoignable depuis le runner). Elle se relance avec "
            "`fwsbom <projet> --map firmware.map --linked-only --scan`.\n")
    elif not vulns:
        out("Aucune faille connue pour les composants vérifiables. ✅\n")
    else:
        out("| Faille | Composant | Gravité | Score CVSS | Résumé |")
        out("|---|---|---|---|---|")
        for v in vulns:
            rating = (v.get("ratings") or [{}])[0]
            comp = by_ref.get(v["affects"][0]["ref"], {}) if v.get("affects") else {}
            text = " ".join(v.get("description", "").split())
            out("| [{}]({}) | {} {} | {} | {} | {} |".format(
                v["id"], v.get("source", {}).get("url", ""), comp.get("name", "?"), comp.get("version", ""),
                SEVERITY.get(rating.get("severity", ""), rating.get("severity", "")), rating.get("score", ""),
                text[:160] + ("…" if len(text) > 160 else "")))
        out("\n**Une faille listée n'est pas forcément exploitable** : le NVD la rattache à des versions, il faut "
            "ensuite vérifier si le produit utilise la partie touchée. Le tri de ces failles pour ce projet est "
            "expliqué dans [demonstration/smartpendant/README.md]({}).\n".format(link("demonstration/smartpendant/README.md")))
    unchecked = [c["name"] for c in comps if (props(c).get("fwsbom:cve-lookup") or ["cpe"])[0] != "cpe"]
    if unchecked:
        out("Non vérifiables automatiquement : {}. Ils n'ont pas d'identifiant CPE dans le NVD, ou pas de "
            "version dans le projet. Pour eux, il faut suivre les bulletins de l'éditeur.\n".format(
                ", ".join(unchecked)))

    rows = re.findall(r"^\s+(\d+)\s+(\S.*)$", resume.split("not tied to any known component", 1)[-1], re.M)
    if rows:
        out("## Ce que le SBOM ne décrit pas\n")
        out("{} des {} octets ne viennent d'aucun composant connu. Ce n'est pas une erreur : c'est le code du "
            "projet lui-même. C'est la liste à relire : une bibliothèque tierce qui s'y trouverait manquerait au "
            "SBOM.\n".format(n(other), n(total)))
        out("| Dossier | Octets |")
        out("|---|---|")
        for size, folder in rows:
            out("| `{}` | {} |".format(folder, n(size)))
        out("")

    sample = next((c for c in comps if c.get("cpe")), comps[0])
    out("<details><summary><b>Lire le fichier : un composant, champ par champ</b></summary>\n")
    out("```json\n" + json.dumps(sample, ensure_ascii=False, indent=2) + "\n```\n")
    out("- `name`, `version`, `supplier`, `licenses` : ce qu'est le composant et qui le fournit.")
    out("- `purl` (*package URL*) : identifiant standard du paquet, que comprennent les outils d'analyse.")
    out("- `cpe` : l'identifiant que le **NVD** utilise pour rattacher les failles ; sans lui, pas de recherche "
        "automatique.")
    out("- `fwsbom:evidence` : le fichier où la version a été lue (la preuve) ; `fwsbom:linked-bytes` : la place "
        "dans le binaire ; `fwsbom:cve-lookup` : si la recherche de failles est possible.\n")
    out("</details>\n")
    if compilation:
        out("<details><summary><b>La compilation de ce run</b></summary>\n")
        out("```\n" + compilation.strip() + "\n```\n")
        out("</details>\n")

    out("## Aller plus loin\n")
    out("- [Tutoriel : comprendre et produire le SBOM d'un firmware STM32]({})".format(link("docs/tutoriel-sbom.md")))
    out("- [La démo pas à pas : les 7 étapes de fwsbom sur ce projet]({})".format(link("demonstration/smartpendant/README.md")))
    out("- Les fichiers de ce run : artefact **`demonstration-smartpendant`** en bas de cette page (SBOM, étapes, "
        "vérification, failles)")
    print("\n".join(w))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
