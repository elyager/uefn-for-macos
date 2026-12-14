# UEFN on macOS Technology Glossary

> See [Docs Index](README.md) for current architecture, status, performance presets, and troubleshooting. Historical Oct–Nov 2026 research reports referenced below are archived under [`docs/history/`](history/README.md).

Running the Windows build of UEFN on an Apple Silicon Mac requires three things. **FEX or Rosetta** handles CPU instructions. **Wine** provides Windows APIs. A **D3D12 provider** maps graphics work to Apple’s **Metal**, including translating GPU shader programs. An editor launch exercises all three layers at once.

The likely spellings are **DXVK** (“DXBK”), **VKD3D-Proton** (“BKD3D Proton”), **MetalSharp** (“Metal Sharp”), **Direct3D** (“D three D”), and **ARM64EC** (“IRM64EC”). **DXBC** is another term you may have heard. DXVK is a graphics translation project. DXBC is a shader bytecode format.

## 1. The launch paths

| Route | CPU and Windows APIs | Graphics | Recorded evidence |
| --- | --- | --- | --- |
| **Apple Silicon research** | Windows x64 UEFN → FEX, with custom Wine 11.12 ARM64/ARM64EC | D3D12 → Madeira → Metal | Isolated UEFN 42.30 trials with the BC mip fix created and saved `NewMap`, then duplicated a spawn pad and verified its package on disk. The Nov. 9 report leaves reopening the edited map pending. |
| **Standalone Apple Silicon launcher** | MetalSharp Wine 6.0 ARM64 and its FEX build | D3D12 → Mullion → Metal | The launcher pins this route and persists a shader cache. The Lore networking fix has separate PS5 session evidence. The macOS 15–26 configuration still needs end-to-end coverage according to the launcher guide. |
| **Separate Rosetta option** | Intel MetalSharp Wine 6.0 / Wine 11.17 → Rosetta 2 | D3D12 → Apple D3DMetal → Metal | UEFN 43.00 selected D3D12 SM6 on Nov. 9. The recorded Epic login expired before a project opened. |
| **Historical Vulkan research** | ARM64 Wine and FEX | D3D12 → VKD3D-Proton → Vulkan → MoltenVK → Metal | Small probes and portions of editor startup worked. The historical notes record shader, shared-resource and UI failures. |
| **Historical wrapper and control** | Sikarugir wrapper, plus a separate CrossOver control, with Intel Wine on Rosetta | D3D12 → D3DMetal → Metal | The CrossOver control reached the project selector. Sikarugir hosted the separate Wine 10 vs. 11 comparison. |

The Apple Silicon architecture decision requires D3D12 and excludes Rosetta and CrossOver from that execution path. Game files can be reused from a bottle while a different Wine runtime executes them. The loaded modules, prefix, UEFN build and selected renderer identify which result applies. [Current architecture](ARCHITECTURE.md) · [Historical ADR](adr/0001-wine-arm64-fex-madeira.md) · [Research archive](history/ESTADO-DEL-PROYECTO.md) · [Standalone launcher](APPLE-SILICON-LAUNCHER.md) · [Repository overview](../README.md) · [Wine comparison](history/COMPARACION-WINE-10-11-2026-10-03.md)

## 2. CPU architecture and Windows compatibility

