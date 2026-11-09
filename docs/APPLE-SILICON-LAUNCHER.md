# UEFN Apple Silicon test launcher

Use an Apple Silicon Mac with macOS 15 (Sequoia) or later, native Python 3.10 or later, and
your own Windows Fortnite installation with UEFN installed through Epic. The
folder you select must contain `FortniteGame/Binaries/Win64/UnrealEditorFortnite-Win64-Shipping.exe`.
Allow at least 8 GB of free space for downloading and preparing the Wine runtime
in addition to the space occupied by Fortnite and your projects.

1. Extract the ZIP. Open Terminal in the extracted `UEFN-Apple-Silicon` folder.
2. Close any running UEFN editor. Run the following command with your own
   Fortnite folder path.

   ```sh
   python3 bin/run-mullion-uefn.py --game "/path/to/Fortnite"
   ```

3. Sign in to Epic with your own account. Open or create a project in UEFN.
   On subsequent launches, run `python3 bin/run-mullion-uefn.py` from the same
   folder. The launcher remembers your Fortnite path. Use `--game` to change it.

The launcher downloads and verifies the official MetalSharp Wine 6.0 ARM64
archive on first use, then builds the Wine allocation fix locally. If you
already downloaded the official ZIP, pass its path with `--runtime-archive`.
The runtime, Wine prefix, logs, and persistent shader cache live under
`~/Library/Application Support/UEFN Apple Silicon`. The ZIP contains launcher
source and instructions. Each user supplies their own Fortnite files, project
files and Epic sign-in.

Every launch uses D3D12 through Mullion, a persistent shader cache, and the
tested launch flags. The launcher sets Realtime Viewport off for saved level
viewports and seeds the single- and four-pane layouts. It also sets Low
scalability, a saved resolution scale of 50%, a saved frame limit of 30 FPS,
and VSync off. The frame limit and resolution scale are preferences. UEFN can
apply separate viewport overrides.

On macOS 15 through 26, the launcher selects Mullion's Metal 3.2 shader path
and uses a separate persistent cache. On macOS 27 and later, Mullion selects
the Metal version automatically. Both use Direct3D 12. The pinned Wine
release has a macOS 15 minimum.

This is an experimental compatibility launcher. The original test used UEFN
42.30 on macOS 27.0. The macOS 15 through 26 configuration targets those
releases and still needs end-to-end testing on those operating systems.
Future Fortnite updates need their own verification. The `--prepare-only`
option initializes the runtime and preferences without opening the editor.

[MetalSharp Wine 6.0 release](https://github.com/metalsharp/MetalSharp-Wine/releases/tag/v6.0)
