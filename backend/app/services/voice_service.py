"""Voice helpers: optional local Whisper transcription and Windows SAPI synthesis."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import platform
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from ..config import TTS_DIR
from ..utils import clean_text

logger = logging.getLogger("jarvis.voice")


class VoiceService:
    def __init__(self, settings_service: Any):
        self.settings = settings_service
        self._whisper_models: dict[str, Any] = {}
        self._whisper_error: str | None = None
        self._probe_whisper()
        self._cleanup_tts()

    # ---------- capability detection ----------
    def _probe_whisper(self) -> None:
        if importlib.util.find_spec("faster_whisper") is None:
            self._whisper_available = False
            self._whisper_reason = "faster-whisper is not installed. Run: pip install -r backend/requirements-voice.txt"
        else:
            try:
                import faster_whisper  # noqa: F401

                self._whisper_available = True
                self._whisper_reason = None
            except Exception as exc:  # noqa: BLE001
                self._whisper_available = False
                self._whisper_reason = f"faster-whisper could not be imported: {exc}"

    @staticmethod
    def system_tts_available() -> tuple[bool, str]:
        if platform.system() != "Windows":
            return False, "System TTS uses Windows SAPI. On this platform, use the browser voice."
        if not shutil.which("powershell") and not shutil.which("pwsh"):
            return False, "PowerShell was not found, so Windows SAPI speech is unavailable."
        return True, "Windows SAPI speech is available."

    def status(self) -> dict[str, Any]:
        sys_available, sys_reason = self.system_tts_available()
        return {
            "stt": {
                "browser": True,
                "whisper": self._whisper_available,
                "whisper_reason": self._whisper_reason,
            },
            "tts": {
                "browser": True,
                "system": sys_available,
                "system_reason": sys_reason,
            },
            "wake_word_available": True,
        }

    # ---------- speech to text ----------
    def _transcribe_sync(self, audio_path: Path, model_name: str) -> dict[str, Any]:
        from faster_whisper import WhisperModel

        model = self._whisper_models.get(model_name)
        if model is None:
            model = WhisperModel(model_name, device="cpu", compute_type="int8")
            self._whisper_models[model_name] = model
        segments, info = model.transcribe(str(audio_path), beam_size=1, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
        return {
            "text": text,
            "provider": "whisper",
            "language": getattr(info, "language", None) or "en",
            "model": model_name,
        }

    async def transcribe(self, data: bytes, filename: str = "audio.webm") -> dict[str, Any]:
        if not self._whisper_available:
            raise RuntimeError(self._whisper_reason or "Whisper is not available")
        if not data:
            raise ValueError("Audio file is empty")
        if len(data) > 40 * 1024 * 1024:
            raise ValueError("Audio file is too large (maximum 40 MB)")
        model_name = self.settings.get()["voice"].get("whisper_model", "base") or "base"
        suffix = Path(filename or "audio.webm").suffix or ".webm"
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(data)
                tmp_path = Path(tmp.name)
            return await asyncio.to_thread(self._transcribe_sync, tmp_path, model_name)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Transcription failed: {exc}") from exc
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    # ---------- text to speech ----------
    def _speak_system_sync(self, text: str, rate: float, volume: float) -> Path:
        script_path = TTS_DIR / f"speak-{uuid.uuid4().hex}.ps1"
        wav_path = TTS_DIR / f"speech-{uuid.uuid4().hex}.wav"
        txt_path = TTS_DIR / f"speak-{uuid.uuid4().hex}.txt"
        txt_path.write_text(text, encoding="utf-8")
        # Text is read from a file so user content is never interpolated into PowerShell code.
        script = (
            "Add-Type -AssemblyName System.Speech\n"
            "$text = Get-Content -Raw -Encoding UTF8 -LiteralPath $env:JARVIS_TTS_TEXT\n"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
            "$s.Rate = [int]$env:JARVIS_TTS_RATE\n"
            "$s.Volume = [int]$env:JARVIS_TTS_VOLUME\n"
            "$s.SetOutputToWaveFile($env:JARVIS_TTS_OUT)\n"
            "$s.Speak($text)\n"
            "$s.Dispose()\n"
        )
        script_path.write_text(script, encoding="utf-8")
        env = {
            **__import__("os").environ,
            "JARVIS_TTS_TEXT": str(txt_path),
            "JARVIS_TTS_OUT": str(wav_path),
            "JARVIS_TTS_RATE": str(max(-10, min(10, int(round((rate - 1.0) * 5))))),
            "JARVIS_TTS_VOLUME": str(max(0, min(100, int(round(volume * 100))))),
        }
        exe = shutil.which("powershell") or shutil.which("pwsh") or "powershell"
        try:
            proc = subprocess.run(
                [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
                capture_output=True,
                text=True,
                timeout=45,
                env=env,
            )
            if proc.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size == 0:
                detail = (proc.stderr or proc.stdout or "").strip()[:300]
                raise RuntimeError(detail or "Windows SAPI returned no audio")
            return wav_path
        finally:
            for path in (script_path, txt_path):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    async def speak(self, text: str) -> dict[str, Any]:
        clean = clean_text(text, 5000)
        if not clean:
            raise ValueError("Text to speak cannot be empty")
        settings = self.settings.get()["voice"]
        if settings.get("tts_provider", "browser") != "system":
            return {"mode": "browser"}
        available, reason = self.system_tts_available()
        if not available:
            raise RuntimeError(reason)
        wav_path = await asyncio.to_thread(
            self._speak_system_sync, clean, float(settings.get("rate", 1.0)), float(settings.get("volume", 0.9))
        )
        return {"mode": "audio", "url": f"/api/voice/audio/{wav_path.name}"}

    @staticmethod
    def _cleanup_tts() -> None:
        cutoff = time.time() - 3600
        try:
            for path in TTS_DIR.glob("speech-*.wav"):
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
        except OSError:
            pass
