#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_font.py - Majesty 2 CJK glyph atlas + TUV generator (production version)

Usage:
    python make_font.py --txt all_text.txt --font C:/Windows/Fonts/simhei.ttf \
                        [--size 24] [--atlas 2048 2048] [--name cn] \
                        [--out ./out] [--dxt5] [--base 0] [--compact]

Inputs:
    --txt    plain-text file with ALL text that must be displayable
             (encoding auto-detected: UTF-8 / GB18030 / CP1252)
    --font   TTF/TTC CJK font (e.g. msyh.ttc, simhei.ttf, simsun.ttc)
Outputs (same directory):
    <name>.dds   glyph atlas (A8R8G8B8 uncompressed by default, DXT5/BC3 with --dxt5)
    <name>.tuv   TUVTXT coordinate table (TAB-separated, CRLF - byte-compatible with originals)
    <name>.png   dark-background preview for visual inspection (not used by the game)

TUV indexing modes (--base / --compact):
    The engine looks up "row N" for a character code. Default base=0: row N = code
    point N, unused code points get an empty slot (0 0 0 0). If reverse engineering
    proves the engine uses index = code - K, re-run with --base K (fast, no re-render).
    --compact emits only rows for characters that actually exist (only useful with a
    sparse engine mapping - generally not recommended).

