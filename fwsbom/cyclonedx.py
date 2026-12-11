# Copyright 2026 Chen Embedded Software LLC
# SPDX-License-Identifier: Apache-2.0
# Modified in the STM32 fork: see CHANGES-STM32.md.
"""Render detected components as a CycloneDX 1.5 JSON SBOM."""
import datetime
import uuid
from typing import List

from . import __version__
from .detectors import Component


SPDX_IDS = {"MIT", "Apache-2.0", "BSD-3-Clause", "GPL-2.0-or-later", "Zlib", "IJG"}


def _license(text):
    """SPDX id, SPDX expression, or a free-text name: anything else makes the SBOM invalid."""
    if text in SPDX_IDS:
        return [{"license": {"id": text}}]
    if " OR " in text and all(part in SPDX_IDS for part in text.split(" OR ")):
        return [{"expression": text}]
    return [{"license": {"name": text}}]


def _refs(components):
    """bom-ref must be unique even when two copies of the same library are vendored."""
    seen, refs = {}, []
    for c in components:
        ref = c.purl or "{}@{}".format(c.name, c.version or "unknown")
        seen[ref] = seen.get(ref, 0) + 1
        refs.append(ref if seen[ref] == 1 else "{}#{}".format(ref, seen[ref]))
    return refs


def render(components: List[Component], product: str, product_version: str, supplier: str) -> dict:
    comps = []
    for c, ref in zip(components, _refs(components)):
        entry = {"type": "library", "bom-ref": ref, "name": c.name}
        if c.version:
            entry["version"] = c.version
        entry["supplier"] = {"name": c.supplier}
        if c.purl:
            entry["purl"] = c.purl
        props = [("fwsbom:evidence", e) for e in c.evidence] + [("fwsbom:kind", c.kind)]
        if c.license:
            entry["licenses"] = _license(c.license)
        if c.cpes and c.version:
            # Extra CPEs go in the property Syft/Grype read for alternate identifiers.
            entry["cpe"] = c.cpes[0]
            props += [("syft:cpe23", x) for x in c.cpes[1:]]
        # A component nobody can look up must not be shown as "0 vulnerabilities" downstream.
        props.append(("fwsbom:cve-lookup", "cpe" if c.cpes and c.version else
                      "not-possible:" + ("no-cpe" if c.version else "unknown-version")))
        if c.linked is not None:
            props.append(("fwsbom:linked", str(c.linked).lower()))
        if c.linked_bytes:
            props.append(("fwsbom:linked-bytes", str(c.linked_bytes)))
        if c.st_modified:
            props.append(("fwsbom:st-modified", c.st_modified))
            entry["pedigree"] = {"notes": "Modified by STMicroelectronics, latest change listed in st_readme.txt: "
                                          + c.st_modified}
        entry["properties"] = [{"name": n, "value": v} for n, v in props]
        comps.append(entry)

    vulns = []
    for c, entry in zip(components, comps):
        for v in getattr(c, "vulns", None) or []:
            item = {
                "id": v.id,
                "source": {"name": "NVD", "url": "https://nvd.nist.gov/vuln/detail/" + v.id},
                "ratings": [{"severity": v.severity.lower() if v.severity != "UNKNOWN" else "unknown",
                             **({"score": v.score} if v.score is not None else {})}],
                "description": v.description[:1000],
                "affects": [{"ref": entry["bom-ref"]}],
            }
            if v.fixed_in:
                item["recommendation"] = "Upgrade to {} or later.".format(" / ".join(v.fixed_in))
            if v.exploited:
                item["properties"] = [{"name": "fwsbom:cisa-kev", "value": "true"}]
            vulns.append(item)

    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:{}".format(uuid.uuid4()),
        "version": 1,
        "metadata": {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
            "tools": {"components": [{"type": "application", "name": "fwsbom", "version": __version__,
                                      "supplier": {"name": "Chen Embedded Software LLC"}}]},
            "component": {"bom-ref": "root-firmware", "type": "firmware", "name": product, "version": product_version,
                          "supplier": {"name": supplier}},
        },
        "components": comps,
        "dependencies": [{"ref": "root-firmware", "dependsOn": [c["bom-ref"] for c in comps]}],
    }
    if vulns:
        bom["vulnerabilities"] = vulns
    return bom
