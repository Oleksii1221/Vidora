$ErrorActionPreference = 'Stop'
$workspaceRoot = Split-Path -Parent $PSScriptRoot
$compilerDir = Join-Path $workspaceRoot '.build-tools\Inno Setup 6'
$compilerPath = Join-Path $compilerDir 'ISCC.exe'
if (Test-Path -LiteralPath $compilerPath) { return $compilerPath }

# Official Inno Setup 6.7.4 release, pinned to the publisher's GitHub asset digest.
$downloadUrl = 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe'
$expectedSha256 = 'a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c'
$cacheDir = Join-Path $workspaceRoot '.build-tools'
New-Item -ItemType Directory -Path $cacheDir -Force | Out-Null
$downloadPath = Join-Path $cacheDir 'innosetup-6.7.4.exe'
if (-not (Test-Path -LiteralPath $downloadPath)) {
    Write-Host 'Downloading the Inno Setup compiler from its publisher...'
    Invoke-WebRequest -Uri $downloadUrl -OutFile $downloadPath -UseBasicParsing
}
if ((Get-FileHash -LiteralPath $downloadPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expectedSha256) {
    throw 'Inno Setup checksum mismatch. Delete the cached download and try again.'
}
Write-Host 'Installing the build compiler for the current user...'
$installArgs = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/CURRENTUSER', '/NOICONS', "/DIR=`"$compilerDir`"")
$compilerSetup = Start-Process -FilePath $downloadPath -ArgumentList $installArgs -WindowStyle Hidden -Wait -PassThru
if ($compilerSetup.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $compilerPath)) {
    throw "Inno Setup compiler installation failed (exit $($compilerSetup.ExitCode))."
}
return $compilerPath
