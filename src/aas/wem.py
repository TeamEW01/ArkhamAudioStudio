"""Finds RIFF/RIFX 'wem' streams inside bank data - an exact port of wemscan.bms (AbdAshes' revision).

Naming rule of the original script:  <bank name>_<i>.wem  where i is the loop counter, which also
counts false 'WAVE' hits, so the numbers can have gaps. We reproduce that so names match the guide.
"""
from __future__ import annotations
import struct
from dataclasses import dataclass


@dataclass
class WemHit:
    index: int       # loop counter i of the BMS script
    offset: int      # absolute offset (same coordinate system as `buf`)
    size: int        # RIFF header + data chunk (exact size of the original WEM)
    channels: int
    rate: int
    duration: float  # seconds, 0.0 if unknown


def parse_riff(buf, off, end, big=False):
    """Walk chunks until 'data'. Returns (size, channels, rate, duration) or None."""
    e = ">" if big else "<"
    p = off + 12
    ch = rate = avg = 0
    samples = None
    for _ in range(64):
        if p + 8 > end:
            return None
        name = bytes(buf[p:p + 4])
        sz = struct.unpack(e + "I", buf[p + 4:p + 8])[0]
        body = p + 8
        if name == b"fmt " and sz >= 12 and body + 12 <= end:
            _tag, ch, rate, avg = struct.unpack(e + "HHII", buf[body:body + 12])
        elif name == b"vorb" and sz >= 4 and body + 4 <= end:
            samples = struct.unpack(e + "I", buf[body:body + 4])[0]
        elif name == b"data":
            size = (body - off) + sz
            if off + size > end:
                return None
            dur = 0.0
            if samples and rate and samples < rate * 36000:
                dur = samples / rate
            elif avg:
                dur = sz / avg
            return size, ch, rate, dur
        p = body + sz            # note: no even-padding, exactly like the BMS script
    return None


def scan_region(buf, start: int, end: int):
    """Scan buf[start:end] like wemscan.bms scans one extracted bank file."""
    hits = []
    i = 1
    pos = start
    while True:
        p = buf.find(b"WAVE", pos, end)
        if p < 0:
            break
        off = p - 8
        size = 0xC
        if off >= start:
            ident = bytes(buf[off:off + 4])
            if ident in (b"RIFF", b"RIFX"):
                info = parse_riff(buf, off, end, ident == b"RIFX")
                if info:
                    size, ch, rate, dur = info
                    hits.append(WemHit(i, off, size, ch, rate, dur))
        nxt = off + size
        if nxt == end:
            break
        pos = max(nxt, p + 1)
        i += 1
    return hits


def is_wem_bytes(b: bytes) -> bool:
    return len(b) >= 12 and b[:4] in (b"RIFF", b"RIFX") and b[8:12] == b"WAVE"


def wem_info(b: bytes):
    """(size, channels, rate, duration) of a standalone wem blob or None."""
    if not is_wem_bytes(b):
        return None
    return parse_riff(b, 0, len(b), b[:4] == b"RIFX")
