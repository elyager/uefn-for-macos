"""Offline port of the launcher's ChiptuneEngine (app/distribution.swift, Anime theme).

Same 136 BPM 16th-note grid, Am-F-C-G | Am-F-Dm-E7 progression, 25% pulse lead,
12.5% pulse arpeggio, triangle octave bass and LFSR noise percussion.
Adds an arrangement (intro without drums, ending fade) so it works as a soundtrack bed.

Usage: .venv/bin/python make_music.py <seconds> <out.wav>
"""
import sys
import wave

import numpy as np

SR = 44100
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 120.0
out = sys.argv[2] if len(sys.argv) > 2 else "music.wav"
N = int(SR * dur)

LEAD = [
    69, 0, 72, 0, 76, 0, 72, 74, 76, 0, 79, 0, 76, 0, 72, 0,
    77, 0, 76, 0, 72, 0, 69, 0, 72, 0, 74, 0, 76, 0, 72, 0,
    79, 0, 76, 0, 72, 0, 76, 79, 81, 0, 79, 0, 76, 0, 72, 0,
    74, 0, 79, 0, 74, 0, 71, 0, 74, 0, 76, 0, 74, 71, 67, 0,
    69, 0, 72, 76, 81, 0, 79, 0, 76, 0, 72, 74, 76, 0, 0, 0,
    77, 0, 81, 0, 79, 0, 77, 0, 76, 0, 72, 0, 69, 0, 72, 0,
    74, 0, 77, 0, 81, 0, 77, 0, 74, 0, 72, 0, 74, 0, 77, 0,
    76, 0, 74, 0, 71, 0, 68, 0, 71, 0, 76, 0, 79, 76, 71, 0,
]
CHORDS = [[57, 60, 64], [53, 57, 60], [60, 64, 67], [55, 59, 62],
          [57, 60, 64], [53, 57, 60], [50, 53, 57], [52, 56, 59]]
BASS = [45, 41, 48, 43, 45, 41, 38, 40]


def hz(m):
    return 440.0 * 2.0 ** ((m - 69) / 12.0)


idx = np.arange(N)
t = idx / SR
steps_per_sec = (136.0 / 60.0) * 4.0
spstep = SR / steps_per_sec
stepf = idx / spstep
step_abs = stepf.astype(np.int64)
step = step_abs % 128
pos = stepf - np.floor(stepf)
bar = step // 16
sib = step % 16

lead_m = np.array(LEAD)[step]
arp_sel = (step * 2 + (pos > 0.5).astype(int)) % 3
chords = np.array(CHORDS)
arp_m = chords[bar, arp_sel] + np.where(sib >= 8, 12, 0)
bass_m = np.array(BASS)[bar] + np.where(sib % 2 == 1, 12, 0)


def phase_of(freq):
    ph = np.cumsum(freq / SR)
    return ph - np.floor(ph)


# Lead: 25% pulse, vibrato
vib = 1.0 + 0.004 * np.sin(2 * np.pi * 6.0 * t)
lead_f = np.where(lead_m > 0, hz(lead_m) * vib, 0.0)
ph_lead = phase_of(lead_f)
lead = np.where(lead_m > 0, np.where(ph_lead < 0.25, 1.0, -1.0) * np.maximum(0, 1 - pos * 0.72) * 0.24, 0.0)

# Arp: 12.5% pulse
ph_arp = phase_of(hz(arp_m))
sub = pos * 2 - np.floor(pos * 2)
arp = np.where(ph_arp < 0.15, 1.0, -1.0) * np.maximum(0, 1 - sub * 0.85) * 0.14

# Bass: triangle octaves
ph_b = phase_of(hz(bass_m))
bass = (4 * np.abs(ph_b - 0.5) - 1) * np.maximum(0, 1 - pos * 0.55) * 0.34

# Percussion
kick_on = (sib % 4 == 0) & (pos < 0.55)
kf = np.where(kick_on, 155.0 * np.exp(-pos * 9.5) + 42.0, 0.0)
ph_k = phase_of(kf)
kick = np.where(kick_on, np.sin(ph_k * 2 * np.pi) * np.exp(-pos * 6.0) * 0.38, 0.0)

# 15-bit LFSR noise, advanced every 4 samples
n_lfsr = N // 4 + 2
bits = np.empty(n_lfsr, dtype=np.float32)
l = 0xACE1
for i in range(n_lfsr):
    b = (l ^ (l >> 1)) & 1
    l = (l >> 1) | (b << 14)
    bits[i] = 1.0 if (l & 1) else -1.0
noise = bits[idx // 4]
snare_on = ((sib == 4) | (sib == 12)) & (pos < 0.45)
hat_on = (~snare_on) & (sib % 2 == 1) & (pos < 0.22)
perc_n = np.where(snare_on, noise * np.exp(-pos * 8.0) * 0.22, 0.0) + np.where(hat_on, noise * np.exp(-pos * 18.0) * 0.085, 0.0)


def ramp(a, b):
    return np.clip((t - a) / max(1e-6, b - a), 0, 1)


# Arrangement: soft intro (bass+arp), lead joins, drums join, outro fade.
intro_bar = 16 * spstep / SR  # one bar ~1.76 s
g_lead = ramp(intro_bar * 2, intro_bar * 2 + 0.3)
g_drum = ramp(intro_bar * 4, intro_bar * 4 + 0.3) * (1 - ramp(dur - 6, dur - 3))
master = ramp(0, 1.5) * (1 - ramp(dur - 3.5, dur))

mix = (lead * g_lead + arp + bass + (kick + perc_n) * g_drum) * 0.28

# one-pole low-pass (same coefficient as the launcher: 0.34 @ device rate)
a = 0.34
from itertools import accumulate  # noqa: E402

y = np.empty_like(mix)
s = 0.0
for i in range(0, N, 1):
    s += a * (mix[i] - s)
    y[i] = s
y = np.clip(y, -0.85, 0.85) * master

# light stereo widening with a short delay on the right channel
d = int(0.012 * SR)
left = y
right = np.concatenate([np.zeros(d), y[:-d]]) * 0.9 + y * 0.1
st = np.stack([left, right], axis=1)
st /= np.max(np.abs(st)) + 1e-9
st *= 0.9
with wave.open(out, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((st * 32767).astype(np.int16).tobytes())
print("wrote", out, round(dur, 2), "s")