| Term | What it means here |
| --- | --- |
| **Apple Silicon** | Apple’s ARM-based system-on-chip family, including the M-series. The research notes include experiments on an M3. |
| **Host / guest** | macOS and its native components are the host. The Windows executable and its Windows-facing environment are the guest. Wine can cross that boundary inside a process. |
| **ISA** | Instruction set architecture. It defines the instructions a CPU understands. FEX and Rosetta translate across ISAs. |
| **x86 / i386 / x64 / AMD64 / x86_64** | x86 is the processor family and i386 usually labels a 32-bit build. x64, AMD64 and x86_64 describe the 64-bit ISA used by the Windows editor. AMD64 also applies to compatible Intel CPUs. |
| **ARM64 / AArch64** | Names for the 64-bit Arm architecture. An ARM64 process can contain a translator running guest x64 code. |
| **ABI** | Application binary interface. Compiled code must agree on details such as registers, stack layout, parameter passing and how to return from a call. |
| **ARM64EC** | Arm64 Emulation Compatible. This Windows ABI lets native Arm code coexist with x64 code in one process. The research D3D12 provider uses it so translated UEFN code can call it. |
| **ARM64X** | A Windows PE format with ARM64 and ARM64EC/x64-compatible views in one file. The bundled Lore Winsock DLL uses it. A universal macOS Mach-O uses a different mechanism. |
| **PE / COFF** | Windows Portable Executable and its related object format. The editor EXE and Windows DLLs use PE. Imports, exports, ordinals and exception metadata help establish which modules can call or load one another. |
| **Mach-O / universal binary** | macOS executable format. The launcher and Wine host modules use it. A universal Mach-O contains architecture-specific slices. A Wine host module may be Mach-O with a `.so` filename. |
| **DLL / dylib / Wine Unix module** | A DLL is a Windows-loadable library. A dylib is a macOS dynamic library. Wine can pair a Windows-facing DLL with a native host module that calls macOS. |
| **Wine / Win32 / Win64** | Wine implements Windows APIs for files, registry, windows, sockets and synchronization. The Win64 editor still calls APIs commonly called Win32, such as window and message functions. |
| **WoW64** | Windows-on-Windows architecture compatibility infrastructure. Wine’s hybrid loader and WoW64 code appear at the translation boundary. The UEFN executable is 64-bit. |
| **FEX / FEXCore** | FEX translates x86-family instructions to ARM64. Upstream targets Arm64 Linux. The project uses macOS-adapted builds integrated with Wine, with FEXCore providing the translation engine. |
| **`xtajit64.dll`** | The research runtime’s x64 emulation provider. The repo has a callback patch for one exact build. UEFN CPU samples also landed in a FEXCore mutex inside this DLL. |
| **JIT / translation cache** | The just-in-time compiler generates host instructions as guest code executes and caches them for reuse. This cache stores CPU code. The graphics shader cache stores GPU-related work. |
| **Rosetta 2** | Apple’s Intel macOS translation system. In the Rosetta route Wine is an Intel process running translated and provides the Windows environment. |
| **Prefix / bottle / wrapper** | A prefix is Wine’s Windows environment on disk, including `drive_c`, registry and user profile. A bottle is a managed prefix. A wrapper is the outer app bundle that starts Wine and may contain its prefix and runtime. |
| **`WINEPREFIX` / `WINEDLLOVERRIDES`** | The first selects the Windows environment. The second changes which DLLs Wine loads. In override syntax, “native” may mean an external Windows DLL regardless of CPU architecture. |
| **`wineserver`** | Wine’s companion process for Windows-style object state and process coordination. Isolated runners shut down their own server after a trial. |
| **`ntdll.dll` / `ntdll.so`** | Windows-facing NT services and their Wine host implementation. The research branch tested exceptions here. The standalone launcher applies its aligned allocation fix to the host module for the pinned build. |
| **`win32u` / `winemac` / User32** | Wine’s windowing stack, macOS driver and Windows-facing UI APIs. The Madeira port added host support for a real client surface, including for initially hidden windows. |
| **HWND / AppKit / CAMetalLayer** | An HWND is a Windows window handle. AppKit provides native macOS UI. CAMetalLayer supplies Metal drawables. The project investigated how the visible macOS window, Windows client surface and swapchain fit together. |
| **Callback / thunk / dispatcher** | A callback hands control to code supplied by a caller, such as a window procedure. A thunk adapts the call across ABIs or execution modes. A dispatcher routes control and restores execution state. |
| **RIP / RSP / RBP** | x64 instruction pointer, stack pointer, and a register often used as frame pointer. Nested callbacks could have the same return RIP and different RSP values. The FEX fix uses both to identify the correct frame and restore RBP. |
| **TLS / TEB / x18 / x28** | Thread-local storage keeps per-thread state. The Windows thread environment block stores thread metadata. The custom Wine/graphics build used x28 for TEB access. The Madeira rebuild reserved x18/x28 and checked the TLS adaptation. |
| **SEH / VEH / unwinding** | Structured Exception Handling, vectored exception handling and reconstruction of call frames after an exception. The project tested hybrid x64/ARM64EC unwinding and a guard for a handler that damaged the x64 stack. |
| **IME** | Input Method Editor. Wine logs showed an IME around a historical focus crash. Disabling IME reproduced the failure, helping narrow the investigation to the callback path. |
| **CrossOver / CodeWeavers** | Commercial Wine-based product. It supplied a historical control. The standalone launcher can also find game files installed in a bottle and run them with its own runtime. |
| **Sikarugir** | Wine wrapper and engine distribution for macOS used for earlier runs and the old shareable Rosetta wrapper. |
| **WineForge / VKMT-Wine** | WineForge contributed macOS Wine work to MetalSharp’s Intel build. VKMT-Wine is the older MetalSharp Wine project name found in the custom ARM64 research work. Legacy `VKMT_` settings can survive a backend change. |
| **Box64 / QEMU / Hangover** | Alternatives investigated. Box64 translates x64 code on Arm, QEMU offers CPU emulation, and Hangover integrates Wine with translators including FEX. The architecture notes record no validated replacement for this Mac runtime. |

