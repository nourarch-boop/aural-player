#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 5 ]]; then
    echo "Usage: $0 SDK NDK PYSIDE_WHEEL SHIBOKEN_WHEEL BUILD_DIRECTORY" >&2
    exit 2
fi
sdk=$(realpath "$1")
ndk=$(realpath "$2")
pyside=$(realpath "$3")
shiboken=$(realpath "$4")
build=$(realpath -m "$5")
repo=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$build/source" "$build/native" "$build/apk"
cp -R "$repo/aural_player" "$build/source/"
cp "$repo/run.py" "$build/source/main.py"
rsvg-convert -w 192 -h 192 "$repo/aural_player/assets/icon.svg" -o "$build/icon.png"

ffmpeg_version=8.0.1
archive="$build/ffmpeg-$ffmpeg_version.tar.xz"
if [[ ! -f "$archive" ]]; then
    curl --fail --location --retry 2 "https://ffmpeg.org/releases/ffmpeg-$ffmpeg_version.tar.xz" -o "$archive.part"
    mv "$archive.part" "$archive"
fi
if [[ ! -x "$build/native/libaural_ffmpeg.so" || ! -x "$build/native/libaural_ffprobe.so" ]]; then
    tar -xJf "$archive" -C "$build"
    (
        cd "$build/ffmpeg-$ffmpeg_version"
        llvm="$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin"
        ./configure --target-os=android --arch=aarch64 --enable-cross-compile \
            --cc="$llvm/aarch64-linux-android28-clang" --ar="$llvm/llvm-ar" \
            --ranlib="$llvm/llvm-ranlib" --strip="$llvm/llvm-strip" \
            --disable-doc --disable-ffplay --disable-network --disable-autodetect \
            --disable-devices --enable-pic --extra-ldflags=-Wl,-z,max-page-size=16384
        make -j"${AURAL_BUILD_JOBS:-8}" ffmpeg ffprobe
        install -m755 ffmpeg "$build/native/libaural_ffmpeg.so"
        install -m755 ffprobe "$build/native/libaural_ffprobe.so"
    )
fi

cd "$build/source"
pyside6-android-deploy --init --name auralplayer --wheel-pyside "$pyside" \
    --wheel-shiboken "$shiboken" --ndk-path "$ndk" --sdk-path "$sdk" \
    --extra-modules Svg --keep-deployment-files -f

python - "$build" <<'PY'
import configparser
from pathlib import Path
import sys

build = Path(sys.argv[1])
path = Path("buildozer.spec")
config = configparser.ConfigParser(interpolation=None)
config.read(path)
config["app"].update({
    "title": "Aural Player",
    "package.domain": "io.github.nourarchboop",
    "version": "1.0.2",
    "requirements": "python3,shiboken6,PySide6,numpy",
    "orientation": "landscape,landscape-reverse",
    "android.manifest.orientation": "sensorLandscape",
    "source.include_exts": "py,png,jpg,svg",
    "source.exclude_dirs": "deployment",
    "icon.filename": str(build / "icon.png"),
    "android.skip_update": "True",
    "android.permissions": "INTERNET,ACCESS_NETWORK_STATE,MODIFY_AUDIO_SETTINGS",
    "android.add_libs_arm64_v8a": str(build / "native" / "*.so"),
})
config["buildozer"]["bin_dir"] = str(build / "apk")
with path.open("w") as stream:
    config.write(stream)
PY
buildozer android debug
