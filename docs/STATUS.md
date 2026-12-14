# Project Status & Verification

Snapshot of implemented features, measured baselines, and checks that require live Apple Silicon + UEFN runtime execution.

## 1. Implemented in Code & Unit-Tested

- **Standalone Apple Silicon & Rosetta launcher:** [`bin/run-mullion-uefn.py`](../bin/run-mullion-uefn.py) and [`app/distribution.swift`](../app/distribution.swift) manage pinned MetalSharp Wine 6.0 installation, standalone Epic downloads via [`bin/uefn-distribution.py`](../bin/uefn-distribution.py), shader cache management, and optional `--rosetta` execution.
- **Launch stability & crash diagnostics ([#1](https://github.com/elyager/uefn-for-macos/issues/1)):**
  - `Engine.ini` sets `r.Lumen.HardwareRayTracing=0` alongside `r.CEFGPUAcceleration=0`.
  - Pre-launch validation checks corrupted/truncated Mullion `.metallib` archives and supports `--reset-shader-cache` and `--d3d12-diag`.
  - `_run_editor_process` forwards `SIGTERM`/`SIGINT` cleanly and normalizes negative Python signal codes to POSIX `128 + signum` (eliminating `241` exit wrap).
  - [`scripts/runtime/crash_diagnostics.py`](../scripts/runtime/crash_diagnostics.py) classifies exit codes (`0`, `3`, `143`/`241`, D3D12/SM6 PSO/GPU timeouts, CEF crashes, `CrashContext.runtime-xml`) via `--diagnose-last` and writes launch diagnosis files.
- **Centralized performance & battery presets ([#2](https://github.com/elyager/uefn-for-macos/issues/2)):**
  - [`scripts/runtime/presets.py`](../scripts/runtime/presets.py) defines `battery-saver`, `lite`, `balanced`, `performance`, and `max-performance` for CLI, `.app` GUI (`app/distribution.swift`), and `scripts/benchmark.py`.
  - Fixed `--power-mode battery` (`battery-saver`) so it stays at `30 FPS`, `40%` render scale, and `sg.*Quality 0` rather than raising GPU quality above defaults.
  - [`scripts/benchmark.py`](../scripts/benchmark.py) collects `rusage` billed energy plus `pmset -g batt` and `AppleSmartBattery` `ioreg` battery telemetry across presets and writes `comparison.md`.
- **Observability dashboard:** [`scripts/dashboard.py`](../scripts/dashboard.py) provides read-only local run history, decision receipts, live CPU/memory sampling, and redacted log inspection.
- **Documentation & tests ([#3](https://github.com/elyager/uefn-for-macos/issues/3)):** Historical Oct–Nov reports consolidated under [`docs/history/`](history/README.md) with unit tests verifying active doc links and packaging paths.

## 2. Recorded Hardware Measurements vs Pending Validation

### Verified on AC Power (2026-12-08, Apple M3 16 GiB, macOS 27.2.1, UEFN 43.12, SmallTest)

Recorded in private local logs (`logs/performance/2026-12-08-*`):

- **FEX `aggressive` + FSEvents wine vs `d3d11` defaults:** Warm `Wall to MCP` improved from `81.36s` (cold default) to `54.30s` (`d3d11` warm) and `64.84s` (`d3d12` warm); steady editor CPU dropped from `229.2%` to `88.6%` (`d3d11` warm) / `92.1%` (`d3d12` warm) with `0` RHI errors in those runs. See [PERFORMANCE-AND-PRESETS.md](PERFORMANCE-AND-PRESETS.md#3-recorded-baseline-measurements-vs-pending-preset-benchmarks) for full per-trial data.

### Pending Live Hardware Validation

These items cannot be executed offline without a physical Apple Silicon Mac, installed Fortnite/UEFN binaries, and an active Epic session:

1. **D3D12/SM6 map loading, editing, saving, and reopening verification ([#1](https://github.com/elyager/uefn-for-macos/issues/1)):** Verify clean launch, project load, edit/save/reopen, and clean `CloseEditor()` exit (`0` / `known_wine_named_pipe_teardown`) with `--perf-profile fast` on UEFN 43.12+.
2. **Battery-power preset benchmarking ([#2](https://github.com/elyager/uefn-for-macos/issues/2)):** Run `python3 scripts/benchmark.py --presets battery-saver lite balanced performance --renderer d3d12` unplugged on Apple Silicon to record measured FPS, GPU frame time, and mAh/%-per-hour battery drain.
3. **Host clean-install / notarized DMG end-to-end check:** Smoke-test packaged DMG installation across supported macOS releases (15–26/27).
