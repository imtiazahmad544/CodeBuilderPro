"""Project discovery, image sorting/decoding validation, and script/config loading."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Dict, List, Mapping, Optional, Tuple

from image2video.animate import VALID_PRESETS
from image2video.config import PipelineConfig, resolve_settings
from image2video.tts import validate_voice_for_engine


SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
_LEADING_INT_RE = re.compile(r"^(\d+)")


class ProjectValidationError(ValueError):
    """Raised when project layout, script.json, or images fail validation."""


@dataclass
class DiscoveredImage:
    index: int
    path: Path
    width: int
    height: int


@dataclass
class ScriptEntry:
    index: int
    image: str
    image_path: Path
    image_width: int
    image_height: int
    text: str
    animation: str
    hold: float
    voice: Optional[str]
    caption: Optional[str]
    is_silent_beat: bool
    is_unscripted: bool = False

    @property
    def display_text(self) -> str:
        return self.caption if self.caption is not None else self.text

    @property
    def has_caption_override(self) -> bool:
        return self.caption is not None and self.caption.strip() != self.text.strip()


@dataclass
class ProjectData:
    project_dir: Path
    project_name: str
    language: str
    images_dir: Path
    script_path: Path
    config_path: Optional[Path]
    voice_ref_path: Optional[Path]
    images: List[DiscoveredImage]
    skipped_files: List[str]
    entries: List[ScriptEntry]
    config: PipelineConfig
    setting_sources: Dict[str, str]
    warnings: List[str]


def discover_images(images_dir: Path) -> Tuple[List[Path], List[str]]:
    """Scan images_dir, accept supported formats, sort by leading integer.

    Returns (sorted_paths, skipped_filenames).
    """
    if not images_dir.exists() or not images_dir.is_dir():
        raise ProjectValidationError(f"Images directory not found: {images_dir}")

    matched: List[Tuple[int, str, Path]] = []
    skipped: List[str] = []

    for item in sorted(images_dir.iterdir(), key=lambda p: p.name.lower()):
        if not item.is_file():
            continue
        if item.name.startswith("."):
            continue
        ext = item.suffix.lower()
        if ext not in SUPPORTED_IMAGE_EXTS:
            skipped.append(f"{item.name} (unsupported extension '{ext or 'none'}')")
            continue
        m = _LEADING_INT_RE.match(item.stem)
        if not m:
            skipped.append(f"{item.name} (missing leading integer)")
            continue
        matched.append((int(m.group(1)), item.name.lower(), item))

    matched.sort(key=lambda t: (t[0], t[1]))
    return [t[2] for t in matched], skipped


def inspect_and_validate_image(path: Path) -> Tuple[int, int]:
    """Verify an image file decodes cleanly and return oriented (width, height)."""
    if not path.exists() or not path.is_file():
        raise ProjectValidationError(f"Image file missing: {path}")
    if path.stat().st_size == 0:
        raise ProjectValidationError(f"Image file is empty (0 bytes): {path.name}")

    try:
        from PIL import Image, ImageOps

        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            oriented = ImageOps.exif_transpose(img)
            w, h = oriented.size
            oriented.load()
        if w <= 0 or h <= 0:
            raise ProjectValidationError(f"Image has invalid dimensions ({w}x{h}): {path.name}")
        return int(w), int(h)
    except ImportError:
        # Fallback using ffprobe + ffmpeg single-frame decode when PIL is unavailable
        probe_cmd = [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ]
        probe = subprocess.run(probe_cmd, capture_output=True, text=True)
        if probe.returncode != 0:
            raise ProjectValidationError(f"Undecodable image '{path.name}': {probe.stderr.strip()}")
        try:
            info = json.loads(probe.stdout or "{}")
            streams = info.get("streams") or []
            if not streams:
                raise ProjectValidationError(f"No video/image stream found in '{path.name}'")
            s0 = streams[0]
            w = int(s0.get("width", 0))
            h = int(s0.get("height", 0))
            # Check EXIF rotation
            rot = 0
            tags = s0.get("tags") or {}
            if "rotate" in tags:
                rot = int(float(tags["rotate"]))
            for sd in s0.get("side_data_list") or []:
                if "rotation" in sd:
                    rot = int(float(sd["rotation"]))
            if abs(rot) in (90, 270):
                w, h = h, w
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            raise ProjectValidationError(f"Could not inspect image '{path.name}': {exc}") from exc

        dec = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-f", "null", "-"],
            capture_output=True,
            text=True,
        )
        if dec.returncode != 0 or w <= 0 or h <= 0:
            raise ProjectValidationError(
                f"Corrupt or undecodable image '{path.name}': {dec.stderr.strip() or 'decode failed'}"
            )
        return w, h
    except ProjectValidationError:
        raise
    except Exception as exc:
        raise ProjectValidationError(f"Corrupt or undecodable image '{path.name}': {exc}") from exc


def load_json_file(path: Path, label: str) -> Dict[str, Any]:
    if not path.exists():
        raise ProjectValidationError(f"{label} missing: {path}")
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProjectValidationError(
            f"{label} invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg} ({path})"
        ) from exc
    if not isinstance(data, dict):
        raise ProjectValidationError(f"{label} must be a JSON object ({path})")
    return data


def load_and_validate_project(
    project_dir: Path | str,
    widget_overrides: Optional[Mapping[str, Any]] = None,
    config_override_path: Optional[Path | str] = None,
) -> ProjectData:
    """Load and validate an entire project BEFORE any TTS or rendering starts."""
    root = Path(project_dir).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ProjectValidationError(f"Project folder does not exist: {root}")

    images_dir = root / "images"
    script_path = root / "script.json"
    default_cfg_path = root / "config.json"
    cfg_path: Optional[Path] = (
        Path(config_override_path).expanduser().resolve()
        if config_override_path
        else (default_cfg_path if default_cfg_path.exists() else None)
    )

    config_json_data: Optional[Dict[str, Any]] = None
    if cfg_path is not None:
        config_json_data = load_json_file(cfg_path, "config.json")

    try:
        cfg, sources = resolve_settings(widget_overrides=widget_overrides, config_json=config_json_data)
    except Exception as exc:
        raise ProjectValidationError(f"Invalid configuration: {exc}") from exc

    script_data = load_json_file(script_path, "script.json")
    project_name = str(script_data.get("project") or root.name).strip()
    language = str(script_data.get("language") or "en").strip() or "en"
    raw_entries = script_data.get("entries")
    if not isinstance(raw_entries, list) or len(raw_entries) == 0:
        raise ProjectValidationError(f"script.json must contain a non-empty 'entries' array ({script_path})")

    sorted_image_paths, skipped_files = discover_images(images_dir)
    if not sorted_image_paths:
        raise ProjectValidationError(f"No valid numbered images found in {images_dir}")

    warnings: List[str] = []
    if skipped_files:
        warnings.append("Skipped non-numbered/unsupported files in images/: " + ", ".join(skipped_files))

    image_by_name: Dict[str, DiscoveredImage] = {}
    discovered_images: List[DiscoveredImage] = []
    out_w, out_h = cfg.dimensions()

    for idx, img_path in enumerate(sorted_image_paths, start=1):
        w, h = inspect_and_validate_image(img_path)
        if out_w > w * 2 or out_h > h * 2:
            warnings.append(
                f"Image '{img_path.name}' ({w}x{h}) will be upscaled >2x for {cfg.resolution} ({out_w}x{out_h})"
            )
        d_img = DiscoveredImage(index=idx, path=img_path, width=w, height=h)
        discovered_images.append(d_img)
        image_by_name[img_path.name] = d_img

    # Validate all entries first, collecting missing files and errors comprehensively
    missing_images: List[str] = []
    entry_errors: List[str] = []
    seen_images: set[str] = set()
    entries: List[ScriptEntry] = []

    voice_ref_candidate = root / "voice_ref.wav"
    voice_ref_path = voice_ref_candidate if voice_ref_candidate.exists() else None

    # Validate project-level voice for engine
    try:
        validate_voice_for_engine(cfg.tts_engine, cfg.voice, voice_ref_path=voice_ref_path, strict=True)
    except ValueError as exc:
        if cfg.tts_engine == "chatterbox":
            warnings.append(str(exc) + " — using Chatterbox engine default voice.")
        else:
            entry_errors.append(str(exc))

    for idx, raw in enumerate(raw_entries):
        entry_num = idx + 1
        if not isinstance(raw, dict):
            entry_errors.append(f"entry {entry_num}: must be a JSON object")
            continue

        img_name = raw.get("image")
        if not isinstance(img_name, str) or not img_name.strip():
            entry_errors.append(f"entry {entry_num}: missing required 'image' filename")
            continue
        img_name = img_name.strip()
        if img_name not in image_by_name:
            missing_images.append(f"entry {entry_num}: image '{img_name}' missing from images/")
            continue
        seen_images.add(img_name)

        if "text" not in raw or not isinstance(raw["text"], str):
            entry_errors.append(f"entry {entry_num}: missing required string field 'text'")
            continue
        text = raw["text"].strip()
        is_silent = len(text) == 0

        animation = str(raw.get("animation") or "auto").strip()
        if animation != "auto" and animation not in VALID_PRESETS:
            entry_errors.append(
                f"entry {entry_num} ({img_name}): unknown animation '{animation}'. Valid presets: {sorted(VALID_PRESETS)}"
            )
            continue

        try:
            hold = float(raw.get("hold", 0.0))
        except (TypeError, ValueError):
            entry_errors.append(f"entry {entry_num} ({img_name}): 'hold' must be a number")
            continue
        if hold < 0.0 or hold > 3.0:
            entry_errors.append(f"entry {entry_num} ({img_name}): hold={hold} must be between 0.0 and 3.0")
            continue

        caption: Optional[str] = None
        if "caption" in raw and raw["caption"] is not None:
            if not isinstance(raw["caption"], str) or not raw["caption"].strip():
                entry_errors.append(f"entry {entry_num} ({img_name}): 'caption' override must be a non-empty string")
                continue
            caption = raw["caption"].strip()

        entry_voice: Optional[str] = None
        if "voice" in raw and raw["voice"] is not None:
            entry_voice = str(raw["voice"]).strip()
            try:
                validate_voice_for_engine(cfg.tts_engine, entry_voice, voice_ref_path=voice_ref_path, strict=True)
            except ValueError as exc:
                entry_errors.append(f"entry {entry_num} ({img_name}): {exc}")
                continue

        if is_silent:
            warnings.append(
                f"Entry {entry_num} ({img_name}): empty narration text — treating as deliberate silent beat "
                f"(duration = {max(1.0, hold):.2f}s before gap)."
            )

        d_img = image_by_name[img_name]
        entries.append(
            ScriptEntry(
                index=idx,
                image=img_name,
                image_path=d_img.path,
                image_width=d_img.width,
                image_height=d_img.height,
                text=text,
                animation=animation,
                hold=hold,
                voice=entry_voice,
                caption=caption,
                is_silent_beat=is_silent,
            )
        )

    unmatched_images = [img.path.name for img in discovered_images if img.path.name not in seen_images]
    if unmatched_images:
        if cfg.allow_unscripted_images:
            next_idx = len(entries)
            for img_name in unmatched_images:
                d_img = image_by_name[img_name]
                warnings.append(
                    f"Unscripted image '{img_name}' rendered silent for 2.0s with 'auto' animation (allow_unscripted_images=true)."
                )
                entries.append(
                    ScriptEntry(
                        index=next_idx,
                        image=img_name,
                        image_path=d_img.path,
                        image_width=d_img.width,
                        image_height=d_img.height,
                        text="",
                        animation="auto",
                        hold=2.0,
                        voice=None,
                        caption=None,
                        is_silent_beat=True,
                        is_unscripted=True,
                    )
                )
                next_idx += 1
        else:
            entry_errors.append(
                f"Entry count mismatch: {len(raw_entries)} script entries vs {len(discovered_images)} discovered images. "
                f"Unmatched images: {unmatched_images}"
            )

    all_errors = missing_images + entry_errors
    if all_errors:
        raise ProjectValidationError("Project validation failed:\n- " + "\n- ".join(all_errors))

    return ProjectData(
        project_dir=root,
        project_name=project_name,
        language=language,
        images_dir=images_dir,
        script_path=script_path,
        config_path=cfg_path,
        voice_ref_path=voice_ref_path,
        images=discovered_images,
        skipped_files=skipped_files,
        entries=entries,
        config=cfg,
        setting_sources=sources,
        warnings=warnings,
    )
