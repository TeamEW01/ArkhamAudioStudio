"""Turns the user's audio into WEMs that fit the original size - automatically.

Pipeline per file (guide steps 2-4, automated):
  any audio -> small WAV (mono / low rate) -> Wwise Vorbis -> must be <= original size -> zero-pad to exact size.
If a file is too big the engine walks down a 'quality ladder' (stereo->mono, 32k->11k, Medium->Low) until it fits.
"""
from __future__ import annotations
import difflib, hashlib, json, shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import audio, tools
from .common import Ctx
from .project import Project, Wem
from .wem import is_wem_bytes, wem_info
from .wwise import Wwise, WwiseError, collect_wems


@dataclass
class Item:
    name: str
    src: Path
    rec: Wem
    status: str = "pending"          # ok | fail | pending
    msg: str = ""                    # message key
    msg_kw: dict = field(default_factory=dict)
    final_size: int = 0
    cfg: str = ""
    tried: set = field(default_factory=set)
    seen: dict = field(default_factory=dict)   # cfg key -> (size, duration)
    src_dur: float = 0.0
    target_rms: float | None = None
    key: tuple | None = None


# --------------------------------------------------------------------------- scanning user folders
def scan_sources(proj: Project):
    """Find user files and match them to index names.
    returns (matched {name: path}, unknown [(path, [suggestions])])"""
    matched: dict[str, Path] = {}
    unknown = []
    man = {}
    try:
        man = json.loads((proj.edit_dir / "_export_manifest.json").read_text("utf-8"))
    except Exception:
        pass
    lower = {n.lower(): n for n in proj.by_name}
    for folder, is_edit in ((proj.edit_dir, True), (proj.my_dir, False)):
        for p in sorted(folder.rglob("*")):
            if not p.is_file() or p.name.startswith(("_", ".")):
                continue
            if p.suffix.lower() not in audio.AUDIO_EXT | {".wem"}:
                continue
            n = lower.get(p.stem.lower())
            if not n:
                sug = difflib.get_close_matches(p.stem, list(proj.by_name), n=2, cutoff=0.8) if len(proj.by_name) < 400000 else []
                unknown.append((p, sug))
                continue
            if is_edit and man.get(n) == _fingerprint(p):
                continue                          # exported file the user did not change -> ignore
            matched[n] = p
    return matched, unknown


def _fingerprint(p: Path) -> str:
    st = p.stat()
    h = hashlib.sha1(p.read_bytes()).hexdigest() if st.st_size < 64 << 20 else f"{st.st_size}"
    return h


# --------------------------------------------------------------------------- engine
def _finalize(proj: Project, it: Item, data: bytes, cfg: str):
    if len(data) > it.rec.size:
        return False
    out = data + b"\0" * (it.rec.size - len(data))      # QuickBMS reimport pads with 0x00 - same here
    (proj.ready_dir / f"{it.name}.wem").write_bytes(out)
    it.status, it.final_size, it.cfg, it.msg = "ok", len(data), cfg, ""
    return True


QSCORE = {"high": 3.0, "medium": 2.0, "low": 0.5, "lowest": 0.0}


def item_ladder(rec: Wem, qmap: dict) -> list:
    """All candidate encodes for one sound, best expected quality first: [(ch, rate, qkey)].
    Score = codec quality + audible bandwidth (+ stereo for music). Lowering the sample rate is preferred over
    dropping to Vorbis 'Low', because low-quality Vorbis sounds worse than a slightly duller clean signal."""
    voice = rec.ch <= 1
    rates = [22050, 16000, 11025] if voice else [32000, 24000, 22050, 16000]
    if rec.rate >= 8000:
        rates = [r for r in rates if r <= rec.rate] or [min(rates)]
    sat = 10000 if voice else 16000
    chans = [1] if voice else ([2, 1] if rec.ch == 2 else [1])
    out = []
    for ch in chans:
        for r in rates:
            for qk in QSCORE:
                if qk in qmap:
                    out.append((1.5 * QSCORE[qk] + 4 * min(1.0, r / 2 / sat) + (1.0 if ch == 2 else 0.0), r, ch, qk))
    out.sort(key=lambda t: (-t[0], t[1]))
    return [(ch, r, qk) for _s, r, ch, qk in out]


