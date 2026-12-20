#requires -Version 7.4
<#
.SYNOPSIS
    Measures Rust core-module line/region/function coverage for the desktop lifecycle core and host.

.DESCRIPTION
    Compiles the Tauri-independent desktop lifecycle core crate with `-C instrument-coverage`,
    runs its real integration tests in a disposable target directory outside the repository,
    merges the raw profiles with llvm-profdata and writes normalized metrics to
    `rust-coverage.json`. The lifecycle crate is the shell supervision core; generated
    dependency code is excluded by path filter.
#>
[CmdletBinding()]
param(
    [string]$Root,
    [string]$OutDir,
    [double]$Threshold = 80
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$PSNativeCommandUseErrorActionPreference = $false

if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).Path
if (-not $OutDir) { $OutDir = Join-Path $Root 'artifacts/verification/Release' }
if (-not [System.IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $Root $OutDir }
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

$cargo = (Get-Command cargo -ErrorAction Stop).Source
$profdata = (Get-Command llvm-profdata -ErrorAction Stop).Source
$llvmCov = (Get-Command llvm-cov -ErrorAction Stop).Source
$targetDir = Join-Path $env:TEMP 'dushu-rust-coverage-lifecycle-target'
$profrawDir = Join-Path $OutDir 'rust-profraw'
if (Test-Path -LiteralPath $profrawDir) { Remove-Item -LiteralPath $profrawDir -Recurse -Force }
New-Item -ItemType Directory -Path $profrawDir -Force | Out-Null

$previousFlags = $env:RUSTFLAGS
$previousProfile = $env:LLVM_PROFILE_FILE
$env:RUSTFLAGS = if ($previousFlags) { "$previousFlags -C instrument-coverage" } else { '-C instrument-coverage' }
$env:LLVM_PROFILE_FILE = Join-Path $profrawDir 'dushu-%p-%m.profraw'

$lifecycleManifest = Join-Path $Root 'src-tauri/lifecycle/Cargo.toml'

try {
    & $cargo test --manifest-path $lifecycleManifest --target-dir $targetDir
    if ($LASTEXITCODE -ne 0) { throw "instrumented lifecycle tests failed with exit $LASTEXITCODE" }

    $profiles = @(Get-ChildItem -LiteralPath $profrawDir -Filter '*.profraw' -File | Select-Object -ExpandProperty FullName)
    if ($profiles.Count -eq 0) { throw 'no Rust coverage profiles were produced' }
    $merged = Join-Path $OutDir 'rust-coverage.profdata'
    & $profdata merge -sparse @profiles -o $merged
    if ($LASTEXITCODE -ne 0) { throw "llvm-profdata merge failed with exit $LASTEXITCODE" }

    $deps = Join-Path $targetDir 'debug/deps'
    $objects = @(
        Get-ChildItem -LiteralPath $deps -Filter 'sidecar_lifecycle-*.exe' -File -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty FullName -Unique
    )
    if ($objects.Count -eq 0) { throw "no Rust lifecycle test executable found under $deps" }

    $exportText = & $llvmCov export --summary-only --instr-profile=$merged @objects --ignore-filename-regex='.*(\.cargo|rustlib|target).*'
    if ($LASTEXITCODE -ne 0) { throw "llvm-cov export failed with exit $LASTEXITCODE" }
    $exportPath = Join-Path $OutDir 'rust-coverage-raw.json'
    $exportText | Set-Content -LiteralPath $exportPath -Encoding utf8
    $export = ($exportText -join "`n") | ConvertFrom-Json

    $totals = $export.data[0].totals
    $linesPct = [math]::Round([double]$totals.lines.percent, 2)
    $regionsPct = [math]::Round([double]$totals.regions.percent, 2)
    $functionsPct = [math]::Round([double]$totals.functions.percent, 2)
    $ok = ($linesPct -ge $Threshold) -and ($regionsPct -ge $Threshold) -and ($functionsPct -ge $Threshold)

    $result = [ordered]@{
        generated_at = (Get-Date).ToString('o')
        language = 'rust'
        threshold = $Threshold
        ok = $ok
        scope = @(
            'src-tauri/lifecycle/src/lib.rs'
        )
        metrics = [ordered]@{
            lines_percent = $linesPct
            regions_percent = $regionsPct
            functions_percent = $functionsPct
            lines = [ordered]@{ count = $totals.lines.count; covered = $totals.lines.covered }
            regions = [ordered]@{ count = $totals.regions.count; covered = $totals.regions.covered }
            functions = [ordered]@{ count = $totals.functions.count; covered = $totals.functions.covered }
            branches = [ordered]@{ count = $totals.branches.count; covered = $totals.branches.covered; note = 'LLVM Windows instrumentation reports regions rather than branch counters' }
        }
        objects = @($objects | ForEach-Object { Split-Path -Leaf $_ })
        evidence = 'rust-coverage-raw.json'
    }
    $result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $OutDir 'rust-coverage.json') -Encoding utf8
    Write-Output ("Rust coverage: lines={0}% regions={1}% functions={2}% ok={3}" -f $linesPct, $regionsPct, $functionsPct, $ok)
    if (-not $ok) { exit 1 }
}
finally {
    if ($null -eq $previousFlags) { Remove-Item Env:RUSTFLAGS -ErrorAction SilentlyContinue } else { $env:RUSTFLAGS = $previousFlags }
    if ($null -eq $previousProfile) { Remove-Item Env:LLVM_PROFILE_FILE -ErrorAction SilentlyContinue } else { $env:LLVM_PROFILE_FILE = $previousProfile }
}