"""Portable layout, glyph-verification, and rich-text rendering engine for in-place PDF translation.

Contains zero bundled or proprietary font binaries. Resolves open-source fonts first
(DejaVu, Liberation, Noto, Carlito, Caladea, STIX Two Math), supports fonts extracted
directly from the user's input PDF, and falls back gracefully to fonts already installed
on the user's OS or PyMuPDF's built-in fonts.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import platform
import re
from typing import Iterable, Sequence
import fitz


def _system_font_dirs() -> list[Path]:
    dirs: list[Path] = []
    sys_name = platform.system()
    if sys_name == "Windows":
        win_dir = Path(os.environ.get("WINDIR", r"C:\Windows"))
        dirs.append(win_dir / "Fonts")
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            dirs.append(Path(local_app) / "Microsoft" / "Windows" / "Fonts")
    elif sys_name == "Darwin":
        dirs.extend([
            Path("/System/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ])
    else:
        dirs.extend([
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".local" / "share" / "fonts",
            Path.home() / ".fonts",
        ])
    return [d for d in dirs if d.exists()]


# 100% open-source font candidates; falls back to PyMuPDF's built-in URW fonts if none are installed.
DEFAULT_FONT_CANDIDATES: dict[str, list[str]] = {
    "sans": [
        "Carlito-Regular.ttf", "LiberationSans-Regular.ttf", "NotoSans-Regular.ttf", "DejaVuSans.ttf",
    ],
    "sans_b": [
        "Carlito-Bold.ttf", "LiberationSans-Bold.ttf", "NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf",
    ],
    "sans_i": [
        "Carlito-Italic.ttf", "LiberationSans-Italic.ttf", "NotoSans-Italic.ttf", "DejaVuSans-Oblique.ttf",
    ],
    "sans_bi": [
        "Carlito-BoldItalic.ttf", "LiberationSans-BoldItalic.ttf", "NotoSans-BoldItalic.ttf", "DejaVuSans-BoldOblique.ttf",
    ],
    "sans_l": [
        "NotoSans-Light.ttf", "Carlito-Regular.ttf", "LiberationSans-Regular.ttf", "DejaVuSans-ExtraLight.ttf", "DejaVuSans.ttf",
    ],
    "serif": [
        "Caladea-Regular.ttf", "LiberationSerif-Regular.ttf", "NotoSerif-Regular.ttf", "DejaVuSerif.ttf",
    ],
    "serif_b": [
        "Caladea-Bold.ttf", "LiberationSerif-Bold.ttf", "NotoSerif-Bold.ttf", "DejaVuSerif-Bold.ttf",
    ],
    "serif_i": [
        "Caladea-Italic.ttf", "LiberationSerif-Italic.ttf", "NotoSerif-Italic.ttf", "DejaVuSerif-Italic.ttf",
    ],
    "math": [
        "STIXTwoMath-Regular.otf", "LatinModernMath-Regular.otf", "DejaVuMathTeXGyre.ttf",
        "DejaVuSerif.ttf", "LiberationSerif-Regular.ttf",
    ],
    "mono": [
        "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf", "NotoSansMono-Regular.ttf",
    ],
}

BUILTIN_FALLBACKS: dict[str, str] = {
    "sans": "helv",
    "sans_b": "hebo",
    "sans_i": "heit",
    "sans_bi": "hebi",
    "sans_l": "helv",
    "serif": "tiro",
    "serif_b": "tibo",
    "serif_i": "tiit",
    "math": "tiro",
    "mono": "cour",
}

OPEN_SOURCE_CJK_CANDIDATES: list[str] = [
    "NotoSansCJK-Regular.ttc",
    "NotoSansSC-Regular.otf",
    "NotoSansTC-Regular.otf",
    "NotoSansJP-Regular.otf",
    "NotoSansKR-Regular.otf",
    "SourceHanSansSC-Regular.otf",
    "SourceHanSansJP-Regular.otf",
    "SourceHanSansKR-Regular.otf",
    "DroidSansFallback.ttf",
    "DroidSansFallbackFull.ttf",
]

# Optional shorthand presets (prefer extract_required_chars(translated_texts) for exact coverage in any language)
SCRIPT_PRESETS: dict[str, str] = {
    "tr": "çğıöşüÇĞİÖŞÜ",
    "de": "äöüßÄÖÜ",
    "fr": "àâæçéèêëîïôœùûüÿÀÂÆÇÉÈÊËÎÏÔŒÙÛÜŸ",
    "es": "áéíóúüñ¿¡ÁÉÍÓÚÜÑ",
    "pt": "áàâãçéêíóôõúÁÀÂÃÇÉÊÍÓÔÕÚ",
    "pl": "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ",
    "vi": "ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ",
    "ru": "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    "el": "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρστυφχψωάέήίόύώ",
    "zh": "的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严",
    "ja": "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんアイウエオカキクケコサシスセソ日本語",
    "ko": "가나다라마바사아자차카타파하한국어모델벡터기계학습",
}


def extract_required_chars(texts: str | Iterable[str]) -> str:
    """Return deduplicated non-whitespace characters from translated text(s) for exact glyph verification."""
    chunks = [texts] if isinstance(texts, str) else list(texts)
    seen: list[str] = []
    seen_set: set[str] = set()
    for chunk in chunks:
        for ch in chunk:
            if ch in (" ", "\n", "\t", "\u00a0") or ch in seen_set:
                continue
            seen_set.add(ch)
            seen.append(ch)
    return "".join(seen)


def _is_cjk_char(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x3040 <= cp <= 0x30FF  # Hiragana & Katakana
        or 0x3400 <= cp <= 0x4DBF  # CJK Extension A
        or 0x4E00 <= cp <= 0x9FFF  # CJK Unified Ideographs
        or 0xAC00 <= cp <= 0xD7AF  # Hangul Syllables
        or 0x3000 <= cp <= 0x303F  # CJK Punctuation
        or 0xFF00 <= cp <= 0xFFEF  # Fullwidth forms
    )


def _pick_builtin_cjk_name(chars: str) -> str | None:
    has_hangul = any(0xAC00 <= ord(c) <= 0xD7AF for c in chars)
    has_kana = any(0x3040 <= ord(c) <= 0x30FF for c in chars)
    has_han = any(0x4E00 <= ord(c) <= 0x9FFF or 0x3400 <= ord(c) <= 0x4DBF for c in chars)
    if has_hangul:
        return "korea"
    if has_kana:
        return "japan"
    if has_han:
        return "china-s"
    return None

# Semantic aliases pointing to the generic families above
FONT_ALIASES: dict[str, str] = {
    "regular": "sans",
    "bold": "sans_b",
    "italic": "sans_i",
    "light": "sans_l",
    "math_i": "serif_i",
}


def hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    """Convert '#RRGGBB' into normalized PyMuPDF RGB tuple."""
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def int_color_to_hex(color_int: int) -> str:
    """Convert PyMuPDF span integer color to '#rrggbb'."""
    return f"#{color_int & 0xFFFFFF:06x}"


def _normalize_font_name(name: str) -> str:
    """Normalize a font name for vendor-neutral matching (strips subset tags, punctuation, suffixes)."""
    if "+" in name:
        prefix, rest = name.split("+", 1)
        if len(prefix) == 6 and prefix.isalpha():
            name = rest
    low = name.lower()
    # Strip common PostScript encoding suffixes (e.g. 'PSMT', 'MT') without hardcoding font brands
    low = re.sub(r"(psmt|mt)\b", "", low)
    low = low.replace("oblique", "italic")
    return re.sub(r"[^a-z0-9]+", "", low)


def _infer_generic_family(font_name: str) -> str:
    """Infer an open-source fallback key from generic typographic descriptors in a font name."""
    low = font_name.lower()
    if "math" in low:
        return "math"
    if any(k in low for k in ("mono", "code", "courier", "console", "fixed")):
        return "mono"
    is_bold = any(k in low for k in ("bold", "semibold", "demi", "heavy", "black"))
    is_italic = any(k in low for k in ("italic", "oblique", "slant"))
    is_light = any(k in low for k in ("light", "thin", "extralight", "hairline"))
    is_serif = any(k in low for k in ("serif", "roman", "garamond", "georgia", "palatino", "book", "charter", "minion"))
    if is_serif:
        if is_bold:
            return "serif_b"
        if is_italic:
            return "serif_i"
        return "serif"
    if is_bold and is_italic:
        return "sans_bi"
    if is_bold:
        return "sans_b"
    if is_italic:
        return "sans_i"
    if is_light:
        return "sans_l"
    return "sans"


def _font_supports_chars(font: fitz.Font, chars: str) -> bool:
    for ch in chars:
        if ch in (" ", "\n", "\t", "\u00a0"):
            continue
        if not font.has_glyph(ord(ch)):
            return False
    return True


class FontRegistry:
    """Lazy-cached PyMuPDF Font registry with 3-tier dynamic font matching and glyph verification.

    Tier 1: Embedded PDF font stream (if it contains all required target-language glyphs).
    Tier 2: Locally installed OS font dynamically matched by internal font name (no hardcoded brand names).
    Tier 3: Open-source Unicode font candidates or PyMuPDF built-in URW fallback fonts.
    """

    def __init__(self) -> None:
        self._fonts: dict[str, fitz.Font] = {}
        self._paths: dict[str, Path] = {}
        self._file_index: dict[str, Path] | None = None
        self._name_index: dict[str, list[Path]] | None = None

    def _build_index(self) -> dict[str, Path]:
        if self._file_index is None:
            idx: dict[str, Path] = {}
            for base in _system_font_dirs():
                for root, _, files in os.walk(base):
                    for fn in files:
                        low = fn.lower()
                        if low.endswith((".ttf", ".otf", ".ttc")) and low not in idx:
                            idx[low] = Path(root) / fn
            self._file_index = idx
        return self._file_index

    def _build_name_index(self) -> dict[str, list[Path]]:
        """Lazily index locally installed fonts by their internal metadata name (prefers TTF/OTF over TTC)."""
        if self._name_index is None:
            idx: dict[str, list[Path]] = {}
            for p in self._build_index().values():
                try:
                    f = fitz.Font(fontfile=str(p))
                    norm = _normalize_font_name(f.name or p.stem)
                except Exception:
                    continue
                if not norm:
                    continue
                idx.setdefault(norm, []).append(p)
                if norm.endswith("regular"):
                    short = norm[: -len("regular")]
                    if short:
                        idx.setdefault(short, []).append(p)
            # Prefer standalone .ttf/.otf files over multi-face .ttc containers
            for k, plist in idx.items():
                plist.sort(key=lambda path: (1 if path.suffix.lower() == ".ttc" else 0, len(path.name)))
            self._name_index = idx
        return self._name_index

    def register(self, key: str, font_path: str | Path) -> None:
        """Explicitly bind a logical font key to a local .ttf/.otf/.ttc file."""
        p = Path(font_path)
        if not p.exists():
            raise FileNotFoundError(f"Font file not found for key {key!r}: {p}")
        self._paths[key] = p
        self._fonts.pop(key, None)

    def register_font(self, key: str, font_obj: fitz.Font, source_path: Path | None = None) -> None:
        """Bind a pre-loaded fitz.Font (e.g., from an embedded PDF buffer) to a logical key."""
        self._fonts[key] = font_obj
        if source_path is not None:
            self._paths[key] = source_path

    def register_dir(self, directory: str | Path) -> list[str]:
        """Register extracted or custom fonts from a folder (auto-binding extracted math fonts)."""
        d = Path(directory)
        registered: list[str] = []
        if not d.exists():
            return registered
        for p in sorted(d.glob("*")):
            if p.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                continue
            stem_low = p.stem.lower()
            self.register(stem_low, p)
            registered.append(stem_low)
            if "math" in stem_low:
                self.register("math", p)
        return registered

    def match_system_font(self, real_font_name: str, required_chars: str = "") -> Path | None:
        """Dynamically locate a locally installed OS font matching real_font_name that supports required_chars."""
        norm = _normalize_font_name(real_font_name)
        if not norm:
            return None
        name_idx = self._build_name_index()
        candidates: list[Path] = []
        for probe in (norm, f"{norm}regular", norm[:-7] if norm.endswith("regular") else ""):
            if probe and probe in name_idx:
                candidates.extend(name_idx[probe])
        seen: set[Path] = set()
        for path in candidates:
            if path in seen:
                continue
            seen.add(path)
            try:
                f = fitz.Font(fontfile=str(path))
            except Exception:
                continue
            if not required_chars or _font_supports_chars(f, required_chars):
                return path
        return None

    def resolve_open_source_fallback(
        self,
        family_key: str,
        required_chars: str = "",
    ) -> tuple[Path | None, fitz.Font, str]:
        """Select the best open-source font (local or PyMuPDF built-in) that actually supports required_chars."""
        idx = self._build_index()
        candidates = list(DEFAULT_FONT_CANDIDATES.get(family_key, []))
        # Also consider open-source CJK fonts and broad-coverage Unicode sans/serif if needed
        if required_chars and any(_is_cjk_char(c) for c in required_chars):
            candidates = OPEN_SOURCE_CJK_CANDIDATES + candidates
        else:
            candidates.extend(["DejaVuSans.ttf", "NotoSans-Regular.ttf", "LiberationSans-Regular.ttf"])

        seen_cands: set[str] = set()
        for cand in candidates:
            low = cand.lower()
            if low in seen_cands:
                continue
            seen_cands.add(low)
            hit = idx.get(low)
            if hit is None:
                continue
            try:
                f = fitz.Font(fontfile=str(hit))
            except Exception:
                continue
            if not required_chars or _font_supports_chars(f, required_chars):
                return hit, f, str(hit)

        # Check PyMuPDF built-in CJK fonts when CJK script is present
        if required_chars:
            cjk_builtin = _pick_builtin_cjk_name(required_chars)
            if cjk_builtin:
                try:
                    cf = fitz.Font(cjk_builtin)
                    if _font_supports_chars(cf, required_chars):
                        return None, cf, f"builtin:{cjk_builtin}"
                except Exception:
                    pass

        builtin_name = BUILTIN_FALLBACKS.get(family_key, "helv")
        return None, fitz.Font(builtin_name), f"builtin:{builtin_name}"

    def auto_bind_from_pdf(
        self,
        pdf_path: str | Path,
        required_chars: str = "",
        out_dir: str | Path | None = None,
    ) -> dict[str, dict[str, str]]:
        """Inspect all fonts in pdf_path and bind each font key via 3-tier resolution:
        1) Embedded PDF font (if complete for required_chars),
        2) Dynamically matched locally installed OS font with the same real name,
        3) Open-source fallback matching inferred weight/style.

        Registers each font under its PDF span key (e.g. 'CIDFont+F1') AND populates matching
        generic family keys ('sans', 'sans_b', 'sans_l', 'serif', 'serif_i', 'math', 'mono')
        with the first matching document font so Run(..., font='sans') automatically mirrors the PDF.
        """
        doc = fitz.open(str(pdf_path))
        if out_dir is not None:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
        seen_xrefs: set[int] = set()
        bound_families: set[str] = set()
        report: dict[str, dict[str, str]] = {}

        for page in doc:
            for f_info in page.get_fonts(full=True):
                xref = f_info[0]
                basefont = f_info[3]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)

                _, ext, _, content = doc.extract_font(xref)
                real_name = basefont
                embedded_font: fitz.Font | None = None
                if content and ext in ("ttf", "otf", "ttc"):
                    try:
                        embedded_font = fitz.Font(fontbuffer=content)
                        if embedded_font.name:
                            real_name = embedded_font.name
                    except Exception:
                        embedded_font = None

                # Skip legacy symbol/icon fonts (preserve those outside redaction boxes)
                low_real = real_name.lower()
                if any(k in low_real for k in ("wingding", "webding", "symbol", "zapfding")):
                    report[basefont] = {"real_name": real_name, "tier": "skipped_symbol", "resolved": "preserve_in_place"}
                    continue

                family_key = _infer_generic_family(real_name)
                tier = ""
                resolved_desc = ""
                chosen_path: Path | None = None
                chosen_font: fitz.Font | None = None

                # Tier 1: Embedded font stream (only if it has all required target-language glyphs)
                if embedded_font is not None and required_chars and _font_supports_chars(embedded_font, required_chars):
                    tier = "tier1_embedded_pdf"
                    chosen_font = embedded_font
                    if out_dir is not None:
                        clean = re.sub(r"[^A-Za-z0-9_-]+", "_", real_name).strip("_")
                        dest = Path(out_dir) / f"{clean}_{xref}.{ext}"
                        dest.write_bytes(content)
                        chosen_path = dest
                        resolved_desc = str(dest)
                    else:
                        resolved_desc = f"embedded:xref_{xref}"
                else:
                    # Tier 2: Dynamically matched local OS font with the exact same real name
                    matched_path = self.match_system_font(real_name, required_chars=required_chars)
                    if matched_path is not None:
                        tier = "tier2_local_os_match"
                        chosen_path = matched_path
                        resolved_desc = str(matched_path)
                    else:
                        # Tier 3: Open-source fallback matching inferred generic family AND required_chars
                        tier = "tier3_open_source_fallback"
                        chosen_path, chosen_font, resolved_desc = self.resolve_open_source_fallback(
                            family_key, required_chars=required_chars
                        )

                if chosen_path is not None and chosen_font is None:
                    self.register(basefont, chosen_path)
                    if family_key not in bound_families:
                        self.register(family_key, chosen_path)
                        bound_families.add(family_key)
                elif chosen_font is not None:
                    self.register_font(basefont, chosen_font, chosen_path)
                    if family_key not in bound_families:
                        self.register_font(family_key, chosen_font, chosen_path)
                        bound_families.add(family_key)

                report[basefont] = {
                    "real_name": real_name,
                    "family_slot": family_key,
                    "tier": tier,
                    "resolved": resolved_desc,
                }

        doc.close()
        return report

    def resolve_path(self, key: str) -> Path | None:
        resolved_key = FONT_ALIASES.get(key, key)
        if resolved_key in self._paths:
            return self._paths[resolved_key]
        if key in self._paths:
            return self._paths[key]
        direct = Path(key)
        if direct.exists() and direct.is_file():
            self._paths[key] = direct
            return direct
        idx = self._build_index()
        candidates = DEFAULT_FONT_CANDIDATES.get(
            resolved_key,
            [f"{resolved_key}.ttf", f"{resolved_key}.otf", f"{resolved_key}.ttc"],
        )
        for cand in candidates:
            hit = idx.get(cand.lower())
            if hit is not None:
                self._paths[resolved_key] = hit
                return hit
        return None

    def get(self, key: str) -> fitz.Font:
        resolved_key = FONT_ALIASES.get(key, key)
        if resolved_key not in self._fonts:
            path = self.resolve_path(resolved_key)
            if path is not None:
                self._fonts[resolved_key] = fitz.Font(fontfile=str(path))
            else:
                builtin = BUILTIN_FALLBACKS.get(
                    resolved_key,
                    "hebo" if resolved_key.endswith("_b") else ("heit" if resolved_key.endswith("_i") else "helv"),
                )
                self._fonts[resolved_key] = fitz.Font(builtin)
        return self._fonts[resolved_key]

    def verify_text(self, key: str, text: str) -> None:
        """Raise ValueError immediately if any non-whitespace glyph is missing from the target font."""
        font = self.get(key)
        resolved_key = FONT_ALIASES.get(key, key)
        for ch in text:
            if ch in (" ", "\n", "\t", "\u00a0"):
                continue
            if not font.has_glyph(ord(ch)):
                raise ValueError(
                    f"Font {key!r} (resolved={self._paths.get(resolved_key)}) missing glyph for {ch!r} (U+{ord(ch):04X}) in {text!r}"
                )


FONTS = FontRegistry()


def extract_pdf_fonts(pdf_path: str | Path, out_dir: str | Path, register: bool = True) -> list[Path]:
    """Extract embedded TrueType/OpenType font streams from a PDF for local runtime use."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf_path))
    seen: set[int] = set()
    saved: list[Path] = []
    for page in doc:
        for f in page.get_fonts(full=True):
            xref = f[0]
            if xref in seen:
                continue
            seen.add(xref)
            name, ext, _, content = doc.extract_font(xref)
            if not content or ext not in ("ttf", "otf", "ttc"):
                continue
            clean_name = name.split("+")[-1] if "+" in name else name
            clean_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in clean_name)
            dest = out / f"{clean_name}_{xref}.{ext}"
            dest.write_bytes(content)
            saved.append(dest)
            if register and "math" in clean_name.lower():
                FONTS.register("math", dest)
    doc.close()
    return saved


