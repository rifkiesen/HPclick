; Inno Setup betigi - HP Send Windows kurulum dosyasi
#define AppVersion GetEnv("HPSEND_VERSION")

[Setup]
AppName=HP Send
AppVersion={#AppVersion}
AppPublisher=HP Send
DefaultDirName={autopf}\HP Send
DefaultGroupName=HP Send
OutputDir=..\dist
OutputBaseFilename=HPSend-Kurulum
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaustu kisayolu olustur"; Flags: checkedonce

[Files]
Source: "..\dist\HPSend.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\hpsend-cli.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\HP Send"; Filename: "{app}\HPSend.exe"
Name: "{group}\HP Send komut satiri"; Filename: "{cmd}"; Parameters: "/k cd /d ""{app}"" && hpsend-cli.exe --help"
Name: "{group}\Kaldir"; Filename: "{uninstallexe}"
Name: "{autodesktop}\HP Send"; Filename: "{app}\HPSend.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\HPSend.exe"; Description: "HP Send'i ac"; Flags: nowait postinstall skipifsilent
