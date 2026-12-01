; Build using packaging/build.ps1 on Windows x64.
#ifndef Bundle
  #error Pass the PyInstaller onedir directory as /DBundle=<path>
#endif
#ifndef AppVersion
  #define AppVersion "1.2.0"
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
DisableWelcomePage=no
DisableDirPage=no
DisableProgramGroupPage=yes
DisableFinishedPage=yes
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

[Messages]
WelcomeLabel1=Установка Civ V Lobby Notes
WelcomeLabel2=Мастер установит компактный оверлей и подключит его к Civilization V. Папки игры и профиля определяются автоматически.

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; Flags: unchecked
Name: "modinstaller"; Description: "Сначала открыть мой установщик модов Civilization V"; Flags: unchecked

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Civ V Lobby Notes"; Filename: "{app}\CivVLobbyNotes.exe"
Name: "{userdesktop}\Civ V Lobby Notes"; Filename: "{app}\CivVLobbyNotes.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Civ V Lobby Notes"; ValueData: """{app}\CivVLobbyWatcher.exe"""; Flags: uninsdeletevalue

[Code]
var
  AdvancedOptions: TNewCheckBox;
  ModPage: TInputFileWizardPage;
  CompletedModInstaller: String;
  SetupResult: Integer;
  StoppedWatcher: String;

procedure UpdateWelcomeButton;
begin
  if AdvancedOptions.Checked then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonNext)
  else
    WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall);
end;

procedure AdvancedChanged(Sender: TObject);
begin
  if not AdvancedOptions.Checked then
    WizardSelectTasks('!desktopicon,!modinstaller');
  UpdateWelcomeButton;
end;

procedure InitializeWizard;
var
  Candidate: String;
begin
  AdvancedOptions := TNewCheckBox.Create(WizardForm.WelcomePage);
  AdvancedOptions.Parent := WizardForm.WelcomePage;
  AdvancedOptions.Caption := 'Дополнительные параметры';
  AdvancedOptions.Left := WizardForm.WelcomeLabel2.Left;
  AdvancedOptions.Width := WizardForm.WelcomeLabel2.Width;
  AdvancedOptions.Height := ScaleY(22);
  WizardForm.WelcomeLabel2.AdjustHeight;
  AdvancedOptions.Top := WizardForm.WelcomeLabel2.Top + WizardForm.WelcomeLabel2.Height + ScaleY(12);
  AdvancedOptions.OnClick := @AdvancedChanged;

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
  if PageID = ModPage.ID then
    Result := WizardSilent or not AdvancedOptions.Checked or not WizardIsTaskSelected('modinstaller')
  else
    Result := not AdvancedOptions.Checked and (PageID in [wpSelectDir, wpSelectTasks, wpReady]);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpWelcome then UpdateWelcomeButton;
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

function RunSelectedModInstaller: String;
var
  Selected: String;
  ExitCode: Integer;
  Locator, Services, Games: Variant;
begin
  Result := '';
  if WizardSilent or not AdvancedOptions.Checked or not WizardIsTaskSelected('modinstaller') then Exit;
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

function CancelPending(const AppExe: String): String;
var
  ExitCode: Integer;
begin
  Result := '';
  if not Exec(AppExe, '--cancel-pending', ExtractFileDir(AppExe), SW_HIDE,
              ewWaitUntilTerminated, ExitCode) then
    Result := SysErrorMessage(ExitCode)
  else if ExitCode <> 0 then
    Result := Format('Код завершения %d.', [ExitCode]);
  if Result <> '' then
    Result := 'Не удалось завершить отложенное подключение оверлея. ' + Result;
end;

function StopWatcher(const Directory: String): String;
var
  Watcher: String;
  Code: Integer;
begin
  Result := '';
  Watcher := AddBackslash(Directory) + 'CivVLobbyWatcher.exe';
  if not FileExists(Watcher) then Exit;
  if not Exec(Watcher, '--stop', Directory, SW_HIDE, ewWaitUntilTerminated, Code) then
    Result := SysErrorMessage(Code)
  else if Code <> 0 then
    Result := Format('Код завершения %d.', [Code]);
  if Result = '' then StoppedWatcher := Watcher
  else Result := 'Не удалось остановить помощник запуска Civ V Lobby Notes. ' + Result;
end;

procedure ResumeOnAbort;
var
  Code: Integer;
