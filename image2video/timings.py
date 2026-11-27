"""Duration math, word-timing estimation, and segment audio construction (SPEC v1.4 §5, §8, §9)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
from typing import List, Optional, Tuple
import wave


FADE_OVERLAP_SEC = 0.30
_ALPHA_NUM_RE = re.compile(r"[^A-Za-z0-9]+")


@dataclass
class WordTiming:
    word: str
    start: float
    end: float


@dataclass
class SegmentTiming:
    entry_index: int
    audio_duration: float
    hold: float
    gap: float
    segment_duration: float
    timeline_start: float
    timeline_end: float


def measure_wav_duration(wav_path: Path) -> float:
    """Measure exact duration in seconds from a WAV file header."""
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        if rate <= 0:
            raise ValueError(f"Invalid sample rate {rate} in WAV: {wav_path}")
        return frames / float(rate)


def compute_segment_duration(
    audio_duration: float,
    hold: float,
    is_first: bool,
    gap_sec: float = 0.15,
) -> Tuple[float, float]:
    """Compute (gap, total_segment_duration) per SPEC v1.4 §5 rule 2.

    D = max(1.0, D_audio) + hold + gap
    where gap = 0 for the first entry, else gap_sec.
    """
    gap = 0.0 if is_first else float(gap_sec)
    total = max(1.0, float(audio_duration)) + float(hold) + gap
    return round(gap, 6), round(total, 6)


def compute_total_duration(
    segment_durations: List[float],
    transition: str,
    fade_overlap: float = FADE_OVERLAP_SEC,
) -> float:
    """Compute total video duration accounting for transition overlaps (§5 rule 3)."""
    if not segment_durations:
        return 0.0
    total = sum(segment_durations)
    if transition == "fade" and len(segment_durations) > 1:
        total -= (len(segment_durations) - 1) * fade_overlap
    return round(max(0.0, total), 6)


def compute_timeline_positions(
    segment_durations: List[float],
    transition: str,
    fade_overlap: float = FADE_OVERLAP_SEC,
) -> List[Tuple[float, float]]:
    """Return (start_sec, end_sec) on the final video timeline for each segment."""
    positions: List[Tuple[float, float]] = []
    cursor = 0.0
    overlap = fade_overlap if transition == "fade" else 0.0
    for idx, dur in enumerate(segment_durations):
        start = cursor if idx == 0 else max(0.0, cursor - overlap)
        end = start + dur
        positions.append((round(start, 6), round(end, 6)))
        cursor = end
    return positions


def estimate_word_timings(
    text: str,
    audio_duration: float,
    offset: float = 0.0,
) -> List[WordTiming]:
    """Length-weighted word timing estimation (§9.1).

    Splits audio_duration across words in proportion to character length.
    """
    words = [w for w in text.strip().split() if w]
    if not words:
        return []
    eff_duration = max(0.2, float(audio_duration))
    weights = [max(1, len(_ALPHA_NUM_RE.sub("", w)) or len(w)) for w in words]
    total_weight = float(sum(weights))

    timings: List[WordTiming] = []
    cursor = float(offset)
    for idx, (word, wt) in enumerate(zip(words, weights)):
        dur = eff_duration * (wt / total_weight)
        start = cursor
        if idx == len(words) - 1:
            end = float(offset) + eff_duration
        else:
            end = start + dur
        timings.append(WordTiming(word=word, start=round(start, 4), end=round(end, 4)))
        cursor = end
    return timings


def build_segment_audio(
    narration_wav: Optional[Path],
    segment_duration: float,
    gap: float,
    out_wav: Path,
    sample_rate: int = 48000,
) -> None:
    """Build segment audio: `gap` silence + narration WAV + trailing silence padding to exact `segment_duration`.

    Never stretches or cuts narration audio (unless silent beat with no WAV).
    """
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if narration_wav is None or not narration_wav.exists():
        # Silent segment of exact duration
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={sample_rate}:cl=stereo",
            "-t",
            f"{segment_duration:.6f}",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Failed to build silent segment audio: {res.stderr.strip()}")
        return

    delay_ms = int(round(max(0.0, gap) * 1000.0))
    if delay_ms > 0:
        afilter = (
            f"aresample={sample_rate},aformat=sample_fmts=s16:channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms},apad,atrim=0:{segment_duration:.6f}"
        )
    else:
        afilter = (
            f"aresample={sample_rate},aformat=sample_fmts=s16:channel_layouts=stereo,"
            f"apad,atrim=0:{segment_duration:.6f}"
        )

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(narration_wav),
        "-af",
        afilter,
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to build padded segment audio for {narration_wav.name}: {res.stderr.strip()}")
