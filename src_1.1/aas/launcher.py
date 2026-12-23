"""Mod Launcher: a library of ready-made audio mods per game, install one at a time, uninstall, play.

Library layout (inside the data folder):   audio_mods/<Game name>/<Mod name>/**/*.wad
Because the games load a single WAD per name, only ONE mod can be active; installing another uninstalls the first.

We deliberately do NOT hard-code where each game wants its WADs. A mod WAD is matched to the game's own file by
name + exact size + file-table fingerprint (our audio patching never changes either), so a mod can only ever be
installed over the one original it was made from - and a mod made for another game version is refused."""
from __future__ import annotations
import hashlib, json, os, re, shutil, subprocess, sys, time, webbrowser, zipfile
from . import delta
from dataclasses import dataclass, field
from pathlib import Path

from . import wad as wadmod
from .builder import DLC_GAMES, _copy, dlc_dest, dlc_is_shared, dlc_root
from .common import Ctx, data_root, safe_name

GAME_DIRNAMES = {"origins": "Batman Arkham Origins", "city": "Batman Arkham City", "knight": "Batman Arkham Knight"}
STEAM_IDS = {"origins": 209000, "city": 200260, "knight": 208650}
EXE_NAMES = {"origins": ["BatmanOrigins.exe"], "city": ["BatmanAC.exe"], "knight": ["BatmanAK.exe"]}


class LauncherError(Exception):
    pass


def default_method(game: str) -> str:
    """Knight: own z_ DLC folder. Origins: into the existing highest-priority DLC (277830). Both leave the base files
    untouched. City ignores DLC folders for audio, so it is the only game that overwrites the base WAD (with backup)."""
    return "dlc" if game in DLC_GAMES else "replace"


@dataclass
class Mod:
    name: str
    path: Path
    wads: list = field(default_factory=list)
    size: int = 0
    meta: dict = field(default_factory=dict)


@dataclass
class WadCheck:
    wad: Path
    rel: str
    status: str            # ok | notfound | mismatch | ambiguous | badwad
    targets: list = field(default_factory=list)


# --------------------------------------------------------------------------- library
def library_root(game: str) -> Path:
    p = data_root() / "audio_mods" / GAME_DIRNAMES[game]
    p.mkdir(parents=True, exist_ok=True)
    return p


def _wads_in(folder: Path):
    return [p for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix.lower() == ".wad" and wadmod.is_wad(p)]


def list_mods(game: str) -> list[Mod]:
    mods = []
    for d in sorted(library_root(game).iterdir(), key=lambda x: x.name.lower()):
        if not d.is_dir():
            continue
        w = _wads_in(d)
        if not w:
            continue
        meta = {}
        for mf in ("mod.json", "info.json"):
            try:
                meta = json.loads((d / mf).read_text("utf-8"))
                break
            except Exception:
                pass
        mods.append(Mod(d.name, d, w, sum(p.stat().st_size for p in w), meta if isinstance(meta, dict) else {}))
    return mods


def _unique(root: Path, name: str) -> Path:
    name = safe_name(name)
    p, k = root / name, 2
    while p.exists():
        p = root / f"{name} ({k})"; k += 1
    return p


def classify_folder(src: Path) -> str:
    """'mod' | 'collection' | 'ambiguous' | 'empty' - is this folder one mod or a folder full of mods?"""
    if any(p.suffix.lower() == ".wad" for p in src.iterdir() if p.is_file()):
        return "mod"
    kids = [c for c in src.iterdir() if c.is_dir() and _wads_in(c)]
    if not kids:
        return "empty"
    if len(kids) == 1:
        return "mod"
    lang = re.compile(r"^[A-Za-z]+\([A-Za-z]{2,3}\)$")           # game language folders like English(US)
    mirrored = any(c.name.lower() in ("cookedpcconsole", "dlc", "binaries") or lang.match(c.name) for c in kids)
    return "ambiguous" if mirrored else "collection"


def _copytree(src: Path, dst: Path, ctx: Ctx):
    files = [p for p in src.rglob("*") if p.is_file()]
    for k, f in enumerate(files):
        ctx.check()
        t = dst / f.relative_to(src)
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, t)
        ctx.progress(k, len(files), f.name)


def add_mod_folder(game: str, src, ctx: Ctx, as_collection: bool | None = None) -> list[str]:
    src = Path(src)
    kind = classify_folder(src)
    if kind == "empty":
        raise LauncherError("no_wads")
    if as_collection is None:
        as_collection = kind == "collection"
    root = library_root(game)
    added = []
    if as_collection:
        for c in sorted(src.iterdir()):
            if c.is_dir() and _wads_in(c):
                d = _unique(root, c.name); _copytree(c, d, ctx); added.append(d.name)
    else:
        d = _unique(root, src.name); _copytree(src, d, ctx); added.append(d.name)
    ctx.log("log_mod_added", n=len(added))
    return added


