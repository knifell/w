"""Подключает русские голоса к OpenJarvis, замеряет их и включает выбранный.

Запускать питоном из окружения OpenJarvis:
    uv run --project %LOCALAPPDATA%\\OpenJarvis\\src python jarvis_voice.py all

Команды:
    patch            скопировать бэкенды libra/edge_tts/piper в openjarvis и зарегистрировать
    piper-voice      скачать русский голос Piper (ru_RU-dmitri-medium)
    bench [--out D]  замерить скорость каждого голоса, сохранить wav
    set BACKEND      включить голос в ~/.openjarvis/config.toml (libra|edge_tts|piper)
    say [TEXT]       озвучить фразу текущим голосом из конфига
    all              patch + piper-voice + bench + set (лучший) + say
"""

from __future__ import annotations

import argparse
import re
import shutil
import statistics
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMIT_S = 3.0  # дольше этого ждать ответ голосом неприятно
TEST_PHRASE = (
    "Привет! Я Джарвис, твой помощник. Сейчас открою YouTube и проверю GitHub. "
    "Всё готово, можно начинать."
)
FIRST_CHUNK = "Привет! Я Джарвис, твой помощник."
VOICE_IDS = {"libra": "jon", "edge_tts": "ru-RU-DmitryNeural", "piper": "ru_RU-dmitri-medium"}
MODULES = {"libra": "libra_tts", "edge_tts": "edge_tts_backend", "piper": "piper_tts"}
PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/dmitri/medium/"


