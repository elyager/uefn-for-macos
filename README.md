# UEFN on macOS

Run the Windows x64 **Unreal Editor for Fortnite (UEFN)** on Apple Silicon macOS using **MetalSharp Wine 6.0**, without requiring CrossOver.

## Execution Paths

| Mode | CPU / Wine Layer | Graphics Layer | Entrypoint |
| --- | --- | --- | --- |
| **Apple Silicon (default)** | MetalSharp Wine 6.0 ARM64 + FEX ARM64EC | D3D12 / SM6 (or `--renderer d3d11` SM5) -> Mullion -> Metal | [`bin/run-mullion-uefn.py`](bin/run-mullion-uefn.py) |
| **Rosetta 2 option** | MetalSharp x86_64 Wine -> Rosetta 2 | D3D12 -> Apple D3DMetal -> Metal | [`bin/run-mullion-uefn.py`](bin/run-mullion-uefn.py) `--rosetta` / [`bin/run-metalsharp-rosetta.sh`](bin/run-metalsharp-rosetta.sh) |

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/TECHNOLOGY-GLOSSARY.md](docs/TECHNOLOGY-GLOSSARY.md) for stack details, and [`scripts/runtime/lore-winsock/README.md`](scripts/runtime/lore-winsock/README.md) for the bundled Lore QUIC `ws2_32.dll` patch.

## Quick Start (CLI)

From the repository root:

```sh
# List detected Fortnite / UEFN installs or centralized session presets
python3 bin/run-mullion-uefn.py --list-installs
python3 bin/run-mullion-uefn.py --list-presets

# Prepare Wine, shader caches, and INI defaults without opening UEFN, then check
python3 bin/run-mullion-uefn.py --game "/path/to/Fortnite" --prepare-only
python3 bin/run-mullion-uefn.py --check

# Launch on Apple Silicon (D3D12 / SM6 default) or with an explicit preset / Rosetta
python3 bin/run-mullion-uefn.py
python3 bin/run-mullion-uefn.py --preset balanced --renderer d3d12
python3 bin/run-mullion-uefn.py --rosetta

# Diagnose the latest launch and Saved/Crashes XML without launching UEFN
python3 bin/run-mullion-uefn.py --diagnose-last
```

Default standalone state lives under `~/Library/Application Support/UEFN MetalSharp` (override with `--state-dir`). Explicit `--power-mode`, `--perf-profile`, or `--directory-poll-ms` flags override `--preset`.

## Performance & Battery Presets

[`scripts/runtime/presets.py`](scripts/runtime/presets.py) centralizes five presets shared by the CLI, the macOS `.app` launcher (`PWR` picker in [`app/distribution.swift`](app/distribution.swift)), and [`scripts/benchmark.py`](scripts/benchmark.py):

- `battery-saver` — `30 FPS`, `40%` render scale, Low (`sg.* 0`) scalability, background idle throttling (`t.IdleWhenNotForeground 1`)
- `lite` — `30 FPS`, `40%` render scale, Low (`sg.* 0`) scalability, active background (`t.IdleWhenNotForeground 0`) for MCP/multi-window workflows
- `balanced` — `45 FPS`, `60%` render scale, Medium scene (`sg.* 1`) with Low shadows (`sg.ShadowQuality 0`)
- `performance` — `60 FPS` INI editor defaults, P-core CPU QoS (`WINE_THREAD_QOS=2`), `fast` FEX profile
- `max-performance` — `60 FPS`, P-core QoS, `aggressive` FEX (`FEX_TSOENABLED=0`) + Mullion D3D12 parallel flags (macOS 27+)

See [docs/PERFORMANCE-AND-PRESETS.md](docs/PERFORMANCE-AND-PRESETS.md) for exact overrides, AC-power baselines, and repeatable unplugged benchmarking instructions.

## Diagnostics, Dashboard & Packaging

