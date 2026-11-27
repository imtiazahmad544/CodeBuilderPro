import React, { useState } from 'react';
import { WidgetSettings } from '../utils/pipelineRules';

interface BatchItem {
  project_name: string;
  project_dir: string;
  status: string;
  reason: string;
  output_file: string | null;
  time_taken_sec: number;
}

interface BatchRunnerViewProps {
  settings: WidgetSettings;
  silentTest: boolean;
}

export const BatchRunnerView: React.FC<BatchRunnerViewProps> = ({ settings, silentTest }) => {
  const [mode, setMode] = useState<'sample_demo' | 'custom'>('sample_demo');
  const [parentDir, setParentDir] = useState('.batch_demo');
  const [dryRun, setDryRun] = useState(true);
  const [force, setForce] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<BatchItem[]>([]);
  const [totals, setTotals] = useState<Record<string, number> | null>(null);
  const [logs, setLogs] = useState<string[]>([]);

  const handleRun = async (runDry: boolean) => {
    setLoading(true);
    setError(null);
    setDryRun(runDry);
    try {
      const res = await fetch('/api/batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode,
          parentDir,
          dryRun: runDry,
          force,
          silentTest,
          widgetOverrides: settings,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || 'Batch runner failed.');
      } else {
        setItems(data.items || []);
        setTotals(data.totals || null);
        setLogs(data.logs || []);
      }
    } catch (err: any) {
      setError(err?.message || 'Batch request failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Batch Runner</h1>
          <p className="text-xs text-slate-400 mt-1">
            Validates all projects upfront, skips already-rendered projects with matching SHA-256 manifests, and renders the rest without aborting on bad projects.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => handleRun(true)}
            disabled={loading}
            className="rounded-md border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-medium text-slate-100 hover:bg-slate-700 transition-colors cursor-pointer disabled:opacity-50 whitespace-nowrap shrink-0"
          >
            {loading && dryRun ? 'Checking...' : 'Dry Run Plan'}
          </button>
          <button
            type="button"
            onClick={() => handleRun(false)}
            disabled={loading}
            className="rounded-md bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400 transition-colors cursor-pointer disabled:opacity-50 whitespace-nowrap shrink-0"
          >
            {loading && !dryRun ? 'Running Batch...' : 'Execute Batch'}
          </button>
        </div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-[#111827] p-4 grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
        <div>
          <label className="block text-slate-300 mb-1.5">Batch Source</label>
          <div className="flex gap-1 p-1 rounded-md bg-[#0b0f17] border border-slate-800">
            <button
              type="button"
              onClick={() => setMode('sample_demo')}
              className={`flex-1 py-1.5 rounded text-xs font-medium cursor-pointer whitespace-nowrap ${
                mode === 'sample_demo' ? 'bg-slate-800 text-slate-100' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Demo Batch Folder
            </button>
            <button
              type="button"
              onClick={() => setMode('custom')}
              className={`flex-1 py-1.5 rounded text-xs font-medium cursor-pointer whitespace-nowrap ${
                mode === 'custom' ? 'bg-slate-800 text-slate-100' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Custom Folder
            </button>
          </div>
        </div>

        <div>
          <label htmlFor="batch-parent-input" className="block text-slate-300 mb-1.5">
            Parent Directory
          </label>
          <input
            id="batch-parent-input"
            type="text"
            value={mode === 'sample_demo' ? '.batch_demo' : parentDir}
            disabled={mode === 'sample_demo'}
            onChange={(e) => setParentDir(e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 font-mono text-slate-100 disabled:opacity-60 focus:border-amber-500 focus:outline-none"
          />
        </div>

        <div className="flex items-end pb-2">
          <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={force}
              onChange={(e) => setForce(e.target.checked)}
              className="accent-amber-500"
            />
            <span>Force re-render valid projects (--force)</span>
          </label>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-red-900/70 bg-red-950/30 px-4 py-3 text-xs text-red-200">
          {error}
        </div>
      )}

      {totals && (
        <div
          className={`grid grid-cols-2 gap-3 text-xs ${
            Object.keys(totals).length >= 6 ? 'sm:grid-cols-3 lg:grid-cols-6' : 'sm:grid-cols-5'
          }`}
        >
          {Object.entries(totals).map(([k, v]) => (
            <div key={k} className="rounded-md border border-slate-800 bg-[#111827] p-3">
              <div className="text-slate-400 capitalize">{k.replace('_', ' ')}</div>
              <div className="text-lg font-mono font-semibold text-slate-100 mt-1 tabular-nums">{v}</div>
            </div>
          ))}
        </div>
      )}

      <div className="rounded-lg border border-slate-800 bg-[#111827] overflow-hidden">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 text-slate-400 bg-[#0b0f17]">
            <tr>
              <th className="px-4 py-2.5 font-medium">Project</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 font-medium text-right">Time</th>
              <th className="px-4 py-2.5 font-medium">Output / Reason</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {items.length === 0 ? (
              <tr>
                <td colSpan={4} className="px-4 py-8 text-center text-slate-400">
                  Run a Dry Run Plan or Execute Batch to inspect project validation and render results.
                </td>
              </tr>
            ) : (
              items.map((item) => (
                <tr key={item.project_name} className="hover:bg-slate-800/30">
                  <td className="px-4 py-3 font-mono text-slate-100">{item.project_name}</td>
                  <td className="px-4 py-3 font-mono">
                    <span
                      className={
                        item.status === 'RENDERED'
                          ? 'text-emerald-400'
                          : item.status === 'SKIPPED' || item.status === 'VALID_NOT_RENDERED'
                          ? 'text-amber-300'
                          : 'text-red-400'
                      }
                    >
                      {item.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right font-mono tabular-nums text-slate-300">
                    {item.time_taken_sec.toFixed(1)}s
                  </td>
                  <td className="px-4 py-3 text-slate-300 break-words">
                    {item.output_file || item.reason}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {logs.length > 0 && (
        <section className="rounded-lg border border-slate-800 bg-[#111827] p-4">
          <h2 className="text-xs font-semibold text-slate-300 mb-2">Batch Log</h2>
          <pre className="text-[11px] leading-5 font-mono text-slate-300 bg-[#0b0f17] border border-slate-800 rounded p-3 max-h-56 overflow-y-auto whitespace-pre-wrap">
            {logs.join('\n')}
          </pre>
        </section>
      )}
    </div>
  );
};
