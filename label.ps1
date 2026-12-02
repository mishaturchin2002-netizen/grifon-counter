$ErrorActionPreference = 'Stop'
$app = Join-Path $PSScriptRoot '02 Программа/app'
$python = Join-Path $app '.venv/Scripts/python.exe'
& $python -B (Join-Path $app 'label_video.py')
exit $LASTEXITCODE
