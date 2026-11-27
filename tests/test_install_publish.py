"""Unit tests for the v2 additions: image2video/install.py (the Colab
install fix) and image2video/publish.py (YouTube publishing).

No network, no GPU, no real TTS weights, no real YouTube calls: pip is
stubbed out, the upload uses a fake service object, and renders use a
dummy MP4 file. Run: python3 -m unittest tests.test_install_publish
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Stub googleapiclient (not installed in the sandbox; Cell 1 installs it
# on Colab) so upload_video's real code path runs against the fake service.
import types

_googleapiclient = types.ModuleType("googleapiclient")
_errors = types.ModuleType("googleapiclient.errors")


class _FakeHttpError(Exception):
    pass


_errors.HttpError = _FakeHttpError
_http = types.ModuleType("googleapiclient.http")


class _FakeMediaFileUpload:
    def __init__(self, filename, mimetype=None, resumable=False,
                 chunksize=None):
        self.filename = filename
        self.mimetype = mimetype
        self.resumable = resumable
        self.chunksize = chunksize


_http.MediaFileUpload = _FakeMediaFileUpload
_googleapiclient.errors = _errors
_googleapiclient.http = _http
sys.modules.setdefault("googleapiclient", _googleapiclient)
sys.modules.setdefault("googleapiclient.errors", _errors)
sys.modules.setdefault("googleapiclient.http", _http)

from image2video import install as install_mod
from image2video.publish import (
    PublishError,
    build_youtube_service,
    load_publish_manifest,
    load_schedule,
    publish_batch,
    publish_one,
    save_publish_manifest,
    schedule_one,
    upload_video,
    _parse_publish_at,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_PROJECT = REPO_ROOT / "sample_project"


class TestInstall(unittest.TestCase):
    def test_constraints_pins_runtime_torch_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = install_mod._constraints(tmp)
            text = Path(path).read_text(encoding="utf-8")
            # numpy exists in this sandbox; it must be pinned exactly.
            self.assertIn("numpy==", text)
            # torch is pinned only when installed (it is on Colab, not here).
            try:
                import torch  # noqa: F401
            except ImportError:
                self.assertNotIn("torch==", text)
            else:
                self.assertIn("torch==", text)
            # No duplicate lines.
            self.assertEqual(len(text.strip().splitlines()),
                             len(set(text.strip().splitlines())))

    def test_runtime_requires_drops_pinned_and_extras(self):
        # kokoro's real Requires-Dist shape (from PyPI 0.9.4 metadata).
        import image2video.install as m
        orig = m.requires

        def fake_requires(pkg):
            return ["huggingface-hub", "loguru", "misaki[en]>=0.9.4",
                    "numpy", "torch", "transformers",
                    "espeakng-loader; extra == \"en\""]
        m.requires = fake_requires
        try:
            out = install_mod._runtime_requires("kokoro")
        finally:
            m.requires = orig
        self.assertIn("huggingface-hub", out)
        self.assertIn("misaki[en]>=0.9.4", out)
        self.assertNotIn("numpy", out)
        self.assertNotIn("torch", out)
        self.assertFalse(any("extra ==" in r for r in out))

    def test_runtime_requires_strips_version_spec(self):
        # REGRESSION (2026-11-27, first Colab 3.13 run): _runtime_requires
        # was called with the pinned spec "chatterbox-tts==0.1.6" and
        # importlib.metadata.requires() raises PackageNotFoundError for a
        # pinned spec — so it silently returned [] and Chatterbox lost ALL
        # its requirements (no conformer, no librosa, ...). The lookup
        # must use the bare distribution name, like OpenReel's installer.
        import image2video.install as m
        orig = m.requires
        seen = []

        def fake_requires(pkg):
            seen.append(pkg)
            return ["numpy<1.26.0,>=1.24.0", "librosa==0.11.0",
                    "torch==2.6.0", "conformer==0.3.2",
                    "gradio==5.44.1"]
        m.requires = fake_requires
        try:
            out = install_mod._runtime_requires("chatterbox-tts==0.1.6")
        finally:
            m.requires = orig
        self.assertEqual(seen, ["chatterbox-tts"])
        self.assertIn("conformer==0.3.2", out)
        self.assertIn("librosa==0.11.0", out)
        self.assertNotIn("torch==2.6.0", out)
        self.assertFalse(any("numpy" in r for r in out))

    def test_install_all_installs_chatterbox_requirements(self):
        # End-to-end sequence: with chatterbox's real Requires-Dist, the
        # reqs pip call must include conformer (the missing import that
        # broke the first Colab 3.13 run).
        import image2video.install as m
        orig_requires = m.requires
        orig_pip = install_mod._pip
        orig_probe = install_mod._probe
        orig_find = install_mod.importlib.util.find_spec
        orig_apt = install_mod.subprocess.run
        calls = []

        def fake_pip(args, cache, cons, ignore_py=False):
            calls.append(tuple(args))
            return 0

        def fake_probe(code):
            if "torch.__version__" in code:
                return True, "2.5.1"
            return True, "ok"

        m.requires = lambda pkg: ["librosa==0.11.0", "torch==2.6.0",
                                  "conformer==0.3.2"]
        install_mod._pip = fake_pip
        install_mod._probe = fake_probe
        install_mod.importlib.util.find_spec = lambda name: None
        install_mod.subprocess.run = lambda *a, **k: type(
            "R", (), {"returncode": 0})()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                install_mod.install_all(
                    tmp, chatterbox=True, kokoro=False,
                    log=lambda *a: None)
        finally:
            m.requires = orig_requires
            install_mod._pip = orig_pip
            install_mod._probe = orig_probe
            install_mod.importlib.util.find_spec = orig_find
            install_mod.subprocess.run = orig_apt
        req_calls = [c for c in calls
                     if any("conformer==0.3.2" in a for a in c)]
        self.assertTrue(req_calls,
                        "chatterbox requirements (incl. conformer) must "
                        "be pip-installed")

    def test_install_all_uses_ignore_requires_python_on_313(self):
        calls = []
        orig_pip = install_mod._pip
        orig_probe = install_mod._probe
        orig_find = install_mod.importlib.util.find_spec
        orig_apt = install_mod.subprocess.run

        def fake_pip(args, cache, cons, ignore_py=False):
            calls.append((tuple(args), ignore_py))
            return 0

        def fake_probe(code):
            if "torch.__version__" in code:
                return True, "2.5.1"
            return True, "ok"

        install_mod._pip = fake_pip
        install_mod._probe = fake_probe
        install_mod.importlib.util.find_spec = lambda name: None
        install_mod.subprocess.run = lambda *a, **k: type(
            "R", (), {"returncode": 0})()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                report = install_mod.install_all(
                    tmp, chatterbox=True, kokoro=True, log=lambda *a: None)
        finally:
            install_mod._pip = orig_pip
            install_mod._probe = orig_probe
            install_mod.importlib.util.find_spec = orig_find
            install_mod.subprocess.run = orig_apt
        kokoro_calls = [c for c in calls if "kokoro==0.9.4" in c[0]]
        self.assertTrue(kokoro_calls, "kokoro must be installed")
        if sys.version_info >= (3, 13):
            self.assertTrue(all(c[1] for c in kokoro_calls),
                            "on 3.13 kokoro install must pass "
                            "--ignore-requires-python")
        chatterbox_calls = [c for c in calls
                            if any("chatterbox-tts" in a for a in c[0])]
        self.assertTrue(chatterbox_calls, "chatterbox must be installed")
        # Publishing libraries are part of the install.
        self.assertTrue(any("google-api-python-client" in a
                            for c in calls for a in c[0]))
        self.assertTrue(report["kokoro"][0])
        self.assertTrue(report["chatterbox (Multilingual)"][0])


class _FakeUploadRequest:
    def __init__(self, video_id="abc123"):
        self.video_id = video_id
        self.calls = 0

    def next_chunk(self):
        self.calls += 1
        return None, {"id": self.video_id}


class _FakeVideos:
    def __init__(self, service):
        self.service = service

    def insert(self, part, body, media_body):
        self.service.last_body = body
        self.service.last_media = media_body
        return _FakeUploadRequest(self.service.video_id)


class _FakeService:
    def __init__(self, video_id="abc123"):
        self.video_id = video_id
        self.last_body = None
        self.last_media = None

    def videos(self):
        return _FakeVideos(self)


def _make_project(tmp: Path, name: str = "proj_a") -> Path:
    """Copy the sample project into tmp/name (script + images only)."""
    dest = tmp / name
    shutil.copytree(SAMPLE_PROJECT, dest, ignore=shutil.ignore_patterns(
        "output", "__pycache__"))
    return dest


class TestPublish(unittest.TestCase):
    def test_manifest_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "output"
            self.assertEqual(load_publish_manifest(out), {})
            save_publish_manifest(out, {"a.mp4": {"video_id": "x"}})
            self.assertEqual(load_publish_manifest(out)["a.mp4"]["video_id"],
                             "x")

    def test_build_service_missing_token(self):
        with self.assertRaises(PublishError) as ctx:
            build_youtube_service("/nonexistent/youtube_token.json")
        self.assertIn("Token file not found", str(ctx.exception))

    def test_upload_video_fake_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "clip.mp4"
            mp4.write_bytes(b"\x00" * 1024)
            svc = _FakeService(video_id="vid999")
            vid = upload_video(svc, mp4, "Title", "Desc", ["a", "b"],
                               "27", "private")
            self.assertEqual(vid, "vid999")
            self.assertEqual(svc.last_body["snippet"]["title"], "Title")
            self.assertEqual(svc.last_body["status"]["privacyStatus"],
                             "private")
            self.assertEqual(svc.last_body["snippet"]["categoryId"], "27")

    def test_publish_one_dry_run_then_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            proj_dir = _make_project(tmp)
            # Fake a rendered MP4 at the resolved output path.
            from image2video.project import load_and_validate_project
            proj = load_and_validate_project(proj_dir)
            mp4 = (proj.project_dir / "output"
                   / proj.config.resolved_output_filename(proj.project_name))
            mp4.parent.mkdir(parents=True, exist_ok=True)
            mp4.write_bytes(b"\x00" * 2048)
            svc = _FakeService()
            res = publish_one(proj_dir, svc, dry_run=True,
                              emit=lambda *a: None)
            self.assertEqual(res["status"], "DRY_RUN")
            # Real (fake-service) upload records the manifest...
            res = publish_one(proj_dir, svc, dry_run=False,
                              emit=lambda *a: None)
            self.assertEqual(res["status"], "PUBLISHED")
            self.assertEqual(res["video_id"], "abc123")
            # ...and the second call skips instead of re-uploading.
            res = publish_one(proj_dir, svc, dry_run=False,
                              emit=lambda *a: None)
            self.assertEqual(res["status"], "SKIPPED")

    def test_publish_batch_skips_unrendered(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            rendered = _make_project(tmp, "a_rendered")
            unrendered = _make_project(tmp, "b_pending")
            from image2video.project import load_and_validate_project
            proj = load_and_validate_project(rendered)
            mp4 = (proj.project_dir / "output"
                   / proj.config.resolved_output_filename(proj.project_name))
            mp4.parent.mkdir(parents=True, exist_ok=True)
            mp4.write_bytes(b"\x00" * 2048)
            svc = _FakeService()
            results = publish_batch(tmp, svc, dry_run=False,
                                    emit=lambda *a: None)
            # Project names come from script.json ("Sample_Three_Beats"),
            # not the folder names — so check statuses, not folder names.
            statuses = sorted(r["status"] for r in results)
            self.assertEqual(statuses, ["NOT_RENDERED", "PUBLISHED"])


def _rendered_project(tmp: Path, name: str = "proj_a") -> Path:
    """A sample project with a fake rendered MP4 at the resolved path."""
    proj_dir = _make_project(tmp, name)
    from image2video.project import load_and_validate_project
    proj = load_and_validate_project(proj_dir)
    mp4 = (proj.project_dir / "output"
           / proj.config.resolved_output_filename(proj.project_name))
    mp4.parent.mkdir(parents=True, exist_ok=True)
    mp4.write_bytes(b"\x00" * 2048)
    return proj_dir


class TestSchedule(unittest.TestCase):
    FUTURE = "2030-06-01T12:00:00Z"

    def test_parse_publish_at_valid(self):
        self.assertEqual(_parse_publish_at(self.FUTURE), self.FUTURE)
        # Naive times are read as UTC.
        self.assertEqual(_parse_publish_at("2030-06-01T12:00:00"),
                         self.FUTURE)
        # Offsets convert to UTC.
        self.assertEqual(_parse_publish_at("2030-06-01T17:00:00+05:00"),
                         self.FUTURE)

    def test_parse_publish_at_past_and_garbage_raise(self):
        with self.assertRaises(PublishError):
            _parse_publish_at("2020-01-01T00:00:00Z")
        with self.assertRaises(PublishError):
            _parse_publish_at("not a time")
        with self.assertRaises(PublishError):
            _parse_publish_at("")

    def test_upload_video_publish_at_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "clip.mp4"
            mp4.write_bytes(b"\x00" * 1024)
            svc = _FakeService(video_id="vid777")
            vid = upload_video(svc, mp4, "Title", "Desc", [], "27",
                               "public", publish_at=self.FUTURE)
            self.assertEqual(vid, "vid777")
            # YouTube forces Private for scheduled publishes.
            self.assertEqual(svc.last_body["status"]["privacyStatus"],
                             "private")
            self.assertEqual(svc.last_body["status"]["publishAt"],
                             self.FUTURE)

    def test_schedule_one_records_manifest_and_schedule_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            proj_dir = _rendered_project(tmp)
            sched_path = tmp / "schedule.json"
            svc = _FakeService()
            res = schedule_one(proj_dir, svc, self.FUTURE, sched_path,
                               dry_run=False, emit=lambda *a: None)
            self.assertEqual(res["status"], "SCHEDULED")
            self.assertEqual(res["scheduled_for"], self.FUTURE)
            entries = load_schedule(sched_path)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["video_id"], "abc123")
            self.assertEqual(entries[0]["scheduled_for"], self.FUTURE)
            manifest = load_publish_manifest(
                proj_dir / "output")
            key = next(iter(manifest))
            self.assertEqual(manifest[key]["scheduled_for"], self.FUTURE)
            # Scheduling the same project again skips; schedule.json
            # still has exactly one entry (never a duplicate).
            res2 = schedule_one(proj_dir, svc, self.FUTURE, sched_path,
                                dry_run=False, emit=lambda *a: None)
            self.assertEqual(res2["status"], "SKIPPED")
            self.assertEqual(len(load_schedule(sched_path)), 1)

    def test_schedule_one_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            proj_dir = _rendered_project(tmp)
            sched_path = tmp / "schedule.json"
            svc = _FakeService()
            res = schedule_one(proj_dir, svc, self.FUTURE, sched_path,
                               dry_run=True, emit=lambda *a: None)
            self.assertEqual(res["status"], "DRY_RUN")
            self.assertFalse(sched_path.exists())
            self.assertEqual(load_publish_manifest(proj_dir / "output"),
                             {})


if __name__ == "__main__":
    unittest.main()
