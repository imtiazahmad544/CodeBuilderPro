"""Single-source-of-truth caption styling, 6 dynamic ASS styles, 9 positions, audio equalizer + mic overlay, and PIL/ffmpeg preview."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

from image2video.config import (
    CAPTION_BOX_COLORS,
    CAPTION_COLORS,
    CAPTION_FONTS,
    CAPTION_SIZE_SCALES,
    RESOLUTIONS,
    SIDE_SIZE_PATTERNS,
    PipelineConfig,
)
from image2video.effects import apply_post_fx_graph, extract_audio_viz_frames
from image2video.timings import WordTiming


DEFAULT_FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"

FONT_FILE_CANDIDATES: Dict[str, List[str]] = {
    "Anton": ["Anton-Regular.ttf", "Anton.ttf"],
    "Bebas Neue": ["BebasNeue-Regular.ttf"],
    "Oswald Bold": ["Oswald-Bold.ttf"],
    "Barlow Condensed ExtraBold": ["BarlowCondensed-ExtraBold.ttf"],
    "Archivo Black": ["ArchivoBlack-Regular.ttf"],
    "Montserrat Bold": ["Montserrat-Bold.ttf", "Montserrat-ExtraBold.ttf"],
    "Poppins Bold": ["Poppins-Bold.ttf"],
    "Poppins ExtraBold": ["Poppins-ExtraBold.ttf"],
    "Kanit ExtraBold": ["Kanit-ExtraBold.ttf"],
    "Chakra Petch Bold": ["ChakraPetch-Bold.ttf"],
    "Bangers": ["Bangers-Regular.ttf"],
    "Lilita One": ["LilitaOne-Regular.ttf"],
    "Righteous": ["Righteous-Regular.ttf"],
    "Titan One": ["TitanOne-Regular.ttf"],
    "Playfair Display Black": ["PlayfairDisplay-Black.ttf"],
    "DejaVu Sans Bold": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ],
    "Liberation Sans Bold": [
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "LiberationSans-Bold.ttf",
    ],
}

# Maps display dropdown name -> (ass_font_family, ass_bold_flag, variable_bold_width_factor, extra_spacing_ratio)
ASS_FONT_META: Dict[str, Tuple[str, int, float, float]] = {
    "Anton": ("Anton", 0, 1.00, 0.018),
    "Bebas Neue": ("Bebas Neue", 0, 1.00, 0.025),
    "Oswald Bold": ("Oswald", -1, 1.06, 0.015),
    "Barlow Condensed ExtraBold": ("Barlow Condensed ExtraBold", 0, 1.00, 0.015),
    "Archivo Black": ("Archivo Black", 0, 1.00, 0.005),
    "Montserrat Bold": ("Montserrat", -1, 1.07, 0.008),
    "Poppins Bold": ("Poppins", -1, 1.00, 0.008),
    "Poppins ExtraBold": ("Poppins ExtraBold", 0, 1.00, 0.008),
    "Kanit ExtraBold": ("Kanit ExtraBold", 0, 1.00, 0.012),
    "Chakra Petch Bold": ("Chakra Petch", -1, 1.00, 0.015),
    "Bangers": ("Bangers", 0, 1.00, 0.028),
    "Lilita One": ("Lilita One", 0, 1.00, 0.014),
    "Righteous": ("Righteous", 0, 1.00, 0.016),
    "Titan One": ("Titan One", 0, 1.00, 0.012),
    "Playfair Display Black": ("Playfair Display", -1, 1.08, 0.010),
    "DejaVu Sans Bold": ("DejaVu Sans", -1, 1.00, 0.005),
    "Liberation Sans Bold": ("Liberation Sans", -1, 1.00, 0.008),
}


@dataclass(frozen=True)
class _TTFMetrics:
    units_per_em: int
    hhea_ascender: int
    hhea_descender: int
    win_ascent: int
    win_descent: int
    cap_height: int
    default_advance: int
    advances: Tuple[int, ...]
    cmap: Dict[int, int]

    @property
    def ass_em_height(self) -> int:
        win_sum = self.win_ascent + self.win_descent
        if win_sum > 0:
            return win_sum
        return max(1, self.hhea_ascender - self.hhea_descender)


@lru_cache(maxsize=32)
def _load_ttf_metrics(font_path_str: str) -> Optional[_TTFMetrics]:
    """Pure-Python SFNT (TTF) metric parser for accurate glyph width & optical cap-height math."""
    try:
        data = Path(font_path_str).read_bytes()
        if len(data) < 12:
            return None
        num_tables = struct.unpack(">H", data[4:6])[0]
        tables: Dict[str, Tuple[int, int]] = {}
        for i in range(num_tables):
            off = 12 + i * 16
            if off + 16 > len(data):
                break
            tag = data[off : off + 4].decode("latin1", errors="ignore")
            t_off, t_len = struct.unpack(">II", data[off + 8 : off + 16])
            tables[tag] = (t_off, t_len)

        if "head" not in tables or "hhea" not in tables or "hmtx" not in tables or "cmap" not in tables:
            return None

        head_off = tables["head"][0]
        upm = struct.unpack(">H", data[head_off + 18 : head_off + 20])[0]

        hhea_off = tables["hhea"][0]
        hhea_asc, hhea_desc = struct.unpack(">hh", data[hhea_off + 4 : hhea_off + 8])
        num_hmetrics = struct.unpack(">H", data[hhea_off + 34 : hhea_off + 36])[0]

        win_a, win_d = max(0, hhea_asc), max(0, -hhea_desc)
        cap_h = int(round(hhea_asc * 0.74))
        if "OS/2" in tables:
            os2_off, os2_len = tables["OS/2"]
            os2_ver = struct.unpack(">H", data[os2_off : os2_off + 2])[0]
            if os2_len >= 78:
                wa, wd = struct.unpack(">HH", data[os2_off + 74 : os2_off + 78])
                if wa + wd > 0:
                    win_a, win_d = wa, wd
            if os2_ver >= 2 and os2_len >= 90:
                sc = struct.unpack(">h", data[os2_off + 88 : os2_off + 90])[0]
                if sc > 0:
                    cap_h = sc

        hmtx_off = tables["hmtx"][0]
        adv_list: List[int] = []
        for idx in range(num_hmetrics):
            pos = hmtx_off + idx * 4
            if pos + 2 > len(data):
                break
            adv_list.append(struct.unpack(">H", data[pos : pos + 2])[0])
        default_adv = adv_list[-1] if adv_list else max(1, upm // 2)

        cmap_off = tables["cmap"][0]
        num_sub = struct.unpack(">H", data[cmap_off + 2 : cmap_off + 4])[0]
        chosen_fmt4: Optional[int] = None
        fallback_fmt4: Optional[int] = None
        for i in range(num_sub):
            pos = cmap_off + 4 + i * 8
            if pos + 8 > len(data):
                break
            plat, enc, rel_off = struct.unpack(">HHI", data[pos : pos + 8])
            sub = cmap_off + rel_off
            if sub + 2 > len(data):
                continue
            fmt = struct.unpack(">H", data[sub : sub + 2])[0]
            if fmt == 4:
                if (plat, enc) in ((3, 1), (0, 3)):
                    chosen_fmt4 = sub
                    break
                if fallback_fmt4 is None:
                    fallback_fmt4 = sub

        sub_off = chosen_fmt4 if chosen_fmt4 is not None else fallback_fmt4
        cmap_dict: Dict[int, int] = {}
        if sub_off is not None and sub_off + 14 <= len(data):
            seg_count_x2 = struct.unpack(">H", data[sub_off + 6 : sub_off + 8])[0]
            seg_cnt = seg_count_x2 // 2
            ends_pos = sub_off + 14
            starts_pos = ends_pos + 2 * seg_cnt + 2
            deltas_pos = starts_pos + 2 * seg_cnt
            ranges_pos = deltas_pos + 2 * seg_cnt
            if ranges_pos + 2 * seg_cnt <= len(data):
                ends = struct.unpack(f">{seg_cnt}H", data[ends_pos : ends_pos + 2 * seg_cnt])
                starts = struct.unpack(f">{seg_cnt}H", data[starts_pos : starts_pos + 2 * seg_cnt])
                deltas = struct.unpack(f">{seg_cnt}h", data[deltas_pos : deltas_pos + 2 * seg_cnt])
                ranges = struct.unpack(f">{seg_cnt}H", data[ranges_pos : ranges_pos + 2 * seg_cnt])
                for s_idx in range(seg_cnt):
                    st = starts[s_idx]
                    en = ends[s_idx]
                    if st == 0xFFFF and en == 0xFFFF:
                        continue
                    lo = max(st, 0x0020)
                    hi = min(en, 0x024F)
                    if lo > hi:
                        continue
                    ro = ranges[s_idx]
                    dl = deltas[s_idx]
                    for cp in range(lo, hi + 1):
                        if ro == 0:
                            gid = (cp + dl) & 0xFFFF
                        else:
                            idx_off = ranges_pos + s_idx * 2 + ro + (cp - st) * 2
                            if idx_off + 2 > len(data):
                                continue
                            g = struct.unpack(">H", data[idx_off : idx_off + 2])[0]
                            gid = (g + dl) & 0xFFFF if g != 0 else 0
                        cmap_dict[cp] = gid

        return _TTFMetrics(
            units_per_em=upm,
            hhea_ascender=hhea_asc,
            hhea_descender=hhea_desc,
            win_ascent=win_a,
            win_descent=win_d,
            cap_height=cap_h,
            default_advance=default_adv,
            advances=tuple(adv_list),
            cmap=cmap_dict,
        )
    except Exception:
        return None


def resolve_available_fonts(fonts_dir: Optional[Path] = None) -> Dict[str, Path]:
    """Verify which listed caption fonts actually exist on disk."""
    search_dirs = [d for d in [fonts_dir, DEFAULT_FONTS_DIR, Path("/usr/share/fonts")] if d and d.exists()]
    found: Dict[str, Path] = {}

    for font_name in CAPTION_FONTS:
        candidates = FONT_FILE_CANDIDATES.get(font_name, [])
        for cand in candidates:
            p = Path(cand)
            if p.is_absolute() and p.exists():
                found[font_name] = p
                break
            for sdir in search_dirs:
                direct = sdir / cand
                if direct.exists():
                    found[font_name] = direct
                    break
            if font_name in found:
                break
    return found


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def hex_to_ass_bgr(hex_color: str) -> str:
    """Convert #RRGGBB into ASS 24-bit &HBBGGRR& for \\1c overrides."""
    r, g, b = hex_to_rgb(hex_color)
    return f"&H{b:02X}{g:02X}{r:02X}&"


