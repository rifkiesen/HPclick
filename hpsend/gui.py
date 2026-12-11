"""PlotSend - genis format yazicilar icin surukle-birak yazdirma arayuzu (tkinter).

Duzen: ustte yazici secimi, ortada rulo onizlemesi, altta dosya listesi,
sagda ayarlar ve buyuk Yazdir dugmesi.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Tuple

from . import __version__
from .layout import PAPER_SIZES, ROLL_PRESETS, Page, Settings, layout, load_pages, paper_usage_mm
from . import winprint
from .render import build_print_jobs, iter_driver_pages
from .status import discover, full_report, ink_levels, printer_name
from .transport import send_lpr, send_raw

try:  # Surukle-birak (opsiyonel paket)
    from tkinterdnd2 import DND_FILES, TkinterDnD  # type: ignore
    _BaseTk = TkinterDnD.Tk
except Exception:  # noqa: BLE001
    DND_FILES = None
    _BaseTk = tk.Tk

APP = "PlotSend"
CONFIG = os.path.join(os.path.expanduser("~"), ".plotsend.json")
FILETYPES = [("Yazdırılabilir dosyalar", "*.pdf *.ps *.jpg *.jpeg *.tif *.tiff *.png *.bmp *.plt *.hpgl *.prn"),
             ("Tüm dosyalar", "*.*")]

BG = "#eef0f3"
PANEL = "#ffffff"
ACCENT = "#1565c0"
ACCENT_DARK = "#0d47a1"
TEXT = "#1f2328"
MUTED = "#6b7280"
ROLL = "#fbfbfb"
PAGE_BORDER = "#9aa4b2"
WARN = "#d93025"

QUALITY = {"Hızlı (150 dpi)": 150, "Normal (300 dpi)": 300, "En iyi (600 dpi)": 600}
SCALE = {"Orijinal boyut": "original", "Rulo genişliğine sığdır": "fit_width", "Yüzde (%)": "percent"}
ROTATE = {"Otomatik": "auto", "Döndürme": "0", "90 derece": "90"}
COLOR = {"Renkli": "color", "Siyah-beyaz": "gray"}
SOURCE = {"Otomatik": "auto", "Rulo 1": "roll1", "Rulo 2": "roll2"}
CUTTER = {"Yazıcı ayarı": "default", "Açık (kes)": "on", "Kapalı (kesme)": "off"}


def _inv(d: Dict[str, str], v) -> str:
    return next((k for k, x in d.items() if x == v), next(iter(d)))


class App(_BaseTk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP} {__version__}")
        self.geometry("1240x800")
        self.minsize(980, 640)
        self.configure(bg=BG)
        self._set_icon()

        self.q: "queue.Queue" = queue.Queue()
        self.pages: List[Page] = []
        self.thumbs: Dict[Tuple[str, int], object] = {}   # (path, index) -> PIL kucuk resim
        self._tk_imgs: List[object] = []
        self.history: List[Tuple[str, str, str, str]] = []
        self.printers: Dict[str, str] = {}                 # gorunen ad -> ip
        self.cfg = self._load_cfg()

        self._style()
        self._build_header()
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self._build_right(body)
        self._build_center(body)
        self._build_statusbar()

        self.devmodes: Dict[str, object] = {}              # surucu adi -> DEVMODE (surucu ayarlari)
        for ip in self.cfg.get("printers", []):
            self._add_printer(ip, ip)
        for name in winprint.list_printers():               # Windows'ta kurulu suruculer
            self.printers[winprint.PREFIX + name] = winprint.PREFIX + name
        self.printer_cb["values"] = list(self.printers)
        if self.cfg.get("printer"):
            self.printer_var.set(self._display_for(self.cfg["printer"]))
        self._bind_dnd()
        self.after(120, self._pump)
        self.after(300, self.redraw)
        if self.printer_ip():
            self.after(800, self.refresh_ink)

    # ================================================================ build ui
    def _set_icon(self) -> None:
        here = os.path.dirname(os.path.abspath(__file__))
        for cand in (os.path.join(here, "plotsend.ico"),):
            if os.path.exists(cand):
                try:
                    self.iconbitmap(cand)
                except tk.TclError:
                    pass

    def _style(self) -> None:
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        base = ("Segoe UI", 10)
        st.configure(".", font=base, background=PANEL, foreground=TEXT)
        st.configure("TFrame", background=PANEL)
        st.configure("Bg.TFrame", background=BG)
        st.configure("TLabel", background=PANEL, foreground=TEXT)
        st.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        st.configure("Section.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI Semibold", 11))
        st.configure("Header.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI Semibold", 15))
        st.configure("TCheckbutton", background=PANEL)
        st.configure("TRadiobutton", background=PANEL)
        st.configure("Print.TButton", font=("Segoe UI Semibold", 13), foreground="white",
                     background=ACCENT, padding=(10, 8), borderwidth=0)
        st.map("Print.TButton", background=[("disabled", "#9bb8dc"), ("active", ACCENT_DARK)])
        st.configure("Link.TButton", foreground=ACCENT, background=PANEL, borderwidth=0, padding=(4, 2))
        st.map("Link.TButton", background=[("active", "#e8f0fb")])
        st.configure("Treeview", rowheight=26, fieldbackground=PANEL, background=PANEL)
        st.configure("Treeview.Heading", font=("Segoe UI Semibold", 9))

    def _build_header(self) -> None:
        bar = tk.Frame(self, bg=PANEL, height=56)
        bar.pack(fill="x", padx=0, pady=(0, 10))
        logo = tk.Canvas(bar, width=34, height=34, bg=PANEL, highlightthickness=0)
        logo.pack(side="left", padx=(14, 6), pady=10)
        logo.create_oval(3, 3, 31, 31, fill=ACCENT, outline="")
        logo.create_rectangle(11, 9, 23, 25, fill="white", outline="")
        logo.create_line(13, 14, 21, 14, fill=ACCENT)
        logo.create_line(13, 18, 21, 18, fill=ACCENT)
        ttk.Label(bar, text=APP, style="Header.TLabel").pack(side="left")

        ttk.Button(bar, text="Geçmiş", style="Link.TButton", command=self.show_history).pack(side="right", padx=(0, 14))
        ttk.Button(bar, text="Yazıcı durumu", style="Link.TButton", command=self.show_status).pack(side="right")
        self.ink_canvas = tk.Canvas(bar, width=150, height=30, bg=PANEL, highlightthickness=0)
        self.ink_canvas.pack(side="right", padx=10)
        self.drv_btn = ttk.Button(bar, text="Sürücü ayarları", style="Link.TButton", command=self.driver_settings)
        self.drv_btn.pack(side="right")
        ttk.Button(bar, text="Yazıcı bul / ekle", style="Link.TButton", command=self.find_printers).pack(side="right")
        self.printer_var = tk.StringVar()
        self.printer_cb = ttk.Combobox(bar, textvariable=self.printer_var, width=34)
        self.printer_cb.pack(side="right", padx=6)
        self.printer_cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_ink())
        self.printer_cb.bind("<Return>", lambda e: self._printer_typed())
        self.printer_cb.bind("<FocusOut>", lambda e: self._printer_typed())
        ttk.Label(bar, text="Yazıcı:", style="Muted.TLabel").pack(side="right")

    def _build_center(self, parent) -> None:
        center = tk.Frame(parent, bg=BG)
        center.pack(side="left", fill="both", expand=True)

        prev = tk.Frame(center, bg=PANEL)
        prev.pack(fill="both", expand=True)
        top = tk.Frame(prev, bg=PANEL)
        top.pack(fill="x", padx=12, pady=(10, 0))
        ttk.Label(top, text="Önizleme", style="Section.TLabel").pack(side="left")
        self.usage_lbl = ttk.Label(top, text="", style="Muted.TLabel")
        self.usage_lbl.pack(side="right")
        self.canvas = tk.Canvas(prev, bg="#e4e7eb", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=12, pady=10)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Double-Button-1>", lambda e: self.add_files())

        files = tk.Frame(center, bg=PANEL)
        files.pack(fill="x", pady=(10, 0))
        ft = tk.Frame(files, bg=PANEL)
        ft.pack(fill="x", padx=12, pady=(8, 4))
        ttk.Label(ft, text="Dosyalar", style="Section.TLabel").pack(side="left")
        ttk.Button(ft, text="Tümünü temizle", style="Link.TButton", command=self.clear).pack(side="right")
        ttk.Button(ft, text="Kaldır", style="Link.TButton", command=self.remove_selected).pack(side="right")
        ttk.Button(ft, text="+ Dosya ekle", style="Link.TButton", command=self.add_files).pack(side="right")
        cols = ("on", "name", "size", "info")
        self.tree = ttk.Treeview(files, columns=cols, show="headings", height=6, selectmode="extended")
        for c, t, w in (("on", "Yazdır", 60), ("name", "Dosya / sayfa", 320),
                        ("size", "Boyut (mm)", 120), ("info", "Bilgi", 200)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c in ("name", "info") else "center")
        self.tree.pack(fill="x", padx=12, pady=(0, 10))
        self.tree.bind("<Button-1>", self._tree_click)
        self.tree.bind("<Delete>", lambda e: self.remove_selected())

    def _section(self, parent, title: str) -> ttk.Frame:
        ttk.Label(parent, text=title, style="Section.TLabel").pack(anchor="w", pady=(10, 2))
        f = ttk.Frame(parent)
        f.pack(fill="x")
        return f

    def _row(self, parent, label: str, widget_factory):
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text=label, width=18).pack(side="left")
        w = widget_factory(r)
        w.pack(side="left", fill="x", expand=True)
        return w

    def _build_right(self, parent) -> None:
        right = tk.Frame(parent, bg=PANEL, width=330)
        right.pack(side="right", fill="y", padx=(10, 0))
        right.pack_propagate(False)
        bottom = ttk.Frame(right)
        bottom.pack(side="bottom", fill="x", padx=16, pady=(4, 12))
        self.summary_lbl = ttk.Label(bottom, text="", style="Muted.TLabel", wraplength=290, justify="left")
        self.summary_lbl.pack(anchor="w", pady=(0, 8))
        self.print_btn = ttk.Button(bottom, text="Yazdır", style="Print.TButton", command=self.print_now)
        self.print_btn.pack(fill="x")

        inner = ttk.Frame(right)
        inner.pack(fill="both", expand=True, padx=16, pady=6)
        c = self.cfg
        upd = lambda *_: self.redraw()  # noqa: E731

        sec = self._section(inner, "Kâğıt")
        self.source_var = tk.StringVar(value=c.get("source", "Otomatik"))
        self._row(sec, "Kâğıt kaynağı", lambda p: ttk.Combobox(p, textvariable=self.source_var,
                                                               values=list(SOURCE), state="readonly"))
        self.roll_var = tk.StringVar(value=c.get("roll", next(iter(ROLL_PRESETS))))
        self._row(sec, "Rulo genişliği", lambda p: ttk.Combobox(
            p, textvariable=self.roll_var, values=list(ROLL_PRESETS) + ["Özel (mm)"], state="readonly"))
        self.cutter_var = tk.StringVar(value=c.get("cutter", "Yazıcı ayarı"))
        self._row(sec, "Otomatik kesme", lambda p: ttk.Combobox(p, textvariable=self.cutter_var,
                                                                values=list(CUTTER), state="readonly"))

        sec = self._section(inner, "Yazdırma")
        self.copies_var = tk.IntVar(value=1)
        self._row(sec, "Kopya", lambda p: ttk.Spinbox(p, from_=1, to=999, textvariable=self.copies_var))
        self.quality_var = tk.StringVar(value=c.get("quality", "Normal (300 dpi)"))
        self._row(sec, "Kalite", lambda p: ttk.Combobox(p, textvariable=self.quality_var,
                                                        values=list(QUALITY), state="readonly"))
        self.color_var = tk.StringVar(value=c.get("color", "Renkli"))
        self._row(sec, "Renk", lambda p: ttk.Combobox(p, textvariable=self.color_var,
                                                      values=list(COLOR), state="readonly"))

        sec = self._section(inner, "Düzen")
        self.size_var = tk.StringVar(value=c.get("size", "Orijinal"))
        self._row(sec, "Sayfa boyutu", lambda p: ttk.Combobox(
            p, textvariable=self.size_var, values=["Orijinal"] + list(PAPER_SIZES), state="readonly"))
        self.scale_var = tk.StringVar(value=c.get("scale", "Orijinal boyut"))
        self.scale_cb = self._row(sec, "Ölçek", lambda p: ttk.Combobox(p, textvariable=self.scale_var,
                                                                       values=list(SCALE), state="readonly"))
        self.percent_var = tk.DoubleVar(value=c.get("percent", 100.0))
        self.percent_sb = self._row(sec, "Yüzde", lambda p: ttk.Spinbox(p, from_=5, to=1000, increment=5,
                                                                        textvariable=self.percent_var))
        self.rotate_var = tk.StringVar(value=c.get("rotate", "Otomatik"))
        self._row(sec, "Döndürme", lambda p: ttk.Combobox(p, textvariable=self.rotate_var,
                                                          values=list(ROTATE), state="readonly"))
        self.nest_var = tk.BooleanVar(value=c.get("nest", False))
        ttk.Checkbutton(sec, text="Kâğıt tasarrufu (sayfaları yan yana diz)", variable=self.nest_var,
                        command=upd).pack(anchor="w", pady=2)
        self.cut_var = tk.BooleanVar(value=c.get("cut", False))
        ttk.Checkbutton(sec, text="Kesim çizgileri", variable=self.cut_var, command=upd).pack(anchor="w")

        ttk.Button(inner, text="Gelişmiş ayarlar...", style="Link.TButton",
                   command=self.show_advanced).pack(anchor="w", pady=(12, 0))

        # Gelismis ayarlar ayri pencerede (gerektiginde acilir)
        self.adv = tk.Toplevel(self)
        self.adv.withdraw()
        self.adv.title(f"{APP} - Gelişmiş ayarlar")
        self.adv.configure(bg=PANEL)
        self.adv.resizable(False, False)
        self.adv.protocol("WM_DELETE_WINDOW", self.adv.withdraw)
        sec = ttk.Frame(self.adv)
        sec.pack(fill="both", expand=True, padx=16, pady=12)
        self.roll_custom = tk.DoubleVar(value=c.get("roll_custom", 914.4))
        self._row(sec, "Özel rulo genişliği mm", lambda p: ttk.Spinbox(p, from_=100, to=1600, increment=1,
                                                                       textvariable=self.roll_custom))
        self.margin_var = tk.DoubleVar(value=c.get("margin", 5.0))
        self._row(sec, "Kenar boşluğu mm", lambda p: ttk.Spinbox(p, from_=0, to=30, increment=1,
                                                                 textvariable=self.margin_var))
        self.ps_var = tk.BooleanVar(value=c.get("ps", False))
        ttk.Checkbutton(sec, text="PostScript modeli (PDF'i aynen gönder)", variable=self.ps_var,
                        command=upd).pack(anchor="w")
        self.pjl_var = tk.BooleanVar(value=c.get("pjl", True))
        ttk.Checkbutton(sec, text="Rulo/renk/kesme komutlarını yazıcıya gönder", variable=self.pjl_var,
                        command=upd).pack(anchor="w")
        self.format_var = tk.StringVar(value=c.get("format", "jpeg"))
        self._row(sec, "Gönderim formatı", lambda p: ttk.Combobox(p, textvariable=self.format_var,
                                                                  values=["jpeg", "tiff", "rtl"], state="readonly"))
        self.proto_var = tk.StringVar(value=c.get("proto", "raw"))
        self._row(sec, "Protokol", lambda p: ttk.Combobox(p, textvariable=self.proto_var,
                                                          values=["raw", "lpr"], state="readonly"))
        ttk.Button(sec, text="Kapat", command=self.adv.withdraw).pack(anchor="e", pady=(10, 0))

        self.roll_var.trace_add("write", lambda *_: self.show_advanced()
                                if self.roll_var.get() == "Özel (mm)" else None)
        def size_changed(*_):
            st = "disabled" if self.size_var.get() != "Orijinal" else "!disabled"
            self.scale_cb.state([st, "readonly"] if st == "!disabled" else [st])
            self.percent_sb.state([st])
        self.size_var.trace_add("write", size_changed)
        self.after(50, size_changed)
        for v in (self.size_var, self.source_var, self.cutter_var, self.roll_var, self.roll_custom, self.margin_var, self.copies_var, self.scale_var,
                  self.percent_var, self.rotate_var, self.color_var):
            v.trace_add("write", upd)

    def _build_statusbar(self) -> None:
        self.status_var = tk.StringVar(value="Hazır. Dosyaları pencereye sürükleyin veya '+ Dosya ekle'ye tıklayın.")
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=12, pady=(0, 8))
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=160)
        self.progress.pack(side="right")
        tk.Label(bar, textvariable=self.status_var, bg=BG, fg=MUTED, anchor="w",
                 font=("Segoe UI", 9)).pack(side="left", fill="x", expand=True)

    def _bind_dnd(self) -> None:
        if DND_FILES is None:
            return
        for w in (self, self.canvas, self.tree):
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", lambda e: self.add_paths(self.tk.splitlist(e.data)))
            except Exception:  # noqa: BLE001
                pass

    # ================================================================ settings
    def settings(self) -> Settings:
        roll = self.roll_var.get()
        try:
            width = ROLL_PRESETS[roll] if roll in ROLL_PRESETS else float(self.roll_custom.get())
        except (tk.TclError, ValueError):
            width = 914.4

        def num(var, default):
            try:
                return var.get()
            except (tk.TclError, ValueError):
                return default
        return Settings(
            roll_width_mm=width, margin_mm=float(num(self.margin_var, 5.0)),
            scale_mode=SCALE.get(self.scale_var.get(), "original"), percent=float(num(self.percent_var, 100)),
            page_size=self.size_var.get() if self.size_var.get() in PAPER_SIZES else "original",
            rotation=ROTATE.get(self.rotate_var.get(), "auto"), nesting=self.nest_var.get(),
            cut_lines=self.cut_var.get(), color=COLOR.get(self.color_var.get(), "color"),
            dpi=QUALITY.get(self.quality_var.get(), 300), copies=max(1, int(num(self.copies_var, 1))),
            raster_format=self.format_var.get(), postscript_model=self.ps_var.get(),
            roll_source=SOURCE.get(self.source_var.get(), "auto"),
            cutter=CUTTER.get(self.cutter_var.get(), "default"), send_pjl=self.pjl_var.get())

    def _load_cfg(self) -> dict:
        try:
            with open(CONFIG, encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            return {}

    def _save_cfg(self) -> None:
        cfg = {"printer": self.printer_ip(), "printers": sorted(v for v in set(self.printers.values()) if not v.startswith(winprint.PREFIX)),
               "roll": self.roll_var.get(), "roll_custom": float(self.settings().roll_width_mm),
               "margin": self.settings().margin_mm, "quality": self.quality_var.get(),
               "color": self.color_var.get(), "scale": self.scale_var.get(), "size": self.size_var.get(),
               "percent": self.settings().percent, "rotate": self.rotate_var.get(),
               "nest": self.nest_var.get(), "cut": self.cut_var.get(), "ps": self.ps_var.get(),
               "format": self.format_var.get(), "proto": self.proto_var.get(),
               "source": self.source_var.get(), "cutter": self.cutter_var.get(), "pjl": self.pjl_var.get()}
        try:
            with open(CONFIG, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=1)
        except OSError:
            pass

    # ================================================================ printers
    def _display_for(self, ip: str) -> str:
        return next((k for k, v in self.printers.items() if v == ip), ip)

    def _add_printer(self, ip: str, name: str) -> str:
        disp = f"{name} ({ip})" if name and name != ip else ip
        for k, v in list(self.printers.items()):
            if v == ip:
                del self.printers[k]
        self.printers[disp] = ip
        self.printer_cb["values"] = list(self.printers)
        return disp

    def printer_ip(self) -> str:
        v = self.printer_var.get().strip()
        return self.printers.get(v, v)

    def driver_name(self) -> str:
        """Secili yazici bir Windows surucusu ise adini dondurur, degilse ''."""
        v = self.printer_ip()
        return v[len(winprint.PREFIX):] if v.startswith(winprint.PREFIX) else ""

    def driver_settings(self) -> None:
        name = self.driver_name()
        if not name:
            messagebox.showinfo(APP, "Sürücü ayarları, yazıcı listesinden 'Windows: ...' ile başlayan "
                                     "(Windows'ta kurulu) bir yazıcı seçildiğinde kullanılır.\n\n"
                                     "Kâğıt türü, baskı kalitesi ve rulo gibi ayarlar sürücünün kendi "
                                     "penceresinden yapılır.")
            return
        try:
            dm = winprint.driver_dialog(name, self.winfo_id(), self.devmodes.get(name))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, f"Sürücü ayarları açılamadı: {e}")
            return
        if dm is not None:
            self.devmodes[name] = dm
            self.status(f"Sürücü ayarları kaydedildi: {name}")

    def _printer_typed(self) -> None:
        ip = self.printer_ip()
        if self.driver_name():
            return
        if ip and ip not in self.printers.values():
            self.printer_var.set(self._add_printer(ip, ip))
            self.refresh_ink()

    def find_printers(self) -> None:
        self.busy(True, "Ağda yazıcı aranıyor (port 9100)...")

        def work():
            try:
                found = discover()
            except Exception as e:  # noqa: BLE001
                found = []
                self.ui(lambda: messagebox.showerror(APP, f"Arama hatası: {e}"))

            def done():
                self.busy(False)
                for ip, name in found:
                    self._add_printer(ip, name)
                if found:
                    if not self.printer_ip():
                        self.printer_var.set(self._display_for(found[0][0]))
                    self.status(f"{len(found)} yazıcı bulundu.")
                    self.refresh_ink()
                else:
                    self.status("Yazıcı bulunamadı. IP adresini yazıcı kutusuna elle yazabilirsiniz.")
            self.ui(done)
        threading.Thread(target=work, daemon=True).start()

    def refresh_ink(self) -> None:
        ip = self.printer_ip()
        if not ip or self.driver_name():
            self.ink_canvas.delete("all")
            return

        def work():
            name = printer_name(ip)
            levels = ink_levels(ip)

            def done():
                if name:
                    self.printer_var.set(self._add_printer(ip, name))
                self._draw_ink(levels, online=bool(name or levels))
            self.ui(done)
        threading.Thread(target=work, daemon=True).start()

    def _draw_ink(self, levels, online: bool) -> None:
        c = self.ink_canvas
        c.delete("all")
        c.create_oval(2, 11, 10, 19, fill="#2e7d32" if online else "#9e9e9e", outline="")
        palette = {"C": "#00a0e0", "M": "#e0007a", "Y": "#f5d000", "K": "#222", "MK": "#111", "G": "#888",
                   "PK": "#333", "CYAN": "#00a0e0", "MAGENTA": "#e0007a", "YELLOW": "#f5d000", "BLACK": "#222"}
        x = 16
        for label, pct, _state in levels[:8]:
            col = palette.get(str(label).upper(), "#777")
            c.create_rectangle(x, 4, x + 12, 26, outline="#bbb")
            if pct is not None:
                h = int(22 * max(0, min(100, pct)) / 100)
                c.create_rectangle(x + 1, 26 - h, x + 12, 26, fill=col, outline="")
            x += 16

    # ================================================================ files
    def add_files(self) -> None:
        self.add_paths(filedialog.askopenfilenames(filetypes=FILETYPES))

    def add_paths(self, paths) -> None:
        paths = [p for p in paths if p and os.path.isfile(p)]
        if not paths:
            return
        self.busy(True, "Dosyalar okunuyor...")

        def work():
            new, errors = [], []
            for p in paths:
                try:
                    pages = load_pages(p)
                    for pg in pages:
                        if pg.previewable:
                            self._make_thumb(pg)
                    new.extend(pages)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{os.path.basename(p)}: {e}")

            def done():
                self.pages.extend(new)
                self.busy(False, f"{len(new)} sayfa eklendi." if new else "")
                if errors:
                    messagebox.showwarning(APP, "Eklenemeyen dosyalar:\n" + "\n".join(errors))
                self.refresh_tree()
            self.ui(done)
        threading.Thread(target=work, daemon=True).start()

    def _make_thumb(self, pg: Page) -> None:
        from .jobs import render_page
        key = (pg.path, pg.index)
        if key in self.thumbs:
            return
        longest = max(pg.w_mm, pg.h_mm, 1)
        dpi = max(3.0, 400 / (longest / 25.4))  # uzun kenar ~400 px
        try:
            img = render_page(pg.path, pg.kind, pg.index, dpi)
            img.thumbnail((400, 400))
            self.thumbs[key] = img.convert("RGB")
        except Exception:  # noqa: BLE001
            self.thumbs[key] = None

    def refresh_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, p in enumerate(self.pages):
            info = "" if p.previewable else "Doğrudan gönderilir (önizleme yok)"
            size = f"{p.w_mm:.0f} x {p.h_mm:.0f}" if p.w_mm else "-"
            self.tree.insert("", "end", iid=str(i), values=("☑" if p.enabled else "☐", p.label, size, info))
        self.redraw()

    def _tree_click(self, e) -> None:
        if self.tree.identify_column(e.x) == "#1":
            row = self.tree.identify_row(e.y)
            if row:
                p = self.pages[int(row)]
                p.enabled = not p.enabled
                self.refresh_tree()
                return "break"

    def remove_selected(self) -> None:
        sel = {int(i) for i in self.tree.selection()}
        self.pages = [p for i, p in enumerate(self.pages) if i not in sel]
        self.refresh_tree()

    def clear(self) -> None:
        self.pages.clear()
        self.refresh_tree()

    # ================================================================ preview
    def redraw(self) -> None:
        cv = self.canvas
        cv.delete("all")
        self._tk_imgs.clear()
        W, H = max(cv.winfo_width(), 50), max(cv.winfo_height(), 50)
        s = self.settings()
        sheets = layout(self.pages, s)
        enabled = [p for p in self.pages if p.enabled]
        if not enabled:
            cv.create_text(W / 2, H / 2 - 10, text="Dosyaları buraya sürükleyip bırakın",
                           font=("Segoe UI Semibold", 14), fill=MUTED)
            cv.create_text(W / 2, H / 2 + 16, text="veya çift tıklayarak dosya seçin  (PDF, JPEG, TIFF, PNG, PLT)",
                           font=("Segoe UI", 10), fill=MUTED)
            self.usage_lbl.config(text="")
            self.summary_lbl.config(text="Yazdırılacak dosya yok.")
            return

        roll = s.roll_width_mm
        gap = 12.0
        total_len = sum(sh.length_mm for sh in sheets) + gap * max(0, len(sheets) - 1) + 2 * s.margin_mm
        total_len = max(total_len, roll * 0.3)
        pad = 34
        k = min((W - 2 * pad) / roll, (H - 2 * pad) / max(total_len, 1))
        rx = (W - roll * k) / 2
        ry = pad
        # rulo
        cv.create_rectangle(rx + 3, ry + 3, rx + roll * k + 3, ry + total_len * k + 3, fill="#cfd4da", outline="")
        cv.create_rectangle(rx, ry, rx + roll * k, ry + total_len * k, fill=ROLL, outline="#c4c9d0")
        cv.create_text(rx + roll * k / 2, ry - 14, text=f"{roll:.0f} mm", fill=MUTED, font=("Segoe UI", 9))
        cv.create_text(rx + roll * k + 8, ry + total_len * k / 2, text=f"{total_len / 1000:.2f} m",
                       fill=MUTED, font=("Segoe UI", 9), anchor="w")

        from PIL import Image, ImageTk
        y0 = s.margin_mm
        clipped = 0
        for sh in sheets:
            for it in sh.items:
                x = rx + (s.margin_mm + it.x_mm) * k
                y = ry + (y0 + it.y_mm) * k
                w, h = max(2, it.w_mm * k), max(2, it.h_mm * k)
                thumb = self.thumbs.get((it.page.path, it.page.index))
                cw, ch = (max(2, v * k) for v in it.content_mm)
                cv.create_rectangle(x, y, x + w, y + h, fill="white", outline="")
                if thumb is not None and cw > 4 and ch > 4:
                    im = thumb.transpose(Image.Transpose.ROTATE_90) if it.rotated else thumb
                    if s.color == "gray":
                        im = im.convert("L")
                    im = im.resize((int(cw), int(ch)))
                    tkimg = ImageTk.PhotoImage(im)
                    self._tk_imgs.append(tkimg)
                    cv.create_image(x + (w - cw) / 2, y + (h - ch) / 2, image=tkimg, anchor="nw")
                if s.page_size != "original" and w > 30 and h > 16:
                    cv.create_text(x + w - 4, y + h - 4, text=s.page_size, anchor="se",
                                   fill=ACCENT, font=("Segoe UI Semibold", 9))
                border = WARN if it.clipped else (PAGE_BORDER if not s.cut_lines else "#000")
                cv.create_rectangle(x, y, x + w, y + h, outline=border, dash=(3, 2) if s.cut_lines else None)
                clipped += it.clipped
            y0 += sh.length_mm + gap
        # yazdirilabilir alan sinirlari
        cv.create_line(rx + s.margin_mm * k, ry, rx + s.margin_mm * k, ry + total_len * k, fill="#e3e6ea", dash=(2, 4))
        cv.create_line(rx + (roll - s.margin_mm) * k, ry, rx + (roll - s.margin_mm) * k, ry + total_len * k,
                       fill="#e3e6ea", dash=(2, 4))

        n_items = sum(len(sh.items) for sh in sheets)
        direct = sum(1 for p in enabled if not p.previewable)
        usage = paper_usage_mm(sheets, s) / 1000
        self.usage_lbl.config(text=f"{n_items} sayfa  |  tahmini kâğıt: {usage:.2f} m")
        lines = [f"{n_items} sayfa, {s.copies} kopya, {usage:.2f} m kâğıt",
                 f"{self.source_var.get()}  |  {self.color_var.get()}  |  "
                 f"{'Orijinal boyut' if s.page_size == 'original' else s.page_size}"]
        if direct:
            lines.append(f"{direct} dosya önizlemesiz doğrudan gönderilecek")
        if clipped:
            lines.append(f"Dikkat: {clipped} sayfa rulo genişliğine sığmıyor (kırmızı). "
                         "Ölçeği 'Rulo genişliğine sığdır' yapın.")
        self.summary_lbl.config(text="\n".join(lines), foreground=WARN if clipped else MUTED)

    # ================================================================ print
    def print_now(self) -> None:
        ip = self.printer_ip()
        if not ip:
            messagebox.showwarning(APP, "Önce bir yazıcı seçin veya IP adresini yazın.")
            return
        if not any(p.enabled for p in self.pages):
            messagebox.showinfo(APP, "Yazdırılacak dosya yok.")
            return
        s = self.settings()
        proto = self.proto_var.get()
        pages = [p for p in self.pages if p.enabled]
        self._save_cfg()
        self.busy(True, "Yazdırılıyor...")
        self.print_btn.state(["disabled"])

        driver = self.driver_name()
        devmode = self.devmodes.get(driver) if driver else None

        def work_driver():
            ok = err = 0
            log = lambda m: self.ui(lambda: self.status(m.strip()))  # noqa: E731
            try:
                gen = iter_driver_pages(pages, s, log=log)
                ok = winprint.print_images(driver, gen, doc_name=f"{APP}: {pages[0].label}",
                                           devmode=devmode, log=log)
                self._hist(pages[0].label + (f" +{len(pages) - 1}" if len(pages) > 1 else ""),
                           "Gönderildi", f"Windows sürücüsü: {driver}, {ok} sayfa")
            except Exception as e:  # noqa: BLE001
                err += 1
                self._hist("(sürücü)", "HATA", str(e))

            def done():
                self.busy(False, f"Bitti: {ok} sayfa sürücüye gönderildi" + (", hata var (Geçmiş)" if err else "."))
                self.print_btn.state(["!disabled"])
                if err:
                    messagebox.showerror(APP, "Sürücüyle yazdırılamadı. Ayrıntılar 'Geçmiş' penceresinde.")
            self.ui(done)

        def work():
            ok = err = 0
            try:
                jobs = build_print_jobs(pages, s, log=lambda m: self.ui(lambda: self.status(m.strip())))
                for i, job in enumerate(jobs, 1):
                    self.ui(lambda i=i, n=len(jobs), j=job: self.status(f"Gönderiliyor {i}/{n}: {j.name}"))
                    try:
                        if proto == "lpr":
                            send_lpr(ip, job.data, job_name=job.name)
                        else:
                            send_raw(ip, job.data)
                        ok += 1
                        self._hist(job.name, "Gönderildi", f"{job.description}, {len(job.data) / 1e6:.1f} MB")
                    except OSError as e:
                        err += 1
                        self._hist(job.name, "HATA", str(e))
            except Exception as e:  # noqa: BLE001
                err += 1
                self._hist("(hazırlık)", "HATA", str(e))

            def done():
                self.busy(False, f"Bitti: {ok} iş gönderildi" + (f", {err} hata (Geçmiş'e bakın)" if err else "."))
                self.print_btn.state(["!disabled"])
                if err:
                    messagebox.showerror(APP, f"{err} iş gönderilemedi. Ayrıntılar 'Geçmiş' penceresinde.")
            self.ui(done)
        threading.Thread(target=work_driver if driver else work, daemon=True).start()

    def _hist(self, name: str, state: str, detail: str) -> None:
        t = _dt.datetime.now().strftime("%H:%M:%S")
        self.ui(lambda: self.history.append((t, name, state, detail)))

    # ================================================================ windows
    def show_advanced(self) -> None:
        self.adv.deiconify()
        self.adv.lift()

    def show_history(self) -> None:
        win = tk.Toplevel(self)
        win.title(f"{APP} - Geçmiş")
        win.geometry("760x360")
        tv = ttk.Treeview(win, columns=("t", "n", "s", "d"), show="headings")
        for c, t, w in (("t", "Saat", 80), ("n", "İş", 240), ("s", "Durum", 100), ("d", "Ayrıntı", 320)):
            tv.heading(c, text=t)
            tv.column(c, width=w)
        for row in reversed(self.history):
            tv.insert("", "end", values=row)
        tv.pack(fill="both", expand=True, padx=8, pady=8)

    def show_status(self) -> None:
        ip = self.printer_ip()
        if not ip:
            messagebox.showwarning(APP, "Önce bir yazıcı seçin.")
            return
        win = tk.Toplevel(self)
        win.title(f"{APP} - Yazıcı durumu ({ip})")
        win.geometry("720x520")
        txt = tk.Text(win, wrap="word", font=("Consolas", 9))
        txt.pack(fill="both", expand=True, padx=8, pady=8)
        txt.insert("end", "Sorgulanıyor...\n")
        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(0, 8))

        def copy():
            self.clipboard_clear()
            self.clipboard_append(txt.get("1.0", "end"))
        ttk.Button(bar, text="Panoya kopyala", command=copy).pack(side="right")

        def work():
            rep = full_report(ip)

            def done():
                txt.delete("1.0", "end")
                txt.insert("end", rep)
            self.ui(done)
        threading.Thread(target=work, daemon=True).start()

    # ================================================================ helpers
    def ui(self, fn) -> None:
        self.q.put(fn)

    def _pump(self) -> None:
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        self.after(100, self._pump)

    def status(self, msg: str) -> None:
        if msg:
            self.status_var.set(msg)

    def busy(self, on: bool, msg: str = "") -> None:
        if on:
            self.progress.start(12)
        else:
            self.progress.stop()
        self.status(msg)


def main(paths: Optional[List[str]] = None) -> int:
    app = App()
    if paths:
        app.after(400, lambda: app.add_paths(paths))
    app.mainloop()
    return 0
