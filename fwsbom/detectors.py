# Copyright 2026 Chen Embedded Software LLC
# SPDX-License-Identifier: Apache-2.0
# Modified in the STM32 fork: see CHANGES-STM32.md.
"""Detect vendored third-party components in a C/C++ firmware source tree.

Each detector names a "marker" file that identifies the component and a list of
regexes that pull the version out of that file. Embedded projects rarely use a
package manager, so the version string inside the vendored headers is usually
the only reliable source of truth.
"""
import glob
import json
import os
import re
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

SKIP_DIRS = {".git", ".svn", "build", "Debug", "Release", "node_modules", "__pycache__", ".venv"}


@dataclass
class Component:
    name: str
    version: str
    supplier: str
    root: str
    license: Optional[str] = None
    purl: Optional[str] = None
    cpes: List[str] = field(default_factory=list)  # first is primary
    linked: Optional[bool] = None  # None = unknown (no map file supplied)
    linkable: bool = True  # False for SDK/package-level entries (e.g. STM32Cube package from .ioc)
    evidence: List[str] = field(default_factory=list)
    linked_bytes: Optional[int] = None
    st_modified: Optional[str] = None  # date of the latest ST change listed in st_readme.txt
    header_only: bool = False  # used through #include: the map can never prove or disprove it
    kind: str = "source"  # source | package | prebuilt | toolchain


@dataclass
class Detector:
    name: str
    supplier: str
    marker: str  # file name that identifies the component
    parse: Callable[[str], Optional[str]]  # file text -> version
    root_levels: int = 1  # how many dirs above the marker is the component root
    license: Optional[str] = None
    purl: Optional[str] = None  # format string with {v}
    cpe: Tuple[str, ...] = ()  # format strings with {v} (version) / {vl} (lowercase version)
    path_hint: Optional[str] = None  # substring the marker path must contain
    header_only: bool = False


def _define(text, name):
    m = re.search(r"#\s*define\s+" + re.escape(name) + r"\s+\(?\s*([^\s)/]+)", text)
    return m.group(1).strip('"').rstrip("UuLl") if m else None


def _join_defines(*names, prefix=""):
    def parse(text):
        parts = [_define(text, n) for n in names]
        if any(p is None for p in parts):
            return None
        return prefix + ".".join(str(int(p, 0)) for p in parts)
    return parse


def _string_define(name, strip_prefix=""):
    def parse(text):
        v = _define(text, name)
        if v and strip_prefix and v.startswith(strip_prefix):
            v = v[len(strip_prefix):]
        return v
    return parse


def _freertos(text):
    """FreeRTOS 10.2.1 kept tskKERNEL_VERSION_NUMBER "V10.2.0" in task.h, while every file's banner says
    "FreeRTOS Kernel V10.2.1": the banner is the release, the macro is the fallback (old kernels have none)."""
    banner = re.search(r"FreeRTOS Kernel V(\d+\.\d+\.\d+)", text)
    macro = _string_define("tskKERNEL_VERSION_NUMBER", "V")(text)
    return banner.group(1) if banner else macro


def _regex(pattern):
    def parse(text):
        m = re.search(pattern, text)
        return m.group(1) if m else None
    return parse


def _littlefs(text):
    v = _define(text, "LFS_VERSION")
    if not v:
        return None
    n = int(v, 0)
    return "{}.{}".format(n >> 16, n & 0xFFFF)


def _mcuboot(text):
    parts = [re.search(r"^%s\s*=\s*(\d+)" % k, text, re.M) for k in ("VERSION_MAJOR", "VERSION_MINOR", "PATCHLEVEL")]
    if not all(parts):
        return None
    v = ".".join(m.group(1) for m in parts)
    extra = re.search(r"^EXTRAVERSION[ \t]*=[ \t]*(\S+)", text, re.M)
    return v + ("-" + extra.group(1) if extra else "")


def _cmake_version_file(text):
    # OpenAMP / libmetal VERSION: "VERSION_MAJOR = 1", "VERSION_MINOR = 1", "VERSION_PATCH = 0"
    parts = [re.search(r"^%s\s*=\s*(\d+)" % k, text, re.M) for k in ("VERSION_MAJOR", "VERSION_MINOR", "VERSION_PATCH")]
    return ".".join(m.group(1) for m in parts) if all(parts) else None


# Not \b: Markdown release notes write "__V1.1.0 / 05-May-2026__" (underscores are word characters).
# STM32Cube 2 notes drop the V: "2.0.0 / 13-March-2026".
_RELEASE_ENTRY = re.compile(r"(?<![A-Za-z0-9.])[vV]?(\d+\.\d+\.\d+)\s*/\s*\d{1,2}[-\s]+[A-Za-z]+[-\s]+\d{4}")
# Versions of the tools a release was tested with, never the component's own version.
_TOOL_CONTEXT = re.compile(r"(?:toolchain|EWARM|IAR|Keil|uVision|MDK|compiler|GCC\w*|CubeIDE|CubeMX\w*|version)"
                           r"[\s(),:+-]*$", re.I)


def _dated_release(notes_path):
    """Newest dated entry ("V1.3.0 / 04-June-2025") of an ST Release_Notes.html, or None."""
    if not os.path.isfile(notes_path):
        return None
    m = _RELEASE_ENTRY.search(re.sub(r"<[^>]+>|&nbsp;|&#160;", " ", _read(notes_path)))
    return m.group(1) if m else None


