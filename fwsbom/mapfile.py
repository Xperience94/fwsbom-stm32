# Copyright 2026 Chen Embedded Software LLC
# SPDX-License-Identifier: Apache-2.0
# Modified in the STM32 fork: section-level parsing, path-based attribution, toolchain and
# prebuilt-archive reporting, LTO awareness. See CHANGES-STM32.md.
"""Use a GNU ld / arm-none-eabi linker map file to tell which components actually ship.

Source scanning alone over-reports: a vendored library sitting in the tree may never
be compiled or may be dropped by --gc-sections. The map file lists every input section placed
in the final image, with its size, which is what the SBOM should describe.

Two traps this module avoids:
  * GNU ld prints a "LOAD foo.o" line for every object on the command line, used or not, and
    zero-sized entries for objects whose sections were all discarded. Neither proves linkage.
  * Base names such as init.o, version.o or aes.o are not unique. Objects are matched to sources by
    the longest common path suffix, and an ambiguous match is reported as unknown.
"""
import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

SOURCE_EXT = (".c", ".cpp", ".cc", ".cxx", ".s")
_NON_ALLOC = re.compile(r"^\.(debug|zdebug|comment|ARM\.attributes|stab|note|gnu\.lto|line|symtab|strtab)")
_PLACED = re.compile(r"^ (?P<sec>\S+)?\s+(?P<addr>0x[0-9a-fA-F]+)\s+(?P<size>0x[0-9a-fA-F]+)\s+(?P<obj>\S.*)$")
_LONG_NAME = re.compile(r"^ ([.\w$*][^\s]*)$")
_OBJ = re.compile(r"\.(?:o|obj)\)?$", re.I)
_ARCHIVE = re.compile(r"^(?P<ar>.*\.(?:a|lib))\((?P<member>[^()]+)\)$", re.I)
_LTO = re.compile(r"\.ltrans\d*\.(?:ltrans\.)?o|\.lto_priv|ccs?\w{6}\.o$", re.I)
_TOOLCHAIN_LIB = re.compile(
    r"^lib(?:c|g|m|gcc|stdc\+\+|supc\+\+|nosys|rdimon|rdpmon|gloss|gcov)(?:_nano)?\.a$")
_CRT = re.compile(r"^(?:crt\w*|rdimon-crt0|nano-crt0)\.o$")


@dataclass
class Placed:
    """One object (or archive member) that put at least one byte in the image."""
    path: str  # as printed by the linker, with forward slashes
    size: int = 0

    @property
    def archive(self) -> Optional[str]:
        m = _ARCHIVE.match(self.path)
        return m.group("ar") if m else None

    @property
    def source_hint(self) -> str:
        """'lwip/liblwip.a(tcp.c.obj)' -> 'lwip/lwip/tcp.c.obj': the archive often names the library."""
        if not self.archive:
            return self.path
        stem = re.sub(r"^lib|\.(?:a|lib)$", "", os.path.basename(self.archive), flags=re.I)
        return "/".join((os.path.dirname(self.archive), stem, self.member))

    @property
    def member(self) -> str:
        m = _ARCHIVE.match(self.path)
        return m.group("member") if m else self.path


@dataclass
class Linkage:
    sizes: Dict[int, int] = field(default_factory=dict)  # component index -> bytes
    ambiguous: Set[int] = field(default_factory=set)  # component index seen only through ambiguous names
    toolchain: Dict[str, int] = field(default_factory=dict)  # archive path -> bytes
    prebuilt: Dict[str, int] = field(default_factory=dict)  # non-toolchain archives with no known source
    unattributed: Dict[str, int] = field(default_factory=dict)  # object directory -> bytes
    lto: bool = False
    total: int = 0
    sources: Set[str] = field(default_factory=set)  # source files known to have produced placed bytes


