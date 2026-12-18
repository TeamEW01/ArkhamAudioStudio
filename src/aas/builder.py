"""Writes the finished WEMs into the WADs (guide step 4, second half) + backups / restore / install."""
from __future__ import annotations
import os, re, shutil
from pathlib import Path

from .common import Ctx, safe_name
from . import audio, tools
from .project import Project


def collect_mods(proj: Project, ctx: Ctx | None = None):
    mods = []
    for p in sorted(proj.ready_dir.glob("*.wem")):
        rec = proj.by_name.get(p.stem)
        if not rec:
            continue
        if p.stat().st_size != rec.size:
            if ctx: ctx.log("log_ready_badsize", name=p.stem)
            continue
        mods.append((rec, p))
    return mods


def _copy(src, dst, ctx: Ctx):
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    total = os.path.getsize(src)
    done = 0
    with open(src, "rb") as a, open(dst, "wb") as b:
        while True:
            ctx.check()
            buf = a.read(8 << 20)
            if not buf:
                break
            b.write(buf)
            done += len(buf)
            ctx.progress(done, total, Path(dst).name)


def _patch(path: str, items, ctx: Ctx):
    """items: [(Wem, Path)] -> writes bytes at absolute offsets, verifies by read-back."""
    ok = bad = 0
    with open(path, "r+b") as f:
        for rec, p in items:
            data = p.read_bytes()
            f.seek(rec.offset)
            if f.read(4) not in (b"RIFF", b"RIFX"):
                ctx.log("log_patch_skip", name=rec.name)
                bad += 1
                continue
            f.seek(rec.offset)
            f.write(data)
            ok += 1
        f.flush(); os.fsync(f.fileno())
        for rec, p in items:                       # verify
            f.seek(rec.offset)
            if f.read(rec.size) != p.read_bytes():
                ctx.log("log_patch_verify_fail", name=rec.name)
                bad += 1
    return ok, bad


def verify_decode(target: str, items, vgm: str, ctx: Ctx, workdir: Path) -> int:
    """Decode every written sound straight out of the finished WAD; returns number of failures."""
    from concurrent.futures import ThreadPoolExecutor
    tmp = Path(workdir) / "verify"; tmp.mkdir(parents=True, exist_ok=True)
    def one(arg):
        k, (rec, _p) = arg
        try:
            with open(target, "rb") as f:
                f.seek(rec.offset); data = f.read(rec.size)
            w, o = tmp / f"{k}.wem", tmp / f"{k}.wav"
            w.write_bytes(data)
            tools.wem_to_wav(vgm, w, o)
            ok = audio.duration_of(o) > 0.05
            w.unlink(missing_ok=True); o.unlink(missing_ok=True)
            return None if ok else rec.name
        except Exception:
            return rec.name
    with ThreadPoolExecutor(max_workers=6) as ex:
        bad = [n for n in ex.map(one, enumerate(items)) if n]
    for n in bad[:20]:
        ctx.log("log_verify_fail", name=n)
    ctx.log("log_verify", ok=len(items) - len(bad), n=len(items))
    return len(bad)


DLC_GAMES = ("origins", "knight")          # City ignores DLC folders for .wad audio: direct overwrite is the only way there


ORIGINS_DLC_ID = "277830"      # Origins: mods go INTO this existing DLC (the highest-priority one)


def origins_dlc_dir(game_root) -> Path:
    base = Path(game_root) / "SinglePlayer" / "DLC"
    pref = base / ORIGINS_DLC_ID
    if pref.is_dir():
        return pref
    nums = [d for d in base.iterdir() if d.is_dir() and d.name.isdigit()] if base.is_dir() else []
    return max(nums, key=lambda d: int(d.name)) if nums else pref        # else the highest numbered DLC, else create 277830


def dlc_is_shared(game: str) -> bool:
    """True if the DLC folder is an official game folder that we must never delete as a whole."""
    return game == "origins"


def dlc_root(game: str, game_root, mod: str) -> Path:
    """Origins: <game>\\SinglePlayer\\DLC\\277830 (existing official DLC - we only add/remove our own files).
    Knight:  <game>\\DLC\\z_<mod>  (our own folder; the z_ prefix makes it load after the base game and official DLCs)."""
    if game == "origins":
        return origins_dlc_dir(game_root)
    name = "z_" + re.sub(r"_+", "_", "".join(c if (c.isalnum() or c in "-") else "_" for c in mod)).strip("_")
    return Path(game_root) / "DLC" / name


