# Put a checksum-verified relate binary in .relate\bin. This is the Windows twin of install-relate.sh, for
# PowerShell without Git Bash. Crosstalk's tools run that copy and never a relate on PATH.
#
#   powershell -ExecutionPolicy Bypass -File scripts\install-relate.ps1
#
# Environment:
#   RELATE_VERSION     release to install, default 1.5.0; "latest" resolves the newest release tag
#   RELATE_DIR         where the binary goes, default .relate\bin
#   RELATE_SHA256SUMS  a local SHA256SUMS file to check against, instead of the release's own (for testing)
#
# It runs in Windows PowerShell 5.1 and in PowerShell 7.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # the progress bar slows Invoke-WebRequest badly in 5.1
[Net.ServicePointManager]::SecurityProtocol =
    [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$version = if ($env:RELATE_VERSION) { $env:RELATE_VERSION } else { '1.5.0' }
$dir = if ($env:RELATE_DIR) { $env:RELATE_DIR } else { '.relate\bin' }
$repo = 'relatedb/relate'
$target = Join-Path $dir 'relate.exe'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('install-relate-' + [Guid]::NewGuid().ToString('N'))

function Get-InstalledVersion {
    if (-not (Test-Path -LiteralPath $target)) { return '' }
    $saved = $env:DO_NOT_TRACK, $env:RELATE_TELEMETRY
    $env:DO_NOT_TRACK = '1'
    $env:RELATE_TELEMETRY = '0'
    $ErrorActionPreference = 'Continue'    # 5.1 turns a native command's stderr into errors
    try { $text = & $target --version 2>$null | Out-String } catch { $text = '' }
    $env:DO_NOT_TRACK, $env:RELATE_TELEMETRY = $saved
    if ($text -match '(?m)^Relate v(\S+)') { return $Matches[1] }
    return ''
}

function Save-Download([string]$url, [string]$path) {
    try { Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $path } catch { throw "could not download $url" }
}

try {
    # A 32-bit PowerShell on a 64-bit system reports x86 here and the real type in PROCESSOR_ARCHITEW6432.
    $machine = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($machine -eq 'AMD64') { $arch = 'amd64' }
    elseif ($machine -eq 'ARM64') { $arch = 'arm64' }
    else { throw "unsupported machine type $machine; download a binary from https://github.com/$repo/releases" }
    $asset = "relate-windows-$arch.exe"

    if ($version -eq 'latest') {
        try { $tag = (Invoke-RestMethod -UseBasicParsing -Uri "https://api.github.com/repos/$repo/releases/latest").tag_name }
        catch { $tag = '' }
        if (-not $tag) { throw 'could not resolve the latest release tag' }
        $version = $tag -replace '^v', ''
    }

    if ((Get-InstalledVersion) -eq $version) {
        Write-Output "relate $version installed in $dir (already present, nothing downloaded)"
        exit 0
    }

    New-Item -ItemType Directory -Path $tmp | Out-Null
    $base = "https://github.com/$repo/releases/download/v$version"
    $download = Join-Path $tmp $asset
    $sums = Join-Path $tmp 'SHA256SUMS'
    Save-Download "$base/$asset" $download
    if ($env:RELATE_SHA256SUMS) {
        try { Copy-Item -LiteralPath $env:RELATE_SHA256SUMS -Destination $sums } catch { throw "could not read $env:RELATE_SHA256SUMS" }
    } else {
        Save-Download "$base/SHA256SUMS" $sums
    }

    $want = ''
    foreach ($line in Get-Content -LiteralPath $sums) {
        $parts = -split $line
        if ($parts.Count -ge 2 -and $parts[1] -ceq $asset) { $want = $parts[0].ToLowerInvariant() }
    }
    if (-not $want) { throw "SHA256SUMS has no line for $asset" }
    $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $download).Hash.ToLowerInvariant()
    if ($got -ne $want) { throw "checksum mismatch for ${asset}: expected $want, got $got" }

    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Copy-Item -LiteralPath $download -Destination $target -Force

    $now = Get-InstalledVersion
    if ($now -ne $version) {
        $reported = if ($now) { $now } else { 'none' }
        throw "$target reports version '$reported', expected $version"
    }
    Write-Output "relate $version installed in $dir"
} catch {
    [Console]::Error.WriteLine("install-relate: $($_.Exception.Message)")
    exit 1
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -Recurse -Force -LiteralPath $tmp }
}
