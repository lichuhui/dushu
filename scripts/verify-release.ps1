<#
.SYNOPSIS
    Runs or validates every release gate and fails closed on missing or failed evidence.

.DESCRIPTION
    By default runs each required suite through scripts/verify.ps1, then validates
    artifacts/verification/<Suite>/results.json. With -SkipRun it only validates
    existing evidence (useful offline and in fail-closed self-checks).
    Writes release-report.json into -Output and exits 0 only when every suite
    has ok=true with at least one recorded check.
#>
[CmdletBinding()]
param(
    [string]$Root,
    [string]$Output,
    [string]$EvidenceRoot,
    [switch]$SkipRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Continue'
$PSNativeCommandUseErrorActionPreference = $false

if (-not $Root) {
    $Root = Split-Path -Parent $PSScriptRoot
}
$Root = (Resolve-Path -LiteralPath $Root).Path
if (-not $Output) {
    $Output = Join-Path $Root 'artifacts/verification/release'
}
if (-not $EvidenceRoot) {
    $EvidenceRoot = Join-Path $Root 'artifacts/verification'
}
New-Item -ItemType Directory -Path $Output -Force | Out-Null
$verifyScript = Join-Path $Root 'scripts/verify.ps1'
$pwshExe = (Get-Process -Id $PID).Path

$requiredSuites = @(
    'Baseline',
    'CoreUnit',
    'UiUnit',
    'UiBuild',
    'DesktopLifecycle',
    'OnboardingE2E',
    'ImportRestartE2E',
    'RetrievalContinuityE2E',
    'MemoryModesE2E',
    'LanCollaborationE2E',
    'TaskRecoveryE2E',
    'DelegationVerticalSlice',
    'DeleteRestorePoc',
    'BackupRestoreUpdate',
    'Security',
    'Performance',
    'Soak24h',
    'Release'
)

$runs = New-Object System.Collections.Generic.List[object]
if (-not $SkipRun) {
    foreach ($suite in $requiredSuites) {
        Write-Host "==> verify $suite"
        $runLog = Join-Path $Output ("run-" + $suite + ".log")
        $lines = & $pwshExe -NoProfile -File $verifyScript -Root $Root -Suite $suite 2>&1 |
            ForEach-Object { $_.ToString() }
        $exitCode = $LASTEXITCODE
        $lines | Set-Content -LiteralPath $runLog -Encoding utf8
        $runs.Add([pscustomobject]@{
                suite     = $suite
                exit_code = $exitCode
                log       = $runLog
            })
    }
}

$problems = New-Object System.Collections.Generic.List[string]
$suiteResults = New-Object System.Collections.Generic.List[object]
foreach ($suite in $requiredSuites) {
    $evidenceDir = Join-Path $EvidenceRoot $suite
    $resultsPath = Join-Path $evidenceDir 'results.json'
    if (-not (Test-Path -LiteralPath $resultsPath)) {
        $problems.Add("missing evidence: $suite")
        $suiteResults.Add([pscustomobject]@{
                suite      = $suite
                present    = $false
                ok         = $false
                check_count = 0
                evidence   = $resultsPath
            })
        continue
    }
    try {
        $payload = Get-Content -LiteralPath $resultsPath -Raw -Encoding utf8 | ConvertFrom-Json
    }
    catch {
        $problems.Add("malformed results.json: $suite")
        $suiteResults.Add([pscustomobject]@{
                suite      = $suite
                present    = $true
                ok         = $false
                check_count = 0
                evidence   = $resultsPath
            })
        continue
    }
    $checkCount = @($payload.checks).Count
    $ok = ($payload.ok -eq $true) -and ($checkCount -gt 0)
    if (-not $ok) {
        $problems.Add("failed or empty evidence: $suite")
    }
    $suiteResults.Add([pscustomobject]@{
            suite      = $suite
            present    = $true
            ok         = $ok
            check_count = $checkCount
            evidence   = $resultsPath
        })
}
$measuredThresholds = New-Object System.Collections.Generic.List[object]
$performanceDir = Join-Path $EvidenceRoot 'Performance'
$performanceChecks = @(
    @{ File = 'cold-start.json'; Section = 'summary'; Metric = 'p95_seconds'; Threshold = 10.0; Label = 'core_ready_cold_start_p95_seconds' },
    @{ File = 'capacity.json'; Section = 'single_user_retrieval'; Metric = 'p95_seconds'; Threshold = 3.0; Label = 'single_user_retrieval_p95_seconds' },
    @{ File = 'capacity.json'; Section = 'concurrent_retrieval'; Metric = 'p95_seconds'; Threshold = 5.0; Label = 'concurrent_retrieval_p95_seconds' },
    @{ File = 'capacity.json'; Section = 'session_write'; Metric = 'p95_seconds'; Threshold = 0.5; Label = 'session_write_p95_seconds' }
)
foreach ($thresholdCheck in $performanceChecks) {
    $metricPath = Join-Path $performanceDir $thresholdCheck.File
    if (-not (Test-Path -LiteralPath $metricPath)) {
        $problems.Add("missing measured performance metric: $($thresholdCheck.File)")
        continue
    }
    try {
        $metricPayload = Get-Content -LiteralPath $metricPath -Raw -Encoding utf8 | ConvertFrom-Json
    }
    catch {
        $problems.Add("malformed measured performance metric: $($thresholdCheck.File)")
        continue
    }
    $sectionProp = $metricPayload.PSObject.Properties[$thresholdCheck.Section]
    $section = if ($null -ne $sectionProp) { $sectionProp.Value } else { $null }
    $measured = $null
    if ($null -ne $section) {
        $metricProp = $section.PSObject.Properties[$thresholdCheck.Metric]
        if ($null -ne $metricProp) {
            $measured = [double]$metricProp.Value
        }
    }
    $passed = ($null -ne $measured) -and ($measured -le [double]$thresholdCheck.Threshold) -and ($metricPayload.ok -eq $true)
    $measuredThresholds.Add([pscustomobject]@{
            metric    = $thresholdCheck.Label
            measured  = $measured
            threshold = [double]$thresholdCheck.Threshold
            ok        = $passed
            evidence  = $metricPath
        })
    if (-not $passed) {
        $problems.Add("performance threshold failed: $($thresholdCheck.Label)")
    }
}

# --- measured core-module coverage (Python / Rust / TypeScript, >= 80%) ------------
$coveragePath = Join-Path $EvidenceRoot 'Release/coverage-summary.json'
$coverageMetrics = @(
    @{ Language = 'python'; Key = 'statements_percent'; Label = 'python_core_statements_percent' },
    @{ Language = 'python'; Key = 'combined_percent'; Label = 'python_core_combined_percent' },
    @{ Language = 'typescript'; Key = 'statements_percent'; Label = 'typescript_core_statements_percent' },
    @{ Language = 'typescript'; Key = 'branches_percent'; Label = 'typescript_core_branches_percent' },
    @{ Language = 'typescript'; Key = 'functions_percent'; Label = 'typescript_core_functions_percent' },
    @{ Language = 'typescript'; Key = 'lines_percent'; Label = 'typescript_core_lines_percent' },
    @{ Language = 'rust'; Key = 'lines_percent'; Label = 'rust_core_lines_percent' },
    @{ Language = 'rust'; Key = 'regions_percent'; Label = 'rust_core_regions_percent' },
    @{ Language = 'rust'; Key = 'functions_percent'; Label = 'rust_core_functions_percent' }
)
if (-not (Test-Path -LiteralPath $coveragePath)) {
    $problems.Add('missing measured coverage summary: Release/coverage-summary.json')
    foreach ($metric in $coverageMetrics) {
        $measuredThresholds.Add([pscustomobject]@{
                metric    = $metric.Label
                measured  = $null
                threshold = 80.0
                ok        = $false
                evidence  = $coveragePath
            })
    }
}
else {
    try {
        $coverage = Get-Content -LiteralPath $coveragePath -Raw -Encoding utf8 | ConvertFrom-Json
        $coverageThreshold = [double]$coverage.threshold_percent
        foreach ($metric in $coverageMetrics) {
            $language = $coverage.languages.PSObject.Properties[$metric.Language].Value
            $value = [double]$language.metrics.PSObject.Properties[$metric.Key].Value
            $passed = ($coverage.ok -eq $true) -and ($language.ok -eq $true) -and ($value -ge $coverageThreshold)
            $measuredThresholds.Add([pscustomobject]@{
                    metric    = $metric.Label
                    measured  = $value
                    threshold = $coverageThreshold
                    ok        = $passed
                    evidence  = $coveragePath
                })
            if (-not $passed) {
                $problems.Add("coverage threshold failed: $($metric.Label)=$value < $coverageThreshold")
            }
        }
    }
    catch {
        $problems.Add('malformed measured coverage summary: Release/coverage-summary.json')
    }
}

# --- real 24-hour soak evidence (a short smoke cannot satisfy the gate) -------------
$soakPath = Join-Path $EvidenceRoot 'Soak24h/soak-result.json'
if (-not (Test-Path -LiteralPath $soakPath)) {
    $problems.Add('missing measured soak evidence: Soak24h/soak-result.json')
    $measuredThresholds.Add([pscustomobject]@{
            metric = 'soak_full_24h_seconds'; measured = $null; threshold = 86400.0; ok = $false; evidence = $soakPath
        })
}
else {
    try {
        $soak = Get-Content -LiteralPath $soakPath -Raw -Encoding utf8 | ConvertFrom-Json
        $elapsed = [double]$soak.duration_elapsed_seconds
        $full24h = ($soak.full_24h -eq $true) -and ($soak.require_full_24h -eq $true)
        $integrityOk = ($soak.integrity.sqlite_integrity_check -eq 'ok') -and
            ([int]$soak.integrity.duplicate_task_messages -eq 0) -and
            ([int]$soak.integrity.duplicate_task_notifications -eq 0)
        $soakPassed = $full24h -and ($elapsed -ge 86400.0) -and ($soak.ok -eq $true) -and $integrityOk
        $measuredThresholds.Add([pscustomobject]@{
                metric = 'soak_full_24h_seconds'; measured = $elapsed; threshold = 86400.0; ok = $soakPassed; evidence = $soakPath
            })
        if (-not $soakPassed) {
            $problems.Add("soak threshold failed: full_24h=$($soak.full_24h) elapsed=$elapsed integrity=$integrityOk")
        }
    }
    catch {
        $problems.Add('malformed measured soak evidence: Soak24h/soak-result.json')
    }
}

# --- clean install / in-place upgrade / uninstall evidence -------------------------
$installPath = Join-Path $EvidenceRoot 'InstallRelease/result.json'
if (-not (Test-Path -LiteralPath $installPath)) {
    $problems.Add('missing install/upgrade/uninstall evidence: InstallRelease/result.json')
    $measuredThresholds.Add([pscustomobject]@{
            metric = 'installer_package_mb'; measured = $null; threshold = 500.0; ok = $false; evidence = $installPath
        })
}
else {
    try {
        $install = Get-Content -LiteralPath $installPath -Raw -Encoding utf8 | ConvertFrom-Json
        $installMb = [double]$install.measurements.installer_mb
        $coldStartMs = [double]$install.measurements.cold_start_ms
        $checkMap = @{}
        foreach ($check in @($install.checks)) { $checkMap[[string]$check.name] = ($check.ok -eq $true) }
        $requiredInstallChecks = @(
            'installer-exit-zero', 'cold-start-core-ready', 'relaunch-after-erase',
            'upgrade-installer-exit-zero', 'upgrade-keeps-installed-exe',
            'upgrade-preserves-user-data-marker', 'upgrade-relaunch-core-ready',
            'uninstall-removes-program', 'uninstall-keeps-user-data'
        )
        $missingChecks = @($requiredInstallChecks | Where-Object { -not $checkMap.ContainsKey($_) -or -not $checkMap[$_] })
        $upgradeKind = if ($install.PSObject.Properties['upgrade_kind']) { [string]$install.upgrade_kind } else { '' }
        $installPassed = ($install.passed -eq $true) -and ($installMb -le 500.0) -and ($coldStartMs -le 60000.0) -and ($missingChecks.Count -eq 0)
        $measuredThresholds.Add([pscustomobject]@{
                metric = 'installer_package_mb'; measured = $installMb; threshold = 500.0; ok = $installPassed; evidence = $installPath
            })
        $measuredThresholds.Add([pscustomobject]@{
                metric = 'install_cold_start_ms'; measured = $coldStartMs; threshold = 60000.0; ok = ($coldStartMs -le 60000.0); evidence = $installPath
            })
        $measuredThresholds.Add([pscustomobject]@{
                metric = 'install_upgrade_uninstall_checks'; measured = [double]($requiredInstallChecks.Count - $missingChecks.Count); threshold = [double]$requiredInstallChecks.Count; ok = ($missingChecks.Count -eq 0); evidence = $installPath
            })
        if (-not $installPassed) {
            $problems.Add("install/upgrade/uninstall evidence failed: missing=[$($missingChecks -join ',')] kind=$upgradeKind")
        }
    }
    catch {
        $problems.Add('malformed install/upgrade/uninstall evidence: InstallRelease/result.json')
    }
}

if (-not $SkipRun) {
    foreach ($run in $runs) {
        if ($run.exit_code -ne 0) {
            $problems.Add("verify exited $($run.exit_code): $($run.suite)")
        }
    }
}

$report = [pscustomobject]@{
    generated_at = (Get-Date).ToString('o')
    project_root = $Root
    evidence_root = $EvidenceRoot
    executed = (-not $SkipRun)
    required_suites = $requiredSuites
    suites = $suiteResults.ToArray()
    measured_thresholds = $measuredThresholds.ToArray()
    runs = $runs.ToArray()
    ok = ($problems.Count -eq 0)
    problems = $problems.ToArray()
}
$reportPath = Join-Path $Output 'release-report.json'
$report | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $reportPath -Encoding utf8
Write-Host ("Release report: {0}" -f $reportPath)
if ($problems.Count -gt 0) {
    $problems | ForEach-Object { Write-Host ("  ! " + $_) }
    exit 1
}
Write-Host 'Release gate passed with complete evidence.'
exit 0