import { useCallback, useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { ControlRail } from './components/ControlRail';
import { ProbeReport, ProjectEntrySummary, StudioStage } from './components/StudioStage';
import { ScriptEditor } from './components/ScriptEditor';
import { BatchRunnerView } from './components/BatchRunnerView';
import { NotebookView } from './components/NotebookView';
import {
  DEFAULT_WIDGET_SETTINGS,
  RefVoiceInfo,
  WidgetSettings,
  resolveSettingPrecedence,
} from './utils/pipelineRules';

type NavTab = 'studio' | 'script' | 'batch' | 'notebook';

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('studio');
  const [projectPath, setProjectPath] = useState('sample_project');
  const [projectLoading, setProjectLoading] = useState(false);
  const [projectValid, setProjectValid] = useState<boolean | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [projectName, setProjectName] = useState('Sample — Three Beats');
  const [language, setLanguage] = useState('en');
  const [hasVoiceRef, setHasVoiceRef] = useState(false);
  const [entries, setEntries] = useState<ProjectEntrySummary[]>([]);
  const [imageNames, setImageNames] = useState<string[]>([]);
  const [configJson, setConfigJson] = useState<Partial<WidgetSettings>>({});
  const [warnings, setWarnings] = useState<string[]>([]);
  const [availableFonts, setAvailableFonts] = useState<string[]>([]);
  const [refVoices, setRefVoices] = useState<RefVoiceInfo[]>([]);

  // Widget overrides start with 720p only if user changes or empty to respect config.json,
  // or keep explicit user widget edits; initially empty so config.json + defaults show transparently!
  const [widgetOverrides, setWidgetOverrides] = useState<Partial<WidgetSettings>>({});
  const [silentTest, setSilentTest] = useState(true);

  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [renderLoading, setRenderLoading] = useState(false);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [probe, setProbe] = useState<ProbeReport | null>(null);
  const [phaseTimings, setPhaseTimings] = useState<Record<string, number> | null>(null);
  const [renderLogs, setRenderLogs] = useState<string[]>([]);
  const [actionError, setActionError] = useState<string | null>(null);
  const [stageMode, setStageMode] = useState<'preview' | 'video'>('preview');

  const { resolved: effectiveSettings, sources } = resolveSettingPrecedence(
    widgetOverrides,
    configJson,
  );

  const loadEnvironment = useCallback(async () => {
    try {
      const res = await fetch('/api/env');
      const data = await res.json();
      if (Array.isArray(data.available_fonts)) {
        setAvailableFonts(data.available_fonts);
      }
      if (Array.isArray(data.ref_voices)) {
        setRefVoices(data.ref_voices);
      }
      const kokoroOk = data.engines?.kokoro?.available;
      const chatterboxOk = data.engines?.chatterbox?.available;
      if (kokoroOk || chatterboxOk) {
        setSilentTest(false);
      }
    } catch {
      // ignore initial env probe errors
    }
  }, []);

  const loadProject = useCallback(async (targetPath: string) => {
    setProjectLoading(true);
    setActionError(null);
    try {
      const res = await fetch(`/api/project?path=${encodeURIComponent(targetPath)}`);
      const data = await res.json();
      if (!data.valid) {
        setProjectValid(false);
        setProjectError(data.error || 'Project validation failed');
        setEntries([]);
        setImageNames([]);
        setWarnings([]);
      } else {
        setProjectValid(true);
        setProjectError(null);
        setProjectName(data.project_name);
        setLanguage(data.language || 'en');
        setHasVoiceRef(Boolean(data.has_voice_ref));
        setEntries(data.entries || []);
        setImageNames((data.images || []).map((i: any) => i.name));
        setConfigJson(data.config_json || {});
        setWarnings(data.warnings || []);
      }
    } catch (err: any) {
      setProjectValid(false);
      setProjectError(err?.message || 'Failed loading project');
    } finally {
      setProjectLoading(false);
    }
  }, []);

  useEffect(() => {
    loadEnvironment();
    loadProject('sample_project');
  }, [loadEnvironment, loadProject]);

  const handleUpdateSetting = <K extends keyof WidgetSettings>(key: K, value: WidgetSettings[K]) => {
    setWidgetOverrides((prev) => ({ ...prev, [key]: value }));
  };

  const handleResetWidgets = () => {
    setWidgetOverrides({ ...DEFAULT_WIDGET_SETTINGS });
  };

  const handleGeneratePreview = async () => {
    setPreviewLoading(true);
    setActionError(null);
    try {
      const res = await fetch('/api/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projectPath,
          widgetOverrides: effectiveSettings,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        setActionError(data.error || 'Preview generation failed.');
      } else {
        setPreviewUrl(data.previewUrl);
        setStageMode('preview');
      }
    } catch (err: any) {
      setActionError(err?.message || 'Preview generation request failed.');
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleRenderVideo = async () => {
    setRenderLoading(true);
    setActionError(null);
    try {
      const res = await fetch('/api/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projectPath,
          widgetOverrides: effectiveSettings,
          silentTest,
          forceTts: false,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        setActionError(data.error || 'Render failed.');
      } else {
        setVideoUrl(data.videoUrl);
        setProbe(data.probe);
        setPhaseTimings(data.phase_timings || null);
        setRenderLogs(data.logs || []);
        setStageMode('video');
      }
    } catch (err: any) {
      setActionError(err?.message || 'Render request failed.');
    } finally {
      setRenderLoading(false);
    }
  };

  const projectSummary = `${entries.length} scenes · ${imageNames.length} images`;

  return (
    <div className="min-h-screen bg-[#0b0f17] text-slate-100 flex flex-col">
      <header className="border-b border-slate-800 bg-[#111827] px-6 py-3.5 flex items-center justify-between gap-8">
        <a
          href="/"
          className="text-base font-bold tracking-tight text-slate-100 whitespace-nowrap shrink-0"
        >
          Image2Video Studio
        </a>

        <nav className="flex items-center gap-6 text-xs font-medium" aria-label="Primary">
          <button
            type="button"
            onClick={() => setActiveTab('studio')}
            className={`whitespace-nowrap shrink-0 cursor-pointer transition-colors pb-0.5 border-b-2 ${
              activeTab === 'studio'
                ? 'text-slate-100 border-amber-500'
                : 'text-slate-400 border-transparent hover:text-slate-200'
            }`}
          >
            Studio
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('script')}
            className={`whitespace-nowrap shrink-0 cursor-pointer transition-colors pb-0.5 border-b-2 ${
              activeTab === 'script'
                ? 'text-slate-100 border-amber-500'
                : 'text-slate-400 border-transparent hover:text-slate-200'
            }`}
          >
            Script Editor
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('batch')}
            className={`whitespace-nowrap shrink-0 cursor-pointer transition-colors pb-0.5 border-b-2 ${
              activeTab === 'batch'
                ? 'text-slate-100 border-amber-500'
                : 'text-slate-400 border-transparent hover:text-slate-200'
            }`}
          >
            Batch Runner
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('notebook')}
            className={`whitespace-nowrap shrink-0 cursor-pointer transition-colors pb-0.5 border-b-2 ${
              activeTab === 'notebook'
                ? 'text-slate-100 border-amber-500'
                : 'text-slate-400 border-transparent hover:text-slate-200'
            }`}
          >
            Notebook & CLI
          </button>
        </nav>

        <div className="shrink-0">
          <a
            href="/api/notebook/download"
            download="pipeline.ipynb"
            className="inline-flex items-center gap-1.5 rounded-md bg-slate-800 border border-slate-700 px-3.5 py-2 text-xs font-medium text-slate-100 hover:bg-slate-700 transition-colors whitespace-nowrap shrink-0"
          >
            <Download className="w-3.5 h-3.5" />
            Download Notebook
          </a>
        </div>
      </header>

      <main className="flex-1 flex flex-col">
        {activeTab === 'studio' && (
          <div className="flex-1 flex flex-col lg:flex-row">
            <ControlRail
              projectPath={projectPath}
              onProjectPathChange={setProjectPath}
              onReloadProject={() => loadProject(projectPath)}
              projectLoading={projectLoading}
              projectValid={projectValid}
              projectError={projectError}
              projectSummary={projectSummary}
              hasVoiceRef={hasVoiceRef}
              availableFonts={availableFonts}
              refVoices={refVoices}
              settings={effectiveSettings}
              sources={sources}
              onUpdateSetting={handleUpdateSetting}
              onResetWidgets={handleResetWidgets}
              silentTest={silentTest}
              onSilentTestChange={setSilentTest}
            />
            <StudioStage
              projectPath={projectPath}
              projectName={projectName}
              entries={entries}
              settings={effectiveSettings}
              previewUrl={previewUrl}
              previewLoading={previewLoading}
              onGeneratePreview={handleGeneratePreview}
              renderLoading={renderLoading}
              onRenderVideo={handleRenderVideo}
              videoUrl={videoUrl}
              probe={probe}
              phaseTimings={phaseTimings}
              renderLogs={renderLogs}
              actionError={actionError}
              stageMode={stageMode}
              onStageModeChange={setStageMode}
              warnings={warnings}
            />
          </div>
        )}

        {activeTab === 'script' && (
          <ScriptEditor
            projectPath={projectPath}
            projectName={projectName}
            language={language}
            imageNames={imageNames}
            initialEntries={entries}
            onSaved={() => loadProject(projectPath)}
          />
        )}

        {activeTab === 'batch' && (
          <BatchRunnerView settings={effectiveSettings} silentTest={silentTest} />
        )}

        {activeTab === 'notebook' && <NotebookView />}
      </main>
    </div>
  );
}
