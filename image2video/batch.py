"""Batch runner: validate all projects upfront, skip already-rendered, render the rest (SPEC v1.4 §18)."""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from image2video.config import compute_fingerprint
from image2video.probe import probe_video
from image2video.project import ProjectData, ProjectValidationError, load_and_validate_project
from image2video.render import render_project


@dataclass
class BatchItemResult:
    project_name: str
    project_dir: str
    status: str  # "VALID_NOT_RENDERED" | "SKIPPED" | "RENDERED" | "INVALID" | "FAILED"
    reason: str
    output_file: Optional[str] = None
    time_taken_sec: float = 0.0


@dataclass
class BatchSummary:
    items: List[BatchItemResult]
    totals: Dict[str, int]
    report_json: Optional[Path] = None
    report_csv: Optional[Path] = None


def discover_batch_projects(
    parent_dir: Optional[Path | str] = None,
    explicit_projects: Optional[List[Path | str]] = None,
) -> List[Path]:
    """Discover project folders sorted alphabetically by folder name (§18.2)."""
    candidates: List[Path] = []
    if explicit_projects:
        for p in explicit_projects:
            path = Path(p).expanduser().resolve()
            if path.is_dir():
                candidates.append(path)
    elif parent_dir is not None:
        parent = Path(parent_dir).expanduser().resolve()
        if not parent.exists() or not parent.is_dir():
            raise FileNotFoundError(f"Batch parent directory does not exist: {parent}")
        for child in parent.iterdir():
            if child.is_dir() and not child.name.startswith("."):
                candidates.append(child)
    candidates.sort(key=lambda p: p.name.lower())
    return candidates


def check_already_rendered(project: ProjectData) -> Tuple[bool, str]:
    """Verify all 4 conditions in SPEC v1.4 §18.4 for skipping an already-rendered project."""
    out_dir = project.project_dir / "output"
    expected_name = project.config.resolved_output_filename(project.project_name)
    mp4_path = out_dir / expected_name
    manifest_path = out_dir / "render_manifest.json"

    # Condition 1: MP4 exists
    if not mp4_path.exists():
        return False, f"output MP4 missing ({expected_name})"

    # Condition 3 (early manifest check): render_manifest.json exists and matches fingerprint
    if not manifest_path.exists():
        return False, "no render_manifest.json found"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"render_manifest.json unreadable ({exc})"

    expected_fp = compute_fingerprint(
        script_path=project.script_path,
        config_path=project.config_path,
        image_paths=[img.path for img in project.images],
        cfg=project.config,
        voice_ref_path=project.voice_ref_path,
    )
    if manifest.get("fingerprint") != expected_fp:
        return False, "inputs or settings changed since last render (fingerprint mismatch)"

    # Condition 4: No input file newer than output MP4
    mp4_mtime = mp4_path.stat().st_mtime
    input_files: List[Path] = [project.script_path] + [img.path for img in project.images]
    if project.config_path and project.config_path.exists():
        input_files.append(project.config_path)
    if project.voice_ref_path and project.voice_ref_path.exists():
        input_files.append(project.voice_ref_path)

    for inp in input_files:
        if inp.stat().st_mtime > mp4_mtime + 1e-6:
            return False, f"input file '{inp.name}' is newer than output MP4"

    # Condition 2: Output MP4 passes §7.6 probe
    predicted_dur = float(manifest.get("predicted_duration") or manifest.get("duration") or 0.0)
    try:
        probe = probe_video(mp4_path, project.config, predicted_duration=predicted_dur)
        if not probe.passed:
            return False, "existing output MP4 failed probe: " + "; ".join(probe.failures)
    except Exception as exc:
        return False, f"existing output MP4 probe error: {exc}"

    render_date = manifest.get("render_date", "unknown date")
    return True, f"already rendered on {render_date}"


