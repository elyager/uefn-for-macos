#!/bin/bash
# Rebuild only the DXGI bridge; never replace the installed runtime providers.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUTPUT="$ROOT/.runtime/build-inputs/uefn-dxgi"
SOURCE="$OUTPUT/source"
REVISION=1a5919b7edd111887648d1e8bf0c32733e2e00d3
TOOL="$ROOT/.runtime/build-inputs/vkmt-reconstruction/toolchains/llvm-mingw-20260616-ucrt-macos-universal/bin"
PATCH="$ROOT/native/macos26/patches/dxvk-moltenvk-compat.patch"
VKD3D="$ROOT/.runtime/build-inputs/vkmt-reconstruction/candidate/rhi-kmt-guard"
test -x "$TOOL/x86_64-w64-mingw32-clang++"
test -f "$VKD3D/d3d12.dll"
test -f "$VKD3D/d3d12core.dll"
mkdir -p "$OUTPUT"
if [[ ! -d "$SOURCE" ]]; then
  git clone https://github.com/doitsujin/dxvk.git "$SOURCE"
  git -C "$SOURCE" checkout "$REVISION"
  git -C "$SOURCE" submodule update --init --recursive
fi
test "$(git -C "$SOURCE" rev-parse HEAD)" = "$REVISION"
if git -C "$SOURCE" apply --check "$PATCH"; then
  git -C "$SOURCE" apply "$PATCH"
else
  git -C "$SOURCE" apply --reverse --check "$PATCH"
fi
cat > "$OUTPUT/cross.txt" <<EOF
[binaries]
c = '$TOOL/x86_64-w64-mingw32-clang'
cpp = '$TOOL/x86_64-w64-mingw32-clang++'
ar = '$TOOL/x86_64-w64-mingw32-ar'
strip = '$TOOL/x86_64-w64-mingw32-strip'
windres = '$TOOL/x86_64-w64-mingw32-windres'
[properties]
needs_exe_wrapper = true
[host_machine]
system = 'windows'
cpu_family = 'x86_64'
cpu = 'x86_64'
endian = 'little'
EOF
if [[ ! -f "$OUTPUT/build/build.ninja" ]]; then
  meson setup "$OUTPUT/build" "$SOURCE" --cross-file "$OUTPUT/cross.txt" \
    --buildtype release -Denable_d3d8=false -Denable_d3d9=false \
    -Denable_d3d10=false -Denable_d3d11=false
fi
ninja -C "$OUTPUT/build" -j "${JOBS:-4}"
mkdir -p "$OUTPUT/provider"
cp "$OUTPUT/build/src/dxgi/dxgi.dll" "$OUTPUT/provider/dxgi.dll"
cp "$VKD3D/d3d12.dll" "$VKD3D/d3d12core.dll" "$OUTPUT/provider/"
shasum -a 256 "$OUTPUT/provider/"*.dll
