param([string]$Python = "", [switch]$Engines)
$ErrorActionPreference = 'Stop'
$app = Join-Path $PSScriptRoot '02 Программа/app'
$local = Join-Path $app '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $local -PathType Leaf)) {
    $options = @()
    if (-not $Python) {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            $Python = 'py'
            $options += '-3.12'
        } elseif (Get-Command python -ErrorAction SilentlyContinue) {
            $Python = 'python'
        } else {
            throw 'Установите Python 3.12 и повторите запуск или укажите его путь через -Python.'
        }
    }
    & $Python @options -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))"
    if ($LASTEXITCODE) { throw 'Для этой сборки нужен Python 3.12.' }
    & $Python @options -m venv (Join-Path $app '.venv')
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
$requirements = if ($Engines) { 'requirements-benchmark.txt' } else { 'requirements.txt' }
& $local -m pip install -r (Join-Path $app $requirements)
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $local -B (Join-Path $app 'install_model.py')
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ($Engines) {
    & $local -B (Join-Path $app 'export_models.py')
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
Write-Host 'Готово. Откройте START-vNext.3.bat.'
