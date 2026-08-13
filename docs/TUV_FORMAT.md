# TUV Texture Atlas Format — Majesty 2

A **TUV** file (`*.tuv`, also referred to as "Texture UV table") is a plain-text lookup
table used by the *Majesty 2* engine (enGUIne, by 1C:InoCo) to render text.

The engine never loads one texture per glyph. Instead, every glyph of a font is baked
into a **single texture atlas** (a `.dds` file), and the `.tuv` file records, for every
character code, the rectangle of that glyph *inside* the atlas. At render time the engine
reads the rectangle, normalizes it into UV coordinates, samples the atlas texture and
draws the glyph on screen.

This document is based on **byte-level inspection of real, unmodified files** extracted
from the Steam "Majesty 2 Collection" (encrypted `texts*.pak` → decrypted `.md` → unpacked
fonts), cross-checked against the modding guide *线索1.txt* and the official
Paradox plaza modding threads.

---

## 1. Byte-level file layout

A `.tuv` file is pure ASCII text. Every line ends with **`\r\n` (CRLF)**. Fields on a line
are separated by **TAB (`0x09`)** — not spaces. There is no trailing header size, no checksum,
no padding.

```
TUVTXT\r\n
TUVCOUNT <n>\r\n
TUVBASE <width> <height>\r\n
<x0>\t<y0>\t<x1>\t<y1>\r\n
<x0>\t<y0>\t<x1>\t<y1>\r\n
...
(one line per glyph, exactly TUVCOUNT lines)
```

The total file line count is therefore `TUVCOUNT + 3`.

Hex dump of the first bytes of a real file (`font12.tuv`):

```
00000000: 5455 5654 5854 0d0a 5455 5643 4f55 4e54   TUVTXT..TUVCOUNT
00000010: 2037 3231 390d 0a54 5556 4241 5345 2032  7219..TUVBASE 2
00000020: 3034 3820 3130 3234 0d0a 3109 3009 3509  048 1024..1.0.5.
00000030: 3136 0d0a 3709 3009 3130 0931              16..7.0.10.1
```

Decoded:

| Offset | Bytes | ASCII | Meaning |
|--------|-------|-------|---------|
| 0x00 | `54 55 56 54 58 54` | `TUVTXT` | magic / format marker |
| 0x06 | `0d 0a` | `\r\n` | CRLF |
| 0x08 | `54 55 56 43 4f 55 4e 54 20 37 32 31 39` | `TUVCOUNT 7219` | glyph count |
| 0x15 | `0d 0a` | `\r\n` | CRLF |
| 0x17 | `54 55 56 42 41 53 45 20 32 30 34 38 20 31 30 32 34` | `TUVBASE 2048 1024` | atlas size |
| 0x28 | `0d 0a` | `\r\n` | CRLF |
| 0x2A | `31 09 30 09 35 09 31 36` | `1\t0\t5\t16` | glyph 0 rectangle |
| 0x32 | `0d 0a` | `\r\n` | CRLF |
| 0x34 | `37 09 30 09 31 30 09 31` | `7\t0\t10\t1` | glyph 1 rectangle (cont.) |

---

## 2. Header fields

### 2.1 `TUVTXT`
Magic marker identifying the file as a TUV text table. The engine is known to open `.tuv`
files by name from `fonts.xml`, so the magic is mostly a format sanity check.

### 2.2 `TUVCOUNT <n>`
Number of glyph rectangles that follow, one per line. Observed values in real files:

| File | TUVCOUNT | TUVBASE |
|------|----------|---------|
| `small.tuv` (minion_small) | 7219 | 2048 × 1024 |
| `font12.tuv`              | 7219 | 2048 × 1024 |
| `m2_buttons.tuv` (UI, not a font) | 210 | 1024 × 512 |

The same `7219` value across different font sizes suggests the count is driven by the
**supported character range**, not by the number of glyphs actually drawn (see § Indexing).

### 2.3 `TUVBASE <width> <height>`
Dimensions of the companion atlas texture, in pixels. All coordinates in the glyph entries
are **absolute pixel offsets inside this texture** (0-based, origin top-left). The engine
divides coordinates by these values to obtain normalized UV coordinates.

---

## 3. Glyph entries: `x0 y0 x1 y1`

Each glyph line is four signed decimal integers separated by TAB:

| Field | Meaning |
|-------|---------|
| `x0` | left edge of the glyph rectangle (pixels) |
| `y0` | top edge of the glyph rectangle (pixels) |
| `x1` | right edge of the glyph rectangle (pixels), **exclusive** |
| `y1` | bottom edge of the glyph rectangle (pixels), **exclusive** |

