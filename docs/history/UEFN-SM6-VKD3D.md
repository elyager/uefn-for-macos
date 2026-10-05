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
./scripts/candidates/rebuild-uefn-sm6-vkd3d.sh --verify
```

Re-run the pinned Meson/Ninja build without overwriting the preserved DLL
snapshot:

```sh
./scripts/candidates/rebuild-uefn-sm6-vkd3d.sh --build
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
of byte identity.

## Controlled live result (2026-09-13)

The preserved replacement has controlled live-startup evidence. Candidate-only
runs selected the Apple M3 D3D12 adapter, feature level `12_2`, shader model
`6.6`, and the `PCD3D_SM6` shader libraries. They completed the Verse VNI JIT
phase and reached engine initialization. The sampled Wine process reported
`Code Type: ARM64`.

No run produced a usable editor. The baseline, CEF-GPU-disabled, and capped
FIFO variants all stopped logging at:

```text
LogValkyrieAccount: Verbose: Valkyrie Login EditorSubsystem Initializing
```

After that line, the process held approximately one CPU core. Bounded samples
showed `RenderThread 0` continuously executing inside Wine's native ARM64EC
exception-unwind path. Disabling CEF GPU acceleration and forcing
`VKD3D_SWAPCHAIN_PRESENT_MODE=FIFO` with `VKD3D_FRAME_RATE=30` did not change
the terminal line or hot-thread signature. Those paths are ruled out as
startup fixes.

Evidence:

- Baseline candidate: `logs/native-uefn-macos26-20260913-111728-3232/`
- CEF GPU disabled: `logs/native-uefn-macos26-20260913-112717-5943/`
- FIFO presentation plus a 30 FPS cap:
  `logs/native-uefn-macos26-20260913-113534-8077/`

The first attempted run exposed a launcher-isolation defect before it was used
as evidence: candidate launches still derived shader-cache paths from the
installed prefix. `base_environment()` now receives the effective runtime
prefix, and a regression test verifies that Wine, DXVK, VKD3D, XDG, and Metal
cache paths remain inside the candidate clone. The installed prefix was not
modified during that attempt.

### FEX boundary diagnosis

`FEX_GDBSYMBOLS=1` was the wrong diagnostic control for this provider. A second
run with `FEX_BLOCKJITNAMING=1` produced `/private/tmp/perf-32.map`. Combining
that map with `vmmap`, a bounded process sample, and the Wine ARM64EC DWARF
symbols resolved the stable render-thread frames to `ntdll.dll`:

- `RtlLookupFunctionEntry_arm64`
- `RtlVirtualUnwind2` and `RtlVirtualUnwind2_arm64`
- `LdrFindEntryForAddress`
- `RtlIsEcCode`
- `arm64ec_get_module_metadata`

The original provider's SEH trace then captured the handoff failure. FEX
dispatcher `Dispatch_36` faulted at `0x3043605a0` while Wine was servicing
`NtQueryPerformanceCounter` / `RtlQueryPerformanceCounter`. Runtime dispatcher
disassembly later identified `Dispatch_36 + 0x59c` as `mov w1, #0x0` and
`Dispatch_36 + 0x5a0` as `ldr x1, [x1]`. Those instructions map exactly to
FEX's intentional `GuestSignal_SIGSEGV` trampoline in
`FEXCore/Source/Interface/Core/Dispatcher/Dispatcher.cpp`, not an accidental
branch through a null dispatcher target. The local FEX native-stack workaround
recognized dispatcher addresses in its first ownership check, but only rethrew
exceptions originating in a JIT code buffer. The trampoline fault therefore
fell back into Wine's native ARM64EC unwind path and looped there instead of
being delivered as the guest exception which selected it.

Evidence:

- Correct symbol-map run:
  `logs/native-uefn-macos26-20260913-115111-12176/`
- Original-provider SEH trace:
  `logs/native-uefn-macos26-20260913-120349-15651/`
- Runtime dispatcher disassembly:
  `logs/arm64ec-unwind-repro-20260913-124036-32770/runtime.log`

