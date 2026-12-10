param([string]$Destination = (Join-Path (Get-Location).Path 'jshs-workspace'))

$ErrorActionPreference = 'Stop'
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'The Windows setup supports x64.'
}
if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot '../runtime/.jshs-release.json'))) {
    throw 'Use the assembled standalone JSHS workspace kit.'
}

$Destination = [IO.Path]::GetFullPath($Destination)
$cache = Join-Path $Destination '.setup-cache'
[IO.Directory]::CreateDirectory($cache) | Out-Null
$record = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'uv-releases.txt') |
    Where-Object { $_ -like 'windows-x64 *' }
$platform, $digest, $url = $record -split ' '
$wheel = Join-Path $cache "uv-$digest.whl"
$runId = [Guid]::NewGuid().ToString('N')
$pending = Join-Path $cache "$runId.whl"
$uv = Join-Path $cache "uv-$runId.exe"

try {
    if (!(Test-Path -LiteralPath $wheel)) {
        Write-Host '[SETUP] Downloading the pinned uv package'
        $curl = Join-Path $env:SystemRoot 'System32/curl.exe'
        & $curl --fail --silent --show-error --http1.1 --location --proto '=https' --proto-redir '=https' --retry 2 --max-time 180 --output $pending $url
        if ($LASTEXITCODE -ne 0) { throw "The uv download failed with exit code $LASTEXITCODE." }
        if ((Get-FileHash -LiteralPath $pending -Algorithm SHA256).Hash -ine $digest) {
            throw 'The uv download checksum does not match the release.'
        }
        try {
            [IO.File]::Move($pending, $wheel)
        } catch [IO.IOException] {
            if (!(Test-Path -LiteralPath $wheel)) { throw }
        }
    }
    if ((Get-FileHash -LiteralPath $wheel -Algorithm SHA256).Hash -ine $digest) {
        throw "The cached uv package is damaged: $wheel"
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($wheel)
    try {
        $entry = $archive.GetEntry('uv-0.13.12.data/scripts/uv.exe')
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $uv)
    } finally {
        $archive.Dispose()
    }
    Remove-Item -LiteralPath Env:TUSHARE_TOKEN -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath Env:TS_TOKEN -ErrorAction SilentlyContinue
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $cache 'python'
    $env:UV_CACHE_DIR = Join-Path $cache 'uv'
    Write-Host '[SETUP] Preparing managed Python 3.12'
    & $uv --no-config --no-progress run --no-project --managed-python --python 3.12 python -I -B (Join-Path $PSScriptRoot 'setup_workspace.py') --destination $Destination --uv $uv
    if ($LASTEXITCODE -ne 0) { throw "JSHS setup failed with exit code $LASTEXITCODE." }
} finally {
    foreach ($file in @($pending, $uv)) {
        if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file -Force }
    }
}
