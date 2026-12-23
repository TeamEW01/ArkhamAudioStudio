"""WAD container (WWAD) reader.  Layout taken 1:1 from the two BMS scripts of the guide.

AO/AC: header 'WWAD', u32 unknown, u32 FILES, table at 0x1C,  entry = HASH,SIZE,OFFSET        (12 bytes)
AK   : header 'WWAD', u32 unknown, u32 FILES, table at 0x30,  entry = HASH,SIZE,0,OFFSET,0   (20 bytes)
Files are stored uncompressed; the extracted file name is the hash as %08X.
"""
from __future__ import annotations
import hashlib, os, struct
from dataclasses import dataclass

MAGIC = b"WWAD"
FORMATS = {"aoac": (0x1C, 12), "ak": (0x30, 20)}


class WadError(Exception):
    pass


@dataclass
class WadEntry:
    index: int
    hash: int
    size: int
    offset: int


def is_wad(path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == MAGIC
    except OSError:
        return False


def read_index(path, fmt: str):
    start, stride = FORMATS[fmt]
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] != MAGIC:
            raise WadError("not_wad")
        _unk, nfiles = struct.unpack("<II", head[4:12])
        fsize = os.fstat(f.fileno()).st_size
        if nfiles > 4_000_000 or start + nfiles * stride > fsize:
            raise WadError("bad_table")
        f.seek(start)
        raw = f.read(nfiles * stride)
    out = []
    if fmt == "aoac":
        for k in range(nfiles):
            h, sz, off = struct.unpack_from("<III", raw, k * 12)
            out.append(WadEntry(k, h, sz, off))
    else:
        for k in range(nfiles):
            h, sz, _a, off, _b = struct.unpack_from("<IIIII", raw, k * 20)
            out.append(WadEntry(k, h, sz, off))
    return out, fsize


def validity(entries, fsize, fmt) -> float:
    if not entries:
        return 0.0
    start, stride = FORMATS[fmt]
    floor = start + len(entries) * stride
    ok = sum(1 for e in entries if e.offset >= floor and e.offset + e.size <= fsize)
    return ok / len(entries)


def detect_format(path, preferred: str):
    """Returns (best_fmt, validity_of_best, validity_of_preferred)."""
    res = {}
    for fmt in FORMATS:
        try:
            e, fs = read_index(path, fmt)
            res[fmt] = validity(e, fs, fmt)
        except WadError:
            res[fmt] = 0.0
    best = max(res, key=lambda k: (res[k], k == preferred))
    return best, res[best], res.get(preferred, 0.0)


def table_fingerprint(path, fmt: str) -> str:
    """Hash of the file table. Audio replacement only rewrites data inside entries, so this changes only
    when the game itself was updated/replaced."""
    start, stride = FORMATS[fmt]
    with open(path, "rb") as f:
        head = f.read(12)
        n = struct.unpack("<I", head[8:12])[0] if len(head) == 12 else 0
        f.seek(0)
        return hashlib.sha1(f.read(start + min(n, 4_000_000) * stride)).hexdigest()[:16]
