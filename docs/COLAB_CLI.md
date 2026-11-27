# Colab CLI route — headless runs without the notebook UI

Two ways to run this pipeline on Colab: the notebook (`pipeline.ipynb`,
or the unified `UNIFIED.ipynb`) and the command line below. Both use the
same package, the same Drive roots and the same publish/schedule code —
pick the notebook when you want widgets, the CLI when you want a repeatable
headless run from your own terminal.

## The tool

[google-colab-cli](https://pypi.org/project/google-colab-cli/) 0.8.0
(Apache-2.0, official). It provisions a Colab VM from your terminal,
runs local scripts on it, mounts Drive, and downloads results back.

- **Linux and macOS only.** It does NOT run on Windows — on a Windows PC
  run it from **WSL2**.
- Install: `pip install google-colab-cli` (or `uv tool install google-colab-cli`).
- First run opens a browser for Colab auth. Auth strategy:
  `--auth oauth2|adc`; OAuth client config defaults to
  `~/.colab-cli-oauth-config.json`. Sessions are recorded in
  `~/.config/colab-cli/sessions.json`.
- Colab usage is billed in compute units — check `colab usage` before a
  long batch, and `colab pay` to manage the subscription.
- Commands used here (from the official 0.8.0 README — `colab <cmd> --help`
  is the authority if flags change):
  `colab new -s NAME --gpu T4`, `colab sessions`, `colab status`,
  `colab drivemount`, `colab exec -s NAME -f FILE`,
  `colab download -s NAME REMOTE LOCAL`, `colab stop -s NAME`,
  `colab run --gpu T4 SCRIPT [ARGS...]`.

## The session route (what scripts/colab_cli_run.sh does)

```bash
./scripts/colab_cli_run.sh --project /content/drive/MyDrive/Image2video/projects/my_video \
    --voice ref_voices/german/female_tanja.wav --resolution 720p
```

Step by step, the script:

1. **Checks for `colab`** (installs it with pip when missing) and that
   the OS is Linux/macOS.
2. **Provisions a session** — `colab new -s i2v --gpu T4` — or reuses
   session `i2v` when it already exists (`colab sessions`).
3. **Mounts Drive** — `colab drivemount -s i2v` (default mount
   `/content/drive`). This is how the VM sees the v3 tree, the projects
   and the YouTube token.
4. **Sends the config** into the session kernel (`colab exec -s i2v -f`
   a generated env file). Environment variables persist across `colab exec`
   calls in the same session because the session keeps one kernel alive.
5. **Renders** — `colab exec -s i2v -f scripts/cli_drive.py`. The driver
   installs deps (notebook Cell 1's `install_all`), renders the project
   with the same `render_project()` call Cell 4 uses, probes the MP4 and
   prints `OUTPUT_MP4=<path>`. With `--publish` it also uploads
   (dry run unless `--live`); with `--publish-at <ISO>` it schedules
   instead (Private + publishAt, recorded in `schedule.json`).
6. **Downloads** the MP4 to `./i2v-output/` (`--download-dir` to change it).
7. **Stops the session** (`colab stop -s i2v`), unless `--no-stop`.

Prerequisites on Drive before the first run:

- The v3 tree extracted at
  `/content/drive/MyDrive/Image2video/image-to-video-pipeline-v3`
  (upload the v3 zip there and extract it), or pass `--repo <path>`.
- The project folder (`images/` + `script.json`) on Drive, passed with
  `--project` (an absolute VM path, e.g. under `/content/drive/...`).
- For publishing: the channel's `youtube_token.json` at
  `/content/drive/MyDrive/Image2video/youtube_token.json`.

Useful flags: `--silent-test` (renders with the silent TTS stub — no voice
weights, verifies the render path), `--gpu L4` (faster than T4),
`--session NAME` (a second parallel session), `--no-stop` (keep the VM
and inspect it with `colab ssh -s i2v` or `colab exec`).

## The one-shot route (`colab run`)

`colab run --gpu T4 SCRIPT [ARGS...]` provisions a fresh VM, runs a local
script with forwarded arguments, and tears the VM down when it finishes
(`--keep` preserves it). It is the right tool for a **self-contained**
script that needs no repo on the VM — e.g. a probe:

```bash
colab run --gpu T4 scripts/probe_only.py --project <path>
```

It is **not** the route for a render job: `colab run` has no upload step,
so the package, the ref voices and the project would not be on the VM.
Render jobs use the session route above (Drive supplies the files).

## What is NOT live-tested

Nothing in this document was run end-to-end on a real Colab VM from the
sandbox — the commands follow the official 0.8.0 README and the package's
own CLI surface (`python3 -m image2video.render --help`). Known unknowns
until the first live run:

- Whether `colab drivemount` completes without an interactive browser
  confirmation on a headless machine (first-run auth opens a browser).
- Whether `os.environ` set by one `colab exec` call is visible to the
  next one (the session model says one kernel per session, so it should
  be — if it is not, the fallback is to bake the config into a generated
  driver file instead of env vars).
- Whether the T4 session's pip install of Kokoro on Python 3.13 behaves
  exactly like the notebook Cell 1 probe (same `install_all`, same flags).
- Compute-unit cost of a render session (`colab usage` before/after).

If any step fails, run the failing `colab` command with `--help` and
compare — the CLI is the authority, not this doc.
