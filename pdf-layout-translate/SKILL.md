---
name: pdf-layout-translate
description: >-
  Translate PDF presentations, lecture slides, handouts, and visual documents into any target
  language while preserving the exact original layout, typography, colors, math formulas, vector
  graphics, and embedded diagrams with zero overlap or clipping. Use this skill whenever the user
  asks to translate a PDF keeping the same look, layout, formatting, slides, or images ("same
  layout", "preserve layout", "birebir aynı görünümde çevir", "layout bozulmadan PDF çevir",
  "slaytları çevir", "translate slides PDF"), especially for slide decks, academic PDFs, technical
  diagrams, or documents containing formulas, styled bullets, and text inside images.
---

# PDF Layout-Preserving Translation

Translate any PDF in place into any target language so the output matches the original
page-for-page in layout, colors, emphasis, vector art, math formulas, and localized diagrams —
without converting to DOCX/HTML (which breaks slide coordinates, math typography, and vector layers).

## Core Principle: Surgical In-Place Editing + Visual Verification

Instead of rebuilding the document from scratch, preserve the original PDF canvas and:

1. **Confirm target language & inspect geometry first** so every replacement sits on the true
   baseline and avoids diagrams, icons, hidden shapes, and adjacent lines.
2. **Redact text surgically** with `images=PDF_REDACT_IMAGE_NONE` and
   `graphics=PDF_REDACT_LINE_ART_NONE` so arrows, plots, borders, and images remain untouched.
3. **Render styled Unicode text through the bundled engine** (`scripts/pdf_engine.py`), which uses
   open-source / locally installed / PDF-extracted fonts, verifies every glyph before drawing
   (preventing missing diacritics or tofu boxes), and enforces bounding-box constraints.
4. **Localize text-bearing raster images** separately and swap them in by `xref`.
5. **Audit programmatically and inspect every rendered page visually**, because ~5% of real-world
   PDF issues (1–2 pt redaction bleed, hidden cover shapes, tight diagram margins) are only visible
   when viewing the rendered pages.

## Prerequisites

- Python 3.10+ with `pymupdf` (`import fitz`).
- `Pillow` (`PIL`) if editing embedded raster images that contain text.
- Zero proprietary binaries or font files are bundled with this skill; `pdf_engine.py` prefers
  open-source fonts (Carlito, Caladea, Liberation, Noto, DejaVu, STIX Two Math) or fonts extracted
  from the input PDF at runtime.

## Bundled Tools

All scripts live in `./scripts/` relative to this skill folder:

- [`scripts/inspect_pdf.py`](./scripts/inspect_pdf.py) — Dumps per-span font, size, hex color,
  baseline `(x, y)`, bounding boxes, image `xref`s, `[SYMBOL/KEEP]` icons, and layout `HAZARDS`
  (overlapping line boxes and potential hidden cover rectangles). Can also extract embedded fonts
  (`--extract-fonts`).
- [`scripts/pdf_engine.py`](./scripts/pdf_engine.py) — Cross-platform font registry + glyph
  verifier + rich-text paragraph wrapper (`Run`, `render_paragraph`, `draw_title`, `safe_redact`,
  `find_subspan_rects`, `cover_rect`, `extract_pdf_fonts`).
- [`scripts/extract_images.py`](./scripts/extract_images.py) — Extracts unique embedded images as
  `xref_<id>.png` with a page-occurrence `manifest.json`, and batch-replaces localized PNGs back
  into the PDF by `xref`.
- [`scripts/audit_pdf.py`](./scripts/audit_pdf.py) — Re-opens the saved PDF from disk, renders
  every page to PNG (`--dpi 150`), checks for `\ufffd` replacement characters, detects text-box
  overlaps, checks page count/size parity, and scans for leftover source-language words.

For tricky slide-deck, math, and vector-art quirks, read [`references/edge-cases.md`](./references/edge-cases.md).

---

## Step-by-Step Workflow

### Step 0 — Resolve Source Language, Target Language, and Output Path

- **Target language:** Take it directly from the user's request (e.g., Turkish, English, German,
  French, Spanish). If the user invoked the skill without stating a target language, ask in one
  brief question which target language they want before starting.
- **Source language:** Detect it automatically from the extracted text in Step 1 and pass the
  matching ISO code (`en`, `tr`, `de`, `fr`, `es`, `it`, `pt`, `ru`, `pl`, `nl`, or `none`) to
  `audit_pdf.py --source-lang`.
- **Output filename:** If the user specifies a custom output filename or path, use it. Otherwise,
  save the translated PDF next to the original file as `<original_stem>_<target_lang_code>.pdf`
  (e.g., `slides.pdf` → `slides_tr.pdf`, `slides_de.pdf`, `slides_en.pdf`) and never overwrite the
  original input PDF.

### Step 1 — Inspect the Source PDF (Geometry, Fonts, Hazards, Images)

Run the inspector and image extractor before writing any translation code (use `python -B` to avoid
writing `__pycache__` inside read-only skill folders):

```bash
python -B <skill_dir>/scripts/inspect_pdf.py input.pdf \
  --out work/inspect.txt \
  --extract-fonts work/fonts

python -B <skill_dir>/scripts/extract_images.py extract input.pdf work/raw_images
```

Also render the original PDF pages to PNG (`audit_pdf.py input.pdf --render-dir work/orig_pages --source-lang none`)
and view them when pages contain diagrams, equations, or dense multi-column layouts.

Pay close attention to three sections in `inspect.txt`:
- **`[SYMBOL/KEEP]` spans** (legacy symbol / Private Use Area icons such as `✓`, `➢`, `➔`, `•`):
  Keep them **outside** redaction rectangles so original vector glyphs stay intact without broken
  FreeType PUA remapping.
