export type ResolutionKey = '720p' | '1080p' | '2K' | '4K';
export type TtsEngineKey = 'kokoro' | 'chatterbox';
export type AnimationModeKey = 'per_image' | 'cycle' | 'random';
export type TransitionKey = 'fade' | 'none';
export type CaptionPositionKey =
  | 'bottom'
  | 'lower_third'
  | 'centre'
  | 'upper_third'
  | 'top'
  | 'top_left'
  | 'top_right'
  | 'bottom_left'
  | 'bottom_right';
export type CaptionStyleKey =
  | 'bottom_karaoke'
  | 'side_stack'
  | 'word_spotlight'
  | 'kinetic_underline'
  | 'split_badge'
  | 'typewriter_reveal';
export type CaptionSizeKey = 'compact' | 'standard' | 'large' | 'headline' | 'dynamic_pop';
export type SideOptionKey = 'left' | 'right';
export type SideSizePatternKey =
  | 'larger_smaller_larger'
  | 'large_small_smaller'
  | 'all_small'
  | 'all_large'
  | 'pyramid'
  | 'spotlight';
export type AudioVizQuadrantKey = 'top_left' | 'top_right' | 'bottom_left' | 'bottom_right';
export type AudioVizStyleKey = 'bars_pill' | 'bars_minimal' | 'mirror_bars';
export type VisualEffectKey =
  | 'none'
  | 'waving'
  | 'vibrating'
  | 'beating'
  | 'glitch_rgb'
  | 'vignette_pulse'
  | 'film_grain'
  | 'prism_glow'
  | 'strobe_flash'
  | 'spin_drift'
  | 'scanlines_crt';
export type ColorFilterKey =
  | 'none'
  | 'cinematic'
  | 'black_and_white'
  | 'vintage_sepia'
  | 'cyberpunk_neon'
  | 'warm_golden'
  | 'moody_nordic'
  | 'pastel_dream'
  | 'vivid_pop'
  | 'matrix_green'
  | 'sunset_amber'
  | 'faded_film'
  | 'high_contrast_noir';

export interface WidgetSettings {
  resolution: ResolutionKey;
  tts_engine: TtsEngineKey;
  voice: string;
  tts_speed: number;
  animation_mode: AnimationModeKey;
  transition: TransitionKey;
  caption_font: string;
  caption_box_color: string;
  caption_word_color: string;
  caption_base_color: string;
  caption_position: CaptionPositionKey;
  caption_style: CaptionStyleKey;
  caption_size: CaptionSizeKey;
  caption_side: SideOptionKey;
  caption_side_size: SideSizePatternKey;
  side_topbottom_color: string;
  side_middle_color: string;
  audio_viz_enabled: boolean;
  audio_viz_style: AudioVizStyleKey;
  audio_viz_quadrant: AudioVizQuadrantKey;
  audio_viz_mic: boolean;
  audio_viz_color: string;
  visual_effect: VisualEffectKey;
  color_filter: ColorFilterKey;
}

export interface ScriptEntryInput {
  image: string;
  text: string;
  animation?: string;
  hold?: number;
  voice?: string | null;
  caption?: string | null;
}

export const RESOLUTION_MAP: Record<ResolutionKey, { label: string; width: number; height: number }> = {
  '720p': { label: '720p (1280 × 720)', width: 1280, height: 720 },
  '1080p': { label: '1080p (1920 × 1080)', width: 1920, height: 1080 },
  '2K': { label: '2K QHD (2560 × 1440) · Default', width: 2560, height: 1440 },
  '4K': { label: '4K UHD (3840 × 2160)', width: 3840, height: 2160 },
};

export const CAPTION_STYLE_OPTIONS: { value: CaptionStyleKey; label: string }[] = [
  { value: 'bottom_karaoke', label: 'Karaoke Frosted Pill' },
  { value: 'word_spotlight', label: 'Word Spotlight Pop (Dynamic)' },
  { value: 'kinetic_underline', label: 'Kinetic Neon Underline (Dynamic)' },
  { value: 'split_badge', label: 'Split Accent Badge (Dynamic)' },
  { value: 'typewriter_reveal', label: 'Typewriter Snap Reveal (Dynamic)' },
  { value: 'side_stack', label: 'Side Stack (3 lines · Clear BG)' },
];

export const CAPTION_POSITION_OPTIONS: { value: CaptionPositionKey; label: string }[] = [
  { value: 'bottom', label: 'Bottom' },
  { value: 'lower_third', label: 'Lower Third' },
  { value: 'centre', label: 'Centre' },
  { value: 'upper_third', label: 'Upper Third' },
  { value: 'top', label: 'Top' },
  { value: 'top_left', label: 'Top Left' },
  { value: 'top_right', label: 'Top Right' },
  { value: 'bottom_left', label: 'Bottom Left' },
  { value: 'bottom_right', label: 'Bottom Right' },
];

