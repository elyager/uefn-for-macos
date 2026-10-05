> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# Translation test suite

Run small Windows x64 workloads through the selected FEX/Wine/D3D12 stack,
without loading the UEFN editor. Tests use an independent Wine prefix with no
editor projects, account state, or game installation copied into it.

## 1. Run

From the repository root:

```sh
./bin/test-translation.sh
```

The first run initializes a small test prefix and compiles the probes. Later
runs reuse both. Tests run sequentially so a failure is easier to attribute.
Each result prints `PASS`, `FAIL`, or `TIMEOUT`, followed by its elapsed time.
The suite prints the absolute path to the JSON report.

```sh
# Inspect selected files, hashes, architecture, settings, and test names.
# This performs no build, prefix creation, or Wine execution.
./bin/test-translation.sh --check
./bin/test-translation.sh --list

# Focus on the changed layer.
./bin/test-translation.sh --test cpu-exceptions
./bin/test-translation.sh --test cpu-suspend --timeout 45
./bin/test-translation.sh --test gpu-clear --test gpu-dxil

# Exercise D3D11 through the selected DXMT/Winemetal provider.
./bin/test-translation.sh --test dxmt-clear

# Repeat a workload to catch intermittent failures.
./bin/test-translation.sh --test cpu-threading --repeat 10

# Prepare the prefix and executables ahead of the next test session.
./bin/test-translation.sh --prepare-only

# Change the per-test time limit. Initialization has a minimum 120-second
# budget and compilation a minimum 60-second budget, reported separately.
./bin/test-translation.sh --timeout 90
```

No browser or editor is launched. The optional `presentation` test opens a
small test window. Wine may show its own error dialog if a runtime fails;
the outer timeout still bounds the process.

Exit codes: `0` means every selected test passed (or preparation/check
completed), `1` means a test failed/timed out, and `2` means an input,
compilation, preparation, interruption, or cleanup error. `--prepare-only`
reports `PREPARED`, never a test pass.

## 2. What runs

| Test | Default | Actual check |
| --- | --- | --- |
| `cpu-instructions` | Yes | x64 CRC32, SIMD, integer division, and floating-point results |
| `cpu-threading` | Yes | Four Windows threads, 40,000 interlocked increments, thread completion, event reset |
| `cpu-exceptions` | Yes | A raised Windows exception runs a nested `__finally` and reaches its SEH handler |
| `cpu-suspend` | No | 1,000 suspend/get-context/set-context/resume cycles; verify guest instruction address, stack and preserved registers, then worker exit |
| `gpu-clear` | Yes | D3D12 offscreen clear, resource transition, copy, fence, readback of all 4,096 RGBA pixels |
| `gpu-compute` | Yes | Compile HLSL to DXBC `cs_5_0`, dispatch through D3D12, compare all 256 output integers |
| `gpu-dxil` | Yes | Compile the same HLSL with UEFN's bundled DXC to DXIL `cs_6_0`, dispatch through D3D12, compare all 256 integers |
| `dxmt-clear` | No | D3D11 device creation through DXMT, 64x64 offscreen texture clear/copy/map, and readback of all 4,096 RGBA pixels |
| `presentation` | No | Existing UEFN R10G10B10A2/three-buffer/`0x842` swapchain regression and `Present` return value |
| `shared-handle` | No | Existing guard returns `DXGI_ERROR_UNSUPPORTED` instead of crashing |
| `engine` | No | Existing version-pinned real engine DLL load and SHA1/RSA correctness checks |

The compute shader is [compute.hlsl](compute.hlsl). GPU tests run as Windows
x64 executables: they exercise FEX and Wine as well as VKD3D, MoltenVK, and
Metal. `gpu-compute` uses D3D12 throughout; its older shader format does not
switch the editor renderer to D3D11.

`dxmt-clear` is a separate D3D11 path. The runner stops its private Wine
server, temporarily stages the selected DXMT `d3d11.dll`, `dxgi.dll`, and
`winemetal.dll`, runs the probe with the selected native `winemetal.so`, then
restores the prefix exactly before another test can run. A persistent recovery
manifest restores the original files after an interrupted prior run. This
probe does not change the UEFN prefix or the editor's D3D12 configuration.

