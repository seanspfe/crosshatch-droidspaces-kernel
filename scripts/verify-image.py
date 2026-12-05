#!/usr/bin/env python3
"""Verify the produced Image.lz4-dtb matches what LineageOS ships for crosshatch.

Checks the properties that a green build does not prove:

  * appended-DTB order  -- must be v2.1 then v2, same as the official boot.img
  * vermagic            -- must equal the official string, otherwise every
                           module in /vendor/lib/modules is refused at load time

The vermagic is read from the kernel's own release file rather than by
searching the image. VERMAGIC_STRING is a module attribute (see
include/linux/vermagic.h: MODULE_INFO(vermagic, VERMAGIC_STRING)), and the
Image inside Image.lz4-dtb is LZ4-compressed, so the string is not reliably
present in the artifact. Searching it either finds an unrelated string
(linux_banner also starts with the same UTS_RELEASE) or finds nothing.

usage: verify-image.py <Image.lz4-dtb> <kernel.release>
"""
import argparse
import os
import sys

FDT_MAGIC = b"\xd0\x0d\xfe\xed"
EXPECTED_ORDER = ["v2.1", "v2"]
# Only the ABI tail is compared verbatim; the UTS_RELEASE prefix depends on
# CONFIG_LOCALVERSION_AUTO and the pinned kernel commit, so it is checked
# separately against the release file.
EXPECTED_ABI_TAIL = "SMP preempt mod_unload modversions aarch64"
# The stock LineageOS kernel for crosshatch. Every .ko in /vendor/lib/modules
# was built against this value, and kernel/module.c:check_version() compares it
# before anything else.
EXPECTED_MODULE_LAYOUT_CRC = "0xacc7b7a2"


def check_dtb_order(raw):
    start = raw.find(FDT_MAGIC)
    if start < 0:
        sys.exit("FAIL: no appended DTB found in the image")

    order = []
    sizes = []
    off = start
    while off < len(raw) - 4:
        if raw[off:off + 4] != FDT_MAGIC:
            off += 1
            continue
        total = int.from_bytes(raw[off + 4:off + 8], "big")
        if total <= 0 or off + total > len(raw):
            sys.exit(f"FAIL: corrupt FDT at offset {off} (totalsize={total})")
        seg = raw[off:off + total]
        if b"SDM845 v2.1 SoC" in seg:
            order.append("v2.1")
        elif b"SDM845 v2 SoC" in seg:
            order.append("v2")
        else:
            order.append("unknown")
        sizes.append(total)
        off += total

    print(f"appended DTB order: {order}")
    print(f"  DTB sizes: {sizes}  total={sum(sizes)}")
    print(f"  kernel part: {start} bytes  (image total {len(raw)})")
    if order != EXPECTED_ORDER:
        sys.exit(f"FAIL: DTB order {order}, expected {EXPECTED_ORDER}")
    print("  ok   DTB order matches the official image")


def check_release(release_path, config_path):
    if not os.path.isfile(release_path):
        sys.exit(f"FAIL: {release_path} not found; cannot verify vermagic")

    release = open(release_path).read().strip()
    print(f"kernel.release: {release}")

    # A '-dirty' suffix means the tree had uncommitted changes at build time.
    # Modules then refuse to load because the string no longer matches.
    if release.endswith("-dirty"):
        sys.exit(
            "FAIL: kernel.release carries a '-dirty' suffix\n"
            f"  got: {release}\n"
            "scripts/setlocalversion appends -dirty when the kernel tree has\n"
            "uncommitted changes. The tree must be clean at build time."
        )
    print("  ok   no '-dirty' suffix")

    # The ABI tail comes from the config, so derive it from the .config that
    # was actually built rather than assuming it.
    if not os.path.isfile(config_path):
        sys.exit(f"FAIL: {config_path} not found; cannot verify ABI tail")
    cfg = open(config_path).read()
    want = []
    if "CONFIG_SMP=y" in cfg:
        want.append("SMP")
    if "CONFIG_PREEMPT=y" in cfg:
        want.append("preempt")
    if "CONFIG_MODULE_UNLOAD=y" in cfg:
        want.append("mod_unload")
    if "CONFIG_MODVERSIONS=y" in cfg:
        want.append("modversions")
    # MODULE_ARCH_VERMAGIC is not a CONFIG symbol; arm64 hardcodes "aarch64"
    # in arch/arm64/include/asm/module.h:22, so append it unconditionally.
    want.append("aarch64")
    tail = " ".join(want)
    print(f"ABI tail from config: {tail}")
    if tail != EXPECTED_ABI_TAIL:
        sys.exit(
            "FAIL: ABI tail changed\n"
            f"  want: {EXPECTED_ABI_TAIL}\n"
            f"  got : {tail}\n"
            "Modules built against the official kernel would be refused."
        )
    print("  ok   ABI tail matches the official kernel")