def hex_to_ass_color(hex_color: str, opacity: float = 1.0) -> str:
    """Convert #RRGGBB + opacity (0..1) into ASS &HAABBGGRR (00=opaque, FF=transparent)."""
    r, g, b = hex_to_rgb(hex_color)
    alpha = int(round((1.0 - max(0.0, min(1.0, opacity))) * 255.0))
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def format_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100.0)))
    cs = cs_total % 100
    s_total = cs_total // 100
    s = s_total % 60
    m_total = s_total // 60
    m = m_total % 60
    h = m_total // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    ms = ms_total % 1000
    s_total = ms_total // 1000
    s = s_total % 60
    m_total = s_total // 60
    m = m_total % 60
    h = m_total // 3600
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


@dataclass(frozen=True)
class CaptionStyle:
    """Single source of truth for ASS subtitle generation and PIL preview rendering."""

    width: int
    height: int
    font_name: str
    ass_font_family: str
    ass_bold: int
    font_width_factor: float
    letter_spacing_px: float
    font_path: Optional[Path]
    font_size: int
    caption_size_key: str
    dynamic_pop: bool
    box_color_key: str
    box_hex: str
    box_opacity: float
    word_color_key: str
    word_hex: str
    base_color_key: str
    base_hex: str
    position: str
    caption_style: str
    caption_side: str
    caption_side_size: str
    side_topbottom_hex: str
    side_middle_hex: str
    audio_viz_enabled: bool
    audio_viz_style: str
    audio_viz_quadrant: str
    audio_viz_mic: bool
    audio_viz_hex: str
    outline_px: int
    shadow_px: int
    margin_v: int
    margin_x: int

    @classmethod
    def from_config(
        cls,
        cfg: PipelineConfig,
        fonts_dir: Optional[Path] = None,
    ) -> "CaptionStyle":
        width, height = RESOLUTIONS[cfg.resolution]
        available_fonts = resolve_available_fonts(fonts_dir)
        font_name = cfg.caption_font
        font_path = available_fonts.get(font_name)
        if font_path is None:
            for fallback_name in ("DejaVu Sans Bold", "Liberation Sans Bold"):
                if fallback_name in available_fonts:
                    font_name = fallback_name
                    font_path = available_fonts[fallback_name]
                    break

        ass_family, ass_bold, width_factor, spacing_ratio = ASS_FONT_META.get(
            font_name, (font_name, -1, 1.0, 0.01)
        )

        _, size_mult, is_pop = CAPTION_SIZE_SCALES[cfg.caption_size]
        _, box_hex, box_opacity = CAPTION_BOX_COLORS[cfg.caption_box_color]
        _, word_hex = CAPTION_COLORS[cfg.caption_word_color]
        _, base_hex = CAPTION_COLORS[cfg.caption_base_color]
        _, side_tb_hex = CAPTION_COLORS[cfg.side_topbottom_color]
        _, side_mid_hex = CAPTION_COLORS[cfg.side_middle_color]
        _, viz_hex = CAPTION_COLORS[cfg.audio_viz_color]

        base_font_size = max(24, int(round(height * 0.09)))  # §9.2: 9% of frame height
        font_size = max(20, int(round(base_font_size * size_mult)))
        scale_ratio = height / 720.0
        outline_px = max(2, int(round(2.4 * scale_ratio)))
        shadow_px = max(1, int(round(1.6 * scale_ratio)))
        margin_v = 0 if cfg.caption_position == "centre" else int(round(height * 0.075))
        margin_x = int(round(width * 0.05))
        letter_spacing_px = round(font_size * spacing_ratio, 2)

        return cls(
            width=width,
            height=height,
            font_name=font_name,
            ass_font_family=ass_family,
            ass_bold=ass_bold,
            font_width_factor=width_factor,
            letter_spacing_px=letter_spacing_px,
            font_path=font_path,
            font_size=font_size,
            caption_size_key=cfg.caption_size,
            dynamic_pop=is_pop,
            box_color_key=cfg.caption_box_color,
            box_hex=box_hex,
            box_opacity=box_opacity,
            word_color_key=cfg.caption_word_color,
            word_hex=word_hex,
            base_color_key=cfg.caption_base_color,
            base_hex=base_hex,
            position=cfg.caption_position,
            caption_style=cfg.caption_style,
            caption_side=cfg.caption_side,
            caption_side_size=cfg.caption_side_size,
            side_topbottom_hex=side_tb_hex,
            side_middle_hex=side_mid_hex,
            audio_viz_enabled=bool(cfg.audio_viz_enabled),
            audio_viz_style=cfg.audio_viz_style,
            audio_viz_quadrant=cfg.audio_viz_quadrant,
            audio_viz_mic=bool(cfg.audio_viz_mic),
            audio_viz_hex=viz_hex,
            outline_px=outline_px,
            shadow_px=shadow_px,
            margin_v=margin_v,
            margin_x=margin_x,
        )

    @property
    def ass_alignment(self) -> int:
        pos_map = {
            "bottom": 2,
            "lower_third": 2,
            "centre": 5,
            "upper_third": 8,
            "top": 8,
            "top_left": 7,
            "top_right": 9,
            "bottom_left": 1,
            "bottom_right": 3,
        }
        return pos_map.get(self.position, 2)

    @property
    def is_corner_position(self) -> bool:
        return self.position in ("top_left", "top_right", "bottom_left", "bottom_right")

    @property
    def primary_ass_color(self) -> str:
        # PrimaryColour = spoken-word colour (§9.1)
        return hex_to_ass_color(self.word_hex, 1.0)

    @property
    def secondary_ass_color(self) -> str:
        # SecondaryColour = base colour before being spoken (§9.1)
        return hex_to_ass_color(self.base_hex, 1.0)

    @property
    def back_ass_color(self) -> str:
        return hex_to_ass_color(self.box_hex, self.box_opacity)

    @property
    def border_style(self) -> int:
        return 1

    def measure_text(self, text: str, font_size: int) -> Tuple[float, float, float]:
        """Return (width_px, cap_height_px, baseline_from_an5_center_px) matching libass metrics."""
        if not text:
            return 0.0, font_size * 0.56, font_size * 0.25

        metrics = _load_ttf_metrics(str(self.font_path)) if self.font_path else None
        if metrics is None:
            w = len(text) * font_size * 0.56 + max(0, len(text) - 1) * self.letter_spacing_px
            return w, font_size * 0.56, font_size * 0.24

        scale = font_size / max(1, metrics.ass_em_height)
        total_adv = 0
        for ch in text:
            gid = metrics.cmap.get(ord(ch), 0)
            adv = metrics.advances[gid] if gid < len(metrics.advances) else metrics.default_advance
            total_adv += adv

        width_px = total_adv * scale * self.font_width_factor + max(0, len(text) - 1) * (
            self.letter_spacing_px * (font_size / max(1, self.font_size))
        )
        cap_px = max(font_size * 0.44, metrics.cap_height * scale)
        baseline_offset = -0.5 * font_size + metrics.win_ascent * scale
        return width_px, cap_px, baseline_offset

    def optical_text_cy_for_pill(self, pill_cy: float, font_size: int) -> Tuple[float, float]:
        """Compute (text_cy, cap_px) so ALL CAPS glyphs sit optically centered inside pill_cy."""
        _, cap_px, baseline_offset = self.measure_text("HYDRO", font_size)
        visual_shift = baseline_offset - cap_px * 0.5
        return pill_cy - visual_shift, cap_px

    def resolve_anchor_xy(self, box_w: float, box_h: float) -> Tuple[float, float]:
        """Compute center (cx, cy) for a caption block/pill across all 9 supported positions."""
        if self.position == "top":
            return self.width * 0.50, self.margin_v + box_h * 0.50
        if self.position == "upper_third":
            return self.width * 0.50, self.height * 0.22
        if self.position == "centre":
            return self.width * 0.50, self.height * 0.50
        if self.position == "lower_third":
            return self.width * 0.50, self.height * 0.78
        if self.position == "top_left":
            cx = max(self.margin_x + box_w * 0.50, min(self.width * 0.46 - box_w * 0.50, self.width * 0.24))
            return cx, self.margin_v + box_h * 0.50
        if self.position == "top_right":
            cx = min(self.width - self.margin_x - box_w * 0.50, max(self.width * 0.54 + box_w * 0.50, self.width * 0.76))
            return cx, self.margin_v + box_h * 0.50
        if self.position == "bottom_left":
            cx = max(self.margin_x + box_w * 0.50, min(self.width * 0.46 - box_w * 0.50, self.width * 0.24))
            return cx, self.height - self.margin_v - box_h * 0.50
        if self.position == "bottom_right":
            cx = min(self.width - self.margin_x - box_w * 0.50, max(self.width * 0.54 + box_w * 0.50, self.width * 0.76))
            return cx, self.height - self.margin_v - box_h * 0.50
        # default "bottom"
        return self.width * 0.50, self.height - self.margin_v - box_h * 0.50


_PHRASE_END_RE = re.compile(r"[,;:.!?—-]$")


def break_words_into_lines(words: Sequence[WordTiming], max_words: int = 4) -> List[List[WordTiming]]:
    """Group WordTiming items into lines of up to 4 words, preferring phrase boundaries."""
    if not words:
        return []
    lines: List[List[WordTiming]] = []
    buf: List[WordTiming] = []
    for idx, wt in enumerate(words):
        buf.append(wt)
        is_last = idx == len(words) - 1
        if len(buf) >= max_words or is_last:
            lines.append(buf)
            buf = []
        elif len(buf) >= 2 and _PHRASE_END_RE.search(wt.word):
            lines.append(buf)
            buf = []
    if buf:
        lines.append(buf)
    return lines


def balance_side_stack_blocks(words: Sequence[WordTiming], max_words_per_line: int = 4) -> List[List[List[WordTiming]]]:
    """Split words into balanced 3-line editorial blocks (<= 4 words/line, even line widths, no 1-word orphans)."""
    if not words:
        return []

    raw_lines = break_words_into_lines(words, max_words=max_words_per_line)
    blocks: List[List[List[WordTiming]]] = []

    idx = 0
    while idx < len(raw_lines):
        remaining_lines = raw_lines[idx:]
        if len(remaining_lines) == 4 and len(remaining_lines[3]) == 1:
            chunk = [w for line in remaining_lines for w in line]
            consumed = 4
        else:
            take = min(3, len(remaining_lines))
            chunk = [w for line in remaining_lines[:take] for w in line]
            consumed = take

        n = len(chunk)
        if n <= 3:
            blocks.append([chunk])
        elif n <= 6:
            if consumed == 2 and n <= 6 and not any(_PHRASE_END_RE.search(w.word) for w in chunk):
                mid = (n + 1) // 2
                blocks.append([chunk[:mid], chunk[mid:]])
            else:
                l1 = n // 3 + (1 if n % 3 >= 1 else 0)
                l2 = n // 3 + (1 if n % 3 == 2 else 0)
                blocks.append([chunk[:l1], chunk[l1 : l1 + l2], chunk[l1 + l2 :]])
        elif n <= 12:
            base = n // 3
            rem = n % 3
            l1 = min(max_words_per_line, base + (1 if rem >= 1 else 0))
            l2 = min(max_words_per_line, base + (1 if rem >= 2 else 0))
            l3 = n - l1 - l2
            if l3 > max_words_per_line:
                shift = l3 - max_words_per_line
                l2 += shift
                l3 -= shift
            blocks.append([chunk[:l1], chunk[l1 : l1 + l2], chunk[l1 + l2 :]])
        else:
            blocks.append(remaining_lines[:3])
            consumed = min(3, len(remaining_lines))

        idx += consumed

    return blocks


