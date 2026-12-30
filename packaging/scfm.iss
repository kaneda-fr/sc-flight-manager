; Inno Setup 6 script: one-file, per-user installer around dist\scfm (built by scfm.spec).
;   iscc /DAppVersion=0.1.0 packaging\scfm.iss        -> dist\SCFM-Setup.exe
; Program: %LOCALAPPDATA%\Programs\SC Flight Manager. User data: %LOCALAPPDATA%\scfm, never touched
; by an update, and deleted on uninstall only when the user says so.
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif
#define AppName "SC Flight Manager"
; the Price reader's model files: the same names, sizes and SHA-256 as scfm/ocr/models.py (a test compares them)
#define OcrUrl "https://github.com/kaneda-fr/sc-flight-manager/releases/download/ocr-models-1/"
#define OcrDet "PP-OCRv6_det_small.onnx"
#define OcrDetSize 9929594
#define OcrDetHash "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f"
#define OcrRec "PP-OCRv6_rec_small.onnx"
#define OcrRecSize 21234383
#define OcrRecHash "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"

[Setup]
; never change AppId: it is how a new version replaces the old one
AppId={{0F6B9C52-6C1E-4B0B-9C3D-6A2E5C1B7D94}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisherURL=https://github.com/kaneda-fr/sc-flight-manager
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; held by the running app (scfm/ui/console.py): asks the user to quit it, so its LEDs go dark first
; when the player pressed Install in the app, it lets go of this one: see PrepareToInstall
AppMutex=SCFlightManager
CloseApplications=no
SourceDir=..
OutputDir=dist
OutputBaseFilename=SCFM-Setup
SetupIconFile=build\scfm.ico
UninstallDisplayIcon={app}\scfm.exe
Compression=lzma2
SolidCompression=yes
; dark like the cockpit: needs Inno Setup 6.6 or later (the build machine has 6.7.1)
WizardStyle=modern dark
DisableWelcomePage=no
; the large picture is on the first and last pages, the small one (made by scfm.spec) on the others
WizardImageFile=packaging\setup-panel-202.png,packaging\setup-panel-336.png,packaging\setup-panel-430.png,packaging\setup-panel-534.png
WizardSmallImageFile=build\setup-small-58.png,build\setup-small-97.png,build\setup-small-124.png,build\setup-small-159.png

[Messages]
WelcomeLabel1=Welcome aboard
WelcomeLabel2=This installs [name/ver]: a cockpit for your second screen and lights for your VKB sticks, driven by Star Citizen's own telemetry.%n%nFor your account only. No administrator rights needed.%n%nUnofficial fan-made app, not affiliated with Cloud Imperium Games or VKB.
FinishedHeadingLabel=Ready for flight
FinishedLabel=[name] is installed. Start it before or after the game: it connects by itself.
FinishedLabelNoIcons=[name] is installed. Start it before or after the game: it connects by itself.

[Tasks]
Name: autostart; Description: "Start with Windows (in the tray)"; Flags: unchecked
; not shown when both files are already there: they are downloaded once
Name: pricereader; Description: "Price reader: download its files (31 MB)"; Flags: unchecked; Check: NeedsPriceReader

[InstallDelete]
; libraries of the previous version, and the shortcut in case the task is now unticked
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{autostartup}\{#AppName}.lnk"

[Files]
Source: "dist\scfm\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\scfm.exe"
Name: "{autostartup}\{#AppName}"; Filename: "{app}\scfm.exe"; Parameters: "--minimized"; Tasks: autostart

[Run]
Filename: "{app}\scfm.exe"; Description: "Start {#AppName}"; Flags: postinstall nowait skipifsilent
; an update started from the app starts it again
Filename: "{app}\scfm.exe"; Flags: nowait; Check: Relaunch

[Code]
const
  // Microsoft's documented detection keys and Evergreen Bootstrapper link:
  // learn.microsoft.com/microsoft-edge/webview2/concepts/distribution
  WebView2Key = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Url = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';

var
  UntickedOnce: Boolean;

function VersionIn(const Root: Integer): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, WebView2Key, 'pv', Version)
    and (Version <> '') and (Version <> '0.0.0.0');
end;

function HasWebView2: Boolean;
begin
  Result := VersionIn(HKLM32) or VersionIn(HKCU);
end;

function Relaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:relaunch|0}') = '1');
end;