def run_batch(
    parent_dir: Optional[Path | str] = None,
    explicit_projects: Optional[List[Path | str]] = None,
    widget_overrides: Optional[Mapping[str, Any]] = None,
    force: bool = False,
    dry_run: bool = False,
    silent_test: bool = False,
    fonts_dir: Optional[Path] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> BatchSummary:
    """Execute the 4-step batch pipeline (§18.3–18.6)."""
    def emit(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        else:
            print(msg, flush=True)

    project_dirs = discover_batch_projects(parent_dir=parent_dir, explicit_projects=explicit_projects)
    if not project_dirs:
        raise FileNotFoundError("No project folders found for batch run.")

    emit(f"Batch Step 1/4: Validating {len(project_dirs)} projects upfront (alphabetical order)...")
    validated: List[Tuple[Path, Optional[ProjectData], Optional[str], Optional[bool], str]] = []

    for pdir in project_dirs:
        try:
            proj = load_and_validate_project(pdir, widget_overrides=widget_overrides)
            if force:
                already, reason = False, "force re-render requested"
            else:
                already, reason = check_already_rendered(proj)
            validated.append((pdir, proj, None, already, reason))
        except ProjectValidationError as exc:
            validated.append((pdir, None, str(exc), None, str(exc)))
        except Exception as exc:
            validated.append((pdir, None, str(exc), None, str(exc)))

    emit("\nBatch Plan:")
    to_render: List[Tuple[Path, ProjectData]] = []
    results: List[BatchItemResult] = []

    for pdir, proj, err, already, reason in validated:
        if proj is None:
            emit(f"  [INVALID]              {pdir.name} — {reason}")
            results.append(
                BatchItemResult(
                    project_name=pdir.name,
                    project_dir=str(pdir),
                    status="INVALID",
                    reason=reason,
                )
            )
        elif already:
            out_file = str(proj.project_dir / "output" / proj.config.resolved_output_filename(proj.project_name))
            emit(f"  [VALID, ALREADY RENDERED] {pdir.name} — SKIP ({reason})")
            results.append(
                BatchItemResult(
                    project_name=pdir.name,
                    project_dir=str(pdir),
                    status="SKIPPED",
                    reason=f"already rendered ({reason})",
                    output_file=out_file,
                )
            )
        else:
            emit(f"  [VALID, NOT RENDERED]  {pdir.name} — WILL RENDER ({reason})")
            to_render.append((pdir, proj))
            if dry_run:
                results.append(
                    BatchItemResult(
                        project_name=pdir.name,
                        project_dir=str(pdir),
                        status="VALID_NOT_RENDERED",
                        reason=reason,
                    )
                )

    if dry_run:
        totals = {
            "total": len(project_dirs),
            "will_render": len(to_render),
            "skipped": sum(1 for r in results if r.status == "SKIPPED"),
            "invalid": sum(1 for r in results if r.status == "INVALID"),
            "rendered": 0,
            "failed": 0,
        }
        emit("\nDry run complete — no renders executed.")
        return BatchSummary(items=results, totals=totals)

    emit(f"\nBatch Step 3/4: Rendering {len(to_render)} project(s)...")
    for idx, (pdir, proj) in enumerate(to_render, start=1):
        t0 = time.monotonic()
        emit(f"\n--- [{idx}/{len(to_render)}] Rendering {pdir.name} ---")
        try:
            outcome = render_project(
                project_dir=pdir,
                widget_overrides=widget_overrides,
                silent_test=silent_test,
                fonts_dir=fonts_dir,
                log_cb=log_cb,
            )
            elapsed = round(time.monotonic() - t0, 2)
            emit(f"[{idx}/{len(to_render)}] {pdir.name} — rendered in {elapsed:.1f}s -> {outcome.output_video}")
            results.append(
                BatchItemResult(
                    project_name=pdir.name,
                    project_dir=str(pdir),
                    status="RENDERED",
                    reason="success",
                    output_file=str(outcome.output_video),
                    time_taken_sec=elapsed,
                )
            )
        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 2)
            emit(f"[{idx}/{len(to_render)}] {pdir.name} — FAILED: {exc}")
            results.append(
                BatchItemResult(
                    project_name=pdir.name,
                    project_dir=str(pdir),
                    status="FAILED",
                    reason=str(exc),
                    time_taken_sec=elapsed,
                )
            )

    # Sort summary results back in alphabetical project order
    results.sort(key=lambda r: r.project_name.lower())

    totals = {
        "total": len(project_dirs),
        "rendered": sum(1 for r in results if r.status == "RENDERED"),
        "skipped": sum(1 for r in results if r.status == "SKIPPED"),
        "invalid": sum(1 for r in results if r.status == "INVALID"),
        "failed": sum(1 for r in results if r.status == "FAILED"),
    }

    report_dir = Path(parent_dir).expanduser().resolve() if parent_dir else project_dirs[0].parent
    date_tag = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    report_json = report_dir / f"batch_report_{date_tag}.json"
    report_csv = report_dir / f"batch_report_{date_tag}.csv"

    report_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "totals": totals,
        "projects": [asdict(r) for r in results],
    }
    report_json.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    with report_csv.open("w", newline="", encoding="utf-8") as cf:
        writer = csv.DictWriter(
            cf,
            fieldnames=["project_name", "status", "output_file", "reason", "time_taken_sec", "project_dir"],
        )
        writer.writeheader()
        for r in results:
            writer.writerow(asdict(r))

    emit("\n=== Batch Summary ===")
    for r in results:
        target = r.output_file or r.reason
        emit(f"  {r.project_name:<28} | {r.status:<10} | {r.time_taken_sec:>6.1f}s | {target}")
    emit(
        f"Totals: rendered={totals['rendered']}, skipped={totals['skipped']}, "
        f"invalid={totals['invalid']}, failed={totals['failed']}"
    )
    emit(f"Reports: {report_json.name}, {report_csv.name}")

    return BatchSummary(
        items=results,
        totals=totals,
        report_json=report_json,
        report_csv=report_csv,
    )


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Image-to-Video Batch Runner CLI (SPEC v1.4 §18)")
    p.add_argument("--projects", default=None, help="Parent folder containing project subfolders")
    p.add_argument("--project", action="append", default=None, help="Explicit project folder (repeatable)")
    p.add_argument("--force", action="store_true", help="Re-render all valid projects even if already rendered")
    p.add_argument("--dry-run", action="store_true", help="Validate and print plan without rendering")
    p.add_argument("--silent-test", action="store_true", help="Use test-only silent TTS stub")
    p.add_argument("--resolution", default=None, choices=["720p", "1080p", "2K", "4K"])
    p.add_argument("--tts-engine", default=None, choices=["kokoro", "chatterbox"])
    p.add_argument("--voice", default=None)
    args = p.parse_args(argv)

    if not args.projects and not args.project:
        p.error("Must provide --projects <parent-dir> or at least one --project <path>")

    overrides: Dict[str, Any] = {}
    for k in ("resolution", "tts_engine", "voice"):
        val = getattr(args, k, None)
        if val is not None:
            overrides[k] = val

    try:
        summary = run_batch(
            parent_dir=args.projects,
            explicit_projects=args.project,
            widget_overrides=overrides or None,
            force=args.force,
            dry_run=args.dry_run,
            silent_test=args.silent_test,
        )
        return 0 if summary.totals.get("failed", 0) == 0 else 1
    except Exception as exc:
        print(f"BATCH ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
