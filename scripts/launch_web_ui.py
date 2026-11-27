#!/usr/bin/env python3
"""Launch the Image2Video Studio web UI (Vite + Express) on this machine.

- Checks node + npm exist; installs dependencies once (npm install) when
  node_modules/ is missing.
- Starts `npm run dev` (tsx server.ts — Vite in middleware mode) in the
  background on port 3000, waits until the port answers, then prints the
  local URL and, on Colab, the public proxy URL.
- Writes its PID to .webui.pid and logs to .webui.log in the repo root.
  `launch_web_ui.py --stop` kills the running server.

NOT live-tested on Colab from the sandbox: the Colab proxy-URL step uses
google.colab.output.eval_js, which only exists inside a Colab runtime.
If the URL does not open, read .webui.log for the error.

Usage:
    python3 scripts/launch_web_ui.py [--port 3000] [--stop]
"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PID_FILE = REPO_ROOT / ".webui.pid"
LOG_FILE = REPO_ROOT / ".webui.log"
NPM_LOG = REPO_ROOT / ".npm-install.log"
DEFAULT_PORT = 3000


def _run_tee(cmd: list[str], cwd: Path, log_path: Path) -> int:
    """Run cmd, streaming its output to stdout AND to log_path.
    Returns the exit code. The log is what to paste when the install
    fails — the cell output scrolls past, the file does not."""
    with open(log_path, "wb") as log_fh:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                bufsize=1)
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            log_fh.write(line.encode("utf-8", errors="replace"))
            log_fh.flush()
        proc.wait()
        return proc.returncode


def _tail(path: Path, n: int = 30) -> str:
    try:
        lines = path.read_text(encoding="utf-8",
                               errors="replace").splitlines()
    except OSError:
        return "(log file not readable)"
    return "\n".join(lines[-n:])


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def _colab_public_url(port: int) -> str | None:
    """Public URL for a port on this Colab runtime, or None if not Colab."""
    try:
        from google.colab.output import eval_js  # type: ignore
        url = eval_js(f"google.colab.kernel.proxyPort({port})")
        return str(url) if url else None
    except Exception:
        return None


def _stop() -> int:
    if not PID_FILE.exists():
        print("No .webui.pid — no server started by this script.")
        return 0
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
    except ValueError:
        PID_FILE.unlink(missing_ok=True)
        print("Stale .webui.pid removed.")
        return 0
    try:
        os.kill(pid, signal.SIGTERM)
        print(f"Stopped web UI server (pid {pid}).")
    except ProcessLookupError:
        print(f"Server pid {pid} was already gone.")
    PID_FILE.unlink(missing_ok=True)
    return 0


def _start(port: int) -> int:
    if shutil.which("node") is None or shutil.which("npm") is None:
        print("ERROR: node/npm not found on this machine.")
        print("On Colab, install Node first (e.g. via nvm or apt), then "
              "run this script again. The notebook render path does not "
              "need Node — only the web UI does.")
        return 1
    node_ver = subprocess.run(["node", "--version"], capture_output=True,
                              text=True).stdout.strip()
    npm_ver = subprocess.run(["npm", "--version"], capture_output=True,
                             text=True).stdout.strip()
    print(f"node {node_ver} | npm {npm_ver}")
    try:
        major = int(node_ver.lstrip("v").split(".")[0])
    except ValueError:
        major = 0
    if major < 20:
        print("ERROR: this web UI needs Node 20+ (Vite 8 requires "
              "Node >= 20.19). The bundled Node here is too old.")
        print("Install Node 22 first, e.g.:")
        print("  curl -fsSL https://deb.nodesource.com/setup_22.x "
              "| sudo -E bash -")
        print("  sudo apt-get install -y nodejs")
        print("then run this script again.")
        return 1
    if _port_open(port):
        print(f"Port {port} already answers — a server may already be "
              "running. Open http://localhost:3000 or run with --stop "
              "first.")
        public = _colab_public_url(port)
        if public:
            print(f"Public URL (Colab): {public}")
        return 0
    if not (REPO_ROOT / "node_modules").exists():
        print("node_modules/ missing — running npm install (once, may "
              "take a few minutes)...")
        r = _run_tee(["npm", "install", "--no-audit", "--no-fund"],
                     REPO_ROOT, NPM_LOG)
        if r != 0:
            print("ERROR: npm install failed. Last lines of "
                  f"{NPM_LOG} (paste these if you report it):")
            print(_tail(NPM_LOG))
            return r
    log_fh = open(LOG_FILE, "ab")
    proc = subprocess.Popen(
        ["npm", "run", "dev"],
        cwd=REPO_ROOT, stdout=log_fh, stderr=subprocess.STDOUT,
        start_new_session=True)
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    print(f"Starting Image2Video Studio (pid {proc.pid}, log {LOG_FILE})...")
    for _ in range(60):
        if proc.poll() is not None:
            print("ERROR: the dev server exited early. Last log lines:")
            try:
                tail = LOG_FILE.read_text(encoding="utf-8",
                                          errors="replace").splitlines()[-20:]
                print("\n".join(tail))
            except OSError:
                pass
            return 1
        if _port_open(port):
            break
        time.sleep(1)
    else:
        print(f"Timed out waiting for port {port}. Check {LOG_FILE}.")
        return 1
    print(f"Web UI is up: http://localhost:{port}")
    public = _colab_public_url(port)
    if public:
        print(f"Public URL (Colab — open this in your browser): {public}")
    else:
        print("Not on Colab (no proxy URL available) — open the "
              "localhost URL above from this machine.")
    print("Stop it later with: python3 scripts/launch_web_ui.py --stop")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Launch Image2Video Studio.")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--stop", action="store_true",
                    help="Stop the server started by this script.")
    args = ap.parse_args(argv)
    if args.stop:
        return _stop()
    return _start(args.port)


if __name__ == "__main__":
    sys.exit(main())
