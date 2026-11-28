"""Inspect a PDF's exact text geometry, styles, embedded images, fonts, and layout hazards.

Outputs a compact human-readable report (and optional JSON) highlighting:
- Exact per-span font, size, color, baseline origin (x, y), and bbox
- Wingdings / Symbol / PUA icon spans to preserve outside redaction boxes
- Vertically overlapping adjacent lines (redaction bleed hazards)
- Filled vector cover rectangles that may hide occluded/ghost text (common in PowerPoint PDFs)
- Embedded raster images with xrefs, bboxes, and cross-page sharing counts
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import fitz

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_engine import extract_pdf_fonts, int_color_to_hex  # noqa: E402


def _parse_pages(spec: str | None, total: int) -> list[int]:
    if not spec:
        return list(range(total))
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a) - 1, int(b)))
        else:
            out.append(int(part) - 1)
    return [p for p in out if 0 <= p < total]


def _is_symbol_span(font_name: str, text: str) -> bool:
    low = font_name.lower()
    if any(k in low for k in ("wingding", "webding", "symbol", "zapfding")):
        return True
    return any(0xE000 <= ord(c) <= 0xF8FF for c in text)


def inspect_pdf(pdf_path: Path, pages: list[int]) -> dict:
    doc = fitz.open(str(pdf_path))
    # Map PDF font keys (e.g. 'CIDFont+F1') to real internal font names from embedded streams
    font_real_names: dict[str, str] = {}
    seen_font_xrefs: set[int] = set()
    # Count how many pages reference each image xref across entire doc
    xref_pages: dict[int, list[int]] = {}
    for pno in range(len(doc)):
        for info in doc[pno].get_images(full=True):
            xref_pages.setdefault(info[0], []).append(pno + 1)
        for f_info in doc[pno].get_fonts(full=True):
            fxref, basefont = f_info[0], f_info[3]
            if fxref in seen_font_xrefs:
                continue
            seen_font_xrefs.add(fxref)
            _, ext, _, content = doc.extract_font(fxref)
            if content and ext in ("ttf", "otf", "ttc"):
                try:
                    real_n = fitz.Font(fontbuffer=content).name
                    if real_n:
                        font_real_names[basefont] = real_n
                except Exception:
                    pass

    report = {
        "file": str(pdf_path),
        "total_pages": len(doc),
        "fonts": font_real_names,
        "shared_images": {str(k): v for k, v in xref_pages.items() if len(v) > 1},
        "pages": [],
    }

    for pno in pages:
        page = doc[pno]
        # Collect large filled rectangles (potential cover/background shapes)
        cover_rects: list[dict] = []
        for d in page.get_drawings():
            fill = d.get("fill")
            if fill is None:
                continue
            r = d["rect"]
            if r.width >= 20 and r.height >= 8 and (r.width * r.height) < (page.rect.width * page.rect.height * 0.7):
                cover_rects.append({
                    "bbox": [round(v, 2) for v in r],
                    "fill_rgb": [round(v, 3) for v in fill],
                })

        images_info = []
        for info in page.get_images(full=True):
            xref = info[0]
            rects = page.get_image_rects(xref)
            images_info.append({
                "xref": xref,
                "pixel_size": [info[2], info[3]],
                "shared_on_pages": len(xref_pages.get(xref, [])),
                "rects": [[round(v, 2) for v in r] for r in rects],
            })

        lines_out = []
        tdict = page.get_text("dict")
        for b in tdict.get("blocks", []):
            if b.get("type") != 0:
                continue
            for line in b.get("lines", []):
                spans_out = []
                for s in line.get("spans", []):
                    txt = s.get("text", "")
                    if not txt:
                        continue
                    sb = [round(v, 2) for v in s["bbox"]]
                    org = [round(v, 2) for v in s["origin"]]
                    spans_out.append({
                        "font": s["font"],
                        "real_font": font_real_names.get(s["font"], s["font"]),
                        "size": round(s["size"], 2),
                        "color": int_color_to_hex(s["color"]),
                        "origin": org,
                        "bbox": sb,
                        "is_symbol": _is_symbol_span(font_real_names.get(s["font"], s["font"]), txt),
                        "text": txt,
                    })
                if spans_out:
                    lines_out.append({
                        "bbox": [round(v, 2) for v in line["bbox"]],
                        "spans": spans_out,
                    })

        # Sort lines top-to-bottom, left-to-right and detect vertical overlap hazards
        lines_out.sort(key=lambda ln: (ln["bbox"][1], ln["bbox"][0]))
        hazards: list[str] = []
        for i in range(len(lines_out) - 1):
            a = lines_out[i]["bbox"]
            for j in range(i + 1, min(len(lines_out), i + 8)):
                b = lines_out[j]["bbox"]
                if b[1] > a[3] + 2.0:
                    break
                # Overlapping horizontally AND vertically
                if min(a[2], b[2]) > max(a[0], b[0]) + 4 and a[3] > b[1] + 0.5 and abs(a[1] - b[1]) > 3.0:
                    txt_a = "".join(s["text"] for s in lines_out[i]["spans"])[:40]
                    txt_b = "".join(s["text"] for s in lines_out[j]["spans"])[:40]
                    hazards.append(
                        f"Vertical bbox overlap ({a[3]:.1f} > {b[1]:.1f}): {txt_a!r} vs {txt_b!r}"
                    )

        # Detect text spans potentially covered by a solid fill rect (light-colored PowerPoint cover box)
        for ln in lines_out:
            lb = fitz.Rect(ln["bbox"])
            for cr in cover_rects:
                crr = fitz.Rect(cr["bbox"])
                if crr.contains(lb) and all(c > 0.88 for c in cr["fill_rgb"]):
                    txt = "".join(s["text"] for s in ln["spans"])[:50]
                    hazards.append(
                        f"Possible hidden/occluded text inside light fill rect {cr['bbox']}: {txt!r}"
                    )
                    break

        report["pages"].append({
            "page_num": pno + 1,
            "size": [round(page.rect.width, 2), round(page.rect.height, 2)],
            "images": images_info,
            "lines": lines_out,
            "hazards": hazards,
        })

    doc.close()
    return report


def format_text_report(rep: dict) -> str:
    out = [f"PDF: {rep['file']} ({rep['total_pages']} pages)"]
    if rep.get("fonts"):
        out.append("Embedded fonts (PDF key -> real name):")
        for fk, rn in rep["fonts"].items():
            out.append(f"  {fk} -> {rn}")
    if rep["shared_images"]:
        out.append("Shared raster images across multiple pages:")
        for xref, plist in rep["shared_images"].items():
            out.append(f"  xref={xref}: appears on {len(plist)} pages ({plist[:8]}{'...' if len(plist) > 8 else ''})")
    for p in rep["pages"]:
        out.append(f"\n================ PAGE {p['page_num']} ({p['size'][0]} x {p['size'][1]} pt) ================")
        if p["images"]:
            out.append("IMAGES:")
            for img in p["images"]:
                out.append(
                    f"  xref={img['xref']} px={tuple(img['pixel_size'])} shared={img['shared_on_pages']} rects={img['rects']}"
                )
        if p["hazards"]:
            out.append("HAZARDS:")
            for h in p["hazards"]:
                out.append(f"  [!] {h}")
        out.append("TEXT LINES:")
        for ln in p["lines"]:
            out.append(f"  LINE {tuple(ln['bbox'])}")
            for s in ln["spans"]:
                tag = " [SYMBOL/KEEP]" if s["is_symbol"] else ""
                rf = s.get("real_font", s["font"])
                flabel = f"{s['font']} [{rf}]" if rf != s["font"] else s["font"]
                out.append(
                    f"    ({flabel}, {s['size']}pt, {s['color']}, org={tuple(s['origin'])}, bb={tuple(s['bbox'])}){tag}: {s['text']!r}"
                )
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description="Inspect PDF layout geometry, fonts, images, and hazards.")
    ap.add_argument("pdf", help="Input PDF path")
    ap.add_argument("--pages", help="1-based page list/ranges, e.g. '1,3-5'")
    ap.add_argument("--out", help="Write readable text report to file")
    ap.add_argument("--json", dest="json_out", help="Write structured JSON report to file")
    ap.add_argument("--extract-fonts", help="Directory to extract embedded TTF/OTF fonts from PDF")
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    doc = fitz.open(str(pdf_path))
    pages = _parse_pages(args.pages, len(doc))
    doc.close()

    if args.extract_fonts:
        saved = extract_pdf_fonts(pdf_path, args.extract_fonts, register=False)
        print(f"Extracted {len(saved)} embedded fonts to {args.extract_fonts}")

    rep = inspect_pdf(pdf_path, pages)
    txt = format_text_report(rep)
    if args.out:
        Path(args.out).write_text(txt, encoding="utf-8")
        print(f"Wrote text report: {args.out}")
    else:
        print(txt)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote JSON report: {args.json_out}")


if __name__ == "__main__":
    main()
