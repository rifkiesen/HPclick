"""PlotSend uygulama simgesini (plotsend.ico) uretir."""
import sys

from PIL import Image, ImageDraw


def make(size: int) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = size / 64
    d.ellipse([2 * s, 2 * s, 62 * s, 62 * s], fill=(21, 101, 192, 255))
    d.rectangle([20 * s, 14 * s, 44 * s, 50 * s], fill=(255, 255, 255, 255))
    for y in (22, 29, 36):
        d.line([24 * s, y * s, 40 * s, y * s], fill=(21, 101, 192, 255), width=max(1, int(2 * s)))
    return im


out = sys.argv[1] if len(sys.argv) > 1 else "plotsend.ico"
make(256).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
