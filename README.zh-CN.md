# crosshatch-droidspaces-kernel

[English](README.md)

基于 GitHub Actions 可复现构建的 Pixel 3XL（`crosshatch` / `b1c1`）内核，集成 Droidspaces 非 GKI 补丁与容器配置。

内核源码：[LineageOS/android_kernel_google_msm-4.9](https://github.com/LineageOS/android_kernel_google_msm-4.9)，`lineage-22.2` 分支（4.9.337，固定提交 `df5cccf77f2a78959014d9b9206241a128691764`）。`crosshatch` 仍是 LineageOS 官方维护机型，该分支处于持续维护状态。

## 免责声明

- **非官方构建，按原样提供：** 本仓库中的构建脚本、配置与内核产物均按“原样”（AS IS）提供，不附带任何明示或暗示的担保。
- **刷机风险自担：** 编译与刷入自定义内核可能导致无法开机（卡米 / bootloop）、硬件功能异常、数据丢失或其他不可预知的问题。使用本仓库及其构建产物所产生的一切后果由使用者自行承担。
- **原厂 `.ko` 模块 ABI 不兼容说明：** 启用 Droidspaces 所需的容器特性（`SYSVIPC`、`POSIX_MQUEUE`、`CGROUP_DEVICE`、`CGROUP_NET_PRIO`、`CGROUP_PIDS`、`FAIR_GROUP_SCHED`）会改变内核结构体布局，使 `module_layout` CRC（`0x809023bd`）与原厂 LineageOS 内核（`0xacc7b7a2`）不一致，从而导致 `/vendor/lib/modules/*.ko` 原厂模块在加载时被 `MODVERSIONS` 拒绝。为在不依赖原厂 `.ko` 的情况下保留 WiFi 与音频功能，本构建已将 `QCA_CLD_WLAN=y` 及全部 `techpack/audio` 驱动直接编入内核（`=y`，生成 0 个 `.ko`）；任何仍依赖原厂 CRC 的第三方或原厂 `.ko` 模块都将无法加载。
- **刷写前请务必备份：** 在真机测试前，请务必提前备份已知可正常启动的 `boot.img` 与重要数据，并确保具备 `fastboot` 回退能力。CI 检查通过仅证明构建流程与镜像结构符合预期，不能替代实机稳定性验证。

## 当前状态

**采用 LTO + CFI + SCS（附 `+el3` 修复）的单片（Monolithic）内置构建，生成零个 `.ko` 可加载模块。**
早期版本曾通过关闭 LTO/CFI 绕过 clang 12 的 `el3` 链接错误（`bpi.S` 中的 `smc #0`）。虽然能产出镜像，但 `struct module` 在开启 `CONFIG_CFI_CLANG` 时包含 `cfi_check` 成员（`include/linux/module.h`），关闭 CFI 会缩小 `struct module` 并破坏模块结构体布局。

当前工作流保持 `CONFIG_LTO_CLANG=y`、`CONFIG_CFI_CLANG=y` 与 `CONFIG_SHADOW_CALL_STACK=y` 开启（编译参数附加 `KCFLAGS="-Xclang -target-feature -Xclang +el3"`），使 `sizeof(struct module)` 与原厂一致（`896` 字节 / `0x380`），且 `kernel.release` 与原厂完全匹配（`4.9.337-gdf5cccf77f2a`）。

**为何改用单片内置构建（`=y`），而不是加载 `/vendor/lib/modules/*.ko`：**
即使完整保留了 LTO、CFI 与 SCS，`module_layout` 的 CRC 仍与原厂不同（`0x809023bd` vs `0xacc7b7a2`）：
- `CONFIG_IPC_NS`（`init/Kconfig`）依赖 `SYSVIPC` 或 `POSIX_MQUEUE`，而原厂 `b1c1_defconfig` 将两者均保持关闭。开启它们会向 `struct task_struct` 新增字段，`genksyms` 会通过 `struct mutex.owner -> struct task_struct *` 等指针递归展开结构体定义，进而改变包含 `module_layout` 在内的符号 CRC。
- 启用 `CGROUP_DEVICE`、`CGROUP_NET_PRIO`、`CGROUP_PIDS` 与 `FAIR_GROUP_SCHED` 同样会影响参与计算 `module_layout` CRC 的 `kernel/module.c` / `sched.h` 类型定义。
- 这棵 4.9 非 GKI 内核树没有 `android_kabi` 预留填充字段，因此原厂 `/vendor/lib/modules/*.ko` 无法通过启用 Droidspaces 后内核的 `MODVERSIONS` 校验；同时 Magisk 模块挂载发生在 `post-fs-data` 阶段，晚于 `init.hardware.rc` 中 `on init` 的 `insmod_sh`。

为彻底规避原厂 `.ko` 加载失败问题，工作流在 `configs/droidspaces.fragment` 中设置 `CONFIG_QCA_CLD_WLAN=y`，并将 `kernel/techpack/audio/config/b1c1auto.conf` 中全部 `=m` 改写为 `=y`，把 WiFi 与音频驱动直接编入内核镜像，并通过 `Verify zero loadable modules` 步骤断言构建产出 **0 个 `.ko` 文件**。`scripts/verify-image.py` 在 CI 中使用 `--allow-crc-mismatch` 参数运行，将 `module_layout` CRC 差异记录为 `WARN` 而非直接中断构建。

**必须使用 clang 12 自带的 `LLVMgold.so`，而不能使用宿主机系统自带的 LLVM 插件。**
`Makefile:648` 以裸文件名传入 `-plugin LLVMgold.so`，由 `gold` 通过动态链接器 `dlopen()` 加载。若宿主机安装了 `llvm-dev`，`/usr/lib/LLVMgold.so` 会指向系统自身的 LLVM 版本，导致 `gold` 在不报错的情况下用错误版本的插件链接 clang-12 bitcode 并改变输出。因此工作流显式将 `LD_LIBRARY_PATH` 设为 `clang/lib64`，并断言插件内嵌版本字符串包含 `clang version 12.0.5`。

**最近一次已验证的 CI 构建（[47570142227](https://github.com/seanspfe/crosshatch-droidspaces-kernel/actions/runs/47570142227)）：**
总耗时 `30m50s`，产出 `Image.lz4-dtb`（`24,363,404` 字节：其中 LZ4 压缩内核 `23,539,900` 字节 + 追加 DTB `823,504` 字节 `[v2.1, v2]`，原厂为 `21,116,786` 字节）、`vmlinux`（`426,971,384` 字节）、`kernel.release`（`4.9.337-gdf5cccf77f2a`）、`module_layout` CRC `0x809023bd`，且 `.ko` 数量为 `0`。

## 固定版本（Pin）

以下每一项均已在写入前核对过上游远端。若标签或分支发生漂移，构建会直接失败，而不是静默使用错误版本。

| 组件 | 固定版本 | 说明 |
|---|---|---|
| kernel | `lineage-22.2`（`df5cccf77f2a78959014d9b9206241a128691764`） | 本地完成验证且与原厂 `kernel.release` 一致的精确提交 |
| Droidspaces | `v6.6.0`（`cff50fa04d50472b607ba6822e8bf482b19cd427`） | 避免跟踪上游 `main` 导致运行间漂移 |
| clang | `clang-r416183b`，来自 `master-kernel-build-2021`（LineageOS 镜像 + AOSP 回退） | 见下文说明 |
| aarch64 gcc | `aarch64-linux-android-4.9` @ `android-12.1.0_r27`（AOSP） | `CROSS_COMPILE` |
| arm gcc | `arm-linux-androideabi-4.9` @ `android-12.1.0_r27`（AOSP） | `CROSS_COMPILE_ARM32` |

GCC 预编译工具链直接拉取自 `android.googlesource.com`，而非 LineageOS GitHub 镜像：LineageOS 镜像仅有分支、不存在 `android-12.1.0_r27` 标签，而 AOSP 上游拥有该标签（固定前已通过 `git ls-remote` 核实）。

## 关键实现说明

**使用 `b1c1_defconfig`，而非 `crosshatch_defconfig`。** `BoardConfigLineage.mk` 中配置的是 `TARGET_KERNEL_CONFIG=b1c1_defconfig`。

**同时构建并上传 `Image.lz4-dtb` 与 `Image.lz4`。** 当开启 `CONFIG_BUILD_ARM64_APPENDED_DTB_IMAGE=y` 且 `CONFIG_KERNEL_LZ4=y`（`b1c1_defconfig` 默认开启）时，`arch/arm64/Makefile` 会生成带追加 DTB 的 `Image.lz4-dtb`。`verify-image.py` 会校验 `Image.lz4-dtb`（包括 `[v2.1, v2]` DTB 顺序），同时构建产物也会保留未追加 DTB 的 `Image.lz4`，便于按 Pixel 3XL 的 v2 `boot.img` 格式（DTB 位于独立分区/头字段中）重新打包。

**必须导出 `CROSS_COMPILE_ARM32`。** 否则 32 位兼容 vDSO 构建会直接中止报错：`CROSS_COMPILE_ARM32 not defined or empty, the compat vDSO will not be built. Stop.`。

**`clang` 必须为 `r416183b`（Android 12 代际）。** 若改用 `r450784e`（clang 14），vDSO 汇编阶段会报错 `junk at end of line, first unrecognized character is "`。同时内核开启了 `CONFIG_LTO_CLANG=y` 与 `CONFIG_CFI_CLANG=y`，对 clang 具体版本较为敏感。

**Droidspaces 提供的 2 个非 GKI 补丁仅应用其中 1 个：**
- `01.fix_kernel_panic_in_xt_qtaguid.patch` —— 本内核树没有 `xt_qtaguid`，跳过属于正确行为，并非权宜绕过。
- `02.fix_restore cgroup file prefix handling .patch` —— 原补丁修改 `kernel/cgroup/cgroup.c`，而 4.9 内核树采用扁平路径 `kernel/cgroup.c`。工作流在 `git apply` 前先用 `sed` 改写路径；采用 `git apply` 而不是 `patch --forward || true`，以避免补丁失配时被静默跳过。

**必须显式关闭 `CONFIG_ANDROID_PARANOID_NETWORK`。** 它在 `net/Kconfig` 中为 `default y` 且未在 `b1c1_defconfig` 中显式写出，仅从 fragment 中省略无法将其关闭。`configs/droidspaces.fragment` 中保留了 `# CONFIG_ANDROID_PARANOID_NETWORK is not set`，确保 `olddefconfig` 后保持关闭；若其保持开启，容器将无法联网。

**设置 `CONFIG_QCA_CLD_WLAN=y` 并内联 `techpack/audio`（`=y`），而不是编为 `=m`。** 在开启 `CONFIG_MODVERSIONS=y` 且容器选项改变了 `module_layout` CRC 的前提下，保留模块化或依赖原厂 `/vendor/lib/modules/*.ko` 会在加载时因 CRC 校验失败而失效；全部内置可彻底消除 `.ko` 依赖。

**4.9 内核不存在 `CONFIG_NF_CONNTRACK_NETLINK` 与 `CONFIG_FW_LOADER_COMPRESS`。** 若写入 fragment，Kconfig 只会给出警告并丢弃，因此配置门禁不能对它们做“必须存在”的断言。

**`CONFIG_NETFILTER_XT_TARGET_MASQUERADE` 在本 4.9 内核树中同样不存在。** 已遍历检查 `lineage-22.2` 全部 1416 个 Kconfig 文件：树中仅存在 `NF_NAT_MASQUERADE_IPV4`、`IP_NF_TARGET_MASQUERADE`、`NF_NAT_MASQUERADE_IPV6` 与 `IP6_NF_TARGET_MASQUERADE`。`XT_TARGET_` 名称源自 5.x/6.x 新内核，很容易从新版本文档误抄。`configs/droidspaces.fragment` 已改用 `CONFIG_IP_NF_TARGET_MASQUERADE=y` 与 `CONFIG_IP6_NF_TARGET_MASQUERADE=y`（自动拉起 `NF_NAT_MASQUERADE_IPV4` / `NF_NAT_MASQUERADE_IPV6`），同时配置门禁显式断言 `NETFILTER_XT_TARGET_MASQUERADE` **必须不存在**，防止后续改动误引入无效符号。

## 配置门禁

`scripts/verify-config.sh` 在 `olddefconfig` 之后执行，校验合并后的 `.config` 是否真正保留了容器内核所需全部选项（IPC、命名空间、seccomp、cgroup、设备/文件系统、netfilter/NAT/NAT66、macvlan）、内置 WiFi、显式关闭的 `ANDROID_PARANOID_NETWORK`、镜像格式、LTO/CFI/SCS 以及 3 个“在 4.9 中必须不存在”的符号（共 **77 项检查**）。

一次绿色编译本身并不能证明关键配置在 `olddefconfig` 后依然生效（尤其是 `default y` 选项无法靠省略关闭）。设置该门禁就是为了防止编出“能开机但跑不起容器”的镜像。

## 使用方法

在 GitHub 仓库页面进入 Actions → **`build-crosshatch-droidspaces-kernel`** → *Run workflow*。

该工作流会在推送至 `main` 分支以及手动触发（`workflow_dispatch`）时运行。在 GitHub Actions（`ubuntu-22.04`，并在 `/mnt` 上挂载最多 24 GB swap 供 LTO 链接使用）上单次耗时约 **30 分钟**。

构建输出：

- **工作流 Artifact（`Image.lz4-dtb-crosshatch`）**：每次运行均会上传（`if: always()`，保留 90 天），包含 `Image.lz4`、`Image.lz4-dtb`、`build.config`（从 `.config` 重命名而来，避免 `actions/upload-artifact` 默认跳过点文件）、`Module.symvers`、`kernel.release`、`sha256sum.txt`、`clang-version.txt` 与 `kernel-rev.txt`。单片构建下 `.ko` 数量为 `0`。
- **GitHub Release（需手动开启）**：仅在手动触发 `workflow_dispatch` 且勾选 `publish_release=true` 时创建，Tag 为 `${kernel.release}-droidspaces-${GITHUB_RUN_NUMBER}`。由于 Artifact 仅保留 90 天，Release 用于长期归档经过验证的构建。

运行日志会完整记录解析后的内核提交号、实际使用的 clang 版本、vermagic、`struct module` 相关配置输入、`module_layout` CRC、DTB 顺序与大小、产物大小、`vmlinux` 大小、`.ko` 数量（`0`）以及 sha256 校验值。

## How to 刷机（Pixel 3XL crosshatch）

前提：bootloader 已解锁。从
[Releases](https://github.com/seanspfe/crosshatch-droidspaces-kernel/releases)
下载 `flash-boot-v3.img`（或更新版本），并与 `SHA256SUMS` 核对 SHA-256。
本流程只写 `boot` 分区，不动 system/vendor/数据分区，bootloader 保持解锁，
因此任何刷写失误都可以恢复。

### 1. 先安全试用（临时启动，不写入任何分区）

```bash
adb reboot bootloader
fastboot devices                      # 确认设备可见
fastboot boot flash-boot-v3.img       # 从内存启动一次，不写分区
```

任何时候重启手机都会回到之前刷入的内核。

### 2. 开机后验证

```bash
adb shell uname -r                    # 期望: 4.9.337-gdf5cccf77f2a
adb shell su -c id                    # 期望 uid=0（Magisk root）
adb shell cat /proc/cgroups           # cpu/cpuset/blkio/memory/devices/pids/net_prio 应 enabled
```

再手动确认 WiFi、触摸、声音（听筒+话筒），并在 Droidspaces App 里启动一次容器。

### 3. 验证无误后永久刷入

```bash
adb reboot bootloader
fastboot flash boot flash-boot-v3.img
fastboot reboot
```

### 回退

始终保留一份原厂 boot 备份（含 Magisk）。出现任何异常（包括 bootloop）时：

```bash
adb reboot bootloader                 # 无法开机时：长按 电源+音量下 进入 fastboot
fastboot flash boot boot-backup-magisk.img
fastboot reboot
```

使用本镜像期间**不要**重新锁定 bootloader，也不要使用 `--slot=all` 刷写。
## 校验门禁（Gates）

由于 LTO 链接阶段耗时最长，而错误配置或错误 vermagic 会令最终产物彻底无效，因此所有低成本校验均安排在编译之前执行：

| 步骤 | 拦截内容 |
|---|---|
| `Inline techpack audio drivers (monolithic build)` | 检查 `kernel/techpack/audio/config/b1c1auto.conf` 是否仍有残留的 `=m` |
| `Keep tree clean without moving HEAD` | 检查是否存在未提交改动导致 vermagic 出现 `-dirty` |
| `Configure` | 未解析的 Kconfig 选项或缺失 `LLVMgold.so` |
| `Assert kernel config` | 缺失容器特性、LTO/CFI/SCS 被关闭、符号被静默丢弃或误引入无效符号（77 项检查） |
| `Assert vermagic` | 出现 `-dirty` 后缀或 `HEAD` 偏离 `KERNEL_COMMIT`（`4.9.337-gdf5cccf77f2a`） |
| `Build` | 编译、汇编或 LTO/CFI 链接阶段失败 |
| `Verify artifact` | DTB 顺序（`[v2.1, v2]`）、vermagic、`module_layout` CRC 存在性与警告检查、镜像体积范围（`19,500,000..29,000,000` 字节） |
| `Verify zero loadable modules` | 单片构建中意外产出 `.ko` 文件 |

`scripts/verify-image.py` 负责校验最终产物：默认情况下，一旦 `module_layout` CRC 与原厂不符就会以退出码 1 失败；在当前单片构建工作流中传入了 `--allow-crc-mismatch`，使 CRC 差异（`0x809023bd` vs `0xacc7b7a2`）输出为 `WARN:`，而缺少 `module_layout`、缺少 `Module.symvers`、DTB 顺序错误或带 `-dirty` 的版本号仍会以退出码 1 中止构建。

vermagic 直接从 `kernel.release` 读取，而不是在镜像文件中搜索字符串：`VERMAGIC_STRING` 属于模块属性（`include/linux/vermagic.h: MODULE_INFO(vermagic, VERMAGIC_STRING)`），且 `Image.lz4-dtb` 中的内核本体经过 LZ4 压缩，在镜像中直接搜索要么命中无关字符串（`linux_banner` 同样以 `UTS_RELEASE` 开头），要么根本搜不到。DTB 校验则直接读取镜像末尾，因为 DTB 是未压缩追加在镜像后的。

`module_layout` CRC 读取自 `Module.symvers`，由 modpost 按 `0x%08x\t<name>\t<module>\t<export>` 格式输出（`scripts/mod/modpost.c:2408`）。

## 补充说明

- 本内核仓库为裸内核源码树，不含 `build/build.sh`，因此工作流直接调用 `make`，而不是 AOSP 的封装脚本。
- 虽然配置中启用了 `CONFIG_BUILD_ARM64_DT_OVERLAY=y`，但未启用 `CONFIG_BUILD_ARM64_APPLY_DTBO`，因此默认构建目标不包含 `dtbo.img`，工作流也不会构建或收集它。
