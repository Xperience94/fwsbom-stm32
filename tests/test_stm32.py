# SPDX-License-Identifier: Apache-2.0
"""STM32 fork: each test reproduces a case seen on real STM32 sources or a real arm-none-eabi map file."""
import json
import os
import tempfile
import unittest

from fwsbom import cli, cyclonedx, detectors, mapfile

HEAD = "Discarded input sections\n\nMemory Configuration\n\nLinker script and memory map\n\n"


class Tree(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def put(self, rel, text=""):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def run_map(self, body, **kw):
        comps, link = cli._apply_map(self.root, self.put("fw.map", HEAD + body), detectors.detect(self.root), **kw)
        return {c.name: c for c in comps}, link


class LinkageTest(Tree):
    def fatfs(self):
        self.put("Middlewares/Third_Party/FatFs/src/ff.h", "/  FatFs - Generic FAT module  R0.12c  /\n")
        self.put("Middlewares/Third_Party/FatFs/src/ff.c")

    def test_load_lines_and_empty_sections_do_not_prove_linkage(self):
        self.fatfs()
        got, _ = self.run_map("LOAD ./Middlewares/Third_Party/FatFs/src/ff.o\n"
                              " .text          0x00000000        0x0 ./Middlewares/Third_Party/FatFs/src/ff.o\n"
                              " .debug_info    0x00000000     0x1234 ./Middlewares/Third_Party/FatFs/src/ff.o\n")
        self.assertIs(got["FatFs"].linked, False)

    def test_wrapped_section_names_are_counted(self):
        self.fatfs()
        got, _ = self.run_map(" .text.f_a_rather_long_function_name\n"
                              "                0x08001000       0x40 ./Middlewares/Third_Party/FatFs/src/ff.o\n")
        self.assertEqual(got["FatFs"].linked_bytes, 0x40)

    def test_same_base_name_in_two_libraries(self):
        # LwIP ships its own md5.c; CubeIDE virtual folders do not mirror the real path.
        self.put("Middlewares/Third_Party/LwIP/src/include/lwip/init.h",
                 "#define LWIP_VERSION_MAJOR 2\n#define LWIP_VERSION_MINOR 1\n#define LWIP_VERSION_REVISION 2\n")
        self.put("Middlewares/Third_Party/LwIP/src/netif/ppp/polarssl/md5.c")
        self.put("Middlewares/Third_Party/mbedTLS/include/mbedtls/version.h",
                 '#define MBEDTLS_VERSION_STRING "2.16.2"\n')
        self.put("Middlewares/Third_Party/mbedTLS/library/md5.c")
        got, _ = self.run_map(" .text.md5      0x08001000       0x40 ./Middlewares/mbedTLS/md5.o\n")
        self.assertIs(got["Mbed TLS"].linked, True)
        self.assertIs(got["lwIP"].linked, False)
        got, _ = self.run_map(" .text.md5      0x08001000       0x40 build/md5.o\n")  # flat build: cannot tell
        self.assertIsNone(got["Mbed TLS"].linked)
        self.assertIsNone(got["lwIP"].linked)

    def test_compile_commands_settles_two_copies(self):
        for d in ("a", "b"):
            self.put(d + "/mbedtls/include/mbedtls/version.h", '#define MBEDTLS_VERSION_STRING "3.6.%s"\n' % (d == "a"))
            self.put(d + "/mbedtls/library/aes.c")
        cc = self.put("compile_commands.json", json.dumps([
            {"directory": self.root, "file": "b/mbedtls/library/aes.c", "command": "cc"}]))
        comps, _ = cli._apply_map(self.root, self.put("fw.map", HEAD + " .text 0x08001000 0x40 build/aes.o\n"),
                                  detectors.detect(self.root), cc)
        self.assertEqual({os.path.relpath(c.root, self.root)[0]: c.linked for c in comps}, {"a": False, "b": True})

    def test_c_file_included_by_another_source(self):
        # ST's LCD drivers #include "../../../Utilities/Fonts/font24.c": the font has no object of its own.
        self.put("Utilities/Fonts/Release_Notes.html", "V1.0.3 / 07-April-2023")
        self.put("Utilities/Fonts/font24.c", "const char Font24_Table[] = {0};\n")
        self.put("Drivers/BSP/EVAL/Release_Notes.html", "V3.0.4 / 02-April-2025")
        self.put("Drivers/BSP/EVAL/eval_lcd.c", '#include "../../../Utilities/Fonts/font24.c"\n')
        self.put("Drivers/BSP/Components/unused_lcd/Release_Notes.html", "V1.0.0")
        self.put("Drivers/BSP/Components/unused_lcd/unused_lcd.h")
        got, _ = self.run_map(" .rodata.Font24 0x08001000 0x400 ./Drivers/BSP/EVAL/eval_lcd.o\n")
        self.assertIs(got["BSP EVAL"].linked, True)
        self.assertIs(got["Utilities Fonts"].linked, True)
        self.assertIn("included-by:Drivers/BSP/EVAL/eval_lcd.c", got["Utilities Fonts"].evidence)
        self.assertIs(got["BSP unused_lcd"].linked, False)  # header-only, never included

    def test_header_only_component_reached_transitively(self):
        self.put("Drivers/CMSIS/Include/cmsis_version.h",
                 "#define __CM_CMSIS_VERSION_MAIN (5U)\n#define __CM_CMSIS_VERSION_SUB (6U)\n")
        self.put("Drivers/CMSIS/Include/core_cm4.h", '#include "cmsis_version.h"\n')
        self.put("Core/Inc/main.h", "#include <core_cm4.h>\n")
        self.put("Core/Src/main.c", '#include "main.h"\n')
        got, _ = self.run_map(" .text.main 0x08001000 0x40 ./Core/Src/main.o\n")
        self.assertIs(got["CMSIS-Core"].linked, True)

    def test_relative_root_with_absolute_depfile_paths(self):
        # "fwsbom cubef4 --map build/firmware.map": gcc writes absolute paths in the .d files, the root is
        # relative. Header-only components used to drop out of the SBOM in exactly this (CI) invocation.
        self.put("cubef4/Drivers/CMSIS/Include/cmsis_version.h",
                 "#define __CM_CMSIS_VERSION_MAIN (5U)\n#define __CM_CMSIS_VERSION_SUB (6U)\n")
        core = self.put("cubef4/Drivers/CMSIS/Include/core_cm4.h", '#include "cmsis_version.h"\n')
        main_c = self.put("cubef4/Core/Src/main.c", "#include <core_cm4.h>\n")
        self.put("build/main.d", "main.o: {} {}\n".format(main_c, core))
        self.put("build/firmware.map", HEAD + " .text.main 0x08001000 0x40 {}\n".format(
            os.path.join(self.root, "build", "main.o")))
        cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        for deps in ("auto", None):
            comps, _ = cli._apply_map("cubef4", os.path.join("build", "firmware.map"),
                                      detectors.detect("cubef4"), depfiles=deps)
            self.assertIs({c.name: c for c in comps}["CMSIS-Core"].linked, True, deps)

    def test_system_header_is_not_resolved_to_a_tree_file(self):
        # STM32CubeH7RS / WBA: lwIP's Windows test stub unistd.h includes <io.h>, which the #include estimate
        # matched to Drivers/BSP/Components/Common/io.h: BSP Common was reported for nothing.
        self.put("Drivers/BSP/Components/Common/Release_Notes.html", "V7.3.0 / 07-March-2025")
        self.put("Drivers/BSP/Components/Common/io.h")
        self.put("Middlewares/LwIP/contrib/ports/win32/check/unistd.h", "#include <io.h>\n")
        self.put("Core/Src/main.c", "#include <unistd.h>\n#include <stdio.h>\n")
        got, _ = self.run_map(" .text.main 0x08001000 0x40 ./Core/Src/main.o\n", depfiles=None)
        self.assertIs(got["BSP Common"].linked, False)

    def test_header_only_library_outside_the_project(self):
        # User project TNC4 uses Boost from the developer's /usr/include: only the .d files show it was read.
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        boost = os.path.join(outside.name, "include", "boost")
        os.makedirs(os.path.join(boost, "intrusive"))
        with open(os.path.join(boost, "version.hpp"), "w") as fh:
            fh.write("#define BOOST_VERSION 108300\n")
        list_hpp = os.path.join(boost, "intrusive", "list.hpp")
        open(list_hpp, "w").close()
        # and Blaze, whose version file sits one folder down (blaze/system/Version.h)
        blaze = os.path.join(outside.name, "include", "blaze")
        os.makedirs(os.path.join(blaze, "system"))
        os.makedirs(os.path.join(blaze, "math"))
        with open(os.path.join(blaze, "system", "Version.h"), "w") as fh:
            fh.write("#define BLAZE_MAJOR_VERSION 3\n#define BLAZE_MINOR_VERSION 8\n#define BLAZE_PATCH_VERSION 0\n")
        matrix_h = os.path.join(blaze, "math", "Matrix.h")
        open(matrix_h, "w").close()
        main_c = self.put("Core/Src/main.cpp", "#include <boost/intrusive/list.hpp>\n#include <blaze/math/Matrix.h>\n")
        self.put("build/main.d", "main.o: {} {} {}\n".format(main_c, list_hpp, matrix_h))
        map_path = self.put("build/fw.map", HEAD + " .text.main 0x08001000 0x40 {}\n".format(
            os.path.join(self.root, "build", "main.o")))
        comps, _ = cli._apply_map(self.root, map_path, detectors.detect(self.root))
        got = {c.name: c for c in comps}
        self.assertEqual((got["Boost"].version, got["Boost"].linked), ("1.83.0", True))
        self.assertIn("cpe:2.3:a:boost:boost:1.83.0:*:*:*:*:*:*:*", got["Boost"].cpes)
        # (real paths: Windows runners give the temporary folder as a short name, C:\Users\RUNNER~1\...)
        self.assertEqual((got["Blaze"].version, got["Blaze"].linked, os.path.realpath(got["Blaze"].root)),
                         ("3.8", True, os.path.realpath(blaze)))
        # without the .d files, fwsbom cannot see outside the tree
        comps, _ = cli._apply_map(self.root, map_path, detectors.detect(self.root), depfiles=None)
        self.assertFalse({"Boost", "Blaze"} & {c.name for c in comps})

    def test_same_named_header_resolves_to_the_nearest_one(self):
        self.put("Drivers/BSP/Components/ampire480272/Release_Notes.html", "V1.0.4")
        self.put("Drivers/BSP/Components/ampire480272/ampire480272.h")
        self.put("Projects/Other/Inc/main.h", '#include "ampire480272.h"\n')
        self.put("Projects/Hid/Inc/main.h", "/* nothing */\n")
        self.put("Projects/Hid/Src/main.c", '#include "main.h"\n')
        got, _ = self.run_map(" .text.main 0x08001000 0x40 ./Projects/Hid/Src/main.o\n")
        self.assertIs(got["BSP ampire480272"].linked, False)

    def test_lto_is_unknown_not_absent(self):
        self.fatfs()
        got, link = self.run_map(" .text          0x08001000     0x9000 /tmp/ccAb12Cd.ltrans0.ltrans.o\n")
        self.assertTrue(link.lto)
        self.assertIsNone(got["FatFs"].linked)

    def test_toolchain_and_prebuilt_archives(self):
        self.put("Middlewares/ST/touchgfx/lib/libtouchgfx.a")
        got, _ = self.run_map(" .text 0x08001000 0x10 /opt/arm-none-eabi/lib/thumb/libc_nano.a(lib_a-memcpy.o)\n"
                              " .text 0x08001010 0x20 /opt/lib/gcc/arm-none-eabi/13.3.1/thumb/libgcc.a(_udivdi3.o)\n"
                              " .text 0x08001030 0x30 ../Middlewares/ST/touchgfx/lib/libtouchgfx.a(HAL.o)\n")
        self.assertEqual((got["newlib"].version, got["newlib"].linked_bytes), ("", 0x10))
        self.assertEqual(got["libgcc"].version, "13.3.1")
        self.assertEqual((got["libtouchgfx.a"].kind, got["libtouchgfx.a"].linked_bytes), ("prebuilt", 0x30))

    def test_cmsis_dsp_prebuilt_library(self):
        # STM32CubeMX copies CMSIS-DSP as Inc/arm_math.h + Lib/libarm_cortexM4lf_math.a (TNC4): the library was
        # listed alone, without a version, and arm_math.h belonged to no component.
        self.put("Middlewares/ST/ARM/DSP/Inc/arm_math.h",
                 " * @brief    Public header file for CMSIS DSP LibraryU\n * @version  V1.5.3\n")
        self.put("Middlewares/ST/ARM/DSP/Lib/libarm_cortexM4lf_math.a")
        got, _ = self.run_map(" .text 0x08001000 0x40 ../Middlewares/ST/ARM/DSP/Lib/libarm_cortexM4lf_math.a"
                              "(arm_fir_f32.o)\n")
        self.assertEqual((got["CMSIS-DSP"].version, got["CMSIS-DSP"].linked), ("1.5.3", True))
        self.assertNotIn("libarm_cortexM4lf_math.a", got)

    def test_same_named_file_in_a_component_test_suite(self):
        # The CMSIS-DSP folder of ST packages has a test suite with its own main.c: the example's main.o tied
        # with it, and CMSIS-DSP (unused) came out "?", kept by --linked-only (12 ST examples in the CI).
        # The .d files say which main.c was compiled. CMSIS 4's Drivers/CMSIS/Include/arm_math.h is not DSP.
        dsp = "Drivers/CMSIS/DSP/"
        self.put(dsp + "Include/arm_math.h", " * @brief Public header file for CMSIS DSP Library\n * @version V1.5.3\n")
        self.put(dsp + "Source/BasicMathFunctions/arm_abs_f32.c")
        self.put(dsp + "DSP_Lib_TestSuite/Common/src/main.c")
        main_c = self.put("Projects/Board/Examples/FatFs/Src/main.c")
        self.put("build/Example/User/main.d", "Example/User/main.o: {}\n".format(main_c))
        body = " .text.main 0x08001000 0x40 ./Example/User/main.o\n"
        got, _ = self.run_map(body)
        self.assertIs(got["CMSIS-DSP"].linked, False)
        got, _ = self.run_map(body, depfiles=None)  # without .d files the tie stays: cannot tell
        self.assertIsNone(got["CMSIS-DSP"].linked)

    def test_cmsis4_arm_math_is_not_a_dsp_component(self):
        self.put("Drivers/CMSIS/Include/arm_math.h", " * CMSIS DSP Library\n * @version V1.4.5\n")
        self.put("Drivers/CMSIS/Include/core_cm3.h",
                 "#define __CM3_CMSIS_VERSION_MAIN (0x04U)\n#define __CM3_CMSIS_VERSION_SUB (0x1EU)\n")
        self.assertNotIn("CMSIS-DSP", {c.name for c in detectors.detect(self.root)})

    def test_cxx_runtime(self):
        # A C++ user project (SmartPendant, demonstration/) links libstdc++_nano.a: it was missing from the SBOM. Its path
        # has no version; it is the GCC of libgcc.
        got, _ = self.run_map(
            " .text 0x08001000 0x20 /opt/arm/lib/gcc/arm-none-eabi/13.3.1/thumb/v7e-m+fp/hard/libgcc.a(_udivdi3.o)\n"
            " .text 0x08001020 0x1f /opt/arm/arm-none-eabi/lib/thumb/v7e-m+fp/hard/libstdc++_nano.a(new_op.o)\n")
        self.assertEqual((got["libstdc++"].version, got["libstdc++"].kind, got["libstdc++"].linked_bytes),
                         ("13.3.1", "toolchain", 0x1f))

    def test_usbpd_core_prebuilt_archive_belongs_to_the_library(self):
        # STM32CubeU5 USBX examples link USBPDCORE_NOPD_CM33_wc32.a: it was reported as an anonymous
        # prebuilt file and the USB-PD library itself was missing from the SBOM.
        lib = "Middlewares/ST/STM32_USBPD_Library/"
        self.put(lib + "Core/Release_Notes.html", "<h2>V5.2.0 / 21-February-2025</h2>")
        self.put(lib + "Core/inc/usbpd_core.h")
        self.put(lib + "Core/lib/USBPDCORE_NOPD_CM33_wc32.a")
        self.put(lib + "Devices/STM32U5XX/Release_Notes.html", "<h2>V3.3.0 / 07-March-2025</h2>")
        self.put(lib + "Devices/STM32U5XX/src/usbpd_hw.c")
        got, _ = self.run_map(" .text 0x08001000 0x2e2c ./{}Core/lib/USBPDCORE_NOPD_CM33_wc32.a(usbpd_core.o)\n"
                              .format(lib))
        self.assertEqual((got["STM32 USB-PD Core Library"].version, got["STM32 USB-PD Core Library"].linked),
                         ("5.2.0", True))
        self.assertEqual(got["STM32 USB-PD Core Library"].linked_bytes, 0x2e2c)
        self.assertEqual(got["STM32 USB-PD Device Library"].version, "3.3.0")
        self.assertNotIn("USBPDCORE_NOPD_CM33_wc32.a", got)

    def test_component_without_code_is_not_linked(self):
        # STM32CubeWL 1.6.0: Middlewares/Third_Party/Sigfox holds only README and release notes.
        self.put("Middlewares/Third_Party/Sigfox/Release_Notes.html", "V1.10.0 / 20-May-2026")
        self.put("Middlewares/Third_Party/Sigfox/README.md")
        got, _ = self.run_map(" .text.main 0x08001000 0x40 ./Core/Src/main.o\n")
        self.assertIs(got["Sigfox"].linked, False)

    def test_unused_prebuilt_only_component_is_not_linked(self):
        # STM32CubeWL Sigfox ships as headers + .a only: unused, it was reported "?" and kept by --linked-only.
        self.put("Middlewares/Third_Party/Sigfox/Release_Notes.html", "V1.10.0 / 20-May-2026")
        self.put("Middlewares/Third_Party/Sigfox/SigfoxLib/sigfox_api.h")
        self.put("Middlewares/Third_Party/Sigfox/SigfoxLib/sigfox_cm4.a")
        got, _ = self.run_map(" .text.main 0x08001000 0x40 ./Core/Src/main.o\n")
        self.assertIs(got["Sigfox"].linked, False)


class DetectTest(Tree):
    def test_bsp_utilities_and_package(self):
        self.put("Drivers/BSP/STM324x9I_EVAL/stm324x9i_eval.h",
                 "#define __STM324x9I_EVAL_BSP_VERSION_MAIN (0x03)\n#define __STM324x9I_EVAL_BSP_VERSION_SUB1 (0x00)\n"
                 "#define __STM324x9I_EVAL_BSP_VERSION_SUB2 (0x04)\n")
        self.put("Drivers/BSP/Components/stmpe811/Release_Notes.html", "<h2>V2.0.3 / 21-June-2023</h2>")
        self.put("Utilities/Log/Release_Notes.html", "V1.0.4 / 07-April-2023")
        self.put("package.xml", '<Package><PackDescription Release="FW.F4.1.29.0"></PackDescription></Package>')
        self.assertEqual(self.versions(), {"BSP STM324x9I_EVAL": "3.0.4", "BSP stmpe811": "2.0.3",
                                           "Utilities Log": "1.0.4", "STM32Cube FW_F4": "1.29.0"})

    def test_bsp_component_copied_without_release_notes(self):
        # STM32CubeMX copies the Ethernet PHY driver a LWIP project uses (MESC: lan8742) without its release
        # notes: it was missing from the SBOM. Listed without a version; someone else's driver is not ST's.
        self.put("Drivers/BSP/Components/lan8742/lan8742.c", "  * Copyright (c) 2017 STMicroelectronics.\n")
        self.put("Drivers/BSP/Components/lan8742/lan8742.h")
        self.put("Drivers/BSP/Components/w25q/w25q.c", "/* Copyright (c) 2020 Someone Else */\n")
        self.put("Drivers/BSP/Components/stmpe811/Release_Notes.html", "<h2>V2.0.3 / 21-June-2023</h2>")
        self.put("Drivers/BSP/Components/stmpe811/stmpe811.c", "  * Copyright (c) 2023 STMicroelectronics.\n")
        self.assertEqual(self.versions(), {"BSP lan8742": "", "BSP stmpe811": "2.0.3"})

    def test_package_patch_release(self):
        # STM32CubeH7 v1.13.1, CubeL4 v1.18.2, CubeG0 v1.6.3: the patch number is only in Patch="...".
        self.put("package.xml", '<Package><PackDescription Release="FW.H7.1.13.0"  Patch="FW.H7.1.13.1">'
                                '</PackDescription></Package>')
        comp = {c.name: c for c in detectors.detect(self.root)}["STM32Cube FW_H7"]
        self.assertEqual(comp.version, "1.13.1")
        self.assertEqual(comp.purl, "pkg:github/STMicroelectronics/STM32CubeH7@v1.13.1")

    def test_release_notes_lowercase_entries_and_toolchain_versions(self):
        # Newer ST notes (tcpp0203, USB-PD device): "v1.2.2 / 21-Jan-2022", then "IAR EWARM toolchain V8.32.3".
        # The first upper-case V used to win and the SBOM said tcpp0203 8.32.3.
        self.put("Drivers/BSP/Components/tcpp0203/Release_Notes.html",
                 "<h2>Update History</h2><label>v1.2.2 / 21-Jan-2022</label><div>Development Toolchains: "
                 "IAR Embedded Workbench for ARM (EWARM) toolchain V8.32.3, MDK-ARM V5.27.1</div>"
                 "<label>v1.2.1 / 18-June-2021</label>")
        self.put("Utilities/Log/Release_Notes.html", "<b>V1.0.4</b>&nbsp;/&nbsp;07-April-2023")
        self.assertEqual(self.versions(), {"BSP tcpp0203": "1.2.2", "Utilities Log": "1.0.4"})

    def test_dhara(self):
        # A user project (STM32F746 QSPI FatFs USB-MSC) ships Dhara in Drivers/Dhara: 3.5 kB of third-party code
        # that was missing from the SBOM. Dhara has no version number.
        self.put("Drivers/Dhara/journal.h", "/* Dhara - NAND flash management layer\n * Copyright (C) 2013 Daniel Beer\n */\n")
        self.put("Drivers/Dhara/journal.c")
        comp = {c.name: c for c in detectors.detect(self.root)}["Dhara"]
        self.assertEqual((comp.version, comp.purl, comp.license), ("", "pkg:github/dlbeer/dhara", "ISC"))

    def test_freertos_banner_wins_over_a_stale_macro(self):
        # STM32CubeF7 / L0: FreeRTOS 10.2.1 still defines tskKERNEL_VERSION_NUMBER "V10.2.0" (ST's own SBOM
        # says 10.2.1, and so does the banner of every kernel file).
        self.put("Middlewares/Third_Party/FreeRTOS/Source/include/task.h",
                 "/*\n * FreeRTOS Kernel V10.2.1\n */\n#define tskKERNEL_VERSION_NUMBER \"V10.2.0\"\n")
        self.assertEqual(self.versions(), {"FreeRTOS-Kernel": "10.2.1"})

    def test_stm32cube2_release_notes(self):
        # STM32CubeG5: entries have no V ("2.1.1 / 13-March-2026"); the only V-versions are tools (IAR V9.60.3).
        self.put("part_drivers/w25q128j/Release_Notes.html",
                 "<p>IAR Embedded Workbench for ARM (EWARM) toolchain V9.60.3 + ST-LINK. MDK-ARM Keil uVision "
                 "V5.42.</p><label>2.1.1 / 13-March-2026</label><label>2.0.0 / 13-March-2026</label>")
        self.put("part_drivers/w25q128j/w25q128j.c")
        self.put("utilities/basic_stdio/Release_Notes.html",
                 "IAR Embedded Workbench for ARM (EWARM) toolchain V9.60.3 STM32CubeMX2 version V1.1.1")
        self.assertEqual(self.versions(), {"Part driver w25q128j": "2.1.1"})

    def test_stm32cube2_layout(self):
        # STM32CubeG5 2.0.0: no Drivers/ or Middlewares/, every component is a CMSIS pack (.pdsc), HAL2 macros
        # have no STM32 prefix, and the package version is in ST's own sbom_cdx.json.
        def pdsc(folder, name, version):
            self.put("{}/STMicroelectronics.{}.pdsc".format(folder, name),
                     '<package><vendor>STMicroelectronics</vendor><name>{}</name><releases>'
                     '<release version="{}" date="2026-09-21"/><release version="1.0.0"/></releases></package>'
                     .format(name, version))
        self.put("sbom_cdx.json", json.dumps({"metadata": {"component": {
            "name": "STM32Cube SW Package G5", "version": "2.0.0"}}}))
        pdsc("stm32g5xx_drivers", "stm32g5xx_hal_drivers", "2.0.0")
        self.put("stm32g5xx_drivers/hal/stm32g5xx_hal.h", "".join(
            "#define HAL_VERSION_{} ({}UL)\n".format(p, n) for p, n in (("MAIN", 2), ("SUB1", 0), ("SUB2", 0))))
        pdsc("middleware/freertos", "freertos", "2.2.0")
        self.put("middleware/freertos/include/task.h", '#define tskKERNEL_VERSION_NUMBER "V11.3.1"\n')
        pdsc("middleware/usbpd", "usbpd", "2.0.0")
        self.put("middleware/usbpd/core/src/usbpd_core.c")
        self.put("middleware/usbpd/core/inc/usbpd_core.h")  # matched the version-less USB-PD core fallback
        pdsc("part_drivers/w25q128j", "w25q128j_part_drivers", "2.1.1")
        self.put("part_drivers/w25q128j/w25q128j.c")
        self.put("part_drivers/led/Release_Notes.html", "v2.2.0 / 21-Sep-2026")
        self.put("part_drivers/led/led.c")
        self.assertEqual(self.versions(), {
            "STM32Cube FW_G5": "2.0.0", "STM32G5xx HAL Driver": "2.0.0", "FreeRTOS-Kernel": "11.3.1",
            "STM32 usbpd": "2.0.0", "Part driver w25q128j": "2.1.1", "Part driver led": "2.2.0"})

    def test_single_x_family_names(self):
        # STM32WB0: stm32wb0x_hal.h / stm32wb0x.h (one x). The HAL (7.6 kB of BLE_Beacon) was not detected.
        self.put("Drivers/STM32WB0x_HAL_Driver/Inc/stm32wb0x_hal.h", "".join(
            "#define __STM32WB0x_HAL_VERSION_{} (0x{:02X}U)\n".format(p, n)
            for p, n in (("MAIN", 1), ("SUB1", 5), ("SUB2", 0), ("RC", 0))))
        self.put("Drivers/CMSIS/Device/ST/STM32WB0x/Include/stm32wb0x.h", "".join(
            "#define __STM32WB0x_CMSIS_VERSION_{} (0x{:02X}U)\n".format(p, n)
            for p, n in (("MAIN", 1), ("SUB1", 4), ("SUB2", 0))))
        comps = {c.name: c for c in detectors.detect(self.root)}
        self.assertEqual(comps["STM32WB0x HAL Driver"].version, "1.5.0")
        self.assertEqual(comps["STM32WB0x HAL Driver"].purl,
                         "pkg:github/STMicroelectronics/stm32wb0x-hal-driver@v1.5.0")
        self.assertEqual(comps["STM32WB0x CMSIS Device"].version, "1.4.0")

    def test_stale_hal_version_macro(self):
        # STM32CubeU0 1.3.0: stm32u0xx_hal.c still defines 1.0.0, the driver's release notes say V1.3.0.
        hal = "Drivers/STM32U0xx_HAL_Driver/"
        self.put(hal + "Src/stm32u0xx_hal.c", "".join("#define __STM32U0xx_HAL_VERSION_{} (0x{:02X}UL)\n".format(p, n)
                                                      for p, n in (("MAIN", 1), ("SUB1", 0), ("SUB2", 0), ("RC", 0))))
        self.put(hal + "Release_Notes.html", "<b>V1.3.0 / 04-June-2025</b> ... V1.2.0 / 30-October-2024")
        comp = {c.name: c for c in detectors.detect(self.root)}["STM32U0xx HAL Driver"]
        self.assertEqual(comp.version, "1.3.0")
        self.assertEqual(comp.evidence, [hal + "Src/stm32u0xx_hal.c", hal + "Release_Notes.html"])

    def test_openamp_and_libmetal(self):
        # STM32CubeMP1 OpenAMP_FreeRTOS_echo: 4.3 kB of OpenAMP / libmetal belonged to no component.
        for lib in ("open-amp", "libmetal"):
            self.put("Middlewares/Third_Party/OpenAMP/{}/VERSION".format(lib),
                     "VERSION_MAJOR = 1\nVERSION_MINOR = 1\nVERSION_PATCH = 0\n")
        self.assertEqual(self.versions(), {"OpenAMP": "1.1.0", "libmetal": "1.1.0"})

    def test_utf16_release_notes(self):
        # STM32CubeWL 1.6.0: LoRaWAN and SubGHz_Phy release notes are UTF-16 with a BOM; they read as garbage
        # in UTF-8 and both stacks (85 kB of the LoRaWAN_End_Node_LBM image) were missing from the SBOM.
        path = self.put("Middlewares/Third_Party/LoRaWAN/Release_Notes.html")
        with open(path, "wb") as fh:
            fh.write("<label>V1.1.0 /\r\n05-May-2026</label>".encode("utf-16"))
        self.assertEqual(self.versions(), {"STM32 LoRaWAN": "1.1.0"})

    def test_stm32wl_subghz_stacks(self):
        # STM32CubeWL LoRaWAN_End_Node_LBM: 78 kB of LoRaWAN / SubGHz_Phy code belonged to no component.
        self.put("Middlewares/Third_Party/LoRaWAN/Release_Notes.html", "<b>V1.1.0 / 05-May-2026</b>")
        self.put("Middlewares/Third_Party/LoRaWAN/smtc_modem_core/lorawan_api/lorawan_api.c")
        self.put("Middlewares/Third_Party/SubGHz_Phy/Release_Notes.html", "<b>V1.5.0 / 05-May-2026</b>")
        self.assertEqual(self.versions(), {"STM32 LoRaWAN": "1.1.0", "STM32 SubGHz_Phy": "1.5.0"})

    def test_utility_without_release_notes(self):
        # STM32CubeMP2: Utilities/ResourcesManager has code (1 kB in the image) but no release notes.
        self.put("Utilities/ResourcesManager/res_mgr.c")
        self.put("Utilities/ResourcesManager/res_mgr.h")
        self.put("Utilities/Log/lcd_log.c")
        self.put("Utilities/Log/Release_Notes.html", "V1.0.4 / 07-April-2023")
        comps = {c.name: c for c in detectors.detect(self.root)}
        self.assertEqual({n: c.version for n, c in comps.items()},
                         {"Utilities ResourcesManager": "", "Utilities Log": "1.0.4"})
        self.assertEqual(comps["Utilities ResourcesManager"].purl,
                         "pkg:generic/stmicroelectronics/utilities-resourcesmanager")

    def test_nested_utility(self):
        # STM32CubeWB: Utilities/lpm/tiny_lpm (136 bytes in BLE_HeartRate) was not covered by any component.
        self.put("Utilities/lpm/tiny_lpm/Release_Notes.html", "<b>V1.4.1 / 21-Jun-2024</b>")
        self.put("Utilities/lpm/tiny_lpm/stm32_lpm.c")
        self.put("Utilities/sequencer/Release_Notes.html", "V1.6.1 / 05-Feb-2024")
        self.assertEqual(self.versions(), {"Utilities tiny_lpm": "1.4.1", "Utilities sequencer": "1.6.1"})

    def test_wireless_stacks(self):
        # STM32WB/WBA: Middlewares/ST/STM32_WPAN (BLE stack partly prebuilt); STM32WB0: Middlewares/ST/STM32_BLE.
        self.put("Middlewares/ST/STM32_WPAN/Release_Notes.html", "<b>V1.25.0 / 23-Oct-2026</b> IAR V9.20.1")
        self.put("Middlewares/ST/STM32_WPAN/stm32_wpan_common.h")
        self.put("Middlewares/ST/STM32_WPAN/ble/core/Release_Notes.html", "V9.9.9 / 01-Jan-2020")
        self.put("Middlewares/ST/STM32_BLE/Release_Notes.html", "v2.1.0 / 14-May-2026")
        self.put("Middlewares/ST/STM32_BLE/stm32_ble_common.h")
        self.assertEqual(self.versions(), {"STM32 WPAN": "1.25.0", "STM32 BLE": "2.1.0"})

    def test_threadx_usbx_filex_levelx(self):
        # STM32CubeU5 Middlewares/ST: USBX was missing from the SBOM of the Ux_Device_* examples.
        for mod, path in (("USBX", "usbx/common/core/inc/ux_api.h"), ("FILEX", "filex/common/inc/fx_api.h"),
                          ("LEVELX", "levelx/common/inc/lx_api.h")):
            self.put("Middlewares/ST/" + path, "".join("#define {}_{}_VERSION {}\n".format(mod, p, n)
                                                       for p, n in (("MAJOR", 6), ("MINOR", 4), ("PATCH", 0))))
        comps = {c.name: c for c in detectors.detect(self.root)}
        self.assertEqual({n: c.version for n, c in comps.items()},
                         {"Eclipse ThreadX USBX": "6.4.0", "Eclipse ThreadX FileX": "6.4.0",
                          "Eclipse ThreadX LevelX": "6.4.0"})
        self.assertEqual(comps["Eclipse ThreadX USBX"].root, os.path.join(self.root, "Middlewares", "ST", "usbx"))
        self.assertIn("cpe:2.3:a:eclipse:threadx_usbx:6.4.0:*:*:*:*:*:*:*", comps["Eclipse ThreadX USBX"].cpes)

    def versions(self):
        return {c.name: c.version for c in detectors.detect(self.root)}

    def test_hal_macro_spellings(self):
        def hal(prefix, a, b, c):
            return "".join("#define %s_HAL_VERSION_%s   (0x%02XUL)\n" % (prefix, n, v)
                           for n, v in (("MAIN", a), ("SUB1", b), ("SUB2", c)))
        self.put("f4/Src/stm32f4xx_hal.c", hal("__STM32F4xx", 1, 8, 6))
        self.put("l4/Src/stm32l4xx_hal.c", hal("STM32L4XX", 1, 13, 6))
        self.put("rs/Inc/stm32h7rsxx_hal.h", hal("STM32H7RSXX", 1, 2, 1))
        self.put("n6/Inc/stm32n6xx_hal.h", hal("__STM32N6xx", 1, 4, 0))
        self.assertEqual(self.versions(), {"STM32F4xx HAL Driver": "1.8.6", "STM32L4xx HAL Driver": "1.13.6",
                                           "STM32H7RSxx HAL Driver": "1.2.1", "STM32N6xx HAL Driver": "1.4.0"})

    def test_legacy_cmsis_core_and_st_cryptolib(self):
        # User projects: CMSIS-Core 4.30 (STM32CubeF3 1.10, no cmsis_version.h; 162 bytes of its inline
        # functions were unattributed) and ST's cryptographic library in Lib/STM32_Cryptographic.
        self.put("Drivers/CMSIS/Include/core_cm4.h",
                 "#define __CM4_CMSIS_VERSION_MAIN  (0x04U)\n#define __CM4_CMSIS_VERSION_SUB   (0x1EU)\n")
        self.put("Lib/STM32_Cryptographic/Release_Notes.html", "<b>v4.0.3 / 21-Jan-2025</b>")
        self.put("Lib/STM32_Cryptographic/lib/libSTM32Cryptographic_CM4.a")
        self.assertEqual(self.versions(), {"CMSIS-Core": "4.30", "STM32 Cryptographic Library": "4.0.3"})
        # CMSIS 5.1+: core_cm4.h only refers to cmsis_version.h, which gives the version
        self.put("Drivers/CMSIS/Include/core_cm4.h", "#define __CM4_CMSIS_VERSION_MAIN  (__CM_CMSIS_VERSION_MAIN)\n"
                                                    "#define __CM4_CMSIS_VERSION_SUB   (__CM_CMSIS_VERSION_SUB)\n")
        self.put("Drivers/CMSIS/Include/cmsis_version.h",
                 "#define __CM_CMSIS_VERSION_MAIN  ( 5U)\n#define __CM_CMSIS_VERSION_SUB   ( 6U)\n")
        self.assertEqual(self.versions()["CMSIS-Core"], "5.6")

    def test_cherryusb_is_not_the_st_usb_library(self):
        # A user project (PocketTrustee) ships CherryUSB 1.5.2, which has a usbd_core.c too: it was reported as
        # "STM32 USB Device Library" and CherryUSB itself was missing.
        self.put("Lib/CherryUSB-1.5.2/core/usbd_core.c", "/*\n * Copyright (c) 2022, sakumisu\n */\n")
        self.put("Lib/CherryUSB-1.5.2/common/usb_version.h",
                 '#define CHERRYUSB_VERSION     0x010502\n#define CHERRYUSB_VERSION_STR "v1.5.2"\n')
        comp = {c.name: c for c in detectors.detect(self.root)}
        self.assertEqual({n: c.version for n, c in comp.items()}, {"CherryUSB": "1.5.2"})
        self.assertEqual(comp["CherryUSB"].root, os.path.join(self.root, "Lib", "CherryUSB-1.5.2"))

    def test_usb_library_without_release_notes_is_reported(self):
        self.put("Middlewares/ST/STM32_USB_Device_Library/Core/Src/usbd_core.c",
                 "/**\n  * Copyright (c) 2015 STMicroelectronics.\n  */\n")
        self.assertEqual(self.versions(), {"STM32 USB Device Library": ""})
        self.put("Middlewares/ST/STM32_USB_Device_Library/Release_Notes.html", "V2.11.6 / 08-April-2026")
        self.assertEqual(self.versions(), {"STM32 USB Device Library": "2.11.6"})

    def test_ioc_expansion_packs(self):
        self.put("p.ioc", "Mcu.ThirdParty0=STMicroelectronics.X-CUBE-TOUCHGFX.4.17.0\nMcu.ThirdPartyNb=1\n"
                          "ProjectManager.FirmwarePackage=STM32Cube FW_F4 V1.26.2\n")
        self.assertEqual(self.versions(), {"X-CUBE-TOUCHGFX": "4.17.0", "STM32Cube FW_F4": "1.26.2"})

    def test_st_patch_date(self):
        self.put("FatFs/src/ff.h", "/  FatFs  R0.12c  /\n")
        self.put("FatFs/src/st_readme.txt", "### V2.1.8/25-09-2026 ###\n=====\n### V2.1.7/03-04-2026 ###\n")
        self.assertEqual(detectors.detect(self.root)[0].st_modified, "25-09-2026")


class RenderTest(Tree):
    def test_unknown_version_is_never_silent(self):
        c = detectors.Component(name="X", version="", supplier="S", root=".", cpes=["cpe:2.3:a:x:x::*:*:*:*:*:*:*"])
        out = cyclonedx.render([c, c], "p", "1", "s")["components"]
        self.assertNotIn("version", out[0])
        self.assertNotIn("cpe", out[0])
        self.assertIn({"name": "fwsbom:cve-lookup", "value": "not-possible:unknown-version"}, out[0]["properties"])
        self.assertNotEqual(out[0]["bom-ref"], out[1]["bom-ref"])


if __name__ == "__main__":
    unittest.main()
