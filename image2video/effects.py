"""Color filters, motion/visual effects, and real-time audio equalizer envelope extractor."""

from __future__ import annotations

import math
from pathlib import Path
import struct
from typing import List, Optional
import wave


def _even(v: int) -> int:
    return v if v % 2 == 0 else v + 1


def build_color_filter_chain(color_filter: str) -> Optional[str]:
    """Return ffmpeg video filter string for 12 color-grading presets, or None for 'none'."""
    if not color_filter or color_filter == "none":
        return None

    mapping = {
        "cinematic": "colorbalance=rs=-0.06:gs=0.02:bs=0.08:rh=0.08:gh=0.02:bh=-0.06,eq=contrast=1.12:saturation=1.08,vignette=PI/5",
        "black_and_white": "hue=s=0,eq=contrast=1.24:brightness=0.02",
        "vintage_sepia": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131:0,eq=contrast=1.06:brightness=-0.02",
        "cyberpunk_neon": "colorbalance=rs=-0.08:gs=-0.04:bs=0.14:rh=0.14:gh=-0.06:bh=0.12,eq=contrast=1.22:saturation=1.45",
        "warm_golden": "colorbalance=rs=0.08:gs=0.03:bs=-0.06:rh=0.14:gh=0.06:bh=-0.10,eq=saturation=1.14:brightness=0.02",
        "moody_nordic": "colorbalance=rs=-0.08:gs=0.01:bs=0.09:rh=-0.04:gh=0.01:bh=0.06,eq=contrast=1.14:saturation=0.72:brightness=-0.02",
        "pastel_dream": "curves=all='0/0.08 0.5/0.54 1/0.94',eq=saturation=0.82:contrast=0.92:brightness=0.04",
        "vivid_pop": "eq=contrast=1.18:saturation=1.36:brightness=0.02,unsharp=5:5:0.75:5:5:0.0",
        "matrix_green": "colorbalance=rs=-0.10:gs=0.12:bs=-0.08:rm=-0.08:gm=0.10:bm=-0.06,eq=contrast=1.18:saturation=0.90",
        "sunset_amber": "colorbalance=rs=0.14:gs=0.02:bs=-0.10:rm=0.10:gm=0.01:bm=-0.08,eq=contrast=1.12:saturation=1.24",
        "faded_film": "curves=all='0/0.07 0.25/0.24 0.75/0.76 1/0.92',colorbalance=rs=0.03:bs=0.04,eq=saturation=0.86",
        "high_contrast_noir": "hue=s=0,curves=all='0/0 0.25/0.14 0.75/0.86 1/1',vignette=PI/4",
    }
    if color_filter not in mapping:
        raise ValueError(f"Unknown color_filter '{color_filter}'")
    return mapping[color_filter]


