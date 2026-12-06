# crosshatch-droidspaces-kernel

[English](README.md)

Pixel 3XL（`crosshatch` / `b1c1`）内核，集成 Droidspaces 非 GKI 补丁，GitHub Actions 可复现构建。

- 内核：[LineageOS/android_kernel_google_msm-4.9](https://github.com/LineageOS/android_kernel_google_msm-4.9) `lineage-22.2`，固定 `df5cccf77f2a`（4.9.337）
- Droidspaces 补丁：`v6.6.0`（`cff50fa0`）
- 工具链：`clang-r416183b` + AOSP 4.9 gcc

## 免责声明

非官方构建，按原样提供，刷机风险自担。Droidspaces 容器特性会改变 `module_layout` CRC，
原厂 `/vendor/lib/modules/*.ko` 无法加载，因此 WiFi 与音频已直接编入内核。
刷机前务必备份可用的 boot 镜像。技术细节见 `configs/` 与 `.github/workflows/`。

## 构建

Actions → **build-crosshatch-droidspaces-kernel** → *Run workflow*（约 30 分钟）。
推送 `main` 或手动触发均可；勾选 `publish_release=true` 才发布 Release。
所有版本固定在构建时校验，上游漂移会直接失败，不会静默通过。

产物：`Image.lz4`、`Image.lz4-dtb`、`build.config`、`Module.symvers`、
`kernel.release`、sha256。单片构建，**0 个 `.ko`**。

CI 门禁覆盖：配置断言（`olddefconfig` 后 77 项）、vermagic（无 `-dirty`、HEAD 匹配固定提交）、
镜像结构（DTB 顺序 `[v2.1, v2]`、体积、`module_layout` CRC 存在性）、零 `.ko`。
完整清单见 workflow 文件。

## 刷机

需解锁 bootloader。从 [Releases](https://github.com/seanspfe/crosshatch-droidspaces-kernel/releases)
下载 `flash-boot-v*.img` 并核对 SHA-256。只写 `boot` 分区；临时启动不写入任何分区，重启即恢复原内核。

```bash
# 1. 临时启动（不写分区）
adb reboot bootloader
fastboot boot flash-boot-v3.img

# 2. 开机验证
adb shell uname -r                   # 4.9.337-gdf5cccf77f2a
adb shell su -c id                   # uid=0
adb shell cat /proc/cgroups

# 3. 确认无误后永久刷入
adb reboot bootloader
fastboot flash boot flash-boot-v3.img
fastboot reboot

# 回退（包括 bootloop；无法开机时长按 电源+音量下 进 fastboot）
fastboot flash boot boot-backup-magisk.img
fastboot reboot
```

不要重新锁定 bootloader，不要使用 `--slot=all`。

