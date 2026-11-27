import express from 'express';
import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';

const execFileAsync = promisify(execFile);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WORKSPACE_ROOT = __dirname;

const app = express();
app.use(express.json({ limit: '5mb' }));

function resolveSafeProjectPath(rawPath: string | undefined): string {
  const relOrAbs = (rawPath || 'sample_project').trim();
  const resolved = path.isAbsolute(relOrAbs)
    ? path.resolve(relOrAbs)
    : path.resolve(WORKSPACE_ROOT, relOrAbs);
  const rel = path.relative(WORKSPACE_ROOT, resolved);
  if (rel.startsWith('..') || path.isAbsolute(rel)) {
    throw new Error('Project path must remain inside the workspace root.');
  }
  return resolved;
}

async function runPythonJson(script: string, args: string[] = []): Promise<any> {
  const { stdout, stderr } = await execFileAsync('python3', ['-c', script, ...args], {
    cwd: WORKSPACE_ROOT,
    maxBuffer: 10 * 1024 * 1024,
    env: { ...process.env, PYTHONPATH: WORKSPACE_ROOT },
  });
  const lines = stdout.trim().split('\n');
  const lastLine = lines[lines.length - 1] || '{}';
  try {
    return JSON.parse(lastLine);
  } catch {
    throw new Error(stderr || stdout || 'Python helper returned invalid JSON');
  }
}

app.get('/api/env', async (_req, res) => {
  try {
    const pyScript = `
import json, shutil, sys
from pathlib import Path
from image2video.animate import detect_gpu_capabilities
from image2video.captions import resolve_available_fonts, DEFAULT_FONTS_DIR
from image2video.tts import check_engine_imports, discover_ref_voices

gpu = detect_gpu_capabilities()
fonts = resolve_available_fonts(DEFAULT_FONTS_DIR)
engines = check_engine_imports()
ref_voices = discover_ref_voices()
print(json.dumps({
  "python_version": sys.version.split()[0],
  "ffmpeg_path": shutil.which("ffmpeg"),
  "gpu_name": gpu.gpu_name,
  "has_nvidia_gpu": gpu.has_nvidia_gpu,
  "has_nvenc": gpu.has_nvenc,
  "has_scale_cuda": gpu.has_scale_cuda,
  "fallback_reasons": gpu.fallback_reasons,
  "available_fonts": list(fonts.keys()),
  "engines": engines,
  "ref_voices": ref_voices,
}))
`;
    const data = await runPythonJson(pyScript);
    res.json(data);
  } catch (err: any) {
    res.status(500).json({ error: err?.message || 'Environment inspection failed' });
  }
});

app.get('/api/project', async (req, res) => {
  try {
    const projectPath = resolveSafeProjectPath(req.query.path as string | undefined);
    const pyScript = `
import json, sys
from pathlib import Path
from image2video.project import load_and_validate_project, ProjectValidationError

pdir = Path(sys.argv[1])
try:
    proj = load_and_validate_project(pdir)
    raw_script = json.loads(proj.script_path.read_text(encoding="utf-8"))
    raw_cfg = json.loads(proj.config_path.read_text(encoding="utf-8")) if proj.config_path else {}
    print(json.dumps({
        "valid": True,
        "project_dir": str(proj.project_dir),
        "project_name": proj.project_name,
        "language": proj.language,
        "has_voice_ref": bool(proj.voice_ref_path and proj.voice_ref_path.exists()),
        "images": [{"index": im.index, "name": im.path.name, "width": im.width, "height": im.height} for im in proj.images],
        "skipped_files": proj.skipped_files,
        "entries": [
            {
                "index": e.index,
                "image": e.image,
                "text": e.text,
                "animation": e.animation,
                "hold": e.hold,
                "voice": e.voice,
                "caption": e.caption,
                "is_silent_beat": e.is_silent_beat,
            }
            for e in proj.entries
        ],
        "config_json": raw_cfg,
        "resolved_config": proj.config.to_dict(),
        "setting_sources": proj.setting_sources,
        "warnings": proj.warnings,
        "raw_script": raw_script,
    }))
except Exception as exc:
    print(json.dumps({"valid": False, "project_dir": str(pdir), "error": str(exc)}))
`;
    const data = await runPythonJson(pyScript, [projectPath]);
    res.json(data);
  } catch (err: any) {
    res.status(400).json({ valid: false, error: err?.message || 'Invalid project path' });
  }
});

