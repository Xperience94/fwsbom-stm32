# Copyright 2026 Chen Embedded Software LLC
# SPDX-License-Identifier: Apache-2.0
# Modified in the STM32 fork: see CHANGES-STM32.md.
"""fwsbom command line: scan a firmware tree, optionally confirm linkage, emit CycloneDX."""
import argparse
import json
import os
import re
import sys

from . import __version__, cyclonedx, detectors, mapfile, scan


_LIBC = re.compile(r"lib[cgm](_nano)?\.a$")
NEWLIB_CPE = "cpe:2.3:a:newlib_project:newlib:{}:*:*:*:*:*:*:*"


def _newlib_version(archives):
    """Read _newlib_version.h next to the toolchain's libc, when this runs on the machine that linked."""
    for a in archives:
        d = os.path.dirname(os.path.realpath(a))
        for _ in range(8):
            for rel in ("include/_newlib_version.h", "include/newlib/_newlib_version.h"):
                p = os.path.join(d, rel)
                if os.path.isfile(p):
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        m = re.search(r'_NEWLIB_VERSION\s+"([\d.]+)"', fh.read())
                    if m:
                        return m.group(1)
            d = os.path.dirname(d)
    return ""


_CODE_EXT = (".c", ".h", ".s", ".cpp", ".hpp", ".a", ".lib", ".o")


def _has_code(directory):
    """Does the component folder hold any code at all? STM32CubeWL 1.6.0 keeps a Sigfox folder with only its
    release notes: nothing of it can be in the image."""
    return any(f.lower().endswith(_CODE_EXT) for _, _, fs in os.walk(directory) for f in fs)