MANUAL_ROUNDS = [("high", 0), ("medium", 0), ("high", 1), ("medium", 1), ("low", 1)]


def run_import(proj: Project, srcs: dict[str, Path], opts: dict, ctx: Ctx) -> list[Item]:
    ffmpeg = tools.find_ffmpeg(opts.get("ffmpeg", ""))
    vgm = tools.find_vgmstream(opts.get("vgm", ""))
    manual = opts.get("mode") == "manual"
    items = [Item(n, p, proj.by_name[n]) for n, p in srcs.items()]
    work = proj.work_dir / "imp"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    pending: list[Item] = []
    for it in items:                                   # already .wem -> only check size
        if it.src.suffix.lower() == ".wem":
            data = it.src.read_bytes()
            if not is_wem_bytes(data):
                it.status, it.msg = "fail", "imp_not_wem"
            elif not _finalize(proj, it, data, "wem"):
                it.status, it.msg, it.msg_kw = "fail", "imp_too_big_wem", dict(a=len(data), b=it.rec.size)
        else:
            pending.append(it)
    if not pending:
        return items

    wwise = None
    if not manual:
        wwise = Wwise(opts["wwise"], proj.work_dir / "wwise", opts.get("wproj"))
        wwise.ensure_project(ctx)
        qmap = wwise.quality_map()
        if not qmap:
            qmap = {"medium": "Vorbis Quality Medium", "low": "Vorbis Quality Low"}
    else:
        qmap = {"high": "Vorbis Quality High", "medium": "Vorbis Quality Medium", "low": "Vorbis Quality Low"}
    ctx.log("log_quality", names=", ".join(qmap.values()))

    def target_rms(it: Item):
        """Loudness of the ORIGINAL sound, so the replacement is not quieter/louder in-game."""
        if not (opts.get("loudness", True) and vgm):
            return 0.0
        try:
            d = work / "orig"; d.mkdir(exist_ok=True)
            (d / f"{it.name}.wem").write_bytes(proj.read_wem(it.rec))
            tools.wem_to_wav(vgm, d / f"{it.name}.wem", d / f"{it.name}.wav")
            return audio.wav_stats(d / f"{it.name}.wav")[0]
        except Exception:
            return 0.0

    def encode_batch(tag, todo, cfgs, max_secs=None):
        """cfgs: {name: (ch, rate, qkey)}; updates the items."""
        sdir, odir = work / tag / "src", work / tag / "out"
        shutil.rmtree(work / tag, ignore_errors=True)
        sdir.mkdir(parents=True)
        for k, it in enumerate(todo):
            ctx.check(); ctx.progress(k, len(todo), it.name)
            ch, rate, qk = cfgs[it.name]
            wav = sdir / f"{it.name}.wav"
            try:
                audio.convert(it.src, wav, ch, rate, ffmpeg, max_secs.get(it.name) if max_secs else None)
                audio.trim_tail_silence(wav)
                if it.target_rms is None:
                    it.target_rms = target_rms(it)
                if it.target_rms:
                    audio.match_loudness(wav, it.target_rms)
                dur = audio.duration_of(wav)
            except Exception as ex:
                it.status, it.msg, it.msg_kw = "fail", "imp_read_fail", dict(err=str(ex)[:160])
                continue
            it.seen[(ch, rate, qk)] = [0, dur]
            it.src_dur = it.src_dur or dur
        ok = [it for it in todo if it.status == "pending"]
        if not ok:
            return
        names = [it.name for it in ok]
        if manual:
            import time
            odir.mkdir(parents=True, exist_ok=True)
            t0 = time.time() - 2
            conv0 = qmap[cfgs[names[0]][2]]
            ans = ctx.ask_manual(dict(src=str(sdir), out=str(odir), quality=conv0, count=len(names))) if ctx.ask_manual else None
            if not ans:
                from .common import Cancelled
                raise Cancelled()
            dirs = [odir] + ([Path(ans)] if isinstance(ans, str) and ans else [])
            got = collect_wems(dirs, names, since=t0)
            ctx.log("log_manual_found", n=len(got), total=len(names))
        else:
            got = wwise.convert(sdir, names, {n: qmap[cfgs[n][2]] for n in names}, odir, ctx)
        for it in ok:
            key = cfgs[it.name]
            p = got.get(it.name)
            it.tried.add(key)
            if not p:
                it.msg = "imp_no_output"
                continue
            data = p.read_bytes()
            it.seen[key][0] = len(data)
            ch, rate, qk = key
            label = f"{'stereo' if ch == 2 else 'mono'} {rate} Hz, Vorbis {qk}"
            if _finalize(proj, it, data, label):
                it.key = key
            else:
                it.msg, it.msg_kw = "imp_too_big", dict(a=len(data), b=it.rec.size)

    ladders = {it.name: item_ladder(it.rec, qmap) for it in pending}
    rounds = len(MANUAL_ROUNDS) if manual else max(len(l) for l in ladders.values())
    for ri in range(rounds):
        ctx.check()
        todo, cfgs = [], {}
        for it in pending:
            if it.status != "pending":
                continue
            lad = ladders[it.name]
            if manual:
                qk, ridx = MANUAL_ROUNDS[ri]
                rates = sorted({r for _c, r, _q in lad}, reverse=True)
                voice = it.rec.ch <= 1
                rates = [r for r in ([22050, 16000, 11025] if voice else [32000, 24000, 22050, 16000]) if r in rates]
                cfg = (lad[0][0], rates[min(ridx, len(rates) - 1)], qk)
                if qk not in qmap or cfg in it.tried:
                    continue
            else:
                cand = [c for c in lad if c not in it.tried]
                if not cand:
                    continue
                cfg = cand[0]
            todo.append(it); cfgs[it.name] = cfg
        if not todo:
            continue
        ctx.log("log_rung", n=len(todo), cfg=f"round {ri + 1}")
        encode_batch(f"r{ri}", todo, cfgs)

    # optional: trim the tail of what still does not fit (with a short fade-out)
    if opts.get("trim"):
        tq = "medium" if "medium" in qmap else next(iter(qmap))
        for attempt in range(4):
            todo = [it for it in pending if it.status == "pending" or (it.status == "fail" and it.msg == "imp_too_big")]
            todo = [it for it in todo if it.seen]
            if not todo:
                break
            ctx.log("log_trim", n=len(todo))
            cfgs, secs = {}, {}
            for it in todo:
                it.status = "pending"
                cfgs[it.name] = (1, 16000, tq)
                size, dur = it.seen.get((1, 16000, tq)) or max(it.seen.values(), key=lambda v: v[1])
                size = size or it.rec.size * 2
                secs[it.name] = max(0.3, dur * it.rec.size / size * (0.93 - 0.04 * attempt))
            encode_batch(f"t{attempt}", todo, cfgs, secs)
            for it in todo:
                if it.status == "ok":
                    it.msg, it.msg_kw = "imp_trimmed", dict(s=round(secs[it.name], 1))

    for it in pending:
        if it.status == "pending":
            it.status = "fail"
            if it.msg not in ("imp_too_big", "imp_no_output"):
                it.msg = "imp_too_big"
            sizes = [v[0] for v in it.seen.values() if v[0]]
            best = min(sizes) if sizes else 0
            max_s = it.src_dur * it.rec.size / best if best and it.src_dur else 0
            it.msg_kw = dict(a=best, b=it.rec.size, s=round(max_s, 1))
        elif it.status == "ok" and it.key and not it.msg:
            # did we have to give up quality? tell the user how long the audio may be for the best setting
            top = ladders[it.name][0]
            top_size = it.seen.get(top, [0, 0])[0]
            if it.key != top and top_size and it.src_dur and (it.key[2] in ("low", "lowest") or it.key[1] <= 16000):
                it.msg, it.msg_kw = "imp_lowq", dict(s=round(it.src_dur * it.rec.size / top_size * 0.97, 1))
    return items
