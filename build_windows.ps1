$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    throw "Chưa có .venv. Hãy tạo venv và cài requirements trước."
}
if (-not (Test-Path ".\tools\ffmpeg\bin\ffmpeg.exe") -or
    -not (Test-Path ".\tools\ffmpeg\bin\ffprobe.exe")) {
    throw "Thiếu FFmpeg bundle trong tools\ffmpeg\bin."
}

$stagingDist = ".\dist_release"
$stagingBuild = ".\build_release"
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean `
    --distpath $stagingDist --workpath $stagingBuild video_processor.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build thất bại." }

$zip = ".\dist\VideoProcessor-Windows-x64.zip"
if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
tar.exe -a -c -f $zip -C $stagingDist VideoProcessor
if ($LASTEXITCODE -ne 0) { throw "Không tạo được ZIP." }

Get-FileHash -Algorithm SHA256 -LiteralPath $zip
