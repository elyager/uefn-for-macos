> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# UEFN on macOS — CLI proof of concept

## Estado actual — 2 de octubre de 2026

**Todavía no se verifica un flujo UEFN plenamente funcional con ARM64/FEX/D3D12.**
El runtime pasó un smoke D3D12 nuevo en macOS 27. Se recuperaron los archivos del
prefijo nativo y del candidato CEF mediante clones APFS; los 489 contenedores
pasaron checksums en ambos destinos. El parche CEF y las correcciones del
lanzador/diagnóstico están reconstruidos, y los checks de archivos/proveedores pasan.

El Manager recompilado se comprobó en vivo: muestra Prepare, Check, Launch y
View Logs; Check pasa y Launch rechaza correctamente otro editor activo. La
primera prueba del editor, con el Mac bloqueado, alcanzó readiness en logs.
El Mac ya está desbloqueado: la prueba con bundle avanzó hasta readiness y login
exitoso, pero la ventana principal sigue completamente blanca después de elevarla
y hacer clic. No se observó selector ni viewport. La prueba terminó al límite
de 25 minutos; no quedaron procesos del candidato activos y se recuperaron
16,77 GiB libres de disco.
Un control separado con Notepad ARM64 verificó menús, texto y teclado en Wine;
no certifica FEX x64, D3D12 ni CEF. La apertura utilizable de un proyecto sigue
sin verificar. Una reinstalación completa no se justifica con los daños encontrados.

Read the [complete audit, integrity results, decisions, and ordered next tasks](../AUDITORIA-2026-10-02.md)
and its [machine-readable evidence](../audits/2026-10-02-evidence.json), then the
[recovery results and current verification limits](../RECUPERACION-2026-10-02.md).
The dated findings and experimental commands below are historical. The accepted
editor route remains ARM64 Wine + FEX + D3D12, without Rosetta, CrossOver, or a
D3D11 editor fallback.

## Repository layout

- `config/` contains maintained runtime and translation-suite configuration.
- `docs/` contains the [project status](../ESTADO-DEL-PROYECTO.md) and
  dated implementation plans.
- `native/arm64ec-unwind/` and `native/translation-tests/` are cohesive native
  test units.
- `native/macos26/` separates patches, probes, shims, manifests, and their
  supporting documentation.
- `bin/` contains stable user-facing commands; `scripts/` groups their Python
  implementations and experimental tools by responsibility.
- `build/`, `logs/`, and `.runtime/` contain generated or private artifacts and
  remain ignored.

Root shell commands are temporary compatibility wrappers for existing local
workflows. New references should use the corresponding command in `bin/` or
the responsibility-specific tool under `scripts/`.

## Fast translation tests

Run `./bin/test-translation.sh` to test the selected ARM64/FEX/D3D12 candidate
without starting UEFN. The suite checks CPU instructions, threads, exception
unwinding, GPU pixels, and DXBC/DXIL compute results. It caches its own prefix
and compiled probes, and writes timed JSON results and per-test logs.

Run `./bin/test-translation.sh --test dxmt-clear` for the isolated D3D11/DXMT
offscreen clear/readback probe. It temporarily stages and then restores the
suite-owned prefix; it does not alter UEFN's D3D12 default or prove editor,
window, CEF, plugin, or project behavior.

See [the testing guide](TRANSLATION-TESTS.md) for configuration,
focused tests, optional engine/presentation regressions, and coverage limits.
The default candidate is explicit in `config/translation-suite.json`.

## Experimental D3D11 -> DXMT -> Metal variant

The DXMT route is isolated from the default D3D12 prefix. It APFS-clones the
prepared native prefix and, for a candidate provider, the Wine build. It stages
the ARM64EC DXMT pair, loads the matching native `winemetal` bridge and DXMT
configuration, and records their hashes in `launch-context.json`.

```sh
./bin/run-native-uefn.sh --macos 26 --rhi d3d11 --d3d11-flag dx11 --sm5 --dxmt --dry-run
./bin/run-native-uefn.sh --macos 26 --rhi d3d11 --d3d11-flag dx11 --sm5 --dxmt
```

This is a test variant only. It does not replace or modify the default D3D12
route, and a process exit code alone does not prove that the editor rendered.