app.post('/api/project/save-script', async (req, res) => {
  try {
    const projectPath = resolveSafeProjectPath(req.body?.projectPath);
    const scriptObj = req.body?.script;
    if (!scriptObj || typeof scriptObj !== 'object' || !Array.isArray(scriptObj.entries)) {
      res.status(400).json({ error: 'Invalid script payload: missing entries array.' });
      return;
    }
    const scriptFile = path.join(projectPath, 'script.json');
    fs.writeFileSync(scriptFile, JSON.stringify(scriptObj, null, 2) + '\n', 'utf-8');

    const pyScript = `
import json, sys
from pathlib import Path
from image2video.project import load_and_validate_project

pdir = Path(sys.argv[1])
try:
    proj = load_and_validate_project(pdir)
    print(json.dumps({"valid": True, "warnings": proj.warnings, "entry_count": len(proj.entries)}))
except Exception as exc:
    print(json.dumps({"valid": False, "error": str(exc)}))
`;
    const result = await runPythonJson(pyScript, [projectPath]);
    res.json(result);
  } catch (err: any) {
    res.status(400).json({ error: err?.message || 'Failed saving script.json' });
  }
});

app.post('/api/preview', async (req, res) => {
  try {
    const projectPath = resolveSafeProjectPath(req.body?.projectPath);
    const overridesJson = JSON.stringify(req.body?.widgetOverrides || {});
    const pyScript = `
import json, sys
from pathlib import Path
from image2video.project import load_and_validate_project
from image2video.captions import preview_caption, DEFAULT_FONTS_DIR

pdir = Path(sys.argv[1])
overrides = json.loads(sys.argv[2])
proj = load_and_validate_project(pdir, widget_overrides=overrides)
out_png = proj.project_dir / "output" / "preview_caption.png"
preview_caption(
    first_image_path=proj.images[0].path,
    cfg=proj.config,
    out_png=out_png,
    fonts_dir=DEFAULT_FONTS_DIR,
)
print(json.dumps({
    "ok": True,
    "preview_path": str(out_png),
    "resolution": proj.config.resolution,
    "caption_style": proj.config.caption_style,
    "resolved_config": proj.config.to_dict(),
    "setting_sources": proj.setting_sources,
}))
`;
    const data = await runPythonJson(pyScript, [projectPath, overridesJson]);
    const relPath = path.relative(WORKSPACE_ROOT, data.preview_path).split(path.sep).join('/');
    res.json({
      ...data,
      previewUrl: `/api/file?path=${encodeURIComponent(relPath)}&t=${Date.now()}`,
    });
  } catch (err: any) {
    res.status(400).json({ error: err?.message || 'Preview generation failed' });
  }
});

app.post('/api/render', async (req, res) => {
  try {
    const projectPath = resolveSafeProjectPath(req.body?.projectPath);
    const overridesJson = JSON.stringify(req.body?.widgetOverrides || {});
    const silentTest = Boolean(req.body?.silentTest);
    const forceTts = Boolean(req.body?.forceTts);

    const pyScript = `
import json, sys
from pathlib import Path
from image2video.render import render_project

pdir = Path(sys.argv[1])
overrides = json.loads(sys.argv[2])
silent_test = sys.argv[3] == "1"
force_tts = sys.argv[4] == "1"
logs = []
outcome = render_project(
    project_dir=pdir,
    widget_overrides=overrides,
    force_tts=force_tts,
    silent_test=silent_test,
    log_cb=lambda line: logs.append(line),
)
print(json.dumps({
    "ok": True,
    "output_video": str(outcome.output_video),
    "manifest_path": str(outcome.manifest_path),
    "ass_path": str(outcome.ass_path),
    "srt_path": str(outcome.srt_path),
    "predicted_duration": outcome.predicted_duration,
    "phase_timings": outcome.phase_timings,
    "presets_used": outcome.presets_used,
    "probe": outcome.probe.to_dict(),
    "logs": logs,
}))
`;
    const data = await runPythonJson(pyScript, [
      projectPath,
      overridesJson,
      silentTest ? '1' : '0',
      forceTts ? '1' : '0',
    ]);
    const relVideo = path.relative(WORKSPACE_ROOT, data.output_video).split(path.sep).join('/');
    res.json({
      ...data,
      videoUrl: `/api/file?path=${encodeURIComponent(relVideo)}&t=${Date.now()}`,
    });
  } catch (err: any) {
    res.status(400).json({ error: err?.message || 'Render failed' });
  }
});

