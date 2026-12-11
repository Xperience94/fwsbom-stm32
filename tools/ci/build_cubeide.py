# SPDX-License-Identifier: Apache-2.0
"""Build an ST example project without the IDE, the way its Release configuration would.

Works with STM32CubeIDE projects (com.st.stm32cube.ide.*), with the older System Workbench / SW4STM32
projects (fr.ac6.*) that some packages (STM32CubeF7) still ship, and with the CMake projects of the
STM32Cube 2 packages (STM32CubeG5: a folder with CMakePresets.json, built with its "release" preset). Reads the sources linked in .project, and
the MCU, FPU, float ABI, include paths, defines and libraries of .cproject. Compiles with
-ffunction-sections -fdata-sections -MMD, links with --gc-sections and writes firmware.elf, firmware.map
and one .d dependency file per object into OUT.

usage: build_cubeide.py PROJECT_DIR OUT [extra gcc flags...]
       (PROJECT_DIR holds .project and .cproject: .../STM32CubeIDE or .../SW4STM32/<board>,
        or CMakePresets.json: .../<board>/cmake)
"""
import fnmatch
import glob
import json
import os
import shutil
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

# STM32 series prefix -> Cortex-M core (first match wins, so longer prefixes come first)
CORES = [("STM32WBA", "cortex-m33"), ("STM32WB", "cortex-m4"), ("STM32WL", "cortex-m4"),
         ("STM32MP1", "cortex-m4"), ("STM32H5", "cortex-m33"), ("STM32H7", "cortex-m7"),
         ("STM32F0", "cortex-m0"), ("STM32F1", "cortex-m3"), ("STM32F2", "cortex-m3"), ("STM32F3", "cortex-m4"),
         ("STM32F4", "cortex-m4"), ("STM32F7", "cortex-m7"), ("STM32G0", "cortex-m0plus"),
         ("STM32G4", "cortex-m4"), ("STM32C0", "cortex-m0plus"), ("STM32L0", "cortex-m0plus"),
         ("STM32L1", "cortex-m3"), ("STM32L4", "cortex-m4"), ("STM32L5", "cortex-m33"), ("STM32U0", "cortex-m0plus"),
         ("STM32U5", "cortex-m33"), ("STM32U3", "cortex-m33"), ("STM32N6", "cortex-m55"), ("STM32WB0", "cortex-m0plus"),
         ("STM32H7R", "cortex-m7"), ("STM32H7S", "cortex-m7"), ("STM32MP13", "cortex-a7"), ("STM32MP2", "cortex-m33")]
CORES.sort(key=lambda c: -len(c[0]))  # most specific prefix first (STM32WB0 before STM32WB, STM32MP13 before STM32MP1)


def _config(ide):
    return next(ET.parse(os.path.join(ide, ".cproject")).getroot().iter("cconfiguration"))


def _options(ide):
    """(superClass, value, [list values]) of every option of the first configuration."""
    return [(o.get("superClass", ""), o.get("value", ""), [v.get("value") for v in o.findall("listOptionValue")])
            for o in _config(ide).iter("option")]


def cpu_flags(ide):
    """-mcpu/-mfpu/-mfloat-abi from the project's MCU, FPU and float ABI options."""
    mcu = fpu = abi = iset = ""
    for sc, value, _ in _options(ide):
        if sc.endswith(("option.target_mcu", "gnu.cross.mcu")):
            mcu = value
        elif sc.endswith(("option.fpu", "gnu.cross.fpu")):
            fpu = value.rsplit(".", 1)[-1] if "value." in value or "cross.fpu." in value else value
        elif sc.endswith(("option.floatabi", "gnu.cross.floatabi")):
            abi = value.rsplit(".", 1)[-1]
        elif sc.endswith("option.instructionset"):
            iset = value.rsplit(".", 1)[-1]
    core = next((c for prefix, c in CORES if mcu.upper().startswith(prefix)), None)
    if core is None:
        raise RuntimeError("unknown MCU {!r} in {}".format(mcu, ide))
    if core.startswith("cortex-a"):  # Cortex-A (STM32MP13 bare metal): ARM or Thumb-2 as the project says
        flags = ["-mcpu=" + core, "-marm" if iset == "arm" else "-mthumb"]
    else:
        flags = ["-mcpu=" + core, "-mthumb"]
    if fpu and fpu not in ("no", "none") and abi in ("hard", "softfp"):
        flags += ["-mfpu=" + fpu, "-mfloat-abi=" + abi]
    elif core.startswith("cortex-a") and abi in ("hard", "softfp"):
        # "FPU: none" with a hard-float ABI: CubeIDE leaves -mfpu out and lets GCC pick the core's FPU
        flags += ["-mfpu=auto", "-mfloat-abi=" + abi]
    else:
        flags += ["-mfloat-abi=soft"]
    return flags


SOURCE = (".c", ".s", ".S")


def _walk(top, prefix):
    """(project-relative name, path) of every source file under top."""
    return [(prefix + "/" + os.path.relpath(os.path.join(d, f), top).replace(os.sep, "/"), os.path.join(d, f))
            for d, _, files in os.walk(top) for f in files if f.endswith(SOURCE)]


