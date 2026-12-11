"""Windows yazici surucusu uzerinden yazdirma (sadece Windows, pywin32 gerekir).

HP Click'in yaptigi kartus kontrolunu yapmaz; sayfa(lar) resim olarak suruculere
GDI ile cizilir. Kagit turu, baski kalitesi, rulo vb. surucunun kendi ayar
penceresinden secilir (DocumentProperties).
"""

from __future__ import annotations

import sys
from typing import Callable, List, Optional

PREFIX = "Windows: "

# Windows sabitleri
DM_IN_BUFFER = 8
DM_IN_PROMPT = 4
DM_OUT_BUFFER = 2
DM_ORIENTATION = 0x00000001
DM_PAPERSIZE = 0x00000002
DM_PAPERLENGTH = 0x00000004
DM_PAPERWIDTH = 0x00000008
DM_COPIES = 0x00000100
DMPAPER_USER = 256
DMORIENT_PORTRAIT = 1
LOGPIXELSX, LOGPIXELSY = 88, 90
PHYSICALWIDTH, PHYSICALHEIGHT = 110, 111
HORZRES, VERTRES = 8, 10
MAX_DRIVER_DPI = 300


def available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import win32print  # noqa: F401
        import win32ui  # noqa: F401
        return True
    except ImportError:
        return False


def list_printers() -> List[str]:
    """Bu bilgisayarda kurulu (yerel + ag) Windows yazicilari."""
    if not available():
        return []
    import win32print
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return [p[2] for p in win32print.EnumPrinters(flags)]


def default_devmode(printer: str):
    import win32print
    h = win32print.OpenPrinter(printer)
    try:
        return win32print.GetPrinter(h, 2)["pDevMode"]
    finally:
        win32print.ClosePrinter(h)


def driver_dialog(printer: str, hwnd: int = 0, devmode=None):
    """Surucunun kendi 'Yazdirma tercihleri' penceresini acar. Degistirilmis DEVMODE dondurur
    (iptal edilirse None)."""
    import win32print
    h = win32print.OpenPrinter(printer)
    try:
        dm_in = devmode or win32print.GetPrinter(h, 2)["pDevMode"]
        dm_out = win32print.GetPrinter(h, 2)["pDevMode"]
        rc = win32print.DocumentProperties(hwnd, h, printer, dm_out, dm_in,
                                           DM_IN_PROMPT | DM_IN_BUFFER | DM_OUT_BUFFER)
        return dm_out if rc == 1 else None  # 1 = IDOK
    finally:
        win32print.ClosePrinter(h)


def _set_paper(dm, w_mm: float, h_mm: float) -> None:
    """Kagit boyunu (rulo icin ozel uzunluk) DEVMODE'a yazar. Birim: 0.1 mm."""
    dm.PaperSize = DMPAPER_USER
    dm.PaperWidth = int(round(w_mm * 10))
    dm.PaperLength = int(round(h_mm * 10))
    dm.Orientation = DMORIENT_PORTRAIT
    dm.Fields = dm.Fields | DM_PAPERSIZE | DM_PAPERWIDTH | DM_PAPERLENGTH | DM_ORIENTATION


def print_images(printer: str, pages, doc_name: str = "PlotSend", devmode=None,
                 log: Optional[Callable[[str], None]] = None) -> int:
    """pages: [(PIL resmi, genislik_mm, yukseklik_mm)]. Her biri ayri sayfa olarak basilir.

    Sayfa boyu her sayfa icin ozel olarak ayarlanir (rulo yazicilarda kagit bu boyda kesilir).
    """
    import win32gui
    import win32ui
    from PIL import ImageWin

    import itertools
    it = iter(pages)
    first = next(it, None)
    if first is None:
        return 0
    pages = itertools.chain([first], it)
    dm = devmode or default_devmode(printer)
    _set_paper(dm, first[1], first[2])
    hdc_raw = win32gui.CreateDC("WINSPOOL", printer, dm)
    dc = win32ui.CreateDCFromHandle(hdc_raw)
    n = 0
    try:
        dc.StartDoc(doc_name)
        for img, w_mm, h_mm in pages:
            _set_paper(dm, w_mm, h_mm)
            try:
                win32gui.ResetDC(hdc_raw, dm)
            except Exception:  # noqa: BLE001 - bazi suruculer desteklemez
                pass
            dc.StartPage()
            dpx = dc.GetDeviceCaps(LOGPIXELSX)
            dpy = dc.GetDeviceCaps(LOGPIXELSY)
            out_w = int(round(w_mm / 25.4 * dpx))
            out_h = int(round(h_mm / 25.4 * dpy))
            # Yazdirilabilir alani asma (surucu kenar bosluklari)
            maxw, maxh = dc.GetDeviceCaps(HORZRES), dc.GetDeviceCaps(VERTRES)
            if out_w > maxw or out_h > maxh:
                k = min(maxw / out_w, maxh / out_h)
                out_w, out_h = int(out_w * k), int(out_h * k)
                if log:
                    log(f"  Uyari: sayfa surucunun basilabilir alanina sigdirildi (%{k * 100:.0f})")
            im = img if img.mode == "RGB" else img.convert("RGB")
            ImageWin.Dib(im).draw(dc.GetHandleOutput(), (0, 0, out_w, out_h))
            dc.EndPage()
            n += 1
            if log:
                log(f"  Surucuye gonderildi: sayfa {n} ({w_mm:.0f}x{h_mm:.0f} mm)")
        dc.EndDoc()
    except Exception:
        try:
            dc.AbortDoc()
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        dc.DeleteDC()
    return n
