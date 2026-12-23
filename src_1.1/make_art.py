"""Draws the app icon and emblem in assets/. Run:  python make_art.py"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "assets"
OUT.mkdir(exist_ok=True)
W, H = 1600, 900


def lerp(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def gradient(w, h, stops):
    img = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        for k in range(len(stops) - 1):
            if stops[k][0] <= t <= stops[k + 1][0]:
                u = (t - stops[k][0]) / max(1e-6, stops[k + 1][0] - stops[k][0])
                px.line([(0, y), (w, y)], fill=lerp(stops[k][1], stops[k + 1][1], u)); break
    return img


# ------------------------------------------------------------------ icon
def emblem(size, bars=21):
    """Original mark: a wing built from audio-level bars, with two pointed ears."""
    S = size * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, mid = S / 2, bars // 2
    span = S * .88
    bw = span / bars * .62
    pitch = span / bars
    for i in range(bars):
        k = abs(i - mid)
        base = 1 - .042 * k ** 1.32
        h = S * .52 * base * (0.78 if k % 2 else 1.0) + (S * .06 if k == 0 else 0)
        x = cx - span / 2 + pitch * (i + .5)
        yc = S * .56
        top, bot = yc - h * .56, yc + h * .44
        t = k / mid
        col = lerp((255, 224, 90), (245, 170, 0), t)
        d.rounded_rectangle([x - bw / 2, top, x + bw / 2, bot], radius=bw / 2, fill=col + (255,))
    h0 = S * .52 + S * .06
    top_c = S * .56 - h0 * .56            # top of the tallest (centre) bar
    for sgn in (-1, 1):                    # pointed ears rising from the centre of the wing
        d.polygon([(cx + sgn * bw * .6, top_c + S * .03), (cx + sgn * S * .105, top_c + S * .035),
                   (cx + sgn * S * .062, top_c - S * .125)], fill=(255, 224, 90, 255))
    return img.resize((size, size), Image.LANCZOS)


def icon(size=512):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bg = gradient(size, size, [(0, (34, 37, 46)), (1, (10, 11, 14))]).convert("RGBA")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([6, 6, size - 6, size - 6], radius=size // 5, fill=255)
    img.paste(bg, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([6, 6, size - 6, size - 6], radius=size // 5, outline=(245, 197, 24, 255), width=max(3, size // 48))
    em = emblem(int(size * .84))
    img.alpha_composite(em, ((size - em.width) // 2, (size - em.height) // 2 + size // 40))
    return img


if __name__ == "__main__":
    ic = icon(512)
    ic.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    ic.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    emblem(128).save(OUT / "emblem.png")
    print("done", sorted(p.name for p in OUT.iterdir()))
