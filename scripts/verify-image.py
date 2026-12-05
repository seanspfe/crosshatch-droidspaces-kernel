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
    # "4.9.337" appears in several unrelated strings inside the image, most
    # notably linux_banner:
    #   Linux version 4.9.337-gdf5cccf77f2a (runner@fv-az123) (clang ...) #1 SMP ...
    # Taking the first hit and reading a NUL-terminated run picks up that banner
    # and reports a bogus mismatch. The vermagic string is the one that ends in
    # the module ABI tail, so require that tail rather than just the prefix.
    idx = raw.find(EXPECTED_VERMAGIC)
    if idx == -1:
        # The exact expected string is absent. Show the closest real vermagic
        # rather than linux_banner: look for the ABI tail that only the vermagic
        # string carries.
        tail = b" SMP preempt mod_unload modversions aarch64"
        cand = raw.find(tail)
        if cand != -1:
            start = max(0, cand - 80)
            seg = raw[start:cand + len(tail)]
            # Walk back to the start of the version token.
            v = seg.rfind(b"4.9.337")
            if v != -1:
                seg = seg[v:]
            sys.exit(
                "FAIL: vermagic mismatch\n"
                f"  want: {EXPECTED_VERMAGIC.decode()}\n"
                f"  got : {seg.decode('utf-8', 'replace')}\n"
                "A '-dirty' suffix means the kernel tree had uncommitted\n"
                "changes at build time. Commit them before building."
            )
        sys.exit("FAIL: no vermagic string (ABI tail) found in the image")
    print("vermagic:", EXPECTED_VERMAGIC.decode())
    print("  ok   vermagic matches the official kernel")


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