@dataclass(frozen=True)
class Run:
    """Inline styled text fragment supporting optional sub/superscript/tilde/norm-bar/stacked-fraction."""

    text: str
    font: str = "sans"
    size: float = 11.0
    color: str = "#000000"
    dy: float = 0.0
    sub: bool = False
    sup: bool = False
    tilde: bool = False
    norm: bool = False
    frac: tuple[str, str] | None = None

    def scaled(self, factor: float) -> "Run":
        return Run(
            text=self.text,
            font=self.font,
            size=self.size * factor,
            color=self.color,
            dy=self.dy * factor,
            sub=self.sub,
            sup=self.sup,
            tilde=self.tilde,
            norm=self.norm,
            frac=self.frac,
        )

    def effective_size(self) -> float:
        if self.sub or self.sup:
            return self.size * 0.725
        return self.size

    def effective_dy(self) -> float:
        if self.sub:
            return self.dy + self.size * 0.21
        if self.sup:
            return self.dy - self.size * 0.36
        return self.dy


@dataclass
class PlacedGlyphRun:
    """Measured horizontal placement on a line."""

    text: str
    font_key: str
    size: float
    color: str
    width: float
    dx: float
    dy: float
    tilde: bool = False
    norm: bool = False
    frac: tuple[str, str] | None = None


