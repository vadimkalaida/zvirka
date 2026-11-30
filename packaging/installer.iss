; Inno Setup script for the Windows installer.
; Build after PyInstaller:  iscc packaging\installer.iss
; Installs per-user (no administrator rights needed), Ukrainian installer language.

#define AppName "Перевірка DS-160"
#define AppVersion "0.1.0"
#define AppExe "passcheck.exe"

[Setup]
AppId={{6B0E3B8C-5D2F-4E7A-9C51-2F8A7D3E4B10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=passcheck
DefaultDirName={localappdata}\Programs\Passcheck
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\build\installer
OutputBaseFilename=passcheck-setup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}

[Languages]
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\build\dist\passcheck\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Перевірити встановлення (самоперевірка)"; Filename: "{cmd}"; Parameters: "/k ""{app}\passcheck-cli.exe"" --self-test"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
