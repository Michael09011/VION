#define AppVersion "0.3.2"

[Setup]
AppId=VION.Player.Windows
AppName=VION
AppVersion={#AppVersion}
AppPublisher=VION Project
AppPublisherURL=https://github.com/Michael09011/VION
DefaultDirName={localappdata}\Programs\VION
DefaultGroupName=VION
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\windows-release
OutputBaseFilename=VION-{#AppVersion}-windows-x64-setup
Compression=lzma2/fast
SolidCompression=yes
SetupIconFile=..\windows-build\VION.ico
UninstallDisplayIcon={app}\VION.exe

[Files]
Source: "..\dist\VION\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\VION"; Filename: "{app}\VION.exe"; IconFilename: "{app}\VION.exe"; AppUserModelID: "VION.Player.Windows"
