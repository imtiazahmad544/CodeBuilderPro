"""Mandatory post-render video verification probe (SPEC v1.4 §7.6)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import subprocess
from typing import Any, Dict, List, Optional, Tuple

from image2video.captions import hex_to_rgb
from image2video.config import CAPTION_COLORS, PipelineConfig


@dataclass
class ProbeResult:
    passed: bool
    video_path: str
    width: int
    height: int
    r_frame_rate: str
    avg_frame_rate: str
    duration: float
    predicted_duration: float
    duration_diff: float
    has_audio: bool
    audio_codec: Optional[str]
    file_size_bytes: int
    frame_lumas: Dict[str, float]
    caption_pixels_found: int
    karaoke_direction_ok: Optional[bool]
    failures: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def format_report(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        lines = [
            f"=== FINAL PROBE: {status} ===",
            f"  File: {self.video_path} ({self.file_size_bytes / (1024 * 1024):.2f} MB)",
            f"  Resolution: {self.width}x{self.height}",
            f"  Frame rate: r_frame_rate={self.r_frame_rate}, avg_frame_rate={self.avg_frame_rate}",
            f"  Duration: {self.duration:.3f}s (predicted {self.predicted_duration:.3f}s, diff {self.duration_diff:.3f}s)",
            f"  Audio: {'present (' + (self.audio_codec or 'unknown') + ')' if self.has_audio else 'MISSING'}",
            f"  Sample luma (10%/50%/90%): " + ", ".join(f"{k}={v:.1f}" for k, v in self.frame_lumas.items()),
            f"  Caption color pixels (mid first captioned segment): {self.caption_pixels_found}",
        ]
        if self.karaoke_direction_ok is not None:
            lines.append(f"  Karaoke direction check: {'PASS' if self.karaoke_direction_ok else 'FAIL'}")
        if self.failures:
            lines.append("  Failures:")
            for f in self.failures:
                lines.append(f"    - {f}")
        return "\n".join(lines)


def _extract_rgb_frame(video_path: Path, timestamp: float, width: int, height: int) -> bytes:
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-ss",
        f"{max(0.0, timestamp):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True)
    expected = width * height * 3
    if res.returncode != 0 or len(res.stdout) < expected:
        raise RuntimeError(
            f"Failed to extract frame at {timestamp:.2f}s from {video_path.name}: {res.stderr.decode(errors='ignore')}"
        )
    return res.stdout[:expected]


def _mean_luma_rgb24(buf: bytes) -> float:
    # Sample every 4th pixel for speed while staying representative
    total = 0.0
    count = 0
    mv = memoryview(buf)
    for idx in range(0, len(mv) - 2, 12):
        r = mv[idx]
        g = mv[idx + 1]
        b = mv[idx + 2]
        total += 0.2126 * r + 0.7152 * g + 0.0722 * b
        count += 1
    return total / max(1, count)


def _count_matching_color_pixels(
    buf: bytes,
    target_rgb: Tuple[int, int, int],
    tolerance: int = 55,
    region_box: Optional[Tuple[int, int, int, int]] = None,
    width: int = 0,
) -> int:
    tr, tg, tb = target_rgb
    mv = memoryview(buf)
    hits = 0
    if region_box is not None and width > 0:
        x0, y0, x1, y1 = region_box
        for y in range(y0, y1):
            row_start = y * width * 3
            for x in range(x0, x1):
                p = row_start + x * 3
                if (
                    abs(mv[p] - tr) <= tolerance
                    and abs(mv[p + 1] - tg) <= tolerance
                    and abs(mv[p + 2] - tb) <= tolerance
                ):
                    hits += 1
        return hits

    for idx in range(0, len(mv) - 2, 3):
        if (
            abs(mv[idx] - tr) <= tolerance
            and abs(mv[idx + 1] - tg) <= tolerance
            and abs(mv[idx + 2] - tb) <= tolerance
        ):
            hits += 1
    return hits


def probe_video(
    video_path: Path | str,
    cfg: PipelineConfig,
    predicted_duration: float,
    first_caption_midpoint: Optional[float] = None,
    karaoke_check_timestamp: Optional[float] = None,
) -> ProbeResult:
    """Run all mandatory §7.6 checks against a rendered MP4."""
    path = Path(video_path)
    failures: List[str] = []

    if not path.exists():
        raise FileNotFoundError(f"Output video not found for probe: {path}")

    file_size = path.stat().st_size
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {res.stderr.strip()}")

    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if vstream is None:
        raise RuntimeError(f"No video stream found in {path}")

    width = int(vstream.get("width", 0))
    height = int(vstream.get("height", 0))
    r_fps = str(vstream.get("r_frame_rate", "0/1"))
    avg_fps = str(vstream.get("avg_frame_rate", "0/1"))
    duration = float(fmt.get("duration") or vstream.get("duration") or 0.0)

    exp_w, exp_h = cfg.dimensions()
    if (width, height) != (exp_w, exp_h):
        failures.append(f"Resolution mismatch: got {width}x{height}, expected {exp_w}x{exp_h}")

    if r_fps != "30/1" or avg_fps != "30/1":
        failures.append(f"Frame rate must be 30/1: got r_frame_rate={r_fps}, avg_frame_rate={avg_fps}")

    duration_diff = abs(duration - predicted_duration)
    if duration_diff > 0.50:
        failures.append(
            f"Duration mismatch: probed {duration:.3f}s vs predicted {predicted_duration:.3f}s (diff {duration_diff:.3f}s > 0.5s)"
        )

    has_audio = astream is not None
    audio_codec = str(astream.get("codec_name")) if astream else None
    if not has_audio or audio_codec != "aac":
        failures.append(f"Audio stream must be AAC: got has_audio={has_audio}, codec={audio_codec}")

    # Black frame checks at 10%, 50%, 90%
    frame_lumas: Dict[str, float] = {}
    for label, frac in (("10%", 0.10), ("50%", 0.50), ("90%", 0.90)):
        ts = max(0.05, min(max(0.05, duration - 0.05), duration * frac))
        buf = _extract_rgb_frame(path, ts, width, height)
        luma = _mean_luma_rgb24(buf)
        frame_lumas[label] = round(luma, 2)
        if luma <= 8.0:
            failures.append(f"Frame at {label} ({ts:.2f}s) appears black (mean luma {luma:.2f} <= 8)")

    # Caption pixel check on middle of first captioned segment
    cap_ts = first_caption_midpoint if first_caption_midpoint is not None else min(1.0, duration * 0.25)
    cap_buf = _extract_rgb_frame(path, cap_ts, width, height)

    if cfg.caption_style == "side_stack":
        _, tb_hex = CAPTION_COLORS[cfg.side_topbottom_color]
        _, mid_hex = CAPTION_COLORS[cfg.side_middle_color]
        col_w = int(round(width * 0.35))
        x0 = 0 if cfg.caption_side == "left" else width - col_w
        region = (x0, 0, x0 + col_w, height)
        tb_hits = _count_matching_color_pixels(cap_buf, hex_to_rgb(tb_hex), region_box=region, width=width)
        mid_hits = _count_matching_color_pixels(cap_buf, hex_to_rgb(mid_hex), region_box=region, width=width)
        caption_pixels = tb_hits + mid_hits
    else:
        _, word_hex = CAPTION_COLORS[cfg.caption_word_color]
        _, base_hex = CAPTION_COLORS[cfg.caption_base_color]
        word_hits = _count_matching_color_pixels(cap_buf, hex_to_rgb(word_hex), width=width)
        base_hits = _count_matching_color_pixels(cap_buf, hex_to_rgb(base_hex), width=width)
        caption_pixels = word_hits + base_hits

    if caption_pixels < 20:
        failures.append(
            f"Caption pixel check failed at {cap_ts:.2f}s: only {caption_pixels} caption-colored pixels found"
        )

    karaoke_ok: Optional[bool] = None
    if karaoke_check_timestamp is not None and cfg.caption_style in ("bottom_karaoke", "kinetic_underline", "split_badge"):
        k_buf = _extract_rgb_frame(path, karaoke_check_timestamp, width, height)
        _, word_hex = CAPTION_COLORS[cfg.caption_word_color]
        _, base_hex = CAPTION_COLORS[cfg.caption_base_color]
        spoken_hits = _count_matching_color_pixels(k_buf, hex_to_rgb(word_hex), width=width)
        base_hits = _count_matching_color_pixels(k_buf, hex_to_rgb(base_hex), width=width)
        # If spoken color and base color differ, both should be visible mid-line!
        if cfg.caption_word_color != cfg.caption_base_color:
            karaoke_ok = spoken_hits >= 15 and base_hits >= 15
            if not karaoke_ok:
                failures.append(
                    f"Karaoke direction/sweep check at {karaoke_check_timestamp:.2f}s failed: "
                    f"spoken_hits={spoken_hits}, base_hits={base_hits}"
                )
        else:
            karaoke_ok = spoken_hits >= 20

    return ProbeResult(
        passed=len(failures) == 0,
        video_path=str(path),
        width=width,
        height=height,
        r_frame_rate=r_fps,
        avg_frame_rate=avg_fps,
        duration=round(duration, 4),
        predicted_duration=round(predicted_duration, 4),
        duration_diff=round(duration_diff, 4),
        has_audio=has_audio,
        audio_codec=audio_codec,
        file_size_bytes=file_size,
        frame_lumas=frame_lumas,
        caption_pixels_found=caption_pixels,
        karaoke_direction_ok=karaoke_ok,
        failures=failures,
    )
