"""Generate Hindi/Hinglish voiceover (hi-IN-MadhurNeural), VTT, BGM, and sync HyperFrames EP01."""

from __future__ import annotations

import asyncio
import html
import json
import re
import sys
from pathlib import Path

import edge_tts
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "02_analysis" / "src"))

from generate_ep01_audio import (  # noqa: E402
    EP_VO_DIR,
    HF_ASSETS,
    PAUSE_BETWEEN_PARTS_S,
    PROD_VO_DIR,
    SAMPLE_RATE,
    TAIL_PAD_S,
    decode_audio_mono,
    encode_mp3,
    synthesize_tactical_bgm,
    write_wav,
)
from generate_ep01_captions import group_words_into_phrases  # noqa: E402

SCRIPT_HI = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "01_script" / "script_hi.txt"
HF_PROJECT = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "05_hyperframes_project"
CAPTIONS_HTML = HF_PROJECT / "compositions" / "captions.html"

VOICE_HI = "hi-IN-MadhurNeural"
RATE_HI = "+5%"
TIMEOUT_HI_S = 25.0


def parse_hindi_segments(path: Path) -> list[tuple[str, str]]:
    """Parse ## Part ... — <segment_key> headings from script_hi.txt."""
    text = path.read_text(encoding="utf-8")
    segments: list[tuple[str, str]] = []
    cur_key: str | None = None
    cur_lines: list[str] = []

    for raw in text.splitlines():
        s = raw.strip()
        m = re.match(r"^##\s+.*?—\s+(\S+)$", s)
        if m:
            if cur_key is not None:
                segments.append((cur_key, " ".join(cur_lines)))
            cur_key = m.group(1).strip()
            cur_lines = []
            continue
        if cur_key is None or not s or s == "---" or s.startswith("#") or s.startswith(">"):
            continue
        cur_lines.append(s)

    if cur_key is not None:
        segments.append((cur_key, " ".join(cur_lines)))
    return segments


async def stream_hi_segment(name: str, text: str, out_dir: Path) -> tuple[str, Path, list[dict]]:
    """Stream edge-tts Hindi/Hinglish audio + WordBoundary with 25s timeout."""
    out_dir.mkdir(parents=True, exist_ok=True)
    part_path = out_dir / f"{name}.mp3"
    words_path = out_dir / f"{name}.words.json"

    for attempt in range(2):
        comm = edge_tts.Communicate(text, voice=VOICE_HI, rate=RATE_HI, boundary="WordBoundary")
        audio_bytes = bytearray()
        words: list[dict] = []

        async def _run() -> None:
            async for msg in comm.stream():
                if msg["type"] == "audio":
                    audio_bytes.extend(msg["data"])
                elif msg["type"] == "WordBoundary":
                    st = msg["offset"] / 1e7
                    dur = msg["duration"] / 1e7
                    words.append({"text": msg["text"], "start": round(st, 3), "end": round(st + dur, 3)})

        try:
            print(f"  [edge-tts hi-IN] Streaming {name} (attempt {attempt + 1})...", flush=True)
            await asyncio.wait_for(_run(), timeout=TIMEOUT_HI_S)
            part_path.write_bytes(bytes(audio_bytes))
            words_path.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
            print(f"  [edge-tts hi-IN] Done {name}: {len(words)} words", flush=True)
            return name, part_path, words
        except Exception as exc:
            print(f"  [edge-tts hi-IN] {name} attempt {attempt + 1} failed: {type(exc).__name__}", flush=True)
            if attempt == 1:
                raise
    raise RuntimeError(f"Failed Hindi TTS for {name}")


async def stream_all_hi(segments: list[tuple[str, str]], out_dir: Path) -> list[tuple[str, Path, list[dict]]]:
    out: list[tuple[str, Path, list[dict]]] = []
    for name, txt in segments:
        out.append(await stream_hi_segment(name, txt, out_dir))
    return out


def fmt_vtt_ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{rem:03d}"


