[CmdletBinding()]
param(
    [ValidateSet('setup', 'start', 'stop', 'status', 'check', 'run', 'migrate', 'worker', 'test', 'integration', 'smoke', 'web-build', 'demo', 'delivery')]
    [string]$Action = 'setup'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$projectPython = Join-Path $projectRoot '.venv/Scripts/python.exe'
$env:PYTHONUTF8 = '1'

Push-Location -LiteralPath $projectRoot
try {
    if ($Action -eq 'setup') {
        $uvCommand = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue
        if ($uvCommand) {
            $uvPath = $uvCommand.Source
        } else {
            $uvPath = Join-Path $env:USERPROFILE '.local/bin/uv.exe'
        }
        if (-not (Test-Path -LiteralPath $uvPath)) {
            throw 'uv is required. See https://docs.astral.sh/uv/getting-started/installation/'
        }
        & $uvPath sync --locked
        if ($LASTEXITCODE -ne 0) { throw 'Dependency synchronization failed.' }
    }

    if (-not (Test-Path -LiteralPath $projectPython)) {
        throw 'The project environment is missing. Run this script with setup first.'
    }
    if ($Action -eq 'check') {
        & $projectPython scripts/check_environment.py
    } elseif ($Action -eq 'run') {
        & $projectPython -m app
    } elseif ($Action -eq 'migrate') {
        & $projectPython -m alembic upgrade head
    } elseif ($Action -eq 'worker') {
        & $projectPython -m app.modules.imports.worker
    } elseif ($Action -eq 'test') {
        & $projectPython -m pytest -q -m 'not integration'
    } elseif ($Action -eq 'integration') {
        & $projectPython scripts/test_integration.py
    } elseif ($Action -eq 'web-build') {
        pnpm --dir frontend install --frozen-lockfile
        if ($LASTEXITCODE -ne 0) { throw 'Frontend install failed.' }
        pnpm --dir frontend build
    } elseif ($Action -eq 'demo') {
        & $projectPython scripts/seed_demo.py
    } elseif ($Action -eq 'delivery') {
        & $projectPython scripts/verify_delivery.py
    } elseif ($Action -eq 'smoke') {
        & $projectPython scripts/smoke_foundation.py
    } else {
        & $projectPython scripts/local_postgres.py $Action
    }
    if ($LASTEXITCODE -ne 0) { throw "Development operation failed: $Action" }

    if ($Action -eq 'setup') {
        & $projectPython scripts/check_environment.py
        if ($LASTEXITCODE -ne 0) { throw 'The real database check failed.' }
    }
} finally {
    Pop-Location
}