def _st_release_notes(text):
    # ST release notes list the newest version first, as "V2.11.6 / 23-May-2025" or, in newer notes,
    # "v1.2.2 / 21-Jan-2022". Toolchain versions follow ("IAR EWARM V8.32.3"): read a release entry first,
    # and only fall back to the first "V1.2.3" when the notes have no dated entry.
    plain = re.sub(r"<[^>]+>|&nbsp;|&#160;", " ", text)
    m = _RELEASE_ENTRY.search(plain)
    if m:
        return m.group(1)
    for m in re.finditer(r"\bV(\d+\.\d+\.\d+)\b", plain):
        if not _TOOL_CONTEXT.search(plain[max(0, m.start() - 60):m.start()]):
            return m.group(1)
    return None


def _family_version(text, pattern):
    """ST spells its version macros differently per family: capture prefix + MAIN, then read SUB1/SUB2."""
    m = re.search(r"#\s*define\s+(" + pattern + r")_MAIN\s+\(?\s*(?:0x[0-9A-Fa-f]+|\d+)", text)
    if not m:
        return None
    parts = [_define(text, "{}_{}".format(m.group(1), p)) for p in ("MAIN", "SUB1", "SUB2")]
    if any(p is None for p in parts):
        return None
    return ".".join(str(int(p, 0)) for p in parts)


def _family_from_file(fname):
    """stm32h7rsxx_hal.c / stm32h7rsxx.h -> STM32H7RSxx; stm32wb0x_hal.c / stm32wb0x.h -> STM32WB0x."""
    m = re.match(r"stm32([a-z][a-z0-9]*?)(xx|x)(?:_hal)?\.[ch]$", fname, re.I)
    return "STM32{}{}".format(m.group(1).upper(), m.group(2).lower()) if m else None


def _stm32_hal(text):
    # __STM32F4xx_HAL_VERSION (most), STM32L4XX_HAL_VERSION (L4, L5, H7RS), HAL_VERSION (STM32Cube 2: G5 HAL2)
    return _family_version(text, r"_*STM32\w+?_HAL_VERSION") or _family_version(text, r"HAL_VERSION")


def _cmsis_device(text):
    # __STM32F4xx_CMSIS_VERSION, __STM32H7xx_CMSIS_DEVICE_VERSION, __STM32F0_DEVICE_VERSION
    return _family_version(text, r"_*STM32\w+?_(?:CMSIS_)?(?:DEVICE_)?VERSION")


def _libjpeg(text):
    if "turbo" in text.lower():  # libjpeg-turbo reuses JVERSION with the API level, not its own version
        return None
    m = re.search(r"#\s*define\s+JVERSION\s+\"(\w+)", text)
    return m.group(1) if m else None


def _unversioned(_text):
    return ""


