; Inno Setup betigi - HP Send Windows kurulum dosyasi
#define AppVersion GetEnv("HPSEND_VERSION")

[Setup]
SetupIconFile=..\hpsend\plotsend.ico
UninstallDisplayIcon={app}\PlotSend.exe
ChangesAssociations=yes
AppName=PlotSend
AppVersion={#AppVersion}
AppPublisher=PlotSend
DefaultDirName={autopf}\PlotSend
DefaultGroupName=PlotSend
OutputDir=..\dist
OutputBaseFilename=PlotSend-Kurulum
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
Source: "..\dist\PlotSend.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\plotsend-cli.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\PlotSend"; Filename: "{app}\PlotSend.exe"
Name: "{group}\PlotSend komut satiri"; Filename: "{cmd}"; Parameters: "/k cd /d ""{app}"" && plotsend-cli.exe --help"
Name: "{group}\Kaldir"; Filename: "{uninstallexe}"
Name: "{autodesktop}\PlotSend"; Filename: "{app}\PlotSend.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PlotSend.exe"; Description: "PlotSend'i ac"; Flags: nowait postinstall skipifsilent

[Registry]
; Sag tik > "PlotSend ile yazdir" (PDF, JPEG, TIFF, PLT)
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.pdf\shell\PlotSend"; ValueType: string; ValueData: "PlotSend ile yazdir"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.pdf\shell\PlotSend\command"; ValueType: string; ValueData: """{app}\PlotSend.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\PlotSend"; ValueType: string; ValueData: "PlotSend ile yazdir"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.jpg\shell\PlotSend\command"; ValueType: string; ValueData: """{app}\PlotSend.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.tif\shell\PlotSend"; ValueType: string; ValueData: "PlotSend ile yazdir"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.tif\shell\PlotSend\command"; ValueType: string; ValueData: """{app}\PlotSend.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.plt\shell\PlotSend"; ValueType: string; ValueData: "PlotSend ile yazdir"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.plt\shell\PlotSend\command"; ValueType: string; ValueData: """{app}\PlotSend.exe"" ""%1"""
