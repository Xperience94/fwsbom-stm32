# SPDX-License-Identifier: Apache-2.0
"""Fetch the parts of an STM32Cube package that some integration examples need, pinned to one release.

Clones the package of the given examples (tests/integration/examples.json) sparsely: Drivers, Middlewares,
Utilities and the example projects only. Then initialises the git submodules those projects use: the ones
their .project / .cproject reference, plus CMSIS, the HAL driver and the BSP components (BSP drivers
#include component headers that the project files never name).

usage: fetch_cube.py DEST EXAMPLE [EXAMPLE...]     (all examples must belong to the same package)
       DEST/<package id> receives the package, e.g. cube/H7
"""
import configparser
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "..", "..", "tests", "integration", "examples.json")
ALWAYS = ("Drivers/CMSIS", "Drivers/BSP/Components", "_HAL_Driver")


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True)


def app_dir(project):
    """The example's own folder: everything above STM32CubeIDE/ or SW4STM32/<board>/."""
    parts = project.split("/")
    for marker in ("STM32CubeIDE", "SW4STM32"):
        if marker in parts:
            return "/".join(parts[:parts.index(marker)])
    return project


def submodules(dest):
    path = os.path.join(dest, ".gitmodules")
    if not os.path.isfile(path):
        return []
    cp = configparser.ConfigParser()
    cp.read(path)
    return [cp[s]["path"] for s in cp.sections() if "path" in cp[s]]


def main(argv):
    dest_root, names = argv[0], argv[1:]
    with open(CONFIG, encoding="utf-8") as fh:
        config = json.load(fh)
    examples = [config["examples"][n] for n in names]
    pkg_ids = {e["package"] for e in examples}
    if len(pkg_ids) != 1:
        raise SystemExit("examples must belong to one package, got " + ", ".join(sorted(pkg_ids)))
    pkg_id = pkg_ids.pop()
    pkg = config["packages"][pkg_id]
    dest = os.path.join(dest_root, pkg_id)
    if not os.path.isdir(os.path.join(dest, ".git")):
        git("clone", "--quiet", "--depth", "1", "--branch", pkg["tag"], "--filter=blob:none", "--sparse",
            "https://github.com/{}.git".format(pkg["repo"]), dest)
    apps = sorted({app_dir(e["project"]) for e in examples})
    git("sparse-checkout", "set", "Drivers", "Middlewares", "Utilities", *apps, cwd=dest)

    text = ""
    for e in examples:
        for f in (".project", ".cproject"):
            with open(os.path.join(dest, e["project"], f), encoding="utf-8", errors="replace") as fh:
                text += fh.read()
    text = text.replace("\\", "/")
    # Shared project folders outside the example (STM32CubeWBA: Projects/Common/WPAN/Interfaces)
    shared = sorted(set(re.findall(r"(?:\.\./|PROJECT_LOC\}?/)(Projects/[\w.-]+/[\w.-]+)", text)) - set(apps))
    if shared:
        git("sparse-checkout", "add", *shared, cwd=dest)
    wanted = [p for p in submodules(dest)
              if any(a in p for a in ALWAYS) or re.search(re.escape(p) + r"(/|\"|<| |$)", text)]
    print("{}: {} of {} submodules".format(pkg_id, len(wanted), len(submodules(dest))), file=sys.stderr)
    if wanted:
        git("submodule", "update", "--init", "--depth", "1", "--jobs", "8", "--", *wanted, cwd=dest)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
