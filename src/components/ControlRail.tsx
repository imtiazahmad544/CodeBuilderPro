import React from 'react';
import {
  AUDIO_VIZ_QUADRANT_OPTIONS,
  AUDIO_VIZ_STYLE_OPTIONS,
  AnimationModeKey,
  AudioVizQuadrantKey,
  AudioVizStyleKey,
  CAPTION_POSITION_OPTIONS,
  CAPTION_SIZE_OPTIONS,
  CAPTION_STYLE_OPTIONS,
  COLOR_FILTER_OPTIONS,
  CaptionPositionKey,
  CaptionSizeKey,
  CaptionStyleKey,
  ColorFilterKey,
  RESOLUTION_MAP,
  RefVoiceInfo,
  ResolutionKey,
  SIDE_SIZE_OPTIONS,
  SideOptionKey,
  SideSizePatternKey,
  TransitionKey,
  TtsEngineKey,
  VISUAL_EFFECT_OPTIONS,
  VisualEffectKey,
  WidgetSettings,
  getVoicesForEngine,
} from '../utils/pipelineRules';

interface ControlRailProps {
  projectPath: string;
  onProjectPathChange: (path: string) => void;
  onReloadProject: () => void;
  projectLoading: boolean;
  projectValid: boolean | null;
  projectError: string | null;
  projectSummary: string;
  hasVoiceRef: boolean;
  availableFonts: string[];
  refVoices: RefVoiceInfo[];
  settings: WidgetSettings;
  sources: Record<keyof WidgetSettings, 'widget' | 'config.json' | 'default'>;
  onUpdateSetting: <K extends keyof WidgetSettings>(key: K, value: WidgetSettings[K]) => void;
  onResetWidgets: () => void;
  silentTest: boolean;
  onSilentTestChange: (val: boolean) => void;
}

const BOX_OPTIONS = [
  { value: 'black_70', label: 'Black Matte 70% (#0A0D14 @ 74%)' },
  { value: 'black_50', label: 'Black Matte 50% (#0A0D14 @ 52%)' },
  { value: 'slate_glass', label: 'Frosted Slate (#0F172A @ 84%)' },
  { value: 'purple', label: 'Royal Violet (#6D28D9 @ 84%)' },
  { value: 'teal_dark', label: 'Deep Teal (#0F766E @ 84%)' },
  { value: 'crimson', label: 'Cinema Crimson (#991B1B @ 84%)' },
  { value: 'none', label: 'None (shadow & glow only)' },
];

const WORD_COLOR_OPTIONS = [
  { value: 'yellow', label: 'Yellow (#FFD21F)' },
  { value: 'purple', label: 'Purple (#7B2FF7)' },
  { value: 'cyan', label: 'Cyan (#22D3EE)' },
  { value: 'orange', label: 'Orange (#FB923C)' },
  { value: 'white', label: 'White (#FFFFFF)' },
];

const BASE_COLOR_OPTIONS = [
  { value: 'white', label: 'White (#FFFFFF)' },
  { value: 'light_grey', label: 'Light grey (#E5E7EB)' },
];

const SIDE_COLOR_OPTIONS = [
  { value: 'white', label: 'White (#FFFFFF)' },
  { value: 'yellow', label: 'Yellow (#FFD21F)' },
  { value: 'cyan', label: 'Cyan (#22D3EE)' },
  { value: 'orange', label: 'Orange (#FB923C)' },
  { value: 'purple', label: 'Purple (#7B2FF7)' },
];

