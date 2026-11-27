"""TTS engine abstraction: Kokoro, Chatterbox Multilingual, and SilentFallback (TEST ONLY)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import wave

from image2video.timings import WordTiming, estimate_word_timings, measure_wav_duration


KOKORO_VOICES: Dict[str, str] = {
    "af_bella": "af_bella — female, calm narration (default)",
    "af_heart": "af_heart — female, warm documentary",
    "af_sarah": "af_sarah — female",
    "am_adam": "am_adam — male",
    "am_michael": "am_michael — male",
    "bf_emma": "bf_emma — female",
    "bm_george": "bm_george — male",
}


class TTSError(RuntimeError):
    """Raised when TTS synthesis or engine initialization fails."""


@dataclass
class TTSResult:
    wav_path: Optional[Path]
    audio_duration: float
    words: List[WordTiming]
    timing_source: str  # "engine", "estimated", or "silent"
    cached: bool = False


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REF_VOICES_DIR = REPO_ROOT / "ref_voices"


def discover_ref_voices(ref_voices_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Discover curated multilingual reference voices in ref_voices/."""
    base_dir = ref_voices_dir or DEFAULT_REF_VOICES_DIR
    if not base_dir.exists() or not base_dir.is_dir():
        return []

    manifest_path = base_dir / "manifest.json"
    discovered: List[Dict[str, Any]] = []
    if manifest_path.exists():
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            for item in payload.get("voices", []):
                rel_path = str(item.get("relative_path") or "").strip()
                if not rel_path:
                    continue
                wav_file = REPO_ROOT / rel_path
                if not wav_file.exists():
                    wav_file = base_dir / item.get("language", "") / Path(rel_path).name
                if wav_file.exists():
                    discovered.append({**item, "relative_path": rel_path})
            if discovered:
                return discovered
        except Exception:
            pass

    for lang_dir in sorted(p for p in base_dir.iterdir() if p.is_dir()):
        for wav_file in sorted(lang_dir.glob("*.wav")):
            stem = wav_file.stem
            gender = "female" if stem.startswith("female_") else ("male" if stem.startswith("male_") else "voice")
            speaker = stem.split("_", 1)[-1].replace("_", " ").title()
            rel = f"ref_voices/{lang_dir.name}/{wav_file.name}"
            discovered.append(
                {
                    "id": f"{lang_dir.name}/{stem}",
                    "relative_path": rel,
                    "language": lang_dir.name,
                    "language_label": lang_dir.name.title(),
                    "gender": gender,
                    "speaker": speaker,
                    "duration_sec": round(measure_wav_duration(wav_file), 2),
                }
            )
    return discovered


def resolve_voice_ref_candidate(voice: str, voice_ref_path: Optional[Path] = None) -> Optional[Path]:
    """Resolve a voice_ref.wav or workspace-relative .wav reference path."""
    v = (voice or "").strip()
    if not v or v == "default":
        return None
    if v == "voice_ref.wav":
        return voice_ref_path if (voice_ref_path is not None and voice_ref_path.exists()) else None
    if v.lower().endswith(".wav"):
        cand = Path(v)
        if cand.exists():
            return cand
        repo_cand = REPO_ROOT / v
        if repo_cand.exists():
            return repo_cand
        if voice_ref_path is not None and voice_ref_path.exists():
            return voice_ref_path
    return None


def get_voice_options_for_engine(
    engine: str,
    installed_kokoro_voices: Optional[List[str]] = None,
    has_voice_ref: bool = False,
    ref_voices_dir: Optional[Path] = None,
) -> List[Tuple[str, str]]:
    """Return list of (voice_id, display_label) for the selected TTS engine."""
    if engine == "kokoro":
        options = [(k, v) for k, v in KOKORO_VOICES.items()]
        if installed_kokoro_voices:
            known = set(KOKORO_VOICES.keys())
            for extra in sorted(installed_kokoro_voices):
                if extra not in known:
                    options.append((extra, f"{extra} — installed Kokoro voice"))
        return options
    if engine == "chatterbox":
        opts: List[Tuple[str, str]] = [("default", "Default voice (Chatterbox Multilingual)")]
        if has_voice_ref:
            opts.append(("voice_ref.wav", "Voice-prompt WAV (voice_ref.wav — found)"))
        else:
            opts.append(("voice_ref.wav", "Voice-prompt WAV (disabled: add voice_ref.wav to project folder)"))
        for item in discover_ref_voices(ref_voices_dir):
            lang_lbl = item.get("language_label") or str(item.get("language", "")).title()
            gender_lbl = str(item.get("gender", "")).title()
            speaker_lbl = item.get("speaker") or Path(item["relative_path"]).stem
            dur = float(item.get("duration_sec") or 15.0)
            opts.append((item["relative_path"], f"{lang_lbl} · {gender_lbl} — {speaker_lbl} ({dur:.0f}s ref)"))
        return opts
    raise ValueError(f"Unknown TTS engine: {engine}")


