"""Configuration, defaults, resolution map, and strict precedence resolution."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple


RESOLUTIONS: Dict[str, Tuple[int, int]] = {
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "2K": (2560, 1440),  # QHD 2560x1440
    "4K": (3840, 2160),
}

ASPECT_RATIOS = ("16:9",)
FPS_SUPPORTED = (30,)
TTS_ENGINES = ("kokoro", "chatterbox")
ANIMATION_MODES = ("per_image", "cycle", "random")
TRANSITIONS = ("fade", "none")
NVENC_PRESETS = ("p1", "p2", "p3", "p4", "p5", "p6", "p7")

CAPTION_FONTS = (
    "Anton",
    "Bebas Neue",
    "Oswald Bold",
    "Barlow Condensed ExtraBold",
    "Archivo Black",
    "Montserrat Bold",
    "Poppins Bold",
    "Poppins ExtraBold",
    "Kanit ExtraBold",
    "Chakra Petch Bold",
    "Bangers",
    "Lilita One",
    "Righteous",
    "Titan One",
    "Playfair Display Black",
    "DejaVu Sans Bold",
    "Liberation Sans Bold",
)

# Color definitions: key -> (human label, hex RGB, alpha 0..1)
CAPTION_BOX_COLORS: Dict[str, Tuple[str, str, float]] = {
    "black_70": ("Black Matte 70% (#0A0D14 @ 74%)", "#0A0D14", 0.74),
    "black_50": ("Black Matte 50% (#0A0D14 @ 52%)", "#0A0D14", 0.52),
    "slate_glass": ("Frosted Slate (#0F172A @ 84%)", "#0F172A", 0.84),
    "purple": ("Royal Violet (#6D28D9 @ 84%)", "#6D28D9", 0.84),
    "teal_dark": ("Deep Teal (#0F766E @ 84%)", "#0F766E", 0.84),
    "crimson": ("Cinema Crimson (#991B1B @ 84%)", "#991B1B", 0.84),
    "none": ("None (shadow & glow only)", "#0A0D14", 0.0),
}

CAPTION_COLORS: Dict[str, Tuple[str, str]] = {
    "yellow": ("Yellow (#FFD21F)", "#FFD21F"),
    "purple": ("Purple (#7B2FF7)", "#7B2FF7"),
    "cyan": ("Cyan (#22D3EE)", "#22D3EE"),
    "orange": ("Orange (#FB923C)", "#FB923C"),
    "white": ("White (#FFFFFF)", "#FFFFFF"),
    "light_grey": ("Light grey (#E5E7EB)", "#E5E7EB"),
}

CAPTION_WORD_COLOR_KEYS = ("yellow", "purple", "cyan", "orange", "white")
CAPTION_BASE_COLOR_KEYS = ("white", "light_grey")
CAPTION_SIDE_COLOR_KEYS = ("white", "yellow", "cyan", "orange", "purple")

CAPTION_POSITIONS = (
    "bottom",
    "lower_third",
    "centre",
    "upper_third",
    "top",
    "top_left",
    "top_right",
    "bottom_left",
    "bottom_right",
)
CAPTION_STYLES = (
    "bottom_karaoke",
    "side_stack",
    "word_spotlight",
    "kinetic_underline",
    "split_badge",
    "typewriter_reveal",
)
CAPTION_SIZE_SCALES: Dict[str, Tuple[str, float, bool]] = {
    "compact": ("Compact (0.80x · 7.2% H)", 0.80, False),
    "standard": ("Standard (1.00x · 9.0% H)", 1.00, False),
    "large": ("Large (1.18x · 10.6% H)", 1.18, False),
    "headline": ("Headline (1.32x · 11.9% H)", 1.32, False),
    "dynamic_pop": ("Dynamic Pop (1.00x + Bounce)", 1.00, True),
}
SIDE_OPTIONS = ("left", "right")

SIDE_SIZE_PATTERNS: Dict[str, Tuple[str, Tuple[float, float, float]]] = {
    "larger_smaller_larger": ("Larger, smaller, larger (1.20x / 0.85x / 1.20x)", (1.20, 0.85, 1.20)),
    "large_small_smaller": ("Large, small, smaller (1.10x / 0.90x / 0.75x)", (1.10, 0.90, 0.75)),
    "all_small": ("All small (0.85x / 0.85x / 0.85x)", (0.85, 0.85, 0.85)),
    "all_large": ("All large (1.20x / 1.20x / 1.20x)", (1.20, 1.20, 1.20)),
    "pyramid": ("Pyramid build (0.80x / 1.05x / 1.30x)", (0.80, 1.05, 1.30)),
    "spotlight": ("Center spotlight (0.85x / 1.30x / 0.85x)", (0.85, 1.30, 0.85)),
}

AUDIO_VIZ_QUADRANTS = ("top_left", "top_right", "bottom_left", "bottom_right")
AUDIO_VIZ_STYLES: Dict[str, str] = {
    "bars_pill": "Frosted Equalizer Pill",
    "bars_minimal": "Floating Equalizer Bars",
    "mirror_bars": "Symmetric Mirror Bars",
}

VISUAL_EFFECTS: Dict[str, str] = {
    "none": "None (Clean)",
    "waving": "Waving (Sinusoidal Drift)",
    "vibrating": "Vibrating (Micro Shake)",
    "beating": "Beating (Heartbeat Pulse)",
    "glitch_rgb": "RGB Glitch Split",
    "vignette_pulse": "Breathing Vignette",
    "film_grain": "35mm Film Grain + Flicker",
    "prism_glow": "Dreamy Prism Bloom",
    "strobe_flash": "Beat Light Pulse",
    "spin_drift": "Hypnotic Tilt Drift",
    "scanlines_crt": "Retro CRT Scanlines",
}

COLOR_FILTERS: Dict[str, str] = {
    "none": "None (Original)",
    "cinematic": "Cinematic (Teal & Orange)",
    "black_and_white": "Black & White (Noir)",
    "vintage_sepia": "Vintage Sepia",
    "cyberpunk_neon": "Cyberpunk Neon",
    "warm_golden": "Golden Hour",
    "moody_nordic": "Moody Nordic",
    "pastel_dream": "Pastel Dream",
    "vivid_pop": "Vivid HDR Pop",
    "matrix_green": "Emerald Sci-Fi",
    "sunset_amber": "Sunset Amber",
    "faded_film": "Matte Kodak Film",
    "high_contrast_noir": "Chiaroscuro Contrast",
}


@dataclass
class PipelineConfig:
    """Resolved runtime configuration for a project render."""

    resolution: str = "2K"
    fps: int = 30
    aspect: str = "16:9"
    tts_engine: str = "kokoro"
    voice: str = "af_bella"
    tts_speed: float = 1.0
    animation_mode: str = "per_image"
    transition: str = "fade"
    caption_font: str = "Anton"
    caption_box_color: str = "black_70"
    caption_word_color: str = "yellow"
    caption_base_color: str = "white"
    caption_position: str = "bottom"
    caption_style: str = "bottom_karaoke"
    caption_size: str = "standard"
    caption_side: str = "right"
    caption_side_size: str = "larger_smaller_larger"
    side_topbottom_color: str = "white"
    side_middle_color: str = "yellow"
    audio_viz_enabled: bool = False
    audio_viz_style: str = "bars_pill"
    audio_viz_quadrant: str = "top_right"
    audio_viz_mic: bool = True
    audio_viz_color: str = "cyan"
    visual_effect: str = "none"
    color_filter: str = "none"
    output_name: str = "auto"

    # Extended / config-only tuning fields from SPEC v1.4
    slide_zoom: float = 1.25
    gap_sec: float = 0.15
    nvenc_preset: str = "p1"
    render_workers: int = 3
    allow_unscripted_images: bool = False
    exaggeration: float = 0.5
    cfg_weight: float = 0.5
    temperature: float = 0.8
    confirm_4k_low_ram: bool = False

    def dimensions(self) -> Tuple[int, int]:
        return RESOLUTIONS[self.resolution]

    def resolved_output_filename(self, project_slug: str) -> str:
        if self.output_name and self.output_name.lower() != "auto":
            name = self.output_name.strip()
            return name if name.lower().endswith(".mp4") else f"{name}.mp4"
        safe_slug = sanitize_filename(project_slug)
        return f"{safe_slug}_{self.resolution}_{self.fps}fps.mp4"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


DEFAULT_CONFIG = PipelineConfig()


class ConfigValidationError(ValueError):
    """Raised when configuration values are invalid."""


def sanitize_filename(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in name.strip())
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned.strip("_.") or "video"


def validate_config(cfg: PipelineConfig) -> None:
    """Validate all configuration constraints per SPEC v1.4."""
    errors = []
    if cfg.resolution not in RESOLUTIONS:
        errors.append(f"resolution '{cfg.resolution}' must be one of {list(RESOLUTIONS)}")
    if cfg.fps not in FPS_SUPPORTED:
        errors.append(f"fps '{cfg.fps}' must be 30 in v1")
    if cfg.aspect not in ASPECT_RATIOS:
        errors.append(f"aspect '{cfg.aspect}' must be '16:9' in v1")
    if cfg.tts_engine not in TTS_ENGINES:
        errors.append(f"tts_engine '{cfg.tts_engine}' must be one of {TTS_ENGINES}")
    if not (0.7 <= float(cfg.tts_speed) <= 1.3):
        errors.append(f"tts_speed {cfg.tts_speed} must be between 0.7 and 1.3")
    if cfg.animation_mode not in ANIMATION_MODES:
        errors.append(f"animation_mode '{cfg.animation_mode}' must be one of {ANIMATION_MODES}")
    if cfg.transition not in TRANSITIONS:
        errors.append(f"transition '{cfg.transition}' must be one of {TRANSITIONS}")
    if cfg.caption_font not in CAPTION_FONTS:
        errors.append(f"caption_font '{cfg.caption_font}' must be one of {CAPTION_FONTS}")
    if cfg.caption_box_color not in CAPTION_BOX_COLORS:
        errors.append(f"caption_box_color '{cfg.caption_box_color}' must be one of {list(CAPTION_BOX_COLORS)}")
    if cfg.caption_word_color not in CAPTION_COLORS:
        errors.append(f"caption_word_color '{cfg.caption_word_color}' must be one of {list(CAPTION_COLORS)}")
    if cfg.caption_base_color not in CAPTION_COLORS:
        errors.append(f"caption_base_color '{cfg.caption_base_color}' must be one of {list(CAPTION_COLORS)}")
    if cfg.caption_position not in CAPTION_POSITIONS:
        errors.append(f"caption_position '{cfg.caption_position}' must be one of {CAPTION_POSITIONS}")
    if cfg.caption_style not in CAPTION_STYLES:
        errors.append(f"caption_style '{cfg.caption_style}' must be one of {CAPTION_STYLES}")
    if cfg.caption_size not in CAPTION_SIZE_SCALES:
        errors.append(f"caption_size '{cfg.caption_size}' must be one of {list(CAPTION_SIZE_SCALES)}")
    if cfg.caption_side not in SIDE_OPTIONS:
        errors.append(f"caption_side '{cfg.caption_side}' must be one of {SIDE_OPTIONS}")
    if cfg.caption_side_size not in SIDE_SIZE_PATTERNS:
        errors.append(f"caption_side_size '{cfg.caption_side_size}' must be one of {list(SIDE_SIZE_PATTERNS)}")
    if cfg.side_topbottom_color not in CAPTION_COLORS:
        errors.append(f"side_topbottom_color '{cfg.side_topbottom_color}' must be one of {list(CAPTION_COLORS)}")
    if cfg.side_middle_color not in CAPTION_COLORS:
        errors.append(f"side_middle_color '{cfg.side_middle_color}' must be one of {list(CAPTION_COLORS)}")
    if cfg.audio_viz_style not in AUDIO_VIZ_STYLES:
        errors.append(f"audio_viz_style '{cfg.audio_viz_style}' must be one of {list(AUDIO_VIZ_STYLES)}")
    if cfg.audio_viz_quadrant not in AUDIO_VIZ_QUADRANTS:
        errors.append(f"audio_viz_quadrant '{cfg.audio_viz_quadrant}' must be one of {AUDIO_VIZ_QUADRANTS}")
    if cfg.audio_viz_color not in CAPTION_COLORS:
        errors.append(f"audio_viz_color '{cfg.audio_viz_color}' must be one of {list(CAPTION_COLORS)}")
    if cfg.visual_effect not in VISUAL_EFFECTS:
        errors.append(f"visual_effect '{cfg.visual_effect}' must be one of {list(VISUAL_EFFECTS)}")
    if cfg.color_filter not in COLOR_FILTERS:
        errors.append(f"color_filter '{cfg.color_filter}' must be one of {list(COLOR_FILTERS)}")
    if not (1.10 <= float(cfg.slide_zoom) <= 1.50):
        errors.append(f"slide_zoom {cfg.slide_zoom} must be between 1.10 and 1.50")
    if not (0.0 <= float(cfg.gap_sec) <= 1.0):
        errors.append(f"gap_sec {cfg.gap_sec} must be between 0.0 and 1.0")
    if cfg.nvenc_preset not in NVENC_PRESETS:
        errors.append(f"nvenc_preset '{cfg.nvenc_preset}' must be one of {NVENC_PRESETS}")
    if not (1 <= int(cfg.render_workers) <= 4):
        errors.append(f"render_workers {cfg.render_workers} must be between 1 and 4")
    if not str(cfg.voice).strip():
        errors.append("voice must not be empty")

    if errors:
        raise ConfigValidationError("; ".join(errors))


def resolve_settings(
    widget_overrides: Optional[Mapping[str, Any]] = None,
    config_json: Optional[Mapping[str, Any]] = None,
) -> Tuple[PipelineConfig, Dict[str, str]]:
    """Resolve settings with absolute precedence: widget -> config.json -> default.

    Returns (PipelineConfig, sources) where sources maps each setting name to
    'widget', 'config.json', or 'default'.
    """
    defaults = DEFAULT_CONFIG.to_dict()
    widget_map = dict(widget_overrides or {})
    file_map = dict(config_json or {})

    resolved: Dict[str, Any] = {}
    sources: Dict[str, str] = {}

    for key, default_val in defaults.items():
        if key in widget_map and widget_map[key] is not None:
            resolved[key] = _coerce_field(key, widget_map[key], default_val)
            sources[key] = "widget"
        elif key in file_map and file_map[key] is not None:
            resolved[key] = _coerce_field(key, file_map[key], default_val)
            sources[key] = "config.json"
        else:
            resolved[key] = default_val
            sources[key] = "default"

    # Normalize voice default if engine was switched to chatterbox and voice remained default af_bella from default source
    if (
        resolved["tts_engine"] == "chatterbox"
        and sources["voice"] == "default"
    ):
        resolved["voice"] = "default"

    cfg = PipelineConfig(**resolved)
    validate_config(cfg)
    return cfg, sources


def _coerce_field(key: str, value: Any, default_val: Any) -> Any:
    if isinstance(default_val, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if isinstance(default_val, int):
        return int(value)
    if isinstance(default_val, float):
        return float(value)
    return str(value).strip() if isinstance(value, str) else value


def format_resolved_settings(cfg: PipelineConfig, sources: Mapping[str, str]) -> str:
    """Format resolved settings table with explicit source attribution."""
    lines = ["Resolved Pipeline Settings (precedence: widget > config.json > default):"]
    for key, value in cfg.to_dict().items():
        src = sources.get(key, "default")
        lines.append(f"  {key:<24} = {value!r:<28} [{src}]")
    return "\n".join(lines)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_fingerprint(
    script_path: Path,
    config_path: Optional[Path],
    image_paths: Iterable[Path],
    cfg: PipelineConfig,
    voice_ref_path: Optional[Path] = None,
) -> str:
    """Compute deterministic SHA-256 fingerprint of all inputs and resolved settings."""
    payload: Dict[str, Any] = {
        "script_sha256": sha256_file(script_path),
        "config_sha256": sha256_file(config_path) if config_path and config_path.exists() else None,
        "voice_ref_sha256": sha256_file(voice_ref_path) if voice_ref_path and voice_ref_path.exists() else None,
        "images": [
            {"name": p.name, "sha256": sha256_file(p)}
            for p in sorted(image_paths, key=lambda x: x.name)
        ],
        "settings": {
            "resolution": cfg.resolution,
            "fps": cfg.fps,
            "aspect": cfg.aspect,
            "tts_engine": cfg.tts_engine,
            "voice": cfg.voice,
            "tts_speed": round(float(cfg.tts_speed), 4),
            "animation_mode": cfg.animation_mode,
            "transition": cfg.transition,
            "caption_font": cfg.caption_font,
            "caption_box_color": cfg.caption_box_color,
            "caption_word_color": cfg.caption_word_color,
            "caption_base_color": cfg.caption_base_color,
            "caption_position": cfg.caption_position,
            "caption_style": cfg.caption_style,
            "caption_size": cfg.caption_size,
            "caption_side": cfg.caption_side,
            "caption_side_size": cfg.caption_side_size,
            "side_topbottom_color": cfg.side_topbottom_color,
            "side_middle_color": cfg.side_middle_color,
            "audio_viz_enabled": bool(cfg.audio_viz_enabled),
            "audio_viz_style": cfg.audio_viz_style,
            "audio_viz_quadrant": cfg.audio_viz_quadrant,
            "audio_viz_mic": bool(cfg.audio_viz_mic),
            "audio_viz_color": cfg.audio_viz_color,
            "visual_effect": cfg.visual_effect,
            "color_filter": cfg.color_filter,
            "slide_zoom": round(float(cfg.slide_zoom), 4),
            "gap_sec": round(float(cfg.gap_sec), 4),
        },
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
