#!/usr/bin/env bash
#
# Assert the merged .config really carries what this kernel is supposed to have.
#
# A seed config can be silently pruned by olddefconfig (a symbol that no longer
# exists, a dependency that is not met), and the build would still succeed with
# a kernel that boots but cannot run containers. Every requirement is checked
# here instead of being trusted.
#
# usage: verify-config.sh <path-to-.config>
#
set -euo pipefail

config=${1:?usage: verify-config.sh <path-to-.config>}
[ -r "$config" ] || { echo "error: $config is missing or unreadable" >&2; exit 1; }

failures=0
checks=0
pass() { checks=$((checks + 1)); printf '  ok   %s\n' "$1"; }
fail() { checks=$((checks + 1)); failures=$((failures + 1)); printf '  FAIL %s\n' "$1"; }

echo "== container support (namespaces, cgroups, seccomp, fs)"
for sym in \
	CONFIG_PID_NS CONFIG_IPC_NS CONFIG_UTS_NS CONFIG_NET_NS CONFIG_USER_NS \
	CONFIG_SYSVIPC CONFIG_POSIX_MQUEUE \
	CONFIG_DEVTMPFS CONFIG_DEVTMPFS_MOUNT \
	CONFIG_CGROUP_DEVICE CONFIG_CGROUP_PIDS CONFIG_CFS_BANDWIDTH \
	CONFIG_FAIR_GROUP_SCHED CONFIG_MEMCG CONFIG_MEMCG_SWAP \
	CONFIG_SECCOMP_FILTER \
	CONFIG_OVERLAY_FS CONFIG_TMPFS_XATTR CONFIG_TMPFS_POSIX_ACL \
	CONFIG_NF_TABLES CONFIG_NF_NAT_REDIRECT CONFIG_IP6_NF_NAT \
	CONFIG_IP6_NF_TARGET_MASQUERADE CONFIG_MACVLAN
do
	if grep -qx "${sym}=y" "$config"; then pass "$sym=y"; else fail "$sym is not =y"; fi
done

# ANDROID_PARANOID_NETWORK defaults to y. It must be explicitly off, not merely
# absent, otherwise containers come up with no network at all.
echo "== ANDROID_PARANOID_NETWORK must be explicitly disabled"
if grep -qx '# CONFIG_ANDROID_PARANOID_NETWORK is not set' "$config"; then
	pass "CONFIG_ANDROID_PARANOID_NETWORK is not set"
elif grep -qx 'CONFIG_ANDROID_PARANOID_NETWORK=y' "$config"; then
	fail "CONFIG_ANDROID_PARANOID_NETWORK=y (containers would have no network)"
else
	fail "CONFIG_ANDROID_PARANOID_NETWORK missing entirely from .config (must appear as an explicit 'is not set' line)"
fi

# WiFi must be built in, not a module: CONFIG_MODVERSIONS=y means the stock
# /vendor/lib/modules/wlan.ko would fail its CRC check against a new kernel.
echo "== QCA_CLD_WLAN built in, not modular"
if grep -qx 'CONFIG_QCA_CLD_WLAN=y' "$config"; then
	pass "CONFIG_QCA_CLD_WLAN=y"
elif grep -qx 'CONFIG_QCA_CLD_WLAN=m' "$config"; then
	fail "CONFIG_QCA_CLD_WLAN=m (stale wlan.ko would fail MODVERSIONS CRC check)"
else
	fail "CONFIG_QCA_CLD_WLAN missing from .config"
fi

# Image format: the tree appends the DTB to the compressed image, and the
# LineageOS board config names the artifact Image.lz4-dtb.
echo "== image format"
for sym in CONFIG_BUILD_ARM64_APPENDED_DTB_IMAGE CONFIG_KERNEL_LZ4 CONFIG_MODVERSIONS; do
	if grep -qx "${sym}=y" "$config"; then pass "$sym=y"; else fail "$sym is not =y"; fi
done

# LTO + CFI are what make this tree sensitive to the exact clang revision.
echo "== LTO / CFI (why clang must be r416183b)"
for sym in CONFIG_LTO_CLANG CONFIG_CFI_CLANG; do
	if grep -qx "${sym}=y" "$config"; then pass "$sym=y"; else fail "$sym is not =y"; fi
done

# These two do not exist in 4.9. If either somehow appears, the fragment was
# taken from a newer kernel and something is wrong upstream.
echo "== symbols that must NOT be present (4.9 has no such options)"
for sym in CONFIG_NF_CONNTRACK_NETLINK CONFIG_FW_LOADER_COMPRESS; do
	if grep -q "$sym" "$config"; then
		fail "$sym present in .config but does not exist in 4.9"
	else
		pass "$sym absent (correct for 4.9)"
	fi
done

printf '\n%s checks, %s failed\n' "$checks" "$failures"
if [ "$failures" -ne 0 ]; then
	echo "error: the resolved config does not match the container-kernel specification" >&2
	exit 1
fi
