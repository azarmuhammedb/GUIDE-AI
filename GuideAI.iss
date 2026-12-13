#define MyAppName "GuideAI"
#define MyAppVersion "0.4.0"
#define MyAppPublisher "GuideAI"
#define MyAppExeName "GuideAI.exe"

[Setup]
AppId={{A6C2E6A1-7D5B-4C90-9B12-51D4F0A1C832}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\GuideAI
DefaultGroupName=GuideAI
OutputDir=installer
OutputBaseFilename=GuideAI-Setup-{#MyAppVersion}
ArchitecturesInstallIn64BitMode=x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Files]
Source: "dist\GuideAI\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\GuideAI"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\GuideAI"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch GuideAI"; Flags: nowait postinstall skipifsilent
