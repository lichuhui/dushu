<#
.SYNOPSIS
    Builds the self-contained runtime bundle that ships inside the desktop application.

.DESCRIPTION
    Produces src-tauri/resources/runtime/ with:
      python/        complete uv-managed CPython 3.12 (not the system interpreter)
      app/           core/app source (the local core service)
      site-packages/ exact dependencies installed from core/uv.lock
    and a runtime-manifest.json recording versions, sizes and the lock hash.

    The bundle is generated output; never edit it by hand. Re-run with -Force to rebuild.

.PARAMETER Root
    Project root. Defaults to the parent directory of scripts/.

.PARAMETER OutputDir
    Bundle directory. Defaults to src-tauri/resources/runtime.

.EXAMPLE
    pwsh -File scripts/prepare-runtime.ps1
#>
[CmdletBinding()]
param(
    [string]$Root,
    [string]$OutputDir,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).Path
if (-not $OutputDir) { $OutputDir = Join-Path $Root 'src-tauri/resources/runtime' }

$Uv = (Get-Command uv -ErrorAction Stop).Source
$CoreDir = Join-Path $Root 'core'
$ManifestPath = Join-Path $OutputDir 'runtime-manifest.json'

if ((Test-Path -LiteralPath $ManifestPath) -and -not $Force) {
    Write-Output "Runtime bundle already present: $OutputDir (use -Force to rebuild)"
    exit 0
}

# 1. Locate the uv-managed private CPython 3.12. Never use the system interpreter.
$pyExe = (& $Uv python find 3.12 --no-project 2>$null | Select-Object -First 1)
if (-not $pyExe -or -not (Test-Path -LiteralPath $pyExe)) {
    throw "uv could not locate its managed CPython 3.12 interpreter (got '$pyExe'). Run 'uv python install 3.12'."
}
$pyHome = Split-Path -Parent $pyExe
$pyVersion = (& $pyExe -c "import platform; print(platform.python_version())").Trim()
if (-not $pyVersion.StartsWith('3.12.')) {
    throw "private runtime must be CPython 3.12.x, got $pyVersion"
}

$sw = [System.Diagnostics.Stopwatch]::StartNew()

# 2. Fresh output directories.
if (Test-Path -LiteralPath $OutputDir) { Remove-Item -LiteralPath $OutputDir -Recurse -Force }
$pythonDir = Join-Path $OutputDir 'python'
$appDir = Join-Path $OutputDir 'app'
$siteDir = Join-Path $OutputDir 'site-packages'
New-Item -ItemType Directory -Path $pythonDir, $appDir, $siteDir -Force | Out-Null

# 3. Copy the complete runtime tree (DLLs, Lib, tcl, licenses...). Skip caches only.
robocopy $pyHome $pythonDir /E /NFL /NDL /NJH /NJS /NP /XD __pycache__ | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy of the private runtime failed with exit code $LASTEXITCODE" }
$global:LASTEXITCODE = 0

# 4. Copy the core application source.
Get-ChildItem -LiteralPath (Join-Path $CoreDir 'app') -Recurse -File |
    Where-Object { $_.FullName -notmatch '\\__pycache__\\' } |
    ForEach-Object {
        $rel = $_.FullName.Substring((Join-Path $CoreDir 'app').Length).TrimStart('\')
        $dest = Join-Path $appDir $rel
        New-Item -ItemType Directory -Path (Split-Path -Parent $dest) -Force | Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $dest -Force
    }

# 5. Install exact locked runtime dependencies into site-packages.
$reqFile = Join-Path $env:TEMP ("dushu-runtime-reqs-" + [guid]::NewGuid().ToString('N') + '.txt')
try {
    & $Uv export --directory $CoreDir --locked --no-dev --no-hashes --format requirements.txt -o $reqFile 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "uv export --locked failed" }
    & $Uv pip install --python $pyExe --target $siteDir --no-compile --quiet -r $reqFile 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "uv pip install into the runtime bundle failed" }
}
finally {
    Remove-Item -LiteralPath $reqFile -Force -ErrorAction SilentlyContinue
}

# 6. Prove the bundle runs with system Python removed from PATH and no user site-packages.
$cleanPath = "$env:SystemRoot\System32;$env:SystemRoot"
$prevPath = $env:PATH
$prevPythonPath = $env:PYTHONPATH
$prevNoUser = $env:PYTHONNOUSERSITE
$prevPythonHome = $env:PYTHONHOME
try {
    $env:PATH = $cleanPath
    $env:PYTHONPATH = "$appDir;$siteDir"
    $env:PYTHONNOUSERSITE = '1'
    $env:PYTHONHOME = $null
    Push-Location $OutputDir
    try {
        $check = & (Join-Path $pythonDir 'python.exe') -c "import sys, fastapi, sqlalchemy, alembic, pydantic, cryptography; print(sys.version.split()[0], fastapi.__version__, sys.executable)" 2>&1
    }
    finally {
        Pop-Location
    }
    if ($LASTEXITCODE -ne 0) { throw "runtime bundle self-test failed: $check" }
}
finally {
    $env:PATH = $prevPath
    $env:PYTHONPATH = $prevPythonPath
    $env:PYTHONNOUSERSITE = $prevNoUser
    $env:PYTHONHOME = $prevPythonHome
}

# 7. Measure and write the manifest.
function Get-DirSize {
    param([string]$Path)
    (Get-ChildItem -LiteralPath $Path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
}

$lockHash = (Get-FileHash -LiteralPath (Join-Path $CoreDir 'uv.lock') -Algorithm SHA256).Hash.ToLowerInvariant()
$manifest = [ordered]@{
    bundle_version  = '1'
    built_at        = (Get-Date).ToString('o')
    python_version  = $pyVersion
    python_source   = 'uv-managed cpython-3.12-windows-x86_64-none'
    uv_version      = (& $Uv --version | Select-Object -First 1)
    lock_sha256     = $lockHash
    runtime_selftest = $check -join ' | '
    sizes_mb        = [ordered]@{
        python        = [math]::Round((Get-DirSize $pythonDir) / 1MB, 2)
        app           = [math]::Round((Get-DirSize $appDir) / 1MB, 2)
        site_packages = [math]::Round((Get-DirSize $siteDir) / 1MB, 2)
        total         = [math]::Round((Get-DirSize $OutputDir) / 1MB, 2)
    }
    build_seconds   = [math]::Round($sw.Elapsed.TotalSeconds, 1)
}
$manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $ManifestPath -Encoding utf8

Write-Output ("Runtime bundle ready: {0}" -f $OutputDir)
Write-Output ("  python {0}; total {1} MB; built in {2}s" -f $pyVersion, $manifest.sizes_mb.total, $manifest.build_seconds)
Write-Output ("  self-test: {0}" -f ($check -join ' | '))
exit 0