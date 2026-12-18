import os, sys, tempfile, zipfile, shutil, hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp()); os.environ["ARKHAM_STUDIO_HOME"] = str(tmp / "data")
from tests.fakegame import make_wem, make_bank, make_wad
from aas import launcher, project, builder, common
from aas.common import Ctx
logs = []; ctx = Ctx(log=lambda k, **kw: logs.append(k))
sha = lambda p: hashlib.sha1(Path(p).read_bytes()).hexdigest()

# game folder with two WADs (one in a language sub-folder) + a decoy with the same name but another table
game = tmp / "steamapps" / "common" / "Batman Arkham City GOTY"; (game / "BmGame" / "CookedPCConsole" / "English(US)").mkdir(parents=True); (game / "BmGame" / "CookedPCConsole" / "SFX").mkdir(parents=True)
bV, _ = make_bank([make_wem(2000, 1, 22050, 1), make_wem(1000, 1, 22050, 2)]); bM, _ = make_bank([make_wem(3000, 2, 32000, 3)])
make_wad(game / "BmGame" / "CookedPCConsole" / "English(US)" / "Voice.wad", [(1, bV)], "aoac")
make_wad(game / "BmGame" / "CookedPCConsole" / "SFX" / "Music.wad", [(2, bM)], "aoac")
orig = {p.name: sha(p) for p in game.rglob("*.wad")}
proj = project.Project("city")

def make_mod(name, wadname, rel=""):
    """A mod = the original WAD with a wem patched in place (same size, same table) - exactly what the builder makes."""
    src = next(game.rglob(wadname)); d = tmp / "share" / name / rel; d.mkdir(parents=True)
    data = bytearray(src.read_bytes()); i = data.find(b"RIFF"); data[i + 60:i + 90] = b"\xAB" * 30; (d / wadname).write_bytes(bytes(data))
    return tmp / "share" / name
modA, modB = make_mod("Mod A (voice)", "Voice.wad"), make_mod("Mod B (music)", "Music.wad", "BmGame/CookedPCConsole/SFX")
# incompatible mod: other game version (different table)
bad = tmp / "share" / "Wrong Version"; bad.mkdir(); b2, _ = make_bank([make_wem(500, 1, 22050, 9)]); make_wad(bad / "Voice.wad", [(1, b2), (2, b2)], "aoac")

# ---- library
assert launcher.classify_folder(modA) == "mod" and launcher.classify_folder(tmp / "share") == "collection"
launcher.add_mod_folder("city", modA, ctx); launcher.add_mod_folder("city", modB, ctx); launcher.add_mod_folder("city", bad, ctx)
launcher.add_mod_folder("city", modA, ctx)                                       # duplicate gets a unique name
names = [m.name for m in launcher.list_mods("city")]; print(names)
assert names == ["Mod A (voice)", "Mod A (voice) (2)", "Mod B (music)", "Wrong Version"]
assert launcher.library_root("city").parent.name == "audio_mods" and launcher.library_root("city").name == "Batman Arkham City"
zp = tmp / "pack.zip"
with zipfile.ZipFile(zp, "w") as z: z.write(modA / "Voice.wad", "Zip Mod/Voice.wad")
assert launcher.add_mod_zip("city", zp, ctx) == ["Zip Mod"]
evil = tmp / "evil.zip"
with zipfile.ZipFile(evil, "w") as z: z.writestr("../../evil.txt", "x")
try: launcher.add_mod_zip("city", evil, ctx); raise SystemExit("zip slip not blocked")
except launcher.LauncherError as e: assert str(e) == "unsafe_zip"
mods = {m.name: m for m in launcher.list_mods("city")}

# ---- compatibility
chk = launcher.check_mod(mods["Mod A (voice)"], game, "aoac"); assert [c.status for c in chk] == ["ok"] and chk[0].targets[0].name == "Voice.wad"
assert [c.status for c in launcher.check_mod(mods["Mod B (music)"], game, "aoac")] == ["ok"]
assert [c.status for c in launcher.check_mod(mods["Wrong Version"], game, "aoac")] == ["mismatch"]
try: launcher.install("city", mods["Wrong Version"], game, "replace", proj, ctx); raise SystemExit("installed incompatible mod!")
except launcher.LauncherError as e: assert str(e) == "incompatible"
assert {p.name: sha(p) for p in game.rglob("*.wad")} == orig, "refused install must not touch the game"

# ---- install A, then B (A must be uninstalled first), then uninstall
st = launcher.install("city", mods["Mod A (voice)"], game, "replace", proj, ctx)
vo = game / "BmGame" / "CookedPCConsole" / "English(US)" / "Voice.wad"
assert sha(vo) == sha(mods["Mod A (voice)"].wads[0]) and sha(vo) != orig["Voice.wad"] and launcher.active("city")["mod"] == "Mod A (voice)"
assert not list(game.rglob("*.aas_tmp"))
st = launcher.install("city", mods["Mod B (music)"], game, "replace", proj, ctx)
assert sha(vo) == orig["Voice.wad"], "A must be restored when B is installed"
assert sha(game / "BmGame" / "CookedPCConsole" / "SFX" / "Music.wad") != orig["Music.wad"] and launcher.active("city")["mod"] == "Mod B (music)"
assert launcher.uninstall("city", ctx) == 1 and launcher.active("city") is None
assert {p.name: sha(p) for p in game.rglob("*.wad")} == orig, "uninstall must restore the originals exactly"
assert not list(launcher._backup_dir("city").glob("*"))
print("install/uninstall OK")

