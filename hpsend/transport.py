"""Yaziciya veri gonderme: RAW TCP (port 9100) ve LPR/LPD (port 515)."""

from __future__ import annotations

import getpass
import os
import socket
from typing import Iterable

CHUNK = 64 * 1024


def _iter_chunks(data: bytes | Iterable[bytes]) -> Iterable[bytes]:
    if isinstance(data, (bytes, bytearray, memoryview)):
        mv = memoryview(data)
        for i in range(0, len(mv), CHUNK):
            yield bytes(mv[i:i + CHUNK])
    else:
        yield from data


def send_raw(host: str, data: bytes | Iterable[bytes], port: int = 9100,
             timeout: float = 30.0, progress=None) -> int:
    """Veriyi RAW TCP (JetDirect, 9100) ile gonderir. Gonderilen byte sayisini dondurur."""
    sent = 0
    with socket.create_connection((host, port), timeout=timeout) as s:
        for chunk in _iter_chunks(data):
            s.sendall(chunk)
            sent += len(chunk)
            if progress:
                progress(sent)
        # Yazicinin veriyi tamamen almasini bekle, sonra baglantiyi kapat.
        s.shutdown(socket.SHUT_WR)
        s.settimeout(timeout)
        try:
            while s.recv(4096):
                pass
        except (socket.timeout, ConnectionResetError):
            pass
    return sent


def query_raw(host: str, payload: bytes, port: int = 9100, timeout: float = 5.0) -> bytes:
    """9100 portuna kisa bir PJL sorgusu gonderip cevabi okur."""
    out = b""
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall(payload)
        s.settimeout(timeout)
        try:
            while True:
                buf = s.recv(4096)
                if not buf:
                    break
                out += buf
                if b"\x0c" in buf:  # PJL cevaplari form-feed ile biter
                    break
        except socket.timeout:
            pass
    return out


def _lpr_ack(s: socket.socket, what: str) -> None:
    ack = s.recv(1)
    if ack != b"\x00":
        raise IOError(f"LPR sunucusu {what} adimini reddetti (cevap={ack!r})")


def send_lpr(host: str, data: bytes, queue: str = "raw", job_name: str = "hpsend",
             port: int = 515, timeout: float = 30.0) -> int:
    """RFC 1179 LPR ile gonderim (dosya tek parca bellekte olmalidir)."""
    user = (getpass.getuser() or "hpsend")[:31]
    host_name = (socket.gethostname() or "hpsend")[:31]
    job_no = os.getpid() % 1000
    df_name = f"dfA{job_no:03d}{host_name}"
    cf_name = f"cfA{job_no:03d}{host_name}"
    control = (f"H{host_name}\nP{user}\nJ{job_name}\nl{df_name}\nU{df_name}\nN{job_name}\n").encode()

    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall(b"\x02" + queue.encode() + b"\n")
        _lpr_ack(s, "kuyruk")
        s.sendall(f"\x02{len(control)} {cf_name}\n".encode())
        _lpr_ack(s, "kontrol dosyasi baslik")
        s.sendall(control + b"\x00")
        _lpr_ack(s, "kontrol dosyasi")
        s.sendall(f"\x03{len(data)} {df_name}\n".encode())
        _lpr_ack(s, "veri dosyasi baslik")
        for chunk in _iter_chunks(data):
            s.sendall(chunk)
        s.sendall(b"\x00")
        _lpr_ack(s, "veri dosyasi")
    return len(data)