## Current status — September 13, 2026

This is an advanced Rosetta-free proof of concept, but it is not yet usable.
The ARM64 Wine runtime reports `wine-11.12-29-gc13760f`, and the native stack
has demonstrated x86-64 execution through FEX, Vulkan, D3D12 12.2, and GPU
submission. The newest UEFN candidate detects the Apple M3, accepts D3D12/SM6,
creates the D3D12 device, loads shader libraries, initializes the engine, and
compiles Verse. It then stalls around native Epic/Valkyrie login initialization;
no usable editor window, project workflow, or session has been verified.

The no-Rosetta policy is enforced for the historical launcher. The exact
successful candidate source state has been recovered into
`.runtime/build-inputs/uefn-sm6-vkd3d`, together with its pinned commit and
submodules, ordered patches, build command, rebuilt DLL snapshot, and hashes.
Run `./scripts/candidates/rebuild-uefn-sm6-vkd3d.sh --verify`; see
`native/macos26/docs/UEFN-SM6-VKD3D.md` for provenance and the byte-reproducibility
limit. The rebuilt DLLs have not yet been live-tested with UEFN.

## Previous Rosetta-free migration status — September 10, 2026

**The macOS 26 runtime works, including D3D12 GPU submission, but live UEFN
startup is blocked in FEX/ARM64EC exception handling.** The native runtime
passed ARM64 Wine, x86-64 FEX, Vulkan, D3D12 feature-level 12.2 device creation,
and a real offscreen clear/submit/fence wait on the Apple M3 GPU. UEFN then
reaches Windows DLL initialization and exits before opening the editor.

The historical Intel Sikarugir launcher remains blocked by the no-Rosetta
policy. Its wrapper, bottle, login state, and game files are preserved. The
new launcher uses `.runtime/vkmt-macos-26` with the independent prefix at
`.runtime/prefixes/vkmt-macos-26`. No CrossOver or Rosetta component is used.