def write_vtt(groups: list[dict], out_path: Path) -> None:
    lines = ["WEBVTT", ""]
    for i, g in enumerate(groups, start=1):
        phrase = " ".join(w["text"] for w in g["words"])
        lines.append(str(i))
        lines.append(f"{fmt_vtt_ts(g['start'])} --> {fmt_vtt_ts(g['end'])}")
        lines.append(phrase)
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def build_hindi_captions_html(groups: list[dict], total_duration_s: float) -> str:
    """Build Devanagari-ready HyperFrames captions.html using Poppins."""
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
        js_groups.append({"group": f"#{gid}", "pill": f"#{pid}", "start": g["start"], "end": g["end"], "words": js_words})

    groups_markup = "\n".join(group_divs)
    groups_json = json.dumps(js_groups, ensure_ascii=False)

    return f"""<template>
  <style>
    #root {{
      position: absolute;
      inset: 0;
      overflow: visible;
      pointer-events: none;
      font-family: "Poppins", "Inter", sans-serif;
    }}
    .cap-stage {{
      position: absolute;
      left: 140px;
      right: 140px;
      bottom: 70px;
      height: 92px;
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
      font-family: "Poppins", "Inter", sans-serif;
      font-size: 38px;
      font-weight: 700;
      line-height: 1.25;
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


def sync_project_durations(scenes: dict, total_s: float) -> None:
    """Update hyperframes.json, index.html, bg_stage, hud_overlay, and s01-s06 proportionally."""
    hf_json_path = HF_PROJECT / "hyperframes.json"
    hf_cfg = json.loads(hf_json_path.read_text(encoding="utf-8"))
    hf_cfg["duration"] = total_s
    hf_json_path.write_text(json.dumps(hf_cfg, indent=2) + "\n", encoding="utf-8")

    # index.html
    idx_path = HF_PROJECT / "index.html"
    idx_txt = idx_path.read_text(encoding="utf-8")
    idx_txt = idx_txt.replace('src="assets/voiceover.mp3"', 'src="assets/voiceover_hi.mp3"')
    idx_txt = re.sub(r'data-duration="[0-9.]+"', lambda m: m.group(0), idx_txt)
    # Replace root + global overlays + audio durations
    for cid in ("main", "bg_stage", "hud_overlay", "captions", "voiceover", "bg_music"):
        idx_txt = re.sub(
            rf'(id="{cid}"[^>]*?data-duration=")[0-9.]+(")',
            rf"\g<1>{total_s}\2",
            idx_txt,
            flags=re.S,
        )
    # Fix root id="root" data-duration
    idx_txt = re.sub(
        r'(id="root"[^>]*?data-duration=")[0-9.]+(")',
        rf"\g<1>{total_s}\2",
        idx_txt,
        flags=re.S,
    )
    for sid in ("s01_hook", "s02_round1_scatter", "s03_round2_sample", "s04_round3_bench", "s05_round4_finalists", "s06_outro"):
        sc = scenes[sid]
        idx_txt = re.sub(
            rf'(id="{sid}"[^>]*?data-start=")[0-9.]+("[^>]*?data-duration=")[0-9.]+(")',
            rf"\g<1>{sc['start_s']}\g<2>{sc['slot_duration_s']}\3",
            idx_txt,
            flags=re.S,
        )
    idx_path.write_text(idx_txt, encoding="utf-8")

    # bg_stage.html & hud_overlay.html
    for fname, old_d_pat in [("bg_stage.html", None), ("hud_overlay.html", None)]:
        p = HF_PROJECT / "compositions" / fname
        txt = p.read_text(encoding="utf-8")
        txt = re.sub(r'data-duration="[0-9.]+"', f'data-duration="{total_s}"', txt)
        txt = re.sub(r"duration:\s*[0-9.]+,\s*ease:\s*\"none\"", f'duration: {round(total_s - 0.3, 3)}, ease: "none"', txt)
        if fname == "bg_stage.html":
            half = round(total_s / 2.0, 3)
            txt = re.sub(
                r'tl\.fromTo\("#bg-grid-svg",[^;]+;',
                f'tl.fromTo("#bg-grid-svg", {{ opacity: 0.12 }}, {{ opacity: 0.24, duration: {half}, ease: "power1.inOut" }}, 0);',
                txt,
            )
            txt = re.sub(
                r'tl\.to\("#bg-grid-svg",[^;]+;',
                f'tl.to("#bg-grid-svg", {{ opacity: 0.12, duration: {half}, ease: "power1.inOut" }}, {half});',
                txt,
            )
        p.write_text(txt, encoding="utf-8")

    # Scale s01, s02, s03, s04, s06 timings cleanly
    def scale_scene(filename: str, new_dur: float) -> None:
        p = HF_PROJECT / "compositions" / filename
        txt = p.read_text(encoding="utf-8")
        # Detect old scene duration from first clip data-duration
        m = re.search(r'data-start="0"\s+data-duration="([0-9.]+)"', txt)
        if not m:
            return
        old_dur = float(m.group(1))
        ratio = new_dur / old_dur

        def repl_attr(match: re.Match) -> str:
            st = float(match.group(1))
            du = float(match.group(2))
            nst = round(st * ratio, 3)
            ndu = round(new_dur - nst, 3) if abs((st + du) - old_dur) < 0.05 else round(du * ratio, 3)
            return f'data-start="{nst}" data-duration="{ndu}"'

        txt = re.sub(r'data-start="([0-9.]+)"\s+data-duration="([0-9.]+)"', repl_attr, txt)

        # Scale numeric start positions at end of gsap calls ", <num>);" inside <script>
        parts = txt.split("<script>")
        if len(parts) == 2:
            js = parts[1]
            def repl_js_time(jm: re.Match) -> str:
                val = float(jm.group(1))
                if val == 0.0:
                    return ", 0);"
                nval = round(val * ratio, 3)
                if nval >= new_dur - 0.1:
                    nval = round(new_dur - 0.35, 3)
                return f", {nval});"
            js = re.sub(r",\s*([0-9]+(?:\.[0-9]+)?)\s*\);", repl_js_time, js)
            txt = parts[0] + "<script>" + js
        p.write_text(txt, encoding="utf-8")

    scale_scene("s01_hook.html", scenes["s01_hook"]["slot_duration_s"])
    scale_scene("s02_round1_scatter.html", scenes["s02_round1_scatter"]["slot_duration_s"])
    scale_scene("s03_round2_sample.html", scenes["s03_round2_sample"]["slot_duration_s"])
    scale_scene("s04_round3_bench.html", scenes["s04_round3_bench"]["slot_duration_s"])
    scale_scene("s06_outro.html", scenes["s06_outro"]["slot_duration_s"])

    # Update s05_round4_finalists.html with exact Beat A / Beat B boundary
    s5 = scenes["s05_round4_finalists"]
    a_dur = s5["beat_a_duration_s"]
    b_dur = s5["beat_b_duration_s"]
    tot5 = s5["slot_duration_s"]
    p5 = HF_PROJECT / "compositions" / "s05_round4_finalists.html"
    txt5 = p5.read_text(encoding="utf-8")
    txt5 = re.sub(
        r'id="s05-beat-a-clip" class="clip" data-start="[0-9.]+" data-duration="[0-9.]+"',
        f'id="s05-beat-a-clip" class="clip" data-start="0" data-duration="{a_dur}"',
        txt5,
    )
    txt5 = re.sub(
        r'id="s05-beat-b-clip" class="clip" data-start="[0-9.]+" data-duration="[0-9.]+"',
        f'id="s05-beat-b-clip" class="clip" data-start="{a_dur}" data-duration="{b_dur}"',
        txt5,
    )
    txt5 = re.sub(r",\s*18\.0\);", f", {round(a_dur * 0.48, 3)});", txt5)
    txt5 = re.sub(r",\s*28\.0\);", f", {round(a_dur * 0.75, 3)});", txt5)
    txt5 = re.sub(r",\s*36\.75\);", f", {round(a_dur - 0.35, 3)});", txt5)
    txt5 = re.sub(r",\s*37\.142\);", f", {a_dur});", txt5)
    txt5 = re.sub(r",\s*37\.35\);", f", {round(a_dur + 0.2, 3)});", txt5)
    txt5 = re.sub(r",\s*38\.0\);", f", {round(a_dur + 0.85, 3)});", txt5)
    txt5 = re.sub(r",\s*39\.0\);", f", {round(a_dur + 1.8, 3)});", txt5)
    txt5 = re.sub(r",\s*50\.0\);", f", {round(a_dur + b_dur * 0.28, 3)});", txt5)
    txt5 = re.sub(r",\s*68\.0\);", f", {round(a_dur + b_dur * 0.65, 3)});", txt5)
    txt5 = re.sub(r",\s*85\.45\);", f", {round(tot5 - 0.35, 3)});", txt5)
    p5.write_text(txt5, encoding="utf-8")


def main() -> None:
    print("[1/5] Parsing Hinglish script...", flush=True)
    segments = parse_hindi_segments(SCRIPT_HI)
    tmp_dir = EP_VO_DIR / "parts_hi"

    print(f"[2/5] Streaming {VOICE_HI} @ {RATE_HI} (timeout {TIMEOUT_HI_S}s)...", flush=True)
    results = asyncio.run(stream_all_hi(segments, tmp_dir))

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

    print(f"[3/5] Writing voiceover_hi.mp3 + bg_music.wav ({total_duration_s}s)...", flush=True)
    encode_mp3(
        full_vo,
        [HF_ASSETS / "voiceover_hi.mp3", EP_VO_DIR / "voiceover_hi.mp3", PROD_VO_DIR / "ep01_voiceover_hi.mp3"],
    )
    bgm = synthesize_tactical_bgm(total_duration_s)
    write_wav(bgm, [HF_ASSETS / "bg_music.wav", PROJECT_ROOT / "03_production" / "sfx_music" / "ep01_bg_music.wav"])

    groups = group_words_into_phrases(all_words, min_words=3, max_words=4)
    print(f"[4/5] Writing {len(groups)} Devanagari caption groups + VTT...", flush=True)
    CAPTIONS_HTML.write_text(build_hindi_captions_html(groups, total_duration_s), encoding="utf-8")
    write_vtt(groups, EP_VO_DIR / "voiceover_hi.vtt")
    write_vtt(groups, HF_ASSETS / "voiceover_hi.vtt")
    (EP_VO_DIR / "word_timings_hi.json").write_text(
        json.dumps({"total_duration_s": total_duration_s, "words": all_words, "groups": groups}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    scenes = {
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
    }
    (EP_VO_DIR / "audio_timings_hi.json").write_text(
        json.dumps({"voice": VOICE_HI, "rate": RATE_HI, "total_duration_s": total_duration_s, "scenes": scenes}, indent=2),
        encoding="utf-8",
    )

    print("[5/5] Syncing HyperFrames scenes & index.html...", flush=True)
    sync_project_durations(scenes, total_duration_s)
    print("Hinglish build complete! Total duration:", total_duration_s, "s | Groups:", len(groups), flush=True)


if __name__ == "__main__":
    main()
