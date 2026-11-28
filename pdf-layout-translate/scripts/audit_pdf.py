"""Audit a translated PDF from disk: verify glyphs, render PNGs, detect text collisions & leftover source words."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys
import fitz

SOURCE_STOPWORDS: dict[str, list[str]] = {
    "en": [
        "the", "and", "with", "which", "this", "that", "from", "where", "between",
        "because", "there", "since", "these", "those", "allow", "using", "found",
        "could", "would", "should", "given", "therefore", "hence", "following",
        "below", "above", "example", "introduction", "outline", "summary",
        "conclusion", "however", "whereas", "although", "through", "without",
    ],
    "tr": [
        "ve", "ile", "için", "olarak", "ancak", "çünkü", "dolayısıyla", "aşağıdaki",
        "yukarıdaki", "örnek", "giriş", "sonuç", "şekilde", "olduğu", "olmayan",
    ],
    "de": [
        "und", "oder", "aber", "weil", "durch", "zwischen", "beispiel", "einführung",
        "zusammenfassung", "jedoch", "während", "folgende",
    ],
    "fr": [
        "avec", "dans", "pour", "parce", "entre", "exemple", "donc", "ainsi",
        "cependant", "suivant", "toujours", "plusieurs",
    ],
    "es": [
        "para", "como", "porque", "entre", "ejemplo", "introducción", "resumen",
        "conclusión", "aunque", "durante", "siguiente", "mediante",
    ],
    "it": [
        "come", "perché", "esempio", "introduzione", "conclusione", "tuttavia",
        "mentre", "seguente", "attraverso", "oppure",
    ],
    "pt": [
        "para", "como", "porque", "entre", "exemplo", "introdução", "conclusão",
        "entretanto", "durante", "seguinte", "através",
    ],
    "ru": [
        "который", "между", "потому", "пример", "введение", "заключение",
        "однако", "следующий", "через", "используя",
    ],
    "pl": [
        "który", "między", "ponieważ", "przykład", "wprowadzenie", "wniosek",
        "jednak", "następujący", "przez",
    ],
    "nl": [
        "tussen", "omdat", "voorbeeld", "inleiding", "conclusie", "echter",
        "volgende", "zonder", "tijdens",
    ],
}


def _check_overlaps(page: fitz.Page) -> list[str]:
    """Flag non-trivial bounding-box collisions between distinct non-symbol text spans."""
    boxes: list[tuple[fitz.Rect, str]] = []
    for b in page.get_text("dict").get("blocks", []):
        if b.get("type") != 0:
            continue
        for line in b.get("lines", []):
            for s in line.get("spans", []):
                txt = s.get("text", "").strip()
                if len(txt) < 2:
                    continue
                low = s.get("font", "").lower()
                if any(k in low for k in ("math", "symbol", "wingding", "webding")):
                    continue
                r = fitz.Rect(s["bbox"])
                # Shrink slightly vertically to ignore normal ascender/descender tightness
                tight = fitz.Rect(r.x0 + 0.5, r.y0 + r.height * 0.18, r.x1 - 0.5, r.y1 - r.height * 0.18)
                if tight.width > 1 and tight.height > 1:
                    boxes.append((tight, txt))

    hits: list[str] = []
    for i in range(len(boxes)):
        ra, ta = boxes[i]
        for j in range(i + 1, len(boxes)):
            rb, tb = boxes[j]
            if not ra.intersects(rb):
                continue
            inter = ra & rb
            min_area = min(ra.get_area(), rb.get_area())
            if min_area > 0 and (inter.get_area() / min_area) > 0.25 and inter.width > 4.0 and inter.height > 2.5:
                hits.append(f"{ta[:35]!r} overlaps {tb[:35]!r} (area_ratio={inter.get_area()/min_area:.2f})")
    return hits


def main() -> None:
    ap = argparse.ArgumentParser(description="Audit translated PDF quality and render review PNGs.")
    ap.add_argument("pdf", help="Translated PDF path")
    ap.add_argument("--render-dir", required=True, help="Directory to render page_XX.png images")
    ap.add_argument("--dpi", type=int, default=150, help="Render DPI (default: 150)")
    ap.add_argument("--source-lang", default="en", help="Source language code for leftover word scan (default: en, or 'none')")
    ap.add_argument("--compare-original", help="Optional original PDF path to assert page count & dimensions")
    ap.add_argument("--out-audit", help="Optional path to save full extracted text audit")
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    render_dir = Path(args.render_dir)
    render_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(str(pdf_path))
    orig_issues: list[str] = []
    if args.compare_original:
        orig = fitz.open(str(args.compare_original))
        if len(orig) != len(doc):
            orig_issues.append(f"Page count mismatch: original={len(orig)}, translated={len(doc)}")
        else:
            for i in range(len(orig)):
                if abs(orig[i].rect.width - doc[i].rect.width) > 1 or abs(orig[i].rect.height - doc[i].rect.height) > 1:
                    orig_issues.append(
                        f"Page {i+1} size mismatch: orig={orig[i].rect} vs new={doc[i].rect}"
                    )
        orig.close()

    words = SOURCE_STOPWORDS.get(args.source_lang.lower(), [])
    word_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.IGNORECASE) if words else None

    mat = fitz.Matrix(args.dpi / 72.0, args.dpi / 72.0)
    bad_chars = 0
    suspicious_hits: list[tuple[int, str, str]] = []
    overlap_hits: list[tuple[int, str]] = []
    audit_lines: list[str] = []

    for pno, page in enumerate(doc):
        pix = page.get_pixmap(matrix=mat, alpha=False)
        pix.save(str(render_dir / f"page_{pno + 1:02d}.png"))

        audit_lines.append(f"=== PAGE {pno + 1} ===")
        for b in page.get_text("dict").get("blocks", []):
            if b.get("type") != 0:
                continue
            for line in b.get("lines", []):
                line_text = "".join(s.get("text", "") for s in line.get("spans", []))
                if "\ufffd" in line_text:
                    bad_chars += 1
                    print(f"[ERROR] Replacement char (U+FFFD) on Page {pno + 1}: {line_text!r}")
                bbox = tuple(round(v, 1) for v in line["bbox"])
                audit_lines.append(f"  {bbox}: {line_text}")
                if word_re and "@" not in line_text and "http" not in line_text.lower():
                    m = word_re.search(line_text)
                    if m:
                        suspicious_hits.append((pno + 1, m.group(0), line_text))

        for ov in _check_overlaps(page):
            overlap_hits.append((pno + 1, ov))

    doc.close()

    if args.out_audit:
        Path(args.out_audit).write_text("\n".join(audit_lines), encoding="utf-8")

    print(f"Rendered {len(list(render_dir.glob('page_*.png')))} pages at {args.dpi} DPI to {render_dir}")
    print(f"Replacement characters (U+FFFD): {bad_chars}")
    if orig_issues:
        print(f"Original comparison issues ({len(orig_issues)}):")
        for item in orig_issues:
            print(" ", item)
    if overlap_hits:
        print(f"Potential text overlaps ({len(overlap_hits)}):")
        for pno, msg in overlap_hits[:20]:
            print(f"  Page {pno}: {msg}")
    else:
        print("Potential text overlaps: 0")

    if suspicious_hits:
        print(f"Potential leftover '{args.source_lang}' words ({len(suspicious_hits)}):")
        for pno, w, txt in suspicious_hits[:25]:
            print(f"  Page {pno} [{w}]: {txt}")
    else:
        print(f"Potential leftover '{args.source_lang}' words: 0")

    if bad_chars > 0 or orig_issues:
        sys.exit(1)


if __name__ == "__main__":
    main()
