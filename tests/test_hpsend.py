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


# ---------------------------------------------------------------- layout / render
from hpsend.layout import Page, Settings, layout, load_pages, paper_usage_mm, place_page  # noqa: E402
from hpsend.render import build_print_jobs  # noqa: E402


def _pg(w, h, kind="pdf"):
    return Page("x.pdf", 0, w, h, kind)


def test_place_original_fits():
    it = place_page(_pg(594, 841), Settings())
    assert not it.rotated and not it.clipped and it.scale == 1


def test_auto_rotate_when_too_wide():
    it = place_page(_pg(1189, 841), Settings())  # A0 yatay, 914 rulo
    assert it.rotated and not it.clipped and round(it.w_mm) == 841


def test_auto_rotate_landscape_saves_paper():
    it = place_page(_pg(420, 297), Settings())  # A3 yatay -> dik koyunca rulo az harcanir
    assert it.rotated and it.h_mm == 420


def test_fit_width():
    s = Settings(scale_mode="fit_width", rotation="0")
    it = place_page(_pg(210, 297), s)
    assert abs(it.w_mm - s.printable_mm) < 0.01


def test_clipped_flag():
    it = place_page(_pg(1500, 1500), Settings())
    assert it.clipped


def test_nesting_rows_and_copies():
    s = Settings(nesting=True, copies=3, gap_mm=5, rotation="0")
    sheets = layout([_pg(297, 420)], s)  # A3 dik, 904 mm alana 3 tane yan yana sigar
    assert len(sheets) == 1 and len(sheets[0].items) == 3
    assert {it.y_mm for it in sheets[0].items} == {0}
    assert sheets[0].length_mm == 420
    assert paper_usage_mm(sheets, s) == 420


def test_no_nesting_usage_counts_copies():
    s = Settings(copies=2, rotation="0")
    sheets = layout([_pg(297, 420), _pg(297, 420)], s)
    assert len(sheets) == 2 and paper_usage_mm(sheets, s) == 2 * 420 * 2


def test_load_pages_pdf(pdf):
    pages = load_pages(pdf)
    assert len(pages) == 2 and abs(pages[0].w_mm - 210) < 1


def test_build_print_jobs_nest_gray(pdf):
    from PIL import Image
    import io
    s = Settings(nesting=True, color="gray", dpi=50, cut_lines=True, rotation="0", send_pjl=False)
    jobs = build_print_jobs(load_pages(pdf), s)
    assert len(jobs) == 1
    im = Image.open(io.BytesIO(jobs[0].data))
    assert im.mode == "L"
    assert abs(im.width - round((210 * 2 + 5) / 25.4 * 50)) <= 2


def test_build_print_jobs_ps_direct(pdf):
    jobs = build_print_jobs(load_pages(pdf), Settings(postscript_model=True, copies=2))
    assert len(jobs) == 2 and b"ENTER LANGUAGE=PDF" in jobs[0].data


def test_build_print_jobs_ps_but_scaled_rasterizes(pdf):
    jobs = build_print_jobs(load_pages(pdf), Settings(postscript_model=True, scale_mode="fit_width", dpi=30))
    assert len(jobs) == 2 and b"\r\n\xff\xd8\xff" in jobs[0].data


def test_hpgl_passthrough(tmp_path):
    p = tmp_path / "a.plt"
    p.write_bytes(b"IN;SP1;PD100,100;")
    jobs = build_print_jobs(load_pages(str(p)), Settings())
    assert len(jobs) == 1 and b"ENTER LANGUAGE=HPGL2\r\nIN;SP1" in jobs[0].data


def test_cli_nest_output(pdf, tmp_path):
    out = tmp_path / "n.jpg"
    assert main(["send", "127.0.0.1", pdf, "--nest", "--dpi", "40", "--no-pjl", "-o", str(out)]) == 0
    assert out.read_bytes()[:2] == b"\xff\xd8"


def test_nesting_stacks_small_pages_beside_big_one():
    s = Settings(nesting=True, rotation="0")
    sheets = layout([_pg(594, 841), _pg(297, 420), _pg(297, 420)], s)
    sh = sheets[0]
    assert sh.length_mm == 845  # iki A3 (+5 mm bosluk), A1'in yaninda ust uste durur
    xs = sorted({round(it.x_mm) for it in sh.items})
    assert xs == [0, 599]
    # cakisma yok
    its = sh.items
    for i in range(len(its)):
        for j in range(i + 1, len(its)):
            a, b = its[i], its[j]
            assert a.x_mm + a.w_mm <= b.x_mm or b.x_mm + b.w_mm <= a.x_mm or \
                a.y_mm + a.h_mm <= b.y_mm or b.y_mm + b.h_mm <= a.y_mm


def test_pjl_roll_color_cutter(pdf):
    s = Settings(roll_source="roll2", color="gray", cutter="off", dpi=30)
    assert s.pjl_settings() == ["MEDIASOURCE=ROLL2", "RENDERMODE=GRAYSCALE", "CUTTER=OFF"]
    d = build_print_jobs(load_pages(pdf), s)[0].data
    assert d.startswith(b"\x1b%-12345X@PJL")
    assert b"@PJL SET MEDIASOURCE=ROLL2\r\n@PJL SET RENDERMODE=GRAYSCALE\r\n@PJL SET CUTTER=OFF\r\n\xff\xd8" in d
    assert b"ENTER LANGUAGE" not in d  # JPEG: dil otomatik algilanir