The diagnostic patch in
`native/macos26/patches/fex-arm64ec-dispatcher-exception.patch` makes dispatcher faults
follow the same `RethrowGuestException` path as JIT-buffer faults. This matches
the current upstream FEX control flow and is safe to exercise in a candidate
clone. Its candidate `xtajit64.dll` SHA-256 is
`861ba7a22713ae68b8e253a67c1e3dc36b75f79eefb261918b00cb4e70d84eb2`.
The unchanged `xtajit.dll` SHA-256 is
`15960dd6443fe6b47e9d09d45d7a8502ff063a542b6b300201fdbc9e58c3d153`.

The focused ARM64EC engine-loader reproducer passed CRC32, SHA-1, RSA, engine
load, and process-exit checks with this candidate and observed neither the
known access violation nor a timeout:
`logs/arm64ec-unwind-repro-20260913-121708-23852/repro-result.json`.

The full UEFN result is diagnostic progress, not a fix. The patched provider
reached `LogGameFeatures: Initializing game features subsystem`, then correctly
re-expressed the dispatcher trampoline fault as the underlying guest
execute-at-null access violation (`rip=0`, exception address `0`). UEFN's crash
handling began, and a secondary illegal instruction appeared at an anonymous
translated/JIT address. The installed prefix and installed CPU providers
remained unchanged.

Evidence:

- Patched provider, normal logging:
  `logs/native-uefn-macos26-20260913-121752-24088/`
- Patched provider, SEH trace:
  `logs/native-uefn-macos26-20260913-122557-26056/`
- Patched provider with guest-stack instrumentation:
  `logs/native-uefn-macos26-20260913-124434-34192/`

Guest-stack instrumentation localized the original execute-at-null caller to
`d3d12core.dll + 0x91ee7`. The preserved DLL's symbol table and disassembly map
that return address to `d3d12_resource_open_export_kmt + 0xf7`, immediately
after this indirect call:

```text
180091ee0: callq *0x6b0(%r9)
180091ee7: testl %eax, %eax
```

Source mapping identifies the call as
`VK_CALL(vkGetMemoryWin32HandleKHR(...))` at
`libs/vkd3d/d3dkmt.c:118`. The guest `rip=0` proves the loaded Vulkan device
procedure pointer was null. A prior patched-provider trace also logged
`win32u_vkAllocateMemory Unsupported handle type 0`, which is consistent with
an unsupported Win32 external-memory/KMT path but is not by itself proof of why
the procedure was left null.

The unguarded null `vkGetMemoryWin32HandleKHR` call is therefore a confirmed
VKD3D failure boundary, not a generated-dispatcher target failure. The
candidate-only patch
`native/macos26/patches/vkd3d-proton-null-kmt-export-guard.patch` checks the procedure
before opening the shared KMT resource. It applies cleanly to the preserved
source and was built without modifying the preserved source snapshot.

With the guard build and patched FEX provider, UEFN passed the prior guest-null
crash point, initialized Valkyrie, registered game features, and initialized
the transaction system. It then reached a new failure boundary: three compute
PSOs failed because `vkCreateComputePipelines` returned Vulkan result `-3`
(`VK_ERROR_INITIALIZATION_FAILED`), and UEFN terminated with `Shader
compilation failures are Fatal`.

Evidence:

- Guard candidate and new compute-PSO boundary:
  `logs/native-uefn-macos26-20260913-125959-41193/`
- MoltenVK diagnostic rerun, intentionally stopped before reaching that
  boundary for handoff:
  `logs/native-uefn-macos26-20260913-130914-43774/`

The guard warning did not appear in the completed run. The candidate avoided
the previous null call, but this single run does not prove the guarded branch
executed or that the code change alone caused the different path. The second
run established a controlled `VKMT_MVK_LOG_LEVEL` diagnostic override and
captured early MoltenVK warnings, but it was stopped before the compute-PSO
failure recurred. The next narrow task is to rerun that diagnostic through the
compute-PSO boundary and capture MoltenVK's exact Metal/shader rejection.
That diagnostic is now complete; see the exact rejection below.

To reproduce the baseline, select the replacement with `--rhi-provider-dir`,
use a cloned candidate prefix, and apply the recovered launch profile. Do not
stage this candidate into the installed native prefix.

