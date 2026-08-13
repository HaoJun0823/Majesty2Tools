#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_tuv.py - minimal teaching version of the TUV atlas generator

This is the small, easy-to-read counterpart of make_font.py. It renders every
character of a string into a single atlas image, records each glyph's rectangle,
and writes a byte-compatible TUVTXT file.

Original .tuv format (verified byte-level with xxd on real game files):
    TUVTXT\r\n
    TUVCOUNT <n>\r\n
    TUVBASE <width> <height>\r\n
    <x0>\t<y0>\t<x1>\t<y1>\r\n      <- one line per glyph, TAB-separated, CRLF

Coordinates are atlas pixels: x0,y0 = top-left corner, x1,y1 = bottom-right corner
(exclusive). The engine normalizes them by TUVBASE to get UV coordinates.

Usage:
    python gen_tuv.py --chars "王权金币：100" --font C:/Windows/Fonts/simhei.ttf \
                      --size 24 --atlas 256 256 --out ./out

Outputs: <out>/demo.dds (uncompressed A8R8G8B8) / demo.tuv / demo.png (preview)
"""
import argparse
import os
import struct

from PIL import Image, ImageDraw, ImageFont


def write_dds(path, img):
    """Write a PIL RGBA image as an uncompressed A8R8G8B8 DDS (128-byte standard header)."""
    w, h = img.size
    data = img.tobytes()  # R,G,B,A per pixel
    bgra = bytearray(len(data))
    for i in range(0, len(data), 4):
        r, g, b, a = data[i], data[i + 1], data[i + 2], data[i + 3]
        bgra[i], bgra[i + 1], bgra[i + 2], bgra[i + 3] = b, g, r, a
    header = struct.pack(
        "<4s7I11I4I4I5I",
        b"DDS ", 124, 0x00001007,
        h, w, w * h * 4, 0, 0,
        *(0 for _ in range(11)),
        32, 0x00000041, 0, 32,
        0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
        0x00001000, 0, 0, 0, 0,
    )
    with open(path, "wb") as f:
        f.write(header)
        f.write(bytes(bgra))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chars", required=True, help="string of characters to bake")
    ap.add_argument("--font", required=True, help="font file path")
    ap.add_argument("--size", type=int, default=24, help="font size px")
    ap.add_argument("--atlas", nargs=2, type=int, default=[256, 256], help="atlas WxH")
    ap.add_argument("--out", required=True, help="output directory")
    args = ap.parse_args()

    # deduplicate and sort by code point (row order must be stable)
    chars = sorted(set(args.chars))
    atlas_w, atlas_h = args.atlas
    font = ImageFont.truetype(args.font, args.size)

    atlas = Image.new("RGBA", (atlas_w, atlas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(atlas)

    pad = 1  # 1px margin so neighboring glyphs don't bleed when sampled
    cx, cy, row_h = pad, pad, 0
    tuv_rows = []

    for ch in chars:
        bbox = font.getbbox(ch)  # (x0,y0,x1,y1) of the glyph bitmap
        gw, gh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if gw <= 0 or gh <= 0:
            gw, gh = 1, 1
        if cx + gw + pad > atlas_w:  # wrap to next row
            cx = pad
            cy += row_h + pad
            row_h = 0
        assert cy + gh + pad <= atlas_h, "atlas too small for all characters"

        draw.text((cx - bbox[0], cy - bbox[1]), ch, font=font, fill=(255, 255, 255, 255))
        tuv_rows.append((cx, cy, cx + gw, cy + gh))
        cx += gw + pad
        row_h = max(row_h, gh)

    os.makedirs(args.out, exist_ok=True)
    base = os.path.join(args.out, "demo")

    write_dds(base + ".dds", atlas)
    atlas.save(base + ".png")

    # TUVTXT: TAB separators + CRLF line endings, exactly like the originals
    lines = ["TUVTXT", f"TUVCOUNT {len(tuv_rows)}", f"TUVBASE {atlas_w} {atlas_h}"]
    lines += ["\t".join(map(str, r)) for r in tuv_rows]
    with open(base + ".tuv", "w", newline="") as f:
        f.write("\r\n".join(lines) + "\r\n")

    print(f"chars: {len(chars)}  atlas: {atlas_w}x{atlas_h}")
    print(f"wrote: {base}.dds / {base}.tuv / {base}.png")
    for ln in lines[:5]:
        print("  " + repr(ln))


if __name__ == "__main__":
    main()
