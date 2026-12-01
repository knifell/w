"""Piper TTS backend: free, offline, very fast on CPU.

Voice model: ``PIPER_VOICE`` env var (path to .onnx), else
``~/.openjarvis/voices/ru_RU-dmitri-medium.onnx``. Needs ``pip install piper-tts``.
Note: Piper's Russian voices read Latin-script words with Russian phonetics.
"""

from __future__ import annotations

import io
import os
import threading
import wave
from pathlib import Path
from typing import Any, Dict, List

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

DEFAULT_VOICE = "ru_RU-dmitri-medium"
_CACHE: Dict[str, Any] = {}
_LOCK = threading.Lock()


def voices_dir() -> Path:
    return Path.home() / ".openjarvis" / "voices"


def _voice_path(voice_id: str) -> Path:
    env = os.environ.get("PIPER_VOICE")
    if env and (not voice_id or voice_id == Path(env).stem):
        return Path(env)
    return voices_dir() / f"{voice_id or DEFAULT_VOICE}.onnx"


def _load(path: Path) -> Any:
    with _LOCK:
        key = str(path)
        if key not in _CACHE:
            from piper import PiperVoice

            _CACHE[key] = PiperVoice.load(path)
        return _CACHE[key]


@TTSRegistry.register("piper")
class PiperTTSBackend(TTSBackend):
    backend_id = "piper"

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str = DEFAULT_VOICE,
        speed: float = 1.0,
        output_format: str = "wav",
    ) -> TTSResult:
        from piper import SynthesisConfig

        voice = _load(_voice_path(voice_id))
        cfg = SynthesisConfig(length_scale=1.0 / max(speed, 0.1))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            voice.synthesize_wav(text, wf, syn_config=cfg)
        audio = buf.getvalue()
        with wave.open(io.BytesIO(audio)) as wf:
            sr, n = wf.getframerate(), wf.getnframes()
        return TTSResult(audio=audio, format="wav", duration_seconds=n / sr,
                         voice_id=voice_id or DEFAULT_VOICE, sample_rate=sr,
                         metadata={"backend": "piper"})

    def available_voices(self) -> List[str]:
        return sorted(p.stem for p in voices_dir().glob("*.onnx"))

    def health(self) -> bool:
        try:
            import piper  # noqa: F401
        except ImportError:
            return False
        return _voice_path(DEFAULT_VOICE).is_file()
