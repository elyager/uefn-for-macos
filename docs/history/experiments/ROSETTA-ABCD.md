> Registro histórico. Las rutas y comandos de experimentos retirados se conservan como referencias de lo que se hizo; sus artefactos se eliminan durante la limpieza del 3 de octubre de 2026. La selección vigente de Rosetta y Apple Silicon está en [la guía actual](../../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# Rosetta UEFN A/B/C/D experiment

This track compares isolated copies of the known-working Intel Sikarugir
wrapper. It does not replace or modify the separate ARM64/FEX work.

Hard requirements:

- Keep Rosetta 2 as the x86-64 translation layer.
- Keep the UEFN editor on D3D12. Do not enable a D3D11 editor fallback.
- Change only one runtime layer at a time.
- Preserve the original `.runtime/UEFN.app` as a rollback source.
- Do not clone or modify a prefix while its Wine or UEFN processes are running.
- A successful process exit is not proof of a usable editor or viewport.

## Experiment matrix

| Variant | Wine | D3DMetal | State |
| --- | --- | --- | --- |
| A | Sikarugir Wine 10.0 revision 6 | Current documented D3DMetal 3.0 bundle | Frozen baseline |
| B | New Wine candidate | Same as A | Not created |
| C | Same as A | New D3DMetal/GPTK candidate | Not created |
| D | Winning Wine candidate | Winning D3DMetal candidate | Not created |

## Step 1 — frozen baseline A

Completed on 2026-09-15 (America/Hermosillo), with UEFN and Wine closed.

- Source: `.runtime/UEFN.app`
- APFS clone: `.runtime/experiments/rosetta/A-baseline/UEFN.app`
- Wrapper: Sikarugir 1.0.15, x86-64
- Wine: `wine-10.0 (Sikarugir)`, x86-64
- Launch flags: `-d3d12 -nohighdpi`
- Graphics switches: `D3DMETAL=1`, `DXMT=0`, `DXVK=0`, `D9VK=0`
- Synchronization: `WINEMSYNC=1`, `WINEESYNC=0`
- Host: macOS 26.6.2 (25G83), Apple M3, 16 GB memory

The source and clone matched for the launcher, Wine binary/version, D3DMetal
bridge and D3D11/D3D12/DXGI DLLs, Wine registry files, and UEFN executable.
The private receipt is stored beside the clone as `baseline-manifest.json`.

This step did not launch UEFN, so it does not add new live editor, rendering,
performance, or workflow evidence.

A direct `wine --version` invocation from the cloned path, outside the wrapper,
did not return within 30 seconds. The two exact processes created by that check
were terminated. The source Wine binary had already reported its version under
Rosetta, and its hash matches the clone. Treat the cloned runtime itself as
unverified until it is exercised through the wrapper in a controlled baseline
run.

## Next gate

Variant C is the first upgrade experiment. Before creating it, identify the
exact newer D3DMetal/GPTK candidate, its source and license, its complete file
set, and the compatibility assumptions for this Sikarugir Wine build. Do not
change Wine in that variant.
