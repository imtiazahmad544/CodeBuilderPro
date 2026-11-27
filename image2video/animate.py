"""Animation presets, filter builders, GPU/scale capability detection, and edge guarantees (SPEC v1.4 §6, §7)."""

from __future__ import annotations

from dataclasses import dataclass
import random
import subprocess
from typing import Dict, List, Optional, Tuple


PRESET_CATALOGUE: Tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "pan_up",
    "pan_down",
    "zoom_in_top_left",
    "zoom_in_top_right",
    "zoom_in_bottom_left",
    "zoom_in_bottom_right",
    "slide_from_left",
    "slide_from_right",
    "slide_from_top",
    "slide_from_bottom",
    "kenburns_diag",
)

SLIDE_PRESETS = frozenset(
    {
        "slide_from_left",
        "slide_from_right",
        "slide_from_top",
        "slide_from_bottom",
    }
)

VALID_PRESETS = frozenset(PRESET_CATALOGUE)


@dataclass
class GPUCapabilities:
    has_nvidia_gpu: bool
    has_nvenc: bool
    has_scale_cuda: bool
    gpu_name: Optional[str] = None
    vram_total_mb: Optional[int] = None
    vram_free_mb: Optional[int] = None
    fallback_reasons: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.fallback_reasons is None:
            self.fallback_reasons = []


def detect_gpu_capabilities() -> GPUCapabilities:
    """Detect real CUDA/NVENC/scale_cuda availability at runtime."""
    has_gpu = False
    gpu_name: Optional[str] = None
    total_mb: Optional[int] = None
    free_mb: Optional[int] = None
    reasons: List[str] = []

    try:
        smi = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if smi.returncode == 0 and smi.stdout.strip():
            first_line = smi.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in first_line.split(",")]
            if len(parts) >= 3:
                has_gpu = True
                gpu_name = parts[0]
                total_mb = int(float(parts[1]))
                free_mb = int(float(parts[2]))
    except Exception:
        has_gpu = False

    has_nvenc = False
    has_scale_cuda = False

    # Verify encoder listed AND actually opens on current device
    enc_res = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    nvenc_listed = "h264_nvenc" in (enc_res.stdout or "")
    if nvenc_listed:
        probe_nvenc = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=64x64:d=0.05",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        has_nvenc = probe_nvenc.returncode == 0
        if not has_nvenc:
            reasons.append("h264_nvenc unavailable on runtime GPU/CUDA; falling back to libx264")
    else:
        reasons.append("h264_nvenc not compiled in ffmpeg; falling back to libx264")

    flt_res = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True)
    scale_cuda_listed = "scale_cuda" in (flt_res.stdout or "")
    if scale_cuda_listed and has_nvenc:
        probe_sc = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-init_hw_device",
                "cuda=cu:0",
                "-filter_hw_device",
                "cu",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=64x64:d=0.05",
                "-vf",
                "hwupload_cuda,scale_cuda=64:64,hwdownload,format=nv12",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        has_scale_cuda = probe_sc.returncode == 0
        if not has_scale_cuda:
            reasons.append("scale_cuda probe failed; falling back to CPU lanczos scale")
    else:
        reasons.append("scale_cuda unavailable; using CPU lanczos scale")

    return GPUCapabilities(
        has_nvidia_gpu=has_gpu,
        has_nvenc=has_nvenc,
        has_scale_cuda=has_scale_cuda,
        gpu_name=gpu_name,
        vram_total_mb=total_mb,
        vram_free_mb=free_mb,
        fallback_reasons=reasons,
    )


def select_presets_for_entries(
    requested_animations: List[str],
    animation_mode: str,
    seed: int = 42,
) -> List[str]:
    """Resolve final preset names for every entry, never repeating twice in a row for auto/cycle/random."""
    resolved: List[str] = []
    cycle_idx = 0
    rng = random.Random(seed)
    prev: Optional[str] = None

    for req in requested_animations:
        if animation_mode == "per_image" and req != "auto":
            if req not in VALID_PRESETS:
                raise ValueError(f"Unknown animation preset: {req}")
            chosen = req
        elif animation_mode == "random":
            candidates = [p for p in PRESET_CATALOGUE if p != prev]
            chosen = rng.choice(candidates)
        else:
            # 'auto' in per_image mode or 'cycle' mode
            chosen = PRESET_CATALOGUE[cycle_idx % len(PRESET_CATALOGUE)]
            cycle_idx += 1
            if chosen == prev:
                chosen = PRESET_CATALOGUE[cycle_idx % len(PRESET_CATALOGUE)]
                cycle_idx += 1
        resolved.append(chosen)
        prev = chosen

    return resolved


