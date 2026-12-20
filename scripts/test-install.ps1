#requires -Version 7.4
<#
.SYNOPSIS
Installs the built Dushu desktop package into a throwaway per-user directory, launches it,
exercises crash recovery and the erase CLI, uninstalls it, and proves user data survived.

.DESCRIPTION
Only disposable directories are touched:
  install: %LOCALAPPDATA%\DushuPoc-<runId>
  data:    %TEMP%\dushu-install-data-<runId>
The user's real data directory (%APPDATA%\com.dushu.desktop\dushu) is never read or written.
Evidence is written to artifacts/verification/Install<Suite>/result.json.
#>
param(
    [string]$Installer = '',
    # Optional newer package for the in-place upgrade check; defaults to the same installer
    # (same-package reinstall exercises the installer's upgrade path and data preservation).
    [string]$UpgradeInstaller = '',
    [string]$Suite = 'RuntimePoc',
    # Local or CleanWindows: CleanWindows means run this same script inside a fresh Windows 11 x64 VM.
    [string]$Profile = 'Local',
    [int]$StartTimeoutSec = 40
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$checks = [System.Collections.Generic.List[object]]::new()
$measurements = [ordered]@{}

function Add-Check {
    param([string]$Name, [bool]$Ok, [string]$Detail)
    $checks.Add([pscustomobject]@{ name = $Name; ok = $Ok; detail = $Detail })
    $tag = if ($Ok) { 'PASS' } else { 'FAIL' }
    Write-Output ("{0} {1}: {2}" -f $tag, $Name, $Detail)
}

function Wait-Until {
    param([scriptblock]$Condition, [int]$TimeoutSec)
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSec)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (& $Condition) { return $true }
        Start-Sleep -Milliseconds 200
    }
    return [bool](& $Condition)
}

function Get-CoreProcesses {
    param([string]$InstallRoot)
    @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue | Where-Object {
            $_.ExecutablePath -and $_.ExecutablePath.StartsWith($InstallRoot, [StringComparison]::OrdinalIgnoreCase) -and
            $_.CommandLine -match '(^|\s)-m\s+app(\s|$)'
        })
}

function Get-DirectorySizeMb {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return 0 }
    $sum = (Get-ChildItem -LiteralPath $Path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
    if ($null -eq $sum) { return 0 }
    return [math]::Round($sum / 1MB, 2)
}

$evidenceDir = Join-Path $root "artifacts/verification/Install$Suite"
New-Item -ItemType Directory -Force -Path $evidenceDir | Out-Null

if (-not $Installer) {
    $bundle = Join-Path $root 'src-tauri/target/release/bundle/nsis'
    $candidate = Get-ChildItem -LiteralPath $bundle -Filter '*.exe' -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($null -eq $candidate) {
        Write-Output "FAIL installer: no NSIS installer found under $bundle"
        exit 1
    }
    $Installer = $candidate.FullName
}

$runId = [guid]::NewGuid().ToString('N').Substring(0, 8)
$installDir = Join-Path $env:LOCALAPPDATA "DushuPoc-$runId"
$dataDir = Join-Path $env:TEMP "dushu-install-data-$runId"
$exe = Join-Path $installDir 'dushu.exe'
$upgradeSource = if ($UpgradeInstaller) { $UpgradeInstaller } else { $Installer }
$upgradeKind = if ($UpgradeInstaller) { 'provided-package' } else { 'same-package-reinstall' }
$pythonBefore = (& where.exe python 2>$null | Out-String).Trim()

Write-Output "installer: $Installer"
Write-Output "disposable install dir: $installDir"
Write-Output "disposable data dir: $dataDir"
$measurements.installer_mb = [math]::Round((Get-Item -LiteralPath $Installer).Length / 1MB, 2)
Write-Output ("INFO installer size: {0} MB" -f $measurements.installer_mb)

