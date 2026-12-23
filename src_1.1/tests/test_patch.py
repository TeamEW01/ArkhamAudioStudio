import os, sys, tempfile, shutil, hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp()); os.environ["ARKHAM_STUDIO_HOME"] = str(tmp / "data")
from tests.fakegame import make_wem, make_bank, make_wad
from aas import launcher, project, delta
from aas.common import Ctx
ctx = Ctx(log=lambda *a, **k: None); sha = lambda p: hashlib.sha1(Path(p).read_bytes()).hexdigest()

# a big-ish WAD so the patch is visibly smaller than the file
bank, _ = make_bank([make_wem(2000, 1, 22050, 1), make_wem(900, 1, 22050, 2)] + [make_wem(60000, 1, 22050, 10 + k) for k in range(6)])
def make_game(root):
    d = root / "BmGame" / "CookedPCConsole" / "English(US)"; d.mkdir(parents=True); make_wad(d / "Voice.wad", [(1, bank)], "aoac"); return root
authorPC, friendPC = make_game(tmp / "author" / "Batman Arkham City"), make_game(tmp / "friend" / "Batman Arkham City")
vo_a = authorPC / "BmGame" / "CookedPCConsole" / "English(US)" / "Voice.wad"
# author's mod = original with one sound replaced in place
d = tmp / "share" / "Who Laughs"; d.mkdir(parents=True); data = bytearray(vo_a.read_bytes()); i = data.find(b"RIFF"); data[i + 70:i + 870] = b"\x5A" * 800; (d / "Voice.wad").write_bytes(bytes(data))
launcher.add_mod_folder("city", d, ctx); mod = launcher.list_mods("city")[0]
pj = project.Project("city")

# ---- raw delta round trip
dl = tmp / "x.delta"; info = delta.make_delta(vo_a, mod.wads[0], dl, ctx)
print("wad", vo_a.stat().st_size, "-> delta", dl.stat().st_size, "bytes; changed", info["changed"])
assert dl.stat().st_size < vo_a.stat().st_size / 50 and 800 <= info["changed"] < 900
out = tmp / "rebuilt.wad"; delta.apply_delta(vo_a, dl, out, info["sha1"], ctx); assert sha(out) == sha(mod.wads[0])
bad = tmp / "other.wad"; shutil.copy(vo_a, bad); b = bytearray(bad.read_bytes()); b[5000:5010] = b"X" * 10; bad.write_bytes(bytes(b))
try: delta.apply_delta(bad, dl, tmp / "never.wad", info["sha1"], ctx); raise SystemExit("wrong base accepted!")
except delta.DeltaError as e: assert str(e) == "wrong_base" and not (tmp / "never.wad").exists()

# ---- export on the author's PC, import on a friend's PC (own library, own originals)
pk = tmp / "who.aaspatch"; r = launcher.export_patch("city", mod, authorPC, pj, pk, ctx); print("patch file", r)
assert pk.stat().st_size < vo_a.stat().st_size / 20
# works even while the mod is INSTALLED on the author's PC (original comes from the backup)
launcher.install("city", mod, authorPC, None, pj, ctx); assert sha(vo_a) == sha(mod.wads[0])
pk2 = tmp / "who2.aaspatch"; launcher.export_patch("city", mod, authorPC, pj, pk2, ctx)
shutil.rmtree(launcher.library_root("city")); launcher.library_root("city")           # friend: empty library
name = launcher.import_patch("city", pk2, friendPC, pj, ctx)
rebuilt = launcher.library_root("city") / name / "Voice.wad"; assert sha(rebuilt) == sha(mod.wads[0]) and name == "Who Laughs"
# friend's game files differ (other version) -> refused, nothing left behind
vo_f = friendPC / "BmGame" / "CookedPCConsole" / "English(US)" / "Voice.wad"; b = bytearray(vo_f.read_bytes()); b[0x1C + 4] ^= 0xFF; vo_f.write_bytes(bytes(b))
try: launcher.import_patch("city", pk2, friendPC, pj, ctx); raise SystemExit("accepted wrong game version")
except launcher.LauncherError as e: assert str(e) == "no_original"
assert [m.name for m in launcher.list_mods("city")] == ["Who Laughs"], "failed import must not leave a half-built mod"
launcher.uninstall("city", ctx)

# ---- method per game
assert launcher.default_method("city") == "replace" and launcher.default_method("origins") == launcher.default_method("knight") == "dlc"
print("PATCH TESTS PASSED")
