<#
.SYNOPSIS
    Dushu online installer for Windows, safe to run via: irm <url> | iex

.DESCRIPTION
    Downloads the latest Windows x64 installer from GitHub Releases, verifies its SHA-256
    digest, and silently installs it for the current user (no administrator rights needed).

    Optional environment variables:
      DUSHU_VERSION      Release tag to install, e.g. v0.0.0. Defaults to the latest release.
      DUSHU_INSTALL_DIR  Custom installation directory. Defaults to the per-user default path.

.EXAMPLE
    irm https://raw.githubusercontent.com/lichuhui/dushu/main/scripts/install.ps1 | iex
#>

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'

    $repo = 'lichuhui/dushu'
    $apiHeaders = @{
        'User-Agent' = 'dushu-installer'
        'Accept'     = 'application/vnd.github+json'
    }

    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
    } catch {
        # Newer PowerShell versions already enable TLS 1.2 by default.
    }

    if (-not [Environment]::Is64BitOperatingSystem) {
        throw 'Dushu only ships a 64-bit Windows installer.'
    }

    $version = $env:DUSHU_VERSION
    Write-Output 'Looking up the latest Dushu release...'
    try {
        if ($version) {
            if (-not $version.StartsWith('v')) { $version = "v$version" }
            $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases/tags/$($version)" -Headers $apiHeaders
        } else {
            $releases = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases?per_page=10" -Headers $apiHeaders
            $release = @($releases | Where-Object { -not $_.draft }) | Select-Object -First 1
            if ($null -eq $release) { throw 'No published release was found.' }
        }
    } catch {
        throw "Failed to query GitHub Releases: $($_.Exception.Message)"
    }

    $asset = $release.assets | Where-Object { $_.name -match '(?i)_x64-setup\.exe$' } | Select-Object -First 1
    if ($null -eq $asset) {
        throw "Release $($release.tag_name) does not provide a Windows x64 installer."
    }

    $tmpDir = Join-Path $env:TEMP ('dushu-install-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null
    $installer = Join-Path $tmpDir $asset.name

    try {
        $sizeMb = [math]::Round($asset.size / 1MB, 1)
        Write-Output "Downloading Dushu $($release.tag_name) ($sizeMb MB)..."
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $installer -UseBasicParsing -Headers @{ 'User-Agent' = 'dushu-installer' }

        $actualSize = (Get-Item -LiteralPath $installer).Length
        if ($asset.size -and $actualSize -ne $asset.size) {
            throw "Installer size mismatch: expected $($asset.size) bytes, got $actualSize bytes."
        }

        if ($asset.digest -and $asset.digest -match '^sha256:([0-9a-fA-F]{64})$') {
            $expected = $Matches[1].ToLowerInvariant()
            $actual = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actual -ne $expected) {
                throw "Installer SHA-256 mismatch: expected $expected, got $actual."
            }
            Write-Output 'SHA-256 verified.'
        }

        $installArgs = @('/S')
        if ($env:DUSHU_INSTALL_DIR) {
            $installArgs += "/D=$($env:DUSHU_INSTALL_DIR)"
        }

        Write-Output 'Installing Dushu...'
        $proc = Start-Process -FilePath $installer -ArgumentList $installArgs -Wait -PassThru
        if ($proc.ExitCode -ne 0) {
            throw "Installation failed with exit code $($proc.ExitCode)."
        }
        Write-Output "Dushu $($release.tag_name) installed successfully."
    } finally {
        Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}