export const CAPTION_SIZE_OPTIONS: { value: CaptionSizeKey; label: string }[] = [
  { value: 'compact', label: 'Compact (0.80x · 7.2% H)' },
  { value: 'standard', label: 'Standard (1.00x · 9.0% H)' },
  { value: 'large', label: 'Large (1.18x · 10.6% H)' },
  { value: 'headline', label: 'Headline (1.32x · 11.9% H)' },
  { value: 'dynamic_pop', label: 'Dynamic Pop (1.00x + Bounce)' },
];

export const SIDE_SIZE_OPTIONS: { value: SideSizePatternKey; label: string }[] = [
  { value: 'larger_smaller_larger', label: 'Larger, smaller, larger' },
  { value: 'large_small_smaller', label: 'Large, small, smaller' },
  { value: 'all_small', label: 'All small' },
  { value: 'all_large', label: 'All large' },
  { value: 'pyramid', label: 'Pyramid build (Small -> Large)' },
  { value: 'spotlight', label: 'Center spotlight (Wide Middle)' },
];

export const AUDIO_VIZ_QUADRANT_OPTIONS: { value: AudioVizQuadrantKey; label: string }[] = [
  { value: 'top_left', label: 'Top Left' },
  { value: 'top_right', label: 'Top Right' },
  { value: 'bottom_left', label: 'Bottom Left' },
  { value: 'bottom_right', label: 'Bottom Right' },
];

export const AUDIO_VIZ_STYLE_OPTIONS: { value: AudioVizStyleKey; label: string }[] = [
  { value: 'bars_pill', label: 'Frosted Equalizer Pill' },
  { value: 'bars_minimal', label: 'Floating Equalizer Bars' },
  { value: 'mirror_bars', label: 'Symmetric Mirror Bars' },
];

export const VISUAL_EFFECT_OPTIONS: { value: VisualEffectKey; label: string }[] = [
  { value: 'none', label: 'None (Clean)' },
  { value: 'waving', label: 'Waving (Sinusoidal Drift)' },
  { value: 'vibrating', label: 'Vibrating (Micro Shake)' },
  { value: 'beating', label: 'Beating (Heartbeat Pulse)' },
  { value: 'glitch_rgb', label: 'RGB Glitch Split' },
  { value: 'vignette_pulse', label: 'Breathing Vignette' },
  { value: 'film_grain', label: '35mm Film Grain + Flicker' },
  { value: 'prism_glow', label: 'Dreamy Prism Bloom' },
  { value: 'strobe_flash', label: 'Beat Light Pulse' },
  { value: 'spin_drift', label: 'Hypnotic Tilt Drift' },
  { value: 'scanlines_crt', label: 'Retro CRT Scanlines' },
];

export const COLOR_FILTER_OPTIONS: { value: ColorFilterKey; label: string }[] = [
  { value: 'none', label: 'None (Original)' },
  { value: 'cinematic', label: 'Cinematic (Teal & Orange)' },
  { value: 'black_and_white', label: 'Black & White (Noir)' },
  { value: 'vintage_sepia', label: 'Vintage Sepia' },
  { value: 'cyberpunk_neon', label: 'Cyberpunk Neon' },
  { value: 'warm_golden', label: 'Golden Hour' },
  { value: 'moody_nordic', label: 'Moody Nordic' },
  { value: 'pastel_dream', label: 'Pastel Dream' },
  { value: 'vivid_pop', label: 'Vivid HDR Pop' },
  { value: 'matrix_green', label: 'Emerald Sci-Fi' },
  { value: 'sunset_amber', label: 'Sunset Amber' },
  { value: 'faded_film', label: 'Matte Kodak Film' },
  { value: 'high_contrast_noir', label: 'Chiaroscuro Contrast' },
];

export const PRESET_LIST = [
  'auto',
  'zoom_in',
  'zoom_out',
  'pan_left',
  'pan_right',
  'pan_up',
  'pan_down',
  'zoom_in_top_left',
  'zoom_in_top_right',
  'zoom_in_bottom_left',
  'zoom_in_bottom_right',
  'slide_from_left',
  'slide_from_right',
  'slide_from_top',
  'slide_from_bottom',
  'kenburns_diag',
] as const;

export const KOKORO_VOICE_OPTIONS = [
  { value: 'af_bella', label: 'af_bella — female, calm narration (default)' },
  { value: 'af_heart', label: 'af_heart — female, warm documentary' },
  { value: 'af_sarah', label: 'af_sarah — female' },
  { value: 'am_adam', label: 'am_adam — male' },
  { value: 'am_michael', label: 'am_michael — male' },
  { value: 'bf_emma', label: 'bf_emma — female' },
  { value: 'bm_george', label: 'bm_george — male' },
];

export const DEFAULT_WIDGET_SETTINGS: WidgetSettings = {
  resolution: '2K',
  tts_engine: 'kokoro',
  voice: 'af_bella',
  tts_speed: 1.0,
  animation_mode: 'per_image',
  transition: 'fade',
  caption_font: 'Anton',
  caption_box_color: 'black_70',
  caption_word_color: 'yellow',
  caption_base_color: 'white',
  caption_position: 'bottom',
  caption_style: 'bottom_karaoke',
  caption_size: 'standard',
  caption_side: 'right',
  caption_side_size: 'larger_smaller_larger',
  side_topbottom_color: 'white',
  side_middle_color: 'yellow',
  audio_viz_enabled: false,
  audio_viz_style: 'bars_pill',
  audio_viz_quadrant: 'top_right',
  audio_viz_mic: true,
  audio_viz_color: 'cyan',
  visual_effect: 'none',
  color_filter: 'none',
};

