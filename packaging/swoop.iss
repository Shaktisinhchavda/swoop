; The installer. For this user only, so Windows asks for no administrator.
;   iscc /DVersion=1.0.0 packaging\swoop.iss
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6E0C2C7E-5B0B-4B7F-9A55-3D1B5F6C9A21}
AppName=Swoop
AppVersion={#Version}
AppVerName=Swoop {#Version}
AppPublisher=Shaktisinh Chavda
VersionInfoVersion={#Version}
DefaultDirName={autopf}\Swoop
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=auto
DisableReadyPage=yes
LicenseFile=..\LICENSE
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Swoop holds this while it runs, so its files are never replaced under it.
AppMutex=Swoop
SetupIconFile=..\swoop\ui\swoop.ico
UninstallDisplayIcon={app}\Swoop.exe
UninstallDisplayName=Swoop
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
SourceDir=.
OutputDir=..\dist
OutputBaseFilename=Swoop-Setup-{#Version}

[Tasks]
Name: desktop; Description: "Put Swoop on the desktop"
Name: startup; Description: "Start Swoop with Windows"; Flags: unchecked

[InstallDelete]
; Parts of an older version that the new one no longer has.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Swoop\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Swoop"; Filename: "{app}\Swoop.exe"; AppUserModelID: "Swoop"
Name: "{autodesktop}\Swoop"; Filename: "{app}\Swoop.exe"; AppUserModelID: "Swoop"; Tasks: desktop

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Swoop"; ValueData: """{app}\Swoop.exe"""; Tasks: startup
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Swoop"; ValueType: none; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\Swoop.exe"; Description: "Start Swoop"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data: String;
begin
  Data := ExpandConstant('{localappdata}\Swoop');
  if (Step = usPostUninstall) and DirExists(Data) then
    if SuppressibleMsgBox('Also delete what Swoop learned, its settings, its log and the speech model?' + #13#10 + Data,
                          mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(Data, True, True, True);
end;
