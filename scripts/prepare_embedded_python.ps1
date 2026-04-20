# Download Windows embeddable Python, enable site, pip install backend/requirements.txt
# for electron-builder extraResources/python (end users need no system Python).
# Usage: npm run prepare:python
# Optional: -Version "3.11.9"

param(
    [string]$Version = "3.11.9"
)

$ErrorActionPreference = "Stop"

if ([System.Environment]::OSVersion.Platform -ne [System.PlatformID]::Win32NT) {
    Write-Host "[prepare:python] Not Windows, skip embedded Python."
    exit 0
}

$Root = Split-Path -Parent $PSScriptRoot
$PyDir = Join-Path $Root "resources\python"
$Req = Join-Path $Root "backend\requirements.txt"
$PyExe = Join-Path $PyDir "python.exe"
$ZipName = "python-$Version-embed-amd64.zip"
$Url = "https://www.python.org/ftp/python/$Version/$ZipName"
$TempZip = Join-Path ([System.IO.Path]::GetTempPath()) $ZipName

New-Item -ItemType Directory -Force -Path $PyDir | Out-Null

function DoSyncDeps {
    & $PyExe -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { return $false }
    & $PyExe -m pip install -r $Req
    if ($LASTEXITCODE -ne 0) { return $false }
    & $PyExe -c "import fastapi, cv2, paddle; import paddleocr"
    return ($LASTEXITCODE -eq 0)
}

if (Test-Path $PyExe) {
    Write-Host "[prepare:python] Found resources\python\python.exe, sync deps..."
    if (DoSyncDeps) {
        Write-Host "[prepare:python] Done."
        exit 0
    }
    Write-Host "[prepare:python] Sync failed, re-download embeddable..."
    $items = Get-ChildItem -Path $PyDir -Force -ErrorAction SilentlyContinue
    foreach ($it in $items) {
        if ($it.Name -ne "README.txt") {
            Remove-Item -LiteralPath $it.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host "[prepare:python] Download $Url"
try {
    Invoke-WebRequest -Uri $Url -OutFile $TempZip -UseBasicParsing
} catch {
    Write-Error "Download failed (check embed package exists on python.org for this version): $_"
    exit 1
}

Expand-Archive -Path $TempZip -DestinationPath $PyDir -Force
Remove-Item $TempZip -Force -ErrorAction SilentlyContinue

$pth = Get-ChildItem -Path $PyDir -Filter "python*._pth" | Select-Object -First 1
if (-not $pth) {
    Write-Error "Missing python*._pth in embed package."
    exit 1
}
$pthContent = Get-Content $pth.FullName -Raw
$pthContent = $pthContent -replace '(?m)^#\s*import site\s*$', 'import site'
if ($pthContent -notmatch '(?m)^import site\s*$') {
    $pthContent = $pthContent.TrimEnd() + "`r`nimport site`r`n"
}
Set-Content -Path $pth.FullName -Value $pthContent -NoNewline

$GetPip = Join-Path $PyDir "get-pip.py"
Write-Host "[prepare:python] Download get-pip.py"
Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $GetPip -UseBasicParsing

Write-Host "[prepare:python] Install pip"
& $PyExe $GetPip --no-warn-script-location
if ($LASTEXITCODE -ne 0) {
    Write-Error "get-pip failed."
    exit 1
}

if (-not (DoSyncDeps)) {
    Write-Error "pip install or import check failed."
    exit 1
}

Write-Host "[prepare:python] OK. Run npm run electron:pack to build installer."