def dlc_dest(game: str, wad_path, game_root, mod: str) -> Path:
    """Full destination file for a WAD: <dlc_root>\\Content\\BmGame\\CookedPCConsole\\<SFX|language>\\<same file name>.
    Mirrors the original's position, so it always sits directly inside SFX or the language folder."""
    parts = Path(wad_path).parts
    low = [x.lower() for x in parts]
    if "bmgame" in low:
        rel = parts[low.index("bmgame") + 1:]
    elif "cookedpcconsole" in low:
        rel = parts[low.index("cookedpcconsole"):]
    else:
        raise ValueError(f"Cannot work out where {wad_path} sits below BmGame\\CookedPCConsole")
    return dlc_root(game, game_root, mod) / "Content" / "BmGame" / Path(*rel)


def build(proj: Project, mode: str, mod_name: str, ctx: Ctx, game_root: str = "", vgm: str = "") -> dict:
    mods = collect_mods(proj, ctx)
    if not mods:
        ctx.log("log_nothing_ready")
        return dict(ok=0, bad=0, files=[])
    by_wad: dict[int, list] = {}
    for rec, p in mods:
        by_wad.setdefault(rec.wad, []).append((rec, p))
    total_ok = total_bad = 0
    files = []
    for wi, items in by_wad.items():
        ctx.check()
        wpath = proj.wads[wi]["path"]
        src = proj.source_for(wpath)
        name = Path(wpath).name
        if mode == "inplace":
            bp = proj.backup_path(wpath)
            if not bp.exists():
                ctx.log("log_backup", name=name)
                _copy(wpath, str(bp) + ".part", ctx)
                os.replace(str(bp) + ".part", bp)
            target = wpath
        elif mode == "dlc":
            target = str(dlc_dest(proj.game, wpath, game_root, mod_name))
            ctx.log("log_copying", name=name)
            _copy(src, target, ctx)
        else:
            target = str(proj.output_dir / safe_name(mod_name) / name)
            ctx.log("log_copying", name=name)
            _copy(src, target, ctx)
        ctx.log("log_patching", name=name, n=len(items))
        try:
            ok, bad = _patch(target, items, ctx)
        except PermissionError:
            ctx.log("log_permission", path=target)
            raise
        total_ok += ok; total_bad += bad
        if vgm and ok:
            total_bad += verify_decode(target, items, vgm, ctx, proj.work_dir)
        files.append(target)
    ctx.log("log_build_done", ok=total_ok, bad=total_bad)
    return dict(ok=total_ok, bad=total_bad, files=files)


def restore(proj: Project, ctx: Ctx) -> int:
    n = 0
    for w in proj.wads:
        bp = proj.backup_path(w["path"])
        if bp.exists():
            ctx.log("log_restoring", name=Path(w["path"]).name)
            _copy(bp, w["path"], ctx)
            n += 1
    ctx.log("log_restore_done", n=n)
    return n


def revert(proj: Project, names, ctx: Ctx):
    """Put single sounds back to the original: removed from the ready list, restored in the installed WAD
    (only possible if we made a backup) and in any output copies. Returns (reverted, removed_from_ready)."""
    recs = [proj.by_name[n] for n in names if n in proj.by_name]
    removed = 0
    for r in recs:
        f = proj.ready_dir / f"{r.name}.wem"
        if f.exists():
            f.unlink(); removed += 1
    by_wad: dict[int, list] = {}
    for r in recs:
        by_wad.setdefault(r.wad, []).append(r)
    done: set[str] = set()
    for wi, rs in by_wad.items():
        wpath = proj.wads[wi]["path"]
        bp = proj.backup_path(wpath)
        targets = [wpath] if (bp.exists() and os.path.exists(wpath)) else []
        targets += [str(p) for p in proj.output_dir.glob(f"*/{Path(wpath).name}")]
        if not targets:
            continue
        src = proj.source_for(wpath)
        for t in targets:
            ctx.log("log_reverting", name=Path(t).name, n=len(rs))
            with open(src, "rb") as g, open(t, "r+b") as f:
                for r in rs:
                    g.seek(r.offset); data = g.read(r.size)
                    f.seek(r.offset); f.write(data)
                    done.add(r.name)
                f.flush(); os.fsync(f.fileno())
    return len(done), removed
