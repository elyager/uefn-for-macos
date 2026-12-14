# UEFN on macOS Documentation Index

Current documentation for running **Unreal Editor for Fortnite (UEFN)** on Apple Silicon macOS via MetalSharp Wine (`arm64`/`arm64ec` + FEX + Mullion D3D12/Metal, with an optional `--rosetta` path).

## Active Documentation

| Document | Purpose |
| --- | --- |
| [Repository Overview](../README.md) | Quick start CLI, standalone Mac app build, presets, and test commands |
| [Architecture](ARCHITECTURE.md) | Current execution stack, repository layout, runtime patches, and build scripts |
| [Project Status](STATUS.md) | Implemented capabilities, recorded AC benchmarks, and pending hardware checks |
| [Performance & Battery Presets](PERFORMANCE-AND-PRESETS.md) | Centralized presets (`battery-saver`, `lite`, `balanced`, `performance`, `max-performance`), tradeoffs, and benchmark usage |
| [Troubleshooting & Crash Diagnostics](TROUBLESHOOTING.md) | `--diagnose-last`, exit codes (`0`, `3`, `143`/`241`), D3D12/SM6 cache resets, and log inspection |
| [Technology Glossary](TECHNOLOGY-GLOSSARY.md) | Plain-language explanation of FEX, Rosetta, Wine, D3D12, Mullion, DXVK, and Lore networking |

## Standalone Launcher & Distribution Docs

> [!IMPORTANT]
> Packaging scripts copy [`APPLE-SILICON-LAUNCHER.md`](APPLE-SILICON-LAUNCHER.md) (`bin/package-apple-silicon.py`) and [`METALSHARP-DMG.txt`](METALSHARP-DMG.txt) (`bin/build-metalsharp-dmg.sh`) from these exact paths. Do not move or rename either file.

- [Apple Silicon Standalone Launcher](APPLE-SILICON-LAUNCHER.md) — Standalone launcher architecture, release zip layout, pinned MetalSharp Wine 6.0 SHA, and runtime flags
- [MetalSharp DMG Notes](METALSHARP-DMG.txt) — User-facing notes included in DMG installers

## Tools

- [MetalSharp Observatory Dashboard](../tools/runtime-dashboard/README.md) — Read-only local web dashboard (`python3 -m scripts.dashboard`) for run history, decisions, CPU/memory, and redacted logs
- [Pillars Planner](../tools/pillars-planner/README.md) — Local static tool for Fortnite Creative Pillars layout planning (`tools/pillars-planner/`)

## Historical Archive

- [Historical Docs Index](history/README.md) — Oct–Nov 2026 Madeira / VKD3D-Proton / FEX investigation reports, audits, experiments, plans, and Sep 2026 crash diagnostics
- [Historical ADR 0001](adr/0001-wine-arm64-fex-madeira.md) — Early Oct 2026 Wine ARM64 + FEX + Madeira decision (superseded by MetalSharp Wine 6.0 + Mullion)
