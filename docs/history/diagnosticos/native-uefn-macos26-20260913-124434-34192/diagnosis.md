> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# Controlled diagnosis

Candidate prefix: `/private/tmp/uefn-stack-trace`

This run used candidate-only FEX instrumentation to record the guest stack
when `RethrowGuestException` reconstructed `rip=0`. It did not modify the
installed prefix or installed CPU providers. UEFN reached
`LogGameFeatures: Initializing game features subsystem` before the original
guest exception was exposed.

The first guest stack value was:

```text
d3d12core.dll + 0x91ee7
```

The preserved `d3d12core.dll` symbol table maps that RVA into
`d3d12_resource_open_export_kmt + 0xf7`. Disassembly shows that it is the return
address immediately after this indirect call:

```text
180091ee0: callq *0x6b0(%r9)
180091ee7: testl %eax, %eax
```

The matching source statement is
`VK_CALL(vkGetMemoryWin32HandleKHR(device->vk_device, ...))` in
`libs/vkd3d/d3dkmt.c:118`. Because the reconstructed guest instruction pointer
is zero, the Vulkan procedure pointer loaded from `device->vk_procs + 0x6b0`
was null. Later stack values also mapped into `winevulkan.dll + 0x48898` and
`kernelbase.dll + 0xedd74`, but they are not a normal unwind chain and should
not be treated as ordered caller frames.

Runtime disassembly from the focused reproducer separately proves that
`Dispatch_36 + 0x5a0` is FEX's intentional `GuestSignal_SIGSEGV` trampoline,
not the source of the null call.

Conclusion: the current root boundary is an unguarded null
`vkGetMemoryWin32HandleKHR` call in VKD3D's shared-resource KMT export path.
The next narrow experiment is to skip that optional KMT export when the
procedure is unavailable and observe whether UEFN continues. The run was
stopped through its owned launcher terminal and exited 3 after crash handling
had begun.
