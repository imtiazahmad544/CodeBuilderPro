"""Unit tests, end-to-end 720p render test, and batch runner acceptance tests (SPEC v1.4 §15)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from image2video.animate import (
    PRESET_CATALOGUE,
    SLIDE_PRESETS,
    build_segment_filter,
    compute_slide_positions,
)
from image2video.batch import run_batch
from image2video.captions import (
    CaptionStyle,
    SegmentCaptionInput,
    balance_side_stack_blocks,
    build_ass_content,
    preview_caption,
    resolve_available_fonts,
)
from image2video.config import (
    AUDIO_VIZ_QUADRANTS,
    AUDIO_VIZ_STYLES,
    CAPTION_FONTS,
    CAPTION_POSITIONS,
    CAPTION_SIZE_SCALES,
    CAPTION_STYLES,
    COLOR_FILTERS,
    SIDE_SIZE_PATTERNS,
    VISUAL_EFFECTS,
    PipelineConfig,
    resolve_settings,
)
from image2video.effects import apply_post_fx_graph, extract_audio_viz_frames
from image2video.probe import _extract_rgb_frame, hex_to_rgb
from image2video.project import ProjectValidationError, discover_images, load_and_validate_project
from image2video.render import render_project
from image2video.timings import (
    WordTiming,
    compute_segment_duration,
    compute_total_duration,
    estimate_word_timings,
)
from image2video.tts import (
    discover_ref_voices,
    get_voice_options_for_engine,
    resolve_voice_ref_candidate,
    validate_voice_for_engine,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_PROJECT = REPO_ROOT / "sample_project"


def _make_test_image(path: Path, color: str = "0x2563eb", w: int = 640, h: int = 360) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={w}x{h}:d=0.1",
            "-frames:v",
            "1",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed creating test image {path}: {res.stderr}")


class TestDurationAndPrecedence(unittest.TestCase):
    def test_duration_math_spec_15_1_1(self) -> None:
        # First entry: 3.2s audio + 0.5s hold + 0s gap = 3.7s
        gap1, dur1 = compute_segment_duration(3.2, 0.5, is_first=True, gap_sec=0.15)
        self.assertEqual(gap1, 0.0)
        self.assertAlmostEqual(dur1, 3.7, places=4)

        # Later entry: same audio + hold + 0.15s gap = 3.85s
        gap2, dur2 = compute_segment_duration(3.2, 0.5, is_first=False, gap_sec=0.15)
        self.assertEqual(gap2, 0.15)
        self.assertAlmostEqual(dur2, 3.85, places=4)

        # Empty text -> 1.0s minimum before hold/gap
        gap3, dur3 = compute_segment_duration(0.0, 0.0, is_first=False, gap_sec=0.15)
        self.assertEqual(gap3, 0.15)
        self.assertAlmostEqual(dur3, 1.15, places=4)

        # Predicted total = sum(D) - fade overlaps (0.3s per join)
        total_fade = compute_total_duration([dur1, dur2, dur3], transition="fade")
        self.assertAlmostEqual(total_fade, (3.7 + 3.85 + 1.15) - 2 * 0.30, places=4)

        total_none = compute_total_duration([dur1, dur2, dur3], transition="none")
        self.assertAlmostEqual(total_none, 3.7 + 3.85 + 1.15, places=4)

    def test_settings_precedence_widgets_always_win(self) -> None:
        cfg, sources = resolve_settings(
            widget_overrides={"resolution": "1080p", "caption_word_color": "cyan"},
            config_json={"resolution": "720p", "caption_word_color": "purple", "transition": "none"},
        )
        self.assertEqual(cfg.resolution, "1080p")
        self.assertEqual(sources["resolution"], "widget")
        self.assertEqual(cfg.caption_word_color, "cyan")
        self.assertEqual(sources["caption_word_color"], "widget")
        self.assertEqual(cfg.transition, "none")
        self.assertEqual(sources["transition"], "config.json")
        self.assertEqual(sources["caption_font"], "default")


class TestImageDiscovery(unittest.TestCase):
    def test_mixed_formats_and_numeric_sort_15_1_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img_dir = Path(tmp) / "images"
            img_dir.mkdir()
            for name in ("10.webp", "2.PNG", "1.jpg", "3.jpeg", "notes.txt", "cover_extra.png"):
                (img_dir / name).write_bytes(b"stub")
            found, skipped = discover_images(img_dir)
            self.assertEqual([p.name for p in found], ["1.jpg", "2.PNG", "3.jpeg", "10.webp"])
            self.assertEqual(len(skipped), 2)


class TestAnimationsAndSlides(unittest.TestCase):
    def test_all_15_presets_across_resolutions_15_1_3(self) -> None:
        self.assertEqual(len(PRESET_CATALOGUE), 15)
        for res_name, (w, h) in (("720p", (1280, 720)), ("1080p", (1920, 1080)), ("2K", (2560, 1440)), ("4K", (3840, 2160))):
            for preset in PRESET_CATALOGUE:
                spec = build_segment_filter(
                    preset=preset,
                    duration=3.0,
                    width=w,
                    height=h,
                    fps=30,
                    use_scale_cuda=False,
                    fade_in=(preset == "zoom_in"),
                    fade_out=(preset == "kenburns_diag"),
                )
                self.assertIn(f"{w}x{h}", spec.filter_complex, f"Missing dimensions for {preset} @ {res_name}")
                self.assertIn("fps=30", spec.filter_complex)
                if preset not in SLIDE_PRESETS:
                    # Upscale target >= 1.25x output size so zoom never leaves empty edges
                    self.assertIn(f"scale={int(round(w * 1.35))}:", spec.filter_complex)
                    self.assertIn("zoompan=", spec.filter_complex)

    def test_gpu_scale_cuda_flag_15_1_7(self) -> None:
        spec_cuda = build_segment_filter("zoom_in", 2.0, 1280, 720, use_scale_cuda=True)
        self.assertIn("scale_cuda=", spec_cuda.filter_complex)
        spec_cpu = build_segment_filter("zoom_in", 2.0, 1280, 720, use_scale_cuda=False)
        self.assertNotIn("scale_cuda=", spec_cpu.filter_complex)
        self.assertIn("flags=lanczos", spec_cpu.filter_complex)

    def test_slide_preset_positions_and_real_frame_coverage_15_1_6(self) -> None:
        info = compute_slide_positions("slide_from_left", 1280, 720, slide_zoom=1.25)
        self.assertEqual(info["start_xy"], (0, 0))
        self.assertEqual(info["end_xy"], (-320, 0))  # -0.25 * 1280 = -320
        self.assertEqual(info["scaled_h"], 720)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            img = tmp_dir / "slide.png"
            seg = tmp_dir / "slide.mp4"
            # Gradient image so first and last frame differ visibly
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "gradients=s=640x360:c0=0x1d4ed8:c1=0xf59e0b:nb_colors=2:x0=0:y0=0:x1=640:y1=0",
                    "-frames:v",
                    "1",
                    str(img),
                ],
                check=True,
            )
            fspec = build_segment_filter("slide_from_left", duration=1.5, width=640, height=360, fps=30)
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-loop",
                    "1",
                    "-t",
                    f"{fspec.duration:.6f}",
                    "-i",
                    str(img),
                    "-filter_complex",
                    fspec.filter_complex,
                    "-map",
                    fspec.output_label,
                    "-r",
                    "30",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(seg),
                ],
                check=True,
            )
            f_first = _extract_rgb_frame(seg, 0.0, 640, 360)
            f_mid = _extract_rgb_frame(seg, 0.75, 640, 360)
            f_last = _extract_rgb_frame(seg, 1.43, 640, 360)

            # Top edge row (y=0) must have non-black pixels across first, middle, last
            for label, buf in (("first", f_first), ("mid", f_mid), ("last", f_last)):
                top_row_luma = sum(buf[i] + buf[i + 1] + buf[i + 2] for i in range(0, 640 * 3, 3)) / (640 * 3)
                self.assertGreater(top_row_luma, 15.0, f"Top edge black on {label} frame")
            self.assertNotEqual(f_first, f_last, "Slide frame did not move from start to end")


class TestCaptionsAndPreview(unittest.TestCase):
    def test_ass_karaoke_tags_and_colors_15_1_4(self) -> None:
        cfg = PipelineConfig(
            resolution="720p",
            caption_word_color="yellow",
            caption_base_color="white",
            caption_box_color="purple",
            caption_position="centre",
        )
        style = CaptionStyle.from_config(cfg)
        self.assertEqual(style.font_size, 65)  # 9% of 720 = 64.8 -> 65
        self.assertEqual(style.ass_alignment, 5)  # centre
        # PrimaryColour = yellow (#FFD21F -> &H001FD2FF), SecondaryColour = white (&H00FFFFFF)
        self.assertEqual(style.primary_ass_color, "&H001FD2FF")
        self.assertEqual(style.secondary_ass_color, "&H00FFFFFF")

        words = [
            WordTiming("First", 0.0, 0.4),
            WordTiming("three", 0.4, 0.9),
            WordTiming("words", 0.9, 1.5),
        ]
        ass_text = build_ass_content([SegmentCaptionInput(0.0, 2.0, 0.0, words)], style)
        self.assertIn("Style: Default,", ass_text)
        self.assertIn("Style: PillCard,", ass_text)
        self.assertIn("Style: KaraokeGlow,", ass_text)
        self.assertIn("{\\k40}FIRST {\\k50}THREE {\\k60}WORDS", ass_text)

    def test_all_17_fonts_and_side_stack_balance_and_pill_boxes(self) -> None:
        avail = resolve_available_fonts()
        self.assertEqual(len(CAPTION_FONTS), 17)
        for font_name in CAPTION_FONTS:
            self.assertIn(font_name, avail, f"Missing font file for {font_name}")

        for font_name, box_key in (
            ("Bebas Neue", "slate_glass"),
            ("Archivo Black", "crimson"),
            ("Playfair Display Black", "purple"),
        ):
            cfg = PipelineConfig(
                resolution="1080p",
                caption_font=font_name,
                caption_box_color=box_key,
                caption_style="bottom_karaoke",
            )
            style = CaptionStyle.from_config(cfg)
            self.assertEqual(style.font_name, font_name)
            ass_text = build_ass_content(
                [SegmentCaptionInput(0.0, 2.5, 0.0, [WordTiming("BUILT", 0.0, 0.5), WordTiming("TO", 0.5, 1.0), WordTiming("LAST", 1.0, 1.5)])],
                style,
            )
            self.assertIn(style.ass_font_family, ass_text)
            self.assertIn("PillCard", ass_text)

        # Side stack must avoid 1-word orphans, NEVER use \fscx distortion, and have NO black SidePanel scrim
        long_words = [WordTiming(w, i * 0.2, (i + 1) * 0.2) for i, w in enumerate("FIRST THE IDEA LOOKS SIMPLE UNTIL YOU BUILD IT".split())]
        blocks = balance_side_stack_blocks(long_words)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(len(blocks[0]), 3)
        self.assertTrue(all(len(line) >= 2 for line in blocks[0]))

        side_cfg = PipelineConfig(resolution="720p", caption_font="Archivo Black", caption_style="side_stack")
        side_ass = build_ass_content([SegmentCaptionInput(0.0, 3.0, 0.0, long_words)], CaptionStyle.from_config(side_cfg))
        self.assertNotIn("\\fscx", side_ass)
        self.assertNotIn("SidePanel", side_ass)
        self.assertIn("SideAccent", side_ass)
        self.assertIn("SideGlow", side_ass)

    def test_9_positions_6_styles_size_variations_and_audio_viz_with_mic(self) -> None:
        self.assertEqual(len(CAPTION_POSITIONS), 9)
        self.assertEqual(len(CAPTION_STYLES), 6)
        self.assertEqual(len(CAPTION_SIZE_SCALES), 5)
        self.assertEqual(len(SIDE_SIZE_PATTERNS), 6)
        self.assertEqual(len(AUDIO_VIZ_QUADRANTS), 4)
        self.assertEqual(len(AUDIO_VIZ_STYLES), 3)

        # Verify all 9 anchor positions stay cleanly inside 1280x720 bounds
        for pos in CAPTION_POSITIONS:
            st = CaptionStyle.from_config(PipelineConfig(resolution="720p", caption_position=pos))
            cx, cy = st.resolve_anchor_xy(420.0, 90.0)
            self.assertGreaterEqual(cx - 210.0, 10.0, f"Left overflow for {pos}")
            self.assertLessEqual(cx + 210.0, 1270.0, f"Right overflow for {pos}")
            self.assertGreaterEqual(cy - 45.0, 10.0, f"Top overflow for {pos}")
            self.assertLessEqual(cy + 45.0, 710.0, f"Bottom overflow for {pos}")

        # Verify size variations scale font size monotonically + dynamic_pop adds bounce tag
        sizes = {}
        for size_key in CAPTION_SIZE_SCALES:
            st = CaptionStyle.from_config(PipelineConfig(resolution="720p", caption_size=size_key))
            sizes[size_key] = st.font_size
        self.assertLess(sizes["compact"], sizes["standard"])
        self.assertLess(sizes["standard"], sizes["large"])
        self.assertLess(sizes["large"], sizes["headline"])

        words = [WordTiming("WE", 0.0, 0.35), WordTiming("BUILD", 0.35, 0.7), WordTiming("FAST", 0.7, 1.2)]
        seg = SegmentCaptionInput(0.0, 2.0, 0.0, words)

        # Check all 4 new caption styles + equalizer + mic across quadrants
        for st_name, quad in (
            ("word_spotlight", "top_left"),
            ("kinetic_underline", "top_right"),
            ("split_badge", "bottom_left"),
            ("typewriter_reveal", "bottom_right"),
        ):
            cfg = PipelineConfig(
                resolution="720p",
                caption_style=st_name,
                caption_position="upper_third",
                caption_size="dynamic_pop",
                audio_viz_enabled=True,
                audio_viz_quadrant=quad,
                audio_viz_mic=True,
                audio_viz_style="mirror_bars",
            )
            viz_frames = extract_audio_viz_frames(None, 2.0, viz_fps=12, num_bars=10)
            self.assertEqual(len(viz_frames), 24)
            self.assertEqual(len(viz_frames[0]), 10)
            ass_txt = build_ass_content([seg], CaptionStyle.from_config(cfg), audio_viz_frames=viz_frames)
            self.assertIn("VizGraphic", ass_txt)
            self.assertIn("VizPill", ass_txt)
            if st_name in ("kinetic_underline", "split_badge"):
                self.assertIn("\\fscx88\\fscy88", ass_txt)

    def test_all_12_color_filters_and_10_visual_effects_compile_in_ffmpeg(self) -> None:
        self.assertEqual(len(COLOR_FILTERS) - 1, 12)
        self.assertEqual(len(VISUAL_EFFECTS) - 1, 10)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            img = tmp_dir / "fx_src.png"
            _make_test_image(img, color="0x334155", w=320, h=180)
            for cf in COLOR_FILTERS:
                if cf == "none":
                    continue
                parts = apply_post_fx_graph("[0:v]", "[vout]", cf, "none", 320, 180, fps=15)
                out_mp4 = tmp_dir / f"cf_{cf}.mp4"
                res = subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", "0.3", "-r", "15",
                        "-i", str(img), "-filter_complex", ";".join(parts), "-map", "[vout]",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_mp4),
                    ],
                    capture_output=True, text=True,
                )
                self.assertEqual(res.returncode, 0, f"Color filter '{cf}' failed: {res.stderr}")
            for ve in VISUAL_EFFECTS:
                if ve == "none":
                    continue
                parts = apply_post_fx_graph("[0:v]", "[vout]", "none", ve, 320, 180, fps=15)
                out_mp4 = tmp_dir / f"ve_{ve}.mp4"
                res = subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", "0.3", "-r", "15",
                        "-i", str(img), "-filter_complex", ";".join(parts), "-map", "[vout]",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_mp4),
                    ],
                    capture_output=True, text=True,
                )
                self.assertEqual(res.returncode, 0, f"Visual effect '{ve}' failed: {res.stderr}")

            # Verify black_and_white + prism_glow remains neutral grayscale (no YUV screen magenta shift)
            bw_parts = apply_post_fx_graph("[0:v]", "[vout]", "black_and_white", "prism_glow", 160, 90, fps=15)
            bw_raw = subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", "0.2", "-r", "15",
                    "-i", str(img), "-filter_complex", ";".join(bw_parts), "-map", "[vout]",
                    "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                ],
                capture_output=True,
                check=True,
            ).stdout
            max_chroma_diff = max(abs(bw_raw[i] - bw_raw[i + 1]) for i in range(0, len(bw_raw) - 2, 3))
            self.assertLessEqual(max_chroma_diff, 4, f"B&W + prism_glow leaked chroma: diff={max_chroma_diff}")

    def test_preview_caption_both_styles_15_1_5(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            img = tmp_dir / "1.jpg"
            _make_test_image(img, color="0x1e293b", w=1280, h=720)

            # Bottom karaoke preview
            out_bottom = tmp_dir / "preview_bottom.png"
            cfg_b = PipelineConfig(resolution="720p", caption_style="bottom_karaoke", caption_word_color="yellow")
            preview_caption(img, cfg_b, out_bottom)
            self.assertTrue(out_bottom.exists())
            self.assertGreater(out_bottom.stat().st_size, 5000)

            # Side stack preview
            out_side = tmp_dir / "preview_side.png"
            cfg_s = PipelineConfig(
                resolution="720p",
                caption_style="side_stack",
                caption_side="left",
                caption_side_size="larger_smaller_larger",
                side_topbottom_color="white",
                side_middle_color="cyan",
            )
            preview_caption(img, cfg_s, out_side)
            self.assertTrue(out_side.exists())
            self.assertGreater(out_side.stat().st_size, 5000)

            # Verify side_middle_color (cyan) pixels appear inside left 35% column
            raw = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(out_side), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                capture_output=True,
                check=True,
            ).stdout
            cr, cg, cb = hex_to_rgb("#22D3EE")
            hits = 0
            col_w = int(round(1280 * 0.35))
            for y in range(720):
                row = y * 1280 * 3
                for x in range(col_w):
                    p = row + x * 3
                    if abs(raw[p] - cr) <= 50 and abs(raw[p + 1] - cg) <= 50 and abs(raw[p + 2] - cb) <= 50:
                        hits += 1
            self.assertGreater(hits, 40, "Expected cyan middle-line pixels inside left 35% side_stack column")


class TestEndToEndAndBatch(unittest.TestCase):
    def test_end_to_end_sample_project_720p_15_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "sample_copy"
            shutil.copytree(SAMPLE_PROJECT, proj)
            # Make sure sample images exist cleanly
            outcome = render_project(proj, silent_test=True, force_tts=True)
            self.assertTrue(outcome.output_video.exists())
            self.assertTrue(outcome.probe.passed, f"Probe failed: {outcome.probe.failures}")
            self.assertEqual((outcome.probe.width, outcome.probe.height), (1280, 720))
            self.assertEqual(outcome.probe.r_frame_rate, "30/1")
            self.assertEqual(outcome.probe.avg_frame_rate, "30/1")
            self.assertTrue(outcome.probe.has_audio)
            self.assertEqual(outcome.probe.audio_codec, "aac")
            self.assertLessEqual(outcome.probe.duration_diff, 0.5)
            self.assertGreaterEqual(outcome.probe.caption_pixels_found, 20)
            self.assertTrue(outcome.probe.karaoke_direction_ok)
            self.assertTrue(outcome.manifest_path.exists())

    def test_end_to_end_fx_filter_word_spotlight_and_equalizer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "fx_copy"
            shutil.copytree(SAMPLE_PROJECT, proj)
            outcome = render_project(
                proj,
                widget_overrides={
                    "resolution": "720p",
                    "caption_style": "word_spotlight",
                    "caption_position": "upper_third",
                    "caption_size": "large",
                    "audio_viz_enabled": True,
                    "audio_viz_quadrant": "bottom_right",
                    "audio_viz_mic": True,
                    "color_filter": "cinematic",
                    "visual_effect": "beating",
                },
                silent_test=True,
                force_tts=True,
            )
            self.assertTrue(outcome.output_video.exists())
            self.assertTrue(outcome.probe.passed, f"Probe failed: {outcome.probe.failures}")
            ass_text = outcome.ass_path.read_text(encoding="utf-8")
            self.assertIn("VizGraphic", ass_text)
            self.assertIn("VizPill", ass_text)

    def test_batch_runner_4_projects_acceptance_15_3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp) / "batch_root"
            parent.mkdir()

            # 1. Valid unrendered
            p1 = parent / "01_unrendered"
            shutil.copytree(SAMPLE_PROJECT, p1)

            # 2. Valid already rendered (render it first)
            p2 = parent / "02_already_rendered"
            shutil.copytree(SAMPLE_PROJECT, p2)
            render_project(p2, silent_test=True)

            # 3. Valid rendered, then script.json changed after render
            p3 = parent / "03_changed_script"
            shutil.copytree(SAMPLE_PROJECT, p3)
            render_project(p3, silent_test=True)
            time.sleep(0.05)
            script3 = json.loads((p3 / "script.json").read_text(encoding="utf-8"))
            script3["entries"][0]["text"] = "Updated narration text after initial render."
            (p3 / "script.json").write_text(json.dumps(script3, indent=2), encoding="utf-8")

            # 4. Invalid (missing image)
            p4 = parent / "04_invalid"
            shutil.copytree(SAMPLE_PROJECT, p4)
            (p4 / "images" / "2.png").unlink()

            summary1 = run_batch(parent_dir=parent, silent_test=True)
            by_name1 = {item.project_name: item for item in summary1.items}
            self.assertEqual(by_name1["01_unrendered"].status, "RENDERED")
            self.assertEqual(by_name1["02_already_rendered"].status, "SKIPPED")
            self.assertEqual(by_name1["03_changed_script"].status, "RENDERED")
            self.assertEqual(by_name1["04_invalid"].status, "INVALID")
            self.assertIn("2.png", by_name1["04_invalid"].reason)
            self.assertTrue(summary1.report_json and summary1.report_json.exists())
            self.assertTrue(summary1.report_csv and summary1.report_csv.exists())

            # Re-running immediately must skip all 3 valid projects and render nothing
            summary2 = run_batch(parent_dir=parent, silent_test=True)
            self.assertEqual(summary2.totals["rendered"], 0)
            self.assertEqual(summary2.totals["skipped"], 3)
            self.assertEqual(summary2.totals["invalid"], 1)


class TestReferenceVoices(unittest.TestCase):
    def test_ref_voices_library_languages_genders_duration_and_signal(self) -> None:
        import math
        import struct
        import wave

        ref_root = REPO_ROOT / "ref_voices"
        self.assertTrue(ref_root.exists(), "ref_voices directory missing")
        self.assertTrue((ref_root / "manifest.json").exists(), "ref_voices/manifest.json missing")

        voices = discover_ref_voices(ref_root)
        self.assertEqual(len(voices), 24, f"Expected 24 ref voices (6x4), found {len(voices)}")

        expected_langs = {"german", "russian", "japanese", "korean", "italian", "spanish"}
        by_lang: dict[str, list[dict]] = {}
        for v in voices:
            by_lang.setdefault(v["language"], []).append(v)

        self.assertEqual(set(by_lang.keys()), expected_langs)

        for lang, items in by_lang.items():
            self.assertEqual(len(items), 4, f"{lang} must have 4 voices")
            males = [i for i in items if i["gender"] == "male"]
            females = [i for i in items if i["gender"] == "female"]
            self.assertEqual(len(males), 2, f"{lang} must have 2 male voices")
            self.assertEqual(len(females), 2, f"{lang} must have 2 female voices")

            for item in items:
                wav_path = REPO_ROOT / item["relative_path"]
                self.assertTrue(wav_path.exists(), f"Missing WAV: {wav_path}")
                with wave.open(str(wav_path), "rb") as wf:
                    sr = wf.getframerate()
                    ch = wf.getnchannels()
                    sw = wf.getsampwidth()
                    n_frames = wf.getnframes()
                    dur = n_frames / float(sr)
                    self.assertEqual(sr, 24000, f"Unexpected sample rate for {wav_path}")
                    self.assertEqual(ch, 1, f"Expected mono WAV for {wav_path}")
                    self.assertEqual(sw, 2, f"Expected PCM16 WAV for {wav_path}")
                    self.assertGreaterEqual(dur, 14.5, f"Too short ({dur:.2f}s): {wav_path}")
                    self.assertLessEqual(dur, 15.5, f"Too long ({dur:.2f}s): {wav_path}")

                    raw = wf.readframes(n_frames)
                    samples = struct.unpack(f"<{n_frames}h", raw)
                    # Check active speech RMS across start (0.5-4.5s), middle (5-9.5s), tail (10-13.5s)
                    for label, s0, s1 in (("start", 0.5, 4.5), ("mid", 5.0, 9.5), ("end", 10.0, 13.5)):
                        sl = samples[int(s0 * sr) : int(s1 * sr)]
                        rms = math.sqrt(sum(x * x for x in sl) / max(1, len(sl)))
                        self.assertGreater(rms, 300.0, f"Low/silent speech in {label} of {wav_path} (rms={rms:.1f})")

        # Validate integration with Chatterbox engine selector & validation
        opts = get_voice_options_for_engine("chatterbox", ref_voices_dir=ref_root)
        opt_values = {val for val, _ in opts}
        self.assertIn("ref_voices/german/female_tanja.wav", opt_values)
        validate_voice_for_engine("chatterbox", "ref_voices/japanese/male_keita.wav", strict=True)
        resolved = resolve_voice_ref_candidate("ref_voices/korean/female_sunhi.wav")
        self.assertIsNotNone(resolved)
        self.assertTrue(resolved.exists())


if __name__ == "__main__":
    unittest.main()
