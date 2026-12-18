"""Generates the original artwork shipped in assets/ (backgrounds per game + icon). Run:  python make_art.py
All art is procedurally drawn here - no third-party / studio artwork is included. Drop your own bg_origins.jpg,
bg_city.jpg, bg_knight.jpg or icon.png into the 'assets' folder next to the program to override any of it."""
import math, random
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter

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


def glow(w, h, cx, cy, r, color, strength=1.0):
    """Additive radial glow layer (RGB, black background)."""
    g = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(g)
    for i in range(40, 0, -1):
        rr = r * i / 40
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=int(255 * strength * (1 - i / 40) ** 2))
    g = g.filter(ImageFilter.GaussianBlur(r / 8))
    return Image.merge("RGB", [g.point(lambda v, c=c: v * c // 255) for c in color])


def building(d, x, w, top, base, col, rnd, gothic=True):
    d.rectangle([x, top, x + w, base], fill=col)
    if not gothic:
        return
    r = rnd.random()
    if r < 0.28:       # spire
        d.polygon([(x + w * .2, top), (x + w * .5, top - w * rnd.uniform(1.2, 2.6)), (x + w * .8, top)], fill=col)
    elif r < 0.45:     # stepped crown
        d.rectangle([x + w * .15, top - w * .35, x + w * .85, top], fill=col)
        d.rectangle([x + w * .3, top - w * .65, x + w * .7, top - w * .3], fill=col)
    elif r < 0.6:      # antenna
        d.rectangle([x + w * .48, top - w * 1.4, x + w * .52, top], fill=col)
    elif r < 0.7:      # gargoyle block / tower cap
        d.polygon([(x - 3, top), (x + w * .5, top - w * .5), (x + w + 3, top)], fill=col)


def skyline(size, base, hmin, hmax, col, seed, window=None, wprob=.0, gothic=True, wmin=40, wmax=120):
    rnd = random.Random(seed)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x = -30
    while x < size[0] + 30:
        w = rnd.randint(wmin, wmax)
        top = base - rnd.randint(hmin, hmax)
        building(d, x, w, top, size[1], col + (255,), rnd, gothic)
        if window and wprob:
            for wy in range(top + 14, base, 18):
                for wx in range(int(x) + 8, int(x + w) - 8, 13):
                    if rnd.random() < wprob:
                        c = window if rnd.random() > .15 else tuple(min(255, v + 40) for v in window)
                        d.rectangle([wx, wy, wx + 4, wy + 7], fill=c + (rnd.randint(150, 255),))
        x += w + rnd.randint(-8, 6)
    return layer


def fog(size, y0, y1, color, a0, a1):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for y in range(y0, y1):
        t = (y - y0) / max(1, y1 - y0)
        d.line([(0, y), (size[0], y)], fill=color + (int(a0 + (a1 - a0) * t),))
    return layer


def finish(img, vign=.55, grain=9, seed=1):
    img = img.convert("RGB")
    # vignette
    v = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(v)
    d.ellipse([-img.width * .25, -img.height * .35, img.width * 1.25, img.height * 1.35], fill=255)
    v = v.filter(ImageFilter.GaussianBlur(120))
    dark = Image.new("RGB", img.size, (0, 0, 0))
    img = Image.composite(img, Image.blend(img, dark, vign), v)
    noise = Image.effect_noise(img.size, grain * 3).convert("RGB")
    img = ImageChops.add(img, ImageChops.subtract(noise, Image.new("RGB", img.size, (118, 118, 118))))
    return img


def snow(img, n, seed, bokeh=40):
    rnd = random.Random(seed)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x, y, r = rnd.randint(0, img.width), rnd.randint(0, img.height), rnd.choice([1, 1, 1, 2, 2, 3])
        d.ellipse([x - r, y - r, x + r, y + r], fill=(235, 242, 255, rnd.randint(90, 230)))
    big = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    for _ in range(bokeh):
        x, y, r = rnd.randint(0, img.width), rnd.randint(0, img.height), rnd.randint(6, 16)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(230, 240, 255, rnd.randint(25, 60)))
    big = big.filter(ImageFilter.GaussianBlur(4))
    return Image.alpha_composite(Image.alpha_composite(img.convert("RGBA"), big), layer)


def rain(img, n, seed, col=(190, 200, 230), slant=.28):
    rnd = random.Random(seed)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x, y, l = rnd.randint(-100, img.width), rnd.randint(0, img.height), rnd.randint(14, 46)
        d.line([(x, y), (x + l * slant, y + l)], fill=col + (rnd.randint(25, 85),), width=1)
    return Image.alpha_composite(img.convert("RGBA"), layer.filter(ImageFilter.GaussianBlur(.5)))


def beam(img, x0, x1, top_x, color, alpha):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.polygon([(x0, img.height), (x1, img.height), (top_x + 40, 0), (top_x - 40, 0)], fill=color + (alpha,))
    return Image.alpha_composite(img.convert("RGBA"), layer.filter(ImageFilter.GaussianBlur(22)))


def compose(layers, base):
    img = base.convert("RGBA")
    for l in layers:
        img = Image.alpha_composite(img, l)
    return img


# ------------------------------------------------------------------ the three scenes
def origins():
    """Christmas-Eve Gotham: cold snow-lit blues, warm windows, big pale moon."""
    sky = gradient(W, H, [(0, (6, 12, 30)), (.55, (30, 52, 92)), (.8, (110, 140, 185)), (1, (200, 215, 235))])
    sky = Image.blend(sky, ImageChops.add(sky, glow(W, H, 1180, 210, 260, (190, 210, 255), .55)), 1)
    d = ImageDraw.Draw(sky)
    d.ellipse([1130, 160, 1230, 260], fill=(226, 234, 250))
    sky = sky.filter(ImageFilter.GaussianBlur(1.2))
    L = []
    for base, hmin, hmax, col, seed, win, wp, wmin, wmax in (
            (640, 90, 300, (58, 78, 118), 1, None, 0, 50, 130), (700, 120, 380, (34, 48, 82), 2, (255, 214, 140), .10, 50, 120),
            (770, 150, 470, (18, 26, 48), 3, (255, 205, 120), .22, 60, 150), (880, 160, 520, (8, 12, 24), 4, (255, 196, 110), .30, 70, 170)):
        L.append(skyline((W, H), base, hmin, hmax, col, seed, win, wp, True, wmin, wmax))
        L.append(fog((W, H), base - 160, base + 40, (150, 175, 215), 0, 70 if base < 800 else 25))
    img = compose(L, sky)
    img = snow(img, 650, 11)
    return finish(img, .5, 7)


def city():
    """Arkham City: sickly teal haze, amber lamp glow, searchlights over a ruined walled district."""
    sky = gradient(W, H, [(0, (4, 10, 12)), (.5, (14, 38, 40)), (.8, (36, 82, 78)), (1, (120, 110, 60))])
    sky = ImageChops.add(sky, glow(W, H, 520, 700, 520, (170, 120, 40), .5))
    L = []
    for base, hmin, hmax, col, seed, win, wp, wmin, wmax in (
            (650, 80, 260, (22, 52, 54), 5, None, 0, 60, 150), (720, 120, 340, (14, 34, 36), 6, (255, 190, 90), .08, 60, 140),
            (790, 140, 440, (8, 18, 20), 7, (255, 176, 70), .18, 70, 170), (890, 120, 470, (3, 7, 8), 8, (255, 160, 60), .26, 80, 200)):
        L.append(skyline((W, H), base, hmin, hmax, col, seed, win, wp, True, wmin, wmax))
        L.append(fog((W, H), base - 150, base + 40, (70, 140, 130), 0, 60 if base < 800 else 22))
    img = compose(L, sky)
    for x0, x1, tx in ((220, 330, 760), (1050, 1160, 600), (1380, 1470, 1180)):
        img = beam(img, x0, x1, tx, (230, 255, 230), 38)
    # perimeter wall with floodlights
    d = ImageDraw.Draw(img)
    d.rectangle([0, 842, W, H], fill=(5, 10, 10, 255))
    for x in range(40, W, 210):
        d.rectangle([x, 800, x + 10, 842], fill=(4, 8, 8, 255))
        d.ellipse([x - 5, 790, x + 15, 806], fill=(255, 214, 120, 255))
    img = img.filter(ImageFilter.GaussianBlur(.6))
    img = rain(img, 220, 21, (170, 210, 200))
    return finish(img, .55, 8)


def knight():
    """Arkham Knight: black rain-soaked Gotham, burning orange horizon, red edge light."""
    sky = gradient(W, H, [(0, (5, 4, 8)), (.4, (44, 14, 20)), (.72, (150, 44, 22)), (1, (255, 140, 50))])
    sky = ImageChops.add(sky, glow(W, H, 800, 690, 820, (255, 120, 35), .95))
    # smoke
    smoke = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(smoke); rnd = random.Random(31)
    for _ in range(26):
        x, y = rnd.randint(0, W), rnd.randint(80, 520)
        d.ellipse([x - 260, y - 50, x + 260, y + 50], fill=(8, 6, 8, rnd.randint(70, 130)))
    sky = Image.alpha_composite(sky.convert("RGBA"), smoke.filter(ImageFilter.GaussianBlur(40)))
    L = []
    for base, hmin, hmax, col, seed, win, wp, wmin, wmax in (
            (660, 100, 320, (54, 18, 16), 9, None, 0, 50, 130), (730, 130, 390, (30, 10, 10), 10, (255, 120, 50), .05, 60, 140),
            (800, 150, 470, (14, 6, 7), 11, (255, 100, 40), .12, 70, 170), (890, 140, 520, (3, 2, 3), 12, (255, 90, 35), .18, 80, 200)):
        L.append(skyline((W, H), base, hmin, hmax, col, seed, win, wp, True, wmin, wmax))
        L.append(fog((W, H), base - 170, base + 40, (230, 80, 30), 0, 95 if base < 800 else 30))
    img = compose(L, sky)
    img = rain(img, 1100, 41, (210, 190, 200), .22)
    return finish(img, .42, 7)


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
    for name, fn in (("origins", origins), ("city", city), ("knight", knight)):
        fn().convert("RGB").save(OUT / f"bg_{name}.jpg", quality=86, optimize=True)
        print("wrote", name)
    ic = icon(512)
    ic.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    ic.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    emblem(128).save(OUT / "emblem.png")
    print("done", sorted(p.name for p in OUT.iterdir()))