```sh
VKMT_VKD3D_CONFIG=nodxr \
UEFN_CANDIDATE_PREFIX=/private/tmp/uefn-sm6-diagnosis \
./bin/run-native-uefn.sh \
  --macos 26 \
  --rhi-provider-dir .runtime/build-inputs/uefn-sm6-vkd3d/artifacts/candidate-rhi \
  --vkd3d-feature-level 12_2 \
  --vkd3d-shader-model 6_6
```

To reproduce the diagnostic FEX-provider result, add:

```sh
--cpu-provider-dir .runtime/build-inputs/vkmt-reconstruction/candidate/providers-dispatcher
```

Do not promote that provider to the installed prefix: it exposes the guest
crash correctly but does not make the editor usable. Do not promote the KMT
guard candidate either; its causal effect is not yet established and the live
run still ended in a fatal compute-pipeline failure.

### Exact compute-PSO rejection (2026-09-13)

The completed diagnostic is `logs/native-uefn-macos26-20260913-131632-46534/`.
Its `startup-result.json` confirms MoltenVK log level 3, the guard and
dispatcher-provider hashes, and `/private/tmp/uefn-kmt-guard` isolation.
All three known shaders failed again. `launcher.log:2080-2108` captures
Metal shader library compilation error 3:

```text
reinterpret_cast from 'device SSBO *__restrict const __restrict constant[1000000]'
to 'device SSBO_2 *const constant (&)[1000000]' casts away qualifiers
```

| Shader | MSL location | Rejected alias |
| --- | --- | --- |
| `97dc00b104a7ae1b` | `48:26` | `_26`, `SSBO_2`, `spvDescriptorSet6.m_15` |
| `1c1d54d72c30108b` | `79:26` | `_30`, `SSBO_2`, `spvDescriptorSet6.m_19` |
| `99f6f9ae55f7dc2c` | `116:26` | `_24`, `SSBO_1`, `spvDescriptorSet6.m_19` |

Each compiler rejection immediately precedes its failed compute pipeline and
shader hash. The copied `editor.log` records the same fatal boundary at
`PipelineStateCache.cpp:748`. This establishes the MSL qualifier-cast error
as the cause of these three Vulkan `-3` results.

The matching local source construction is
`CompilerMSL::emit_argument_buffer_aliased_descriptor` in
`.runtime/build-inputs/sm66-derivative-candidate/moltenvk/External/SPIRV-Cross/spirv_msl.cpp:20066`.
That checkout's HEAD is `6c09849fe88c48eaed08413aa022aaa136a3a057`.
This is a source lead, not verified provenance for the running MoltenVK binary.
The next bounded fix investigation is to establish that binary's source
provenance, dump the three generated shaders, and test qualifier-preserving
descriptor alias casts with Metal before rebuilding an isolated candidate.

No runtime fix was made in this pass. The owned launcher was interrupted after
all three failures and the UEFN fatal error were captured. Exit code 130
records that cleanup. The launcher, editor, and Wine server PIDs were verified
absent afterward. No usable editor was verified; KMT guard causality remains
unproven.

Session learnings:

- MoltenVK log level 3 exposes the exact Metal compiler rejection without a rebuild.
- All three known compute failures share the descriptor-array qualifier-cast error.
- The earlier timestamp-query allocation error explicitly falls back to emulation and is separate from the fatal shader evidence.

### Qualifier-preserving translator test (2026-09-13)

The isolated translator patch `native/macos26/patches/spirv-cross-msl-array-restrict.patch`
preserves the base buffer descriptor's `__restrict` qualifier in fixed-size
array reference casts. Scalar and runtime-size array paths are unchanged.
It applies to the locally modified SPIRV-Cross checkout identified above;
it does not establish the installed MoltenVK binary's source provenance.

Evidence: `logs/msl-array-qualifier-20260913/`. The evidence summary pins
both source hashes and the patch hash. Baseline and patched native translator
builds used the same local source apart from this patch.

