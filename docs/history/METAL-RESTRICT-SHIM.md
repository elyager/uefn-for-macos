> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# D3D12 reserved-buffer, shader, and swapchain candidate

Build the ARM64 shader shim:

```sh
bash build-metal-restrict-shim.sh
bash build-uefn-dxgi.sh
```

Launch the preserved committed-buffer/KMT candidate with the rebuilt DXVK
swapchain bridge, installed MoltenVK, and shader shim in a cloned prefix:

```sh
VKMT_VKD3D_CONFIG=nodxr VKMT_MVK_LOG_LEVEL=3 \
./bin/run-native-uefn.sh --macos 26 \
  --cpu-provider-dir .runtime/build-inputs/vkmt-reconstruction/candidate/providers-dispatcher \
  --rhi-provider-dir .runtime/build-inputs/uefn-dxgi/provider \
  --vkd3d-feature-level 12_2 --vkd3d-shader-model 6_6 \
  --metal-shader-shim .runtime/build-inputs/metal-restrict-shim/libUEFNMetalRestrict.dylib
```

`--metal-shader-shim` forces prefix isolation and rejects D3D11 retries. The
launch record includes the shim and MoltenVK hashes. Removing the option
disables the shim. No installed runtime library is replaced.

The shim intercepts the synchronous and asynchronous Metal source-library
compilation methods. It adds `__restrict` to a SPIRV-Cross buffer-array alias
cast only when the corresponding descriptor structure declares that source
member as a restricted device-pointer array of the same size. Already
qualified casts, ordinary pointer casts, and unqualified arrays are unchanged.
Each correction is recorded in `launcher.log`.

On a Metal bracket-nesting compiler error, the shim retries with copied compile
options and `-fbracket-depth 2048`. Both synchronous and asynchronous calls are
covered. This uses the private `additionalCompilerArguments` property, checked
at runtime; if unavailable, the original error is preserved. The caller's
options and unrelated compilation errors are unchanged. The equals-sign form
of the compiler argument does not work with this runtime compiler.

`build-uefn-dxgi.sh` builds DXVK commit
`1a5919b7edd111887648d1e8bf0c32733e2e00d3` with the existing VKMT MoltenVK
compatibility changes and D3D8–11 disabled. Its provider directory pairs the
new `dxgi.dll` with the preserved KMT-guard `d3d12.dll` and `d3d12core.dll`.
The x64 PE DLLs execute through FEX on the ARM64 Wine host, without Rosetta.
The installed baseline DXGI rejected the editor swapchain adapter as
`Not a DXMT adapter`; the unpatched x64 DXVK provider instead rejected the
Apple M3's lack of geometry shaders. The patched provider passed a focused
test with UEFN's R10G10B10A2 format, three buffers, and `0x842` swapchain flags,
including buffer access and presentation. This alone does not verify editor UI.

This preserves the existing MoltenVK implementation and its capabilities. It
does not implement sparse residency or add any Vulkan capability. The preserved
VKD3D candidate allocates committed storage for reserved buffers, so the 2 GiB
buffer can consume physical backing. This remains a compatibility workaround.

The source-level fix in `spirv-cross-msl-array-restrict.patch` remains the
preferred integration once a capability-equivalent MoltenVK build can be
reconstructed. The currently available local and public VKMT sources lack
the installed binary's image-atomic capability.

## Focused Metal verification

```sh
xcrun clang -arch arm64 -fobjc-arc -Wall -Wextra -Werror \
  -DUEFN_RESTRICT_TEST -framework Foundation -framework Metal \
  native/macos26/shims/metal-array-restrict-shim.m \
  native/macos26/probes/metal-array-restrict-test.m -o /private/tmp/uefn-restrict-test-bin
/private/tmp/uefn-restrict-test-bin \
  logs/msl-full-shaders-20260913/shader-cs-91c27e81d6e3a708.metal \
  logs/msl-full-shaders-20260913/shader-cs-e06400b43ea742d0.metal \
  logs/msl-full-shaders-20260913/shader-cs-f15389901f5db63b.metal
```

The test requires GPU access. It checks idempotence, preservation of
unqualified arrays, and Metal library and compute-pipeline creation for each
of the three captured UEFN shaders. It also checks asynchronous library
compilation. To exercise the actual hooks with the original shader source,
prefix the test invocation with:

