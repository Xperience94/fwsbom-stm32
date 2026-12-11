# fwsbom — fork STM32

[![test](https://github.com/Xperience94/fwsbom-stm32/actions/workflows/test.yml/badge.svg)](https://github.com/Xperience94/fwsbom-stm32/actions/workflows/test.yml)

Fork non officiel de [fwsbom](https://github.com/chen-embedded/fwsbom) 0.4.0, spécialisé pour les projets
**STM32** (STM32CubeIDE, CubeMX). Il produit le SBOM (liste des composants logiciels, format CycloneDX)
d'un firmware STM32, en ne gardant que ce qui est **réellement dans le binaire**.

**Documentation :** [guide d'utilisation](docs/stm32.md) · [suite de tests](docs/tests.md) ·
[différences avec la version d'origine](CHANGES-STM32.md)

### En bref

```bash
pip install "git+https://github.com/Xperience94/fwsbom-stm32@main"
fwsbom . --map Release/projet.map --linked-only \
    --name mon-produit --version 1.2.0 --supplier "Ma société" -o sbom.cdx.json --summary
```

Le SBOM liste la HAL, CMSIS, le BSP de la carte, les middlewares (FreeRTOS, lwIP, Mbed TLS, FatFs,
LibJPEG, USB de ST…), newlib et libgcc, avec leur version lue dans les sources. Le fichier `.map` et les
fichiers `.d` du compilateur servent à écarter ce que l'éditeur de liens n'a pas gardé.
`pip install fwsbom` installe la version d'origine, pas ce fork.

### Comment c'est testé

En plus des tests unitaires, la CI **compile 7 exemples officiels de ST** (STM32CubeF4 v1.29.0 : serveur
SSL, serveur HTTP lwIP, décodage JPEG, USB Host et Device, FatFs, FreeRTOS) avec arm-none-eabi-gcc. Elle
vérifie ensuite que le SBOM correspond au binaire :

- tout le code fournisseur placé dans le binaire appartient à un composant du SBOM (rien d'oublié) ;
- chaque composant du SBOM livre réellement du code (rien en trop) ;
- composants et versions du fichier CycloneDX identiques aux références ; fichier valide selon le schéma
  officiel.

Le contrôle s'appuie sur des sources indépendantes de l'outil : les infos de débogage du `.elf` et les
fichiers `.d` du compilateur. Détails, liste des tests et lancement en local : [docs/tests.md](docs/tests.md).

### Limites

`.map` GNU ld uniquement (pas Keil ni IAR) ; tests d'intégration sur STM32F4 seulement ; HAL, CMSIS,
LibJPEG et USB de ST n'ont pas de CPE, donc pas de recherche de CVE automatique pour eux.

---

*Le texte ci-dessous est celui du projet d'origine (en anglais).*

# fwsbom

[![test](https://github.com/chen-embedded/fwsbom/actions/workflows/test.yml/badge.svg)](https://github.com/chen-embedded/fwsbom/actions/workflows/test.yml) [![PyPI](https://img.shields.io/pypi/v/fwsbom)](https://pypi.org/project/fwsbom/)

**SBOMs for bare-metal and RTOS firmware: the projects other SBOM tools miss.**

Syft, Trivy and most SBOM generators look for package-manager lockfiles. A typical
STM32 / NXP / Nordic / ESP firmware project has none. Its third-party code is vendored
straight into the tree (FreeRTOS, Mbed TLS, lwIP, FatFs, HAL drivers), and
`--gc-sections` decides what actually ships. The result is SBOMs that are empty or wrong.

`fwsbom` reads the version numbers out of the vendored sources themselves. It then
checks your **linker map file** to report only what really made it into the image.

```
$ fwsbom . --map build/app.map --linked-only --name gateway --version 2.4.1 \
         --supplier "Acme Devices" -o sbom.cdx.json
COMPONENT                    VERSION        LINKED  EVIDENCE
CMSIS-Core                   5.6            ?       Drivers/CMSIS/Core/Include/cmsis_version.h
FreeRTOS-Kernel              10.6.2         yes     Middlewares/FreeRTOS-Kernel/include/task.h
lwIP                         2.1.3          yes     Middlewares/lwip/src/include/lwip/init.h
Mbed TLS                     3.6.2          yes     Middlewares/mbedtls/include/mbedtls/build_info.h
STM32F4xx HAL Driver         1.8.3          yes     Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal.c
5 component(s)
```

The output is CycloneDX 1.5 JSON. Each component carries a purl, and a CPE where NVD
has one, so the SBOM can be fed straight into Dependency-Track, OSV-Scanner or Grype
for vulnerability monitoring:

```
$ fwsbom . -o sbom.cdx.json && grype sbom:sbom.cdx.json
```

CPEs are checked against the NVD product dictionary. Products filed under several vendors
(e.g. Mbed TLS: `arm` and `trustedfirmware`) get all of their CPEs, so matches are not lost to vendor naming.

## Check for known vulnerabilities in one step: `--scan`

```
$ fwsbom . --map build/app.map --linked-only --scan
COMPONENT                    VERSION        LINKED  KNOWN VULNERABILITIES
cJSON                        1.7.12         yes     5 (1 critical, 2 high, 1 medium, 1 low); fixed versions include 1.7.18
FatFs                        R0.12          yes     6 (3 high, 3 medium); fixed versions include r0.16
FreeRTOS-Kernel              10.0.1         yes     6 (4 critical, 2 high); fixed versions include 10.4.3, 10.6.2, 11.3.1
littlefs                     2.9            no      (not linked into the image, not checked)
Mbed TLS                     2.16.0         yes     39 (4 critical, 13 high, 22 medium); fixed versions include 3.6.4, 3.6.5, 3.6.6
```

`--scan` looks up each component in the [NVD](https://nvd.nist.gov/) (no extra install) and
**only checks code that is actually linked into the image**, so libraries the linker dropped
don't produce false alarms. Findings are added to the SBOM's CycloneDX `vulnerabilities`
section, and CVEs in CISA's Known Exploited Vulnerabilities catalog are flagged.

- `--fail-on critical|high|medium|low|exploited` exits with code 1, to fail a CI build.
- Without an API key NVD allows ~5 requests per 30 s (about 7 s per component). A free
  [NVD API key](https://nvd.nist.gov/developers/request-an-api-key) in `NVD_API_KEY` makes it ~10x faster.
- A listed vulnerability means the *version* is affected according to NVD. Whether your product
  is exploitable depends on configuration and use: triage before acting.

## Install

```
pip install fwsbom
```

Requires Python 3.9+ (tested on Linux and Windows) and has no dependencies.

**Windows:** if `fwsbom` is "not recognized" after installing (common with the Microsoft Store Python,
whose scripts folder isn't on PATH), run it as **`python -m fwsbom ...`**. It's the same tool.
Install Grype with **`winget install Anchore.Grype`**, then open a new terminal.

## Detected components

**RTOS:** FreeRTOS-Kernel · Eclipse ThreadX (Azure RTOS)
**Networking / IoT:** lwIP · FreeRTOS-Plus-TCP · NetX Duo · coreMQTT · Mbed TLS (2.x/3.x/4.x) · wolfSSL
**Boot:** MCUboot
**USB:** TinyUSB · STM32 USB Device / Host libraries
**Storage / data:** FatFs · littlefs · cJSON · nanopb
**Vendor:** CMSIS-Core · STM32Cube HAL drivers (all families) · **STM32Cube firmware package version from
the CubeMX `.ioc` file** (e.g. `STM32Cube FW_L4 1.18.1`)

The `LINKED` column means:
- `yes`: at least one of the component's sources ended up in the image
- `no`: compiled or vendored, but nothing reached the image (dropped with `--linked-only`)
- `?`: the component is header-only, or no map file was given

Missing a library you use? Open an issue. Adding a detector takes about 5 lines.

## Why this matters now: EU Cyber Resilience Act

- **Since 11 Sep 2026**, manufacturers of products with digital elements sold in the EU
  must report actively exploited vulnerabilities to ENISA within **24 hours**. Without a
  component inventory you cannot tell whether a new CVE affects you in time.
- **From 11 Dec 2027**, a machine-readable SBOM is part of the mandatory technical documentation.
- Penalties reach €15M or 2.5% of global turnover.

## Need help getting CRA-ready?

`fwsbom` is free and Apache-2.0. Chen Embedded Software LLC also offers:

- **CRA Firmware Readiness Kit**: policy templates, vulnerability-handling process,
  ENISA report templates and a CI pipeline that regenerates and monitors your SBOM.
- **Firmware CRA assessment** (waitlist): a fixed-price review of your firmware, secure boot,
  update mechanism and SBOM, with a prioritised gap report.

Contact: **chenembeddedsoftware@gmail.com** (or open an issue for bugs and feature requests)

## License

Apache-2.0 © 2026 Chen Embedded Software LLC
