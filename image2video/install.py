"""Install Kokoro + Chatterbox (+ the YouTube publishing libraries) on Colab
without touching torch — and on Python 3.13, where plain pip fails.

Two traps, both proven in this repo's history (see notebook Cell 1 notes):

1. TORCH CLOBBER. A plain ``pip install kokoro`` or ``pip install
   chatterbox-tts`` tries to replace Colab's preinstalled torch (Chatterbox
   0.1.6 hard-pins ``torch==2.6.0`` / ``torchaudio==2.6.0`` /
   ``numpy<1.26.0``; Kokoro pulls ``torch`` too). Fix, adapted from the Shorts pipeline's installer: every pip call runs with a
   constraints file pinning torch/torchvision/torchaudio/numpy to the
   versions already on the runtime, and each TTS package is installed with
   ``--no-deps`` first, then only its non-torch requirements.

2. PYTHON 3.13. Colab now runs Python 3.13. Kokoro <=0.9.4 declares
   ``Requires-Python <3.13`` and so does its phonemizer ``misaki>=0.9.4``.
   Proven 2026-11-27 (pip dry-run against Python 3.13): ``--no-deps``
   alone does NOT bypass this — pip still refuses ("No matching
   distribution found for kokoro==0.9.4"). The ``install_all`` route
   therefore does NOT install Kokoro on 3.13 as recorded. The working
   flag is ``--ignore-requires-python`` (same dry-run: "Would install
   kokoro-0.9.4" and "Would install misaki-0.9.4"). Chatterbox 0.1.6
   declares ``Requires-Python >=3.10`` (no cap), so it needs no ignore
   flag — only the constraints file.

Whether the forced Kokoro install actually RUNS on 3.13 is decided by the
probe at the end (``from kokoro import KPipeline``). If the probe fails,
the cell prints the fallback instead of pretending: render with
Chatterbox, or run on a Python 3.12 runtime. Nothing here hard-fails the
notebook — the render cell is the one that fails loudly if the engine you
picked is unavailable.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, requires, version
from typing import Callable

PINNED = ("torch", "torchvision", "torchaudio", "numpy")

# Packages whose Requires-Python caps below 3.13 (proven via PyPI metadata).
NEEDS_IGNORE_PY = ("kokoro", "misaki")


def _constraints(cache: str) -> str:
    os.makedirs(cache, exist_ok=True)
    lines = []
    for pkg in PINNED:
        try:
            lines.append(f"{pkg}=={version(pkg)}")
        except PackageNotFoundError:
            pass
    path = os.path.join(cache, "constraints.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def _pip(args: list, cache: str, cons: str, ignore_py: bool = False) -> int:
    cmd = [sys.executable, "-m", "pip", "install", "-q",
           "--cache-dir", cache, "-c", cons]
    if ignore_py:
        cmd.append("--ignore-requires-python")
    cmd.extend(args)
    return subprocess.run(cmd).returncode


def _bare_name(spec: str) -> str:
    """Distribution name from a requirement spec ('chatterbox-tts==0.1.6'
    -> 'chatterbox-tts'). importlib.metadata.requires() takes a BARE
    distribution name — a pinned spec raises PackageNotFoundError."""
    return re.split(r"[<>=!~;\s\[]", spec, 1)[0].strip()


def _runtime_requires(pkg: str) -> list:
    """A package's runtime requirements, minus the PINNED torch stack and
    minus extra-only markers. Ported from the Shorts pipeline installer.

    NOTE (2026-11-27): pkg may carry a version pin (e.g.
    'chatterbox-tts==0.1.6') — requires() MUST be called with the bare
    name, or it raises PackageNotFoundError and this silently returns [].
    That is exactly how Chatterbox lost ALL of its requirements on the
    first Colab 3.13 run (no conformer, no librosa, ...): the install
    itself succeeded, the reqs step installed nothing, and the probe
    failed at the first missing import. OpenReel's installer passes the
    bare name, which is why its Chatterbox works."""
    try:
        reqs = requires(_bare_name(pkg)) or []
    except PackageNotFoundError:
        # The --no-deps install did not land; the end probe reports it.
        return []
    out = []
    for r in reqs:
        if "extra ==" in r:
            continue
        name = re.split(r"[ <>=!~;\[(]", r, 1)[0].lower()
        if name not in PINNED:
            out.append(r.split(";")[0].strip())
    return out


def _install_no_deps_then_reqs(pkg: str, cache: str, cons: str,
                               log: Callable, ignore_py: bool = False) -> None:
    rc = _pip(["--no-deps", pkg], cache, cons, ignore_py=ignore_py)
    if rc != 0:
        log(f"  WARNING: --no-deps install of {pkg} failed (exit {rc}); "
            "requirements step skipped, the probe below will report it.")
        return
    reqs = _runtime_requires(pkg)
    if reqs:
        log(f"  {pkg} needs: {', '.join(reqs)}")
        rc2 = _pip(reqs, cache, cons, ignore_py=ignore_py)
        if rc2 != 0:
            log(f"  WARNING: requirements install for {pkg} failed "
                f"(exit {rc2}); the probe below will report what is "
                "missing — do not assume the engine works.")
    importlib.invalidate_caches()


def _probe(code: str) -> tuple:
    r = subprocess.run([sys.executable, "-c", code],
                       capture_output=True, text=True)
    return r.returncode == 0, (r.stdout.strip() or r.stderr.strip()[-500:])


def install_requirements(requirements_path: str, cache: str,
                         log: Callable = print) -> int:
    """Install a requirements file under the same constraints file (so
    nothing in it can move the torch stack). The file must list safe deps
    only — never kokoro / chatterbox-tts / torch / torchaudio (see the
    header of requirements.txt). Returns pip's exit code."""
    cons = _constraints(cache)
    rc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q",
         "--cache-dir", cache, "-c", cons,
         "-r", str(requirements_path)]).returncode
    log(f"requirements {requirements_path}: "
        f"{'ok' if rc == 0 else f'FAILED (exit {rc})'}")
    return rc


