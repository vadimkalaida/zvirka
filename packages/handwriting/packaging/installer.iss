; Inno Setup script for the «Рукопис» Windows installer.
; Build after PyInstaller:  iscc packages\handwriting\packaging\installer.iss
; Installs per-user (no administrator rights needed), Ukrainian installer language.
;
; Two variants from this one script:
;   full (default):  iscc /DModelId=<id> installer.iss             -> rukopys-setup-<ver>.exe (~3 GB)
;                    installs the program AND the AI model into {app}\models
;   program only:    iscc /DModelId=<id> /DUpdateOnly installer.iss -> rukopys-update-<ver>.exe
;                    replaces the program, leaves {app}\models alone (used by the update button)

#ifndef ModelId
  #error Pass /DModelId=<12 hex chars> (scripts/publish_release.py model-id vlm_assets.json)
#endif

#if Ver < EncodeVer(6, 5, 2)
  #error Inno Setup 6.5.2+ is required for a single installer larger than 2 GB (AI model)
#endif

#define AppName "Рукопис"
#define AppVersion "0.5.0"
#define AppExe "Rukopys.exe"
#define AppIdBare "{33547A54-5382-43AC-9371-4F88D844F9DC}"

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
#ifdef UpdateOnly
OutputBaseFilename=rukopys-update-{#AppVersion}
#else
OutputBaseFilename=rukopys-setup-{#AppVersion}
#endif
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
; The model lives in build\dist\rukopys\models (the workflow copies it there), not in _internal.
Source: "..\..\..\build\dist\rukopys\*"; DestDir: "{app}"; Excludes: "models\*,*.gguf"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifndef UpdateOnly
; AI model weights are already compressed: store them as-is (much faster build, same size)
Source: "..\..\..\build\dist\rukopys\models\*.gguf"; DestDir: "{app}\models"; Flags: ignoreversion nocompression skipifsourcedoesntexist
#endif

; Replace the program's files as a whole: files a new build no longer has must not stay behind.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
#ifndef UpdateOnly
Type: filesandordirs; Name: "{app}\models"
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Перевірити встановлення (самоперевірка)"; Filename: "{cmd}"; Parameters: "/k ""{app}\rukopys-cli.exe"" --self-test"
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

#ifndef UpdateOnly
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    SaveStringToFile(ExpandConstant('{app}\models\model_id.txt'), '{#ModelId}', False);
end;
#else
function InstalledDir: String;
begin
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#AppIdBare}_is1', 'Inno Setup: App Path', Result) then
    Result := '';
end;

// Safety net: the program checks this too before it starts us. Nothing is changed unless the
// installed AI model is the one this version expects; otherwise the old program is reopened.
function InitializeSetup: Boolean;
var
  Dir: String;
  Id: AnsiString;
  RC: Integer;
begin
  Dir := InstalledDir;
  Result := (Dir <> '') and LoadStringFromFile(Dir + '\models\model_id.txt', Id)
    and (Trim(String(Id)) = '{#ModelId}')
    and FileExists(Dir + '\models\Qwen3VL-4B-Instruct-Q4_K_M.gguf')
    and FileExists(Dir + '\models\mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf');
  if (not Result) and (Dir <> '') and FileExists(Dir + '\{#AppExe}') then
    Exec(Dir + '\{#AppExe}', '', '', SW_SHOW, ewNoWait, RC);
end;
#endif

