"""Publish rendered videos to YouTube, and schedule them.

The render pipeline only makes the MP4. These helpers upload it:
``build_youtube_service`` (token file -> API client), ``check_channel``
(prints the channel the token belongs to — verify it before any upload),
``publish_one`` (one project, resumable upload, recorded in
``output/publish_manifest.json`` so a video is never uploaded twice),
``publish_batch`` (every rendered project under a parent folder, same
discovery as ``batch.run_batch``) and ``schedule_one`` (upload as Private
with a YouTube ``publishAt`` time, recorded in ``schedule.json`` under the
Image2Video Drive root — scheduling never touches the Shorts schedule).

Nothing here uploads without a valid token file, and the notebook cells
that call this default to DRY_RUN=True. Privacy defaults to Private —
change it in the cell, or in YouTube Studio afterwards. The token file is
the same authorized-user JSON your YouTube login uses
(``youtube_token.json``): if it is expired and has a refresh token it
refreshes itself; if it is missing or revoked the error says exactly
what to do.
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

from image2video.batch import discover_batch_projects
from image2video.config import PipelineConfig
from image2video.project import (
    ProjectData,
    ProjectValidationError,
    load_and_validate_project,
)

MANIFEST_NAME = "publish_manifest.json"
SCHEDULE_NAME = "schedule.json"

CATEGORIES = {
    "22": "People & Blogs",
    "27": "Education",
    "28": "Science & Technology",
    "24": "Entertainment",
    "10": "Music",
    "15": "Pets & Animals",
}

YOUTUBE_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


class PublishError(RuntimeError):
    """Raised when publishing cannot proceed (token, API, or upload)."""


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def load_publish_manifest(output_dir: Path) -> Dict[str, Any]:
    path = Path(output_dir) / MANIFEST_NAME
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_publish_manifest(output_dir: Path, manifest: Dict[str, Any]) -> None:
    path = Path(output_dir) / MANIFEST_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def build_youtube_service(token_path: str | Path):
    """Build the YouTube v3 client from an authorized-user token file.

    Refreshes an expired token in place when a refresh token exists.
    Raises PublishError with the fix when the file is missing, malformed,
    or revoked — never a bare traceback.
    """
    token_path = Path(token_path)
    if not token_path.exists():
        raise PublishError(
            f"Token file not found: {token_path}\n"
            "Upload the channel's youtube_token.json there "
            "(the same authorized-user JSON your YouTube login uses), "
            "or point the cell at the token file you already have."
        )
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise PublishError(
            "google-api-python-client is not installed. "
            "Run notebook Cell 1 (Setup) first — it installs it."
        ) from exc
    try:
        creds = Credentials.from_authorized_user_file(
            str(token_path), scopes=YOUTUBE_SCOPES)
    except Exception as exc:
        raise PublishError(
            f"Token file {token_path} could not be read ({exc}). "
            "Re-create it with the YouTube login cell."
        ) from exc
    if creds.expired and creds.refresh_token:
        try:
            from google.auth.transport.requests import Request
            creds.refresh(Request())
            token_path.write_text(creds.to_json(), encoding="utf-8")
        except Exception as exc:
            raise PublishError(
                f"Token refresh failed ({exc}). The token is revoked — "
                "log in again with the YouTube login cell."
            ) from exc
    if not creds.valid:
        raise PublishError(
            "Token is not valid and has no refresh token. "
            "Log in again with the YouTube login cell."
        )
    return build("youtube", "v3", credentials=creds)


def check_channel(service) -> Dict[str, str]:
    """Return the channel this token uploads to. Print it and verify it
    is the channel you meant BEFORE any upload."""
    resp = service.channels().list(mine=True, part="snippet").execute()
    items = resp.get("items", [])
    if not items:
        raise PublishError(
            "The token is valid but has no YouTube channel attached. "
            "Use a token from a channel that exists."
        )
    snippet = items[0]["snippet"]
    return {
        "channel_id": items[0]["id"],
        "title": snippet.get("title", ""),
    }


def _parse_publish_at(publish_at: str) -> str:
    """Validate a scheduled publish time. Accepts ISO 8601 (a trailing Z
    is allowed); a naive time is read as UTC. Returns an RFC 3339 UTC
    string for the YouTube API. Raises PublishError when the time is
    unparsable or not in the future."""
    raw = (publish_at or "").strip()
    if not raw:
        raise PublishError("publish_at is empty — give an ISO time, "
                           "e.g. 2026-11-28T22:00:00Z.")
    try:
        dt = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PublishError(
            f"publish_at '{raw}' is not a valid ISO 8601 time ({exc}). "
            "Use e.g. 2026-11-28T22:00:00Z.") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    dt = dt.astimezone(_dt.timezone.utc)
    now = _dt.datetime.now(_dt.timezone.utc)
    if dt <= now:
        raise PublishError(
            f"publish_at {dt.isoformat()} is not in the future "
            f"(now is {now.isoformat(timespec='seconds')}). "
            "Pick a later time.")
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def upload_video(service, mp4_path: Path, title: str, description: str,
                 tags: List[str], category_id: str,
                 privacy_status: str,
                 publish_at: Optional[str] = None) -> str:
    """Resumable upload of one MP4. Returns the YouTube video ID.

    With publish_at set, the video uploads as Private with a YouTube
    publishAt time (it goes Public at that time). YouTube requires
    privacyStatus=private for scheduled publishes, so any other privacy
    value is overridden and reported."""
    try:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise PublishError(
            "google-api-python-client is not installed. "
            "Run notebook Cell 1 (Setup) first — it installs it."
        ) from exc

    mp4_path = Path(mp4_path)
    if not mp4_path.exists():
        raise PublishError(f"Video file not found: {mp4_path}")
    status: Dict[str, str] = {"privacyStatus": privacy_status}
    if publish_at is not None:
        # YouTube only accepts publishAt with privacyStatus=private.
        status = {"privacyStatus": "private",
                  "publishAt": _parse_publish_at(publish_at)}
    body = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "tags": [t for t in tags if t],
            "categoryId": category_id,
        },
        "status": status,
    }
    media = MediaFileUpload(str(mp4_path), mimetype="video/mp4",
                            resumable=True, chunksize=256 * 1024)
    request = service.videos().insert(
        part="snippet,status", body=body, media_body=media)
    try:
        response = None
        while response is None:
            _, response = request.next_chunk()
    except HttpError as exc:
        raise PublishError(f"YouTube upload failed: {exc}") from exc
    video_id = (response or {}).get("id", "")
    if not video_id:
        raise PublishError(
            f"YouTube upload finished without a video ID: {response}")
    return video_id


def resolve_output_mp4(proj: ProjectData) -> Path:
    return (proj.project_dir / "output"
            / proj.config.resolved_output_filename(proj.project_name))


def publish_one(
    project_dir: str | Path,
    service,
    title: Optional[str] = None,
    description: str = "",
    tags: Optional[List[str]] = None,
    category_id: str = "27",
    privacy_status: str = "private",
    dry_run: bool = True,
    force: bool = False,
    publish_at: Optional[str] = None,
    widget_overrides: Optional[Mapping[str, Any]] = None,
    emit: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Publish one project's rendered MP4. Skips (never re-uploads) when
    the manifest already has this MP4, unless force=True.

    With publish_at set, uploads as Private with a YouTube publishAt
    time; the manifest records scheduled_for and the result status is
    SCHEDULED instead of PUBLISHED."""
    def say(msg: str) -> None:
        if emit is not None:
            emit(msg)
        else:
            print(msg, flush=True)

    proj = load_and_validate_project(project_dir,
                                     widget_overrides=widget_overrides)
    mp4_path = resolve_output_mp4(proj)
    if not mp4_path.exists():
        raise PublishError(
            f"No rendered video yet: {mp4_path}. Render first (Cell 4).")
    out_dir = proj.project_dir / "output"
    manifest = load_publish_manifest(out_dir)
    key = mp4_path.name
    if key in manifest and not force:
        entry = manifest[key]
        say(f"SKIP {key} — already published as "
            f"{entry.get('url', entry.get('video_id', '?'))}")
        return {"status": "SKIPPED", "project": proj.project_name,
                "output_file": str(mp4_path), "video_id": entry.get("video_id")}

    title = (title or proj.project_name.replace("_", " ").replace("-", " ")
             ).strip() or proj.project_name
    if category_id not in CATEGORIES:
        raise PublishError(
            f"Unknown categoryId '{category_id}'. Use one of: "
            + ", ".join(f"{k} ({v})" for k, v in CATEGORIES.items()))
    if privacy_status not in ("private", "unlisted", "public"):
        raise PublishError(
            f"Unknown privacyStatus '{privacy_status}' "
            "(private / unlisted / public).")

    if dry_run:
        sched = f", scheduled for {_parse_publish_at(publish_at)}" \
            if publish_at else ""
        say(f"DRY RUN — would upload {mp4_path.name} "
            f"({mp4_path.stat().st_size / (1024 * 1024):.1f} MB) as "
            f"'{title}' [{privacy_status}, category {category_id} "
            f"({CATEGORIES[category_id]}){sched}]. Flip DRY_RUN off to upload.")
        return {"status": "DRY_RUN", "project": proj.project_name,
                "output_file": str(mp4_path), "title": title,
                "publish_at": _parse_publish_at(publish_at)
                if publish_at else None}

    video_id = upload_video(service, mp4_path, title, description,
                            tags or [], category_id, privacy_status,
                            publish_at=publish_at)
    url = f"https://www.youtube.com/watch?v={video_id}"
    entry: Dict[str, Any] = {
        "video_id": video_id,
        "url": url,
        "title": title,
        "privacy": "private" if publish_at else privacy_status,
        "category_id": category_id,
        "published_at": _now_iso(),
    }
    status_label = "PUBLISHED"
    if publish_at:
        entry["scheduled_for"] = _parse_publish_at(publish_at)
        status_label = "SCHEDULED"
    manifest[key] = entry
    save_publish_manifest(out_dir, manifest)
    say(f"{status_label} {key} -> {url} "
        f"[{entry['privacy']}"
        f"{', goes public ' + entry['scheduled_for'] if publish_at else ''}]")
    return {"status": status_label, "project": proj.project_name,
            "output_file": str(mp4_path), "video_id": video_id, "url": url,
            "title": title,
            "scheduled_for": entry.get("scheduled_for")}


