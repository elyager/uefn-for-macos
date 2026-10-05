> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# UEFN SM6 VKD3D candidate

This package preserves the exact source state of the most advanced native UEFN
candidate recovered from the September 11–12 work session. It stays within the
ARM64 Wine + FEX + MoltenVK path. It contains no CrossOver component and does
not use Rosetta.

The permanent local package is
`.runtime/build-inputs/uefn-sm6-vkd3d/`. Its manifest pins the upstream commit,
recursive submodules, four ordered patches, every patched source file, build
toolchain, build options, saved DLLs, and both sets of artifact hashes.

Verify the preserved package without compiling:

```sh
./rebuild-uefn-sm6-vkd3d.sh --verify
```

Re-run the pinned Meson/Ninja build without overwriting the preserved DLL
snapshot:

```sh
./rebuild-uefn-sm6-vkd3d.sh --build
```

The build uses vkd3d-proton commit
`3dfc6f07d0953b1e8b41705275c2c59cc7374fc5`, Meson `1.12.0`, Ninja
`1.13.2`, and llvm-mingw `20260616` / Clang `22.1.8`. Its effective setup is:

```sh
meson setup BUILD SOURCE \
  --cross-file SOURCE/build-win64.txt \
  --buildtype release \
  --prefix INSTALL \
  -Denable_tests=false \
  -Denable_extras=false \
  -Denable_profiling=false \
  -Denable_renderdoc=false \
  -Denable_descriptor_qa=false \
  -Denable_extended_emulation=false \
  -Denable_trace=false
ninja -C BUILD -j 4
```

The successful temporary candidate DLLs were deleted before this preservation
work. Their hashes remain in the manifest as historical evidence. A rebuild
from the recovered source produces different `d3d12.dll` and `d3d12core.dll`
bytes because the PE files embed their build timestamp and absolute source
path. The preserved replacement is therefore source-equivalent, not a claim
of byte identity or live UEFN verification.

The next live experiment should select the preserved replacement with
`--rhi-provider-dir`, use a cloned candidate prefix, and apply the recovered
launch profile: D3D12, feature level `12_2`, shader model `6_6`,
`VKD3D_CONFIG=nodxr`, and `-r.RayTracing=0`. Do not stage this unverified
rebuild into the installed native prefix.

```sh
VKMT_VKD3D_CONFIG=nodxr \
UEFN_CANDIDATE_PREFIX=/private/tmp/uefn-sm6-diagnosis \
./run-native-uefn.sh \
  --rhi-provider-dir .runtime/build-inputs/uefn-sm6-vkd3d/artifacts/candidate-rhi \
  --vkd3d-feature-level 12_2 \
  --vkd3d-shader-model 6_6
```
