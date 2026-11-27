# Image-to-Video GPU Pipeline (SPEC v1.4)

Turns a folder of still images plus a per-image voiceover script (`script.json`) into a narrated, animated MP4 video with dynamic ASS karaoke or 3-line side-stack captions, running on **Google Colab (T4 GPU)** or **local Python 3.12/3.13**.

---

## What's new in v3.0.0

- **Reference voices (24, not 28):** `ref_voices/` holds 24 studio voices
  (2 male + 2 female, 15 s @ 24 kHz mono PCM16 per language) across 6
  languages — german, russian, japanese, korean, italian, spanish
  (indexed in `ref_voices/manifest.json`). They appear automatically in
  the Chatterbox voice dropdown (Cell 2) as e.g. "German · Female —
  Tanja (15s ref)". **Correction:** the source zip listed 28 voices, but
  the 4 French files (`female_denise`, `female_vivienne`, `male_henri`,
  `male_remy`) were 0-byte placeholders — they are not in this tree, and
  the manifest + tests were corrected to 24.
- **Install fix (Python 3.13):** Cell 1 installs through
  `image2video/install.py` — constraints-pinned torch stack, `--no-deps`,
  and `--ignore-requires-python` on Python ≥ 3.13 (approach adapted from
  the Shorts pipeline's installer). Colab now runs Python
  3.13, and a plain `pip install kokoro` (or `--no-deps` alone) cannot
  install kokoro there (Requires-Python < 3.13, proven by pip dry-run).
  The install ends with probes for Kokoro, Chatterbox and the Google API
  client, plus a torch-unchanged check.
- **Publishing + scheduling:** Cells 7–9 upload to YouTube (Private by
  default, channel check first, never uploads twice — see
  `output/publish_manifest.json`). Cell 10 schedules a publish (Private
  + YouTube `publishAt`, recorded in `schedule.json` under the
  Image2Video Drive root). Scheduling is separate from the Shorts
  pipeline's own schedule — the two never share a file.
- **Web UI launch:** Cell 11 (or `python3 scripts/launch_web_ui.py`)
  starts the Vite + Express Studio on port 3000 and prints the public
  Colab URL. Node/npm are required for the UI only, never for renders.
- **Colab CLI route:** `scripts/colab_cli_run.sh` + `scripts/cli_drive.py`
  + `docs/COLAB_CLI.md` run a render headlessly from your terminal
  (google-colab-cli 0.8.0, Linux/macOS only) — no notebook UI.
- **Unified notebook:** `UNIFIED.ipynb` is one notebook for both this
  project and the Shorts pipeline, with a PROJECT selector and strictly
  isolated storage + scheduling per project. It contains NO Shorts code —
  that project keeps its own zip; only the notebook is shared.
- **Sample output note:** the source zip's `sample_project/output/` had a
  finished render's audio, segment MP4s and `captions.srt`, but the final
  MP4, `captions.ass`, preview and `render_manifest.json` were 0-byte
  files (the source render never finished the join step). The 0-byte
  files were dropped; the real ones are kept. Re-render the sample to
  get a finished MP4.

---

## 1. Quick Start — Google Colab or Local

### Google Colab (`pipeline.ipynb`)
1. Open `pipeline.ipynb` in Google Colab and choose **Runtime -> Change runtime type -> T4 GPU** (Colab currently uses Python 3.13).
2. Run **Cell 1 (Setup)** — detects Colab vs local environment, optionally mounts Google Drive, installs safe deps from `requirements.txt`, then installs Kokoro/Chatterbox + publishing libraries through `image2video/install.py` (works on Python 3.13 — never plain `pip install kokoro`), provisions **15 Google Fonts** (`Anton`, `Bebas Neue`, `Oswald Bold`, `Barlow Condensed ExtraBold`, `Archivo Black`, `Montserrat Bold`, `Poppins Bold/ExtraBold`, `Kanit ExtraBold`, `Chakra Petch Bold`, `Bangers`, `Lilita One`, `Righteous`, `Titan One`, `Playfair Display Black`) into `assets/fonts/`, and checks `nvidia-smi` / `h264_nvenc` / `scale_cuda`.
3. Run **Cell 2 (Project + Settings)** — set your project folder path and pick Resolution (`2K` QHD 2560x1440 default), TTS Engine (`Kokoro` / `Chatterbox Multilingual`), engine-specific Voice, Animation Mode, Transition, and Caption Style.
4. Run **Cell 3 (Preview Captions)** — generates `<project>/output/preview_caption.png` using the exact shared `CaptionStyle`.
5. Run **Cell 4 (Render)** — synthesizes per-entry audio, builds ASS/SRT captions, animates all segments in parallel, joins + burns + muxes audio at `-16 LUFS` AAC 192k, and runs the final verification probe.
6. Run **Cell 5 (Verify + Download)** — prints the full probe report and provides a download link.
7. Optional **Cell 6 (Batch Runner)** — validates a folder of projects upfront, skips already-rendered projects, and renders the rest.
8. Optional **Cells 7–9 (Publish)** — upload the rendered video to YouTube (Private by default; Cell 7 checks the channel first, nothing uploads there; Cells 8–9 default to dry run).
9. Optional **Cell 10 (Schedule)** — upload as Private with a YouTube `publishAt` time, recorded in `schedule.json` under the Image2Video Drive root.
10. Optional **Cell 11 (Web UI)** — starts Image2Video Studio on port 3000 and prints the public Colab URL (needs Node/npm).

### Headless (Colab CLI, no notebook UI)
See `docs/COLAB_CLI.md`. From a Linux/macOS terminal:
```bash
./scripts/colab_cli_run.sh --project /content/drive/MyDrive/Image2video/projects/my_video --voice ref_voices/german/female_tanja.wav
```
It provisions a T4 session, mounts Drive, renders via `scripts/cli_drive.py`, downloads the MP4 and stops the session.

### Local CLI
```bash
# Single project render (full TTS)
python -m image2video.render --project sample_project

# Single project render using silent speech-paced test stub (no GPU/TTS weights required)
python -m image2video.render --project sample_project --silent-test

# Batch run (dry run plan first, then render)
python -m image2video.batch --projects /path/to/ImageVideos --dry-run
python -m image2video.batch --projects /path/to/ImageVideos
```

---

## 2. Project Folder Layout

```
MyProject/
├── images/
│   ├── 1.jpg
│   ├── 2.png
│   ├── 3.webp         # Any of: jpg, jpeg, png, webp, bmp, tif, tiff (sorted numerically)
│   └── ...
├── script.json        # REQUIRED
├── config.json        # OPTIONAL fallback (notebook widgets always take precedence)
├── voice_ref.wav      # OPTIONAL 5-15s clean reference speech for Chatterbox voice prompt (or pick any of the 24 15s presets in ref_voices/)
└── output/
    ├── MyProject_2K_30fps.mp4
    ├── captions.ass
    ├── captions.srt
    ├── preview_caption.png
    ├── render_manifest.json
    └── render.log
```

Pre-generated studio reference voices (2 Male + 2 Female, 15s @ 24kHz mono PCM16 per language) live in `ref_voices/` across `german`, `russian`, `japanese`, `korean`, `italian`, and `spanish` (indexed in `ref_voices/manifest.json`).

---

## 3. Writing `script.json`

```json
{
  "project": "Self-Sabotage — Part 1",
  "language": "en",
  "entries": [
    {
      "image": "1.jpg",
      "text": "You've probably done this. You build the project, then you delete it.",
      "animation": "zoom_in",
      "hold": 0.0
    },
    {
      "image": "2.png",
      "text": "You start the habit, then you quit.",
      "animation": "slide_from_left",
      "hold": 0.5,
      "voice": "af_heart",
      "caption": "START THE HABIT, THEN QUIT."
    }
  ]
}
```

- **`animation` presets (all 15):** `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `pan_up`, `pan_down`, `zoom_in_top_left`, `zoom_in_top_right`, `zoom_in_bottom_left`, `zoom_in_bottom_right`, `slide_from_left`, `slide_from_right`, `slide_from_top`, `slide_from_bottom`, `kenburns_diag`, or `auto`.
- **`hold`:** extra silence after narration (`0.0` to `3.0` s).
- **`caption`:** optional on-screen override. When `caption` differs from `text`, word timings are estimated by character-length weight across the narration audio duration (approximate).
- **Duration formula:** `D = max(1.0, D_audio) + hold + gap` (`gap = 0` for first entry, else `gap_sec` default `0.15s`).

---

## 4. Settings & Caption Reference

- **Precedence (strict):** `Notebook widget > config.json > built-in default`.
- **Resolutions (16:9 @ 30 fps):** `720p` (1280x720), `1080p` (1920x1080), `2K` (**QHD 2560x1440**, default), `4K` (3840x2160).
- **Caption font size formula:** `font_size = round(frame_height * 0.09)` (9% of frame height, scaled linearly across resolutions; ALL CAPS bold, max 4 words per line).
- **Word timing precision:** Kokoro uses per-token timestamps when exposed by the installed version; otherwise (and for Chatterbox / caption overrides), word durations are distributed proportionally by character count across `D_audio` (close for steady narration, not sample-perfect).

---

## 5. Resume Behaviour

- **Single project:** Re-running Render reuses cached TTS WAVs (`output/audio/entry_NN.wav`) when text, voice, speed, and engine are unchanged, and reuses completed video segments (`output/segments/seg_NN.mp4`) when image, preset, duration, and resolution match. Use `--force-tts` to re-synthesize audio.
- **Batch runner:** Projects are skipped only when the output MP4 exists, passes the full §7.6 probe, `output/render_manifest.json` matches the SHA-256 fingerprint of all inputs + settings, and no input file is newer than the MP4. Use `--force` to bypass skip checks.

---

## 6. Running Tests

```bash
python3 -m unittest discover -s tests -v
# or with pytest:
pytest -v tests/
```

---

## 7. Open-Source Dependencies & Commercial Licensing

| Component | Licence | Notes |
|---|---|---|
| `ffmpeg` / `ffprobe` | LGPL / GPL | System binary on Colab & Ubuntu |
| `kokoro` (`kokoro==0.9.4`) | Apache-2.0 | Open weights & library; requires Python < 3.13 |
| `chatterbox-tts` (`0.1.6`) | MIT | Multilingual TTS |
| `Pillow` | HPND (MIT-style) | Image processing & caption preview |
| `numpy`, `ipywidgets`, `pytest` | BSD-3-Clause / MIT | Numeric, notebook widgets, testing |
| Google Fonts (15 display & sans faces in `assets/fonts/`) | SIL Open Font License 1.1 | Commercial-safe (`Anton`, `Bebas Neue`, `Oswald`, `Barlow Condensed`, `Archivo Black`, `Montserrat`, `Poppins`, `Kanit`, `Chakra Petch`, `Bangers`, `Lilita One`, `Righteous`, `Titan One`, `Playfair Display`) |
| `DejaVu Sans` / `Liberation Sans` | Bitstream Vera / SIL OFL | Pre-installed system fallback fonts |
