"""Sayfa yerlesim motoru: rulo genisligi, olcekleme, dondurme ve nesting (yan yana dizme).

Tum olculer milimetredir. Bu modul resim islemez; sadece nerede ne olacagini hesaplar.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from typing import List, Optional, Tuple

PT_TO_MM = 25.4 / 72.0
# Standart kagit boyutlari (dikey: genislik x yukseklik, mm)
PAPER_SIZES = {
    "A5": (148.0, 210.0), "A4": (210.0, 297.0), "A3": (297.0, 420.0), "A2": (420.0, 594.0),
    "A1": (594.0, 841.0), "A0": (841.0, 1189.0), "2A0": (1189.0, 1682.0),
    "B2": (500.0, 707.0), "B1": (707.0, 1000.0),
    "ARCH D": (609.6, 914.4), "ARCH E": (914.4, 1219.2),
}
ROLL_PRESETS = {"36 in (914 mm)": 914.4, "24 in (610 mm)": 609.6, "A0 (841 mm)": 841.0,
                "A1 (594 mm)": 594.0, "17 in (432 mm)": 431.8}


@dataclass
class Settings:
    roll_width_mm: float = 914.4
    margin_mm: float = 5.0           # yazicinin kenar boslugu (her iki yanda)
    scale_mode: str = "original"     # original | fit_width | percent
    percent: float = 100.0
    page_size: str = "original"      # original | A5..A0 | ... (PAPER_SIZES) - sayfa bu boyuta olceklenir
    rotation: str = "auto"           # auto | 0 | 90
    nesting: bool = False
    gap_mm: float = 5.0
    cut_lines: bool = False
    color: str = "color"             # color | gray
    dpi: int = 300
    copies: int = 1
    raster_format: str = "jpeg"      # jpeg | tiff | rtl
    postscript_model: bool = False   # PDF dogrudan gonderilebilir mi?
    roll_source: str = "auto"        # auto | roll1 | roll2   (T1600dr cift rulo)
    cutter: str = "default"          # default | on | off     (otomatik kesici)
    send_pjl: bool = True            # yaziciya PJL ayar komutlarini gonder

    def pjl_settings(self) -> List[str]:
        """Yaziciya gidecek @PJL SET komutlari (DesignJet PJL tablosuna gore)."""
        out = []
        if self.roll_source in ("roll1", "roll2"):
            out.append(f"MEDIASOURCE={self.roll_source.upper()}")
        out.append("RENDERMODE=" + ("GRAYSCALE" if self.color == "gray" else "COLOR"))
        if self.cutter in ("on", "off"):
            out.append(f"CUTTER={self.cutter.upper()}")
        return out

    @property
    def printable_mm(self) -> float:
        return max(10.0, self.roll_width_mm - 2 * self.margin_mm)


@dataclass
class Page:
    """Kaynak dosyadaki tek bir sayfa (orijinal boyutu ile)."""
    path: str
    index: int                # PDF sayfa no (0 tabanli), resimde 0
    w_mm: float
    h_mm: float
    kind: str                 # pdf | ps | jpeg | tiff | image | hpgl | prn
    enabled: bool = True

    @property
    def label(self) -> str:
        base = os.path.basename(self.path)
        return f"{base} s{self.index + 1}" if self.kind == "pdf" else base

    @property
    def previewable(self) -> bool:
        return self.kind in ("pdf", "jpeg", "tiff", "image")


@dataclass
class Item:
    """Yerlestirilmis sayfa: olcek, donme ve rulo uzerindeki konum."""
    page: Page
    scale: float
    rotated: bool
    w_mm: float
    h_mm: float
    x_mm: float = 0.0
    y_mm: float = 0.0
    clipped: bool = False     # rulo genisligine sigmiyor
    cw_mm: float = 0.0        # icerik boyutu (kutu icinde ortalanir); 0 = kutuyla ayni
    ch_mm: float = 0.0

    @property
    def content_mm(self):
        return (self.cw_mm or self.w_mm, self.ch_mm or self.h_mm)


@dataclass
class Sheet:
    """Ruloya tek seferde basilacak parca (nesting yoksa her sayfa bir sheet)."""
    items: List[Item] = field(default_factory=list)
    length_mm: float = 0.0
    width_mm: float = 0.0


def place_page(page: Page, s: Settings) -> Item:
    pw = s.printable_mm
    w, h = page.w_mm, page.h_mm

    # 1) Kutu (cikti sayfasi) ve icerik boyutu - donmeden once
    if s.page_size in PAPER_SIZES:
        tw, th = PAPER_SIZES[s.page_size]
        if w > h:                       # yatay sayfa yatay kalir
            tw, th = th, tw
        scale = min(tw / w, th / h)     # orani bozmadan sigdir
        box_w, box_h = tw, th
    elif s.scale_mode == "percent":
        scale = s.percent / 100.0
        box_w, box_h = w * scale, h * scale
    else:
        scale = 1.0
        box_w, box_h = w, h
    cw, ch = w * scale, h * scale

    # 2) Dondurme
    fit_width = s.scale_mode == "fit_width" and s.page_size not in PAPER_SIZES
    rotated = False
    if s.rotation == "90":
        rotated = True
    elif s.rotation == "auto":
        if fit_width:
            rotated = w > h             # uzun kenari rulo boyunca yatir
        else:
            fits = box_w <= pw + 0.01
            fits_rot = box_h <= pw + 0.01
            if (not fits and fits_rot) or (fits and fits_rot and box_w > box_h):
                rotated = True          # sigmiyorsa veya daha az rulo harciyorsa
    if rotated:
        box_w, box_h, cw, ch = box_h, box_w, ch, cw

    # 3) Rulo genisligine sigdir
    if fit_width:
        k = pw / box_w
        scale, box_w, box_h, cw, ch = scale * k, pw, box_h * k, cw * k, ch * k

    return Item(page, scale, rotated, box_w, box_h, clipped=box_w > pw + 0.5, cw_mm=cw, ch_mm=ch)


def layout(pages: List[Page], s: Settings) -> List[Sheet]:
    items: List[Item] = []
    for p in pages:
        if not p.enabled or not p.previewable:
            continue
        it = place_page(p, s)
        items.extend(replace(it) for _ in range(max(1, s.copies) if s.nesting else 1))

    if not s.nesting:
        return [Sheet([it], it.h_mm, it.w_mm) for it in items]

    # Sol-ust yerlesim: her sayfa, mevcut sayfalarin sagina veya altina, ruloda en yukarida
    # (en az kagit harcayan) bos yere konur. Sira korunur.
    pw = s.printable_mm
    g = s.gap_mm
    sheet = Sheet(width_mm=pw)
    placed: List[Item] = []

    def free(x: float, y: float, w: float, h: float) -> bool:
        if x + w > pw + 0.01:
            return False
        for o in placed:
            if x < o.x_mm + o.w_mm + g - 0.01 and o.x_mm < x + w + g - 0.01 and \
               y < o.y_mm + o.h_mm + g - 0.01 and o.y_mm < y + h + g - 0.01:
                return False
        return True

    for it in items:
        cands = {(0.0, 0.0)}
        for o in placed:
            cands.add((o.x_mm + o.w_mm + g, o.y_mm))
            cands.add((o.x_mm, o.y_mm + o.h_mm + g))
            cands.add((0.0, o.y_mm + o.h_mm + g))
        best = None
        for (x, y) in sorted(cands, key=lambda c: (c[1] + it.h_mm, c[1], c[0])):
            if free(x, y, it.w_mm, it.h_mm):
                best = (x, y)
                break
        if best is None:  # rulodan genis sayfa: en alta koy
            best = (0.0, max((o.y_mm + o.h_mm + g for o in placed), default=0.0))
        it.x_mm, it.y_mm = best
        placed.append(it)
        sheet.items.append(it)
    sheet.length_mm = max((it.y_mm + it.h_mm for it in placed), default=0.0)
    return [sheet] if sheet.items else []


def paper_usage_mm(sheets: List[Sheet], s: Settings) -> float:
    reps = 1 if s.nesting else max(1, s.copies)
    return sum(sh.length_mm for sh in sheets) * reps


def page_sizes(path: str, kind: str) -> List[Tuple[float, float]]:
    """Dosyadaki sayfalarin (genislik, yukseklik) mm olcusu."""
    if kind == "pdf":
        from .jobs import _open_pdf
        doc = _open_pdf(path)
        try:
            return [(pg.rect.width * PT_TO_MM, pg.rect.height * PT_TO_MM) for pg in doc]
        finally:
            doc.close()
    if kind in ("jpeg", "tiff", "image"):
        from PIL import Image
        with Image.open(path) as im:
            dpi = im.info.get("dpi", (300, 300))
            dx = float(dpi[0] or 300) or 300
            dy = float(dpi[1] or dx) or dx
            if dx < 50:  # anlamsiz DPI bilgisi (or. 1 veya 72'den kucuk)
                dx = dy = 300.0
            return [(im.width / dx * 25.4, im.height / dy * 25.4)]
    return [(0.0, 0.0)]


def load_pages(path: str) -> List[Page]:
    from .jobs import detect_kind
    kind = detect_kind(path)
    if kind == "unknown":
        raise ValueError(f"Desteklenmeyen dosya: {os.path.basename(path)}")
    return [Page(path, i, w, h, kind) for i, (w, h) in enumerate(page_sizes(path, kind))]
