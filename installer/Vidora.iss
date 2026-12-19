; Version and absolute build paths are supplied by build-installer.ps1.
#ifndef AppVersion
  #error AppVersion is required. Use build-installer.ps1.
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Vidora"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\installers"
#endif

[Setup]
AppId={{D601CC90-DF85-4BED-A338-7AF160A60E14}
AppName=Vidora
AppVersion={#AppVersion}
AppVerName=Vidora V{#AppVersion}
AppPublisher=Oleksii1221
AppPublisherURL=https://github.com/Oleksii1221/Vidora
AppSupportURL=https://github.com/Oleksii1221/Vidora/issues
DefaultDirName={localappdata}\Programs\Vidora
DefaultGroupName=Vidora
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=Vidora-Setup-V{#AppVersion}-x64
SetupIconFile=..\assets\vidora.ico
UninstallDisplayIcon={app}\Vidora.exe
VersionInfoVersion={#AppVersion}.0
VersionInfoDescription=Vidora Setup
WizardStyle=modern dynamic
ShowLanguageDialog=yes
LanguageDetectionMethod=uilanguage
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no
SetupLogging=yes
UninstallDisplayName=Vidora
Uninstallable=yes

[Languages]
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\Vidora.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\VidoraWorker.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Vidora"; Filename: "{app}\Vidora.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Vidora"; Filename: "{app}\Vidora.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Vidora.exe"; Description: "{cm:LaunchProgram,Vidora}"; Flags: nowait postinstall skipifsilent

; No user data is registered for deletion: the uninstaller removes only installed files.