def validate_voice_for_engine(
    engine: str,
    voice: str,
    voice_ref_path: Optional[Path] = None,
    installed_kokoro_voices: Optional[List[str]] = None,
    strict: bool = True,
) -> None:
    """Validate selected voice against the engine's supported voices."""
    v = (voice or "").strip()
    if engine == "kokoro":
        valid = set(KOKORO_VOICES.keys())
        if installed_kokoro_voices:
            valid.update(installed_kokoro_voices)
        # Accept standard Kokoro voice pattern (e.g., af_*, am_*, bf_*, bm_*) if installed list not queried yet,
        # unless it clearly looks like a Chatterbox voice or unknown garbage.
        if v in valid:
            return
        if installed_kokoro_voices is not None:
            raise ValueError(f"Unknown Kokoro voice '{v}'. Available: {sorted(valid)}")
        if v in ("default", "voice_ref.wav") or "_" not in v:
            raise ValueError(
                f"Unknown Kokoro voice '{v}'. Expected one of {sorted(KOKORO_VOICES.keys())} or a Kokoro voice code."
            )
    elif engine == "chatterbox":
        if v in ("", "default"):
            return
        if v == "voice_ref.wav" or v.lower().endswith(".wav"):
            if resolve_voice_ref_candidate(v, voice_ref_path=voice_ref_path) is not None:
                return
            if strict:
                raise ValueError(f"Chatterbox reference WAV '{v}' not found in project or ref_voices folder")
            return
        raise ValueError(
            f"Voice '{v}' is not valid for Chatterbox (use 'default' or a reference WAV file)."
        )
    else:
        raise ValueError(f"Unsupported TTS engine: {engine}")


class TTSEngine:
    """Base interface for voice synthesis engines."""

    name: str = "base"

    def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        out_wav: Path,
        language: str = "en",
        voice_ref_path: Optional[Path] = None,
        **kwargs: Any,
    ) -> TTSResult:
        raise NotImplementedError


def _write_pcm16_wav(out_wav: Path, samples: Any, sample_rate: int) -> None:
    """Write numpy float32/int16 audio array or raw bytes to mono PCM16 WAV."""
    import numpy as np

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(samples, dtype=np.float32).squeeze()
    if arr.ndim > 1:
        arr = arr.mean(axis=-1)
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 1.0:
        arr = arr / peak
    pcm = np.clip(arr * 32767.0, -32768.0, 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())


