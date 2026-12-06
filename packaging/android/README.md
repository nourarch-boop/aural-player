# Aural Player for Android

The ARM64 build reuses the Qt player interface, artwork, playback engine and
24-band equalizer source. The layout adapts to portrait and landscape on the phone.

Build on Linux x86-64 with JDK 17, Android SDK Platform 35, Android build tools,
NDK r28c, the PySide6 6.12.1 Android deploy tool and its dependencies,
Buildozer 1.6, rsvg-convert, Autoconf, Automake, and a native C toolchain. Use Qt's PySide6 and
Shiboken6 6.12.1 android_aarch64 wheels. Supply the arm64 libc++_shared.so
from NDK r30, which matches the C++ runtime expected by these Qt wheels.

    packaging/android/build.sh SDK NDK QT_LIBCXX PYSIDE_WHEEL SHIBOKEN_WHEEL BUILD_DIRECTORY
    adb install -r BUILD_DIRECTORY/apk/auralplayer-1.0.2-arm64-v8a-debug.apk

The build compiles the LGPL FFmpeg 8.0.1 command-line tools from the
[upstream source release](https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz)
for metadata, artwork and video thumbnails on Android.