- **Crash & D3D12/SM6 triage:** Use `--diagnose-last`, `--reset-shader-cache`, or `--d3d12-diag`; see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for exit code meanings (`0`, `3`, `143`/`241`) and recovery steps.
- **Observatory dashboard:** Run `python3 -m scripts.dashboard` and open [127.0.0.1:8765](http://127.0.0.1:8765/) to inspect launch history, decision receipts, live CPU/memory, and redacted logs ([`tools/runtime-dashboard/README.md`](tools/runtime-dashboard/README.md)).
- **Benchmark harness:** Compare presets on isolated APFS profile clones (with `rusage` energy and macOS battery telemetry):
  ```sh
  python3 scripts/benchmark.py --presets battery-saver lite balanced performance --renderer d3d12
  ```
- **Standalone packages:** Build the shareable CLI zip with `python3 bin/package-apple-silicon.py` (see [docs/APPLE-SILICON-LAUNCHER.md](docs/APPLE-SILICON-LAUNCHER.md)) or the standalone `.app`/DMG with `./bin/build-metalsharp-dmg.sh`.

## Credits & Upstream Stack

This repository is an independent **integration layer, patch set, and macOS launcher**—it does not implement CPU emulation, Windows API translation, or Direct3D-to-Metal translation from scratch. The heavy lifting is done by upstream projects:

- **[MetalSharp-Wine](https://github.com/metalsharp/MetalSharp-Wine)** — Prebuilt macOS Wine runtime packaging **[Wine](https://github.com/wine-mirror/wine)**, **[FEX](https://github.com/FEX-Emu/FEX)** (ARM64EC x86-64 translation), and **[Mullion](https://github.com/dttdrv/mullion)** / **[DXMT](https://github.com/3Shain/dxmt)** (Direct3D-to-Metal translation).
- **[Apple Game Porting Toolkit](https://developer.apple.com/games/game-porting-toolkit) (D3DMetal) & Rosetta 2** — Optional x86-64/D3D12 execution path on macOS.
- **[Legendary](https://github.com/legendary-gl/legendary)** — Open-source Epic Games CLI used to authenticate and download the user's own Fortnite and UEFN builds.

**What this project adds:** UEFN-specific Wine compatibility patches (Lore QUIC `ws2_32.dll`, `winemac.drv` submenu focus/tooltip fix, `wineserver` FSEvents watcher, and runtime allocation/watcher fixes), D3D12/SM6 preflight and crash diagnostics, centralized power/performance presets, an APFS-isolated benchmark harness, an observatory dashboard, and the native macOS launcher/DMG packaging.

This project is independent and is not affiliated with Epic Games or MetalSharp.

## Disclaimer

This software is experimental and provided "as is", without warranty of any kind (see [LICENSE](LICENSE)). Use it at your own risk and keep backups of your UEFN projects.

Running UEFN on macOS via Wine, FEX, D3D12 translation layers, or third-party downloaders is not supported by Epic Games or Apple. You are solely responsible for complying with the Epic Games EULA/Terms of Service, Apple software licenses (including Game Porting Toolkit / D3DMetal if used), and any local laws. The author is not affiliated with Epic Games, Apple, or MetalSharp and accepts no liability for data loss, system issues, or account actions.

## Documentation & Tests

Start at [docs/README.md](docs/README.md) for active guides ([ARCHITECTURE.md](docs/ARCHITECTURE.md), [STATUS.md](docs/STATUS.md), [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md), [PERFORMANCE-AND-PRESETS.md](docs/PERFORMANCE-AND-PRESETS.md), [TECHNOLOGY-GLOSSARY.md](docs/TECHNOLOGY-GLOSSARY.md)), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for third-party licenses and notices, and [docs/history/README.md](docs/history/README.md) for archived Oct–Nov 2026 research reports.

This project is licensed under the [MIT License](LICENSE) (third-party components and Wine patches retain their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

```sh
python3 -m unittest discover -s tests
node --test tools/pillars-planner/model.test.mjs
```