def _measure_run_unit(text: str, run: Run) -> float:
    if run.frac is not None:
        num, den = run.frac
        fmath = FONTS.get(run.font)
        fsize = run.size * 0.73
        wn = fmath.text_length(num, fsize) + (6.5 if "‖" in num else 0.0)
        wd = fmath.text_length(den, fsize) + (6.5 if "‖" in den else 0.0)
        return max(wn, wd) + 6.0
    FONTS.verify_text(run.font, text)
    w = FONTS.get(run.font).text_length(text, run.effective_size())
    if run.norm:
        w += 0.56 * run.size
    return w


def _tokenize_runs(runs: Sequence[Run]) -> list[tuple[str, Run]]:
    units: list[tuple[str, Run]] = []
    for r in runs:
        if r.frac is not None:
            units.append(("__FRAC__", r))
            continue
        if r.sub or r.sup or r.norm or r.tilde:
            units.append((r.text, r))
            continue
        parts = r.text.split("\n")
        for idx, part in enumerate(parts):
            if idx > 0:
                units.append(("\n", Run("\n", r.font, r.size, r.color)))
            if not part:
                continue
            i = 0
            while i < len(part):
                if part[i] == " ":
                    j = i
                    while j < len(part) and part[j] == " ":
                        j += 1
                    units.append((part[i:j], r))
                    i = j
                elif _is_cjk_char(part[i]):
                    # Emit CJK ideographs/kana/hangul as individual wrappable units (no spaces needed)
                    units.append((part[i], r))
                    i += 1
                else:
                    j = i
                    while j < len(part) and part[j] != " " and not _is_cjk_char(part[j]):
                        j += 1
                    units.append((part[i:j], r))
                    i = j
    return units


