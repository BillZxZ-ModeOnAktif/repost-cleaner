; Inno Setup script - builds the "next, next, install" wizard for Repost Cleaner.
; Run AFTER PyInstaller has produced dist\RepostCleaner\ .
;   iscc installer\RepostCleaner.iss            (optionally: /DAppVersion=1.0.0)

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppName "Repost Cleaner"
#define AppExe  "RepostCleaner.exe"

[Setup]
AppId={{B7E2C1D4-5A3F-4E8B-9C26-7D1F0A94E3B8}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppName}
; Default = current user only (no admin prompt), e.g. C:\Users\<you>\AppData\Local\Programs\Repost Cleaner.
; The user can pick any folder on the "Select Destination Location" page, or choose "all users" at the start.
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=RepostCleaner-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\RepostCleaner\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Name: "launch"; Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
