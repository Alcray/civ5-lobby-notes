; Build using packaging/build.ps1 on Windows x64.
#ifndef Bundle
  #error Pass the PyInstaller onedir directory as /DBundle=<path>
#endif
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{77A91C63-EAC7-4877-9D7B-52CFA0A24DED}
AppName=Civ V Lobby Notes
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
AppPublisher=Civ V Lobby Notes
DefaultDirName={localappdata}\Programs\CivVLobbyNotes
DefaultGroupName=Civ V Lobby Notes
UninstallDisplayIcon={app}\CivVLobbyNotes.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
AllowNoIcons=yes
WizardStyle=modern
SetupIconFile=lobby.ico
OutputBaseFilename=CivVLobbyNotes-Setup
Compression=lzma2
SolidCompression=yes
AppMutex=Local\CivVLobbyNotesApp
CloseApplications=no
RestartApplications=no
UsePreviousTasks=no

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; Flags: unchecked
Name: "modinstaller"; Description: "Сначала открыть мой установщик модов Civilization V"; Flags: unchecked

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Civ V Lobby Notes"; Filename: "{app}\CivVLobbyNotes.exe"
Name: "{userdesktop}\Civ V Lobby Notes"; Filename: "{app}\CivVLobbyNotes.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CivVLobbyNotes.exe"; Description: "Открыть Civ V Lobby Notes"; Flags: postinstall nowait skipifsilent

[Code]
var
  ModPage: TInputFileWizardPage;
  CompletedModInstaller: String;

procedure InitializeWizard;
var
  Candidate: String;
begin
  ModPage := CreateInputFilePage(wpSelectTasks, 'Установщик модов Civilization V',
    'Выберите файл своего установщика модов.',
    'Он откроется в отдельном окне. Настройте нужные моды и закройте его, чтобы продолжить установку оверлея.');
  ModPage.Add('Установщик модов:', 'Программы (*.exe)|*.exe', '.exe');
  Candidate := ExpandConstant('{src}\CivVModInstaller.exe');
  if not FileExists(Candidate) then
    Candidate := ExpandConstant('{%USERPROFILE}\Downloads\CivVModInstaller.exe');
  if FileExists(Candidate) then
    ModPage.Values[0] := Candidate;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = ModPage.ID) and
    (WizardSilent or not WizardIsTaskSelected('modinstaller'));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Selected: String;
begin
  Result := True;
  if (CurPageID = ModPage.ID) and not ShouldSkipPage(CurPageID) then begin
    Selected := Trim(ModPage.Values[0]);
    Result := FileExists(Selected) and (CompareText(ExtractFileExt(Selected), '.exe') = 0) and
      (CompareText(ExpandFileName(Selected), ExpandConstant('{srcexe}')) <> 0);
    if not Result then
      MsgBox('Выберите существующий EXE-файл установщика модов или снимите галочку на предыдущем шаге.', mbError, MB_OK);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Selected: String;
  ExitCode: Integer;
  Locator, Services, Games: Variant;
begin
  Result := '';
  if WizardSilent or not WizardIsTaskSelected('modinstaller') then Exit;
  Selected := Trim(ModPage.Values[0]);
  if CompletedModInstaller = Selected then Exit;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Services := Locator.ConnectServer('.', 'root\CIMV2');
    Games := Services.ExecQuery('SELECT Name FROM Win32_Process WHERE ' +
      'Name = ''CivilizationV.exe'' OR Name = ''CivilizationV_DX11.exe'' OR ' +
      'Name = ''CivilizationV_Tablet.exe'' OR Name = ''CivilizationV_Vulkan.exe''');
    if Games.Count > 0 then begin
      Result := 'Civilization V сейчас запущена. Завершите игру в удобное время или вернитесь назад и снимите галочку запуска установщика модов.';
      Exit;
    end;
  except
    Result := 'Не удалось проверить, открыта ли Civilization V. Вернитесь назад и снимите галочку запуска установщика модов.';
    Exit;
  end;
  if not ShellExec('open', Selected, '', ExtractFileDir(Selected), SW_SHOWNORMAL,
                   ewWaitUntilTerminated, ExitCode) then
    Result := 'Не удалось открыть установщик модов. ' + SysErrorMessage(ExitCode)
  else if ExitCode <> 0 then
    Result := Format('Установщик модов завершился с кодом %d.', [ExitCode])
  else
    CompletedModInstaller := Selected;
  if Result <> '' then
    Result := Result + ' Вернитесь назад, чтобы выбрать другой файл или пропустить этот шаг.';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ExitCode, Answer: Integer;
  AppExe: String;
begin
  if (CurUninstallStep <> usUninstall) or UninstallSilent then Exit;
  AppExe := ExpandConstant('{app}\CivVLobbyNotes.exe');
  if not FileExists(AppExe) then Exit;
  Answer := MsgBox('Отключить интеграцию с Civilization V перед удалением программы?' + #13#10 +
    'Личный журнал игроков сохранится.', mbConfirmation, MB_YESNOCANCEL);
  if Answer = IDCANCEL then Abort;
  if Answer <> IDYES then Exit;
  if not Exec(AppExe, '--remove-bridge', ExtractFileDir(AppExe), SW_SHOWNORMAL,
              ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then begin
    if MsgBox('Оверлей не подтвердил отключение от игры. Всё равно удалить программу?',
       mbError, MB_YESNO or MB_DEFBUTTON2) <> IDYES then Abort;
  end;
end;
