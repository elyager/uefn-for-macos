#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
source "$ROOT/bin/metalsharp-sparkle.sh"

if [[ $# != 2 || ! -f "$1" || ! -f "$2" ]]; then
  echo "Usage: $0 <notarized Developer ID DMG> <release-notes.md>" >&2
  exit 2
fi
DMG="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
NAME="$(basename "$DMG")"
if [[ ! "$NAME" =~ ^UEFN-for-Apple-Silicon-([0-9]+\.[0-9]+\.[0-9]+)-Developer-ID\.dmg$ ]]; then
  echo 'Expected a versioned launcher DMG signed with Developer ID.' >&2
  exit 2
fi
VERSION="${BASH_REMATCH[1]}"
TAG="v$VERSION"
OUT="$ROOT/build/release-$TAG"
if [[ -e "$OUT" ]]; then
  printf 'Release staging folder already exists: %s\n' "$OUT" >&2
  exit 2
fi

STAGING="$(mktemp -d "${TMPDIR:-/tmp}/uefn-metalsharp-release.XXXXXX")"
MOUNT="$STAGING/image"
mounted=false
cleanup() {
  if "$mounted"; then /usr/bin/hdiutil detach "$MOUNT" >/dev/null || return; fi
  rm -rf "$STAGING"
}
trap cleanup EXIT

DEVELOPER_ID='anchor apple generic and certificate leaf[field.1.2.840.113635.100.6.1.13] exists'
/usr/bin/codesign --verify --strict -R="$DEVELOPER_ID" "$DMG"
/usr/bin/xcrun stapler validate "$DMG"
mkdir -p "$MOUNT"
/usr/bin/hdiutil attach -readonly -nobrowse -mountpoint "$MOUNT" "$DMG" >/dev/null
mounted=true
APP="$MOUNT/UEFN for Apple Silicon.app"
INFO="$APP/Contents/Info.plist"
/usr/bin/codesign --verify --deep --strict -R="$DEVELOPER_ID" "$APP"
if [[ "$(/usr/bin/plutil -extract CFBundleShortVersionString raw "$INFO")" != "$VERSION" ||
      "$(/usr/bin/plutil -extract SUFeedURL raw "$INFO")" != "$RELEASE_URL/latest/download/appcast.xml" ||
      "$(/usr/bin/plutil -extract SUPublicEDKey raw "$INFO")" != "$SPARKLE_PUBLIC_KEY" ]]; then
  echo 'The app version, production feed URL, and Sparkle key must match the release.' >&2
  exit 2
fi
BUILD_NUMBER="$(/usr/bin/plutil -extract CFBundleVersion raw "$INFO")"
/usr/bin/hdiutil detach "$MOUNT" >/dev/null
mounted=false

prepare_sparkle "$STAGING/sparkle"
TOOLS="$STAGING/sparkle/bin"
if [[ "$("$TOOLS/generate_keys" --account "$SPARKLE_ACCOUNT" -p)" != "$SPARKLE_PUBLIC_KEY" ]]; then
  echo 'The Sparkle signing key in this Mac’s Keychain does not match the app.' >&2
  exit 2
fi
mkdir "$STAGING/assets"
cp "$DMG" "$STAGING/assets/$NAME"
cp "$2" "$STAGING/assets/${NAME%.dmg}.md"
"$TOOLS/generate_appcast" --account "$SPARKLE_ACCOUNT" --maximum-deltas 0 \
  --download-url-prefix "$RELEASE_URL/download/$TAG/" --link "$RELEASE_URL/tag/$TAG" \
  --embed-release-notes -o "$STAGING/assets/appcast.xml" "$STAGING/assets"
"$TOOLS/sign_update" --account "$SPARKLE_ACCOUNT" --verify "$STAGING/assets/appcast.xml"
mv "$STAGING/assets/${NAME%.dmg}.md" "$STAGING/assets/release-notes.md"
mkdir -p "$(dirname "$OUT")"
mv "$STAGING/assets" "$OUT"
printf '\nPrepared %s (build %s) for %s\n' "$VERSION" "$BUILD_NUMBER" "$RELEASE_REPO"
printf 'gh release create %q --repo %q --draft --title %q --notes-file %q %q %q\n' \
  "$TAG" "$RELEASE_REPO" "UEFN for Apple Silicon $VERSION" "$OUT/release-notes.md" "$OUT/$NAME" "$OUT/appcast.xml"
