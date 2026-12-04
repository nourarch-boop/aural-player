#!/bin/sh
set -eu

tool=$(realpath "${1:?Pass the path to the appimagetool AppImage}")
output=$(realpath -m "${2:?Pass an output AppImage filename}")
stage=$(realpath -m "${3:?Pass a build directory}")
python_bin=${PYTHON:-python3}
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)

case $(uname -m) in
    x86_64) ;;
    *) echo "This build targets x86-64." >&2; exit 1 ;;
esac

cd "$root"
appdir="$stage/AuralPlayer.AppDir"
mkdir -p "$appdir/usr/lib" "$(dirname "$output")"
"$python_bin" -m PyInstaller --clean --noconfirm --name aural-player \
    --workpath "$stage/build" --specpath "$stage" --distpath "$appdir/usr/lib" \
    --add-data "$root/aural_player/assets:aural_player/assets" "$root/run.py"

install -m 644 packaging/linux/aural-player.desktop "$appdir/aural-player.desktop"
install -m 644 aural_player/assets/icon.svg "$appdir/aural-player.svg"
ln -sfn aural-player.svg "$appdir/.DirIcon"
cat > "$appdir/AppRun" <<'APPRUN'
#!/bin/sh
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$root/usr/lib/aural-player/aural-player" "$@"
APPRUN
chmod +x "$appdir/AppRun"
ARCH=x86_64 "$tool" --appimage-extract-and-run --no-appstream "$appdir" "$output"
