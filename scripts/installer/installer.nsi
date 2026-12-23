; Installer for Foley Sound Studio (NSIS 3, Unicode, per user, no admin rights).
; Compiled by scripts/build_exe.py, which passes these defines:
;   VERSION         package version, e.g. 0.1.1
;   VERSION4        the same with four numbers, e.g. 0.1.1.0
;   STAGE           folder with the complete application
;   OUTFILE         path of the installer to write
;   ICON            icon.ico
;   LICENSE_EN/_DE  texts of the license page
;   ROOT_FILES      generated file with the macro DeleteRootFiles
;   SIZE_KB         installed size in KB
; This file is UTF-8 (makensis is called with /INPUTCHARSET UTF8).

Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel user
ManifestDPIAware true
ManifestSupportedOS all

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "WinVer.nsh"
!include "x64.nsh"
!include "${ROOT_FILES}"

!define APP_NAME "Foley Sound Studio"
!define APP_EXE "Foley Sound Studio.exe"
!define UNINSTALL_EXE "Uninstall Foley Sound Studio.exe"
!define PUBLISHER "Ceegor"
!define APP_URL "https://github.com/Ceegore/foleyCutter"
!define REG_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\FoleySoundStudio"
!define START_LINK "$SMPROGRAMS\${APP_NAME}.lnk"
!define DESKTOP_LINK "$DESKTOP\${APP_NAME}.lnk"

Name "${APP_NAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP_NAME}"
; An update goes to the folder of the existing installation.
InstallDirRegKey HKCU "${REG_KEY}" "InstallLocation"
BrandingText "${APP_NAME} ${VERSION}"
ShowInstDetails nevershow
ShowUninstDetails nevershow

VIProductVersion "${VERSION4}"
VIFileVersion "${VERSION4}"
VIAddVersionKey /LANG=0 "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=0 "FileDescription" "${APP_NAME} Setup"
VIAddVersionKey /LANG=0 "CompanyName" "${PUBLISHER}"
VIAddVersionKey /LANG=0 "LegalCopyright" "Copyright (c) 2026 Ceegor. MIT License."
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "ProductVersion" "${VERSION}"

; ---------------------------------------------------------------- pages

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_COMPONENTSPAGE_SMALLDESC

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "$(LicenseText)"
!insertmacro MUI_PAGE_COMPONENTS
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckTarget
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "$(TextRunNow)"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

; The first language is used when the system language is neither of the two.
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "German"

LicenseLangString LicenseText ${LANG_ENGLISH} "${LICENSE_EN}"
LicenseLangString LicenseText ${LANG_GERMAN} "${LICENSE_DE}"

LangString TextRunNow ${LANG_ENGLISH} "Start ${APP_NAME} now"
LangString TextRunNow ${LANG_GERMAN} "${APP_NAME} jetzt starten"

LangString TextSectionApp ${LANG_ENGLISH} "${APP_NAME} (required)"
LangString TextSectionApp ${LANG_GERMAN} "${APP_NAME} (erforderlich)"
LangString TextSectionDesktop ${LANG_ENGLISH} "Desktop shortcut"
LangString TextSectionDesktop ${LANG_GERMAN} "Desktop-Verknüpfung"
LangString TextAboutApp ${LANG_ENGLISH} "The application and its Start menu entry."
LangString TextAboutApp ${LANG_GERMAN} "Das Programm und sein Eintrag im Startmenü."
LangString TextAboutDesktop ${LANG_ENGLISH} "Also put a shortcut on the desktop."
LangString TextAboutDesktop ${LANG_GERMAN} "Zusätzlich eine Verknüpfung auf dem Desktop anlegen."