def _sanitize_ass_word(word: str) -> str:
    return word.replace("{", "(").replace("}", ")").replace("\\", "")


def build_karaoke_tag_line(line: Sequence[WordTiming]) -> Tuple[float, float, str]:
    """Return (line_start, line_end, ASS karaoke text) with {\\k<cs>} durations summing to line duration."""
    line_start = line[0].start
    line_end = max(line[-1].end, line_start + 0.05)
    total_cs = max(len(line), int(round((line_end - line_start) * 100.0)))

    raw_durs = [max(0.01, w.end - w.start) for w in line]
    sum_raw = sum(raw_durs)
    cs_list = [max(1, int(round((d / sum_raw) * total_cs))) for d in raw_durs]

    diff = total_cs - sum(cs_list)
    if diff != 0:
        longest_idx = max(range(len(cs_list)), key=lambda i: cs_list[i])
        cs_list[longest_idx] = max(1, cs_list[longest_idx] + diff)

    parts = [f"{{\\k{cs}}}{_sanitize_ass_word(w.word.upper())}" for w, cs in zip(line, cs_list)]
    return line_start, line_end, " ".join(parts)


def _ass_rounded_rect_path(x0: float, y0: float, x1: float, y1: float, radius: float) -> str:
    """Build cubic-bezier ASS \\p1 rounded rectangle path."""
    w = max(4.0, x1 - x0)
    h = max(4.0, y1 - y0)
    r = max(1.5, min(radius, w * 0.5, h * 0.5))
    k = r * 0.55228475

    def f(v: float) -> str:
        return str(int(round(v)))

    return (
        f"m {f(x0 + r)} {f(y0)} "
        f"l {f(x1 - r)} {f(y0)} "
        f"b {f(x1 - r + k)} {f(y0)} {f(x1)} {f(y0 + r - k)} {f(x1)} {f(y0 + r)} "
        f"l {f(x1)} {f(y1 - r)} "
        f"b {f(x1)} {f(y1 - r + k)} {f(x1 - r + k)} {f(y1)} {f(x1 - r)} {f(y1)} "
        f"l {f(x0 + r)} {f(y1)} "
        f"b {f(x0 + r - k)} {f(y1)} {f(x0)} {f(y1 - r + k)} {f(x0)} {f(y1 - r)} "
        f"l {f(x0)} {f(y0 + r)} "
        f"b {f(x0)} {f(y0 + r - k)} {f(x0 + r - k)} {f(y0)} {f(x0 + r)} {f(y0)}"
    )


def _ass_mic_paths(cx: float, cy: float, sr: float) -> Tuple[str, str]:
    """Return (capsule_path, cradle_stand_path) in ASS \\p1 coordinates for a crisp studio microphone icon."""
    # Capsule head (rounded tall pill)
    cw = 9.0 * sr
    ch = 15.0 * sr
    capsule = _ass_rounded_rect_path(cx - cw * 0.5, cy - ch * 0.65, cx + cw * 0.5, cy + ch * 0.35, cw * 0.48)

    # U-cradle + stem + base drawn as crisp connected strokes/shapes
    def p(x: float, y: float) -> str:
        return f"{int(round(x))} {int(round(y))}"

    uw = 15.0 * sr
    uy_top = cy - 1.5 * sr
    uy_bot = cy + 8.5 * sr
    uy_in = uy_bot - 2.3 * sr
    stem_y = cy + 13.5 * sr
    base_hw = 6.5 * sr

    # Left cradle arm -> bottom arc -> right cradle arm (hollow U) + stem + base
    cradle = (
        f"m {p(cx - uw * 0.5, uy_top)} "
        f"l {p(cx - uw * 0.5 + 2.2 * sr, uy_top)} "
        f"l {p(cx - uw * 0.5 + 2.2 * sr, uy_in)} "
        f"l {p(cx + uw * 0.5 - 2.2 * sr, uy_in)} "
        f"l {p(cx + uw * 0.5 - 2.2 * sr, uy_top)} "
        f"l {p(cx + uw * 0.5, uy_top)} "
        f"l {p(cx + uw * 0.5, uy_bot)} "
        f"l {p(cx + 1.2 * sr, uy_bot)} "
        f"l {p(cx + 1.2 * sr, stem_y)} "
        f"l {p(cx + base_hw, stem_y)} "
        f"l {p(cx + base_hw, stem_y + 2.2 * sr)} "
        f"l {p(cx - base_hw, stem_y + 2.2 * sr)} "
        f"l {p(cx - base_hw, stem_y)} "
        f"l {p(cx - 1.2 * sr, stem_y)} "
        f"l {p(cx - 1.2 * sr, uy_bot)} "
        f"l {p(cx - uw * 0.5, uy_bot)} "
        f"l {p(cx - uw * 0.5, uy_top)}"
    )
    return capsule, cradle


@dataclass
class SegmentCaptionInput:
    timeline_start: float
    timeline_end: float
    gap: float
    words: List[WordTiming]  # relative to speech start (0.0)