def placed_objects(map_path: str) -> List[Placed]:
    """Objects that contributed allocated bytes to the image, from the memory-map part of the file."""
    found: Dict[str, Placed] = {}
    in_map = False
    pending = None  # ld wraps long section names onto their own line
    with open(map_path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if not in_map:
                in_map = line.startswith("Linker script and memory map")
                continue
            if line.startswith(("Cross Reference Table", "OUTPUT(")):
                break
            long_name = _LONG_NAME.match(line)
            if long_name:
                pending = long_name.group(1)
                continue
            m = _PLACED.match(line)
            section = (m.group("sec") or pending) if m else None
            pending = None
            if not m or not section or not _OBJ.search(m.group("obj")) or _NON_ALLOC.match(section):
                continue
            size = int(m.group("size"), 16)
            if not size:
                continue
            path = m.group("obj").strip().replace("\\", "/")
            found.setdefault(path, Placed(path)).size += size
    return list(found.values())


def linked_objects(map_path: str) -> Set[str]:
    """Base names (lower case, no extension) of the objects that contributed bytes to the image."""
    return {_parts(p.member)[-1] for p in placed_objects(map_path)}


def _parts(path: str) -> Tuple[str, ...]:
    """'Lib/Src/Foo.c.obj' -> ('lib', 'src', 'foo')."""
    parts = [p for p in path.replace("\\", "/").lower().split("/") if p not in ("", ".", "..")]
    base = parts[-1]
    for exts in ((".obj", ".o"), SOURCE_EXT):
        for ext in exts:
            if base.endswith(ext):
                base = base[: -len(ext)]
                break
    parts[-1] = base
    return tuple(parts)


def _similarity(obj: Tuple[str, ...], src: Tuple[str, ...]) -> Tuple[int, int]:
    """(common path suffix, shared directory names). The second one settles IDE virtual folders:
    'Middlewares/mbedTLS/md5.o' is Third_Party/mbedTLS/library/md5.c, not LwIP's own md5.c."""
    n = 0
    for x, y in zip(reversed(obj), reversed(src)):
        if x != y:
            break
        n += 1
    return n, len(set(obj[:-1]) & set(src[:-1]))


def _is_toolchain(p: Placed) -> bool:
    name = os.path.basename(p.archive or p.path)
    return bool(_TOOLCHAIN_LIB.match(name)) if p.archive else bool(_CRT.match(name))


def compiled_sources(path: str) -> Set[str]:
    """Absolute, normalised source paths listed in a compile_commands.json."""
    with open(path, "r", encoding="utf-8") as fh:
        return {os.path.realpath(os.path.join(e.get("directory", ""), e["file"])) for e in json.load(fh)}


def _index_sources(root: str, comp_roots: List[str], skip_dirs: Set[str], compiled: Optional[Set[str]]):
    """stem -> [(path parts, owning component index or None)], the deepest component root wins.
    Also returns the archives (.a/.lib) of the tree: file name -> owning component indices (None: no component)."""
    by_depth = sorted(range(len(comp_roots)), key=lambda i: -len(comp_roots[i]))
    index = defaultdict(list)
    has_sources, archives = set(), defaultdict(set)
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        here = os.path.normpath(dirpath)
        owner = next((i for i in by_depth
                      if here == comp_roots[i] or here.startswith(comp_roots[i] + os.sep)), None)
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext in (".a", ".lib"):
                archives[f].add(owner)
                # A prebuilt-only component (STM32CubeWL Sigfox) is "not linked" when the map shows nothing
                # of its archives, not "unknown".
                if owner is not None:
                    has_sources.add(owner)
            if ext in SOURCE_EXT:
                if owner is not None:
                    has_sources.add(owner)
                if compiled is not None and os.path.realpath(os.path.join(dirpath, f)) not in compiled:
                    continue
                full = os.path.join(dirpath, f)
                parts = _parts(os.path.relpath(full, root))
                index[parts[-1]].append((parts, owner, full))
    return index, has_sources, archives


def analyse(root: str, map_path: str, comp_roots: List[str], skip_dirs: Set[str] = frozenset(),
            compiled: Optional[Set[str]] = None, built: Optional[Set[str]] = None):
    """Attribute every placed object to a component. Returns (Linkage, indices of components with sources).

    `compiled` (from compile_commands.json) restricts candidates to files really compiled, which settles
    which of two vendored copies of a library is used. `built` (real paths, from the .d files) only breaks
    ties between same-named candidates."""
    roots = [os.path.normpath(r) for r in comp_roots]
    index, has_sources, archives = _index_sources(root, roots, set(skip_dirs), compiled)
    build_dir = os.path.dirname(os.path.abspath(map_path)).replace("\\", "/") + "/"
    out = Linkage()
    for p in placed_objects(map_path):
        out.total += p.size
        if _is_toolchain(p):
            key = p.archive or p.path
            out.toolchain[key] = out.toolchain.get(key, 0) + p.size
            continue
        if _LTO.search(p.member):
            out.lto = True
            continue
        # A prebuilt archive shipped inside a detected component (ST's USB-PD core: Core/lib/USBPDCORE_*.a)
        # is part of that component.
        owners = archives.get(os.path.basename(p.archive)) if p.archive else None
        if owners and len(owners) == 1 and None not in owners:
            i = next(iter(owners))
            out.sizes[i] = out.sizes.get(i, 0) + p.size
            continue
        obj = _parts(p.source_hint)
        cands = index.get(obj[-1], [])
        scores = [(_similarity(obj, parts), o, full) for parts, o, full in cands]
        best = max((s for s, _, _ in scores), default=None)
        tied = [(o, full) for s, o, full in scores if s == best]
        if built and len(tied) > 1:
            # Same-named files that the path cannot tell apart (an example's main.c and the main.c of the
            # CMSIS-DSP test suite): the compiler's .d files say which one this build compiled.
            compiled_here = [(o, full) for o, full in tied if os.path.realpath(full) in built]
            tied = compiled_here or tied
        owners = {o for o, _ in tied}
        files = [full for _, full in tied]
        if len(files) == 1:
            out.sources.add(files[0])
        if len(owners) == 1 and None not in owners:
            i = owners.pop()
            out.sizes[i] = out.sizes.get(i, 0) + p.size
            continue
        out.ambiguous |= {o for o in owners if o is not None}
        # Prebuilt = shipped as a binary, i.e. it sits in the source tree or comes from outside the build.
        external = p.archive and (os.path.basename(p.archive) in archives or (
            re.match(r"/|[A-Za-z]:/", p.archive) and not p.archive.startswith(build_dir)))
        if external and not cands:
            out.prebuilt[p.archive] = out.prebuilt.get(p.archive, 0) + p.size
        else:
            key = os.path.dirname(p.path) or "."
            out.unattributed[key] = out.unattributed.get(key, 0) + p.size
    return out, has_sources


_INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*([<"])([^>"]+)[>"]', re.M)
# C library / POSIX / compiler headers: <unistd.h> must not be resolved by name to a same-named file in the
# tree (lwIP ships a Windows test stub unistd.h that includes <io.h>, which matched the BSP's io.h).
_SYSTEM_HEADERS = frozenset("""
    assert.h complex.h ctype.h errno.h fenv.h float.h inttypes.h iso646.h limits.h locale.h math.h setjmp.h
    signal.h stdalign.h stdarg.h stdatomic.h stdbool.h stddef.h stdint.h stdio.h stdlib.h stdnoreturn.h
    string.h strings.h tgmath.h threads.h time.h uchar.h wchar.h wctype.h unistd.h fcntl.h io.h malloc.h
    alloca.h pthread.h sched.h semaphore.h dirent.h poll.h termios.h netdb.h getopt.h libgen.h memory.h
    windows.h winsock2.h ws2tcpip.h direct.h process.h conio.h arm_acle.h arm_neon.h arm_cmse.h
    """.split())


def _closest(cur: str, candidates: List[str]) -> List[str]:
    """Among same-named headers, keep the ones nearest to the including file: "main.h" from a project's
    Src/ is its own Inc/main.h, not the main.h of every other example in the package."""
    if len(candidates) < 2:
        return candidates
    def shared(c):
        return len(os.path.commonpath([os.path.dirname(cur), os.path.dirname(c)]))
    best = max(shared(c) for c in candidates)
    return [c for c in candidates if shared(c) == best]


def included_files(root: str, sources: Set[str], skip_dirs: Set[str] = frozenset()) -> Dict[str, str]:
    """Every file reachable through #include from the linked sources -> the linked source that pulls it in.

    An #include is resolved next to the including file first, then by base name anywhere in the tree. The
    base-name fallback over-approximates (it may follow an include the real -I paths would not), which
    errs on the side of listing a component rather than dropping it."""
    by_name = defaultdict(list)
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for f in files:
            if os.path.splitext(f)[1].lower() in (".h", ".hpp", ".inc") + SOURCE_EXT:
                by_name[f.lower()].append(os.path.join(dirpath, f))
    seen = {os.path.normpath(s): os.path.normpath(s) for s in sources}
    todo = list(seen)
    while todo:
        cur = todo.pop()
        try:
            with open(cur, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read(1_000_000)
        except OSError:
            continue
        for bracket, inc in _INCLUDE.findall(text):
            near = os.path.normpath(os.path.join(os.path.dirname(cur), inc))
            if os.path.isfile(near):
                targets = [near]
            elif bracket == "<" and (inc.lower() in _SYSTEM_HEADERS or inc.startswith(("sys/", "machine/", "bits/"))):
                targets = []  # the toolchain's header, not a file of the tree
            else:
                targets = _closest(cur, by_name.get(os.path.basename(inc).lower(), []))
            for t in targets:
                t = os.path.normpath(t)
                if t not in seen:
                    seen[t] = seen[cur]
                    todo.append(t)
    return seen


def depfile_inputs(build_dir: str) -> Dict[str, str]:
    """Every input listed in the .d files under build_dir -> the .d file that lists it."""
    out = {}
    for dirpath, _, files in os.walk(build_dir):
        for f in files:
            if not f.endswith(".d"):
                continue
            dep = os.path.join(dirpath, f)
            with open(dep, "r", encoding="utf-8", errors="replace") as fh:
                tokens = fh.read().replace("\\\n", " ").split()
            primary = False
            for tok in tokens:
                if tok.endswith(":"):
                    primary = True  # next token: the file this object was compiled from, judged by the map
                    continue
                if primary:
                    primary = False
                    continue
                path = os.path.normpath(os.path.join(dirpath, tok) if not os.path.isabs(tok) else tok)
                for base in (path, os.path.normpath(os.path.join(build_dir, tok))):
                    if os.path.isfile(base):
                        out.setdefault(base, dep)
                        break
    return out


def depfile_sources(build_dir: str) -> Set[str]:
    """The source file each object was compiled from (first prerequisite in its .d file), as real paths."""
    out = set()
    for dirpath, _, files in os.walk(build_dir):
        for f in files:
            if not f.endswith(".d"):
                continue
            with open(os.path.join(dirpath, f), "r", encoding="utf-8", errors="replace") as fh:
                tokens = fh.read().replace("\\\n", " ").split()
            for n, tok in enumerate(tokens[:-1]):
                if tok.endswith(":") and not tokens[n + 1].endswith(":"):
                    src = tokens[n + 1]
                    for base in ((src,) if os.path.isabs(src) else
                                 (os.path.join(dirpath, src), os.path.join(build_dir, src))):
                        if os.path.isfile(base):
                            out.add(os.path.realpath(base))
                            break
                    break  # the object's own target only, not the phony header targets of -MP
    return out


def verdict(i: int, link: Linkage, has_sources: Set[int]) -> Optional[bool]:
    """True = bytes found in the image, False = none, None = cannot tell."""
    if link.sizes.get(i):
        return True
    if i not in has_sources or i in link.ambiguous or link.lto:
        return None
    return False
