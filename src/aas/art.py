"""Artwork loading. Looks for bg_<game>.(jpg|png), icon.png, emblem.png in: <data>/assets, <program>/assets, bundled assets.
Drop your own pictures there to replace the built-in (original, procedurally drawn) artwork. Needs Pillow; without it the
program simply runs without pictures."""
from __future__ import annotations
import sys
from pathlib import Path

from .common import app_dir, data_root

try:
    from PIL import Image, ImageDraw, ImageTk
except Exception:                                   # pragma: no cover
    Image = None

_cache: dict = {}


def _photo(img):
    """Never let a picture problem stop the program."""
    try:
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


def asset_dirs() -> list[Path]:
    dirs = [data_root() / "assets", app_dir() / "assets"]
    mp = getattr(sys, "_MEIPASS", None)
    dirs.append(Path(mp) / "assets" if mp else Path(__file__).resolve().parent.parent / "assets")
    return dirs


def find_asset(stem: str) -> Path | None:
    for d in asset_dirs():
        for ext in (".jpg", ".jpeg", ".png"):
            p = d / (stem + ext)
            if p.is_file():
                return p
    return None


def available() -> bool:
    return Image is not None


def _cover(img, w, h, focus_y=0.6):
    r = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * r + 1), int(img.height * r + 1)), Image.LANCZOS)
    left = (img.width - w) // 2
    top = int((img.height - h) * focus_y)
    return img.crop((left, top, left + w, top + h))


def _shade(img, left_alpha=215, right_alpha=40, bottom=0):
    """Dark gradient so text on top stays readable."""
    w, h = img.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for x in range(w):
        a = int(left_alpha + (right_alpha - left_alpha) * x / w)
        d.line([(x, 0), (x, h)], fill=(8, 9, 12, a))
    if bottom:
        for y in range(h):
            a = int(bottom * (y / h) ** 2)
            d.line([(0, y), (w, y)], fill=(8, 9, 12, a))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def _bg(game):
    p = find_asset(f"bg_{game}")
    return Image.open(p).convert("RGB") if p else None


def banner(game: str | None, w=2000, h=92):
    key = ("banner", game, w, h)
    if key not in _cache and Image:
        bg = _bg(game) if game else None
        if bg is None:
            bg = Image.new("RGB", (w, h), (22, 24, 29))
        _cache[key] = _photo(_shade(_cover(bg, w, h, .62)))
    return _cache.get(key)


def card(game: str, w=250, h=128):
    key = ("card", game, w, h)
    if key not in _cache and Image:
        bg = _bg(game)
        if bg is not None:
            _cache[key] = _photo(_shade(_cover(bg, w, h, .6), 70, 20, 235))
    return _cache.get(key)


def emblem(size=40):
    key = ("emblem", size)
    if key not in _cache and Image:
        p = find_asset("emblem")
        if p:
            im = Image.open(p).convert("RGBA").resize((size, size), Image.LANCZOS)
            _cache[key] = _photo(im)
    return _cache.get(key)


def icon_path() -> Path | None:
    return find_asset("icon")