def _group_wrap_clusters(units: list[tuple[str, Run]]) -> list[list[tuple[str, Run]]]:
    clusters: list[list[tuple[str, Run]]] = []
    cur: list[tuple[str, Run]] = []
    for txt, r in units:
        if txt == "\n":
            if cur:
                clusters.append(cur)
                cur = []
            clusters.append([("\n", r)])
            continue
        is_space = txt.strip() == "" and txt != "__FRAC__"
        is_attached = r.sub or r.sup or (
            txt != "__FRAC__" and txt[0] in ".,:;)?!%’'-。、，！？：；）》」』】"
        )
        if is_space:
            if cur:
                clusters.append(cur)
                cur = []
            cur.append((txt, r))
        elif is_attached or (cur and len(cur) == 1 and cur[0][0].strip() == "" and cur[0][0] != "__FRAC__"):
            cur.append((txt, r))
        else:
            if cur:
                clusters.append(cur)
            cur = [(txt, r)]
    if cur:
        clusters.append(cur)
    return clusters


def layout_paragraph(
    runs: Sequence[Run],
    x: float,
    y: float,
    max_x: float,
    leading: float,
    first_line_x: float | None = None,
) -> tuple[list[tuple[float, float, list[PlacedGlyphRun]]], float]:
    """Wrap runs cleanly inside [x, max_x] starting at (first_line_x or x, y). Returns (lines, end_y)."""
    units = _tokenize_runs(runs)
    clusters = _group_wrap_clusters(units)

    lines: list[tuple[float, float, list[PlacedGlyphRun]]] = []
    cur_line: list[PlacedGlyphRun] = []
    cur_start_x = first_line_x if first_line_x is not None else x
    cur_x = cur_start_x
    cur_y = y

    def flush_line() -> None:
        nonlocal cur_line, cur_x, cur_y, cur_start_x
        lines.append((cur_start_x, cur_y, cur_line))
        cur_line = []
        cur_start_x = x
        cur_x = x
        cur_y += leading

    for cl in clusters:
        if cl[0][0] == "\n":
            flush_line()
            continue

        cl_items: list[tuple[str, Run, float]] = []
        for txt, r in cl:
            w = _measure_run_unit(txt, r)
            cl_items.append((txt, r, w))
        total_w = sum(item[2] for item in cl_items)

        if not cur_line and cl_items and cl_items[0][0].strip() == "" and cl_items[0][0] != "__FRAC__":
            cl_items = cl_items[1:]
            total_w = sum(item[2] for item in cl_items)
            if not cl_items:
                continue

        if cur_line and cur_x + total_w > max_x + 0.05:
            flush_line()
            if cl_items and cl_items[0][0].strip() == "" and cl_items[0][0] != "__FRAC__":
                cl_items = cl_items[1:]
                total_w = sum(item[2] for item in cl_items)
                if not cl_items:
                    continue

        if cur_x + total_w > max_x + 0.2:
            raise ValueError(
                f"Cluster overflows max_x={max_x:.2f} (cur_x={cur_x:.2f}, w={total_w:.2f}): {[c[0] for c in cl]}"
            )

        for txt, r, w in cl_items:
            cur_line.append(
                PlacedGlyphRun(
                    text=txt,
                    font_key=r.font,
                    size=r.effective_size() if r.frac is None else r.size,
                    color=r.color,
                    width=w,
                    dx=cur_x,
                    dy=cur_y + (r.effective_dy() if r.frac is None else r.dy),
                    tilde=r.tilde,
                    norm=r.norm,
                    frac=r.frac,
                )
            )
            cur_x += w

    if cur_line:
        lines.append((cur_start_x, cur_y, cur_line))
        cur_y += leading

    return lines, cur_y


