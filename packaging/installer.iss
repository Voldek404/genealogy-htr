; Inno Setup 6.3+ installer for Genealogy HTR (Windows 11 x64).
;
; Build prerequisites:
;   1. pyinstaller --noconfirm --clean packaging\pyinstaller.spec
;   2. iscc packaging\installer.iss
;
; The installer contains only the application from dist\GenealogyHTR.
; Models are NOT bundled and are downloaded on first launch.
; User projects and settings in %LOCALAPPDATA%\GenealogyHTR are never removed
; by the uninstaller. Downloaded models are offered for deletion separately,
; with "No" selected by default.

#define MyAppName "Genealogy HTR"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Genealogy HTR"
#define MyAppExeName "GenealogyHTR.exe"

[Setup]
AppId={{6B7A4C8E-2E4F-4E4D-9C25-8A0D6B6A5F11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\GenealogyHTR
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=GenealogyHTR-{#MyAppVersion}-windows-x64-setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
AllowNoIcons=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; GroupDescription: "Дополнительные значки:"; Flags: unchecked

[Files]
Source: "..\dist\GenealogyHTR\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
function DefaultModelsDirectory(): String;
begin
  Result := ExpandConstant('{localappdata}\GenealogyHTR\models');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if DirExists(DefaultModelsDirectory()) then
    begin
      if MsgBox(
        'Удалить скачанные модели распознавания из %LOCALAPPDATA%\GenealogyHTR\models?' + #13#10 +
        'Проекты, расшифровки и настройки пользователя не удаляются.' + #13#10 +
        'Если выбран другой каталог моделей, удалите его вручную.',
        mbConfirmation,
        MB_YESNO or MB_DEFBUTTON2
      ) = IDYES then
      begin
        DelTree(DefaultModelsDirectory(), True, True, True);
      end;
    end;
  end;
end;