LangString TextRunning ${LANG_ENGLISH} "${APP_NAME} is still running, or its files cannot be changed.$\r$\n$\r$\nPlease close the program and try again."
LangString TextRunning ${LANG_GERMAN} "${APP_NAME} läuft noch, oder seine Dateien lassen sich nicht ändern.$\r$\n$\r$\nBitte das Programm schließen und es erneut versuchen."
LangString TextForeign ${LANG_ENGLISH} "This folder already contains other files:$\r$\n$INSTDIR$\r$\n$\r$\nPlease choose an empty or a new folder."
LangString TextForeign ${LANG_GERMAN} "Dieser Ordner enthält bereits andere Dateien:$\r$\n$INSTDIR$\r$\n$\r$\nBitte einen leeren oder einen neuen Ordner wählen."
LangString TextOldFiles ${LANG_ENGLISH} "The files of the previous version could not be removed completely. Please close all programs that use this folder and run the installer again:$\r$\n$INSTDIR"
LangString TextOldFiles ${LANG_GERMAN} "Die Dateien der vorherigen Version ließen sich nicht vollständig entfernen. Bitte alle Programme schließen, die diesen Ordner benutzen, und die Installation erneut starten:$\r$\n$INSTDIR"
LangString TextSystem ${LANG_ENGLISH} "${APP_NAME} needs a 64-bit Windows 10 or later."
LangString TextSystem ${LANG_GERMAN} "${APP_NAME} benötigt ein 64-Bit-Windows ab Version 10."
LangString TextNotOurs ${LANG_ENGLISH} "This folder does not contain a complete installation of ${APP_NAME}. Nothing was removed:$\r$\n$INSTDIR"
LangString TextNotOurs ${LANG_GERMAN} "Dieser Ordner enthält keine vollständige Installation von ${APP_NAME}. Es wurde nichts entfernt:$\r$\n$INSTDIR"

; ---------------------------------------------------------------- helpers

; Sets $R0 to "1" if a program file in $INSTDIR is in use (it exists but cannot
; be opened for writing), otherwise to "0".
!macro DefineIsRunning prefix
Function ${prefix}IsRunning
  StrCpy $R0 "0"
  ${If} ${FileExists} "$INSTDIR\${APP_EXE}"
    ClearErrors
    FileOpen $R1 "$INSTDIR\${APP_EXE}" a
    ${If} ${Errors}
      StrCpy $R0 "1"
    ${Else}
      FileClose $R1
    ${EndIf}
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\resources\python\python.exe"
    ClearErrors
    FileOpen $R1 "$INSTDIR\resources\python\python.exe" a
    ${If} ${Errors}
      StrCpy $R0 "1"
    ${Else}
      FileClose $R1
    ${EndIf}
  ${EndIf}
  ClearErrors
FunctionEnd
!macroend
!insertmacro DefineIsRunning ""
!insertmacro DefineIsRunning "un."

; Leave function of the folder page, called again when the installation starts
; (a silent installation shows no pages). Aborts if $INSTDIR cannot be used.
Function CheckTarget
  ${If} ${FileExists} "$INSTDIR\${APP_EXE}"
    Call IsRunning
    ${If} $R0 == "1"
      MessageBox MB_OK|MB_ICONEXCLAMATION "$(TextRunning)" /SD IDOK
      SetErrorLevel 2
      Abort
    ${EndIf}
    Return
  ${EndIf}
  ; Not an installation of this program: only an empty or a new folder will do,
  ; so that updating and uninstalling can never touch files of somebody else.
  ClearErrors
  FindFirst $R1 $R2 "$INSTDIR\*.*"
  ${DoUntil} ${Errors}
    ${If} $R2 != "."
    ${AndIf} $R2 != ".."
    ${AndIf} $R2 != ""
      FindClose $R1
      MessageBox MB_OK|MB_ICONEXCLAMATION "$(TextForeign)" /SD IDOK
      SetErrorLevel 2
      Abort
    ${EndIf}
    FindNext $R1 $R2
  ${Loop}
  FindClose $R1
  ClearErrors
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "$(TextSystem)" /SD IDOK
    SetErrorLevel 2
    Quit
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------- install