def _even(val: int) -> int:
    return val if val % 2 == 0 else val + 1


def build_scale_step(
    target_w: int,
    target_h: int,
    use_scale_cuda: bool = False,
) -> str:
    """Build cover-fit + crop scale expression using scale_cuda when available, else lanczos."""
    if use_scale_cuda:
        # Cover-fit in CPU aspect calc or scale_cuda direct? scale_cuda doesn't support force_original_aspect_ratio=increase directly on all ffmpeg builds,
        # so scale_cuda scales after aspect-safe crop or uses hwupload_cuda for exact dimensions.
        return (
            f"crop='min(iw,ih*{target_w}/{target_h})':'min(ih,iw*{target_h}/{target_w})',"
            f"hwupload_cuda,scale_cuda={target_w}:{target_h}:interp_algo=lanczos,hwdownload,format=nv12,format=rgb24"
        )
    return (
        f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={target_w}:{target_h},setsar=1"
    )


def compute_slide_positions(
    preset: str,
    width: int,
    height: int,
    slide_zoom: float = 1.25,
) -> Dict[str, object]:
    """Compute exact slide canvas/scaled dimensions and start/end overlay offsets."""
    if preset not in SLIDE_PRESETS:
        raise ValueError(f"Not a slide preset: {preset}")

    if preset in ("slide_from_left", "slide_from_right"):
        scaled_w = _even(int(round(width * slide_zoom)))
        scaled_h = height
        overflow_x = scaled_w - width
        if preset == "slide_from_left":
            start_xy = (0, 0)
            end_xy = (-overflow_x, 0)
        else:
            start_xy = (-overflow_x, 0)
            end_xy = (0, 0)
        return {
            "axis": "x",
            "scaled_w": scaled_w,
            "scaled_h": scaled_h,
            "overflow": overflow_x,
            "start_xy": start_xy,
            "end_xy": end_xy,
        }

    scaled_w = width
    scaled_h = _even(int(round(height * slide_zoom)))
    overflow_y = scaled_h - height
    if preset == "slide_from_top":
        start_xy = (0, 0)
        end_xy = (0, -overflow_y)
    else:
        start_xy = (0, -overflow_y)
        end_xy = (0, 0)
    return {
        "axis": "y",
        "scaled_w": scaled_w,
        "scaled_h": scaled_h,
        "overflow": overflow_y,
        "start_xy": start_xy,
        "end_xy": end_xy,
    }


def build_zoompan_expressions(preset: str, total_frames: int) -> Tuple[str, str, str]:
    """Return (z_expr, x_expr, y_expr) for zoompan presets 1-10 and 15."""
    denom = max(1, total_frames - 1)
    t = f"min(1\\,on/{denom})"
    e = f"(0.5-0.5*cos(PI*{t}))"

    if preset == "zoom_in":
        z = f"1.00+0.15*{e}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif preset == "zoom_out":
        z = f"1.15-0.15*{e}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif preset == "pan_left":
        z = "1.10"
        x = f"(iw-iw/zoom)*(1-{t})"
        y = "(ih-ih/zoom)/2"
    elif preset == "pan_right":
        z = "1.10"
        x = f"(iw-iw/zoom)*{t}"
        y = "(ih-ih/zoom)/2"
    elif preset == "pan_up":
        z = "1.10"
        x = "(iw-iw/zoom)/2"
        y = f"(ih-ih/zoom)*(1-{t})"
    elif preset == "pan_down":
        z = "1.10"
        x = "(iw-iw/zoom)/2"
        y = f"(ih-ih/zoom)*{t}"
    elif preset == "zoom_in_top_left":
        z = f"1.00+0.20*{e}"
        x = f"(iw-iw/zoom)*(0.5*(1-{e}))"
        y = f"(ih-ih/zoom)*(0.5*(1-{e}))"
    elif preset == "zoom_in_top_right":
        z = f"1.00+0.20*{e}"
        x = f"(iw-iw/zoom)*(0.5+0.5*{e})"
        y = f"(ih-ih/zoom)*(0.5*(1-{e}))"
    elif preset == "zoom_in_bottom_left":
        z = f"1.00+0.20*{e}"
        x = f"(iw-iw/zoom)*(0.5*(1-{e}))"
        y = f"(ih-ih/zoom)*(0.5+0.5*{e})"
    elif preset == "zoom_in_bottom_right":
        z = f"1.00+0.20*{e}"
        x = f"(iw-iw/zoom)*(0.5+0.5*{e})"
        y = f"(ih-ih/zoom)*(0.5+0.5*{e})"
    elif preset == "kenburns_diag":
        z = f"1.00+0.18*{e}"
        x = f"(iw-iw/zoom)*{e}"
        y = f"(ih-ih/zoom)*(1-{e})"
    else:
        raise ValueError(f"Not a zoompan preset: {preset}")
    return z, x, y


