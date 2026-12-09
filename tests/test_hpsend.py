import os
import socket
import threading

import pytest

from hpsend.cli import main, parse_pages
from hpsend.jobs import (JobOptions, build_jobs, detect_kind, image_to_rtl, packbits,
                         pjl_wrap, unpackbits)
from hpsend.transport import send_lpr, send_raw


def _server(handler):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    box = {}

    def run():
        c, _ = srv.accept()
        with c:
            box["data"] = handler(c)
        srv.close()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return srv.getsockname()[1], box, t


def _recv_all(c):
    buf = b""
    while True:
        d = c.recv(65536)
        if not d:
            return buf
        buf += d


@pytest.fixture
def pdf(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    doc = fitz.open()
    for i in range(2):
        page = doc.new_page(width=595, height=842)  # A4
        page.insert_text((72, 72), f"Sayfa {i + 1}")
        page.draw_rect(fitz.Rect(100, 100, 400, 400), color=(1, 0, 0))
    p = tmp_path / "plan.pdf"
    doc.save(str(p))
    return str(p)


@pytest.mark.parametrize("row", [b"", b"a", b"abc", b"\xff" * 1000, b"ab" * 300,
                                 bytes(range(256)) * 3, b"\x00" * 129 + b"xyz" + b"\x01" * 2],
                         ids=range(7))
def test_packbits_roundtrip(row):
    assert unpackbits(packbits(row)) == row


def test_packbits_compresses_white():
    assert len(packbits(b"\xff" * 30000)) < 500


def test_detect_kind(tmp_path, pdf):
    assert detect_kind(pdf) == "pdf"
    p = tmp_path / "x.plt"
    p.write_bytes(b"IN;SP1;PU0,0;PD100,100;")
    assert detect_kind(str(p)) == "hpgl"


def test_pjl_wrap():
    d = pjl_wrap(b"DATA", "PDF", 'a"b.pdf')
    assert d.startswith(b"\x1b%-12345X@PJL")
    assert b"@PJL ENTER LANGUAGE=PDF\r\nDATA" in d
    assert d.endswith(b"\x1b%-12345X")
    assert b'"a_b.pdf"' in d


def test_pdf_direct_for_ps_model(pdf):
    jobs = build_jobs(pdf, JobOptions(printer_has_postscript=True, copies=2))
    assert len(jobs) == 2
    assert b"ENTER LANGUAGE=PDF\r\n%PDF" in jobs[0].data


@pytest.mark.parametrize("fmt,magic", [("jpeg", b"\xff\xd8\xff"), ("tiff", b"II*\x00")])
def test_pdf_raster(pdf, fmt, magic):
    jobs = build_jobs(pdf, JobOptions(raster_format=fmt, dpi=100))
    assert len(jobs) == 2  # iki sayfa
    assert jobs[0].data.startswith(magic)
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(jobs[0].data))
    assert abs(im.size[0] - 827) <= 1  # 210 mm @100dpi
    assert round(im.info["dpi"][0]) == 100


def test_pdf_pages_option(pdf):
    jobs = build_jobs(pdf, JobOptions(dpi=50, pages=[1]))
    assert len(jobs) == 1


def test_rtl_structure():
    from PIL import Image
    img = Image.new("RGB", (40, 10), "white")
    img.putpixel((5, 5), (255, 0, 0))
    d = image_to_rtl(img, 300)
    assert b"\x1b%0B" in d and b"\x1b%1A" in d
    assert b"\x1b*v6W\x00\x03\x00\x08\x08\x08" in d
    assert b"\x1b*r40S" in d and b"\x1b*r10T" in d
    assert d.count(b"\x1b*b") == 10 + 1  # 10 satir + 1 sikistirma komutu
    assert b"\x1b*rC" in d and b"PG;" in d


def test_send_raw_roundtrip():
    port, box, t = _server(_recv_all)
    payload = os.urandom(300_000)
    assert send_raw("127.0.0.1", payload, port=port, timeout=5) == len(payload)
    t.join(5)
    assert box["data"] == payload


def test_send_lpr_roundtrip():
    def lpd(c):
        f = c.makefile("rb")
        assert f.readline().startswith(b"\x02raw")
        c.sendall(b"\x00")
        n = int(f.readline()[1:].split()[0]); c.sendall(b"\x00")
        f.read(n + 1); c.sendall(b"\x00")
        n = int(f.readline()[1:].split()[0]); c.sendall(b"\x00")
        data = f.read(n); f.read(1); c.sendall(b"\x00")
        return data

    port, box, t = _server(lpd)
    send_lpr("127.0.0.1", b"hello-printer", port=port, timeout=5)
    t.join(5)
    assert box["data"] == b"hello-printer"


def test_cli_output_file(pdf, tmp_path):
    out = tmp_path / "job.prn"
    assert main(["send", "127.0.0.1", pdf, "--ps", "-o", str(out)]) == 0
    assert out.read_bytes().count(b"%PDF") == 1


def test_parse_pages():
    assert parse_pages("1,3-5") == [0, 2, 3, 4]
    assert parse_pages(None) is None