See docs/TUV_FORMAT.md for the full format specification.
"""
import argparse
import os
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

# C0 control characters + DEL: never baked into the atlas
CTRL = set(range(0x00, 0x20)) | {0x7F}


def read_text(path):
    """Read a text file, auto-detecting encoding, stripping control chars."""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        sys.exit(f"[error] cannot decode {path} (tried UTF-8/GB18030/CP1252)")
    return "".join(ch for ch in text if ord(ch) not in CTRL)


def pick_chars(text):
    """Deduplicate and sort by code point (row order must be stable)."""
    return sorted(set(text))


def write_tuv(path, w, h, rows, base, compact):
    """rows: {code: (x0,y0,x1,y1)}. base mode: row N = code base+N; compact: only used chars."""
    if compact:
        lines = ["TUVTXT", f"TUVCOUNT {len(rows)}", f"TUVBASE {w} {h}"]
        for code in sorted(rows):
            lines.append("\t".join(map(str, rows[code])))
    else:
        max_code = max(rows) if rows else base - 1
        count = max_code - base + 1
        lines = ["TUVTXT", f"TUVCOUNT {count}", f"TUVBASE {w} {h}"]
        for code in range(base, max_code + 1):
            r = rows.get(code)
            lines.append("\t".join(map(str, r)) if r else "0\t0\t0\t0")
    with open(path, "w", newline="") as f:  # newline="" keeps \n literal; we write \r\n
        f.write("\r\n".join(lines) + "\r\n")


def write_dds_argb(path, img):
    """Uncompressed A8R8G8B8 DDS (128-byte standard header + BGRA pixels)."""
    w, h = img.size
    bgra = bytearray(w * h * 4)
    px = img.tobytes()  # R,G,B,A per pixel
    for i in range(0, len(px), 4):
        bgra[i], bgra[i + 1], bgra[i + 2], bgra[i + 3] = px[i + 2], px[i + 1], px[i], px[i + 3]
    header = struct.pack(
        "<4s7I11I4I4I5I",
        b"DDS ", 124, 0x00001007, h, w, w * h * 4, 0, 0,
        *(0 for _ in range(11)),
        32, 0x00000041, 0, 32,
        0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
        0x00001000, 0, 0, 0, 0,
    )
    with open(path, "wb") as f:
        f.write(header)
        f.write(bytes(bgra))


def _bc3_encode_block(px, i):
    """Encode one 4x4 BC3 block. px: BGRA pixel bytes; i: offset of the block's first pixel."""
    alphas = [px[i + k * 4 + 3] for k in range(16)]
    amax, amin = max(alphas), min(alphas)
    if amax == amin:
        a0, a1, ai = amax, amax, [0] * 16
    elif amax > amin:  # 8-level: a0, a1 + 6 interpolated
        a0, a1 = amax, amin
        atab = [a0, a1] + [((8 - k) * a0 + k * a1) // 7 for k in range(1, 7)]
        ai = [min(range(8), key=lambda c: abs(a - atab[c])) for a in alphas]
    else:  # special 8-level: a0, a1 + 4 interpolated + 0 and 255
        a0, a1 = amax, amin
        atab = [a0, a1] + [((6 - k) * a0 + k * a1) // 5 for k in range(1, 5)] + [0, 255]
        ai = [min(range(8), key=lambda c: abs(a - atab[c])) for a in alphas]
    bits = 0
    for k in range(15, -1, -1):  # 48-bit index field, LSB first, pixel 0 in lowest bits
        bits = (bits << 3) | ai[k]
    # color: block average (ignoring transparent pixels) in both 565 endpoints ->
    # effectively lossless for white glyphs
    rs = gs = bs = cnt = 0
    for k in range(16):
        if px[i + k * 4 + 3] > 0:
            rs += px[i + k * 4 + 2]
            gs += px[i + k * 4 + 1]
            bs += px[i + k * 4]
            cnt += 1
    if cnt == 0:
        c565 = 0xFFFF
    else:
        r, g, b = rs // cnt, gs // cnt, bs // cnt
        c565 = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
    return bytes([a0, a1]) + bits.to_bytes(6, "little") + struct.pack("<HH", c565, c565) + b"\x00\x00\x00\x00"


def write_dds_dxt5(path, img):
    """DXT5/BC3 compressed DDS: block-average color (≈white for white glyphs), alpha carries the shape."""
    w, h = img.size
    px = bytearray(w * h * 4)
    src = img.tobytes()
    for i in range(0, len(src), 4):
        px[i], px[i + 1], px[i + 2], px[i + 3] = src[i + 2], src[i + 1], src[i], src[i + 3]
    blocks = []
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            base = by * w * 4 + bx * 4
            row = (px[base:base + 16]
                   + px[base + w * 4:base + w * 4 + 16]
                   + px[base + 2 * w * 4:base + 2 * w * 4 + 16]
                   + px[base + 3 * w * 4:base + 3 * w * 4 + 16])
            blocks.append(_bc3_encode_block(row, 0))
    header = struct.pack(
        "<4s7I11I4I4I5I",
        b"DDS ", 124, 0x00001007 | 0x00000008, h, w, max(1, (w * h) // 2), 0, 0,
        *(0 for _ in range(11)),
        32, 0x00000004, struct.unpack("<I", b"DXT5")[0], 0,
        0, 0, 0, 0,
        0x00001000, 0, 0, 0, 0,
    )
    with open(path, "wb") as f:
        f.write(header)
        f.write(b"".join(blocks))


def main():
    ap = argparse.ArgumentParser(description="Majesty 2 CJK glyph atlas generator")
    ap.add_argument("--txt", required=True, help="text file with all required characters")
    ap.add_argument("--font", required=True, help="TTF/TTC CJK font path")
    ap.add_argument("--size", type=int, default=24, help="font size in px (default 24)")
    ap.add_argument("--atlas", nargs=2, type=int, default=[2048, 2048], help="atlas WxH (default 2048 2048)")
    ap.add_argument("--name", default="cn_font", help="output file name prefix")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--dxt5", action="store_true", help="write DXT5 compressed atlas (default A8R8G8B8)")
    ap.add_argument("--base", type=int, default=0, help="code point of the first TUV row (default 0)")
    ap.add_argument("--compact", action="store_true", help="TUV lists only used characters (default full)")
    args = ap.parse_args()

    chars = pick_chars(read_text(args.txt))
    print(f"[1/4] charset: {len(chars)} unique characters")
    if len(chars) > 20000:
        print("      ! more than 20k characters, watch the atlas capacity")

    font = ImageFont.truetype(args.font, args.size)
    aw, ah = args.atlas
    pad = 1
    cell_w, cell_h = args.size + 2 * pad, int(args.size * 1.35) + 2 * pad
    cols = max(1, aw // cell_w)
    need_rows = (len(chars) + cols - 1) // cols
    if need_rows * cell_h > ah:
        sys.exit(f"[error] atlas {aw}x{ah} cannot hold {len(chars)} chars "
                 f"(need {need_rows} rows x {cell_h}px). Increase --atlas or lower --size.")
    print(f"[2/4] packing: cell {cell_w}x{cell_h}, {cols} cols x {need_rows} rows @ {aw}x{ah}")

    atlas = Image.new("RGBA", (aw, ah), (0, 0, 0, 0))
    draw = ImageDraw.Draw(atlas)
    rows = {}
    for idx, ch in enumerate(chars):
        bx, by = (idx % cols) * cell_w, (idx // cols) * cell_h
        bbox = font.getbbox(ch)
        gw, gh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if gw <= 0 or gh <= 0:
            gw, gh = 1, 1
        draw.text((bx + pad - bbox[0], by + pad - bbox[1]), ch, font=font, fill=(255, 255, 255, 255))
        rows[ord(ch)] = (bx + pad, by + pad, bx + pad + gw, by + pad + gh)

    os.makedirs(args.out, exist_ok=True)
    base = os.path.join(args.out, args.name)

    print("[3/4] writing DDS ...")
    if args.dxt5:
        write_dds_dxt5(base + ".dds", atlas)
        kind = "DXT5/BC3 compressed"
    else:
        write_dds_argb(base + ".dds", atlas)
        kind = "A8R8G8B8 uncompressed"
    write_tuv(base + ".tuv", aw, ah, rows, args.base, args.compact)

    # dark-background preview so glyphs are actually visible
    bg = Image.new("RGB", (aw, ah), (40, 40, 40))
    bg.paste(atlas, (0, 0), atlas)
    bg.save(base + ".png")

    print(f"[4/4] done: {base}.dds ({kind}) / {base}.tuv / {base}.png")
    print(f"      TUV rows: {'compact ' + str(len(rows)) if args.compact else str(max(rows) - args.base + 1)}")


if __name__ == "__main__":
    main()
