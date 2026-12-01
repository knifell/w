# Русский голос для OpenJarvis (бесплатно)

## Что стоит по умолчанию
`src/openjarvis/speech/tts.py` — только базовый класс. Выбор голоса задают
`core/config.py` (`[speech] tts_backend = "kokoro"`, `voice_id = "bm_george"`) и
`speech/_tts_discovery.py` (порядок запасных: kokoro → openai_tts → cartesia → elevenlabs).

- **Kokoro** — локальный и бесплатный, ключ не нужен, но **русского в нём нет**
  (языки en, zh, ja, fr, it, pt, hi, es).
- OpenAI TTS, Cartesia, ElevenLabs — платные, нужны ключи (`OPENAI_API_KEY` и т. д.).
- Для утренней сводки (`[digest]`) по умолчанию стоит `tts_backend = "cartesia"` (платный).

## Что добавлено
| бэкенд | голос | интернет | заметки |
|---|---|---|---|
| `libra` | jon, cheerful, seed 0 | нет | лучшее качество, читает русский и английский одним голосом; на CPU медленный |
| `edge_tts` | ru-RU-DmitryNeural | да | бесплатно, без ключа, быстрый |
| `piper` | ru_RU-dmitri-medium | нет | очень быстрый (≈0,1 с), английские слова читает с русским акцентом |

Если основной голос не работает, OpenJarvis переходит на следующий: edge_tts → piper → libra → kokoro.

## Установка
```powershell
powershell -ExecutionPolicy Bypass -File .\setup-voice.ps1
```
Скрипт: запускает install.ps1 → `jarvis doctor` → ставит пакеты → подключает бэкенды →
скачивает голос Piper → замеряет скорость всех трёх голосов → включает Libra, если до звука
≤ 3 с, иначе самый быстрый → говорит проверочную фразу → снова `jarvis doctor`.

Сменить голос вручную:
```powershell
uv run --project "$env:LOCALAPPDATA\OpenJarvis\src" python jarvis_voice.py set libra
```

После обновления OpenJarvis (`install.ps1 -Force`) запустите `setup-voice.ps1 -SkipInstall` ещё раз.
Перед `-Force` уберите патч: `git -C "$env:LOCALAPPDATA\OpenJarvis\src" checkout -- src`.
