; Instalador do Windows (Inno Setup 6). Monta a partir de dist\TradutorDeLivros,
; que o PyInstaller gera (ver empacotamento\tradutor.spec):
;
;   iscc /DVersao=0.1.0 empacotamento\windows\tradutor.iss
;
; Instala para a pessoa, sem pedir administrador, em
; %LOCALAPPDATA%\Programs\TradutorDeLivros. Os dados (cache, modelos, livros
; em andamento) ficam em %LOCALAPPDATA%\TradutorDeLivros (ver app/core/config.py),
; e o desinstalador pergunta se apaga também.

#ifndef Versao
  #define Versao "0.0.0"
#endif

[Setup]
; Não mudar o AppId: é por ele que o Windows reconhece uma atualização.
AppId={{90935D96-88F2-41B8-B4C6-41D45FD386D8}
AppName=Tradutor de Livros
AppVersion={#Versao}
AppVerName=Tradutor de Livros {#Versao}
AppPublisher=Tradutor de Livros
AppPublisherURL=https://github.com/LuissFellipe/tradutor-de-livros
DefaultDirName={autopf}\TradutorDeLivros
DefaultGroupName=Tradutor de Livros
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=TradutorDeLivros-Setup-{#Versao}
SetupIconFile=..\..\app\recursos\icone.ico
UninstallDisplayIcon={app}\TradutorDeLivros.exe
UninstallDisplayName=Tradutor de Livros
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
; Fecha o programa aberto antes de atualizar.
CloseApplications=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\TradutorDeLivros\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Uma atualização substitui a pasta inteira: arquivo da versão anterior que
; não existe mais não pode sobrar no meio das bibliotecas novas.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Tradutor de Livros"; Filename: "{app}\TradutorDeLivros.exe"
Name: "{autodesktop}\Tradutor de Livros"; Filename: "{app}\TradutorDeLivros.exe"; Tasks: atalho

[Run]
Filename: "{app}\TradutorDeLivros.exe"; Description: "{cm:LaunchProgram,Tradutor de Livros}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dados: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Dados := ExpandConstant('{localappdata}\TradutorDeLivros');
    if DirExists(Dados) then
      if UninstallSilent or (MsgBox(
          'Apagar também os arquivos do tradutor (cerca de 340 MB), o cache de traduções ' +
          'e os livros que estavam em andamento?' + #13#10#13#10 +
          'Os livros já traduzidos não são apagados: eles ficam na pasta que você escolheu.',
          mbConfirmation, MB_YESNO) = IDYES) then
        DelTree(Dados, True, True, True);
  end;
end;