[CodeWeavers' ARM64 preview](https://www.codeweavers.com/blog/mjohnson/2026/7/31/crossover-preview-the-right-to-bear-arm64-on-mac)
uses native ARM64 Wine, ARM64EC, and a custom macOS FEX translator for Windows
x86/x64 code. It requires a new bottle and macOS 26.5+. The July preview has
ARM64 DXMT (Direct3D 11), but no D3DMetal/Direct3D 12 support. Our previously
verified UEFN path uses `-d3d12` and D3DMetal; DXMT is not a drop-in replacement.

CrossOver apps, installers, runtimes, extracted libraries, and license-gated
downloads are excluded from this project. The intended replacement must use
free, independently available ARM64 Wine and FEX. The CodeWeavers article
above is background only, not an installation dependency.

### Free VKMT runtime audit

The public [VKMT-1.0 release](https://github.com/metalsharp/VKMT-Wine/releases/tag/VKMT-1.0)
was downloaded and audited on macOS 26.6.2, with these results:

- All nine release assets matched their GitHub SHA-256 digests. The four
  runtime parts reassembled to `5d0652cd89d9d9bf2d6f1d44e57cae9037ff5b16f4f29209fc40a15aa7905848`.
  This matches the actual release installer and reassembly instructions;
  the repository documentation describes a different archive hash.
- All 14,910 files in the package checksum manifest verified. All 869
  Mach-O files inspected contain ARM64. No absolute symlinks were present.
  The inspected runtime scripts and provenance do not depend on CrossOver.
- Eleven non-system absolute library/search paths remain, including the
  author's build-volume paths in optional Unity Mono profiler libraries.
  The package therefore is not fully relocatable as advertised.
- **The native startup test failed:** forced ARM64 `wine --version` exited 1
  because `ntdll.so` imports `_pipe2` from libSystem. The loader reports that
  the binary was built for macOS 27.0, newer than this Mac. No Windows
  executable or FEX workload ran; no UEFN or graphics compatibility was proved.
- A targeted native rebuild was attempted using upstream Wine 11.12 plus
  the bundled modified source and Wine's existing `pipe`/`fcntl` fallback.
  It could not complete: the included snapshot lacks `msync.c`, `msync.h`,
  and required WoW64 pointer-conversion declarations. This is not a
  reproducible replacement build from the supplied inputs.

The unmodified candidate is retained under `.runtime/vkmt-1.0-candidate` for
inspection and the macOS 27 target. Evidence and the repeatable
startup probe are under `logs/native-runtime-audit-20260910/`. Run:

```sh
python3 logs/native-runtime-audit-20260910/reproduce.py
```

The source repository now uses MIT terms for its own material, but the
downloaded release embeds older PolyForm Noncommercial terms for some
components. The downloadable package is not a blanket MIT distribution.
No package redistribution was performed.

The macOS 26 workaround avoids the incomplete source snapshot. It verifies all
14,909 immutable candidate files, makes an APFS clone, and patches only the two
known `ntdll.so` copies whose exact hashes import macOS 27's `_pipe2`. Each copy
is redirected to a loader-relative compatibility library that implements
`pipe2` with `pipe` and `fcntl`. The original candidate is unchanged. This is a
reproducible local compatibility build, not a replacement for complete sources
when publishing or maintaining the runtime upstream.

### Separate macOS 26 and 27 targets

`config/native-runtime-versions.json` defines two independent native runtime targets.
The macOS 26 target is locally verified through D3D12 and has a prepared UEFN
prefix. Its live editor startup is blocked by FEX. The macOS 27 candidate
remains untested on a matching host.

| Target | Minimum OS | Runtime | Current state |
| --- | --- | --- | --- |
| macOS 26 | 26.6 | `.runtime/vkmt-macos-26` | Runtime, FEX, Vulkan, and offscreen D3D12 passed; live UEFN startup fails during DLL initialization in FEX/ARM64EC. |
| macOS 27 | 27.0 | `.runtime/vkmt-1.0-candidate` | Original audited VKMT-1.0 candidate; execution on 27 untested. |

The macOS 26 editor prefix is `.runtime/prefixes/vkmt-macos-26`. It contains an
APFS clone of the existing 101 GB Fortnite/UEFN installation, the verified FEX
providers, and the pinned macOS D3D12 provider. The old Intel bottle and the
macOS 27 prefix are not reused.

```sh
cd /Users/elyager/projects/uefn-for-macos
./bin/check-native-runtime.sh --macos 26 --probe
./bin/smoke-native-runtime.sh --macos 26
./bin/run-native-uefn.sh --macos 26 --prepare
./bin/run-native-uefn.sh --macos 26 --check
./bin/run-native-uefn.sh --macos 26 --dry-run
# Reproduce the currently blocked live editor startup:
./bin/run-native-uefn.sh --macos 26

# Exercise the relevant native Metal primitives, then isolate the exact
# VKD3D-Proton Shader Model 6.6 capability gate. Exit 0 means every predicate
# passes; exit 2 is the expected current red result.
./scripts/translation/probe-sm66-gate.sh

# Reconstruct and run the isolated SPIRV-Cross/MoltenVK linear compute-
# derivative candidate. This writes only under .runtime/build-inputs.
./scripts/candidates/probe-sm66-derivative-candidate.sh --prepare

# Re-run it without network access. Omit --skip-moltenvk-build to rebuild
# the isolated MoltenVK package before probing.
./scripts/candidates/probe-sm66-derivative-candidate.sh --skip-moltenvk-build

# Run these on macOS 27:
./bin/check-native-runtime.sh --macos 27
./bin/check-native-runtime.sh --macos 27 --probe
```

The derivative candidate reconstructs public MoltenVK `v1.4.2`, applies the
preserved VKMT source overlay and safety follow-up, and wires in MoltenVK's
pinned SPIRV-Cross revision with a focused linear-group lowering. The lowering
maps `dFdx`, `dFdy`, and `fwidth` to `simd_shuffle_xor` lane pairs. Its probe
first checks the generated MSL directly, then creates and dispatches the same
SPIR-V compute pipeline through the isolated MoltenVK library. On the Apple M3,
all three operations pass in both paths and
`computeDerivativeGroupLinear` is advertised. Quad derivative groups are not
advertised, and neither the active provider nor the UEFN prefix is modified.

This candidate does not make Shader Model 6.6 available. General 64-bit buffer
atomics remain false, and the reconstructed public MoltenVK base still reports
a variable `4..32` subgroup range without the required-compute-size predicate.
The exact VKD3D gate therefore continues to return exit `2` by design.

The checker enforces the configured minimum OS and native ARM64 architecture.
The smoke command creates a fresh throwaway prefix and separately verifies the
loader, ARM64 Windows execution, x86-64 FEX, Vulkan, and D3D12 GPU submission.
The UEFN launcher verifies the exact staged provider hashes before launch and
writes private launch logs plus `startup-result.json` under `logs/`.

The public repository was rechecked at commit
`7275abf97769a052625586b93399739e5fdfb85d`; VKMT-1.0 remains the only published
release. Its current patch set does not supply the missing MSync sources or
the `wow64_pointer_conversion_params` declaration required by the downloaded
Wine snapshot. See `logs/native-runtime-versions-20260910/source-check.json`.
A minimum-OS flag alone cannot repair those missing source inputs. The local
compatibility build instead supplies the missing libc behavior explicitly and
pins the only patched inputs by hash. The exact private source history remains
unavailable, but a fresh complete FEX/toolchain reconstruction now exists under
`.runtime/build-inputs/vkmt-reconstruction`; its provenance and limitations are
recorded in `.runtime/build-inputs/vkmt-reconstruction/RECONSTRUCTION.md`.

Verification: all 50 tests pass. On macOS 26.6.2, the native loader, Wine prefix,
ARM64 Windows command, x86-64 FEX command, Vulkan instance, D3D12 12.2 device,
and offscreen GPU submission all passed. The latest full runtime evidence is
`logs/native-macos26-smoke-20260910-195927-89946/smoke-result.json`. The staged
UEFN executable hash is recorded in
`.runtime/prefixes/vkmt-macos-26/.vkmt/uefn-macos26.json`.

The live UEFN launch starts the executable and loads OpenUSD and engine DLLs,
then exits before an editor log is created; no editor window was verified. The
default FEX configuration hits access violation `0xc0000005`; Wine cannot
dispatch it after crossing the
ARM64EC translated-frame boundary. The bundled VKMT source documents this exact
`RtlUnwindEx` limitation in `dlls/xtajit64/vkmt/dispatch.c`. A conservative FEX
profile gets farther, but FEX raises illegal instruction `0xc000001d` while
initializing `libfbxsdk.dll`; the mapped x86-64 instruction is an ordinary
`lea`. Disabling the FEX host-feature mask produces the same exit. Current
evidence is under
`logs/native-uefn-macos26-20260910-200616-96138/startup-result.json`.

The `_pipe2` and graphics blockers therefore have a local, reproducible solution
without maintainer intervention. Full UEFN startup does not currently have a
configuration-only solution in this VKMT build. A newly reconstructed FEX and
ARM64EC toolchain now produce an isolated provider pair that reaches the same
red baseline as the installed pair. The remaining work is a source-level
correction to JIT-code lifetime and ARM64EC unwind behavior on that baseline.

Version separation learnings:

- Retain the original macOS 27 candidate unchanged for reproducible comparison.
- Keep runtime and prefix selection explicit; an unsupported candidate must fail before Wine starts.
- Separate source completeness, native loader startup, FEX execution and UEFN validation as distinct evidence.
- Use the matched macOS D3D12 provider; the generic DXVK `dxgi.dll` rejects
  MoltenVK because geometry shaders are unavailable.
- Treat a successful D3D12 probe as a graphics-runtime result; UEFN can still
  fail earlier in third-party DLL initialization.
- Conservative FEX settings avoid the first invalid-frame failure but expose a
  separate translated illegal instruction in `libfbxsdk.dll`; feature masking
  does not remove it.

Source recovery examined all 172 reachable VKMT commits and the companion
MetalSharp source/bundle definitions without recovering the matching missing
inputs. A targeted compile with an explicit macOS 26.6
target passed 20 of 24 native ntdll translation units; MSync, loader, socket
and virtual-memory compilation remain blocked. The base VKMT patch applies
to clean Wine 11.12, but the later patches fail their independent applicability
checks against that baseline. The exact failures and an unposted maintainer
source request are saved under `logs/native-macos26-source-recovery-20260910/`.
That intervention is no longer required for the macOS 26 loader and graphics
compatibility path. It is also no longer required to obtain a buildable FEX
baseline: the reconstructed source, patched toolchain, candidate hashes and
isolated selection command are documented in
`.runtime/build-inputs/vkmt-reconstruction/RECONSTRUCTION.md`. The reconstructed
candidate does not yet make the current UEFN build reach the editor.

Check the current blocker with:

```sh
cd /Users/elyager/projects/uefn-for-macos
./bin/check-dependencies.sh
```

Migration session learnings:

- An ARM64 manager does not make its Intel Wine subprocesses native.
- Reproducing the preview approach requires its macOS Wine/FEX runtime and a fresh bottle; changing a CPU flag is insufficient.
- Graphics compatibility must be verified separately from CPU translation.
- ARM64 architecture alone does not establish OS compatibility: this native
  release fails at a macOS 27-only libc import on macOS 26.6.
- Check published binaries and source completeness; documentation and
  architecture receipts did not reveal the actual startup and rebuild blockers.
- A loader-relative compatibility library can safely cover this specific libc
  gap when every patched binary and provider is pinned and reverified.
- UEFN's first live native launch separated the solved macOS libc issue from a
  later FEX/ARM64EC translation and exception-unwind failure.

## Historical Intel/Rosetta proof of concept

The remaining sections describe the earlier working Intel setup. Their launch
and maintenance commands are now blocked by the no-Rosetta policy above.

This checkout contains a dedicated Sikarugir wrapper and an isolated UEFN installation. D3DMetal, Epic login, project opening, Verse compilation, local validation, and a playable PS5 session have been verified. The PS5 result is confirmed by the user, the live session API returned `Connected`, and the editor log recorded the game entering `InProgress`. URC check-in and clean shutdown remain unresolved.

```sh
cd /Users/elyager/projects/uefn-for-macos
./bin/run-uefn.sh --check
./bin/run-uefn.sh
```

The launcher waits for the wrapper to finish. Close the existing UEFN instance before starting another. Logs are private local artifacts; they can contain account information after signing in.

- Wrapper: `.runtime/UEFN.app`, official Template-1.0.15.
- Engine: WS12WineSikarugir10.0_6 (Wine 10.0), under `Contents/SharedSupport/wine`.
- Prefix: `Contents/SharedSupport/prefix`.
- Graphics: bundled D3DMetal 3.0; DXMT, DXVK and D9VK disabled.
- Synchronization: MSync enabled; ESync disabled.
- Arguments: `-d3d12 -nohighdpi`.
- Files: APFS copy-on-write clone of the existing Fortnite/UEFN 42.10 installation, with independent files. CrossOver's prefix, projects and login state were not imported.

No additional VC++ installers, DLL overrides, URC workarounds or named-pipe patches have been applied. The initial editor check found no confirmed blocker, but the subsequent full-workflow test failed at project validation (see below). The Wine engine differs from CrossOver's Wine 11 base.

Step 3 verification (September 10, 2026):

- User confirmed that the running editor works correctly; no automated UI inspection was performed.
- The isolated editor log records successful Epic login, project opening, and Verse compilation for the opened project.
- URC initially logged a disconnect, then retrieved revision 87 with 253 files updated. This verifies retrieval in this run, not check-in or every URC operation.
- CEF shared-texture errors were followed by a logged fallback from accelerated rendering. No visible blocker was reported; no graphics workaround was added.
- Data validation, URC check-in, a Fortnite session, PS5/client connection, and clean shutdown remain unverified. No fatal error or shutdown was observed in the inspected log through 10:05:06 UTC.

Full-workflow test results (September 10, 2026):

- The initial project launch failed on 156 actors referencing 13 disallowed mesh paths. The user cleared these references. All 156 actors were confirmed to have empty mesh references; saving and reloading the level did not clear the reported errors, but a full editor restart did. These actors have no replacement meshes.
- Lore's QUIC socket setup failed with Windows error 10022. Scratch uploads failed, followed by Epic's `errors.com.epicgames.pre-processing.repository_clone_failure`.
- Setting `Valkyrie.SyncModule.EnableURCScratchTransport` to `false` through the live editor API enabled the alternate upload path. All 20 staged files uploaded, validation advanced, and the PS5 session ran correctly according to the user. The live session API subsequently returned `Connected`; the log recorded `InProgress` at 11:02:59 UTC.
- This transport setting is a live-session workaround only: it has not been persisted in the wrapper or verified after another restart. Reapply it through the editor console or MCP before launching a session: `Valkyrie.SyncModule.EnableURCScratchTransport 0`.
- The session target was configured for the PS5. Confirm `Connect to Platform` after restarting; the local-client option had returned to enabled in the fresh process.
- URC retrieval was observed, but check-in is not verified and the QUIC transport fault remains. The alternate upload path does not establish full URC functionality.
- Normal editor closure produced a fatal `WindowsPlatformNamedPipe.cpp` error (`GetLastError() 2`). The old processes subsequently exited on their own; no termination signal was sent.

CLI installation and maintenance automation is now implemented below. A small native macOS manager is now available (see below). Preserve the remaining limitations when deciding the supported workflow.

During a run, Wine writes to `.runtime/UEFN.app/Contents/SharedSupport/Logs/LastRunWine.log`. The editor writes under the isolated prefix at `drive_c/users/Sikarugir/AppData/Local/UnrealEditorFortnite/Saved/Logs/`. After exit, the script copies those logs into `logs/<timestamp>-<pid>/` alongside the wrapper output. A zero launcher exit code does not establish editor success.

The original wrapper was assembled locally. The scripts now reproduce its pinned setup; a fresh end-to-end bootstrap remains unverified. The runtime and game files are excluded from Git.

Official sources:

- [Sikarugir](https://github.com/Sikarugir-App/Sikarugir)
- [Wrapper releases](https://github.com/Sikarugir-App/Wrapper/releases/tag/v1.0)
- [Engine releases](https://github.com/Sikarugir-App/Engines/releases/tag/v1.0)

Downloaded archive SHA-256 hashes, verified against GitHub release metadata:

```text
Template-1.0.15.tar.xz
34273bcce885ce5a7fd6937af9ea344bb9961de7d55d6193f7413142e835c8c3

WS12WineSikarugir10.0_6.tar.xz
9da7ee0cbf386522f3a9906943726d9c3c125dbbd9ab120e3cde80e88d6091b2
```


## Repeatable installation and maintenance

All scripts read `config/uefn-runtime.json`. Paths are relative to this checkout; the wrapper must stay inside `.runtime`. Python 3.9+ and macOS 14+ are required. The Python standard library handles JSON, plist updates and orchestration without extra packages. System tools perform downloads, archive extraction and APFS clones.

1. Check dependencies: `./bin/check-dependencies.sh`. This now reports the no-Rosetta migration blocker; it does not install or recommend Rosetta.
2. Preview setup: `./bin/setup-uefn.sh --dry-run`, then run `./bin/setup-uefn.sh` with the editor closed. Missing wrapper/engine archives are downloaded from the pinned official URLs and SHA-256 checked before extraction. Archives are cached in `.runtime/downloads`. Existing wrapper/engine directories are preserved. A missing prefix is initialized using Sikarugir's `WSS-wineprefixcreate` command.
3. Install from an existing working Fortnite/UEFN folder: `./bin/install-uefn.sh --source "/absolute/path/to/Fortnite" --dry-run`, then omit `--dry-run`. Only game files are APFS-cloned into a staging directory and promoted after the executable check. Login state and projects elsewhere in the source prefix are not copied. The source must be on a filesystem supporting this clone operation; there is no silent full-copy fallback. Existing installations are left alone.
4. Check and launch: `./bin/run-uefn.sh --check`, then `./bin/run-uefn.sh`. `--check` validates files and configured settings, not editor behavior. `./bin/run-uefn.sh --dry-run` previews the launch command.
5. Repair configuration: `./bin/repair-uefn.sh --dry-run`, then `./bin/repair-uefn.sh`. Changed plist settings get a timestamped backup; unrelated settings are retained. For damaged or newer game files, add `--source "/absolute/path/to/working/Fortnite"`. This stages a fresh clone and preserves the previous game directory in a timestamped sibling backup before replacement. It does not merge installations. Remove old backups manually only after verifying the replacement.

Every script accepts `--config /path/to/settings.json`. Setup restores missing wrapper/engine directories; it does not overwrite a damaged existing wrapper or engine. For that case, choose a new `.runtime/*.app` path in a separate settings file and perform setup/install there, preserving the original prefix and its user data. Engine upgrades are explicit configuration changes for a fresh wrapper, not automatic updates to the proven runtime.

Launch and maintenance share a lock in `logs/.runtime-lock/owner.json` and refuse to proceed while this wrapper or its Wine engine is running. A legacy `logs/.launch-lock` also blocks operations. After an abnormal interruption, inspect the recorded PID and runtime processes before manually removing a stale lock. Scripts never kill processes or automatically delete locks. A failed process inspection aborts the operation. Dry runs do not lock, download, mutate the runtime, or launch UEFN.

Logs are created privately under `logs/<timestamp>-<pid>/`, retaining `launcher.log`, `wine.log`, `editor.log` and `launcher-exit-code.txt`. Wine environment variables inherited from other prefixes are removed. A zero launcher exit still does not establish editor success.

The upload workaround remains manual: `Valkyrie.SyncModule.EnableURCScratchTransport 0`. The launcher reminds you to apply it and confirm **Connect to Platform**. This step does not claim persistent transport settings, URC check-in, clean shutdown, or a local Fortnite client.

Verification: dependency checks and configuration/file checks passed against the existing runtime. Targeted tests cover independent APFS clones, repeat installation, configuration backups, game replacement backups, incomplete destinations, symlink/path rejection, locks, checksum rejection and environment isolation. Maintenance correctly refused the running editor. Fresh archive-to-editor bootstrap and the new launch path remain unverified because the existing editor was left running.

Run the focused tests with `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`.

Session learnings:

- Keep the proven engine and graphics settings pinned; runtime upgrades need a separate wrapper to preserve a rollback path.
- APFS clone staging gives independent game files without importing another prefix's login or project state.
- UEFN was running during automation work, so verification used fixtures and read-only checks; maintenance refusal was also tested against that process.


## macOS manager

Build with Xcode command-line tools and Python 3 installed:

```sh
cd /Users/elyager/projects/uefn-for-macos
./bin/build-app.sh
open "build/UEFN Manager.app"
```

The native AppKit app adds no dependencies and runs `bin/run-native-uefn.sh`
with the pinned native macOS 26 package on this macOS 27 host:

| Button | Behavior |
| --- | --- |
| Prepare | Choose a local Fortnite folder and prepare a missing game directory. This does not update or repair an existing partial directory. |
| Check | Verify the native runtime, selected game files and providers without launching the editor. |
| Launch | Launch the canonical native prefix with D3D12 and retain output until it exits. |
| View Logs | Open the checkout's logs folder in Finder. |

Output appears in the window and is saved privately to `logs/manager-<UUID>.log`. The window retains only recent output to bound memory. Operations run off the UI thread, stop on failure, and disable other operation buttons until finished. View Logs remains available. Quit is blocked during an operation; close UEFN normally before quitting the manager after Launch. Prepare and Launch use the native project lock and reject an active editor before provider mutations; Check remains available.

This is a local, ad-hoc signed app tied to the absolute checkout path recorded at build time. The bundle can be moved, but the checkout must remain in place; rebuild after moving the checkout. It is not a standalone installer or notarized distribution. Launch uses the canonical baseline; the CEF candidate is a separate experiment. The live Manager checks passed, but a usable native editor remains unverified.

Verification: the native executable compiled, the build script passed shell syntax validation, and all 10 existing runtime fixture tests passed. Live UI interactions and button-triggered runtime operations remain unverified. No installation, update, repair, or editor launch was performed during app verification.

App session learnings:

- Keep operation safety and game replacement in the existing scripts; the app only selects inputs, runs commands, and presents output.
- Finder-launched apps need an explicit executable search path for Python installed through common macOS locations.
- The workspace sandbox rejected writes despite the listed writable root; explicit project access allowed the build.
