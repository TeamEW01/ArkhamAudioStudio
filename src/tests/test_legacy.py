import os, sys, tempfile, struct, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp()); os.environ["ARKHAM_STUDIO_HOME"] = str(tmp / "data")
from aas import tools, wwise, audio
from aas.common import Ctx

# ---- discovery: GUI exe / folder resolve to the right command-line tool; 2018 install has only WwiseCLI.exe
r18 = tmp / "Audiokinetic" / "Wwise 2018.1.11.6972"; b18 = r18 / "Authoring" / "x64" / "Release" / "bin"; b18.mkdir(parents=True)
(b18 / "Wwise.exe").write_bytes(b"x"); (b18 / "WwiseCLI.exe").write_bytes(b"x")
assert tools.resolve_wwise(str(b18 / "Wwise.exe")) == str(b18 / "WwiseCLI.exe") and tools.resolve_wwise(str(r18)) == str(b18 / "WwiseCLI.exe")
assert tools.find_wwise(str(r18)) == str(b18 / "WwiseCLI.exe") and tools.is_legacy(b18 / "WwiseCLI.exe")
r24 = tmp / "Audiokinetic" / "Wwise 2024.1.3.8749"; b24 = r24 / "Authoring" / "x64" / "Release" / "bin"; b24.mkdir(parents=True)
(b24 / "WwiseConsole.exe").write_bytes(b"x")
assert tools.resolve_wwise(str(tmp / "Audiokinetic")) in (str(b24 / "WwiseConsole.exe"),), "modern tool must win when both are installed"
assert not tools.is_legacy(b24 / "WwiseConsole.exe")
print("discovery OK")

# ---- legacy: no project -> clear error; with the user's own project -> old single-dash command line
w = wwise.Wwise(str(b18 / "WwiseCLI.exe"), tmp / "work")
try: w.ensure_project(Ctx(log=lambda *a, **k: None)); raise SystemExit("legacy must demand a project")
except wwise.WwiseError as e: assert str(e) == "legacy_needs_project"
proj = tmp / "MyProj" / "MyProj.wproj"; (proj.parent / "Conversion Settings").mkdir(parents=True); proj.write_text("<WwiseDocument/>")
(proj.parent / "Conversion Settings" / "Default Work Unit.wwu").write_text(
    '<Conversion Name="Vorbis Quality High" ID="{1}"/><Conversion Name="Vorbis Quality Medium" ID="{2}"/><Conversion Name="Vorbis Quality Low" ID="{3}"/>')
w = wwise.Wwise(str(b18 / "WwiseCLI.exe"), tmp / "work", proj); w.ensure_project(Ctx(log=lambda *a, **k: None))
assert w.legacy and w.proj == proj and w.quality_map() == {"high": "Vorbis Quality High", "medium": "Vorbis Quality Medium", "low": "Vorbis Quality Low"}
src = tmp / "src"; src.mkdir(); audio.make_test_tone(src / "snd.wav")
calls = []
def fake_run(cmd, timeout=None, cwd=None):
    cmd = [str(c) for c in cmd]; calls.append(cmd)
    # behave like the REAL Wwise 2018.1.11: unknown flags are reported but the process still "completes successfully"
    if "-ExternalSourcesInputFile" in cmd or "-ExternalSourcesOutputPath" in cmd or "-ExternalSourcesOutput" not in cmd:
        return 0, "Unknown command-line argument: ExternalSourcesInputFile\nProcess completed successfully."
    out = Path(cmd[cmd.index("-ExternalSourcesOutput") + 1]); (out / "Windows").mkdir(parents=True, exist_ok=True)
    (out / "Windows" / "snd_3F75BDB9.wem").write_bytes(b"RIFFxxxxWAVE")       # GUI-style suffix
    return 0, "ok"
tools.run = fake_run
got = w.convert(src, ["snd"], "Vorbis Quality Medium", tmp / "out", Ctx(log=lambda *a, **k: None))
assert "snd" in got and len(calls) == 1, calls
print("1st:", " ".join(Path(c).name if i == 0 else c for i, c in enumerate(calls[0]))[:150])
c0 = calls[0]; assert c0[2] == "-ConvertExternalSources" and c0[3] == "Windows" and c0[4].endswith("list.wsources") and c0[5] == "-ExternalSourcesOutput"
assert "-ExternalSourcesInputFile" not in c0 and "-ExternalSourcesOutputPath" not in c0 and "--output" not in c0
ws = (tmp / "work" / "wwise" / "list.wsources") if (tmp / "work" / "wwise" / "list.wsources").exists() else src.parent / "list.wsources"
assert 'Conversion="Vorbis Quality Medium"' in ws.read_text()
# all variants fail -> an error that contains the commands and Wwise's output (for the diagnostics report)
tools.run = lambda cmd, timeout=None, cwd=None: (1, "boom from wwise")
try: w.convert(src, ["snd2"], "Vorbis Quality Medium", tmp / "out2", Ctx(log=lambda *a, **k: None)); raise SystemExit("should fail")
except wwise.WwiseError as e: assert "WwiseCLI.exe produced no .wem" in str(e) and "boom from wwise" in str(e) and "-ConvertExternalSources" in str(e)
# modern console keeps its own syntax
tools.run = lambda cmd, timeout=None, cwd=None: (calls.append([str(c) for c in cmd]) or (1, "x"))
wm = wwise.Wwise(str(b24 / "WwiseConsole.exe"), tmp / "work2"); calls.clear()
try: wm.convert(src, ["snd"], "Vorbis Quality Medium", tmp / "out3", Ctx(log=lambda *a, **k: None))
except wwise.WwiseError: pass
assert calls and calls[0][1] == "convert-external-source" and "--source-file" in calls[0]
print("LEGACY WWISE TESTS PASSED")
