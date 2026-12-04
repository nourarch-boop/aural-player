Aural Player V1.0.2
==================
A Qt desktop player for local audio and video, with Now Playing, Playlists,
Sound, mini audio/video and fullscreen video. Drop media files, folders and
M3U/M3U8 lists onto the window. Drop onto the playlist rows or timeline to
insert at that position. Drag rows to reorder the playlist.

Windows x64
-----------
Download and run the Windows x64 Setup EXE from GitHub Releases. Setup installs
for the current Windows account and adds Aural Player to the Start menu.
Uninstall it from Windows Settings under Installed apps.

For portable use, extract the entire Windows ZIP and open "Aural Player.exe".
Python is bundled in both editions.
Install FFmpeg and add its bin folder to PATH for media tags, cover art and
video thumbnail extraction. Windows uses direct system audio output.
The live equalizer is unavailable in this Windows build. Use Output in the
Playback volume card to select your speakers or headphones.

To build on Windows, install the project and PyInstaller into a Python
environment and run packaging/windows/build.ps1 from PowerShell. With Inno
Setup installed, run packaging/windows/build-setup.ps1 to create Setup.

Running from source
-------------------
Install Python 3.12+, FFmpeg (ffmpeg and ffprobe), and this project's Python
dependencies. From the source directory, run:

    python -m pip install .
    python run.py

The x86-64 AppImage bundles Python, PySide6 and NumPy. Install FFmpeg on the
host for metadata and artwork extraction. On a host where FUSE is unavailable,
launch with the AppImage's --appimage-extract-and-run option.

Keyboard shortcuts
------------------
Space plays or pauses. Ctrl+O adds media. Ctrl+1/2/3 selects a tab.
Left/Right seek by 5 seconds. M toggles mute. Ctrl+M toggles mini mode.
F11 toggles fullscreen video. Escape exits fullscreen or restores mini mode.
Move the pointer in fullscreen to show the playback controls and playlist timeline.

Arabic titles and artists are taken from existing Arabic names, the starter
playlist's bilingual entries and the local transliteration cache. The optional
--online-arabic flag looks up missing names via Google Input Tools. It sends
each missing title or artist as text.

Verification and build
----------------------
    python -m unittest discover -s tests -v
    python run.py --snapshot /path/to/renders
    python tools/compare_renders.py /path/to/boards /path/to/renders /path/to/audit

The comparison tool requires Pillow. It expects the original seven mood-board
PNG filenames. For the AppImage build, use a Python virtual environment with
the project dependencies, NumPy from PyPI, PyInstaller and appimagetool:

    packaging/linux/build_appimage.sh /path/to/appimagetool /path/to/Aural-Player.AppImage /path/to/build-work

The rotary control, LED painter, nine sound-picture renderers and Colour
Studio use the Nour Multimedia source checkout at revision 0a90d88. The
AppImage layout follows the installed Nour Multimedia package. The Aural
mood-board palette and original scenic artwork are included with the player.
The starter playlist has generated demonstration audio.