def publish_batch(
    parent_dir: str | Path,
    service,
    description: str = "",
    tags: Optional[List[str]] = None,
    category_id: str = "27",
    privacy_status: str = "private",
    dry_run: bool = True,
    force: bool = False,
    publish_at: Optional[str] = None,
    widget_overrides: Optional[Mapping[str, Any]] = None,
    emit: Optional[Callable[[str], None]] = None,
) -> List[Dict[str, Any]]:
    """Publish every rendered project under parent_dir. One failure never
    stops the batch — it is recorded and the next project goes up.
    With publish_at set, every upload is a scheduled (Private + publishAt)
    upload instead of an immediate one."""
    def say(msg: str) -> None:
        if emit is not None:
            emit(msg)
        else:
            print(msg, flush=True)

    project_dirs = discover_batch_projects(parent_dir=parent_dir)
    if not project_dirs:
        raise PublishError(f"No project folders found under {parent_dir}.")
    results: List[Dict[str, Any]] = []
    for pdir in project_dirs:
        try:
            proj = load_and_validate_project(
                pdir, widget_overrides=widget_overrides)
        except ProjectValidationError as exc:
            say(f"[INVALID] {pdir.name} — {exc}")
            results.append({"status": "INVALID", "project": pdir.name,
                            "reason": str(exc)})
            continue
        mp4_path = resolve_output_mp4(proj)
        if not mp4_path.exists():
            say(f"[NOT RENDERED] {pdir.name} — no MP4 yet, render first.")
            results.append({"status": "NOT_RENDERED", "project": pdir.name})
            continue
        try:
            results.append(publish_one(
                pdir, service, description=description, tags=tags or [],
                category_id=category_id, privacy_status=privacy_status,
                dry_run=dry_run, force=force, publish_at=publish_at,
                widget_overrides=widget_overrides, emit=emit))
        except PublishError as exc:
            say(f"[FAILED] {pdir.name} — {exc}")
            results.append({"status": "FAILED", "project": pdir.name,
                            "reason": str(exc)})
    done = sum(1 for r in results if r["status"] in ("PUBLISHED", "SCHEDULED"))
    skipped = sum(1 for r in results if r["status"] == "SKIPPED")
    failed = sum(1 for r in results
                 if r["status"] in ("FAILED", "INVALID", "NOT_RENDERED"))
    say(f"\nPublish batch: {done} published/scheduled, {skipped} skipped, "
        f"{failed} failed/not rendered, out of {len(results)} projects.")
    return results


