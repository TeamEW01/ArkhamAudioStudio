"""One project per game: settings, WAD list and the WEM index (the 'map' of all replaceable audio)."""
from __future__ import annotations
import json, mmap, os, re, shutil, time
from dataclasses import dataclass
from pathlib import Path

from . import wad as wadmod, hashlist as hl
from .common import GAMES, data_root, safe_name, Ctx
from .wem import scan_region


@dataclass
class Wem:
    name: str      # unique, = file name used everywhere (without extension)
    wad: int       # index into Project.wads
    bank: str
    i: int
    offset: int    # absolute offset inside the ORIGINAL wad
    size: int      # exact size of the original wem = the hard size limit
    ch: int
    rate: int
    dur: float


class Project:
    def __init__(self, game: str):
        self.game = game
        self.fmt = GAMES[game]["fmt"]
        self.dir = data_root() / game
        self.dir.mkdir(parents=True, exist_ok=True)
        for d in ("1_EDIT_WAV", "2_MY_AUDIO", "work", "backup", "output", "akbank_in", "akbank_out"):
            (self.dir / d).mkdir(exist_ok=True)
        self.settings = dict(game_dir="", hashlist="", wads=[], mod_name="MyAudioMod")
        self.wads: list[dict] = []      # {path, orig, size, mtime, fmt}
        self.wems: list[Wem] = []
        self.by_name: dict[str, Wem] = {}
        self._load()

    # ---- folders
    @property
    def edit_dir(self): return self.dir / "1_EDIT_WAV"
    @property
    def my_dir(self): return self.dir / "2_MY_AUDIO"
    @property
    def work_dir(self): return self.dir / "work"
    @property
    def ready_dir(self):
        p = self.dir / "work" / "ready"; p.mkdir(parents=True, exist_ok=True); return p
    @property
    def backup_dir(self): return self.dir / "backup"
    @property
    def output_dir(self): return self.dir / "output"

    # ---- persistence
    def _load(self):
        sp, ip = self.dir / "project.json", self.dir / "index.json"
        try:
            self.settings.update(json.loads(sp.read_text("utf-8")))
        except Exception:
            pass
        try:
            d = json.loads(ip.read_text("utf-8"))
            self.wads = d["wads"]
            self.wems = [Wem(*r) for r in d["rows"]]
            self.by_name = {w.name: w for w in self.wems}
        except Exception:
            self.wads, self.wems, self.by_name = [], [], {}

    def save_settings(self):
        (self.dir / "project.json").write_text(json.dumps(self.settings, indent=1, ensure_ascii=False), "utf-8")

    def save_index(self):
        rows = [[w.name, w.wad, w.bank, w.i, w.offset, w.size, w.ch, w.rate, w.dur] for w in self.wems]
        (self.dir / "index.json").write_text(json.dumps(dict(wads=self.wads, rows=rows)), "utf-8")

    # ---- original-file resolution
    def backup_path(self, wad_path: str) -> Path:
        return self.backup_dir / (safe_name(Path(wad_path).name) + ".orig")

    def source_for(self, wad_path: str) -> str:
        """Always read from the untouched original: the backup if we made one."""
        b = self.backup_path(wad_path)
        return str(b) if b.exists() else wad_path

    # ---- search
    def search(self, text: str):
        terms = [t.lower() for t in text.split() if not t.startswith("-")]
        neg = [t[1:].lower() for t in text.split() if t.startswith("-") and len(t) > 1]
        for w in self.wems:
            n = w.name.lower()
            if all(t in n for t in terms) and not any(t in n for t in neg):
                yield w

    def read_wem(self, w: Wem) -> bytes:
        with open(self.source_for(self.wads[w.wad]["path"]), "rb") as f:
            f.seek(w.offset)
            return f.read(w.size)


