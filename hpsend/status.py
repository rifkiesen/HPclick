"""Yazici durumunu sorgulama (PJL + gomulu web sunucusu).

Amac: Engellemenin yazicida mi yoksa HP Click'te mi oldugunu gormek.
Yazicinin kendisinin bildirdigi durum/uyarilar burada gorunur.
"""

from __future__ import annotations

import re
import ssl
import urllib.request
from typing import Dict

from .transport import query_raw

UEL = b"\x1b%-12345X"

# HP LEDM uc noktalari. Her modelde hepsi olmayabilir; bulunanlar gosterilir.
EWS_PATHS = [
    "/DevMgmt/ProductStatusDyn.xml",
    "/DevMgmt/ConsumableConfigDyn.xml",
    "/DevMgmt/ProductConfigDyn.xml",
]


def pjl_info(host: str, port: int = 9100) -> Dict[str, str]:
    """PJL INFO ID / STATUS sorgusu. Hicbir sey yazdirmaz."""
    result: Dict[str, str] = {}
    for cat in ("ID", "STATUS"):
        payload = UEL + b"@PJL\r\n" + f"@PJL INFO {cat}\r\n".encode() + UEL
        try:
            ans = query_raw(host, payload, port=port)
            result[cat] = ans.replace(b"\x0c", b"").decode("latin-1", "replace").strip()
        except OSError as e:
            result[cat] = f"<hata: {e}>"
    return result


def _ews_get(host: str, path: str, timeout: float = 5.0) -> str:
    # Yazicinin kendi (yerel agdaki) self-signed sertifikasi icin dogrulama kapali.
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    last = None
    for scheme in ("https", "http"):
        try:
            with urllib.request.urlopen(f"{scheme}://{host}{path}", timeout=timeout,
                                        context=ctx if scheme == "https" else None) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last = e
    raise OSError(str(last))


def ews_status(host: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for p in EWS_PATHS:
        try:
            out[p] = _ews_get(host, p)
        except OSError as e:
            out[p] = f"<alinamadi: {e}>"
    return out


def summarize_xml(xml: str, limit: int = 40) -> str:
    """XML'den ilgili alanlari kisaca cikarir (kartus/durum bilgileri)."""
    keys = ("StatusCategory", "ConsumableLabelCode", "ConsumableState", "ConsumableLifeState",
            "Brand", "IsGenuine", "ConsumablePercentageLevelRemaining", "MarkerColor",
            "ConsumableStation", "AlertDetails", "ProductNumber", "MakeAndModel")
    lines = []
    for m in re.finditer(r"<(?:\w+:)?(\w+)>([^<]{1,80})</(?:\w+:)?\1>", xml):
        if m.group(1) in keys:
            lines.append(f"  {m.group(1)} = {m.group(2).strip()}")
        if len(lines) >= limit:
            break
    return "\n".join(lines) if lines else "  (ozet cikarilamadi, ham XML'e bakin)"


def full_report(host: str, port: int = 9100) -> str:
    rep = [f"== Yazici: {host} =="]
    pj = pjl_info(host, port)
    rep.append("-- PJL INFO ID --\n" + pj.get("ID", ""))
    rep.append("-- PJL INFO STATUS --\n" + pj.get("STATUS", ""))
    for path, body in ews_status(host).items():
        rep.append(f"-- EWS {path} --")
        rep.append(body if body.startswith("<alinamadi") else summarize_xml(body))
    return "\n".join(rep)
