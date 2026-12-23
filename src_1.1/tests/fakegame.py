"""Builds synthetic Arkham-style WAD files for testing (no game data needed)."""
import os, random, struct, zlib

def make_wem(total, ch=1, rate=32000, seed=0, samples=None):
    rnd = random.Random(seed)
    fmt = struct.pack("<HHIIHHH", 0xFFFF, ch, rate, 4000, 2, 0, 0)          # 16 + cbSize(2) = 18
    vorb = struct.pack("<I", samples or rate * 3)
    head = b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"vorb" + struct.pack("<I", len(vorb)) + vorb
    datalen = total - 12 - len(head) - 8
    body = head + b"data" + struct.pack("<I", datalen) + bytes(rnd.getrandbits(8) for _ in range(datalen))
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WAVE" + body

def make_bank(wems, pad=16):
    """BKHD + DIDX + DATA bank; returns (bytes, [(offset_in_bank, size)])"""
    bkhd = b"BKHD" + struct.pack("<I", 20) + bytes(20)
    didx_entries, data, offs = b"", b"", []
    for k, w in enumerate(wems):
        didx_entries += struct.pack("<III", 100 + k, len(data), len(w))
        offs.append(len(data)); data += w
        data += bytes((-len(data)) % pad)
    didx = b"DIDX" + struct.pack("<I", len(didx_entries)) + didx_entries
    pre = bkhd + didx + b"DATA" + struct.pack("<I", len(data))
    return pre + data, [(len(pre) + o, len(w)) for o, w in zip(offs, wems)]

def make_wad(path, banks, fmt):
    """banks: [(hash, bytes)] -> returns {hash: (offset,size)}"""
    start, stride = (0x1C, 12) if fmt == "aoac" else (0x30, 20)
    n = len(banks)
    off = start + n * stride
    off += (-off) % 16
    table, blobs, where = b"", b"", {}
    for h, blob in banks:
        where[h] = (off + len(blobs), len(blob))
        o, s = where[h]
        table += struct.pack("<III", h, s, o) if fmt == "aoac" else struct.pack("<IIIII", h, s, 0, o, 0)
        blobs += blob + bytes((-len(blob)) % 16)
    head = b"WWAD" + struct.pack("<II", 1, n)
    head += bytes(start - len(head))
    data = head + table
    data += bytes(off - len(data)) + blobs
    open(path, "wb").write(data)
    return where
