"""Restore ep01_replacing_salah HyperFrames project back to the English version (286.324s)."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "02_analysis" / "src"))

from generate_ep01_audio import (  # noqa: E402
    EP_VO_DIR,
    HF_ASSETS,
    synthesize_tactical_bgm,
    write_wav,
)
from generate_ep01_captions import (  # noqa: E402
    CAPTIONS_HTML,
    HF_PROJECT,
    build_captions_html,
    main as generate_english_captions_and_audio,
)


def restore_english_timings(scenes: dict, total_s: float) -> None:
    """Restore hyperframes.json, index.html, bg_stage, hud_overlay, and s01-s06 to English timings."""
    hf_json_path = HF_PROJECT / "hyperframes.json"
    hf_cfg = json.loads(hf_json_path.read_text(encoding="utf-8"))
    hf_cfg["duration"] = total_s
    hf_json_path.write_text(json.dumps(hf_cfg, indent=2) + "\n", encoding="utf-8")

    # 1. index.html
    idx_path = HF_PROJECT / "index.html"
    idx_txt = idx_path.read_text(encoding="utf-8")
    idx_txt = idx_txt.replace('src="assets/voiceover_hi.mp3"', 'src="assets/voiceover.mp3"')
    idx_txt = idx_txt.replace('src="assets/voiceover.wav"', 'src="assets/voiceover.mp3"')
    for cid in ("root", "bg_stage", "hud_overlay", "captions", "voiceover", "bg_music"):
        idx_txt = re.sub(
            rf'(id="{cid}"[^>]*?data-duration=")[0-9.]+(")',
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

    # 2. bg_stage.html & hud_overlay.html
    for fname in ("bg_stage.html", "hud_overlay.html"):
        p = HF_PROJECT / "compositions" / fname
        txt = p.read_text(encoding="utf-8")
        txt = re.sub(r'data-duration="[0-9.]+"', f'data-duration="{total_s}"', txt)
        txt = re.sub(r'duration:\s*[0-9.]+,\s*ease:\s*"none"', f'duration: {round(total_s - 0.3, 3)}, ease: "none"', txt)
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

    # 3. Scale s01, s02, s03, s04, s06 back to original English slot durations
    def restore_scene(filename: str, target_dur: float) -> None:
        p = HF_PROJECT / "compositions" / filename
        txt = p.read_text(encoding="utf-8")
        m = re.search(r'data-start="0(?:\.0)?"\s+data-duration="([0-9.]+)"', txt)
        if not m:
            return
        cur_dur = float(m.group(1))
        ratio = target_dur / cur_dur

        def repl_attr(match: re.Match) -> str:
            st = float(match.group(1))
            du = float(match.group(2))
            nst = 0.0 if st == 0.0 else round(st * ratio, 3)
            ndu = round(target_dur - nst, 3) if abs((st + du) - cur_dur) < 0.05 else round(du * ratio, 3)
            st_str = "0" if st == 0.0 and "." not in match.group(1) else ("0.0" if st == 0.0 else str(nst))
            return f'data-start="{st_str}" data-duration="{ndu}"'

        txt = re.sub(r'data-start="([0-9.]+)"\s+data-duration="([0-9.]+)"', repl_attr, txt)

        if abs(cur_dur - target_dur) > 0.05:
            parts = txt.split("<script>")
            if len(parts) == 2:
                js = parts[1]

                def repl_js_time(jm: re.Match) -> str:
                    val = float(jm.group(1))
                    if val == 0.0:
                        return ", 0);"
                    nval = round(val * ratio, 3)
                    if nval >= target_dur - 0.1:
                        nval = round(target_dur - 0.35, 3)
                    return f", {nval});"

                js = re.sub(r",\s*([0-9]+(?:\.[0-9]+)?)\s*\);", repl_js_time, js)
                txt = parts[0] + "<script>" + js
        p.write_text(txt, encoding="utf-8")

    restore_scene("s01_hook.html", scenes["s01_hook"]["slot_duration_s"])
    restore_scene("s02_round1_scatter.html", scenes["s02_round1_scatter"]["slot_duration_s"])
    restore_scene("s03_round2_sample.html", scenes["s03_round2_sample"]["slot_duration_s"])
    restore_scene("s04_round3_bench.html", scenes["s04_round3_bench"]["slot_duration_s"])
    restore_scene("s06_outro.html", scenes["s06_outro"]["slot_duration_s"])

    # 4. Restore s05_round4_finalists.html exact Beat A / Beat B landmarks
    s5 = scenes["s05_round4_finalists"]
    a_dur = s5["beat_a_duration_s"]
    b_dur = s5["beat_b_duration_s"]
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
    # Restore Beat A & Beat B cue timestamps
    replacements = [
        (r'tl\.to\("#s05-radar-img", \{ scale: 1\.15,[^\n]+', 'tl.to("#s05-radar-img", { scale: 1.15, y: 60, duration: 4.0, ease: "power2.inOut" }, 18.0);'),
        (r'tl\.to\("#s05-radar-img", \{ scale: 1\.0,[^\n]+', 'tl.to("#s05-radar-img", { scale: 1.0, y: 0, duration: 4.0, ease: "power2.inOut" }, 28.0);'),
        (r'tl\.to\("#s05-beat-a",[^\n]+', 'tl.to("#s05-beat-a", { opacity: 0, filter: "blur(6px)", duration: 0.3, ease: "power2.in" }, 36.75);'),
        (r'tl\.fromTo\("#s05-pitch-box",[^\n]+', f'tl.fromTo("#s05-pitch-box", {{ opacity: 0, x: -30 }}, {{ opacity: 1, x: 0, duration: 0.45, ease: "power4.out" }}, {a_dur});'),
        (r'tl\.fromTo\("#s05-right-akho",[^\n]+', f'tl.fromTo("#s05-right-akho", {{ opacity: 0, x: 45 }}, {{ opacity: 1, x: 0, duration: 0.45, ease: "power4.out" }}, {round(a_dur + 0.208, 3)});'),
        (r'tl\.fromTo\("#s05-lt2",[^\n]+', f'tl.fromTo("#s05-lt2", {{ opacity: 0, y: 24 }}, {{ opacity: 1, y: 0, duration: 0.4, ease: "power3.out" }}, {round(a_dur + 0.858, 3)});'),
        (r'tl\.to\("#s05-pitch-img", \{ scale: 1\.16,[^\n]+', 'tl.to("#s05-pitch-img", { scale: 1.16, y: -45, duration: 6.0, ease: "power2.inOut" }, 50.0);'),
        (r'tl\.to\("#s05-pitch-img", \{ scale: 1\.04,[^\n]+', 'tl.to("#s05-pitch-img", { scale: 1.04, y: 0, duration: 6.0, ease: "power2.inOut" }, 68.0);'),
        (r'tl\.to\("#s05-beat-b",[^\n]+', 'tl.to("#s05-beat-b", { opacity: 0, duration: 0.25, ease: "power2.in" }, 85.45);'),
    ]
    for pat, rep in replacements:
        txt5 = re.sub(pat, rep, txt5)
    p5.write_text(txt5, encoding="utf-8")


def main() -> None:
    vo_mp3 = HF_ASSETS / "voiceover.mp3"
    words_json = EP_VO_DIR / "word_timings.json"
    timings_json = EP_VO_DIR / "audio_timings.json"

    if not (vo_mp3.exists() and words_json.exists() and timings_json.exists()):
        print("[1/4] Missing cached English audio/timings; regenerating via edge-tts...", flush=True)
        generate_english_captions_and_audio()
    else:
        print("[1/4] Reusing intact English voiceover.mp3 & word_timings.json...", flush=True)

    meta = json.loads(timings_json.read_text(encoding="utf-8"))
    wt = json.loads(words_json.read_text(encoding="utf-8"))
    total_s = float(meta["total_duration_s"])
    groups = wt["groups"]
    scenes = meta["scenes"]

    print(f"[2/4] Rebuilding bg_music.wav at {total_s}s...", flush=True)
    bgm = synthesize_tactical_bgm(total_s)
    write_wav(bgm, [HF_ASSETS / "bg_music.wav", PROJECT_ROOT / "03_production" / "sfx_music" / "ep01_bg_music.wav"])

    print(f"[3/4] Writing {len(groups)} English caption groups (Oswald/Inter) to captions.html...", flush=True)
    CAPTIONS_HTML.write_text(build_captions_html(groups, total_s), encoding="utf-8")

    print("[4/4] Syncing index.html, hyperframes.json, and scenes s01-s06...", flush=True)
    restore_english_timings(scenes, total_s)
    print(f"English restore complete! Total duration: {total_s}s | Groups: {len(groups)}", flush=True)


if __name__ == "__main__":
    main()
