# Project structure

```text
uefn-for-macos/
├── README.md
├── app/
│   └── main.swift
├── bin/
│   ├── build-app.sh
│   ├── build-native-runtime.sh
│   ├── check-dependencies.sh
│   ├── check-native-runtime.sh
│   ├── install-uefn.sh
│   ├── repair-uefn.sh
│   ├── run-native-uefn.sh
│   ├── run-uefn.sh
│   ├── setup-uefn.sh
│   ├── smoke-native-runtime.sh
│   └── test-translation.sh
├── config/
│   ├── native-runtime-versions.json
│   ├── translation-suite.json
│   └── uefn-runtime.json
├── docs/
│   ├── ESTADO-DEL-PROYECTO.md
│   ├── PROJECT-STRUCTURE.md
│   └── plans/
│       └── 2026-09-14-uefn-launch-and-memory.md
├── native/
│   ├── arm64ec-unwind/
│   │   ├── dll_loader.c
│   │   ├── fbx_loader.c
│   │   ├── kernel32.def
│   │   ├── ntdll.def
│   │   └── repro.c
│   ├── macos26/
│   │   ├── docs/
│   │   │   ├── METAL-RESTRICT-SHIM.md
│   │   │   └── UEFN-SM6-VKD3D.md
│   │   ├── manifests/
│   │   │   └── uefn-sm6-vkd3d-manifest.json
│   │   ├── patches/
│   │   │   ├── dxvk-moltenvk-compat.patch
│   │   │   ├── fex-arm64ec-conditional-suspend.patch
│   │   │   ├── fex-arm64ec-dispatcher-exception.patch
│   │   │   ├── moltenvk-compute-derivative.patch
│   │   │   ├── spirv-cross-compute-derivative.patch
│   │   │   ├── spirv-cross-msl-array-restrict.patch
│   │   │   ├── vkd3d-proton-null-kmt-export-guard.patch
│   │   │   ├── vkd3d-proton-shared-handle-guard.patch
│   │   │   ├── vkd3d-proton-uefn-sm6.patch
│   │   │   ├── vkd3d-proton-uefn-tls-callers.patch
│   │   │   ├── wine-arm64ec-suspend-context.patch
│   │   │   ├── wine-steam-wait-poll-scope.patch
│   │   │   └── wine-sync-startup-config.patch
│   │   ├── probes/
│   │   │   ├── cacheline_probe.c
│   │   │   ├── d3d12_probe.c
│   │   │   ├── metal-array-restrict-test.m
│   │   │   ├── metal-bracket-depth-test.m
│   │   │   ├── metal_sm66_primitives_probe.m
│   │   │   ├── metal_spirv_derivative_probe.m
│   │   │   ├── moltenvk_compute_derivative_probe.c
│   │   │   ├── sm66_capability_probe.c
│   │   │   ├── uefn-shared-handle-test.cpp
│   │   │   ├── uefn-swapchain-test.cpp
│   │   │   ├── uefn-window-probe.m
│   │   │   ├── wine-sync-config-test.c
│   │   │   └── wine-wait-scope-test.c
│   │   └── shims/
│   │       ├── cef-once-bridge-test.cpp
│   │       ├── cef-once-bridge.c
│   │       ├── metal-array-restrict-shim.m
│   │       ├── ntdll-exec-retry-test.cpp
│   │       ├── ntdll-exec-retry.c
│   │       └── pipe2_compat.c
│   └── translation-tests/
│       ├── README.md
│       ├── compute.hlsl
│       ├── cpu.c
│       ├── dxmt.cpp
│       ├── gpu.cpp
│       └── suspend.c
├── scripts/
│   ├── __init__.py
│   ├── candidates/
│   │   ├── __init__.py
│   │   ├── build-metal-restrict-shim.sh
│   │   ├── build-uefn-dxgi.sh
│   │   ├── build-uefn-exec-retry.sh
│   │   ├── build-uefn-window-probe.sh
│   │   ├── build_wine_sync_config.py
│   │   ├── build_wine_wait_scope.py
│   │   ├── cef_once_bridge.py
│   │   ├── patch_uefn_cef_software_paint.py
│   │   ├── patch_uefn_cef_swiftshader.py
│   │   ├── probe-sm66-derivative-candidate.sh
│   │   ├── rebuild-uefn-sm6-vkd3d.sh
│   │   ├── replace_wine_suspend_function.py
│   │   ├── run_uefn_startup_candidate.py
│   │   ├── run_uefn_sync_config_candidate.py
│   │   ├── sm66_derivative_candidate.py
│   │   ├── test_wine_sync_config.py
│   │   └── uefn_sm6_vkd3d.py
│   ├── reproducers/
│   │   ├── __init__.py
│   │   ├── arm64ec_unwind_repro.py
│   │   └── repro-arm64ec-unwind.sh
│   ├── runtime/
│   │   ├── __init__.py
│   │   ├── macos26_builder.py
│   │   ├── macos26_smoke.py
│   │   ├── native_uefn.py
│   │   ├── native_versions.py
│   │   └── runtime.py
│   └── translation/
│       ├── __init__.py
│       ├── probe-sm66-gate.sh
│       ├── sm66_probe.py
│       └── translation_suite.py
├── tests/
│   ├── test_arm64ec_unwind_repro.py
│   ├── test_macos26_builder.py
│   ├── test_native_uefn.py
│   ├── test_native_versions.py
│   ├── test_run_uefn_sync_config_candidate.py
│   ├── test_runtime.py
│   ├── test_sm66_derivative_candidate.py
│   ├── test_sm66_probe.py
│   ├── test_translation_suite.py
│   └── test_uefn_sm6_vkd3d.py
├── build/                 # Generated, ignored
├── logs/                  # Generated, ignored
├── .runtime/              # Generated/private, ignored
└── *.sh                   # Temporary root compatibility wrappers
```
