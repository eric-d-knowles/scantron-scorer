; Inno Setup script: makes ScantronScorer-Windows-Setup.exe (installs for the current user, no admin needed)
[Setup]
AppId={{6B0E3C52-6B0B-4B57-9C39-0B6B6F0F95A4}
AppName=Scantron Scorer
AppVersion={#Version}
AppPublisher=Eric D. Knowles
AppPublisherURL=https://github.com/eric-d-knowles/scantron-scorer
DefaultDirName={autopf}\Scantron Scorer
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\Scantron Scorer.exe
OutputDir=..\dist
OutputBaseFilename=ScantronScorer-Windows-Setup
WizardStyle=modern
ChangesAssociations=yes

[Tasks]
Name: desktopicon; Description: "Add a desktop shortcut"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Scantron Scorer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Registry]
Root: HKA; Subkey: "Software\Classes\.scantron"; ValueType: string; ValueData: "ScantronScorer.Exam"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\ScantronScorer.Exam"; ValueType: string; ValueData: "Scantron Scorer exam"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\ScantronScorer.Exam\DefaultIcon"; ValueType: string; ValueData: "{app}\Scantron Scorer.exe,0"
Root: HKA; Subkey: "Software\Classes\ScantronScorer.Exam\shell\open\command"; ValueType: string; ValueData: """{app}\Scantron Scorer.exe"" ""%1"""

[Icons]
Name: "{autoprograms}\Scantron Scorer"; Filename: "{app}\Scantron Scorer.exe"
Name: "{autodesktop}\Scantron Scorer"; Filename: "{app}\Scantron Scorer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Scantron Scorer.exe"; Description: "Open Scantron Scorer"; Flags: postinstall nowait skipifsilent
