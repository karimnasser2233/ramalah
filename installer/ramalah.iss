; Ramalah Inno Setup script (v3 #46, rebranded v4).
; Builds RamalahSetup.exe: wizard pages, license agreement, install
; location, Start Menu + desktop shortcuts, "launch Ramalah" checkbox,
; uninstaller, scheduled-task registration, silent VC++ redist install.
;
; NOTE: this script is authored on Linux and has NOT been compiled here -
; Inno Setup runs on Windows only. It is compiled by build_windows.ps1
; (or by the GitHub Actions windows-ci.yml job) on a real Windows machine.
; See installer/README.md.

#define MyAppName "Ramalah"
#define MyAppVersion "4.0.0"
#define MyAppPublisher "Karim Nasser"
#define MyAppURL "https://github.com/karimnasser2233/ramalah"
#define MyAppExeName "Ramalah.exe"

[Setup]
AppId={{8F3A1C2E-7B4D-4A9E-9C1F-2D5E6A7B8C9D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE.txt
OutputDir=..\dist
OutputBaseFilename=RamalahSetup-{#MyAppVersion}
SetupIconFile=..\website\logo.ico
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
MinVersion=10.0.17763
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Start Ramalah when Windows starts"; GroupDescription: "Startup"; Flags: checked
Name: "scheduled"; Description: "Register scheduled tasks (Morning Brief 06:00, Nightly Review 03:00)"; GroupDescription: "Automation"; Flags: checked

[Files]
; The frozen Python app + bundled Node + orb UI, produced by
; PyInstaller (ramalah.spec) and `npm run build` - see build_windows.ps1.
Source: "..\dist\Ramalah\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\updater\config.json"; DestDir: "{app}\updater"; Flags: ignoreversion onlybelowversion
; .env, memory.json, history.json, calls/messages.json are NEVER shipped:
; they are created only-if-missing on first run (see [Run] below).

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Visual C++ redistributable, silently, only if the file was placed next
; to the installer (download it free from Microsoft - see README.md).
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /quiet /norestart"; StatusMsg: "Installing Visual C++ redistributable..."; Flags: skipifdoesntexist
; Register the scheduled tasks the setup script used to create.
Filename: "schtasks"; Parameters: "/create /tn ""Ramalah Brain Server"" /tr ""\""{app}\brain\zaky-brain.bat\"""" /sc onlogon /delay 0000:30 /f"; Flags: runhidden; Tasks: scheduled
Filename: "schtasks"; Parameters: "/create /tn ""Ramalah Orb"" /tr ""\""{app}\orb-ui\zaky-orb.bat\"""" /sc onlogon /delay 0001:00 /f"; Flags: runhidden; Tasks: scheduled
Filename: "schtasks"; Parameters: "/create /tn ""Ramalah Morning Brief"" /tr ""\""{app}\routines\zaky-morning-brief.bat\"""" /sc daily /st 06:00 /f"; Flags: runhidden; Tasks: scheduled
Filename: "schtasks"; Parameters: "/create /tn ""Ramalah Nightly Review"" /tr ""\""{app}\brain\zaky-nightly.bat\"""" /sc daily /st 03:00 /f"; Flags: runhidden; Tasks: scheduled
; Autostart: the app window itself (not the browser).
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent; Tasks: autostart

[UninstallRun]
Filename: "schtasks"; Parameters: "/delete /tn ""Ramalah Brain Server"" /f"; Flags: runhidden
Filename: "schtasks"; Parameters: "/delete /tn ""Ramalah Orb"" /f"; Flags: runhidden
Filename: "schtasks"; Parameters: "/delete /tn ""Ramalah Morning Brief"" /f"; Flags: runhidden
Filename: "schtasks"; Parameters: "/delete /tn ""Ramalah Nightly Review"" /f"; Flags: runhidden

[Code]
function InitializeSetup(): Boolean;
begin
  Result := True;
end;
