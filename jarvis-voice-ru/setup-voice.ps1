<#
  Установка OpenJarvis + бесплатный русский голос.
  Запуск (PowerShell, из папки jarvis-voice-ru):
      powershell -ExecutionPolicy Bypass -File .\setup-voice.ps1
  Флаги:
      -SkipInstall   не запускать install.ps1 (OpenJarvis уже стоит)
      -LibraDir      папка модели Libra (по умолчанию МонтажКлод\Мульт\models\libra)
#>
param(
    [switch] $SkipInstall,
    [string] $LibraDir = "$env:USERPROFILE\Desktop\МонтажКлод\Мульт\models\libra"
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = if ($env:OPENJARVIS_HOME) { $env:OPENJARVIS_HOME } else { Join-Path $env:LOCALAPPDATA 'OpenJarvis' }
$src  = Join-Path $root 'src'

function Step($t) { Write-Host "`n=== $t ===" -ForegroundColor Cyan }

# 1. OpenJarvis через официальный install.ps1
if (-not $SkipInstall) {
    Step '1/5 install.ps1'
    $inst = Join-Path $env:TEMP 'openjarvis-install.ps1'
    Invoke-RestMethod 'https://raw.githubusercontent.com/open-jarvis/OpenJarvis/main/deploy/windows/install.ps1' -OutFile $inst
    & powershell -ExecutionPolicy Bypass -File $inst -SkipService
    if ($LASTEXITCODE -ne 0) { throw "install.ps1 завершился с кодом $LASTEXITCODE" }
    $env:Path = [Environment]::ExpandEnvironmentVariables(
        [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User'))
}
if (-not (Test-Path (Join-Path $src 'pyproject.toml'))) { throw "OpenJarvis не найден в $src" }

# 2. jarvis doctor
Step '2/5 jarvis doctor'
& uv run --project $src jarvis doctor

# 3. Пакеты голосов в окружение OpenJarvis
Step '3/5 пакеты: edge-tts, piper-tts, libra-tts[onnx]'
$py = Join-Path $src '.venv\Scripts\python.exe'
& uv pip install --python $py edge-tts piper-tts soundfile sounddevice `
    "libra-tts[onnx] @ https://github.com/ekambrar100/Libra-TTS/archive/refs/heads/main.zip"
if ($LASTEXITCODE -ne 0) { throw 'uv pip install не прошёл' }

# 4. Модель Libra
Step '4/5 модель Libra'
if (Test-Path (Join-Path $LibraDir 'onnx\talker.onnx')) {
    [Environment]::SetEnvironmentVariable('LIBRA_MODEL_DIR', $LibraDir, 'User')
    $env:LIBRA_MODEL_DIR = $LibraDir
    Write-Host "[ok]   $LibraDir"
} else {
    Write-Host "[warn] нет $LibraDir\onnx\talker.onnx — Libra будет пропущена" -ForegroundColor Yellow
}

# 5. Патч, замер, выбор голоса, проверочная фраза
Step '5/5 голоса: замер и включение'
& uv run --project $src python (Join-Path $here 'jarvis_voice.py') all
if ($LASTEXITCODE -ne 0) { throw 'jarvis_voice.py all не прошёл' }

Step 'jarvis doctor (повторно)'
& uv run --project $src jarvis doctor
Write-Host "`nГотово. Голосовой чат: jarvis chat --voice. Сменить голос: " -NoNewline
Write-Host "uv run --project `"$src`" python `"$here\jarvis_voice.py`" set libra|edge_tts|piper" -ForegroundColor Green
