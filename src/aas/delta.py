"""Small binary patches for sharing mods (the xdelta/bsdiff idea, built for our case).
Audio modding only rewrites bytes INSIDE a WAD (same size, same file table), so a patch is just the list of changed
byte ranges, compressed. A 1 GB WAD with a few sounds changed becomes a few MB. The receiver's tool applies it to
THEIR OWN original WAD and verifies the result with a SHA-1, so a wrong base file is detected instead of corrupted."""
from __future__ import annotations
import hashlib, os, struct, zlib
from pathlib import Path

from .common import Ctx

MAGIC = b"AASD1"
CHUNK = 4 << 20
SUB = 4096


class DeltaError(Exception):
    pass


def make_delta(orig: Path, mod: Path, out: Path, ctx: Ctx, gap: int = 64) -> dict:
    """Returns dict(size, changed, sha1) - sha1 is of the MOD file (what the receiver must end up with)."""
    size = os.path.getsize(orig)
    if size != os.path.getsize(mod):
        raise DeltaError("size_differs")
    ranges: list[list[int]] = []
    sha = hashlib.sha1()
    with open(orig, "rb") as fo, open(mod, "rb") as fm:
        pos = 0
        while pos < size:
            ctx.check(); ctx.progress(pos, size, Path(mod).name)
            a, b = fo.read(CHUNK), fm.read(CHUNK)
            sha.update(b)
            if a != b:
                for s in range(0, len(a), SUB):
                    if a[s:s + SUB] != b[s:s + SUB]:
                        for i in range(s, min(s + SUB, len(a))):
                            if a[i] != b[i]:
                                p = pos + i
                                if ranges and p - ranges[-1][1] <= gap:
                                    ranges[-1][1] = p + 1
                                else:
                                    ranges.append([p, p + 1])
            pos += len(a)
    comp = zlib.compressobj(9)
    changed = 0
    with open(out, "wb") as fo_out, open(mod, "rb") as fm:
        fo_out.write(MAGIC + struct.pack("<QI", size, len(ranges)))
        for s, e in ranges:
            fm.seek(s)
            data = fm.read(e - s)
            changed += e - s
            fo_out.write(comp.compress(struct.pack("<QI", s, e - s) + data))
        fo_out.write(comp.flush())
    return dict(size=size, changed=changed, sha1=sha.hexdigest())


def apply_delta(orig: Path, delta: Path, out: Path, expect_sha1: str, ctx: Ctx):
    """Copy orig -> out, apply the delta, verify. Raises DeltaError('wrong_base') and removes `out` on mismatch."""
    blob = Path(delta).read_bytes()
    if blob[:len(MAGIC)] != MAGIC:
        raise DeltaError("bad_patch")
    size, count = struct.unpack("<QI", blob[len(MAGIC):len(MAGIC) + 12])
    if os.path.getsize(orig) != size:
        raise DeltaError("wrong_base")
    body = zlib.decompress(blob[len(MAGIC) + 12:])
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    done = 0
    with open(orig, "rb") as a, open(out, "wb") as b:
        while True:
            ctx.check()
            buf = a.read(CHUNK)
            if not buf:
                break
            b.write(buf); done += len(buf); ctx.progress(done, size, out.name)
        p = 0
        for _ in range(count):
            off, ln = struct.unpack_from("<QI", body, p); p += 12
            b.seek(off); b.write(body[p:p + ln]); p += ln
    sha = hashlib.sha1()
    with open(out, "rb") as f:
        while True:
            buf = f.read(CHUNK)
            if not buf:
                break
            sha.update(buf)
    if sha.hexdigest() != expect_sha1:
        out.unlink(missing_ok=True)
        raise DeltaError("wrong_base")
    return sha.hexdigest()
