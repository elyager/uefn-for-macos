# Shared settings for the launcher build and release scripts.
SPARKLE_VERSION=2.10.1
SPARKLE_SHA256=1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27
SPARKLE_ACCOUNT=com.elyager.uefn-metalsharp
SPARKLE_PUBLIC_KEY=sjCtCY65BSy1Zcc1+HRi9H2krIrWXFGeF96aypxUqBE=
RELEASE_REPO=elyager/uefn-for-macos-releases
RELEASE_URL="https://github.com/$RELEASE_REPO/releases"

prepare_sparkle() {
  local directory="$1" archive="Sparkle-$SPARKLE_VERSION.tar.xz"
  mkdir -p "$directory"
  if [[ -n "${UEFN_SPARKLE_ARCHIVE:-}" ]]; then
    cp "$UEFN_SPARKLE_ARCHIVE" "$directory/$archive"
  else
    /usr/bin/curl --fail --silent --show-error --location --retry 2 \
      --output "$directory/$archive" "https://github.com/sparkle-project/Sparkle/releases/download/$SPARKLE_VERSION/$archive"
  fi
  (
    cd "$directory"
    printf '%s  %s\n' "$SPARKLE_SHA256" "$archive" | /usr/bin/shasum -a 256 -c -
    /usr/bin/tar -xf "$archive" ./Sparkle.framework ./bin ./LICENSE
  )
}