def apply_post_fx_graph(
    in_label: str,
    out_label: str,
    color_filter: str,
    visual_effect: str,
    width: int,
    height: int,
    fps: int = 30,
) -> List[str]:
    """Build filtergraph stage(s) mapping in_label -> out_label with color_filter and visual_effect."""
    parts: List[str] = []
    cur = in_label

    cf = build_color_filter_chain(color_filter)
    if cf:
        nxt = "[fx_color]" if (visual_effect and visual_effect != "none") else out_label
        parts.append(f"{cur}{cf}{nxt}")
        cur = nxt

    if not visual_effect or visual_effect == "none":
        if not parts:
            parts.append(f"{cur}null{out_label}")
        return parts

    scale_ratio = width / 1280.0
    if visual_effect == "waving":
        ow = _even(int(round(width * 1.12)))
        oh = _even(int(round(height * 1.12)))
        ax = max(8, int(round(18 * scale_ratio)))
        ay = max(6, int(round(12 * scale_ratio)))
        parts.append(
            f"{cur}scale={ow}:{oh}:flags=lanczos,"
            f"rotate='0.020*sin(3.2*t)':fillcolor=black,"
            f"crop={width}:{height}:'(iw-{width})/2+{ax}*sin(2.8*t)':'(ih-{height})/2+{ay}*cos(2.3*t)'{out_label}"
        )
    elif visual_effect == "vibrating":
        ow = _even(int(round(width * 1.06)))
        oh = _even(int(round(height * 1.06)))
        jx = max(4, int(round(9 * scale_ratio)))
        jy = max(4, int(round(7 * scale_ratio)))
        parts.append(
            f"{cur}scale={ow}:{oh}:flags=lanczos,"
            f"crop={width}:{height}:'(iw-{width})/2+{jx}*sin(45*t)+{jx // 2}*cos(73*t)':'(ih-{height})/2+{jy}*cos(53*t)+{jy // 2}*sin(67*t)'{out_label}"
        )
    elif visual_effect == "beating":
        ow = _even(int(round(width * 1.20)))
        oh = _even(int(round(height * 1.20)))
        half_period = max(8, int(round(fps * 0.5)))
        parts.append(
            f"{cur}scale={ow}:{oh}:flags=lanczos,"
            f"zoompan=z='1.02+0.07*pow(max(0,sin(PI*in/{half_period})),4)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={width}x{height}:fps={fps},"
            f"eq=brightness='0.055*pow(max(0,sin(PI*t*2)),4)':eval=frame{out_label}"
        )
    elif visual_effect == "glitch_rgb":
        ow = _even(int(round(width * 1.05)))
        oh = _even(int(round(height * 1.05)))
        jx = max(5, int(round(10 * scale_ratio)))
        shift = max(4, int(round(7 * scale_ratio)))
        parts.append(
            f"{cur}scale={ow}:{oh}:flags=lanczos,"
            f"crop={width}:{height}:'(iw-{width})/2+{jx}*gte(sin(t*19)\\,0.84)*sin(t*97)':'(ih-{height})/2',"
            f"rgbashift=rh={shift}:bh=-{shift}:edge=smear{out_label}"
        )
    elif visual_effect == "vignette_pulse":
        parts.append(f"{cur}vignette='PI/4+0.12*sin(t*3.14)':eval=frame{out_label}")
    elif visual_effect == "film_grain":
        parts.append(f"{cur}noise=alls=14:allf=t+u,eq=brightness='0.025*sin(t*23)':eval=frame{out_label}")
    elif visual_effect == "prism_glow":
        sigma = max(8, int(round(14 * scale_ratio)))
        parts.append(
            f"{cur}format=gbrp,split[pg_a][pg_b];[pg_b]gblur=sigma={sigma}[pg_g];"
            f"[pg_a][pg_g]blend=all_mode=screen:all_opacity=0.28,format=yuv420p{out_label}"
        )
    elif visual_effect == "strobe_flash":
        parts.append(
            f"{cur}eq=brightness='0.14*pow(max(0,sin(PI*t*2.5)),8)':"
            f"contrast='1+0.12*pow(max(0,sin(PI*t*2.5)),8)':eval=frame{out_label}"
        )
    elif visual_effect == "spin_drift":
        ow = _even(int(round(width * 1.12)))
        oh = _even(int(round(height * 1.12)))
        parts.append(f"{cur}scale={ow}:{oh}:flags=lanczos,rotate='0.035*sin(t*1.6)':fillcolor=black,crop={width}:{height}{out_label}")
    elif visual_effect == "scanlines_crt":
        step = max(3, int(round(4 * scale_ratio)))
        parts.append(f"{cur}drawgrid=w=0:h={step}:t=1:c=black@0.26,eq=contrast=1.08:saturation=1.15{out_label}")
    else:
        raise ValueError(f"Unknown visual_effect '{visual_effect}'")

    return parts


def _goertzel_power(samples: List[float], sample_rate: int, target_hz: float) -> float:
    n = len(samples)
    if n == 0:
        return 0.0
    k = int(0.5 + (n * target_hz) / sample_rate)
    omega = (2.0 * math.pi * k) / max(1, n)
    coeff = 2.0 * math.cos(omega)
    s0 = 0.0
    s1 = 0.0
    s2 = 0.0
    for x in samples:
        s0 = x + coeff * s1 - s2
        s2 = s1
        s1 = s0
    power = s1 * s1 + s2 * s2 - coeff * s1 * s2
    return math.sqrt(max(0.0, power)) / max(1, n)