```sh
UEFN_TEST_INTERPOSE=1 \
DYLD_INSERT_LIBRARIES="$PWD/.runtime/build-inputs/metal-restrict-shim/libUEFNMetalRestrict.dylib"
```

The test does not dispatch those pipelines.

The depth regression test does dispatch a one-thread kernel and verifies its
output, as well as both compilation hooks, unchanged options, and propagation
of an unrelated syntax error:

```sh
xcrun clang -arch arm64 -fobjc-arc -Wall -Wextra -Werror \
  -framework Foundation -framework Metal \
  native/macos26/probes/metal-bracket-depth-test.m -o /private/tmp/uefn-bracket-test
/private/tmp/uefn-bracket-test
UEFN_TEST_INTERPOSE=1 \
DYLD_INSERT_LIBRARIES="$PWD/.runtime/build-inputs/metal-restrict-shim/libUEFNMetalRestrict.dylib" \
  /private/tmp/uefn-bracket-test
```

## Live result, 2026-09-13

`logs/native-uefn-macos26-20260913-143714-6628/live-fix-result.json` records
the combined run. The committed fallback executed; the shim corrected three
descriptor casts; neither the sparse-address failure nor the qualifier-cast
failure recurred. UEFN advanced render-loop frames, reached Epic account
authorization, and logged successful Epic sign-in at 21:46:10 UTC. It was left
running. A usable editor after authentication has not yet been verified.

A later shader (`c92cfa0c3d384e3`) exceeded Metal's bracket nesting limit of
256. That pipeline failed, but startup continued to authentication. This
separate shader failure remains unresolved. The last sampled process peak
physical footprint was 28.6 GiB, including compressed memory; it is not a
measurement of the reserved buffer alone or GPU allocation alone.

The process was ARM64 and loaded the unchanged baseline MoltenVK hash
`8249d81ebf2d46f82b16ca166c2e5cca5d76d91d0a412cd6d3db1aaa6e8430bf`.
The temporary shim used for that run has hash
`a941b489873fdda63faa4efee7fb3b98a36ce71994934c0917d7b682de9df348`;
the permanent build has hash
`d5ea220d26fd63693a1f4d26c6b898a8564de43048abfcc1916dc7bbca6f0d19`.
Both were built from the same source; their output paths differ. The permanent
build passed all three captured shader tests through both Metal hooks.
The 21 launcher tests passed.

Session learnings:

- Preserving the installed MoltenVK while correcting its MSL input avoids the observed source-rebuild capability regression.
- A shader-library compiler error does not by itself prove UEFN terminated; check subsequent editor frames and startup activity.
- Process RSS substantially understates this run's physical footprint because of compressed memory; retain vmmap measurements.

The original run subsequently exited after engine initialization with
`E_INVALIDARG` at `WindowsD3D12Viewport.cpp:195` while creating its editor
swapchain. The earlier statement that it was left running describes the
observation at that time, not its final outcome.

## Combined depth/DXGI result, 2026-09-13

Evidence is in `logs/native-uefn-macos26-20260913-145946-16786/`.
The combined candidate passed the reserved-buffer boundary, corrected all
three qualifier casts, retried the actual deep shader successfully, signed in,
and finished engine initialization in 660 seconds. The captured deep shader
also passed independent Metal library and compute-pipeline creation.

The editor swapchain was created successfully, including its frame-latency
waitable object. However, the editor window remained white. Startup stopped
advancing at `LogCEFBrowser: CEF GPU acceleration enabled`. The game thread
was present in an earlier sample but absent from a later native sample and
Wine's thread snapshot. Other threads remained alive. This is evidence of
a game-thread exit near browser initialization, not proof of its cause.
Project creation and viewport interaction remain unverified. Peak physical
footprint reached 32.0 GiB.

A separate `LoadLibraryExW(..., LOAD_WITH_ALTERED_SEARCH_PATH)` test loaded
the installed CEF DLL and returned version 147. This rules out basic CEF DLL
loading as the failure; it does not exercise `cef_initialize` or rendering.
The temporary native debugger attempt required macOS authentication and was
canceled; it produced no debugger backtrace.

Additional session learnings:

- Device creation alone did not validate the original DXGI adapter bridge; test swapchain creation and presentation with the editor's exact parameters.
- Metal's private frontend option accepts `-fbracket-depth 2048`, not `-fbracket-depth=2048`; preserve caller options and retry only the matching error.
- Check both process and game-thread liveness: surviving worker threads can leave a white window after the game thread exits.