def _draw_norm_bars(page: fitz.Page, x0: float, x1: float, base_y: float, size: float, color: str) -> None:
    rgb = hex_to_rgb(color)
    top_y = base_y - size * 0.72
    bot_y = base_y + size * 0.20
    lw = max(0.52, size * 0.055)
    bar_gap = max(1.1, size * 0.125)
    lx = x0 + size * 0.09
    page.draw_line((lx, top_y), (lx, bot_y), color=rgb, width=lw)
    page.draw_line((lx + bar_gap, top_y), (lx + bar_gap, bot_y), color=rgb, width=lw)
    rx = x1 - size * 0.21
    page.draw_line((rx, top_y), (rx, bot_y), color=rgb, width=lw)
    page.draw_line((rx + bar_gap, top_y), (rx + bar_gap, bot_y), color=rgb, width=lw)


def _draw_tilde(page: fitz.Page, x0: float, x1: float, base_y: float, size: float, color: str) -> None:
    tw = fitz.TextWriter(page.rect)
    tilde_font = FONTS.get("serif")
    tilde_size = size * 0.92
    tw_w = tilde_font.text_length("~", tilde_size)
    cx = (x0 + x1) * 0.5 - tw_w * 0.45
    ty = base_y - size * 0.46
    tw.append((cx, ty), "~", font=tilde_font, fontsize=tilde_size)
    tw.write_text(page, color=hex_to_rgb(color))


