"""External helpers: vgmstream (wem -> wav), ffmpeg (optional), Wwise console. Download + discovery."""
from __future__ import annotations
import collections, glob, os, re, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path

from .common import tools_dir, Ctx

EXE = ".exe" if os.name == "nt" else ""
VGMSTREAM_URL = "https://github.com/vgmstream/vgmstream/releases/latest/download/vgmstream-win64.zip"


HISTORY: collections.deque = collections.deque(maxlen=60)   # last external commands, for the diagnostics report


def run(cmd, timeout=None, cwd=None):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cmd = [str(c) for c in cmd]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                           timeout=timeout, cwd=cwd, creationflags=flags)
    except Exception as ex:
        HISTORY.append((time.strftime("%H:%M:%S"), cmd, -1, f"EXCEPTION {ex!r}"))
        raise
    out = (p.stdout or "") + (p.stderr or "")
    HISTORY.append((time.strftime("%H:%M:%S"), cmd, p.returncode, out[-1500:]))
    return p.returncode, out


def _find(name: str, sub: str, override: str = "") -> str | None:
    if override and Path(override).is_file():
        return override
    for p in (tools_dir() / sub / (name + EXE), tools_dir() / sub / "bin" / (name + EXE)):
        if p.is_file():
            return str(p)
    for p in glob.glob(str(tools_dir() / sub / "**" / (name + EXE)), recursive=True):
        return p
    return shutil.which(name)


def find_vgmstream(override=""): return _find("vgmstream-cli", "vgmstream", override)
def find_ffmpeg(override=""):    return _find("ffmpeg", "ffmpeg", override)


CONSOLE, CLI = "WwiseConsole.exe", "WwiseCLI.exe"        # CLI = Wwise before 2019.2 (e.g. 2018.1.11): legacy syntax, cannot create projects


def is_legacy(path) -> bool:
    return bool(path) and Path(path).name.lower() == CLI.lower()


def _wver(p: str):
    m = re.search(r"Wwise\D*([\d.]+)", p)
    return tuple(int(x) for x in re.findall(r"\d+", m.group(1))) if m else (0,)


def wwise_matches(path, want: str) -> bool | None:
    """Compare major.minor of the install path with the wanted version. None = path does not tell."""
    have = _wver(str(path))
    if len(have) < 2:
        return None
    return have[:2] == tuple(int(x) for x in want.split(".")[:2])


def find_wwise(override="", want="") -> str | None:
    """A browsed path wins. Otherwise the install matching `want`, else the newest WwiseConsole.exe / WwiseCLI.exe."""
    if override:
        r = resolve_wwise(override)
        if r:
            return r
    roots = [os.environ.get("WWISEROOT")]
    for pf in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), r"C:\Program Files (x86)", r"C:\Program Files"):
        if pf:
            roots += glob.glob(os.path.join(pf, "Audiokinetic", "Wwise*"))
    for d in "DEFG":
        roots += glob.glob(d + r":\Audiokinetic\Wwise*") + glob.glob(d + r":\Program Files*\Audiokinetic\Wwise*")
    consoles, clis = [], []
    for r in filter(None, roots):
        for arch in ("x64", "Win32"):
            for exe, bucket in ((CONSOLE, consoles), (CLI, clis)):
                p = os.path.join(r, "Authoring", arch, "Release", "bin", exe)
                if os.path.isfile(p):
                    bucket.append(p)
    if want:
        hits = [p for p in consoles + clis if wwise_matches(p, want)]
        if hits:
            return max(hits, key=_wver)
    for bucket in (consoles, clis):
        if bucket:
            bucket.sort(key=_wver, reverse=True)
            return bucket[0]
    return None


def resolve_wwise(path: str) -> str | None:
    """Accepts WwiseConsole.exe / WwiseCLI.exe, Wwise.exe (the GUI!), or any folder inside a Wwise install."""
    if not path:
        return None
    pth = Path(path)
    if pth.is_file() and pth.name.lower() in (CONSOLE.lower(), CLI.lower()):
        return str(pth)
    start = pth.parent if pth.is_file() else pth
    for exe in (CONSOLE, CLI):                               # modern tool first
        for base in [start] + list(start.parents)[:6]:
            for sub in ("", "Authoring/x64/Release/bin", "Authoring/Win32/Release/bin", "x64/Release/bin"):
                c = base / sub / exe
                if c.is_file():
                    return str(c)
            if base.is_dir() and (base / "Authoring").is_dir():
                hit = next((str(x) for x in (base / "Authoring").rglob(exe)), None)
                if hit:
                    return hit
    if start.is_dir():                                       # e.g. the 'Audiokinetic' folder holding several Wwise versions
        kids = sorted((c for c in start.glob("Wwise*") if c.is_dir()), key=lambda c: _wver(str(c)), reverse=True)
        found = [r for r in (resolve_wwise(str(k)) for k in kids) if r]
        for f in found:
            if not is_legacy(f):
                return f
        return found[0] if found else None
    return None


def download(url: str, dest: Path, ctx: Ctx):
    req = urllib.request.Request(url, headers={"User-Agent": "ArkhamAudioStudio"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            ctx.check()
            b = r.read(1 << 16)
            if not b:
                break
            f.write(b)
            done += len(b)
            ctx.progress(done, total or done, dest.name)


def install_vgmstream(ctx: Ctx) -> str | None:
    dst = tools_dir() / "vgmstream"
    dst.mkdir(exist_ok=True)
    z = dst / "vgmstream.zip"
    ctx.log("log_downloading", what="vgmstream")
    download(VGMSTREAM_URL, z, ctx)
    with zipfile.ZipFile(z) as zf:
        zf.extractall(dst)
    z.unlink(missing_ok=True)
    return find_vgmstream()


def wem_to_wav(vgm: str, wem: Path, wav: Path):
    """Decode with vgmstream (-i: ignore loops so we get the plain stream)."""
    wav.parent.mkdir(parents=True, exist_ok=True)
    rc, out = run([vgm, "-i", "-o", wav, wem], timeout=120)
    if rc != 0 or not wav.exists():
        raise RuntimeError(out.strip()[-400:] or "vgmstream failed")
