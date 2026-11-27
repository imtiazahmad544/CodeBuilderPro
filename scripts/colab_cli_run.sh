#!/usr/bin/env bash
# Headless Image2Video runs on Colab via google-colab-cli (0.8.0).
# No notebook UI: provision a T4 session, mount Drive, render one project
# with scripts/cli_drive.py, download the MP4, optionally stop the session.
#
#   ./scripts/colab_cli_run.sh --project <project-folder-on-Drive> [--live] [--publish] [--publish-at 2030-06-01T12:00:00Z] [--voice ref_voices/german/female_tanja.wav] [--resolution 720p] [--silent-test] [--no-stop] [--download-dir DIR]
#
# Requirements: Linux or macOS (the CLI does NOT support Windows — on a
# Windows PC run this from WSL2), Python 3.10+, a Google account with
# Colab access. First run opens a browser for Colab auth.
#
# The v3 tree must already be extracted under
# /content/drive/MyDrive/Image2video/image-to-video-pipeline-v3 on the
# Drive account the session mounts (upload + extract the v3 zip there
# first), OR pass --repo with a path that exists on the VM.
#
# Publishing defaults to DRY RUN: --publish only prints what would upload.
# Add --live to actually upload. --publish-at schedules instead.
#
# NOT live-tested end-to-end from the sandbox: the commands below follow
# the official google-colab-cli 0.8.0 README. If `colab` changes its
# flags, `colab <command> --help` is the authority.
set -euo pipefail

SESSION="${I2V_SESSION:-i2v}"
GPU="${I2V_GPU:-T4}"
PROJECT=""
REPO=""
VOICE=""
RESOLUTION=""
PUBLISH_AT=""
TITLE=""
LIVE=0
PUBLISH=0
SILENT_TEST=0
NO_STOP=0
DOWNLOAD_DIR="${I2V_DOWNLOAD_DIR:-./i2v-output}"

usage() {
  echo "Usage: $0 --project <project-folder-on-Drive> [--live] [--publish] [--publish-at ISO] [--voice VOICE] [--resolution 720p|1080p|2K|4K] [--silent-test] [--no-stop] [--download-dir DIR] [--session NAME] [--gpu T4] [--repo PATH]"
  echo "See docs/COLAB_CLI.md for the full route."
  exit "${1:-0}"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --project) PROJECT="$2"; shift 2 ;;
    --repo) REPO="$2"; shift 2 ;;
    --voice) VOICE="$2"; shift 2 ;;
    --resolution) RESOLUTION="$2"; shift 2 ;;
    --publish-at) PUBLISH_AT="$2"; shift 2 ;;
    --title) TITLE="$2"; shift 2 ;;
    --session) SESSION="$2"; shift 2 ;;
    --gpu) GPU="$2"; shift 2 ;;
    --download-dir) DOWNLOAD_DIR="$2"; shift 2 ;;
    --live) LIVE=1; shift ;;
    --publish) PUBLISH=1; shift ;;
    --silent-test) SILENT_TEST=1; shift ;;
    --no-stop) NO_STOP=1; shift ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown option: $1" >&2; usage 1 ;;
  esac
done

[ -n "$PROJECT" ] || { echo "ERROR: --project is required." >&2; usage 1; }

case "$(uname -s)" in
  Linux|Darwin) ;;
  *) echo "ERROR: google-colab-cli supports Linux and macOS only (not Windows). Run this from WSL2." >&2; exit 1 ;;
esac

if ! command -v colab >/dev/null 2>&1; then
  echo "Installing google-colab-cli ..."
  pip install -q google-colab-cli
fi
echo "colab: $(colab version 2>/dev/null || echo installed)"

# 1. Session (reuse it when it already exists).
if colab sessions 2>/dev/null | grep -q "^\s*${SESSION}\b\| ${SESSION} "; then
  echo "Reusing session ${SESSION}."
else
  echo "Provisioning session ${SESSION} (GPU ${GPU}) ..."
  colab new -s "${SESSION}" --gpu "${GPU}"
fi

# 2. Drive mount (needed for the v3 tree + projects + token).
colab drivemount -s "${SESSION}" || echo "NOTE: drivemount returned non-zero; the driver will retry the mount."

# 3. Config into the session kernel (env persists across `colab exec`
#    calls in the same session because the kernel stays alive).
ENV_FILE="$(mktemp /tmp/i2v_env_XXXXXX.py)"
python3 - "$ENV_FILE" "$PROJECT" "$REPO" "$VOICE" "$RESOLUTION" "$PUBLISH_AT" "$TITLE" "$LIVE" "$PUBLISH" "$SILENT_TEST" <<'PYEOF'
import json, sys
_, out, project, repo, voice, res, pub_at, title, live, publish, silent = sys.argv
vals = {
    "I2V_PROJECT": project,
    "I2V_REPO": repo,
    "I2V_VOICE": voice,
    "I2V_RESOLUTION": res,
    "I2V_PUBLISH_AT": pub_at,
    "I2V_TITLE": title,
    "I2V_PUBLISH": "1" if publish == "1" else "0",
    "I2V_DRY_RUN": "0" if live == "1" else "1",
    "I2V_SILENT_TEST": "1" if silent == "1" else "0",
}
with open(out, "w", encoding="utf-8") as fh:
    fh.write("import os\n")
    fh.write(f"os.environ.update({json.dumps(vals)})\n")
    fh.write("print('I2V config set on VM kernel')\n")
PYEOF
colab exec -s "${SESSION}" -f "${ENV_FILE}"
rm -f "${ENV_FILE}"

# 4. Render (and optionally publish/schedule) on the VM.
SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
colab exec -s "${SESSION}" -f "${SCRIPT_DIR}/scripts/cli_drive.py" | tee /tmp/i2v_exec.log
MP4="$(grep -m1 '^OUTPUT_MP4=' /tmp/i2v_exec.log | cut -d= -f2- || true)"

# 5. Download the rendered video.
if [ -n "${MP4:-}" ]; then
  mkdir -p "${DOWNLOAD_DIR}"
  echo "Downloading ${MP4} ..."
  colab download -s "${SESSION}" "${MP4}" "${DOWNLOAD_DIR}/$(basename "${MP4}")" \
    && echo "Saved to ${DOWNLOAD_DIR}/$(basename "${MP4}")"
else
  echo "WARNING: no OUTPUT_MP4 line in the exec output — check /tmp/i2v_exec.log; nothing downloaded."
fi

# 6. Stop the session unless asked to keep it.
if [ "${NO_STOP}" -eq 0 ]; then
  colab stop -s "${SESSION}"
else
  echo "Session ${SESSION} left running (--no-stop). Stop it with: colab stop -s ${SESSION}"
fi
