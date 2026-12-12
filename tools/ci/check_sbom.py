# SPDX-License-Identifier: Apache-2.0
"""Check fwsbom's result for a real firmware build against two sources that do not depend on fwsbom.

  * The ELF's DWARF line info (arm-none-eabi-nm -l): which source file every placed symbol comes from.
  * The compiler's own .d dependency files: every header and #included file actually used.

The check fails when
  1. placed bytes come from vendor code (any top-level package folder but the examples) that no linked component
     covers: the SBOM forgot something;
  2. a vendor file the compiler used is not covered by a linked component. Exception: headers of a
     library whose own .c files put no byte in the image (declarations only, nothing shipped), whether
     the headers sit next to the sources or in a component fwsbom detected and found not linked;
  3. a component is reported as linked although nothing of it ships: no byte in the ELF, no .c of it
     #included by another object, and (for header-only components) no header used by the compiler;
  4. the linked components or their versions differ from tests/integration/<example>.json (regression).

Both ways fwsbom decides on header-only and #included code are checked: with the compiler's .d files
and without them (following #include from the linked sources). Both must pass.

usage: check_sbom.py PACKAGE_ROOT BUILD_DIR EXPECTED.json [--update]
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from fwsbom import cli, detectors  # noqa: E402

# Vendor code: Drivers/, Middlewares/, Utilities/ in an STM32Cube package or an STM32CubeMX user project (whose
# Core/, USB_DEVICE/, LWIP/, FATFS/... are the user's generated code); in an STM32Cube 2 package, every
# top-level folder but the examples and documentation (arch/, middleware/, part_drivers/, stm32g5xx_*/...).
CLASSIC_VENDOR = ("Drivers", "Middlewares", "Utilities")
NOT_VENDOR = {"Projects", "examples", "Documentation", "_htmresc", ".git", ".github"}


def vendor_dirs(package):
    top = [d for d in os.listdir(package) if os.path.isdir(os.path.join(package, d))]
    if "Drivers" in top:
        return [os.path.join(package, d) for d in CLASSIC_VENDOR if d in top]
    return [os.path.join(package, d) for d in top if d not in NOT_VENDOR]
TOOLCHAIN_VERSIONED = {"newlib", "libgcc", "libstdc++"}  # version follows the compiler installed on the runner


def under(path, root):
    return path == root or path.startswith(root + os.sep)


MODES = (("compiler .d files", "auto"), ("#include estimate", None))


def main(argv):
    if len([a for a in argv if not a.startswith("--")]) != 3:
        print("usage: check_sbom.py PACKAGE_ROOT BUILD_DIR EXPECTED.json [--update]", file=sys.stderr)
        return 2
    status = 0
    for mode, deps in MODES:
        print("--", mode)
        r = check(*argv[:3], deps=deps, update="--update" in argv and deps == "auto")
        print(r["summary"])
        for e in r["errors"]:
            print("FAIL:", e)
        status |= bool(r["errors"])
    return status


def check(package, build, expected_path, deps="auto", update=False, unidentified=()):
    """Returns {"errors": [...], "got": {name: version}, "summary": str}. update: rewrite expected_path first.
    unidentified: folders (relative to package) of third-party code no detector can name (a driver someone
    copied into a user project's Drivers/): left out of the check, fwsbom lists their objects as unattributed."""
    package, build, expected_path = (os.path.realpath(a) for a in (package, build, expected_path))
    skipped = [os.path.realpath(os.path.join(package, u)) for u in unidentified]
    comps, link = cli._apply_map(package, os.path.join(build, "firmware.map"), detectors.detect(package),
                                 depfiles=deps)
    # Vendor code: the vendor folders, plus wherever a detected component sits (a user project's Lib/littlefs)
    vendor = vendor_dirs(package) + [os.path.realpath(c.root) for c in comps
                                     if c.kind == "source" and under(os.path.realpath(c.root), package)]

    def is_vendor(path):
        return any(under(path, v) for v in vendor) and not any(under(path, s) for s in skipped)
    linked = [c for c in comps if c.linked and c.kind == "source"]
    roots = {c.name: os.path.realpath(c.root) for c in linked}
    # CMSIS ships template .c files meant to be copied into the project: it is still a header library.
    header_only = {c.name for c in linked if c.header_only or not any(
        f.endswith((".c", ".s", ".S")) for _, _, fs in os.walk(c.root) for f in fs)}

    def owner(path):
        hits = [n for n, r in roots.items() if under(path, r)]
        return max(hits, key=lambda n: len(roots[n])) if hits else None

    used = {}  # vendor file -> bytes (0 for compile-time only)
    included_code = set()  # .c/.s files pulled into another object by #include
    nm = subprocess.run(["arm-none-eabi-nm", "-S", "-l", "--defined-only", os.path.join(build, "firmware.elf")],
                        capture_output=True, text=True, check=True).stdout
    for line in nm.splitlines():
        head, _, loc = line.partition("\t")
        fields = head.split()
        if len(fields) < 4 or not loc:
            continue
        path = os.path.realpath(loc.rsplit(":", 1)[0])
        if is_vendor(path):
            used[path] = used.get(path, 0) + int(fields[1], 16)
    for d, _, files in os.walk(build):
        for f in files:
            if f.endswith(".d"):
                with open(os.path.join(d, f)) as fh:
                    tokens = fh.read().replace("\\\n", " ").split()
                for n, tok in enumerate(tokens[2:]):  # [0] is the target, [1] the object's own source
                    path = os.path.realpath(os.path.join(build, tok))
                    if is_vendor(path):
                        used.setdefault(path, 0)
                        if path.endswith((".c", ".s", ".S")):
                            included_code.add(path)

    errors = []
    missing = {}
    shipped = {os.path.dirname(p) for p, s in used.items() if s}
    # Components fwsbom found and judged "not linked": their headers may still be used (declarations).
    unlinked = [os.path.realpath(c.root) for c in comps if c.linked is False and c.kind == "source"]
    unlinked_shipping = {r for r in unlinked if any(s and under(p, r) for p, s in used.items())}
    for path, size in used.items():
        if owner(path):
            continue
        lib = os.path.dirname(path)
        if not size and lib not in shipped and any(f.endswith(".c") for f in os.listdir(lib)):
            continue  # compiled library, nothing of it placed: its headers alone ship no code
        if not size and any(under(path, r) and r not in unlinked_shipping for r in unlinked):
            continue  # same, when the headers sit in another folder than the sources (FileX common/inc)
        key = os.path.relpath(lib, package)
        missing[key] = missing.get(key, 0) + size
    for d, size in sorted(missing.items()):
        errors.append("not in the SBOM: {} ({} bytes placed)".format(d, size))
    for name, root in roots.items():
        ships = any(under(p, root) and (s or p in included_code or name in header_only) for p, s in used.items())
        if not ships:
            why = [e for c in linked if c.name == name for e in c.evidence if e.startswith("included-by:")]
            errors.append("reported as linked but nothing of it ships: " + name + (" ({})".format(why[0]) if why else ""))

    got = {c.name: ("" if c.name in TOOLCHAIN_VERSIONED else c.version) for c in comps if c.linked}
    if update:
        with open(expected_path, "w") as fh:
            json.dump(got, fh, indent=2, sort_keys=True)
            fh.write("\n")
    with open(expected_path) as fh:
        want = json.load(fh)
    for name in sorted(set(want) | set(got)):
        if want.get(name) != got.get(name):
            errors.append("expected {}={!r}, got {!r}".format(name, want.get(name), got.get(name)))

    covered = sum(s for p, s in used.items() if owner(p))
    summary = "{} vendor files used, {} bytes placed, {} covered by {} linked components".format(
        len(used), sum(used.values()), covered, len(roots))
    return {"errors": errors, "got": got, "summary": summary}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
