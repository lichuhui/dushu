<#
.SYNOPSIS
    Launches the packaged core service from the runtime bundle with system Python removed
    from PATH, and verifies the launch contract end to end.

.DESCRIPTION
    Proves ENV-001/ENV-004/ENV-003 at the bundle level: the service starts from the private
    CPython 3.12 copy, announces an ephemeral loopback port on its first stdout line, serves
    authenticated /health, rejects unauthenticated requests, and refuses a second writer for
    the same disposable data directory.

.PARAMETER RuntimeDir
    Runtime bundle directory. Defaults to src-tauri/resources/runtime.

.EXAMPLE
    pwsh -File scripts/test-runtime.ps1
#>
[CmdletBinding()]
param(
    [string]$Root,
    [string]$RuntimeDir
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).Path
if (-not $RuntimeDir) { $RuntimeDir = Join-Path $Root 'src-tauri/resources/runtime' }
$manifestPath = Join-Path $RuntimeDir 'runtime-manifest.json'
if (-not (Test-Path -LiteralPath $manifestPath)) { throw "runtime bundle missing: run scripts/prepare-runtime.ps1 first" }

$python = Join-Path $RuntimeDir 'python/python.exe'
$appDir = Join-Path $RuntimeDir 'app'
$siteDir = Join-Path $RuntimeDir 'site-packages'
$token = -join ((1..32) | ForEach-Object { '{0:x2}' -f (Get-Random -Minimum 0 -Maximum 256) })

$dataDir = Join-Path $env:TEMP ("dushu-runtime-selftest-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dataDir -Force | Out-Null

function Start-BundledCore {
    param([string]$DataDir, [string]$Token)

    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $python
    $psi.ArgumentList.Add('-m')
    $psi.ArgumentList.Add('app')
    $psi.WorkingDirectory = $RuntimeDir
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    # System Python is deliberately unreachable: PATH only has Windows system directories.
    $psi.Environment['PATH'] = "$env:SystemRoot\System32;$env:SystemRoot"
    $psi.Environment['PYTHONPATH'] = "$appDir;$siteDir"
    $psi.Environment['PYTHONNOUSERSITE'] = '1'
    $psi.Environment['PYTHONDONTWRITEBYTECODE'] = '1'
    $psi.Environment.Remove('PYTHONHOME') | Out-Null
    $psi.Environment['DUSHU_LAUNCH_TOKEN'] = $Token
    $psi.Environment['DUSHU_DATA_DIR'] = $DataDir
    $psi.Environment['DUSHU_BIND_HOST'] = '127.0.0.1'
    $psi.Environment['DUSHU_PORT'] = '0'

    $process = [System.Diagnostics.Process]::Start($psi)
    $readTask = $process.StandardOutput.ReadLineAsync()
    if (-not $readTask.Wait(30000)) {
        try { $process.Kill($true) } catch {}
        throw 'core service did not print a handshake line within 30 s'
    }
    $line = $readTask.Result
    if (-not $line) {
        $err = $process.StandardError.ReadToEnd()
        throw "core service exited before handshake. stderr: $err"
    }
    return [pscustomobject]@{ Process = $process; Handshake = ($line | ConvertFrom-Json) }
}

function Stop-Core {
    param($Process)
    try { $Process.Kill($true) } catch {}
    try { $Process.WaitForExit(5000) | Out-Null } catch {}
}

try {
    $service = Start-BundledCore -DataDir $dataDir -Token $token
    try {
        $hs = $service.Handshake
        if ($hs.event -ne 'ready') { throw "unexpected handshake event: $($hs.event)" }
        if ($hs.host -ne '127.0.0.1') { throw "unexpected bind host: $($hs.host)" }
        if (-not $hs.python.StartsWith('3.12.')) { throw "private runtime is not CPython 3.12: $($hs.python)" }
        $base = "http://$($hs.host):$($hs.port)"

        $health = Invoke-RestMethod -Uri "$base/health" -Headers @{ Authorization = "Bearer $token" } -TimeoutSec 15
        if ($health.status -ne 'ok') { throw "health not ok: $($health.status)" }
        if ($health.checks.data_dir_lock -ne 'held') { throw 'data_dir_lock not held' }

        $unauthStatus = 0
        try {
            Invoke-WebRequest -Uri "$base/health" -TimeoutSec 15 | Out-Null
        }
        catch {
            $unauthStatus = [int]$_.Exception.Response.StatusCode
        }
        if ($unauthStatus -ne 401) { throw "unauthenticated /health returned $unauthStatus, expected 401" }
        Write-Output ("PASS bundle launch: python={0} port={1}" -f $hs.python, $hs.port)
    }
    finally {
        Stop-Core $service.Process
    }

    # Second writer against the same data directory must be refused with exit code 3.
    $holder = Start-BundledCore -DataDir $dataDir -Token $token
    try {
        $psi = [System.Diagnostics.ProcessStartInfo]::new()
        $psi.FileName = $python
        $psi.ArgumentList.Add('-m')
        $psi.ArgumentList.Add('app')
        $psi.WorkingDirectory = $RuntimeDir
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.CreateNoWindow = $true
        $psi.Environment['PATH'] = "$env:SystemRoot\System32;$env:SystemRoot"
        $psi.Environment['PYTHONPATH'] = "$appDir;$siteDir"
        $psi.Environment['PYTHONNOUSERSITE'] = '1'
        $psi.Environment.Remove('PYTHONHOME') | Out-Null
        $psi.Environment['DUSHU_LAUNCH_TOKEN'] = $token
        $psi.Environment['DUSHU_DATA_DIR'] = $dataDir
        $second = [System.Diagnostics.Process]::Start($psi)
        if (-not $second.WaitForExit(30000)) { throw 'second writer did not exit' }
        if ($second.ExitCode -ne 3) { throw "second writer exited $($second.ExitCode), expected 3" }
        Write-Output "PASS second writer refused (exit 3)"
    }
    finally {
        Stop-Core $holder.Process
    }
}
finally {
    Remove-Item -LiteralPath $dataDir -Recurse -Force -ErrorAction SilentlyContinue
}
exit 0