So the glyph occupies `(x0, y0)` .. `(x1-1, y1-1)` and its size is `(x1-x0) × (y1-y0)`.
The rectangle is the tight bounding box of the glyph's visible pixels — it does **not**
include the cell padding around the character.

A missing / unused character code is encoded as an empty slot: `0\t0\t0\t0`.

### Normalization to UV

```
u0 = x0 / TUVBASE_w      v0 = y0 / TUVBASE_h
u1 = x1 / TUVBASE_w      v1 = y1 / TUVBASE_h
```

These four floats are the `(u0,v0)-(u1,v1)` texture coordinates handed to the GPU when
sampling the atlas.

### Vertical alignment: baseline

The rectangles of different glyphs in one font have different `y` values — that is
expected. The engine aligns glyphs vertically using a per-font **baseline** offset,
declared in `fonts.xml` as `<f_baseline>` (e.g. `3.0`). The baseline value tells the
renderer where the "text standing line" sits relative to the glyph rectangles.

---

## 4. The full font pipeline

A `.tuv` file never works alone. The chain that connects game text to pixels is:

```
locdata.md  <font face="minion_med_caption_c">text</font>
        │  (1) the face name selects a logical font
        ▼
style.xml  – rich-text styles, pick default faces / colors
        │
        ▼
fonts.xml  <texture><s_name>minion_med_caption_c</s_name>
           <s_tex_file>Fonts\med_caption_c.dds</s_tex_file>
           <s_tuv_file>Fonts\med_caption_c.tuv</s_tuv_file>
           <f_baseline>3.0</f_baseline></texture>
        │  (2) face name → physical file pair + baseline
        ▼
renderer   for each character:
           code = charCode(ch)
           row  = index(code)            ← the unknown (see § Indexing)
           x0,y0,x1,y1 = tuv[row]
           u,v  = normalize(x0..y1, TUVBASE)
           sample dds at (u,v) → draw, aligned by baseline
```

### 4.1 `fonts.xml`

```xml
<Textures>
  <texture>
    <s_name>minion_small</s_name>
    <s_tex_file>Fonts\small.dds</s_tex_file>
    <s_tuv_file>Fonts\small.tuv</s_tuv_file>
    <f_baseline>3.00000000</f_baseline>
  </texture>
  ...
</Textures>
```

One `<texture>` block per logical font. Several logical fonts can share a `.tuv` but use
different `.dds` (observed: `font12a.dds` / `font12b.dds` both reference `font12.tuv` —
two atlas variants, e.g. normal vs. shadowed, with identical layout).

### 4.2 `style.xml` and `locdata.md`

Localized strings inside `locdata.md` carry markup such as
`<font face="minion_med_caption_c" color="...">`. The `face` attribute is the logical font
name; it must match an `<s_name>` in `fonts.xml`.

### 4.3 Why CJK text cannot render with the stock fonts

The stock atlases contain no CJK glyphs, and — critically — the stock TUV tables only
cover code points up to roughly `0x1C33` (`TUVCOUNT 7219`). A Chinese character such as
`王` (U+738B = 29579) is far outside that range, so even if a glyph existed the engine
could not index it. A working Chinese font must therefore ship its **own atlas + TUV**
whose entries cover the required CJK code points.

---

## 5. Indexing: `charCode -> TUV row`

This is the one part of the format that **cannot be read off the file** — it lives in the
engine binary. The `index(code)` function used by the renderer determines which row a
character code maps to. Candidates observed in similar era engines:

| Formula | Consequence | Compatible with stock files? |
|---------|-------------|------------------------------|
| `index = code` | row N = code point N, empty slots for gaps (0 0 0 0) | yes, if TUVCOUNT ≈ max code + 1 |
| `index = code - 32` | skips ASCII control codes, row 0 = SPACE | yes, if TUVCOUNT ≈ max code - 31 |
| `index = code & 0xFF` | only 256 entries, Latin-1 style | stock count 7219 contradicts this |
| hash table / custom map | arbitrary | would require engine patching |

Three ways to determine the real formula:

### 5.1 Fingerprint method (no disassembler needed)

Rely on the fact that **glyph widths in the ASCII range form a recognizable fingerprint**:
SPACE is the narrowest, `i`/`l` are narrow, `W`/`M` are the widest, digits are mid-width.
Pick 2–3 known characters (e.g. `A` = 65, `W` = 87, ` ` = 32), read the candidate rows
from the TUV under each assumption (`base = 0`, `base = 32`, …), and compare the widths.
The assumption whose row widths match the fingerprint is the correct one, and the row
offset directly reveals the base.

### 5.2 Static reverse engineering (definitive)

