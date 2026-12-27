"""Synthesize the six Relax Together ambient loops, check them and write their manifest.

Every sound is original: seeded noise, filters and envelopes computed here, with no recordings, samples or
downloaded libraries. The same seed gives the same PCM on any machine. Python's standard library does the
synthesis; macOS `afconvert` encodes AAC (.m4a) and decodes it again for the checks.

    python backend/scripts/relax_audio.py            # generate, encode, check, write the manifest
    python backend/scripts/relax_audio.py --check    # check the committed files against the manifest

Programmatic checks cover format, duration, clipping, peaks, loudness, silence, DC offset and the loop
seam. They say nothing about how the sounds feel to listen to: docs/RELAX_TOGETHER.md has the checklist
for a person to work through.
"""
import argparse
import hashlib
import json
import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path

RATE = 44_100
FADE = 2 * RATE                        # tail crossfaded into the head so the loop has no seam
CONTROL = 64                           # samples per step of slow modulation
BITRATE = 64_000
PEAK_LIMIT = 10 ** (-3 / 20)           # headroom before encoding; AAC can overshoot a little
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "public" / "audio" / "relax"
MANIFEST = OUT / "manifest.json"
GENERATOR = "backend/scripts/relax_audio.py"

SOUNDS = {
    # id: (title, seconds, seed, target RMS dBFS, description)
    "rain": ("Gentle rain", 45, 1101, -24, "Steady filtered hiss with thousands of small drop taps."),
    "forest": ("Forest", 60, 2202, -29, "Leaves in a light breeze with occasional synthesized bird calls."),
    "ocean": ("Ocean waves", 60, 3303, -24, "Slow swells of filtered noise that brighten as each wave breaks."),
    "fireplace": ("Fireplace", 45, 4404, -27, "A low rumble, soft flame hiss and irregular crackles."),
    "wind": ("Soft wind", 60, 5505, -25, "Band-passed noise whose pitch and strength drift in slow gusts."),
    "brown-noise": ("Brown noise", 30, 6606, -22, "Integrated white noise, deep and steady."),
}

# Thresholds the checks hold every file to.
LIMITS = {
    "peak_dbfs": -1.0,                 # decoded peak, after AAC
    "rms_dbfs": (-34.0, -18.0),
    "quietest_100ms_dbfs": -55.0,      # never silent
    "dc_offset": 0.005,                # fraction of full scale
    "seam_ratio": 2.0,                 # sample-to-sample change at the seam against the file's average
    "edge_rms_db": 6.0,                # last second against the first
    "duration_tolerance": 0.05,        # seconds
    "max_bytes": 600_000,
}


# --- Building blocks -------------------------------------------------------------------------------

def white(rng: random.Random, n: int) -> array:
    rand = rng.random
    return array("d", (rand() * 2 - 1 for _ in range(n)))


def lowpass(x: array, hz: float) -> array:
    a = 1 - math.exp(-2 * math.pi * hz / RATE)
    y, out = 0.0, array("d", bytes(8 * len(x)))
    for i, v in enumerate(x):
        y += a * (v - y)
        out[i] = y
    return out


def highpass(x: array, hz: float) -> array:
    low = lowpass(x, hz)
    return array("d", (v - w for v, w in zip(x, low)))


def brown(rng: random.Random, n: int) -> array:
    b, out, rand = 0.0, array("d", bytes(8 * n)), rng.random
    for i in range(n):
        b = (b + 0.02 * (rand() * 2 - 1)) / 1.02
        out[i] = b * 3.5
    return highpass(out, 20)


def periodic(rng: random.Random, n: int, harmonics: tuple[int, ...], low: float, high: float) -> array:
    """A slow curve between `low` and `high` that repeats exactly every `n` samples (sampled every
    CONTROL samples), so modulation lines up across the loop."""
    steps = n // CONTROL + 2
    parts = [(k, rng.uniform(0.4, 1.0) / k ** 0.5, rng.uniform(0, 2 * math.pi)) for k in harmonics]
    raw = [sum(a * math.sin(2 * math.pi * k * s * CONTROL / n + p) for k, a, p in parts) for s in range(steps)]
    lo, hi = min(raw), max(raw)
    return array("d", (low + (high - low) * (v - lo) / (hi - lo) for v in raw))