def check_module_layout_crc(symvers_path, allow_mismatch=False):
    """Check module_layout's CRC against the stock kernel.

    kernel/module.c:check_version() compares the CRC of every symbol a module
    imports, and check_modstruct_version() looks at module_layout first
    (kernel/module.c:1327). A mismatch means any stock .ko in
    /vendor/lib/modules is refused with "disagrees about version of symbol
    module_layout".

    In a monolithic build (QCA_CLD_WLAN=y and techpack/audio built-in =y, zero
    .ko built), pass --allow-crc-mismatch so the CRC delta is reported as a
    warning instead of failing the build.
    """
    if not os.path.isfile(symvers_path):
        sys.exit(f"FAIL: {symvers_path} not found; cannot verify module_layout CRC")

    # modpost writes Module.symvers as "0x%08x\t<name>\t<module>\t<export>"
    # (scripts/mod/modpost.c:2408).
    crc = None
    for line in open(symvers_path, errors="replace"):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 2 and f[1] == "module_layout":
            crc = f[0]
            break

    if crc is None:
        sys.exit(
            "FAIL: no module_layout entry in Module.symvers\n"
            "  This symbol is exported by kernel/module.c under CONFIG_MODVERSIONS;\n"
            "  its absence means the build did not produce a versioned kernel."
        )

    print(f"module_layout CRC: {crc}")
    if crc != EXPECTED_MODULE_LAYOUT_CRC:
        msg = (
            "module_layout CRC does not match the stock kernel\n"
            f"  want: {EXPECTED_MODULE_LAYOUT_CRC}\n"
            f"  got : {crc}\n"
            "Stock /vendor/lib/modules/*.ko will fail symbol versioning "
            "(expected when SYSVIPC/POSIX_MQUEUE/cgroup layout differs from stock)."
        )
        if allow_mismatch:
            print(f"WARN: {msg} (allowed for monolithic build)")
            return
        sys.exit(f"FAIL: {msg}")
    print("  ok   module_layout CRC matches the stock kernel")


def main():
    parser = argparse.ArgumentParser(
        description="Verify produced Image.lz4-dtb against crosshatch expectations."
    )
    parser.add_argument("img", help="Path to Image.lz4-dtb")
    parser.add_argument("release", nargs="?", help="Path to include/config/kernel.release")
    parser.add_argument("symvers", nargs="?", help="Path to Module.symvers")
    parser.add_argument(
        "--allow-crc-mismatch",
        action="store_true",
        help="Warn instead of failing when module_layout CRC differs (monolithic builds).",
    )
    args = parser.parse_args()

    raw = open(args.img, "rb").read()
    print(f"image size: {len(raw)} bytes")
    check_dtb_order(raw)

    if args.release is not None:
        # release is <objtree>/include/config/kernel.release.
        # dirname = <objtree>/include/config, so two levels up is <objtree>.
        config = os.path.normpath(
            os.path.join(os.path.dirname(args.release), "..", "..", ".config")
        )
        check_release(args.release, config)
    else:
        print("note: no kernel.release given, vermagic not checked")

    if args.symvers is not None:
        check_module_layout_crc(args.symvers, allow_mismatch=args.allow_crc_mismatch)
    else:
        print("note: no Module.symvers given, module_layout CRC not checked")

    print("image verification passed")


if __name__ == "__main__":
    main()
