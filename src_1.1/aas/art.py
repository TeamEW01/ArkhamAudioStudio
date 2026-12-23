"""Artwork loading. Looks for background.(jpg|png), cover_<game>.(jpg|png), icon.png, emblem.png in: <data>/assets, <program>/assets, bundled assets.
Drop your own pictures there to replace the bundled artwork. Needs Pillow; without it the
program simply runs without pictures."""
from __future__ import annotations
import sys
from pathlib import Path

from .common import app_dir, data_root

try:
    from PIL import Image, ImageTk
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


def _open(stem):
    p = find_asset(stem)
    try:
        return Image.open(p).convert("RGB") if p else None
    except Exception:
        return None


def background(w: int, h: int, dim=0.2):
    """The window background, darkened by `dim` so text stays readable."""
    key = ("background", w, h, dim)
    if key not in _cache and Image:
        im = _open("background")
        if im is not None:
            for k in [k for k in _cache if k[0] == "background" and k[1:3] != (w, h)]:
                del _cache[k]                       # window was resized: drop old sizes
            im = _cover(im, w, h, .85)
            _cache[key] = _photo(Image.blend(im, Image.new("RGB", im.size, (8, 11, 15)), dim))
    return _cache.get(key)


def cover(game: str, size: int):
    key = ("cover", game, size)
    if key not in _cache and Image:
        im = _open(f"cover_{game}")
        if im is not None:
            _cache[key] = _photo(_cover(im, size, size, .5))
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
