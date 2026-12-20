<#
.SYNOPSIS
    Starts a plan step: records a backup manifest for every file the step is allowed to touch.

.DESCRIPTION
    Implements the "backup manifest" requirement of plans/dushu-plan-01.md.
    Backups live in .plan-backups/step-NN/files plus a manifest.json that lists
    the pre-step hash of each tracked path and the paths the step is expected to create.
    rollback-step.ps1 restores this manifest.

.PARAMETER Step
    Step identifier from the plan, e.g. 01 or 05a.

.PARAMETER Track
    Existing files or directories the step may modify. Directories are backed up
    recursively, skipping generated trees listed in $SkipDirectory.

.PARAMETER WillCreate
    Paths the step intends to create. Recorded so rollback can delete them safely.

.PARAMETER Root
    Project root. Defaults to the parent directory of scripts/.

.EXAMPLE
    pwsh -File scripts/begin-step.ps1 -Step 01 -Track prototype/package.json -WillCreate docs/p0-traceability.md
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Step,

    [string[]]$Track = @(),

    [string[]]$WillCreate = @(),

    [string]$Root,

    [switch]$Force
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not $Root) {
    $Root = Split-Path -Parent $PSScriptRoot
}
$Root = (Resolve-Path -LiteralPath $Root).Path

$SkipDirectory = @('node_modules', 'dist', '.git', '.plan-backups', 'artifacts', 'target', '.venv', '__pycache__', '.pytest_cache', '.ruff_cache')

$stepId = if ($Step -match '^\d+$') { '{0:D2}' -f [int]$Step } else { $Step }
$backupRoot = Join-Path $Root (Join-Path '.plan-backups' "step-$stepId")
$filesRoot = Join-Path $backupRoot 'files'
$manifestPath = Join-Path $backupRoot 'manifest.json'

if ((Test-Path -LiteralPath $manifestPath) -and -not $Force) {
    throw "Manifest already exists: $manifestPath. Use -Force only after reviewing the existing manifest."
}

function Get-RelativePath {
    param([string]$Base, [string]$Path)
    $baseFull = [System.IO.Path]::GetFullPath($Base).TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar
    $pathFull = [System.IO.Path]::GetFullPath($Path)
    if (-not $pathFull.StartsWith($baseFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Path outside project root: $pathFull"
    }
    return $pathFull.Substring($baseFull.Length).Replace('\', '/')
}

function Test-SkippedPath {
    param([string]$RelativePath)
    $parts = $RelativePath.Split('/')
    foreach ($part in $parts[0..([Math]::Max($parts.Length - 2, 0))]) {
        if ($SkipDirectory -contains $part) { return $true }
    }
    return $false
}

function Get-Sha256 {
    param([string]$Path)
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

if (Test-Path -LiteralPath $backupRoot) {
    Remove-Item -LiteralPath $backupRoot -Recurse -Force
}
New-Item -ItemType Directory -Path $filesRoot -Force | Out-Null

$modified = New-Object System.Collections.Generic.List[object]
$created = New-Object System.Collections.Generic.List[object]

foreach ($entry in $Track) {
    if (-not $entry) { continue }
    $absolute = Join-Path $Root $entry
    if (-not (Test-Path -LiteralPath $absolute)) {
        throw "Tracked path does not exist: $entry. Put not-yet-created paths in -WillCreate."
    }
    $item = Get-Item -LiteralPath $absolute
    $files = @()
    if ($item.PSIsContainer) {
        $files = Get-ChildItem -LiteralPath $item.FullName -Recurse -File -Force |
            Where-Object { -not (Test-SkippedPath (Get-RelativePath $Root $_.FullName)) }
    }
    else {
        $files = @($item)
    }

    foreach ($file in $files) {
        $relative = Get-RelativePath $Root $file.FullName
        $backupPath = Join-Path $filesRoot $relative
        $backupDir = Split-Path -Parent $backupPath
        if (-not (Test-Path -LiteralPath $backupDir)) {
            New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
        }
        Copy-Item -LiteralPath $file.FullName -Destination $backupPath -Force
        $modified.Add([pscustomobject]@{
                path   = $relative
                sha256 = Get-Sha256 $file.FullName
                size   = $file.Length
                backup = (Get-RelativePath $backupRoot $backupPath)
            })
    }
}

foreach ($entry in $WillCreate) {
    if (-not $entry) { continue }
    $relative = $entry.Replace('\', '/').TrimStart('/')
    $absolute = Join-Path $Root $entry
    $created.Add([pscustomobject]@{
            path          = $relative
            existedBefore = (Test-Path -LiteralPath $absolute)
        })
}

$manifest = [pscustomobject]@{
    plan           = 'plans/dushu-plan-01.md'
    step           = $stepId
    created_at     = (Get-Date).ToString('o')
    project_root   = $Root
    powershell     = $PSVersionTable.PSVersion.ToString()
    tracked        = @($Track)
    will_create    = @($WillCreate)
    modified       = $modified.ToArray()
    created        = $created.ToArray()
}

$json = $manifest | ConvertTo-Json -Depth 6
Set-Content -LiteralPath $manifestPath -Value $json -Encoding utf8

Write-Output "Step $stepId backup manifest written: $manifestPath"
Write-Output ("  tracked files backed up: {0}" -f $modified.Count)
Write-Output ("  paths expected to be created: {0}" -f $created.Count)