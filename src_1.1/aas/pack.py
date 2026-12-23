"""Shareable mod packs (.aaspack): only YOUR sounds + a manifest - no game files are included.
The receiver's tool verifies every sound against the receiver's own original before accepting it."""
from __future__ import annotations
import hashlib, json, time, zipfile
from pathlib import Path

from . import __version__
from .builder import collect_mods
from .common import Ctx
from .project import Project


class PackError(Exception):
    pass


def export_pack(proj: Project, out: Path, mod_name: str, ctx: Ctx) -> int:
    mods = collect_mods(proj, ctx)
    if not mods:
        raise PackError("nothing")
    sounds = []
    for rec, p in mods:
        sounds.append(dict(name=rec.name, bank=rec.bank, wad=Path(proj.wads[rec.wad]["path"]).name, offset=rec.offset,
                           size=rec.size, orig_sha1=hashlib.sha1(proj.read_wem(rec)).hexdigest()))
    manifest = dict(format=1, app=__version__, game=proj.game, mod=mod_name, created=time.strftime("%Y-%m-%d %H:%M"), sounds=sounds)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        for rec, p in mods:
            z.write(p, f"wems/{rec.name}.wem")
    return len(mods)


def import_pack(proj: Project, pack: Path, ctx: Ctx):
    """Verifies each sound against the local ORIGINAL game data, then puts it in the ready list. -> (ok, bad)"""
    if not proj.wems:
        raise PackError("need_scan")
    with zipfile.ZipFile(pack) as z:
        man = json.loads(z.read("manifest.json").decode("utf-8"))
        if man.get("game") != proj.game:
            raise PackError("wrong_game:" + str(man.get("game")))
        ok = bad = 0
        for s in man["sounds"]:
            rec = proj.by_name.get(s["name"])
            good = bool(rec and rec.size == s["size"] and rec.offset == s["offset"]
                        and Path(proj.wads[rec.wad]["path"]).name == s["wad"]
                        and hashlib.sha1(proj.read_wem(rec)).hexdigest() == s["orig_sha1"])
            if not good:
                ctx.log("log_pack_bad", name=s["name"]); bad += 1
                continue
            data = z.read(f"wems/{s['name']}.wem")
            if len(data) != rec.size:
                ctx.log("log_pack_bad", name=s["name"]); bad += 1
                continue
            (proj.ready_dir / f"{rec.name}.wem").write_bytes(data)
            ok += 1
    return ok, bad, man.get("mod", "")