def test_pjl_auto_roll_omits_mediasource():
    assert Settings().pjl_settings() == ["RENDERMODE=COLOR"]


def test_ps_model_gray_stays_direct_with_pjl(pdf):
    d = build_print_jobs(load_pages(pdf), Settings(postscript_model=True, color="gray", roll_source="roll1"))[0].data
    assert b"MEDIASOURCE=ROLL1" in d and b"RENDERMODE=GRAYSCALE" in d and b"ENTER LANGUAGE=PDF\r\n%PDF" in d


def test_cli_roll_source(pdf, tmp_path):
    out = tmp_path / "r.prn"
    assert main(["send", "x", pdf, "--ps", "--roll-source", "roll1", "-o", str(out)]) == 0
    assert b"@PJL SET MEDIASOURCE=ROLL1" in out.read_bytes()


def test_page_size_a3_from_a4():
    it = place_page(_pg(210, 297), Settings(page_size="A3", rotation="0"))
    assert (it.w_mm, it.h_mm) == (297, 420)
    assert abs(it.scale - 420 / 297) < 1e-6
    cw, ch = it.content_mm
    assert abs(cw - 297) < 0.1 and abs(ch - 420) < 0.01


def test_page_size_keeps_landscape_and_aspect():
    it = place_page(_pg(400, 100), Settings(page_size="A4", rotation="0"))
    assert (it.w_mm, it.h_mm) == (297, 210)     # yatay A4
    cw, ch = it.content_mm
    assert abs(cw - 297) < 0.01 and abs(ch - 297 / 4) < 0.01  # oran korunur, ortalanir


def test_page_size_a0_auto_rotate_on_36in():
    it = place_page(_pg(1189, 841), Settings(page_size="A0"))
    assert it.rotated and (round(it.w_mm), round(it.h_mm)) == (841, 1189) and not it.clipped


def test_page_size_render_pads_to_box(pdf):
    from PIL import Image
    import io
    jobs = build_print_jobs(load_pages(pdf), Settings(page_size="A5", dpi=50, rotation="0", send_pjl=False))
    im = Image.open(io.BytesIO(jobs[0].data))
    assert abs(im.width - round(148 / 25.4 * 50)) <= 1 and abs(im.height - round(210 / 25.4 * 50)) <= 1


def test_page_size_disables_ps_direct(pdf):
    jobs = build_print_jobs(load_pages(pdf), Settings(postscript_model=True, page_size="A3", dpi=20))
    assert b"ENTER LANGUAGE=PDF" not in jobs[0].data


def test_cli_page_size(pdf, tmp_path):
    out = tmp_path / "a5.jpg"
    assert main(["send", "x", pdf, "--page-size", "a5", "--dpi", "50", "--pages", "1", "--no-pjl",
                 "-o", str(out)]) == 0
    from PIL import Image
    assert abs(Image.open(out).width - round(148 / 25.4 * 50)) <= 1


def test_iter_driver_pages(pdf):
    from hpsend.render import iter_driver_pages
    out = list(iter_driver_pages(load_pages(pdf), Settings(dpi=600, copies=2, rotation="0"), max_dpi=50))
    assert len(out) == 4  # 2 sayfa x 2 kopya
    img, w, h = out[0]
    assert abs(w - 210) < 1 and abs(h - 297) < 1 and abs(img.width - 413) <= 2


def test_winprint_availability():
    import sys
    from hpsend import winprint
    if sys.platform == "win32":
        assert winprint.available() is True
        assert isinstance(winprint.list_printers(), list)  # gercek Windows API cagrisi
    else:
        assert winprint.available() is False and winprint.list_printers() == []


def test_winprint_with_fake_win32(monkeypatch):
    """pywin32 olmadan surucu akisini sahte modullerle dogrula."""
    import sys
    import types
    from PIL import Image
    calls = []

    class DM:
        Fields = 0; PaperSize = 9; PaperWidth = 0; PaperLength = 0; Orientation = 2  # noqa: E702

    class DC:
        def StartDoc(self, n): calls.append(("doc", n))
        def StartPage(self): calls.append("page")
        def EndPage(self): pass
        def EndDoc(self): calls.append("end")
        def AbortDoc(self): pass
        def DeleteDC(self): pass
        def GetHandleOutput(self): return 1
        def GetDeviceCaps(self, i): return {88: 100, 90: 100, 8: 100000, 10: 100000}[i]

    win32gui = types.SimpleNamespace(CreateDC=lambda a, b, dm: calls.append(("dc", b, dm.PaperWidth)) or 1,
                                     ResetDC=lambda h, dm: calls.append(("reset", dm.PaperLength)))
    win32ui = types.SimpleNamespace(CreateDCFromHandle=lambda h: DC())
    monkeypatch.setitem(sys.modules, "win32gui", win32gui)
    monkeypatch.setitem(sys.modules, "win32ui", win32ui)
    import PIL.ImageWin as IW

    class FakeDib:
        def __init__(self, im): self.im = im
        def draw(self, h, box): calls.append(("draw", box))
    monkeypatch.setattr(IW, "Dib", FakeDib)
    from hpsend import winprint
    dm = DM()
    n = winprint.print_images("T1600", [(Image.new("RGB", (10, 10)), 254.0, 508.0)], devmode=dm)
    assert n == 1
    assert ("dc", "T1600", 2540) in calls and ("reset", 5080) in calls
    assert ("draw", (0, 0, 1000, 2000)) in calls and calls[-1] == "end"
    assert dm.PaperSize == winprint.DMPAPER_USER
