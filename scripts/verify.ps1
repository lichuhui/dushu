<#
.SYNOPSIS
    Runs one verification suite for the Dushu P0 build and writes machine-readable evidence.

.DESCRIPTION
    Every suite runs real commands only. A suite passes only when every check exits 0,
    a machine-readable results.json is written, and a human-readable log is kept per check.
    Suites that belong to a later plan step are declared but refuse to run, so a missing
    suite can never be mistaken for a pass.

.PARAMETER Suite
    Suite name. Baseline is the Step 01 gate.

.PARAMETER Root
    Project root. Defaults to the parent directory of scripts/.

.PARAMETER OutDir
    Evidence directory. Defaults to artifacts/verification/<Suite>.

.EXAMPLE
    pwsh -File scripts/verify.ps1 -Suite Baseline
#>
[CmdletBinding()]
param(
    [ValidateSet(
        'Baseline',
        'Harness',
        'CoreUnit',
        'RustLifecycle',
        'UiUnit',
        'UiBuild',
        'SecurityBoundary',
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
        'Performance',
        'Security',
        'Soak24h',
        'Release'
    )]
    [string]$Suite = 'Baseline',

    [string]$Root,

    [string]$OutDir
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Continue'
$PSNativeCommandUseErrorActionPreference = $false
$global:LASTEXITCODE = 0

if (-not $Root) {
    $Root = Split-Path -Parent $PSScriptRoot
}
$Root = (Resolve-Path -LiteralPath $Root).Path
if (-not $OutDir) {
    $OutDir = Join-Path $Root (Join-Path 'artifacts/verification' $Suite)
}
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

$Uv = (Get-Command uv -ErrorAction Stop).Source
$Cargo = (Get-Command cargo -ErrorAction SilentlyContinue)
$Cargo = if ($Cargo) { $Cargo.Source } else { $null }
$Npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
if (-not $Npm) { $Npm = (Get-Command npm -ErrorAction Stop).Source }
$PwshExe = (Get-Process -Id $PID).Path

$pendingSuites = @{}

if ($pendingSuites.ContainsKey($Suite)) {
    $owner = $pendingSuites[$Suite]
    Write-Error "Suite '$Suite' is owned by $owner and is not implemented yet. Refusing to report a pass."
    exit 2
}

$checks = New-Object System.Collections.Generic.List[object]

function Invoke-Check {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @()
    )

    $logPath = Join-Path $OutDir "$Name.log"
    $started = Get-Date
    Write-Host "==> $Name"
    $commandLine = "$FilePath $($Arguments -join ' ')"
    $lines = @()
    $exitCode = 0

    try {
        $lines = & $FilePath @Arguments 2>&1 | ForEach-Object { $_.ToString() }
        $exitCode = $LASTEXITCODE
    }
    catch {
        $lines = @("Unhandled error: $($_.Exception.Message)")
        $exitCode = 1
    }
    finally {
        $duration = [int]((Get-Date) - $started).TotalMilliseconds
        $lines | Set-Content -LiteralPath $logPath -Encoding utf8
        $lines | ForEach-Object { Write-Host "    $_" }
        $checks.Add([pscustomobject]@{
                name        = $Name
                command     = $commandLine
                exit_code   = $exitCode
                duration_ms = $duration
                log         = $logPath
            })
        if ($exitCode -ne 0) { Write-Host "    FAILED (exit $exitCode)" }
    }
}