def _draw_stacked_frac(
    page: fitz.Page,
    x: float,
    base_y: float,
    size: float,
    width: float,
    num: str,
    den: str,
    font_key: str,
    color: str,
) -> None:
    f = FONTS.get(font_key)
    rgb = hex_to_rgb(color)
    sub_size = size * 0.73
    mid_y = base_y - size * 0.29

    def render_frac_part(expr: str, part_base_y: float) -> None:
        if "‖" in expr:
            i1 = expr.index("‖")
            i2 = expr.index("‖", i1 + 1)
            pre, inner, post = expr[:i1], expr[i1 + 1 : i2], expr[i2 + 1 :]
            pw = f.text_length(pre, sub_size)
            iw = f.text_length(inner, sub_size)
            norm_pad = sub_size * 0.56
            sup_txt = "2" if post == "²" else post
            sup_size = sub_size * 0.76 if post == "²" else sub_size
            sw = f.text_length(sup_txt, sup_size) if post else 0.0
            tot_w = pw + iw + norm_pad + sw
            sx = x + (width - tot_w) * 0.5
            tw = fitz.TextWriter(page.rect)
            if pre:
                tw.append((sx, part_base_y), pre, font=f, fontsize=sub_size)
                sx += pw
            nx0 = sx
            tw.append((sx + sub_size * 0.28, part_base_y), inner, font=f, fontsize=sub_size)
            nx1 = sx + iw + norm_pad
            if post:
                sy = part_base_y - (sub_size * 0.34 if post == "²" else 0.0)
                tw.append((nx1, sy), sup_txt, font=f, fontsize=sup_size)
            tw.write_text(page, color=rgb)
            _draw_norm_bars(page, nx0, nx1, part_base_y, sub_size, color)
        else:
            pw = f.text_length(expr, sub_size)
            tw = fitz.TextWriter(page.rect)
            tw.append((x + (width - pw) * 0.5, part_base_y), expr, font=f, fontsize=sub_size)
            tw.write_text(page, color=rgb)

    render_frac_part(num, mid_y - size * 0.25)
    render_frac_part(den, mid_y + size * 0.78)
    page.draw_line((x + 1.5, mid_y), (x + width - 1.5, mid_y), color=rgb, width=max(0.6, size * 0.06))


