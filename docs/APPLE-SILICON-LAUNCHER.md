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

Directory polling defaults to 500 ms to reduce background CPU. External file
changes can take about half a second to appear. The watcher can miss files
created and deleted between polls. Local tests detected 5–7 of 40 files that
existed for 60 ms at 500 ms and all 40 at 50 ms.
Persistent create, edit, rename, delete, burst changes and atomic saves passed
the short test. One longer run timed out waiting three seconds for a rename
notification.

For faster file detection, relaunch with `--directory-poll-ms 50` or clear
**Lower file watcher CPU (experimental)** in the Mac app before launching UEFN.
The app remembers your selection. The launcher checks both wineserver loader
paths, patches the pinned ARM64 Wine 6.0 code, verifies each replacement
signature, and rejects unknown runtime versions. `--check` verifies the
requested interval. Include `--directory-poll-ms 50` if you prepared the
shorter interval.

In the standalone Mac app, choose **DX12 / SM6** or **DX11 / SM5** from
**Renderer** before clicking **Launch UEFN**. The app remembers the choice.
The default is DX12 / SM6 for high-end rendering previews. On the command line,
use `--renderer d3d11` or `--renderer d3d12`. Each renderer uses its own
persistent Mullion shader cache.

A new Wine profile receives the editor settings captured
from UEFN 43.00. They include Low quality, 40% viewport resolution, a 60 FPS
editor cap, a 30 FPS game preference, VSync and Realtime Viewport off,
a single Unlit viewport, and custom keyboard shortcuts. The launcher keeps
existing settings folders so preferences saved in UEFN persist across launches.

On macOS 15 through 26, the launcher selects Mullion's Metal 3.2 shader path
and uses a separate persistent cache. On macOS 27 and later, Mullion selects
the Metal version automatically. The pinned Wine release has a macOS 15 minimum.

This is an experimental compatibility launcher. The original test used UEFN
42.30 on macOS 27.0. The macOS 15 through 26 configuration targets those
releases and still needs end-to-end testing on those operating systems.
Future Fortnite updates need their own verification. The `--prepare-only`
option initializes the runtime and preferences without opening the editor.

[MetalSharp Wine 6.0 release](https://github.com/metalsharp/MetalSharp-Wine/releases/tag/v6.0)

## Publish a standalone launcher release

The Developer ID DMG checks [the public release feed](https://github.com/elyager/uefn-for-macos-releases/releases/latest/download/appcast.xml) while the launcher runs. The DMG and its appcast are release assets in the [downloads repository](https://github.com/elyager/uefn-for-macos-releases/releases).

1. Increase both the visible version and `CFBundleVersion` for each release. Build the signed DMG with the project's Developer ID Application identity.

   ```sh
   UEFN_VERSION=0.1.10 UEFN_BUILD_NUMBER=11 \
     UEFN_SIGNING_IDENTITY='Developer ID Application: ERIK ELYAGER (5B5828RKLU)' \
     bash bin/build-metalsharp-dmg.sh
   ```

2. Submit the signed DMG with the active App Store Connect credentials in `asc`. After Apple reports `Accepted`, staple and validate the ticket.

   ```sh
   dmg=build/UEFN-for-Apple-Silicon-0.1.10-Developer-ID.dmg
   asc notarization submit --file "$dmg" --wait
   xcrun stapler staple "$dmg"
   xcrun stapler validate "$dmg"
   ```

   For [a named `notarytool` Keychain profile](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow), set `UEFN_NOTARY_PROFILE` to that profile's name in step 1. The build script then submits and staples the DMG.

3. Prepare the signed `appcast.xml` from the notarized DMG and your release notes. This uses the Sparkle private key stored in the Mac Keychain under the account `com.elyager.uefn-metalsharp`.

   ```sh
   bash bin/prepare-metalsharp-release.sh \
     build/UEFN-for-Apple-Silicon-0.1.10-Developer-ID.dmg release-notes.md
   ```

4. Run the printed command to upload both assets to a GitHub draft. Review the draft, then publish it as the latest release. Use the stable feed URL to verify that it serves the new appcast and that the appcast points to the versioned DMG.
