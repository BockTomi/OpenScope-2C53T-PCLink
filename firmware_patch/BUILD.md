# Building the Unified PC-Link Firmware from Source

The patch [`openscope-pclink-unified.patch`](openscope-pclink-unified.patch) applies cleanly on top of [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) (**`v0.6.0-rc4`**, commit `efdccf2`).

## Prerequisites
- ARM GNU Toolchain (`arm-none-eabi-gcc`):
  - **Linux (Debian/Ubuntu/Pop!_OS):** `sudo apt install gcc-arm-none-eabi libnewlib-arm-none-eabi make`
  - **macOS:** `brew install --cask gcc-arm-embedded`
  - **Windows:** [ARM GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) + MSYS2 `make`

## Build Steps
```bash
git clone https://github.com/DavidClawson/OpenScope-2C53T.git
cd OpenScope-2C53T
git apply /path/to/firmware_patch/openscope-pclink-unified.patch
cp /path/to/firmware_patch/test_pclink_proto.c firmware/tests/

cd firmware
git clone --depth 1 https://github.com/ArteryTek/AT32F403A_407_Firmware_Library.git at32f403a_lib
git clone --depth 1 https://github.com/FreeRTOS/FreeRTOS-Kernel.git FreeRTOS

# Run host unit tests (upstream + PC-Link extended keys)
make test-remote-proto test-pclink-proto test-meter-data test-siggen

# Build 1 (Recommended): Open-source FPGA (Peak/Avg/HW edge) + Full 12-fn DMM + PC-Link
make guest-ownfpga-meter-pclink
cp build/firmware.bin openscope-2c53t-ownfpga-meter-pclink.bin

# Build 2 (Stock FPGA bitstream fallback): Stock FPGA + Full 12-fn DMM + PC-Link
make guest-coldtrace-meter-pclink
cp build/firmware.bin openscope-2c53t-coldtrace-meter-pclink.bin
```

## Flashing
Flash either `.bin` over USB-C using `tools/flash_firmware.py` (or the OS-specific `flash_windows.bat` / `flash_macos.command` / `flash_linux.sh` scripts).
On Linux IAP recovery mode (holding `MENU` + pinhole reset), use `tools/direct_iap_flash.py` (O_DIRECT sector-ordered writer) rather than buffered `mcopy`.
