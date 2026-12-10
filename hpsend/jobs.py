"""Yazdirma isini (print job) yazicinin anlayacagi byte dizisine cevirir.

Desteklenen cikis yollari:
  * pdf / ps   : PostScript'li T1600 modellerinde PDF/PS dosyasi PJL ile sarilip aynen gonderilir.
  * hpgl       : .plt/.hpgl dosyalari aynen (PJL ile HP-GL/2 dili secilerek) gonderilir.
  * jpeg/tiff  : Tum T1600 modelleri JPEG ve TIFF'i dogrudan basar; dosya aynen gonderilir.
  * raster     : PDF (PostScript'siz modelde) veya diger resimler sayfa sayfa rasterlenir
                 ve JPEG, TIFF ya da HP-RTL (deneysel) olarak gonderilir.
"""

from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass, field
from typing import Iterator, List, Optional

UEL = b"\x1b%-12345X"
ESC = b"\x1b"

MM_PER_INCH = 25.4

EXT_KIND = {
    ".pdf": "pdf",
    ".ps": "ps", ".eps": "ps",
    ".jpg": "jpeg", ".jpeg": "jpeg", ".jpe": "jpeg",
    ".tif": "tiff", ".tiff": "tiff",
    ".plt": "hpgl", ".hpgl": "hpgl", ".hpg": "hpgl", ".hp2": "hpgl", ".gl2": "hpgl",
    ".prn": "prn", ".rtl": "prn", ".pcl": "prn",
    ".png": "image", ".bmp": "image", ".gif": "image", ".webp": "image",
}


def detect_kind(path: str, head: Optional[bytes] = None) -> str:
    """Dosya turunu once icerikten, olmazsa uzantidan tahmin eder."""
    if head is None:
        with open(path, "rb") as f:
            head = f.read(16)
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"%!PS"):
        return "ps"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head.startswith(b"\x89PNG"):
        return "image"
    return EXT_KIND.get(os.path.splitext(path)[1].lower(), "unknown")


def _pjl_name(name: str) -> str:
    return re.sub(r'[^A-Za-z0-9_.\- ]', "_", name)[:60] or "hpsend"


def pjl_wrap(payload: bytes, language: Optional[str], job_name: str,
             settings: Optional[List[str]] = None) -> bytes:
    """Veriyi PJL is baslik/bitis komutlari ile sarar.

    settings: or. ["MEDIASOURCE=ROLL1", "RENDERMODE=GRAYSCALE"] -> @PJL SET ... satirlari
    """
    name = _pjl_name(job_name)
    head = UEL + b"@PJL\r\n" + f'@PJL JOB NAME="{name}"\r\n'.encode()
    for kv in settings or []:
        head += f"@PJL SET {kv}\r\n".encode()
    if language:
        head += f"@PJL ENTER LANGUAGE={language}\r\n".encode()
    tail = UEL + f'@PJL EOJ NAME="{name}"\r\n'.encode() + UEL
    return head + payload + tail


# --------------------------------------------------------------------------- raster

def packbits(row: bytes) -> bytes:
    """TIFF PackBits sikistirmasi (RTL compression mode 2)."""
    out = bytearray()
    n = len(row)
    i = 0
    lit_start = 0

    def flush_literal(a: int, b: int) -> None:
        while a < b:
            m = min(128, b - a)
            out.append(m - 1)
            out.extend(row[a:a + m])
            a += m

    for m in re.finditer(rb"(.)\1{2,}", row, re.DOTALL):
        s, e = m.span()
        flush_literal(lit_start, s)
        val = row[s]
        run = e - s
        while run > 0:
            k = min(128, run)
            if k < 2:  # tek byte kaldiysa literal olarak yaz
                out.append(0)
                out.append(val)
            else:
                out.append(257 - k)  # -(k-1) & 0xFF
                out.append(val)
            run -= k
        lit_start = e
        i = e
    flush_literal(lit_start, n)
    return bytes(out)


