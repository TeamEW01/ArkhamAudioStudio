import os, sys, tempfile, zlib, struct, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = tempfile.mkdtemp(); os.environ["ARKHAM_STUDIO_HOME"] = tmp
from tests.fakegame import make_wem, make_bank, make_wad
from aas import project, importer, audio, wem as wemmod
from aas.common import Ctx

class FakeWwise:
    """Stand-in: 'encodes' the wav with zlib; lower rate / quality => smaller output. Adds Wwise's _HEX suffix."""
    calls = []
    def __init__(self, console, work, project=None): self.n = 0
    def ensure_project(self, ctx): pass
    def quality_map(self): return {"high": "Vorbis Quality High", "medium": "Vorbis Quality Medium", "low": "Vorbis Quality Low"}
    def convert(self, src, names, conv, out, ctx):
        res = {}; Path(out).mkdir(parents=True, exist_ok=True)
        for n in names:
            raw = (Path(src) / f"{n}.wav").read_bytes()
            c = conv[n] if isinstance(conv, dict) else conv
            lvl = {"High": 1, "Medium": 5, "Low": 9}[c.split()[-1]]
            self.calls.append(c)
            data = zlib.compress(raw[44:], lvl)
            body = b"WAVE" + b"fmt " + struct.pack("<I", 18) + bytes(18) + b"data" + struct.pack("<I", len(data)) + data
            w = b"RIFF" + struct.pack("<I", len(body)) + body
            p = Path(out) / f"{n}_3F75BDB9.wem"; p.write_bytes(w); res[n] = p
        return res
importer.Wwise = FakeWwise

wems = [make_wem(30000, 1, 32000, 1)]
bank, _ = make_bank(wems)
make_wad(Path(tmp) / "a.wad", [(1, bank)], "aoac")
p = project.Project("origins")
project.build_index(p, [str(Path(tmp) / "a.wad")], Ctx(log=lambda *a, **k: None))
name = p.wems[0].name
import random, math
# short tone fits straight away; long noisy file needs the ladder or fails
rnd = random.Random(1)
def noise(path, secs, rate=44100):
    a = __import__("array").array("h", (rnd.randint(-20000, 20000) for _ in range(int(secs * rate))))
    audio._write_wav(path, a, 1, rate)
src = p.my_dir / f"{name}.wav"
audio.make_test_tone(src, 1.0, 44100)
logs = []
ctx = Ctx(log=lambda k, **kw: logs.append(k))
m, unk = importer.scan_sources(p); assert name in m
items = importer.run_import(p, m, dict(mode="auto", wwise="x", ffmpeg=""), ctx)
it = items[0]; print(it.status, it.cfg, it.final_size, "<=", it.rec.size)
assert it.status == "ok" and it.final_size <= it.rec.size
out = (p.ready_dir / f"{name}.wem").read_bytes(); assert len(out) == it.rec.size and out[:4] == b"RIFF"
# too long -> fails with a helpful max-duration hint
noise(src, 30)
items = importer.run_import(p, {name: src}, dict(mode="auto", wwise="x", ffmpeg=""), ctx)
print(items[0].status, items[0].msg, items[0].msg_kw); assert items[0].status == "fail"
# with trimming it gets cut to fit
items = importer.run_import(p, {name: src}, dict(mode="auto", wwise="x", ffmpeg="", trim=True), ctx)
print(items[0].status, items[0].msg, items[0].msg_kw); assert items[0].status == "ok"
# unknown file name suggestions
(p.my_dir / (name[:-1] + "9.mp3")).write_bytes(b"x")
m, unk = importer.scan_sources(p); print([ (u[0].name, u[1]) for u in unk])
# direct .wem too big
big = make_wem(40000, 1, 32000, 5); (p.my_dir / "z.wem").write_bytes(big)
items = importer.run_import(p, {name: p.my_dir / "z.wem"}, dict(mode="auto", wwise="x"), ctx)
assert items[0].status == "fail" and items[0].msg == "imp_too_big_wem"
# ---- ladder ordering: high quality + lower rate is preferred over Low, never Low before Medium
lad = importer.item_ladder(p.wems[0], FakeWwise(0,0).quality_map())
qs = [q for _c, _r, q in lad]
print("voice ladder head:", lad[:5]); assert lad[0] == (1, 22050, "high") and qs.index("medium") < qs.index("low")
assert lad.index((1, 16000, "high")) < lad.index((1, 22050, "medium")) < lad.index((1, 11025, "medium")) < lad.index((1, 22050, "low"))
# ---- loudness: a quiet file gets matched to the target, a loud one is never clipped
import array
q = Path(tmp) / "q.wav"; audio._write_wav(q, array.array("h", [int(1000 * math.sin(k / 5)) for k in range(32000)]), 1, 32000)
g = audio.match_loudness(q, 6000); r, pk = audio.wav_stats(q); print("gain", round(g, 2), "rms", round(r), "peak", pk)
assert 3 < g <= 4.0 and pk < 32000
# ---- tail silence is cut
t = Path(tmp) / "t.wav"; audio._write_wav(t, array.array("h", [5000] * 16000 + [0] * 32000), 1, 32000)
assert audio.trim_tail_silence(t) > 0.9 and audio.duration_of(t) < 0.7
# ---- quality hint when a lower rung was needed (fake: medium too big, low fits)
FakeWwise.calls.clear()
src2 = p.my_dir / f"{name}.wav"; noise(src2, 9.0, 32000)
items = importer.run_import(p, {name: src2}, dict(mode="auto", wwise="x", ffmpeg="", loudness=False), ctx)
print(items[0].status, items[0].cfg, items[0].msg, items[0].msg_kw, "first calls:", FakeWwise.calls[:2])
assert FakeWwise.calls[0].endswith("High")
print("IMPORTER TESTS PASSED")
