"""Extract unique embedded raster images from a PDF and batch-replace localized PNGs by xref."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import fitz


def cmd_extract(pdf_path: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf_path))
    manifest: dict[int, dict] = {}

    for pno, page in enumerate(doc):
        for info in page.get_images(full=True):
            xref = info[0]
            rects = [[round(v, 2) for v in r] for r in page.get_image_rects(xref)]
            if xref not in manifest:
                pix = fitz.Pixmap(doc, xref)
                if pix.n - pix.alpha > 3:  # Convert CMYK to RGB
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                out_file = out_dir / f"xref_{xref}.png"
                pix.save(str(out_file))
                manifest[xref] = {
                    "xref": xref,
                    "file": str(out_file),
                    "width": pix.width,
                    "height": pix.height,
                    "occurrences": [],
                }
            manifest[xref]["occurrences"].append({"page": pno + 1, "rects": rects})

    doc.close()
    manifest_list = sorted(manifest.values(), key=lambda x: x["xref"])
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest_list, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Extracted {len(manifest_list)} unique images to {out_dir}")


def cmd_replace(pdf_path: Path, localized_dir: Path, out_pdf: Path) -> None:
    doc = fitz.open(str(pdf_path))
    img_map: dict[int, Path] = {}
    for p in localized_dir.glob("xref_*.png"):
        try:
            xref = int(p.stem.split("_", 1)[1])
            img_map[xref] = p
        except ValueError:
            continue

    replaced: set[int] = set()
    for page in doc:
        for info in page.get_images(full=True):
            xref = info[0]
            if xref in img_map and xref not in replaced:
                page.replace_image(xref, filename=str(img_map[xref]))
                replaced.add(xref)
        if replaced == set(img_map.keys()):
            break

    missing = sorted(set(img_map.keys()) - replaced)
    if missing:
        print(f"Warning: xrefs not referenced in PDF: {missing}")

    doc.save(str(out_pdf), garbage=3, deflate=True)
    doc.close()
    print(f"Replaced {len(replaced)} image xrefs ({sorted(replaced)}) -> {out_pdf}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract or batch-replace embedded PDF raster images by xref.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extract", help="Extract unique embedded images as xref_<id>.png")
    p_ext.add_argument("pdf")
    p_ext.add_argument("out_dir")

    p_rep = sub.add_parser("replace", help="Replace matching xref_<id>.png files in a PDF")
    p_rep.add_argument("pdf")
    p_rep.add_argument("localized_dir")
    p_rep.add_argument("out_pdf")

    args = ap.parse_args()
    if args.cmd == "extract":
        cmd_extract(Path(args.pdf), Path(args.out_dir))
    else:
        cmd_replace(Path(args.pdf), Path(args.localized_dir), Path(args.out_pdf))


if __name__ == "__main__":
    main()