def _check_layout_constraints(
    lines: list[tuple[float, float, list[PlacedGlyphRun]]],
    y: float,
    max_x: float,
    max_y: float,
    align: str,
    forbidden_rects: Sequence[fitz.Rect],
) -> None:
    last_baseline = lines[-1][1] if lines else y
    if last_baseline + 3.0 > max_y:
        raise ValueError(f"Paragraph vertical overflow: last_baseline={last_baseline:.2f} > max_y={max_y:.2f}")
    if not forbidden_rects:
        return
    for start_x, _, placed in lines:
        if not placed:
            continue
        line_w = sum(p.width for p in placed)
        shift_x = 0.0
        if align == "center":
            shift_x = ((max_x - start_x) - line_w) * 0.5
        elif align == "right":
            shift_x = (max_x - start_x) - line_w
        for p in placed:
            px = p.dx + shift_x
            py = p.dy
            p_rect = fitz.Rect(px + 0.5, py - p.size * 0.75, px + p.width - 0.5, py + p.size * 0.22)
            for fr in forbidden_rects:
                if p_rect.intersects(fr):
                    raise ValueError(
                        f"Text overlap detected: {p.text!r} bbox={tuple(round(v, 2) for v in p_rect)} intersects forbidden={tuple(round(v, 2) for v in fr)}"
                    )


def render_paragraph(
    page: fitz.Page,
    runs: Sequence[Run],
    x: float,
    y: float,
    max_x: float,
    leading: float,
    max_y: float = 9999.0,
    first_line_x: float | None = None,
    align: str = "left",
    forbidden_rects: Sequence[fitz.Rect] = (),
    auto_fit: bool = False,
    min_scale: float = 0.78,
) -> float:
    """Wrap, assert bounds/collisions, and draw styled runs onto page. Returns end_y.

    When auto_fit=True, shrinks font size and leading gently (down to min_scale) if translated text
    overflows max_x, max_y, or collides with forbidden_rects.
    """
    scales = [1.0] if not auto_fit else [1.0 - 0.03 * i for i in range(int((1.0 - min_scale) / 0.03) + 2)]
    last_err: Exception | None = None
    chosen_lines: list[tuple[float, float, list[PlacedGlyphRun]]] | None = None
    chosen_end_y = y

    for sc in scales:
        if sc < min_scale - 1e-6:
            break
        cur_runs = runs if sc == 1.0 else [r.scaled(sc) for r in runs]
        cur_lead = leading if sc == 1.0 else leading * max(0.88, sc)
        try:
            lines, end_y = layout_paragraph(cur_runs, x, y, max_x, cur_lead, first_line_x=first_line_x)
            _check_layout_constraints(lines, y, max_x, max_y, align, forbidden_rects)
            chosen_lines = lines
            chosen_end_y = end_y
            break
        except ValueError as err:
            last_err = err
            if not auto_fit:
                raise

    if chosen_lines is None:
        raise last_err if last_err else ValueError("Failed to lay out paragraph within constraints")

    writers: dict[str, fitz.TextWriter] = {}
    for start_x, _, placed in chosen_lines:
        if not placed:
            continue
        line_w = sum(p.width for p in placed)
        shift_x = 0.0
        if align == "center":
            shift_x = ((max_x - start_x) - line_w) * 0.5
        elif align == "right":
            shift_x = (max_x - start_x) - line_w

        for p in placed:
            px = p.dx + shift_x
            py = p.dy
            if p.frac is not None:
                _draw_stacked_frac(page, px, py, p.size, p.width, p.frac[0], p.frac[1], p.font_key, p.color)
                continue
            if p.text.strip() == "":
                continue
            tw = writers.setdefault(p.color, fitz.TextWriter(page.rect))
            font = FONTS.get(p.font_key)
            draw_x = px + (p.size * 0.28 if p.norm else 0.0)
            tw.append((draw_x, py), p.text, font=font, fontsize=p.size)
            if p.norm:
                _draw_norm_bars(page, px, px + p.width, py, p.size, p.color)
            if p.tilde:
                _draw_tilde(page, px, px + p.width, py, p.size, p.color)

    for hex_c, tw in writers.items():
        tw.write_text(page, color=hex_to_rgb(hex_c))

    return chosen_end_y


def draw_title(
    page: fitz.Page,
    text: str,
    y: float,
    size: float = 22.0,
    font_key: str = "sans_b",
    x: float = 72.0,
    max_x: float = 540.0,
    color: str = "#000000",
    align: str = "left",
) -> None:
    """Render a single-line heading, gently scaling down only if wider than [x, max_x]."""
    FONTS.verify_text(font_key, text)
    f = FONTS.get(font_key)
    avail = max_x - x
    w = f.text_length(text, size)
    use_size = size
    if w > avail:
        use_size = size * (avail / w) * 0.995
        w = f.text_length(text, use_size)
    if align == "center":
        draw_x = x + (avail - w) * 0.5
    elif align == "right":
        draw_x = max_x - w
    else:
        draw_x = x
    tw = fitz.TextWriter(page.rect)
    tw.append((draw_x, y), text, font=f, fontsize=use_size)
    tw.write_text(page, color=hex_to_rgb(color))


