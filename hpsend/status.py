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
    # Yazici yerel agdadir: sistem proxy ayarlarini kullanma.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                         urllib.request.HTTPSHandler(context=ctx))
    last = None
    for scheme in ("https", "http"):
        try:
            with opener.open(f"{scheme}://{host}{path}", timeout=timeout) as r:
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


# --------------------------------------------------------------------------- yapisal bilgiler

def ink_levels(host: str) -> list:
    """[(renk/etiket, yuzde veya None, durum)] - yazici EWS'i destekliyorsa."""
    try:
        xml = _ews_get(host, "/DevMgmt/ConsumableConfigDyn.xml", timeout=4)
    except OSError:
        return []
    out = []
    for block in re.findall(r"<(?:\w+:)?ConsumableInfo>(.*?)</(?:\w+:)?ConsumableInfo>", xml, re.S):
        def g(tag):
            m = re.search(rf"<(?:\w+:)?{tag}>([^<]*)<", block)
            return m.group(1).strip() if m else None
        label = g("ConsumableLabelCode") or g("MarkerColor") or g("ConsumableTypeEnum") or "?"
        pct = g("ConsumablePercentageLevelRemaining")
        state = g("ConsumableState") or g("ConsumableLifeState") or ""
        out.append((label, int(pct) if pct and pct.isdigit() else None, state))
    return out


def printer_name(host: str, port: int = 9100) -> str:
    try:
        ans = query_raw(host, UEL + b"@PJL INFO ID\r\n" + UEL, port=port, timeout=2)
        lines = [ln.strip().strip('"') for ln in ans.decode("latin-1", "replace").splitlines()]
        lines = [ln for ln in lines if ln and not ln.startswith("@PJL")]
        return lines[0].replace("\x0c", "") if lines else ""
    except OSError:
        return ""


def local_subnets() -> list:
    """Bu bilgisayarin /24 ag(lar)i, or. ['192.168.1']."""
    import socket
    nets = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        nets.add(s.getsockname()[0].rsplit(".", 1)[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127."):
                nets.add(ip.rsplit(".", 1)[0])
    except OSError:
        pass
    return sorted(nets)


def discover(port: int = 9100, timeout: float = 0.4, progress=None) -> list:
    """Yerel /24 aglarda 9100 portu acik cihazlari bulur: [(ip, ad)]."""
    import socket
    from concurrent.futures import ThreadPoolExecutor

    def probe(ip):
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                return ip
        except OSError:
            return None

    ips = [f"{net}.{i}" for net in local_subnets() for i in range(1, 255)]
    found = []
    with ThreadPoolExecutor(max_workers=128) as ex:
        for ip in ex.map(probe, ips):
            if ip:
                found.append(ip)
    return [(ip, printer_name(ip, port) or "Yazici") for ip in found]