// The app started this installer and is closing (scfm/ui/console.py): its LEDs go dark, then its files are free
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Waited: Integer;
begin
  Result := '';
  Waited := 0;
  while CheckForMutexes('SCFlightManagerClosing') and (Waited < 30000) do
  begin
    Sleep(250);
    Waited := Waited + 250;
  end;
  if CheckForMutexes('SCFlightManagerClosing') then
    Result := '{#AppName} is still running. Quit it from its tray icon, then run this installer again.';
end;

// The Price reader's files live in the user data folder, which updates never touch (scfm/ocr/models.py)
function ModelFolder: String;
begin
  Result := ExpandConstant('{localappdata}\scfm\ocr');
end;

function HasModel(const Name: String; const Size: Int64): Boolean;
var
  Found: Int64;
begin
  Result := FileSize64(ModelFolder + '\' + Name, Found) and (Found = Size);
end;

function NeedsPriceReader: Boolean;
begin
  Result := not (HasModel('{#OcrDet}', {#OcrDetSize}) and HasModel('{#OcrRec}', {#OcrRecSize}));
end;

// Inno ticks what was ticked last time: the player ticks this one each time it is offered
procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpSelectTasks) and not UntickedOnce and not WizardSilent then
  begin
    UntickedOnce := True;
    WizardSelectTasks('!pricereader');
  end;
end;

// Only a missing file is fetched; DownloadTemporaryFile checks the SHA-256 and raises otherwise
procedure GetModel(const Name, Hash: String; const Size: Int64);
begin
  if HasModel(Name, Size) then
    exit;
  DownloadTemporaryFile('{#OcrUrl}' + Name, Name, Hash, nil);
  if not ForceDirectories(ModelFolder) then
    RaiseException('Could not create ' + ModelFolder);
  DeleteFile(ModelFolder + '\' + Name);
  if not CopyFile(ExpandConstant('{tmp}\') + Name, ModelFolder + '\' + Name, False) then
    RaiseException('Could not copy ' + Name);
end;

// Never fails the installation: the app has its own Download button
procedure InstallPriceReader;
begin
  // an update started from the app downloads nothing: what was wanted is there, what was removed stays removed
  if Relaunch or not WizardIsTaskSelected('pricereader') then
    exit;
  WizardForm.StatusLabel.Caption := 'Downloading the Price reader''s files (31 MB)...';
  try
    GetModel('{#OcrDet}', '{#OcrDetHash}', {#OcrDetSize});
    GetModel('{#OcrRec}', '{#OcrRecHash}', {#OcrRecSize});
  except
    Log(GetExceptionMessage);
    SuppressibleMsgBox('The Price reader''s files could not be downloaded. {#AppName} is installed: use the '
      + 'Price reader section of its window to download them.', mbInformation, MB_OK, IDOK);
  end;
end;

procedure InstallWebView2;
var
  Code: Integer;
begin
  if HasWebView2 then
    exit;
  Log('WebView2 Runtime missing: installing it');
  try
    DownloadTemporaryFile(WebView2Url, 'MicrosoftEdgeWebview2Setup.exe', '', nil);
    Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_HIDE,
         ewWaitUntilTerminated, Code);
  except
    Log(GetExceptionMessage);
  end;
  if not HasWebView2 then
    SuppressibleMsgBox('The Microsoft WebView2 Runtime could not be installed. {#AppName} needs it to '
      + 'show its windows: install it from Microsoft''s site, then start the app.', mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep <> ssPostInstall then
    exit;
  InstallWebView2;
  InstallPriceReader;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  Data := ExpandConstant('{localappdata}\scfm');
  if (CurUninstallStep = usPostUninstall) and DirExists(Data) and not UninstallSilent then
    if MsgBox('Also delete your settings, trade journal and recordings?' + #13#10 + Data,
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(Data, True, True, True);
end;
