> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# Reconstrucción reproducible de FEX y ARM64EC

## Resultado

Ya no hace falta montar una unidad externa ni aportar archivos privados para continuar el diagnóstico local. Se reconstruyeron un árbol completo de FEX, un toolchain ARM64EC adaptado y un par de proveedores seleccionable de forma aislada.

Este resultado es una reconstrucción nueva y auditable. No es una recuperación bit a bit del historial privado con el que se compilaron los proveedores instalados: los commits anunciados `a4128f01913d...` y `f30858e...` no están disponibles en el repositorio público. La equivalencia demostrada es de contrato y comportamiento en el reproductor controlado, no de identidad binaria.

## Entradas completas

- FEX completo, con submódulos: `.runtime/build-inputs/FEX-2607-vkmt-reconstructed-baseline`
- Base pública: `FEX-2607`, commit `1cc4b93e7a71c883ec021b71359f136394dc1f3c`
- Revisión reconstruida: `8307affb280f14aac76a8876838ce3979ccb2b8f más el cambio local de asignación de registros descrito abajo`
- Versión incrustada por ambos proveedores: `FEX-2607-10-g8307aff`
- Toolchain adaptado: `.runtime/build-inputs/vkmt-reconstruction/toolchains/llvm-mingw-20260616-ucrt-macos-universal`
- Archivo llvm-mingw original: `.runtime/build-inputs/llvm-mingw-20260616-ucrt-macos-universal.tar.xz`
- SHA-256 del archivo original: `2cab02a2e964bd4aae981150a45985d07c657cfa8d244959eb9e2dcc5eedd7b1`
- Clang: 22.1.8, LLVM `ca7933e47d3a3451d81e72ac174dcb5aa28b59d1`
- mingw-w64: `d999af62247693a8b5b25a98d67316c8bb2dcd37`

El CRT de mingw-w64, winpthreads, libunwind, libc++abi y libc++ fueron recompilados para `aarch64-w64-mingw32` y `arm64ec-w64-mingw32` con `-ffixed-x18 -ffixed-x28`. Las bibliotecas originales se conservan en los directorios `lib-backup-stock` de cada target.

## Proveedores seleccionados

| Archivo | Formato verificado | SHA-256 |
| --- | --- | --- |
| `candidate/providers/xtajit.dll` | COFF-ARM64 | `15960dd6443fe6b47e9d09d45d7a8502ff063a542b6b300201fdbc9e58c3d153` |
| `candidate/providers/xtajit64.dll` | COFF-ARM64EC | `4d148cb181bf97bfde6a91ba1dcd7940d0c8d5b40b0ef17ec5a9afff81724a68` |

Las listas de exportaciones coinciden con los proveedores instalados: 28 símbolos WoW64 y 22 símbolos ARM64EC. El manifiesto legible por máquina está en `candidate/manifest.json`.

## Compatibilidad reconstruida

La reconstrucción integra la superposición de fuentes publicada por VKMT sobre FEX-2607 y conserva cada incorporación en un commit independiente. Además, restituye las definiciones y exportaciones necesarias, selecciona el `ranlib` del target, evita llamadas de asignación exclusivas de Linux y corrige dos clases diferentes de acceso al TEB:

1. Los accesos ARM64 enlazados que todavía usan `[x18]` se reescriben a `[x28]` después del enlace.
2. El emisor JIT ARM64EC ahora genera la carga dinámica del área CPU a través de `x28`. Usar `x18` aquí produjo exactamente la lectura nula en `0x1788` observada antes de alcanzar el DLL del motor.

El segundo punto no podía corregirse con el parche posterior al enlace porque la instrucción defectuosa se generaba durante la ejecución.

## Selección y prueba aisladas

El reproductor acepta `--cpu-provider-dir`. Crea un clon APFS temporal del prefix, instala allí los dos candidatos, enlaza los archivos de Fortnite existentes y elimina el clon al terminar. Los proveedores del prefix instalado no se sobrescriben.

