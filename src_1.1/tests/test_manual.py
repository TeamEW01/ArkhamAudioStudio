import os, sys, tempfile, struct, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = tempfile.mkdtemp(); os.environ["ARKHAM_STUDIO_HOME"] = tmp
from tests.fakegame import make_wem, make_bank, make_wad
from aas import project, importer, audio, tools
from aas.common import Ctx

# --- resolve: GUI exe / install folder -> WwiseConsole.exe
root = Path(tmp) / "Audiokinetic" / "Wwise 2024.1.3.8749"
b = root / "Authoring" / "x64" / "Release" / "bin"; b.mkdir(parents=True)
(b / "Wwise.exe").write_bytes(b"x"); (b / "WwiseConsole.exe").write_bytes(b"x")
assert tools.resolve_wwise(str(b / "Wwise.exe")) == str(b / "WwiseConsole.exe")
assert tools.resolve_wwise(str(root)) == str(b / "WwiseConsole.exe")
assert tools.resolve_wwise(str(Path(tmp) / "nothing.exe")) is None
assert tools.find_wwise(str(b / "Wwise.exe")) == str(b / "WwiseConsole.exe")
print("resolve OK")

# --- manual mode: user's Wwise project writes <name>_<HEX>.wem into .cache
bank, _ = make_bank([make_wem(30000, 1, 32000, 1)]); make_wad(Path(tmp) / "a.wad", [(1, bank)], "aoac")
p = project.Project("origins")
project.build_index(p, [str(Path(tmp) / "a.wad")], Ctx(log=lambda *a, **k: None))
name = p.wems[0].name
src = p.my_dir / f"{name}.wav"; audio.make_test_tone(src, 1.0, 44100)
proj = Path(tmp) / "MyWwiseProject"; cache = proj / ".cache" / "Windows" / "SFX"; cache.mkdir(parents=True)

def ask(info):
    for w in Path(info["src"]).glob("*.wav"):            # emulate Wwise conversion into .cache with ID suffix
        data = zlib.compress(w.read_bytes()[44:], 9)
        body = b"WAVE" + b"fmt " + struct.pack("<I", 18) + bytes(18) + b"data" + struct.pack("<I", len(data)) + data
        (cache / f"{w.stem}_3F75BDB9.wem").write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    return str(proj)
logs = []
ctx = Ctx(log=lambda k, **kw: logs.append((k, kw)), ask_manual=ask)
items = importer.run_import(p, {name: src}, dict(mode="manual", ffmpeg=""), ctx)
print(items[0].status, items[0].cfg, [l for l in logs if l[0] == "log_manual_found"])
assert items[0].status == "ok"
# stale file from an older run must NOT be picked up
for f in cache.glob("*.wem"): os.utime(f, (1, 1))
def ask2(info): return str(proj)
ctx2 = Ctx(log=lambda *a, **k: None, ask_manual=ask2)
items = importer.run_import(p, {name: src}, dict(mode="manual", ffmpeg=""), ctx2)
assert items[0].status == "fail", items[0]
print("MANUAL TESTS PASSED")
