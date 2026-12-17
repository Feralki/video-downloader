#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
[Setup]
AppId={{7B0E6E8C-3E0B-4E0E-9C57-5D1B7B0E51D3}
AppName=Video Downloader
AppVersion={#AppVersion}
AppPublisher=Feralki
DefaultDirName={localappdata}\Programs\VideoDownloader
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=VideoDownloader-Setup
SetupIconFile=..\app.ico
UninstallDisplayIcon={app}\app.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktop; Description: "Put an icon on the desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\runtime"

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Video Downloader"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; AppUserModelID: "Feralki.VideoDownloader"
Name: "{autodesktop}\Video Downloader"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; AppUserModelID: "Feralki.VideoDownloader"; Tasks: desktop

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; Description: "Open Video Downloader"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
