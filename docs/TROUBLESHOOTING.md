# Troubleshooting & Crash Diagnostics

## 1. Quick Triage Commands

Inspect the latest launch log, UEFN log, and `Saved/Crashes` without starting UEFN:

```sh
python3 bin/run-mullion-uefn.py --diagnose-last
```

Machine-readable output or custom exit code / log inspection:

```sh
python3 -m scripts.runtime.crash_diagnostics --exit-code 3
python3 -m scripts.runtime.crash_diagnostics --diagnose-last --json  # via bin/run-mullion-uefn.py --diagnose-last
python3 -m scripts.runtime.crash_diagnostics --state-dir "$HOME/Library/Application Support/UEFN MetalSharp" --json
```

Re-run D3D12/SM6 with Mullion GPU diagnostic logging enabled and a fresh shader cache:

```sh
python3 bin/run-mullion-uefn.py --reset-shader-cache --d3d12-diag --perf-profile fast
```

Inspect live and historical runs in the read-only local web UI:

```sh
python3 -m scripts.dashboard
```

## 2. Exit Code Reference

| Exit Code | Category | Meaning | Next Action |
| --- | --- | --- | --- |
| `0` | `clean_exit` / `known_wine_named_pipe_teardown` | Normal exit, or raw Wine `WindowsPlatformNamedPipe.cpp` teardown exit `3` during `CloseEditor()` automatically normalized to `0` | Safe to continue |
| `3` | `map_load_crash` / `uefn_fatal_exit` | Unreal abort or unhandled Windows exception (`EXCEPTION_ACCESS_VIOLATION`, `Fatal` error, or crash during `MAP LOAD` / `LogGarbage`) | Run `--diagnose-last`; check newest `CrashContext.runtime-xml` under `Saved/Crashes`; relaunch with `--reset-shader-cache --d3d12-diag --perf-profile fast` |
| `143` (legacy `241`) | `terminated_signal` | Process terminated by `SIGTERM` (`128 + 15 = 143`; older builds wrapped Python `-15` via unsigned 8-bit `256 - 15 = 241`) | Check whether launcher/user stopped a stall (e.g., PSO hitch storm or macOS 16 GiB memory pressure); review `launch-*.log` |
| `137` (`247`) | `terminated_signal` | Force-killed with `SIGKILL` (often macOS memory exhaustion / jetsam or external kill) | Close competing Wine/heavy macOS apps; ensure >= 6 GiB free disk space; lower load with `--preset battery-saver` or `--preset lite` |

## 3. Common Failure Modes

### Mullion `.metallib` / Shader Cache Corruption (`d3d12_failure`)
- **Symptoms:** `MTLBinaryArchiveDomain Code=3`, `Failed to write the pipeline archive`, or truncated `pipeline_400.metallib` errors in `launch-*.log`.
- **Fix:** Clear cached Mullion Metal archives before launch:
  ```sh
  python3 bin/run-mullion-uefn.py --reset-shader-cache
  ```

### D3D12/SM6 Map-Load Stalls, PSO Hitches, or GPU Timeouts
- **Symptoms:** `LogPSOHitching` warnings, 5.0s D3D12 Compute/3D `GPU timeout` messages, or crash during `MAP LOAD` while using `max-performance` (`--perf-profile aggressive`).
- **Fix:**
  1. Stick to the default `--perf-profile fast` (avoid `max-performance` / `aggressive` on complex maps).
  2. Capture GPU details with `--d3d12-diag` (`MULLION_LOG_ERRORS=1`, `MULLION_LOG_LEVEL=info`).
  3. Compare against DX11/SM5 (`--renderer d3d11`) to isolate a D3D12 shader/RHI issue from asset/project issues.

### Embedded CEF / `EpicWebHelper` Crashes (`cef_browser_crash`)
- **Symptoms:** `dxgi_shared_handle_manager`, `ImportSharedTexture`, `GPU process exited unexpectedly`, or `libcef` callstacks in `CrashContext.runtime-xml`.
- **Fix:** Ensure `r.CEFGPUAcceleration=0` remains set in `UnrealEditorFortnite/Engine.ini` (enforced by [`config/uefn-editor-defaults/UnrealEditorFortnite/Engine.ini`](../config/uefn-editor-defaults/UnrealEditorFortnite/Engine.ini)) and avoid heavy web panels during map loading.

### High Idle CPU or Competing Wine Processes
- **Symptoms:** High background CPU from Wine directory polling or stale Wine services blocking relaunch.
- **Fix:** Leave `--directory-poll-ms` at `500` (or `60000` for minimal idle CPU; `app/distribution.swift` also exposes **Fast (50ms)**, **Default (500ms)**, and **Low CPU (60s)**). `bin/run-mullion-uefn.py` clears stale Wine locks/processes belonging to the launcher profile automatically on launch.
