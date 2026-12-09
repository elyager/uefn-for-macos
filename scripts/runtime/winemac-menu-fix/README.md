# `winemac.drv` Menu Focus & Popup Region-Clipping Patch

Fixes two Unreal Engine Slate UI issues under MetalSharp Wine on macOS:

1. **Submenus closing all open menus (`cocoa_app.h`, `cocoa_app.m`, `cocoa_window.m`)**:
   Owned / `WS_EX_TOOLWINDOW` popups (Slate menus and submenus) have `excluded_by_cycle = TRUE` (`window.c`), causing `-[WineWindow canBecomeKeyWindow]` to return `NO`. When a key submenu orders out in `-[WineWindow doOrderOut]`, AppKit skips the parent menu and activates the main editor window, causing `FSlateMenuStack` to dismiss the entire menu stack. Transferring key focus to the previous visible, focusable `WineWindow` in `keyWindows` (or the parent window) before `[self orderOut:nil]` keeps focus on the parent menu.
2. **Unclipped black boxes & overlapping stale tooltips (`window.c`)**:
   Unreal reuses a single oversized Tooltip `SWindow` and clips it to the active tooltip rect via `SetWindowRgn`. `sync_window_region()` previously cleared the Cocoa window shape (`macdrv_set_window_shape(window, NULL, 0)`), relying on GDI `window_surface` clipping, which does not clip Direct3D/Mullion `CAMetalLayer` subviews (`MullionMetalView`). Converting `win_region` via `get_region_data()` and passing it to `macdrv_set_window_shape()` restores `contentView.layer.mask` (`CAShapeLayer`) clipping.

## Target

- **Upstream repository:** `https://github.com/metalsharp/MetalSharp-Wine.git`
- **Target commit:** `1d67b2fac5e023b78b241ff006fe30db9dec9638` (MetalSharp Wine `v14.0`, Wine 12.0-rc1 base)
- **Patch file:** [winemac-menu-focus-and-region.patch](winemac-menu-focus-and-region.patch)
- **Stock `winemac.so` SHA-256:** `2d3c469c349ded241c29ab65cdb9ef552ea2caf7e151ddfc1c684da46562fb60`
- **Patched `winemac.so` SHA-256:** `ca497ea557d01022c7a6b127919c458c8d18e8b7a94436276f6344e9d919858a`
