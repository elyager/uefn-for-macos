# UEFN on Apple Silicon: performance analysis and 10x plan

Analysis date: 2026-12-08. Sources: the repo, its private `.runtime/` and `logs/`, the installed runtime at `~/Library/Application Support/UEFN MetalSharp`, the CrossOver preview sources (`~/projects/crossover-sources-preview-20261111`), and a web survey.

---

## 1. What the project is

A launcher and research workspace for running the **Windows x64 UEFN editor, unmodified**, on Apple Silicon Macs. The docs are mostly in Spanish. What ships today, v0.1.11, is a notarized Developer-ID DMG built from:

| Layer | Component |
| --- | --- |
| Launcher | [run-mullion-uefn.py](file:///Users/elyager/projects/uefn-for-macos/bin/run-mullion-uefn.py) (Python), wrapped by [distribution.swift](file:///Users/elyager/projects/uefn-for-macos/app/distribution.swift), with Sparkle updates |
| CPU | **FEX** (ARM64EC, `libarm64ecfex.dll`/`xtajit64.dll`) translates UEFN's x64 code. Wine itself runs natively on ARM64 |
| Windows API | **MetalSharp Wine 6.0** (Wine 11.20 ARM64), with these binary patches: the ntdll aligned-allocation fix ([wine_allocation_fix.py](file:///Users/elyager/projects/uefn-for-macos/scripts/runtime/wine_allocation_fix.py)), the wineserver directory-poll interval ([wine_watcher_fix.py](file:///Users/elyager/projects/uefn-for-macos/scripts/runtime/wine_watcher_fix.py)), and the Lore QUIC Winsock fix |
| Graphics | **Mullion** (DXMT fork with D3D12/SM6): D3D11 or D3D12 → Metal, with a persistent shader cache |
| Optional | `--rosetta`: x86_64 Wine + Apple D3DMetal under Rosetta 2 |

Abandoned paths that are still in the tree or docs: Madeira D3D12, VKD3D-Proton→MoltenVK, the Sikarugir wrapper, and the custom Wine 11.12 "native" profile. The working tree already deletes about 2,400 lines of that code (uncommitted). Working on the Mullion launcher is also uncommitted: `--perf-profile fast|aggressive`, `--env`, `--extra-arg`, and [scripts/benchmark.py](file:///Users/elyager/projects/uefn-for-macos/scripts/benchmark.py).

---

## 2. Where performance stands (measured)

Host: M3 (4P+4E), **16 GiB**, macOS 27.2.1. UEFN 43.12, SmallTest.

| Metric | Oct–Nov (custom Wine + Madeira D3D12) | **Dec 2 baseline (MetalSharp + Mullion DX11/SM5, warm caches)** |
| --- | --- | --- |
| Engine init (UEFN log) | 662–1,016 s | **60–65 s** (cold shader compile: **263 s**) |
| Project open | 94–117 s | **17 s** |
| CLI start → map ready | — | **121 s** |
| Viewport FPS (50% res, Low, Unlit) | unusable | **39 / 56** |
| GPU time per frame | — | **4.2–8.3 ms**, so the GPU is idle most of the frame |
| Slate tick p95 | — | 18–49 ms |
| Selection → UI p95 | minutes | **46–357 ms** |
| Editor CPU | — | ~135% of one core; wineserver 12–24% |
| Memory | 30–43 GiB | **14.2 GiB phys_footprint, but only 1.2–1.7 GiB resident**, so it is heavily compressed or swapped |
| Shader compile (cold) | — | **0.99 jobs/s** with 4–5 ShaderCompileWorkers |
| DDC speed test | — | **46 MB/s random read** (an M3 SSD natively reads GB/s); DDC maintenance scan took 20 s |

> [!IMPORTANT]
> The largest win has already happened: init went from about 1,000 s to about 65 s. "10x from here" has to be defined per metric. The warm engine init cannot reach 6 s, because that is faster than native Windows. Section 5 sets realistic targets.

### Bottleneck model (from the evidence)

1. **CPU-bound on translated code, not GPU-bound.** The GPU finishes a frame in 4–8 ms while the frame takes 18–25 ms. Older samples put 50–78% of GameThread time in FEX `WritePriorityMutex::lock_shared` (code-cache lock), per [ANALISIS-SLATE](file:///Users/elyager/projects/uefn-for-macos/docs/history/ANALISIS-SLATE-2026-10-03.md) and [DIAGNOSTICO-ESPERAS](file:///Users/elyager/projects/uefn-for-macos/docs/history/DIAGNOSTICO-ESPERAS-2026-10-03.md). Nobody has re-measured this on the current MetalSharp FEX build.
2. **Memory pressure.** A 14 GiB footprint on a 16 GiB Mac means constant compression and swapping. That probably explains most of the 357 ms latency spikes, and some of the 7.7 GB of disk reads during a session.
3. **Shader compilation under emulation.** Each ShaderCompileWorker is a separate x64 Wine process under FEX. Each pays process start-up, JIT warm-up and memory, and the compiler inside it (FXC or DXC) is itself emulated.
4. **File I/O through Wine and FEX.** Random reads run at 46 MB/s, the DDC filesystem scan takes 20 s, and the game folder is reached through a symlink chain into `.runtime/apple-silicon`.
5. **Background noise.** CEF/EpicWebHelper GPU processes, an MCP server the editor starts on port 8000, DDC maintenance, and 500 ms directory polling in wineserver.

### Checked and ruled out

- **msync is already on.** The live wineserver maps `/wine-msync-*`. Sync primitives are not the gap.
- **Hardware TSO support exists in the runtime.** The MetalSharp `wine` binary carries `com.apple.developer.cross-architecture-support`, and its FEX build contains `UnixLib::TryEnableHardwareTSO` and `SetHardwareTSOSupport`. The macOS SDK declares `thread_set_x86_64_compat()`. **Whether it actually engages at runtime is unverified.** This matters a lot (Phase 1).

### Benchmark hygiene problems found now

> [!WARNING]
> - **Orphaned Wine processes have been running for 6 days 18 hours:** wineserver (PID 28715), two `winedevice.exe` (132 and 86 CPU-minutes so far), and two `EpicWebHelper --type=gpu-process`. They are from the Dec 1 sessions. They steal CPU and RAM from every benchmark, including the `benchmark.py --tag phase1` run going right now.
> - The last default launch (Dec 3) logged **"CEF GPU acceleration enabled"**. `-nocefaccelpaint` is not enough, and `r.CEFGPUAcceleration=0` is not in [config/uefn-editor-defaults](file:///Users/elyager/projects/uefn-for-macos/config/uefn-editor-defaults).
> - Only 39 GiB of disk is free. Prefix clones are APFS clones, but a cold-cache test that copies the game folder would not fit.

---

## 3. References: what to borrow

| Project | What it is | Borrow |
| --- | --- | --- |
| **CrossOver preview** (Wine 11.21, DXMT, vkd3d 2.1, MoltenVK 1.2.10) | CodeWeavers' commercial Wine | **DXMT shared textures and keyed mutexes**: IOSurface `MTLSharedTextureHandle` → mach port → `bootstrap_register2`, stored in D3DKMT runtime data (`dxmt/src/d3d11/d3d11_texture_device.cpp:393-732`). This is what CEF needs for `CreateSharedHandle`. **`setShouldMaximizeConcurrentCompilation:YES`** and a SQLite-WAL shader cache plus `MTLBinaryArchive` (`dxmt/src/dxmt/dxmt_device.cpp:45-55`, `dxmt_shader_cache.cpp`). **GetResourceAllocationInfo1** alignment logic (`dxmt/src/d3d12/d3d12_device.cpp:1144-1201`). `MTLResidencySet` batching. macdrv `EnableAppNap=false`. CEF binary patch `CW HACK 23854` (`wine/dlls/ntdll/loader.c:2927`), which re-enables CEF command-line switches, a route to forcing `--disable-gpu`. Rosetta hacks (`emulate_xgetbv` 0xe7, `emulate_nop`, `ROSETTA_ADVERTISE_AVX`) for the Rosetta route only. **No FEX in this tree.** CrossOver's ARM64 preview (Jul 2026) uses its own FEX port and DXMT, with no D3DMetal. |
| **MetalSharp** (current runtime) | Open-source Mac launcher with ARM64+FEX and Rosetta lanes | It is open source. **Build it from source** instead of byte-patching a pinned ZIP. That gives control of the FEX version, compiler flags (`-O3`, LTO, `-mcpu=apple-m3`), and logging. |
| **Mullion** (dttdrv) | DXMT fork with D3D12 SM6.6/6.7 | Already in use. Its D3D12 knobs (`PARALLEL_COMMANDS`, `DEFER_PIPELINES`, `ICB_DEVICE_POOL`) are only switched on in the `fast` profile and never measured. |
| **Madeira** (willfaust) | iOS single-process Wine+FEX+DXMT, with D3D12 via Metal Shader Converter | Already abandoned here. It is iOS-oriented, so keep it as reference only. |
| **Apple GPTK 4 / D3DMetal** | Most complete D3D12/SM6, but x86_64-only | It is tied to Rosetta, and **general-purpose Rosetta ends after macOS 27**. Treat it as a compatibility control, not the future. |
| **FEX upstream** | x64→ARM64 JIT | Recent releases (2609/2610) reportedly add the persistent disk cache, a 1 GB cap, stale-cache cleanup and a hot-block cache. The MetalSharp FEX already has `DiskCache`. Track upstream code-cache locking fixes. |
| **Wine upstream 11.23+** | Reportedly native macOS ARM64 host | Long-term base to converge on (unverified). |
| **KosmicKrisp** (LunarG) | Conformant Vulkan 1.4 on Metal | Possible alternative D3D12 backend via vkd3d-proton. No UE5 data exists, so low priority. |
| **Cloud Windows GPU** (Shadow, AWS G5/G6 + Parsec) | Streaming | The only guaranteed order-of-magnitude option. Useful as a fallback and as a Windows reference box for DDC. |

Nobody has published working UEFN-on-Mac performance numbers. This project's Dec 2 numbers are, as far as I found, the best public-domain data point.

---

## 4. Things to cut

| Cut | Why | Effort |
| --- | --- | --- |
| Orphan Wine processes, plus a robust cleanup: process group, `wineserver -k` per prefix, a watchdog on launcher exit | They contaminate every measurement and waste RAM on a 16 GiB machine | Small |
| CEF GPU: ship `r.CEFGPUAcceleration=0` in editor defaults. Evaluate disabling or limiting the in-editor web views | GPU helper processes and shared-handle fallbacks | Small |
| DDC maintenance at startup (20 s file scan), and slow DDC paths through symlinks | Background I/O during init | Small |
| The editor's MCP server (`LogModelContextProtocol` on :8000), if a flag disables it | Unneeded work at startup | Small (verify the flag) |
| Per-launch launcher overhead: a `wine cmd /c echo %LOCALAPPDATA%` spawn, SHA-256 and `codesign --verify --strict` on every launch, `wineserver -k` then `-w` | Each step costs seconds under FEX. Cache the results in `launcher.json` and verify only on change | Small |
| Rosetta/D3DMetal route | It sunsets with macOS 28, doubles the test matrix, and does not help the ARM64 goal. Keep at most as a manual control | Medium |
| Madeira, native Wine 11.12, Sikarugir and VKD3D code paths | Already deleted in the working tree; commit it. Move about 20 Spanish history docs and the 4,970-line evidence JSON into an archive | Small |
| Wine directory **polling** (50/500 ms trade-off) | Replace it with FSEvents/kqueue in wineserver. CrossOver doesn't have this either; its `server/change.c` only uses inotify | Medium |
| The game folder inside `.runtime/apple-silicon` (68 GB), reached through symlinks | **Do not delete it.** It is the live Fortnite install. Move it to a stable path and drop the symlink chain | Small |

---

## 5. Targets (what "10x" can honestly mean)

| Metric | Now | Target | Factor | Main levers |
| --- | --- | --- | --- | --- |
| **First launch for a new user** (cold caches) | ~263 s init + 17 s open | **≤ 45 s** | **~6–10x** | Prewarmed FEX disk cache, Mullion cache and DDC; ARM64EC shader compiler |
| **Interaction latency p95** (selection → UI) | 357 ms worst | **≤ 40 ms** | **~9x** | Memory under ~9 GiB, hardware TSO, less FEX lock contention |
| Warm CLI start → map ready | 121 s | ≤ 40 s | ~3x | Launcher overhead, DDC and I/O, FEX cache, CEF/MCP cuts |
| Peak footprint | 14.2 GiB | ≤ 9 GiB | 1.6x | Fewer SCWs, FEX cache caps, 4K-page cost, CEF off |
| Viewport FPS (50%, Low) | 39–56 | locked 60, p95 frame ≤ 20 ms | ~1.3x | CPU-side wins above; D3D12 Mullion knobs |

The warm engine init has a ceiling. Native Windows UEFN takes about 20–40 s on comparable hardware, so expect about 2–3x there, not 10x.

---

## 6. Plan

```mermaid
flowchart LR
  P0["Phase 0: Measurement hygiene (1-2 days)"] --> P1["Phase 1: Config-only wins (1 week)"]
  P1 --> P2["Phase 2: Runtime engineering (3-6 weeks)"]
  P2 --> P3["Phase 3: Strategic bets (ongoing)"]
```

### Phase 0: Make measurements trustworthy (1–2 days)

1. Kill the orphans. Make the launcher and `benchmark.py` refuse to start if *any* wineserver or `*.exe` Wine process exists, and guarantee cleanup on exit or SIGINT.
2. Extend `benchmark.py`:
   - Separate **cold** runs (empty FEX, Mullion and DDC caches) from **warm** runs.
   - Do **3 repeats** and report the median.
   - Record the HW-TSO state, FEX version and cache sizes, the msync and 4K-page mode, free RAM at start, and swap-ins (`vm_stat` deltas).
3. Add a **CPU attribution capture** to each trial: `sample <pid> 10` or `xctrace` Time Profiler during the pan window. Bucket time by module: JIT code, `libarm64ecfex`/`xtajit64` (and `lock_shared` specifically), Wine `ntdll`, wineserver, Mullion, Metal, kernel. This tells you which of the levers below matters before building anything.
4. Add a **memory attribution capture** (`vmmap --summary` / `footprint`) at map-ready: heap vs FEX code cache vs Metal/IOSurface vs file-backed. Nobody knows today where the 14 GiB goes.

### Phase 1: Config-only wins, measured one at a time (≈1 week)

Each item is one A/B against the Phase 0 baseline.

| # | Experiment | Expected effect |
| --- | --- | --- |
| 1 | **Verify hardware TSO engages** (FEX log or debugger on `TryEnableHardwareTSO`; time an atomics micro-benchmark). If it is off, find out why: is the entitlement inherited by the preloader and 4K-page spawn? | If off and fixable, a large multithreaded CPU win (FEX software TSO is expensive). If on, `FEX_TSOENABLED=0` in `aggressive` is pointless; drop it |
| 2 | `fast` profile: FEX disk cache, multiblock, dynamic L1 cache, half-barrier TSO, Mullion logging off | Mostly helps cold and second launches. Bound the cache size |
| 3 | **ShaderCompileWorker tuning** in an Engine.ini override: `WorkerProcessPriority=0`, workers = 3–4 (P-cores), larger batch size | Better cold compile throughput, less RAM |
| 4 | `r.CEFGPUAcceleration=0` by default, plus the EpicWebHelper process count | RAM, CPU, fewer shared-handle failures |
| 5 | DDC: disable startup maintenance, Local DDC on a direct path (no symlink chain), try the Zen local server | Startup I/O. Re-check the speed test |
| 6 | D3D12/SM6 Mullion with its knobs **vs** D3D11/SM5, same workload | Pick the default renderer from data, not assumption |
| 7 | `WINE_THREAD_QOS=2`, App Nap off, `t.IdleWhenNotForeground=0` | Keeps the GameThread on P-cores |
| 8 | Memory: SCW count, FEX L2 cache off or capped, `WINE_4K_PAGES` impact (check RSS and footprint) | Goal ≤ 9 GiB, so the 16 GiB Mac stops swapping |
| 9 | Cut launcher overhead: cache `%LOCALAPPDATA%`, skip re-hashing and codesign checks when mtimes are unchanged | A few seconds per launch |

Promote the winners into the `default` profile. Keep `--env` for experiments.

### Phase 2: Runtime engineering (3–6 weeks)

1. **Build MetalSharp Wine and FEX from source** (reproducible), replacing the byte patches. Then:
   - upgrade FEX to the latest upstream;
   - turn on `-O3`/LTO/`-mcpu=apple-m3` for host code;
   - fold the allocation, poll and Winsock fixes in as real patches.
2. **Attack FEX `lock_shared` contention** if Phase 0 confirms it. Shared-lock cost on the lookup path usually comes from block-cache misses or invalidation storms (SMC). Options: per-thread lookup caches, prewarmed AOT/disk cache, `SMCChecks=mtrack`, fixing invalidation of UE's own pages. Upstream any fixes.
3. **Native shader compiler via ARM64EC.** DXC is open source. Build `dxcompiler.dll` as **ARM64EC**, so the x64 ShaderCompileWorker loads a native compiler. Then use `r.D3D.ForceDXC=1` so SM5 also goes through DXC instead of the closed x64 FXC. This could make cold shader compile several times faster. Highest-value research item for cold start.
4. **Cache prewarm command**, `--prepare-only --warm`: a headless editor pass that fills the FEX disk cache, Mullion cache and DDC for the user's own build. No Epic-derived data gets redistributed.
5. **FSEvents/kqueue directory watching** in wineserver, replacing polling.
6. **Mullion improvements borrowed from DXMT/CrossOver:**
   - `shouldMaximizeConcurrentCompilation`;
   - `MTLBinaryArchive` for PSOs;
   - `MTLResidencySet` batching;
   - **D3D12/D3D11 shared handles plus keyed mutex** using DXMT's `SharedResourceData` scheme, so CEF can use GPU paint safely or at least stop falling back.

### Phase 3: Strategic bets (ongoing)

- **Converge on upstream:** Wine 11.23+ native macOS ARM64 and CrossOver's ARM64 preview. Fewer private forks to maintain.
- **Hardware TSO via your own Developer ID entitlement** (`cross-architecture-support`), once you build your own runtime.
- **Retire the Rosetta route** before macOS 28 (2027).
- Evaluate **KosmicKrisp + vkd3d-proton** only if Mullion stalls on SM6 features.
- Keep a **cloud Windows GPU** option documented as a fallback, and as a reference box to produce a shared DDC for the same UEFN build.
- If testing on a 32 GiB Mac is possible, measure it once. It shows how much of the remaining latency is purely memory pressure.

---

## 7. Decisions needed

1. **Primary metric for "10x":** first launch (cold), interaction latency, or warm map-ready? This sets the order of Phase 1 and 2.
2. **Drop the Rosetta/D3DMetal route** from the product now, or keep it as a manual control?
3. **Own the runtime** (build MetalSharp Wine and FEX from source and sign with your entitlement) vs keep pinning upstream ZIPs? Phase 2 depends on this.
