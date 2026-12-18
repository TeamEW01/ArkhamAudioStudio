"""hashlist.txt from ID-Daemon's extractor: two columns, <hash name> <real name>.
We accept tab / space / comma / '=' separated files and either column order."""
from __future__ import annotations
import re

_HEX = re.compile(r"^(?:0x)?([0-9A-Fa-f]{8})(?:\.[^\s]*)?$")


def load(path) -> dict[int, str]:
    out: dict[int, str] = {}
    if not path:
        return out
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith(("#", ";", "//")):
                continue
            for sep in ("\t", "=", ",", None):
                parts = [x.strip() for x in (line.split(sep, 1) if sep else line.split(None, 1))]
                if len(parts) == 2 and parts[0] and parts[1]:
                    break
            else:
                continue
            a, b = parts
            ma, mb = _HEX.match(a), _HEX.match(b)
            if ma and not mb:
                out[int(ma.group(1), 16)] = b
            elif mb and not ma:
                out[int(mb.group(1), 16)] = a
            elif ma and mb:                # both look like hashes: assume left = hash
                out[int(ma.group(1), 16)] = b
    return out


def bank_name(real: str) -> str:
    """The BMS 'basename' = file name without its (last) extension."""
    if "." in real:
        stem, ext = real.rsplit(".", 1)
        if stem and len(ext) <= 8:
            return stem
    return real
