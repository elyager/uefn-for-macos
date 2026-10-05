> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-sm6-fifo`

Variant: early diagnostic launch with `FEX_GDBSYMBOLS=1`.

No `/private/tmp/perf-<pid>.map` was created. This was a diagnostic-control
mistake, not evidence that FEX symbol maps are unavailable in the ARM64EC
provider. A later run established that `FEX_BLOCKJITNAMING=1` is the effective
control and creates the map using the Windows process ID.

The run was stopped through its owned launcher terminal and exited 130. See
`logs/native-uefn-macos26-20260913-115111-12176/diagnosis.md` for the corrected
symbol-map result.