def _ass_header_and_styles(style: CaptionStyle) -> Tuple[List[str], float, int, int]:
    scale_ratio = style.height / 720.0
    pill_border = max(1.2, round(1.5 * scale_ratio, 2))
    glow_border = max(3, int(round(4.2 * scale_ratio)))
    blur_shadow = max(6, int(round(10.0 * scale_ratio)))
    blur_glow = max(6, int(round(9.0 * scale_ratio)))

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {style.width}",
        f"PlayResY: {style.height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        (
            f"Style: Default,{style.ass_font_family},{style.font_size},"
            f"{style.primary_ass_color},{style.secondary_ass_color},&H0004060A,&H94000000,"
            f"{style.ass_bold},0,0,0,100,100,{style.letter_spacing_px},0,{style.border_style},"
            f"{style.outline_px},{style.shadow_px},{style.ass_alignment},40,40,{style.margin_v},1"
        ),
        (
            f"Style: KaraokeGlow,{style.ass_font_family},{style.font_size},"
            f"{hex_to_ass_color(style.word_hex, 0.56)},&HFF000000,"
            f"{hex_to_ass_color(style.word_hex, 0.45)},&HFF000000,"
            f"{style.ass_bold},0,0,0,100,100,{style.letter_spacing_px},0,1,{glow_border},0,"
            f"{style.ass_alignment},40,40,{style.margin_v},1"
        ),
        (
            "Style: PillShadow,Arial,20,&H7A000000,&H7A000000,&HFF000000,&HFF000000,"
            "0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1"
        ),
        (
            f"Style: PillCard,Arial,20,{style.back_ass_color},{style.back_ass_color},"
            f"&H3CFFFFFF,&HFF000000,"
            f"0,0,0,0,100,100,0,0,1,{pill_border},0,7,0,0,0,1"
        ),
        (
            f"Style: SideText,{style.ass_font_family},{style.font_size},"
            f"{hex_to_ass_color(style.side_topbottom_hex, 1.0)},{hex_to_ass_color(style.side_topbottom_hex, 1.0)},"
            f"&H0004060A,&HA0000000,"
            f"{style.ass_bold},0,0,0,100,100,{style.letter_spacing_px},0,1,{style.outline_px + 1},{style.shadow_px + 1},5,20,20,20,1"
        ),
        (
            f"Style: SideGlow,{style.ass_font_family},{style.font_size},"
            f"{hex_to_ass_color(style.side_middle_hex, 0.48)},{hex_to_ass_color(style.side_middle_hex, 0.48)},"
            f"{hex_to_ass_color(style.side_middle_hex, 0.38)},&HFF000000,"
            f"{style.ass_bold},0,0,0,100,100,{style.letter_spacing_px},0,1,{glow_border},0,5,20,20,20,1"
        ),
        (
            f"Style: SideAccent,Arial,20,{hex_to_ass_color(style.side_middle_hex, 0.94)},"
            f"{hex_to_ass_color(style.side_middle_hex, 0.94)},&HFF000000,&HFF000000,"
            "0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1"
        ),
        (
            f"Style: VizPill,Arial,20,{hex_to_ass_color('#0A0D14', 0.80)},{hex_to_ass_color('#0A0D14', 0.80)},"
            f"&H44FFFFFF,&HFF000000,"
            f"0,0,0,0,100,100,0,0,1,{pill_border},0,7,0,0,0,1"
        ),
        (
            f"Style: VizGraphic,Arial,20,{hex_to_ass_color(style.audio_viz_hex, 0.96)},"
            f"{hex_to_ass_color(style.audio_viz_hex, 0.96)},&H4404060A,&H70000000,"
            "0,0,0,0,100,100,0,0,1,0,1,7,0,0,0,1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    return header, scale_ratio, blur_shadow, blur_glow


def _pop_tag(style: CaptionStyle) -> str:
    if not style.dynamic_pop:
        return ""
    return "\\fscx88\\fscy88\\t(0,85,\\fscx107\\fscy107)\\t(85,180,\\fscx100\\fscy100)"


def _compute_line_fit(
    plain_line: str,
    style: CaptionStyle,
    pad_x: int,
    pad_y: int,
) -> Tuple[int, float, float, float]:
    """Return (eff_fs, fit_scale, eff_w_px, eff_cap_px) clamped inside frame/quadrant width."""
    max_pill_w = style.width * (0.43 if style.is_corner_position else 0.90)
    line_w_px, _, _ = style.measure_text(plain_line, style.font_size)
    fit_scale = 1.0
    if line_w_px + 2 * pad_x > max_pill_w and line_w_px > 0:
        fit_scale = max(0.55, (max_pill_w - 2 * pad_x) / line_w_px)
    eff_fs = max(18, int(round(style.font_size * fit_scale)))
    eff_w_px, eff_cap_px, _ = style.measure_text(plain_line, eff_fs)
    return eff_fs, fit_scale, eff_w_px, eff_cap_px


def _word_x_spans_in_line(
    words_upper: Sequence[str],
    style: CaptionStyle,
    eff_fs: int,
    line_cx: float,
    total_w_px: float,
) -> List[Tuple[float, float]]:
    """Compute exact (x0, x1) horizontal span of each word inside a centered line."""
    x_cur = line_cx - total_w_px * 0.50
    space_w = style.measure_text(" ", eff_fs)[0]
    spans: List[Tuple[float, float]] = []
    for idx, w in enumerate(words_upper):
        ww = style.measure_text(w, eff_fs)[0]
        spans.append((x_cur, x_cur + ww))
        x_cur += ww + (space_w if idx < len(words_upper) - 1 else 0.0)
    return spans


def _append_bottom_karaoke_line_events(
    events: List[str],
    line: Sequence[WordTiming],
    style: CaptionStyle,
    scale_ratio: float,
    blur_shadow: int,
    blur_glow: int,
    start_override: Optional[float] = None,
    end_override: Optional[float] = None,
) -> None:
    pad_x = max(20, int(round(style.font_size * 0.42)))
    pad_y = max(11, int(round(style.font_size * 0.22)))
    corner_r = max(10, int(round(style.font_size * 0.28)))
    shadow_dy = max(3, int(round(4.0 * scale_ratio)))

    l_start, l_end, k_text = build_karaoke_tag_line(line)
    if start_override is not None:
        l_start = start_override
    if end_override is not None:
        l_end = end_override

    plain_line = " ".join(_sanitize_ass_word(w.word.upper()) for w in line)
    eff_fs, fit_scale, eff_w_px, eff_cap_px = _compute_line_fit(plain_line, style, pad_x, pad_y)
    eff_pad_x = int(round(pad_x * fit_scale))
    eff_pad_y = int(round(pad_y * fit_scale))

    pill_w = eff_w_px + 2.0 * eff_pad_x
    pill_h = eff_cap_px + 2.0 * eff_pad_y
    cx, pill_cy = style.resolve_anchor_xy(pill_w, pill_h)
    cx_int = int(round(cx))
    text_cy, _ = style.optical_text_cy_for_pill(pill_cy, eff_fs)
    text_cy_int = int(round(text_cy))
    s_str = format_ass_time(l_start)
    e_str = format_ass_time(l_end)

    if style.box_color_key != "none":
        x0 = cx - pill_w * 0.50
        x1 = cx + pill_w * 0.50
        y0 = pill_cy - pill_h * 0.50
        y1 = pill_cy + pill_h * 0.50
        r = min(pill_h * 0.48, corner_r * fit_scale)

        shadow_path = _ass_rounded_rect_path(x0, y0 + shadow_dy, x1, y1 + shadow_dy, r)
        card_path = _ass_rounded_rect_path(x0, y0, x1, y1, r)

        events.append(
            f"Dialogue: 0,{s_str},{e_str},PillShadow,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\blur{blur_shadow}\\fad(60,40)\\p1}}{shadow_path}{{\\p0}}"
        )
        events.append(
            f"Dialogue: 1,{s_str},{e_str},PillCard,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\fad(60,40)\\p1}}{card_path}{{\\p0}}"
        )

    fs_override = f"\\fs{eff_fs}" if eff_fs != style.font_size else ""
    pop = _pop_tag(style)
    events.append(
        f"Dialogue: 2,{s_str},{e_str},KaraokeGlow,,0,0,0,,"
        f"{{\\an5\\q2\\pos({cx_int},{text_cy_int}){fs_override}{pop}\\blur{blur_glow}\\fad(60,40)}}{k_text}"
    )
    events.append(
        f"Dialogue: 3,{s_str},{e_str},Default,,0,0,0,,"
        f"{{\\an5\\q2\\pos({cx_int},{text_cy_int}){fs_override}{pop}\\fad(60,40)}}{k_text}"
    )


def _append_word_spotlight_line_events(
    events: List[str],
    line: Sequence[WordTiming],
    style: CaptionStyle,
    scale_ratio: float,
    blur_shadow: int,
    blur_glow: int,
    active_word_idx_override: Optional[int] = None,
    start_override: Optional[float] = None,
    end_override: Optional[float] = None,
) -> None:
    """Word Spotlight Pop: glowing active-word pill + high-contrast text on active spoken word."""
    pad_x = max(18, int(round(style.font_size * 0.36)))
    pad_y = max(10, int(round(style.font_size * 0.20)))
    words_upper = [_sanitize_ass_word(w.word.upper()) for w in line]
    plain_line = " ".join(words_upper)
    eff_fs, fit_scale, eff_w_px, eff_cap_px = _compute_line_fit(plain_line, style, pad_x, pad_y)

    box_w = eff_w_px + 2.0 * pad_x * fit_scale
    box_h = eff_cap_px + 2.0 * pad_y * fit_scale
    cx, box_cy = style.resolve_anchor_xy(box_w, box_h)
    cx_int = int(round(cx))
    text_cy, _ = style.optical_text_cy_for_pill(box_cy, eff_fs)
    text_cy_int = int(round(text_cy))
    spans = _word_x_spans_in_line(words_upper, style, eff_fs, cx, eff_w_px)

    spot_fill = hex_to_ass_bgr(style.word_hex)
    # Dark text inside bright active spotlight pill (white/yellow/cyan/orange); white text on purple pill
    active_text_col = "&HFFFFFF&" if style.word_color_key == "purple" else "&H0A0D14&"
    base_col = hex_to_ass_bgr(style.base_hex)
    line_start = start_override if start_override is not None else line[0].start
    line_end = end_override if end_override is not None else max(line[-1].end, line_start + 0.05)

    steps = (
        [active_word_idx_override]
        if active_word_idx_override is not None
        else list(range(len(line)))
    )

    for w_idx in steps:
        if active_word_idx_override is not None:
            ev_s, ev_e = line_start, line_end
        else:
            ev_s = line[w_idx].start if w_idx > 0 else line_start
            ev_e = line[w_idx + 1].start if w_idx + 1 < len(line) else line_end
            ev_e = max(ev_s + 0.03, ev_e)
        s_str, e_str = format_ass_time(ev_s), format_ass_time(ev_e)

        wx0, wx1 = spans[w_idx]
        wp_x = max(10, int(round(eff_fs * 0.22)))
        wp_y = max(8, int(round(eff_fs * 0.16)))
        px0, px1 = wx0 - wp_x, wx1 + wp_x
        py0, py1 = box_cy - eff_cap_px * 0.50 - wp_y, box_cy + eff_cap_px * 0.50 + wp_y
        r = min((py1 - py0) * 0.45, max(8, int(round(eff_fs * 0.24))))

        pill_path = _ass_rounded_rect_path(px0, py0, px1, py1, r)
        # Glowing halo + active pill behind active word
        events.append(
            f"Dialogue: 1,{s_str},{e_str},PillShadow,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\1c{spot_fill}\\1a&H78&\\blur{blur_glow}\\p1}}{pill_path}{{\\p0}}"
        )
        events.append(
            f"Dialogue: 2,{s_str},{e_str},PillCard,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\1c{spot_fill}\\1a&H0A&\\3c&HFFFFFF&\\3a&HA8&\\p1}}{pill_path}{{\\p0}}"
        )

        # Build styled inline words (active word has dark contrasting ink without heavy outline)
        styled_words: List[str] = []
        for idx, wu in enumerate(words_upper):
            if idx == w_idx:
                styled_words.append(f"{{\\1c{active_text_col}\\bord0}}{wu}{{\\1c{base_col}\\bord{style.outline_px}}}")
            else:
                styled_words.append(f"{{\\1c{base_col}}}{wu}")
        txt = " ".join(styled_words)
        pop = "\\fscx92\\fscy92\\t(0,75,\\fscx104\\fscy104)\\t(75,150,\\fscx100\\fscy100)"
        events.append(
            f"Dialogue: 3,{s_str},{e_str},Default,,0,0,0,,"
            f"{{\\an5\\q2\\pos({cx_int},{text_cy_int})\\fs{eff_fs}{pop}}}{txt}"
        )


def _append_kinetic_underline_line_events(
    events: List[str],
    line: Sequence[WordTiming],
    style: CaptionStyle,
    scale_ratio: float,
    blur_shadow: int,
    blur_glow: int,
    active_word_idx_override: Optional[int] = None,
    start_override: Optional[float] = None,
    end_override: Optional[float] = None,
) -> None:
    """Kinetic Neon Underline: transparent bold text + glowing accent bar tracking active word."""
    pad_x = max(16, int(round(style.font_size * 0.25)))
    pad_y = max(10, int(round(style.font_size * 0.20)))
    words_upper = [_sanitize_ass_word(w.word.upper()) for w in line]
    plain_line = " ".join(words_upper)
    eff_fs, _, eff_w_px, eff_cap_px = _compute_line_fit(plain_line, style, pad_x, pad_y)

    box_h = eff_cap_px + 2.0 * pad_y
    cx, box_cy = style.resolve_anchor_xy(eff_w_px + 2 * pad_x, box_h)
    cx_int = int(round(cx))
    text_cy, _ = style.optical_text_cy_for_pill(box_cy, eff_fs)
    text_cy_int = int(round(text_cy))
    spans = _word_x_spans_in_line(words_upper, style, eff_fs, cx, eff_w_px)

    l_start, l_end, k_text = build_karaoke_tag_line(line)
    if start_override is not None:
        l_start = start_override
    if end_override is not None:
        l_end = end_override
    s_all, e_all = format_ass_time(l_start), format_ass_time(l_end)

    # Layer 2/3: clean floating bold karaoke text (no dark box)
    pop = _pop_tag(style)
    events.append(
        f"Dialogue: 2,{s_all},{e_all},KaraokeGlow,,0,0,0,,"
        f"{{\\an5\\q2\\pos({cx_int},{text_cy_int})\\fs{eff_fs}{pop}\\blur{blur_glow}\\fad(60,40)}}{k_text}"
    )
    events.append(
        f"Dialogue: 3,{s_all},{e_all},Default,,0,0,0,,"
        f"{{\\an5\\q2\\pos({cx_int},{text_cy_int})\\fs{eff_fs}{pop}\\fad(60,40)}}{k_text}"
    )

    # Tracking glowing underline under spoken word(s)
    bar_col = hex_to_ass_bgr(style.word_hex)
    bar_y0 = box_cy + eff_cap_px * 0.50 + max(6, int(round(8 * scale_ratio)))
    bar_h = max(3, int(round(4.5 * scale_ratio)))

    if active_word_idx_override is not None:
        ux0, ux1 = spans[0][0], spans[active_word_idx_override][1]
        bar = _ass_rounded_rect_path(ux0, bar_y0, ux1, bar_y0 + bar_h, bar_h * 0.5)
        events.append(
            f"Dialogue: 1,{s_all},{e_all},PillShadow,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\1c{bar_col}\\1a&H60&\\blur{blur_glow}\\p1}}{bar}{{\\p0}}"
        )
        events.append(
            f"Dialogue: 2,{s_all},{e_all},SideAccent,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\1c{bar_col}\\1a&H08&\\p1}}{bar}{{\\p0}}"
        )
    else:
        for w_idx, wt in enumerate(line):
            ev_s = wt.start if w_idx > 0 else l_start
            ev_e = line[w_idx + 1].start if w_idx + 1 < len(line) else l_end
            ev_e = max(ev_s + 0.03, ev_e)
            ux0, ux1 = spans[w_idx]
            bar = _ass_rounded_rect_path(ux0, bar_y0, ux1, bar_y0 + bar_h, bar_h * 0.5)
            es, ee = format_ass_time(ev_s), format_ass_time(ev_e)
            events.append(
                f"Dialogue: 1,{es},{ee},PillShadow,,0,0,0,,"
                f"{{\\an7\\pos(0,0)\\1c{bar_col}\\1a&H60&\\blur{blur_glow}\\p1}}{bar}{{\\p0}}"
            )
            events.append(
                f"Dialogue: 2,{es},{ee},SideAccent,,0,0,0,,"
                f"{{\\an7\\pos(0,0)\\1c{bar_col}\\1a&H08&\\p1}}{bar}{{\\p0}}"
            )


def _append_split_badge_line_events(
    events: List[str],
    line: Sequence[WordTiming],
    style: CaptionStyle,
    scale_ratio: float,
    blur_shadow: int,
    blur_glow: int,
    start_override: Optional[float] = None,
    end_override: Optional[float] = None,
) -> None:
    """Split Headline Badge: dark architectural card with luminous left vertical accent bar + kinetic slide."""
    pad_x = max(24, int(round(style.font_size * 0.48)))
    pad_y = max(12, int(round(style.font_size * 0.24)))
    shadow_dy = max(4, int(round(5.0 * scale_ratio)))

    l_start, l_end, k_text = build_karaoke_tag_line(line)
    if start_override is not None:
        l_start = start_override
    if end_override is not None:
        l_end = end_override
    plain_line = " ".join(_sanitize_ass_word(w.word.upper()) for w in line)
    eff_fs, fit_scale, eff_w_px, eff_cap_px = _compute_line_fit(plain_line, style, pad_x, pad_y)
    eff_pad_x = int(round(pad_x * fit_scale))
    eff_pad_y = int(round(pad_y * fit_scale))

    accent_w = max(5, int(round(6.5 * scale_ratio)))
    pill_w = eff_w_px + 2.0 * eff_pad_x + accent_w * 0.6
    pill_h = eff_cap_px + 2.0 * eff_pad_y
    cx, pill_cy = style.resolve_anchor_xy(pill_w, pill_h)
    text_cx = int(round(cx + accent_w * 0.35))
    text_cy, _ = style.optical_text_cy_for_pill(pill_cy, eff_fs)
    text_cy_int = int(round(text_cy))
    slide_dy = max(6, int(round(10 * scale_ratio)))
    s_str, e_str = format_ass_time(l_start), format_ass_time(l_end)

    x0 = cx - pill_w * 0.50
    x1 = cx + pill_w * 0.50
    y0 = pill_cy - pill_h * 0.50
    y1 = pill_cy + pill_h * 0.50
    r = max(6, int(round(10 * scale_ratio)))

    shadow_path = _ass_rounded_rect_path(x0, y0 + shadow_dy, x1, y1 + shadow_dy, r)
    card_path = _ass_rounded_rect_path(x0, y0, x1, y1, r)
    bar_pad = max(5, int(round(6 * scale_ratio)))
    bar_path = _ass_rounded_rect_path(
        x0 + bar_pad,
        y0 + bar_pad,
        x0 + bar_pad + accent_w,
        y1 - bar_pad,
        accent_w * 0.5,
    )
    accent_col = hex_to_ass_bgr(style.word_hex)
    card_col = hex_to_ass_bgr("#0A0D14" if style.box_color_key == "none" else style.box_hex)

    events.append(
        f"Dialogue: 0,{s_str},{e_str},PillShadow,,0,0,0,,"
        f"{{\\an7\\pos(0,0)\\blur{blur_shadow}\\fad(70,40)\\p1}}{shadow_path}{{\\p0}}"
    )
    events.append(
        f"Dialogue: 1,{s_str},{e_str},PillCard,,0,0,0,,"
        f"{{\\an7\\pos(0,0)\\1c{card_col}\\1a&H22&\\fad(70,40)\\p1}}{card_path}{{\\p0}}"
    )
    events.append(
        f"Dialogue: 2,{s_str},{e_str},SideAccent,,0,0,0,,"
        f"{{\\an7\\pos(0,0)\\1c{accent_col}\\1a&H05&\\fad(70,40)\\p1}}{bar_path}{{\\p0}}"
    )
    pop = _pop_tag(style)
    move_tag = f"\\move({text_cx},{text_cy_int + slide_dy},{text_cx},{text_cy_int},0,110)"
    events.append(
        f"Dialogue: 2,{s_str},{e_str},KaraokeGlow,,0,0,0,,"
        f"{{\\an5\\q2{move_tag}\\fs{eff_fs}{pop}\\blur{blur_glow}\\fad(70,40)}}{k_text}"
    )
    events.append(
        f"Dialogue: 3,{s_str},{e_str},Default,,0,0,0,,"
        f"{{\\an5\\q2{move_tag}\\fs{eff_fs}{pop}\\fad(70,40)}}{k_text}"
    )


def _append_typewriter_reveal_line_events(
    events: List[str],
    line: Sequence[WordTiming],
    style: CaptionStyle,
    scale_ratio: float,
    blur_shadow: int,
    blur_glow: int,
    spoken_count_override: Optional[int] = None,
    start_override: Optional[float] = None,
    end_override: Optional[float] = None,
) -> None:
    """Typewriter Progressive Reveal: words snap onto screen one by one, highlighting the newest word."""
    pad_x = max(16, int(round(style.font_size * 0.25)))
    pad_y = max(10, int(round(style.font_size * 0.20)))
    words_upper = [_sanitize_ass_word(w.word.upper()) for w in line]
    plain_line = " ".join(words_upper)
    eff_fs, _, eff_w_px, eff_cap_px = _compute_line_fit(plain_line, style, pad_x, pad_y)
    cx, box_cy = style.resolve_anchor_xy(eff_w_px + 2 * pad_x, eff_cap_px + 2 * pad_y)
    cx_int = int(round(cx))
    text_cy, _ = style.optical_text_cy_for_pill(box_cy, eff_fs)
    text_cy_int = int(round(text_cy))

    word_col = hex_to_ass_bgr(style.word_hex)
    base_col = hex_to_ass_bgr(style.base_hex)
    l_start = start_override if start_override is not None else line[0].start
    l_end = end_override if end_override is not None else max(line[-1].end, l_start + 0.05)

    steps = (
        [spoken_count_override - 1]
        if spoken_count_override is not None
        else list(range(len(line)))
    )

    for w_idx in steps:
        if spoken_count_override is not None:
            ev_s, ev_e = l_start, l_end
        else:
            ev_s = line[w_idx].start if w_idx > 0 else l_start
            ev_e = line[w_idx + 1].start if w_idx + 1 < len(line) else l_end
            ev_e = max(ev_s + 0.03, ev_e)
        s_str, e_str = format_ass_time(ev_s), format_ass_time(ev_e)

        parts: List[str] = []
        for idx in range(w_idx + 1):
            col = word_col if idx == w_idx else base_col
            parts.append(f"{{\\1c{col}}}{words_upper[idx]}")
        txt = " ".join(parts)
        fad = "\\fad(55,0)" if w_idx == 0 else ""
        events.append(
            f"Dialogue: 2,{s_str},{e_str},KaraokeGlow,,0,0,0,,"
            f"{{\\an5\\q2\\pos({cx_int},{text_cy_int})\\fs{eff_fs}\\blur{blur_glow}{fad}}}{txt}"
        )
        events.append(
            f"Dialogue: 3,{s_str},{e_str},Default,,0,0,0,,"
            f"{{\\an5\\q2\\pos({cx_int},{text_cy_int})\\fs{eff_fs}{fad}}}{txt}"
        )


def _append_audio_viz_ass_events(
    events: List[str],
    style: CaptionStyle,
    viz_frames: Sequence[Sequence[float]],
    total_end: float,
    viz_fps: int = 12,
) -> None:
    """Render dynamic audio equalizer bar graph + crisp mic icon inside the selected quadrant."""
    if not style.audio_viz_enabled or total_end <= 0.0 or not viz_frames:
        return

    sr = style.height / 720.0
    num_bars = len(viz_frames[0])
    bar_w = max(4.0, 6.0 * sr)
    bar_gap = max(2.5, 4.0 * sr)
    max_bar_h = max(18.0, 32.0 * sr)
    bars_total_w = num_bars * bar_w + (num_bars - 1) * bar_gap

    mic_block_w = (26.0 * sr) if style.audio_viz_mic else 0.0
    pad_x = 14.0 * sr
    pad_y = 10.0 * sr
    badge_w = pad_x * 2.0 + mic_block_w + bars_total_w
    badge_h = max_bar_h + pad_y * 2.0

    margin_x = max(20.0, style.width * 0.032)
    margin_y = max(20.0, style.height * 0.042)

    q = style.audio_viz_quadrant
    bx0 = margin_x if q in ("top_left", "bottom_left") else (style.width - margin_x - badge_w)
    by0 = margin_y if q in ("top_left", "top_right") else (style.height - margin_y - badge_h)
    bx1 = bx0 + badge_w
    by1 = by0 + badge_h

    t0_s = format_ass_time(0.0)
    t1_s = format_ass_time(total_end)

    # Frosted badge pill behind equalizer when bars_pill or mirror_bars
    if style.audio_viz_style in ("bars_pill", "mirror_bars"):
        pill_path = _ass_rounded_rect_path(bx0, by0, bx1, by1, 13.0 * sr)
        events.append(
            f"Dialogue: 4,{t0_s},{t1_s},VizPill,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\p1}}{pill_path}{{\\p0}}"
        )

    # Crisp vector mic icon
    if style.audio_viz_mic:
        mic_cx = bx0 + pad_x + 9.0 * sr
        mic_cy = (by0 + by1) * 0.50 - 1.0 * sr
        cap_p, cradle_p = _ass_mic_paths(mic_cx, mic_cy, sr * 0.92)
        events.append(
            f"Dialogue: 5,{t0_s},{t1_s},VizGraphic,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\p1}}{cap_p}{{\\p0}}"
        )
        events.append(
            f"Dialogue: 5,{t0_s},{t1_s},VizGraphic,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\p1}}{cradle_p}{{\\p0}}"
        )

    bars_x0 = bx0 + pad_x + mic_block_w
    bars_bottom_y = by1 - pad_y
    bars_mid_y = (by0 + by1) * 0.50
    step_sec = 1.0 / float(viz_fps)
    accent_bgr = hex_to_ass_bgr(style.audio_viz_hex)

    for f_idx, levels in enumerate(viz_frames):
        st = f_idx * step_sec
        if st >= total_end:
            break
        en = min(total_end, (f_idx + 1) * step_sec)
        if en <= st + 0.005:
            continue

        bar_paths: List[str] = []
        for b_idx, lv in enumerate(levels):
            x0 = bars_x0 + b_idx * (bar_w + bar_gap)
            x1 = x0 + bar_w
            bh = max(4.0 * sr, lv * max_bar_h)
            if style.audio_viz_style == "mirror_bars":
                y0 = bars_mid_y - bh * 0.50
                y1 = bars_mid_y + bh * 0.50
            else:
                y0 = bars_bottom_y - bh
                y1 = bars_bottom_y
            bar_paths.append(_ass_rounded_rect_path(x0, y0, x1, y1, bar_w * 0.45))

        combined = " ".join(bar_paths)
        events.append(
            f"Dialogue: 5,{format_ass_time(st)},{format_ass_time(en)},VizGraphic,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\1c{accent_bgr}\\p1}}{combined}{{\\p0}}"
        )


def _build_bottom_style_ass_lines(
    lines: Sequence[Sequence[WordTiming]],
    style: CaptionStyle,
    viz_frames: Optional[Sequence[Sequence[float]]] = None,
    total_end_override: Optional[float] = None,
    start_override: Optional[float] = None,
    end_override: Optional[float] = None,
    preview_active_idx: Optional[int] = None,
) -> str:
    header, scale_ratio, blur_shadow, blur_glow = _ass_header_and_styles(style)
    events: List[str] = []
    for line in lines:
        if style.caption_style == "word_spotlight":
            _append_word_spotlight_line_events(
                events,
                line,
                style,
                scale_ratio,
                blur_shadow,
                blur_glow,
                active_word_idx_override=preview_active_idx,
                start_override=start_override,
                end_override=end_override,
            )
        elif style.caption_style == "kinetic_underline":
            _append_kinetic_underline_line_events(
                events,
                line,
                style,
                scale_ratio,
                blur_shadow,
                blur_glow,
                active_word_idx_override=preview_active_idx,
                start_override=start_override,
                end_override=end_override,
            )
        elif style.caption_style == "split_badge":
            _append_split_badge_line_events(
                events,
                line,
                style,
                scale_ratio,
                blur_shadow,
                blur_glow,
                start_override=start_override,
                end_override=end_override,
            )
        elif style.caption_style == "typewriter_reveal":
            _append_typewriter_reveal_line_events(
                events,
                line,
                style,
                scale_ratio,
                blur_shadow,
                blur_glow,
                spoken_count_override=len(line) if preview_active_idx is not None else None,
                start_override=start_override,
                end_override=end_override,
            )
        else:
            _append_bottom_karaoke_line_events(
                events,
                line,
                style,
                scale_ratio,
                blur_shadow,
                blur_glow,
                start_override=start_override,
                end_override=end_override,
            )

    if viz_frames and total_end_override:
        _append_audio_viz_ass_events(events, style, viz_frames, total_end_override)
    return "\n".join(header + events) + "\n"


def build_ass_content(
    segments: Sequence[SegmentCaptionInput],
    style: CaptionStyle,
    audio_viz_frames: Optional[Sequence[Sequence[float]]] = None,
) -> str:
    """Build complete studio-grade ASS subtitle content for all 6 caption styles + optional music visualizer."""
    header, scale_ratio, blur_shadow, blur_glow = _ass_header_and_styles(style)
    events: List[str] = []
    total_end = max((seg.timeline_end for seg in segments), default=0.0)

    if style.caption_style == "side_stack":
        # NO dark/black side scrim fading — only crisp outlined captions directly over the frame!
        col_w = int(round(style.width * 0.35))
        col_x0 = 0 if style.caption_side == "left" else style.width - col_w
        col_cx = col_x0 + col_w // 2

        _, mults = SIDE_SIZE_PATTERNS[style.caption_side_size]
        raw_line_sizes = [max(18, int(round(style.font_size * m))) for m in mults]
        line_colors = [
            hex_to_ass_color(style.side_topbottom_hex, 1.0),
            hex_to_ass_color(style.side_middle_hex, 1.0),
            hex_to_ass_color(style.side_topbottom_hex, 1.0),
        ]
        safe_col_w = col_w * 0.82

        if style.position in ("top", "upper_third", "top_left", "top_right"):
            center_y = style.height * 0.28
        elif style.position in ("bottom", "lower_third", "bottom_left", "bottom_right"):
            center_y = style.height * 0.72
        else:
            center_y = style.height * 0.50

        for seg in segments:
            if not seg.words:
                continue
            speech_base = seg.timeline_start + seg.gap
            abs_words = [
                WordTiming(
                    word=w.word,
                    start=min(seg.timeline_end, speech_base + w.start),
                    end=min(seg.timeline_end, speech_base + w.end),
                )
                for w in seg.words
            ]
            blocks = balance_side_stack_blocks(abs_words, max_words_per_line=4)

            for b_idx, block in enumerate(blocks):
                last_word = block[-1][-1]
                next_block_start = (
                    blocks[b_idx + 1][0][0].start if b_idx + 1 < len(blocks) else seg.timeline_end
                )
                clear_time = min(
                    seg.timeline_end,
                    max(last_word.end, last_word.start + 0.30, next_block_start),
                )
                if b_idx + 1 < len(blocks):
                    clear_time = min(clear_time, blocks[b_idx + 1][0][0].start)
                clear_time = max(clear_time, last_word.start + 0.05)

                block_fit_scale = 1.0
                for line_idx, line in enumerate(block):
                    full_line_text = " ".join(_sanitize_ass_word(x.word.upper()) for x in line)
                    w_px, _, _ = style.measure_text(full_line_text, raw_line_sizes[line_idx])
                    if w_px > safe_col_w and w_px > 0:
                        block_fit_scale = min(block_fit_scale, safe_col_w / w_px)
                block_fit_scale = max(0.50, block_fit_scale)

                scaled_sizes = [max(16, int(round(raw_line_sizes[i] * block_fit_scale))) for i in range(3)]
                cap_heights = [style.measure_text("HYDRO", scaled_sizes[i])[1] for i in range(3)]
                line_gap = max(14, int(round(style.font_size * 0.42 * block_fit_scale)))

                n_lines = len(block)
                used_caps = cap_heights[:n_lines]
                total_block_h = sum(used_caps) + line_gap * max(0, n_lines - 1)
                cur_top = center_y - total_block_h * 0.50

                line_cys: List[float] = []
                for li in range(n_lines):
                    line_cys.append(cur_top + used_caps[li] * 0.50)
                    cur_top += used_caps[li] + line_gap

                # Editorial accent bars framing the caption stack cleanly without background shading
                rule_w = max(48, int(round(col_w * 0.44)))
                rule_h = max(2, int(round(3.0 * scale_ratio)))
                rule_x0 = col_cx - rule_w // 2
                rule_x1 = rule_x0 + rule_w
                accent_offset = max(18, int(round(22.0 * scale_ratio)))
                top_rule_y = center_y - total_block_h * 0.50 - accent_offset - rule_h
                bot_rule_y = center_y + total_block_h * 0.50 + accent_offset

                blk_start_s = format_ass_time(block[0][0].start)
                blk_end_s = format_ass_time(clear_time)
                top_rule = _ass_rounded_rect_path(rule_x0, top_rule_y, rule_x1, top_rule_y + rule_h, rule_h * 0.5)
                bot_rule = _ass_rounded_rect_path(rule_x0, bot_rule_y, rule_x1, bot_rule_y + rule_h, rule_h * 0.5)
                events.append(
                    f"Dialogue: 1,{blk_start_s},{blk_end_s},SideAccent,,0,0,0,,"
                    f"{{\\an7\\pos(0,0)\\fad(120,60)\\p1}}{top_rule}{{\\p0}}"
                )
                events.append(
                    f"Dialogue: 1,{blk_start_s},{blk_end_s},SideAccent,,0,0,0,,"
                    f"{{\\an7\\pos(0,0)\\fad(120,60)\\p1}}{bot_rule}{{\\p0}}"
                )

                for line_idx, line in enumerate(block):
                    fs = scaled_sizes[line_idx]
                    text_cy, _ = style.optical_text_cy_for_pill(line_cys[line_idx], fs)
                    ly_int = int(round(text_cy))
                    lc = line_colors[line_idx]
                    for w_idx, w in enumerate(line):
                        ev_start = w.start
                        ev_end = line[w_idx + 1].start if w_idx + 1 < len(line) else clear_time
                        ev_end = max(ev_start + 0.02, min(ev_end, clear_time))
                        partial_text = " ".join(_sanitize_ass_word(x.word.upper()) for x in line[: w_idx + 1])
                        fad_tag = "\\fad(70,0)" if w_idx == 0 else ""

                        if line_idx == 1:
                            events.append(
                                f"Dialogue: 1,{format_ass_time(ev_start)},{format_ass_time(ev_end)},SideGlow,,0,0,0,,"
                                f"{{\\an5\\q2\\pos({col_cx},{ly_int})\\fs{fs}\\blur{blur_glow}{fad_tag}}}{partial_text}"
                            )
                        events.append(
                            f"Dialogue: 2,{format_ass_time(ev_start)},{format_ass_time(ev_end)},SideText,,0,0,0,,"
                            f"{{\\an5\\q2\\pos({col_cx},{ly_int})\\fs{fs}\\1c{lc}{fad_tag}}}{partial_text}"
                        )
    else:
        for seg in segments:
            if not seg.words:
                continue
            speech_base = seg.timeline_start + seg.gap
            abs_words = [
                WordTiming(
                    word=w.word,
                    start=min(seg.timeline_end, speech_base + w.start),
                    end=min(seg.timeline_end, speech_base + w.end),
                )
                for w in seg.words
            ]
            for line in break_words_into_lines(abs_words, max_words=4):
                if style.caption_style == "word_spotlight":
                    _append_word_spotlight_line_events(events, line, style, scale_ratio, blur_shadow, blur_glow)
                elif style.caption_style == "kinetic_underline":
                    _append_kinetic_underline_line_events(events, line, style, scale_ratio, blur_shadow, blur_glow)
                elif style.caption_style == "split_badge":
                    _append_split_badge_line_events(events, line, style, scale_ratio, blur_shadow, blur_glow)
                elif style.caption_style == "typewriter_reveal":
                    _append_typewriter_reveal_line_events(events, line, style, scale_ratio, blur_shadow, blur_glow)
                else:
                    _append_bottom_karaoke_line_events(events, line, style, scale_ratio, blur_shadow, blur_glow)

    if style.audio_viz_enabled and total_end > 0.0:
        frames = audio_viz_frames or extract_audio_viz_frames(None, total_end, viz_fps=12, num_bars=10)
        _append_audio_viz_ass_events(events, style, frames, total_end, viz_fps=12)

    return "\n".join(header + events) + "\n"


def build_srt_content(segments: Sequence[SegmentCaptionInput]) -> str:
    """Build plain SRT sidecar file using the same 4-word line breaks."""
    blocks: List[str] = []
    idx = 1
    for seg in segments:
        if not seg.words:
            continue
        speech_base = seg.timeline_start + seg.gap
        abs_words = [
            WordTiming(
                word=w.word,
                start=min(seg.timeline_end, speech_base + w.start),
                end=min(seg.timeline_end, speech_base + w.end),
            )
            for w in seg.words
        ]
        for line in break_words_into_lines(abs_words, max_words=4):
            l_start = line[0].start
            l_end = max(line[-1].end, l_start + 0.05)
            text = " ".join(w.word.upper() for w in line)
            blocks.append(f"{idx}\n{format_srt_time(l_start)} --> {format_srt_time(l_end)}\n{text}\n")
            idx += 1
    return "\n".join(blocks)


def write_caption_files(
    segments: Sequence[SegmentCaptionInput],
    style: CaptionStyle,
    ass_path: Path,
    srt_path: Path,
    audio_viz_frames: Optional[Sequence[Sequence[float]]] = None,
) -> None:
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(
        build_ass_content(segments, style, audio_viz_frames=audio_viz_frames),
        encoding="utf-8",
    )
    srt_path.write_text(build_srt_content(segments), encoding="utf-8")


def preview_caption(
    first_image_path: Path,
    cfg: PipelineConfig,
    out_png: Path,
    fonts_dir: Optional[Path] = None,
    sample_text: Optional[str] = None,
) -> Path:
    """Render preview_caption.png using the exact shared CaptionStyle, effects, filters, and audio viz (§9.3)."""
    style = CaptionStyle.from_config(cfg, fonts_dir=fonts_dir)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_dir = Path(tmpdir)
        # Render styled background frame (cover-fitted + color_filter + visual_effect) via ffmpeg
        bg_png = tmp_dir / "bg_fx.png"
        has_fx = (cfg.color_filter != "none") or (cfg.visual_effect != "none")

        if has_fx:
            fx_parts = apply_post_fx_graph(
                "[base]", "[fxout]", cfg.color_filter, cfg.visual_effect, style.width, style.height, fps=30
            )
            fc = (
                f"[0:v]scale={style.width}:{style.height}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={style.width}:{style.height},setsar=1[base];"
                + ";".join(fx_parts)
            )
            cmd_bg = [
                "ffmpeg", "-y", "-v", "error",
                "-loop", "1", "-t", "0.8", "-r", "15", "-i", str(first_image_path),
                "-filter_complex", fc, "-map", "[fxout]",
                "-ss", "0.4", "-frames:v", "1", str(bg_png),
            ]
            res_bg = subprocess.run(cmd_bg, capture_output=True, text=True)
            source_bg = bg_png if res_bg.returncode == 0 and bg_png.exists() else first_image_path
        else:
            source_bg = first_image_path

        try:
            from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps  # type: ignore

            with Image.open(source_bg) as im:
                oriented = ImageOps.exif_transpose(im).convert("RGBA")
                src_w, src_h = oriented.size
                scale = max(style.width / src_w, style.height / src_h)
                nw, nh = int(round(src_w * scale)), int(round(src_h * scale))
                resized = oriented.resize((nw, nh), Image.Resampling.LANCZOS)
                left = (nw - style.width) // 2
                top = (nh - style.height) // 2
                canvas = resized.crop((left, top, left + style.width, top + style.height))

            overlay = Image.new("RGBA", (style.width, style.height), (0, 0, 0, 0))
            glow_layer = Image.new("RGBA", (style.width, style.height), (0, 0, 0, 0))
            scale_ratio = style.height / 720.0

            def load_font(sz: int) -> Any:
                if style.font_path and style.font_path.exists():
                    return ImageFont.truetype(str(style.font_path), sz)
                return ImageFont.load_default()

            if style.caption_style == "side_stack":
                # NO dark scrim column — only crisp outlined captions directly on the frame!
                col_w = int(round(style.width * 0.35))
                col_x0 = 0 if style.caption_side == "left" else style.width - col_w
                col_cx = col_x0 + col_w // 2

                sample_lines = ["FIRST THE IDEA", "LOOKS SIMPLE UNTIL", "YOU BUILD IT"]
                _, mults = SIDE_SIZE_PATTERNS[style.caption_side_size]
                raw_sizes = [max(18, int(round(style.font_size * m))) for m in mults]

                tmp_draw = ImageDraw.Draw(overlay)
                block_fit = 1.0
                for text_line, fs in zip(sample_lines, raw_sizes):
                    tw = tmp_draw.textlength(text_line, font=load_font(fs))
                    if tw > col_w * 0.82 and tw > 0:
                        block_fit = min(block_fit, (col_w * 0.82) / tw)
                block_fit = max(0.50, block_fit)
                scaled_sizes = [max(16, int(round(fs * block_fit))) for fs in raw_sizes]

                line_gap = max(14, int(round(style.font_size * 0.42 * block_fit)))
                bboxes = [tmp_draw.textbbox((0, 0), t, font=load_font(fs)) for t, fs in zip(sample_lines, scaled_sizes)]
                heights = [bb[3] - bb[1] for bb in bboxes]
                total_h = sum(heights) + line_gap * 2

                if style.position in ("top", "upper_third", "top_left", "top_right"):
                    center_y = style.height * 0.28
                elif style.position in ("bottom", "lower_third", "bottom_left", "bottom_right"):
                    center_y = style.height * 0.72
                else:
                    center_y = style.height * 0.50

                cur_y = center_y - total_h / 2.0
                mid_rgb = hex_to_rgb(style.side_middle_hex)
                rule_w = max(48, int(round(col_w * 0.44)))
                rule_h = max(2, int(round(3.0 * scale_ratio)))
                rule_x0 = col_cx - rule_w // 2
                accent_off = max(18, int(round(22.0 * scale_ratio)))
                tmp_draw.rounded_rectangle(
                    [rule_x0, cur_y - accent_off - rule_h, rule_x0 + rule_w, cur_y - accent_off],
                    radius=rule_h // 2,
                    fill=mid_rgb + (235,),
                )
                tmp_draw.rounded_rectangle(
                    [rule_x0, cur_y + total_h + accent_off, rule_x0 + rule_w, cur_y + total_h + accent_off + rule_h],
                    radius=rule_h // 2,
                    fill=mid_rgb + (235,),
                )

                colors = [
                    hex_to_rgb(style.side_topbottom_hex) + (255,),
                    mid_rgb + (255,),
                    hex_to_rgb(style.side_topbottom_hex) + (255,),
                ]

                gdraw = ImageDraw.Draw(glow_layer)
                for idx, (line_text, fs, bb) in enumerate(zip(sample_lines, scaled_sizes, bboxes)):
                    if idx == 1:
                        font = load_font(fs)
                        tw = bb[2] - bb[0]
                        th = bb[3] - bb[1]
                        tx = col_cx - tw / 2.0 - bb[0]
                        ty = cur_y - bb[1]
                        gdraw.text((tx, ty), line_text, font=font, fill=mid_rgb + (135,), stroke_width=3, stroke_fill=mid_rgb + (110,))
                    cur_y += (bb[3] - bb[1]) + line_gap

                glow_blurred = glow_layer.filter(ImageFilter.GaussianBlur(radius=max(4, int(round(7 * scale_ratio)))))
                overlay = Image.alpha_composite(overlay, glow_blurred)
                tdraw = ImageDraw.Draw(overlay)
                cur_y = center_y - total_h / 2.0
                for line_text, fs, bb, fill_rgba in zip(sample_lines, scaled_sizes, bboxes, colors):
                    font = load_font(fs)
                    tw = bb[2] - bb[0]
                    th = bb[3] - bb[1]
                    tx = col_cx - tw / 2.0 - bb[0]
                    ty = cur_y - bb[1]
                    tdraw.text((tx, ty), line_text, font=font, fill=fill_rgba, stroke_width=style.outline_px + 1, stroke_fill=(4, 6, 10, 250))
                    cur_y += th + line_gap
            else:
                words = (sample_text or "FIRST THE IDEA LOOKS SIMPLE").upper().split()
                if len(words) < 5:
                    words = ["FIRST", "THE", "IDEA", "LOOKS", "SIMPLE"]
                plain_line = " ".join(words)
                pad_x = max(20, int(round(style.font_size * 0.42)))
                pad_y = max(11, int(round(style.font_size * 0.22)))
                eff_fs, fit_scale, _, _ = _compute_line_fit(plain_line, style, pad_x, pad_y)
                font = load_font(eff_fs)
                draw = ImageDraw.Draw(overlay)
                space_w = int(round(draw.textlength(" ", font=font)))
                word_widths = [int(round(draw.textlength(w, font=font))) for w in words]
                total_w = sum(word_widths) + space_w * (len(words) - 1)
                bb = draw.textbbox((0, 0), plain_line, font=font)
                text_h = bb[3] - bb[1]

                eff_pad_x = int(round(pad_x * fit_scale))
                eff_pad_y = int(round(pad_y * fit_scale))
                pill_w = total_w + 2 * eff_pad_x
                pill_h = text_h + 2 * eff_pad_y
                cx, pill_cy = style.resolve_anchor_xy(pill_w, pill_h)
                pill_x0 = int(round(cx - pill_w * 0.5))
                pill_y0 = int(round(pill_cy - pill_h * 0.5))
                x_start = int(round(cx - total_w * 0.5))
                y_text = pill_y0 + eff_pad_y - bb[1]
                corner_r = min(int(pill_h // 2), max(10, int(round(style.font_size * 0.28))))

                if style.caption_style in ("bottom_karaoke", "split_badge") and style.box_color_key != "none":
                    shadow_layer = Image.new("RGBA", (style.width, style.height), (0, 0, 0, 0))
                    sh_draw = ImageDraw.Draw(shadow_layer)
                    sh_dy = max(3, int(round(4.0 * scale_ratio)))
                    sh_draw.rounded_rectangle(
                        [pill_x0, pill_y0 + sh_dy, pill_x0 + pill_w, pill_y0 + pill_h + sh_dy],
                        radius=corner_r,
                        fill=(0, 0, 0, 130),
                    )
                    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(5, int(round(8 * scale_ratio)))))
                    overlay = Image.alpha_composite(overlay, shadow_layer)
                    draw = ImageDraw.Draw(overlay)
                    br, bg, bblue = hex_to_rgb(style.box_hex)
                    ba = int(round(style.box_opacity * 255))
                    draw.rounded_rectangle(
                        [pill_x0, pill_y0, pill_x0 + pill_w, pill_y0 + pill_h],
                        radius=corner_r,
                        fill=(br, bg, bblue, ba),
                        outline=(255, 255, 255, 60),
                        width=max(1, int(round(1.5 * scale_ratio))),
                    )
                    if style.caption_style == "split_badge":
                        aw = max(5, int(round(6.5 * scale_ratio)))
                        ap = max(5, int(round(6 * scale_ratio)))
                        draw.rounded_rectangle(
                            [pill_x0 + ap, pill_y0 + ap, pill_x0 + ap + aw, pill_y0 + pill_h - ap],
                            radius=aw // 2,
                            fill=hex_to_rgb(style.word_hex) + (245,),
                        )

                spoken_rgb = hex_to_rgb(style.word_hex)
                spoken_rgba = spoken_rgb + (255,)
                base_rgba = hex_to_rgb(style.base_hex) + (255,)

                # Word x-spans for spotlight / underline
                word_x_positions: List[Tuple[int, int]] = []
                cur_x = x_start
                for ww in word_widths:
                    word_x_positions.append((cur_x, cur_x + ww))
                    cur_x += ww + space_w

                if style.caption_style == "word_spotlight":
                    wx0, wx1 = word_x_positions[2]
                    wpx = max(10, int(round(eff_fs * 0.22)))
                    wpy = max(8, int(round(eff_fs * 0.16)))
                    gdraw = ImageDraw.Draw(glow_layer)
                    gdraw.rounded_rectangle(
                        [wx0 - wpx, pill_y0, wx1 + wpx, pill_y0 + pill_h],
                        radius=max(8, int(round(eff_fs * 0.24))),
                        fill=spoken_rgb + (135,),
                    )
                    overlay = Image.alpha_composite(overlay, glow_layer.filter(ImageFilter.GaussianBlur(radius=6)))
                    draw = ImageDraw.Draw(overlay)
                    draw.rounded_rectangle(
                        [wx0 - wpx, pill_y0 + 2, wx1 + wpx, pill_y0 + pill_h - 2],
                        radius=max(8, int(round(eff_fs * 0.24))),
                        fill=spoken_rgb + (240,),
                        outline=(255, 255, 255, 90),
                        width=1,
                    )
                else:
                    gdraw = ImageDraw.Draw(glow_layer)
                    for idx, (w, (wx0, _)) in enumerate(zip(words, word_x_positions)):
                        if idx < 3:
                            gdraw.text((wx0, y_text), w, font=font, fill=spoken_rgb + (135,), stroke_width=4, stroke_fill=spoken_rgb + (110,))
                    if style.caption_style == "kinetic_underline":
                        ux0, ux1 = word_x_positions[0][0], word_x_positions[2][1]
                        uy0 = pill_y0 + pill_h - max(4, int(round(4 * scale_ratio)))
                        bh = max(3, int(round(4.5 * scale_ratio)))
                        gdraw.rounded_rectangle([ux0, uy0, ux1, uy0 + bh], radius=bh // 2, fill=spoken_rgb + (180,))

                    overlay = Image.alpha_composite(overlay, glow_layer.filter(ImageFilter.GaussianBlur(radius=max(5, int(round(8 * scale_ratio))))))
                    draw = ImageDraw.Draw(overlay)
                    if style.caption_style == "kinetic_underline":
                        ux0, ux1 = word_x_positions[0][0], word_x_positions[2][1]
                        uy0 = pill_y0 + pill_h - max(4, int(round(4 * scale_ratio)))
                        bh = max(3, int(round(4.5 * scale_ratio)))
                        draw.rounded_rectangle([ux0, uy0, ux1, uy0 + bh], radius=bh // 2, fill=spoken_rgb + (245,))

                for idx, (w, (wx0, _)) in enumerate(zip(words, word_x_positions)):
                    if style.caption_style == "word_spotlight":
                        if idx == 2:
                            ink = (255, 255, 255, 255) if style.word_color_key == "purple" else (10, 13, 20, 255)
                            draw.text((wx0, y_text), w, font=font, fill=ink)
                        else:
                            draw.text((wx0, y_text), w, font=font, fill=base_rgba, stroke_width=style.outline_px, stroke_fill=(4, 6, 10, 245))
                    else:
                        fill_rgba = spoken_rgba if idx < 3 else base_rgba
                        draw.text((wx0, y_text), w, font=font, fill=fill_rgba, stroke_width=style.outline_px, stroke_fill=(4, 6, 10, 245))

            # Optional Audio Equalizer Bar Graph + Mic Icon in PIL
            if style.audio_viz_enabled:
                frames = extract_audio_viz_frames(None, 2.0, viz_fps=12, num_bars=10)
                levels = frames[min(10, len(frames) - 1)]
                sr = style.height / 720.0
                bar_w = max(4.0, 6.0 * sr)
                bar_gap = max(2.5, 4.0 * sr)
                max_bh = max(18.0, 32.0 * sr)
                bars_tw = len(levels) * bar_w + (len(levels) - 1) * bar_gap
                mic_bw = (26.0 * sr) if style.audio_viz_mic else 0.0
                px, py = 14.0 * sr, 10.0 * sr
                bw = px * 2 + mic_bw + bars_tw
                bh = max_bh + py * 2
                mx = max(20.0, style.width * 0.032)
                my = max(20.0, style.height * 0.042)
                q = style.audio_viz_quadrant
                bx0 = mx if q in ("top_left", "bottom_left") else (style.width - mx - bw)
                by0 = my if q in ("top_left", "top_right") else (style.height - my - bh)
                vdraw = ImageDraw.Draw(overlay)
                viz_rgb = hex_to_rgb(style.audio_viz_hex)
                if style.audio_viz_style in ("bars_pill", "mirror_bars"):
                    vdraw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=13.0 * sr, fill=(10, 13, 20, 205), outline=(255, 255, 255, 68), width=1)
                if style.audio_viz_mic:
                    mcx, mcy = bx0 + px + 9.0 * sr, by0 + bh * 0.5 - 1.0 * sr
                    vdraw.rounded_rectangle([mcx - 4 * sr, mcy - 9 * sr, mcx + 4 * sr, mcy + 4 * sr], radius=4 * sr, fill=viz_rgb + (245,))
                    vdraw.arc([mcx - 7 * sr, mcy - 2 * sr, mcx + 7 * sr, mcy + 9 * sr], start=0, end=180, fill=viz_rgb + (245,), width=max(1, int(round(2 * sr))))
                    vdraw.line([mcx, mcy + 9 * sr, mcx, mcy + 13 * sr], fill=viz_rgb + (245,), width=max(1, int(round(2 * sr))))
                    vdraw.line([mcx - 5 * sr, mcy + 13 * sr, mcx + 5 * sr, mcy + 13 * sr], fill=viz_rgb + (245,), width=max(1, int(round(2 * sr))))
                bars_x0 = bx0 + px + mic_bw
                for i, lv in enumerate(levels):
                    x0 = bars_x0 + i * (bar_w + bar_gap)
                    h_px = max(4.0 * sr, lv * max_bh)
                    if style.audio_viz_style == "mirror_bars":
                        y0, y1 = by0 + bh * 0.5 - h_px * 0.5, by0 + bh * 0.5 + h_px * 0.5
                    else:
                        y1 = by0 + bh - py
                        y0 = y1 - h_px
                    vdraw.rounded_rectangle([x0, y0, x0 + bar_w, y1], radius=bar_w * 0.45, fill=viz_rgb + (245,))

            composed = Image.alpha_composite(canvas, overlay).convert("RGB")
            composed.save(out_png, format="PNG")
            return out_png

        except ImportError:
            # Zero-dependency fallback: render exact ASS caption via ffmpeg libass using the exact shared builders
            ass_tmp = tmp_dir / "preview.ass"
            viz_frames = extract_audio_viz_frames(None, 4.0, viz_fps=12, num_bars=10) if style.audio_viz_enabled else None

            if style.caption_style == "side_stack":
                segs = [
                    SegmentCaptionInput(
                        timeline_start=0.0,
                        timeline_end=3.0,
                        gap=0.0,
                        words=[
                            WordTiming(w, 0.0, 2.5)
                            for w in "FIRST THE IDEA LOOKS SIMPLE UNTIL YOU BUILD IT".split()
                        ],
                    )
                ]
                ass_text = build_ass_content(segs, style, audio_viz_frames=viz_frames)
            else:
                words = (sample_text or "FIRST THE IDEA LOOKS SIMPLE").upper().split()
                if len(words) < 5:
                    words = ["FIRST", "THE", "IDEA", "LOOKS", "SIMPLE"]
                wt_list: List[WordTiming] = []
                for idx, w in enumerate(words):
                    if idx < 3:
                        wt_list.append(WordTiming(w, idx * 0.45, (idx + 1) * 0.45))
                    else:
                        off = 1.80 + (idx - 3) * 0.70
                        wt_list.append(WordTiming(w, off, off + 0.70))
                ass_text = _build_bottom_style_ass_lines(
                    [wt_list],
                    style,
                    viz_frames=viz_frames,
                    total_end_override=4.0,
                    start_override=0.0,
                    end_override=4.0,
                    preview_active_idx=2,
                )

            ass_tmp.write_text(ass_text, encoding="utf-8")
            fdir = str(fonts_dir or DEFAULT_FONTS_DIR)
            ass_escaped = str(ass_tmp).replace("\\", "\\\\").replace(":", "\\:")
            fdir_escaped = fdir.replace("\\", "\\\\").replace(":", "\\:")
            vf = (
                f"scale={style.width}:{style.height}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={style.width}:{style.height},setsar=1,"
                f"subtitles={ass_escaped}:fontsdir={fdir_escaped}"
            )
            cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-i", str(source_bg), "-t", "2.0", "-r", "10",
                "-vf", vf, "-ss", "1.5", "-frames:v", "1", str(out_png),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0 or not out_png.exists():
                raise RuntimeError(f"Preview render failed: {res.stderr.strip()}")
            return out_png
