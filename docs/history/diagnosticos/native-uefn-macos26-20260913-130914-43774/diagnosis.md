> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-kmt-guard`

This run enabled the new candidate-only MoltenVK diagnostic control with
`VKMT_MVK_LOG_LEVEL=3`. It confirmed that the effective environment recorded
`MVK_CONFIG_LOG_LEVEL=3` and captured MoltenVK output. Early startup emitted two
warnings that blending was enabled for `VK_FORMAT_R8_UINT`, which does not
support it.

The run was intentionally stopped for handoff before it reached the prior
compute-PSO failure boundary. It is not evidence for the cause of Vulkan result
`-3`. The next session should rerun the same command through that boundary and
capture the exact MoltenVK shader or Metal compiler error. The owned run exited
130, and no matching process remained afterward.
