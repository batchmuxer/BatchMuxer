Unicode true
Name "BatchMuxer WebUI"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\BatchMuxer WebUI"
InstallDirRegKey HKCU "Software\BatchMuxer\WebUI" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
Icon "${INPUT}\BatchMuxer.ico"
UninstallIcon "${INPUT}\BatchMuxer.ico"

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section "BatchMuxer WebUI"
    SetOutPath "$INSTDIR"
    File "${INPUT}\BatchMuxer-Web.exe"
    File "${INPUT}\BatchMuxer.ico"
    SetOutPath "$INSTDIR\batchmuxer-runtime"
    File /r "${INPUT}\batchmuxer-runtime\*"
    SetOutPath "$INSTDIR"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    WriteRegStr HKCU "Software\BatchMuxer\WebUI" "InstallDir" "$INSTDIR"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BatchMuxerWebUI" "DisplayName" "BatchMuxer WebUI"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BatchMuxerWebUI" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BatchMuxerWebUI" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    CreateShortcut "$SMPROGRAMS\BatchMuxer WebUI.lnk" "$INSTDIR\BatchMuxer-Web.exe" "" "$INSTDIR\BatchMuxer.ico"
SectionEnd

Section "Uninstall"
    Delete "$SMPROGRAMS\BatchMuxer WebUI.lnk"
    Delete "$INSTDIR\BatchMuxer-Web.exe"
    Delete "$INSTDIR\BatchMuxer.ico"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir /r "$INSTDIR\batchmuxer-runtime"
    RMDir "$INSTDIR"
    DeleteRegKey HKCU "Software\BatchMuxer\WebUI"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BatchMuxerWebUI"
SectionEnd
