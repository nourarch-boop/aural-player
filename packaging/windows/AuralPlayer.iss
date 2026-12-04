#ifndef AppVersion
  #error Pass /DAppVersion to ISCC.
#endif

[Setup]
AppId={{1BF68DED-F8BF-4529-8A03-3441A77B2B40}
AppName=Aural Player
AppVersion={#AppVersion}
AppPublisher=Nour
AppPublisherURL=https://github.com/nourarch-boop/aural-player
DefaultDirName={localappdata}\Programs\Aural Player
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.17763
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\Aural Player.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
SourceDir=..\..
OutputBaseFilename=Aural-Player-V{#AppVersion}-Windows-x64-Setup

[Files]
Source: "dist\Aural Player\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Aural Player"; Filename: "{app}\Aural Player.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Aural Player.exe"; Description: "Launch Aural Player"; Flags: nowait postinstall skipifsilent
