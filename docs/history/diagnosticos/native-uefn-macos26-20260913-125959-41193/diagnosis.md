> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-kmt-guard`

This run combined the candidate-only FEX exception-handoff provider with a
VKD3D build that checks `vkGetMemoryWin32HandleKHR` before calling it from
`d3d12_resource_open_export_kmt`. The installed prefix and installed providers
were not modified.

UEFN passed the prior guest execute-at-null boundary, initialized Valkyrie,
registered game features, and initialized its transaction system. It then
failed three compute PSOs. VKD3D recorded shader hashes
`97dc00b104a7ae1b`, `1c1d54d72c30108b`, and `99f6f9ae55f7dc2c`; each Vulkan
pipeline creation returned `-3` (`VK_ERROR_INITIALIZATION_FAILED`). UEFN then
terminated at `PipelineStateCache.cpp:748` because shader compilation failures
are fatal.

The guard warning did not appear. This run proves that this candidate reached a
later boundary without repeating the prior null call, but does not prove that
the guarded branch executed or that the guard alone caused the different path.
No usable editor was verified. The owned run was stopped after the fatal error
and exited 130.
