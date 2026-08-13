# Majesty2Tools

Tools for analyzing and generating **font texture atlases (.dds) and TUV coordinate tables (.tuv)** used by *Majesty 2* (1C:InoCo / Paradox Interactive, enGUIne engine).

These tools were written while building a Chinese localization (汉化) for the Steam "Majesty 2 Collection". The engine renders every glyph from a single texture atlas; a `.tuv` file is a plain-text lookup table that maps each character code to a rectangle inside that atlas.

## Repository layout

```
README.md             this file
docs/TUV_FORMAT.md    full specification of the .tuv format (read this first)
make_font.py          production generator: txt + ttf  ->  .dds + .tuv + .png preview
gen_tuv.py            minimal teaching version of the same generator
```

## Requirements

- Python 3.8+
- [Pillow](https://pypi.org/project/Pillow/) (`pip install Pillow`)

## Quick start

```bash
python make_font.py \
    --txt all_text.txt \
    --font C:/Windows/Fonts/simhei.ttf \
    --size 24 \
    --atlas 2048 2048 \
    --name cn \
    --out ./out \
    --dxt5
```

Outputs:

| File | Purpose |
|------|---------|
| `out/cn.dds`  | glyph atlas (DXT5/BC3 with `--dxt5`, or uncompressed A8R8G8B8 by default) |
| `out/cn.tuv`  | TUVTXT coordinate table (TAB-separated, CRLF line endings, byte-compatible with the originals) |
| `out/cn.png`  | dark-background preview of the atlas for visual inspection (not used by the game) |

`--txt` auto-detects encoding (UTF-8 / GB18030 / CP1252), strips control characters, deduplicates and sorts by Unicode code point. See `docs/TUV_FORMAT.md` for the full format and the `--base` / `--compact` options.

## Status / open questions

- The engine's `charCode -> TUV row` index formula (the `base` offset) is **not yet confirmed in the binary** — see `docs/TUV_FORMAT.md` § Indexing for three ways to determine it.
- The exact pixel format of the original atlases (most likely DXT5) is pending confirmation from an unmodified `font*.dds`.

## License

MIT
