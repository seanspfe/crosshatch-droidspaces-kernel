#!/usr/bin/env bash
#
# Assert the merged .config really carries what a Droidspaces container kernel
# needs on this tree.
#
# olddefconfig silently drops symbols that do not exist or whose dependencies
# are unmet, and the build still succeeds with a kernel that boots but cannot
# run containers. Every requirement is checked here instead of being trusted.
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

require_y() {
	if grep -qx "CONFIG_$1=y" "$config"; then
		pass "CONFIG_$1=y"
	else
		fail "CONFIG_$1 is not =y"
	fi
}

echo "== IPC"
for s in SYSCTL SYSVIPC POSIX_MQUEUE; do require_y "$s"; done

echo "== namespaces (fatal if missing)"
for s in NAMESPACES PID_NS UTS_NS IPC_NS NET_NS USER_NS; do require_y "$s"; done

echo "== seccomp"
for s in SECCOMP SECCOMP_FILTER; do require_y "$s"; done

echo "== cgroups"
for s in CGROUPS CGROUP_DEVICE CGROUP_SCHED FAIR_GROUP_SCHED CGROUP_FREEZER \
         CGROUP_NET_PRIO MEMCG MEMCG_SWAP CFS_BANDWIDTH CGROUP_PIDS CGROUP_CPUACCT
do
	require_y "$s"
done

echo "== device / filesystems"
for s in DEVTMPFS DEVTMPFS_MOUNT OVERLAY_FS TMPFS_POSIX_ACL TMPFS_XATTR \
         BLK_DEV_LOOP EXT4_FS FUSE_FS TUN
do
	require_y "$s"
done

echo "== firmware loading"
for s in FW_LOADER FW_LOADER_USER_HELPER; do require_y "$s"; done

echo "== network isolation (NAT / none modes)"
for s in VETH BRIDGE NETFILTER BRIDGE_NETFILTER NETFILTER_ADVANCED NF_CONNTRACK \
         IP_NF_IPTABLES IP_NF_FILTER NF_NAT NF_TABLES IP_NF_TARGET_MASQUERADE \
         NETFILTER_XT_TARGET_TCPMSS NETFILTER_XT_MATCH_ADDRTYPE NF_NAT_REDIRECT \
         IP_ADVANCED_ROUTER IP_MULTIPLE_TABLES
do
	require_y "$s"
done

echo "== legacy IPv4 NAT (4.9 still uses these)"
for s in NF_CONNTRACK_IPV4 NF_NAT_IPV4 IP_NF_NAT; do require_y "$s"; done

echo "== IPv6 and NAT66"
for s in IPV6 IPV6_MULTIPLE_TABLES IP6_NF_IPTABLES IP6_NF_FILTER IP6_NF_MANGLE \
         IP6_NF_NAT IP6_NF_TARGET_MASQUERADE NF_CONNTRACK_IPV6 NF_NAT_IPV6
do
	require_y "$s"
done

echo "== macvlan"
require_y MACVLAN

echo "== WiFi built in, not modular"
# CONFIG_MODVERSIONS=y means a stale /vendor/lib/modules/wlan.ko would fail its
# CRC check against this kernel. Building the driver in avoids loading it.
if grep -qx 'CONFIG_QCA_CLD_WLAN=y' "$config"; then
	pass "CONFIG_QCA_CLD_WLAN=y"
elif grep -qx 'CONFIG_QCA_CLD_WLAN=m' "$config"; then
	fail "CONFIG_QCA_CLD_WLAN=m (stale wlan.ko would fail the MODVERSIONS CRC check)"
else
	fail "CONFIG_QCA_CLD_WLAN missing from .config"
fi

echo "== ANDROID_PARANOID_NETWORK must be explicitly disabled"
# It is `default y` in net/Kconfig and absent from b1c1_defconfig, so leaving it
# out of the fragment does not turn it off. All three outcomes are distinct:
# a stale =y, the line vanishing entirely, and the correct explicit disable.
if grep -qx '# CONFIG_ANDROID_PARANOID_NETWORK is not set' "$config"; then
	pass "CONFIG_ANDROID_PARANOID_NETWORK is not set"
elif grep -qx 'CONFIG_ANDROID_PARANOID_NETWORK=y' "$config"; then
	fail "CONFIG_ANDROID_PARANOID_NETWORK=y (containers would have no network)"
else
	fail "CONFIG_ANDROID_PARANOID_NETWORK missing entirely (must appear as an explicit 'is not set' line)"
fi

echo "== image format"
for s in BUILD_ARM64_APPENDED_DTB_IMAGE KERNEL_LZ4 MODVERSIONS; do
	require_y "$s"
done

# LTO stays OFF on this tree. clang r416183b's LTO backend re-assembles the
# bpi.S "smc #0" inline asm without the +el3 feature and gold aborts with
# "instruction requires: el3". LD=ld.lld is not an option either: this tree's
# Makefile hard-requires gold >= 1.12.
# The trade-off is that CFI_CLANG (which depends on LTO_CLANG) is off too, so
# this image is less hardened than the stock LineageOS one. Container features
# are unaffected.
for s in LTO_CLANG LTO LTO_CLANG_FULL LTO_CLANG_THIN CFI_CLANG; do
	if grep -qx "CONFIG_$s=y" "$config"; then
		fail "CONFIG_$s=y (clang12+gold cannot link this tree with LTO)"
	else
		pass "CONFIG_$s is off"
	fi
done
require_y LTO_NONE

# SHADOW_CALL_STACK is a member of the "Return-oriented programming (ROP)
# protection" choice, not a standalone bool, and b1c1_defconfig selects it.
# A choice member cannot be deselected by writing "# ... is not set" -- the
# choice needs a different winning member. ROP_PROTECTION_NONE is that member,
# and it is the choice's own default, so assert on it rather than on the
# member it replaces.
if grep -qx 'CONFIG_ROP_PROTECTION_NONE=y' "$config"; then
	pass "CONFIG_ROP_PROTECTION_NONE=y (ROP choice resolved to None)"
else
	fail "CONFIG_ROP_PROTECTION_NONE is not =y; the ROP choice would keep SHADOW_CALL_STACK"
fi
if grep -qx 'CONFIG_SHADOW_CALL_STACK=y' "$config"; then
	fail "CONFIG_SHADOW_CALL_STACK=y (expected the ROP choice to be None)"
else
	pass "CONFIG_SHADOW_CALL_STACK is off"
fi

echo "== symbols that do not exist in 4.9 (must be absent)"
# Written down because they are easy to copy in from a 5.x/6.x guide. Kconfig
# drops them with a warning rather than failing, so a silent drop would leave a
# fragment that looks right but configures nothing.
for s in NETFILTER_XT_TARGET_MASQUERADE NF_CONNTRACK_NETLINK FW_LOADER_COMPRESS; do
	if grep -q "CONFIG_$s" "$config"; then
		fail "CONFIG_$s present in .config but does not exist in this 4.9 tree"
	else
		pass "CONFIG_$s absent (correct for 4.9)"
	fi
done

printf '\n%s checks, %s failed\n' "$checks" "$failures"
if [ "$failures" -ne 0 ]; then
	echo "error: the resolved config does not match the container-kernel specification" >&2
	exit 1
fi