def extract_audio_viz_frames(
    wav_path: Optional[Path],
    duration_sec: float,
    viz_fps: int = 12,
    num_bars: int = 10,
) -> List[List[float]]:
    """Compute smoothed normalized 10-band equalizer heights [0.10..1.0] across video duration.

    Reads real PCM frequencies from wav_path when present and non-silent; falls back to
    a lively musical beat curve when running in silent_test or still-image preview mode.
    """
    n_frames = max(1, int(math.ceil(max(0.1, duration_sec) * viz_fps)))
    bands_hz = [110.0, 180.0, 290.0, 440.0, 680.0, 1020.0, 1550.0, 2300.0, 3400.0, 5000.0][:num_bars]

    pcm_samples: Optional[List[float]] = None
    sr = 48000

    if wav_path and wav_path.exists():
        try:
            with wave.open(str(wav_path), "rb") as wf:
                sr = wf.getframerate()
                n_ch = wf.getnchannels()
                sw = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
                if sw == 2 and len(raw) >= 4:
                    total_vals = len(raw) // 2
                    vals = struct.unpack(f"<{total_vals}h", raw)
                    if n_ch > 1:
                        pcm_samples = [vals[i] / 32768.0 for i in range(0, len(vals), n_ch)]
                    else:
                        pcm_samples = [v / 32768.0 for v in vals]
        except Exception:
            pcm_samples = None

    has_signal = False
    if pcm_samples:
        peak = max((abs(v) for v in pcm_samples[::16]), default=0.0)
        has_signal = peak > 1e-4

    raw_frames: List[List[float]] = []
    if has_signal and pcm_samples is not None:
        win_len = max(128, min(1024, int(sr / viz_fps)))
        step_len = max(1, int(sr / viz_fps))
        max_band_val = 1e-6
        for f_idx in range(n_frames):
            center = min(len(pcm_samples) - 1, int(f_idx * step_len))
            start = max(0, center - win_len // 2)
            chunk = pcm_samples[start : start + win_len]
            # Subsample chunk to <= 256 pts for ultra-fast Goertzel across long videos
            stride = max(1, len(chunk) // 256)
            sub = chunk[::stride]
            eff_sr = max(1000, sr // stride)
            row = [_goertzel_power(sub, eff_sr, hz) for hz in bands_hz]
            row_max = max(row, default=0.0)
            if row_max > max_band_val:
                max_band_val = row_max
            raw_frames.append(row)

        # Normalize relative to 85th-percentile headroom so speech dynamics pop
        scale = 1.0 / max(1e-5, max_band_val * 0.80)
        for row in raw_frames:
            for b in range(num_bars):
                row[b] = min(1.0, max(0.10, (row[b] * scale) ** 0.72))
    else:
        # Rhythmic multi-band beat pattern for preview or silent_test
        for f_idx in range(n_frames):
            t = f_idx / float(viz_fps)
            beat = 0.5 + 0.5 * math.sin(t * 5.2)
            pulse = 0.5 + 0.5 * math.cos(t * 9.4)
            row = []
            for b in range(num_bars):
                arch = 1.0 - abs(b - (num_bars - 1) * 0.45) / (num_bars * 0.65)
                val = 0.18 + 0.52 * arch * (0.55 + 0.45 * math.sin(t * (4.0 + b * 1.15) + b * 0.7))
                val = val * (0.72 + 0.28 * (beat if b < 5 else pulse))
                row.append(min(1.0, max(0.12, val)))
            raw_frames.append(row)

    # Smooth attack/release across frames
    smoothed: List[List[float]] = []
    prev = [0.22] * num_bars
    for row in raw_frames:
        cur = []
        for b in range(num_bars):
            target = row[b]
            alpha = 0.68 if target > prev[b] else 0.34
            val = prev[b] * (1.0 - alpha) + target * alpha
            cur.append(round(min(1.0, max(0.10, val)), 3))
        smoothed.append(cur)
        prev = cur
    return smoothed
