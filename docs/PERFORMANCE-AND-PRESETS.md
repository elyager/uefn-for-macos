# Performance & Battery Presets

This document defines the launcher's centralized performance and battery presets in [`scripts/runtime/presets.py`](../scripts/runtime/presets.py), their expected tradeoffs, and how to benchmark them on Apple Silicon.

## 1. Presets & Expected Tradeoffs

| Preset | `--power-mode` | `--perf-profile` | FPS Cap | Render Scale | Scalability (`sg.*`) | Background (`t.IdleWhenNotForeground`) | CPU QoS (`WINE_THREAD_QOS`) | Expected Tradeoff |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `battery-saver` | `battery` | `fast` | `30` | `40%` | `0` (Low; Lumen/VSM off) | Throttled (`1`) | Automatic (relaxed) | Lowest battery drain and heat for unplugged layout/Verse editing; 30 FPS cap and 40% viewport resolution. |
| `lite` | `lite` | `fast` | `30` | `40%` | `0` (Low; Lumen/VSM off) | Active (`0`) | Automatic (relaxed) | Same Low GPU draw as Battery Saver, but avoids idle throttling during MCP automation and multi-window workflows. |
| `balanced` | `balanced` | `fast` | `45` | `60%` | `1` scene / `0` shadows (Lumen/VSM off) | Throttled (`1`) | `2` (P-cores) on AC; relaxed on battery | Sharper viewport readability without shadow/Lumen cost; relaxes P-core QoS automatically when unplugged. |
| `performance` | `performance` | `fast` | `60` (INI) | INI default | INI default | Throttled (`1`) | `2` (P-cores) | Best baseline AC responsiveness using saved INI viewport settings without experimental aggressive FEX/D3D12 overrides. |
| `max-performance` | `performance` | `aggressive` | `60` (INI) | INI default | INI default | Throttled (`1`) | `2` (P-cores) | Enables `FEX_TSOENABLED=0`, `FEX_DISABLEL2CACHE=1`, and Mullion D3D12 parallel command/pipeline deferral on macOS 27+; highest throughput in supported workloads, lower stability margin on complex scenes. |

> [!NOTE]
> **Battery Saver bug fix:** Prior to this preset consolidation, `--power-mode battery` raised scalability to `sg.*Quality 1` (`sg.TextureQuality 2`) and `r.ScreenPercentage 75`, increasing GPU work above the `0` / `40%` editor defaults. `battery-saver` now uses Low (`0`) scalability and `40%` scale consistently.

### CLI & App Selection

- **Standalone Mac App (`UEFN for Apple Silicon.app`):** Select **Auto**, **Performance**, **Balanced**, **Battery Saver**, or **Lite** in the **PWR** picker (`app/distribution.swift`). **Auto** selects **Performance** on AC power and **Battery Saver** on battery.
- **CLI (`bin/run-mullion-uefn.py`):**
  ```sh
  python3 bin/run-mullion-uefn.py --list-presets
  python3 bin/run-mullion-uefn.py --preset battery-saver
  python3 bin/run-mullion-uefn.py --preset balanced --renderer d3d12
  ```
  Explicit `--power-mode`, `--perf-profile`, or `--directory-poll-ms` flags override the selected `--preset`.

## 2. Repeatable Benchmarking

Use [`scripts/benchmark.py`](../scripts/benchmark.py) to compare presets on an isolated APFS clone of your local profile (without mutating the live profile). It records `wall_to_init_s`, `wall_to_mcp_s`, `peak_phys_footprint_gib`, steady-state `editor_cpu_pct`, `rusage` billed energy deltas, `/usr/bin/metalperftrace` GPU/FPS metrics, and host battery drain (`pmset -g batt` + `AppleSmartBattery` `ioreg` telemetry), writing `report.json` and `comparison.md`.

```sh
# Unplug Mac to measure real battery drain across presets:
python3 scripts/benchmark.py \
  --presets battery-saver lite balanced performance \
  --renderer d3d12 \
  --workload viewport \
  --settle-s 60 \
  --tag laptop-presets
```

## 3. Recorded Baseline Measurements vs Pending Preset Benchmarks

### Previously Measured AC-Power Baselines (2026-12-08, Apple M3 16 GiB, macOS 27.2.1, UEFN 43.12, SmallTest)

The local benchmark logs in `logs/performance/2026-12-08-*` (private/gitignored) measured FEX/Mullion profile deltas on **AC Power**:

| Trial | Renderer | Profile | Engine Init (s) | Wall to Init (s) | Wall to MCP (s) | Steady Editor CPU (%) | Peak Footprint (GiB) | RHI Errors |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `phase1-ablation` (`default`) | `d3d11` | `fast` (stock defaults) | `65.06` | `67.13` | `81.36` | `229.2` | `13.857` | `0` |
| `phase1-ablation` (`fast`) | `d3d11` | `fast` | `63.68` | `65.37` | `80.26` | `214.1` | `13.640` | `0` |
| `phase1-ablation` (`aggressive`) | `d3d11` | `aggressive` | `58.77` | `59.82` | `75.73` | `189.9` | `13.630` | `0` |
| `phase3-final-dx11` (`v14-fsevents-dx11`) | `d3d11` | `aggressive` (FSEvents wine) | `47.73` | `55.11` | `67.23` | `89.1` | `14.453` | `0` |
| `phase3-final-dx11` (`v14-fsevents-dx11-warm`) | `d3d11` | `aggressive` (warm) | `43.29` | `44.47` | `54.30` | `88.6` | `14.522` | `0` |
| `phase3-final-dx12` (`v14-fsevents-dx12`) | `d3d12` | `aggressive` (FSEvents wine) | `55.62` | `62.42` | `74.32` | `89.9` | `14.266` | `0` |
| `phase3-final-dx12` (`v14-fsevents-dx12-warm`) | `d3d12` | `aggressive` (warm) | `51.12` | `51.96` | `64.84` | `92.1` | `14.880` | `0` |

### Partial AC-Power Preset Run (2026-12-19, Apple Silicon, macOS 27.2.1, UEFN 44.00, `d3d12`, `MetalSharp-Wine-14.0-fsevents.app`)

| Preset | Power Source | Engine Init (s) | Wall to MCP (s) | Steady Editor CPU (%) | Peak Footprint (GiB) | Avg System Load (W) | RHI Errors |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `battery-saver` | AC Power | `96.87` | `125.88` | `131.4` | `18.545` | `10.93` | `0` |
| `lite` | AC Power | `103.76` | `141.04` | `121.9` | `18.561` | `16.55` | `0` |

### Pending Hardware Measurements (`balanced` / `performance` & Unplugged Battery Drain)

> [!IMPORTANT]
> `balanced` and `performance` preset trials and **unplugged battery-power** runs for all 4 presets (`battery-saver`, `lite`, `balanced`, `performance`) remain **unmeasured on hardware** until `scripts/benchmark.py --presets ...` is executed end-to-end on a physical Apple Silicon Mac running on battery.
