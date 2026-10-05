# FEX callback register preservation

This integration test exercises the installed ARM64EC/FEX provider with a real
x64 window callback. It requires an unlocked macOS graphical session, the
prepared Apple Silicon runtime, and Zig. It does not launch UEFN.

```sh
python3 tests/fex_callback/run.py --output /private/tmp/fex-callback-check
python3 tests/fex_callback/run.py --threaded --output /private/tmp/fex-callback-threaded
```

Use a new output directory for each run. The runner clones the Wine prefix,
stops only that prefix's test processes, and removes the clone. Results and the
executable remain in the output directory. Exit codes: 0 = pass, 1 = register or
stack-cookie mismatch, 2 = invalid run. A missing focus callback is not a pass.

The assembly callback assigns frame-specific values to all eight x64
nonvolatile integer registers before calling `DefWindowProcW`. Reentrant calls
share the return instruction but have distinct stacks. The test checks every
register and a stack cookie, then restores its caller using RSP even when RBP
is wrong. The default case needs only one window and `ShowWindow`, with IME
disabled. `--threaded` adds a second thread and repeated window transitions.

## Local Provider Correction

`scripts/runtime/fex_callback_fix.py` builds a candidate for the exact local
provider hash in `BASELINE_SHA256`. It does not install the result or support
other builds. Clang assembles the retained helpers; the builder checks the
baseline hash, original instructions, helper space, and absence of relocations.

```sh
python3 -m scripts.runtime.fex_callback_fix --source /path/to/original/xtajit64.dll --output /private/tmp/fex-candidate.dll
python3 tests/fex_callback/run.py --provider /private/tmp/fex-candidate.dll --output /private/tmp/fex-candidate-check
```

The customized provider originally matched pending native-call frames by RIP
alone. Nested callbacks at the same call site could therefore restore an outer
frame's RBP. The correction stores pre-return RSP at unused record offset 0x48
in both save paths, and requires both RIP and RSP to match for JIT push
deduplication and native-return restoration. Native return compares SP - 8
because the x64 return address has already been popped. Existing syscall and
callback-entry branches are unchanged.

The version-pinned correction changes four emitter instructions and adds 176
bytes in existing executable-section padding. PE section permissions, image
size, stack protection, and UEFN binaries are unchanged. A provider replacement
requires a matching manifest checksum and a rollback copy of both files.