def excluded(ide):
    """Project-relative paths/patterns excluded from the build (.cproject <sourceEntries>)."""
    out = []
    for e in _config(ide).iter("entry"):
        if e.get("kind") == "sourcePath" and e.get("excluding"):
            base = (e.get("name") or "").strip("/")
            out += [(base + "/" + x if base else x).strip("/") for x in e.get("excluding").split("|") if x]
    return out


def _locator(ide):
    """Resolves Eclipse location URIs: PARENT-3-PROJECT_LOC/x, ${PARENT-3-PROJECT_LOC}/x, PARENT_LOC, and the
    project's own path variables (<variableList> in .project, e.g. copy_PARENT = ${PARENT-3-PROJECT_LOC}).

    PARENT_LOC is the location of the link's parent resource: for a link named Drivers/HAL/x.c in virtual
    folders, the project location plus Drivers/HAL (STM32CubeMP2 writes PARENT-10-PARENT_LOC/Drivers/...)."""
    root = ET.parse(os.path.join(ide, ".project")).getroot()
    variables = {v.findtext("name"): v.findtext("value") or "" for v in root.iter("variable")}

    def var(name, link_name, depth):
        if name == "PROJECT_LOC":
            return ide
        if name == "PARENT_LOC":
            return os.path.join(ide, *os.path.dirname(link_name or "").split("/"))
        if name in variables and depth < 10:
            return resolve(variables[name], link_name, depth + 1)
        raise KeyError(name)

    def resolve(uri, link_name=None, depth=0):
        uri = uri.replace("$%7B", "${").replace("%7D", "}")
        m = re.match(r"\$?\{?(?:PARENT-(\d+)-)?([A-Za-z_][\w]*)\}?(?:/(.*))?$", uri)
        if not m:
            return uri
        try:
            base = var(m.group(2), link_name, depth)
        except KeyError:
            return uri
        base = os.path.join(base, *[".."] * int(m.group(1) or 0))
        return os.path.normpath(os.path.join(base, m.group(3)) if m.group(3) else base)
    return resolve


def sources(ide):
    out = []
    resolve = _locator(ide)
    for link in ET.parse(os.path.join(ide, ".project")).getroot().iter("link"):
        uri = link.findtext("locationURI") or link.findtext("location") or ""
        name = link.findtext("name")
        path = resolve(uri, name)
        if link.findtext("type") == "2":  # a linked folder: everything in it is built, minus the exclusions
            if os.path.isdir(path):
                out += _walk(path, name)
        else:
            out.append((name, path))
    out += [(n[2:], p) for n, p in _walk(ide, ".")]
    skip = excluded(ide)

    def is_excluded(name):
        return any(name == x or name.startswith(x + "/") or fnmatch.fnmatch(name, x) for x in skip)

    seen, unique = set(), []
    for n, p in out:
        if p.endswith(SOURCE) and p not in seen and not is_excluded(n):
            seen.add(p)
            unique.append((n, p))
    return unique


def _path(ide, p):
    p = p.strip('"').replace("${ProjDirPath}", ide).replace("${workspace_loc:/${ProjName}", ide).rstrip("}")
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(ide, "Debug", p))


def flags(ide, assembler=False):
    """Compiler flags of the C files, or of the assembly files: CubeIDE gives those their own include paths
    and defines (STM32CubeN6: TX_SINGLE_MODE_SECURE=1 only for the ThreadX port .S), added to the C ones."""
    inc, defs, extra = [], [], []
    c_inc = ("c.compiler.option.includepaths", "gnu.c.compiler.option.include.paths")
    c_def = ("c.compiler.option.definedsymbols", "gnu.c.compiler.option.preprocessor.def.symbols")
    asm_inc = ("assembler.option.includepaths", "gnu.both.asm.option.include.paths")
    asm_def = ("assembler.option.definedsymbols", "gnu.both.asm.option.preprocessor.def.symbols")
    for sc, value, vals in _options(ide):
        if sc.endswith("c.compiler.option.mcmse") and value == "true":  # TrustZone secure project
            extra.append("-mcmse")
        if sc.endswith(c_inc) or (assembler and sc.endswith(asm_inc)):
            inc += [v for v in vals if v not in inc]
        elif sc.endswith(c_def) or (assembler and sc.endswith(asm_def)):
            defs += [v for v in vals if v not in defs]
    return extra + ["-I" + _path(ide, i) for i in inc] + ["-D" + d.replace("&quot;", '"') for d in defs]


def linker_script(ide):
    """The project's linker script: the .cproject option, else the only *_FLASH.ld / *.ld next to it."""
    for sc, value, _ in _options(ide):
        if sc.endswith(("c.linker.option.script", "gnu.c.linker.script")) and value:
            v = value.replace("${workspace_loc:/${ProjName}/", "").rstrip("}")
            for cand in (os.path.join(ide, v), os.path.join(ide, "Debug", v), os.path.join(ide, os.path.basename(v))):
                if os.path.isfile(cand):
                    return os.path.normpath(cand)
    scripts = sorted(f for f in os.listdir(ide) if f.lower().endswith(".ld"))
    flash = [f for f in scripts if f.upper().endswith("_FLASH.LD")]
    if flash or len(scripts) == 1:
        return os.path.join(ide, (flash or scripts)[0])
    raise RuntimeError("no linker script found in " + ide)


