# SPDX-License-Identifier: Apache-2.0
"""Integration test suite: build real ST examples and check fwsbom's SBOM against what is in the binary.

One test class per example of examples.json. Each class builds the example once with arm-none-eabi-gcc
(tools/ci/build_cubeide.py), then checks:

  * the SBOM against the ELF's DWARF info and the compiler's .d files, with and without .d files
    (tools/ci/check_sbom.py): nothing forgotten, nothing reported that does not ship;
  * the linked components and versions against tests/integration/<example>.json (regression);
  * the CycloneDX file produced by the command line, exactly as a user runs it (relative package path):
    schema, components, versions, purls, linkage properties, package and toolchain entries;
  * that a relative and an absolute package path give the same SBOM.

Examples come from every STM32 family, each from its STM32Cube package ("examples" of examples.json), plus
real STM32CubeMX user projects from GitHub ("projects": the project folder itself is the root fwsbom
scans, as a user would run it). Needs arm-none-eabi-gcc on PATH and the packages or projects fetched by
tools/ci/fetch_cube.py. An example that is not fetched is skipped.

    FWSBOM_CUBE=cube                    folder holding the packages, cube/F4, cube/H7... (default: cube)
    FWSBOM_EXAMPLES=F4_SSL_Server,...   only these examples (default: all)
    FWSBOM_BUILD=build-integration      where builds go (default: build-integration in the repository)
    FWSBOM_UPDATE=1                     write tests/integration/<example>.json from this run
    FWSBOM_SYSTEM_INCLUDE=/usr/include  where a project's "system_headers" come from (TNC4: boost)

    python -m unittest -v tests/integration/test_stm32_builds.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools", "ci"))
import build_cubeide  # noqa: E402
import check_sbom  # noqa: E402

with open(os.path.join(HERE, "examples.json"), encoding="utf-8") as _fh:
    CONFIG = json.load(_fh)
CUBE = os.path.abspath(os.environ.get("FWSBOM_CUBE", os.path.join(REPO, "cube")))
BUILD = os.path.abspath(os.environ.get("FWSBOM_BUILD", os.path.join(REPO, "build-integration")))
UPDATE = os.environ.get("FWSBOM_UPDATE") == "1"
# Where the "system_headers" of a project come from (TNC4: boost); the CI installs them with apt
SYSTEM_INCLUDE = os.environ.get("FWSBOM_SYSTEM_INCLUDE", "/usr/include")
# Examples marked "pending" in examples.json (not working yet, reason given there) only run when named.
PROJECTS = CONFIG.get("projects", {})
ALL = dict(CONFIG["examples"], **PROJECTS)
SELECTED = [e for e in os.environ.get("FWSBOM_EXAMPLES", "").split(",") if e] or [
    n for n, e in ALL.items() if "pending" not in e]
TOOLCHAIN = check_sbom.TOOLCHAIN_VERSIONED

NO_GCC = None if shutil.which("arm-none-eabi-gcc") else "arm-none-eabi-gcc not on PATH"


def flatten(components):
    for c in components:
        yield c
        yield from flatten(c.get("components", []))


def props(component):
    out = {}
    for p in component.get("properties", []):
        out.setdefault(p["name"], []).append(p["value"])
    return out


# fwsbom name -> the name ST's sbom_cdx.json uses, when the normalised names do not already agree
_ALIASES = {"stm32g5xxcmsisdevice": "stm32g5xxdfp", "freertoskernel": "freertosrealtimekernel"}
# CMSIS-Core 6.1 (cmsis_version.h) is a component of the CMSIS_6 6.3.0 release: two numberings
_NOT_COMPARABLE = {"cmsiscore"}


def _key(name):
    """'Eclipse ThreadX FileX' / 'eclipse-threadx/filex' -> 'filex'; 'w25q128j_Part_Drivers' -> 'w25q128j'."""
    k = re.sub(r"[^a-z0-9]", "", name.lower())
    k = re.sub(r"^(eclipsethreadx|partdriver|utilities|stm32(?=[a-z]{3,}$))", "", k)
    k = re.sub(r"(partdrivers|stm32|drivers?)$", "", k) or k
    return _ALIASES.get(k, k)


def _numeric(version):
    """'v6.5.1.202602_rel' -> '6.5.1.202602'; 'V11.3.1' -> '11.3.1'."""
    m = re.search(r"\d+(?:\.\d+)*", version or "")
    return m.group(0) if m else ""


def fwsbom(package, map_path, name, out):
    subprocess.run([sys.executable, "-m", "fwsbom", package, "--map", map_path, "--linked-only",
                    "--name", name, "--version", "1.0.0", "-o", out], cwd=REPO, check=True,
                   env=dict(os.environ, PYTHONPATH=REPO))
    with open(out, encoding="utf-8") as fh:
        return json.load(fh)


@unittest.skipIf(NO_GCC, NO_GCC)
class Example(unittest.TestCase):
    example = None  # set by the generated subclasses
    maxDiff = None  # show every difference, not a truncated diff

    @classmethod
    def setUpClass(cls):
        cls.spec = spec = ALL[cls.example]
        if cls.example in PROJECTS:  # a user project: its own folder is the root; package from its .ioc
            cls.package = spec["package"]
            checkout = os.path.join(CUBE, cls.example)
            cls.root = os.path.normpath(os.path.join(checkout, spec.get("root", "")))
            cls.project = os.path.normpath(os.path.join(checkout, spec.get("project", spec.get("root", ""))))
        else:
            cls.package = CONFIG["packages"][spec["package"]]
            cls.root = os.path.join(CUBE, spec["package"])
            cls.project = os.path.join(cls.root, spec["project"])
        if not any(os.path.isfile(os.path.join(cls.project, f)) for f in (".cproject", "CMakePresets.json")):
            raise unittest.SkipTest("{} not fetched (tools/ci/fetch_cube.py {} {})".format(
                cls.project, os.path.relpath(CUBE, REPO), cls.example))
        cls.build = os.path.join(BUILD, cls.example)
        cls.expected_path = os.path.join(HERE, cls.example + ".json")
        cls.map = os.path.join(cls.build, "firmware.map")
        if not os.path.isfile(cls.map):
            extra = list(spec.get("cflags", ()))
            if spec.get("system_headers"):
                # Header-only libraries the author installed on their machine (TNC4: Boost from the "apt"
                # packages, Blaze from "header_downloads", which fetch_cube.py puts in cube/<project>.headers):
                # only those, not the host's whole /usr/include.
                sysinc = cls.build + "-sysinc"
                os.makedirs(sysinc, exist_ok=True)
                downloaded = os.path.join(CUBE, cls.example + ".headers")
                for lib in spec["system_headers"]:
                    src = os.path.join(downloaded if lib in spec.get("header_downloads", {}) else SYSTEM_INCLUDE, lib)
                    if not os.path.lexists(os.path.join(sysinc, lib)):
                        os.symlink(src, os.path.join(sysinc, lib))
                extra += ["-isystem", sysinc]
            build_cubeide.build(cls.project, cls.build, extra=extra, kind=spec.get("build"),
                                optimization="project" if cls.example in PROJECTS else "-Os")
        # A new example has no reference yet: this run records one next to the build for review
        # (test_expected_file_is_committed fails until it is copied into tests/integration).
        cls.expected_file = cls.expected_path if os.path.isfile(cls.expected_path) and not UPDATE else (
            cls.expected_path if UPDATE else os.path.join(cls.build, cls.example + ".json"))
        if cls.expected_file != cls.expected_path or UPDATE:
            check_sbom.check(cls.root, cls.build, cls.expected_file, update=True,
                             unidentified=spec.get("unidentified", {}))
        with open(cls.expected_file, encoding="utf-8") as fh:
            cls.expected = json.load(fh)
        # The CycloneDX file the way a user produces it: package path relative to the working directory.
        rel = os.path.relpath(cls.root, REPO)
        cls.bom = fwsbom(rel, os.path.relpath(cls.map, REPO), cls.example, os.path.join(cls.build, "sbom.cdx.json"))
        cls.components = list(flatten(cls.bom["components"]))

    # -- build -----------------------------------------------------------------------------------------
    def test_build_outputs(self):
        for f in ("firmware.elf", "firmware.map"):
            self.assertTrue(os.path.isfile(os.path.join(self.build, f)), f)
        deps = [f for _, _, fs in os.walk(self.build) for f in fs if f.endswith(".d")]
        self.assertTrue(deps, "the compiler wrote no .d files")

    def test_expected_file_is_committed(self):
        self.assertTrue(os.path.isfile(self.expected_path),
                        "no {}: this run wrote {} for review".format(
                            os.path.relpath(self.expected_path, REPO),
                            os.path.join(self.build, self.example + ".json")))

    # -- SBOM against the binary -------------------------------------------------------------------------
    def check_binary(self, deps):
        r = check_sbom.check(self.root, self.build, self.expected_file, deps=deps,
                             unidentified=self.spec.get("unidentified", {}))
        print("\n  [{} | {}] {}".format(self.example, deps or "#include", r["summary"]), file=sys.stderr)
        errors = r["errors"]
        if deps is None:
            # Known over-estimates of the #include mode (it cannot evaluate #if), listed with their reason in
            # examples.json under "estimate_extra". Only an extra component is tolerated, never a missing one.
            extra = self.spec.get("estimate_extra", {})
            # Libraries read from outside the project (TNC4: Boost in /usr/include) are only visible through
            # the .d files: listed under "outside_dependencies", their absence here is expected.
            outside = self.spec.get("outside_dependencies", {})
            tolerated = ["reported as linked but nothing of it ships: " + n for n in extra] + [
                "expected {}=None, got ".format(n) for n in extra]

            def expected_gap(e):
                return any(e.startswith(t) for t in tolerated) or any(
                    e.startswith("expected {}=".format(n)) and e.endswith(", got None") for n in outside)
            errors = [e for e in errors if not expected_gap(e)]
        self.assertEqual(errors, [], "\n" + "\n".join(errors))

    def test_sbom_matches_binary_with_depfiles(self):
        self.check_binary("auto")

    def test_sbom_matches_binary_with_include_estimate(self):
        self.check_binary(None)

    # -- the CycloneDX file ------------------------------------------------------------------------------
    def test_cyclonedx_schema(self):
        try:
            from cyclonedx.schema import SchemaVersion
            from cyclonedx.validation.json import JsonStrictValidator
        except ImportError:
            self.skipTest('pip install "cyclonedx-python-lib[json-validation]"')
        error = JsonStrictValidator(SchemaVersion.V1_5).validate_str(json.dumps(self.bom))
        self.assertIsNone(error)

    def test_cyclonedx_components_and_versions(self):
        got = {c["name"]: c.get("version", "") for c in self.components
               if props(c).get("fwsbom:kind") in (["source"], ["toolchain"], ["prebuilt"])}
        want = dict(self.expected)
        for name in TOOLCHAIN:  # version follows the runner's compiler: present and non-empty is enough
            if name in want:
                self.assertTrue(got.get(name), "{} has no version in the CycloneDX file".format(name))
                want[name] = got[name]
        self.assertEqual(got, want)

    def test_cyclonedx_package(self):
        # The example's .ioc may add a second entry (the package version CubeMX generated it with).
        found = {(c["name"], c.get("version")) for c in self.components if props(c).get("fwsbom:kind") == ["package"]}
        self.assertIn((self.package["name"], self.package["version"]), found)

    def test_cyclonedx_entries_are_consistent(self):
        refs = [c["bom-ref"] for c in self.components]
        self.assertEqual(len(refs), len(set(refs)), "duplicate bom-ref")
        dependency = next(d for d in self.bom["dependencies"] if d["ref"] == "root-firmware")
        self.assertEqual(set(dependency["dependsOn"]), {c["bom-ref"] for c in self.bom["components"]})
        meta = self.bom["metadata"]["component"]
        self.assertEqual((meta["name"], meta["version"]), (self.example, "1.0.0"))
        for c in self.components:
            with self.subTest(component=c["name"]):
                p = props(c)
                if c.get("version") and c.get("purl"):
                    # pkg:github / pkg:bitbucket purls carry the release tag, which may have a prefix of letters:
                    # V10.3.1, v1.8.6, boost-1.83.0
                    tag = c["purl"].rpartition("@")[2]
                    self.assertRegex(tag, r"^[A-Za-z]*-?" + re.escape(c["version"]) + "$", c["purl"])
                if p.get("fwsbom:kind") == ["package"]:
                    continue
                self.assertEqual(p.get("fwsbom:linked"), ["true"], "--linked-only kept an unlinked component")
                self.assertTrue(p.get("fwsbom:evidence"), "no evidence")
                if c.get("cpe"):  # NVD writes some versions in lower case (FatFs: r0.12c)
                    self.assertIn(":" + c["version"].lower() + ":", c["cpe"].lower())

    def test_versions_match_the_vendor_sbom(self):
        # Most STM32Cube packages ship ST's own CycloneDX SBOM (sbom_cdx.json): an independent source for the
        # versions. It is not always right (it lags behind the files it describes in several packages): every
        # difference must be listed, with what the shipped files say, under "vendor_sbom_differences" of the
        # package in examples.json. An unlisted difference fails, and so does a listed one that is gone.
        path = os.path.join(self.root, "sbom_cdx.json")
        if not os.path.isfile(path):
            self.skipTest("no vendor SBOM in this package")
        with open(path, encoding="utf-8") as fh:
            vendor = {}
            for c in flatten(json.load(fh).get("components", [])):
                vendor.setdefault(_key(c.get("name", "")), []).append(_numeric(c.get("version", "")))
        documented = self.package.get("vendor_sbom_differences", {})
        checked, differences = [], []
        for c in self.components:
            key = _key(c["name"])
            if props(c).get("fwsbom:kind") != ["source"] or key in _NOT_COMPARABLE or key not in vendor:
                continue
            ours = _numeric(c.get("version", ""))
            same = bool(ours) and any(v == ours or v.startswith(ours + ".") for v in vendor[key])
            with self.subTest(component=c["name"]):
                if c["name"] in documented:
                    self.assertFalse(same, "{}: listed in vendor_sbom_differences but now agrees with the vendor "
                                           "SBOM ({}): remove the entry".format(c["name"], ours))
                    differences.append("{} {} (ST: {})".format(c["name"], ours or "-", "/".join(sorted(set(vendor[key])))))
                else:
                    self.assertTrue(same, "{} {} vs vendor SBOM {}: check the shipped files, then fix fwsbom or "
                                          "list the difference".format(c["name"], ours, vendor[key]))
            checked.append(c["name"])
        print("\n  [{}] versions checked against the vendor SBOM: {}{}".format(
            self.example, ", ".join(checked), "; documented differences: " + ", ".join(differences)
            if differences else ""), file=sys.stderr)
        self.assertTrue(checked, "no component could be matched with the vendor SBOM")

    def test_relative_and_absolute_package_path_agree(self):
        absolute = fwsbom(self.root, os.path.abspath(self.map), self.example,
                          os.path.join(self.build, "sbom-abs.cdx.json"))
        names = lambda bom: sorted((c["name"], c.get("version", "")) for c in flatten(bom["components"]))
        self.assertEqual(names(absolute), names(self.bom))


for _name in SELECTED:
    if _name not in ALL:
        raise SystemExit("unknown example {!r}; known: {}".format(_name, ", ".join(ALL)))
    globals()[_name] = type(_name, (Example,), {"example": _name})
del Example  # the base class has no example of its own

if __name__ == "__main__":
    unittest.main()
