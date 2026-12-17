#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
[Setup]
AppId={{7B0E6E8C-3E0B-4E0E-9C57-5D1B7B0E51D3}
AppName=Kura
AppVersion={#AppVersion}
AppPublisher=Feralki
DefaultDirName={localappdata}\Programs\Kura
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Kura-Setup
SetupIconFile=..\app.ico
UninstallDisplayIcon={app}\app.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktop; Description: "Put an icon on the desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
; the app's old name
Type: files; Name: "{autoprograms}\Video Downloader.lnk"
Type: files; Name: "{autodesktop}\Video Downloader.lnk"

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Kura"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; AppUserModelID: "Feralki.Kura"
Name: "{autodesktop}\Kura"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; AppUserModelID: "Feralki.Kura"; Tasks: desktop

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; Description: "Open Kura"; Flags: nowait postinstall skipifsilent
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; Flags: nowait; Check: IsSelfUpdate

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
function IsSelfUpdate: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tries: Integer;
begin
  Result := '';
  for Tries := 1 to 60 do
  begin
    if not (CheckForMutexes('KuraIsOpen')) then Exit;
    Sleep(500);
  end;
  Result := 'Kura is still open. Close it, then try again.';
end;