app.post('/api/batch', async (req, res) => {
  try {
    const mode = req.body?.mode || 'sample_demo';
    const dryRun = Boolean(req.body?.dryRun);
    const force = Boolean(req.body?.force);
    const silentTest = req.body?.silentTest !== false;
    const overridesJson = JSON.stringify(req.body?.widgetOverrides || {});

    let targetParent = '';
    if (mode === 'sample_demo') {
      // Provision a clean workspace-local demo batch folder with 3 sample states if requested
      const demoBatchRoot = path.join(WORKSPACE_ROOT, '.batch_demo');
      fs.mkdirSync(demoBatchRoot, { recursive: true });
      const sampleSrc = path.join(WORKSPACE_ROOT, 'sample_project');

      const p1 = path.join(demoBatchRoot, '01_alpha_intro');
      const p2 = path.join(demoBatchRoot, '02_beta_invalid');
      if (!fs.existsSync(p1)) {
        fs.cpSync(sampleSrc, p1, { recursive: true });
        if (fs.existsSync(path.join(p1, 'output'))) {
          fs.rmSync(path.join(p1, 'output'), { recursive: true, force: true });
        }
      }
      if (!fs.existsSync(p2)) {
        fs.cpSync(sampleSrc, p2, { recursive: true });
        const img2 = path.join(p2, 'images', '2.png');
        if (fs.existsSync(img2)) fs.unlinkSync(img2);
      }
      targetParent = demoBatchRoot;
    } else {
      targetParent = resolveSafeProjectPath(req.body?.parentDir);
    }

    const pyScript = `
import json, sys
from dataclasses import asdict
from image2video.batch import run_batch

parent = sys.argv[1]
overrides = json.loads(sys.argv[2])
dry_run = sys.argv[3] == "1"
force = sys.argv[4] == "1"
silent_test = sys.argv[5] == "1"
logs = []
summary = run_batch(
    parent_dir=parent,
    widget_overrides=overrides,
    force=force,
    dry_run=dry_run,
    silent_test=silent_test,
    log_cb=lambda m: logs.append(m),
)
print(json.dumps({
    "ok": True,
    "parent_dir": parent,
    "totals": summary.totals,
    "items": [asdict(i) for i in summary.items],
    "report_json": str(summary.report_json) if summary.report_json else None,
    "report_csv": str(summary.report_csv) if summary.report_csv else None,
    "logs": logs,
}))
`;
    const data = await runPythonJson(pyScript, [
      targetParent,
      overridesJson,
      dryRun ? '1' : '0',
      force ? '1' : '0',
      silentTest ? '1' : '0',
    ]);
    res.json(data);
  } catch (err: any) {
    res.status(400).json({ error: err?.message || 'Batch run failed' });
  }
});

app.get('/api/notebook', (_req, res) => {
  try {
    const nbPath = path.join(WORKSPACE_ROOT, 'pipeline.ipynb');
    const raw = fs.readFileSync(nbPath, 'utf-8');
    const parsed = JSON.parse(raw);
    res.json({
      filename: 'pipeline.ipynb',
      cellCount: Array.isArray(parsed.cells) ? parsed.cells.length : 0,
      cells: (parsed.cells || []).map((c: any, idx: number) => ({
        index: idx + 1,
        id: c.id || `cell-${idx + 1}`,
        cell_type: c.cell_type,
        source: Array.isArray(c.source) ? c.source.join('') : String(c.source || ''),
      })),
    });
  } catch (err: any) {
    res.status(500).json({ error: err?.message || 'Failed reading pipeline.ipynb' });
  }
});

app.get('/api/notebook/download', (_req, res) => {
  const nbPath = path.join(WORKSPACE_ROOT, 'pipeline.ipynb');
  if (!fs.existsSync(nbPath)) {
    res.status(404).json({ error: 'pipeline.ipynb not found' });
    return;
  }
  res.download(nbPath, 'pipeline.ipynb');
});

app.get('/api/file', (req, res) => {
  try {
    const rel = String(req.query.path || '');
    const resolved = path.resolve(WORKSPACE_ROOT, rel);
    const check = path.relative(WORKSPACE_ROOT, resolved);
    if (check.startsWith('..') || path.isAbsolute(check) || !fs.existsSync(resolved)) {
      res.status(404).json({ error: 'File not found' });
      return;
    }
    res.sendFile(resolved);
  } catch {
    res.status(404).json({ error: 'File not found' });
  }
});

async function startServer() {
  const PORT = 3000;
  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    app.use(express.static(path.join(WORKSPACE_ROOT, 'dist')));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(WORKSPACE_ROOT, 'dist', 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`Image2Video Studio listening on http://localhost:${PORT}`);
  });
}

startServer();
