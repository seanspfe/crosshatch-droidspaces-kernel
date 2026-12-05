# crosshatch-droidspaces-kernel

Pixel 3XL (`crosshatch` / `b1c1`) kernel with the Droidspaces non-GKI patches,
built reproducibly on GitHub Actions.

Kernel source: [LineageOS/android_kernel_google_msm-4.9](https://github.com/LineageOS/android_kernel_google_msm-4.9),
branch `lineage-22.2` (4.9.337). crosshatch is still an officially maintained
LineageOS device, so that branch is live rather than a stale fork.

## Status

**Built with LTO + CFI, matching the stock kernel.** An earlier version disabled
LTO/CFI to work around the `el3` link failure. It was reproducible, but its
artifact was not installable: `struct module` carries a `cfi_check` member under
`CONFIG_CFI_CLANG` (`include/linux/module.h:353`), so disabling CFI changed
`module_layout`'s CRC and every `.ko` in `/vendor/lib/modules` would have been
refused at load time — no WiFi, no audio.

The recipe now keeps LTO + CFI + SCS (with the `+el3` fix) and builds `modules`
too. The trade-off is link time: gold does the LTO link single-threaded, so
expect 1–2 hours.

**cgroup subsystem count does not matter here, and this was checked rather
than assumed.** The container config enables `CGROUP_DEVICE`,
`CGROUP_NET_PRIO` and `CGROUP_PIDS`, which stock does not. `CGROUP_SUBSYS_COUNT`
sizes arrays inside `struct cgroup`, `struct cgroup_subsys_state` and
`struct css_set` (`include/linux/cgroup-defs.h:187,214,275,292`), and genksyms
expands struct definitions recursively (`scripts/genksyms/genksyms.c:613`), so
those structs' CRCs do differ from stock.

That only matters if a stock module imports a symbol whose signature mentions
one of them. All ten `.ko` in `/vendor/lib/modules` were checked: **none
references any cgroup symbol.** The only ABI symbol all ten share is
`module_layout`, which is exactly what the build asserts. So the container
features are kept without any module risk.

**The LLVMgold plugin must be clang 12's, not whatever LLVM the host has.**
`Makefile:648` passes `-plugin LLVMgold.so` as a bare filename and gold
`dlopen()`s it, so it resolves through the dynamic loader. A host with
`llvm-dev` installed has `/usr/lib/LLVMgold.so` pointing at its own LLVM, and
gold would silently use that to link clang-12 bitcode — no error, different
output. The workflow therefore sets `LD_LIBRARY_PATH` to `clang/lib64` and
asserts the version string baked into the plugin says `clang version 12.0.5`.

## Pinned versions

Every pin below was verified against the upstream remote before being written
down. A moved tag or branch fails the build instead of drifting silently.

| What | Pin | Why |
|---|---|---|
| kernel | `lineage-22.2` | the branch the local build was validated on |
| Droidspaces | `v6.6.0` (`cff50fa04d50472b607ba6822e8bf482b19cd427`) | upstream `main` would drift between runs |
| clang | `clang-r416183b` from `master-kernel-build-2021` | see below |
| aarch64 gcc | `aarch64-linux-android-4.9` @ `android-12.1.0_r27` (AOSP) | `CROSS_COMPILE` |
| arm gcc | `arm-linux-androideabi-4.9` @ `android-12.1.0_r27` (AOSP) | `CROSS_COMPILE_ARM32` |

The gcc prebuilts come from `android.googlesource.com`, not the LineageOS
GitHub mirror. The LineageOS mirrors carry branches only — there is no
`android-12.1.0_r27` tag there at all — while AOSP has that tag. Checked with
`git ls-remote` before pinning.

## Why these specific choices

**`b1c1_defconfig`, not `crosshatch_defconfig`.** `BoardConfigLineage.mk` sets
`TARGET_KERNEL_CONFIG=b1c1_defconfig`.

**Artifact is `Image.lz4-dtb`, not `Image.lz4`.** `arch/arm64/Makefile` selects
`KBUILD_IMAGE := Image.$(suffix_y)-dtb` when `CONFIG_BUILD_ARM64_APPENDED_DTB_IMAGE=y`,
and `suffix_$(CONFIG_KERNEL_LZ4) = lz4`. Both are set in `b1c1_defconfig`, so the
default `make` target appends the DTB. Collecting `Image.lz4` instead gives a
green run with an unflashable image.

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
out of the fragment does *not* turn it off. The fragment writes
`# CONFIG_ANDROID_PARANOID_NETWORK is not set` so `merge_config.sh` emits it.
If it stays on, containers come up with no network.

**`CONFIG_QCA_CLD_WLAN=y`, not `=m`.** The tree has `CONFIG_MODVERSIONS=y`.
Swapping only the kernel while keeping the stock `/vendor/lib/modules/wlan.ko`
leaves a CRC mismatch and WiFi dies. Building it into the image avoids loading
the stale module.

**`CONFIG_NF_CONNTRACK_NETLINK` and `CONFIG_FW_LOADER_COMPRESS` do not exist in
4.9.** Writing them into a fragment is harmless (Kconfig drops them with a
warning) but they must not be asserted on.

**`CONFIG_NETFILTER_XT_TARGET_MASQUERADE` does not exist in this 4.9 tree
either.** Checked against all 1416 Kconfig files in `lineage-22.2`: the only
MASQUERADE symbols are `NF_NAT_MASQUERADE_IPV4`, `IP_NF_TARGET_MASQUERADE`,
`NF_NAT_MASQUERADE_IPV6` and `IP6_NF_TARGET_MASQUERADE`. The `XT_TARGET_`
variant appears in newer kernels, so it is easy to copy in from a 5.x/6.x guide.
It is left in the fragment as supplied (Kconfig drops it harmlessly), but the
gate asserts it is *absent* so a future edit that reintroduces it fails loudly.

## The config gate

`scripts/verify-config.sh` runs after `olddefconfig` and asserts the merged
`.config` really carries what a container kernel needs — namespaces, cgroups,
seccomp, overlayfs, netfilter/NAT, macvlan — plus the artifact-format symbols
and the two "must be absent" cases above.

A green build says nothing about whether the config survived `olddefconfig`;
`default y` symbols in particular cannot be turned off by omission. This gate
exists because that class of failure produces a kernel that boots but cannot run
containers.

It was validated in both directions before use: a known-good config passes all
72 checks, and each of ten deliberately broken variants fails exactly the check
it should — paranoid-network enabled, paranoid-network line missing,
`QCA_CLD_WLAN=m`, missing `NET_NS`, missing `USER_NS`, missing `IP6_NF_NAT`
(NAT66), missing `NF_NAT_IPV4` (legacy IPv4 NAT), missing appended-DTB, missing
`LTO_CLANG`, and a 4.9-nonexistent symbol present.

## Usage

Actions → **Build crosshatch kernel (Droidspaces)** → *Run workflow*.

Runs on `push` to `main` and on manual dispatch. Expect 1–2 hours: the LTO link
is the long pole.

Outputs:

- a **release**, tagged with the kernel release and run number, carrying the
  kernel image, every built `.ko`, and the checksums. Artifact retention is 90
  days, which is shorter than a kernel stays useful.
- artifacts: the kernel image plus `sha256sum.txt`, `clang-version.txt`,
  `kernel-rev.txt`, and the built modules.

The job log records the resolved kernel commit, the clang version actually used,
the vermagic, the `module_layout` CRC, the artifact size and its sha256.

## Gates

Everything cheap runs before the build, because the LTO link takes over an hour
and a wrong config or a wrong vermagic invalidates the artifact anyway:

| Order | Step | Catches |
|---|---|---|
| 12 | `Configure` | — |
| 13 | `Assert kernel config` | container features missing, LTO/CFI off, dropped symbols |
| 14 | `Assert vermagic` | tree dirty at configure time |
| 15 | `Build` | — |
| 16 | `Verify artifact` | DTB order, vermagic, `module_layout` CRC, image size |
| 17 | `Collect modules` | a `.ko` whose vermagic does not match this kernel |

`scripts/verify-config.sh` was validated in both directions: a known-good config
passes every check, and each deliberately broken variant fails exactly the check
it should — paranoid-network enabled or missing, `QCA_CLD_WLAN=m`, missing
`NET_NS`, missing `USER_NS`, missing `IP6_NF_NAT` (NAT66), missing `NF_NAT_IPV4`
(legacy IPv4 NAT), missing appended-DTB, `LTO_NONE=y`, `CFI_CLANG` off,
`LTO_CLANG` off, `SHADOW_CALL_STACK` off, and a 4.9-nonexistent symbol present.

`scripts/verify-image.py` checks the artifact and was validated the same way: a
wrong `module_layout` CRC, a missing `module_layout` entry, a missing
`Module.symvers`, a reversed DTB order, and a `-dirty` release string each fail
with exit 1 and a message naming the cause.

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
- `CONFIG_BUILD_ARM64_DT_OVERLAY=y` but `CONFIG_BUILD_ARM64_APPLY_DTBO` is absent,
  so `dtbo.img` is not part of the default target. The workflow collects it only
  if it happens to exist.
