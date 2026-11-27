import React from 'react';
import { Play, Eye, CheckCircle2, AlertTriangle } from 'lucide-react';
import { estimateEntryDurationSec, computePredictedTotalSec, WidgetSettings } from '../utils/pipelineRules';

export interface ProbeReport {
  passed: boolean;
  video_path: string;
  width: number;
  height: number;
  r_frame_rate: string;
  avg_frame_rate: string;
  duration: number;
  predicted_duration: number;
  duration_diff: number;
  has_audio: boolean;
  audio_codec: string | null;
  file_size_bytes: number;
  frame_lumas: Record<string, number>;
  caption_pixels_found: number;
  karaoke_direction_ok: boolean | null;
  failures: string[];
}

export interface ProjectEntrySummary {
  index: number;
  image: string;
  text: string;
  animation: string;
  hold: number;
  voice?: string | null;
  caption?: string | null;
}

interface StudioStageProps {
  projectPath: string;
  projectName: string;
  entries: ProjectEntrySummary[];
  settings: WidgetSettings;
  previewUrl: string | null;
  previewLoading: boolean;
  onGeneratePreview: () => void;
  renderLoading: boolean;
  onRenderVideo: () => void;
  videoUrl: string | null;
  probe: ProbeReport | null;
  phaseTimings: Record<string, number> | null;
  renderLogs: string[];
  actionError: string | null;
  stageMode: 'preview' | 'video';
  onStageModeChange: (mode: 'preview' | 'video') => void;
  warnings: string[];
}