export const ControlRail: React.FC<ControlRailProps> = ({
  projectPath,
  onProjectPathChange,
  onReloadProject,
  projectLoading,
  projectValid,
  projectError,
  projectSummary,
  hasVoiceRef,
  availableFonts,
  refVoices,
  settings,
  sources,
  onUpdateSetting,
  onResetWidgets,
  silentTest,
  onSilentTestChange,
}) => {
  const voiceOptions = getVoicesForEngine(settings.tts_engine, hasVoiceRef, refVoices);
  const selectedRefVoice = refVoices.find((rv) => rv.relative_path === settings.voice);

  const handleEngineChange = (engine: TtsEngineKey) => {
    onUpdateSetting('tts_engine', engine);
    const nextVoices = getVoicesForEngine(engine, hasVoiceRef, refVoices);
    if (!nextVoices.some((v) => v.value === settings.voice && !v.disabled)) {
      onUpdateSetting('voice', nextVoices[0].value);
    }
  };

  const handleUseRefVoice = (rv: RefVoiceInfo) => {
    if (settings.tts_engine !== 'chatterbox') {
      onUpdateSetting('tts_engine', 'chatterbox');
    }
    onUpdateSetting('voice', rv.relative_path);
  };

  const fontChoices = availableFonts.length > 0 ? availableFonts : ['DejaVu Sans Bold', 'Liberation Sans Bold'];
  const showsBoxSelector = settings.caption_style === 'bottom_karaoke' || settings.caption_style === 'split_badge';

  return (
    <aside className="w-full lg:w-[350px] shrink-0 border-b lg:border-b-0 lg:border-r border-slate-800 bg-[#111827] p-5 flex flex-col gap-5">
      <div>
        <div className="flex items-center justify-between mb-2">
          <label htmlFor="project-path-input" className="text-xs font-semibold text-slate-300">
            Project Folder
          </label>
          <button
            type="button"
            onClick={onReloadProject}
            disabled={projectLoading}
            className="text-xs text-amber-400 hover:text-amber-300 transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-50"
          >
            {projectLoading ? 'Loading...' : 'Reload'}
          </button>
        </div>
        <div className="flex gap-2">
          <input
            id="project-path-input"
            type="text"
            value={projectPath}
            onChange={(e) => onProjectPathChange(e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs font-mono text-slate-100 focus:border-amber-500 focus:outline-none"
            placeholder="sample_project"
          />
        </div>
        <div className="mt-2 text-xs">
          {projectValid === true && (
            <p className="text-emerald-400">Valid · {projectSummary}</p>
          )}
          {projectValid === false && (
            <p className="text-red-400 break-words">Invalid · {projectError}</p>
          )}
        </div>
      </div>

      <div className="h-px bg-slate-800" />

      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold text-slate-300">Video & Voiceover</h2>
          <button
            type="button"
            onClick={onResetWidgets}
            className="text-xs text-slate-400 hover:text-slate-200 transition-colors cursor-pointer whitespace-nowrap shrink-0"
          >
            Reset to Defaults
          </button>
        </div>

        <div>
          <div className="flex justify-between text-xs mb-1">
            <label htmlFor="sel-resolution" className="text-slate-300">Resolution (16:9 · 30 fps)</label>
            <span className="font-mono text-slate-500">{sources.resolution}</span>
          </div>
          <select
            id="sel-resolution"
            value={settings.resolution}
            onChange={(e) => onUpdateSetting('resolution', e.target.value as ResolutionKey)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
          >
            {(Object.keys(RESOLUTION_MAP) as ResolutionKey[]).map((key) => (
              <option key={key} value={key}>{RESOLUTION_MAP[key].label}</option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <div className="flex justify-between text-xs mb-1">
              <label htmlFor="sel-tts-engine" className="text-slate-300">TTS Engine</label>
              <span className="font-mono text-slate-500">{sources.tts_engine}</span>
            </div>
            <select
              id="sel-tts-engine"
              value={settings.tts_engine}
              onChange={(e) => handleEngineChange(e.target.value as TtsEngineKey)}
              className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
            >
              <option value="kokoro">Kokoro</option>
              <option value="chatterbox">Chatterbox</option>
            </select>
          </div>

          <div>
            <div className="flex justify-between text-xs mb-1">
              <label htmlFor="sel-transition" className="text-slate-300">Transition</label>
              <span className="font-mono text-slate-500">{sources.transition}</span>
            </div>
            <select
              id="sel-transition"
              value={settings.transition}
              onChange={(e) => onUpdateSetting('transition', e.target.value as TransitionKey)}
              className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
            >
              <option value="fade">Fade (0.3s)</option>
              <option value="none">None (hard cut)</option>
            </select>
          </div>
        </div>

        <div>
          <div className="flex justify-between text-xs mb-1">
            <label htmlFor="sel-voice" className="text-slate-300">Voice</label>
            <span className="font-mono text-slate-500">{sources.voice}</span>
          </div>
          <select
            id="sel-voice"
            value={settings.voice}
            onChange={(e) => onUpdateSetting('voice', e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
          >
            {voiceOptions.map((opt) => (
              <option key={opt.value} value={opt.value} disabled={opt.disabled}>
                {opt.label}
              </option>
            ))}
          </select>

          {selectedRefVoice && (
            <div className="mt-2 rounded-md border border-slate-800 bg-[#0b0f17] p-2.5 space-y-1.5">
              <div className="flex items-center justify-between text-[11px] text-slate-300">
                <span className="font-medium">
                  {selectedRefVoice.language_label} · {selectedRefVoice.speaker} ({selectedRefVoice.gender})
                </span>
                <span className="font-mono text-slate-500 tabular-nums">
                  {selectedRefVoice.duration_sec.toFixed(1)}s
                </span>
              </div>
              {selectedRefVoice.persona && (
                <p className="text-[11px] text-slate-400 leading-snug">{selectedRefVoice.persona}</p>
              )}
              <audio
                key={selectedRefVoice.relative_path}
                controls
                preload="none"
                src={`/api/file?path=${encodeURIComponent(selectedRefVoice.relative_path)}`}
                className="w-full h-8"
              />
            </div>
          )}

          {refVoices.length > 0 && (
            <details className="mt-2 rounded-md border border-slate-800 bg-[#0b0f17]">
              <summary className="px-2.5 py-1.5 text-[11px] font-medium text-slate-300 cursor-pointer select-none hover:text-amber-300">
                Ref Voices Library ({refVoices.length} · 7 languages)
              </summary>
              <div className="border-t border-slate-800 max-h-48 overflow-y-auto divide-y divide-slate-800/70">
                {refVoices.map((rv) => {
                  const isActive = settings.tts_engine === 'chatterbox' && settings.voice === rv.relative_path;
                  return (
                    <div key={rv.id} className="px-2.5 py-1.5 flex items-center justify-between gap-2 text-[11px]">
                      <div className="min-w-0">
                        <div className="text-slate-200 truncate">
                          {rv.language_label} · {rv.speaker}
                        </div>
                        <div className="text-slate-500 font-mono">
                          {rv.gender} · {rv.duration_sec.toFixed(0)}s
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleUseRefVoice(rv)}
                        className={`px-2 py-1 rounded text-[11px] font-medium shrink-0 cursor-pointer transition-colors ${
                          isActive
                            ? 'bg-amber-500 text-slate-950'
                            : 'bg-slate-800 text-slate-200 hover:bg-slate-700'
                        }`}
                      >
                        {isActive ? 'Selected' : 'Use'}
                      </button>
                    </div>
                  );
                })}
              </div>
            </details>
          )}
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <div className="flex justify-between text-xs mb-1 gap-1">
              <label htmlFor="sel-anim-mode" className="text-slate-300 whitespace-nowrap">Animation</label>
              <span className="font-mono text-slate-500 truncate">{sources.animation_mode}</span>
            </div>
            <select
              id="sel-anim-mode"
              value={settings.animation_mode}
              onChange={(e) => onUpdateSetting('animation_mode', e.target.value as AnimationModeKey)}
              className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
            >
              <option value="per_image">Per image</option>
              <option value="cycle">Cycle</option>
              <option value="random">Random</option>
            </select>
          </div>

          <div>
            <div className="flex justify-between text-xs mb-1">
              <label htmlFor="rng-speed" className="text-slate-300">Speed</label>
              <span className="font-mono tabular-nums text-slate-300">{settings.tts_speed.toFixed(2)}x</span>
            </div>
            <input
              id="rng-speed"
              type="range"
              min={0.7}
              max={1.3}
              step={0.05}
              value={settings.tts_speed}
              onChange={(e) => onUpdateSetting('tts_speed', parseFloat(e.target.value))}
              className="w-full accent-amber-500 mt-1.5"
            />
          </div>
        </div>
      </div>

      <div className="h-px bg-slate-800" />

      <div className="space-y-3">
        <h2 className="text-xs font-semibold text-slate-300">Captions & Typography</h2>

        <div>
          <div className="flex justify-between text-xs mb-1">
            <label htmlFor="sel-caption-style" className="text-slate-300">Caption Style</label>
            <span className="font-mono text-slate-500">{sources.caption_style}</span>
          </div>
          <select
            id="sel-caption-style"
            value={settings.caption_style}
            onChange={(e) => onUpdateSetting('caption_style', e.target.value as CaptionStyleKey)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
          >
            {CAPTION_STYLE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
        </div>

        <div>
          <div className="flex justify-between text-xs mb-1">
            <label htmlFor="sel-font" className="text-slate-300">Font</label>
            <span className="font-mono text-slate-500">{sources.caption_font}</span>
          </div>
          <select
            id="sel-font"
            value={fontChoices.includes(settings.caption_font) ? settings.caption_font : fontChoices[0]}
            onChange={(e) => onUpdateSetting('caption_font', e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
          >
            {fontChoices.map((f) => (
              <option key={f} value={f}>{f}</option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label htmlFor="sel-position" className="block text-xs text-slate-300 mb-1">Position</label>
            <select
              id="sel-position"
              value={settings.caption_position}
              onChange={(e) => onUpdateSetting('caption_position', e.target.value as CaptionPositionKey)}
              className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
            >
              {CAPTION_POSITION_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="sel-caption-size" className="block text-xs text-slate-300 mb-1">Size Variation</label>
            <select
              id="sel-caption-size"
              value={settings.caption_size}
              onChange={(e) => onUpdateSetting('caption_size', e.target.value as CaptionSizeKey)}
              className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
            >
              {CAPTION_SIZE_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </div>
        </div>

        {settings.caption_style === 'side_stack' ? (
          <>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label htmlFor="sel-side" className="block text-xs text-slate-300 mb-1">Column Side</label>
                <select
                  id="sel-side"
                  value={settings.caption_side}
                  onChange={(e) => onUpdateSetting('caption_side', e.target.value as SideOptionKey)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  <option value="right">Right (35% · Clear)</option>
                  <option value="left">Left (35% · Clear)</option>
                </select>
              </div>
              <div>
                <label htmlFor="sel-side-size" className="block text-xs text-slate-300 mb-1">Stack Pattern</label>
                <select
                  id="sel-side-size"
                  value={settings.caption_side_size}
                  onChange={(e) => onUpdateSetting('caption_side_size', e.target.value as SideSizePatternKey)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {SIDE_SIZE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label htmlFor="sel-side-tb" className="block text-xs text-slate-300 mb-1">Lines 1 & 3</label>
                <select
                  id="sel-side-tb"
                  value={settings.side_topbottom_color}
                  onChange={(e) => onUpdateSetting('side_topbottom_color', e.target.value)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {SIDE_COLOR_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="sel-side-mid" className="block text-xs text-slate-300 mb-1">Line 2 (Middle)</label>
                <select
                  id="sel-side-mid"
                  value={settings.side_middle_color}
                  onChange={(e) => onUpdateSetting('side_middle_color', e.target.value)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {SIDE_COLOR_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
            </div>
          </>
        ) : (
          <>
            {showsBoxSelector && (
              <div>
                <label htmlFor="sel-box-color" className="block text-xs text-slate-300 mb-1">Box Colour</label>
                <select
                  id="sel-box-color"
                  value={settings.caption_box_color}
                  onChange={(e) => onUpdateSetting('caption_box_color', e.target.value)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {BOX_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
            )}

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label htmlFor="sel-word-color" className="block text-xs text-slate-300 mb-1">Spoken / Accent</label>
                <select
                  id="sel-word-color"
                  value={settings.caption_word_color}
                  onChange={(e) => onUpdateSetting('caption_word_color', e.target.value)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {WORD_COLOR_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="sel-base-color" className="block text-xs text-slate-300 mb-1">Base Colour</label>
                <select
                  id="sel-base-color"
                  value={settings.caption_base_color}
                  onChange={(e) => onUpdateSetting('caption_base_color', e.target.value)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {BASE_COLOR_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
            </div>
          </>
        )}
      </div>

      <div className="h-px bg-slate-800" />

      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold text-slate-300">Audio Equalizer & Mic</h2>
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              id="chk-audio-viz"
              type="checkbox"
              checked={settings.audio_viz_enabled}
              onChange={(e) => onUpdateSetting('audio_viz_enabled', e.target.checked)}
              className="accent-amber-500"
            />
            <span>Enable</span>
          </label>
        </div>

        {settings.audio_viz_enabled && (
          <>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label htmlFor="sel-viz-quadrant" className="block text-xs text-slate-300 mb-1">Quadrant</label>
                <select
                  id="sel-viz-quadrant"
                  value={settings.audio_viz_quadrant}
                  onChange={(e) => onUpdateSetting('audio_viz_quadrant', e.target.value as AudioVizQuadrantKey)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {AUDIO_VIZ_QUADRANT_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="sel-viz-style" className="block text-xs text-slate-300 mb-1">Bar Style</label>
                <select
                  id="sel-viz-style"
                  value={settings.audio_viz_style}
                  onChange={(e) => onUpdateSetting('audio_viz_style', e.target.value as AudioVizStyleKey)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {AUDIO_VIZ_STYLE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5 items-end">
              <div>
                <label htmlFor="sel-viz-color" className="block text-xs text-slate-300 mb-1">Bar Colour</label>
                <select
                  id="sel-viz-color"
                  value={settings.audio_viz_color}
                  onChange={(e) => onUpdateSetting('audio_viz_color', e.target.value)}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                >
                  {SIDE_COLOR_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer pb-2">
                <input
                  id="chk-viz-mic"
                  type="checkbox"
                  checked={settings.audio_viz_mic}
                  onChange={(e) => onUpdateSetting('audio_viz_mic', e.target.checked)}
                  className="accent-amber-500"
                />
                <span>Show Mic Symbol</span>
              </label>
            </div>
          </>
        )}
      </div>

      <div className="h-px bg-slate-800" />

      <div className="space-y-3">
        <h2 className="text-xs font-semibold text-slate-300">Filters & Visual Effects</h2>
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <div className="flex justify-between text-xs mb-1">
              <label htmlFor="sel-color-filter" className="text-slate-300">Color Filter</label>
              <span className="font-mono text-slate-500">{sources.color_filter}</span>
            </div>
            <select
              id="sel-color-filter"
              value={settings.color_filter}
              onChange={(e) => onUpdateSetting('color_filter', e.target.value as ColorFilterKey)}
              className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
            >
              {COLOR_FILTER_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </div>
          <div>
            <div className="flex justify-between text-xs mb-1">
              <label htmlFor="sel-visual-effect" className="text-slate-300">Effect</label>
              <span className="font-mono text-slate-500">{sources.visual_effect}</span>
            </div>
            <select
              id="sel-visual-effect"
              value={settings.visual_effect}
              onChange={(e) => onUpdateSetting('visual_effect', e.target.value as VisualEffectKey)}
              className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-2.5 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
            >
              {VISUAL_EFFECT_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </div>
        </div>
      </div>

      <div className="h-px bg-slate-800" />

      <label className="flex items-start gap-2.5 text-xs text-slate-300 cursor-pointer">
        <input
          type="checkbox"
          checked={silentTest}
          onChange={(e) => onSilentTestChange(e.target.checked)}
          className="mt-0.5 accent-amber-500"
        />
        <span>
          Use speech-paced silent test stub
          <span className="block text-slate-500 mt-0.5">
            Enables local rendering when Kokoro / Chatterbox weights are not installed.
          </span>
        </span>
      </label>
    </aside>
  );
};

