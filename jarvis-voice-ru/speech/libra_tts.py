"""Libra TTS backend: free, local (ONNX on CPU), one voice for Russian + English.

Defaults chosen by the user: voice ``jon``, style ``cheerful``, pace normal, seed 0.
Model folder: ``LIBRA_MODEL_DIR`` env var, else the path below. Needs
``pip install "libra-tts[onnx] @ https://github.com/ekambrar100/Libra-TTS/archive/refs/heads/main.zip"``.
"""

from __future__ import annotations

import io
import logging
import os
import threading
from pathlib import Path
from typing import Any, List, Optional

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

logger = logging.getLogger(__name__)

_DEFAULT_MODEL_DIR = r"C:\Users\KING\Desktop\МонтажКлод\Мульт\models\libra"
_VOICES = ["nina", "sofia", "aliya", "maya", "omar", "jon", "bob", "sam"]
DEFAULT_VOICE = "jon"
DEFAULT_STYLE = "cheerful"
DEFAULT_SEED = 0

# OpenJarvis builds a fresh backend instance on every lookup, so the 1.7 GB
# model is cached per process, not per instance.
_MODEL: Optional[Any] = None
_MODEL_LOCK = threading.Lock()


def model_dir() -> Path:
    return Path(os.environ.get("LIBRA_MODEL_DIR") or _DEFAULT_MODEL_DIR)


def _load() -> Any:
    global _MODEL
    with _MODEL_LOCK:
        if _MODEL is None:
            from libra_tts import LibraTTS

            threads = int(os.environ.get("LIBRA_THREADS", "0")) or os.cpu_count()
            logger.info("Loading Libra TTS from %s", model_dir())
            _MODEL = LibraTTS(str(model_dir()), backend="onnx", threads=threads)
        return _MODEL


def _pace(speed: float) -> Optional[str]:
    if speed >= 1.15:
        return "fast"
    if speed <= 0.85:
        return "slow"
    return None  # normal


@TTSRegistry.register("libra")
class LibraTTSBackend(TTSBackend):
    """Libra TTS 0.3B via ONNX Runtime (CPU)."""

    backend_id = "libra"

    def __init__(self, *, style: str = "", seed: Optional[int] = None) -> None:
        self._style = style or os.environ.get("LIBRA_STYLE", DEFAULT_STYLE)
        self._seed = DEFAULT_SEED if seed is None else seed

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str = DEFAULT_VOICE,
        speed: float = 1.0,
        output_format: str = "wav",
    ) -> TTSResult:
        import soundfile as sf

        tts = _load()
        voice = voice_id if voice_id in _VOICES else DEFAULT_VOICE
        audio = tts.synthesize(
            text,
            voice=voice,
            lang="auto",  # each run by its script: Cyrillic -> ru, Latin -> en
            style=self._style,
            pace=_pace(speed),
            seed=self._seed,
        )
        buf = io.BytesIO()
        sf.write(buf, audio, tts.sample_rate, format="WAV", subtype="PCM_16")
        return TTSResult(
            audio=buf.getvalue(),
            format="wav",
            duration_seconds=len(audio) / tts.sample_rate,
            voice_id=voice,
            sample_rate=tts.sample_rate,
            metadata={"backend": "libra", "style": self._style, "seed": self._seed},
        )

    def available_voices(self) -> List[str]:
        return list(_VOICES)

    def health(self) -> bool:
        try:
            import libra_tts  # noqa: F401
        except ImportError:
            return False
        d = model_dir()
        return (d / "config.json").is_file() and (d / "onnx" / "talker.onnx").is_file()
