"""Extract exact WordBoundary timestamps with edge-tts and build HyperFrames captions.html."""

from __future__ import annotations

import asyncio
import html
import json
import re
from pathlib import Path

import edge_tts

# Reuse audio synthesis & script parser from generate_ep01_audio.py
import sys
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "02_analysis" / "src"))

from generate_ep01_audio import (  # noqa: E402
    EP_VO_DIR,
    HF_ASSETS,
    PAUSE_BETWEEN_PARTS_S,
    PROD_VO_DIR,
    RATE,
    SAMPLE_RATE,
    SCRIPT_PATH,
    TAIL_PAD_S,
    TTS_TIMEOUT_S,
    VOICE,
    decode_audio_mono,
    encode_mp3,
    parse_script_segments,
    synthesize_tactical_bgm,
    write_wav,
)
import numpy as np  # noqa: E402

HF_PROJECT = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "05_hyperframes_project"
CAPTIONS_HTML = HF_PROJECT / "compositions" / "captions.html"


async def stream_segment_with_words(
    name: str,
    text: str,
    out_dir: Path,
) -> tuple[str, Path, list[dict]]:
    """Stream edge-tts audio + WordBoundary events with disk cache and 20s timeout."""
    out_dir.mkdir(parents=True, exist_ok=True)
    part_path = out_dir / f"{name}.mp3"
    words_path = out_dir / f"{name}.words.json"

    for attempt in range(2):
        comm = edge_tts.Communicate(text, voice=VOICE, rate=RATE, boundary="WordBoundary")
        audio_bytes = bytearray()
        words: list[dict] = []

        async def _run() -> None:
            async for msg in comm.stream():
                if msg["type"] == "audio":
                    audio_bytes.extend(msg["data"])
                elif msg["type"] == "WordBoundary":
                    start_s = msg["offset"] / 1e7
                    dur_s = msg["duration"] / 1e7
                    words.append(
                        {
                            "text": msg["text"],
                            "start": round(start_s, 3),
                            "end": round(start_s + dur_s, 3),
                        }
                    )

        try:
            print(f"  [edge-tts] Streaming {name} (attempt {attempt + 1})...", flush=True)
            await asyncio.wait_for(_run(), timeout=TTS_TIMEOUT_S)
            part_path.write_bytes(bytes(audio_bytes))
            words_path.write_text(json.dumps(words), encoding="utf-8")
            print(f"  [edge-tts] Done {name}: {len(words)} words", flush=True)
            return name, part_path, words
        except Exception as exc:
            print(f"  [edge-tts] {name} attempt {attempt + 1} failed: {type(exc).__name__}", flush=True)
            if attempt == 1:
                raise
    raise RuntimeError(f"Failed to stream {name}")


async def stream_all_segments(segments: list[tuple[str, str]], out_dir: Path) -> list[tuple[str, Path, list[dict]]]:
    results: list[tuple[str, Path, list[dict]]] = []
    for name, txt in segments:
        results.append(await stream_segment_with_words(name, txt, out_dir))
    return results


