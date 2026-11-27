"""Generate AI voiceover (edge-tts with 20s timeout + Windows offline fallback) and 100-BPM WAV BGM."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import wave
from pathlib import Path

import av
import edge_tts
import numpy as np
from scipy import signal

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "01_script" / "script.md"
HF_ASSETS = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "05_hyperframes_project" / "assets"
EP_VO_DIR = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "03_voiceover"
PROD_VO_DIR = PROJECT_ROOT / "03_production" / "voiceovers"

SAMPLE_RATE = 44100
VOICE = "en-GB-RyanNeural"
RATE = "+5%"
PAUSE_BETWEEN_PARTS_S = 0.35
TAIL_PAD_S = 1.0
TTS_TIMEOUT_S = 20.0


def parse_script_segments(path: Path) -> list[tuple[str, str]]:
    """Extract clean spoken narration per scene from script.md, stripping markdown & cues."""
    text = path.read_text(encoding="utf-8")
    sections: list[tuple[str, list[str]]] = []
    cur_name: str | None = None
    cur_lines: list[str] = []

    for raw in text.splitlines():
        s = raw.strip()
        m = re.match(r"^##\s+(.+)$", s)
        if m:
            if cur_name is not None:
                sections.append((cur_name, cur_lines))
            cur_name = m.group(1).strip()
            cur_lines = []
            continue
        if cur_name is None or not s or s == "---" or s.startswith(">") or s.startswith("#"):
            continue
        clean = re.sub(r"\[[^\]]*\]", "", s)
        clean = re.sub(r"\s+", " ", clean).strip()
        if clean:
            cur_lines.append(clean)

    if cur_name is not None:
        sections.append((cur_name, cur_lines))

    segments: list[tuple[str, str]] = []
    for idx, (_, lines) in enumerate(sections, start=1):
        if idx == 5:
            part_a, part_b = [], []
            hit_akhomach = False
            for line in lines:
                if "Ilias Akhomach" in line:
                    hit_akhomach = True
                (part_b if hit_akhomach else part_a).append(line)
            segments.append(("s05_beat_a", " ".join(part_a)))
            segments.append(("s05_beat_b", " ".join(part_b)))
        else:
            key_map = {
                1: "s01_hook",
                2: "s02_round1_scatter",
                3: "s03_round2_sample",
                4: "s04_round3_bench",
                6: "s06_outro",
            }
            segments.append((key_map[idx], " ".join(lines)))
    return segments


def decode_audio_mono(path: Path, target_sr: int = SAMPLE_RATE) -> np.ndarray:
    """Decode .mp3 or .wav into float32 mono numpy array at target_sr using PyAV."""
    resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=target_sr)
    chunks: list[np.ndarray] = []
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            for out_frame in resampler.resample(frame):
                chunks.append(out_frame.to_ndarray().reshape(-1))
        for out_frame in resampler.resample(None):
            chunks.append(out_frame.to_ndarray().reshape(-1))
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def write_wav(audio: np.ndarray, out_paths: list[Path], sample_rate: int = SAMPLE_RATE) -> None:
    """Write mono (N,) or stereo (2, N) float32 array in [-1, 1] as 16-bit PCM WAV."""
    if audio.ndim == 1:
        interleaved = np.clip(audio, -0.999, 0.999)
        channels = 1
    else:
        # (2, N) -> interleaved (N * 2,)
        interleaved = np.clip(audio.T.reshape(-1), -0.999, 0.999)
        channels = 2
    pcm16 = (interleaved * 32767.0).astype("<i2")
    raw_bytes = pcm16.tobytes()
    for out_path in out_paths:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(raw_bytes)


def encode_mp3(audio: np.ndarray, out_paths: list[Path], sample_rate: int = SAMPLE_RATE, bitrate: int = 192000) -> None:
    """Encode mono (N,) or stereo (2, N) float32 array to MP3 via PyAV."""
    pcm = np.vstack([audio, audio]) if audio.ndim == 1 else audio
    pcm = np.clip(pcm, -0.99, 0.99).astype(np.float32)
    total_samples = pcm.shape[1]

    for out_path in out_paths:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with av.open(str(out_path), mode="w") as container:
            stream = container.add_stream("libmp3lame", rate=sample_rate)
            stream.bit_rate = bitrate
            stream.layout = "stereo"
            resampler = av.audio.resampler.AudioResampler(format="fltp", layout="stereo", rate=sample_rate)
            chunk_size = 1152
            for start in range(0, total_samples, chunk_size):
                end = min(start + chunk_size, total_samples)
                block = np.ascontiguousarray(pcm[:, start:end])
                frame = av.AudioFrame.from_ndarray(block, format="fltp", layout="stereo")
                frame.sample_rate = sample_rate
                for r_frame in resampler.resample(frame):
                    for packet in stream.encode(r_frame):
                        container.mux(packet)
            for r_frame in resampler.resample(None):
                for packet in stream.encode(r_frame):
                    container.mux(packet)
            for packet in stream.encode(None):
                container.mux(packet)


def synthesize_tactical_bgm(duration_s: float, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Synthesize a dark, subtle 100-BPM tactical analytics synth pad + soft pulse."""
    n = int(round(duration_s * sample_rate))
    t = np.arange(n, dtype=np.float64) / sample_rate

    beat_len = 0.60
    bar_len = 2.40
    chords_hz = [
        (110.0, 220.0, 261.63, 329.63, 493.88),
        (87.31, 174.61, 220.00, 261.63, 329.63),
        (73.42, 146.83, 220.00, 261.63, 329.63),
        (82.41, 164.81, 246.94, 293.66, 392.00),
    ]

    bar_idx = (np.floor(t / bar_len).astype(int)) % len(chords_hz)
    bar_phase = (t % bar_len) / bar_len
    bar_env = np.sin(np.pi * np.clip(bar_phase, 0.0, 1.0)) ** 0.28

    pad_l = np.zeros(n, dtype=np.float64)
    pad_r = np.zeros(n, dtype=np.float64)

    for c_i, freqs in enumerate(chords_hz):
        mask = bar_idx == c_i
        if not np.any(mask):
            continue
        tm = t[mask]
        chord_l = np.zeros_like(tm)
        chord_r = np.zeros_like(tm)
        for v_i, f in enumerate(freqs):
            detune = 1.0 + (0.0022 if v_i % 2 == 0 else -0.0022)
            chord_l += (0.24 / len(freqs)) * np.sin(2 * np.pi * f * tm)
            chord_r += (0.24 / len(freqs)) * np.sin(2 * np.pi * (f * detune) * tm)
            if v_i == 0:
                chord_l += 0.22 * np.sin(2 * np.pi * (f * 0.5) * tm)
                chord_r += 0.22 * np.sin(2 * np.pi * (f * 0.5) * tm)
        pad_l[mask] = chord_l * bar_env[mask]
        pad_r[mask] = chord_r * bar_env[mask]

    sos_pad = signal.butter(3, 620.0, btype="low", fs=sample_rate, output="sos")
    pad_l = signal.sosfilt(sos_pad, pad_l)
    pad_r = signal.sosfilt(sos_pad, pad_r)

    beat_phase = t % beat_len
    beat_num = np.floor(t / beat_len).astype(int) % 4
    kick_mask = (beat_num == 0) | (beat_num == 2)
    kick_env = np.exp(-beat_phase * 14.0) * np.where(kick_mask, 1.0, 0.32)
    kick_freq = 48.0 + 42.0 * np.exp(-beat_phase * 28.0)
    kick = 0.22 * np.sin(2 * np.pi * kick_freq * beat_phase) * kick_env

    sub_phase = t % (beat_len * 0.5)
    tick_env = np.exp(-sub_phase * 95.0)
    rng = np.random.default_rng(42)
    noise = rng.standard_normal(n)
    sos_tick = signal.butter(2, [1400.0, 3200.0], btype="band", fs=sample_rate, output="sos")
    tick = 0.08 * signal.sosfilt(sos_tick, noise) * tick_env

    mix_l = pad_l + kick + tick * 0.85
    mix_r = pad_r + kick + tick * 1.15

    fade_in_n = min(int(0.5 * sample_rate), n)
    fade_out_n = min(int(2.0 * sample_rate), n)
    mix_l[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n)
    mix_r[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n)
    mix_l[-fade_out_n:] *= np.linspace(1.0, 0.0, fade_out_n)
    mix_r[-fade_out_n:] *= np.linspace(1.0, 0.0, fade_out_n)

    peak = max(np.max(np.abs(mix_l)), np.max(np.abs(mix_r)), 1e-6)
    scale = 0.72 / peak
    return np.vstack([mix_l * scale, mix_r * scale]).astype(np.float32)


