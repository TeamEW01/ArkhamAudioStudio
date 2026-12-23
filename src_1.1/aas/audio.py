"""Audio conversion to the small mono/low-rate WAV that Wwise needs (ffmpeg if present, else miniaudio)."""
from __future__ import annotations
import array, wave
from pathlib import Path

from . import tools

AUDIO_EXT = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".opus", ".aiff", ".aif"}
MINIAUDIO_EXT = {".wav", ".mp3", ".ogg", ".flac"}


def convert(src: Path, dst: Path, channels: int, rate: int, ffmpeg: str | None = None,
            max_seconds: float | None = None, fade_ms: int = 120) -> float:
    """src (any format) -> dst 16-bit PCM wav. Returns resulting duration in seconds."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if ffmpeg:
        cmd = [ffmpeg, "-y", "-v", "error", "-i", src, "-vn", "-ac", channels, "-ar", rate, "-c:a", "pcm_s16le"]
        if max_seconds:
            cmd += ["-t", f"{max_seconds:.3f}"]
        rc, out = tools.run(cmd + [dst], timeout=300)
        if rc != 0 or not dst.exists():
            raise RuntimeError(out.strip()[-300:])
        samples, ch, sr = _read_wav(dst)
    else:
        if src.suffix.lower() not in MINIAUDIO_EXT:
            raise RuntimeError("unsupported_without_ffmpeg")
        import miniaudio
        d = miniaudio.decode_file(str(src), output_format=miniaudio.SampleFormat.SIGNED16,
                                  nchannels=channels, sample_rate=rate)
        samples, ch, sr = array.array("h", d.samples), channels, rate
        if max_seconds:
            samples = samples[: int(max_seconds * sr) * ch]
        _write_wav(dst, samples, ch, sr)
    dur = len(samples) / ch / sr
    if max_seconds and fade_ms:
        n = min(int(sr * fade_ms / 1000) * ch, len(samples))
        for k in range(n):
            samples[len(samples) - n + k] = int(samples[len(samples) - n + k] * (1 - (k // ch) / (n // ch)))
        _write_wav(dst, samples, ch, sr)
    return dur


def _read_wav(p: Path):
    with wave.open(str(p), "rb") as w:
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
        return a, w.getnchannels(), w.getframerate()


def _write_wav(p: Path, samples, ch, sr):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(samples.tobytes())


def duration_of(p: Path) -> float:
    try:
        with wave.open(str(p), "rb") as w:
            return w.getnframes() / w.getframerate()
    except Exception:
        return 0.0


def make_test_tone(p: Path, seconds=1.0, rate=32000):
    import math
    n = int(seconds * rate)
    a = array.array("h", (int(9000 * math.sin(2 * math.pi * 440 * k / rate)) for k in range(n)))
    _write_wav(p, a, 1, rate)


def wav_stats(p: Path):
    """(rms, peak) over all samples of a 16-bit wav."""
    a, _ch, _sr = _read_wav(p)
    if not len(a):
        return 0.0, 0
    return (sum(x * x for x in a) / len(a)) ** 0.5, max(max(a), -min(a))


def apply_gain(p: Path, gain: float):
    a, ch, sr = _read_wav(p)
    _write_wav(p, array.array("h", (max(-32768, min(32767, int(x * gain))) for x in a)), ch, sr)


def match_loudness(p: Path, target_rms: float) -> float:
    """Scale so RMS ~ target, never clipping. Returns the gain applied (1.0 = unchanged)."""
    rms, peak = wav_stats(p)
    if rms < 1 or peak < 1 or target_rms < 1:
        return 1.0
    gain = min(target_rms / rms, 31000 / peak, 4.0)
    gain = max(gain, 0.25)
    if 0.89 < gain < 1.12:
        return 1.0
    apply_gain(p, gain)
    return gain


def trim_tail_silence(p: Path, thresh=60, keep_ms=80) -> float:
    """Cut digital silence at the end (frees bytes at no quality cost). Returns seconds removed."""
    a, ch, sr = _read_wav(p)
    n = len(a) // ch
    last = n
    while last > 0 and all(abs(a[(last - 1) * ch + c]) <= thresh for c in range(ch)):
        last -= 1
    keep = min(n, last + int(sr * keep_ms / 1000))
    if n - keep < sr * 0.15:
        return 0.0
    _write_wav(p, a[: keep * ch], ch, sr)
    return (n - keep) / sr