def group_words_into_phrases(words: list[dict], min_words: int = 3, max_words: int = 4) -> list[dict]:
    """Group word timestamps into punchy 3-5 word broadcast caption phrases."""
    groups: list[dict] = []
    cur: list[dict] = []

    for i, w in enumerate(words):
        cur.append(w)
        next_w = words[i + 1] if i + 1 < len(words) else None
        gap = (next_w["start"] - w["end"]) if next_w else 99.0
        ends_sentence = w["text"].endswith((".", "!", "?", ";", ":"))
        seg_break = next_w is not None and next_w.get("segment") != w.get("segment")

        # Keep 3-4 words normally, allow 5 to prevent orphan 1-word tail before punctuation
        should_flush = False
        if next_w is None or seg_break:
            should_flush = True
        elif ends_sentence and len(cur) >= 2:
            should_flush = True
        elif gap >= 0.22 and len(cur) >= min_words:
            should_flush = True
        elif len(cur) >= max_words:
            # Look ahead: if only 1 word remains in sentence/segment, absorb it (5 words max)
            after_next = words[i + 2] if i + 2 < len(words) else None
            one_left_in_seg = after_next is None or after_next.get("segment") != next_w.get("segment") or next_w["text"].endswith((".", "!", "?"))
            if not (one_left_in_seg and len(cur) == 4):
                should_flush = True

        if should_flush and cur:
            g_start = round(max(0.12, cur[0]["start"] - 0.04), 3)
            g_end = round(cur[-1]["end"] + 0.14, 3)
            if next_w is not None and g_end > next_w["start"] - 0.02:
                g_end = round(max(cur[-1]["end"] + 0.02, next_w["start"] - 0.02), 3)
            groups.append(
                {
                    "id": f"cap-g{len(groups)}",
                    "start": g_start,
                    "end": g_end,
                    "duration": round(max(0.25, g_end - g_start), 3),
                    "words": cur,
                }
            )
            cur = []

    # Ensure strictly non-overlapping group windows
    for idx in range(len(groups) - 1):
        if groups[idx]["end"] > groups[idx + 1]["start"]:
            mid = round(groups[idx + 1]["start"] - 0.01, 3)
            groups[idx]["end"] = mid
            groups[idx]["duration"] = round(max(0.20, mid - groups[idx]["start"]), 3)
    return groups


def build_captions_html(groups: list[dict], total_duration_s: float) -> str:
    """Render deterministic HyperFrames captions.html with per-word highlighting."""
    group_divs: list[str] = []
    js_groups: list[dict] = []

    for g in groups:
        gid = g["id"]
        pid = f"{gid}-pill"
        word_spans: list[str] = []
        js_words: list[dict] = []
        for j, w in enumerate(g["words"]):
            wid = f"{gid}-w{j}"
            esc = html.escape(w["text"])
            word_spans.append(f'<span id="{wid}" class="cap-word">{esc}</span>')
            js_words.append({"id": f"#{wid}", "start": w["start"], "end": w["end"]})

        group_divs.append(
            f'      <div id="{gid}" class="clip cap-group" data-start="{g["start"]}" data-duration="{g["duration"]}">\n'
            f'        <div id="{pid}" class="cap-pill">\n'
            f'          {" ".join(word_spans)}\n'
            f"        </div>\n"
            f"      </div>"
        )
        js_groups.append(
            {
                "group": f"#{gid}",
                "pill": f"#{pid}",
                "start": g["start"],
                "end": g["end"],
                "words": js_words,
            }
        )

    groups_markup = "\n".join(group_divs)
    groups_json = json.dumps(js_groups, ensure_ascii=False)

    return f"""<template>
  <style>
    #root {{
      position: absolute;
      inset: 0;
      overflow: visible;
      pointer-events: none;
      font-family: "Oswald", "Inter", sans-serif;
    }}
    .cap-stage {{
      position: absolute;
      left: 160px;
      right: 160px;
      bottom: 70px;
      height: 86px;
      overflow: visible;
      pointer-events: none;
    }}
    .cap-group {{
      position: absolute;
      inset: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: visible;
    }}
    .cap-pill {{
      display: inline-flex;
      align-items: baseline;
      justify-content: center;
      gap: 14px;
      background: rgba(10, 14, 23, 0.85);
      backdrop-filter: blur(12px);
      border: 1px solid rgba(0, 229, 255, 0.35);
      border-radius: 12px;
      padding: 12px 28px;
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
      visibility: hidden;
    }}
    .cap-word {{
      display: inline-block;
      font-family: "Oswald", "Inter", sans-serif;
      font-size: 42px;
      font-weight: 700;
      line-height: 1.05;
      text-transform: uppercase;
      letter-spacing: 0.03em;
      color: #f8fafc;
    }}
  </style>
  <div id="root" data-composition-id="captions" data-width="1920" data-height="1080">
    <div class="cap-stage" data-layout-allow-caption-zone>
{groups_markup}
    </div>
  </div>
  <script>
    const CAPTION_GROUPS = {groups_json};
    const tl = gsap.timeline({{ paused: true }});

    for (const g of CAPTION_GROUPS) {{
      tl.set(g.pill, {{ visibility: "visible" }}, g.start);
      tl.fromTo(
        g.pill,
        {{ opacity: 0, scale: 0.94 }},
        {{ opacity: 1, scale: 1.0, duration: 0.14, ease: "back.out(1.4)" }},
        g.start,
      );

      for (const w of g.words) {{
        const wDur = Math.max(0.06, w.end - w.start);
        const atk = Math.min(0.06, wDur * 0.4);
        tl.to(w.id, {{ color: "#00E5FF", scale: 1.08, duration: atk, ease: "power2.out" }}, w.start);
        tl.to(w.id, {{ color: "#F8FAFC", scale: 1.0, duration: 0.08, ease: "power2.in" }}, w.end);
      }}

      const exitAt = Math.max(g.start + 0.14, g.end - 0.12);
      tl.to(g.pill, {{ opacity: 0, duration: 0.12, ease: "power2.in" }}, exitAt);
      tl.set(g.pill, {{ visibility: "hidden" }}, g.end);
    }}

    tl.set("#root", {{}}, {total_duration_s});
    window.__timelines = window.__timelines || {{}};
    window.__timelines["captions"] = tl;
  </script>
</template>
"""


