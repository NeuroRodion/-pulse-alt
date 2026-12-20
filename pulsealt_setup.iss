; Пульс Альт - установщик Windows (Inno Setup 6)
#define MyAppName "Пульс Альт"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "NeuroRodion"
#define MyAppExeName "PulseAlt.exe"
#define MyAppIcon "app_icon_v2.ico"

[Setup]
AppId={{0A7E8B64-2C4A-4D9E-9E6A-B3F0D2A1C7E1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion=1.1.0
VersionInfoProductName={#MyAppName}
DefaultDirName={localappdata}\PulseAlt
PrivilegesRequired=lowest
OutputDir=.
OutputBaseFilename=PulseAlt_Setup
SetupIconFile={#MyAppIcon}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#MyAppIcon}
UninstallDisplayName={#MyAppName}
AppPublisherURL=https://github.com/NeuroRodion/-pulse-alt
AppSupportURL=https://github.com/NeuroRodion/-pulse-alt

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на Рабочем столе"; GroupDescription: "Дополнительные значки:"
Name: "startmenuicon"; Description: "Создать ярлык в меню «Пуск»"; GroupDescription: "Дополнительные значки:"

[Files]
Source: "dist\PulseAlt\PulseAlt.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\PulseAlt\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "app_icon_v2.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppIcon}"; Tasks: startmenuicon; Comment: "Пульс Альт - ИИ-ассистент"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppIcon}"; Tasks: desktopicon; Comment: "Пульс Альт - ИИ-ассистент"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить {#MyAppName}"; Flags: nowait postinstall skipifsilent