#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 6 ]]; then
    echo "Usage: $0 SDK NDK QT_LIBCXX PYSIDE_WHEEL SHIBOKEN_WHEEL BUILD_DIRECTORY" >&2
    exit 2
fi
sdk=$(realpath "$1")
ndk=$(realpath "$2")
qt_libcxx=$(realpath "$3")
pyside=$(realpath "$4")
shiboken=$(realpath "$5")
build=$(realpath -m "$6")
repo=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$build/source" "$build/native" "$build/apk"
cp -R "$repo/aural_player" "$build/source/"
cp "$repo/run.py" "$build/source/main.py"
install -m644 "$qt_libcxx" "$build/native/libc++_shared.so"
rsvg-convert -w 192 -h 192 "$repo/aural_player/assets/icon.svg" -o "$build/icon.png"

ffmpeg_version=8.0.1
archive="$build/ffmpeg-$ffmpeg_version.tar.xz"
if [[ ! -f "$archive" ]]; then
    curl --fail --location --retry 2 "https://ffmpeg.org/releases/ffmpeg-$ffmpeg_version.tar.xz" -o "$archive.part"
    mv "$archive.part" "$archive"
fi
printf '%s  %s\n' 05ee0b03119b45c0bdb4df654b96802e909e0a752f72e4fe3794f487229e5a41 "$archive" | sha256sum --check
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

# The Qt bootstrap's Activity must forward picker results to QtActivity.
p4a="$build/python-for-android"
if [[ ! -d "$p4a/.git" ]]; then
    git init -q "$p4a"
    git -C "$p4a" fetch --depth=1 https://github.com/kivy/python-for-android.git 58d21141f17c889bf8585f5665921d72028f8831
    git -C "$p4a" checkout --detach FETCH_HEAD
fi
python "$repo/packaging/android/fix-picker-bridge.py" "$p4a"

python - "$build" "$pyside" <<'PY'
import configparser
from pathlib import Path
import sys
from zipfile import ZipFile

build = Path(sys.argv[1])
with ZipFile(sys.argv[2]) as wheel:
    (build / "native" / "QtSvg.abi3.so").write_bytes(wheel.read("PySide6/QtSvg.abi3.so"))
    for category, plugin in (("imageformats", "qsvg"), ("iconengines", "qsvgicon")):
        name = f"libplugins_{category}_{plugin}_arm64-v8a.so"
        (build / "native" / name).write_bytes(wheel.read(f"PySide6/Qt/plugins/{category}/{name}"))
path = Path("buildozer.spec")
config = configparser.ConfigParser(interpolation=None)
config.read(path)
config["app"].update({
    "title": "Aural Player",
    "package.domain": "io.github.nourarchboop",
    "version": "1.0.2",
    "requirements": "python3,shiboken6,PySide6,numpy",
    "orientation": "portrait,landscape,landscape-reverse",
    "android.manifest.orientation": "fullSensor",
    "source.include_exts": "py,png,jpg,svg",
    "source.exclude_dirs": "deployment",
    "icon.filename": str(build / "icon.png"),
    "android.skip_update": "True",
    "p4a.source_dir": str(build / "python-for-android"),
    "android.permissions": "INTERNET,ACCESS_NETWORK_STATE,MODIFY_AUDIO_SETTINGS",
    "android.add_libs_arm64_v8a": str(build / "native" / "*.so"),
})
config["buildozer"]["bin_dir"] = str(build / "apk")
# Qt image plugins are used by the existing SVG artwork and launcher marks.
extra = config["app"]["p4a.extra_args"]
prefix = "--load-local-libs="
parts = extra.split()
for index, part in enumerate(parts):
    if part.startswith(prefix):
        plugins = part.removeprefix(prefix).split(",")
        plugins.extend(("plugins_imageformats_qsvg", "plugins_iconengines_qsvgicon"))
        parts[index] = prefix + ",".join(dict.fromkeys(plugins))
config["app"]["p4a.extra_args"] = " ".join(parts)
with path.open("w") as stream:
    config.write(stream)
PY
buildozer android debug