An SM6.0 shader passing is **not** proof of general SM6.6 support. Similarly,
passing a small exception test does not establish all ARM64EC unwind paths.
The suspension probe deliberately runs a pure x64 loop without Windows calls,
then requests suspension from another thread. It checks cooperative suspension
as well as native-to-guest continuation; a timeout before `set-context` means
the continuation part has not yet been exercised. Its source is [suspend.c](suspend.c).
The shared-handle test's success means the unsupported case is handled safely,
not that texture sharing works. Presentation success checks API behavior;
visible frame correctness is not automatically verified.

## 3. Select a candidate

[translation-suite.json](../../config/translation-suite.json) explicitly selects:

- `runtime`: Wine build directory containing `wine`, `server/`, and `dlls/`.
- `cpu_provider_dir`: `xtajit.dll` and `xtajit64.dll`.
- `rhi_provider_dir`: `d3d12.dll`, `d3d12core.dll`, and `dxgi.dll`.
- `dxmt_provider_dir`: Optional provider root containing
  `aarch64-windows/{d3d11.dll,dxgi.dll,winemetal.dll}` and
  `aarch64-unix/{winemetal.so,libunwind.1.dylib}`. Required by `dxmt-clear`.
- `dxmt_config`: DXMT configuration file paired with `dxmt_provider_dir`.
- `moltenvk_dir`: `libMoltenVK.dylib` and its matching `MoltenVK_icd.json`.
- `dxcompiler_dir`: UEFN's ShaderConductor directory with `dxcompiler.dll`
  and `dxil.dll`. Required for compiling the default DXIL workload.
- `metal_shader_shim`: Optional native shader shim.
- `toolchain`: Existing native LLVM-MinGW toolchain used to build x64 probes.
- `environment`: Explicit FEX/VKD3D/MoltenVK/VKMT tuning values. Ambient
  runtime overrides are not inherited. External shader/cache replacement
  paths are rejected.

Relative configuration paths resolve against the **repository root**, even
when the configuration file is stored elsewhere. To compare another build,
copy the JSON under an ignored local directory, update the paths/settings,
and pass it explicitly:

```sh
./bin/test-translation.sh --config /absolute/path/candidate.json --check
./bin/test-translation.sh --config /absolute/path/candidate.json
```

The shipped default selects the recorded `cef-paint-v3` translation stack.
Its Wine runtime was preserved with an APFS clone under
`.runtime/translation-suite/runtime-cef-paint-v3`, so it no longer depends on
the original `/private/tmp/uefn-sync-config-runtime`. The snapshot's font/NLS
links reference existing project runtime files. This is a local runtime
snapshot, not a new independently reconstructed Wine build or a portable
distribution. Other provider/toolchain paths still depend on the existing
project installation. Missing inputs cause an error; there is no automatic
fallback to a different candidate.

The suite hashes the selected Wine, ntdll, winevulkan, FEX, graphics, shader
compiler, and shim inputs. Changed selected binaries or settings get a new
test prefix automatically. Unchanged candidates reuse their prefix. Probe
source/compiler changes rebuild the executable. This is not a recursive
hash audit of every Wine DLL, toolchain header, or linked host library.

DXMT inputs are also hashed and recorded, but are a transient overlay and do
not duplicate the persistent D3D12 test prefix. Preflight requires the Wine
build's D3D11, DXGI, and Winemetal loader paths to resolve to those exact
configured files.

Feature-level/shader-model overrides from the candidate are recorded. Their
advertised values are not used as proof of GPU capability: the tests must
execute work and compare the output.

## 4. Optional regressions

```sh
# Briefly opens a test window. API success does not prove visual correctness.
./bin/test-translation.sh --test presentation

# Pass means an unsupported operation is rejected safely.
./bin/test-translation.sh --test shared-handle

# Loads a real engine DLL without starting the editor. The directory must
# also contain its dependent DLLs. A different engine hash is rejected
# because the existing RSA probe calls version-specific internal addresses.
./bin/test-translation.sh --test engine --timeout 120 \
  --engine-dir "/absolute/path/Fortnite/FortniteGame/Binaries/Win64"
```

To test an externally compiled version of the **same** compute workload,
compile `compute.hlsl` with a separately available DXC and supply its blob:

```sh
dxc -T cs_6_0 -E main -O3 -Fo /private/tmp/translation-compute.dxil \
  native/translation-tests/compute.hlsl
./bin/test-translation.sh --test gpu-dxil --dxil /private/tmp/translation-compute.dxil
```

The default DXIL test already uses the installed UEFN DXC library; the `dxc`
CLI is only an optional route, not a new required dependency. The supplied
blob must retain the root UAV `u0`, 64 threads per group, and the expected
output formula. Arbitrary UEFN shaders need their own resources, parameters,
and expected outputs; they cannot be dropped into this fixture unchanged.

## 5. Reports, isolation, and maintenance

Reports live under `logs/translation-suite/<timestamp>-<pid>/`:

- `result.json`: selected inputs and SHA-256 hashes, environment, preparation
  and build reuse, per-test command/exit status/timeout/duration, and cleanup.
- `NNN-<test>.log`: probe output and runtime diagnostics for that iteration.
- `prefix-init.log`, `build-*.log`: setup diagnostics when those steps run.
- `wineserver-*.log`: cleanup diagnostics for the suite's own prefix.

Private workspaces live under `.runtime/translation-suite/<candidate-key>/`.
The runner holds an exclusive OS file lock per candidate, uses its own
prefix/home/cache, and only stops its own command process groups and that
prefix's Wine server. It never kills processes by broad name/path matching.
The editor's prefix is not an input to the runner.

If preparation was interrupted or a staged test DLL was changed, the suite
refuses reuse. After the suite exits, remove **only the candidate-key
workspace printed in the error/report** to prepare it again. Preserve the
`runtime-cef-paint-v3` snapshot. No automatic deletion or editor-prefix repair
is performed. Logs, prepared prefixes, and snapshots are ignored by Git.

The suite is a regression filter. It does not replay all of UEFN, validate
login/CEF/project editing, or replace a final editor integration test.
Graphics capture/replay is not implemented here.

In particular, `dxmt-clear` does not prove that UEFN selects D3D11, that UE's
D3D11 shaders/resources work, that a swapchain renders a window, or that CEF,
plugins, and the editor remain stable. Those require a separate full-editor
integration run. No such D3D11 editor run is performed by this suite.

The optional `shared-handle` test reproduced a null-address execution fault
in the selected `cef-paint-v3` graphics candidate on September 15, 2026,
after resource creation and during `CreateSharedHandle`. It correctly
reports `FAIL`; the safe unsupported-result guard is not effective on this
tested path. The engine and presentation API probes passed. This suite
does not change the runtime to hide or repair that failure.

## Runner verification

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s tests -p 'test_translation_suite.py' -v
```

These tests cover false-positive results, configuration isolation, candidate
invalidation, exclusive locking, real subprocess timeout cleanup, and
tampered-prefix detection. They also cover DXMT configuration pairing,
environment isolation, and exact provider restoration across a failed probe.
They do not substitute for live GPU execution.

Implementation learnings:

- GPU readback gives a stronger regression check than device creation and
  successful command submission alone.
- Reusing a prefix saves setup work, but measured timings still vary with
  Wine startup, shader caches, and host load; retain per-test timings.
- A relocated Wine build needs its external font/NLS symlinks resolved,
  even when the executable and DLL bytes are unchanged.
- Force instruction-specific CPU workloads to retain the intended machine
  instructions; optimized intrinsics can otherwise test a simpler operation.

## DXMT probe result — September 15, 2026

The first live `dxmt-clear` run against the configured pinned DXMT provider
reports `FAIL`. Wine loads the selected `winemetal.dll`, `DXGI.DLL`, and
`d3d11.dll`, then unloads all three because `LoadLibraryW("d3d11.dll")`
returns Win32 error 1114 (`ERROR_DLL_INIT_FAILED`). Device creation and the
offscreen clear therefore do not run. Evidence is in
`logs/translation-suite/20260915T221750703036Z-89902/`.

After that failure, `gpu-clear` passed from the same suite prefix. Its report
is `logs/translation-suite/20260915T221834513505Z-90276/result.json`, proving
the temporary provider swap restored the D3D12 test path. This does not repair
or validate DXMT; it makes the DXMT initialization failure independently
reproducible without launching UEFN.

## ARM64EC suspension experiment — September 15, 2026

`cpu-suspend` exposed two separate boundaries:

1. With the normal FEX settings, the first `GetThreadContext` hangs after
   `SuspendThread` returns. A live process sample shows the controller waiting
   in native `NtGetContextThread` while the target keeps running JIT code.
2. With the diagnostic `FEX_MAXINST=1`, the baseline reaches continuation but
   returns `ntdll + 0xc5730` (`#KiUserEmulationDispatcher`) as the guest RIP.
   The final baseline comparison failed at iterations 4 and 24. The candidate
   passed both 1,000-cycle runs and both `cpu-exceptions` control runs. The
   baseline and candidate probes have identical `.text` bytes and source.

