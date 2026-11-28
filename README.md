<div align="center">

# pdf-layout-translate

**In-place, layout-preserving PDF translation skill & deterministic Python engine**

Translate slide decks, lecture notes, handouts, and visual technical PDFs into any language while keeping the exact original canvas, typography, colors, math equations, vector art, and embedded diagrams intact.

![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PyMuPDF >= 1.24](https://img.shields.io/badge/PyMuPDF-%3E%3D1.24.0-2E8B57)
![Agent Skill](https://img.shields.io/badge/Agent_Skill-SKILL.md-6E40C9)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](./LICENSE)
![Zero Proprietary Assets](https://img.shields.io/badge/Proprietary_Assets-Zero-0A7E3A)

[Why In-Place?](#why-in-place-pdf-translation) •
[Architecture](#architecture--workflow) •
[Repository Map](#repository-structure--module-map) •
[Core Engine](#core-engine-internals) •
[Language Coverage](#script--language-coverage) •
[Installation](#installation) •
[Usage](#usage)

</div>

---

> [!IMPORTANT]
> **Zero proprietary assets:** This repository contains only Markdown agent instructions and Python utility scripts. No proprietary fonts, templates, or copyrighted sample PDFs are bundled.

---

## Why In-Place PDF Translation?

Converting visual PDFs to DOCX or HTML and re-exporting almost always breaks slide coordinates, math typography, and vector layers. **`pdf-layout-translate`** edits directly on the original PDF canvas and pairs deterministic Python tooling with mandatory visual verification.

| Aspect | Traditional PDF -> DOCX/HTML -> PDF | `pdf-layout-translate` (In-Place Engine) |
| :--- | :--- | :--- |
| **Slide Geometry & Coordinates** | Reflows and shifts text boxes | Keeps exact page dimensions, margins, and baselines |
| **Vector Art, Plots & Arrows** | Often rasterized, detached, or erased | Preserved untouched via `PDF_REDACT_LINE_ART_NONE` |
| **Math Formulas & Symbols** | Broken equations, corrupted subscripts | Surgical sub-word redaction + inline `sub`/`sup`/`norm`/`frac` |
| **Legacy Icons (`✓`, `➢`, `➔`)** | Frequently turn into tofu (`□`) | Flagged as `[SYMBOL/KEEP]` and kept outside redaction boxes |
| **Text Inside Raster Diagrams** | Ignored or misaligned | Extracted by unique `xref`, localized pixel-exact, swapped once |
| **Missing Diacritics / Tofu (`U+FFFD`)** | Discovered only after export | Hard-blocked pre-render by `FONTS.verify_text()` + post-disk audit |

---

## Architecture & Workflow

The skill operates as a closed-loop 5-stage pipeline—from geometric inspection to disk-level audit and visual review:

```mermaid
flowchart TD
    IN(["Input PDF"])
    S1A["1a. inspect_pdf.py\nExtract spans, colors, fonts,\n[SYMBOL/KEEP] & HAZARDS"]
    S1B["1b. extract_images.py extract\nExport unique xref_*.png +\nmanifest.json"]
    REPORT["work/inspect.txt\n+ optional work/fonts/"]
    RAWIMG["work/raw_images/\nxref_id.png + manifest.json"]
    S2["2. Raster Diagram Localization\nEdit text-bearing images at exact\noriginal pixel dimensions"]
    LOCIMG["work/localized_images/\nxref_id.png"]

    subgraph ENGINE["3. In-Place Build Script (pdf_engine.py)"]
        S3["Auto-bind 3-Tier Fonts\n-> safe_redact text only\n-> render_paragraph / render_html_box\n-> replace_image by xref"]
    end

    OUTPDF(["Translated PDF\n(original untouched)"])
    S4["4. audit_pdf.py (Re-open from disk)\nCheck U+FFFD, overlaps, page parity,\nleftover source words & render 150 DPI PNGs"]
    S5{"5. Visual Inspection\nof EVERY rendered page\nClean & accurate?"}
    DONE(["Final Delivered PDF"])

    IN --> S1A --> REPORT --> S3
    IN --> S1B --> RAWIMG --> S2 --> LOCIMG --> S3
    IN --> S3
    S3 --> OUTPDF --> S4
    IN -.->|"compare dimensions & page count"| S4
    S4 --> S5
    S5 -->|"Defect found (bleed, overlap, typo)"| S3
    S5 -->|"All pages verified"| DONE
```

---

## Repository Structure & Module Map

```text
.
├── .gitignore                   # Excludes work dirs, caches, local PDFs, PNGs & extracted fonts
├── LICENSE                      # GNU Affero General Public License v3.0 (AGPL-3.0)
├── README.md                    # Visual overview, architecture, and CLI/API guide
└── pdf-layout-translate/        # Self-contained agent skill folder (copy into skills dir)
    ├── SKILL.md                 # Agent skill definition & 5-step execution protocol
    ├── references/
    │   └── edge-cases.md        # Field guide for tricky PDFs (PUA icons, ghost text, math, etc.)
    ├── scripts/
    │   ├── inspect_pdf.py       # Stage 1: Geometry, real font names, image xrefs & layout hazards
    │   ├── extract_images.py    # Stage 1 & 3: Unique raster image extraction & xref batch replacement
    │   ├── pdf_engine.py        # Stage 3: 3-tier font registry, glyph verifier & rich-text renderer
    │   └── audit_pdf.py         # Stage 4: Post-save verification & 150 DPI visual review renderer
    └── evals/
        └── evals.json           # Evaluation prompt templates (bring your own test PDFs)
```

### Component Responsibilities

| File | Stage | Core Responsibility | Key Inputs -> Outputs |
| :--- | :---: | :--- | :--- |
| [`pdf-layout-translate/SKILL.md`](./pdf-layout-translate/SKILL.md) | Orchestrator | Instructs AI agents on language resolution, redaction discipline, rendering rules, and visual sign-off | User prompt + PDF path -> Coordinated 5-step execution |
| [`pdf-layout-translate/references/edge-cases.md`](./pdf-layout-translate/references/edge-cases.md) | Reference | Documents 9 real-world PDF failure modes (PUA icons, hanging indents, occluded text, stray fraction strokes, Windows UTF-8) | Consulted during Stage 1 & 3 |
| [`pdf-layout-translate/scripts/inspect_pdf.py`](./pdf-layout-translate/scripts/inspect_pdf.py) | Stage 1 | Dumps span coordinates, baseline `(x, y)`, hex colors, real internal font names, shared image `xref`s, `[SYMBOL/KEEP]` tags, and `HAZARDS` | `input.pdf` -> `inspect.txt`, optional `.json`, optional extracted fonts |
| [`pdf-layout-translate/scripts/extract_images.py`](./pdf-layout-translate/scripts/extract_images.py) | Stage 1 / 3 | Deduplicates embedded raster images across all pages (`extract`) and swaps localized PNGs back in once per shared `xref` (`replace`) | `input.pdf` <-> `xref_<id>.png` + `manifest.json` |
| [`pdf-layout-translate/scripts/pdf_engine.py`](./pdf-layout-translate/scripts/pdf_engine.py) | Stage 3 | Provides `FontRegistry` (`FONTS`), glyph safety gate, `safe_redact`, `render_paragraph`, `render_html_box`, `draw_title`, `find_subspan_rects`, `cover_rect` | Imported by per-document translation script -> Translated PDF |
| [`pdf-layout-translate/scripts/audit_pdf.py`](./pdf-layout-translate/scripts/audit_pdf.py) | Stage 4 | Re-opens the saved PDF from disk, renders `page_XX.png` at 150 DPI, detects `U+FFFD`, text-box overlaps, page size drift, and leftover source words | `translated.pdf` (+ optional `original.pdf`) -> PNGs, exit code, audit report |
| [`pdf-layout-translate/evals/evals.json`](./pdf-layout-translate/evals/evals.json) | Eval | Template test prompts and expected checks (`"files": []` intentionally left empty; attach your own PDFs) | Custom PDFs -> Benchmark evaluation |

---

## Core Engine Internals

### 1. Surgical Canvas Layer Preservation

Instead of rebuilding the page, `safe_redact()` removes only targeted text inside tight rectangles while keeping all non-text layers intact:

```mermaid
flowchart LR
    subgraph ORIGINAL["Original PDF Page Layers"]
        L1["Vector Drawings\n(plots, axes, arrows, borders)"]
        L2["Embedded Raster Images\n(diagrams, banners, photos)"]
        L3["[SYMBOL/KEEP] Spans\n(legacy PUA bullets & icons)"]
        L4["Translatable Text Spans\n(headings, bullets, labels)"]
    end

    L1 -->|"PDF_REDACT_LINE_ART_NONE"| KEEP1["Untouched Vector Layer"]
    L2 -->|"PDF_REDACT_IMAGE_NONE (+ optional xref swap)"| KEEP2["Preserved / Localized Images"]
    L3 -->|"Excluded from redaction rects"| KEEP3["Original Vector Icons"]
    L4 -->|"safe_redact + render_paragraph or render_html_box"| NEW["Verified Unicode Text\n(max_x / max_y / auto_fit /\nforbidden_rects guarded)"]

    KEEP1 --> FINAL(["Translated PDF Page"])
    KEEP2 --> FINAL
    KEEP3 --> FINAL
    NEW --> FINAL
```

### 2. Automatic 3-Tier Font Resolution & Glyph Safety Gate

`pdf-layout-translate/scripts/pdf_engine.py` bundles **no proprietary font files** and hardcodes **no proprietary font paths or fallbacks**. When you call `FONTS.auto_bind_from_pdf(input_pdf, required_chars=...)`, every document font passes through a deterministic 3-tier waterfall followed by a hard pre-render glyph check:

```mermaid
flowchart TD
    REQ["Source PDF Font Stream\n+ extract_required_chars(translated_texts)"] --> SYM{"Legacy symbol / icon font?\n(Wingdings, Symbol, etc.)"}
    SYM -->|"Yes"| SKIP["Skip binding\nPreserve original glyph in place"]
    SYM -->|"No"| T1{"Tier 1: Embedded PDF stream\ncontains ALL required chars?"}

    T1 -->|"Yes"| USE1["Bind Embedded PDF Font"]
    T1 -->|"No"| T2{"Tier 2: Locally installed OS font\nmatches internal font name &\ncontains ALL required chars?"}

    T2 -->|"Yes"| USE2["Bind Matched Local OS Font\n(exact typographic fidelity)"]
    T2 -->|"No"| T3["Tier 3: Open-Source Fallback\nCarlito / Caladea / Liberation / Noto /\nDejaVu / STIX Two Math / Noto Sans CJK\n-> or PyMuPDF built-in URW / CJK"]

    USE1 --> GATE
    USE2 --> GATE
    T3 --> GATE

    GATE{"Pre-Render Gate:\nFONTS.verify_text()"}
    GATE -->|"Missing glyph"| ERR["Raise ValueError immediately\n(prevents tofu / U+FFFD)"]
    GATE -->|"100% glyphs present"| DRAW["Render onto PDF Page"]
```

### 3. Layout Hazards Handled by Design

Real-world presentation PDFs contain traps that break naive scripts. This toolkit detects and solves them systematically (see [`pdf-layout-translate/references/edge-cases.md`](./pdf-layout-translate/references/edge-cases.md) for full details):

| PDF Hazard | Detection | Built-In Mitigation |
| :--- | :--- | :--- |
| **Legacy PUA/Symbol Icons** (`✓`, `➢`, `➔`) | Tagged `[SYMBOL/KEEP]` by `inspect_pdf.py` | Keep icon `x1` strictly outside redaction `x0` (1–2 pt clearance) |
| **Hidden / Occluded Ghost Text** | Flagged in `HAZARDS` (light cover rect over text) | Cross-check original PNG; never translate or redraw hidden text |
| **Vertical Line BBox Overlap** | Flagged in `HAZARDS` (`line[i].y1 > line[i+1].y0`) | Split redaction below `y1` or redact & redraw adjacent lines together |
| **Hanging Indent First-Letter Leak** | Detected from per-line `origin`/`bbox` in `inspect.txt` | Split redaction for line 1 vs lines 2+ and pass `first_line_x` + `x` |
| **Prose Inside Math Equations** | Exact char-level rects via `find_subspan_rects()` | Redact and replace *only* prose words (`with`, `s.t.`, `width`) |
| **Stray Fraction / Norm Vector Bars** | Visual check after `PDF_REDACT_LINE_ART_NONE` | Cover stray stroke via `cover_rect()` (auto-samples border background) |
| **Text Expansion (15–25%)** | Enforced by `max_x`, `max_y`, `forbidden_rects` | Enable `auto_fit=True` (`min_scale=0.82`) to prevent collisions |
| **Repeated Template Banners** | Reported in `Shared raster images` & `manifest.json` | Localize PNG once; `replace_image(xref)` updates all pages at once |

---

## Script & Language Coverage

| Script Family | Example Languages | Renderer | Built-In Behavior |
| :--- | :--- | :--- | :--- |
| **Latin** | English, Turkish, German, French, Spanish, Polish, Vietnamese, Portuguese, Italian, Dutch | `render_paragraph()` | Word-level wrapping, diacritic glyph verification, inline math/styles |
| **Cyrillic & Greek** | Russian, Ukrainian, Greek | `render_paragraph()` | Full Unicode font matching + `SCRIPT_PRESETS` (`ru`, `el`) |
| **CJK** | Chinese, Japanese, Korean | `render_paragraph()` | Automatic character-level wrapping, CJK punctuation attachment, Noto/Source Han/built-in CJK fallbacks |
| **RTL & Complex Shaping** | Arabic, Persian, Hebrew, Devanagari, Thai | `render_html_box(..., rtl=True)` | Delegates BiDi ordering & ligature shaping to PyMuPDF's HarfBuzz HTML engine |

---

## Prerequisites

- **Python 3.10+**
- **[PyMuPDF](https://pymupdf.readthedocs.io/) >= 1.24.0** (`pip install "pymupdf>=1.24.0"`) — required for `insert_htmlbox` and `replace_image`
- **[Pillow](https://python-pillow.org/)** (`pip install pillow`) — optional, needed only when editing text inside embedded raster diagrams

---

## Installation

Clone this repository and copy the self-contained `pdf-layout-translate/` folder into your agent's skills directory:

- **Project-specific (Agent Skills standard):** `<your-project>/.agents/skills/pdf-layout-translate/`
- **Global (Antigravity):** `~/.gemini/config/skills/pdf-layout-translate/`

---

## Usage

### With an AI Agent

Prompt your agent naturally with the PDF path and desired target language:

- *"Translate `lecture_07.pdf` into Turkish preserving the exact layout, colors, equations, and diagram labels."*
- *"Translate `slides.pdf` into German keeping the exact same visual appearance and zero overlap."*
- *"`sunum.pdf` dosyasını birebir aynı görünümde ve layout bozulmadan İngilizceye çevir."*

> [!TIP]
> Unless you specify a custom output path, translated files are saved alongside the input as `<original_stem>_<target_lang_code>.pdf` (e.g., `slides.pdf` -> `slides_tr.pdf`, `slides_de.pdf`, `slides_en.pdf`), leaving the original PDF untouched.

### Direct CLI Usage

Use `python -B` to prevent writing `__pycache__` inside shared or read-only skill folders:

```bash
# 1. Inspect page geometry, real font names, shared images, and layout hazards
python -B pdf-layout-translate/scripts/inspect_pdf.py input.pdf --out work/inspect.txt --extract-fonts work/fonts

# 2. Extract unique embedded raster images (xref_<id>.png + manifest.json)
python -B pdf-layout-translate/scripts/extract_images.py extract input.pdf work/raw_images

# 3. (Optional) Batch-replace localized xref_<id>.png files back into a PDF
python -B pdf-layout-translate/scripts/extract_images.py replace input.pdf work/localized_images work/images_replaced.pdf

# 4. Audit the saved PDF from disk and render 150 DPI PNGs for visual inspection
python -B pdf-layout-translate/scripts/audit_pdf.py translated.pdf \
  --render-dir work/pages \
  --source-lang en \
  --compare-original input.pdf \
  --out-audit work/audit.txt
```

<details>
<summary><strong>Minimal <code>pdf_engine.py</code> Python API Example</strong></summary>

```python
import sys
import fitz

sys.path.insert(0, "pdf-layout-translate/scripts")
from pdf_engine import (
    FONTS, Run, safe_redact, render_paragraph, render_html_box,
    draw_title, find_subspan_rects, cover_rect, extract_required_chars,
)

# 1. Bind fonts via 3-tier resolution for exact glyph coverage in any target language
translated_texts = [
    "Doğrusal Sınıflandırıcı",
    "Marjin genişliği ile orantılıdır.",
]
req_chars = extract_required_chars(translated_texts)
FONTS.auto_bind_from_pdf("input.pdf", required_chars=req_chars, out_dir="work/fonts")

# 2. Edit page in place
doc = fitz.open("input.pdf")
page = doc[0]

# Redact text only (vector drawings and raster images remain untouched)
safe_redact(page, [(72, 48, 520, 82), (72, 110, 480, 155)])

# Render title and rich inline-styled paragraph with collision guards
draw_title(page, "Doğrusal Sınıflandırıcı", y=74, size=22, x=72, max_x=520, color="#1a365d")
render_paragraph(
    page,
    runs=[
        Run("Marjin genişliği ", font="sans", size=12),
        Run("2", font="serif_i", size=12, frac=("2", "‖w‖")),
        Run(" ile orantılıdır.", font="sans", size=12),
    ],
    x=72, y=130, max_x=480, leading=16, max_y=180, auto_fit=True,
)

# For RTL / complex shaping (Arabic, Persian, Hebrew, Devanagari, Thai):
# render_html_box(page, "<p>المصنّف الخطي</p>", (72, 200, 480, 260), rtl=True)

doc.save("input_tr.pdf", garbage=3, deflate=True)
doc.close()
```

</details>

<details>
<summary><strong>Supported <code>audit_pdf.py --source-lang</code> Stopword Codes</strong></summary>

`en`, `tr`, `de`, `fr`, `es`, `it`, `pt`, `ru`, `pl`, `nl`, or `none` (to disable leftover-word scanning, e.g., when rendering the original PDF for side-by-side reference).

</details>

---

## Evaluations (`pdf-layout-translate/evals/evals.json`)

[`pdf-layout-translate/evals/evals.json`](./pdf-layout-translate/evals/evals.json) provides reusable benchmark prompts and expected assertions for testing skill performance on math-heavy slides and multi-column visual layouts. To keep the repository free of copyrighted materials, `"files": []` is intentionally left empty—attach your own sample PDFs locally when running evaluations.

---

## License & Dependencies

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see [`LICENSE`](./LICENSE) for the full text.

- **PyMuPDF (`fitz`):** Dual-licensed under **GNU AGPL-3.0** and commercial licenses by Artifex Software, fully compatible with this repository's AGPL-3.0 license.
- **Pillow (`PIL`):** Licensed under the MIT-CMU license.
- **Fonts:** This repository bundles no proprietary fonts. When using Tier 1 (embedded PDF extraction) or Tier 2 (local OS font matching), users are responsible for respecting the font licenses applicable to their own documents and operating system when redistributing translated PDFs.
