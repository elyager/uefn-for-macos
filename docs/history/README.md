# Historical Documentation Archive

This folder preserves Oct–Nov 2026 investigation logs, architecture findings, audits, experiments, plans, and Sep 2026 diagnostic snapshots. For current MetalSharp Wine 6.0 / Mullion / Rosetta behavior, start at [docs/README.md](../README.md) and [ARCHITECTURE.md](../ARCHITECTURE.md).

> [!NOTE]
> The original Spanish guide in [README-HISTORICO.md](README-HISTORICO.md) and linked reports retain their original Spanish prose and historical evidence references (many pointing to ephemeral local `/tmp`, `.runtime/`, or untracked `logs/` captures from those sessions).

## Chronological Milestones & Summaries

- [AUDITORIA-2026-10-02.md](AUDITORIA-2026-10-02.md) & [audits/2026-10-02-evidence.json](audits/2026-10-02-evidence.json) — Oct 2 audit separating real UEFN runs from CEF/probe experiments
- [RECUPERACION-2026-10-02.md](RECUPERACION-2026-10-02.md) — Oct 2 recovery and CEF UI bundle experiments
- [HALLAZGOS-ARQUITECTURA-2026-10-03.md](HALLAZGOS-ARQUITECTURA-2026-10-03.md) — Oct 3 runtime alternatives comparison (Sikarugir, CrossOver, native Wine + FEX)
- [LIMPIEZA-2026-10-03.md](LIMPIEZA-2026-10-03.md) — Oct 3 repository cleanup and `history/` reorganization notes
- [MADEIRA-2026-10-03.md](MADEIRA-2026-10-03.md) — Oct 3 Madeira D3D12/DXIL early evaluation
- [AVANCE-APPLE-SILICON-2026-10-04.md](AVANCE-APPLE-SILICON-2026-10-04.md) — Oct 4 FEX ARM64EC callback debugging and first Wine ARM64 + FEX + Madeira UI milestone
- [AVANCE-APPLE-SILICON-2026-10-22.md](AVANCE-APPLE-SILICON-2026-10-22.md) — Oct 22 CEF sharing/performance notes and hardware telemetry findings
- [AVANCE-APPLE-SILICON-2026-11-08.md](AVANCE-APPLE-SILICON-2026-11-08.md) — Nov 8 Madeira `bc_mips` texture mipmap fix
- [ESTADO-DEL-PROYECTO.md](ESTADO-DEL-PROYECTO.md) — Nov 9 snapshot: Madeira `NewMap` edit/save evidence and Rosetta 2 / UEFN 43.00 login note
- [VALIDACION-APPLE-SILICON.md](VALIDACION-APPLE-SILICON.md) — MinimalTest Apple Silicon validation log
- [PROJECT-STRUCTURE.md](PROJECT-STRUCTURE.md) — Earlier Oct/Nov repository tree snapshot (superseded by [ARCHITECTURE.md](../ARCHITECTURE.md))
- [opus5.5-findings.md](opus5.5-findings.md) — Investigation notes from historical runtime debugging

## Technical Deep Dives & Subdirectories

- [README-HISTORICO.md](README-HISTORICO.md) — Original Spanish index for early `history/` notes (`ANALISIS-SLATE-2026-10-03.md`, `COMPARACION-WINE-10-11-2026-10-03.md`, `DIAGNOSTICO-ESPERAS-2026-10-03.md`, `DIAGNOSTICO-SLATE-2026-10-03.md`, `METAL-RESTRICT-SHIM.md`, `RECONSTRUCCION-FEX-ARM64EC.md`, `RECONSTRUCCION-UEFN-SM6-VKD3D.md`, `TRANSLATION-TESTS.md`, `UEFN-SM6-VKD3D.md`)
- [experiments/ROSETTA-ABCD.md](experiments/ROSETTA-ABCD.md) — Early Rosetta A/B/C/D comparison experiment
- [plans/2026-09-14-uefn-launch-and-memory.md](plans/2026-09-14-uefn-launch-and-memory.md) — Sep 14 launch and memory optimization plan
- [diagnosticos/](diagnosticos/native-macos26-source-recovery-20260910/RESULTS.md) — Sep 2026 native macOS 26 crash and source recovery logs