# -- Scheduling (schedule.json) -------------------------------------------
# The Image2Video schedule lives in ONE file under the Image2Video Drive
# root (schedule.json). It is separate from the Shorts pipeline's
# scheduling, which lives in its own config + status.csv under its own root.
# The two schedules never share a file and never cross.


def load_schedule(schedule_path: str | Path) -> List[Dict[str, Any]]:
    """Read schedule.json (a list of entries). Missing/corrupt -> []."""
    path = Path(schedule_path)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_schedule(schedule_path: str | Path,
                  entries: List[Dict[str, Any]]) -> None:
    path = Path(schedule_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2), encoding="utf-8")


def schedule_one(
    project_dir: str | Path,
    service,
    publish_at: str,
    schedule_path: str | Path,
    title: Optional[str] = None,
    description: str = "",
    tags: Optional[List[str]] = None,
    category_id: str = "27",
    dry_run: bool = True,
    force: bool = False,
    widget_overrides: Optional[Mapping[str, Any]] = None,
    emit: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Upload one project's video as a scheduled YouTube publish and
    record it in schedule.json. The video uploads as Private with
    publishAt; YouTube flips it Public at that time. With dry_run=True
    nothing uploads and nothing is recorded."""
    publish_at_iso = _parse_publish_at(publish_at)
    result = publish_one(
        project_dir, service, title=title, description=description,
        tags=tags or [], category_id=category_id,
        privacy_status="private", dry_run=dry_run, force=force,
        publish_at=publish_at_iso, widget_overrides=widget_overrides,
        emit=emit)
    if dry_run:
        return result
    if result["status"] == "SKIPPED":
        return result
    entries = load_schedule(schedule_path)
    entries = [e for e in entries
               if e.get("output_file") != result["output_file"]]
    entries.append({
        "project": result["project"],
        "output_file": result["output_file"],
        "video_id": result["video_id"],
        "url": result["url"],
        "title": result.get("title"),
        "scheduled_for": publish_at_iso,
        "recorded_at": _now_iso(),
    })
    save_schedule(schedule_path, entries)
    return result
