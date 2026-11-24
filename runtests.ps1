<#
.SYNOPSIS
    Checks the API before a release: lint, the suite on SQLite and on MariaDB,
    the migrations on MariaDB, and with -WithClients the suites of the
    ArchiMate Browser and the ArchiMate MCP server against this API.

.DESCRIPTION
    An item counts as done only when all of it passes (see PLAN.md). The steps:

      1. Lint: python -m ruff check . (ruff.toml).
      2. The suite on a throwaway SQLite file.
      3. The migrations on MariaDB: upgrade to head, down to base, up to head
         and down to base again, on an empty scratch database. The SQLite
         migration tests cover the details; this proves the chain runs on
         MariaDB (open point O10 of PLAN.md).
      4. The suite on MariaDB, in the same scratch database: every table in it
         is dropped when the run ends.
      5. With -WithClients: ..\ArchiMateBrowser\runtests.ps1 and
         ..\ArchiMateMCP\runtests.ps1. Both start the API from this folder, so
         they test this working copy.

    The tests that need the real model run when REAL_MODEL_XML is set, or
    when ..\test_data\model.xml exists.

.PARAMETER MariaDbUrl
    SQLAlchemy URL of the scratch MariaDB database, for example
    mysql+pymysql://user:password@localhost:3306/scratch
    Defaults to the environment variable TEST_MARIADB_URL. Without either,
    steps 3 and 4 are skipped and the script fails, unless -SqliteOnly is given.

.PARAMETER SqliteOnly
    Skip steps 3 and 4.

.PARAMETER WithClients
    Also run step 5.

.PARAMETER PytestArgs
    Passed on to pytest, for example  -PytestArgs '-k','paging'

.EXAMPLE
    .\runtests.ps1 -SqliteOnly -WithClients

.EXAMPLE
    .\runtests.ps1 -MariaDbUrl mysql+pymysql://archi:archi@localhost:3306/scratch -WithClients
#>
[CmdletBinding()]
param(
    [string]$MariaDbUrl = $env:TEST_MARIADB_URL,
    [switch]$SqliteOnly,
    [switch]$WithClients,
    [string[]]$PytestArgs = @('-q', '-p', 'no:cacheprovider')
)

Set-Location $PSScriptRoot
$previousDbUrl = $env:DB_URL
$previousRealModel = $env:REAL_MODEL_XML
$results = [System.Collections.Generic.List[object]]::new()

function Step([string]$Name, [scriptblock]$Run) {
    Write-Host ""
    Write-Host "=== $Name ===" -ForegroundColor Cyan
    $started = Get-Date
    $global:LASTEXITCODE = 0
    $ok = $true
    try { & $Run } catch { Write-Host $_ -ForegroundColor Red; $ok = $false }
    if ($LASTEXITCODE -ne 0) { $ok = $false }
    $results.Add([pscustomobject]@{ Step = $Name; Result = $(if ($ok) { 'passed' } else { 'FAILED' });
                                     Seconds = [int]((Get-Date) - $started).TotalSeconds })
}

function Skip([string]$Name, [string]$Why) {
    Write-Host ""
    Write-Host "=== ${Name}: skipped ($Why) ===" -ForegroundColor Yellow
    $results.Add([pscustomobject]@{ Step = $Name; Result = "skipped: $Why"; Seconds = 0 })
}

if (-not $env:REAL_MODEL_XML) {
    $realModel = Join-Path (Split-Path $PSScriptRoot -Parent) "test_data\model.xml"
    if (Test-Path $realModel) { $env:REAL_MODEL_XML = $realModel }
}

try {
    Step "Lint (ruff)" { python -m ruff check . }

    Step "Suite on SQLite" {
        Remove-Item Env:DB_URL -ErrorAction SilentlyContinue
        python -m pytest @PytestArgs
    }

    if ($SqliteOnly) {
        Skip "Migrations on MariaDB" "-SqliteOnly"
        Skip "Suite on MariaDB" "-SqliteOnly"
    } elseif (-not $MariaDbUrl) {
        Write-Host ""
        Write-Host "MariaDB runs skipped: pass -MariaDbUrl or set TEST_MARIADB_URL (or -SqliteOnly)." -ForegroundColor Yellow
        $results.Add([pscustomobject]@{ Step = "MariaDB"; Result = "FAILED: no -MariaDbUrl"; Seconds = 0 })
    } else {
        $env:DB_URL = $MariaDbUrl
        Step "Migrations on MariaDB" {
            foreach ($target in @("upgrade head", "downgrade base", "upgrade head", "downgrade base")) {
                Write-Host "alembic $target"
                $words = $target -split ' '
                python -m alembic @words
                if ($LASTEXITCODE -ne 0) {
                    throw "alembic $target failed (see above). The scratch database must exist and be empty before this step."
                }
            }
        }
        Step "Suite on MariaDB" { python -m pytest @PytestArgs }
    }

    if ($WithClients) {
        $parent = Split-Path $PSScriptRoot -Parent
        foreach ($client in @("ArchiMateBrowser", "ArchiMateMCP")) {
            $script = Join-Path $parent "$client\runtests.ps1"
            if (Test-Path $script) {
                Remove-Item Env:DB_URL -ErrorAction SilentlyContinue
                Step "$client against this API" { & $script }
            } else {
                $results.Add([pscustomobject]@{ Step = "$client against this API"; Result = "FAILED: $script not found"; Seconds = 0 })
            }
        }
    }
}
finally {
    if ($null -ne $previousDbUrl) { $env:DB_URL = $previousDbUrl } else { Remove-Item Env:DB_URL -ErrorAction SilentlyContinue }
    if ($null -ne $previousRealModel) { $env:REAL_MODEL_XML = $previousRealModel } else { Remove-Item Env:REAL_MODEL_XML -ErrorAction SilentlyContinue }
}

Write-Host ""
$results | Format-Table -AutoSize | Out-String | Write-Host
if ($results | Where-Object { $_.Result -like 'FAILED*' }) {
    Write-Host "FAILED." -ForegroundColor Red
    exit 1
}
Write-Host "All steps passed." -ForegroundColor Green
exit 0
