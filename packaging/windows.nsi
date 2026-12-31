Unicode True
!searchparse /file "..\updates.py" 'VERSION = "' APPVERSION '"'
Name "SpinShow ${APPVERSION} (experimental)"
VIProductVersion "${APPVERSION}.0"
VIAddVersionKey "ProductName" "SpinShow"
VIAddVersionKey "ProductVersion" "${APPVERSION}"
VIAddVersionKey "FileVersion" "${APPVERSION}"
VIAddVersionKey "FileDescription" "SpinShow experimental Windows installer"
VIAddVersionKey "LegalCopyright" "Copyright 2026 Creatorpult Games"
OutFile "..\dist\SpinShow-Windows-x64-experimental.exe"
InstallDir "$LOCALAPPDATA\Programs\SpinShow"
Icon "..\spinshow.ico"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
Page license
LicenseData "..\LICENSE"
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles
Section "SpinShow"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  DetailPrint "Checking 64-bit Python 3.13 with the Windows py launcher..."
  nsExec::ExecToLog "py.exe -3.13 -c $\"import sys,struct; sys.exit(struct.calcsize('P') != 8)$\""
  Pop $0
  StrCmp $0 0 copy
  MessageBox MB_ICONSTOP|MB_OK "Install 64-bit Python 3.13 with the py launcher and pip from python.org, then run Setup again." /SD IDOK
  SetErrorLevel 1
  Abort
  copy:
  File "..\*.py"
  File "..\*.svg"
  File "..\spinshow.ico"
  File "..\spinshow.png"
  File "..\*.qss"
  File "..\*.ttf"
  File "..\emoji.json"
  File "..\requirements.txt"
  File "..\LICENSE"
  File "..\Emoji*LICENSE"
  File "..\*.md"
  SetOutPath "$INSTDIR\examples"
  File "..\examples\Ember.spinclip"
  SetOutPath "$INSTDIR\docs"
  File "..\docs\*.md"
  File "..\docs\*.png"
  File "..\docs\ember.gif"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\SpinShow"
  CreateShortcut "$SMPROGRAMS\SpinShow\Uninstall SpinShow.lnk" "$INSTDIR\Uninstall.exe"
  DetailPrint "Creating an isolated environment, then downloading dependencies..."
  nsExec::ExecToLog 'py.exe -3.13 -m venv "$INSTDIR\venv"'
  Pop $0
  StrCmp $0 0 +2
  Goto failed
  nsExec::ExecToLog '"$INSTDIR\venv\Scripts\python.exe" -m pip install --only-binary=:all: -r "$INSTDIR\requirements.txt"'
  Pop $0
  StrCmp $0 0 +2
  Goto failed
  DetailPrint "Testing editor startup and rendering the sample..."
  nsExec::ExecToLog '"$INSTDIR\venv\Scripts\python.exe" -X utf8 "$INSTDIR\smoke.py"'
  Pop $0
  StrCmp $0 0 +2
  Goto failed
  CreateShortcut "$SMPROGRAMS\SpinShow\SpinShow.lnk" "$INSTDIR\venv\Scripts\pythonw.exe" '-X utf8 "$INSTDIR\studio.py"' "$INSTDIR\spinshow.ico" 0
  CreateShortcut "$SMPROGRAMS\SpinShow\Ember example.lnk" "$INSTDIR\examples"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpinShow" "DisplayName" "SpinShow (experimental)"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpinShow" "DisplayVersion" "${APPVERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpinShow" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  Goto done
  failed:
  MessageBox MB_OK|MB_ICONSTOP "The environment setup or sample test failed. Review the details and retry with an Internet connection." /SD IDOK
  SetErrorLevel 1
  Abort
  done:
SectionEnd
Section "Uninstall"
  SetShellVarContext current
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpinShow"
  RMDir /r "$SMPROGRAMS\SpinShow"
  RMDir /r "$INSTDIR\venv"
  RMDir /r "$INSTDIR\__pycache__"
  Delete "$INSTDIR\examples\Ember.spinclip"
  RMDir "$INSTDIR\examples"
  Delete "$INSTDIR\docs\*.md"
  Delete "$INSTDIR\docs\crop.png"
  Delete "$INSTDIR\docs\fade.png"
  Delete "$INSTDIR\docs\layer-group.png"
  Delete "$INSTDIR\docs\motion-path.png"
  Delete "$INSTDIR\docs\workspace.png"
  Delete "$INSTDIR\docs\zoom.png"
  Delete "$INSTDIR\docs\ember.gif"
  RMDir "$INSTDIR\docs"
  Delete "$INSTDIR\*.py"
  Delete "$INSTDIR\*.svg"
  Delete "$INSTDIR\spinshow.ico"
  Delete "$INSTDIR\spinshow.png"
  Delete "$INSTDIR\*.qss"
  Delete "$INSTDIR\NotoColorEmoji.ttf"
  Delete "$INSTDIR\emoji.json"
  Delete "$INSTDIR\requirements.txt"
  Delete "$INSTDIR\*LICENSE"
  Delete "$INSTDIR\*.md"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