def main() -> None:
    print("[1/4] Parsing narration script...", flush=True)
    segments = parse_script_segments(SCRIPT_PATH)
    tmp_dir = EP_VO_DIR / "parts_wb"

    print("[2/4] Streaming edge-tts audio + WordBoundary timestamps...", flush=True)
    results = asyncio.run(stream_all_segments(segments, tmp_dir))

    pause_samples = np.zeros(int(PAUSE_BETWEEN_PARTS_S * SAMPLE_RATE), dtype=np.float32)
    tail_samples = np.zeros(int(TAIL_PAD_S * SAMPLE_RATE), dtype=np.float32)

    pieces: list[np.ndarray] = []
    timings: dict[str, dict[str, float]] = {}
    all_words: list[dict] = []
    cursor_samples = 0

    for idx, (name, p_path, seg_words) in enumerate(results):
        pcm = decode_audio_mono(p_path)
        start_s = cursor_samples / SAMPLE_RATE
        dur_s = len(pcm) / SAMPLE_RATE

        for w in seg_words:
            all_words.append(
                {
                    "segment": name,
                    "text": w["text"],
                    "start": round(start_s + w["start"], 3),
                    "end": round(start_s + min(dur_s, w["end"]), 3),
                }
            )

        pieces.append(pcm)
        cursor_samples += len(pcm)
        if idx < len(results) - 1:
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

    print(f"[3/4] Writing voiceover.mp3 + bg_music.wav ({total_duration_s}s)...", flush=True)
    encode_mp3(
        full_vo,
        [HF_ASSETS / "voiceover.mp3", EP_VO_DIR / "voiceover.mp3", PROD_VO_DIR / "ep01_voiceover.mp3"],
    )
    bgm = synthesize_tactical_bgm(total_duration_s)
    write_wav(bgm, [HF_ASSETS / "bg_music.wav", PROJECT_ROOT / "03_production" / "sfx_music" / "ep01_bg_music.wav"])

    groups = group_words_into_phrases(all_words, min_words=3, max_words=4)
    print(f"[4/4] Writing {len(groups)} caption phrase groups ({len(all_words)} words) to captions.html...", flush=True)

    CAPTIONS_HTML.write_text(build_captions_html(groups, total_duration_s), encoding="utf-8")
    (EP_VO_DIR / "word_timings.json").write_text(
        json.dumps({"total_duration_s": total_duration_s, "words": all_words, "groups": groups}, indent=2),
        encoding="utf-8",
    )

    meta = {
        "tts_provider": "edge-tts",
        "voice": VOICE,
        "rate": RATE,
        "voiceover_asset": "assets/voiceover.mp3",
        "bg_music_asset": "assets/bg_music.wav",
        "total_duration_s": total_duration_s,
        "word_count": len(all_words),
        "caption_group_count": len(groups),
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
    (EP_VO_DIR / "audio_timings.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("Captions & audio ready! Total:", total_duration_s, "s | Groups:", len(groups), flush=True)


if __name__ == "__main__":
    main()