# ---- a crash in the middle is repairable (backups + sidecars)
launcher.install("city", mods["Mod A (voice)"], game, "replace", proj, ctx)
launcher._state_path("city").unlink()                                              # state lost
assert launcher.repair("city", ctx) == 1 and sha(vo) == orig["Voice.wad"]
# builder's in-place backup is honoured as the true original
launcher.install("city", mods["Mod A (voice)"], game, "replace", proj, ctx); launcher.uninstall("city", ctx)

# ---- per-game install rules (arkham_audio_wad_paths-v3): City = overwrite only; Origins/Knight = z_ DLC override
assert launcher.default_method("city") == "replace" and launcher.default_method("origins") == launcher.default_method("knight") == "dlc"
try: launcher.install("city", mods["Mod A (voice)"], game, "dlc", proj, ctx); raise SystemExit("City must refuse DLC method")
except launcher.LauncherError as e: assert str(e) == "dlc_not_supported"
assert sha(vo) == orig["Voice.wad"]
for g in ("knight", "origins"):
    gdir = tmp / f"{g}_game"; shutil.copytree(game, gdir)                        # a game install with the same WAD layout
    dlcdir = gdir / ("SinglePlayer" if g == "origins" else "") / "DLC"
    official = dlcdir / "277830"; official.mkdir(parents=True); (official / "keep.txt").write_text("official dlc")
    pj = project.Project(g)
    launcher.add_mod_folder(g, modA, ctx); mod = {m.name: m for m in launcher.list_mods(g)}["Mod A (voice)"]
    vo2 = gdir / "BmGame" / "CookedPCConsole" / "English(US)" / "Voice.wad"; o2 = sha(vo2)
    st = launcher.install(g, mod, gdir, None, pj, ctx)                           # method=None -> default for the game
    root = official if g == "origins" else dlcdir / "z_Mod_A_voice"              # Origins -> INTO 277830 ; Knight -> own z_ folder
    dst = root / "Content" / "BmGame" / "CookedPCConsole" / "English(US)" / "Voice.wad"
    print(g, "->", dst.relative_to(gdir).as_posix())
    assert st["method"] == "dlc" and dst.exists() and sha(dst) == sha(mod.wads[0])
    assert sha(vo2) == o2, "base game file must stay untouched"
    assert dst.parent.name == "English(US)" and dst.parent.parent.name == "CookedPCConsole", "no extra subfolders"
    assert [c.status for c in launcher.check_mod(mod, gdir, "aoac")] == ["ok"], "our DLC copy must not confuse matching"
    launcher.uninstall(g, ctx)
    assert (official / "keep.txt").exists(), "official DLC content must survive"
    assert not dst.exists() and not (root / "Content").exists(), "our file and the folders WE created are gone"
    assert (official.exists() if g == "origins" else not root.exists()) and sha(vo2) == o2 and launcher.active(g) is None
    if g == "origins":
        # a same-name file already inside 277830 (e.g. another mod / official content) is kept and restored
        dst.parent.mkdir(parents=True); dst.write_bytes(b"PRE-EXISTING OFFICIAL FILE")
        launcher.install(g, mod, gdir, None, pj, ctx); assert sha(dst) == sha(mod.wads[0])
        launcher.uninstall(g, ctx); assert dst.read_bytes() == b"PRE-EXISTING OFFICIAL FILE", "pre-existing file must be restored"
        assert not list(launcher._backup_dir(g).glob("*"))
        # crash / lost state is repairable for DLC files too
        launcher.install(g, mod, gdir, None, pj, ctx); launcher._state_path(g).unlink()
        assert launcher.repair(g, ctx) == 1 and dst.read_bytes() == b"PRE-EXISTING OFFICIAL FILE"
        dst.unlink(); shutil.rmtree(root / "Content")
# Origins fallback: direct replace with backup (explicit method)
go = tmp / 'origins_game2'; shutil.copytree(game, go); po = project.Project('origins'); launcher.add_mod_folder('origins', modA, ctx)
mo = {m.name: m for m in launcher.list_mods('origins')}['Mod A (voice)']; vo3 = go / 'BmGame' / 'CookedPCConsole' / 'English(US)' / 'Voice.wad'; o3 = sha(vo3)
st = launcher.install('origins', mo, go, 'replace', po, ctx); assert st['method'] == 'replace' and sha(vo3) != o3
launcher.uninstall('origins', ctx); assert sha(vo3) == o3
# unknown layout (no BmGame / CookedPCConsole in the path) is reported, not guessed
from aas import builder
try: builder.dlc_dest("knight", "C:/x/y/Voice.wad", "C:/x", "m"); raise SystemExit("should fail")
except ValueError: pass
assert builder.dlc_root("origins", "C:/g", "Batman Who Laughs").as_posix().endswith("g/SinglePlayer/DLC/277830")
assert builder.dlc_root("knight", "C:/g", "Batman Who Laughs").as_posix().endswith("g/DLC/z_Batman_Who_Laughs")
# ---- play without steam/exe
assert launcher.play("city", tmp / "data") == "none"
launcher.delete_mod("city", "Zip Mod"); assert "Zip Mod" not in [m.name for m in launcher.list_mods("city")]
print("LAUNCHER TESTS PASSED")
