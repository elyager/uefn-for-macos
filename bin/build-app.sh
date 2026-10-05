#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
DESTINATION="$ROOT/build/UEFN Manager.app"
mkdir -p "$ROOT/build"
STAGING="$(mktemp -d "$ROOT/build/.uefn-manager-build.XXXXXX")"
trap 'rm -rf "$STAGING"' EXIT
APP="$STAGING/UEFN Manager.app"
mkdir -p "$APP/Contents/MacOS"
xcrun swiftc -target arm64-apple-macos14.6 -swift-version 5 -O -framework AppKit -module-cache-path "${TMPDIR:-/tmp}/uefn-manager-module-cache" "$ROOT/app/main.swift" -o "$APP/Contents/MacOS/UEFNManager"
/usr/bin/arch -arm64 python3 - "$APP/Contents/Info.plist" "$ROOT" <<'PY'
import plistlib
import sys
with open(sys.argv[1], 'wb') as stream:
    plistlib.dump({
        'CFBundleExecutable': 'UEFNManager',
        'CFBundleIdentifier': 'com.elyager.uefn-manager',
        'CFBundleName': 'UEFN Manager',
        'CFBundlePackageType': 'APPL',
        'CFBundleShortVersionString': '1.0',
        'CFBundleVersion': '1',
        'LSMinimumSystemVersion': '14.6',
        'NSHighResolutionCapable': True,
        'UEFNWorkspace': sys.argv[2],
    }, stream)
PY
/usr/bin/lipo "$APP/Contents/MacOS/UEFNManager" -verify_arch arm64
codesign --force --sign - "$APP"
if [[ -e "$DESTINATION" ]]; then
  mv "$DESTINATION" "$STAGING/previous.app"
fi
if ! mv "$APP" "$DESTINATION"; then
  if [[ -e "$STAGING/previous.app" ]]; then
    mv "$STAGING/previous.app" "$DESTINATION"
  fi
  exit 1
fi
printf 'Built: %s\n' "$DESTINATION"