export const StudioStage: React.FC<StudioStageProps> = ({
  projectPath,
  projectName,
  entries,
  settings,
  previewUrl,
  previewLoading,
  onGeneratePreview,
  renderLoading,
  onRenderVideo,
  videoUrl,
  probe,
  phaseTimings,
  renderLogs,
  actionError,
  stageMode,
  onStageModeChange,
  warnings,
}) => {
  const estDurations = entries.map((e, i) =>
    estimateEntryDurationSec(e.text, e.hold, i === 0, settings.tts_speed),
  );
  const estTotal = computePredictedTotalSec(estDurations, settings.transition);

  const activeStyleLabel =
    settings.caption_style === 'side_stack'
      ? 'Side stack'
      : settings.caption_style === 'word_spotlight'
      ? 'Word spotlight'
      : settings.caption_style === 'kinetic_underline'
      ? 'Kinetic underline'
      : settings.caption_style === 'split_badge'
      ? 'Split badge'
      : settings.caption_style === 'typewriter_reveal'
      ? 'Typewriter reveal'
      : 'Bottom karaoke';

  return (
    <div className="flex-1 min-w-0 p-6 flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-100 tracking-tight text-balance">
            {projectName || 'Pipeline Workspace'}
          </h1>
          <p className="text-xs text-slate-400 mt-1 tabular-nums">
            {entries.length} scenes · Est. {estTotal.toFixed(1)}s · {settings.resolution} @ 30 fps · {activeStyleLabel}
            {settings.color_filter !== 'none' ? ` · ${settings.color_filter.replace(/_/g, ' ')}` : ''}
            {settings.visual_effect !== 'none' ? ` · ${settings.visual_effect.replace(/_/g, ' ')}` : ''}
            {settings.audio_viz_enabled ? ` · Viz (${settings.audio_viz_quadrant.replace('_', ' ')})` : ''}
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onGeneratePreview}
            disabled={previewLoading || entries.length === 0}
            className="inline-flex items-center gap-2 rounded-md border border-slate-700 bg-slate-800/80 px-4 py-2 text-xs font-medium text-slate-100 hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-50"
          >
            <Eye className="w-3.5 h-3.5 text-slate-300" />
            {previewLoading ? 'Generating Preview...' : 'Generate Preview'}
          </button>

          <button
            type="button"
            onClick={onRenderVideo}
            disabled={renderLoading || entries.length === 0}
            className="inline-flex items-center gap-2 rounded-md bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400 transition-colors whitespace-nowrap shrink-0 cursor-pointer disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5 fill-current" />
            {renderLoading ? 'Rendering MP4...' : 'Render Video'}
          </button>
        </div>
      </div>

      {actionError && (
        <div className="rounded-md border border-red-900/70 bg-red-950/40 px-4 py-3 text-xs text-red-200 flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
          <div className="break-words">{actionError}</div>
        </div>
      )}

      {warnings.length > 0 && (
        <div className="rounded-md border border-amber-900/60 bg-amber-950/30 px-4 py-2.5 text-xs text-amber-200 space-y-1">
          {warnings.map((w, i) => (
            <p key={i}>{w}</p>
          ))}
        </div>
      )}

      <div className="rounded-lg border border-slate-800 bg-[#111827] overflow-hidden">
        <div className="flex items-center justify-between px-4 py-2.5 border-b border-slate-800">
          <div className="flex items-center gap-1 p-0.5 rounded-md bg-[#0b0f17] border border-slate-800">
            <button
              type="button"
              onClick={() => onStageModeChange('preview')}
              className={`px-3 py-1 text-xs font-medium rounded transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                stageMode === 'preview' ? 'bg-slate-800 text-slate-100' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Caption Preview
            </button>
            <button
              type="button"
              onClick={() => onStageModeChange('video')}
              className={`px-3 py-1 text-xs font-medium rounded transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                stageMode === 'video' ? 'bg-slate-800 text-slate-100' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Rendered Output
            </button>
          </div>

          <span className="text-xs font-mono text-slate-400 tabular-nums">
            {stageMode === 'preview'
              ? 'output/preview_caption.png'
              : probe
              ? `${probe.width}x${probe.height} · ${probe.duration.toFixed(2)}s`
              : 'No render yet'}
          </span>
        </div>

        <div className="aspect-video w-full bg-[#070a10] flex items-center justify-center relative">
          {stageMode === 'preview' ? (
            previewUrl ? (
              <img
                src={previewUrl}
                alt="Caption style preview frame"
                referrerPolicy="no-referrer"
                className="w-full h-full object-contain"
              />
            ) : (
              <div className="text-center px-6">
                <p className="text-sm text-slate-300 font-medium">No caption preview generated yet</p>
                <p className="text-xs text-slate-500 mt-1">
                  Click Generate Preview to render the first frame with your selected ASS caption styling.
                </p>
              </div>
            )
          ) : videoUrl ? (
            <video
              key={videoUrl}
              src={videoUrl}
              controls
              onLoadedMetadata={(e) => {
                const vid = e.currentTarget;
                if (vid.duration > 1.2 && vid.currentTime < 0.1) {
                  vid.currentTime = 1.0;
                }
              }}
              className="w-full h-full object-contain bg-black"
            />
          ) : (
            <div className="text-center px-6">
              <p className="text-sm text-slate-300 font-medium">No rendered MP4 yet</p>
              <p className="text-xs text-slate-500 mt-1">
                Click Render Video to synthesize audio, animate scenes, burn captions, and verify the MP4.
              </p>
            </div>
          )}
        </div>
      </div>

      {probe && (
        <section className="rounded-lg border border-slate-800 bg-[#111827] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <CheckCircle2 className={`w-4 h-4 ${probe.passed ? 'text-emerald-400' : 'text-red-400'}`} />
              <h2 className="text-sm font-semibold text-slate-100">
                Final Verification Probe — {probe.passed ? 'PASS' : 'FAIL'}
              </h2>
            </div>
            <span className="text-xs font-mono text-slate-400 tabular-nums">
              {(probe.file_size_bytes / (1024 * 1024)).toFixed(2)} MB
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="border border-slate-800 rounded-md p-2.5 bg-[#0b0f17]">
              <div className="text-slate-400">Resolution & FPS</div>
              <div className="font-mono text-slate-100 mt-1 tabular-nums">
                {probe.width}×{probe.height} · {probe.r_frame_rate}
              </div>
            </div>
            <div className="border border-slate-800 rounded-md p-2.5 bg-[#0b0f17]">
              <div className="text-slate-400">Duration (vs Pred.)</div>
              <div className="font-mono text-slate-100 mt-1 tabular-nums">
                {probe.duration.toFixed(2)}s (Δ {probe.duration_diff.toFixed(3)}s)
              </div>
            </div>
            <div className="border border-slate-800 rounded-md p-2.5 bg-[#0b0f17]">
              <div className="text-slate-400">Audio & Captions</div>
              <div className="font-mono text-slate-100 mt-1 tabular-nums">
                {probe.audio_codec?.toUpperCase() || 'NONE'} · {probe.caption_pixels_found} px
              </div>
            </div>
            <div className="border border-slate-800 rounded-md p-2.5 bg-[#0b0f17]">
              <div className="text-slate-400">Luma (10/50/90%)</div>
              <div className="font-mono text-slate-100 mt-1 tabular-nums">
                {probe.frame_lumas['10%']} / {probe.frame_lumas['50%']} / {probe.frame_lumas['90%']}
              </div>
            </div>
          </div>

          {phaseTimings && (
            <div className="text-xs font-mono text-slate-400 tabular-nums">
              Phase timings: TTS {phaseTimings.tts_sec}s · Segments {phaseTimings.segments_sec}s · AudioPrep {phaseTimings.audio_prep_sec}s · Join+Mux {phaseTimings.join_burn_mux_sec}s · Total {phaseTimings.total_sec}s
            </div>
          )}
        </section>
      )}

      <section className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold text-slate-300">Scene Storyboard</h2>
          <span className="text-xs text-slate-500 tabular-nums">{entries.length} entries</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {entries.map((entry, idx) => {
            const imgRel = `${projectPath}/images/${entry.image}`.replace(/^\/+/, '');
            return (
              <div
                key={`${entry.image}-${idx}`}
                className="rounded-md border border-slate-800 bg-[#111827] overflow-hidden flex flex-col"
              >
                <div className="aspect-video bg-[#070a10] relative overflow-hidden">
                  <img
                    src={`/api/file?path=${encodeURIComponent(imgRel)}`}
                    alt={`Scene ${idx + 1}: ${entry.image}`}
                    referrerPolicy="no-referrer"
                    className="w-full h-full object-cover"
                  />
                </div>
                <div className="p-3 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between font-mono text-slate-400 tabular-nums">
                    <span>#{idx + 1} · {entry.image}</span>
                    <span>{estDurations[idx]?.toFixed(2)}s</span>
                  </div>
                  <p className="text-slate-200 line-clamp-2 leading-relaxed">
                    {entry.caption || entry.text || '(silent beat)'}
                  </p>
                  <div className="text-slate-500 font-mono truncate">
                    {entry.animation} · hold {entry.hold.toFixed(1)}s
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {renderLogs.length > 0 && (
        <section className="rounded-lg border border-slate-800 bg-[#111827] p-4">
          <h2 className="text-xs font-semibold text-slate-300 mb-2">Render Log</h2>
          <pre className="text-[11px] leading-5 font-mono text-slate-300 bg-[#0b0f17] border border-slate-800 rounded p-3 max-h-56 overflow-y-auto whitespace-pre-wrap">
            {renderLogs.join('\n')}
          </pre>
        </section>
      )}
    </div>
  );
};
