"""Build narration (Kokoro-82M via MLX), timeline, chiptune bed, and the final ducked mix.

Outputs:
  src/timeline.json      per-scene and per-line frame timings for Remotion
  public/soundtrack.wav  narration + chiptune mix
Usage: .venv-kokoro/bin/python build_audio.py
"""
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

ROOT = Path(__file__).parent
SR = 44100
FPS = 30
script = json.loads((ROOT / "src/script.json").read_text())
tmp = ROOT / ".audio"
tmp.mkdir(exist_ok=True)

# Pronunciation tweaks for tech terms so captions stay clean while Kokoro reads them naturally.
PRONUNCIATION = [
    (r"\bVKD3D\b", "V K D 3 D"),
    (r"\bMoltenVK\b", "Molten V K"),
    (r"\bD3D12\b", "D 3 D 12"),
    (r"\bARM64\b", "ARM 64"),
    (r"\bx64\b", "x 64"),
    (r"\bFSEvents\b", "F S Events"),
    (r"\bWineserver\b", "Wine server"),
    (r"\bMetalSharp\b", "Metal Sharp"),
    (r"\bWinsock\b", "Win sock"),
    (r"\bUEFN\b", "U E F N"),
]


def speakable(text: str) -> str:
    out = text
    for pat, rep in PRONUNCIATION:
        out = re.sub(pat, rep, out)
    return out


from mlx_audio.tts.utils import load_model

model_id = script.get("model", "mlx-community/Kokoro-82M-bf16")
voice_id = script.get("voice", "af_heart")
speed = float(script.get("speed", 1.08))
lang_code = script.get("langCode", "a")

print(f"Loading {model_id} (voice={voice_id}, speed={speed})...")
model = load_model(model_id)


def tts(text: str, idx: int) -> np.ndarray:
    spoken = speakable(text)
    chunks = []
    sr_in = 24000
    for res in model.generate(text=spoken, voice=voice_id, speed=speed, lang_code=lang_code):
        sr_in = int(res.sample_rate)
        chunks.append(np.array(res.audio, dtype=np.float32).reshape(-1))
    a = np.concatenate(chunks) if chunks else np.zeros(int(0.5 * sr_in), dtype=np.float32)

    # Exact rational resample 24000 -> 44100 (147 / 80)
    if sr_in != SR:
        from math import gcd
        g = gcd(SR, sr_in)
        a = resample_poly(a, SR // g, sr_in // g).astype(np.float32)

    # Save raw line wav for inspection if needed
    wav = tmp / f"line{idx:02d}.wav"
    pcm = (np.clip(a, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())

    # Trim leading/trailing silence
    nz = np.where(np.abs(a) > 0.005)[0]
    if len(nz):
        a = a[max(0, nz[0] - 400) : min(len(a), nz[-1] + 1800)]
    return a


cursor = float(script["introLead"])
pieces = []
timeline = {"fps": FPS, "scenes": []}
li = 0
for sc in script["scenes"]:
    s_start = cursor
    lines = []
    for text in sc["lines"]:
        a = tts(text, li)
        li += 1
        start = cursor
        pieces.append((start, a))
        cursor += len(a) / SR
        lines.append({"text": text, "from": round(start * FPS), "to": round(cursor * FPS)})
        cursor += float(script["sentenceGap"])
    cursor += float(script["sceneTail"])
    timeline["scenes"].append(
        {
            "id": sc["id"],
            "chapter": sc["chapter"],
            "from": round(s_start * FPS) if sc is not script["scenes"][0] else 0,
            "to": round(cursor * FPS),
            "lines": lines,
        }
    )

total = cursor + float(script["outroTail"])
timeline["scenes"][-1]["to"] = round(total * FPS)
# Make scenes contiguous
for a, b in zip(timeline["scenes"], timeline["scenes"][1:]):
    b["from"] = a["to"]
timeline["durationInFrames"] = round(total * FPS)
(ROOT / "src/timeline.json").write_text(json.dumps(timeline, indent=2))
print(f"total {total:.2f}s, {timeline['durationInFrames']} frames")

# Narration track
N = int(total * SR) + SR
voice = np.zeros(N, dtype=np.float32)
for start, a in pieces:
    s = int(start * SR)
    end = min(N, s + len(a))
    voice[s:end] += a[: end - s]
voice /= np.max(np.abs(voice)) + 1e-9
voice *= 0.92

# Chiptune bed
music_path = tmp / "music.wav"
subprocess.run([sys.executable, str(ROOT / "make_music.py"), f"{total:.2f}", str(music_path)], check=True)
with wave.open(str(music_path)) as w:
    m = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768
m = np.pad(m, ((0, max(0, N - len(m))), (0, 0)))[:N]

# Ducking envelope from voice activity (smoothed)
act = np.abs(voice)
win = int(0.25 * SR)
kernel = np.ones(win) / win
env = np.convolve(act, kernel, mode="same")
env = np.clip(env / 0.03, 0, 1)
sm = np.empty_like(env)
s = 0.0
up, down = 1 - np.exp(-1 / (0.05 * SR)), 1 - np.exp(-1 / (0.6 * SR))
for i in range(N):
    e = env[i]
    s += (up if e > s else down) * (e - s)
    sm[i] = s
gain = 0.28 - 0.19 * sm  # 0.28 when silent, ~0.09 under voice

mix = m * gain[:, None] + voice[:, None]
mix /= max(1.0, np.max(np.abs(mix)) / 0.97)
out = ROOT / "public/soundtrack.wav"
with wave.open(str(out), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
print("wrote", out)