[ARM64EC](https://learn.microsoft.com/en-us/windows/arm/arm64ec) · [ARM64X](https://learn.microsoft.com/en-us/windows/arm/arm64x-pe) · [Wine source](https://github.com/wine-mirror/wine) · [FEX upstream](https://github.com/FEX-Emu/FEX) · [Apple on Rosetta](https://support.apple.com/en-gb/guide/security/secebb113be1/web) · [FEX callback diagnosis](history/AVANCE-APPLE-SILICON-2026-10-04.md) · [Runtime alternatives](history/HALLAZGOS-ARQUITECTURA-2026-10-03.md)

## 3. Graphics APIs and translation projects

| Term | What it means here |
| --- | --- |
| **DirectX / Direct3D / D3D** | DirectX is Microsoft’s family of multimedia APIs. Direct3D is its 3D graphics API. UEFN calls Direct3D even when its GPU work ends up in Metal. |
| **D3D12 / D3D11 / D3D10 / D3D9** | Generations of Direct3D. D3D12 gives applications explicit control over queues, descriptors, resources and synchronization. The editor uses D3D12. Older APIs appear in other providers and compatibility tests. |
| **`d3d12.dll` / `d3d12core.dll` / `dxgi.dll`** | Windows entry points and implementation modules for graphics. Multiple providers ship the same names, so loaded paths and hashes matter when identifying a run. |
| **DXGI** | DirectX Graphics Infrastructure. It covers adapters, outputs and swapchains. Madeira reused a DXMT-derived DXGI factory. DXVK can also supply DXGI to a VKD3D-Proton stack. |
| **Metal** | Apple’s graphics and compute API. It exposes GPU devices, command buffers, resources, pipelines and presentation. The standalone launcher selects Metal 3.2 shaders on macOS 15–26 and lets Mullion select automatically on macOS 27 and later. |
| **Vulkan / WineVulkan** | Vulkan is Khronos’s explicit graphics and compute API. WineVulkan bridges Windows Vulkan calls to a host implementation. Vulkan sat between VKD3D-Proton and Metal in historical trials. |
| **MoltenVK** | Vulkan portability implementation over Metal. Its coverage of Vulkan features and limits determines what software above it can use. The historical shader path included SPIRV-Cross. |
| **VKD3D / VKD3D-Proton** | VKD3D is Wine’s D3D12-on-Vulkan project. VKD3D-Proton is a fork developed for Proton and used in the historical native UEFN experiments. The latter depended on MoltenVK to reach Metal. |
| **VKD3D-Proton-MacOS** | MetalSharp’s macOS adaptation with a customized MoltenVK stack. The MetalSharp 6.0 bundle contains this option alongside Mullion. Older versions and research configurations had different integration details. |
| **DXVK / DXVK-MacOS / D9VK** | DXVK translates earlier Direct3D APIs to Vulkan, and DXVK-MacOS adapts it for macOS. D9VK is the older D3D9 effort that merged into DXVK. DXVK can supply DXGI while VKD3D-Proton handles D3D12. |
| **Proton** | Valve’s Steam compatibility stack built around Wine and supporting projects. The UEFN experiments used VKD3D-Proton as a component, independent of Steam. |
| **DXMT** | Metal-based implementation of D3D10/11. Madeira reused a DXMT-derived bridge. The standalone launcher also uses the selector name `dxmt` when loading Mullion. |
| **Madeira** | Upstream Wine, FEX and Metal project oriented toward iOS. The repo adapted its D3D12 provider and DXMT-derived bridge to macOS. The BC mip fix and map-edit evidence belong to this research route. |
| **Mullion** | DXMT-derived implementation of D3D10/11/12 on Metal. The standalone launcher sets `GRAPHICS_BACKEND=dxmt` and points `DXMT_RUNTIME_DIR` to `lib/mullion`. UEFN receives `-d3d12`. |
| **D3DMetal / Game Porting Toolkit (GPTK)** | D3DMetal is Apple’s Direct3D translation component from its Windows-game evaluation environment. This repo selects it for Rosetta. GPTK is the broader Apple toolkit, which also includes shader conversion and porting workflows. |
| **MetalSharp / MetalSharp Wine** | The upstream project and runtime bundle supplying Wine, FEX where applicable and several selectable graphics implementations. Release 6.0 has ARM64 and Intel archives. The repo’s UEFN DMG uses that runtime. |
| **WineD3D / OpenGL / WineMetalGL** | WineD3D is Wine’s own Direct3D implementation. OpenGL is a separate graphics API. WineMetalGL is a Metal-based OpenGL implementation in the upstream bundle. |
| **MetalFX / DLSS / XeSS** | Apple, NVIDIA and Intel graphics reconstruction or upscaling technology families. MetalSharp documents MetalFX integrations. An early Madeira trial logged XeSS being disabled after adapter-ID queries failed. |
| **DXR / ray tracing** | DirectX Raytracing extends D3D12. The launchers use `-r.RayTracing=0` while retaining D3D12. Historical VKD3D trials used `nodxr` as well. |

[Microsoft D3D12](https://learn.microsoft.com/en-us/windows/win32/direct3d12/direct3d-12-graphics) · [Apple Metal](https://developer.apple.com/metal/) · [VKD3D-Proton](https://github.com/HansKristian-Work/vkd3d-proton) · [DXVK](https://github.com/doitsujin/dxvk) · [MoltenVK](https://github.com/KhronosGroup/MoltenVK) · [Proton](https://github.com/ValveSoftware/Proton) · [DXMT](https://github.com/3Shain/dxmt) · [Madeira trial](history/MADEIRA-2026-10-03.md) · [Mullion](https://github.com/dttdrv/mullion) · [MetalSharp Wine 6.0](https://github.com/metalsharp/MetalSharp-Wine/releases/tag/v6.0) · [Apple GPTK](https://developer.apple.com/games/game-porting-toolkit)

## 4. Shaders, GPU memory and presentation

| Term | What it means here |
| --- | --- |
| **Shader / compute shader** | A program executed on the GPU. Vertex and pixel shaders help draw frames. Compute shaders handle general GPU work such as transforming or copying scene data. Madeira logged conversion of actual UEFN compute shaders. |
| **HLSL / DXC / DXBC / DXIL** | HLSL is Microsoft’s shader language and DXC is its DirectX Shader Compiler. DXBC commonly means older tokenized shader bytecode. DXIL is the LLVM-based representation for Shader Model 6. The container’s `DXBC` signature can also appear around a DXIL payload. |
| **Shader Model / SM6 / SM6.6** | GPU program capability levels. SM6.6 adds features including certain 64-bit atomics and compute shader derivatives. The project tested individual operations and checked UEFN’s actual renderer log. |
| **Feature level / resource binding tier** | D3D device capabilities and limits on how resources can be bound. The tested Madeira provider reported FL12_0, SM6.6 and binding tier 2, three independent capability dimensions. |
| **SPIR-V / SPIRV-Cross / MSL** | SPIR-V is Vulkan’s shader intermediate representation. SPIRV-Cross can turn it into Metal Shading Language. The historical work replayed captured UEFN shaders to reproduce a generated MSL qualifier error. |
| **Metal Shader Converter / AIR / metallib** | Apple’s converter takes DXIL and produces Metal library output. AIR is a Metal intermediate representation. A metallib holds compiled shader functions used to create pipelines. Madeira’s direct path used the converter. |
| **Pipeline state object (PSO)** | Compiled state tying shaders to the rest of a GPU pipeline. Historical runs showed that device creation could succeed while later compute PSO creation failed. |
| **Shader cache / PSO cache / DDC** | A graphics backend can persist shader conversion or pipeline artifacts. Unreal’s Derived Data Cache stores generated asset data. Cache state matters when comparing launch times. Mullion uses separate caches for the two Metal shader selections. |
| **Descriptor / root signature / argument buffer** | Descriptors identify GPU resources. A D3D12 root signature declares how shaders access them. Metal argument buffers can hold corresponding resource references. |
| **Resource / heap / barrier** | A resource is a texture or buffer. A heap backs allocations. Barriers order accesses or transition resource state so later work sees the intended writes. |
| **Command queue / list / buffer / fence** | Commands are recorded and submitted to a GPU queue. Fences let later work or the CPU wait for progress. The project fixed probes that read results before an asynchronous fence completed. |
| **Swapchain / back buffer / drawable / Present** | A swapchain manages buffers for frames. The editor draws to a back buffer and requests display with Present. The Metal backend obtains a drawable. The project used visible color probes alongside API success checks. |
| **Frame latency / pacing / VSync** | Frame latency can include how much work queues ahead. Pacing is the regularity of displayed frames. VSync aligns presentation to refresh. The Madeira waitable-swapchain probe exercised signaling and readback. |
| **Readback / blit / clear** | Readback retrieves GPU data for CPU inspection, blit copies graphics data, and clear fills a target or region. Madeira passed a full-color clear probe and failed a separate three-band partial-clear probe. |
| **DXGI format / RGBA8 / RGB10** | Formats define pixel storage. RGBA8 uses eight bits per channel. The RGB10 probes exercised the higher-precision swapchain format family seen in the editor. |
| **BC1 / BC7 / mipmap** | BC1 and BC7 encode 4×4 pixel blocks. A mipmap is a smaller version of a texture. Even a 1×1 or 2×2 compressed mip occupies a full block in its linear buffer representation. |
| **Copyable footprint / pitch** | A footprint describes a texture subresource laid out in a linear buffer. Pitch is the byte stride between rows or slices. The candidate rounds BC footprints to whole blocks and clamps Metal’s texture copy to the logical mip edges while retaining the buffer pitches. |
| **Metal API Validation** | Apple’s checks for invalid Metal calls. It caught out-of-bounds mip copies even when bytes matched on readback. The corrected provider passed both validations. |
| **Shared resource / `CreateSharedHandle`** | Windows can share graphics resources using handles. CEF hit `E_NOTIMPL` attempting its shared-texture path. An experiment confirmed software browser painting while the editor still selected D3D12. |
| **LUID / HRESULT / `GetDeviceRemovedReason`** | A LUID can identify a graphics adapter locally. An HRESULT is an API result code. An early stub returned `E_NOTIMPL` for device status, which Unreal treated as a removed device. |
| **Typed 64-bit atomics / compute derivatives** | Atomics update shared GPU data indivisibly. Derivatives measure how a value changes across neighboring shader invocations. Small probes exercised SM6.6 features relevant to Unreal’s renderer. |

[Microsoft DXC](https://github.com/microsoft/DirectXShaderCompiler) · [SPIRV-Cross](https://github.com/KhronosGroup/SPIRV-Cross) · [Metal Shader Converter](https://developer.apple.com/metal/shader-converter/) · [Metal API Validation](https://developer.apple.com/documentation/xcode/validating-your-apps-metal-api-usage) · [Historical shader reconstruction](history/RECONSTRUCCION-UEFN-SM6-VKD3D.md) · [Madeira graphics tests](history/MADEIRA-2026-10-03.md) · [BC mip diagnosis](history/AVANCE-APPLE-SILICON-2026-11-08.md)

## 5. Unreal Editor, project files and Epic services

| Term | What it means here |
| --- | --- |
| **UEFN / Unreal Engine / Fortnite** | UEFN is Epic’s Unreal Editor for Fortnite. It uses Unreal Engine technology and its Windows installation shares the Fortnite directory. A native macOS build of the general Unreal Editor is a different product. |
| **Changelist (CL) / shipping build** | Epic’s CL identifies a build revision. The research notes pin UEFN 42.30 CL 58557680, while the newer Manager routes refer to 43.00 CL 59596594. Shipping EXEs and Engine DLLs have fewer debugging affordances than a developer build. |
| **RHI / D3D12RHI** | Rendering Hardware Interface, Unreal’s abstraction for graphics APIs. D3D12RHI is the backend used by this Windows editor. Its log confirms renderer selection and exposes failures in resource copies, pipeline creation and synchronization. |
| **Slate / CEF / Chromium** | Slate is Unreal’s native UI framework. Chromium Embedded Framework provides embedded web content. A window may contain Slate chrome, CEF content and a rendered viewport, each with its own update and presentation path. |
| **CEF accelerated paint / software paint** | Accelerated paint can pass GPU textures to the host app. Software paint delivers pixels through callbacks such as `OnPaint`. Setting `r.CEFGPUAcceleration=0` disabled CEF GPU acceleration in a recorded trial. The result still left UI and startup issues open. |
| **GameThread / RenderThread / RHI thread** | The GameThread handles game/editor work, the RenderThread builds rendering work, and RHI work submits backend commands. A thread sample is a snapshot of where each thread was at the time. |
| **Viewport / Realtime / Unlit** | The viewport displays the level. Realtime redraws continuously. Unlit displays surfaces without normal lighting. The shipped profile also includes Low quality, 40% viewport resolution and frame-rate preferences to reduce rendering work. |
| **Nanite / Lumen** | Unreal’s virtualized geometry and dynamic lighting/reflection systems. Shader capability probes touched primitives relevant to Nanite. The performance profile disabled Lumen features, and the small probes did not exercise full Nanite rendering. |
| **INI / CVar / ExecCmds** | Unreal uses INI files for layered configuration. Console variables control engine behavior. `-ExecCmds` sends commands on startup. The project checks effective log values because a requested setting can be ignored or overridden. |
| **`.uefnproject` / `.umap` / `.uasset`** | Project descriptor, Unreal level package and Unreal asset package. `SmallTest.uefnproject` contained `NewMap.umap` and its actor packages. |
| **World Partition / external actors** | World Partition organizes levels into streamable regions. Actors can have their own packages in `__ExternalActors__`. The duplicated spawn pad produced a new package while the map file’s hash stayed the same. |
| **SmallTest / MinimalTest / checkpoint** | Project names from the test history. SmallTest was recovered and used when MinimalTest could not be found. A checkpoint is the preserved project copy, including dependencies and actor packages, from a specific stage of an experiment. |
| **Epic Games Launcher / Legendary / manifest** | Epic’s launcher installs or updates the Windows content. The standalone app can use Legendary, a separate command-line Epic client, to authenticate and acquire content. Manifests describe builds and expected files. |
| **Paks / optional content / USD** | Unreal’s installation ships packaged content and optional files. The audit compared manifests, packs and OpenUSD-related files to distinguish expected installation differences from corruption. |
| **Epic sign-in / EOS** | Epic sign-in authorizes account-dependent operations. EOS means Epic Online Services. Launcher authentication and sign-in inside the running editor are separate checkpoints. |
| **Unreal Revision Control (URC) / bindings** | Epic’s revision control for UEFN projects. Bindings associate a project with Epic-side state. The initial map-edit validation defined persistence on disk and in the reopened editor separately from revision-control sync. |
| **Valkyrie / Connect to Platform / scratch transport** | Valkyrie is a UEFN subsystem seen in session and upload logs. Connect to Platform participates in launching a Fortnite test session. The Rosetta path sets `Valkyrie.SyncModule.EnableURCScratchTransport 1` for its session workflow. |
| **Lore / LoreFully / `lores://`** | The transport/backend vocabulary from the session investigation. The repo records a LoreFully remote-history operation and a temporary repository upload over the `lores://` transport after the Winsock patch. The user confirmed the test session on PS5. |
| **QUIC / UDP / Winsock** | QUIC is a secure transport built over UDP, the datagram protocol. Winsock is Windows’ sockets API. The project bundles a patched ARM64X `ws2_32.dll` so Lore can initialize its QUIC transport under the pinned Wine runtime. |
| **ECN / IPv4 / IPv6 / `IPV6_V6ONLY`** | ECN marks congestion in packets. IPv4 and IPv6 are IP address families. `IPV6_V6ONLY` concerns whether a socket is restricted to IPv6. The patch accepts the family-appropriate ECN options without marking ECN and answers false when the IPv6-only query returns `WSAEINVAL` on an IPv4 UDP socket. |

[Epic UEFN installation and platform requirements](https://dev.epicgames.com/documentation/fortnite/install-and-launch-fortnite-creative-and-unreal-editor-for-fortnite) · [UEFN viewport controls](https://dev.epicgames.com/documentation/en-us/fortnite/viewport-toolbar) · [Epic project edit evidence](history/ESTADO-DEL-PROYECTO.md) · [CEF and performance trials](history/AVANCE-APPLE-SILICON-2026-10-22.md) · [Install audit](history/AUDITORIA-2026-10-02.md) · [Lore Winsock patch and PS5 evidence](../scripts/runtime/lore-winsock/README.md) · [QUIC specification](https://www.rfc-editor.org/rfc/rfc9000.html)

## 6. Packaging, performance and verification

| Term | What it means here |
| --- | --- |
| **UEFN Manager / standalone launcher** | The Manager wraps the repo’s launch commands. The standalone app prepares a pinned runtime and can download, repair or select Windows game files. Both start the Windows editor through the chosen runtime. |
| **Swift / AppKit / Python / shell** | Swift and AppKit build the native Mac UI. Python implements runtime staging, integrity checks and distribution logic. Shell scripts provide launch and build entry points. |
| **PyInstaller / DMG / ZIP / app bundle** | PyInstaller bundles the Python tool and runtime for the standalone app. A DMG is a mountable Mac disk image, ZIP is an archive, and an app bundle is a macOS directory layout for an executable and its resources. |
| **Xcode / Clang / LLVM MinGW / Bison** | Xcode supplies Apple’s build tools. Clang compiles native host code. LLVM MinGW cross-compiles Windows PE binaries, including the ARM64X Winsock DLL. Bison generates parsers used in Wine’s build. |
| **Meson / Ninja / Make** | Meson configures builds and Ninja executes build rules, as in the historical VKD3D reconstruction. Make executes the Wine build rules in the Winsock recipe. |
| **Code signing / ad hoc signing / notarization** | Signing attaches an identity or integrity signature to code. Ad hoc signing has no Developer ID identity. Notarization is Apple’s separate distribution check. Different repo artifacts have different signing status. |
| **SHA-256 / pinning / provenance** | A SHA-256 hash identifies exact bytes. Pinning records the expected version, hash or commit. Provenance adds where the binary came from, how it was built and which loaded copy a test exercised. |
| **Snapshot / candidate / run receipt** | A snapshot records a specific runtime and files. A candidate is an isolated modified version. A run receipt records items such as launch arguments, paths, hashes, timestamps and exit status. A candidate can pass tests before it is installed. |
| **APFS clone / copy-on-write / symlink** | Clones initially share storage and diverge as files change. Symlinks still point to their targets after cloning. The research runner copied SmallTest into its clone after discovering the original prefix pointed outside itself. |
| **Operation lock / disk guard / timeout** | The lock coordinates operations on a shared environment. The guard stops work below a free-space threshold. The timeout bounds a test. A timeout-driven termination is a different outcome from a spontaneous crash. |
| **ESync / MSync / Mach semaphores** | Wine synchronization implementations or optimizations. ESync uses eventfd where supported. The Mac-focused MSync path uses Mach synchronization primitives. These settings affect how Windows-style waits are implemented. |
| **Mutex / contention / deadlock** | A mutex protects shared state. Contention means threads compete for it. Deadlock requires a dependency cycle or equivalent lack of progress. Samples in FEX’s shared-lock path identified a place to investigate without establishing the lock owner. |
| **Directory watcher / polling** | Wine reports Windows file-change events to the editor. The launcher defaults to a 500 ms polling interval to reduce background CPU. It can miss files that appear and disappear between polls. Select 50 ms for faster detection. |
| **Aligned allocation fix / virtual address space** | Memory mappings have alignment rules. The standalone launcher patches a calculation in one pinned ARM64 Wine host binary so an aligned start outside a candidate range is skipped safely. Virtual address reservations can be larger than physical memory use. |
| **Unified memory / RSS / physical footprint / swap** | Apple Silicon shares a memory pool between CPU and GPU. RSS measures resident pages, physical footprint tracks process memory impact under macOS accounting, and swap moves memory to disk. These figures answer different performance questions. |
| **LLDB / sample / vmmap / lipo** | LLDB inspects live execution and registers. `sample` records stack snapshots. `vmmap` shows mapped images and memory regions. `lipo` inspects Mach-O architecture slices. Together these help identify the running binary and where time or memory goes. |
| **Metal Performance Trace / HUD / validation** | Trace records CPU/GPU timing, HUD displays graphics counters, and API validation checks Metal calls. The historical Wine comparison used a trace. The BC mip regression used validation. |
| **Wine debug channels / Cocoa window probe / quiet logging** | Wine channels show events such as DLL loads. The Cocoa probe observes windows. Quiet logging was a separate Madeira candidate. Diagnostic overhead, window behavior and graphics correctness need separate measurements. |
| **Canary / smoke test / regression test** | A canary exercises a small representative behavior, a smoke test checks basic operation, and a regression test reproduces a known failure. The project has targeted tests for FEX callbacks, BC mips, watcher timing and launcher setup. |
| **Functional validation / editor usable** | The repo’s criterion is a live editor flow that opens the target project, makes an edit, saves it and shows that the edit persisted after reopening. A passing shader probe, a rendered window and a written actor package each cover only part of that flow. |

[Current architecture](ARCHITECTURE.md) · [Historical structure](history/PROJECT-STRUCTURE.md) · [Distribution launcher](../bin/run-mullion-uefn.py) · [DMG build](../bin/build-metalsharp-dmg.sh) · [Allocation fix](../scripts/runtime/wine_allocation_fix.py) · [Watcher fix](../scripts/runtime/wine_watcher_fix.py) · [Editor validation](history/VALIDACION-APPLE-SILICON.md)
