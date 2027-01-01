$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (Get-Command python -ErrorAction SilentlyContinue) {
    python -c "import sys; sys.exit(sys.version_info[:2] != (3,12))"
    $usePath = $LASTEXITCODE -eq 0
}
if ($usePath) { python -m venv .venv } else { py -3.12 -m venv .venv }
if ($LASTEXITCODE) { throw 'Python 3.12 required' }
$python = Join-Path $PWD '.venv\Scripts\python.exe'
& $python -c "import sys; assert sys.version_info[:2] == (3,12); print(sys.version)"
if ($LASTEXITCODE) { throw 'Wrong interpreter' }
& $python -m pip install -c deploy/constraints.txt -e '.[dev]'
if ($LASTEXITCODE) { throw 'Install failed' }
if (!(Test-Path .env)) {
    & $python scripts/setup.py
    if ($LASTEXITCODE) { throw 'Check credentials and broker directory' }
}
if (!(Test-Path config/mqtt/users.passwd)) { throw 'Incomplete credential pair' }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
icacls .env /inheritance:r /grant:r "${identity}:(F)"
if ($LASTEXITCODE) { throw 'Unable to restrict local credentials' }
& $python -m pip check
if ($LASTEXITCODE) { throw 'Dependency mismatch' }
& $python -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