The [Wine patch](../macos26/patches/wine-arm64ec-suspend-context.patch) adapts
[upstream 3b6b0ced](https://github.com/AndreRH/wine/commit/3b6b0cedd984357200d820df590bcfae7f2dc48e)
to Darwin's `signal_set_full_context` continuation path. Both its PE and Unix
changes are required. The PE DLL was rebuilt. For the Unix library, the
[replacement tool](../../scripts/candidates/replace_wine_suspend_function.py) relocates
the compiled function into a copy of the pinned native binary: the baseline
function must reproduce all 380 original bytes, and the patched body, extent,
prologue and epilogue must match the reviewed candidate. The rest of the native
library, including MSYNC, is reused. This is not a full native Wine rebuild.

The candidate is **experimental and not selected by `config/translation-suite.json`**.
It still hangs in `cpu-suspend` with normal FEX settings. Its instruction and
exception controls pass. Fresh-prefix initialization timed out at 120 seconds
with both normal and single-instruction settings; successful candidate tests
used a clone of an initialized synthetic baseline prefix with candidate ntdll
and providers installed. No UEFN or visual behavior was tested. Do not promote
this runtime or treat `FEX_MAXINST=1` as an editor performance configuration.

Evidence under the ignored `logs/translation-suite/` directory:

- `20260915T125226115451Z-42661/result.json`: baseline, two wrong-context failures.
- `20260915T125228083517Z-42703/result.json`: candidate, two suspension and exception passes.
- `20260915T125304443880Z-43063/result.json`: candidate with normal settings, instruction/exception passes and suspension timeout.
- `20260915T124806400282Z-40466/result.json` and `20260915T124958030122Z-41346/result.json`: fresh-prefix timeouts.

### Normal-FEX conditional-loop fix

The remaining normal-FEX hang came from a separate FEX JIT omission. Suspension
checks existed at block entry and before unconditional backward branches, but a
taken conditional backward branch could loop inside one compiled block forever.
The [conditional suspension patch](../macos26/patches/fex-arm64ec-conditional-suspend.patch)
adds the same doorbell check before that taken back-edge. The isolated candidate
uses `providers-suspend/xtajit64.dll`; the WoW64 companion is unchanged.

With normal FEX settings, the pre-change provider still timed out in
`cpu-suspend` while its exception control passed. The new provider passed two
instruction/exception/suspension comparisons, then ten threading, exception,
and suspension repetitions (10,000 suspension cycles). The six-test quick suite
also passed, including D3D12 clear, DXBC compute, and DXIL compute. The active
runtime configuration was not changed. Full results are recorded in
`.runtime/build-inputs/hangover-suspend-20260915/fex-conditional-suspend-comparison.json`.

Fresh normal-FEX prefix initialization still failed before test execution. The
successful normal-FEX comparisons used an APFS clone of a freshly initialized
synthetic single-instruction workspace, replaced only the candidate ARM64EC
provider, and passed the suite's staged-hash validation. This remains synthetic
evidence; UEFN project opening and D3D12 rendering are untested.

Build inputs, objects, the native replacement receipt, process sample, runtime
and comparison manifest are preserved under the ignored
`.runtime/build-inputs/hangover-suspend-20260915/` directory. The original test
receipts retain the temporary runtime paths actually used during execution.

Session learnings:

- A software exception test can pass while suspension returns native dispatcher
  state; validate the captured guest PC, stack and registers explicitly.
- Separate failure to reach a cooperative suspension point from incorrect
  context restoration after suspension.
- Wine `wineserver -k` returns 1 when no server owns the prefix lock; require
  successful `-w` completion so repeated timeout cleanup is reported correctly.