def install_all(cache: str, chatterbox: bool = True, kokoro: bool = True,
                log: Callable = print) -> dict:
    """Install the TTS engines + publishing libraries. Returns a report dict
    of {name: (ok, info)}; also logs a human-readable summary."""
    cons = _constraints(cache)
    log(f"Constraints (torch stack pinned to this runtime): {cons}")
    ok, torch_before = _probe("import torch;print(torch.__version__)")
    if not ok:
        log("torch does not import on this runtime. "
            "Runtime > Disconnect and delete runtime, then run again.")
        raise SystemExit(1)
    log(f"torch {torch_before} (pinned; will not change)")
    log(f"Python {sys.version.split()[0]}"
        + (" — 3.13: Kokoro/misaki install with --ignore-requires-python"
           if sys.version_info >= (3, 13) else ""))

    ignore_py = sys.version_info >= (3, 13)
    if chatterbox and importlib.util.find_spec("chatterbox") is None:
        log("Installing Chatterbox 0.1.6 (English + Multilingual) "
            "without touching torch ...")
        _install_no_deps_then_reqs("chatterbox-tts==0.1.6", cache, cons, log)
    if kokoro and importlib.util.find_spec("kokoro") is None:
        log("Installing Kokoro 0.9.4 (Apache-2.0) ...")
        subprocess.run(["apt-get", "-qq", "install", "-y", "espeak-ng"],
                       capture_output=True)
        _install_no_deps_then_reqs("kokoro==0.9.4", cache, cons, log,
                                   ignore_py=ignore_py)
    if kokoro and importlib.util.find_spec("soundfile") is None:
        _pip(["soundfile"], cache, cons, ignore_py=ignore_py)

    # Publishing + HTTP libraries (not in the torch stack, so the
    # constraints file is harmless here).
    _pip(["google-api-python-client", "google-auth-oauthlib", "requests"],
         cache, cons)

    report = {}
    if chatterbox:
        report["chatterbox (English)"] = _probe(
            "import chatterbox.tts;print('ok')")
        report["chatterbox (Multilingual)"] = _probe(
            "import chatterbox.mtl_tts;print('ok')")
    if kokoro:
        report["kokoro"] = _probe("from kokoro import KPipeline;print('ok')")
    report["google API client"] = _probe(
        "import googleapiclient.discovery, google_auth_oauthlib;print('ok')")
    ok2, torch_after = _probe("import torch;print(torch.__version__)")
    if torch_after != torch_before:
        log(f"WARNING: torch changed {torch_before} -> {torch_after}. "
            "Restart the runtime and run this cell again.")
    for name, (good, info) in report.items():
        log(f"  {name}: {'ready' if good else 'FAILED - ' + info[-200:]}")
    if kokoro and not report["kokoro"][0] and ignore_py:
        log("Kokoro probe failed on Python 3.13. Fallback: render with "
            "Chatterbox (Cell 2 engine dropdown), or run this notebook on "
            "a Python 3.12 runtime. The forced install is recorded above; "
            "do not re-run plain `pip install kokoro` — it cannot work.")
    return report