def _apply_map(root, map_path, comps, compile_commands=None, depfiles="auto"):
    """Set .linked on each component and append what only the linker knows: toolchain and prebuilt libraries.

    depfiles: build directory holding the compiler's .d files, "auto" to use the map's directory when it
    has some (STM32CubeIDE writes them next to the map), or None to estimate by following #include."""
    if depfiles == "auto":
        top = os.path.dirname(os.path.abspath(map_path))
        depfiles = top if any(f.endswith(".d") for _, _, fs in os.walk(top) for f in fs) else None
    src = [c for c in comps if c.linkable]
    link, has_sources = mapfile.analyse(root, map_path, [c.root for c in src], detectors.SKIP_DIRS,
                                     mapfile.compiled_sources(compile_commands) if compile_commands else None,
                                     mapfile.depfile_sources(depfiles) if depfiles else None)
    for i, c in enumerate(src):
        c.linked = None if c.header_only else mapfile.verdict(i, link, has_sources)
        c.linked_bytes = link.sizes.get(i)
        if c.linked is None and not link.lto and not _has_code(c.root):
            c.linked = False
    if not link.lto and link.sources:
        # Code can ship without an object of its own: ST's LCD drivers #include the font .c files, and
        # header-only parts (CMSIS, BSP component headers) never appear in the map at all.
        reached = (mapfile.depfile_inputs(depfiles) if depfiles else
                   mapfile.included_files(root, link.sources, detectors.SKIP_DIRS))
        # Compilers write absolute paths in .d files while the root given on the command line is often
        # relative ("fwsbom cubef4 ..."): compare absolute paths on both sides.
        reached = {os.path.abspath(f): v for f, v in reached.items()}
        for c in src:
            if c.linked:
                continue
            # A library with compiled code but no byte in the image is not shipped, even if one of its
            # headers is included (declarations, macros). Only an #included .c file of it counts.
            exts = None if c.header_only else mapfile.SOURCE_EXT
            croot = os.path.abspath(c.root)
            via = next((reached[f] for f in reached if (f == croot or f.startswith(croot + os.sep))
                        and (exts is None or f.lower().endswith(exts))), None)
            if via:
                c.linked = True
                c.evidence.append("included-by:" + os.path.relpath(via, root).replace("\\", "/"))
            elif c.header_only:
                c.linked = False
    extra = []
    if not link.lto and link.sources and depfiles:
        # Header-only libraries the build read from outside the project (TNC4: Boost in /usr/include): only
        # the .d files can show them; the tree fwsbom scans does not contain them.
        for c, read in detectors.detect_outside(root, reached):
            c.linked = True
            c.evidence.append("included-by:" + os.path.relpath(reached[read], root).replace("\\", "/"))
            extra.append(c)
    libc = {a: n for a, n in link.toolchain.items() if _LIBC.match(os.path.basename(a))}
    if libc:
        ver = _newlib_version(libc)
        extra.append(detectors.Component(
            name="newlib", version=ver, supplier="newlib project", root=root, license="See toolchain",
            purl="pkg:generic/newlib" + ("@" + ver if ver else ""), cpes=[NEWLIB_CPE.format(ver)] if ver else [],
            linked=True, linked_bytes=sum(libc.values()), kind="toolchain",
            evidence=sorted({os.path.basename(a) for a in libc})))
    gcc_version = ""
    for a, n in link.toolchain.items():
        if os.path.basename(a) == "libgcc.a":
            m = re.search(r"/(\d+\.\d+\.\d+)/", a)
            ver = gcc_version = m.group(1) if m else ""
            extra.append(detectors.Component(
                name="libgcc", version=ver, supplier="GNU Project", root=root,
                license="GPL-3.0-or-later WITH GCC-exception-3.1", purl="pkg:generic/libgcc" + ("@" + ver if ver else ""),
                linked=True, linked_bytes=n, kind="toolchain", evidence=["libgcc.a"]))
    # C++ projects link GCC's C++ runtime too (libstdc++_nano.a / libsupc++.a). Its path carries no version:
    # it is the GCC of libgcc.
    cxx = {a: n for a, n in link.toolchain.items() if re.match(r"lib(stdc\+\+|supc\+\+)(_nano)?\.a$", os.path.basename(a))}
    if cxx:
        extra.append(detectors.Component(
            name="libstdc++", version=gcc_version, supplier="GNU Project", root=root,
            license="GPL-3.0-or-later WITH GCC-exception-3.1",
            purl="pkg:generic/libstdc++" + ("@" + gcc_version if gcc_version else ""), linked=True,
            linked_bytes=sum(cxx.values()), kind="toolchain", evidence=sorted({os.path.basename(a) for a in cxx})))
    for a, n in sorted(link.prebuilt.items()):
        name = os.path.basename(a)
        extra.append(detectors.Component(
            name=name, version="", supplier="Unknown", root=root, purl="pkg:generic/" + name.lower(),
            linked=True, linked_bytes=n, kind="prebuilt", evidence=[a]))
    return comps + extra, link


