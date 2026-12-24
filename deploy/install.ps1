$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
py -3.12 -m venv .venv
if ($LASTEXITCODE) { throw 'Python 3.12 required' }
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -c deploy/constraints.txt -e '.[dev]'
if ($LASTEXITCODE) { throw 'Install failed' }
if (!(Test-Path .env)) {
    & $python scripts/setup.py
    if ($LASTEXITCODE) { throw 'Check credentials and broker directory' }
}
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