class KokoroEngine(TTSEngine):
    """Lazy-loaded Kokoro KPipeline TTS engine."""

    name = "kokoro"

    def __init__(self) -> None:
        self._pipelines: Dict[str, Any] = {}

    @staticmethod
    def _lang_code(language: str) -> str:
        lang = (language or "en").lower().strip()
        if lang in ("en", "en-us", "en_us"):
            return "a"
        if lang in ("en-gb", "en_gb"):
            return "b"
        if lang.startswith("es"):
            return "e"
        if lang.startswith("fr"):
            return "f"
        if lang.startswith("hi"):
            return "h"
        if lang.startswith("it"):
            return "i"
        if lang.startswith("ja"):
            return "j"
        if lang.startswith("pt"):
            return "p"
        if lang.startswith("zh"):
            return "z"
        return "a"

    def _get_pipeline(self, language: str) -> Any:
        code = self._lang_code(language)
        if code not in self._pipelines:
            try:
                from kokoro import KPipeline  # type: ignore
            except Exception as exc:
                raise TTSError(
                    f"Kokoro engine is not available in this Python environment: {exc}"
                ) from exc
            try:
                self._pipelines[code] = KPipeline(lang_code=code)
            except Exception as exc:
                raise TTSError(f"Failed to initialize Kokoro KPipeline (lang='{code}'): {exc}") from exc
        return self._pipelines[code]

    def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        out_wav: Path,
        language: str = "en",
        voice_ref_path: Optional[Path] = None,
        **kwargs: Any,
    ) -> TTSResult:
        import numpy as np

        pipeline = self._get_pipeline(language)
        try:
            generator = pipeline(text, voice=voice, speed=float(speed))
        except Exception as exc:
            raise TTSError(f"Kokoro synthesis failed for voice '{voice}': {exc}") from exc

        audio_chunks = []
        raw_tokens: List[WordTiming] = []
        offset = 0.0
        sample_rate = 24000

        try:
            for item in generator:
                # kokoro yields (graphemes, phonemes, audio) or Result objects depending on version
                if hasattr(item, "audio"):
                    audio = item.audio
                    tokens = getattr(item, "tokens", None)
                elif isinstance(item, tuple) and len(item) >= 3:
                    audio = item[2]
                    tokens = item[3] if len(item) > 3 else None
                else:
                    raise TTSError(f"Unexpected Kokoro generator output item: {type(item)}")

                if hasattr(audio, "detach"):
                    audio = audio.detach().cpu().numpy()
                chunk = np.asarray(audio, dtype=np.float32).squeeze()
                chunk_dur = float(chunk.shape[0]) / float(sample_rate) if chunk.size else 0.0
                audio_chunks.append(chunk)

                if tokens:
                    for tok in tokens:
                        w_text = getattr(tok, "text", None) or (tok.get("text") if isinstance(tok, dict) else None)
                        start_ts = getattr(tok, "start_ts", None)
                        end_ts = getattr(tok, "end_ts", None)
                        if w_text and start_ts is not None and end_ts is not None and str(w_text).strip():
                            raw_tokens.append(
                                WordTiming(
                                    word=str(w_text).strip(),
                                    start=round(offset + float(start_ts), 4),
                                    end=round(offset + float(end_ts), 4),
                                )
                            )
                offset += chunk_dur
        except TTSError:
            raise
        except Exception as exc:
            raise TTSError(f"Kokoro streaming error: {exc}") from exc

        if not audio_chunks:
            raise TTSError("Kokoro returned no audio chunks")

        full_audio = np.concatenate(audio_chunks)
        _write_pcm16_wav(out_wav, full_audio, sample_rate)
        true_dur = measure_wav_duration(out_wav)

        if raw_tokens:
            return TTSResult(
                wav_path=out_wav,
                audio_duration=true_dur,
                words=raw_tokens,
                timing_source="engine",
            )
        return TTSResult(
            wav_path=out_wav,
            audio_duration=true_dur,
            words=estimate_word_timings(text, true_dur),
            timing_source="estimated",
        )


class ChatterboxEngine(TTSEngine):
    """Lazy-loaded Chatterbox Multilingual TTS engine."""

    name = "chatterbox"

    def __init__(self) -> None:
        self._model: Any = None

    def _get_model(self) -> Any:
        if self._model is None:
            try:
                import torch  # type: ignore
                from chatterbox.mtl_tts import ChatterboxMultilingualTTS  # type: ignore
            except Exception as exc:
                raise TTSError(
                    f"Chatterbox Multilingual is not available in this Python environment: {exc}"
                ) from exc
            device = "cuda" if torch.cuda.is_available() else "cpu"
            try:
                self._model = ChatterboxMultilingualTTS.from_pretrained(device=device)
            except Exception as exc:
                raise TTSError(f"Failed to load ChatterboxMultilingualTTS on {device}: {exc}") from exc
        return self._model

    def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        out_wav: Path,
        language: str = "en",
        voice_ref_path: Optional[Path] = None,
        **kwargs: Any,
    ) -> TTSResult:
        model = self._get_model()
        exaggeration = float(kwargs.get("exaggeration", 0.5))
        cfg_weight = float(kwargs.get("cfg_weight", 0.5))
        temperature = float(kwargs.get("temperature", 0.8))

        resolved_ref = resolve_voice_ref_candidate(voice, voice_ref_path=voice_ref_path)
        ref_arg: Optional[str] = str(resolved_ref) if resolved_ref is not None else None

        try:
            gen_kwargs: Dict[str, Any] = {
                "language_id": (language or "en").split("-")[0].lower(),
                "exaggeration": exaggeration,
                "cfg_weight": cfg_weight,
                "temperature": temperature,
            }
            if ref_arg is not None:
                gen_kwargs["audio_prompt_path"] = ref_arg
            wav_tensor = model.generate(text, **gen_kwargs)
        except Exception as exc:
            raise TTSError(f"Chatterbox synthesis failed: {exc}") from exc

        if hasattr(wav_tensor, "detach"):
            wav_arr = wav_tensor.detach().cpu().numpy()
        else:
            wav_arr = wav_tensor

        sr = int(getattr(model, "sr", 24000))
        _write_pcm16_wav(out_wav, wav_arr, sr)
        true_dur = measure_wav_duration(out_wav)
        words = estimate_word_timings(text, true_dur)
        return TTSResult(
            wav_path=out_wav,
            audio_duration=true_dur,
            words=words,
            timing_source="estimated",
        )


