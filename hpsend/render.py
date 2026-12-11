"""Yerlesim planini (layout) yaziciya gidecek islere cevirir."""

from __future__ import annotations

import os
from typing import Callable, List, Optional

from .jobs import Job, image_to_bytes, image_to_rtl, pjl_wrap, render_page
from .layout import Page, Settings, Sheet, layout

MAX_PIXELS = 160_000_000   # ~480 MB RGB; buyuk nest'lerde DPI otomatik dusurulur
MM_PER_INCH = 25.4

Log = Optional[Callable[[str], None]]


def _px(mm: float, dpi: float) -> int:
    return max(1, int(round(mm / MM_PER_INCH * dpi)))


def render_item_image(item, dpi: float, gray: bool):
    from PIL import Image
    p = item.page
    img = render_page(p.path, p.kind, p.index, dpi * item.scale)
    if item.rotated:
        img = img.transpose(Image.Transpose.ROTATE_90)
    cw, ch = item.content_mm
    target = (_px(cw, dpi), _px(ch, dpi))
    if img.size != target:
        img = img.resize(target, Image.Resampling.LANCZOS)
    box = (_px(item.w_mm, dpi), _px(item.h_mm, dpi))
    if box != target:  # standart sayfa boyutu: icerigi beyaz sayfanin ortasina koy
        page = Image.new(img.mode, box, "white")
        page.paste(img, ((box[0] - target[0]) // 2, (box[1] - target[1]) // 2))
        img = page
    if gray:
        img = img.convert("L")
    return img


def render_sheet(sheet: Sheet, s: Settings, dpi: float):
    """Bir sheet'i tek resim olarak olusturur (nesting icin birlestirme)."""
    from PIL import Image, ImageDraw
    gray = s.color == "gray"
    if len(sheet.items) == 1 and sheet.items[0].x_mm == 0 and sheet.items[0].y_mm == 0 and not s.nesting:
        return render_item_image(sheet.items[0], dpi, gray)
    w = _px(max(it.x_mm + it.w_mm for it in sheet.items), dpi)
    h = _px(sheet.length_mm, dpi)
    canvas = Image.new("L" if gray else "RGB", (w, h), "white")
    draw = ImageDraw.Draw(canvas)
    for it in sheet.items:
        im = render_item_image(it, dpi, gray)
        x, y = _px(it.x_mm, dpi), _px(it.y_mm, dpi)
        canvas.paste(im, (x, y))
        if s.cut_lines:
            draw.rectangle([x, y, x + im.width - 1, y + im.height - 1], outline=0, width=1)
    return canvas


def sheet_dpi(sheet: Sheet, s: Settings, log: Log = None) -> float:
    dpi = float(s.dpi)
    while _px(sheet.width_mm or 1, dpi) * _px(sheet.length_mm or 1, dpi) > MAX_PIXELS and dpi > 75:
        dpi = dpi * 0.8
    if log and dpi < s.dpi:
        log(f"  Uyari: cok buyuk yerlesim, cozunurluk {s.dpi} -> {int(dpi)} dpi dusuruldu")
    return dpi


def encode(img, s: Settings, name: str, dpi: float) -> bytes:
    d = int(round(dpi))
    if s.raster_format == "rtl":
        return pjl_wrap(image_to_rtl(img, d, name), "HPGL2", name, s.pjl_settings() if s.send_pjl else None)
    data = image_to_bytes(img, s.raster_format, d)
    # JPEG/TIFF icin dil satiri yok (yazici otomatik algilar), sadece ayarlar
    return pjl_wrap(data, None, name, s.pjl_settings()) if s.send_pjl else data


def _direct_ok(p: Page, s: Settings) -> bool:
    """Dosya hic degistirilmeden dogrudan gonderilebilir mi?"""
    # Gri tonlama PS modelde PJL RENDERMODE ile yapilir; dosyaya dokunmaya gerek yok.
    untouched = s.page_size == "original" and \
        (s.scale_mode == "original" or (s.scale_mode == "percent" and s.percent == 100)) \
        and s.rotation != "90" and not s.nesting and (s.color == "color" or s.send_pjl)
    if p.kind in ("hpgl", "prn"):
        return True
    if p.kind in ("pdf", "ps"):
        return s.postscript_model and untouched
    return False


def build_print_jobs(pages: List[Page], s: Settings, log: Log = None) -> List[Job]:
    """Etkin sayfalardan yazdirma islerini uretir."""
    jobs: List[Job] = []
    enabled = [p for p in pages if p.enabled]

    # 1) Dogrudan gonderilecek dosyalar (HP-GL/2, PRN, PS modelde PDF)
    direct_files = []
    for p in enabled:
        if _direct_ok(p, s) and p.path not in direct_files:
            direct_files.append(p.path)
    for path in direct_files:
        kind = next(p.kind for p in enabled if p.path == path)
        with open(path, "rb") as f:
            raw = f.read()
        name = os.path.basename(path)
        lang = {"pdf": "PDF", "ps": "POSTSCRIPT", "hpgl": "HPGL2"}.get(kind)
        if lang:
            data = pjl_wrap(raw, lang, name, s.pjl_settings() if s.send_pjl else None)
        else:
            data = raw  # hazir .prn/.rtl is dosyasi: dokunma
        jobs += [Job(name, f"{kind.upper()} dogrudan", data)] * max(1, s.copies)

    # 2) Rasterlenecek sayfalar
    rest = [p for p in enabled if p.path not in direct_files]
    sheets = layout(rest, s)
    for n, sh in enumerate(sheets, 1):
        dpi = sheet_dpi(sh, s, log)
        name = sh.items[0].page.label if len(sh.items) == 1 else f"Nest {n} ({len(sh.items)} sayfa)"
        if log:
            log(f"  Hazirlaniyor: {name}")
        img = render_sheet(sh, s, dpi)
        data = encode(img, s, name, dpi)
        desc = f"{s.raster_format.upper()} {int(dpi)} dpi, {sh.width_mm:.0f}x{sh.length_mm:.0f} mm"
        reps = 1 if s.nesting else max(1, s.copies)
        jobs += [Job(name, desc, data)] * reps
    return jobs


def iter_driver_pages(pages: List[Page], s: Settings, log: Log = None, max_dpi: int = 300):
    """Surucu ile basilacak sayfalari (PIL resmi, genislik_mm, yukseklik_mm) olarak uretir."""
    enabled = [p for p in pages if p.enabled]
    for p in enabled:
        if not p.previewable and log:
            log(f"  Atlandi (surucu ile basilamaz, dogrudan yontemi kullanin): {p.label}")
    sheets = layout(enabled, s)
    reps = 1 if s.nesting else max(1, s.copies)
    for sh in sheets:
        dpi = min(sheet_dpi(sh, s, log), float(max_dpi))
        img = render_sheet(sh, s, dpi)
        w_mm = img.width / dpi * MM_PER_INCH
        h_mm = img.height / dpi * MM_PER_INCH
        for _ in range(reps):
            yield img, w_mm, h_mm
