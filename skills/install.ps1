<#
.SYNOPSIS
    Installs the skills of this folder for Claude (Claude Code, Claude Desktop's Code tab).

.DESCRIPTION
    Copies each skill folder (one with a SKILL.md) to the user's skills,
    %USERPROFILE%\.claude\skills\<name>, replacing an earlier copy. Run it again
    after a skill changed, for example after a migration updated archimate-db-sql.

.PARAMETER Target
    The skills folder to install into. Default: %USERPROFILE%\.claude\skills.

.EXAMPLE
    .\skills\install.ps1
#>
param(
    [string]$Target = (Join-Path $env:USERPROFILE ".claude\skills")
)
$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path $Target | Out-Null
foreach ($skill in Get-ChildItem -Path $PSScriptRoot -Directory) {
    if (-not (Test-Path (Join-Path $skill.FullName "SKILL.md"))) { continue }
    $dest = Join-Path $Target $skill.Name
    if (Test-Path $dest) { Remove-Item -Recurse -Force -Path $dest }
    Copy-Item -Recurse -Path $skill.FullName -Destination $dest
    Write-Host "Installed $($skill.Name) -> $dest"
}
