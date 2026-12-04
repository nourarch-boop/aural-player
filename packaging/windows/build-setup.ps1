param([switch]$Verify)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$Dist = Join-Path $Root 'dist'
$Compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($Compiler) {
    $Iscc = $Compiler.Source
}
else {
    $Iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6/ISCC.exe'
}
if (!(Test-Path $Iscc)) { throw 'Install Inno Setup 6.3 or later to build Windows Setup.' }
if (!(Test-Path (Join-Path $Dist 'Aural Player/Aural Player.exe'))) {
    throw 'Build the Windows app with packaging/windows/build.ps1 first.'
}

$Version = python -c "import tomllib; print(tomllib.load(open(r'$Root/pyproject.toml', 'rb'))['project']['version'])"
if ($LASTEXITCODE -ne 0) { throw 'Could not read the version from pyproject.toml.' }
& $Iscc "/DAppVersion=$Version" "/O$Dist" (Join-Path $PSScriptRoot 'AuralPlayer.iss')
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed.' }
$Setup = Join-Path $Dist "Aural-Player-V$Version-Windows-x64-Setup.exe"

if ($Verify) {
    $AppDir = Join-Path $env:LOCALAPPDATA 'Programs/Aural Player'
    $Shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Aural Player.lnk'
    if ((Test-Path $AppDir) -or (Test-Path $Shortcut)) {
        throw 'Installer verification expects a clean Windows test account.'
    }
    $Install = Start-Process -FilePath $Setup -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-' -Wait -PassThru
    if ($Install.ExitCode -ne 0 -or !(Test-Path $Shortcut)) {
        throw "Setup failed or did not create the Start menu shortcut. Exit code: $($Install.ExitCode)"
    }

    $Shell = New-Object -ComObject WScript.Shell
    $Link = $Shell.CreateShortcut($Shortcut)
    $Expected = Join-Path $AppDir 'Aural Player.exe'
    if ($Link.TargetPath -ne $Expected -or !(Test-Path $Expected)) {
        throw "The Start menu shortcut has an invalid target: $($Link.TargetPath)"
    }

    $Renders = Join-Path $Root ('build/windows-installed-smoke-' + [guid]::NewGuid())
    $Player = Start-Process -FilePath $Link.TargetPath -WorkingDirectory $Link.WorkingDirectory -ArgumentList ('--snapshot "' + $Renders + '"') -Wait -PassThru
    if ($Player.ExitCode -ne 0 -or @(Get-ChildItem $Renders -Filter 'snapshot_*.png').Count -ne 8) {
        throw 'The installed application did not render all eight views.'
    }
    $AudioReport = Join-Path $Renders 'audio-check.json'
    $AudioCheck = Start-Process -FilePath $Link.TargetPath -WorkingDirectory $Link.WorkingDirectory -ArgumentList ('--audio-check "' + $AudioReport + '"') -Wait -PassThru
    $Report = Get-Content -Raw $AudioReport | ConvertFrom-Json
    Get-Content $AudioReport | Write-Host
    if ($AudioCheck.ExitCode -ne 0 -or !$Report.system_audio_connected) {
        throw 'The installed application did not decode and play the audio fixture with the expected Windows routing.'
    }
    $Uninstaller = Get-ChildItem $AppDir -Filter 'unins*.exe' | Select-Object -First 1
    if (!$Uninstaller) { throw 'The uninstaller is missing.' }
    $Uninstall = Start-Process -FilePath $Uninstaller.FullName -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
    if ($Uninstall.ExitCode -ne 0 -or (Test-Path $Shortcut) -or (Test-Path $Expected)) {
        throw 'Uninstall did not clean up the executable and Start menu shortcut.'
    }
    Write-Host 'Verified Setup, Start menu shortcut, installed playback UI and uninstall.'
}

$Hash = (Get-FileHash $Setup -Algorithm SHA256).Hash.ToLowerInvariant()
"$Hash  $([IO.Path]::GetFileName($Setup))" | Set-Content -Encoding ascii "$Setup.sha256"
