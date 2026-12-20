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

### Verified on AC Power (2026-12-19, Apple Silicon, macOS 27.2.1, UEFN 44.00, `MetalSharp-Wine-14.0-fsevents.app`)

- **D3D12/SM6 launch, project lifecycle & diagnostics ([#1](https://github.com/elyager/uefn-for-macos/issues/1)):** Verified `--renderer d3d12 --perf-profile fast --d3d12-diag` (`D3D12 / SM6`, `0` RHI errors, `cef_gpu_disabled: true`, MCP active on port `8000`); created and opened `D3D12VerifyProj.uefnproject` (`24.3s`), spawned a `PointLight` actor via MCP, closed and reopened the project (`18.4s`), and exited via `ExitEditor()` with Wine's `WindowsPlatformNamedPipe.cpp` teardown exit `3` normalized to `clean_exit` (`0`). Also verified `SIGTERM` normalization (`143`, no legacy `241` wrap) and `--diagnose-last` / `launch-*.diagnosis.json`.
- **Partial D3D12 preset harness run on AC Power ([#2](https://github.com/elyager/uefn-for-macos/issues/2)):** Verified `battery-saver` (`engine_init_s=96.87s`, `wall_to_mcp_s=125.88s`, `editor_cpu=131.4%`, `avg_system_load_w=10.93W`, `0` RHI errors) and `lite` (`engine_init_s=103.76s`, `wall_to_mcp_s=141.04s`, `editor_cpu=121.9%`, `avg_system_load_w=16.55W`, `0` RHI errors).

### Verified on AC Power (2026-12-08, Apple M3 16 GiB, macOS 27.2.1, UEFN 43.12, SmallTest)

Recorded in private local logs (`logs/performance/2026-12-08-*`):

- **FEX `aggressive` + FSEvents wine vs `d3d11` defaults:** Warm `Wall to MCP` improved from `81.36s` (cold default) to `54.30s` (`d3d11` warm) and `64.84s` (`d3d12` warm); steady editor CPU dropped from `229.2%` to `88.6%` (`d3d11` warm) / `92.1%` (`d3d12` warm) with `0` RHI errors in those runs. See [PERFORMANCE-AND-PRESETS.md](PERFORMANCE-AND-PRESETS.md#3-recorded-baseline-measurements-vs-pending-preset-benchmarks) for full per-trial data.

### Pending Live Hardware Validation

These items still require live hardware execution:

1. **Saved-level persistence on a template island map ([#1](https://github.com/elyager/uefn-for-macos/issues/1)):** Repeat actor edit → save level → close → reopen verification on a writable template map (the 2026-12-19 project test verified project create/open/close/reopen and `ExitEditor()` teardown on `/Temp/Untitled_0`).
2. **Full unplugged battery-power preset benchmarking ([#2](https://github.com/elyager/uefn-for-macos/issues/2)):** Run `python3 scripts/benchmark.py --presets battery-saver lite balanced performance --renderer d3d12 --workload viewport --settle-s 30` unplugged on Apple Silicon to complete `balanced`/`performance` and record real mAh/%-per-hour battery drain.
3. **Host clean-install / notarized DMG end-to-end check:** Smoke-test packaged DMG installation across supported macOS releases (15–26/27).