In IDA Pro:

1. Search for the string `"TUVTXT"` (or `"TUVCOUNT"` / `"TUVBASE"`) → find cross-references
   → locate the **TUV parser** that reads the coordinates into a rectangle array.
2. From the text-rendering path, find the **query function** and decompile it. Look for the
   arithmetic applied to the character code before it is used as an array index
   (`movzx eax, word ptr [char]` → `sub eax, base` → `lea` / indexed load).

### 5.3 Dynamic debugging

Attach a debugger (IDA / x64dbg) to the running game, break inside the font renderer, and
make the game draw a known string such as `"A1中"`. Inspect:

- the string bytes in memory → confirms the internal encoding (UTF-16LE would show
  `41 00 31 00 2D 4E` for `A1中`);
- the `charCode` value passed to the query → should be `0x0041`, `0x0031`, `0x4E2D`;
- the returned rectangle → must match the glyph.

---

## 6. Generating your own atlas + TUV

Use [`make_font.py`](../make_font.py). It renders every required character with Pillow,
packs the glyphs into one atlas, and writes a byte-compatible TUV (TAB + CRLF).

```bash
python make_font.py \
    --txt all_text.txt \          # all text that must be displayable
    --font C:/Windows/Fonts/simhei.ttf \
    --size 24 \
    --atlas 2048 2048 \
    --name cn \
    --out ./out \
    --dxt5                        # optional: DXT5/BC3 compressed output
```

- `--base N`: row N = code point N + base (empty slots become `0 0 0 0`).
  Default `0`. Must match the engine's `index = code - base` formula.
- `--compact`: emit only the rows for characters that actually exist (only useful if the
  engine uses a sparse mapping — not recommended by default).
- Encoding of `--txt` is auto-detected (UTF-8 / GB18030 / CP1252), control characters are
  stripped, characters are deduplicated and sorted by code point.

### 6.1 DDS output formats

| Flag | Format | Size | Notes |
|------|--------|------|-------|
| (default) | A8R8G8B8, uncompressed 32-bit | 4 bytes/pixel | simplest, DirectX 9 baseline |
| `--dxt5` | DXT5/BC3 compressed | 1 byte/pixel | matches typical game atlases; bundled pure-Python BC3 encoder |

The bundled BC3 encoder: alpha channel uses the standard 8-level interpolation
(6 interpolated levels when `a0 > a1`, else 4 interpolated + 0/255); the color channel is
encoded as the block-average color in both 565 endpoints, which is effectively lossless
for white glyphs. If the engine requires a different variant (e.g. plain DXT1), swap the
encoder accordingly.

---

## 7. Gotchas

1. **CRLF + TAB, always.** A generator that writes `\n` or space-separated entries is not
   byte-compatible; the engine parser may fail silently.
2. **`TUVBASE` must match the actual DDS dimensions.** Coordinates are absolute pixels;
   a mismatch shifts every glyph.
3. **Empty slots are `0 0 0 0`, not missing lines.** In `base` mode every code point in
   range must have a line.
4. **Rectangles are tight bounding boxes**, not full cells. Do not include padding.
5. **Baseline is separate** (`<f_baseline>`), do not try to bake vertical alignment into
   the rectangles.
6. **Sort order matters.** Rows are indexed by code point in `base` mode; the character
   set must be sorted by `ord()` before packing.

---

## 8. Open questions

- [ ] Exact `index(code)` formula in `Majesty2.exe` (fingerprint suggests `base = 0` or
      `base = 32`; to be confirmed in IDA).
- [ ] Exact pixel format of the original `.dds` atlases (assumed DXT5; verify header
      `DDS |` + fourCC on an unmodified `font12.dds`).
- [ ] Whether the engine validates `TUVTXT` magic or tolerates additional header lines.

---

## Appendix A — annotated hex dump

`font12.tuv`, first 64 bytes, decoded field by field:

```
54 55 56 54 58 54                          "TUVTXT"        magic
0d 0a                                      CRLF
54 55 56 43 4f 55 4e 54 20 37 32 31 39     "TUVCOUNT 7219" glyph count (ASCII decimal)
0d 0a                                      CRLF
54 55 56 42 41 53 45 20 32 30 34 38        "TUVBASE 2048"
20 31 30 32 34                             " 1024"
0d 0a                                      CRLF
31 09 30 09 35 09 31 36                    "1\t0\t5\t16"   glyph 0 rect (w=4, h=16)
0d 0a                                      CRLF
37 09 30 09 31 30 09 31                    "7\t0\t10\t1"   glyph 1 rect (cont.)
```

*Format documented from real Steam-collection assets, August 2026.*
