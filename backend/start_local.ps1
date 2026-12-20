$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & .\backend\.venv\Scripts\python.exe -m backend.local_intake
    if ($LASTEXITCODE) { throw 'PulseBridge API exited with an error.' }
} finally {
    Pop-Location
}
