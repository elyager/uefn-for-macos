# Architecture & Repository Structure

This repository packages and launches the Windows x64 build of **UEFN** on macOS using **MetalSharp Wine 6.0**, without requiring CrossOver.

## 1. Execution Paths

| Path | CPU / API Layer | Graphics Layer | Entrypoint |
| --- | --- | --- | --- |
| **Apple Silicon (default)** | MetalSharp Wine 6.0 ARM64 + FEX ARM64EC | D3D12 / SM6 (or `--renderer d3d11` SM5) -> Mullion -> Apple Metal | [`bin/run-mullion-uefn.py`](../bin/run-mullion-uefn.py) / [`app/distribution.swift`](../app/distribution.swift) |
| **Rosetta 2 option** | MetalSharp x86_64 Wine -> Rosetta 2 | D3D12 -> Apple D3DMetal -> Metal | [`bin/run-mullion-uefn.py`](../bin/run-mullion-uefn.py) `--rosetta` / [`bin/run-metalsharp-rosetta.sh`](../bin/run-metalsharp-rosetta.sh) |

See [TECHNOLOGY-GLOSSARY.md](TECHNOLOGY-GLOSSARY.md) for component background and [APPLE-SILICON-LAUNCHER.md](APPLE-SILICON-LAUNCHER.md) for standalone runtime pinning details.

## 2. Launch Flow

1. **Preflight & environment (`bin/run-mullion-uefn.py`):**
   - Resolves an existing Fortnite/UEFN install (`--game`, `--bottle`, or standalone `~/Library/Application Support/UEFN MetalSharp/Content/Fortnite`).
   - Prepares the pinned MetalSharp Wine 6.0 runtime bundle, validates Mullion shader caches (`validate_shader_cache`), and applies repository INI defaults (`config/uefn-editor-defaults/`).
   - Resolves `--preset` + explicit overrides via [`scripts/runtime/presets.py`](../scripts/runtime/presets.py).
   - Applies Wine allocation, directory-watcher, menu, and Lore QUIC `ws2_32.dll` patches.
2. **Process supervision & diagnostics (`bin/run-mullion-uefn.py`, `scripts/runtime/crash_diagnostics.py`):**
   - Runs the editor with `subprocess.Popen` (`_run_editor_process`), forwards `SIGTERM`/`SIGINT`, and normalizes signal returns to POSIX `128 + signal` (preventing signed `-15` wrapping to `241`).
   - Distinguishes harmless Wine `WindowsPlatformNamedPipe.cpp` teardown exit `3` during `CloseEditor()` (normalized to `0`) from genuine crashes, writing `<launch-log>.diagnosis.json` and `.diagnosis.txt`.
3. **Telemetry & observability (`scripts/runtime/telemetry.py`, `scripts/dashboard.py`):**
   - Records structured launch decisions (`launch-*.decisions.jsonl`) and post-exit diagnostics inspected by the read-only Observatory dashboard.

## 3. Repository Layout

| Directory / File | Contents |
| --- | --- |
| `bin/` | [`run-mullion-uefn.py`](../bin/run-mullion-uefn.py) (primary launcher), [`uefn-distribution.py`](../bin/uefn-distribution.py) (standalone `.app` setup/Epic download wrapper), [`package-apple-silicon.py`](../bin/package-apple-silicon.py), [`build-metalsharp-dmg.sh`](../bin/build-metalsharp-dmg.sh), [`metalsharp-dmg-layout.py`](../bin/metalsharp-dmg-layout.py), [`prepare-metalsharp-release.sh`](../bin/prepare-metalsharp-release.sh), [`metalsharp-sparkle.sh`](../bin/metalsharp-sparkle.sh), [`run-metalsharp-rosetta.sh`](../bin/run-metalsharp-rosetta.sh) |
| `app/` | Native macOS menu/status Swift app ([`distribution.swift`](../app/distribution.swift)), [`MetalSharp.icns`](../app/MetalSharp.icns), [`character.png`](../app/character.png), [`dmg-background.svg`](../app/dmg-background.svg) |
| `scripts/` | [`benchmark.py`](../scripts/benchmark.py) (isolated APFS benchmark harness + battery telemetry), [`dashboard.py`](../scripts/dashboard.py) (MetalSharp Observatory server), [`verify_fsevents_watcher.py`](../scripts/verify_fsevents_watcher.py) |
| `scripts/runtime/` | Shared runtime modules (`common.py`, `presets.py`, `crash_diagnostics.py`, `telemetry.py`, `epic_bottle.py`, `wine_allocation_fix.py`, `wine_watcher_fix.py`) plus `lore-winsock/`, `fsevents-watcher/`, and `winemac-menu-fix/` patches/binaries |
| `config/uefn-editor-defaults/` | Default editor INI files copied into the Wine prefix (`UnrealEditorFortnite/{Editor,EditorPerProjectUserSettings,Engine,Game,GameUserSettings}.ini`, `UnrealEngine/{EditorKeyBindings,EditorSettings}.ini`) |
| `tools/` | [`runtime-dashboard/`](../tools/runtime-dashboard/README.md) web UI assets and [`pillars-planner/`](../tools/pillars-planner/README.md) creative layout planner |
| `tests/` | `unittest` suite (`test_crash_diagnostics.py`, `test_presets_and_benchmark.py`, `test_mullion_distribution.py`, `test_dashboard.py`, `test_wine_watcher_fix.py`, `test_docs_links.py`) |
| `docs/` | Active documentation, packaged launcher assets ([`APPLE-SILICON-LAUNCHER.md`](APPLE-SILICON-LAUNCHER.md), [`METALSHARP-DMG.txt`](METALSHARP-DMG.txt)), historical [`adr/`](adr/0001-wine-arm64-fex-madeira.md), and [`history/`](history/README.md) archive |
