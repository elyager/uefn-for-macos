#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
PYTHON="${UEFN_BUILD_PYTHON:-python3.11}"
SIGNING_IDENTITY="${UEFN_SIGNING_IDENTITY:--}"
VERSION="${UEFN_VERSION:-0.1.14}"
BUILD_NUMBER="${UEFN_BUILD_NUMBER:-15}"
BUILD="${UEFN_BUILD_DIR:-$ROOT/build}"
NOTARY_PROFILE="${UEFN_NOTARY_PROFILE:-}"
if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ || ! "$BUILD_NUMBER" =~ ^[1-9][0-9]*$ ]]; then
  echo 'Set UEFN_VERSION to a three-part version and UEFN_BUILD_NUMBER to a positive integer.' >&2
  exit 2
fi
if [[ "$SIGNING_IDENTITY" == "-" && -n "$NOTARY_PROFILE" ]]; then
  echo 'Notarization requires a Developer ID Application signing identity.' >&2
  exit 2
fi
STAGING="$(mktemp -d "${TMPDIR:-/tmp}/uefn-metalsharp-build.XXXXXX")"
trap 'rm -rf "$STAGING"' EXIT
APP="$STAGING/image/UEFN for Apple Silicon.app"
NAME="UEFN-for-Apple-Silicon-$VERSION"
PYINSTALLER_SIGNING=()
APP_SIGNING=()
SWIFT_SPARKLE=()
if [[ "$SIGNING_IDENTITY" != "-" ]]; then
  NAME="$NAME-Developer-ID"
  PYINSTALLER_SIGNING=(--codesign-identity "$SIGNING_IDENTITY")
  APP_SIGNING=(--timestamp --options runtime)
  source "$ROOT/bin/metalsharp-sparkle.sh"
  FEED_URL="${UEFN_SPARKLE_FEED_URL:-$RELEASE_URL/latest/download/appcast.xml}"
  if [[ "$FEED_URL" != https://* && "$FEED_URL" != http://127.0.0.1:* ]]; then
    echo 'The Sparkle feed must use HTTPS (HTTP is allowed on loopback for testing).' >&2
    exit 2
  fi
  prepare_sparkle "$STAGING/sparkle"
  SWIFT_SPARKLE=(-D SPARKLE_UPDATES -F "$STAGING/sparkle" -framework Sparkle
    -Xlinker -rpath -Xlinker '@executable_path/../Frameworks')
fi
IMAGE="$STAGING/$NAME.dmg"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$BUILD"

cp "$ROOT/bin/run-mullion-uefn.py" "$STAGING/run_mullion_uefn.py"
PYINSTALLER_CONFIG_DIR="$STAGING/cache" "$PYTHON" -m PyInstaller \
  --noconfirm --onedir --name uefn-tool --target-arch arm64 \
  --paths "$STAGING" --paths "$ROOT" --distpath "$STAGING/dist" \
  --add-data "$ROOT/scripts/runtime/lore-winsock:scripts/runtime/lore-winsock" \
  --add-data "$ROOT/config/uefn-editor-defaults:config/uefn-editor-defaults" \
  --workpath "$STAGING/work" --specpath "$STAGING" \
  ${PYINSTALLER_SIGNING[@]+"${PYINSTALLER_SIGNING[@]}"} "$ROOT/bin/uefn-distribution.py"
mv "$STAGING/dist/uefn-tool" "$APP/Contents/Resources/Tool"
cp "$ROOT/app/MetalSharp.icns" "$APP/Contents/Resources/MetalSharp.icns"
cp "$ROOT/app/character.png" "$APP/Contents/Resources/character.png"
"$PYTHON" -c 'import pathlib, shutil, sys, sysconfig
shutil.copyfile(pathlib.Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", sys.argv[1])' \
  "$APP/Contents/Resources/Python License.txt"

/usr/bin/xcrun swiftc -target arm64-apple-macos15.0 -swift-version 5 -O \
  -framework AppKit -framework AVFoundation -module-cache-path "$STAGING/module-cache" \
  ${SWIFT_SPARKLE[@]+"${SWIFT_SPARKLE[@]}"} \
  "$ROOT/app/distribution.swift" -o "$APP/Contents/MacOS/UEFNMetalSharp"

cat >"$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key><string>UEFNMetalSharp</string>
    <key>CFBundleIdentifier</key><string>com.elyager.uefn-metalsharp</string>
    <key>CFBundleName</key><string>UEFN for Apple Silicon</string>
    <key>CFBundleIconFile</key><string>MetalSharp</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$VERSION</string>
    <key>CFBundleVersion</key><string>$BUILD_NUMBER</string>
    <key>LSMinimumSystemVersion</key><string>15.0</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

/usr/bin/lipo -verify_arch arm64 "$APP/Contents/MacOS/UEFNMetalSharp"
/usr/bin/lipo -verify_arch arm64 "$APP/Contents/Resources/Tool/uefn-tool"
if [[ "$SIGNING_IDENTITY" != "-" ]]; then
  INFO="$APP/Contents/Info.plist"
  /usr/bin/plutil -insert SUFeedURL -string "$FEED_URL" "$INFO"
  /usr/bin/plutil -insert SUPublicEDKey -string "$SPARKLE_PUBLIC_KEY" "$INFO"
  /usr/bin/plutil -insert SUEnableAutomaticChecks -bool YES "$INFO"
  /usr/bin/plutil -insert SUAllowsAutomaticUpdates -bool NO "$INFO"
  /usr/bin/plutil -insert SUVerifyUpdateBeforeExtraction -bool YES "$INFO"
  /usr/bin/plutil -insert SURequireSignedFeed -bool YES "$INFO"
  if [[ "$FEED_URL" == http://127.0.0.1:* ]]; then
    /usr/bin/plutil -insert NSAppTransportSecurity -json '{"NSAllowsLocalNetworking":true}' "$INFO"
  fi
  SPARKLE="$APP/Contents/Frameworks/Sparkle.framework"
  mkdir -p "$APP/Contents/Frameworks"
  /usr/bin/ditto "$STAGING/sparkle/Sparkle.framework" "$SPARKLE"
  cp "$STAGING/sparkle/LICENSE" "$APP/Contents/Resources/Sparkle License.txt"
  /usr/bin/lipo -verify_arch arm64 "$SPARKLE/Sparkle"
  SPARKLE_VERSION_DIR="$SPARKLE/Versions/Current"
  for component in "$SPARKLE_VERSION_DIR/Autoupdate" "$SPARKLE_VERSION_DIR/Updater.app" "$SPARKLE_VERSION_DIR"/XPCServices/*.xpc; do
    /usr/bin/codesign --force --sign "$SIGNING_IDENTITY" "${APP_SIGNING[@]}" "$component"
  done
  /usr/bin/codesign --force --sign "$SIGNING_IDENTITY" "${APP_SIGNING[@]}" "$SPARKLE_VERSION_DIR"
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
if [[ -n "$NOTARY_PROFILE" ]]; then
  /usr/bin/xcrun notarytool submit "$IMAGE" --keychain-profile "$NOTARY_PROFILE" --wait
  /usr/bin/xcrun stapler staple "$IMAGE"
  /usr/bin/xcrun stapler validate "$IMAGE"
fi
/usr/bin/hdiutil verify "$IMAGE"
mv -f "$IMAGE" "$BUILD/"
printf 'Built %s/%s\n' "$BUILD" "$(basename "$IMAGE")"