def _boost(text):
    # boost/version.hpp: #define BOOST_VERSION 108300 -> 1.83.0
    m = re.search(r"#\s*define\s+BOOST_VERSION\s+(\d+)", text)
    if not m:
        return None
    n = int(m.group(1))
    return "{}.{}.{}".format(n // 100000, n // 100 % 1000, n % 100)


def _blaze(text):
    # blaze/system/Version.h: BLAZE_MAJOR_VERSION 3, BLAZE_MINOR_VERSION 8, BLAZE_PATCH_VERSION 0 -> "3.8", the
    # way Blaze names its releases (tag v3.8). Note: the v3.8.1 and v3.8.2 releases still say 3.9.0 there.
    parts = [re.search(r"#\s*define\s+BLAZE_{}_VERSION\s+(\d+)".format(k), text) for k in ("MAJOR", "MINOR", "PATCH")]
    if not (parts[0] and parts[1]):
        return None
    v = "{}.{}".format(parts[0].group(1), parts[1].group(1))
    return v + "." + parts[2].group(1) if parts[2] and parts[2].group(1) != "0" else v


def _cmsis_core_legacy(text):
    num = r"\(?\s*(0x[0-9A-Fa-f]+|\d+)U?\s*\)?\s"
    main = re.search(r"#\s*define\s+__CM\w*_CMSIS_VERSION_MAIN\s+" + num, text)
    sub = re.search(r"#\s*define\s+__CM\w*_CMSIS_VERSION_SUB\s+" + num, text)
    return "{}.{}".format(int(main.group(1), 0), int(sub.group(1), 0)) if main and sub else None


def _st_unversioned(text):
    """Version-less fallback for an ST library, only when the file is ST's (its copyright line)."""
    return "" if "STMicroelectronics" in text else None


def _dhara(text):
    # Dhara (NAND flash translation layer, often dropped into Drivers/ of STM32 projects) has no version
    return "" if "Dhara - NAND flash management layer" in text else None


# NVD files older Mbed TLS CVEs under arm, newer ones under trustedfirmware.
_MBEDTLS_CPES = ("cpe:2.3:a:arm:mbed_tls:{v}:*:*:*:*:*:*:*",
                 "cpe:2.3:a:trustedfirmware:mbed_tls:{v}:*:*:*:*:*:*:*")

DETECTORS = [
    Detector("FreeRTOS-Kernel", "Amazon / FreeRTOS", "task.h", _freertos,
             root_levels=2, license="MIT",
             purl="pkg:github/FreeRTOS/FreeRTOS-Kernel@V{v}", cpe=("cpe:2.3:o:amazon:freertos:{v}:*:*:*:*:*:*:*",)),
    Detector("Mbed TLS", "Arm / TrustedFirmware.org", "build_info.h",
             _string_define("MBEDTLS_VERSION_STRING"),
             root_levels=3, license="Apache-2.0 OR GPL-2.0-or-later",
             purl="pkg:github/Mbed-TLS/mbedtls@v{v}", cpe=_MBEDTLS_CPES,
             path_hint="mbedtls"),
    Detector("Mbed TLS", "Arm / TrustedFirmware.org", "version.h",  # Mbed TLS 2.x
             _string_define("MBEDTLS_VERSION_STRING"),
             root_levels=3, license="Apache-2.0",
             purl="pkg:github/Mbed-TLS/mbedtls@v{v}", cpe=_MBEDTLS_CPES,
             path_hint="mbedtls"),
    Detector("lwIP", "lwIP project", "init.h",
             _join_defines("LWIP_VERSION_MAJOR", "LWIP_VERSION_MINOR", "LWIP_VERSION_REVISION"),
             root_levels=4, license="BSD-3-Clause",
             purl="pkg:generic/lwip@{v}", cpe=("cpe:2.3:a:lwip_project:lwip:{v}:*:*:*:*:*:*:*",),
             path_hint="lwip"),
    Detector("FatFs", "ChaN", "ff.h", _regex(r"FatFs[^\n]*?\b(R\d+\.\d+[a-z]?)"),
             root_levels=1, license="FatFs (BSD-1-Clause-style)",
             purl="pkg:generic/fatfs@{v}", cpe=("cpe:2.3:a:elm-chan:fatfs:{vl}:*:*:*:*:*:*:*",)),
    Detector("littlefs", "littlefs-project", "lfs.h", _littlefs,
             root_levels=1, license="BSD-3-Clause",
             purl="pkg:github/littlefs-project/littlefs@v{v}"),
    Detector("wolfSSL", "wolfSSL Inc.", "version.h", _string_define("LIBWOLFSSL_VERSION_STRING"),
             root_levels=2, license="GPL-2.0-or-later OR commercial",
             purl="pkg:github/wolfSSL/wolfssl@v{v}-stable", cpe=("cpe:2.3:a:wolfssl:wolfssl:{v}:*:*:*:*:*:*:*",),
             path_hint="wolfssl"),
    Detector("TinyUSB", "hathach / TinyUSB", "tusb_option.h",
             _join_defines("TUSB_VERSION_MAJOR", "TUSB_VERSION_MINOR", "TUSB_VERSION_REVISION"),
             root_levels=2, license="MIT",
             purl="pkg:github/hathach/tinyusb@{v}"),
    Detector("cJSON", "Dave Gamble", "cJSON.h",
             _join_defines("CJSON_VERSION_MAJOR", "CJSON_VERSION_MINOR", "CJSON_VERSION_PATCH"),
             root_levels=1, license="MIT",
             purl="pkg:github/DaveGamble/cJSON@v{v}", cpe=("cpe:2.3:a:cjson_project:cjson:{v}:*:*:*:*:*:*:*",
                                                  "cpe:2.3:a:davegamble:cjson:{v}:*:*:*:*:*:*:*")),
    Detector("nanopb", "Petteri Aimonen", "pb.h", _regex(r"#define\s+NANOPB_VERSION\s+\"?nanopb-([\w.\-]+)\"?"),
             root_levels=1, license="Zlib",
             purl="pkg:github/nanopb/nanopb@{v}", cpe=("cpe:2.3:a:nanopb_project:nanopb:{v}:*:*:*:*:*:*:*",)),
    Detector("CMSIS-Core", "Arm", "cmsis_version.h",
             _join_defines("__CM_CMSIS_VERSION_MAIN", "__CM_CMSIS_VERSION_SUB"),
             root_levels=2, license="Apache-2.0",
             purl="pkg:generic/cmsis-core@{v}", header_only=True),
    # CMSIS-Core 4.x / 5.0 have no cmsis_version.h: core_cm4.h carries __CM4_CMSIS_VERSION_MAIN (0x04U) and
    # _SUB (0x1EU), i.e. 4.30 (older user projects, e.g. STM32CubeF3 1.10). From 5.1 these macros only refer to
    # cmsis_version.h, so this matches only where that file does not exist.
    *[Detector("CMSIS-Core", "Arm", core, _cmsis_core_legacy, root_levels=2, license="Apache-2.0",
               purl="pkg:generic/cmsis-core@{v}", header_only=True)
      for core in ("core_cm0.h", "core_cm0plus.h", "core_cm3.h", "core_cm4.h", "core_cm7.h")],
    # CMSIS-DSP: Inc/arm_math.h ("@version V1.5.3") next to Lib/libarm_cortexM4lf_math.a in STM32CubeMX projects
    # (Middlewares/ST/ARM/DSP), Drivers/CMSIS/DSP in the packages. The prebuilt library was listed on its own,
    # without a version, and arm_math.h was in no component. Only in a DSP folder: CMSIS 4 keeps arm_math.h in
    # Drivers/CMSIS/Include, which would make the whole of CMSIS the DSP component.
    Detector("CMSIS-DSP", "Arm", "arm_math.h", _regex(r"CMSIS[ -]DSP[\s\S]{0,400}?@version\s+V?(\d+\.\d+\.\d+)"),
             root_levels=2, license="Apache-2.0", purl="pkg:generic/arm/cmsis-dsp@{v}", path_hint="/dsp/"),
    Detector("FreeRTOS-Plus-TCP", "Amazon / FreeRTOS", "FreeRTOS_IP.h",
             _string_define("ipFR_TCP_VERSION_NUMBER", "V"),
             root_levels=3, license="MIT",
             purl="pkg:github/FreeRTOS/FreeRTOS-Plus-TCP@V{v}",
             cpe=("cpe:2.3:a:amazon:freertos-plus-tcp:{v}:*:*:*:*:*:*:*",)),
    Detector("coreMQTT", "Amazon / FreeRTOS", "core_mqtt.h",
             _string_define("MQTT_LIBRARY_VERSION", "v"),
             root_levels=3, license="MIT",
             purl="pkg:github/FreeRTOS/coreMQTT@v{v}"),
    Detector("Eclipse ThreadX", "Eclipse Foundation (formerly Azure RTOS)", "tx_api.h",
             _join_defines("THREADX_MAJOR_VERSION", "THREADX_MINOR_VERSION", "THREADX_PATCH_VERSION"),
             root_levels=3, license="MIT",
             purl="pkg:github/eclipse-threadx/threadx@v{v}",
             cpe=("cpe:2.3:a:eclipse:threadx:{v}:*:*:*:*:*:*:*",
                  "cpe:2.3:o:microsoft:azure_rtos_threadx:{v}:*:*:*:*:*:*:*")),
    Detector("Eclipse ThreadX NetX Duo", "Eclipse Foundation (formerly Azure RTOS)", "nx_api.h",
             _join_defines("NETXDUO_MAJOR_VERSION", "NETXDUO_MINOR_VERSION", "NETXDUO_PATCH_VERSION"),
             root_levels=3, license="MIT",
             purl="pkg:github/eclipse-threadx/netxduo@v{v}",
             cpe=("cpe:2.3:a:eclipse:threadx_netx_duo:{v}:*:*:*:*:*:*:*",
                  "cpe:2.3:o:microsoft:azure_rtos_netx_duo:{v}:*:*:*:*:*:*:*")),
    # USBX keeps ux_api.h one level deeper than the other ThreadX modules (common/core/inc).
    Detector("Eclipse ThreadX USBX", "Eclipse Foundation (formerly Azure RTOS)", "ux_api.h",
             _join_defines("USBX_MAJOR_VERSION", "USBX_MINOR_VERSION", "USBX_PATCH_VERSION"),
             root_levels=4, license="MIT",
             purl="pkg:github/eclipse-threadx/usbx@v{v}",
             cpe=("cpe:2.3:a:eclipse:threadx_usbx:{v}:*:*:*:*:*:*:*",
                  "cpe:2.3:o:microsoft:azure_rtos_usbx:{v}:*:*:*:*:*:*:*")),
    Detector("Eclipse ThreadX FileX", "Eclipse Foundation (formerly Azure RTOS)", "fx_api.h",
             _join_defines("FILEX_MAJOR_VERSION", "FILEX_MINOR_VERSION", "FILEX_PATCH_VERSION"),
             root_levels=3, license="MIT",
             purl="pkg:github/eclipse-threadx/filex@v{v}",
             cpe=("cpe:2.3:a:eclipse:threadx_filex:{v}:*:*:*:*:*:*:*",
                  "cpe:2.3:o:microsoft:azure_rtos_filex:{v}:*:*:*:*:*:*:*")),
    # No CPE in the NVD dictionary for LevelX.
    Detector("Eclipse ThreadX LevelX", "Eclipse Foundation (formerly Azure RTOS)", "lx_api.h",
             _join_defines("LEVELX_MAJOR_VERSION", "LEVELX_MINOR_VERSION", "LEVELX_PATCH_VERSION"),
             root_levels=3, license="MIT",
             purl="pkg:github/eclipse-threadx/levelx@v{v}"),
    Detector("MCUboot", "MCUboot project (Linaro)", "VERSION", _mcuboot,
             root_levels=3, license="Apache-2.0",
             purl="pkg:github/mcu-tools/mcuboot@v{v}", path_hint="mcuboot"),
    Detector("STM32 USB Device Library", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 / Apache-2.0 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usb-device@v{v}", path_hint="usb_device"),
    Detector("STM32 USB Device Library", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 / Apache-2.0 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usb-device@v{v}", path_hint="usb-device"),
    Detector("STM32 USB Host Library", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 / Apache-2.0 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usb-host@v{v}", path_hint="usb_host"),
    Detector("STM32 USB Host Library", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 / Apache-2.0 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usb-host@v{v}", path_hint="usb-host"),
    # CubeMX copies only Core/ and Class/ into user projects, without Release_Notes.html: report the library
    # with no version rather than leaving it out. Only ST's own file: other USB stacks have a usbd_core.c too
    # (CherryUSB, in a user project, was reported as the ST library).
    Detector("STM32 USB Device Library", "STMicroelectronics", "usbd_core.c", _st_unversioned,
             root_levels=3, license="SLA0044 / Apache-2.0 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usb-device"),
    Detector("STM32 USB Host Library", "STMicroelectronics", "usbh_core.c", _st_unversioned,
             root_levels=3, license="SLA0044 / Apache-2.0 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usb-host"),
    # Header-only C++ library, often taken from the developer's machine (/usr/include/boost) rather than the
    # project tree: see detect_outside().
    Detector("Boost", "Boost.org", "version.hpp", _boost, root_levels=1, license="BSL-1.0",
             purl="pkg:github/boostorg/boost@boost-{v}", cpe=("cpe:2.3:a:boost:boost:{v}:*:*:*:*:*:*:*",),
             path_hint="/boost/version.hpp", header_only=True),
    # Header-only C++ math library (TNC4's Kalman filter), installed on the developer's machine like Boost.
    # No CPE: NVD has no entry for it, so the component is reported as "not checkable".
    Detector("Blaze", "Klaus Iglberger", "Version.h", _blaze, root_levels=2, license="BSD-3-Clause",
             purl="pkg:bitbucket/blaze-lib/blaze@v{v}", path_hint="/blaze/system/version.h", header_only=True),
    Detector("CherryUSB", "sakumisu / cherry-embedded", "usb_version.h",
             _string_define("CHERRYUSB_VERSION_STR", "v"), root_levels=2, license="Apache-2.0",
             purl="pkg:github/cherry-embedded/CherryUSB@v{v}"),
    # USB Power Delivery: the core ships mostly as prebuilt .a files (USBPDCORE_*.a), next to the per-family
    # device part. Both live under Middlewares/ST/STM32_USBPD_Library and have their own release notes.
    Detector("STM32 USB-PD Core Library", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usbpd-core@v{v}", path_hint="stm32_usbpd_library/core/"),
    Detector("STM32 USB-PD Device Library", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 (see package)",
             purl="pkg:generic/stmicroelectronics/usbpd-device@{v}", path_hint="stm32_usbpd_library/devices/"),
    Detector("STM32 USB-PD Core Library", "STMicroelectronics", "usbpd_core.h", _st_unversioned,
             root_levels=2, license="SLA0044 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-usbpd-core"),
    # Wireless stacks of the STM32WB / WBA (STM32_WPAN: BLE, Thread, Zigbee, 802.15.4) and STM32WB0 (STM32_BLE)
    # series. Large parts ship as prebuilt libraries inside the component folder.
    Detector("STM32 WPAN", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 (see package)",
             purl="pkg:github/STMicroelectronics/stm32-mw-wpan@v{v}", path_hint="/stm32_wpan/release_notes.html"),
    Detector("STM32 WPAN", "STMicroelectronics", "stm32_wpan_common.h", _unversioned,
             root_levels=1, license="SLA0044 (see package)", purl="pkg:github/STMicroelectronics/stm32-mw-wpan"),
    Detector("STM32 BLE", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 (see package)",
             purl="pkg:generic/stmicroelectronics/stm32-ble@{v}", path_hint="/stm32_ble/release_notes.html"),
    Detector("STM32 BLE", "STMicroelectronics", "stm32_ble_common.h", _unversioned,
             root_levels=1, license="SLA0044 (see package)", purl="pkg:generic/stmicroelectronics/stm32-ble"),
    # STM32WL sub-GHz stacks, packaged by ST (LoRaWAN: Semtech LoRa Basics Modem since STM32CubeWL 1.5).
    Detector("STM32 LoRaWAN", "STMicroelectronics / Semtech", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="See package",
             purl="pkg:github/STMicroelectronics/stm32-mw-lorawan-lbm@v{v}",
             path_hint="/third_party/lorawan/release_notes.html"),
    Detector("STM32 SubGHz_Phy", "STMicroelectronics / Semtech", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="See package",
             purl="pkg:github/STMicroelectronics/stm32-mw-subghz-phy@v{v}",
             path_hint="/third_party/subghz_phy/release_notes.html"),
    Detector("Sigfox", "STMicroelectronics / Sigfox", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="See package", purl="pkg:generic/stmicroelectronics/sigfox@{v}",
             path_hint="/third_party/sigfox/release_notes.html"),
    Detector("Dhara", "Daniel Beer", "journal.h", _dhara, root_levels=1, license="ISC",
             purl="pkg:github/dlbeer/dhara"),
    # ST's cryptographic library (X-CUBE-CRYPTOLIB, "cmox"): a prebuilt .a next to its headers
    Detector("STM32 Cryptographic Library", "STMicroelectronics", "Release_Notes.html", _st_release_notes,
             root_levels=1, license="SLA0044 (see package)", purl="pkg:generic/stmicroelectronics/x-cube-cryptolib@{v}",
             path_hint="/stm32_cryptographic/release_notes.html"),
    # Inter-processor communication of the STM32MP1/MP2 coprocessor firmware. The VERSION file numbering
    # (1.1.0) is not the release name NVD uses (2021.10.0): no CPE, rather than a wrong one.
    Detector("OpenAMP", "Linaro / OpenAMP project", "VERSION", _cmake_version_file,
             root_levels=1, license="BSD-3-Clause", purl="pkg:github/OpenAMP/open-amp@{v}",
             path_hint="/open-amp/version"),
    Detector("libmetal", "Linaro / OpenAMP project", "VERSION", _cmake_version_file,
             root_levels=1, license="BSD-3-Clause", purl="pkg:github/OpenAMP/libmetal@{v}",
             path_hint="/libmetal/version"),
    # ST's glue next to them (virtual_driver/virt_uart.c, mw_if/): no version file of its own.
    Detector("STM32 OpenAMP integration", "STMicroelectronics", "virt_uart.c", _unversioned,
             root_levels=2, license="See package", purl="pkg:generic/stmicroelectronics/openamp-integration",
             path_hint="/openamp/virtual_driver/"),
    # No CPE: not checked against the NVD dictionary, so the component is reported as "not checkable".
    Detector("LibJPEG", "Independent JPEG Group", "jversion.h", _libjpeg,
             root_levels=2, license="IJG", purl="pkg:generic/libjpeg@{v}"),
]


def _cube_package_from_ioc(text):
    """STM32CubeMX .ioc: 'ProjectManager.FirmwarePackage=STM32Cube FW_L4 V1.18.1' -> ('STM32Cube FW_L4', '1.18.1')."""
    m = re.search(r"^ProjectManager\.FirmwarePackage=(STM32Cube FW_\w+) V(\d+\.\d+\.\d+)", text, re.M)
    return (m.group(1), m.group(2)) if m else None


def _packs_from_ioc(text):
    """'Mcu.ThirdParty0=STMicroelectronics.X-CUBE-TOUCHGFX.4.17.0' -> [(vendor, pack, version)]."""
    return re.findall(r"^Mcu\.ThirdParty\d+=([\w-]+)\.([\w-]+)\.(\d+(?:\.\d+)+)\s*$", text, re.M)


# HAL version lives in Src/stm32f4xx_hal.c, or in Inc/stm32n6xx_hal.h for recent families.
_HAL = Detector("HAL Driver", "STMicroelectronics", "", _stm32_hal, root_levels=2, license="BSD-3-Clause",
                purl="pkg:github/STMicroelectronics/{repo}-hal-driver@v{v}")
_CMSIS_DEVICE = Detector("CMSIS Device", "STMicroelectronics", "", _cmsis_device, root_levels=2,
                         license="Apache-2.0", purl="pkg:github/STMicroelectronics/cmsis-device-{fam}@v{v}",
                         header_only=True)
_HAL_FILE = re.compile(r"^stm32[a-z][a-z0-9]*x_hal\.[ch]$", re.I)  # stm32f4xx_hal.c, stm32wb0x_hal.c
_DEVICE_FILE = re.compile(r"^stm32[a-z][a-z0-9]*x\.h$", re.I)  # stm32f4xx.h, stm32wb0x.h


# part_drivers/: STM32Cube 2 (G5) name of the BSP component drivers (LEDs, flash memories, USB-PD protection)
_ST_MODULE = re.compile(r"(?:^|/)(drivers/bsp/components|drivers/bsp|utilities|part_drivers)/([^/]+)/([^/]+)$")
# STM32Cube 2 packs: every component is a CMSIS pack, STMicroelectronics.<name>.pdsc at its root
_PDSC_NAME = re.compile(r"<name>\s*([^<\s]+)\s*</name>")
_PDSC_RELEASE = re.compile(r"<release\b[^>]*\bversion=\"([^\"]+)\"")
_ST_UTILITY_NESTED = re.compile(r"(?:^|/)utilities/[^/]+/[^/]+/release_notes\.html$")
_PACKAGE_XML = re.compile(r'<PackDescription\s+Release="FW\.(\w+)\.(\d+\.\d+\.\d+)"')
# Patch releases keep Release="FW.H7.1.13.0" and add Patch="FW.H7.1.13.1": the patch is the installed version.
_PACKAGE_PATCH = re.compile(r'<PackDescription\b[^>]*\bPatch="FW\.\w+\.(\d+\.\d+\.\d+)"')


def _st_module(path, fname):
    """ST board support (BSP) and Utilities: one component per directory, versioned by its Release_Notes.html.

    CubeMX projects sometimes copy a board BSP without its release notes: the board header still carries
    __<BOARD>_BSP_VERSION_MAIN/SUB1/SUB2. Returns (kind label, directory name, version) or None."""
    low = path.replace("\\", "/").lower()
    m = _ST_MODULE.search(low)
    if not m:
        # One level deeper in Utilities: STM32CubeWB/WL ship Utilities/lpm/tiny_lpm/Release_Notes.html
        if not _ST_UTILITY_NESTED.search(low):
            return None
        where, name = "utilities", os.path.basename(os.path.dirname(path))
    else:
        where, name = m.group(1), os.path.basename(os.path.dirname(path))
    if where == "drivers/bsp" and name.lower() == "components":
        return None
    label = {"utilities": "Utilities", "part_drivers": "Part driver"}.get(where, "BSP")
    if fname == "Release_Notes.html":
        version = _st_release_notes(_read(path))
    elif where == "drivers/bsp" and fname.lower().endswith(".h"):
        version = _family_version(_read(path), r"_*\w+?_BSP_VERSION")
    elif where == "drivers/bsp/components" and fname.lower().endswith(".c"):
        # CubeMX copies the component driver a project uses (LWIP: Drivers/BSP/Components/lan8742) without its
        # release notes: listed without a version when the file is ST's, rather than left out.
        version = _st_unversioned(_read(path, 4_000))
    elif where == "utilities" and m and fname.lower().endswith(".c") and "/generated/" not in low:
        # (generated/: STM32CubeMX2 writes the project's own glue for a utility there, not the utility)
        # A utility with code but no release notes (STM32CubeMP2 Utilities/CoproSync, ResourcesManager):
        # listed without a version rather than left out; dropped when its release notes give one.
        version = ""
    else:
        return None
    return (label, name, version) if version is not None else None


def _has_sources(directory):
    for _, _, files in os.walk(directory):
        if any(os.path.splitext(f)[1].lower() in (".c", ".s", ".cpp") for f in files):
            return True
    return False


def _st_modified(root):
    """Date of the newest entry of ST's st_readme.txt: ST patches middleware without changing its version."""
    for rel in ("st_readme.txt", "src/st_readme.txt", "Source/st_readme.txt"):
        m = re.search(r"^###\s*(?:V[\d.]+\s*/\s*)?(\d{1,2}-\w+-\d{4})\s*#*", _read(os.path.join(root, rel)), re.M)
        if m:
            return m.group(1)
    return None


def _iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            yield dirpath, f


def _read(path, limit=200_000):
    """Text of a source or release-notes file. Some ST release notes are UTF-16 (STM32CubeWL LoRaWAN and
    SubGHz_Phy): honour a byte-order mark instead of reading them as UTF-8 garbage."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(limit * 2)
    except OSError:
        return ""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", errors="replace")
    else:
        text = raw.decode("utf-8-sig", errors="replace")
    return text[:limit].replace("\r\n", "\n").replace("\r", "\n")


# The compiler's own headers: newlib and GCC's include folders of an arm-none-eabi toolchain
_TOOLCHAIN_DIR = re.compile(r"[/\\](arm-none-eabi|gcc)[/\\]", re.I)


def detect_outside(root: str, files) -> List[Tuple[Component, str]]:
    """Components a build read from outside the project tree: files are the compiler's .d inputs. Above each
    file outside root (and not in the toolchain), look for the marker of a detector that names its path
    (boost/version.hpp), then detect in that folder. Returns (component, one of its files the build read)."""
    real_root = os.path.realpath(root)
    outside = {}  # real path -> path as given
    for f in files:
        real = os.path.realpath(f)
        if real != real_root and not real.startswith(real_root + os.sep) and not _TOOLCHAIN_DIR.search(real):
            outside[real] = f
    hinted = [d for d in DETECTORS if d.path_hint]
    tops, seen = set(), set()
    for real in outside:
        d = os.path.dirname(real)
        for _ in range(6):
            if d in seen or os.path.dirname(d) == d:
                break
            seen.add(d)
            for det in hinted:
                # d as the library's folder: its marker root_levels - 1 folders down (blaze/system/Version.h)
                for marker in glob.glob(os.path.join(glob.escape(d), *["*"] * (det.root_levels - 1), det.marker)):
                    if os.path.isfile(marker) and det.path_hint in marker.replace("\\", "/").lower():
                        tops.add(d)
            d = os.path.dirname(d)
    out = []
    for top in sorted(tops):
        for c in detect(top):
            croot = os.path.realpath(c.root)
            read = next((outside[r] for r in sorted(outside) if r == croot or r.startswith(croot + os.sep)), None)
            if read is None or not (croot == top or croot.startswith(top + os.sep)):
                continue
            c.evidence = [os.path.join(top, e).replace("\\", "/") for e in c.evidence]
            out.append((c, read))
    return out


def _up(path, levels):
    for _ in range(levels):
        path = os.path.dirname(path)
    return path


def detect(root: str) -> List[Component]:
    by_marker = {}
    for d in DETECTORS:
        by_marker.setdefault(d.marker, []).append(d)

    found = {}
    packs = []  # STM32Cube 2 pack descriptions: used only where no more specific detector found the component
    for dirpath, fname in _iter_files(root):
        path = os.path.join(dirpath, fname)
        if fname.startswith("STMicroelectronics.") and fname.endswith(".pdsc"):
            pack = _st_pack(root, dirpath, path)
            if pack:
                packs.append(pack)
            continue
        if fname == "sbom_cdx.json":
            pkg = _cube2_package(root, dirpath, path)
            if pkg:
                found.setdefault((pkg.name, pkg.version, pkg.root), pkg)
            continue
        candidates = list(by_marker.get(fname, []))
        if _HAL_FILE.match(fname):
            candidates.append(_HAL)
        elif _DEVICE_FILE.match(fname):
            candidates.append(_CMSIS_DEVICE)
        module = _st_module(path, fname)
        if module:
            label, name, version = module
            comp_root = os.path.normpath(dirpath)
            found.setdefault(("{} {}".format(label, name), version, comp_root), Component(
                name="{} {}".format(label, name), version=version, supplier="STMicroelectronics", root=comp_root,
                license="See LICENSE.md", header_only=not _has_sources(comp_root),
                purl="pkg:generic/stmicroelectronics/{}-{}".format(label.lower(), name.lower())
                     + ("@" + version if version else ""),
                evidence=[os.path.relpath(path, root).replace("\\", "/")]))
            continue
        if fname == "package.xml":
            text = _read(path, 20_000)
            m = _PACKAGE_XML.search(text)
            if m:
                patch = _PACKAGE_PATCH.search(text)
                ver = patch.group(1) if patch else m.group(2)
                found.setdefault(("STM32Cube FW_" + m.group(1), ver, os.path.normpath(dirpath)), Component(
                    name="STM32Cube FW_" + m.group(1), version=ver, supplier="STMicroelectronics",
                    root=os.path.normpath(dirpath), license="See package", linkable=False, kind="package",
                    purl="pkg:github/STMicroelectronics/STM32Cube{}@v{}".format(m.group(1), ver),
                    evidence=[os.path.relpath(path, root).replace("\\", "/")]))
            continue
        if fname.lower().endswith(".ioc"):
            ioc = _read(path, 2_000_000)
            pkg = _cube_package_from_ioc(ioc)
            for vendor, pack, ver in _packs_from_ioc(ioc):
                found.setdefault((pack, ver, os.path.normpath(dirpath)), Component(
                    name=pack, version=ver, supplier=vendor, root=os.path.normpath(dirpath), license="See package",
                    purl="pkg:generic/{}/{}@{}".format(vendor.lower(), pack.lower(), ver), linkable=False,
                    kind="package", evidence=[os.path.relpath(path, root).replace("\\", "/")]))
            if pkg:
                family = pkg[0].split("_", 1)[1]  # e.g. "L4"
                key = (pkg[0], pkg[1], os.path.normpath(dirpath))
                found.setdefault(key, Component(
                    name=pkg[0], version=pkg[1], supplier="STMicroelectronics", root=os.path.normpath(dirpath),
                    license="See package", purl="pkg:github/STMicroelectronics/STM32Cube{}@v{}".format(family, pkg[1]),
                    linkable=False, kind="package",
                    evidence=[os.path.relpath(os.path.join(dirpath, fname), root).replace("\\", "/")]))
            continue
        if not candidates:
            continue
        text = None
        for d in candidates:
            if d.path_hint and d.path_hint not in path.replace("\\", "/").lower():
                continue
            if text is None:
                text = _read(path)
            version = d.parse(text)
            if version is None:
                continue
            name, fam, repo = d.name, "", ""
            if d in (_HAL, _CMSIS_DEVICE):
                family = _family_from_file(fname)  # STM32F4xx, STM32WB0x
                name = "{} {}".format(family, d.name)
                fam, repo = family[5:].lower().rstrip("x"), family.lower()
            comp_root = os.path.normpath(_up(path, d.root_levels))
            evidence = [os.path.relpath(path, root).replace("\\", "/")]
            if d in (_HAL, _CMSIS_DEVICE):
                # ST sometimes forgets to bump the version macro (STM32U0 HAL 1.3.0 still says 1.0.0 in
                # stm32u0xx_hal.c): the release notes of the driver are the published version.
                notes = os.path.join(comp_root, "Release_Notes.html")
                published = _dated_release(notes)
                if published and published != version:
                    version = published
                    evidence.append(os.path.relpath(notes, root).replace("\\", "/"))
            key = (name, version, comp_root)
            if key in found:
                continue
            found[key] = Component(
                name=name, version=version, supplier=d.supplier, root=comp_root,
                license=d.license,
                purl=d.purl.format(v=version, fam=fam, repo=repo),
                st_modified=_st_modified(comp_root), header_only=d.header_only,
                cpes=[c.format(v=version, vl=version.lower()) for c in d.cpe],
                evidence=evidence,
            )
            break
    # A component nested inside another copy of itself (e.g. packaging mirrors) is one component.
    comps = sorted(found.values(), key=lambda c: len(c.root))
    kept = []
    for c in comps:
        if not any(k.name == c.name and k.version == c.version
                   and os.path.commonpath([k.root, c.root]) == k.root for k in kept):
            kept.append(c)
    # A version-less entry is only a fallback: drop it when the same component was also found with its version.
    kept = [c for c in kept if c.version or not any(
        k.version and k.name == c.name and k.root == c.root for k in kept)]
    # A pack description is the fallback for ST components no other detector knows (part drivers, USB-PD,
    # crypto libraries). Where a detector found the component itself (FreeRTOS 11.3.1 in the freertos pack
    # 2.2.0, the HAL in stm32g5xx_drivers), the upstream version is the one that matters.
    for p in packs:
        same = [c for c in kept if c.kind != "package" and c.root == p.root]
        if same:
            if not any(c.version for c in same):
                for c in same:  # found without a version (STM32Cube 2 utilities/syscalls): the pack has it
                    c.version = p.version
                    c.purl = (c.purl or "").split("@")[0] + "@" + p.version
                    c.evidence += p.evidence
            continue
        inside = [c for c in kept if c.kind != "package" and c.root.startswith(p.root + os.sep)]
        if any(c.version for c in inside):
            continue
        # Only version-less fallbacks inside (STM32Cube 2 middleware/usbpd/core matched the USB-PD core marker):
        # the pack covers the whole folder, interfaces included, and knows the version.
        kept = [c for c in kept if c not in inside]
        kept.append(p)
    return sorted(kept, key=lambda c: (c.name.lower(), c.version))


def _st_pack(root, dirpath, path):
    """Component from an STM32Cube 2 pack description (STMicroelectronics.<name>.pdsc)."""
    text = _read(path, 200_000)
    name, release = _PDSC_NAME.search(text), _PDSC_RELEASE.search(text)
    if not (name and release):
        return None
    pack, version = name.group(1), release.group(1)
    parent = os.path.basename(os.path.dirname(os.path.normpath(dirpath))).lower()
    label = {"part_drivers": "Part driver", "utilities": "Utilities"}.get(parent, "STM32")
    shown = re.sub(r"_part_drivers$", "", pack) if parent == "part_drivers" else pack
    comp_root = os.path.normpath(dirpath)
    return Component(
        name="{} {}".format(label, shown), version=version, supplier="STMicroelectronics", root=comp_root,
        license="See LICENSE.md", header_only=not _has_sources(comp_root),
        purl="pkg:generic/stmicroelectronics/{}@{}".format(pack.lower(), version),
        evidence=[os.path.relpath(path, root).replace("\\", "/")])


def _cube2_package(root, dirpath, path):
    """STM32Cube 2 packages (G5) have no package.xml: their own sbom_cdx.json names the package."""
    try:
        with open(path, encoding="utf-8") as fh:
            meta = json.load(fh).get("metadata", {}).get("component", {})
    except (OSError, ValueError):
        return None
    m = re.match(r"STM32Cube SW Package (\w+)$", meta.get("name", ""))
    if not (m and meta.get("version")):
        return None
    family, version = m.group(1), meta["version"]
    return Component(
        name="STM32Cube FW_" + family, version=version, supplier="STMicroelectronics",
        root=os.path.normpath(dirpath), license="See package", linkable=False, kind="package",
        purl="pkg:github/STMicroelectronics/STM32Cube{}@v{}".format(family, version),
        evidence=[os.path.relpath(path, root).replace("\\", "/")])