Section "$(TextSectionApp)" SectionApp
  SectionIn RO
  SetShellVarContext current
  Call CheckTarget

  ${If} ${FileExists} "$INSTDIR\${APP_EXE}"
    ; Update: remove everything that belongs to the old version.
    RMDir /r "$INSTDIR\resources"
    RMDir /r "$INSTDIR\locales"
    RMDir /r "$INSTDIR\licenses"
    Delete "$INSTDIR\*.dll"
    Delete "$INSTDIR\*.pak"
    Delete "$INSTDIR\*.bin"
    Delete "$INSTDIR\*.dat"
    ${If} ${FileExists} "$INSTDIR\resources\*.*"
    ${OrIf} ${FileExists} "$INSTDIR\locales\*.*"
    ${OrIf} ${FileExists} "$INSTDIR\licenses\*.*"
      MessageBox MB_OK|MB_ICONSTOP "$(TextOldFiles)" /SD IDOK
      SetErrorLevel 2
      Abort
    ${EndIf}
  ${EndIf}

  SetOutPath "$INSTDIR"
  SetOverwrite on
  ; The program file comes first: it marks the folder as ours, so a cancelled
  ; installation can simply be repeated.
  File "${STAGE}\${APP_EXE}"
  WriteUninstaller "$INSTDIR\${UNINSTALL_EXE}"
  File /r /x "${APP_EXE}" "${STAGE}\*.*"

  SetOutPath "$INSTDIR"
  CreateShortCut "${START_LINK}" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0

  WriteRegStr HKCU "${REG_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${REG_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${REG_KEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${REG_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REG_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE},0"
  WriteRegStr HKCU "${REG_KEY}" "UninstallString" '"$INSTDIR\${UNINSTALL_EXE}"'
  WriteRegStr HKCU "${REG_KEY}" "QuietUninstallString" '"$INSTDIR\${UNINSTALL_EXE}" /S'
  WriteRegStr HKCU "${REG_KEY}" "URLInfoAbout" "${APP_URL}"
  WriteRegDWORD HKCU "${REG_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REG_KEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${REG_KEY}" "EstimatedSize" ${SIZE_KB}
SectionEnd

Section /o "$(TextSectionDesktop)" SectionDesktop
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  CreateShortCut "${DESKTOP_LINK}" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SectionApp} "$(TextAboutApp)"
  !insertmacro MUI_DESCRIPTION_TEXT ${SectionDesktop} "$(TextAboutDesktop)"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ---------------------------------------------------------------- uninstall

; Settings in %APPDATA%\foley-sound-studio and project folders stay untouched.
Section "Uninstall"
  SetShellVarContext current

  ${IfNot} ${FileExists} "$INSTDIR\${APP_EXE}"
  ${OrIfNot} ${FileExists} "$INSTDIR\resources\app\engine\*.*"
    MessageBox MB_OK|MB_ICONSTOP "$(TextNotOurs)" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
  Call un.IsRunning
  ${If} $R0 == "1"
    MessageBox MB_OK|MB_ICONEXCLAMATION "$(TextRunning)" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}

  ; Shortcuts and registry entry belong to the installation registered last.
  ; Leave them alone if that is one in another folder.
  ReadRegStr $R2 HKCU "${REG_KEY}" "InstallLocation"
  GetFullPathName /SHORT $R3 "$INSTDIR"
  ${If} $R2 != ""
    GetFullPathName /SHORT $R4 "$R2"
  ${Else}
    StrCpy $R4 $R3
  ${EndIf}

  ; Only what the installer brought is removed, never the folder as a whole:
  ; should the user have put own files next to the program, they survive.
  SetOutPath "$TEMP"
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  RMDir /r "$INSTDIR\licenses"
  !insertmacro DeleteRootFiles
  Delete "$INSTDIR\debug.log"
  Delete "$INSTDIR\${UNINSTALL_EXE}"
  RMDir "$INSTDIR"

  ${If} $R4 == $R3
    Delete "${START_LINK}"
    Delete "${DESKTOP_LINK}"
    DeleteRegKey HKCU "${REG_KEY}"
  ${EndIf}
SectionEnd