def build_index(proj: Project, wad_paths: list[str], ctx: Ctx):
    """Scan the WADs and build the WEM index (replaces: extract WAD + hashlist rename + wemscan.bms)."""
    names = {}
    if proj.settings.get("hashlist"):
        try:
            names = hl.load(proj.settings["hashlist"])
            ctx.log("log_hashlist", n=len(names))
        except Exception as ex:
            ctx.log("log_hashlist_fail", err=str(ex))
    wads, wems = [], []
    used: set[str] = set()
    for wi, p in enumerate(wad_paths):
        ctx.check()
        src = proj.source_for(p)
        fmt, val, val_pref = wadmod.detect_format(src, proj.fmt)
        if val < 0.5:
            ctx.log("log_wad_bad", name=Path(p).name)
            wads.append(dict(path=p, size=0, mtime=0, fmt=proj.fmt))
            continue
        if fmt != proj.fmt:
            ctx.log("log_wad_otherfmt", name=Path(p).name, fmt=fmt)
        entries, fsize = wadmod.read_index(src, fmt)
        wads.append(dict(path=p, size=fsize, mtime=int(os.path.getmtime(src)), fmt=fmt,
                         fp=wadmod.table_fingerprint(src, fmt)))
        stem = safe_name(Path(p).stem)
        ctx.log("log_scanning", name=Path(p).name, n=len(entries))
        with open(src, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            for k, e in enumerate(entries):
                if k % 200 == 0:
                    ctx.check()
                    ctx.progress(k, len(entries), Path(p).name)
                if e.size < 44 or e.offset + e.size > fsize:
                    continue
                if "bank" not in wads[-1]:
                    at = mm.find(b"BKHD", e.offset, e.offset + e.size)
                    if at >= 0 and at + 12 <= fsize:
                        v = int.from_bytes(mm[at + 8:at + 12], "little")
                        if 0 < v < 0x1000:
                            wads[-1]["bank"] = v
                hits = scan_region(mm, e.offset, e.offset + e.size)
                if not hits:
                    continue
                real = names.get(e.hash)
                bank = safe_name(hl.bank_name(real)) if real else f"{e.hash:08X}"
                for h in hits:
                    name = f"{bank}_{h.index}"
                    if name in used:
                        name = f"{name}__{stem}"
                    if name in used:
                        name = f"{name}__{e.hash:08X}"
                    used.add(name)
                    wems.append(Wem(name, len(wads) - 1, bank, h.index, h.offset, h.size,
                                    h.channels, h.rate, round(h.duration, 3)))
        ctx.progress(len(entries), len(entries), Path(p).name)
    proj.wads, proj.wems = wads, wems
    proj.by_name = {w.name: w for w in wems}
    proj.settings["wads"] = wad_paths
    proj.save_settings()
    proj.save_index()
    ctx.log("log_index_done", n=len(wems), w=len(wads))
    return len(wems)


# --------------------------------------------------------------------------- game folder helpers
def find_wads(root: str | Path, limit=3000):
    out = []
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            if f.lower().endswith(".wad"):
                p = os.path.join(dp, f)
                if wadmod.is_wad(p):
                    out.append(p)
                    if len(out) >= limit:
                        return out
    return sorted(out)


def detect_game_dirs(game: str) -> list[str]:
    """Best-effort Steam/GOG/Epic detection (Windows)."""
    cands: list[Path] = []
    libs: list[Path] = []
    try:
        import winreg
        for hive, key, val in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    libs.append(Path(winreg.QueryValueEx(k, val)[0]))
            except OSError:
                pass
    except ImportError:
        pass
    for pf in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if pf:
            libs.append(Path(pf) / "Steam")
    for lib in list(libs):
        vdf = lib / "steamapps" / "libraryfolders.vdf"
        try:
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text("utf-8", "replace")):
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
        except OSError:
            pass
    names = GAMES[game]["steam"]
    seen = set()
    for lib in libs:
        for n in names:
            p = lib / "steamapps" / "common" / n
            if p.is_dir() and str(p) not in seen:
                seen.add(str(p)); cands.append(p)
    for drive in "CDEFG":
        for base in (r":\GOG Games", r":\Program Files\Epic Games", r":\Games"):
            for n in names:
                p = Path(drive + base) / n
                if p.is_dir() and str(p) not in seen:
                    seen.add(str(p)); cands.append(p)
    return [str(c) for c in cands]


def check_wads(proj: Project) -> list[tuple[str, str]]:
    """Game-update guard. Returns [(wad name, reason)] with reason in missing | size | table."""
    issues = []
    for w in proj.wads:
        if not w.get("size"):
            continue
        name = Path(w["path"]).name
        if not os.path.exists(w["path"]):
            issues.append((name, "missing")); continue
        try:
            if os.path.getsize(w["path"]) != w["size"]:
                issues.append((name, "size")); continue
            if w.get("fp") and wadmod.table_fingerprint(w["path"], w["fmt"]) != w["fp"]:
                issues.append((name, "table"))
        except (OSError, wadmod.WadError):
            issues.append((name, "table"))
    return issues
