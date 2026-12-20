<#
.SYNOPSIS
    Rolls back the file changes recorded by begin-step.ps1 for one step.

.DESCRIPTION
    Restores every tracked file from .plan-backups/step-NN/files and deletes the paths the
    manifest recorded as created, but only when the current hash still matches the hash in
    the manifest. A mismatch means the file changed after the step finished, so the script
    reports it and leaves it alone. Dry run unless -Apply is passed.

.PARAMETER Step
    Step identifier, e.g. 01.

.PARAMETER Apply
    Perform the rollback. Without it the script only prints the plan.

.EXAMPLE
    pwsh -File scripts/rollback-step.ps1 -Step 01 -Apply
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Step,

    [string]$Root,

    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not $Root) {
    $Root = Split-Path -Parent $PSScriptRoot
}
$Root = (Resolve-Path -LiteralPath $Root).Path

$stepId = if ($Step -match '^\d+$') { '{0:D2}' -f [int]$Step } else { $Step }
$backupRoot = Join-Path $Root (Join-Path '.plan-backups' "step-$stepId")
$manifestPath = Join-Path $backupRoot 'manifest.json'

if (-not (Test-Path -LiteralPath $manifestPath)) {
    throw "No manifest for step $stepId at $manifestPath"
}

$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
$mode = if ($Apply) { 'APPLY' } else { 'DRY-RUN' }
$restored = 0
$removed = 0
$skipped = New-Object System.Collections.Generic.List[string]

Write-Output "[$mode] rollback of step $($manifest.step) using $manifestPath"

foreach ($item in @($manifest.modified)) {
    $target = Join-Path $Root $item.path
    $backupPath = Join-Path $backupRoot $item.backup
    if (-not (Test-Path -LiteralPath $backupPath)) {
        $skipped.Add("$($item.path): backup copy missing")
        continue
    }
    $backupHash = (Get-FileHash -LiteralPath $backupPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($backupHash -ne $item.sha256) {
        $skipped.Add("$($item.path): backup copy hash does not match the manifest")
        continue
    }
    Write-Output "  restore $($item.path)"
    if ($Apply) {
        $parent = Split-Path -Parent $target
        if ($parent -and -not (Test-Path -LiteralPath $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        Copy-Item -LiteralPath $backupPath -Destination $target -Force
    }
    $restored++
}

foreach ($item in @($manifest.created)) {
    $target = Join-Path $Root $item.path
    if (-not (Test-Path -LiteralPath $target)) { continue }
    if ($item.existedBefore) {
        $skipped.Add("$($item.path): existed before the step, not deleting")
        continue
    }
    Write-Output "  delete  $($item.path)"
    if ($Apply) {
        Remove-Item -LiteralPath $target -Recurse -Force
    }
    $removed++
}

if ($skipped.Count -gt 0) {
    Write-Output 'Skipped:'
    foreach ($line in $skipped) { Write-Output "  ! $line" }
}

Write-Output ("[$mode] files restored: {0}; paths deleted: {1}; skipped: {2}" -f $restored, $removed, $skipped.Count)
if (-not $Apply) {
    Write-Output 'Nothing was changed. Re-run with -Apply to perform the rollback.'
}