; The installer, for Inno Setup 6.7 and 7 (https://jrsoftware.org/isinfo.php).
; tools/make_release.py prepares the files and calls it with:
;   Version   the version of the program
;   Stage     the folder with the finished program
;   Extra     the folder with the file "installed"
;   Out       where the result goes
;
; What it does to a PC: a folder in Program Files, a shortcut in the Start menu (and on the desktop,
; if ticked), and an entry in the list of apps. It installs no driver and no service, and nothing
; starts together with Windows until the person turns it on in the program.

[Setup]
AppId={{7E0C5A34-6B1D-4E57-9C36-5A1B0F6E2D48}
AppName=ThisIsWarm
AppVersion={#Version}
AppVerName=ThisIsWarm {#Version}
AppPublisher=ThisIsWarm contributors
VersionInfoVersion={#Version}
DefaultDirName={autopf}\ThisIsWarm
; The sensor reader runs as administrator, so the program must be where only an administrator can
; change it. That is why the folder is not a choice.
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows 10 from version 1903 has the .NET Framework 4.8
MinVersion=10.0.18362
SourceDir={#Stage}
OutputDir={#Out}
OutputBaseFilename=ThisIsWarm-{#Version}-setup
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\ThisIsWarm.exe
UninstallDisplayName=ThisIsWarm
WizardStyle=modern
WizardImageFile={#AddBackslash(SourcePath)}side.bmp
WizardSmallImageFile={#AddBackslash(SourcePath)}small.bmp
Compression=lzma2/max
SolidCompression=yes
; the dates of the files do not tell the time zone of the PC that made the installer
TimeStampsInUTC=yes
; PrepareToInstall below stops the program in an orderly way
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
en.DesktopIcon=A shortcut on the desktop
en.OpenNow=Open ThisIsWarm
en.StillRuns=ThisIsWarm is still running. Close it from the icon beside the clock, and try again.
en.DeleteData=ThisIsWarm was removed.%n%nShould the history of the readings, the settings, colours and 3D models of the user %1 be deleted too? They are in this folder:%n%n%2%n%nNo keeps them, for another installation.%n%nThe data of other users of this PC stays in the folder AppData\Local\ThisIsWarm of each of them.

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; Flags: unchecked

[InstallDelete]
; the files of an earlier version, so that nothing of it stays behind
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\thisiswarm"
Type: filesandordirs; Name: "{app}\sensors"
Type: filesandordirs; Name: "{app}\web"
Type: filesandordirs; Name: "{app}\lang"
Type: filesandordirs; Name: "{app}\themes"
Type: filesandordirs; Name: "{app}\boards"
Type: filesandordirs; Name: "{app}\licences"

[Files]
Source: "*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "{#Extra}\installed"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
; the log of the sensor reader: only an administrator can write here, and everybody can read
Name: "{app}\logs"

[Icons]
Name: "{autoprograms}\ThisIsWarm"; Filename: "{app}\ThisIsWarm.exe"
Name: "{autodesktop}\ThisIsWarm"; Filename: "{app}\ThisIsWarm.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ThisIsWarm.exe"; Description: "{cm:OpenNow}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallRun]
Filename: "{app}\ThisIsWarm.exe"; Parameters: "--stop-all"; Flags: runhidden waituntilterminated; RunOnceId: "StopAll"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\logs"

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  ApprovedKey = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run';

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Exe: String;
  Code: Integer;
begin
  Result := '';
  Exe := ExpandConstant('{app}\ThisIsWarm.exe');
  if FileExists(Exe) then
    if not Exec(Exe, '--stop-all', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      Result := CustomMessage('StillRuns');
end;

{ Takes back what the switch "Start together with Windows" of the program wrote. The administrator
  who approved the uninstaller may be another user than the one who turned the switch on, so this
  looks at everybody who is signed in. }
procedure ForgetStart;
var
  Users: TArrayOfString;
  Command: String;
  I: Integer;
begin
  if not RegGetSubkeyNames(HKEY_USERS, '', Users) then
    exit;
  for I := 0 to GetArrayLength(Users) - 1 do
    if RegQueryStringValue(HKEY_USERS, Users[I] + '\' + RunKey, 'ThisIsWarm', Command) then
      if CompareText(RemoveQuotes(Command), ExpandConstant('{app}\ThisIsWarm.exe')) = 0 then
      begin
        RegDeleteValue(HKEY_USERS, Users[I] + '\' + RunKey, 'ThisIsWarm');
        RegDeleteValue(HKEY_USERS, Users[I] + '\' + ApprovedKey, 'ThisIsWarm');
      end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data, Question: String;
begin
  if Step <> usPostUninstall then
    exit;
  ForgetStart;
  { This is the folder of whoever approved the uninstaller, and that may be an administrator who is
    not the person at the PC. So the question names the user. }
  Data := ExpandConstant('{localappdata}\ThisIsWarm');
  if DirExists(Data) and not UninstallSilent then
  begin
    Question := FmtMessage(CustomMessage('DeleteData'), [GetUserNameString, Data]);
    if MsgBox(Question, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(Data, True, True, True);
  end;
end;