function Invoke-HarnessSelfCheck {
    $tmp = Join-Path $env:TEMP ("dushu-harness-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    $problems = New-Object System.Collections.Generic.List[string]
    $completed = $false

    try {
        & $Uv --directory (Join-Path $Root 'core') sync --frozen 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) {
            $problems.Add('uv sync --frozen failed; harness self-check cannot run')
            return
        }

        $failing = Join-Path $tmp 'test_deliberate_failure.py'
        $passing = Join-Path $tmp 'test_deliberate_pass.py'
        @'
def test_deliberate_failure():
    assert False, "this test must fail so the runner proves it detects failure"
'@ | Set-Content -LiteralPath $failing -Encoding utf8
        @'
def test_deliberate_pass():
    assert 1 + 1 == 2
'@ | Set-Content -LiteralPath $passing -Encoding utf8

        & $Uv --directory (Join-Path $Root 'core') run --frozen pytest $failing -q 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) { $problems.Add('runner reported success for a deliberately failing pytest test') }

        & $Uv --directory (Join-Path $Root 'core') run --frozen pytest $passing -q 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { $problems.Add('runner reported failure for a passing pytest test') }

        & $PwshExe -NoProfile -Command 'exit 3' 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 3) { $problems.Add("child exit code was not propagated (expected 3, got $LASTEXITCODE)") }

        # rollback must restore a tracked file and delete a created one without touching neighbours
        $sandbox = Join-Path $tmp 'root'
        New-Item -ItemType Directory -Path (Join-Path $sandbox 'scripts') -Force | Out-Null
        New-Item -ItemType Directory -Path (Join-Path $sandbox 'prototype') -Force | Out-Null
        Copy-Item -Path (Join-Path $PSScriptRoot '*.ps1') -Destination (Join-Path $sandbox 'scripts') -Force
        $sample = Join-Path $sandbox 'prototype/sample.json'
        $neighbour = Join-Path $sandbox 'prototype/neighbour.json'
        $createdFile = Join-Path $sandbox 'prototype/created.json'
        Set-Content -LiteralPath $sample -Value 'original' -Encoding utf8
        Set-Content -LiteralPath $neighbour -Value 'untouched' -Encoding utf8

        & $PwshExe -NoProfile -File (Join-Path $sandbox 'scripts/begin-step.ps1') -Step '07' -Root $sandbox `
            -Track 'prototype/sample.json' -WillCreate 'prototype/created.json' 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { $problems.Add('begin-step.ps1 failed on the self-check fixture') }

        Set-Content -LiteralPath $sample -Value 'modified' -Encoding utf8
        Set-Content -LiteralPath $createdFile -Value 'created by step' -Encoding utf8
        & $PwshExe -NoProfile -File (Join-Path $sandbox 'scripts/rollback-step.ps1') -Step '07' -Root $sandbox -Apply 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { $problems.Add('rollback-step.ps1 failed on the self-check fixture') }

        if ((Get-Content -LiteralPath $sample -Raw).Trim() -ne 'original') { $problems.Add('rollback did not restore the tracked file') }
        if (Test-Path -LiteralPath $createdFile) { $problems.Add('rollback did not delete a created file') }
        if ((Get-Content -LiteralPath $neighbour -Raw).Trim() -ne 'untouched') { $problems.Add('rollback modified an unrelated file') }

        $completed = $true
    }
    catch {
        $problems.Add("self-check threw: $($_.Exception.Message)")
    }
    finally {
        if (-not $completed -and $problems.Count -eq 0) {
            $problems.Add('self-check did not complete; treating the suite as failed rather than vacuously passing')
        }
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }

    return $problems.ToArray()
}

$startedAt = Get-Date

switch ($Suite) {
    'Harness' {
        $problems = @(Invoke-HarnessSelfCheck)
        $logPath = Join-Path $OutDir 'harness-self-check.log'
        if ($problems.Count -eq 0) {
            'harness self-check passed' | Set-Content -LiteralPath $logPath -Encoding utf8
        }
        else {
            $problems | Set-Content -LiteralPath $logPath -Encoding utf8
            $problems | ForEach-Object { Write-Host "    ! $_" }
        }
        $checks.Add([pscustomobject]@{
                name        = 'harness-self-check'
                command     = 'internal: fail detection, exit propagation, backup/rollback round trip'
                exit_code   = $(if ($problems.Count -eq 0) { 0 } else { 1 })
                duration_ms = 0
                log         = $logPath
            })
    }
    'CoreUnit' {
        Invoke-Check -Name 'core-sync' -FilePath $Uv -Arguments @('--directory', (Join-Path $Root 'core'), 'sync', '--frozen')
        Invoke-Check -Name 'core-lint' -FilePath $Uv -Arguments @('--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'ruff', 'check', '.')
        Invoke-Check -Name 'core-format' -FilePath $Uv -Arguments @('--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'ruff', 'format', '--check', '.')
        Invoke-Check -Name 'core-pytest' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest', '-q',
            "--junitxml=$(Join-Path $OutDir 'core-pytest.xml')"
        )
    }
    'UiUnit' {
        Invoke-Check -Name 'ui-vitest' -FilePath $Npm -Arguments @('--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run')
    }
    'RustLifecycle' {
        if (-not $Cargo) {
            $checks.Add([pscustomobject]@{
                    name        = 'cargo-missing'
                    command     = 'cargo test --manifest-path src-tauri/lifecycle/Cargo.toml'
                    exit_code   = 1
                    duration_ms = 0
                    log         = ''
                })
        }
        else {
            Invoke-Check -Name 'rust-lifecycle' -FilePath $Cargo -Arguments @(
                'test',
                '--manifest-path', (Join-Path $Root 'src-tauri/lifecycle/Cargo.toml')
            )
        }
    }
    'UiBuild' {
        Invoke-Check -Name 'ui-build' -FilePath $Npm -Arguments @('--prefix', (Join-Path $Root 'prototype'), 'run', 'build')
        Invoke-Check -Name 'ui-lint' -FilePath $Npm -Arguments @('--prefix', (Join-Path $Root 'prototype'), 'run', 'lint')
    }
    'DesktopLifecycle' {
        # Step 02b gate: shell host logic, private runtime packaging, launcher contract,
        # NSIS installer install/launch/crash-recovery/erase/uninstall round trip.
        if ($Cargo) {
            Invoke-Check -Name 'rust-host' -FilePath $Cargo -Arguments @(
                'test', '--manifest-path', (Join-Path $Root 'src-tauri/Cargo.toml')
            )
        }
        else {
            $checks.Add([pscustomobject]@{
                    name        = 'cargo-missing'
                    command     = 'cargo test --manifest-path src-tauri/Cargo.toml'
                    exit_code   = 1
                    duration_ms = 0
                    log         = ''
                })
        }
        Invoke-Check -Name 'runtime-prepare' -FilePath $PwshExe -Arguments @(
            '-NoProfile', '-File', (Join-Path $Root 'scripts/prepare-runtime.ps1')
        )
        Invoke-Check -Name 'runtime-bundle-launch' -FilePath $PwshExe -Arguments @(
            '-NoProfile', '-File', (Join-Path $Root 'scripts/test-runtime.ps1')
        )
        $bundleDir = Join-Path $Root 'src-tauri/target/release/bundle/nsis'
        $installer = Get-ChildItem -LiteralPath $bundleDir -Filter '*.exe' -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($null -eq $installer) {
            Invoke-Check -Name 'tauri-build' -FilePath $Npm -Arguments @(
                '--prefix', $Root, 'run', 'tauri', '--', 'build'
            )
        }
        Invoke-Check -Name 'installer-roundtrip' -FilePath $PwshExe -Arguments @(
            '-NoProfile', '-File', (Join-Path $Root 'scripts/test-install.ps1'), '-Suite', 'RuntimePoc'
        )
    }
    'SecurityBoundary' {
        # Step 03 gate: identity/ACL units, adapter boundary units, real Cognee ACL matrix +
        # revocation, no-default-user and metadata/file encryption evidence. Each check runs in
        # its own pytest process so Cognee's import-time configuration is isolated per temp dir.
        Invoke-Check -Name 'security-unit-auth-acl' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/unit/test_auth.py', 'tests/unit/test_permissions.py', '-q'
        )
        Invoke-Check -Name 'security-adapter-unit' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/test_cognee_adapter.py', 'tests/test_cognee_config.py',
            'tests/test_storage_migrations.py', '-q'
        )
        Invoke-Check -Name 'security-integration-acl-revocation' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_cognee_acl.py', 'tests/integration/test_revocation.py', '-q'
        )
        Invoke-Check -Name 'security-no-default-user-encryption' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/security/test_no_default_user.py', 'tests/security/test_encryption.py', '-q'
        )
        Invoke-Check -Name 'cognee-config-snapshot' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'python',
            '-c', "import json, pathlib; data=json.loads(pathlib.Path(r'$Root/docs/cognee-config-snapshot.json').read_text(encoding='utf-8')); assert data['cognee_release']=='1.6.16' and data['pin']=='cognee==1.6.16'; print('snapshot ok')"
        )
    }
    'OnboardingE2E' {
        # Step 04 gate: real persisted owner setup + storage self-test within 60s, isolated
        # account switching, no-model management, L3 cloud denial + metadata-only egress audit.
        Invoke-Check -Name 'onboarding-e2e' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/test_onboarding_e2e.py', '-q'
        )
        Invoke-Check -Name 'onboarding-unit-integration' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/unit/test_model_policy.py', 'tests/integration/test_onboarding.py', '-q'
        )
        Invoke-Check -Name 'onboarding-security' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/security/test_egress.py', 'tests/security/test_log_redaction.py', '-q'
        )
        Invoke-Check -Name 'onboarding-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/08-privacy.test.tsx', 'src/screens/onboarding.test.tsx'
        )
    }
    'ImportRestartE2E' {
        # Step 05 gate: five-format durable import, secret rejection, immutable versions,
        # stale hash rejection, persisted retry/cancel/restart recovery and live UI.
        Invoke-Check -Name 'import-e2e' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/test_import_e2e.py', '-q'
        )
        Invoke-Check -Name 'import-unit' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/unit/test_document_identity.py', 'tests/unit/test_job_retry.py', '-q'
        )
        Invoke-Check -Name 'import-integration' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_import_formats.py', 'tests/integration/test_source_mapping.py',
            'tests/integration/test_concurrent_update.py', '-q'
        )
        Invoke-Check -Name 'import-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/03-projects.test.tsx'
        )
    }
    'RetrievalContinuityE2E' {
        # Step 06 gate: scoped retrieval routing, bounded context, cited answers, refusal,
        # persisted project continuation, explicit degradation, frozen 300-question quality
        # metrics and the live home chat/citation UI.
        Invoke-Check -Name 'retrieval-unit' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/unit/test_context_budget.py', 'tests/unit/test_retrieval_router.py', '-q'
        )
        Invoke-Check -Name 'retrieval-integration' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_citations.py', 'tests/integration/test_project_continuation.py',
            'tests/integration/test_degraded_retrieval.py', '-q'
        )
        Invoke-Check -Name 'eval-questions' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/test_eval_questions.py', '-q'
        )
        Invoke-Check -Name 'retrieval-eval' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'python',
            'scripts/evaluate.py', '--suite', 'knowledge', '--output', (Join-Path $OutDir 'quality.json')
        )
        Invoke-Check -Name 'retrieval-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/01-home-chat.test.tsx'
        )
    }
    'MemoryModesE2E' {
        # Step 07 gate: temporary/standard/learning modes, 72h TTL, consent withdrawal,
        # durable restart-safe learning jobs, explicit-save preview/cancel and conflict-safe
        # fact history with labeled fixture accuracy and the live memory center UI.
        Invoke-Check -Name 'memory-unit' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/unit/test_session_ttl.py', 'tests/unit/test_memory_consent.py', '-q'
        )
        Invoke-Check -Name 'memory-integration' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_learning_mode.py', 'tests/integration/test_conflict_facts.py', '-q'
        )
        Invoke-Check -Name 'memory-accuracy' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'python',
            'scripts/evaluate_memory.py', '--output', (Join-Path $OutDir 'accuracy.json')
        )
        Invoke-Check -Name 'memory-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/05-memory.test.tsx'
        )
    }
    'LanCollaborationE2E' {
        # Step 08 gate: revocable one-time invitations, device pairing, private spaces and
        # submission inboxes, LAN allowlist with default-off HTTPS, permission matrix,
        # revocation receipts/old-session invalidation and the live member UI.
        Invoke-Check -Name 'collaboration-invitations' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_invitations.py',
            'tests/integration/test_submission_inbox.py', '-q'
        )
        Invoke-Check -Name 'collaboration-lan-security' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_lan_auth.py',
            'tests/security/test_permission_matrix.py',
            'tests/security/test_revoked_session.py',
            'tests/security/test_no_management_exposure.py', '-q'
        )
        Invoke-Check -Name 'collaboration-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/06-members.test.tsx'
        )
    }
    'TaskRecoveryE2E' {
        # Step 09 gate: explicit-confirmation delegation, durable task state machine,
        # idempotent actions/messages/notifications/outbox, timer recovery after restart,
        # reviewer-only completion, revocation/member-disable pause hooks and live UI.
        Invoke-Check -Name 'task-unit' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/unit/test_task_state_machine.py',
            'tests/unit/test_delegation_parser.py', '-q'
        )
        Invoke-Check -Name 'task-integration' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_task_idempotency.py',
            'tests/integration/test_message_delivery.py',
            'tests/integration/test_revocation_pauses_worker.py', '-q'
        )
        Invoke-Check -Name 'task-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/tasks-workflow.test.tsx'
        )
    }
    'DelegationVerticalSlice' {
        # Step 10 gate: isolated single-article snapshot ACL, deterministic review findings,
        # reviewer-only closure, explicit base-hash adoption into a new version, original
        # protection, accepted-only memory provenance and the live review UI.
        Invoke-Check -Name 'review-snapshot-acl' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_task_snapshot_acl.py', '-q'
        )
        Invoke-Check -Name 'review-workflow' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_review_workflow.py',
            'tests/integration/test_accepted_version.py', '-q'
        )
        Invoke-Check -Name 'review-security' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/security/test_review_injection.py',
            'tests/security/test_original_protection.py', '-q'
        )
        Invoke-Check -Name 'review-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/04-task-review.test.tsx'
        )
    }
    'DeleteRestorePoc' {
        # Step 11 gate: memory correction keeps history, encrypted export omits plaintext and
        # keys, staged deletion receipts stay minimal, failed stages retry safely, and
        # restore replays the ledger before member access is restored.
        Invoke-Check -Name 'memory-governance' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_memory_correction.py',
            'tests/integration/test_encrypted_export.py', '-q'
        )
        Invoke-Check -Name 'deletion-ledger' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_delete_stages.py',
            'tests/integration/test_delete_restart.py', '-q'
        )
        Invoke-Check -Name 'delete-security' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/security/test_delete_ledger_minimality.py', '-q'
        )
        Invoke-Check -Name 'memory-governance-ui' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/screens/05-memory.test.tsx'
        )
    }
    'BackupRestoreUpdate' {
        # Step 12c gate: encrypted consistent backups and retention, isolated restore with
        # deletion-ledger replay/reconciliation/activation, signed update verification,
        # migration rehearsal and combined app+storage rollback.
        Invoke-Check -Name 'backup-restore' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_backup_snapshot.py',
            'tests/integration/test_restore.py',
            'tests/integration/test_delete_stages.py',
            'tests/test_storage_migrations.py', '-q'
        )
        Invoke-Check -Name 'update-rollback' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_update.py', '-q'
        )
    }
    'Performance' {
        # Step 12e release performance gate: 20 cold starts, 100,000-chunk capacity,
        # five-member concurrency with a queued import and standard-session write latency.
        Invoke-Check -Name 'performance-release' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/performance/test_release_performance.py', '-q'
        )
    }
    'Soak24h' {
        # Step 12e continuous mixed workload gate. Defaults to a real 24-hour run;
        # short smoke validation must use scripts/soak-24h.ps1 -AllowShort directly.
        Invoke-Check -Name 'soak-24h' -FilePath $PwshExe -Arguments @(
            '-NoProfile', '-File', (Join-Path $Root 'scripts/soak-24h.ps1'),
            '-Root', $Root, '-Output', $OutDir
        )
    }
    'Security' {
        # Step 12e release security gate: all security regression tests plus the
        # signed-update/backup/restore authorization and tamper checks.
        Invoke-Check -Name 'security-suite' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/security', '-q'
        )
        Invoke-Check -Name 'security-release-flows' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest',
            'tests/integration/test_update.py',
            'tests/integration/test_backup_snapshot.py',
            'tests/integration/test_restore.py', '-q'
        )
    }
    'Release' {
        # Step 12e release gate: measured core-module coverage for all three languages,
        # keyboard/non-color status semantics, and a real install -> upgrade -> uninstall pass.
        Invoke-Check -Name 'release-coverage' -FilePath $PwshExe -Arguments @(
            '-NoProfile', '-File', (Join-Path $Root 'scripts/measure-coverage.ps1'),
            '-Root', $Root, '-OutDir', $OutDir, '-Threshold', '80'
        )
        Invoke-Check -Name 'accessibility-semantics' -FilePath $Npm -Arguments @(
            '--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run',
            'src/accessibility.test.ts'
        )
        Invoke-Check -Name 'install-upgrade-uninstall' -FilePath $PwshExe -Arguments @(
            '-NoProfile', '-File', (Join-Path $Root 'scripts/test-install.ps1'),
            '-Suite', 'Release'
        )
    }
    'Baseline' {
        $problems = @(Invoke-HarnessSelfCheck)
        $logPath = Join-Path $OutDir 'harness-self-check.log'
        $problems | Set-Content -LiteralPath $logPath -Encoding utf8
        $problems | ForEach-Object { Write-Host "    ! $_" }
        $checks.Add([pscustomobject]@{
                name        = 'harness-self-check'
                command     = 'internal: fail detection, exit propagation, backup/rollback round trip'
                exit_code   = $(if ($problems.Count -eq 0) { 0 } else { 1 })
                duration_ms = 0
                log         = $logPath
            })
        Invoke-Check -Name 'core-sync' -FilePath $Uv -Arguments @('--directory', (Join-Path $Root 'core'), 'sync', '--frozen')
        Invoke-Check -Name 'core-lint' -FilePath $Uv -Arguments @('--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'ruff', 'check', '.')
        Invoke-Check -Name 'core-format' -FilePath $Uv -Arguments @('--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'ruff', 'format', '--check', '.')
        Invoke-Check -Name 'core-pytest' -FilePath $Uv -Arguments @(
            '--directory', (Join-Path $Root 'core'), 'run', '--frozen', 'pytest', '-q',
            "--junitxml=$(Join-Path $OutDir 'core-pytest.xml')"
        )
        if ($Cargo) {
            Invoke-Check -Name 'rust-lifecycle' -FilePath $Cargo -Arguments @(
                'test',
                '--manifest-path', (Join-Path $Root 'src-tauri/lifecycle/Cargo.toml')
            )
        }
        Invoke-Check -Name 'ui-build' -FilePath $Npm -Arguments @('--prefix', (Join-Path $Root 'prototype'), 'run', 'build')
        Invoke-Check -Name 'ui-lint' -FilePath $Npm -Arguments @('--prefix', (Join-Path $Root 'prototype'), 'run', 'lint')
        Invoke-Check -Name 'ui-vitest' -FilePath $Npm -Arguments @('--prefix', (Join-Path $Root 'prototype'), 'run', 'test', '--', '--run')
    }
}

$failed = @($checks | Where-Object { $_.exit_code -ne 0 })
$result = [pscustomobject]@{
    suite       = $Suite
    project_root= $Root
    started_at  = $startedAt.ToString('o')
    finished_at = (Get-Date).ToString('o')
    ok          = ($failed.Count -eq 0)
    checks      = $checks.ToArray()
}
$resultPath = Join-Path $OutDir 'results.json'
$result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $resultPath -Encoding utf8

Write-Host ''
Write-Host ("Suite {0}: {1} check(s), {2} failed" -f $Suite, $checks.Count, $failed.Count)
Write-Host "Evidence: $resultPath"

if ($failed.Count -gt 0) {
    foreach ($failure in $failed) {
        Write-Host ("  failed: {0} (exit {1}) -> {2}" -f $failure.name, $failure.exit_code, $failure.log)
    }
    exit 1
}

exit 0