# ---------------------------------------------------------------- patch
def _sub_once(path: Path, pattern: str, repl, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(pattern, repl, text, count=1, flags=re.S)
    if n == 0:
        raise SystemExit(f"[fail] не нашёл место для патча ({label}) в {path}")
    if new != text:
        path.write_text(new, encoding="utf-8")
        print(f"[ok]   {label}: {path.name}")
    else:
        print(f"[ok]   {label}: уже на месте")


def cmd_patch(_args) -> None:
    import openjarvis.speech as sp

    speech = Path(sp.__file__).parent
    for mod in MODULES.values():
        shutil.copy2(HERE / "speech" / f"{mod}.py", speech / f"{mod}.py")
    print(f"[ok]   бэкенды скопированы в {speech}")

    def add_modules(m):
        items = [s.strip().strip('"') for s in m.group(1).split(",") if s.strip()]
        for mod in MODULES.values():
            if mod not in items:
                items.append(mod)
        return "for _mod in (" + ", ".join(f'"{i}"' for i in items) + ")"

    _sub_once(speech / "__init__.py", r'for _mod in \(([^)]*kokoro_tts[^)]*)\)',
              add_modules, "регистрация бэкендов")

    disc = speech / "_tts_discovery.py"

    def order(m):
        items = [s.strip().strip('"') for s in m.group(1).split(",") if s.strip()]
        ours = ["edge_tts", "piper", "libra"]  # запасные: сеть -> офлайн-быстрый -> офлайн-качественный
        return "TTS_BACKEND_ORDER = (" + ", ".join(f'"{i}"' for i in ours + [i for i in items if i not in ours]) + ")"

    _sub_once(disc, r"TTS_BACKEND_ORDER = \(([^)]*)\)", order, "порядок запасных голосов")

    def defaults(m):
        body = m.group(0)
        for k, v in VOICE_IDS.items():
            if f'"{k}":' not in body:
                body = body.replace("{", "{\n    " + f'"{k}": "{v}",', 1)
        return body

    _sub_once(disc, r"BACKEND_DEFAULT_VOICE = \{.*?\}", defaults, "голоса по умолчанию")

    vc = speech.parent / "cli" / "_voice_chat.py"
    _sub_once(vc, r'_LOCAL_TTS_BACKENDS = frozenset\(\{[^}]*\}\)',
              '_LOCAL_TTS_BACKENDS = frozenset({"kokoro", "libra", "piper"})',
              "прогрев локальных голосов")


# ---------------------------------------------------------------- piper voice
def cmd_piper_voice(_args) -> None:
    d = Path.home() / ".openjarvis" / "voices"
    d.mkdir(parents=True, exist_ok=True)
    for name in ("ru_RU-dmitri-medium.onnx", "ru_RU-dmitri-medium.onnx.json"):
        dst = d / name
        if dst.is_file() and dst.stat().st_size > 0:
            print(f"[ok]   {name} уже скачан")
            continue
        print(f"[info] качаю {name}...")
        tmp = dst.with_suffix(dst.suffix + ".part")
        urllib.request.urlretrieve(PIPER_URL + name + "?download=true", tmp)
        tmp.replace(dst)
    print(f"[ok]   голос Piper в {d}")


# ---------------------------------------------------------------- bench
def _backend(key):
    import openjarvis.speech  # noqa: F401  регистрирует бэкенды
    from openjarvis.core.registry import TTSRegistry

    if not TTSRegistry.contains(key):
        return None, "не зарегистрирован (запусти patch)"
    b = TTSRegistry.get(key)()
    if not b.health():
        return None, "не готов (нет пакета или модели)"
    return b, ""


def cmd_bench(args) -> dict:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    print(f"\nЗамер: первая фраза ответа «{FIRST_CHUNK}» — столько ждёшь до начала звука.")
    for key in ("libra", "edge_tts", "piper"):
        b, why = _backend(key)
        if b is None:
            print(f"  {key:9} — пропущен: {why}")
            continue
        kw = {"voice_id": VOICE_IDS[key], "output_format": "wav"}
        try:
            t0 = time.perf_counter()
            b.synthesize("Ок.", **kw)  # загрузка модели / первое соединение
            load = time.perf_counter() - t0
            times = []
            for _ in range(3):
                t0 = time.perf_counter()
                r = b.synthesize(FIRST_CHUNK, **kw)
                times.append(time.perf_counter() - t0)
            full_t0 = time.perf_counter()
            full = b.synthesize(TEST_PHRASE, **kw)
            full_t = time.perf_counter() - full_t0
        except Exception as exc:
            print(f"  {key:9} — ошибка: {exc}")
            continue
        lat = statistics.median(times)
        (out / f"{key}.wav").write_bytes(full.audio)
        rtf = full_t / max(full.duration_seconds, 1e-6)
        res[key] = lat
        mark = "OK" if lat <= LIMIT_S else "медленно"
        print(f"  {key:9} — до звука {lat:5.2f} с [{mark}] | загрузка {load:5.1f} с | "
              f"вся фраза {full_t:5.1f} с на {full.duration_seconds:4.1f} с звука (x{rtf:.2f})")
    print(f"  wav-файлы: {out}")
    return res


def choose(res: dict) -> str | None:
    if res.get("libra", 99) <= LIMIT_S:
        return "libra"
    fast = [k for k in ("edge_tts", "piper") if res.get(k, 99) <= LIMIT_S]
    if fast:
        return fast[0]
    return min(res, key=res.get) if res else None


# ---------------------------------------------------------------- config
def _config_path() -> Path:
    from openjarvis.core.config import get_config_path

    return Path(get_config_path())


def cmd_set(args) -> None:
    backend = args.backend
    path = _config_path()
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    vals = {"tts_backend": backend, "voice_id": VOICE_IDS.get(backend, "")}
    m = re.search(r"(?m)^\[speech\][ \t]*\n(.*?)(?=^\[|\Z)", text, re.S)
    if m:
        body = m.group(1)
        for k, v in vals.items():
            line = f'{k} = "{v}"'
            if re.search(rf"(?m)^\s*#?\s*{k}\s*=.*$", body):
                body = re.sub(rf"(?m)^\s*#?\s*{k}\s*=.*$", line, body, count=1)
            else:
                body = line + "\n" + body
        text = text[: m.start(1)] + body + text[m.end(1):]
    else:
        text = text.rstrip() + "\n\n[speech]\n" + "".join(f'{k} = "{v}"\n' for k, v in vals.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        shutil.copy2(path, path.with_suffix(".toml.bak"))
    path.write_text(text, encoding="utf-8")
    print(f"[ok]   голос включён: [speech] tts_backend = \"{backend}\", voice_id = \"{vals['voice_id']}\" ({path})")


# ---------------------------------------------------------------- say
def cmd_say(args) -> None:
    from openjarvis.core.config import load_config
    from openjarvis.speech._tts_discovery import get_tts_backend, voice_preferences

    pref, voice, speed = voice_preferences(load_config())
    b = get_tts_backend(pref)
    if b is None:
        raise SystemExit("[fail] ни один голос не готов")
    if b.backend_id != pref:
        print(f"[warn] {pref} не готов, говорит запасной: {b.backend_id}")
        voice = VOICE_IDS.get(b.backend_id, "")
    text = args.text or TEST_PHRASE
    t0 = time.perf_counter()
    r = b.synthesize(text, voice_id=voice, speed=speed, output_format="wav")
    print(f"[ok]   {b.backend_id}/{voice}: {time.perf_counter() - t0:.2f} с на {r.duration_seconds:.1f} с звука")
    dst = Path(args.out) / "say.wav"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(r.audio)
    print(f"[ok]   сохранено: {dst}")
    try:
        from openjarvis.speech.voice_io import play_wav

        play_wav(r.audio)
    except Exception as exc:
        print(f"[warn] не смог проиграть ({exc}); открой файл вручную")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=str(Path.home() / ".openjarvis" / "voice-bench"))
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("patch")
    sub.add_parser("piper-voice")
    sub.add_parser("bench")
    s = sub.add_parser("set"); s.add_argument("backend", choices=list(VOICE_IDS))
    s = sub.add_parser("say"); s.add_argument("text", nargs="?")
    sub.add_parser("all")
    args = p.parse_args()
    if args.cmd == "all":
        cmd_patch(args)
        try:
            cmd_piper_voice(args)
        except Exception as exc:
            print(f"[warn] голос Piper не скачался: {exc}")
        best = choose(cmd_bench(args))
        if best is None:
            raise SystemExit("[fail] ни один голос не заработал — см. ошибки выше")
        print(f"\nВыбран: {best}" + ("" if best == "libra" else
              f" (Libra дольше {LIMIT_S:.0f} с до звука — оставлен запасным)"))
        args.backend = best
        cmd_set(args)
        args.text = None
        cmd_say(args)
    else:
        {"patch": cmd_patch, "piper-voice": cmd_piper_voice, "bench": cmd_bench,
         "set": cmd_set, "say": cmd_say}[args.cmd](args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
