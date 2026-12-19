param(
    [switch]$SkipAppBuild,
    [string]$ISCCPath
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run setup.bat first.' }
if (-not $SkipAppBuild) { & (Join-Path $PSScriptRoot 'build.ps1') }

$appVersion = (& $pythonPath -c 'from vidora import __version__; print(__version__)').Trim()
if ($LASTEXITCODE -ne 0 -or $appVersion -notmatch '^\d+\.\d+\.\d+$') { throw 'Cannot read the application version.' }
$sourceDir = Join-Path $PSScriptRoot 'dist\Vidora'
$appExe = Join-Path $sourceDir 'Vidora.exe'
$workerExe = Join-Path $sourceDir 'VidoraWorker.exe'
foreach ($exePath in @($appExe, $workerExe)) {
    if (-not (Test-Path -LiteralPath $exePath)) { throw 'Application build is missing. Run without -SkipAppBuild.' }
    if ((Get-Item -LiteralPath $exePath).VersionInfo.ProductVersion -ne $appVersion) {
        throw 'Application build has a different version. Run without -SkipAppBuild.'
    }
}
foreach ($toolName in @('ffmpeg.exe', 'ffprobe.exe', 'deno.exe')) {
    if (-not (Test-Path -LiteralPath (Join-Path $sourceDir "_internal\tools\$toolName"))) {
        throw "The application build is missing $toolName. Rebuild the application."
    }
}
if (-not $ISCCPath) {
    $compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($compiler) { $ISCCPath = $compiler.Source }
}
if (-not $ISCCPath) {
    $candidates = @(
        (Join-Path $PSScriptRoot '.build-tools\Inno Setup 6\ISCC.exe'),
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 7\ISCC.exe"
    )
    $ISCCPath = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $ISCCPath) { $ISCCPath = & (Join-Path $PSScriptRoot 'scripts\setup_inno.ps1') }
if (-not (Test-Path -LiteralPath $ISCCPath)) { throw 'ISCC.exe was not found.' }

$outputDir = Join-Path $PSScriptRoot 'dist\installers'
& $ISCCPath "/DAppVersion=$appVersion" "/DSourceDir=$sourceDir" "/DOutputDir=$outputDir" (Join-Path $PSScriptRoot 'installer\Vidora.iss')
if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed.' }
$installerPath = Join-Path $outputDir "Vidora-Setup-V$appVersion-x64.exe"
$hash = (Get-FileHash -LiteralPath $installerPath -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath "$installerPath.sha256" -Value "$hash  $([IO.Path]::GetFileName($installerPath))" -Encoding ascii
Write-Host "Ready: $installerPath"
