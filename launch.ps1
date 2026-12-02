param([string]$DemoVideo = '')
$ErrorActionPreference = 'Stop'
$app = Join-Path $PSScriptRoot '02 Программа/app'
$localPython = Join-Path $app '.venv/Scripts/python.exe'
$python = $localPython
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Запустите setup.bat из папки 02 Программа/app, затем повторите запуск.'
}
$launchArgs = @('-B', (Join-Path $app 'operator_app.py'))
if ($DemoVideo) { $launchArgs += @('--demo-video', $DemoVideo) }
& $python @launchArgs
exit $LASTEXITCODE
