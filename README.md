# crosshatch-droidspaces-kernel

[中文](README.zh-CN.md)

Pixel 3XL (`crosshatch` / `b1c1`) kernel with Droidspaces non-GKI patches,
reproducibly built on GitHub Actions.

- Kernel: [LineageOS/android_kernel_google_msm-4.9](https://github.com/LineageOS/android_kernel_google_msm-4.9) `lineage-22.2`, pinned to `df5cccf77f2a` (4.9.337)
- Droidspaces patches: `v6.6.0` (`cff50fa0`)
- Toolchain: `clang-r416183b` + AOSP 4.9 gcc prebuilts

## Disclaimer

Unofficial build, provided as-is. Flash at your own risk. Droidspaces container
features change `module_layout` CRC, so stock `/vendor/lib/modules/*.ko` cannot
load — WiFi and audio are built into the kernel instead. Always keep a working
boot image backup before flashing. Details in `configs/` and `.github/workflows/`.

## Build

Actions → **build-crosshatch-droidspaces-kernel** → *Run workflow* (~30 min).
Runs on push to `main` and manual dispatch; releases are opt-in via
`publish_release=true`. All pins are verified at build time — drift fails the
build instead of passing silently.

Outputs: `Image.lz4`, `Image.lz4-dtb`, `build.config`, `Module.symvers`,
`kernel.release`, sha256s. Monolithic build emits **0** `.ko` files.

CI gates check the config (`olddefconfig` result, 77 asserts), vermagic (no
`-dirty`, HEAD matches pin), image structure (DTB order `[v2.1, v2]`, size,
`module_layout` CRC present), and zero `.ko` output. See the workflow file for
the exact list.

## How to flash

Unlocked bootloader required. Download `flash-boot-v*.img` from
[Releases](https://github.com/seanspfe/crosshatch-droidspaces-kernel/releases)
and verify SHA-256. Only the `boot` partition is touched; a reboot always
restores the previously flashed kernel after a temporary boot.

```bash
# 1. temporary boot (nothing written)
adb reboot bootloader
fastboot boot flash-boot-v3.img

# 2. verify
adb shell uname -r                   # 4.9.337-gdf5cccf77f2a
adb shell su -c id                   # uid=0
adb shell cat /proc/cgroups

# 3. flash permanently once verified
adb reboot bootloader
fastboot flash boot flash-boot-v3.img
fastboot reboot

# rollback (or after a bootloop; Power + Volume Down enters fastboot)
fastboot flash boot boot-backup-magisk.img
fastboot reboot
```

Do not relock the bootloader. Do not flash with `--slot=all`.

