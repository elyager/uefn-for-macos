> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../../../README.md) y [el registro de limpieza](../../../LIMPIEZA-2026-10-03.md).

# macOS 26.6 source recovery — 2026-09-10

The source-recovery step did not produce a buildable matching native runtime.

## Verified findings

1. Reproduced the targeted native ntdll compilation from the previous attempt. The old helper initially failed because its extracted archive path had moved; pointing it to the retained candidate restored the actual source-compile reproduction.
2. Searched all 172 reachable commits in the public VKMT Git repository at `7275abf97769a052625586b93399739e5fdfb85d`. Object-path and content-history searches did not recover the MSync implementation or `wow64_pointer_conversion_params`. The repository contains MSync test reports, which are not the missing implementation.
3. Inspected the full, non-truncated MetalSharp source inventory at `918efe4f7365f6449a0cb292f313ff871c9b6604`, its dedicated `bundles` release, and its split-bundle packaging recipe. The current recipe packages a Wine 11.5 runtime from earlier local bundles; it does not establish a complete source tree matching the VKMT Wine 11.12 candidate. Those large runtime archives were not downloaded or executed.
4. Extracted the cached Wine 11.12 upstream archive into a new disposable tree. Normalized only the path prefixes in VKMT's base patch, then checked and applied it successfully. Each later patch was checked independently against this baseline, as the published patch README explicitly says they are not an ordered milestone series. All four later patch checks failed; `patch-check.json` records the actual errors. No conflicting patch was force-applied.

## Inputs and evidence

- Cached Wine archive SHA-256: `d3bc091192d985846c9f20065cc81f21331f01e22b736b131e3449e1306671bc`.
- Pinned VKMT source archive SHA-256: `404a12c87161599da27a4c00166c8e4270f81c47d125a467331b39026871cb75`.
- `uefn-macos26-rebuild-baseline.log`: reproduction using the previous macOS 26.5 compiler target on the macOS 26.6.2 host.
- `uefn-macos26-rebuild-target26.6.log`: explicit macOS 26.6 compiler target; see the recorded translation-unit results.
- `patch-check.json`: current follow-on patch checks against upstream Wine 11.12 plus the base VKMT patch.
- `maintainer-source-request.md`: prepared external request; not posted.

The targeted compile reuses the release's generated headers with `HAVE_PIPE2` disabled and its recorded native compile commands. It tests source completeness; it is not a fresh configure, link, or full-runtime rebuild. Existing runtime files, profiles, prefixes and launcher behavior were not changed.

## Next action

Request the complete matching Wine/FEX source inputs and patch order from the maintainer. After obtaining them, configure a clean macOS 26.6 build rather than reusing the macOS 27 generated headers. Qualify the native loader before proceeding to a fresh prefix, FEX guests, graphics or UEFN.

## Session learnings

- Source recovery requires both modified code and the matching base/patch sequence; the published base patch alone does not recreate the release snapshot.
- MSync acceptance reports in Git do not imply that the implementation is committed there.
- Preserve failed patch checks rather than forcing context matches across different Wine/provider revisions.
