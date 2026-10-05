> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

Title: Complete matching Wine source required to rebuild VKMT-1.0 for macOS 26.6

Could you publish the complete Wine source and ordered patch/build inputs matching VKMT-1.0, or identify the public repository containing them?

The release checksums verify and its native Mach-O files contain ARM64. On an ARM64 Mac running macOS 26.6.2, however, native `wine --version` fails loading `ntdll.so`: `_pipe2` is missing from libSystem, and the loader reports a macOS 27.0 build target.

I investigated a source rebuild with the native compiler targeting macOS 26.6, using the release's native ntdll compile commands and Wine's existing pipe/fcntl fallback. This is a targeted source-compilation check, not a successful configured or linked runtime build. Four translation units remain blocked:

- `msync.c`: source file missing.
- `loader.c`: `msync.h` missing.
- `virtual.c`: `struct wow64_pointer_conversion_params` lacks its definition.
- `socket.c`: `ntdll_wow64_guest_to_host_ptr` is undeclared; the visible alternative has a different signature.

The release snapshot `source/nested-source/Wine-14c236a84fdb` also omits build inputs including `configure`, `configure.ac`, `dlls/ntdll/Makefile.in` and `include/wine/unixlib.h`. I understand it is a modified-file set, so I also checked reconstruction from upstream Wine 11.12:

- At VKMT commit `7275abf97769a052625586b93399739e5fdfb85d`, the base `wine-11.12-vkmt.patch` passes `git apply --check` and applies after normalizing only its path prefixes.
- Checking each later published Wine patch independently against that baseline produces missing-file or context errors. In particular, the Java, no-TSO and WoW64 patches expect `dlls/wow64/memory.c`, which is absent from that baseline. I did not force-apply conflicts or assume these patches form a sequential series.
- None of the 172 reachable commits in the public VKMT repository supplied the missing MSync source paths or the pointer-conversion structure definition in my searches.

Please provide:

1. The full matching Wine tree, including MSync client/server sources, WoW64 memory mapping definitions, headers, Makefile inputs and provider integration.
2. The exact upstream base revision and patch order. `SOURCE-PROVENANCE.txt` names Wine `03cd2bd8f1435a174c295596e4f97d84fb0c8d78`, while the snapshot directory names `14c236a84fdb`; please clarify their relationship.
3. Matching FEX/provider source revisions, any local changes, and ARM64EC toolchain/CRT patches needed to reproduce the runtime.
4. The SDK/deployment-target settings for macOS 26.6, or confirmation that additional macOS 27 APIs make this target unsupported.

The intended build uses native ARM64 host binaries, no Rosetta or CrossOver runtime components, and the documented disabled hardware-TSO settings. No Windows/FEX/UEFN execution has been validated. I am asking for matching source inputs before attempting to qualify a macOS 26.6 runtime.
