# SPDX-License-Identifier: Apache-2.0
"""Fetch the parts of an STM32Cube package that some integration examples need, pinned to one release.

Clones the package of the given examples (tests/integration/examples.json) sparsely: the vendor folders
(Drivers, Middlewares, Utilities; arch, middleware, part_drivers... in STM32Cube 2 packages) and the example
projects only, not the hundreds of other examples. Then initialises the git submodules those projects use:
the ones their .project / .cproject or CMake files reference, plus CMSIS, the HAL driver and the BSP
components (BSP drivers #include component headers that the project files never name).

usage: fetch_cube.py DEST EXAMPLE [EXAMPLE...]     (all examples must belong to the same package)
       fetch_cube.py DEST PROJECT                   (a user project of examples.json "projects")
       DEST/<package id> receives the package, e.g. cube/H7
"""
import configparser
import hashlib
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "..", "..", "tests", "integration", "examples.json")
ALWAYS = ("Drivers/CMSIS", "Drivers/BSP/Components", "_HAL_Driver")
NOT_VENDOR = {"Projects", "examples", "Documentation", "_htmresc", ".github"}


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True)


def app_dir(project):
    """The example's own folder: everything above STM32CubeIDE/ or SW4STM32/<board>/, or above <board>/cmake
    for STM32Cube 2 (the application/ sources sit next to the board folder)."""
    parts = project.split("/")
    for marker in ("STM32CubeIDE", "SW4STM32"):
        if marker in parts:
            return "/".join(parts[:parts.index(marker)])
    if parts[-1] == "cmake":
        return "/".join(parts[:-2])
    return project


def project_text(dest, project):
    """What names the files a project uses: .project/.cproject, or every CMake file of a CMake example."""
    folder = os.path.join(dest, project)
    names = [os.path.join(folder, f) for f in (".project", ".cproject") if os.path.isfile(os.path.join(folder, f))]
    if not names:
        top = os.path.join(dest, app_dir(project))
        names = [os.path.join(d, f) for d, _, fs in os.walk(top) for f in fs
                 if f == "CMakeLists.txt" or f.endswith(".cmake")]
    text = ""
    for n in names:
        with open(n, encoding="utf-8", errors="replace") as fh:
            text += fh.read() + "\n"
    return text.replace("\\", "/")


def submodules(dest):
    path = os.path.join(dest, ".gitmodules")
    if not os.path.isfile(path):
        return []
    cp = configparser.ConfigParser()
    cp.read(path)
    return [cp[s]["path"] for s in cp.sections() if "path" in cp[s]]


def fetch_project(dest_root, name, spec):
    """A user's STM32CubeMX project from GitHub (tests/integration/examples.json "projects"), at the pinned
    commit, into DEST/<name>, with its submodules: the whole repository, since projects reach outside their
    own folder (MESC: ../TTerm) and pull libraries in as submodules (SmartPendant: DevCore)."""
    dest = os.path.join(dest_root, name)
    if os.path.isdir(os.path.join(dest, ".git")):
        return
    os.makedirs(dest)
    git("init", "--quiet", cwd=dest)
    git("remote", "add", "origin", "https://github.com/{}.git".format(spec["repo"]), cwd=dest)
    git("fetch", "--quiet", "--depth", "1", "origin", spec["commit"], cwd=dest)
    git("checkout", "--quiet", "FETCH_HEAD", cwd=dest)
    if os.path.isfile(os.path.join(dest, ".gitmodules")):
        git("submodule", "update", "--init", "--recursive", "--depth", "1", "--jobs", "8", cwd=dest)
    # Projects written on Windows may spell a folder two ways (MESC: #include "DASH/..." for MESC_RTOS/Dash).
    # A symbolic link gives Linux the case-insensitive name the author's file system provided.
    for alias, target in spec.get("case_aliases", {}).items():
        link = os.path.join(dest, alias)
        if not os.path.lexists(link):
            os.symlink(target, link, target_is_directory=True)
    print("{}: {}@{}".format(name, spec["repo"], spec["commit"][:12]), file=sys.stderr)


def fetch_headers(dest, lib, dl):
    """A header-only library the project's author installed on their machine and no package manager offers
    (TNC4: Blaze, in /usr/include/blaze): its official release archive, checked against the sha256 of
    examples.json, unpacked into DEST/<lib>, a folder outside the project like the author's /usr/include."""
    out = os.path.join(dest, lib)
    if os.path.isdir(out):
        return
    req = urllib.request.Request(dl["url"], headers={"User-Agent": "fwsbom-ci"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != dl["sha256"]:
        raise SystemExit("{}: sha256 {}, expected {}".format(dl["url"], digest, dl["sha256"]))
    prefix = dl["folder"].strip("/") + "/"
    part = out + ".part"
    shutil.rmtree(part, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for member in tar.getmembers():
            name = posixpath.normpath(member.name)  # "./blaze-3.8/blaze/Math.h"; a "../" never matches prefix
            if not (member.isfile() and name.startswith(prefix)):
                continue
            target = os.path.join(part, *name[len(prefix):].split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with tar.extractfile(member) as src, open(target, "wb") as fh:
                shutil.copyfileobj(src, fh)
    os.replace(part, out)
    print("{}: {} ({} bytes, sha256 OK)".format(lib, dl["url"], len(data)), file=sys.stderr)


def main(argv):
    dest_root, names = argv[0], argv[1:]
    with open(CONFIG, encoding="utf-8") as fh:
        config = json.load(fh)
    projects = config.get("projects", {})
    if any(n in projects for n in names):
        for n in names:
            fetch_project(dest_root, n, projects[n])
            for lib, dl in projects[n].get("header_downloads", {}).items():
                fetch_headers(os.path.join(dest_root, n + ".headers"), lib, dl)
        return 0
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
    # Top-level folders ("tree" entries; submodules at the top, like stm32g5xx_dfp, are initialised below)
    listing = subprocess.run(["git", "ls-tree", "HEAD"], cwd=dest, check=True, capture_output=True, text=True).stdout
    top = [line.split("\t", 1)[1] for line in listing.splitlines() if line.split()[1] == "tree"]
    vendor = [d for d in top if d not in NOT_VENDOR]
    git("sparse-checkout", "set", *vendor, *apps, cwd=dest)

    text = "".join(project_text(dest, e["project"]) for e in examples)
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
