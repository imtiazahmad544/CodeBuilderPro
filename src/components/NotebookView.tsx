import React, { useEffect, useState } from 'react';
import { Download } from 'lucide-react';

interface NotebookCell {
  index: number;
  id: string;
  cell_type: string;
  source: string;
}

export const NotebookView: React.FC = () => {
  const [cells, setCells] = useState<NotebookCell[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch('/api/notebook')
      .then((r) => r.json())
      .then((data) => {
        if (data.error) setError(data.error);
        else setCells(data.cells || []);
      })
      .catch((err) => setError(err?.message || 'Could not load pipeline.ipynb'))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Colab & Local Notebook (pipeline.ipynb)</h1>
          <p className="text-xs text-slate-400 mt-1">
            Six-cell workflow for Google Colab T4 GPU (Python 3.12) or local Jupyter, plus matching CLI entry points.
          </p>
        </div>
        <a
          href="/api/notebook/download"
          download="pipeline.ipynb"
          className="inline-flex items-center gap-2 rounded-md bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400 transition-colors whitespace-nowrap shrink-0"
        >
          <Download className="w-3.5 h-3.5" />
          Download pipeline.ipynb
        </a>
      </div>

      <div className="rounded-lg border border-slate-800 bg-[#111827] p-4 space-y-2.5 text-xs">
        <h2 className="font-semibold text-slate-200">CLI & Test Commands</h2>
        <pre className="font-mono text-[11px] leading-5 bg-[#0b0f17] border border-slate-800 rounded p-3 text-slate-300 overflow-x-auto">
{`# Render a single project (Kokoro / Chatterbox)
python -m image2video.render --project sample_project

# Render locally with speech-paced silent test stub
python -m image2video.render --project sample_project --silent-test

# Batch runner (dry-run plan, then execute)
python -m image2video.batch --projects /path/to/ImageVideos --dry-run
python -m image2video.batch --projects /path/to/ImageVideos

# Run full unit & end-to-end test suite
python3 -m unittest discover -s tests -v`}
        </pre>
      </div>

      {loading ? (
        <div className="text-xs text-slate-400">Loading pipeline.ipynb cells...</div>
      ) : error ? (
        <div className="rounded-md border border-red-900/70 bg-red-950/30 p-4 text-xs text-red-300">{error}</div>
      ) : (
        <div className="space-y-4">
          {cells.map((cell) => (
            <div key={cell.id} className="rounded-lg border border-slate-800 bg-[#111827] overflow-hidden">
              <div className="px-4 py-2 border-b border-slate-800 bg-[#0b0f17] flex items-center justify-between text-xs font-mono text-slate-400 tabular-nums">
                <span>Cell {cell.index} · {cell.id}</span>
                <span>{cell.cell_type}</span>
              </div>
              <pre className="p-4 text-[11px] leading-5 font-mono text-slate-200 overflow-x-auto whitespace-pre-wrap">
                {cell.source}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
