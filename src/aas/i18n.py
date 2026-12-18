"""Tiny i18n layer. Built-in languages live in lang_data.py; extra ones can be dropped in as lang/<code>.json
(next to the exe or in the data folder) - missing keys fall back to English."""
from __future__ import annotations
import json, locale, os
from .common import app_dir, data_root
from .lang_data import DATA

LANGS: dict[str, dict] = {}
_cur = "en"


def load_all():
    LANGS.clear()
    LANGS.update({k: dict(v) for k, v in DATA.items()})
    for d in (app_dir() / "lang", data_root() / "lang"):
        if d.is_dir():
            for f in d.glob("*.json"):
                if f.name.startswith("_"):
                    continue
                try:
                    LANGS[f.stem] = json.loads(f.read_text("utf-8"))
                except Exception:
                    pass


def names() -> list[tuple[str, str]]:
    return sorted(((c, d.get("_name", c)) for c, d in LANGS.items()), key=lambda x: (x[0] != "en", x[1].lower()))


def set_lang(code: str):
    global _cur
    _cur = code if code in LANGS else "en"


def current() -> str:
    return _cur


def detect_system() -> str:
    code = ""
    try:
        if os.name == "nt":
            import ctypes
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            code = locale.windows_locale.get(lid, "")
        else:
            code = (locale.getlocale()[0] or os.environ.get("LANG", "")).split(".")[0]
    except Exception:
        pass
    code = code.replace("-", "_")
    for cand in (code, code.split("_")[0]):
        if cand in LANGS:
            return cand
    if code.lower().startswith("zh"):
        return "zh_TW" if any(x in code for x in ("TW", "HK", "Hant")) and "zh_TW" in LANGS else "zh_CN"
    if code.lower() in ("pt_pt",) and "pt" in LANGS:
        return "pt"
    return "en"


def t(key: str, **kw) -> str:
    s = LANGS.get(_cur, {}).get(key) or LANGS.get("en", {}).get(key) or key
    try:
        return s.format(**kw) if kw else s
    except Exception:
        return s
