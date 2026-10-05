> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-sm6-fifo`

Variant: baseline SM6 candidate with
`VKD3D_SWAPCHAIN_PRESENT_MODE=FIFO` and `VKD3D_FRAME_RATE=30`.

The run selected D3D12 feature level 12_2 and shader model 6.6, loaded the UEFN
and Fortnite SM6 shader libraries, completed Verse VNI JIT work, and reached
engine initialization. It stopped making log progress after:

```text
LogValkyrieAccount: Verbose: Valkyrie Login EditorSubsystem Initializing
```

The exact process was PID 8106 and reported ARM64 code type. The bounded
`sample-01-post-login.txt` capture shows `RenderThread 0` executing the same
hot translated-code address pattern as the baseline and CEF-disabled runs,
while `RHIThread` and `OnlineAsyncTaskThreadMcp` wait. The process was stopped
through its owned launcher terminal and exited 130.

Conclusion: FIFO presentation and a 30 FPS cap do not clear or relocate the
repeatable RenderThread stall.
