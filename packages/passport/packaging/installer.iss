; Inno Setup script for the «Звірка» Windows installer.
; Build after PyInstaller:  iscc packages\passport\packaging\installer.iss
; Installs per-user (no administrator rights needed), Ukrainian installer language.

#define AppName "Звірка"
#define AppVersion "0.4.0"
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
OutputDir=..\..\..\build\installer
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
Source: "..\..\..\build\dist\zvirka\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Replace the program's files as a whole. Up to 0.3.x «Звірка» also held handwriting and its AI
; model (~2.7 GB, now in «Рукопис»); files a new build no longer has must not stay behind.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Перевірити встановлення (самоперевірка)"; Filename: "{cmd}"; Parameters: "/k ""{app}\zvirka-cli.exe"" --self-test"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; A silent update started by the program's own button reopens it (it passes /RELAUNCH).
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: WizardSilent and ShouldRelaunch

[Code]
function ShouldRelaunch: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/RELAUNCH') = 0 then
      Result := True;
end;