Comando ejecutado:

```sh
cd /Users/elyager/projects/uefn-for-macos
./repro-arm64ec-unwind.sh --trace-memory \
  --cpu-provider-dir .runtime/build-inputs/vkmt-reconstruction/candidate/providers
```

Resultado actual: `passed`, salida 0, sin timeout ni override de OpenSSL. El reproductor verifica CRC32, carga del DLL principal, nueve vectores SHA-1 y RSA con una firma válida y otra inválida. Los puntos de entrada internos RSA se protegen mediante el SHA-256 del DLL inspeccionado.

- Candidato corregido: `logs/arm64ec-unwind-repro-20260911-043808-58483/repro-result.json`.
- Mismo reproductor con el proveedor anterior: `logs/arm64ec-unwind-repro-20260911-043914-59249/repro-result.json`; falla RSA, salida 2, sin timeout.
- Inicio real: `logs/native-uefn-macos26-20260911-043753-58256/editor.log`; monta 55 contenedores IoStore y 36 archivos pak, sin rechazos de firmas.

El proveedor ARM64EC conserva los arreglos anteriores de vida útil del JIT y CRC. Además, `Arm64Emitter.cpp` excluye `x14` del asignador dinámico porque ya contiene `REG_AF`. El código ARM64 capturado demostraba que un cálculo de flags sobrescribía una constante de dirección en ese registro. Una aserción de compilación detectó primero la colisión y ahora impide que los registros dinámicos coincidan con los registros estáticos. Solo queda `x6/x7` como pareja válida para CASP. Este cambio local no está en un commit; el manifiesto registra el hash del archivo modificado. El proveedor WoW64 no necesitó recompilarse porque el cambio está condicionado a ARM64EC.

El supuesto fallo del digest pak era una conclusión incorrecta: SHA-1 y los datos leídos eran correctos. El fallo inicial estaba en la ruta RSA optimizada. Desactivar ADX sirvió para aislarlo; con la colisión corregida, ADX funciona y no se conserva ningún override. Se retiraron las instrumentaciones temporales del ejecutable y del DLL Engine. El workaround previo del diálogo `_purecall` del proceso de informes se mantiene solo en el clon.

La ejecución alcanza ahora la selección D3D12: detecta Apple M3, feature level 12_2 y shader model 6.5, pero UEFN rechaza el modo SM6 solicitado. Este es el siguiente punto que debe diagnosticarse. No se modificaron VKD3D-Proton, MoltenVK ni Metal. Todavía no hay verificación de una ventana del editor renderizada.

Pasaron las 15 pruebas enfocadas de `test_native_uefn.py` y `test_arm64ec_unwind_repro.py`, la compilación ARM64EC, la comparación de exportaciones y la comprobación de los hashes instalados. El runner usa un archivo de salida para evitar falsos timeouts por descendientes que heredan una tubería. Los logs del editor se conservan antes de borrar el clon temporal.

## Recompilación

Desde la raíz del proyecto:

```sh
.runtime/build-inputs/vkmt-reconstruction/scripts/rebuild-mingw-crt.sh aarch64 cxx
.runtime/build-inputs/vkmt-reconstruction/scripts/rebuild-mingw-crt.sh arm64ec cxx
.runtime/build-inputs/vkmt-reconstruction/scripts/build-fex-wow64.sh
.runtime/build-inputs/vkmt-reconstruction/scripts/build-fex-arm64ec.sh
```

Los dos últimos comandos escriben solamente en `vkmt-reconstruction/candidate/providers`. La instalación activa queda fuera de alcance.

## Próximo cambio permitido por esta base

La falta de fuentes y toolchain dejó de ser el bloqueo. El siguiente experimento ya puede hacerse sobre el commit `344dc08`: instrumentar y corregir la retención de generaciones del búfer JIT, reconstruir ambos proveedores y exigir que desaparezcan las dos firmas actuales antes de ejecutar pruebas más amplias de UEFN.
