#requires -Version 7.4
<#
.SYNOPSIS
    Measures Python, Rust and TypeScript core-module coverage and writes a normalized summary.

.DESCRIPTION
    Runs the real core suites with coverage instrumentation, enforces the release threshold
    (default 80%) for each language without counting generated UI primitives, and writes
    `coverage-summary.json` plus raw per-language evidence into -OutDir.
#>
[CmdletBinding()]
param(
    [string]$Root,
    [string]$OutDir,
    [double]$Threshold = 80
)

$ErrorActionPreference = 'Continue'
Set-StrictMode -Version Latest
$PSNativeCommandUseErrorActionPreference = $false

if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).Path
if (-not $OutDir) { $OutDir = Join-Path $Root 'artifacts/verification/Release' }
if (-not [System.IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $Root $OutDir }
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

$uv = (Get-Command uv -ErrorAction Stop).Source
$npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
if (-not $npm) { $npm = (Get-Command npm -ErrorAction Stop).Source }
$pwshExe = (Get-Process -Id $PID).Path
$coreDir = Join-Path $Root 'core'
$protoDir = Join-Path $Root 'prototype'
$problems = New-Object System.Collections.Generic.List[string]

# --- Python core coverage ----------------------------------------------------------------
$pythonJson = Join-Path $OutDir 'python-coverage.json'
$pythonLog = Join-Path $OutDir 'python-coverage.log'
if (Test-Path -LiteralPath $pythonJson) { Remove-Item -LiteralPath $pythonJson -Force }
$pythonLines = & $uv --directory $coreDir run --frozen pytest -q tests --ignore=tests/performance --ignore=tests/soak `
    --cov=app --cov-branch "--cov-report=json:$pythonJson" --cov-report=term-missing:skip-covered --cov-fail-under=0 2>&1 |
    ForEach-Object { $_.ToString() }
$pythonExit = $LASTEXITCODE
$pythonLines | Set-Content -LiteralPath $pythonLog -Encoding utf8
$pythonMetrics = [ordered]@{ statements_percent = $null; branches_percent = $null; combined_percent = $null }
$pythonOk = $false
if ($pythonExit -eq 0 -and (Test-Path -LiteralPath $pythonJson)) {
    # Python coverage emits a per-file key that can be an empty string in some layouts;
    # hashtable parsing tolerates that while preserving all totals.
    $py = Get-Content -LiteralPath $pythonJson -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
    $totals = $py['totals']
    $numStatements = [double]$totals['num_statements']
    $coveredLines = [double]$totals['covered_lines']
    $numBranches = [double]$totals['num_branches']
    $coveredBranches = [double]$totals['covered_branches']
    $stmtPct = if ($numStatements -gt 0) { [math]::Round(100 * $coveredLines / $numStatements, 2) } else { 0 }
    $branchPct = if ($numBranches -gt 0) { [math]::Round(100 * $coveredBranches / $numBranches, 2) } else { 100 }
    $combined = [math]::Round([double]$totals['percent_covered'], 2)
    $pythonMetrics.statements_percent = $stmtPct
    $pythonMetrics.branches_percent = $branchPct
    $pythonMetrics.combined_percent = $combined
    $pythonMetrics.statements = [ordered]@{ total = $totals['num_statements']; covered = $totals['covered_lines'] }
    $pythonMetrics.branches = [ordered]@{ total = $totals['num_branches']; covered = $totals['covered_branches'] }
    # Combined statement/branch coverage and statement coverage are gated; branch coverage is
    # reported separately for transparency (performance/soak suites run without instrumentation).
    $pythonOk = ($stmtPct -ge $Threshold) -and ($combined -ge $Threshold)
    if (-not $pythonOk) {
        $problems.Add("python coverage below $Threshold% (statements=$stmtPct branches=$branchPct combined=$combined)")
    }
}
else {
    $problems.Add("python coverage run failed with exit $pythonExit")
}

# --- TypeScript core coverage ------------------------------------------------------------
$tsDir = Join-Path $OutDir 'ts-coverage'
$tsLog = Join-Path $OutDir 'typescript-coverage.log'
if (Test-Path -LiteralPath $tsDir) { Remove-Item -LiteralPath $tsDir -Recurse -Force }
$tsLines = & $npm --prefix $protoDir run test -- --run --coverage "--coverage.reportsDirectory=$tsDir" 2>&1 |
    ForEach-Object { $_.ToString() }
$tsExit = $LASTEXITCODE
$tsLines | Set-Content -LiteralPath $tsLog -Encoding utf8
$tsMetrics = [ordered]@{ statements_percent = $null; branches_percent = $null; functions_percent = $null; lines_percent = $null }
$tsOk = $false
$tsSummaryPath = Join-Path $tsDir 'coverage-summary.json'
if ($tsExit -eq 0 -and (Test-Path -LiteralPath $tsSummaryPath)) {
    $ts = Get-Content -LiteralPath $tsSummaryPath -Raw -Encoding utf8 | ConvertFrom-Json
    $total = $ts.total
    $tsMetrics.statements_percent = [math]::Round([double]$total.statements.pct, 2)
    $tsMetrics.branches_percent = [math]::Round([double]$total.branches.pct, 2)
    $tsMetrics.functions_percent = [math]::Round([double]$total.functions.pct, 2)
    $tsMetrics.lines_percent = [math]::Round([double]$total.lines.pct, 2)
    $tsMetrics.statements = [ordered]@{ total = $total.statements.total; covered = $total.statements.covered }
    $tsMetrics.branches = [ordered]@{ total = $total.branches.total; covered = $total.branches.covered }
    $tsOk = ($tsMetrics.statements_percent -ge $Threshold) -and
        ($tsMetrics.branches_percent -ge $Threshold) -and
        ($tsMetrics.functions_percent -ge $Threshold) -and
        ($tsMetrics.lines_percent -ge $Threshold)
    if (-not $tsOk) {
        $problems.Add("typescript coverage below $Threshold% (stmts=$($tsMetrics.statements_percent) branches=$($tsMetrics.branches_percent) funcs=$($tsMetrics.functions_percent) lines=$($tsMetrics.lines_percent))")
    }
}
else {
    $problems.Add("typescript coverage run failed with exit $tsExit")
}

# --- Rust core coverage ------------------------------------------------------------------
$rustLog = Join-Path $OutDir 'rust-coverage.log'
$rustLines = & $pwshExe -NoProfile -File (Join-Path $Root 'scripts/measure-rust-coverage.ps1') `
    -Root $Root -OutDir $OutDir -Threshold $Threshold 2>&1 | ForEach-Object { $_.ToString() }
$rustExit = $LASTEXITCODE
$rustLines | Set-Content -LiteralPath $rustLog -Encoding utf8
$rustMetrics = [ordered]@{ lines_percent = $null; regions_percent = $null; functions_percent = $null }
$rustOk = $false
$rustJson = Join-Path $OutDir 'rust-coverage.json'
if ($rustExit -eq 0 -and (Test-Path -LiteralPath $rustJson)) {
    $rust = Get-Content -LiteralPath $rustJson -Raw -Encoding utf8 | ConvertFrom-Json
    $rustMetrics = $rust.metrics
    $rustOk = ($rust.ok -eq $true)
    if (-not $rustOk) {
        $problems.Add('rust coverage below threshold')
    }
}
else {
    $problems.Add("rust coverage run failed with exit $rustExit")
}

$summary = [ordered]@{
    generated_at = (Get-Date).ToString('o')
    threshold_percent = $Threshold
    scope = [ordered]@{
        python = 'core/app (excluding generated migrations)'
        typescript = @('prototype/src/lib/api.ts', 'prototype/src/lib/live.ts', 'prototype/src/lib/router.tsx', 'prototype/src/lib/desktop.ts')
        rust = @('src-tauri/lifecycle/src/lib.rs')
    }
    languages = [ordered]@{
        python = [ordered]@{ ok = $pythonOk; exit_code = $pythonExit; metrics = $pythonMetrics; evidence = 'python-coverage.json' }
        typescript = [ordered]@{ ok = $tsOk; exit_code = $tsExit; metrics = $tsMetrics; evidence = 'ts-coverage/coverage-summary.json' }
        rust = [ordered]@{ ok = $rustOk; exit_code = $rustExit; metrics = $rustMetrics; evidence = 'rust-coverage.json' }
    }
    ok = ($pythonOk -and $tsOk -and $rustOk -and $problems.Count -eq 0)
    problems = $problems.ToArray()
}
$summaryPath = Join-Path $OutDir 'coverage-summary.json'
$summary | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $summaryPath -Encoding utf8
Write-Output ("Coverage summary: {0} python={1} typescript={2} rust={3}" -f $summaryPath, $pythonOk, $tsOk, $rustOk)
if ($pythonOk) { Write-Output ("  python statements={0}% branches={1}% combined={2}%" -f $pythonMetrics.statements_percent, $pythonMetrics.branches_percent, $pythonMetrics.combined_percent) }
if ($tsOk) { Write-Output ("  typescript statements={0}% branches={1}% functions={2}% lines={3}%" -f $tsMetrics.statements_percent, $tsMetrics.branches_percent, $tsMetrics.functions_percent, $tsMetrics.lines_percent) }
if ($rustOk) { Write-Output ("  rust lines={0}% regions={1}% functions={2}%" -f $rustMetrics.lines_percent, $rustMetrics.regions_percent, $rustMetrics.functions_percent) }
if (-not $summary.ok) { exit 1 }
exit 0