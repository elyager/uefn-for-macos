# UEFN Apple Silicon test launcher

Use an Apple Silicon Mac with macOS 15 (Sequoia) or later, native Python 3.10 or later, and
your own Windows Fortnite installation with UEFN installed through Epic. The
folder you select must contain `FortniteGame/Binaries/Win64/UnrealEditorFortnite-Win64-Shipping.exe`.
Allow at least 8 GB of free space for downloading and preparing the Wine runtime
in addition to the space occupied by Fortnite and your projects.

1. Extract the ZIP. Open Terminal in the extracted `UEFN-Apple-Silicon` folder.
2. If you use CrossOver to get the files, install the Windows Epic Games
   Launcher in a bottle. Sign in and install both **Fortnite** and **Unreal
   Editor for Fortnite** from the Epic Library. Close Epic and any running
   UEFN editor. List the installed builds:

   ```sh
   python3 bin/run-mullion-uefn.py --list-installs
   ```

   If there is one complete install, the launcher can find it automatically
   on first launch. To select a bottle explicitly, or switch from a previously
   saved folder, run:

   ```sh
   python3 bin/run-mullion-uefn.py --bottle "Epic Games Store"
   ```

   For a bottle outside CrossOver's default folder, pass its full path to
   `--bottle`. If you already have a standalone copy of the Fortnite files,
   point the launcher at that folder instead:

   ```sh
   python3 bin/run-mullion-uefn.py --game "/path/to/Fortnite"
   ```

3. Sign in to Epic with your own account. Open or create a project in UEFN.
   On subsequent launches, run `python3 bin/run-mullion-uefn.py` from the same
   folder. The launcher remembers your source. Use `--bottle` or `--game` to change it.

To update, close UEFN and open the Epic Games Launcher for your saved bottle
(or specify the bottle with `--bottle`):

```sh
python3 bin/run-mullion-uefn.py --open-updater
```

Install available updates for Fortnite and UEFN in Epic, then quit Epic before
starting the editor. If the command cannot find the Epic shortcut, open it
from the bottle in CrossOver. You can also turn on
[Auto Update in Epic](https://www.epicgames.com/help/c-32735058/c-31292734/a12539006)
under **Library → … → Manage** when that option is available. Epic downloads
and applies the updates. The Apple
Silicon launcher reads the updated files in place, so there is no second
download or folder copy. Use `--list-installs` to verify the installed build.
To switch between builds that already exist on disk, select their bottle or
folder. This tool does not download arbitrary historical builds or manage
standalone Unreal Engine installations.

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
