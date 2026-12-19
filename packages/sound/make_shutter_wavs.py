#!/usr/bin/env python3
"""HQ shutter WAVs rebuilt from the original Freesound recordings.

The project's clipped edits 1.WAV..4.WAV (48 kHz mono) plus the
four original recordings (sources and licences: ATTRIBUTION.md).  Waveform cross-correlation (whole-file and
per-region, 2026-12-13) mapped each clip to its source -- note the
order differs from the older 8 kHz pack (1=AE-1, 3=500CM); the
clip order is kept unchanged:

  1.WAV = Hasselblad 500CM (96k/24bit) 0.440s.., gated silence
          0.1926-0.2950s, total 0.410s
  2.WAV = Hasselblad 1/500s (48k/24bit) 2.688-3.100s, total 0.412s
  3.WAV = Canon AE-1 (44.1k/16bit) splice: 0.213s.. (shutter) +
          silence 0.1870-0.2420s + 1.570s.. (film advance),
          total 0.422s
  4.WAV = Nikon FM2 dial (44.1k/16bit stereo) splice:
          5.493s.. + silence + 5.648s.. + silence + 4.712s..,
          total 0.404s

Each output reassembles the same segments (sample indices at 48 kHz
below) from the original recording resampled to 48 kHz, keeps the
exact clip duration and silence gaps, applies 2 ms raised-cosine
fades at segment edges, peak-normalizes to 0.89 FS (matching
SOUND.PATCH), and writes stereo s16 (mono duplicated, FM2 keeps its
stereo channels).
"""
import argparse
import hashlib
import wave
from pathlib import Path

import numpy as np
from scipy import signal

# Optional helper, not part of the package build: needs numpy +
# scipy and the four original Freesound downloads (see
# ATTRIBUTION.md; no audio ships in this repository).
#   python3 make_shutter_wavs.py --src /path/to/downloads \
#       --out /path/to/card/SHUTTER
TARGET_PEAK = 0.89
FADE = 96  # 2 ms at 48 kHz

# clip -> (original file, total frames @48k,
#          [(clip_start, clip_end, orig_start_48k), ...])
CLIPS = {
    1: ("155758__timkahn__hasselblad-500cm-shutter.wav", 19680,
        [(0, 9247, 21120), (14160, 19680, 35280)]),
    2: ("788789__tormy__hasselblad-shutter-1500s.wav", 19776,
        [(0, 19776, 129024)]),
    3: ("98238__timjpower__canonae1shutterpressandfilmadvance.wav",
        20255, [(391, 8975, 10614), (11615, 20255, 75360)]),
    4: ("412546__hmilleo__nikon-fm2-dial-a.wav", 19390,
        [(0, 7535, 263663), (10175, 13151, 271103),
         (15791, 19390, 226176)]),
}


def load(path):
    """Return (rate, float array shape (frames, channels))."""
    w = wave.open(str(path))
    sr, ch, sw, n = (w.getframerate(), w.getnchannels(),
                     w.getsampwidth(), w.getnframes())
    raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8)
             | (b[:, 2].astype(np.int32) << 16))
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        x = v.astype(np.float64) / (1 << 23)
    else:
        raise ValueError(f"{path}: sample width {sw}")
    return sr, x.reshape(-1, ch)


def to48(sr, x):
    if sr == 48000:
        return x
    g = np.gcd(sr, 48000)
    return signal.resample_poly(x, 48000 // g, sr // g, axis=0)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True,
                    help="directory with the four original "
                         "Freesound downloads")
    ap.add_argument("--out", required=True,
                    help="output SHUTTER directory")
    args = ap.parse_args()
    SRC, DST = Path(args.src), Path(args.out)
    DST.mkdir(parents=True, exist_ok=True)
    for num, (fn, total, regions) in CLIPS.items():
        sr, orig = load(SRC / fn)
        orig48 = to48(sr, orig)
        out = np.zeros((total, orig48.shape[1]))
        fade = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, FADE))
        for a, b, off in regions:
            seg = orig48[off:off + (b - a)].copy()
            assert len(seg) == b - a, (num, a, b, off, len(seg))
            seg[:FADE] *= fade[:, None]
            seg[-FADE:] *= fade[::-1][:, None]
            out[a:b] = seg
        if out.shape[1] == 1:
            out = np.repeat(out, 2, axis=1)
        peak = np.max(np.abs(out))
        out *= TARGET_PEAK / peak
        pcm = np.round(out * 32767).astype("<i2")
        path = DST / f"{num}.WAV"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(pcm.tobytes())
        mono = out.mean(axis=1)
        spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) ** 2
        fr = np.fft.rfftfreq(len(mono), 1 / 48000)
        print(f"{num}.WAV src={fn} sr={sr} frames={total} "
              f"dur={total/48000:.4f}s peak={np.max(np.abs(out)):.4f} "
              f">4kHz={spec[fr>4000].sum()/spec.sum():.3f} "
              f">8kHz={spec[fr>8000].sum()/spec.sum():.3f} "
              f"sha256={hashlib.sha256(path.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
