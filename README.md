# crosshatch-droidspaces-kernel

[中文](README.zh-CN.md)

Pixel 3XL (`crosshatch` / `b1c1`) kernel with the Droidspaces non-GKI patches,
built reproducibly on GitHub Actions.

Kernel source: [LineageOS/android_kernel_google_msm-4.9](https://github.com/LineageOS/android_kernel_google_msm-4.9),
branch `lineage-22.2` (4.9.337, pinned to `df5cccf77f2a78959014d9b9206241a128691764`).
`crosshatch` is still an officially maintained LineageOS device, so that branch
is live rather than a stale fork.

## Disclaimer

- **Unofficial build, provided as-is:** This kernel and workflow are provided
  without warranty of any kind, express or implied.
- **Flash at your own risk:** Building and flashing custom kernels can cause
  bootloops, broken hardware features, data loss, or other unexpected issues.
  You are solely responsible for any consequences of using this repository or
  its build outputs.
- **Stock `.ko` module ABI incompatibility:** Enabling container features
  required by Droidspaces (`SYSVIPC`, `POSIX_MQUEUE`, `CGROUP_DEVICE`,
  `CGROUP_NET_PRIO`, `CGROUP_PIDS`, `FAIR_GROUP_SCHED`) changes kernel struct
  layouts and produces a different `module_layout` CRC (`0x809023bd`) than the
  stock LineageOS kernel (`0xacc7b7a2`). As a result, stock `/vendor/lib/modules/*.ko`
  modules will be rejected by `MODVERSIONS` at load time. To keep WiFi and
  audio working without relying on vendor `.ko` modules, this build compiles
  `QCA_CLD_WLAN=y` and all `techpack/audio` drivers built-in (`=y`, producing
  zero `.ko` files). Any other out-of-tree or stock `.ko` module expecting the
  stock CRC will fail to load.
- **Back up before flashing:** Always back up a known-working `boot.img` and
  important data before testing on a device. Passing CI checks verifies build
  and image structure constraints, not full on-device stability.

## Status

**Monolithic build with LTO + CFI + SCS (`+el3` fix) and zero loadable modules.**
An earlier version disabled LTO/CFI to work around clang 12's `el3` LTO link
failure (`bpi.S` `smc #0`). That produced an artifact, but `struct module`
carries a `cfi_check` member under `CONFIG_CFI_CLANG` (`include/linux/module.h`),
so turning off CFI shrank `struct module` and broke module struct layout.

The workflow keeps `CONFIG_LTO_CLANG=y`, `CONFIG_CFI_CLANG=y`, and
`CONFIG_SHADOW_CALL_STACK=y` (with `KCFLAGS="-Xclang -target-feature -Xclang +el3"`),
preserving `sizeof(struct module) == 896` bytes (`0x380`) and matching the
stock `kernel.release` (`4.9.337-gdf5cccf77f2a`).

**Why the kernel is built monolithically instead of using `/vendor/lib/modules/*.ko`:**
Even with LTO, CFI, and SCS kept enabled, `module_layout`'s CRC still differs
from stock (`0x809023bd` vs `0xacc7b7a2`):
- `CONFIG_IPC_NS` (`init/Kconfig`) requires `SYSVIPC` or `POSIX_MQUEUE`, both
  disabled in stock `b1c1_defconfig`. Both add members to `struct task_struct`,
  and `genksyms` expands struct pointers recursively (`struct mutex.owner ->
  struct task_struct *`), changing symbol CRCs including `module_layout`.
- Enabling `CGROUP_DEVICE`, `CGROUP_NET_PRIO`, `CGROUP_PIDS`, and
  `FAIR_GROUP_SCHED` also changes `kernel/module.c` / `sched.h` types that feed
  into `module_layout`'s CRC.
- Because this 4.9 non-GKI tree lacks `android_kabi` reservation padding,
  stock `/vendor/lib/modules/*.ko` cannot pass `MODVERSIONS` checks against a
  Droidspaces-enabled kernel, and Magisk module overlays (`post-fs-data`) run
  after `init.hardware.rc` `on init` (`insmod_sh`).

To avoid loading incompatible vendor `.ko` files altogether, the workflow sets
`CONFIG_QCA_CLD_WLAN=y` in `configs/droidspaces.fragment` and rewrites all `=m`
entries in `kernel/techpack/audio/config/b1c1auto.conf` to `=y`, building WiFi
and audio directly into the kernel image and asserting **zero `.ko` files** are
emitted (`Verify zero loadable modules`). `scripts/verify-image.py` runs with
`--allow-crc-mismatch`, logging the `module_layout` CRC difference as a `WARN`
rather than failing the build.

**The LLVMgold plugin must be clang 12's, not whatever LLVM the host has.**
`Makefile:648` passes `-plugin LLVMgold.so` as a bare filename and gold
`dlopen()`s it, so it resolves through the dynamic loader. A host with
`llvm-dev` installed has `/usr/lib/LLVMgold.so` pointing at its own LLVM, and
gold would silently use that to link clang-12 bitcode — no error, different
output. The workflow therefore sets `LD_LIBRARY_PATH` to `clang/lib64` and
asserts the version string baked into the plugin says `clang version 12.0.5`.

**Latest verified CI run ([47570142227](https://github.com/seanspfe/crosshatch-droidspaces-kernel/actions/runs/47570142227)):**
Completed in `30m50s`, producing `Image.lz4-dtb` (`24,363,404` bytes: `23,539,900`
bytes LZ4 kernel + `823,504` bytes DTB `[v2.1, v2]`, vs stock `21,116,786` bytes),
`vmlinux` (`426,971,384` bytes), `kernel.release` (`4.9.337-gdf5cccf77f2a`),
`module_layout` CRC `0x809023bd`, and `0` `.ko` files.

## Pinned versions

Every pin below was verified against the upstream remote before being written
down. A moved tag or branch fails the build instead of drifting silently.

| What | Pin | Why |
|---|---|---|
| kernel | `lineage-22.2` (`df5cccf77f2a78959014d9b9206241a128691764`) | exact commit validated locally and matching stock `kernel.release` |
| Droidspaces | `v6.6.0` (`cff50fa04d50472b607ba6822e8bf482b19cd427`) | upstream `main` would drift between runs |
| clang | `clang-r416183b` from `master-kernel-build-2021` (LineageOS mirror + AOSP fallback) | see below |
| aarch64 gcc | `aarch64-linux-android-4.9` @ `android-12.1.0_r27` (AOSP) | `CROSS_COMPILE` |
| arm gcc | `arm-linux-androideabi-4.9` @ `android-12.1.0_r27` (AOSP) | `CROSS_COMPILE_ARM32` |

The gcc prebuilts come from `android.googlesource.com`, not the LineageOS
GitHub mirror. The LineageOS mirrors carry branches only — there is no
`android-12.1.0_r27` tag there at all — while AOSP has that tag. Checked with
`git ls-remote` before pinning.

## Why these specific choices

**`b1c1_defconfig`, not `crosshatch_defconfig`.** `BoardConfigLineage.mk` sets
`TARGET_KERNEL_CONFIG=b1c1_defconfig`.

**Both `Image.lz4-dtb` and `Image.lz4` are built and uploaded.** `arch/arm64/Makefile`
selects `KBUILD_IMAGE := Image.$(suffix_y)-dtb` when
`CONFIG_BUILD_ARM64_APPENDED_DTB_IMAGE=y`, and `suffix_$(CONFIG_KERNEL_LZ4) = lz4`.
Both are set in `b1c1_defconfig`. `verify-image.py` inspects `Image.lz4-dtb`
(including the appended DTB order `[v2.1, v2]`), while `Image.lz4` is also
built and archived for repacking a Pixel 3XL v2 `boot.img` where the DTB is
stored in its own header section.

**`CROSS_COMPILE_ARM32` must be exported.** Without it the compat vDSO step
aborts: `CROSS_COMPILE_ARM32 not defined or empty, the compat vDSO will not be
built. Stop.`

**clang must be `r416183b` (Android 12 generation).** With `r450784e` (clang 14)
the vDSO assembly fails with `junk at end of line, first unrecognized character
is "`. The tree enables `CONFIG_LTO_CLANG=y` and `CONFIG_CFI_CLANG=y`, which makes
it sensitive to the exact clang revision.

**Only 1 of the 2 Droidspaces non-GKI patches applies.**
- `01.fix_kernel_panic_in_xt_qtaguid.patch` — this tree has no `xt_qtaguid`, so
  skipping it is correct, not a workaround.
- `02.fix_restore cgroup file prefix handling .patch` — writes
  `kernel/cgroup/cgroup.c`, but this 4.9 tree uses the flat layout
  `kernel/cgroup.c`. The workflow rewrites the path with `sed` before
  `git apply`. `git apply` is used rather than `patch --forward || true` because
  the latter would skip silently on a mismatch.

**`CONFIG_ANDROID_PARANOID_NETWORK` must be explicitly disabled.** It is
`default y` in `net/Kconfig` and is absent from `b1c1_defconfig`, so leaving it
out of the fragment does *not* turn it off. `configs/droidspaces.fragment` writes
`# CONFIG_ANDROID_PARANOID_NETWORK is not set` so it stays off after `olddefconfig`.
If it stays on, containers come up with no network.

**`CONFIG_QCA_CLD_WLAN=y` and inlined `techpack/audio` (`=y`), not `=m`.**
Because `CONFIG_MODVERSIONS=y` is enabled and container options change `module_layout`'s
CRC relative to stock, keeping drivers modular or relying on stock `/vendor/lib/modules/*.ko`
would fail CRC checks at load time. Building both WiFi and `techpack/audio` into
the kernel image removes all `.ko` dependencies.

**`CONFIG_NF_CONNTRACK_NETLINK` and `CONFIG_FW_LOADER_COMPRESS` do not exist in
4.9.** Writing them into a fragment is harmless (Kconfig drops them with a
warning) but they must not be asserted on.

**`CONFIG_NETFILTER_XT_TARGET_MASQUERADE` does not exist in this 4.9 tree
either.** Checked against all 1416 Kconfig files in `lineage-22.2`: the only
MASQUERADE symbols are `NF_NAT_MASQUERADE_IPV4`, `IP_NF_TARGET_MASQUERADE`,
`NF_NAT_MASQUERADE_IPV6` and `IP6_NF_TARGET_MASQUERADE`. The `XT_TARGET_`
variant appears in newer kernels, so it is easy to copy in from a 5.x/6.x guide.
`configs/droidspaces.fragment` enables `CONFIG_IP_NF_TARGET_MASQUERADE=y` and
`CONFIG_IP6_NF_TARGET_MASQUERADE=y` (selecting `NF_NAT_MASQUERADE_IPV4` /
`NF_NAT_MASQUERADE_IPV6`), and the config gate asserts `NETFILTER_XT_TARGET_MASQUERADE`
is *absent* so a future edit that reintroduces it fails loudly.

## The config gate

`scripts/verify-config.sh` runs after `olddefconfig` and asserts the merged
`.config` really carries what a container kernel needs — IPC, namespaces,
seccomp, cgroups, device/filesystems, netfilter/NAT/NAT66, macvlan — plus
built-in WiFi, disabled `ANDROID_PARANOID_NETWORK`, image format, LTO/CFI/SCS,
and the three "must be absent" 4.9-nonexistent symbols (`77 checks` total).

A green build says nothing about whether the config survived `olddefconfig`;
`default y` symbols in particular cannot be turned off by omission. This gate
exists because that class of failure produces a kernel that boots but cannot run
containers.

## Usage

Actions → **`build-crosshatch-droidspaces-kernel`** → *Run workflow*.

Runs on `push` to `main` and on manual dispatch (`workflow_dispatch`).
Expect roughly **30 minutes** on GitHub Actions (`ubuntu-22.04`, with up to
24 GB swap allocated on `/mnt` for the LTO link).

Outputs:

- **Workflow artifact (`Image.lz4-dtb-crosshatch`)**: uploaded on every run
  (`if: always()`, 90-day retention) containing `Image.lz4`, `Image.lz4-dtb`,
  `build.config` (renamed from `.config` so `actions/upload-artifact` does not
  skip dotfiles), `Module.symvers`, `kernel.release`, `sha256sum.txt`,
  `clang-version.txt`, and `kernel-rev.txt`. Monolithic builds emit `0` `.ko`
  modules.
- **GitHub Release (opt-in)**: only created on manual `workflow_dispatch` with
  `publish_release=true`, tagged `${kernel.release}-droidspaces-${GITHUB_RUN_NUMBER}`.
  Artifact retention is 90 days, so releases are intended for verified builds
  kept long-term.

The job log records the resolved kernel commit, the clang version actually used,
the vermagic, `struct module` config inputs, the `module_layout` CRC, DTB
order and sizes, the artifact size, `vmlinux` size, built `.ko` count (`0`),
and sha256.

## How to flash (Pixel 3XL crosshatch)

Requires an unlocked bootloader. Download `flash-boot-v3.img` (or newer) from
the [Releases](https://github.com/seanspfe/crosshatch-droidspaces-kernel/releases)
page and verify its SHA-256 against `SHA256SUMS`. This only touches the `boot`
partition — system, vendor, and data are never modified, and the bootloader
stays unlocked, so a bad flash is always recoverable.

### 1. Try it safely first (temporary boot, nothing written)

```bash
adb reboot bootloader
fastboot devices                      # confirm the device is visible
fastboot boot flash-boot-v3.img       # boots once from RAM, no partition write
```

Rebooting at any point returns the phone to the previously flashed kernel.

### 2. Verify after boot

```bash
adb shell uname -r                    # expect: 4.9.337-gdf5cccf77f2a
adb shell su -c id                    # expect uid=0 (Magisk root)
adb shell cat /proc/cgroups           # cpu/cpuset/blkio/memory/devices/pids/net_prio enabled
```

Then check WiFi, touch, audio (mic + speaker), and start a container in the
Droidspaces app.

### 3. Flash permanently once verified

```bash
adb reboot bootloader
fastboot flash boot flash-boot-v3.img
fastboot reboot
```

### Rollback

Keep the stock boot image (with Magisk) backed up. If anything misbehaves,
including a bootloop:

```bash
adb reboot bootloader                 # or hold Power + Volume Down to enter fastboot
fastboot flash boot boot-backup-magisk.img
fastboot reboot
```

Do **not** relock the bootloader or flash with `--slot=all` while using this image.
## Gates

Everything cheap runs before the build, because the LTO link is the slowest
step and a wrong config or a wrong vermagic invalidates the artifact anyway:

| Step | Catches |
|---|---|
| `Inline techpack audio drivers (monolithic build)` | remaining `=m` entries in `kernel/techpack/audio/config/b1c1auto.conf` |
| `Keep tree clean without moving HEAD` | uncommitted changes that would add `-dirty` to vermagic |
| `Configure` | unresolved Kconfig symbols or missing `LLVMgold.so` |
| `Assert kernel config` | container features missing, LTO/CFI/SCS off, dropped or invalid symbols (77 checks) |
| `Assert vermagic` | `-dirty` suffix or HEAD moved off `KERNEL_COMMIT` (`4.9.337-gdf5cccf77f2a`) |
| `Build` | compiler, assembler, or LTO/CFI link failures |
| `Verify artifact` | DTB order (`[v2.1, v2]`), vermagic, `module_layout` CRC presence/warning, image size (`19,500,000..29,000,000` bytes) |
| `Verify zero loadable modules` | unexpected `.ko` files emitted in a monolithic build |

`scripts/verify-image.py` checks the artifact: by default a `module_layout` CRC
mismatch fails with exit 1, and in the monolithic workflow it is invoked with
`--allow-crc-mismatch` so the CRC delta (`0x809023bd` vs `0xacc7b7a2`) prints a
`WARN:` while missing `module_layout`, missing `Module.symvers`, wrong DTB
order, or a `-dirty` release string still fail with exit 1.

The vermagic is read from `kernel.release` rather than searched for in the
image. `VERMAGIC_STRING` is a module attribute
(`include/linux/vermagic.h: MODULE_INFO(vermagic, VERMAGIC_STRING)`) and the
Image inside `Image.lz4-dtb` is LZ4-compressed, so searching the artifact either
finds an unrelated string (`linux_banner` also starts with the same
`UTS_RELEASE`) or nothing at all. The DTB check reads the image directly because
the DTB is appended uncompressed.

The `module_layout` CRC comes from `Module.symvers`, which modpost writes as
`0x%08x\t<name>\t<module>\t<export>` (`scripts/mod/modpost.c:2408`).

## Notes

- This is a bare kernel tree: there is no `build/build.sh`, so the workflow
  invokes `make` directly rather than AOSP's wrapper.
- `CONFIG_BUILD_ARM64_DT_OVERLAY=y` is set, while `CONFIG_BUILD_ARM64_APPLY_DTBO`
  is absent, so `dtbo.img` is not part of the default target and is not built or
  collected by the workflow.