class SilentFallbackEngine(TTSEngine):
    """TEST-ONLY TTS stub that writes deterministic speech-paced silent WAVs.

    Never used automatically in production; enabled only when explicitly requested
    for unit/end-to-end tests (`--silent-test`).
    """

    name = "silent_test"

    def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        out_wav: Path,
        language: str = "en",
        voice_ref_path: Optional[Path] = None,
        **kwargs: Any,
    ) -> TTSResult:
        words_list = [w for w in text.strip().split() if w]
        # Realistic speech pacing (~2.4 words/sec divided by speed, min 1.2s)
        est_dur = max(1.2, (len(words_list) / 2.4) / max(0.7, float(speed)))
        sample_rate = 24000
        total_frames = int(round(est_dur * sample_rate))
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(b"\x00\x00" * total_frames)
        true_dur = measure_wav_duration(out_wav)
        return TTSResult(
            wav_path=out_wav,
            audio_duration=true_dur,
            words=estimate_word_timings(text, true_dur),
            timing_source="estimated",
        )


def check_engine_imports() -> Dict[str, Dict[str, Any]]:
    """Verify whether Kokoro and Chatterbox can be imported without crashing."""
    status: Dict[str, Dict[str, Any]] = {}
    try:
        import kokoro  # type: ignore

        ver = getattr(kokoro, "__version__", "installed")
        status["kokoro"] = {"available": True, "version": str(ver), "error": None}
    except Exception as exc:
        status["kokoro"] = {"available": False, "version": None, "error": str(exc)}

    try:
        import chatterbox  # type: ignore

        ver = getattr(chatterbox, "__version__", "installed")
        status["chatterbox"] = {"available": True, "version": str(ver), "error": None}
    except Exception as exc:
        status["chatterbox"] = {"available": False, "version": None, "error": str(exc)}

    return status


def create_tts_engine(engine_name: str, silent_test: bool = False) -> TTSEngine:
    if silent_test:
        return SilentFallbackEngine()
    if engine_name == "kokoro":
        return KokoroEngine()
    if engine_name == "chatterbox":
        return ChatterboxEngine()
    raise TTSError(f"Unknown TTS engine: {engine_name}")


def synthesize_entry_cached(
    engine: TTSEngine,
    entry_index: int,
    text: str,
    voice: str,
    speed: float,
    language: str,
    audio_dir: Path,
    voice_ref_path: Optional[Path] = None,
    force_tts: bool = False,
    **engine_kwargs: Any,
) -> TTSResult:
    """Synthesize or load cached WAV for one entry (§12 step 3)."""
    if not text.strip():
        return TTSResult(wav_path=None, audio_duration=0.0, words=[], timing_source="silent", cached=True)

    audio_dir.mkdir(parents=True, exist_ok=True)
    wav_path = audio_dir / f"entry_{entry_index + 1:02d}.wav"
    meta_path = audio_dir / f"entry_{entry_index + 1:02d}.meta.json"

    ref_hash = ""
    effective_ref = resolve_voice_ref_candidate(voice, voice_ref_path=voice_ref_path) or voice_ref_path
    if effective_ref is not None and effective_ref.exists():
        ref_hash = hashlib.sha256(effective_ref.read_bytes()).hexdigest()[:16]

    cache_key = hashlib.sha256(
        json.dumps(
            {
                "engine": engine.name,
                "text": text,
                "voice": voice,
                "speed": round(float(speed), 4),
                "language": language,
                "ref_hash": ref_hash,
                "extra": engine_kwargs if engine.name == "chatterbox" else {},
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    if not force_tts and wav_path.exists() and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("cache_key") == cache_key:
                true_dur = measure_wav_duration(wav_path)
                words = [WordTiming(**w) for w in meta.get("words", [])]
                if not words:
                    words = estimate_word_timings(text, true_dur)
                return TTSResult(
                    wav_path=wav_path,
                    audio_duration=true_dur,
                    words=words,
                    timing_source=str(meta.get("timing_source", "estimated")),
                    cached=True,
                )
        except Exception:
            pass

    result = engine.synthesize(
        text=text,
        voice=voice,
        speed=speed,
        out_wav=wav_path,
        language=language,
        voice_ref_path=voice_ref_path,
        **engine_kwargs,
    )
    meta_payload = {
        "cache_key": cache_key,
        "engine": engine.name,
        "voice": voice,
        "speed": float(speed),
        "audio_duration": result.audio_duration,
        "timing_source": result.timing_source,
        "words": [{"word": w.word, "start": w.start, "end": w.end} for w in result.words],
    }
    meta_path.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")
    return result
