; Inno Setup 6 script: one-file, per-user installer around dist\scfm (built by scfm.spec).
;   iscc /DAppVersion=0.1.0 packaging\scfm.iss        -> dist\SCFM-Setup.exe
; Program: %LOCALAPPDATA%\Programs\SC Flight Manager. User data: %LOCALAPPDATA%\scfm, never touched
; by an update, and deleted on uninstall only when the user says so.
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif
#define AppName "SC Flight Manager"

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
AppMutex=SCFlightManager
CloseApplications=no
SourceDir=..
OutputDir=dist
OutputBaseFilename=SCFM-Setup
SetupIconFile=build\scfm.ico
UninstallDisplayIcon={app}\scfm.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: autostart; Description: "Start with Windows (in the tray)"; Flags: unchecked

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

[Code]
const
  // Microsoft's documented detection keys and Evergreen Bootstrapper link:
  // learn.microsoft.com/microsoft-edge/webview2/concepts/distribution
  WebView2Key = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Url = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';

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

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep <> ssPostInstall) or HasWebView2 then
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