def add_mod_zip(game: str, zpath, ctx: Ctx) -> list[str]:
    zpath = Path(zpath)
    tmp = data_root() / "work_unzip"
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    with zipfile.ZipFile(zpath) as z:
        base = tmp.resolve()
        for m in z.namelist():                           # zip-slip protection
            if not (tmp / m).resolve().is_relative_to(base):
                raise LauncherError("unsafe_zip")
        z.extractall(tmp)
    top = [c for c in tmp.iterdir()]
    src = top[0] if (len(top) == 1 and top[0].is_dir()) else tmp
    if src is tmp:                                       # no wrapper folder -> name the mod after the zip
        named = data_root() / "work_unzip_named" / zpath.stem
        shutil.rmtree(named.parent, ignore_errors=True); named.parent.mkdir(parents=True)
        shutil.move(str(tmp), str(named)); src = named
    try:
        return add_mod_folder(game, src, ctx)
    finally:
        shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(data_root() / "work_unzip_named", ignore_errors=True)


def import_built(game: str, output_dir: Path, ctx: Ctx) -> list[str]:
    """Copy mods built with the 'safe copy' option (output/<mod>/*.wad) into the library."""
    added = []
    if Path(output_dir).is_dir():
        for d in sorted(Path(output_dir).iterdir()):
            if d.is_dir() and _wads_in(d):
                t = _unique(library_root(game), d.name); _copytree(d, t, ctx); added.append(t.name)
    return added


def delete_mod(game: str, name: str):
    p = library_root(game) / name
    if p.is_dir() and p.parent == library_root(game):
        shutil.rmtree(p)


# --------------------------------------------------------------------------- matching
_scan_cache: dict = {}


def scan_game_wads(game_dir, fresh=False) -> dict[str, list[Path]]:
    key = str(game_dir)
    c = _scan_cache.get(key)
    if c and not fresh and time.time() - c[0] < 60:
        return c[1]
    out: dict[str, list[Path]] = {}
    for dp, dn, fn in os.walk(game_dir):
        if "dlc" in [x.lower() for x in Path(dp).relative_to(game_dir).parts]:
            dn[:] = []                                   # originals live in the base game; DLC folders hold overrides (ours or official)
            continue
        for f in fn:
            if f.lower().endswith(".wad"):
                p = Path(dp) / f
                if wadmod.is_wad(p):
                    out.setdefault(f.lower(), []).append(p)
    _scan_cache[key] = (time.time(), out)
    return out


def check_mod(mod: Mod, game_dir, fmt_pref: str) -> list[WadCheck]:
    idx = scan_game_wads(game_dir)
    res = []
    for mw in mod.wads:
        rel = mw.relative_to(mod.path).as_posix()
        fmt, val, _ = wadmod.detect_format(mw, fmt_pref)
        if val < 0.5:
            res.append(WadCheck(mw, rel, "badwad")); continue
        msize, mfp = mw.stat().st_size, wadmod.table_fingerprint(mw, fmt)
        cands = idx.get(mw.name.lower(), [])
        good = []
        for c in cands:
            try:
                if c.stat().st_size == msize and wadmod.table_fingerprint(c, fmt) == mfp:
                    good.append(c)
            except (OSError, wadmod.WadError):
                pass
        if not good:
            res.append(WadCheck(mw, rel, "mismatch" if cands else "notfound"))
        elif len(good) == 1:
            res.append(WadCheck(mw, rel, "ok", good))
        else:
            hinted = [g for g in good if g.as_posix().lower().endswith(rel.lower())]
            res.append(WadCheck(mw, rel, "ok", hinted[:1]) if len(hinted) == 1 else WadCheck(mw, rel, "ambiguous", good))
    return res


# --------------------------------------------------------------------------- state + backups
def _state_path(game): p = data_root() / "mod_state"; p.mkdir(parents=True, exist_ok=True); return p / f"{game}.json"
def _backup_dir(game): p = data_root() / "mod_backups" / game; p.mkdir(parents=True, exist_ok=True); return p


def active(game: str) -> dict | None:
    try:
        d = json.loads(_state_path(game).read_text("utf-8"))
        return d if d.get("mod") else None
    except Exception:
        return None


def _save(game, st):
    _state_path(game).write_text(json.dumps(st, indent=1), "utf-8")


def _backup_path(game, target: Path) -> Path:
    return _backup_dir(game) / f"{hashlib.sha1(str(target).lower().encode()).hexdigest()[:10]}_{target.name}.orig"


