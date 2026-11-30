; Inno Setup script for the Windows installer.
; Build after PyInstaller:  iscc packaging\installer.iss
; Installs per-user (no administrator rights needed), Ukrainian installer language.

#if Ver < EncodeVer(6, 5, 2)
  #error Inno Setup 6.5.2+ is required for a single installer larger than 2 GB (AI model)
#endif

#define AppName "Звірка"
#define AppVersion "0.3.1"
#define AppExe "Zvirka.exe"

[Setup]
AppId={{6B0E3B8C-5D2F-4E7A-9C51-2F8A7D3E4B10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Zvirka
DefaultDirName={localappdata}\Programs\Zvirka
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\build\installer
OutputBaseFilename=zvirka-setup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
SetupIconFile=zvirka.ico

[Languages]
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\build\dist\zvirka\*"; DestDir: "{app}"; Excludes: "*.gguf"; Flags: ignoreversion recursesubdirs createallsubdirs
; AI model weights are already compressed: store them as-is (much faster build, same size)
Source: "..\build\dist\zvirka\_internal\passcheck\vlm\models\*.gguf"; DestDir: "{app}\_internal\passcheck\vlm\models"; Flags: ignoreversion nocompression skipifsourcedoesntexist

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Перевірити встановлення (самоперевірка)"; Filename: "{cmd}"; Parameters: "/k ""{app}\zvirka-cli.exe"" --self-test"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
