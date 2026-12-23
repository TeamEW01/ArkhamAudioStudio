import os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = tempfile.mkdtemp(); os.environ["ARKHAM_STUDIO_HOME"] = tmp
from PIL import ImageGrab
from tests.fakegame import make_wem, make_bank, make_wad
from aas import gui, project, i18n
from aas.common import Ctx

# fake game folder with a wad
g = Path(tmp) / "Batman Arkham Origins" / "CookedPCConsole"; g.mkdir(parents=True)
banks = []
for k in range(40):
    b, _ = make_bank([make_wem(1200 + k * 7, 1, 32000, k), make_wem(900, 1, 22050, k + 100)])
    banks.append((0x1000 + k, b))
make_wad(g / "Audio.wad", banks, "aoac")
(Path(tmp) / "hashlist.txt").write_text("".join(f"{0x1000+k:08X}\tDLG_MAIN_{'NW' if k%2 else 'BM'}_Line{k}.bnk\n" for k in range(40)))

app = gui.App()
app.update()
out = Path(sys.argv[1]); out.mkdir(exist_ok=True)
def shot(name):
    app.update(); app.update_idletasks(); time.sleep(0.3); app.update()
    x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ["DISPLAY"]).save(out / f"{name}.png")
def wait():
    t0 = time.time()
    while app.busy and time.time() - t0 < 60:
        app.update(); time.sleep(0.05)
    app.update()
app.repaint(); shot("1_start")
app.pick_game("origins"); app.update()
app.proj.settings["hashlist"] = str(Path(tmp) / "hashlist.txt"); app.proj.settings["game_dir"] = str(g.parent)
app.goto("tools"); shot("2_tools")
app.goto("scan"); app.add_wads_direct = None
app.add_wad_row(str(g / "Audio.wad"), True); app.update()
app.do_scan(); wait(); app.update(); shot("3_scan")
app.goto("find"); app.filter_var.set("nw_ -line1"); app.refresh_find(); shot("4_find")
app.goto("import"); shot("5_import")
app.goto("build"); shot("6_build")
app.goto("cutscene"); shot("7_cutscene")
i18n.set_lang("ja"); app.build_ui(); app.goto("find"); shot("8_find_ja")
i18n.set_lang("pl"); app.build_ui(); app.goto("start"); shot("9_start_pl")
print("index size", len(app.proj.wems), "search rows", len(app.tree.get_children()) if app.page=='find' else '-')
app.destroy()
