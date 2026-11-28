# Edge Cases & Layout Pitfalls Reference

Read this guide when working on complex slide decks, math-heavy documents, or presentation-exported
PDFs where naive text replacement breaks.

---

## 1. Legacy Symbol / PUA Icons (`✓`, `➢`, `➔`, `•`)

Presentation tools frequently embed bullets, checkmarks, and arrows using legacy symbol fonts whose
glyphs sit in the Unicode Private Use Area (`U+F0FC`, `U+F0D8`, `U+F0E8`).

- **Why redrawing fails:** FreeType / PyMuPDF often reports `has_glyph() == 0` for PUA codepoints
  and renders empty tofu boxes or wrong glyphs.
- **Solution:** Never include `[SYMBOL/KEEP]` spans inside your redaction rectangles. Start the
  redaction box `x0` 1–2 pt to the right of the icon's `bbox.x1`.
- **Exception (reflowed multi-bullet columns):** If a narrow column requires full vertical reflow
  because translations change line counts, redraw standard Unicode round bullets (`•`) using a
  normal Unicode sans font (`draw_bullet(..., font_key="sans")`), never legacy PUA symbol fonts.

## 2. Multi-Line Hanging Indents (The Surviving First-Letter Trap)

When a bulleted paragraph wraps onto line 2, line 1 text often starts to the right of the bullet
(e.g., `x = 111`), while line 2 sometimes starts further left (e.g., `x = 104`, near or under the
bullet).

- **Symptom:** A single redaction box starting at `x0 = 110` preserves the bullet on line 1, but
  leaves the first character of line 2 untouched on the page.
- **Solution:** Split the redaction into two rectangles:
  - Line 1: `(bullet_x1 + 1.0, line1_y0, max_x, line1_y1)`
  - Lines 2+: `(line2_x0 - 1.0, line1_y1, max_x, last_line_y1)`
  And pass `first_line_x=line1_x, x=line2_x` to `render_paragraph`.

## 3. Hidden / Occluded Text Under Cover Shapes

Slide authors frequently hide an old equation or label by placing a slide-colored rectangle on top
of it rather than deleting the underlying text box.

- **Symptom:** `page.get_text()` and `find_subspan_rects()` still detect the buried text underneath
  the rectangle. If you translate and draw it, your new text is appended at the **top** of the
  content stream, causing ghost words to appear in blank space.
- **Solution:** Check the `HAZARDS` section of `inspect_pdf.py` output (`Possible hidden/occluded
  text inside light fill rect`) and compare against rendered PNGs of the original PDF. Skip
  anything that is invisible in the original render.

## 4. Vertically Overlapping Line Bounding Boxes

In dense slides (especially lines containing subscripts, superscripts, or math fonts), line `N`'s
descender/subscript `bbox.y1` can extend 1–2 pt *below* line `N+1`'s ascender `bbox.y0`.

- **Symptom:** Redacting line `N+1` with `y0 = line_{N+1}.y0` intersects line `N`'s spans and
  erases an entire untouched equation on line `N`.
- **Solution:** When `inspect_pdf.py` reports a `Vertical bbox overlap` hazard between an equation
  line and a prose line, either split redaction strictly below line `N`'s `y1` or redact and redraw
  both lines together.

## 5. Surgical Word Replacement Inside Math Equations

For equations containing 1–2 prose words (e.g., `min 1/2 ||w||^2 s.t. y_i(...) >= 1`,
`y = wx + b with w = (1/0) and b = -3`, or `... = width = 2/||w||`):

1. Locate the exact word bounds using `find_subspan_rects(page, clip_rect, target_substr)` **before**
   applying redactions.
2. Pad the redaction rect by only `0.3–0.5 pt` so adjacent math glyphs remain untouched.
3. Measure the available horizontal width (`bb.width`). If the literal translation is wider than
   `bb.width`, prefer a concise, mathematically natural equivalent (or slightly scaled italic/sans
   label) rather than overlapping adjacent variables.

## 6. Leftover Vector Strokes After Redacting Inline Fractions or Norms

Because `safe_redact` passes `graphics=PDF_REDACT_LINE_ART_NONE`, vector horizontal fraction bars
and vertical norm bars (`||w||`) stay on the page even after the numerator/denominator text is
redacted.

- **Solution:** After calling `safe_redact`, call `cover_rect(page, old_bar_rect)` to paint over
  only the stray vector stroke using the automatically sampled surrounding background color, then
  redraw the fraction or norm cleanly with `Run(..., frac=(num, den))` or `Run(..., norm=True)`.

## 7. Math & Diacritic Font Portability (Zero Proprietary Dependencies)

- Prefer open-source Unicode fonts (`Carlito`, `Caladea`, `Liberation`, `Noto`, `DejaVu`,
  `STIX Two Math`) and `inspect_pdf.py --extract-fonts work/fonts` + `FONTS.register_dir("work/fonts")`
  for fonts embedded in the source PDF.
- **Avoid TTC subfont mismatches on SMP math glyphs:** Multi-face `.ttc` containers load subfont
  index 0 by default, which can mis-encode Supplementary Multilingual Plane math characters
  (`U+1D400–U+1D7FF`) in the searchable text layer. For inline italic math variables inside prose
  (`w`, `x`, `b`, `y`), prefer `Run("w", "serif_i", size)` with standard ASCII letters — it renders
  crisp math italics across all OSes and keeps the PDF text layer cleanly searchable.
- Never put math symbols inside a sans-serif font that lacks them; `pdf_engine.py` enforces glyph
  presence automatically via `FONTS.verify_text`.

## 8. Shared Raster Image XRefs & Pixel-Exact Localization

- A slide template banner often shares a single image `xref` across every page. Calling
  `page.replace_image(xref, filename=...)` once updates every page automatically.
- Keep localized PNGs at the **exact original pixel width and height** so the PDF's image
  transformation matrix displays them without stretching or blurriness.
- When erasing source text inside a diagram PNG, sample the surrounding pixels rather than filling
  with pure `#FFFFFF` — off-white/tinted diagrams immediately reveal pure-white patches.

## 9. Windows Shell Encoding

On Windows PowerShell, set `$env:PYTHONIOENCODING='utf-8'` before running Python scripts that print
Unicode characters, and write reports via `--out` rather than PowerShell `>` redirection (which
writes UTF-16LE by default).
