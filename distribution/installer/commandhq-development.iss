[Setup]
AppId={{A42A7C74-24D4-45DC-9A92-754D08C82B16}
AppName=Command HQ Development
AppVersion=0.1.0-dev
AppPublisher=Command HQ Development
DefaultDirName={localappdata}\Programs\Command HQ Développement
DefaultGroupName=Command HQ Development
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AllowRootDirectory=no
AllowUNCPath=no
DirExistsWarning=no
UninstallDisplayName=Command HQ Development (non-production)
UninstallDisplayIcon={app}\CommandHQ-Development.exe
CloseApplications=no
RestartApplications=no
OutputDir=..\..\dist-installer
OutputBaseFilename=CommandHQ-Development-Setup
SetupIconFile=..\packaging\commandhq.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
InfoBeforeFile=DEV-NOTICE.txt

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut / Créer un raccourci Bureau"; Flags: unchecked

[Files]
Source: "..\..\dist\CommandHQ-Development\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\dist\build-manifest.json"; DestDir: "{app}\distribution-provenance"; Flags: ignoreversion
Source: "..\..\dist\build-sbom.cdx.json"; DestDir: "{app}\distribution-provenance"; Flags: ignoreversion
Source: "program-marker.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Command HQ Development"; Filename: "{app}\CommandHQ-Development.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\Command HQ Development"; Filename: "{app}\CommandHQ-Development.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Code]
function GetFileAttributesW(Path: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';
function ExpectedDir(): String;
begin
  Result := ExpandConstant('{localappdata}\Programs\Command HQ Développement');
end;
function PathWithoutReparse(Path: String): Boolean;
var
  Attr: Cardinal;
  Parent: String;
begin
  Result := False;
  while Path <> '' do
  begin
    Attr := GetFileAttributesW(Path);
    if (Attr <> $FFFFFFFF) and ((Attr and $400) <> 0) then Exit;
    Parent := ExtractFileDir(Path);
    if Parent = Path then Break;
    Path := Parent;
  end;
  Result := True;
end;
function ProgramMarkerValid(Path: String): Boolean;
var
  Marker: String;
  Content: AnsiString;
begin
  Result := False;
  Marker := AddBackslash(Path) + 'program-marker.txt';
  if not PathWithoutReparse(Marker) then Exit;
  if not LoadStringFromFile(Marker, Content) then Exit;
  Result := Content = 'COMMANDHQ-DEVELOPMENT-PROGRAM-V1';
end;
function ApprovedProgramPath(Path: String): Boolean;
begin
  Result := False;
  if CompareText(ExpandFileName(Path), ExpandFileName(ExpectedDir())) <> 0 then Exit;
  if not PathWithoutReparse(Path) then Exit;
  if FileExists(Path) then Exit;
  if DirExists(Path) and not ProgramMarkerValid(Path) then Exit;
  Result := True;
end;
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not ApprovedProgramPath(ExpandConstant('{app}')) then
  begin
    Log('COMMANDHQ PATH POLICY REFUSED');
    Result := 'Unapproved, linked or unmarked program directory. Existing data retained.';
  end;
end;
function InitializeUninstall(): Boolean;
begin
  Result := ApprovedProgramPath(ExpandConstant('{app}')) and ProgramMarkerValid(ExpandConstant('{app}'));
end;