A reduced GLSL fixture generates an array of 1,000,000 SSBO descriptors with
an overlapping binding and a restricted base pointer. Baseline translation
reproduces the exact Metal `casts away qualifiers` error. Patched translation
emits `device SSBO_2* __restrict constant (&)[1000000]` and passes both Metal
library compilation and compute pipeline creation on Apple M3, using MSL 3.0.
Unrestricted, both-restricted, and read-only alias variants also pass.
A separate four-way cast test confirms that adding `const` alone fails, while
preserving `__restrict`, with or without explicit `const`, passes.

The command-line Metal toolchain is absent. Verification used the installed
Metal runtime compiler through `MTLDevice.makeLibrary`, then
`makeComputePipelineState`. GPU access required execution outside the sandbox.
No GPU dispatch, full UEFN shader compilation, or usable editor was verified.
No installed provider or preserved source was modified.

Next: capture the three complete UEFN shader inputs and translator options,
verify MoltenVK source provenance, then exercise this patch on those inputs
before rebuilding an isolated runtime candidate.

Session learnings:

- The dropped qualifier is `__restrict`; explicit `const` alone does not fix it.
- The native Metal runtime compiler provides a focused verification path when the optional command-line Metal toolchain is missing.

### Complete shader verification (2026-09-13)

The candidate capture `logs/native-uefn-macos26-20260913-133426-52320/`
reproduced all three errors and the fatal shader boundary with
`MVK_CONFIG_SHADER_DUMP_DIR=/private/tmp/uefn-full-shader-capture`.
The preserved dump and offline replay evidence are in
`logs/msl-full-shaders-20260913/`.

| DXIL hash embedded in SPIR-V | MoltenVK dump hash | Baseline error line | Patched library + pipeline |
| --- | --- | --- | --- |
| `97dc00b104a7ae1b` | `91c27e81d6e3a708` | 48 | Pass |
| `1c1d54d72c30108b` | `e06400b43ea742d0` | 79 | Pass |
| `99f6f9ae55f7dc2c` | `f15389901f5db63b` | 116 | Pass |

Each SPIR-V module contains an `OpString` with its original DXIL hash, so the
mapping does not depend on concurrent compiler log ordering. Baseline local
SPIRV-Cross translation reproduces all three dumped MSL files byte for byte.
`translate.cpp` and `translation-settings.json` preserve the reconstructed
settings, including MSL 4.0, tier-2 argument buffers, padding, the 1,000,000
buffer descriptor count, and resource remaps. Raw runtime configuration was
not dumped; options irrelevant to these outputs may differ.

The refined patch preserves the base pointer qualifier only when the alias
does not already carry it. Each final translator output differs from captured
MSL by exactly one added `__restrict`. All three baseline outputs reproduce
the original Metal errors; all three patched outputs pass Metal library
compilation and `main0` compute pipeline creation on Apple M3. Direct edits
of the complete dumped MSL passed the same checks independently. The JSON
results, diffs, hashes, SPIR-V inputs, and Swift compiler runner are preserved.

`vmmap` identifies the loaded ARM64 process and actual MoltenVK image as
`.runtime/vkmt-macos-26/graphics/vkd3d-proton-macos-v1.0/libMoltenVK.dylib`,
SHA-256 `8249d81ebf2d46f82b16ca166c2e5cca5d76d91d0a412cd6d3db1aaa6e8430bf`.
This differs from the copy under Wine's `build-ec/dlls/win32u`. Exact shader
output reproduction establishes the relevant translator behavior, but does
not establish the full installed binary's source provenance.

The launcher was interrupted after fatal capture (exit 130). Owned launcher,
editor, and Wine server PIDs 52320, 52325, and 52327 were verified absent.
No installed runtime component changed. No GPU dispatch or patched UEFN
runtime launch was tested, and no usable editor was verified.

Next: build an isolated MoltenVK candidate from the pinned local source with
the tested patch, then run UEFN against it to test the next runtime boundary.

Session learnings:

- Dumped SPIR-V embeds the original DXIL hash and gives a reliable mapping across concurrent compile failures.
- Reconstructed bindings reproduce all three baseline MSL files exactly, providing a strong check on translator replay.
- Loaded image paths must be verified: the graphics provider and Wine build directories contain different MoltenVK binaries.
