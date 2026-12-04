#!/usr/bin/env bash
# Build dist/arespilot_<version>_<arch>.deb for Ubuntu / Debian.
# Run from the project root, in an environment with requirements.txt and pyinstaller installed.
# The package runs on the Ubuntu release it was built on and newer ones (glibc).
set -euo pipefail
cd "$(dirname "$0")/../.."

PYTHON="${PYTHON:-python3}"
VERSION="$(sed -n 's/^## \([0-9][0-9.]*\).*/\1/p' CHANGELOG.md | head -n 1)"
ARCH="$(dpkg --print-architecture)"
ROOT="build/deb/arespilot_${VERSION}_${ARCH}"

"$PYTHON" -m PyInstaller --noconfirm AresPilot-linux.spec

rm -rf "$ROOT"
mkdir -p "$ROOT/DEBIAN" "$ROOT/opt" "$ROOT/usr/bin" "$ROOT/usr/share/applications" \
         "$ROOT/usr/share/icons/hicolor/512x512/apps" "$ROOT/usr/share/doc/arespilot"
cp -a dist/AresPilot "$ROOT/opt/arespilot"
ln -s /opt/arespilot/AresPilot "$ROOT/usr/bin/arespilot"
cp packaging/linux/arespilot.desktop "$ROOT/usr/share/applications/"
cp assets/arespilot_logo.png "$ROOT/usr/share/icons/hicolor/512x512/apps/arespilot.png"
cp LICENSE "$ROOT/usr/share/doc/arespilot/copyright"
cp app/services/android/vendor/LICENSE.scrcpy "$ROOT/usr/share/doc/arespilot/"

cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: arespilot
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Depends: adb, tesseract-ocr, libegl1, libgl1, libfontconfig1, libdbus-1-3, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-shape0, libxcb-xkb1
Installed-Size: $(du -sk "$ROOT/opt" | cut -f1)
Maintainer: AresPilot contributors <noreply@users.noreply.github.com>
Homepage: https://github.com/AresEmu/AresPilot
Description: Clash of Clans autopilot for an Android device over ADB
 Educational computer-vision project. Drives the game on Waydroid, an Android
 emulator or a phone through adb: screenshots, image recognition and taps only.
CONTROL

dpkg-deb --build --root-owner-group "$ROOT" "dist/arespilot_${VERSION}_${ARCH}.deb"
echo "Built dist/arespilot_${VERSION}_${ARCH}.deb"
