#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
APP="$ROOT/build/UEFN Manager.app"
mkdir -p "$APP/Contents/MacOS"
xcrun swiftc -target arm64-apple-macos14.0 -swift-version 5 -O -framework AppKit -module-cache-path "${TMPDIR:-/tmp}/uefn-manager-module-cache" "$ROOT/app/main.swift" -o "$APP/Contents/MacOS/UEFNManager"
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
        'LSMinimumSystemVersion': '14.0',
        'NSHighResolutionCapable': True,
        'UEFNWorkspace': sys.argv[2],
    }, stream)
PY
/usr/bin/lipo "$APP/Contents/MacOS/UEFNManager" -verify_arch arm64
codesign --force --sign - "$APP"
printf 'Built: %s\n' "$APP"
