"""Microsoft Edge TTS backend: free, no API key, needs internet.

Default voice ``ru-RU-DmitryNeural``. Needs ``pip install edge-tts``.
"""

from __future__ import annotations

import asyncio
import io
import os
import threading
from typing import List

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

DEFAULT_VOICE = "ru-RU-DmitryNeural"
_VOICES = ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural", "ru-RU-DariyaNeural"]


def _rate(speed: float) -> str:
    pct = int(round((speed - 1.0) * 100))
    return f"{pct:+d}%"


async def _fetch(text: str, voice: str, rate: str) -> bytes:
    import edge_tts

    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
    comm = edge_tts.Communicate(text, voice, rate=rate, proxy=proxy, connect_timeout=5)
    out = bytearray()
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            out += chunk["data"]
    if not out:
        raise RuntimeError("Edge TTS returned no audio")
    return bytes(out)


def _run(coro):
    """Run a coroutine even if the caller already has an event loop (API server)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box: dict = {}

    def target():
        try:
            box["v"] = asyncio.run(coro)
        except BaseException as exc:  # re-raised in the caller thread
            box["e"] = exc

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join()
    if "e" in box:
        raise box["e"]
    return box["v"]


@TTSRegistry.register("edge_tts")
class EdgeTTSBackend(TTSBackend):
    backend_id = "edge_tts"

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str = DEFAULT_VOICE,
        speed: float = 1.0,
        output_format: str = "wav",
    ) -> TTSResult:
        voice = voice_id or DEFAULT_VOICE
        mp3 = _run(_fetch(text, voice, _rate(speed)))
        if output_format == "mp3":
            return TTSResult(audio=mp3, format="mp3", voice_id=voice,
                             metadata={"backend": "edge_tts"})
        import soundfile as sf  # libsndfile >= 1.1 decodes MP3

        data, sr = sf.read(io.BytesIO(mp3), dtype="float32")
        buf = io.BytesIO()
        sf.write(buf, data, sr, format="WAV", subtype="PCM_16")
        return TTSResult(
            audio=buf.getvalue(),
            format="wav",
            duration_seconds=len(data) / sr,
            voice_id=voice,
            sample_rate=sr,
            metadata={"backend": "edge_tts"},
        )

    def available_voices(self) -> List[str]:
        return list(_VOICES)

    def health(self) -> bool:
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            return False
        return True
