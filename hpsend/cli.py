"""Komut satiri arayuzu.

Ornekler:
  python -m hpsend status 192.168.1.50
  python -m hpsend send 192.168.1.50 plan.pdf
  python -m hpsend send 192.168.1.50 plan.pdf --ps          # PostScript'li model
  python -m hpsend send 192.168.1.50 plan.pdf --raster rtl  # alternatif raster dili
  python -m hpsend send 192.168.1.50 plan.pdf -o is.prn     # gondermeden dosyaya yaz
  python -m hpsend gui
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from . import __version__
from .layout import PAPER_SIZES, ROLL_PRESETS, Settings, load_pages
from .render import build_print_jobs
from .status import full_report
from .transport import send_lpr, send_raw


def parse_pages(spec: Optional[str]) -> Optional[List[int]]:
    """'1,3-5' -> [0,2,3,4]"""
    if not spec:
        return None
    pages: List[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            pages.extend(range(int(a) - 1, int(b)))
        elif part:
            pages.append(int(part) - 1)
    return pages


def settings_from_args(a) -> Settings:
    roll = ROLL_PRESETS.get(a.roll) if a.roll in ROLL_PRESETS else float(a.roll)
    scale = "fit_width" if a.fit_width else ("percent" if a.scale != 100 else "original")
    return Settings(roll_width_mm=roll, margin_mm=a.margin, scale_mode=scale, percent=a.scale,
                    page_size=a.page_size.upper() if a.page_size.upper() in PAPER_SIZES else "original",
                    rotation=a.rotate, nesting=a.nest, cut_lines=a.cut_lines,
                    color="gray" if a.gray else "color", dpi=a.dpi, copies=a.copies,
                    raster_format=a.raster, postscript_model=a.ps, roll_source=a.roll_source,
                    cutter=a.cutter, send_pjl=not a.no_pjl)


def cmd_send(a) -> int:
    s = settings_from_args(a)
    pages, rc = [], 0
    wanted = parse_pages(a.pages)
    for path in a.files:
        try:
            pp = load_pages(path)
        except Exception as e:  # noqa: BLE001
            print(f"[HATA] {path}: {e}", file=sys.stderr)
            rc = 1
            continue
        if wanted is not None:
            for p in pp:
                p.enabled = p.index in wanted
        pages.extend(pp)
    jobs = build_print_jobs(pages, s, log=print)
    for i, job in enumerate(jobs, 1):
        label = f"{job.name} ({job.description}, {len(job.data):,} byte)"
        if a.output:
            out = a.output if len(jobs) == 1 else f"{a.output}.{i}"
            with open(out, "wb") as f:
                f.write(job.data)
            print(f"[YAZILDI] {label} -> {out}")
            continue
        try:
            if a.protocol == "lpr":
                send_lpr(a.printer, job.data, queue=a.queue, job_name=job.name)
            else:
                send_raw(a.printer, job.data, port=a.port)
            print(f"[GONDERILDI] {label}")
        except OSError as e:
            print(f"[HATA] {label}: {e}", file=sys.stderr)
            rc = 1
    return rc


def cmd_status(a) -> int:
    print(full_report(a.printer, a.port))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hpsend", description="HP DesignJet dogrudan yazdirma araci")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("send", help="Dosya(lari) yaziciya gonder")
    s.add_argument("printer", help="Yazici IP adresi veya adi")
    s.add_argument("files", nargs="+")
    s.add_argument("--ps", action="store_true",
                   help="Yazici PostScript modeli (PDF dogrudan gonderilir, rasterlenmez)")
    s.add_argument("--roll", default="36 in (914 mm)",
                   help="Rulo genisligi: mm cinsinden sayi veya " + ", ".join(ROLL_PRESETS))
    s.add_argument("--margin", type=float, default=5.0, help="Kenar boslugu mm")
    s.add_argument("--page-size", default="original",
                   help="Standart sayfa boyutuna olcekle: " + ", ".join(PAPER_SIZES))
    s.add_argument("--fit-width", action="store_true", help="Rulo genisligine sigdir")
    s.add_argument("--scale", type=float, default=100.0, help="Olcek yuzdesi")
    s.add_argument("--rotate", choices=["auto", "0", "90"], default="auto")
    s.add_argument("--nest", action="store_true", help="Sayfalari yan yana diz (kagit tasarrufu)")
    s.add_argument("--cut-lines", action="store_true")
    s.add_argument("--gray", action="store_true", help="Gri tonlamali")
    s.add_argument("--roll-source", choices=["auto", "roll1", "roll2"], default="auto",
                   help="Kagit kaynagi: otomatik, Rulo 1, Rulo 2")
    s.add_argument("--cutter", choices=["default", "on", "off"], default="default",
                   help="Otomatik kesici: yazici ayari, acik, kapali")
    s.add_argument("--no-pjl", action="store_true", help="Yaziciya PJL ayar komutlari gonderme")
    s.add_argument("--raster", choices=["jpeg", "tiff", "rtl"], default="jpeg",
                   help="PDF/resim rasterlenince kullanilacak format (varsayilan jpeg)")
    s.add_argument("--dpi", type=int, default=300)
    s.add_argument("--copies", type=int, default=1)
    s.add_argument("--pages", help="Sadece bu sayfalar, or. 1,3-5")
    s.add_argument("--protocol", choices=["raw", "lpr"], default="raw")
    s.add_argument("--port", type=int, default=9100)
    s.add_argument("--queue", default="raw", help="LPR kuyruk adi")
    s.add_argument("-o", "--output", help="Gondermek yerine is dosyasini diske yaz")
    s.set_defaults(func=cmd_send)

    st = sub.add_parser("status", help="Yazici durumunu ve kartus bilgisini goster")
    st.add_argument("printer")
    st.add_argument("--port", type=int, default=9100)
    st.set_defaults(func=cmd_status)

    g = sub.add_parser("gui", help="Pencereli arayuzu ac")
    g.set_defaults(func=lambda a: __import__("hpsend.gui", fromlist=["main"]).main())
    return p


def main(argv: Optional[List[str]] = None) -> int:
    p = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    # "Birlikte ac" / exe'ye dosya surukleme: arguman dosya ise arayuzu o dosyalarla ac
    if argv and argv[0] not in ("send", "status", "gui", "-h", "--help", "--version") \
            and all(os.path.isfile(x) for x in argv):
        from .gui import main as gui_main
        return gui_main(argv)
    a = p.parse_args(argv)
    if not a.cmd:
        from .gui import main as gui_main
        return gui_main()
    return a.func(a) or 0


if __name__ == "__main__":
    sys.exit(main())