- **`HAZARDS` warnings**:
  - *Possible hidden/occluded text*: Slide authors often hide old text beneath a slide-colored
    rectangle instead of deleting it. Never translate or redraw occluded text — leave it covered.
  - *Vertical bbox overlap*: When line `i`'s `y1` overlaps line `i+1`'s `y0`, redacting line `i+1`
    alone can accidentally erase line `i`. Keep a clean vertical margin or redact and redraw both
    lines together.
- **`Shared raster images`**: A header/banner `xref` referenced across many pages only needs to be
  localized and replaced **once** — `replace_image(xref, ...)` updates every page automatically.

### Step 2 — Localize Embedded Raster Images That Contain Text

Inspect `work/raw_images/manifest.json` and view the extracted `xref_*.png` images.
- Skip pure plots, photos, and icons that contain no translatable text.
- For images containing translatable labels (headers, legends, flowcharts, axis labels):
  1. Sample the exact local background color around each label (never paint flat white onto tinted
     or off-white diagrams).
  2. Erase only the source text pixels without touching arrows, gridlines, or markers.
  3. Render the translated text in a matching weight, size, and color, saving to
     `work/localized_images/xref_<id>.png` at the **exact original pixel dimensions**.
  4. Visually inspect each localized PNG before inserting it into the PDF.

### Step 3 — Build and Run the In-Place Translation Script

Create a per-document build script (e.g., `work/build_translated.py`) importing `pdf_engine`:

```python
import sys
import fitz

sys.path.insert(0, "<skill_dir>/scripts")
from pdf_engine import (
    FONTS, Run, safe_redact, render_paragraph, render_html_box, draw_title,
    find_subspan_rects, cover_rect, extract_required_chars, SCRIPT_PRESETS,
)

# Auto-bind fonts directly from the source PDF (3-tier: embedded PDF -> local OS match -> open-source fallback)
# Pass extract_required_chars(all_translated_strings) — works for ANY language/script automatically
req_chars = extract_required_chars(all_translated_strings)  # or SCRIPT_PRESETS["ru"] / ["ja"] / ["tr"]
font_report = FONTS.auto_bind_from_pdf("input.pdf", required_chars=req_chars, out_dir="work/fonts")
```

- **LTR & CJK languages** (all Latin scripts, Cyrillic, Greek, Chinese, Japanese, Korean): Use
  `render_paragraph(...)` with either the exact PDF font key from `inspect.txt` (matching the
  original font identically when installed locally) or generic keys (`sans`, `sans_b`, `serif`,
  `math`, `mono`). CJK character-level wrapping and open-source CJK fallbacks activate automatically.
- **RTL & complex shaping scripts** (Arabic, Persian, Hebrew, Devanagari, Thai): Use
  `render_html_box(page, html, rect, css=..., rtl=True)` which delegates shaping and BiDi ordering
  to PyMuPDF's HarfBuzz HTML engine instead of raw LTR `TextWriter`.

Follow these principles when building page handlers:

1. **Preserve verbatim meaning and styling**: Keep every bold/italic highlight, accent color, bullet
   hierarchy, math symbol, number, email, URL, date, and page number intact. Do not summarize or
   omit clauses.
2. **Use tight redaction boxes**: Set `x0` strictly to the right of preserved `[SYMBOL/KEEP]` icons
   (at least 1–2 pt clearance), and split redactions when wrapped lines start further left than line
   1 so no leading character survives.
3. **Preserve equations whenever possible**: If an equation contains only 1–2 prose words (e.g.,
   `"width"`, `"s.t."`, `"with"`, `"and"`, `"for"`), use `find_subspan_rects(page, clip, substr)` to
   redact and replace *only* those words, leaving native math typography untouched. For inline math
   variables inside prose, prefer `serif_i` with clean ASCII letters (`w`, `x`, `b`) over SMP
   alphanumerics when searchable PDF text matters.
4. **Guard boundaries with `max_x`, `max_y`, and `forbidden_rects`**: Translated text often expands
   by 15–25%. Pass `max_y` above the next element or diagram and use `auto_fit=True` (with
   `min_scale=0.82`) rather than allowing lines to collide with images or adjacent bullets.
5. **Clean leftover vector strokes**: Because `safe_redact` preserves line art, if you redact an
   inline fraction or norm and rewrite it elsewhere, call `cover_rect(page, old_bar_rect)` to cover
   the stray stroke with the auto-sampled surrounding background color.
6. **Replace localized images once per unique `xref`**, then save with `garbage=3, deflate=True`
   (leaving the original input PDF untouched).

### Step 4 — Programmatic Audit and Mandatory Visual Verification

Always re-open the **saved** output PDF from disk and run `audit_pdf.py`:

```bash
python -B <skill_dir>/scripts/audit_pdf.py output_translated.pdf \
  --render-dir work/output_pages \
  --dpi 150 \
  --source-lang <iso_code> \
  --compare-original input.pdf \
  --out-audit work/output_audit.txt
```

Confirm:
- Exit code `0` (`U+FFFD` count is `0`, page count and dimensions match the original).
- Zero unintended text overlaps and zero leftover source-language prose.

Then **visually inspect EVERY rendered page PNG** (`work/output_pages/page_*.png`) in batches of
4–6 pages. Check for clipped/overlapping characters, surviving letters at left margins, intact
icons/formulas, clean localized diagrams (including shared headers across all pages), and natural,
typo-free target-language phrasing.

### Step 5 — Fix and Re-Verify After Final Edit

Whenever visual inspection catches any defect, fix it in the build script, re-run the build and
`audit_pdf.py`, and visually re-inspect every modified page before delivering the final PDF.
