"""Shared helpers: paths, game table, progress/log context."""
from __future__ import annotations
import os, sys, threading
from pathlib import Path

# --------------------------------------------------------------------------- games
# fmt = which WAD layout / which of AbdAshes' BMS scripts is used:
#   "aoac" -> "AO and AC WAD Script.bms"   (Origins, City)
#   "ak"   -> "AK WAD Script.bms"          (Knight)
GAMES = {
    "origins": dict(fmt="aoac", wwise=dict(ver="2012.2.1", build=4427, bank=72,
                    url="https://www.saintsrowmods.com/files/Wwise_v2012.2_build_4419.zip"),
                    steam=["Batman Arkham Origins", "Batman_ Arkham Origins"]),
    "city":    dict(fmt="aoac", wwise=dict(ver="2010.3.3", build=3773, bank=56,
                    url="https://www.saintsrowmods.com/files/Wwise_v2010.3.3.zip"),
                    steam=["Batman Arkham City GOTY", "Batman Arkham City",
                                       "Batman_ Arkham City - Game of the Year Edition"]),
    "knight":  dict(fmt="ak", wwise=dict(ver="2013.2.9", build=4872, bank=88,
                    url="https://www.nexusmods.com/witcher3/mods/3234"),
                      steam=["Batman Arkham Knight", "Batman_ Arkham Knight"]),
}


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


_override: Path | None = None


def _pointer() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "ArkhamAudioStudio" / "location.txt"


def default_data_root() -> Path:
    return Path.home() / "ArkhamAudioStudio"


def tool_folder_data() -> Path:
    """Portable option: data next to the program."""
    return app_dir() / "ArkhamAudioStudioData"


def data_root() -> Path:
    """Where projects, exported WAVs, backups and downloaded tools live.
    Priority: env var > folder chosen in the GUI (remembered in a tiny pointer file) > ~/ArkhamAudioStudio."""
    env = os.environ.get("ARKHAM_STUDIO_HOME")
    p = Path(env) if env else _override
    if p is None:
        try:
            txt = _pointer().read_text("utf-8").strip()
            p = Path(txt) if txt else default_data_root()
        except OSError:
            p = default_data_root()
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        p = default_data_root(); p.mkdir(parents=True, exist_ok=True)
    return p


def set_data_root(p) -> None:
    """Switch the data folder and remember it for the next start."""
    global _override
    p = Path(p)
    p.mkdir(parents=True, exist_ok=True)
    _override = p
    try:
        ptr = _pointer()
        if p.resolve() == default_data_root().resolve():
            ptr.unlink(missing_ok=True)
        else:
            ptr.parent.mkdir(parents=True, exist_ok=True)
            ptr.write_text(str(p), "utf-8")
    except OSError:
        pass


def check_data_target(new, old) -> str:
    """'' if usable, else a reason key: 'nested' or 'readonly'."""
    new, old = Path(new).resolve(), Path(old).resolve()
    if new != old and (old in new.parents or new in old.parents):
        return "nested"
    try:
        new.mkdir(parents=True, exist_ok=True)
        t = new / ".write_test"
        t.write_text("x"); t.unlink()
    except OSError:
        return "readonly"
    return ""


def has_data(folder) -> bool:
    try:
        return any(Path(folder).iterdir())
    except OSError:
        return False


def copy_data(old, new, ctx: "Ctx") -> int:
    """Copy the whole data folder (so nothing has to be exported/scanned again). Old folder is left untouched."""
    import shutil
    files = [(dp, f) for dp, _d, fs in os.walk(old) for f in fs]
    n = 0
    for k, (dp, f) in enumerate(files):
        ctx.check()
        src = Path(dp) / f
        dst = Path(new) / src.relative_to(old)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        n += 1
        if k % 20 == 0:
            ctx.progress(k, len(files), f)
    ctx.progress(len(files), len(files), "")
    return n


def log_dir() -> Path:
    p = data_root() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def append_log(name: str, text: str):
    """Append to a log file; never raises."""
    try:
        with open(log_dir() / name, "a", encoding="utf-8", errors="replace") as f:
            f.write(text.rstrip("\n") + "\n")
    except OSError:
        pass


def tools_dir() -> Path:
    p = data_root() / "tools"
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_name(s: str) -> str:
    return "".join("_" if c in '<>:"/\\|?*\0' or ord(c) < 32 else c for c in s).strip(" .") or "_"


# --------------------------------------------------------------------------- context
class Cancelled(Exception):
    pass


class Ctx:
    """Passed into every long job. GUI supplies callbacks, tests use the defaults."""

    def __init__(self, log=None, progress=None, cancel: threading.Event | None = None,
                 ask_manual=None):
        self._log = log or (lambda key, **kw: print("LOG", key, kw))
        self._progress = progress or (lambda done, total, text="": None)
        self.cancel_event = cancel or threading.Event()
        self.ask_manual = ask_manual      # callable(info: dict) -> bool

    def log(self, key: str, **kw):
        self._log(key, **kw)

    def progress(self, done, total, text=""):
        self._progress(done, total, text)

    def check(self):
        if self.cancel_event.is_set():
            raise Cancelled()