def _print_coverage(link):
    if link.lto:
        print("warning: LTO build. The map no longer names the original objects, so '?' means 'cannot tell'.",
              file=sys.stderr)
    rest = sum(link.unattributed.values())
    if rest:
        print("{} of {} bytes come from objects not tied to any known component (your code, or a library "
              "fwsbom does not know):".format(rest, link.total), file=sys.stderr)
        for d, n in sorted(link.unattributed.items(), key=lambda x: -x[1])[:8]:
            print("  {:>8}  {}".format(n, d), file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="fwsbom",
        description="Generate a CycloneDX SBOM for bare-metal / RTOS C firmware projects.")
    ap.add_argument("root", help="firmware project root directory")
    ap.add_argument("--map", help="GNU ld linker map file; marks which components are actually linked")
    ap.add_argument("--compile-commands", metavar="JSON",
                    help="compile_commands.json of the same build; tells apart two copies of one library")
    ap.add_argument("--deps", metavar="DIR", default="auto",
                    help="build directory with the compiler's .d files (default: the map's directory if it "
                         "has any). They make header-only and #included components exact, not estimated")
    ap.add_argument("--no-deps", dest="deps", action="store_const", const=None,
                    help="ignore .d files and estimate by following #include from the linked sources")
    ap.add_argument("--linked-only", action="store_true",
                    help="drop components whose sources never reached the image (requires --map)")
    ap.add_argument("--name", default="firmware", help="product/firmware name")
    ap.add_argument("--version", dest="product_version", default="0.0.0", help="firmware version")
    ap.add_argument("--supplier", default="Unknown", help="your company name")
    ap.add_argument("-o", "--output", help="write SBOM here instead of stdout")
    ap.add_argument("--summary", action="store_true", help="print a human-readable table to stderr")
    ap.add_argument("--scan", action="store_true",
                    help="look up known vulnerabilities in the NVD (internet access; set NVD_API_KEY to go faster)")
    ap.add_argument("--fail-on", choices=["critical", "high", "medium", "low", "exploited"],
                    help="with --scan: exit 1 if any finding is at least this severe (or actively exploited)")
    ap.add_argument("-V", action="version", version="fwsbom " + __version__)
    args = ap.parse_args(argv)

    if args.linked_only and not args.map:
        ap.error("--linked-only requires --map")
    if args.compile_commands and not args.map:
        ap.error("--compile-commands requires --map")
    if args.fail_on and not args.scan:
        ap.error("--fail-on requires --scan")

    comps = detectors.detect(args.root)
    if args.map:
        comps, link = _apply_map(args.root, args.map, comps, args.compile_commands, args.deps)
        if args.linked_only:
            comps = [c for c in comps if c.linked is not False]

    if args.scan:
        todo = sum(1 for c in comps if c.linked is not False and c.cpes and c.version)
        print("Checking {} component(s) against the NVD{}...".format(
            todo, "" if os.environ.get("NVD_API_KEY") else " (about 7 s each; set NVD_API_KEY to go faster)"),
            file=sys.stderr)
        try:
            scan.scan(comps, progress=lambda c: print("  " + c.name, file=sys.stderr))
        except OSError as exc:
            print("fwsbom: vulnerability lookup failed ({}); SBOM written without scan results".format(exc),
                  file=sys.stderr)
            args.scan = False

    bom = cyclonedx.render(comps, args.name, args.product_version, args.supplier)
    text = json.dumps(bom, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text)

    if args.summary or args.output or args.scan:
        linked_label = {True: "yes", False: "no", None: "?"}
        if args.scan:
            print("{:<28} {:<14} {:<7} {}".format("COMPONENT", "VERSION", "LINKED", "KNOWN VULNERABILITIES"),
                  file=sys.stderr)
            for c in comps:
                note = scan.summary(c.vulns)
                if c.linked is False:
                    note = "(not linked into the image, not checked)"
                elif c.vulns is None:
                    note = "NOT CHECKED (no CPE)" if c.version else "NOT CHECKED (unknown version)"
                elif c.vulns:
                    fixes = sorted({f for v in c.vulns for f in v.fixed_in}, key=scan.version_key)
                    if fixes:
                        note += "; fixed versions include " + ", ".join(fixes[-3:])
                print("{:<28} {:<14} {:<7} {}".format(c.name, c.version or "unknown", linked_label[c.linked], note),
                      file=sys.stderr)
            print("A listed vulnerability means the version is affected per NVD; whether your product is "
                  "exploitable depends on configuration and use.", file=sys.stderr)
        else:
            print("{:<28} {:<14} {:<7} {}".format("COMPONENT", "VERSION", "LINKED", "EVIDENCE"), file=sys.stderr)
            for c in comps:
                print("{:<28} {:<14} {:<7} {}".format(c.name, c.version or "unknown", linked_label[c.linked], c.evidence[0]),
                      file=sys.stderr)
        print("{} component(s)".format(len(comps)), file=sys.stderr)
        blind = [c.name for c in comps if c.linked is not False and c.kind != "package" and not (c.cpes and c.version)]
        if blind:
            print("No CVE lookup possible for: " + ", ".join(blind), file=sys.stderr)
        if args.map:
            _print_coverage(link)

    if args.scan and args.fail_on:
        all_v = [v for c in comps for v in (c.vulns or [])]
        if args.fail_on == "exploited":
            bad = any(v.exploited for v in all_v)
        else:
            bad = scan.worst(all_v) <= scan.SEVERITY_ORDER.index(args.fail_on.upper())
        if bad:
            print("fwsbom: failing because of findings at or above '{}'".format(args.fail_on), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
