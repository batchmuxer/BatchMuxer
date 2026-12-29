$ErrorActionPreference = 'Stop'

function Find-ToolDirectory([string[]]$Roots, [string[]]$Names) {
    foreach ($Root in $Roots) {
        if (-not (Test-Path $Root -PathType Container)) { continue }
        foreach ($Name in $Names) {
            $Tool = Get-ChildItem -Path $Root -Recurse -File -Filter $Name | Select-Object -First 1
            if ($Tool) { return $Tool.Directory.FullName }
        }
    }
    throw "Missing tool $($Names -join ' or ') from $($Roots -join ', ')."
}

$ChocoLib = Join-Path $env:ChocolateyInstall 'lib'
$FFmpeg = Find-ToolDirectory @("$ChocoLib/ffmpeg/tools") @('ffmpeg.exe')
$MKVToolNix = Find-ToolDirectory @("$env:ProgramFiles/MKVToolNix", "$ChocoLib/mkvtoolnix/tools") @('mkvmerge.exe')
$Aria2 = Find-ToolDirectory @("$ChocoLib/aria2/tools") @('aria2c.exe')
$SevenZip = Find-ToolDirectory @("$env:ProgramFiles/7-Zip", "$ChocoLib/7zip.install/tools") @('7z.exe', '7za.exe')
uv run --offline --no-sync python deployment/portable/build.py --stage apps/desktop/src-tauri/portable-runtime `
    --ffmpeg-dir $FFmpeg --mkvtoolnix-dir $MKVToolNix --aria2-dir $Aria2 --7zip-dir $SevenZip
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
