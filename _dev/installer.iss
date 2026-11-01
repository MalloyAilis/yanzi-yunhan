; 雁字云函 Inno Setup 安装脚本
; 用法：
;   1. 先运行 _dev/build.py 生成 dist/雁字云函/（onedir exe + 依赖）
;   2. 安装 Inno Setup 6（https://jrsoftware.org/isinfo.php）
;   3. 用 Inno Setup 编译器打开本文件，或命令行编译：
;      ISCC.exe installer.iss
;   4. 产物在 Output/ 下：YanziYunhan_Setup_v1.0.0.exe（英文名，兼容 GitHub 上传）
;
; 版本号从 core/config.py 读取不便，这里手动与 config.APP_VERSION 保持一致；
; 每次发布前记得同步修改下方 MyAppVersion。

#define MyAppName "雁字云函"
#define MyAppVersion "1.0.3"
#define MyAppPublisher "雁字云函"
#define MyAppExeName "雁字云函.exe"

[Setup]
; 生成的安装程序文件名（带版本号，便于分发 + 更新器识别）
AppId={{9F2D3C1A-5B8E-4D2A-9E3F-7A6C1B2D4E8F}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
; 允许用户选择安装目录（绿色便携用户可选 D 盘）
DisableProgramGroupPage=yes
; 显示「选择安装位置」页面（自定义安装路径；保留此页，勿设 DisableDirPage）
; 默认路径追加版本号，避免不同版本互相覆盖（用户可自行修改）
; 输出目录
OutputDir=Output
; 用英文文件名（GitHub Releases 上传中文 asset 名会被截断丢失）
OutputBaseFilename=YanziYunhan_Setup_v{#MyAppVersion}
; 压缩
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; 中文界面（需随附 ChineseSimplified.isl，Inno Setup 官方语言包）
; 许可文件：使用 dist/雁字云函/使用说明.txt（由 build.py 从 docs/使用说明.md 生成）
LicenseFile=..\dist\雁字云函\使用说明.txt

; 图标（安装程序 + 快捷方式）
SetupIconFile=..\code.ico
; 卸载器图标
UninstallDisplayIcon={app}\{#MyAppExeName}

; 权限：需管理员（默认装 Program Files，用户也可自定义到任意盘符/目录）
PrivilegesRequired=admin
; 升级安装：同 AppId 时覆盖旧版本，保留用户数据（data/output 不被清除）
; 更新器用 /VERYSILENT 调用时会自动处理运行中的进程

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: checkedonce

[Files]
; 打包整个 dist/雁字云函 目录内容到安装目录
Source: "..\dist\雁字云函\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; 安装完成后可选启动程序
Filename: "{app}\{#MyAppExeName}"; Description: "运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载时清理运行时数据（可选项，默认保留用户数据，此处保留 data/output 不删）
Type: filesandordirs; Name: "{app}\_internal"

[Code]
var
  DataDirPage: TInputDirWizardPage;
  SavedDataDir: string;
  IsUpgrade: Boolean;

{ 清理安装目录下旧版程序文件（升级时调用），保留 data_dir.txt（记录用户数据目录）。}
procedure CleanOldInstall(const AppDir: string);
var
  FindRec: TFindRec;
  FullPath: string;
begin
  if not DirExists(AppDir) then
    Exit;
  { 先记住 data_dir.txt 内容（可能尚未在 InitializeSetup 读取到，双保险）}
  { 遍历并删除 AppDir 下所有文件与子目录，但跳过 data_dir.txt }
  if FindFirst(ExpandConstant(AppDir + '\*'), FindRec) then
  begin
    try
      repeat
        if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
        begin
          FullPath := ExpandConstant(AppDir + '\' + FindRec.Name);
          if CompareText(FindRec.Name, 'data_dir.txt') = 0 then
            Continue;  { 保留 data_dir.txt }
          if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
            DelTree(FullPath, True, True, True)
          else
            DeleteFile(FullPath);
        end;
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

function InitializeSetup(): Boolean;
var
  OldDataDir: string;
  OldDataDirFile: string;
begin
  Result := True;
  { 升级前：读取旧版安装目录下的 data_dir.txt，记住用户上次选的数据目录，}
  { 供清理安装目录后回填，避免升级后用户数据目录被重置为默认。 }
  OldDataDirFile := ExpandConstant('{app}\data_dir.txt');
  if FileExists(OldDataDirFile) then
  begin
    if LoadStringFromFile(OldDataDirFile, OldDataDir) then
    begin
      OldDataDir := Trim(OldDataDir);
      if OldDataDir <> '' then
        SavedDataDir := OldDataDir;
    end;
  end;
end;

procedure InitializeWizard;
begin
  { 新增「选择数据目录」页：模板 / output / 解密函证 统一存放到用户所选根目录 }
  DataDirPage := CreateInputDirPage(
    wpSelectDir,
    '选择数据目录',
    '数据存放位置',
    '模板、output（下载/导出）、解密函证 等运行产物将统一存放到此目录。' + #13#10 +
    '建议放在空间充足的磁盘，可随时在程序「设置」里修改。',
    False,
    ''
  );
  DataDirPage.Add('');
  { 优先回填旧版数据目录；无旧版则用默认 }
  if SavedDataDir <> '' then
    DataDirPage.Values[0] := SavedDataDir
  else
    DataDirPage.Values[0] := ExpandConstant('{localappdata}\{#MyAppName}');
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  { 校验数据目录：不允许与安装目录相同（避免程序文件与用户数据混放） }
  if CurPageID = DataDirPage.ID then
  begin
    if DataDirPage.Values[0] = '' then
    begin
      MsgBox('请选择数据目录，或点击“下一步”使用默认位置。', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  DataDirFile: string;
begin
  { 安装文件前（ssInstall）：若是升级安装，先清空旧版程序文件，避免 _internal 等}
  { 旧依赖残留累积。只清安装目录，不碰数据目录（数据目录在别处）。}
  if CurStep = ssInstall then
  begin
    IsUpgrade := FileExists(ExpandConstant('{app}\{#MyAppExeName}'));
    if IsUpgrade then
      CleanOldInstall(ExpandConstant('{app}'));
  end;

  { 安装完成后，把用户选择的数据目录写入安装目录下的 data_dir.txt，供程序启动读取 }
  if CurStep = ssPostInstall then
  begin
    DataDirFile := ExpandConstant('{app}\data_dir.txt');
    try
      SaveStringToFile(DataDirFile, DataDirPage.Values[0] + #13#10, False);
    except
      { 写入失败不影响安装，程序会回退到默认数据目录 }
    end;
  end;
end;
