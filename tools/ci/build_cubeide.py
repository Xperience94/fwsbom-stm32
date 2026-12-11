# SPDX-License-Identifier: Apache-2.0
"""Build an ST STM32CubeIDE example without the IDE, the way its Release configuration would.

Reads the sources linked in .project and the include paths / defines of .cproject, compiles with
-ffunction-sections -fdata-sections -MMD, links with --gc-sections and writes firmware.elf, firmware.map
and one .d dependency file per object into OUT. Cortex-M4F flags: enough for the STM32F4 examples used here.

usage: build_cubeide.py PROJECT/STM32CubeIDE OUT [extra gcc flags...]
"""
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

CPU = "-mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard".split()


def sources(ide):
    out = []
    for link in ET.parse(os.path.join(ide, ".project")).getroot().iter("link"):
        uri = link.findtext("locationURI") or link.findtext("location")
        m = re.match(r"PARENT-(\d+)-PROJECT_LOC/(.*)", uri)
        path = os.path.normpath(os.path.join(ide, *[".."] * int(m.group(1)), m.group(2))) if m else uri
        out.append((link.findtext("name"), path))
    for d, _, files in os.walk(ide):
        out += [(os.path.relpath(os.path.join(d, f), ide), os.path.join(d, f)) for f in files if f.endswith((".c", ".s"))]
    return [(n, p) for n, p in out if p.endswith((".c", ".s", ".S"))]


def flags(ide):
    cfg = next(ET.parse(os.path.join(ide, ".cproject")).getroot().iter("cconfiguration"))
    inc, defs = [], []
    for o in cfg.iter("option"):
        sc, vals = o.get("superClass", ""), [v.get("value") for v in o.findall("listOptionValue")]
        if "c.compiler.option.includepaths" in sc:
            inc += vals
        if "c.compiler.option.definedsymbols" in sc:
            defs += vals
    return (["-I" + os.path.normpath(os.path.join(ide, "Debug", i.strip('"'))) for i in inc] +
            ["-D" + d.replace("&quot;", '"') for d in defs])


def build(ide, out, extra=()):
    """Compile and link the project; returns the number of objects. Raises RuntimeError on a compile error."""
    ide, out = os.path.abspath(ide), os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    common = CPU + ["-Os", "-g", "-ffunction-sections", "-fdata-sections", "-w", "-MMD"] + list(extra) + flags(ide)

    def cc(item):
        name, path = item
        obj = "./" + re.sub(r"\.(c|s|S)$", ".o", name).replace(" ", "_")
        os.makedirs(os.path.dirname(os.path.join(out, obj)), exist_ok=True)
        r = subprocess.run(["arm-none-eabi-gcc", *common, "-c", path, "-o", obj], cwd=out, capture_output=True, text=True)
        return obj, r.returncode, r.stderr

    with ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        results = list(ex.map(cc, sources(ide)))
    failed = [(o, e) for o, rc, e in results if rc]
    if failed:
        raise RuntimeError("\n".join("FAILED {} {}".format(o, e[:800]) for o, e in failed))
    with open(os.path.join(out, "objects.list"), "w") as fh:
        fh.write("\n".join('"%s"' % o for o, _, _ in sorted(results)))
    script = next(f for f in os.listdir(ide) if f.endswith("_FLASH.ld"))
    subprocess.run(["arm-none-eabi-gcc", *CPU, "-T" + os.path.join(ide, script), "-Wl,--gc-sections",
                    "-Wl,-Map=firmware.map", "--specs=nano.specs", "@objects.list",
                    "-Wl,--start-group", "-lc", "-lm", "-Wl,--end-group", "-o", "firmware.elf"],
                   cwd=out, check=True)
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
