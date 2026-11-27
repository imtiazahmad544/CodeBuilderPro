import React, { useState, useEffect } from 'react';
import { PRESET_LIST, ScriptEntryInput, validateScriptEntries } from '../utils/pipelineRules';

interface ScriptEditorProps {
  projectPath: string;
  projectName: string;
  language: string;
  imageNames: string[];
  initialEntries: ScriptEntryInput[];
  onSaved: () => void;
}

export const ScriptEditor: React.FC<ScriptEditorProps> = ({
  projectPath,
  projectName,
  language,
  imageNames,
  initialEntries,
  onSaved,
}) => {
  const [name, setName] = useState(projectName);
  const [lang, setLang] = useState(language);
  const [entries, setEntries] = useState<ScriptEntryInput[]>(initialEntries);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; msg: string } | null>(null);

  useEffect(() => {
    setName(projectName);
    setLang(language);
    setEntries(initialEntries);
  }, [projectName, language, initialEntries]);

  const localErrors = validateScriptEntries(entries, imageNames);

  const updateEntry = (idx: number, patch: Partial<ScriptEntryInput>) => {
    setEntries((prev) => prev.map((e, i) => (i === idx ? { ...e, ...patch } : e)));
    setFeedback(null);
  };

  const handleSave = async () => {
    if (localErrors.length > 0) {
      setFeedback({ ok: false, msg: localErrors[0] });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const payloadEntries = entries.map((e) => {
        const clean: Record<string, unknown> = {
          image: e.image,
          text: e.text,
          animation: e.animation || 'auto',
          hold: Number(e.hold ?? 0),
        };
        if (e.voice && e.voice.trim()) clean.voice = e.voice.trim();
        if (e.caption && e.caption.trim()) clean.caption = e.caption.trim();
        return clean;
      });
      const res = await fetch('/api/project/save-script', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projectPath,
          script: { project: name, language: lang, entries: payloadEntries },
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.valid) {
        setFeedback({ ok: false, msg: data.error || 'Validation failed on save.' });
      } else {
        setFeedback({ ok: true, msg: 'Saved script.json and validated cleanly.' });
        onSaved();
      }
    } catch (err: any) {
      setFeedback({ ok: false, msg: err?.message || 'Failed to save script.json.' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Script & Animation Editor</h1>
          <p className="text-xs text-slate-400 mt-1">
            Edits write directly to <span className="font-mono">{projectPath}/script.json</span> and validate against <span className="font-mono">images/</span>.
          </p>
        </div>
        <button
          type="button"
          onClick={handleSave}
          disabled={saving || localErrors.length > 0}
          className="rounded-md bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400 transition-colors cursor-pointer disabled:opacity-50 whitespace-nowrap shrink-0"
        >
          {saving ? 'Saving...' : 'Save script.json'}
        </button>
      </div>

      {feedback && (
        <div
          className={`rounded-md border px-4 py-2.5 text-xs ${
            feedback.ok
              ? 'border-emerald-900/70 bg-emerald-950/30 text-emerald-300'
              : 'border-red-900/70 bg-red-950/30 text-red-300'
          }`}
        >
          {feedback.msg}
        </div>
      )}

      {localErrors.length > 0 && (
        <div className="rounded-md border border-red-900/70 bg-red-950/30 px-4 py-3 text-xs text-red-200 space-y-1">
          {localErrors.map((err, i) => (
            <p key={i}>{err}</p>
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 rounded-lg border border-slate-800 bg-[#111827] p-4">
        <div>
          <label htmlFor="script-project-name" className="block text-xs text-slate-300 mb-1">
            Project Title
          </label>
          <input
            id="script-project-name"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="script-language" className="block text-xs text-slate-300 mb-1">
            Language Code
          </label>
          <input
            id="script-language"
            type="text"
            value={lang}
            onChange={(e) => setLang(e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs font-mono text-slate-100 focus:border-amber-500 focus:outline-none"
          />
        </div>
      </div>

      <div className="space-y-4">
        {entries.map((entry, idx) => (
          <div
            key={`${entry.image}-${idx}`}
            className="rounded-lg border border-slate-800 bg-[#111827] p-4 space-y-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs font-mono font-semibold text-slate-200 tabular-nums">
                Entry #{idx + 1} · {entry.image}
              </span>
              <div className="flex flex-wrap items-center gap-3">
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <span>Preset</span>
                  <select
                    value={entry.animation || 'auto'}
                    onChange={(e) => updateEntry(idx, { animation: e.target.value })}
                    className="rounded border border-slate-700 bg-[#0b0f17] px-2.5 py-1.5 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                  >
                    {PRESET_LIST.map((preset) => (
                      <option key={preset} value={preset}>{preset}</option>
                    ))}
                  </select>
                </label>

                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <span>Hold (s)</span>
                  <input
                    type="number"
                    min={0}
                    max={3}
                    step={0.1}
                    value={entry.hold ?? 0}
                    onChange={(e) => updateEntry(idx, { hold: parseFloat(e.target.value) || 0 })}
                    className="w-20 rounded border border-slate-700 bg-[#0b0f17] px-2 py-1.5 text-xs font-mono tabular-nums text-slate-100 focus:border-amber-500 focus:outline-none"
                  />
                </label>
              </div>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Narration Text</label>
              <textarea
                rows={2}
                value={entry.text}
                onChange={(e) => updateEntry(idx, { text: e.target.value })}
                className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-2 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Caption Override (optional)</label>
                <input
                  type="text"
                  value={entry.caption || ''}
                  placeholder="Leave blank to match narration text"
                  onChange={(e) => updateEntry(idx, { caption: e.target.value || null })}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-1.5 text-xs text-slate-100 focus:border-amber-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Per-Scene Voice Override (optional)</label>
                <input
                  type="text"
                  value={entry.voice || ''}
                  placeholder="Uses video voice dropdown by default"
                  onChange={(e) => updateEntry(idx, { voice: e.target.value || null })}
                  className="w-full rounded-md border border-slate-700 bg-[#0b0f17] px-3 py-1.5 text-xs font-mono text-slate-100 focus:border-amber-500 focus:outline-none"
                />
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
