; Inno Setup script. Compile with: ISCC.exe /DAppVersion=1.4.0 packaging\installer.iss
#ifndef AppVersion
  #error AppVersion is required: run packaging/build.ps1 (it passes /DAppVersion from __version__)
#endif
#define AppName "Taskbar Battery Widget"
#define AppExe "TaskbarBatteryWidget.exe"

[Setup]
AppId={{7B1E4C52-3A9D-4F68-9C0E-5D2A8F6B13E7}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=build\installer
#if FileExists("..\LICENSE")
LicenseFile=..\LICENSE
#endif
OutputBaseFilename=TaskbarBatteryWidget-Setup-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
; Never restore the tasks ticked in a previous run: the startup task default is derived from the
; real current state in InitializeWizard (below), so updating cannot silently re-enable a disabled entry.
UsePreviousTasks=no
; The default (append) keeps the uninstall rules of every version installed before: up to 1.22.1 one of them deleted
; the whole {app}, other people's files included. Overwriting drops it. What only an old log knew about is covered in
; [UninstallDelete] (desktop icon) and CurUninstallStepChanged (startup values).
UninstallLogMode=overwrite

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
spanish.StartWithWindows=Iniciar con Windows
english.StartWithWindows=Start with Windows

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "{cm:StartWithWindows}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "build\dist\TaskbarBatteryWidget\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#if FileExists("..\LICENSE")
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
#endif
#if FileExists("..\THIRD_PARTY_NOTICES.md")
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Same value name and format as startup.py (VALUE_NAME, quoted frozen exe path).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TaskbarBatteryWidget"; ValueData: """{app}\{#AppExe}"""; Tasks: startup; Flags: uninsdeletevalue
; Ticking the task is an explicit opt-in: also clear a "disabled" flag left by Task Manager / Settings.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"; ValueType: binary; ValueName: "TaskbarBatteryWidget"; ValueData: "02 00 00 00 00 00 00 00 00 00 00 00"; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; In-app updates run the installer with /SILENT /LAUNCHAPP=1: relaunch the app afterwards (a Qt app does not
; register with Restart Manager, so /RESTARTAPPLICATIONS would not bring it back). Never fires in interactive runs.
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser skipifnotsilent; Check: LaunchAppRequested

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#AppExe}"; Flags: runhidden; RunOnceId: "KillApp"

[UninstallDelete]
; User config in %APPDATA%\TaskbarBatteryWidget is intentionally left untouched.
; Only the app's own subfolder is emptied: {app} may be a folder the user chose and keeps other files in. The
; installed files next to it are removed by the uninstaller itself, and {app} only goes when it ends up empty.
Type: filesandordirs; Name: "{app}\_internal"
Type: dirifempty; Name: "{app}"
; The check runs while installing: an icon that is already there was created by a previous version.
Type: files; Name: "{autodesktop}\{#AppName}.lnk"; Check: DesktopIconExists

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  ApprovedKey = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run';

{ True when the Run value points into this install dir and Task Manager has not disabled it }
function StartupCurrentlyEnabled: Boolean;
var
  V: String;
  B: AnsiString;
begin
  Result := False;
  if RegQueryStringValue(HKEY_CURRENT_USER, RunKey, 'TaskbarBatteryWidget', V) then
    if Pos(Lowercase(WizardDirValue), Lowercase(V)) > 0 then
    begin
      Result := True;
      if RegQueryBinaryValue(HKEY_CURRENT_USER, ApprovedKey, 'TaskbarBatteryWidget', B) then
        if (Length(B) > 0) and ((Ord(B[1]) and 1) <> 0) then
          Result := False;
    end;
end;

{ True when started with /LAUNCHAPP=1 (the in-app updater) }
function LaunchAppRequested: Boolean;
begin
  Result := ExpandConstant('{param:LAUNCHAPP|0}') = '1';
end;

function DesktopIconExists: Boolean;
begin
  Result := FileExists(ExpandConstant('{autodesktop}\{#AppName}.lnk'));
end;

procedure InitializeWizard;
begin
  { tick "Start with Windows" only if it is genuinely on right now (update keeps it; a disabled one stays off) }
  if StartupCurrentlyEnabled then
    WizardSelectTasks('startup');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  V: String;
begin
  if CurUninstallStep = usPostUninstall then
    { keep both values if Run points at another copy; without a Run value the approval flag is a leftover }
    if not RegQueryStringValue(HKEY_CURRENT_USER, RunKey, 'TaskbarBatteryWidget', V)
       or (Pos(Lowercase(ExpandConstant('{app}')), Lowercase(V)) > 0) then
    begin
      RegDeleteValue(HKEY_CURRENT_USER, RunKey, 'TaskbarBatteryWidget');
      RegDeleteValue(HKEY_CURRENT_USER, ApprovedKey, 'TaskbarBatteryWidget');
    end;
end;
