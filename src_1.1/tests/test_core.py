import os, sys, tempfile, shutil, struct, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = tempfile.mkdtemp()
os.environ["ARKHAM_STUDIO_HOME"] = tmp
from tests.fakegame import make_wem, make_bank, make_wad
from aas import wad, wem, project, builder, akbank, hashlist, importer, wwise
from aas.common import Ctx

logs = []
ctx = Ctx(log=lambda k, **kw: logs.append((k, kw)))

def scenario(fmt, game):
    gdir = Path(tmp) / f"g_{fmt}"; gdir.mkdir(exist_ok=True)
    # two banks with several wems, plus one junk file containing a stray 'WAVE'
    w1 = [make_wem(900, 1, 22050, 1), make_wem(1500, 2, 32000, 2), make_wem(700, 1, 32000, 3)]
    w2 = [make_wem(2000, 1, 32000, 4)]
    b1, o1 = make_bank(w1); b2, o2 = make_bank(w2)
    junk = b"xxxxWAVExxxxxxxx" + bytes(200)
    where = make_wad(gdir / "SFX_1.wad", [(0xAABBCCDD, b1), (0x11223344, b2), (0x55667788, junk)], fmt)
    # hashlist: real names for the first bank only (tab separated "hash\tname")
    (gdir / "hashlist.txt").write_text("AABBCCDD\tDLG_MAIN_NW_Penguin.bnk\n", "utf-8")
    p = project.Project(game)
    p.settings["hashlist"] = str(gdir / "hashlist.txt")
    # format auto detection
    best, val, _ = wad.detect_format(str(gdir / "SFX_1.wad"), "aoac" if fmt == "ak" else "ak")
    assert best == fmt and val == 1.0, (best, val)
    n = project.build_index(p, [str(gdir / "SFX_1.wad")], ctx)
    names = sorted(w.name for w in p.wems)
    assert n == 4, names
    assert "DLG_MAIN_NW_Penguin_1" in names and "DLG_MAIN_NW_Penguin_3" in names, names
    assert any(x.startswith("11223344_") for x in names)
    # ground truth: absolute offsets / sizes
    base1 = where[0xAABBCCDD][0]
    exp = {(base1 + o, s) for o, s in o1}
    got = {(w.offset, w.size) for w in p.wems if w.bank.startswith("DLG")}
    assert exp == got, (exp, got)
    w = p.by_name["DLG_MAIN_NW_Penguin_2"]; assert (w.ch, w.rate) == (2, 32000), w
    assert abs(w.dur - 3.0) < 0.01
    # search syntax
    assert len(list(p.search("nw_ penguin"))) == 3 and len(list(p.search("penguin -_2"))) == 2
    # ---- fake finished wems (smaller than original, padded)  -> build in copy mode
    for nm, shrink in (("DLG_MAIN_NW_Penguin_1", 300), ("DLG_MAIN_NW_Penguin_2", 100)):
        rec = p.by_name[nm]
        new = make_wem(rec.size - shrink, rec.ch, rec.rate, seed=99)
        (p.ready_dir / f"{nm}.wem").write_bytes(new + bytes(shrink))
    r = builder.build(p, "copy", "TestMod", ctx)
    assert r["ok"] == 2 and r["bad"] == 0, r
    out = Path(r["files"][0]); orig = (gdir / "SFX_1.wad").read_bytes(); mod = out.read_bytes()
    assert len(orig) == len(mod)
    diff = [i for i in range(len(orig)) if orig[i] != mod[i]]
    lo = min(p.by_name[n].offset for n in ("DLG_MAIN_NW_Penguin_1", "DLG_MAIN_NW_Penguin_2"))
    assert diff and min(diff) >= lo
    # the patched wad must still scan to identical names (BMS reimport numbering is stable)
    p2 = project.Project(game + "_chk") if False else None
    import mmap
    with open(out, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        h = wem.scan_region(mm, base1, base1 + where[0xAABBCCDD][1])
    assert [x.index for x in h] == [1, 2, 3], [x.index for x in h]
    assert h[0].size == 900 - 300 and h[1].size == 1500 - 100 and h[2].size == 700
    # ---- in-place mode with backup + restore
    shutil.copy(gdir / "SFX_1.wad", gdir / "inplace.wad")
    p.wads[0]["path"] = str(gdir / "inplace.wad")
    r = builder.build(p, "inplace", "x", ctx)
    assert p.backup_path(str(gdir / "inplace.wad")).exists()
    assert (gdir / "inplace.wad").read_bytes() == mod
    assert builder.restore(p, ctx) == 1
    assert (gdir / "inplace.wad").read_bytes() == orig
    # ---- akbank: bank holding the first 400 bytes of wem 1 (prefetch snippet)  + unrelated wem
    rec = p.by_name["DLG_MAIN_NW_Penguin_1"]
    orig_wem = make_wem(900, 1, 22050, 1)
    snippet = orig_wem[:400]
    ak, aoffs = make_bank([snippet, make_wem(500, 1, 32000, 77)])
    ak = b"UPKHEADER" + ak
    (p.dir / "akbank_in" / "DLG_MAIN_NW_Penguin.akbank").write_bytes(ak)
    res = akbank.patch_akbanks(p, p.dir / "akbank_in", p.dir / "akbank_out", ctx)
    assert res["patched"] == 1, res
    pa = (p.dir / "akbank_out" / "DLG_MAIN_NW_Penguin.akbank").read_bytes()
    newready = (p.ready_dir / "DLG_MAIN_NW_Penguin_1.wem").read_bytes()
    pos = ak.find(snippet)
    assert pa[pos:pos + 400] == newready[:400] and pa[:pos] == ak[:pos] and pa[pos + 400:] == ak[pos + 400:]
    # fallback path (not a parsable bank)
    (p.dir / "akbank_in" / "DLG_MAIN_NW_Penguin.akbank").write_bytes(b"\0" * 77 + orig_wem[:512] + b"\xAA" * 50)
    res = akbank.patch_akbanks(p, p.dir / "akbank_in", p.dir / "akbank_out", ctx)
    assert res["patched"] == 1, res
    return p

for fmt, game in (("aoac", "origins"), ("ak", "knight")):
    scenario(fmt, game)
    print("scenario", fmt, "OK")

# hashlist variants
hp = Path(tmp) / "h.txt"
hp.write_text("A1B2C3D4 Foo_Bar.bnk\nFoo_Baz.bnk\t0x0A0B0C0D\n# c\n", "utf-8")
h = hashlist.load(hp); assert h[0xA1B2C3D4] == "Foo_Bar.bnk" and h[0x0A0B0C0D] == "Foo_Baz.bnk", h
assert hashlist.bank_name("Foo_Bar.bnk") == "Foo_Bar" and hashlist.bank_name("noext") == "noext"
print("hashlist OK")

# collect_wems with the Wwise GUI suffix
d = Path(tmp) / "wout"; d.mkdir()
(d / "Bank_1_3F75BDB9.wem").write_bytes(b"x"); (d / "Bank_2.wem").write_bytes(b"y")
got = wwise.collect_wems([d], ["Bank_1", "Bank_2", "Bank_3"])
assert set(got) == {"Bank_1", "Bank_2"}
print("collect OK")
print("ALL CORE TESTS PASSED")
