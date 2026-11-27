#!/usr/bin/env python3
"""Headless driver: render (and optionally publish/schedule) one
Image2Video project on a Colab VM, without opening the notebook.

Run on the VM via google-colab-cli, e.g. from scripts/colab_cli_run.sh:
    colab exec -s i2v -f scripts/cli_drive.py

Configuration comes from environment variables (set on the VM kernel by
colab_cli_run.sh before this file runs; they persist across `colab exec`
calls in the same session because the session keeps one kernel alive):

    I2V_REPO        Path to the extracted v3 tree (default: first existing
                    of /content/drive/MyDrive/Image2video/
                    image-to-video-pipeline-v3, /content/
                    image-to-video-pipeline-v3, the current directory)
    I2V_PROJECT     Project folder to render (REQUIRED, e.g. a folder
                    under /content/drive/MyDrive/Image2video/projects)
    I2V_RESOLUTION  720p | 1080p | 2K | 4K (default: project's config)
    I2V_TTS_ENGINE  kokoro | chatterbox (default: project's config)
    I2V_VOICE       Voice id — for Chatterbox this may be a ref voice,
                    e.g. ref_voices/german/female_tanja.wav
    I2V_TTS_SPEED   Narration speed multiplier (default: project's config)
    I2V_SILENT_TEST 1 = silent TTS stub (no voice weights; verifies the
                    render path without downloading TTS models)
    I2V_SKIP_INSTALL 1 = skip the install step (Cell 1 already ran)
    I2V_PUBLISH    1 = also upload the rendered MP4 to YouTube
    I2V_PUBLISH_AT ISO time to schedule instead of publishing now
                    (e.g. 2030-06-01T12:00:00Z; uploads Private + publishAt)
    I2V_TOKEN       Token file for publishing (default:
                    /content/drive/MyDrive/Image2video/youtube_token.json)
    I2V_DRY_RUN     1 = print what would upload, do not upload (default 1)
    I2V_TITLE       Video title override (default: project name)

Prints OUTPUT_MP4=<path> on success so the caller can download it.
NOT live-tested end-to-end on Colab from the sandbox.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _fail(msg: str) -> "SystemExit":
    print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(2)


def _resolve_repo() -> Path:
    cands = [
        _env("I2V_REPO"),
        "/content/drive/MyDrive/Image2video/image-to-video-pipeline-v3",
        "/content/image-to-video-pipeline-v3",
        str(Path.cwd()),
    ]
    for cand in cands:
        if cand and (Path(cand) / "image2video").exists():
            return Path(cand)
    _fail("v3 tree not found. Set I2V_REPO to the extracted "
          "image-to-video-pipeline-v3 folder, or upload + extract the v3 "
          "zip under /content/drive/MyDrive/Image2video/ first.")


def main() -> int:
    project = _env("I2V_PROJECT")
    if not project:
        _fail("I2V_PROJECT is not set — point it at a project folder "
              "(images/ + script.json).")

    # 1. Drive mount (no-op when already mounted; the CLI's `colab
    #    drivemount` normally does this before this file runs).
    if not Path("/content/drive/MyDrive").exists():
        try:
            from google.colab import drive  # type: ignore
            drive.mount("/content/drive")
        except Exception as exc:
            print(f"NOTE: Drive mount failed ({exc}); continuing with "
                  "local paths only.")

    repo = _resolve_repo()
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    print(f"Repo: {repo}")

    # 2. Install (same as notebook Cell 1).
    if _env("I2V_SKIP_INSTALL") != "1":
        from image2video.install import install_all, install_requirements
        cache = "/content/pip-cache"
        install_requirements(repo / "requirements.txt", cache)
        install_all(cache, chatterbox=True, kokoro=True)

    # 3. Render (same call as notebook Cell 4).
    from image2video.render import render_project
    from image2video.probe import probe_video
    from image2video.project import load_and_validate_project

    overrides: dict = {}
    if _env("I2V_RESOLUTION"):
        overrides["resolution"] = _env("I2V_RESOLUTION")
    if _env("I2V_TTS_ENGINE"):
        overrides["tts_engine"] = _env("I2V_TTS_ENGINE")
    if _env("I2V_VOICE"):
        overrides["voice"] = _env("I2V_VOICE")
    if _env("I2V_TTS_SPEED"):
        try:
            overrides["tts_speed"] = float(_env("I2V_TTS_SPEED"))
        except ValueError:
            _fail(f"I2V_TTS_SPEED={_env('I2V_TTS_SPEED')!r} is not a number.")

    outcome = render_project(
        project_dir=project,
        widget_overrides=overrides,
        silent_test=_env("I2V_SILENT_TEST") == "1",
        fonts_dir=repo / "assets" / "fonts",
    )
    mp4 = Path(outcome.output_video)
    print(f"\nRendered MP4: {mp4}")

    proj = load_and_validate_project(project, widget_overrides=overrides)
    probe_res = probe_video(mp4, proj.config,
                            predicted_duration=outcome.predicted_duration or 1.0)
    print(probe_res.format_report())
    print(f"OUTPUT_MP4={mp4}")

    # 4. Optional publish / schedule (same calls as notebook Cells 8/10).
    if _env("I2V_PUBLISH") == "1":
        from image2video.publish import (
            build_youtube_service,
            check_channel,
            publish_one,
            schedule_one,
        )
        token = _env("I2V_TOKEN",
                     "/content/drive/MyDrive/Image2video/youtube_token.json")
        service = build_youtube_service(token)
        chan = check_channel(service)
        print(f"Uploads will go to: {chan['title']} "
              f"(channel id {chan['channel_id']})")
        dry_run = _env("I2V_DRY_RUN", "1") != "0"
        publish_at = _env("I2V_PUBLISH_AT")
        if publish_at:
            sched = "/content/drive/MyDrive/Image2video/schedule.json"
            result = schedule_one(
                project, service, publish_at, sched,
                title=_env("I2V_TITLE") or None,
                dry_run=dry_run, widget_overrides=overrides)
        else:
            result = publish_one(
                project, service,
                title=_env("I2V_TITLE") or None,
                dry_run=dry_run, widget_overrides=overrides)
        print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