@dataclass
class SegmentFilterSpec:
    filter_complex: str
    output_label: str
    requires_loop_input: bool
    frame_count: int
    duration: float


def build_segment_filter(
    preset: str,
    duration: float,
    width: int,
    height: int,
    fps: int = 30,
    slide_zoom: float = 1.25,
    use_scale_cuda: bool = False,
    fade_in: bool = False,
    fade_out: bool = False,
) -> SegmentFilterSpec:
    """Build complete ffmpeg filter_complex graph for a single image segment.

    - Presets 1-10 & 15 use zoompan on an input scaled >= 1.25x output size.
    - Presets 11-14 use scale + overlay on a WxH canvas with 1.25x travel-axis zoom only.
    - Fades apply ONLY at start of first segment (0.25s) and end of last segment (0.25s).
    """
    if preset not in VALID_PRESETS:
        raise ValueError(f"Unknown animation preset '{preset}'")

    frame_count = max(1, int(round(duration * fps)))
    exact_dur = frame_count / float(fps)

    fade_parts: List[str] = []
    if fade_in:
        fade_parts.append("fade=t=in:st=0:d=0.25")
    if fade_out:
        st = max(0.0, exact_dur - 0.25)
        fade_parts.append(f"fade=t=out:st={st:.4f}:d=0.25")
    fade_suffix = ("," + ",".join(fade_parts)) if fade_parts else ""

    if preset in SLIDE_PRESETS:
        info = compute_slide_positions(preset, width, height, slide_zoom=slide_zoom)
        scaled_w = int(info["scaled_w"])  # type: ignore[arg-type]
        scaled_h = int(info["scaled_h"])  # type: ignore[arg-type]
        overflow = int(info["overflow"])  # type: ignore[arg-type]
        dur_expr = max(0.001, exact_dur)

        if preset == "slide_from_left":
            x_expr = f"-{overflow}*min(1\\,t/{dur_expr:.6f})"
            y_expr = "0"
        elif preset == "slide_from_right":
            x_expr = f"-{overflow}*(1-min(1\\,t/{dur_expr:.6f}))"
            y_expr = "0"
        elif preset == "slide_from_top":
            x_expr = "0"
            y_expr = f"-{overflow}*min(1\\,t/{dur_expr:.6f})"
        else:  # slide_from_bottom
            x_expr = "0"
            y_expr = f"-{overflow}*(1-min(1\\,t/{dur_expr:.6f}))"

        # Cover-fit to WxH first, then stretch travel axis ONLY by slide_zoom
        cover_scale = build_scale_step(width, height, use_scale_cuda=use_scale_cuda)
        if use_scale_cuda:
            travel_scale = f"hwupload_cuda,scale_cuda={scaled_w}:{scaled_h}:interp_algo=lanczos,hwdownload,format=nv12,format=rgb24"
        else:
            travel_scale = f"scale={scaled_w}:{scaled_h}:flags=lanczos"

        fc = (
            f"[0:v]{cover_scale},{travel_scale},setsar=1,fps={fps}[img];"
            f"color=c=black:s={width}x{height}:r={fps}:d={exact_dur:.6f}[bg];"
            f"[bg][img]overlay=x='{x_expr}':y='{y_expr}':shortest=1,fps={fps}{fade_suffix},format=yuv420p[v]"
        )
        return SegmentFilterSpec(
            filter_complex=fc,
            output_label="[v]",
            requires_loop_input=True,
            frame_count=frame_count,
            duration=exact_dur,
        )

    # Zoom / Pan presets (1-10, 15): upscale to 1.35x (>= 1.25x) so zooming never shows empty edges
    up_w = _even(int(round(width * 1.35)))
    up_h = _even(int(round(height * 1.35)))
    scale_step = build_scale_step(up_w, up_h, use_scale_cuda=use_scale_cuda)
    z_expr, x_expr, y_expr = build_zoompan_expressions(preset, frame_count)

    fc = (
        f"[0:v]{scale_step},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frame_count}:s={width}x{height}:fps={fps},"
        f"fps={fps}{fade_suffix},format=yuv420p[v]"
    )
    return SegmentFilterSpec(
        filter_complex=fc,
        output_label="[v]",
        requires_loop_input=False,
        frame_count=frame_count,
        duration=exact_dur,
    )
