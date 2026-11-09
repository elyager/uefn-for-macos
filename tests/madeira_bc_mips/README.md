# Compressed mip regression

Windows x64 callers exercise the real ARM64EC Madeira provider through FEX.
The test checks BC1/BC7 footprints down to 1×1 with RGBA8 as a control, then
checks byte-for-byte BC7 and non-square BC1 upload/readback, including a partial
copy at a nonzero destination origin. Metal API validation runs in assert mode.

Requires the prepared Apple Silicon runtime, an idle editor, APFS, and an
LLVM-MinGW x86_64 compiler. Run with a new temporary output directory:

```sh
python3 tests/madeira_bc_mips/run.py --compiler /path/to/x86_64-w64-mingw32-clang --output /private/tmp/bc-mips-installed
python3 tests/madeira_bc_mips/run.py --compiler /path/to/x86_64-w64-mingw32-clang --provider .runtime/candidates/madeira-bc-mips-20261108/madeira_d3d12.dll --output /private/tmp/bc-mips-candidate
```

The runner holds the project operation lock, clones the prefix, replaces DLLs
only in that clone, stops its own cloned-prefix wineserver, and removes the
clone. Logs and result.json remain. Exit 0 means all three cases passed, 1 means
a regression failed, and 2 means the run was invalid. This does not launch UEFN
or prove that its UI is usable.

On 8 November 2026 the installed provider failed four compressed footprint
checks. The candidate passed all cases and the separate existing 95-check
canary. Candidate provenance and logs are private under .runtime/candidates/.
