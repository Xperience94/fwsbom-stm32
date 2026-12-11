#!/usr/bin/env bash
# Fetch the parts of STM32CubeF4 the integration tests need, pinned to one release.
set -euo pipefail
DEST=${1:-cubef4}
TAG=v1.29.0
git clone --quiet --depth 1 --branch "$TAG" --filter=blob:none --sparse \
    https://github.com/STMicroelectronics/STM32CubeF4.git "$DEST"
cd "$DEST"
git sparse-checkout set Drivers/CMSIS Drivers/BSP Middlewares Utilities/Log Utilities/Fonts \
    Projects/STM324x9I_EVAL/Applications/mbedTLS/SSL_Server \
    Projects/STM324x9I_EVAL/Applications/FatFs/FatFs_USBDisk \
    Projects/STM324x9I_EVAL/Applications/USB_Device/HID_Standalone
git submodule update --init --depth 1 --jobs 4 \
    Drivers/CMSIS/Device/ST/STM32F4xx Drivers/STM32F4xx_HAL_Driver \
    Drivers/BSP/STM324x9I_EVAL Drivers/BSP/Components Middlewares