def unpackbits(data: bytes) -> bytes:
    """Testler icin PackBits acici."""
    out = bytearray()
    i = 0
    while i < len(data):
        h = data[i]
        i += 1
        if h < 128:
            out += data[i:i + h + 1]
            i += h + 1
        elif h > 128:
            out += bytes([data[i]]) * (257 - h)
            i += 1
    return bytes(out)


def image_to_rtl(img, dpi: int, job_name: str = "hpsend") -> bytes:
    """PIL resmini HP-GL/2 + HP-RTL 24 bit raster isine cevirir (DesignJet raster dili).

    DENEYSEL: Gercek yazicida test edilmemistir. JPEG/TIFF yolu calismazsa denenmelidir.
    """
    img = img.convert("RGB")
    w, h = img.size
    # HP-GL/2 plot units: 1/40 mm (0.025 mm)
    len_pu = int(round(h / dpi * MM_PER_INCH * 40))
    wid_pu = int(round(w / dpi * MM_PER_INCH * 40))
    parts: List[bytes] = []
    parts.append(ESC + b"E")                         # reset
    parts.append(ESC + b"%0B")                        # HP-GL/2'ye gec
    parts.append(f"BP1,\"{_pjl_name(job_name)}\";IN;PS{len_pu},{wid_pu};PU0,0;".encode())
    parts.append(ESC + b"%1A")                        # RTL'ye gec (kalem konumunda)
    parts.append(ESC + b"*v6W" + bytes([0, 3, 0, 8, 8, 8]))  # RGB, direct-by-pixel, 8/8/8
    parts.append(ESC + f"*t{dpi}R".encode())          # cozunurluk
    parts.append(ESC + f"*r{w}S".encode())            # kaynak genislik (piksel)
    parts.append(ESC + f"*r{h}T".encode())            # kaynak yukseklik
    parts.append(ESC + b"*r1A")                       # raster basla
    parts.append(ESC + b"*b2M")                       # PackBits sikistirma
    raw = img.tobytes()
    stride = w * 3
    for y in range(h):
        row = raw[y * stride:(y + 1) * stride]
        comp = packbits(row)
        parts.append(ESC + f"*b{len(comp)}W".encode() + comp)
    parts.append(ESC + b"*rC")                        # raster bitir
    parts.append(ESC + b"%0B")                        # HP-GL/2'ye don
    parts.append(b"PG;")
    parts.append(ESC + b"%-12345X")
    return b"".join(parts)


