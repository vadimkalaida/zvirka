; Inno Setup script for the «Рукопис» Windows installer.
; Build after PyInstaller:  iscc packages\handwriting\packaging\installer.iss
; Installs per-user (no administrator rights needed), Ukrainian installer language.

#if Ver < EncodeVer(6, 5, 2)
  #error Inno Setup 6.5.2+ is required for a single installer larger than 2 GB (AI model)
#endif

#define AppName "Рукопис"
#define AppVersion "0.4.0"
#define AppExe "Rukopys.exe"

[Setup]
AppId={{33547A54-5382-43AC-9371-4F88D844F9DC}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Zvirka
DefaultDirName={localappdata}\Programs\Rukopys
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\..\build\installer
OutputBaseFilename=rukopys-setup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
SetupIconFile=rukopys.ico

[Languages]
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\..\build\dist\rukopys\*"; DestDir: "{app}"; Excludes: "*.gguf"; Flags: ignoreversion recursesubdirs createallsubdirs
; AI model weights are already compressed: store them as-is (much faster build, same size)
Source: "..\..\..\build\dist\rukopys\_internal\rukopys\vlm\models\*.gguf"; DestDir: "{app}\_internal\rukopys\vlm\models"; Flags: ignoreversion nocompression skipifsourcedoesntexist

; Replace the program's files as a whole: files a new build no longer has must not stay behind.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Перевірити встановлення (самоперевірка)"; Filename: "{cmd}"; Parameters: "/k ""{app}\rukopys-cli.exe"" --self-test"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
