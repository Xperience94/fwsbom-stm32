# SPDX-License-Identifier: Apache-2.0
"""Build an ST example project without the IDE, the way its Release configuration would.

Works with STM32CubeIDE projects (com.st.stm32cube.ide.*) and with the older System Workbench / SW4STM32
projects (fr.ac6.*) that some packages (STM32CubeF7) still ship. Reads the sources linked in .project, and
the MCU, FPU, float ABI, include paths, defines and libraries of .cproject. Compiles with
-ffunction-sections -fdata-sections -MMD, links with --gc-sections and writes firmware.elf, firmware.map
and one .d dependency file per object into OUT.

usage: build_cubeide.py PROJECT_DIR OUT [extra gcc flags...]
       (PROJECT_DIR holds .project and .cproject: .../STM32CubeIDE or .../SW4STM32/<board>)
"""
import os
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
         ("STM32U5", "cortex-m33"), ("STM32N6", "cortex-m55")]


def _config(ide):
    return next(ET.parse(os.path.join(ide, ".cproject")).getroot().iter("cconfiguration"))


def _options(ide):
    """(superClass, value, [list values]) of every option of the first configuration."""
    return [(o.get("superClass", ""), o.get("value", ""), [v.get("value") for v in o.findall("listOptionValue")])
            for o in _config(ide).iter("option")]


def cpu_flags(ide):
    """-mcpu/-mfpu/-mfloat-abi from the project's MCU, FPU and float ABI options."""
    mcu = fpu = abi = ""
    for sc, value, _ in _options(ide):
        if sc.endswith(("option.target_mcu", "gnu.cross.mcu")):
            mcu = value
        elif sc.endswith(("option.fpu", "gnu.cross.fpu")):
            fpu = value.rsplit(".", 1)[-1] if "value." in value or "cross.fpu." in value else value
        elif sc.endswith(("option.floatabi", "gnu.cross.floatabi")):
            abi = value.rsplit(".", 1)[-1]
    core = next((c for prefix, c in CORES if mcu.upper().startswith(prefix)), None)
    if core is None:
        raise RuntimeError("unknown MCU {!r} in {}".format(mcu, ide))
    flags = ["-mcpu=" + core, "-mthumb"]
    if fpu and fpu not in ("no", "none") and abi in ("hard", "softfp"):
        flags += ["-mfpu=" + fpu, "-mfloat-abi=" + abi]
    else:
        flags += ["-mfloat-abi=soft"]
    return flags


def sources(ide):
    out = []
    for link in ET.parse(os.path.join(ide, ".project")).getroot().iter("link"):
        uri = link.findtext("locationURI") or link.findtext("location") or ""
        # PARENT-3-PROJECT_LOC/x, or the variable form ${PARENT-3-PROJECT_LOC}/x (URL-encoded in .project)
        uri = uri.replace("$%7B", "${").replace("%7D", "}")
        m = re.match(r"\$?\{?PARENT-(\d+)-PROJECT_LOC\}?/(.*)", uri)
        path = os.path.normpath(os.path.join(ide, *[".."] * int(m.group(1)), m.group(2))) if m else uri
        out.append((link.findtext("name"), path))
    for d, _, files in os.walk(ide):
        out += [(os.path.relpath(os.path.join(d, f), ide), os.path.join(d, f))
                for f in files if f.endswith((".c", ".s", ".S"))]
    seen, unique = set(), []
    for n, p in out:
        if p.endswith((".c", ".s", ".S")) and p not in seen:
            seen.add(p)
            unique.append((n, p))
    return unique


def _path(ide, p):
    p = p.strip('"').replace("${ProjDirPath}", ide).replace("${workspace_loc:/${ProjName}", ide).rstrip("}")
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(ide, "Debug", p))


def flags(ide):
    inc, defs = [], []
    for sc, _, vals in _options(ide):
        if sc.endswith(("c.compiler.option.includepaths", "gnu.c.compiler.option.include.paths")):
            inc += vals
        elif sc.endswith(("c.compiler.option.definedsymbols", "gnu.c.compiler.option.preprocessor.def.symbols")):
            defs += vals
    return ["-I" + _path(ide, i) for i in inc] + ["-D" + d.replace("&quot;", '"') for d in defs]


def libraries(ide):
    """Prebuilt libraries the project links (.a files listed in .cproject), as linker arguments."""
    libs, dirs = [], []
    for sc, _, vals in _options(ide):
        if sc.endswith(("c.linker.option.libraries", "gnu.c.link.option.libs")):
            libs += vals
        elif sc.endswith(("c.linker.option.directories", "gnu.c.link.option.paths")):
            dirs += vals
    return ["-L" + _path(ide, d) for d in dirs] + ["-l" + l.strip('"') for l in libs]


def build(ide, out, extra=()):
    """Compile and link the project; returns the number of objects. Raises RuntimeError on a compile error."""
    ide, out = os.path.abspath(ide), os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    cpu = cpu_flags(ide)
    common = cpu + ["-Os", "-g", "-ffunction-sections", "-fdata-sections", "-w", "-MMD"] + list(extra) + flags(ide)

    def cc(item):
        name, path = item
        obj = "./" + re.sub(r"\.(c|s|S)$", ".o", name).replace(" ", "_")
        os.makedirs(os.path.dirname(os.path.join(out, obj)), exist_ok=True)
        r = subprocess.run(["arm-none-eabi-gcc", *common, "-c", path, "-o", obj],
                           cwd=out, capture_output=True, text=True)
        return obj, r.returncode, r.stderr

    with ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        results = list(ex.map(cc, sources(ide)))
    failed = [(o, e) for o, rc, e in results if rc]
    if failed:
        raise RuntimeError("\n".join("FAILED {} {}".format(o, e[:800]) for o, e in failed))
    with open(os.path.join(out, "objects.list"), "w") as fh:
        fh.write("\n".join('"%s"' % o for o, _, _ in sorted(results)))
    scripts = sorted(f for f in os.listdir(ide) if f.upper().endswith("_FLASH.LD"))
    if not scripts:
        raise RuntimeError("no *_FLASH.ld linker script in " + ide)
    link = ["arm-none-eabi-gcc", *cpu, "-T" + os.path.join(ide, scripts[0]), "-Wl,--gc-sections",
            "-Wl,-Map=firmware.map", "--specs=nano.specs", "@objects.list", *libraries(ide),
            "-Wl,--start-group", "-lc", "-lm", "-Wl,--end-group", "-o", "firmware.elf"]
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