def libraries(ide):
    """Prebuilt libraries the project links (.a files listed in .cproject), as linker arguments."""
    libs, dirs = [], []
    for sc, _, vals in _options(ide):
        if sc.endswith(("c.linker.option.libraries", "gnu.c.link.option.libs")):
            libs += vals
        elif sc.endswith(("c.linker.option.directories", "gnu.c.link.option.paths")):
            dirs += vals
    return ["-L" + _path(ide, d) for d in dirs] + ["-l" + l.strip('"') for l in libs]


def build_cmake(src, out):
    """STM32Cube 2 example: configure its release preset with the "Unix Makefiles" generator (Ninja, the
    preset's generator, deletes the compiler's .d files once read), build, and copy <project>.elf/.map to
    firmware.elf/.map. The project's own flags already ask for -ffunction-sections, --gc-sections and a map."""
    with open(os.path.join(src, "CMakePresets.json"), encoding="utf-8") as fh:
        presets = [p for p in json.load(fh)["configurePresets"] if not p.get("hidden")]
    preset = next((p for p in presets if p["name"].lower().startswith("release")), presets[0])
    defs = ["-D{}={}".format(k, str(v).replace("${presetName}", preset["name"]))
            for k, v in preset.get("cacheVariables", {}).items()]
    for cmd in (["cmake", "-S", src, "-B", out, "-G", "Unix Makefiles", *defs],
                ["cmake", "--build", out, "--parallel", str(os.cpu_count() or 2)]):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("{} failed:\n{}".format(" ".join(cmd[:3]), (r.stdout + r.stderr)[-4000:]))
    for ext in ("elf", "map"):
        found = [f for f in glob.glob(os.path.join(out, "*." + ext)) if not f.endswith("firmware." + ext)]
        if len(found) != 1:
            raise RuntimeError("expected one .{} in {}, found {}".format(ext, out, found))
        shutil.copyfile(found[0], os.path.join(out, "firmware." + ext))
    return sum(1 for _, _, fs in os.walk(out) for f in fs if f.endswith(".obj"))


def build(ide, out, extra=()):
    """Compile and link the project; returns the number of objects. Raises RuntimeError on a compile error."""
    ide, out = os.path.abspath(ide), os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    if os.path.isfile(os.path.join(ide, "CMakePresets.json")) and not os.path.isfile(os.path.join(ide, ".cproject")):
        return build_cmake(ide, out)
    cpu = cpu_flags(ide)
    base = cpu + ["-Os", "-g", "-ffunction-sections", "-fdata-sections", "-w", "-MMD"] + list(extra)
    c_flags, asm_flags = base + flags(ide), base + flags(ide, assembler=True)

    def cc(item):
        name, path = item
        obj = "./" + re.sub(r"\.(c|s|S)$", ".o", name).replace(" ", "_")
        os.makedirs(os.path.dirname(os.path.join(out, obj)), exist_ok=True)
        # STM32CubeIDE runs .s files through the preprocessor too (some include headers or use #if)
        lang = ["-x", "assembler-with-cpp"] if path.endswith(".s") else []
        opts = asm_flags if path.endswith((".s", ".S")) else c_flags
        r = subprocess.run(["arm-none-eabi-gcc", *opts, *lang, "-c", path, "-o", obj],
                           cwd=out, capture_output=True, text=True)
        return obj, r.returncode, r.stderr

    with ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        results = list(ex.map(cc, sources(ide)))
    failed = [(o, e) for o, rc, e in results if rc]
    if failed:
        raise RuntimeError("\n".join("FAILED {} {}".format(o, e[:800]) for o, e in failed))
    with open(os.path.join(out, "objects.list"), "w") as fh:
        fh.write("\n".join('"%s"' % o for o, _, _ in sorted(results)))
    # Prebuilt libraries can depend on each other (STM32WBA: BLE stack <-> link layer): link them as a group.
    link = ["arm-none-eabi-gcc", *cpu, "-T" + linker_script(ide), "-Wl,--gc-sections",
            "-Wl,-Map=firmware.map", "--specs=nano.specs", "@objects.list",
            "-Wl,--start-group", *libraries(ide), "-lc", "-lm", "-Wl,--end-group", "-o", "firmware.elf"]
    r = subprocess.run(link, cwd=out, capture_output=True, text=True)
    if r.returncode and "undefined reference to `_" in r.stderr:
        # Projects without syscalls.c/sysmem.c rely on CubeIDE's default stubs: use newlib's nosys ones.
        i = link.index("--specs=nano.specs") + 1
        r = subprocess.run(link[:i] + ["--specs=nosys.specs"] + link[i:], cwd=out, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("link failed:\n" + r.stderr[-3000:])
    return len(results)


def main():
    try:
        n = build(sys.argv[1], sys.argv[2], sys.argv[3:])
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("built", n, "objects into", os.path.abspath(sys.argv[2]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
