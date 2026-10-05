> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-sm6-diagnosis`

Variant: baseline preserved SM6 candidate using D3D12 feature level 12_2,
shader model 6.6, `VKD3D_CONFIG=nodxr`, and `-r.RayTracing=0`.

The run selected the Apple M3 D3D12 adapter, loaded the UEFN and Fortnite SM6
shader libraries, completed Verse VNI JIT work, and reached engine
initialization. It stopped making log progress after:

```text
LogValkyrieAccount: Verbose: Valkyrie Login EditorSubsystem Initializing
```

The exact process was PID 3236 and reported ARM64 code type. Bounded samples
`sample-01.txt` and `sample-02.txt` show `RenderThread 0` continuously
executing translated code while `RHIThread` and
`OnlineAsyncTaskThreadMcp` wait. The process was stopped through its owned
launcher terminal and exited 130.

Conclusion: the preserved candidate clears the original SM6 capability gate
and executes substantial native startup, but it does not produce a usable
editor.
