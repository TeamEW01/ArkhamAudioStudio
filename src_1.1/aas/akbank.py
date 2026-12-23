"""Cutscene fix (guide step 5): replace the audio snippets stored in the .akbank files from the UPKs.

The guide does this by hand with a hex editor: find the first bytes of the original WEM inside the akbank and
overwrite exactly the same number of bytes with the start of the custom WEM. We do the same automatically:
 1. read the Wwise bank structure (BKHD / DIDX / DATA) and compare each embedded media with the original WEMs,
 2. fall back to a byte search of the original header if the bank can't be parsed.
"""
from __future__ import annotations
import struct
from pathlib import Path

from .common import Ctx
from .project import Project
from .builder import collect_mods

KNOWN = {b"BKHD", b"DIDX", b"DATA", b"HIRC", b"STID", b"STMG", b"ENVS", b"FXPR", b"INIT", b"PLAT"}


def parse_bank_media(buf: bytes):
    """-> [(media_id, abs_offset, size)] or None."""
    start = buf.find(b"BKHD")
    if start < 0:
        return None
    p, didx, data = start, None, None
    while p + 8 <= len(buf):
        tag = buf[p:p + 4]
        ln = struct.unpack_from("<I", buf, p + 4)[0]
        if tag not in KNOWN or p + 8 + ln > len(buf):
            break
        if tag == b"DIDX":
            didx = (p + 8, ln)
        elif tag == b"DATA":
            data = p + 8
        p += 8 + ln
    if not didx or data is None:
        return None
    out = []
    for k in range(didx[1] // 12):
        mid, off, size = struct.unpack_from("<III", buf, didx[0] + 12 * k)
        if data + off + size <= len(buf):
            out.append((mid, data + off, size))
    return out


def _common_prefix(a: bytes, b: bytes) -> int:
    n = min(len(a), len(b))
    k = 0
    while k < n and a[k] == b[k]:
        k += 1
    return k


def patch_akbanks(proj: Project, in_dir: Path, out_dir: Path, ctx: Ctx) -> dict:
    mods = collect_mods(proj, ctx)
    if not mods:
        ctx.log("log_nothing_ready")
        return dict(files=0, patched=0)
    # original + new bytes of every modified wem
    info = []
    for rec, p in mods:
        orig = proj.read_wem(rec)
        info.append((rec, orig, p.read_bytes()))
    by_key: dict[bytes, list] = {}
    for rec, orig, new in info:
        by_key.setdefault(orig[:16], []).append((rec, orig, new))

    files = [f for f in sorted(Path(in_dir).rglob("*")) if f.is_file()]
    out_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    touched = 0
    for fi, f in enumerate(files):
        ctx.check(); ctx.progress(fi, len(files), f.name)
        buf = bytearray(f.read_bytes())
        n = 0
        media = parse_bank_media(bytes(buf))
        done_ranges = []
        if media:
            for _mid, off, size in media:
                for rec, orig, new in by_key.get(bytes(buf[off:off + 16]), []):
                    if size <= len(orig) and bytes(buf[off:off + size]) == orig[:size]:
                        buf[off:off + size] = new[:size]
                        done_ranges.append((off, size)); n += 1
                        break
        else:                                   # fallback: header search limited to banks with matching names
            stem = f.stem.lower()
            for rec, orig, new in info:
                if rec.bank.lower() not in stem and stem not in rec.bank.lower():
                    continue
                pos = bytes(buf).find(orig[:16])
                if pos < 0:
                    continue
                k = _common_prefix(orig, bytes(buf[pos:pos + len(orig)]))
                if k >= 64:
                    buf[pos:pos + k] = new[:k]; n += 1
        ctx.log("log_akbank_file", name=f.name, n=n)
        if n:
            (out_dir / f.name).write_bytes(bytes(buf))
            touched += 1
            total += n
    ctx.log("log_akbank_done", files=touched, n=total)
    return dict(files=touched, patched=total)
