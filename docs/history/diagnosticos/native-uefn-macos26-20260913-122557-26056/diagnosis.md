> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-dispatcher-fix`

This SEH trace used the same candidate-only patched CPU provider as the prior
run. At the `LogGameFeatures: Initializing game features subsystem` boundary it
captured the same generated-dispatcher fault:

```text
pc=0x3043605a0 addr=0x0 x16=0 lr=0x304360394
frame_pc=0x6fffffa2905c frame_lr=0x6fffffa3bbcc
```

With the patch, FEX correctly reconstructed and delivered the guest exception:

```text
code=c0000005 addr=0 rip=0 info[0]=8 info[1]=0
```

The guest handlers continued searching, UEFN's crash-report path emitted
`Pipe/Read` and `Pipe/Crash`, and a secondary `c000001d` illegal instruction
appeared at anonymous translated/JIT address `0x7fe63a78c014`. A live `vmmap`
did not associate that secondary address with a file-backed module.

Later runtime disassembly proved that `Dispatch_36 + 0x5a0` is FEX's
intentional `GuestSignal_SIGSEGV` trampoline (`mov w1, #0x0; ldr x1, [x1]`),
not a dispatch through `x16`. The patch therefore corrects exception routing
and exposes the underlying guest execute-at-null crash. Guest-stack
instrumentation in the later
`logs/native-uefn-macos26-20260913-124434-34192/` trace localizes its caller to
`d3d12_resource_open_export_kmt` immediately after an indirect
`vkGetMemoryWin32HandleKHR` call. The run was stopped through its owned launcher
terminal and exited 130.
