# Third-Party Notices

This project is an independent launcher and tooling repository and is **not affiliated with, endorsed by, or sponsored by Epic Games or MetalSharp**.

## Bundled in the Standalone macOS App / DMG

When packaged via [`bin/build-metalsharp-dmg.sh`](bin/build-metalsharp-dmg.sh), the standalone `.app` bundle includes the following third-party components and copies their license texts into `Contents/Resources/`:

| Component | License | Included Notice |
| --- | --- | --- |
| **Python 3.11** (`Python.framework`) | PSF-2.0 | `Contents/Resources/Python License.txt` |
| **OpenSSL 3** (`libssl.3.dylib`, `libcrypto.3.dylib`) | Apache-2.0 | `Contents/Resources/OpenSSL License.txt` |
| **mpdecimal** (`libmpdec.4.dylib`) | BSD-2-Clause | `Contents/Resources/mpdecimal License.txt` |
| **XZ Utils** (`liblzma.5.dylib`) | 0BSD / Public Domain | `Contents/Resources/XZ License.txt` (when bundled) |
| **Wine / MetalSharp-Wine** (`ws2_32.dll`, modified for Lore QUIC) | LGPL-2.1-or-later | `Contents/Resources/Wine License.txt`, `Contents/Resources/Wine LGPL-2.1.txt`, and [`scripts/runtime/lore-winsock/`](scripts/runtime/lore-winsock/README.md) |
| **Sparkle** (`Sparkle.framework`, Developer ID builds) | MIT (with BSD/zlib subcomponents) | `Contents/Resources/Sparkle License.txt` |
| **PyInstaller** (bootloader in `uefn-tool`) | GPL-2.0-or-later with Bootloader Exception | Unmodified bootloader distributed under the PyInstaller Bootloader Exception |

### Wine `ws2_32.dll` Corresponding Source (LGPL-2.1-or-later)

[`scripts/runtime/lore-winsock/ws2_32.dll`](scripts/runtime/lore-winsock/README.md) is built from Wine as pinned by MetalSharp Wine 6.0 (commit `702b230e88d538a2fa77bc3541726fcd7ada8f74` mirrored at [elyager/MetalSharp-Wine](https://github.com/elyager/MetalSharp-Wine/tree/702b230e88d538a2fa77bc3541726fcd7ada8f74)) with [`scripts/runtime/lore-winsock/lore-udp-compat.patch`](scripts/runtime/lore-winsock/lore-udp-compat.patch) applied. See [`scripts/runtime/lore-winsock/README.md`](scripts/runtime/lore-winsock/README.md) for exact build steps, [`scripts/runtime/lore-winsock/LICENSE`](scripts/runtime/lore-winsock/LICENSE), and [`scripts/runtime/lore-winsock/COPYING.LIB`](scripts/runtime/lore-winsock/COPYING.LIB).

## Downloaded on Demand (Not Redistributed)

The launcher downloads these upstream releases directly to the user's machine on first use and verifies them by SHA-256:

- **MetalSharp Wine 6.0** ([releases](https://github.com/metalsharp/MetalSharp-Wine/releases/tag/v6.0)) — AGPL-3.0-or-later (build/glue), LGPL-2.1-or-later (Wine, Mullion/DXMT, VKD3D-Proton), MIT (FEX), Apache-2.0 (MoltenVK), and Apple D3DMetal (Apple proprietary terms). Local runtime patches in [`scripts/runtime/wine_allocation_fix.py`](scripts/runtime/wine_allocation_fix.py) and [`scripts/runtime/wine_watcher_fix.py`](scripts/runtime/wine_watcher_fix.py) are applied on the user's machine.
- **Legendary 0.21.1** ([releases](https://github.com/legendary-gl/legendary/releases/tag/0.21.1)) — GPL-3.0. Invoked as a separate CLI process to authenticate and download the user's own Fortnite and UEFN builds from Epic Games.

## Source-Only Patches & Offline Tooling

- **Wine `wineserver` FSEvents & `winemac.drv` patches** — [`scripts/runtime/fsevents-watcher/`](scripts/runtime/fsevents-watcher/README.md) and [`scripts/runtime/winemac-menu-fix/`](scripts/runtime/winemac-menu-fix/README.md) contain source patches against Wine (LGPL-2.1-or-later); no compiled binaries are redistributed.
- **Promo video tooling (`video/journey/`)** — Uses **Remotion** ([source-available license](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md): free for individuals, non-profits, and companies with up to 3 people; paid company license required for 4+ people) and **Kokoro-82M** (Apache-2.0).