export interface RefVoiceInfo {
  id: string;
  relative_path: string;
  language: string;
  language_label: string;
  language_code?: string;
  locale?: string;
  gender: 'male' | 'female' | string;
  speaker: string;
  persona?: string;
  duration_sec: number;
  sample_rate?: number;
  transcript?: string;
}

export function getVoicesForEngine(
  engine: TtsEngineKey,
  hasVoiceRef: boolean,
  refVoices: RefVoiceInfo[] = [],
) {
  if (engine === 'kokoro') {
    return KOKORO_VOICE_OPTIONS.map((v) => ({ ...v, disabled: false }));
  }
  const base = [
    { value: 'default', label: 'Default voice (Chatterbox Multilingual)', disabled: false },
    {
      value: 'voice_ref.wav',
      label: hasVoiceRef
        ? 'Voice-prompt WAV (voice_ref.wav — found)'
        : 'Voice-prompt WAV (add voice_ref.wav to project folder)',
      disabled: !hasVoiceRef,
    },
  ];
  const refOpts = refVoices.map((rv) => ({
    value: rv.relative_path,
    label: `${rv.language_label} · ${rv.gender.charAt(0).toUpperCase() + rv.gender.slice(1)} — ${rv.speaker} (${Math.round(rv.duration_sec)}s)`,
    disabled: false,
  }));
  return [...base, ...refOpts];
}

export function resolveSettingPrecedence(
  widgetOverrides: Partial<WidgetSettings>,
  configJson: Partial<WidgetSettings>,
): {
  resolved: WidgetSettings;
  sources: Record<keyof WidgetSettings, 'widget' | 'config.json' | 'default'>;
} {
  const keys = Object.keys(DEFAULT_WIDGET_SETTINGS) as (keyof WidgetSettings)[];
  const resolved = { ...DEFAULT_WIDGET_SETTINGS };
  const sources = {} as Record<keyof WidgetSettings, 'widget' | 'config.json' | 'default'>;

  for (const key of keys) {
    if (widgetOverrides[key] !== undefined && widgetOverrides[key] !== null) {
      (resolved as Record<string, unknown>)[key] = widgetOverrides[key];
      sources[key] = 'widget';
    } else if (configJson[key] !== undefined && configJson[key] !== null) {
      (resolved as Record<string, unknown>)[key] = configJson[key];
      sources[key] = 'config.json';
    } else {
      sources[key] = 'default';
    }
  }

  if (resolved.tts_engine === 'chatterbox' && sources.voice === 'default') {
    resolved.voice = 'default';
  }

  return { resolved, sources };
}

export function estimateEntryDurationSec(
  text: string,
  hold: number,
  isFirst: boolean,
  speed: number = 1.0,
  gapSec: number = 0.15,
): number {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  const audioEst = words === 0 ? 0 : Math.max(1.2, words / 2.4 / Math.max(0.7, speed));
  const gap = isFirst ? 0 : gapSec;
  return Number((Math.max(1.0, audioEst) + Math.max(0, Math.min(3, hold)) + gap).toFixed(2));
}

export function computePredictedTotalSec(
  durations: number[],
  transition: TransitionKey,
  fadeOverlap: number = 0.3,
): number {
  if (durations.length === 0) return 0;
  const sum = durations.reduce((acc, d) => acc + d, 0);
  const overlap = transition === 'fade' && durations.length > 1 ? (durations.length - 1) * fadeOverlap : 0;
  return Number(Math.max(0, sum - overlap).toFixed(2));
}

export function validateScriptEntries(
  entries: ScriptEntryInput[],
  imageNames: string[],
): string[] {
  const errors: string[] = [];
  const imageSet = new Set(imageNames);
  const validPresetSet = new Set<string>(PRESET_LIST);

  if (entries.length === 0) {
    errors.push('script.json must have at least one entry.');
    return errors;
  }

  entries.forEach((entry, idx) => {
    const n = idx + 1;
    if (!entry.image || !imageSet.has(entry.image)) {
      errors.push(`Entry ${n}: image "${entry.image}" does not exist in images/.`);
    }
    const anim = entry.animation || 'auto';
    if (!validPresetSet.has(anim)) {
      errors.push(`Entry ${n}: unknown animation "${anim}".`);
    }
    const hold = Number(entry.hold ?? 0);
    if (Number.isNaN(hold) || hold < 0 || hold > 3) {
      errors.push(`Entry ${n}: hold (${entry.hold}) must be between 0.0 and 3.0 seconds.`);
    }
    if (entry.caption !== undefined && entry.caption !== null && entry.caption.trim() === '') {
      errors.push(`Entry ${n}: caption override must be non-empty when present.`);
    }
  });

  if (entries.length !== imageNames.length) {
    errors.push(`Entry count (${entries.length}) does not match discovered image count (${imageNames.length}).`);
  }

  return errors;
}
