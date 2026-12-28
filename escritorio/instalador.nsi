Unicode true
!include MUI2.nsh
!include LogicLib.nsh
!define N "ULTRON PRIME"
!define V "3.0.0"
!define REG "Software\Microsoft\Windows\CurrentVersion\Uninstall\ULTRON PRIME"
Name "${N}"
OutFile "..\construido\Instalar ULTRON PRIME ${V}.exe"
InstallDir "$LOCALAPPDATA\Programs\ULTRON PRIME"
RequestExecutionLevel user
SetCompressor /SOLID /FINAL lzma
SetCompressorDictSize 64
VIProductVersion "3.0.0.0"
VIAddVersionKey /LANG=0 "ProductName" "${N}"
VIAddVersionKey /LANG=0 "FileDescription" "Instalador de ${N}"
VIAddVersionKey /LANG=0 "FileVersion" "${V}"
VIAddVersionKey /LANG=0 "LegalCopyright" "ULTRON"
!define MUI_ICON "icono.ico"
!define MUI_UNICON "icono.ico"
!define MUI_BGCOLOR "0B0708"
!define MUI_TEXTCOLOR "F6F1F1"
!define MUI_WELCOMEPAGE_TITLE "Instalar ULTRON PRIME ${V}"
!define MUI_WELCOMEPAGE_TEXT "Se instala solo para tu usuario y no necesita permisos de administrador.$\r$\n$\r$\nSi ya tenías una versión, se conservan tus datos y se guarda una copia antes de actualizar.$\r$\n$\r$\nTus carpetas 1Tron, puente-lol y ultron-overlay no se tocan."
!define MUI_FINISHPAGE_RUN "$INSTDIR\ULTRON PRIME.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir ULTRON PRIME"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Section
  ${If} ${FileExists} "$INSTDIR\ULTRON PRIME.exe"
    DetailPrint "Cerrando ULTRON"
    ExecWait '"$INSTDIR\ULTRON PRIME.exe" --apagar'
    Sleep 6000
    ${If} ${FileExists} "$LOCALAPPDATA\ULTRON\datos\memoria.db"
      CreateDirectory "$LOCALAPPDATA\ULTRON\antes_de_${V}"
      CopyFiles /SILENT "$LOCALAPPDATA\ULTRON\datos\*.db" "$LOCALAPPDATA\ULTRON\antes_de_${V}"
      CopyFiles /SILENT "$LOCALAPPDATA\ULTRON\datos\*.json" "$LOCALAPPDATA\ULTRON\antes_de_${V}"
    ${EndIf}
    ClearErrors
    Delete "$INSTDIR\ULTRON PRIME.exe"
    ${If} ${Errors}
      MessageBox MB_OK|MB_ICONEXCLAMATION "ULTRON sigue abierto. Pulsa Apagar ULTRON en la bandeja y vuelve a intentarlo." /SD IDOK
      Abort
    ${EndIf}
    RMDir /r "$INSTDIR\resources"
  ${EndIf}
  SetOutPath "$INSTDIR"
  File /r "..\construido\app\*.*"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  CreateShortcut "$SMPROGRAMS\ULTRON PRIME.lnk" "$INSTDIR\ULTRON PRIME.exe"
  CreateShortcut "$DESKTOP\ULTRON PRIME.lnk" "$INSTDIR\ULTRON PRIME.exe"
  WriteRegStr HKCU "${REG}" "DisplayName" "${N}"
  WriteRegStr HKCU "${REG}" "DisplayVersion" "${V}"
  WriteRegStr HKCU "${REG}" "Publisher" "ULTRON"
  WriteRegStr HKCU "${REG}" "DisplayIcon" "$INSTDIR\ULTRON PRIME.exe"
  WriteRegStr HKCU "${REG}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegDWORD HKCU "${REG}" "NoModify" 1
  WriteRegDWORD HKCU "${REG}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  ExecWait '"$INSTDIR\ULTRON PRIME.exe" --apagar'
  Sleep 6000
  Delete "$SMPROGRAMS\ULTRON PRIME.lnk"
  Delete "$DESKTOP\ULTRON PRIME.lnk"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "local.ultron.prime"
  DeleteRegKey HKCU "${REG}"
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  Delete "$INSTDIR\*.dll"
  Delete "$INSTDIR\*.pak"
  Delete "$INSTDIR\*.bin"
  Delete "$INSTDIR\*.dat"
  Delete "$INSTDIR\*.json"
  Delete "$INSTDIR\LICENSE*"
  Delete "$INSTDIR\LEEME.txt"
  Delete "$INSTDIR\ULTRON PRIME.exe"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "¿Borrar también tu memoria, tus claves y tus ajustes de ULTRON? No se puede deshacer." /SD IDNO IDNO fin
  RMDir /r "$LOCALAPPDATA\ULTRON"
  fin:
SectionEnd