def modulate(x: array, curve: array, n: int) -> array:
    """Multiply by a periodic control curve, wrapping at the loop length `n`."""
    return array("d", (v * curve[(i % n) // CONTROL] for i, v in enumerate(x)))


def mix(*layers: tuple[float, array]) -> array:
    out = array("d", bytes(8 * len(layers[0][1])))
    for gain, layer in layers:
        for i, v in enumerate(layer):
            out[i] += gain * v
    return out


def add_at(out: array, start: int, grain: list[float], gain: float) -> None:
    end = min(len(out), start + len(grain))
    for j in range(end - start):
        out[start + j] += gain * grain[j]


def decaying_noise(rng: random.Random, length: int, tau: float) -> list[float]:
    return [(rng.random() * 2 - 1) * math.exp(-j / tau) for j in range(length)]


def resonant_tap(freq: float, length: int, tau: float) -> list[float]:
    w = 2 * math.pi * freq / RATE
    return [math.sin(w * j) * math.exp(-j / tau) for j in range(length)]


def tone(rng: random.Random, seconds: float, f0: float, f1: float, vibrato: float = 0.0, bright: float = 0.15) -> list[float]:
    """A bird-like note: a smooth glide from f0 to f1 under a raised-cosine envelope."""
    n = int(seconds * RATE)
    phase, out = 0.0, []
    rate = rng.uniform(5, 9)
    for j in range(n):
        t = j / n
        f = f0 + (f1 - f0) * t + vibrato * math.sin(2 * math.pi * rate * j / RATE)
        phase += 2 * math.pi * f / RATE
        envelope = math.sin(math.pi * t) ** 2
        out.append(envelope * (math.sin(phase) + bright * math.sin(2 * phase)))
    return out


# --- The six sounds --------------------------------------------------------------------------------

def rain(rng, n, total):
    hiss = lowpass(highpass(white(rng, total), 500), 7_000)
    hiss = modulate(hiss, periodic(rng, n, (1, 2, 3, 5), 0.85, 1.15), n)
    drops = array("d", bytes(8 * total))
    for _ in range(int(total / RATE * 260)):
        size = rng.random() ** 4
        start = rng.randrange(total)
        if rng.random() < 0.7:
            grain = decaying_noise(rng, 400, rng.uniform(20, 90))
        else:
            grain = resonant_tap(rng.uniform(1_400, 4_800), 500, rng.uniform(40, 140))
        add_at(drops, start, grain, 0.05 + 0.6 * size)
    drops = highpass(drops, 900)
    return mix((1.0, hiss), (0.55, drops), (0.35, brown(rng, total)))


def forest(rng, n, total):
    leaves = lowpass(highpass(white(rng, total), 800), 5_000)
    leaves = modulate(leaves, periodic(rng, n, (1, 2, 3, 4, 7), 0.25, 1.0), n)
    birds = array("d", bytes(8 * total))
    t = FADE + int(rng.uniform(0.5, 2.0) * RATE)
    while t < n - 3 * RATE:                      # calls stay clear of the crossfade
        kind = rng.choice(("whistle", "trill", "call", "chirp"))
        gain = rng.uniform(0.15, 0.6)
        notes = []
        if kind == "whistle":
            for _ in range(rng.randint(1, 3)):
                f = rng.uniform(2_200, 3_400)
                notes.append((tone(rng, rng.uniform(0.12, 0.3), f, f + rng.uniform(-400, 400)), rng.uniform(0.08, 0.2)))
        elif kind == "trill":
            f = rng.uniform(4_000, 5_200)
            for k in range(rng.randint(6, 12)):
                notes.append((tone(rng, rng.uniform(0.03, 0.05), f - 30 * k, f - 30 * k - 200, bright=0.05), 0.025))
        elif kind == "call":
            high = rng.uniform(2_800, 3_300)
            notes.append((tone(rng, 0.2, high, high, vibrato=60), 0.12))
            notes.append((tone(rng, 0.22, high * 0.8, high * 0.78, vibrato=60), 0.0))
        else:
            for _ in range(rng.randint(2, 4)):
                notes.append((tone(rng, 0.06, 1_800, 3_200, bright=0.1), rng.uniform(0.06, 0.12)))
        at = t
        for grain, gap in notes:
            add_at(birds, at, grain, gain)
            at += len(grain) + int(gap * RATE)
        t = at + int(rng.uniform(1.5, 5.0) * RATE)
    return mix((1.0, leaves), (0.35, lowpass(birds, 7_000)), (0.15, brown(rng, total)))


def ocean(rng, n, total):
    # Waves whose lengths add up to the loop exactly, so the swell pattern repeats seamlessly.
    lengths = [rng.uniform(7.5, 11.0) for _ in range(max(1, round(n / RATE / 9)))]
    scale = n / sum(lengths)
    steps = n // CONTROL + 2
    envelope = array("d", bytes(8 * steps))
    start = 0.0
    for length in lengths:
        span = length * scale / CONTROL
        rise = span * rng.uniform(0.3, 0.4)
        for s in range(int(start), min(steps, int(start + span) + 1)):
            t = s - start
            value = math.sin(0.5 * math.pi * t / rise) ** 2 if t < rise else math.exp(-3.2 * (t - rise) / (span - rise))
            envelope[s] = max(envelope[s], value)
        start += span
    envelope[-2:] = envelope[:2]
    source = white(rng, total)
    out, foam = array("d", bytes(8 * total)), array("d", bytes(8 * total))
    y1 = y2 = 0.0
    for i, v in enumerate(source):
        e = envelope[(i % n) // CONTROL]
        a = 1 - math.exp(-2 * math.pi * (250 + 2_400 * e ** 1.5) / RATE)
        y1 += a * (v - y1)
        y2 += a * (y1 - y2)
        out[i] = y2 * (0.25 + 0.75 * e)
        late = envelope[((i - RATE) % n) // CONTROL]
        foam[i] = v * late * late
    foam = lowpass(highpass(foam, 2_000), 6_000)
    return mix((1.0, out), (0.12, foam), (0.4, brown(rng, total)))


def fireplace(rng, n, total):
    rumble = modulate(lowpass(brown(rng, total), 180), periodic(rng, n, (1, 2, 5, 9), 0.6, 1.0), n)
    flames = lowpass(highpass(white(rng, total), 1_500), 4_000)
    flames = modulate(flames, periodic(rng, n, (3, 7, 13, 23, 41), 0.2, 1.0), n)
    crackles = array("d", bytes(8 * total))
    for _ in range(int(total / RATE * 1.6)):
        at = rng.randrange(total)
        for _ in range(rng.randint(1, 8)):
            size = rng.random() ** 3
            add_at(crackles, at, decaying_noise(rng, 220, rng.uniform(12, 80)), 0.15 + 0.85 * size)
            at += int(rng.uniform(0.005, 0.06) * RATE)
    for _ in range(int(total / RATE * 0.15)):
        at = rng.randrange(total)
        body = resonant_tap(rng.uniform(200, 600), 900, rng.uniform(200, 600))
        noise = decaying_noise(rng, 900, rng.uniform(60, 200))
        add_at(crackles, at, [b + 0.6 * c for b, c in zip(body, noise)], rng.uniform(0.4, 0.8))
    crackles = highpass(crackles, 700)
    return mix((1.0, rumble), (0.25, flames), (0.45, crackles))


def wind(rng, n, total):
    def band(source, curve_hz, damping):
        out, low, mid = array("d", bytes(8 * total)), 0.0, 0.0
        for i, v in enumerate(source):
            f = 2 * math.sin(math.pi * curve_hz[(i % n) // CONTROL] / RATE)
            low += f * mid
            high = v - low - damping * mid
            mid += f * high
            out[i] = mid
        return out

    body = band(white(rng, total), periodic(rng, n, (1, 2, 3, 5), 250, 900), 0.6)
    body = modulate(body, periodic(rng, n, (1, 2, 4, 6), 0.2, 1.0), n)
    whistle = band(white(rng, total), periodic(rng, n, (1, 3, 4), 900, 1_500), 0.12)
    whistle = modulate(whistle, periodic(rng, n, (2, 3, 5), 0.0, 1.0), n)
    return mix((1.0, body), (0.12, whistle), (0.5, brown(rng, total)))


def brown_noise(rng, n, total):
    return brown(rng, total)


BUILDERS = {"rain": rain, "forest": forest, "ocean": ocean, "fireplace": fireplace, "wind": wind,
            "brown-noise": brown_noise}


def loop(x: array, n: int) -> array:
    """Fold the FADE samples after `n` into the start with an equal-power crossfade. The last sample then
    leads straight into what was sample `n`, so the loop has no seam."""
    out = array("d", x[:n])
    for i in range(FADE):
        theta = 0.5 * math.pi * i / FADE
        out[i] = x[i] * math.sin(theta) + x[n + i] * math.cos(theta)
    return out


def synthesize(sound_id: str) -> array:
    title, seconds, seed, target, _ = SOUNDS[sound_id]
    rng = random.Random(seed)
    n = seconds * RATE
    x = loop(BUILDERS[sound_id](rng, n, n + FADE), n)
    mean = sum(x) / n
    x = array("d", (v - mean for v in x))
    rms = math.sqrt(sum(v * v for v in x) / n)
    peak = max(abs(v) for v in x)
    gain = min(10 ** (target / 20) / rms, PEAK_LIMIT / peak)
    return array("d", (v * gain for v in x))


# --- Files -----------------------------------------------------------------------------------------

def write_wav(path: Path, x: array) -> None:
    pcm = array("h", (max(-32768, min(32767, round(v * 32767))) for v in x))
    if sys.byteorder == "big":
        pcm.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple[array, int, int]:
    with wave.open(str(path), "rb") as source:
        channels, width, rate = source.getnchannels(), source.getsampwidth(), source.getframerate()
        frames = source.readframes(source.getnframes())
    if width != 2:
        raise SystemExit(f"{path.name}: expected 16-bit PCM, got {8 * width}-bit")
    pcm = array("h", frames)
    if sys.byteorder == "big":
        pcm.byteswap()
    mono = array("d", (pcm[i] / 32768 for i in range(0, len(pcm), channels)))
    return mono, rate, channels


def afconvert() -> str:
    tool = shutil.which("afconvert")
    if not tool:
        raise SystemExit("afconvert (macOS) is needed to encode and decode AAC")
    return tool


def encode(wav: Path, m4a: Path) -> None:
    subprocess.run([afconvert(), "-f", "m4af", "-d", "aac", "-b", str(BITRATE), "-q", "127", "-s", "0",
                    str(wav), str(m4a)], check=True)
    zero_timestamps(m4a)


def zero_timestamps(m4a: Path) -> None:
    """afconvert stamps the encoding time into three headers; zeroing them makes the same PCM give the
    same file, byte for byte."""
    data = bytearray(m4a.read_bytes())
    for path in (["moov", "mvhd"], ["moov", "trak", "tkhd"], ["moov", "trak", "mdia", "mdhd"]):
        body, _ = find(bytes(data), path)
        width = 8 if data[body] == 1 else 4
        data[body + 4:body + 4 + 2 * width] = bytes(2 * width)
    m4a.write_bytes(bytes(data))


def decode(m4a: Path, wav: Path) -> None:
    subprocess.run([afconvert(), "-f", "WAVE", "-d", "LEI16", str(m4a), str(wav)], check=True)


def boxes(data: bytes, start: int = 0, end: int | None = None):
    end = len(data) if end is None else end
    while start + 8 <= end:
        size, kind = struct.unpack(">I4s", data[start:start + 8])
        header = 8
        if size == 1:
            size, header = struct.unpack(">Q", data[start + 8:start + 16])[0], 16
        elif size == 0:
            size = end - start
        if size < header:
            raise ValueError("bad box size")
        yield kind.decode("latin-1"), start + header, start + size
        start += size


def find(data: bytes, path: list[str], start: int = 0, end: int | None = None):
    for kind, body, stop in boxes(data, start, end):
        if kind == path[0]:
            if len(path) == 1:
                return body, stop
            # stsd and mp4a carry fields before their child boxes.
            skip = {"stsd": 8, "mp4a": 28}.get(kind, 0)
            found = find(data, path[1:], body + skip, stop)
            if found:
                return found
    return None


def descriptors(data: bytes, at: int, end: int):
    """MPEG-4 descriptors (tag, body start, body end) in esds: a tag byte, then a length in 7-bit groups."""
    while at < end:
        tag, length, at = data[at], 0, at + 1
        while True:
            byte, at = data[at], at + 1
            length = (length << 7) | (byte & 0x7F)
            if not byte & 0x80:
                break
        yield tag, at, at + length
        at += length


def audio_config(data: bytes, esds: tuple[int, int]) -> tuple[int, int, int]:
    """(audio object type, sample-rate index, channel configuration) from the AudioSpecificConfig."""
    for tag, body, stop in descriptors(data, esds[0] + 4, esds[1]):
        if tag != 0x03:
            continue
        flags = data[body + 2]
        inner = body + 3 + (2 if flags & 0x80 else 0) + (2 if flags & 0x20 else 0)
        if flags & 0x40:
            inner += 1 + data[inner]
        for tag2, body2, stop2 in descriptors(data, inner, stop):
            if tag2 != 0x04:
                continue
            for tag3, body3, _ in descriptors(data, body2 + 13, stop2):
                if tag3 == 0x05:
                    first, second = data[body3], data[body3 + 1]
                    return first >> 3, ((first & 7) << 1) | (second >> 7), (second >> 3) & 0xF
    raise ValueError("no AudioSpecificConfig")


def container(path: Path) -> dict:
    """What the MP4 container says, read with no decoder: brand, codec, channels, rate, and the encoder's
    priming and valid frames (Apple's iTunSMPB note), which give the playable duration."""
    data = path.read_bytes()
    ftyp = find(data, ["ftyp"])
    stsd = find(data, ["moov", "trak", "mdia", "minf", "stbl", "stsd"])
    esds = find(data, ["moov", "trak", "mdia", "minf", "stbl", "stsd", "mp4a", "esds"])
    if not (ftyp and stsd and esds):
        raise ValueError(f"{path.name}: not an MPEG-4 audio file")
    entry = stsd[0] + 8                                   # past stsd's version, flags and entry count
    rate = struct.unpack(">I", data[entry + 32:entry + 36])[0] >> 16
    audio_object, _, channels = audio_config(data, esds)
    note = data.find(b"iTunSMPB")
    if note == -1:
        raise ValueError(f"{path.name}: no iTunSMPB note giving the encoder's priming")
    text = data[note + 8 + 16:note + 8 + 16 + 116].decode("ascii", "replace").split()
    priming, padding, frames = int(text[1], 16), int(text[2], 16), int(text[3], 16)
    return {"brand": data[ftyp[0]:ftyp[0] + 4].decode("latin-1"), "codec": data[entry + 4:entry + 8].decode("latin-1"),
            "audio_object_type": audio_object, "channels": channels, "sample_rate": rate,
            "priming": priming, "padding": padding, "frames": frames, "duration": round(frames / rate, 3),
            "bytes": len(data)}


def analyse(x: array, rate: int, loop_samples: int | None = None) -> dict:
    n = len(x)
    peak = max(abs(v) for v in x)
    rms = math.sqrt(sum(v * v for v in x) / n)
    window = rate // 10
    quietest = min(math.sqrt(sum(v * v for v in x[i:i + window]) / window) for i in range(0, n - window, window))
    mean_step = sum(abs(x[i] - x[i - 1]) for i in range(1, n)) / (n - 1)
    end = loop_samples or n
    around = x[end - 32:end] + x[:32]                 # the loop's last samples running into its first
    seam = sum(abs(around[i] - around[i - 1]) for i in range(1, len(around))) / (len(around) - 1)
    edge = rate
    first = math.sqrt(sum(v * v for v in x[:edge]) / edge)
    last = math.sqrt(sum(v * v for v in x[end - edge:end]) / edge)
    db = lambda v: round(20 * math.log10(max(v, 1e-9)), 2)
    return {"peak_dbfs": db(peak), "rms_dbfs": db(rms), "quietest_100ms_dbfs": db(quietest),
            "clipped_samples": sum(1 for v in x if abs(v) >= 0.999), "dc_offset": round(abs(sum(x) / n), 5),
            "seam_ratio": round(seam / mean_step, 3), "edge_rms_db": round(abs(db(last) - db(first)), 2)}


def problems(sound_id: str, numbers: dict, info: dict) -> list[str]:
    found = []
    seconds = SOUNDS[sound_id][1]
    low, high = LIMITS["rms_dbfs"]
    if info["brand"] != "M4A " or info["codec"] != "mp4a" or info["audio_object_type"] != 2:
        found.append(f"not AAC-LC in M4A ({info['brand']}, {info['codec']}, object {info['audio_object_type']})")
    if info["channels"] != 1 or info["sample_rate"] != RATE:
        found.append(f"{info['channels']} channels at {info['sample_rate']} Hz")
    if abs(info["duration"] - seconds) > LIMITS["duration_tolerance"]:
        found.append(f"lasts {info['duration']} s, not {seconds} s")
    if info["bytes"] > LIMITS["max_bytes"]:
        found.append(f"{info['bytes']} bytes is too large")
    if numbers["clipped_samples"] or numbers["peak_dbfs"] > LIMITS["peak_dbfs"]:
        found.append(f"peak {numbers['peak_dbfs']} dBFS, {numbers['clipped_samples']} clipped samples")
    if not low <= numbers["rms_dbfs"] <= high:
        found.append(f"loudness {numbers['rms_dbfs']} dBFS")
    if numbers["quietest_100ms_dbfs"] < LIMITS["quietest_100ms_dbfs"]:
        found.append(f"falls silent ({numbers['quietest_100ms_dbfs']} dBFS)")
    if numbers["dc_offset"] > LIMITS["dc_offset"]:
        found.append(f"DC offset {numbers['dc_offset']}")
    if numbers["seam_ratio"] > LIMITS["seam_ratio"] or numbers["edge_rms_db"] > LIMITS["edge_rms_db"]:
        found.append(f"loop seam (ratio {numbers['seam_ratio']}, edges differ {numbers['edge_rms_db']} dB)")
    return found


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_file(sound_id: str, scratch: Path) -> tuple[dict, dict, list[str]]:
    m4a = OUT / f"{sound_id}.m4a"
    info = container(m4a)
    decoded = scratch / f"{sound_id}-decoded.wav"
    decode(m4a, decoded)
    x, rate, _ = read_wav(decoded)
    numbers = analyse(x, rate, SOUNDS[sound_id][1] * RATE if len(x) >= SOUNDS[sound_id][1] * RATE else None)
    numbers["decoded_samples"] = len(x)
    return info, numbers, problems(sound_id, numbers, info)


def generate(only: list[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {"sounds": []}
    entries = {entry["id"]: entry for entry in manifest.get("sounds", [])}
    failures = 0
    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder)
        for sound_id in only:
            title, seconds, seed, target, description = SOUNDS[sound_id]
            x = synthesize(sound_id)
            source = analyse(x, RATE)
            wav = scratch / f"{sound_id}.wav"
            write_wav(wav, x)
            encode(wav, OUT / f"{sound_id}.m4a")
            info, decoded, found = check_file(sound_id, scratch)
            failures += bool(found)
            print(f"{sound_id}: {'; '.join(found) or 'all checks passed'}")
            entries[sound_id] = {
                "id": sound_id, "title": title, "file": f"{sound_id}.m4a", "description": description,
                "origin": "synthesized", "author": "JoySide AI contributors",
                "method": f"Procedural synthesis with seed {seed} by {GENERATOR}; no recordings or samples",
                "licence": "GPL-3.0, the same licence as the rest of JoySide AI (see LICENSE)", "attribution_required": False,
                "seconds": seconds, "loops": True, "format": f"AAC-LC {BITRATE // 1000} kbps, mono, {RATE} Hz, M4A",
                "frames": info["frames"], "priming": info["priming"], "bytes": info["bytes"], "sha256": sha256(OUT / f"{sound_id}.m4a"), "target_rms_dbfs": target,
                "checks": {"source": source, "decoded": decoded, "passed": not found},
                "human_listening_review": "not yet done",
            }
    manifest = {
        "about": "Original ambient loops for Relax Together, synthesized by the script named in each entry. "
                 "No third-party audio is used. Programmatic checks only; see docs/RELAX_TOGETHER.md for the "
                 "listening checklist.",
        "generator": GENERATOR, "limits": LIMITS,
        "sounds": [entries[sound_id] for sound_id in SOUNDS if sound_id in entries],
    }
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return 1 if failures else 0


def check() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    failures = 0
    with tempfile.TemporaryDirectory() as folder:
        for entry in manifest["sounds"]:
            path = OUT / entry["file"]
            found = [] if sha256(path) == entry["sha256"] else ["differs from the manifest"]
            found += check_file(entry["id"], Path(folder))[2]
            failures += bool(found)
            print(f"{entry['id']}: {'; '.join(found) or 'all checks passed'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="check the committed files instead of generating")
    parser.add_argument("sounds", nargs="*", help=f"only these sounds (default: all): {', '.join(SOUNDS)}")
    args = parser.parse_args()
    if unknown := sorted(set(args.sounds) - set(SOUNDS)):
        parser.error(f"unknown sound {', '.join(unknown)}")
    return check() if args.check else generate(args.sounds or list(SOUNDS))


if __name__ == "__main__":
    sys.exit(main())
