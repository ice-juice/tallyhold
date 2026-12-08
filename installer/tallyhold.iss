; TallyHold installer script (Inno Setup 6).
; Build:  ISCC.exe installer\tallyhold.iss
; Input:  dist\tallyhold\  (produced by build-desktop.ps1)
; Output: dist\installer\tallyhold-setup-<version>.exe
;
; Per-user install by design: the app writes its data\ folder next to the exe,
; so the target directory must be writable without administrator rights.
; Never install under Program Files.

#define MyAppName "TallyHold"
#define MyAppVersion "0.5.0"
#define MyAppExeName "tallyhold.exe"
#define SourceDir "..\dist\tallyhold"

[Setup]
AppId={{C2EB1820-7F0C-4533-B319-BD8C7E329E8B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppName}
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}

; Per-user, no UAC prompt.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes

OutputDir=..\dist\installer
OutputBaseFilename=tallyhold-setup-{#MyAppVersion}
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}

Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; The app lives in the tray; shut it down before replacing files on upgrade.
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "Start {#MyAppName} when I sign in (minimized to the tray)"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
; Everything PyInstaller produced, minus any local ledger or secrets that may
; be sitting in the build output. The data\ folder is created at first run.
Source: "{#SourceDir}\*"; DestDir: "{app}"; \
    Excludes: "data,data\*,*.enc,.local.key,*.db,*.db-wal,*.db-shm"; \
    Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Autostart goes through the same HKCU Run value the app's own Settings switch
; writes, so the installer checkbox and the in-app toggle can never disagree.
; A Startup-folder shortcut would be a second, invisible source of truth.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "{#MyAppName}"; \
    ValueData: """{app}\{#MyAppExeName}"" --minimized"; \
    Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; \
    Flags: nowait postinstall skipifsilent

; No [UninstallDelete] entry for {app}\data on purpose: uninstalling must not
; destroy the user's ledger (app.db) or their encrypted notification secrets.

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { uninsdeletevalue only covers the value when the installer itself created it.
    If the user switched autostart on from inside the app, the Run value would
    survive uninstall and point at a deleted exe, so remove it unconditionally. }
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER,
      'Software\Microsoft\Windows\CurrentVersion\Run', '{#MyAppName}');
end;
