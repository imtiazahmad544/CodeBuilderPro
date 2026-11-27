"""Image-to-Video GPU Pipeline package (SPEC v1.4)."""

__version__ = "3.0.1"

from image2video.config import (
    ASPECT_RATIOS,
    CAPTION_BOX_COLORS,
    CAPTION_COLORS,
    CAPTION_FONTS,
    CAPTION_POSITIONS,
    CAPTION_STYLES,
    DEFAULT_CONFIG,
    NVENC_PRESETS,
    RESOLUTIONS,
    SIDE_OPTIONS,
    SIDE_SIZE_PATTERNS,
    TRANSITIONS,
    TTS_ENGINES,
    PipelineConfig,
    compute_fingerprint,
    resolve_settings,
)
from image2video.project import (
    ProjectData,
    ProjectValidationError,
    ScriptEntry,
    discover_images,
    load_and_validate_project,
)

__all__ = [
    "__version__",
    "ASPECT_RATIOS",
    "CAPTION_BOX_COLORS",
    "CAPTION_COLORS",
    "CAPTION_FONTS",
    "CAPTION_POSITIONS",
    "CAPTION_STYLES",
    "DEFAULT_CONFIG",
    "NVENC_PRESETS",
    "RESOLUTIONS",
    "SIDE_OPTIONS",
    "SIDE_SIZE_PATTERNS",
    "TRANSITIONS",
    "TTS_ENGINES",
    "PipelineConfig",
    "ProjectData",
    "ProjectValidationError",
    "ScriptEntry",
    "compute_fingerprint",
    "discover_images",
    "load_and_validate_project",
    "resolve_settings",
]
