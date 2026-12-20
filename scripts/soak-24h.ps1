#requires -Version 7.4
<#
.SYNOPSIS
    Runs the continuous mixed import/query/task/restart soak workload.

.DESCRIPTION
    Defaults to the 24-hour release soak and writes artifacts/verification/Soak24h/soak-result.json.
    Use -AllowShort only for disposable smoke validation; a short run never counts as 24h evidence.
    All data is written under the output directory's disposable data-<run> folder.
#>
param(
    [string]$Root,
    [int]$DurationSeconds = 86400,
    [double]$CycleSeconds = 30,
    [int]$ImportEveryCycles = 20,
    [int]$RestartEveryCycles = 60,
    [string]$Output = 'artifacts/verification/Soak24h',
    [switch]$AllowShort
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).Path
$uv = (Get-Command uv -ErrorAction Stop).Source
$soakTest = Join-Path $Root 'core/tests/soak/test_soak_workload.py'
if (-not (Test-Path -LiteralPath $soakTest)) { throw "soak test missing: $soakTest" }
$outputPath = if ([System.IO.Path]::IsPathRooted($Output)) { $Output } else { Join-Path $Root $Output }

$env:DUSHU_RUN_SOAK = '1'
$env:DUSHU_SOAK_DURATION_SECONDS = [string]$DurationSeconds
$env:DUSHU_SOAK_CYCLE_SECONDS = [string]$CycleSeconds
$env:DUSHU_SOAK_IMPORT_EVERY_CYCLES = [string]$ImportEveryCycles
$env:DUSHU_SOAK_RESTART_EVERY_CYCLES = [string]$RestartEveryCycles
$env:DUSHU_SOAK_REQUIRE_FULL = if ($AllowShort) { '0' } else { '1' }
$env:DUSHU_SOAK_OUTPUT = $outputPath

& $uv --directory (Join-Path $Root 'core') run --frozen pytest $soakTest -q -s
exit $LASTEXITCODE