try {
    # --- 1. silent install -------------------------------------------------------------
    $install = Start-Process -FilePath $Installer -ArgumentList @('/S', "/D=$installDir") -Wait -PassThru
    Add-Check 'installer-exit-zero' ($install.ExitCode -eq 0) "exit=$($install.ExitCode)"
    Add-Check 'installed-exe-present' (Test-Path -LiteralPath $exe) $exe

    $bundledPython = Get-ChildItem -LiteralPath $installDir -Recurse -Filter 'python.exe' -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -eq 'python' } | Select-Object -First 1
    $bundledModule = Get-ChildItem -LiteralPath $installDir -Recurse -Filter '__main__.py' -File -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match '[\\/]app[\\/]__main__\.py$' } | Select-Object -First 1
    $bundledSite = Get-ChildItem -LiteralPath $installDir -Recurse -Directory -Filter 'site-packages' -ErrorAction SilentlyContinue |
        Select-Object -First 1
    Add-Check 'bundled-python-present' ($null -ne $bundledPython) $(if ($bundledPython) { $bundledPython.FullName } else { 'missing' })
    Add-Check 'bundled-app-present' ($null -ne $bundledModule) $(if ($bundledModule) { $bundledModule.FullName } else { 'missing' })
    Add-Check 'bundled-site-packages-present' ($null -ne $bundledSite) $(if ($bundledSite) { $bundledSite.FullName } else { 'missing' })
    $measurements.installed_mb = Get-DirectorySizeMb $installDir
    Write-Output ("INFO installed directory size: {0} MB" -f $measurements.installed_mb)

    if (-not (Test-Path -LiteralPath $exe) -or $null -eq $bundledPython) {
        throw 'installation is incomplete; cannot continue runtime checks'
    }

    # --- 2. cold start -----------------------------------------------------------------
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $app = Start-Process -FilePath $exe -Environment @{ DUSHU_DATA_DIR = $dataDir } -PassThru
    $ready = Wait-Until -TimeoutSec $StartTimeoutSec -Condition {
        (Test-Path -LiteralPath (Join-Path $dataDir '.core.pid')) -and ((Get-CoreProcesses $installDir).Count -ge 1)
    }
    $sw.Stop()
    $measurements.cold_start_ms = [int]$sw.ElapsedMilliseconds
    Add-Check 'cold-start-core-ready' $ready ("$($sw.ElapsedMilliseconds) ms")
    Add-Check 'data-dir-marker-written' (Test-Path -LiteralPath (Join-Path $dataDir '.dushu-data')) (Join-Path $dataDir '.dushu-data')
    $coreProcs = Get-CoreProcesses $installDir
    $coreUnderInstall = ($coreProcs.Count -ge 1) -and (@($coreProcs | Where-Object { $_.ExecutablePath.StartsWith($installDir, [StringComparison]::OrdinalIgnoreCase) }).Count -eq $coreProcs.Count)
    Add-Check 'core-runs-from-bundled-python' ($coreProcs.Count -ge 1 -and $coreUnderInstall) $(($coreProcs | ForEach-Object { $_.ExecutablePath }) -join '; ')
    $whereAfterStart = (& where.exe python 2>$null | Out-String).Trim()
    Add-Check 'system-python-resolution-unchanged' ($whereAfterStart -eq $pythonBefore) ("before=[$pythonBefore] after=[$whereAfterStart]")

    # --- 3. graceful close stops the core ----------------------------------------------
    $hasWindow = Wait-Until -TimeoutSec 15 -Condition { $app.Refresh(); $app.MainWindowHandle -ne [IntPtr]::Zero }
    Add-Check 'window-created' $hasWindow ("handle=$($app.MainWindowHandle)")
    $null = $app.CloseMainWindow()
    $closed = $app.WaitForExit(20000)
    Add-Check 'graceful-close-exits-shell' $closed "exit=$($app.ExitCode)"
    $coreGone = Wait-Until -TimeoutSec 15 -Condition { (Get-CoreProcesses $installDir).Count -eq 0 }
    Add-Check 'graceful-close-stops-core' $coreGone 'core process count 0'

    # --- 4. abrupt shell death: core must not linger as an orphan ----------------------
    $app2 = Start-Process -FilePath $exe -Environment @{ DUSHU_DATA_DIR = $dataDir } -PassThru
    $ready2 = Wait-Until -TimeoutSec $StartTimeoutSec -Condition { (Get-CoreProcesses $installDir).Count -ge 1 }
    Add-Check 'relaunch-after-graceful-close' $ready2 'core ready'
    Stop-Process -Id $app2.Id -Force
    $app2.WaitForExit(10000) | Out-Null
    $orphanGone = Wait-Until -TimeoutSec 20 -Condition { (Get-CoreProcesses $installDir).Count -eq 0 }
    Add-Check 'abrupt-shell-death-releases-core' $orphanGone 'core process count 0'

    $app3 = Start-Process -FilePath $exe -Environment @{ DUSHU_DATA_DIR = $dataDir } -PassThru
    $ready3 = Wait-Until -TimeoutSec $StartTimeoutSec -Condition { (Get-CoreProcesses $installDir).Count -ge 1 }
    Add-Check 'relaunch-after-abrupt-death' $ready3 'core ready'
    $null = Wait-Until -TimeoutSec 15 -Condition { $app3.Refresh(); $app3.MainWindowHandle -ne [IntPtr]::Zero }
    $null = $app3.CloseMainWindow()
    $null = $app3.WaitForExit(20000)
    $null = Wait-Until -TimeoutSec 15 -Condition { (Get-CoreProcesses $installDir).Count -eq 0 }

    # --- 5. erase CLI: unconfirmed does nothing, explicit confirmation erases ----------
    $refuse = Start-Process -FilePath $exe -ArgumentList '--erase-data' -Environment @{ DUSHU_DATA_DIR = $dataDir } -Wait -PassThru
    Add-Check 'erase-without-confirmation-keeps-data' (Test-Path -LiteralPath $dataDir) "exit=$($refuse.ExitCode) data_exists=$(Test-Path -LiteralPath $dataDir)"
    $erase = Start-Process -FilePath $exe -ArgumentList '--erase-data --confirm-erase "ERASE DUSHU DATA"' -Environment @{ DUSHU_DATA_DIR = $dataDir } -Wait -PassThru
    $erased = Wait-Until -TimeoutSec 10 -Condition { -not (Test-Path -LiteralPath $dataDir) }
    Add-Check 'erase-with-confirmation-removes-data' ($erased -and $erase.ExitCode -eq 0) "exit=$($erase.ExitCode) data_exists=$(Test-Path -LiteralPath $dataDir)"

    # --- 6. relaunch after erase starts fresh, then upgrade preserves that data --------
    $app4 = Start-Process -FilePath $exe -Environment @{ DUSHU_DATA_DIR = $dataDir } -PassThru
    $ready4 = Wait-Until -TimeoutSec $StartTimeoutSec -Condition { (Test-Path -LiteralPath (Join-Path $dataDir '.core.pid')) -and ((Get-CoreProcesses $installDir).Count -ge 1) }
    Add-Check 'relaunch-after-erase' $ready4 'fresh data dir created'
    $null = Wait-Until -TimeoutSec 15 -Condition { $app4.Refresh(); $app4.MainWindowHandle -ne [IntPtr]::Zero }
    $null = $app4.CloseMainWindow()
    $null = $app4.WaitForExit(20000)
    $null = Wait-Until -TimeoutSec 15 -Condition { (Get-CoreProcesses $installDir).Count -eq 0 }

    # --- 7. in-place upgrade/reinstall preserves user data and stays launchable ---------
    if (-not (Test-Path -LiteralPath $upgradeSource)) { throw "upgrade installer missing: $upgradeSource" }
    $markerPath = Join-Path $dataDir 'upgrade-marker.txt'
    Set-Content -LiteralPath $markerPath -Value "kept-$runId" -Encoding utf8
    $upgrade = Start-Process -FilePath $upgradeSource -ArgumentList @('/S', "/D=$installDir") -Wait -PassThru
    Add-Check 'upgrade-installer-exit-zero' ($upgrade.ExitCode -eq 0) "kind=$upgradeKind exit=$($upgrade.ExitCode) source=$upgradeSource"
    Add-Check 'upgrade-keeps-installed-exe' (Test-Path -LiteralPath $exe) $exe
    Add-Check 'upgrade-preserves-user-data-marker' ((Test-Path -LiteralPath $markerPath) -and ((Get-Content -LiteralPath $markerPath -Raw).Trim() -eq "kept-$runId")) $markerPath
    $app5 = Start-Process -FilePath $exe -Environment @{ DUSHU_DATA_DIR = $dataDir } -PassThru
    $ready5 = Wait-Until -TimeoutSec $StartTimeoutSec -Condition { (Test-Path -LiteralPath (Join-Path $dataDir '.core.pid')) -and ((Get-CoreProcesses $installDir).Count -ge 1) }
    Add-Check 'upgrade-relaunch-core-ready' $ready5 'core ready with preserved data'
    $hasWindow5 = Wait-Until -TimeoutSec 15 -Condition { $app5.Refresh(); $app5.MainWindowHandle -ne [IntPtr]::Zero }
    Add-Check 'upgrade-window-created' $hasWindow5 ("handle=$($app5.MainWindowHandle)")
    $null = $app5.CloseMainWindow()
    $closed5 = $app5.WaitForExit(20000)
    Add-Check 'upgrade-graceful-close-exits-shell' $closed5 "exit=$($app5.ExitCode)"
    $coreGone5 = Wait-Until -TimeoutSec 15 -Condition { (Get-CoreProcesses $installDir).Count -eq 0 }
    Add-Check 'upgrade-graceful-close-stops-core' $coreGone5 'core process count 0'
    $measurements.upgrade_kind = $upgradeKind

    # --- 8. uninstall keeps user data --------------------------------------------------
    $uninstaller = Join-Path $installDir 'uninstall.exe'
    Add-Check 'uninstaller-present' (Test-Path -LiteralPath $uninstaller) $uninstaller
    if (Test-Path -LiteralPath $uninstaller) {
        $un = Start-Process -FilePath $uninstaller -ArgumentList '/S' -Wait -PassThru
        $exeRemoved = Wait-Until -TimeoutSec 40 -Condition { -not (Test-Path -LiteralPath $exe) }
        Add-Check 'uninstall-removes-program' $exeRemoved "exit=$($un.ExitCode) exe_exists=$(Test-Path -LiteralPath $exe)"
        Add-Check 'uninstall-keeps-user-data' (Test-Path -LiteralPath (Join-Path $dataDir '.dushu-data')) (Join-Path $dataDir '.dushu-data')
    }

    $pythonAfter = (& where.exe python 2>$null | Out-String).Trim()
    Add-Check 'system-python-untouched-after-uninstall' ($pythonAfter -eq $pythonBefore) ("before=[$pythonBefore] after=[$pythonAfter]")
}
catch {
    Add-Check 'harness-completed' $false $_.Exception.Message
    foreach ($proc in @(Get-CoreProcesses $installDir)) {
        Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
    }
}
finally {
    if (Test-Path -LiteralPath $dataDir) { Remove-Item -LiteralPath $dataDir -Recurse -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath $installDir) { Remove-Item -LiteralPath $installDir -Recurse -Force -ErrorAction SilentlyContinue }
}

$failed = @($checks | Where-Object { -not $_.ok })
$result = [ordered]@{
    suite           = "Install$Suite"
    profile         = $Profile
    installer       = $Installer
    upgrade_installer = $upgradeSource
    upgrade_kind    = $upgradeKind
    passed          = ($failed.Count -eq 0)
    measurements    = $measurements
    checks          = $checks
    finished_at_utc = [DateTime]::UtcNow.ToString('o')
}
$result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $evidenceDir 'result.json') -Encoding utf8
$measureText = (($measurements.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' ')
Write-Output ("RESULT passed={0} checks={1}/{2} measurements={3}" -f $result.passed, ($checks.Count - $failed.Count), $checks.Count, $measureText)
if ($failed.Count -gt 0) { exit 1 }
exit 0