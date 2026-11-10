#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
PYTHON="${UEFN_BUILD_PYTHON:-python3.11}"
SIGNING_IDENTITY="${UEFN_SIGNING_IDENTITY:--}"
BUILD="$ROOT/build"
STAGING="$(mktemp -d "${TMPDIR:-/tmp}/uefn-metalsharp-build.XXXXXX")"
trap 'rm -rf "$STAGING"' EXIT
APP="$STAGING/image/UEFN for Apple Silicon.app"
NAME="UEFN-for-Apple-Silicon"
PYINSTALLER_SIGNING=()
APP_SIGNING=()
if [[ "$SIGNING_IDENTITY" != "-" ]]; then
  NAME="$NAME-Developer-ID"
  PYINSTALLER_SIGNING=(--codesign-identity "$SIGNING_IDENTITY")
  APP_SIGNING=(--timestamp --options runtime)
fi
IMAGE="$STAGING/$NAME.dmg"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$BUILD"

cp "$ROOT/bin/run-mullion-uefn.py" "$STAGING/run_mullion_uefn.py"
PYINSTALLER_CONFIG_DIR="$STAGING/cache" "$PYTHON" -m PyInstaller \
  --noconfirm --onedir --name uefn-tool --target-arch arm64 \
  --paths "$STAGING" --paths "$ROOT" --distpath "$STAGING/dist" \
  --add-data "$ROOT/scripts/runtime/lore-winsock:scripts/runtime/lore-winsock" \
  --workpath "$STAGING/work" --specpath "$STAGING" \
  ${PYINSTALLER_SIGNING[@]+"${PYINSTALLER_SIGNING[@]}"} "$ROOT/bin/uefn-distribution.py"
mv "$STAGING/dist/uefn-tool" "$APP/Contents/Resources/Tool"
cp "$ROOT/app/MetalSharp.icns" "$APP/Contents/Resources/MetalSharp.icns"
"$PYTHON" -c 'import pathlib, shutil, sys, sysconfig
shutil.copyfile(pathlib.Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", sys.argv[1])' \
  "$APP/Contents/Resources/Python License.txt"

/usr/bin/xcrun swiftc -target arm64-apple-macos15.0 -swift-version 5 -O \
  -framework AppKit -module-cache-path "$STAGING/module-cache" \
  "$ROOT/app/distribution.swift" -o "$APP/Contents/MacOS/UEFNMetalSharp"

cat >"$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key><string>UEFNMetalSharp</string>
    <key>CFBundleIdentifier</key><string>com.elyager.uefn-metalsharp</string>
    <key>CFBundleName</key><string>UEFN for Apple Silicon</string>
    <key>CFBundleIconFile</key><string>MetalSharp</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>0.1.1</string>
    <key>CFBundleVersion</key><string>2</string>
    <key>LSMinimumSystemVersion</key><string>15.0</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

/usr/bin/lipo -verify_arch arm64 "$APP/Contents/MacOS/UEFNMetalSharp"
/usr/bin/lipo -verify_arch arm64 "$APP/Contents/Resources/Tool/uefn-tool"
if [[ "$SIGNING_IDENTITY" != "-" ]]; then
  FRAMEWORK="$APP/Contents/Resources/Tool/_internal/Python.framework"
  # PyInstaller signs the binary before assembling the framework's resources.
  /usr/bin/codesign --force --sign "$SIGNING_IDENTITY" "${APP_SIGNING[@]}" "$FRAMEWORK"
  /usr/bin/codesign --verify --strict "$FRAMEWORK"
fi
/usr/bin/codesign --force --sign "$SIGNING_IDENTITY" ${APP_SIGNING[@]+"${APP_SIGNING[@]}"} "$APP"
/usr/bin/codesign --verify --deep --strict "$APP"
cp "$ROOT/docs/METALSHARP-DMG.txt" "$STAGING/image/Start Here.txt"
if [[ "$SIGNING_IDENTITY" == "-" ]]; then
  cat >>"$STAGING/image/Start Here.txt" <<'TEXT'

This test build uses an ad hoc signature. If Gatekeeper blocks it, look for
Open Anyway under System Settings → Privacy & Security after the first
launch attempt.
TEXT
fi
rsvg-convert "$ROOT/app/dmg-background.svg" -o "$STAGING/background.png"
"${UEFN_DMGBUILD_PYTHON:-$PYTHON}" -m dmgbuild -s "$ROOT/bin/metalsharp-dmg-layout.py" \
  -D "app=$APP" -D "guide=$STAGING/image/Start Here.txt" \
  -D "icon=$ROOT/app/MetalSharp.icns" -D "background=$STAGING/background.png" \
  "UEFN for Apple Silicon" "$IMAGE"
if [[ "$SIGNING_IDENTITY" != "-" ]]; then
  /usr/bin/codesign --timestamp --sign "$SIGNING_IDENTITY" "$IMAGE"
  /usr/bin/codesign --verify --strict "$IMAGE"
fi
/usr/bin/hdiutil verify "$IMAGE"
mv -f "$IMAGE" "$BUILD/"
printf 'Built %s/%s\n' "$BUILD" "$(basename "$IMAGE")"