def image_to_bytes(img, fmt: str, dpi: int) -> bytes:
    """PIL resmini JPEG veya TIFF olarak (dogru DPI bilgisiyle) kodlar."""
    buf = io.BytesIO()
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    if fmt == "jpeg":
        img.save(buf, "JPEG", quality=95, dpi=(dpi, dpi), subsampling=0)
    elif fmt == "tiff":
        img.save(buf, "TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
    else:
        raise ValueError(fmt)
    return buf.getvalue()


def _open_pdf(path: str):
    try:
        import pymupdf as fitz  # PyMuPDF >= 1.24
    except ImportError:  # pragma: no cover
        try:
            import fitz  # eski PyMuPDF
        except ImportError as e:
            raise RuntimeError("PDF icin PyMuPDF gerekli: pip install pymupdf") from e
    return fitz.open(path)


def render_page(path: str, kind: str, index: int, dpi: float):
    """Tek bir sayfayi istenen DPI'da PIL resmi olarak dondurur."""
    from PIL import Image
    if kind == "pdf":
        doc = _open_pdf(path)
        try:
            pix = doc.load_page(index).get_pixmap(dpi=max(1, int(round(dpi))), alpha=False)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        finally:
            doc.close()
    img = Image.open(path)
    img.load()
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg.paste(img, mask=img.split()[-1])
        else:
            bg.paste(img.convert("RGB"))
        img = bg
    return img


def render_pdf_pages(path: str, dpi: int, pages: Optional[List[int]] = None) -> Iterator["object"]:
    """PDF sayfalarini PIL resmi olarak dondurur (PyMuPDF gerekir)."""
    doc = _open_pdf(path)
    n = doc.page_count
    doc.close()
    for i in (pages if pages else range(n)):
        yield render_page(path, "pdf", i, dpi)


# --------------------------------------------------------------------------- job planning

@dataclass
class JobOptions:
    printer_has_postscript: bool = False   # T1600 PS modeli mi? (PDF'i dogrudan basabilir)
    raster_format: str = "jpeg"           # jpeg | tiff | rtl
    dpi: int = 300
    copies: int = 1
    force_mode: str = "auto"              # auto | pdf | raster | passthrough
    pjl: str = "auto"                     # auto | on | off
    pages: Optional[List[int]] = None     # 0 tabanli sayfa listesi (sadece PDF)


@dataclass
class Job:
    name: str
    description: str
    data: bytes = field(repr=False)


def _maybe_pjl(data: bytes, language: Optional[str], name: str, opts: JobOptions, default_on: bool) -> bytes:
    use = default_on if opts.pjl == "auto" else (opts.pjl == "on")
    return pjl_wrap(data, language, name) if use else data


def build_jobs(path: str, opts: JobOptions) -> List[Job]:
    """Bir dosyadan gonderilecek is(ler)i uretir. Kopya sayisi kadar is tekrarlanir."""
    name = os.path.basename(path)
    kind = detect_kind(path)
    jobs: List[Job] = []

    mode = opts.force_mode
    if mode == "auto":
        if kind == "pdf":
            mode = "pdf" if opts.printer_has_postscript else "raster"
        elif kind == "ps":
            mode = "pdf"  # PS de dogrudan gonderilir (PS modeli gerekir)
        elif kind in ("jpeg", "tiff", "hpgl", "prn"):
            mode = "passthrough"
        elif kind == "image":
            mode = "raster"
        else:
            raise ValueError(f"Desteklenmeyen dosya turu: {name}")

    if mode == "pdf":
        if kind not in ("pdf", "ps"):
            raise ValueError(f"'pdf' modu sadece PDF/PS dosyalari icindir: {name}")
        with open(path, "rb") as f:
            raw = f.read()
        lang = "PDF" if kind == "pdf" else "POSTSCRIPT"
        jobs.append(Job(name, f"{lang} dogrudan", _maybe_pjl(raw, lang, name, opts, True)))

    elif mode == "passthrough":
        with open(path, "rb") as f:
            raw = f.read()
        if kind == "hpgl":
            data = _maybe_pjl(raw, "HPGL2", name, opts, True)
        elif kind == "prn":
            data = raw  # hazir is dosyasi, dokunma
        else:  # jpeg / tiff: yazici dili otomatik algilar
            data = _maybe_pjl(raw, None, name, opts, False)
        jobs.append(Job(name, f"{kind.upper()} dogrudan", data))

    elif mode == "raster":
        if kind == "pdf":
            images = render_pdf_pages(path, opts.dpi, opts.pages)
        else:
            from PIL import Image
            img = Image.open(path)
            img.load()
            images = iter([img])
        for n, img in enumerate(images, 1):
            pname = f"{name} s{n}"
            if opts.raster_format == "rtl":
                body = image_to_rtl(img, opts.dpi, pname)
                data = _maybe_pjl(body, "HPGL2", pname, opts, True)
            else:
                body = image_to_bytes(img, opts.raster_format, opts.dpi)
                data = _maybe_pjl(body, None, pname, opts, False)
            jobs.append(Job(pname, f"sayfa {n} -> {opts.raster_format.upper()} {opts.dpi} dpi "
                                   f"({img.size[0]}x{img.size[1]} px)", data))
    else:
        raise ValueError(f"Bilinmeyen mod: {mode}")

    return [j for j in jobs for _ in range(max(1, opts.copies))]
