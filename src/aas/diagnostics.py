"""One-file diagnostics report: everything needed to find out why something failed on a user's PC."""
from __future__ import annotations
import os, platform, sys, time
from pathlib import Path

from . import APP_NAME, __version__, tools
from .common import data_root, log_dir


def _redact(s: str) -> str:
    home = str(Path.home())
    return s.replace(home, "~") if home else s


def build_report(proj, cfg: dict, log_lines: list[str]) -> str:
    L = []
    add = L.append
    add(f"{APP_NAME} {__version__} diagnostics  -  {time.strftime('%Y-%m-%d %H:%M:%S')}")
    add(f"OS: {platform.platform()}  |  Python {sys.version.split()[0]}  |  frozen={getattr(sys, 'frozen', False)}")
    add(f"Data folder: {data_root()}")
    add("\n[Tools]")
    for label, finder, key in (("vgmstream", tools.find_vgmstream, "vgm"), ("ffmpeg", tools.find_ffmpeg, "ffmpeg"),
                               ("WwiseConsole", tools.find_wwise, "wwise")):
        try:
            p = finder(cfg.get(key, ""))
        except Exception as ex:
            p = f"error: {ex}"
        add(f"{label}: {p or 'NOT FOUND'}")
    try:
        import miniaudio
        add(f"miniaudio: {miniaudio.__version__}")
    except Exception as ex:
        add(f"miniaudio: unavailable ({ex})")
    add(f"settings: mode={cfg.get('mode', 'auto')} trim={cfg.get('trim', False)} loudness={cfg.get('loudness', True)} lang={cfg.get('lang')}")
    add("\n[Project]")
    if proj:
        add(f"game={proj.game} format={proj.fmt} sounds indexed={len(proj.wems)} ready={len(list(proj.ready_dir.glob('*.wem')))}")
        add(f"game_dir={proj.settings.get('game_dir')}  hashlist={proj.settings.get('hashlist')}")
        for w in proj.wads:
            ex = os.path.exists(w["path"])
            add(f"  WAD {w['path']}  exists={ex} size={w.get('size')} fmt={w.get('fmt')} fp={w.get('fp')} backup={proj.backup_path(w['path']).exists()}")
    else:
        add("no game selected")
    add("\n[Last external commands]")
    for t, cmd, rc, out in list(tools.HISTORY)[-25:]:
        add(f"{t} rc={rc}  {' '.join(cmd)[:400]}")
        if out.strip():
            add("    " + out.strip()[-700:].replace("\n", "\n    "))
    add("\n[Recent log]")
    L.extend(log_lines[-300:])
    crash = log_dir() / "crash.log"
    if crash.exists():
        add("\n[crash.log tail]")
        add(crash.read_text("utf-8", "replace")[-3000:])
    return _redact("\n".join(L))


def save_report(proj, cfg, log_lines) -> Path:
    out = data_root() / f"diagnostics_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    out.write_text(build_report(proj, cfg, log_lines), "utf-8")
    return out