begin
  if (StoppedWatcher <> '') and FileExists(StoppedWatcher) then
    Exec(StoppedWatcher, '', ExtractFileDir(StoppedWatcher), SW_HIDE, ewNoWait, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  PreviousAppDir, AppExe: String;
begin
  Result := RunSelectedModInstaller;
  if Result <> '' then Exit;
  { Versions that have a deferred worker register their installation path. }
  PreviousAppDir := GetPreviousData('PendingWorkerAppDir', '');
  if PreviousAppDir = '' then Exit;
  AppExe := AddBackslash(PreviousAppDir) + 'CivVLobbyNotes.exe';
  if FileExists(AppExe) then Result := CancelPending(AppExe);
  if Result = '' then Result := StopWatcher(PreviousAppDir);
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'PendingWorkerAppDir', WizardDirValue);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  AppExe, Watcher: String;
  ExitCode: Integer;
begin
  if (CurStep <> ssPostInstall) and (CurStep <> ssDone) then Exit;
  AppExe := ExpandConstant('{app}\CivVLobbyNotes.exe');
  if CurStep = ssPostInstall then begin
    WizardForm.StatusLabel.Caption := 'Подключение к Civilization V…';
    WizardForm.StatusLabel.Update;
    if Exec(AppExe, '--auto-connect', ExtractFileDir(AppExe), SW_HIDE, ewWaitUntilTerminated, ExitCode) then
      Log(Format('Automatic game connection exited with code %d.', [ExitCode]))
    else begin
      Log('Could not start connection helper: ' + SysErrorMessage(ExitCode));
      SetupResult := 20;
      if not WizardSilent then
        MsgBox('Приложение установлено. Откройте Civ V Lobby Notes из меню «Пуск» и выберите «Подключение игры».', mbError, MB_OK);
    end;
  end else if (CurStep = ssDone) and (SetupResult = 0) then begin
    Watcher := ExpandConstant('{app}\CivVLobbyWatcher.exe');
    if not Exec(Watcher, '', ExtractFileDir(Watcher), SW_HIDE, ewNoWait, ExitCode) then begin
      SetupResult := 21;
      Log('Could not launch game watcher: ' + SysErrorMessage(ExitCode));
    end else
      StoppedWatcher := '';
    if not WizardSilent then
      if not Exec(AppExe, '--start-in-tray', ExtractFileDir(AppExe), SW_HIDE, ewNoWait, ExitCode) then
        Log('Could not launch tray overlay: ' + SysErrorMessage(ExitCode));
  end;
end;

procedure DeinitializeSetup;
begin
  ResumeOnAbort;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := SetupResult;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ExitCode, Answer: Integer;
  AppExe, Error: String;
begin
  if CurUninstallStep = usPostUninstall then StoppedWatcher := '';
  if CurUninstallStep <> usUninstall then Exit;
  AppExe := ExpandConstant('{app}\CivVLobbyNotes.exe');
  Error := StopWatcher(ExtractFileDir(AppExe));
  if Error <> '' then begin
    Log(Error);
    if not UninstallSilent then MsgBox(Error, mbError, MB_OK);
    Abort;
  end;
  if UninstallSilent then begin
    if not Exec(AppExe, '--remove-bridge-quiet', ExtractFileDir(AppExe), SW_HIDE,
                ewWaitUntilTerminated, ExitCode) then begin
      Log('Uninstall stopped before removing files. Could not launch bridge removal: ' + SysErrorMessage(ExitCode));
      Abort;
    end;
    if ExitCode <> 0 then begin
      Log(Format('Uninstall stopped before removing files. Quiet bridge removal exited with code %d.', [ExitCode]));
      Abort;
    end;
    Log('Quiet bridge removal completed.');
    Exit;
  end;
  if not FileExists(AppExe) then Exit;
  Answer := MsgBox('Отключить интеграцию с Civilization V перед удалением программы?' + #13#10 +
    'Личный журнал игроков сохранится.', mbConfirmation, MB_YESNOCANCEL);
  if Answer = IDCANCEL then Abort;
  if Answer <> IDYES then begin
    Error := CancelPending(AppExe);
    if Error <> '' then begin
      MsgBox(Error, mbError, MB_OK);
      Abort;
    end;
    Exit;
  end;
  if not Exec(AppExe, '--remove-bridge', ExtractFileDir(AppExe), SW_SHOWNORMAL,
              ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then begin
    if MsgBox('Оверлей не подтвердил отключение от игры. Всё равно удалить программу?',
       mbError, MB_YESNO or MB_DEFBUTTON2) <> IDYES then Abort;
  end;
end;

procedure DeinitializeUninstall;
begin
  ResumeOnAbort;
end;
