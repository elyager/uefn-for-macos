# Native macOS FSEvents `wineserver` Directory-Change Patches

Replaces MetalSharp Wine's 50 ms recursive `change_poll_callback` polling fallback in `server/change.c` with an event-driven CoreServices `FSEvents` stream on a serial GCD queue waking `wineserver`'s `kqueue` loop over a non-blocking pipe.

- **Upstream repository:** `https://github.com/metalsharp/MetalSharp-Wine.git`

## Variants

| Target | `src/wine` Commit | `SERVER_PROTOCOL_VERSION` | Patch File | Staged `wineserver` SHA-256 |
|---|---|---|---|---|
| **MetalSharp Wine `v6.0`** (Wine 11.20 base) | `702b230e88d538a2fa77bc3541726fcd7ada8f74` | `965` | [fsevents-change-notify-v6.patch](fsevents-change-notify-v6.patch) | `e3bd33d3eb724196012ed97cc591d01e373ea84993d582ea8200b4d5e6434eae` |
| **MetalSharp Wine `v14.0`** (Wine 12.0-rc1 base) | `1d67b2fac5e023b78b241ff006fe30db9dec9638` | `995` | [fsevents-change-notify.patch](fsevents-change-notify.patch) | `91aa104434f62ee8123d68e37e17f595f854394d31267c2da6eee0046b7e0c8e` |

## Build Command

```bash
PATH="/opt/homebrew/opt/bison/bin:$PATH" MACOSX_DEPLOYMENT_TARGET=15.0 CC=/usr/bin/clang \
  /path/to/src/configure --enable-archs=none --without-x --without-wayland --disable-tests
PATH="/opt/homebrew/opt/bison/bin:$PATH" make -j8 server/wineserver
```
