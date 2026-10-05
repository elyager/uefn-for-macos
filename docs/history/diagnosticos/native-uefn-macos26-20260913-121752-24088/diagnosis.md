> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-dispatcher-fix`

This run used candidate-only CPU provider SHA-256
`861ba7a22713ae68b8e253a67c1e3dc36b75f79eefb261918b00cb4e70d84eb2`
and the preserved D3D12 SM6.6 provider. The CPU-provider patch routes generated
dispatcher faults through `RethrowGuestException` just like JIT-buffer faults.

The focused ARM64EC engine-loader reproducer passed before this launch. Full
UEFN reached `LogGameFeatures: Initializing game features subsystem`, then
stopped logging while using approximately 150 percent CPU. This differs from
the installed provider's one-core native-unwind loop, but it did not produce a
usable editor.

Conclusion: the provider patch changes the failure mode and passes the focused
reproducer, but is not a promotable runtime fix. The run was stopped through
its owned launcher terminal and exited 130.
