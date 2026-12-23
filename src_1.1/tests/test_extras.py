import os, sys, tempfile, shutil, hashlib, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = tempfile.mkdtemp(); os.environ["ARKHAM_STUDIO_HOME"] = tmp
from tests.fakegame import make_wem, make_bank, make_wad
from aas import project, builder, pack, diagnostics, tools, common
from aas.common import Ctx
logs = []; ctx = Ctx(log=lambda k, **kw: logs.append(k))

b1, _ = make_bank([make_wem(900, 1, 22050, 1), make_wem(1500, 2, 32000, 2)])
w = Path(tmp) / "g" / "Audio.wad"; w.parent.mkdir(); make_wad(w, [(0xAA, b1)], "aoac")
orig_bytes = w.read_bytes()
p = project.Project("origins"); project.build_index(p, [str(w)], Ctx(log=lambda *a, **k: None))
n1, n2 = [x.name for x in p.wems]

# ---- game-update guard
assert project.check_wads(p) == []
for nm in (n1, n2):
    r = p.by_name[nm]; (p.ready_dir / f"{nm}.wem").write_bytes(make_wem(r.size - 100, r.ch, r.rate, 9) + bytes(100))
builder.build(p, "inplace", "x", ctx)                       # patches the game WAD in place (+backup)
assert project.check_wads(p) == [], "our own patching must NOT trigger the guard"
data = bytearray(w.read_bytes()); data[0x1C + 4] ^= 0xFF; w.write_bytes(bytes(data))      # simulate a game update (table changed)
assert project.check_wads(p) == [("Audio.wad", "table")]
w.write_bytes(w.read_bytes() + b"x"); assert project.check_wads(p) == [("Audio.wad", "size")]
os.remove(w); assert project.check_wads(p) == [("Audio.wad", "missing")]
w.write_bytes(orig_bytes[:0] or builder_orig) if False else None
builder.restore(p, ctx); assert project.check_wads(p) == [], project.check_wads(p)         # restored original is accepted again
assert w.read_bytes() == orig_bytes
print("guard OK")

# ---- revert a single sound (installed WAD + removed from ready list)
builder.build(p, "inplace", "x", ctx)
patched = w.read_bytes(); assert patched != orig_bytes
rv, rm = builder.revert(p, [n1], ctx)
after = w.read_bytes(); r1, r2 = p.by_name[n1], p.by_name[n2]
assert (rv, rm) == (1, 1)
assert after[r1.offset:r1.offset + r1.size] == orig_bytes[r1.offset:r1.offset + r1.size]          # sound 1 original again
assert after[r2.offset:r2.offset + r2.size] == patched[r2.offset:r2.offset + r2.size] != orig_bytes[r2.offset:r2.offset + r2.size]  # sound 2 still modded
assert not (p.ready_dir / f"{n1}.wem").exists() and (p.ready_dir / f"{n2}.wem").exists()
print("revert OK")

# ---- mod pack round trip + safety checks
out = Path(tmp) / "my.aaspack"
assert pack.export_pack(p, out, "TestMod", ctx) == 1
with zipfile.ZipFile(out) as z: assert set(z.namelist()) == {"manifest.json", f"wems/{n2}.wem"} and len(z.read(f"wems/{n2}.wem")) == r2.size
mod_bytes = (p.ready_dir / f"{n2}.wem").read_bytes(); (p.ready_dir / f"{n2}.wem").unlink()
ok, bad, name = pack.import_pack(p, out, ctx); assert (ok, bad, name) == (1, 0, "TestMod")
assert (p.ready_dir / f"{n2}.wem").read_bytes() == mod_bytes
# a receiver whose game files differ (different original audio) must be refused per sound
with zipfile.ZipFile(out) as z: man = z.read("manifest.json")
import json
m = json.loads(man); m["sounds"][0]["orig_sha1"] = "0" * 40
bad_pack = Path(tmp) / "bad.aaspack"
with zipfile.ZipFile(bad_pack, "w") as z: z.writestr("manifest.json", json.dumps(m)); z.writestr(f"wems/{n2}.wem", mod_bytes)
ok, bad, _ = pack.import_pack(p, bad_pack, ctx); assert (ok, bad) == (0, 1)
m["game"] = "knight"; wrong = Path(tmp) / "wrong.aaspack"
with zipfile.ZipFile(wrong, "w") as z: z.writestr("manifest.json", json.dumps(m))
try: pack.import_pack(p, wrong, ctx); raise SystemExit("should fail")
except pack.PackError as e: assert str(e).startswith("wrong_game")
print("pack OK")

# ---- diagnostics + logs
tools.run([sys.executable, "-c", "print('hello from a tool')"])
common.append_log("session_test.log", "a line")
rep = diagnostics.build_report(p, {"mode": "auto"}, ["log line 1", "log line 2"])
assert "hello from a tool" in rep and "Audio.wad" in rep and "log line 2" in rep and "NOT FOUND" in rep and str(Path.home()) not in rep
assert (common.log_dir() / "session_test.log").exists()
print("diagnostics OK"); print("EXTRAS TESTS PASSED")
