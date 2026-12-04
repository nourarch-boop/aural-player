$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Push-Location $Root
try {
    $BuildArgs = @('--clean', '--noconfirm', '--windowed', '--name', 'Aural Player',
        '--add-data', 'aural_player/assets:aural_player/assets', 'run.py')
    python -m PyInstaller @BuildArgs
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

    $Bundle = Join-Path $Root 'dist/Aural Player'
    $Executable = Join-Path $Bundle 'Aural Player.exe'
    $RenderDir = Join-Path $Root ('build/windows-smoke-' + [guid]::NewGuid())
    $Launch = Start-Process -FilePath $Executable -ArgumentList ('--snapshot "' + $RenderDir + '"') -Wait -PassThru
    if ($Launch.ExitCode -ne 0) { throw "Packaged snapshot check exited with $($Launch.ExitCode)." }

    $Expected = @(
        'now_playing', 'now_playing_video', 'playlists', 'sound',
        'mini_audio', 'mini_video', 'fullscreen_visible', 'fullscreen_hidden'
    )
    foreach ($View in $Expected) {
        $Image = Join-Path $RenderDir "snapshot_$View.png"
        if (!(Test-Path $Image) -or (Get-Item $Image).Length -lt 1024) {
            throw "Missing or empty rendering: $Image"
        }
    }

    if (!(Get-ChildItem (Join-Path $Bundle '_internal') -Filter qwindows.dll -Recurse)) {
        throw 'The Qt Windows platform plugin is missing.'
    }
    Copy-Item README.txt $Bundle
    $Zip = Join-Path $Root 'dist/Aural-Player-V1.0.1-Windows-x64.zip'
    Compress-Archive -Path $Bundle -DestinationPath $Zip -CompressionLevel Optimal -Force
    $Hash = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLowerInvariant()
    "$Hash  $([IO.Path]::GetFileName($Zip))" | Set-Content -Encoding ascii "$Zip.sha256"
    Write-Host "Built and verified $Zip"
}
finally {
    Pop-Location
}
