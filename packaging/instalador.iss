; Instalador de Windows del Asistente de Impresión — Monografías en línea
; Se compila con Inno Setup 6 (https://jrsoftware.org/isdl.php):
;   ISCC.exe instalador.iss
; Antes de compilar, genera el ejecutable con build-windows.bat
; (debe existir dist\AsistenteImpresion.exe).

#define MyAppName "Asistente de Impresión"
#define MyAppVersion "1.0"
#define MyAppPublisher "Monografías en línea"
#define MyAppExeName "AsistenteImpresion.exe"

[Setup]
AppId={{8F3A2B10-4C5D-4E6F-9A1B-2C3D4E5F6A7B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\AsistenteImpresion
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=salida
OutputBaseFilename=AsistenteImpresion-Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
UninstallDisplayName={#MyAppName}

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "iniciarconwindows"; Description: "Iniciar el asistente automáticamente al encender la computadora"; GroupDescription: "Opciones adicionales:"
Name: "accesodesktop"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Opciones adicionales:"; Flags: unchecked

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: accesodesktop
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: iniciarconwindows

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir el Asistente de Impresión ahora"; Flags: nowait postinstall skipifsilent