async def generate_edge_tts_parts(segments: list[tuple[str, str]], tmp_dir: Path) -> list[tuple[str, Path]]:
    """Run edge-tts concurrently with a hard 20-second timeout."""
    tmp_dir.mkdir(parents=True, exist_ok=True)

    async def synth_one(name: str, txt: str) -> tuple[str, Path]:
        part_path = tmp_dir / f"{name}.mp3"
        print(f"  [edge-tts] Synthesizing {name} ({len(txt)} chars)...", flush=True)
        comm = edge_tts.Communicate(txt, voice=VOICE, rate=RATE)
        await asyncio.wait_for(comm.save(str(part_path)), timeout=TTS_TIMEOUT_S)
        print(f"  [edge-tts] Done {name} -> {part_path.name}", flush=True)
        return name, part_path

    return await asyncio.wait_for(
        asyncio.gather(*(synth_one(name, txt) for name, txt in segments)),
        timeout=TTS_TIMEOUT_S,
    )


def generate_windows_offline_tts(segments: list[tuple[str, str]], tmp_dir: Path) -> list[tuple[str, Path]]:
    """Offline Windows System.Speech fallback writing WAV files if edge-tts is unavailable."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out: list[tuple[str, Path]] = []
    for name, txt in segments:
        part_path = tmp_dir / f"{name}.wav"
        safe_txt = txt.replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            f"$s.SetOutputToWaveFile('{str(part_path)}'); "
            f"$s.Speak('{safe_txt}'); "
            "$s.Dispose()"
        )
        print(f"  [offline-tts] Synthesizing {name}...", flush=True)
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=True, timeout=20)
        out.append((name, part_path))
    return out


def main() -> None:
    print("[1/4] Parsing narration script...", flush=True)
    segments = parse_script_segments(SCRIPT_PATH)
    tmp_dir = EP_VO_DIR / "parts"

    print(f"[2/4] Generating AI voiceover ({VOICE} @ {RATE}, timeout {TTS_TIMEOUT_S}s)...", flush=True)
    used_edge_tts = True
    try:
        part_files = asyncio.run(generate_edge_tts_parts(segments, tmp_dir))
    except Exception as exc:
        print(f"  [warn] edge-tts failed/timed out ({type(exc).__name__}: {exc}); falling back to Windows offline TTS...", flush=True)
        used_edge_tts = False
        part_files = generate_windows_offline_tts(segments, tmp_dir)

    print("[3/4] Stitching segments and measuring exact timestamps...", flush=True)
    pause_samples = np.zeros(int(PAUSE_BETWEEN_PARTS_S * SAMPLE_RATE), dtype=np.float32)
    tail_samples = np.zeros(int(TAIL_PAD_S * SAMPLE_RATE), dtype=np.float32)

    pieces: list[np.ndarray] = []
    timings: dict[str, dict[str, float]] = {}
    cursor_samples = 0

    for idx, (name, p_path) in enumerate(part_files):
        pcm = decode_audio_mono(p_path)
        start_s = cursor_samples / SAMPLE_RATE
        dur_s = len(pcm) / SAMPLE_RATE
        pieces.append(pcm)
        cursor_samples += len(pcm)
        if idx < len(part_files) - 1:
            pieces.append(pause_samples)
            cursor_samples += len(pause_samples)
        else:
            pieces.append(tail_samples)
            cursor_samples += len(tail_samples)
        slot_end_s = cursor_samples / SAMPLE_RATE
        timings[name] = {
            "speech_duration_s": round(dur_s, 3),
            "start_s": round(start_s, 3),
            "end_s": round(slot_end_s, 3),
            "slot_duration_s": round(slot_end_s - start_s, 3),
        }

    full_vo = np.concatenate(pieces)
    vo_peak = max(float(np.max(np.abs(full_vo))), 1e-6)
    full_vo = (full_vo * (0.89 / vo_peak)).astype(np.float32)
    total_duration_s = round(len(full_vo) / SAMPLE_RATE, 3)

    if used_edge_tts:
        vo_filename = "voiceover.mp3"
        vo_targets = [
            HF_ASSETS / "voiceover.mp3",
            EP_VO_DIR / "voiceover.mp3",
            PROD_VO_DIR / "ep01_voiceover.mp3",
        ]
        encode_mp3(full_vo, vo_targets)
    else:
        vo_filename = "voiceover.wav"
        vo_targets = [
            HF_ASSETS / "voiceover.wav",
            EP_VO_DIR / "voiceover.wav",
            PROD_VO_DIR / "ep01_voiceover.wav",
        ]
        write_wav(full_vo, vo_targets)
    print(f"  Saved {vo_filename} ({total_duration_s}s)", flush=True)

    print(f"[4/4] Synthesizing 100-BPM tactical bg_music.wav ({total_duration_s}s)...", flush=True)
    bgm = synthesize_tactical_bgm(total_duration_s)
    bgm_targets = [
        HF_ASSETS / "bg_music.wav",
        PROJECT_ROOT / "03_production" / "sfx_music" / "ep01_bg_music.wav",
    ]
    write_wav(bgm, bgm_targets)
    print("  Saved bg_music.wav", flush=True)

    meta = {
        "tts_provider": "edge-tts" if used_edge_tts else "windows-system-speech",
        "voice": VOICE if used_edge_tts else "System.Speech",
        "rate": RATE,
        "voiceover_asset": f"assets/{vo_filename}",
        "bg_music_asset": "assets/bg_music.wav",
        "total_duration_s": total_duration_s,
        "segments": timings,
        "scenes": {
            "s01_hook": timings["s01_hook"],
            "s02_round1_scatter": timings["s02_round1_scatter"],
            "s03_round2_sample": timings["s03_round2_sample"],
            "s04_round3_bench": timings["s04_round3_bench"],
            "s05_round4_finalists": {
                "start_s": timings["s05_beat_a"]["start_s"],
                "end_s": timings["s05_beat_b"]["end_s"],
                "slot_duration_s": round(timings["s05_beat_b"]["end_s"] - timings["s05_beat_a"]["start_s"], 3),
                "beat_a_duration_s": timings["s05_beat_a"]["slot_duration_s"],
                "beat_b_duration_s": timings["s05_beat_b"]["slot_duration_s"],
            },
            "s06_outro": timings["s06_outro"],
        },
    }
    EP_VO_DIR.mkdir(parents=True, exist_ok=True)
    (EP_VO_DIR / "audio_timings.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("Audio pipeline complete! Total duration:", total_duration_s, "s", flush=True)


if __name__ == "__main__":
    main()
