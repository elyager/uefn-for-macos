> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-sm6-fifo`

`FEX_BLOCKJITNAMING=1` created `/private/tmp/perf-32.map`; FEX named it with
the Windows process ID rather than the macOS Wine PID. The editor again reached
`LogValkyrieAccount: Valkyrie Login EditorSubsystem Initializing`.

The bounded sample in `sample-01-post-login.txt` and a live `vmmap` placed the
dominant `RenderThread 0` addresses in native ARM64EC Wine `ntdll.dll`, not an
Unreal or VKD3D translated block. Offline DWARF resolution identified the hot
frames as `RtlLookupFunctionEntry_arm64`, `RtlVirtualUnwind2`,
`RtlVirtualUnwind2_arm64`, `LdrFindEntryForAddress`, `RtlIsEcCode`, and
`arm64ec_get_module_metadata`.

Conclusion: the observed one-core stall is an ARM64EC exception-unwind loop.
The run was stopped through its owned launcher terminal and exited 130.
