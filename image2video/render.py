"""Main pipeline orchestrator and CLI entry point (SPEC v1.4 §7, §10.4, §12)."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from image2video.animate import (
    GPUCapabilities,
    build_segment_filter,
    detect_gpu_capabilities,
    select_presets_for_entries,
)
from image2video.captions import (
    DEFAULT_FONTS_DIR,
    CaptionStyle,
    SegmentCaptionInput,
    resolve_available_fonts,
    write_caption_files,
)
from image2video.config import (
    AUDIO_VIZ_QUADRANTS,
    AUDIO_VIZ_STYLES,
    CAPTION_POSITIONS,
    CAPTION_SIZE_SCALES,
    CAPTION_STYLES,
    COLOR_FILTERS,
    SIDE_SIZE_PATTERNS,
    VISUAL_EFFECTS,
    PipelineConfig,
    compute_fingerprint,
    format_resolved_settings,
    sha256_file,
)
from image2video.effects import apply_post_fx_graph, extract_audio_viz_frames
from image2video.probe import ProbeResult, probe_video
from image2video.project import ProjectData, ScriptEntry, load_and_validate_project
from image2video.timings import (
    FADE_OVERLAP_SEC,
    SegmentTiming,
    build_segment_audio,
    compute_segment_duration,
    compute_timeline_positions,
    compute_total_duration,
    estimate_word_timings,
)
from image2video.tts import (
    TTSError,
    TTSResult,
    check_engine_imports,
    create_tts_engine,
    synthesize_entry_cached,
)


@dataclass
class RenderOutcome:
    output_video: Path
    manifest_path: Path
    log_path: Path
    ass_path: Path
    srt_path: Path
    probe: ProbeResult
    predicted_duration: float
    phase_timings: Dict[str, float]
    presets_used: List[str]


def get_system_ram_gb() -> Optional[float]:
    try:
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return kb / (1024.0 * 1024.0)
    except Exception:
        pass
    return None


def _run_logged(
    cmd: List[str],
    log_file: Path,
    label: str,
) -> subprocess.CompletedProcess[str]:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with log_file.open("a", encoding="utf-8") as lf:
        lf.write(f"\n[{ts}] COMMAND ({label}): {' '.join(cmd)}\n")
    res = subprocess.run(cmd, capture_output=True, text=True)
    with log_file.open("a", encoding="utf-8") as lf:
        if res.stdout:
            lf.write(f"[stdout]\n{res.stdout}\n")
        if res.stderr:
            lf.write(f"[stderr]\n{res.stderr}\n")
        lf.write(f"[returncode={res.returncode}]\n")
    return res


def _escape_ffmpeg_filter_path(path: Path) -> str:
    return (
        str(path)
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
    )


def _render_single_segment(
    entry: ScriptEntry,
    preset: str,
    seg_duration: float,
    total_entries: int,
    cfg: PipelineConfig,
    gpu: GPUCapabilities,
    segments_dir: Path,
    log_file: Path,
) -> Tuple[int, Path, float, bool]:
    """Render (or reuse cached) video-only segment MP4."""
    t0 = time.monotonic()
    width, height = cfg.dimensions()
    seg_path = segments_dir / f"seg_{entry.index + 1:02d}.mp4"
    meta_path = segments_dir / f"seg_{entry.index + 1:02d}.meta.json"

    fade_in = entry.index == 0
    fade_out = entry.index == (total_entries - 1)

    seg_key = hashlib.sha256(
        json.dumps(
            {
                "image_sha256": sha256_file(entry.image_path),
                "preset": preset,
                "duration": round(seg_duration, 6),
                "width": width,
                "height": height,
                "fps": cfg.fps,
                "slide_zoom": cfg.slide_zoom,
                "fade_in": fade_in,
                "fade_out": fade_out,
                "encoder": "h264_nvenc" if gpu.has_nvenc else "libx264",
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    if seg_path.exists() and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("seg_key") == seg_key:
                return entry.index, seg_path, time.monotonic() - t0, True
        except Exception:
            pass

    fspec = build_segment_filter(
        preset=preset,
        duration=seg_duration,
        width=width,
        height=height,
        fps=cfg.fps,
        slide_zoom=cfg.slide_zoom,
        use_scale_cuda=gpu.has_scale_cuda,
        fade_in=fade_in,
        fade_out=fade_out,
    )

    cmd: List[str] = ["ffmpeg", "-y"]
    if gpu.has_scale_cuda:
        cmd += ["-init_hw_device", "cuda=cu:0", "-filter_hw_device", "cu"]
    if fspec.requires_loop_input:
        cmd += ["-loop", "1", "-t", f"{fspec.duration:.6f}"]
    cmd += ["-i", str(entry.image_path)]
    cmd += ["-filter_complex", fspec.filter_complex, "-map", fspec.output_label]
    cmd += ["-r", str(cfg.fps), "-an"]

    if gpu.has_nvenc:
        cmd += [
            "-c:v",
            "h264_nvenc",
            "-preset",
            cfg.nvenc_preset,
            "-rc",
            "vbr",
            "-cq",
            "18",
            "-multipass",
            "0",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
        ]
    else:
        cmd += [
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
        ]
    cmd.append(str(seg_path))

    res = _run_logged(cmd, log_file, f"segment_{entry.index + 1:02d}")
    if res.returncode != 0:
        raise RuntimeError(
            f"Segment {entry.index + 1} ({entry.image}) ffmpeg failed — check {log_file}:\n"
            + "\n".join(res.stderr.strip().splitlines()[-10:])
        )
    meta_path.write_text(json.dumps({"seg_key": seg_key, "preset": preset, "duration": fspec.duration}), encoding="utf-8")
    return entry.index, seg_path, time.monotonic() - t0, False


def _concatenate_and_normalize_audio(
    seg_wavs: List[Path],
    predicted_duration: float,
    out_wav: Path,
    log_file: Path,
) -> None:
    """Concatenate per-segment WAVs, normalize to -16 LUFS, and pad/trim to exact video length."""
    concat_list = out_wav.parent / "audio_concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in seg_wavs) + "\n",
        encoding="utf-8",
    )
    raw_concat = out_wav.parent / "narration_raw.wav"
    cmd_concat = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c:a",
        "pcm_s16le",
        str(raw_concat),
    ]
    res = _run_logged(cmd_concat, log_file, "audio_concat")
    if res.returncode != 0:
        raise RuntimeError(f"Audio concatenation failed: {res.stderr.strip()}")

    # Single-pass loudnorm to -16 LUFS, then pad/trim to exact predicted video duration
    cmd_norm = [
        "ffmpeg",
        "-y",
        "-i",
        str(raw_concat),
        "-af",
        f"loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{predicted_duration:.6f}",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    res_norm = _run_logged(cmd_norm, log_file, "audio_loudnorm")
    if res_norm.returncode != 0:
        raise RuntimeError(f"Audio normalization failed: {res_norm.stderr.strip()}")


def render_project(
    project_dir: Path | str,
    widget_overrides: Optional[Mapping[str, Any]] = None,
    config_override_path: Optional[Path | str] = None,
    force_tts: bool = False,
    silent_test: bool = False,
    fonts_dir: Optional[Path] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> RenderOutcome:
    """Execute the full SPEC v1.4 end-to-end pipeline (§12)."""
    def emit(msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {msg}"
        if log_cb:
            log_cb(line)
        else:
            print(line, flush=True)

    t_start = time.monotonic()

    # Step 1: Load + validate BEFORE spending TTS or GPU time
    emit("Step 1/8: Validating project, images, script.json, and settings...")
    project: ProjectData = load_and_validate_project(
        project_dir=project_dir,
        widget_overrides=widget_overrides,
        config_override_path=config_override_path,
    )
    cfg = project.config

    if cfg.resolution == "4K":
        ram_gb = get_system_ram_gb()
        if ram_gb is not None and ram_gb < 12.0 and not cfg.confirm_4k_low_ram:
            raise RuntimeError(
                f"4K render requested with only {ram_gb:.1f} GB RAM (<12 GB). "
                "Enable 'confirm_4k_low_ram' in settings to proceed."
            )

    out_dir = project.project_dir / "output"
    audio_dir = out_dir / "audio"
    segments_dir = out_dir / "segments"
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)
    segments_dir.mkdir(parents=True, exist_ok=True)

    log_file = out_dir / "render.log"
    log_file.write_text(
        f"Image2Video Render Log — {datetime.now(timezone.utc).isoformat()}\n"
        + format_resolved_settings(cfg, project.setting_sources)
        + "\n",
        encoding="utf-8",
    )

    emit(format_resolved_settings(cfg, project.setting_sources))
    for w in project.warnings:
        emit(f"WARNING: {w}")

    # Step 2: Check environment
    emit("Step 2/8: Checking GPU, encoder, fonts, and TTS engines...")
    gpu = detect_gpu_capabilities()
    if gpu.has_nvidia_gpu:
        emit(
            f"GPU detected: {gpu.gpu_name} (total={gpu.vram_total_mb} MB, free={gpu.vram_free_mb} MB)"
        )
    else:
        emit("WARNING: No NVIDIA GPU detected; running in CPU mode.")
    for reason in gpu.fallback_reasons:
        emit(f"WARNING: {reason}")

    workers = cfg.render_workers
    if gpu.vram_free_mb is not None and gpu.vram_free_mb < 4096:
        workers = 1
        emit("WARNING: Free VRAM < 4 GB — reducing parallel segment workers to 1.")
    elif gpu.vram_total_mb is not None and gpu.vram_total_mb < 10240 and workers > 2:
        workers = 2
        emit("WARNING: Total VRAM < 10 GB — capping parallel segment workers at 2.")
    if not gpu.has_nvenc and workers > 2:
        workers = 2

    effective_fonts_dir = fonts_dir or DEFAULT_FONTS_DIR
    avail_fonts = resolve_available_fonts(effective_fonts_dir)
    if cfg.caption_font not in avail_fonts:
        emit(
            f"WARNING: Requested font '{cfg.caption_font}' not found in {effective_fonts_dir}; "
            f"available: {list(avail_fonts.keys())}"
        )

    engine_imports = check_engine_imports()
    if not silent_test and not engine_imports.get(cfg.tts_engine, {}).get("available"):
        err = engine_imports.get(cfg.tts_engine, {}).get("error")
        raise TTSError(
            f"Selected TTS engine '{cfg.tts_engine}' cannot be imported: {err}. "
            "Run the Setup cell or install dependencies first."
        )

    # Step 3: Voiceover synthesis (runs fully BEFORE segment rendering)
    t_tts0 = time.monotonic()
    emit(
        f"Step 3/8: Synthesizing voiceover ({'silent_test' if silent_test else cfg.tts_engine}, "
        f"voice='{cfg.voice}', speed={cfg.tts_speed})..."
    )
    engine = create_tts_engine(cfg.tts_engine, silent_test=silent_test)

    tts_results: List[TTSResult] = []
    raw_seg_durs: List[float] = []
    gaps: List[float] = []

    for idx, entry in enumerate(project.entries):
        entry_voice = entry.voice or cfg.voice
        try:
            res = synthesize_entry_cached(
                engine=engine,
                entry_index=idx,
                text=entry.text,
                voice=entry_voice,
                speed=cfg.tts_speed,
                language=project.language,
                audio_dir=audio_dir,
                voice_ref_path=project.voice_ref_path,
                force_tts=force_tts,
                exaggeration=cfg.exaggeration,
                cfg_weight=cfg.cfg_weight,
                temperature=cfg.temperature,
            )
        except Exception as exc:
            raise TTSError(
                f"TTS failed on entry {idx + 1} ({entry.image}) using '{engine.name}': {exc}. "
                "Fix the entry text/voice and re-run — completed TTS audio is cached."
            ) from exc

        if res.audio_duration > 60.0:
            emit(
                f"WARNING: Entry {idx + 1} ({entry.image}) speech is {res.audio_duration:.1f}s (>60s). "
                "Consider splitting across two images."
            )
        if res.timing_source == "estimated" and not entry.is_silent_beat and cfg.tts_engine == "kokoro" and not silent_test:
            emit(f"Note: Entry {idx + 1} using length-weighted word timing fallback.")

        gap, seg_dur = compute_segment_duration(
            audio_duration=res.audio_duration,
            hold=entry.hold,
            is_first=(idx == 0),
            gap_sec=cfg.gap_sec,
        )
        # Snap segment duration to exact 30fps frame boundary so xfade + probe match sub-frame cleanly
        frame_count = max(1, int(round(seg_dur * cfg.fps)))
        seg_dur_snapped = round(frame_count / float(cfg.fps), 6)

        tts_results.append(res)
        gaps.append(gap)
        raw_seg_durs.append(seg_dur_snapped)
        cache_tag = "cached" if res.cached else "synthesized"
        emit(
            f"  Audio [{idx + 1}/{len(project.entries)}] {entry.image}: "
            f"speech={res.audio_duration:.2f}s, hold={entry.hold:.2f}s, gap={gap:.2f}s -> seg={seg_dur_snapped:.2f}s ({cache_tag})"
        )

    predicted_total = compute_total_duration(raw_seg_durs, cfg.transition, FADE_OVERLAP_SEC)
    timeline_positions = compute_timeline_positions(raw_seg_durs, cfg.transition, FADE_OVERLAP_SEC)
    t_tts = time.monotonic() - t_tts0
    emit(f"Predicted total video duration: {predicted_total:.3f}s (transition={cfg.transition})")

    # Step 4: Captions (ASS + SRT)
    emit("Step 4/8: Generating ASS karaoke/side-stack captions and SRT sidecar...")
    style = CaptionStyle.from_config(cfg, fonts_dir=effective_fonts_dir)
    caption_inputs: List[SegmentCaptionInput] = []
    first_captioned_midpoint: Optional[float] = None
    karaoke_check_ts: Optional[float] = None

    for idx, (entry, tts_res, gap, (t_start_seg, t_end_seg)) in enumerate(
        zip(project.entries, tts_results, gaps, timeline_positions)
    ):
        if entry.is_silent_beat and not entry.caption:
            words = []
        elif entry.has_caption_override:
            emit(
                f"WARNING: Entry {idx + 1} ({entry.image}) uses a caption override differing from spoken text — "
                "word timings are length-weighted from the caption words (approximate)."
            )
            words = estimate_word_timings(entry.display_text, max(1.0, tts_res.audio_duration))
        else:
            words = tts_res.words

        caption_inputs.append(
            SegmentCaptionInput(
                timeline_start=t_start_seg,
                timeline_end=t_end_seg,
                gap=gap,
                words=words,
            )
        )
        if words and first_captioned_midpoint is None:
            speech_base = t_start_seg + gap
            first_captioned_midpoint = speech_base + (words[-1].end + words[0].start) / 2.0
            # Find timestamp right after 2nd word in first line for karaoke sweep verification (§15.2)
            if len(words) >= 3:
                karaoke_check_ts = speech_base + (words[1].end + words[2].start) / 2.0

    ass_path = out_dir / "captions.ass"
    srt_path = out_dir / "captions.srt"
    emit(f"Prepared {len(caption_inputs)} caption segments (style={cfg.caption_style}, pos={cfg.caption_position}, size={cfg.caption_size}).")

    # Step 5: Render segments in parallel
    t_seg0 = time.monotonic()
    presets_used = select_presets_for_entries(
        [e.animation for e in project.entries],
        animation_mode=cfg.animation_mode,
    )
    emit(f"Step 5/8: Rendering {len(project.entries)} animated segments (workers={workers})...")

    seg_paths_by_idx: Dict[int, Path] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(
                _render_single_segment,
                entry,
                preset,
                seg_dur,
                len(project.entries),
                cfg,
                gpu,
                segments_dir,
                log_file,
            )
            for entry, preset, seg_dur in zip(project.entries, presets_used, raw_seg_durs)
        ]
        completed = 0
        for fut in as_completed(futures):
            idx, seg_path, elapsed_seg, seg_cached = fut.result()
            completed += 1
            seg_paths_by_idx[idx] = seg_path
            entry = project.entries[idx]
            avg_per = (time.monotonic() - t_seg0) / completed
            eta = avg_per * (len(project.entries) - completed)
            emit(
                f"  Segment [{completed}/{len(project.entries)}] {entry.image} | preset={presets_used[idx]} | "
                f"audio={tts_results[idx].audio_duration:.2f}s | seg={raw_seg_durs[idx]:.2f}s | "
                f"render={elapsed_seg:.2f}s ({'cached' if seg_cached else 'encoded'}) | ETA={eta:.1f}s"
            )

    ordered_seg_paths = [seg_paths_by_idx[i] for i in range(len(project.entries))]
    t_seg = time.monotonic() - t_seg0

    # Step 6 & 7: Build segment audio tracks -> loudnorm -> Join + Burn Captions + Mux in one pass
    t_join0 = time.monotonic()
    emit("Step 6/8: Building padded audio tracks and normalizing to -16 LUFS...")
    seg_wavs: List[Path] = []
    for idx, (tts_res, gap, seg_dur) in enumerate(zip(tts_results, gaps, raw_seg_durs)):
        seg_wav = audio_dir / f"seg_audio_{idx + 1:02d}.wav"
        # Note: for fade transitions, consecutive segments overlap by 0.30s on video timeline.
        # Keep each segment audio trimmed by overlap? No! §5 rule 4: segment audio is gap + narration + padding to D,
        # OR wait: if segments overlap by 0.3s in xfade, total video is sum(D) - (N-1)*0.3s!
        # Since narration sits inside max(1.0, D_audio) + hold, trimming 0.30s from the trailing silence
        # of segments 0..N-2 keeps narration 100% aligned with its own image segment start!
        if cfg.transition == "fade" and idx < len(raw_seg_durs) - 1:
            effective_audio_slot = max(0.2, seg_dur - FADE_OVERLAP_SEC)
        else:
            effective_audio_slot = seg_dur
        build_segment_audio(tts_res.wav_path, effective_audio_slot, gap, seg_wav)
        seg_wavs.append(seg_wav)

    full_audio_wav = audio_dir / "narration_full.wav"
    _concatenate_and_normalize_audio(seg_wavs, predicted_total, full_audio_wav, log_file)

    viz_frames = (
        extract_audio_viz_frames(full_audio_wav, predicted_total, viz_fps=12, num_bars=10)
        if cfg.audio_viz_enabled
        else None
    )
    write_caption_files(caption_inputs, style, ass_path, srt_path, audio_viz_frames=viz_frames)
    t_audio_prep = time.monotonic() - t_join0

    t_mux0 = time.monotonic()
    output_filename = cfg.resolved_output_filename(project.project_name)
    output_video = out_dir / output_filename
    emit(f"Step 7/8: Applying FX/filters, joining segments, burning captions, and muxing -> {output_video.name}...")

    ass_escaped = _escape_ffmpeg_filter_path(ass_path)
    fonts_escaped = _escape_ffmpeg_filter_path(effective_fonts_dir)
    width, height = cfg.dimensions()
    has_post_fx = (cfg.color_filter != "none") or (cfg.visual_effect != "none")

    cmd_final: List[str] = ["ffmpeg", "-y"]
    if len(ordered_seg_paths) == 1:
        cmd_final += ["-i", str(ordered_seg_paths[0]), "-i", str(full_audio_wav)]
        fc_parts: List[str] = []
        v_in = "[0:v]"
        if has_post_fx:
            fc_parts.extend(
                apply_post_fx_graph(v_in, "[vfx]", cfg.color_filter, cfg.visual_effect, width, height, fps=cfg.fps)
            )
            v_in = "[vfx]"
        fc_parts.append(f"{v_in}subtitles={ass_escaped}:fontsdir={fonts_escaped},format=yuv420p[vfinal]")
        cmd_final += ["-filter_complex", ";".join(fc_parts), "-map", "[vfinal]", "-map", "1:a"]
    elif cfg.transition == "none":
        concat_vid = out_dir / "segments_concat.txt"
        concat_vid.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in ordered_seg_paths) + "\n",
            encoding="utf-8",
        )
        fc_parts = []
        v_in = "[0:v]"
        if has_post_fx:
            fc_parts.extend(
                apply_post_fx_graph(v_in, "[vfx]", cfg.color_filter, cfg.visual_effect, width, height, fps=cfg.fps)
            )
            v_in = "[vfx]"
        fc_parts.append(f"{v_in}subtitles={ass_escaped}:fontsdir={fonts_escaped},format=yuv420p[vfinal]")
        cmd_final += [
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_vid),
            "-i",
            str(full_audio_wav),
            "-filter_complex",
            ";".join(fc_parts),
            "-map",
            "[vfinal]",
            "-map",
            "1:a",
        ]
    else:
        for p in ordered_seg_paths:
            cmd_final += ["-i", str(p)]
        audio_input_idx = len(ordered_seg_paths)
        cmd_final += ["-i", str(full_audio_wav)]

        fc_parts = []
        prev_label = "[0:v]"
        cumulative = raw_seg_durs[0]
        for idx in range(1, len(ordered_seg_paths)):
            offset = max(0.0, cumulative - idx * FADE_OVERLAP_SEC)
            out_label = f"[xf{idx}]"
            fc_parts.append(
                f"{prev_label}[{idx}:v]xfade=transition=fade:duration={FADE_OVERLAP_SEC:.2f}:offset={offset:.4f}{out_label}"
            )
            prev_label = out_label
            cumulative += raw_seg_durs[idx]

        if has_post_fx:
            fc_parts.extend(
                apply_post_fx_graph(prev_label, "[vfx]", cfg.color_filter, cfg.visual_effect, width, height, fps=cfg.fps)
            )
            prev_label = "[vfx]"

        fc_parts.append(
            f"{prev_label}subtitles={ass_escaped}:fontsdir={fonts_escaped},format=yuv420p[vfinal]"
        )
        cmd_final += ["-filter_complex", ";".join(fc_parts), "-map", "[vfinal]", "-map", f"{audio_input_idx}:a"]

    cmd_final += ["-r", str(cfg.fps)]
    if gpu.has_nvenc:
        cmd_final += [
            "-c:v",
            "h264_nvenc",
            "-preset",
            cfg.nvenc_preset,
            "-rc",
            "vbr",
            "-cq",
            "19",
            "-multipass",
            "0",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
        ]
    else:
        cmd_final += [
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
        ]
    cmd_final += [
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_video),
    ]

    res_final = _run_logged(cmd_final, log_file, "join_burn_mux")
    if res_final.returncode != 0:
        raise RuntimeError(
            f"Final join/burn/mux failed — check {log_file}:\n"
            + "\n".join(res_final.stderr.strip().splitlines()[-12:])
        )
    t_mux = time.monotonic() - t_mux0

    # Step 8: Mandatory final probe (§7.6)
    emit("Step 8/8: Running final verification probe...")
    probe = probe_video(
        video_path=output_video,
        cfg=cfg,
        predicted_duration=predicted_total,
        first_caption_midpoint=first_captioned_midpoint,
        karaoke_check_timestamp=karaoke_check_ts,
    )
    emit(probe.format_report())

    if not probe.passed:
        failed_path = out_dir / f"{output_video.name}.failed"
        if failed_path.exists():
            failed_path.unlink()
        shutil.move(str(output_video), str(failed_path))
        raise RuntimeError(
            f"Final verification probe FAILED. Partial file kept at {failed_path}.\n"
            + "\n".join(probe.failures)
        )

    t_total = time.monotonic() - t_start
    phase_timings = {
        "tts_sec": round(t_tts, 2),
        "segments_sec": round(t_seg, 2),
        "audio_prep_sec": round(t_audio_prep, 2),
        "join_burn_mux_sec": round(t_mux, 2),
        "total_sec": round(t_total, 2),
    }
    emit(
        f"Render timings: TTS={t_tts:.2f}s | Segments={t_seg:.2f}s | "
        f"AudioPrep={t_audio_prep:.2f}s | Join+Mux={t_mux:.2f}s | Total={t_total:.2f}s"
    )

    if cfg.resolution == "2K" and probe.duration >= 50.0 and t_total > 300.0:
        slowest = max(
            [("TTS", t_tts), ("Segments", t_seg), ("AudioPrep", t_audio_prep), ("Join+Mux", t_mux)],
            key=lambda x: x[1],
        )
        emit(
            f"NOTE: 2K render took {t_total:.1f}s (>5 min target); slowest phase was {slowest[0]} ({slowest[1]:.1f}s)."
        )

    fingerprint = compute_fingerprint(
        script_path=project.script_path,
        config_path=project.config_path,
        image_paths=[img.path for img in project.images],
        cfg=cfg,
        voice_ref_path=project.voice_ref_path,
    )
    manifest_path = out_dir / "render_manifest.json"
    manifest_payload = {
        "output_file": output_video.name,
        "output_path": str(output_video),
        "fingerprint": fingerprint,
        "duration": probe.duration,
        "predicted_duration": predicted_total,
        "resolution": cfg.resolution,
        "width": probe.width,
        "height": probe.height,
        "fps": cfg.fps,
        "render_date": datetime.now(timezone.utc).isoformat(),
        "phase_timings": phase_timings,
        "presets_used": presets_used,
        "settings": cfg.to_dict(),
        "probe": probe.to_dict(),
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")

    return RenderOutcome(
        output_video=output_video,
        manifest_path=manifest_path,
        log_path=log_file,
        ass_path=ass_path,
        srt_path=srt_path,
        probe=probe,
        predicted_duration=predicted_total,
        phase_timings=phase_timings,
        presets_used=presets_used,
    )


def _build_cli_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Image-to-Video GPU Pipeline CLI (SPEC v1.4)")
    p.add_argument("--project", required=True, help="Path to project folder containing images/ and script.json")
    p.add_argument("--config", default=None, help="Optional path to custom config.json")
    p.add_argument("--resolution", default=None, choices=["720p", "1080p", "2K", "4K"])
    p.add_argument("--tts-engine", default=None, choices=["kokoro", "chatterbox"])
    p.add_argument("--voice", default=None)
    p.add_argument("--tts-speed", type=float, default=None)
    p.add_argument("--animation-mode", default=None, choices=["per_image", "cycle", "random"])
    p.add_argument("--transition", default=None, choices=["fade", "none"])
    p.add_argument("--caption-font", default=None)
    p.add_argument("--caption-box-color", default=None)
    p.add_argument("--caption-word-color", default=None)
    p.add_argument("--caption-base-color", default=None)
    p.add_argument("--caption-position", default=None, choices=list(CAPTION_POSITIONS))
    p.add_argument("--caption-style", default=None, choices=list(CAPTION_STYLES))
    p.add_argument("--caption-size", default=None, choices=list(CAPTION_SIZE_SCALES))
    p.add_argument("--caption-side", default=None, choices=["left", "right"])
    p.add_argument("--caption-side-size", default=None, choices=list(SIDE_SIZE_PATTERNS))
    p.add_argument("--side-topbottom-color", default=None)
    p.add_argument("--side-middle-color", default=None)
    p.add_argument("--audio-viz", dest="audio_viz_enabled", action="store_true", default=None)
    p.add_argument("--audio-viz-style", default=None, choices=list(AUDIO_VIZ_STYLES))
    p.add_argument("--audio-viz-quadrant", default=None, choices=list(AUDIO_VIZ_QUADRANTS))
    p.add_argument("--audio-viz-color", default=None)
    p.add_argument("--no-audio-viz-mic", dest="audio_viz_mic", action="store_false", default=None)
    p.add_argument("--visual-effect", default=None, choices=list(VISUAL_EFFECTS))
    p.add_argument("--color-filter", default=None, choices=list(COLOR_FILTERS))
    p.add_argument("--force-tts", action="store_true", help="Regenerate TTS WAVs instead of reusing cache")
    p.add_argument(
        "--silent-test",
        action="store_true",
        help="Use test-only silent speech-paced TTS stub instead of Kokoro/Chatterbox",
    )
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_cli_parser()
    args = parser.parse_args(argv)
    overrides: Dict[str, Any] = {}
    for field in (
        "resolution",
        "tts_engine",
        "voice",
        "tts_speed",
        "animation_mode",
        "transition",
        "caption_font",
        "caption_box_color",
        "caption_word_color",
        "caption_base_color",
        "caption_position",
        "caption_style",
        "caption_size",
        "caption_side",
        "caption_side_size",
        "side_topbottom_color",
        "side_middle_color",
        "audio_viz_enabled",
        "audio_viz_style",
        "audio_viz_quadrant",
        "audio_viz_color",
        "audio_viz_mic",
        "visual_effect",
        "color_filter",
    ):
        val = getattr(args, field, None)
        if val is not None:
            overrides[field] = val

    try:
        outcome = render_project(
            project_dir=args.project,
            widget_overrides=overrides or None,
            config_override_path=args.config,
            force_tts=args.force_tts,
            silent_test=args.silent_test,
        )
        print(f"\nSUCCESS: {outcome.output_video}")
        return 0
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
