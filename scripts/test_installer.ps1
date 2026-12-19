param([string]$InstallerPath)

$ErrorActionPreference = 'Stop'
$workspaceRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $workspaceRoot
$pythonPath = Join-Path $workspaceRoot '.venv\Scripts\python.exe'
$appVersion = (& $pythonPath -c 'from vidora import __version__; print(__version__)').Trim()
if ($LASTEXITCODE -ne 0) { throw 'Cannot read the application version.' }
if (-not $InstallerPath) { $InstallerPath = Join-Path $workspaceRoot "dist\installers\Vidora-Setup-V$appVersion-x64.exe" }
$InstallerPath = (Resolve-Path -LiteralPath $InstallerPath).Path
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{D601CC90-DF85-4BED-A338-7AF160A60E14}_is1'
if (Test-Path -LiteralPath $uninstallKey) { throw 'Vidora is already installed. Use an isolated Windows user to run this test.' }

$testId = [guid]::NewGuid().ToString('N')
$testRoot = Join-Path $workspaceRoot "artifacts\installer-smoke\$testId"
$installDir = Join-Path $testRoot 'application'
$profileDir = Join-Path $testRoot 'profile'
$mediaDir = Join-Path $testRoot 'media'
$groupName = 'Vidora'
$shortcutPath = Join-Path ([Environment]::GetFolderPath('Programs')) "$groupName\Vidora.lnk"
if (Test-Path -LiteralPath $shortcutPath) { throw 'A Vidora Start menu shortcut already exists. Use an isolated Windows user.' }
New-Item -ItemType Directory -Path $profileDir, $mediaDir -Force | Out-Null
$profilePath = Join-Path $profileDir 'settings.json'
$mediaPath = Join-Path $mediaDir 'keep-this-file.txt'
Set-Content -LiteralPath $profilePath -Value '{"language":"en","theme":"dark"}' -Encoding utf8
Set-Content -LiteralPath $mediaPath -Value 'User media must survive uninstall.' -Encoding utf8
$profileHash = (Get-FileHash -LiteralPath $profilePath).Hash
$mediaHash = (Get-FileHash -LiteralPath $mediaPath).Hash

function Assert-PreservedData {
    if ((Get-FileHash -LiteralPath $profilePath).Hash -ne $profileHash -or
        (Get-FileHash -LiteralPath $mediaPath).Hash -ne $mediaHash) {
        throw 'User data was modified.'
    }
}

try {
    foreach ($language in @('ukrainian', 'english')) {
        $logPath = Join-Path $testRoot "$language-install.log"
        $installArgs = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-',
            "/LANG=$language", "/DIR=`"$installDir`"",
            '/TASKS=', "/LOG=`"$logPath`"")
        $setupProcess = Start-Process -FilePath $InstallerPath -ArgumentList $installArgs -WindowStyle Hidden -Wait -PassThru
        if ($setupProcess.ExitCode -ne 0) { throw "Installer failed (exit $($setupProcess.ExitCode)). See $logPath" }
        $registration = Get-ItemProperty -LiteralPath $uninstallKey
        if ($registration.DisplayVersion -ne $appVersion) { throw 'Incorrect installed version.' }
        if ([IO.Path]::GetFullPath($registration.InstallLocation).TrimEnd('\') -ne [IO.Path]::GetFullPath($installDir)) {
            throw 'Installer used an unexpected target directory.'
        }
        $expectedFiles = Get-ChildItem -LiteralPath (Join-Path $workspaceRoot 'dist\Vidora') -Recurse -File
        foreach ($sourceFile in $expectedFiles) {
            $relativePath = $sourceFile.FullName.Substring((Join-Path $workspaceRoot 'dist\Vidora').Length + 1)
            if (-not (Test-Path -LiteralPath (Join-Path $installDir $relativePath))) { throw "Installed file missing: $relativePath" }
        }
        foreach ($relativePath in @('Vidora.exe', 'VidoraWorker.exe', '_internal\vidora\locales\uk.yml', '_internal\vidora\locales\en.yml')) {
            $sourceHash = (Get-FileHash -LiteralPath (Join-Path $workspaceRoot "dist\Vidora\$relativePath")).Hash
            $installedHash = (Get-FileHash -LiteralPath (Join-Path $installDir $relativePath)).Hash
            if ($sourceHash -ne $installedHash) { throw "Installed file mismatch: $relativePath" }
        }
        if (-not (Test-Path -LiteralPath $shortcutPath)) { throw 'Start menu shortcut was not created.' }
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($shortcutPath)
        if ($shortcut.TargetPath -ne (Join-Path $installDir 'Vidora.exe')) { throw 'Start menu shortcut has an incorrect target.' }
        Assert-PreservedData
        Write-Host "PASS: $language install, complete payload, version, shortcut and data preservation."
    }
} finally {
    if (Test-Path -LiteralPath $uninstallKey) {
        $registeredDir = [IO.Path]::GetFullPath((Get-ItemProperty -LiteralPath $uninstallKey).InstallLocation).TrimEnd('\')
        $expectedDir = [IO.Path]::GetFullPath($installDir)
        $allowedRoot = [IO.Path]::GetFullPath((Join-Path $workspaceRoot 'artifacts\installer-smoke')) + '\'
        if ($registeredDir -ne $expectedDir -or -not $registeredDir.StartsWith($allowedRoot, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Refusing to uninstall outside the verified test directory.'
        }
        $uninstaller = Join-Path $registeredDir 'unins000.exe'
        $uninstallProcess = Start-Process -FilePath $uninstaller -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$(Join-Path $testRoot 'uninstall.log')`"") -WindowStyle Hidden -Wait -PassThru
        if ($uninstallProcess.ExitCode -ne 0) { throw "Uninstall failed (exit $($uninstallProcess.ExitCode))." }
    }
}
if (Test-Path -LiteralPath $uninstallKey) { throw 'Uninstall registration was not removed.' }
if (Test-Path -LiteralPath $shortcutPath) { throw 'Start menu shortcut was not removed.' }
if (Test-Path -LiteralPath (Join-Path $installDir 'Vidora.exe')) { throw 'Installed application was not removed.' }
Assert-PreservedData
Write-Host 'PASS: uninstall removed the application, registration and shortcut; user data remains.'
