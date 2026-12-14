#!/usr/bin/env python3
"""
Apply a Jay's Magic Patcher (.jmp) file to an XBE binary.

Usage: python3 apply_jmp.py <input.xbe> <patch.jmp> <output.xbe>
       python3 apply_jmp.py --dry-run <patch.jmp>
"""

import sys
import hashlib
import argparse


EXPECTED_SHA256 = "eceb4aa071ce9b883566decd70c9ff3c3853003a0bbb4099972232c4edbdb87c"


def parse_jmp(path):
    """Parse a .jmp file and return a list of (offset, data) tuples."""
    hunks = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line and ":" not in line:
                continue
            if ":" not in line:
                raise ValueError(f"Line {lineno}: invalid format (expected OFFSET:HEX)")
            offset_str, hex_str = line.split(":", 1)
            offset_str = offset_str.strip()
            hex_str = hex_str.strip()
            if not offset_str.startswith("0x"):
                raise ValueError(f"Line {lineno}: offset must start with 0x")
            try:
                offset = int(offset_str, 16)
            except ValueError:
                raise ValueError(f"Line {lineno}: invalid hex offset")
            if len(hex_str) % 2 != 0:
                raise ValueError(f"Line {lineno}: hex string has odd length")
            try:
                data = bytes.fromhex(hex_str)
            except ValueError:
                raise ValueError(f"Line {lineno}: invalid hex bytes")
            hunks.append((offset, data))
    return hunks


def check_overlaps(hunks):
    """Check for overlapping hunks."""
    hunks_sorted = sorted(hunks, key=lambda x: x[0])
    for i in range(len(hunks_sorted) - 1):
        off1, data1 = hunks_sorted[i]
        off2, data2 = hunks_sorted[i + 1]
        if off1 + len(data1) > off2:
            raise ValueError(f"Overlapping hunks at 0x{off1:x} (len {len(data1)}) and 0x{off2:x}")


def check_bounds(hunks, file_size):
    """Check that all hunks lie within the file."""
    for offset, data in hunks:
        if offset + len(data) > file_size:
            raise ValueError(f"Hunk at 0x{offset:x} (len {len(data)}) exceeds file size {file_size}")


def apply_patch(input_path, output_path, hunks, any_sha=False):
    """Apply the patch and write the output file. Return count of actually changed bytes."""
    with open(input_path, "rb") as f:
        original = f.read()

    if not any_sha:
        sha = hashlib.sha256(original).hexdigest()
        if sha != EXPECTED_SHA256:
            print(f"Error: input SHA-256 mismatch (got {sha}, expected {EXPECTED_SHA256})")
            print("Use --any-sha to bypass this check")
            sys.exit(1)

    if input_path == output_path:
        print("Error: output path must differ from input path")
        sys.exit(1)

    data = bytearray(original)
    for offset, patch_data in hunks:
        data[offset:offset + len(patch_data)] = patch_data

    with open(output_path, "wb") as f:
        f.write(data)

    changed = sum(1 for a, b in zip(original, data) if a != b)
    return changed


def main():
    parser = argparse.ArgumentParser(description="Apply .jmp patch to XBE")
    parser.add_argument("input", nargs="?", help="Input XBE file")
    parser.add_argument("patch", help="Patch .jmp file")
    parser.add_argument("output", nargs="?", help="Output XBE file")
    parser.add_argument("--any-sha", action="store_true", help="Skip SHA-256 verification")
    parser.add_argument("--dry-run", action="store_true", help="Parse and print hunks only")
    args = parser.parse_args()

    if args.dry_run:
        if not args.patch:
            parser.error("--dry-run requires a patch file")
        hunks = parse_jmp(args.patch)
        print(f"Parsed {len(hunks)} hunk(s):")
        total = 0
        for offset, data in hunks:
            print(f"  0x{offset:x}: {len(data)} byte(s) = {data.hex()}")
            total += len(data)
        print(f"Total declared bytes: {total}")
        return 0

    if not args.input or not args.output:
        parser.error("input and output required unless --dry-run")

    hunks = parse_jmp(args.patch)
    check_overlaps(hunks)

    with open(args.input, "rb") as f:
        file_size = len(f.read())
    check_bounds(hunks, file_size)

    changed = apply_patch(args.input, args.output, hunks, args.any_sha)

    print(f"Applied {len(hunks)} hunk(s), {changed} byte(s) changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())