def draw_bullet(
    page: fitz.Page,
    x: float,
    y: float,
    glyph: str = "•",
    size: float = 11.0,
    color: str = "#000000",
    font_key: str = "sans",
) -> None:
    """Draw standard Unicode bullet (•, –, ▪). Do NOT use this to redraw legacy PUA symbol icons."""
    FONTS.verify_text(font_key, glyph)
    tw = fitz.TextWriter(page.rect)
    tw.append((x, y), glyph, font=FONTS.get(font_key), fontsize=size)
    tw.write_text(page, color=hex_to_rgb(color))


def safe_redact(page: fitz.Page, rects: Iterable[tuple[float, float, float, float] | fitz.Rect]) -> None:
    """Surgically remove text inside rects while preserving ALL raster images and vector drawings."""
    for r in rects:
        rr = r if isinstance(r, fitz.Rect) else fitz.Rect(r)
        page.add_redact_annot(rr, fill=None)
    page.apply_redactions(
        images=fitz.PDF_REDACT_IMAGE_NONE,
        graphics=fitz.PDF_REDACT_LINE_ART_NONE,
    )


def find_subspan_rects(
    page: fitz.Page,
    clip_rect: tuple[float, float, float, float],
    target_substr: str,
    occur: int = 0,
) -> fitz.Rect:
    """Locate the exact character-level union Rect of target_substr inside clip_rect."""
    rd = page.get_text("rawdict", clip=fitz.Rect(clip_rect))
    hits: list[fitz.Rect] = []
    for b in rd["blocks"]:
        if b["type"] != 0:
            continue
        for line in b["lines"]:
            chars = []
            for s in line["spans"]:
                chars.extend(s["chars"])
            full = "".join(c["c"] for c in chars)
            start = 0
            while True:
                idx = full.find(target_substr, start)
                if idx == -1:
                    break
                r = fitz.Rect(chars[idx]["bbox"])
                for k in range(idx + 1, idx + len(target_substr)):
                    r |= fitz.Rect(chars[k]["bbox"])
                hits.append(r)
                start = idx + len(target_substr)
    if occur >= len(hits):
        raise ValueError(f"Substring {target_substr!r} occur={occur} not found in {clip_rect}; found={len(hits)}")
    return hits[occur]


def sample_bg_rgb(page: fitz.Page, rect: tuple[float, float, float, float] | fitz.Rect) -> tuple[float, float, float]:
    """Sample median border pixel color around a rectangle to match any slide/page background."""
    r = rect if isinstance(rect, fitz.Rect) else fitz.Rect(rect)
    pad = fitz.Rect(
        max(page.rect.x0, r.x0 - 2),
        max(page.rect.y0, r.y0 - 2),
        min(page.rect.x1, r.x1 + 2),
        min(page.rect.y1, r.y1 + 2),
    )
    pix = page.get_pixmap(clip=pad, dpi=72, alpha=False)
    samples: list[tuple[int, int, int]] = []
    for x in range(pix.width):
        samples.append(pix.pixel(x, 0))
        samples.append(pix.pixel(x, pix.height - 1))
    for y in range(pix.height):
        samples.append(pix.pixel(0, y))
        samples.append(pix.pixel(pix.width - 1, y))
    if not samples:
        return (1.0, 1.0, 1.0)
    rs = sorted(c[0] for c in samples)
    gs = sorted(c[1] for c in samples)
    bs = sorted(c[2] for c in samples)
    mid = len(samples) // 2
    return (rs[mid] / 255.0, gs[mid] / 255.0, bs[mid] / 255.0)


def cover_rect(
    page: fitz.Page,
    rect: tuple[float, float, float, float] | fitz.Rect,
    rgb: tuple[float, float, float] | None = None,
) -> None:
    """Paint over leftover vector paths (e.g., old fraction bars) with exact background fill."""
    fill = rgb if rgb is not None else sample_bg_rgb(page, rect)
    page.draw_rect(fitz.Rect(rect), color=None, fill=fill)


def render_html_box(
    page: fitz.Page,
    html: str,
    rect: tuple[float, float, float, float] | fitz.Rect,
    css: str = "",
    rtl: bool = False,
    scale_low: float = 0.75,
) -> tuple[float, float]:
    """Render styled text via PyMuPDF's HarfBuzz/BiDi HTML engine (recommended for RTL & complex scripts).

    Supports Arabic, Persian, Hebrew (rtl=True), Devanagari, Thai, and mixed BiDi text with
    automatic shaping and optional scaling to fit rect. Returns (spare_height, scale_used).
    """
    dir_css = "body { direction: rtl; unicode-bidi: embed; text-align: right; }" if rtl else ""
    full_css = f"{dir_css}\n{css}".strip()
    return page.insert_htmlbox(fitz.Rect(rect), html, css=full_css, scale_low=scale_low)
