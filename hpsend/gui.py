"""HP Click benzeri basit pencereli arayuz (tkinter, Python ile birlikte gelir)."""

from __future__ import annotations

import json
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .jobs import JobOptions, build_jobs
from .status import full_report
from .transport import send_lpr, send_raw

CONFIG = os.path.join(os.path.expanduser("~"), ".hpsend.json")
FILETYPES = [("Yazdirilabilir", "*.pdf *.ps *.jpg *.jpeg *.tif *.tiff *.plt *.hpgl *.png *.prn"),
             ("Tum dosyalar", "*.*")]


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("HP Send - DesignJet dogrudan yazdirma")
        self.geometry("760x560")
        self.q: "queue.Queue[str]" = queue.Queue()
        cfg = self._load()

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Yazici IP:").grid(row=0, column=0, sticky="w")
        self.ip = tk.StringVar(value=cfg.get("ip", ""))
        ttk.Entry(top, textvariable=self.ip, width=20).grid(row=0, column=1, sticky="w", padx=4)
        self.ps = tk.BooleanVar(value=cfg.get("ps", False))
        ttk.Checkbutton(top, text="PostScript modeli (PDF dogrudan)", variable=self.ps).grid(row=0, column=2, padx=8)
        ttk.Button(top, text="Yaziciyi kontrol et", command=self.check).grid(row=0, column=3, padx=4)

        ttk.Label(top, text="Raster formati:").grid(row=1, column=0, sticky="w", pady=4)
        self.raster = tk.StringVar(value=cfg.get("raster", "jpeg"))
        ttk.Combobox(top, textvariable=self.raster, values=["jpeg", "tiff", "rtl"], width=8,
                     state="readonly").grid(row=1, column=1, sticky="w", padx=4)
        ttk.Label(top, text="DPI:").grid(row=1, column=2, sticky="e")
        self.dpi = tk.IntVar(value=cfg.get("dpi", 300))
        ttk.Combobox(top, textvariable=self.dpi, values=[150, 200, 300, 600], width=6).grid(row=1, column=3, sticky="w")
        ttk.Label(top, text="Kopya:").grid(row=2, column=0, sticky="w")
        self.copies = tk.IntVar(value=1)
        ttk.Spinbox(top, from_=1, to=99, textvariable=self.copies, width=5).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Label(top, text="Protokol:").grid(row=2, column=2, sticky="e")
        self.proto = tk.StringVar(value=cfg.get("proto", "raw"))
        ttk.Combobox(top, textvariable=self.proto, values=["raw", "lpr"], width=6,
                     state="readonly").grid(row=2, column=3, sticky="w")

        mid = ttk.Frame(self, padding=(8, 0))
        mid.pack(fill="both", expand=True)
        self.files = tk.Listbox(mid, selectmode="extended", height=8)
        self.files.pack(side="left", fill="both", expand=True)
        btns = ttk.Frame(mid)
        btns.pack(side="left", fill="y", padx=6)
        ttk.Button(btns, text="Dosya ekle...", command=self.add).pack(fill="x")
        ttk.Button(btns, text="Secileni kaldir", command=self.remove).pack(fill="x", pady=4)
        ttk.Button(btns, text="Temizle", command=lambda: self.files.delete(0, "end")).pack(fill="x")
        self.send_btn = ttk.Button(btns, text="YAZDIR", command=self.send)
        self.send_btn.pack(fill="x", pady=(24, 0))

        self.log = tk.Text(self, height=12, wrap="word")
        self.log.pack(fill="both", expand=True, padx=8, pady=8)
        self.after(150, self._pump)

    # ------------------------------------------------------------ helpers
    def _load(self) -> dict:
        try:
            with open(CONFIG, encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            return {}

    def _save(self) -> None:
        try:
            with open(CONFIG, "w", encoding="utf-8") as f:
                json.dump({"ip": self.ip.get(), "ps": self.ps.get(), "raster": self.raster.get(),
                           "dpi": int(self.dpi.get()), "proto": self.proto.get()}, f)
        except OSError:
            pass

    def write(self, msg: str) -> None:
        self.q.put(msg)

    def _pump(self) -> None:
        while not self.q.empty():
            self.log.insert("end", self.q.get() + "\n")
            self.log.see("end")
        self.after(150, self._pump)

    def _need_ip(self) -> str:
        ip = self.ip.get().strip()
        if not ip:
            messagebox.showwarning("Yazici", "Once yazici IP adresini girin.")
        return ip

    # ------------------------------------------------------------ actions
    def add(self) -> None:
        for p in filedialog.askopenfilenames(filetypes=FILETYPES):
            self.files.insert("end", p)

    def remove(self) -> None:
        for i in reversed(self.files.curselection()):
            self.files.delete(i)

    def check(self) -> None:
        ip = self._need_ip()
        if ip:
            self.write(f"Yazici sorgulaniyor: {ip} ...")
            threading.Thread(target=lambda: self.write(full_report(ip)), daemon=True).start()

    def send(self) -> None:
        ip = self._need_ip()
        paths = list(self.files.get(0, "end"))
        if not ip or not paths:
            return
        self._save()
        opts = JobOptions(printer_has_postscript=self.ps.get(), raster_format=self.raster.get(),
                          dpi=int(self.dpi.get()), copies=int(self.copies.get()))
        proto = self.proto.get()
        self.send_btn.state(["disabled"])

        def work() -> None:
            try:
                for path in paths:
                    try:
                        self.write(f"Hazirlaniyor: {os.path.basename(path)}")
                        for job in build_jobs(path, opts):
                            if proto == "lpr":
                                send_lpr(ip, job.data, job_name=job.name)
                            else:
                                send_raw(ip, job.data)
                            self.write(f"  GONDERILDI: {job.name} ({job.description}, {len(job.data):,} byte)")
                    except Exception as e:  # noqa: BLE001
                        self.write(f"  HATA: {path}: {e}")
                self.write("Bitti.")
            finally:
                self.after(0, lambda: self.send_btn.state(["!disabled"]))

        threading.Thread(target=work, daemon=True).start()


def main() -> int:
    App().mainloop()
    return 0
