#!/usr/bin/env python3
"""Verify the produced Image.lz4-dtb matches what LineageOS ships for crosshatch.

Checks the two properties that a green build does not prove:

  * appended-DTB order  -- must be v2.1 then v2, same as the official boot.img
  * vermagic            -- must equal the official string, otherwise every
                           module in /vendor/lib/modules is refused at load time

usage: verify-image.py <Image.lz4-dtb>
"""
import sys

FDT_MAGIC = b"\xd0\x0d\xfe\xed"
EXPECTED_VERMAGIC = b"4.9.337-gdf5cccf77f2a SMP preempt mod_unload modversions aarch64"
EXPECTED_ORDER = ["v2.1", "v2"]


def check_dtb_order(raw):
    start = raw.find(FDT_MAGIC)
    if start < 0:
        sys.exit("FAIL: no appended DTB found in the image")

    order = []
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
        off += total

    print(f"appended DTB order: {order}")
    if order != EXPECTED_ORDER:
        sys.exit(f"FAIL: DTB order {order}, expected {EXPECTED_ORDER}")
    print("  ok   DTB order matches the official image")


def check_vermagic(raw):
    idx = raw.find(b"4.9.337")
    while idx != -1:
        seg = raw[idx:idx + len(EXPECTED_VERMAGIC) + 32].split(b"\x00")[0]
        if seg.startswith(b"4.9.337"):
            print("vermagic:", seg.decode("utf-8", "replace"))
            if seg != EXPECTED_VERMAGIC:
                sys.exit(
                    "FAIL: vermagic mismatch\n"
                    f"  want: {EXPECTED_VERMAGIC.decode()}\n"
                    f"  got : {seg.decode('utf-8', 'replace')}\n"
                    "A '-dirty' suffix means the kernel tree had uncommitted\n"
                    "changes at build time. Commit them before building."
                )
            print("  ok   vermagic matches the official kernel")
            return
        idx = raw.find(b"4.9.337", idx + 1)
    sys.exit("FAIL: vermagic string not found in the image")


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: verify-image.py <Image.lz4-dtb>")
    raw = open(sys.argv[1], "rb").read()
    print(f"image size: {len(raw)} bytes")
    check_dtb_order(raw)
    check_vermagic(raw)
    print("image verification passed")


if __name__ == "__main__":
    main()
