#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Rejoue la démo : un vrai projet STM32 d'utilisateur (SmartPendant, STM32F411), compilé puis passé à fwsbom.
# Linux (ou WSL), avec la chaîne Arm GNU Toolchain dans le PATH. Les fichiers produits vont dans
# demonstration/smartpendant/ (ou le dossier donné en argument).
#
#   demonstration/run_demo.sh [DOSSIER_DE_SORTIE]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
OUT=${1:-$HERE/smartpendant}
CUBE=${CUBE:-$REPO/cube}
BUILD=${BUILD:-$REPO/build-demonstration/smartpendant}
NAME=USER_SmartPendant_F411
mkdir -p "$OUT" "$BUILD"
OUT=$(cd "$OUT" && pwd)
cd "$REPO"  # the outputs name paths relative to the repository, wherever it sits

echo "== 1. Récupération du projet (dépôt GitHub, commit figé dans tests/integration/examples.json)"
python3 "$REPO/tools/ci/fetch_cube.py" "$CUBE" "$NAME"
PROJECT=$CUBE/$NAME

echo "== 2. Compilation, comme STM32CubeIDE (configuration du projet, avec fichiers .map et .d)"
python3 - "$REPO" "$PROJECT" "$BUILD" > "$OUT/1-compilation.txt" <<'PY'
import os, subprocess, sys
repo, project, build = sys.argv[1:4]
sys.path.insert(0, os.path.join(repo, "tools", "ci"))
import build_cubeide
gcc = subprocess.run(["arm-none-eabi-gcc", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
print("Compilateur :", gcc)
print("Cœur et FPU (lus dans le .cproject) :", " ".join(build_cubeide.cpu_flags(project)))
print("Optimisation (celle du projet) :", build_cubeide.project_optimization(project))
print("Dossiers sources déclarés :", ", ".join(build_cubeide.source_folders(project) or ["(tout le projet)"]))
n = build_cubeide.build(project, build, optimization="project")
d = sum(1 for _, _, fs in os.walk(build) for f in fs if f.endswith(".d"))
print("{} fichiers compilés, édition de liens faite : firmware.elf, firmware.map, {} fichiers .d".format(n, d))
size = subprocess.run(["arm-none-eabi-size", "firmware.elf"], cwd=build, capture_output=True, text=True)
print(size.stdout)
PY
cat "$OUT/1-compilation.txt"

echo "== 3. Ce que fait fwsbom, étape par étape"
python3 "$HERE/explain_sbom.py" "$PROJECT" "$BUILD/firmware.map" > "$OUT/2-etapes.txt"

echo "== 4. La commande fwsbom elle-même"
cd "$REPO"
python3 -m fwsbom "$PROJECT" --map "$BUILD/firmware.map" --linked-only \
    --name SmartPendant --version 1.0.0 --supplier "Démo fwsbom-stm32" \
    -o "$OUT/sbom.cdx.json" --summary 2> "$OUT/3-resume.txt"
cat "$OUT/3-resume.txt"

echo "== 5. Vérification indépendante : le SBOM contre le binaire (infos DWARF du .elf, fichiers .d)"
python3 - "$REPO" "$PROJECT" "$BUILD" "$OUT/4-verification.txt" <<'PY'
import json, os, sys, tempfile
repo, project, build, out = sys.argv[1:5]
sys.path.insert(0, os.path.join(repo, "tools", "ci"))
import check_sbom
expected = os.path.join(repo, "tests", "integration", "USER_SmartPendant_F411.json")
with open(out, "w", encoding="utf-8") as fh:
    for mode, deps in check_sbom.MODES:
        r = check_sbom.check(project, build, expected, deps=deps)
        fh.write("[{}] {}\n".format(mode, r["summary"]))
        for e in r["errors"]:
            fh.write("  ÉCART : {}\n".format(e))
        fh.write("  résultat : {}\n".format("aucun écart" if not r["errors"] else "{} écart(s)".format(len(r["errors"]))))
print(open(out, encoding="utf-8").read())
PY

echo "== 6. Recherche des failles connues (NVD)"
python3 -m fwsbom "$PROJECT" --map "$BUILD/firmware.map" --linked-only --scan \
    -o "$OUT/sbom-avec-failles.cdx.json" 2> "$OUT/5-failles.txt" || true
cat "$OUT/5-failles.txt"

echo "== 7. Le résumé lisible, celui de la page du run dans la CI : $OUT/resume.md"
python3 "$HERE/ci_summary.py" "$OUT" > "$OUT/resume.md"