def _quick_equal(a: Path, b: Path) -> bool:
    if a.stat().st_size != b.stat().st_size:
        return False
    n = a.stat().st_size
    with open(a, "rb") as fa, open(b, "rb") as fb:
        for off in (0, max(0, n // 2 - 524288), max(0, n - 1048576)):
            fa.seek(off); fb.seek(off)
            if fa.read(1048576) != fb.read(1048576):
                return False
    return True


def _replace_with(src: Path, target: Path, ctx: Ctx):
    tmp = target.with_name(target.name + ".aas_tmp")
    try:
        _copy(src, tmp, ctx)
        if not _quick_equal(src, tmp):
            raise LauncherError("verify_failed")
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            try: tmp.unlink()
            except OSError: pass


def install(game: str, mod: Mod, game_dir, method: str | None, proj, ctx: Ctx, picks: dict | None = None) -> dict:
    """method: None = the right one for this game (see default_method). 'replace' overwrites with backup, 'dlc' = z_ override folder."""
    method = method or default_method(game)
    if method == "dlc" and game not in DLC_GAMES:
        raise LauncherError("dlc_not_supported")
    checks = check_mod(mod, game_dir, proj.fmt)
    ok = []
    for c in checks:
        if c.status == "ok":
            ok.append((c.wad, c.targets[0]))
        elif c.status == "ambiguous" and picks and c.wad in picks:
            ok.append((c.wad, picks[c.wad]))
    if not ok:
        raise LauncherError("incompatible")
    if active(game):
        uninstall(game, ctx)                              # only one mod can be active
    st = dict(mod=mod.name, method=method, time=time.strftime("%Y-%m-%d %H:%M"), game_dir=str(game_dir), files=[])
    for k, (mw, target) in enumerate(ok):
        ctx.check(); ctx.progress(k, len(ok), mw.name)
        target = Path(target)
        if method == "dlc":
            dst = dlc_dest(game, str(target), str(game_dir), mod.name)
            root = dlc_root(game, game_dir, mod.name)
            shared = dlc_is_shared(game)
            made, d = [], dst.parent                       # directories we are about to create (to remove again later)
            while not d.exists() and d != d.parent:
                made.append(str(d)); d = d.parent
            bk = None
            if dst.exists():                               # file already there (official DLC content or another mod): keep it
                bp = _backup_path(game, dst)
                if not bp.exists():
                    ctx.log("log_backup", name=dst.name)
                    _copy(dst, str(bp) + ".part", ctx); os.replace(str(bp) + ".part", bp)
                    Path(str(bp) + ".json").write_text(json.dumps(dict(target=str(dst))), "utf-8")
                bk = str(bp)
            st["files"].append(dict(dlc=str(dst), dlc_root=str(root), shared=shared, backup=bk, created=made))
            _save(game, dict(st, mod=mod.name))
            ctx.log("log_mod_copy", name=mw.name)
            _copy(mw, dst, ctx)
        else:
            bp = _backup_path(game, target)
            if not bp.exists():
                src0 = proj.backup_path(str(target))      # an earlier 'build in place' backup is the true original
                src0 = src0 if src0.exists() else target
                ctx.log("log_backup", name=target.name)
                _copy(src0, str(bp) + ".part", ctx); os.replace(str(bp) + ".part", bp)
                Path(str(bp) + ".json").write_text(json.dumps(dict(target=str(target))), "utf-8")
            st["files"].append(dict(target=str(target), backup=str(bp)))
            _save(game, dict(st, mod=mod.name))            # journal first: a crash can still be repaired
            ctx.log("log_mod_copy", name=mw.name)
            _replace_with(mw, target, ctx)
    _save(game, st)
    ctx.log("log_mod_installed", name=mod.name, n=len(ok))
    return dict(st, skipped=len(checks) - len(ok))


def _restore(bp: Path, target: Path, ctx: Ctx):
    _replace_with(bp, target, ctx)
    bp.unlink(missing_ok=True)
    Path(str(bp) + ".json").unlink(missing_ok=True)


def uninstall(game: str, ctx: Ctx) -> int:
    st = active(game)
    n = 0
    if st:
        for f in st.get("files", []):
            if f.get("dlc"):
                dst, root = Path(f["dlc"]), Path(f.get("dlc_root", ""))
                if f.get("backup") and Path(f["backup"]).exists():
                    ctx.log("log_restoring", name=dst.name)
                    _restore(Path(f["backup"]), dst, ctx)               # put back the file that was there before
                elif f.get("shared"):
                    dst.unlink(missing_ok=True)                          # official DLC: remove only OUR file ...
                elif root.name.startswith("z_") and root.parent.name.lower() == "dlc" and root.is_dir():
                    shutil.rmtree(root, ignore_errors=True)             # ... but our own z_ folder goes as a whole
                for d in f.get("created", []):                           # and only the (empty) folders we created ourselves
                    try:
                        Path(d).rmdir()
                    except OSError:
                        pass
                n += 1
            elif f.get("backup") and Path(f["backup"]).exists():
                ctx.log("log_restoring", name=Path(f["target"]).name)
                _restore(Path(f["backup"]), Path(f["target"]), ctx); n += 1
    n += repair(game, ctx)                                  # any leftover backups (e.g. after a crash)
    try: _state_path(game).unlink()
    except OSError: pass
    ctx.log("log_mod_uninstalled", n=n)
    return n


def repair(game: str, ctx: Ctx) -> int:
    n = 0
    for js in _backup_dir(game).glob("*.orig.json"):
        bp = Path(str(js)[:-5])
        try:
            target = Path(json.loads(js.read_text("utf-8"))["target"])
        except Exception:
            continue
        if bp.exists() and target.parent.exists():
            ctx.log("log_restoring", name=target.name)
            _restore(bp, target, ctx); n += 1
    return n


# --------------------------------------------------------------------------- play
def find_exe(game: str, game_dir) -> Path | None:
    want = {n.lower() for n in EXE_NAMES[game]}
    base = Path(game_dir)
    for dp, dn, fn in os.walk(base):
        if Path(dp).relative_to(base).parts.__len__() > 4:
            dn[:] = []; continue
        for f in fn:
            if f.lower() in want:
                return Path(dp) / f
    return None


def play(game: str, game_dir) -> str:
    """Start the game: through Steam when installed there (keeps Steam features working), else the exe."""
    if "steamapps" in str(game_dir).lower():
        uri = f"steam://rungameid/{STEAM_IDS[game]}"
        try:
            if os.name == "nt":
                os.startfile(uri)
            else:
                webbrowser.open(uri)
            return "steam"
        except Exception:
            pass
    exe = find_exe(game, game_dir)
    if exe:
        subprocess.Popen([str(exe)], cwd=str(exe.parent))
        return "exe"
    return "none"


# --------------------------------------------------------------------------- small shareable patches (.aaspatch)
def original_for(game: str, target: Path, proj) -> Path:
    """The untouched original of a game WAD: our backup if a mod is installed over it, else the file itself."""
    for bp in (_backup_path(game, target), proj.backup_path(str(target))):
        if Path(bp).exists():
            return Path(bp)
    return target


def export_patch(game: str, mod: Mod, game_dir, proj, out: Path, ctx: Ctx) -> dict:
    checks = [c for c in check_mod(mod, game_dir, proj.fmt) if c.status == "ok"]
    if not checks:
        raise LauncherError("incompatible")
    wads, total = [], 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for k, c in enumerate(checks):
            tmp = data_root() / f"work_delta_{k}.bin"
            try:
                info = delta.make_delta(original_for(game, c.targets[0], proj), c.wad, tmp, ctx)
                fmt, _v, _ = wadmod.detect_format(c.wad, proj.fmt)
                z.write(tmp, f"deltas/{k}.delta")
                total += tmp.stat().st_size
            finally:
                tmp.unlink(missing_ok=True)
            wads.append(dict(rel=c.rel, name=c.wad.name, size=info["size"], fp=wadmod.table_fingerprint(c.wad, fmt),
                             fmt=fmt, sha1=info["sha1"], delta=f"deltas/{k}.delta"))
        z.writestr("manifest.json", json.dumps(dict(format=1, game=game, mod=mod.name, wads=wads), indent=1, ensure_ascii=False))
    return dict(size=out.stat().st_size, wads=len(wads))


def import_patch(game: str, patch, game_dir, proj, ctx: Ctx) -> str:
    """Rebuild the mod's full WADs from the patch + THIS PC's originals, verified, into the library."""
    idx = scan_game_wads(game_dir, fresh=True)
    with zipfile.ZipFile(patch) as z:
        man = json.loads(z.read("manifest.json").decode("utf-8"))
        if man.get("game") != game:
            raise LauncherError("wrong_game:" + str(man.get("game")))
        dst_root = _unique(library_root(game), man.get("mod", Path(patch).stem))
        try:
            for w in man["wads"]:
                cands = [c for c in idx.get(w["name"].lower(), [])
                         if c.stat().st_size == w["size"] and wadmod.table_fingerprint(c, w["fmt"]) == w["fp"]]
                if not cands:
                    raise LauncherError("no_original")
                tmp = data_root() / "work_patch.bin"
                tmp.write_bytes(z.read(w["delta"]))
                try:
                    delta.apply_delta(original_for(game, cands[0], proj), tmp, dst_root / w["rel"], w["sha1"], ctx)
                except delta.DeltaError:
                    raise LauncherError("no_original")
                finally:
                    tmp.unlink(missing_ok=True)
        except Exception:
            shutil.rmtree(dst_root, ignore_errors=True)
            raise
    return dst_root.name
