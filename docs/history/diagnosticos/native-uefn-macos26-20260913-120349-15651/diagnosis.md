> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-sm6-seh`

An SEH trace with the installed CPU provider reached the established Valkyrie
login boundary, then recorded one ARM64EC simulation fault:

```text
pc=0x3043605a0 addr=0x0 x16=0 lr=0x304360394
frame_pc=0x6fffffa2905c frame_lr=0x6fffffa3bbcc
```

The symbol map identifies `0x304360000` as `Dispatch_36`. Offline Wine DWARF
resolution identifies the native frame as `NtQueryPerformanceCounter` called
from `RtlQueryPerformanceCounter`. Wine dispatched `c0000005` at the native
dispatcher PC and then remained in the previously sampled ARM64EC unwind path.

Later runtime disassembly proved that `Dispatch_36 + 0x5a0` is `ldr x1, [x1]`,
preceded by `mov w1, #0x0`. This is FEX's intentional
`GuestSignal_SIGSEGV` trampoline in `Dispatcher.cpp`, not an accidental branch
through a null dispatcher target; the observed `x16=0` is not the target of
that instruction.

Conclusion: the stall begins because the local FEX native-stack workaround
does not rethrow this dispatcher-originated signal trampoline onto the guest
stack. The underlying guest exception is identified in the later
`logs/native-uefn-macos26-20260913-124434-34192/` trace. The run was stopped
through its owned launcher terminal and exited 130.
