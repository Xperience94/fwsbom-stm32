#!/usr/bin/env bash
# Fetch the parts of STM32CubeF4 the integration tests need, pinned to one release.
# The example projects are the ones listed in tests/integration/examples.json.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DEST=${1:-cubef4}
TAG=v1.29.0
read -r -a EXAMPLES <<< "$(python3 -c 'import json, sys; print(" ".join(json.load(open(sys.argv[1]))["examples"].values()))' \
    "$HERE/../../tests/integration/examples.json")"
git clone --quiet --depth 1 --branch "$TAG" --filter=blob:none --sparse \
    https://github.com/STMicroelectronics/STM32CubeF4.git "$DEST"
cd "$DEST"
git sparse-checkout set Drivers/CMSIS Drivers/BSP Middlewares Utilities/Log Utilities/Fonts "${EXAMPLES[@]}"
git submodule update --init --depth 1 --jobs 4 \
    Drivers/CMSIS/Device/ST/STM32F4xx Drivers/STM32F4xx_HAL_Driver \
    Drivers/BSP/STM324x9I_EVAL Drivers/BSP/Components Middlewares
