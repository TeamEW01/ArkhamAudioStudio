"""Drives WwiseConsole.exe (the official command line of Wwise) to turn WAV into game-ready WEM.

Uses 'convert-external-source' with a generated .wsources list, so no Wwise GUI work is needed.
"""
from __future__ import annotations
import re, shutil, time
from pathlib import Path
from xml.sax.saxutils import quoteattr

from . import tools
from .common import Ctx


class WwiseError(Exception):
    pass


def collect_wems(dirs, names, since=0.0) -> dict[str, Path]:
    """Map wanted names -> wem files. Accepts the '_3F75BDB9' suffix Wwise's GUI adds (guide step 3)."""
    wanted = {n.lower(): n for n in names}
    exact, stripped = {}, {}
    suffix = re.compile(r"^(.*)_[0-9A-Fa-f]{8}$")
    for d in dirs:
        d = Path(d)
        if not d.exists():
            continue
        for p in d.rglob("*.wem"):
            try:
                if p.stat().st_mtime < since:
                    continue
            except OSError:
                continue
            s = p.stem.lower()
            if s in wanted:
                exact[wanted[s]] = p
            else:
                m = suffix.match(s)
                if m and m.group(1) in wanted:
                    stripped[wanted[m.group(1)]] = p
    stripped.update(exact)
    return stripped


class Wwise:
    def __init__(self, console: str, work: Path, project=None):
        self.console = console
        self.legacy = tools.is_legacy(console)            # WwiseCLI.exe (Wwise < 2019.2): old syntax, cannot create projects
        self.work = Path(work)
        self.proj = Path(project) if (self.legacy and project) else self.work / "AAS_Project" / "AAS_Project.wproj"
        self._convs: list[str] | None = None

    def ensure_project(self, ctx: Ctx):
        if self.legacy:
            if not self.proj.is_file() or self.proj.suffix.lower() != ".wproj":
                raise WwiseError("legacy_needs_project")
            return
        if self.proj.exists():
            return
        self.proj.parent.parent.mkdir(parents=True, exist_ok=True)
        ctx.log("log_wwise_project")
        last = ""
        for extra in (["--platform", "Windows"], []):
            rc, out = tools.run([self.console, "create-new-project", self.proj, *extra], timeout=600)
            last = out
            if self.proj.exists():
                return
        raise WwiseError("create-new-project failed:\n" + last[-800:])

    def conversions(self) -> list[str]:
        """Names of the Conversion Settings that exist in the project (Vorbis Quality ...)."""
        if self._convs is None:
            names = []
            for f in (self.proj.parent / "Conversion Settings").glob("*.wwu"):
                names += re.findall(r'<Conversion\s+Name="([^"]+)"', f.read_text("utf-8", "replace"))
            self._convs = names
        return self._convs

    def quality_map(self) -> dict[str, str]:
        """key -> Conversion Settings name, only Vorbis ones that exist in the project."""
        have = self.conversions()
        out = {}
        for key, default in (("high", "Vorbis Quality High"), ("medium", "Vorbis Quality Medium"),
                             ("low", "Vorbis Quality Low"), ("lowest", "Vorbis Quality Lowest")):
            hit = next((n for n in have if "vorbis" in n.lower() and n.lower().endswith(key)), None)
            if hit:
                out[key] = hit
            elif not have and key != "lowest":
                out[key] = default
        return out

    def convert(self, src_dir: Path, names: list[str], conv, out_dir: Path, ctx: Ctx) -> dict[str, Path]:
        src_dir, out_dir = Path(src_dir), Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        ws = src_dir.parent / "list.wsources"
        lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 f'<ExternalSourcesList SchemaVersion="1" Root={quoteattr(str(src_dir))}>']
        for n in names:
            lines.append(f'    <Source Path={quoteattr(n + ".wav")} Conversion={quoteattr(conv[n] if isinstance(conv, dict) else conv)}/>')
        lines.append("</ExternalSourcesList>")
        ws.write_text("\n".join(lines), "utf-8")
        t0 = time.time() - 2
        if self.legacy:
            # WwiseCLI.exe (Wwise < 2019.2). Syntax confirmed from Audiokinetic's own Q&A and working modding batch files, and from a real
            # Wwise 2018.1.11 log that REJECTED -ExternalSourcesInputFile / -ExternalSourcesOutputPath ("Unknown command-line argument"):
            #   -ConvertExternalSources [Platform] <list.wsources>  -ExternalSourcesOutput <folder>
            variants = [[self.console, self.proj, "-ConvertExternalSources", "Windows", ws, "-ExternalSourcesOutput", out_dir],
                        [self.console, self.proj, "-ConvertExternalSources", ws, "-ExternalSourcesOutput", out_dir]]
        else:
            variants = [[self.console, "convert-external-source", self.proj, "--source-file", ws, "--output", out_dir]]
        report = []
        for cmd in variants:
            rc, out = tools.run(cmd, timeout=1800)
            ctx.log("log_wwise_out", text=out.strip()[-600:])
            got = collect_wems([out_dir, self.proj.parent], names, since=t0)
            if got:
                return got
            report.append(f"Command: {' '.join(str(c) for c in cmd[1:])}\nReturn code {rc}. Output:\n{out.strip()[-900:]}")
        raise WwiseError(f"{Path(self.console).name} produced no .wem files.\n" + "\n---\n".join(report))


def self_test(console: str, work: Path, ctx: Ctx, project=None) -> tuple[bool, str]:
    """Convert a 1 s tone; used by the 'Test Wwise' button."""
    from . import audio
    try:
        w = Wwise(console, work / "wwise", project)
        w.ensure_project(ctx)
        d = work / "wwise_test"
        shutil.rmtree(d, ignore_errors=True)
        (d / "src").mkdir(parents=True)
        audio.make_test_tone(d / "src" / "tone.wav")
        q = w.quality_map()
        got = w.convert(d / "src", ["tone"], next(iter(q.values())), d / "out", ctx)
        if "tone" in got:
            return True, f"{got['tone'].stat().st_size} bytes; conversions: {', '.join(w.conversions()) or '?'}"
        return False, "no wem produced"
    except Exception as ex:
        return False, str(ex)
