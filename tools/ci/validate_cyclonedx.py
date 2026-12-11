# SPDX-License-Identifier: Apache-2.0
"""Validate CycloneDX 1.5 JSON files against the official schema (needs cyclonedx-python-lib[json-validation])."""
import sys

from cyclonedx.schema import SchemaVersion
from cyclonedx.validation.json import JsonStrictValidator

status = 0
for path in sys.argv[1:]:
    with open(path, encoding="utf-8") as fh:
        error = JsonStrictValidator(SchemaVersion.V1_5).validate_str(fh.read())
    print(path, "valid" if error is None else "INVALID: {}".format(error))
    status |= error is not None
sys.exit(status)
