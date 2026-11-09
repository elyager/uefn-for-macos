# UEFN Apple Silicon: mips comprimidos y ensayo aislado

Fecha: **8 de noviembre de 2026**, America/Hermosillo (UTC−7).

## Estado

**El criterio funcional sigue pendiente:** ejecutar UEFN en Apple Silicon, crear un mapa, colocar un objeto y guardarlo; comprobar después que la edición persiste al reabrir. Los ensayos anteriores abrieron SmallTest, pero la UI resultó inutilizable. Hoy se corrigió un defecto gráfico en un candidato aislado. Su ensayo UEFN abrió SmallTest, permitió crear un nivel Blank llamado `NewMap` y completar su primer guardado. Colocar un objeto, guardar esa edición y reabrir siguen pendientes; la UI conserva periodos largos sin respuesta. No se ha sustituido el runtime instalado.

Se mantienen Wine ARM64/ARM64EC + FEX, D3D12 → Madeira → Metal, sin Rosetta/CrossOver para la ejecución Apple Silicon. UEFN sigue siendo Windows x64 traducido por FEX. El check del snapshot instalado pasó hoy.

## Resultado final del ensayo CEF anterior

El recibo de `logs/native-20261022T134241202246Z/run.json` ya es terminal: terminó por timeout el 22 de octubre a las 14:42:43 UTC, salida −15. No fue un crash espontáneo registrado. El log completo del editor confirma:

- Inicialización del motor: **662,35 s**.
- `r.CEFGPUAcceleration:0` y posteriormente `CEF GPU acceleration disabled`.
- `CreateSharedHandle` todavía devuelve `0x80004001`; después aparece fallback de pintado al recibir `OnPaint`.
- **3.724 errores RHI** de alineación de footprints/copies.
- Sin marcador OpenProject ni evidencia de una edición guardada en esa ejecución. Las últimas líneas guardadas no bastan para diagnosticar por sí solas un deadlock.

La evidencia final se preservó antes de lanzar otra instancia en `logs/evidence/apple-silicon-20261108/cef-final/`: log del editor, launcher, recibo y hashes. El snapshot del 22 de octubre era parcial y no contenía este desenlace.

## Defecto reproducido y corrección candidata

Un ejecutable Windows x64 llamó al proveedor ARM64EC instalado mediante FEX. En dos ejecuciones, los footprints BC1/BC7 de mips 2×2 y 1×1 conservaron esas dimensiones en lugar de representar el bloque completo 4×4. El control RGBA8 pasó. Es el mismo tipo de error de alineación registrado por UEFN.

El upload/readback de bytes podía pasar pese a una llamada Metal inválida. Al forzar footprints alineados en el proveedor original, **Metal API Validation** informó copias de 4×4 que excedían los límites de los mips 2×2 y 1×1.

La corrección acotada realiza dos cambios:

1. Redondear ancho/alto del footprint comprimido a bloques completos.
2. Limitar la región de copia buffer→textura Metal al borde lógico del mip destino, conservando los pitches del footprint.

Referencias primarias: [helper de Microsoft](https://github.com/microsoft/DirectX-Headers/blob/main/include/directx/d3dx12_resource_helpers.h), [copia buffer→textura de Apple](https://developer.apple.com/documentation/metal/mtlblitcommandencoder/copy(from:sourceoffset:sourcebytesperrow:sourcebytesperimage:sourcesize:to:destinationslice:destinationlevel:destinationorigin:options:)), [Metal API Validation](https://developer.apple.com/documentation/xcode/validating-your-apps-metal-api-usage).

| Verificación | Resultado observado |
| --- | --- |
| Proveedor instalado | Cuatro fallos de footprint BC; transferencias BC7 y BC1 rectangular pasan |
| Candidato | Footprints BC1/BC7 y control RGBA8 pasan |
| Candidato, transferencias | BC7 y BC1 rectangular, cuatro mips y copia parcial con origen distinto de cero: bytes correctos |
| Metal API Validation | Habilitada en modo `assert`; transferencias candidatas pasan sin errores de validación |
| Canary gráfico existente | **95 checks, 0 fallos** con el candidato |
| Compatibilidad estática | ARM64EC, exports/ordinals/imports, protecciones y metadata de dispatch/unwind conservados; adaptación TLS x28 comprobada |
| UEFN con candidato | Motor 1.149,49 s; SmallTest 136,98 s; cero errores RHI. Nivel Blank `NewMap` creado y guardado; falta objeto y reapertura |

Estas pruebas no demuestran que los mips sean la causa única de la UI sin respuesta, ni corrigen `CreateSharedHandle`, el stack overflow histórico o el consumo de memoria.

## Artefactos conservados

- `tests/madeira_bc_mips/`: fuentes y runner de regresión. Compila ejecutables x64, adquiere el lock de operaciones y ejecuta en un clon APFS; solo detiene su propio wineserver. README con comandos y códigos de salida.
- `.runtime/candidates/madeira-bc-mips-20261108/`: DLL candidata, parche fuente, manifiesto de hashes, validación estática/TLS y logs de controles. Binario candidato: `1bac48cac74fd3dbefcf6218e8ea57d030d69f13739ff1a87bac89aa10daec80`.
- El fuente original y sus ajustes macOS proceden del bundle privado de `madeira-quietlog-20261022`; este nuevo candidato **no** incorpora quiet logging. Se reconstruyó el CRT con x18/x28 reservados y se aplicó el fixer TLS estricto. Manifiesto/README identifican compilador y archivos públicos con hashes.
- `editor-20261108T203110Z/`, dentro del candidato: prefijo y estado clonados, copia local de SmallTest, `run.json` y `launcher.log`. Inspeccionar el recibo y los procesos actuales antes de retomar; el nombre de carpeta no prueba que siga activo.

El prefijo original contiene un symlink de SmallTest hacia Documents del usuario. Clonar el prefijo no aísla ese destino. El runner del ensayo reemplaza **solo el enlace del clon** por una copia local antes de abrir el editor. La carpeta del juego sigue compartida; el runtime y los proyectos instalados no se sustituyeron.

`.runtime/` y `logs/` están ignorados por Git. Respaldar estos artefactos junto al checkout. El compilador y el directorio de investigación permanecen en `/private/tmp/uefn-mip-investigation/`; son temporales y no deben ser la única copia del candidato.

## Próxima comprobación

Revisar primero el ensayo aislado existente. Confirmar carga del DLL candidato y renderer D3D12, comparar errores RHI, comprobar UI y completar crear mapa → colocar objeto → guardar → cerrar/reabrir con persistencia. Si la UI continúa fallando, capturar el estado de los threads en esa ejecución antes de atribuirlo a CEF o mips. No promover el DLL solo por los controles pequeños.

## Aprendizajes

- Una lectura de bytes correcta no detecta todas las llamadas Metal inválidas; la validación de API descubrió el exceso de región.
- El footprint D3D12 y el tamaño lógico del mip Metal requieren tratamientos distintos en el borde de un bloque comprimido.
- Un clon APFS conserva symlinks externos; comprobar y aislar el proyecto antes de editar.
- El recibo final y el log completo resolvieron el estado CEF que el snapshot parcial dejaba abierto.

## Checkpoint funcional de la sesión

Se observó el viewport, se abrió New Level con Ctrl+N, se eligió Blank y se creó el mundo Untitled. File → Save Current Level guardó el nombre por defecto `NewMap`: el intento de pegar otro nombre no se aplicó en Wine. El primer guardado tardó varios minutos; después se observó la pestaña `NewMap` sin asterisco y “All Saved”. No se verificó un objeto nuevo colocado. Los intentos de abrir el menú de actores y Dismiss no respondieron al final de esta observación; no interpretar un click enviado como una operación completada.

El mapa y sus dependencias se copiaron a `.runtime/projects/AppleSiliconMap-Checkpoint/`, conservando el proyecto contenedor SmallTest. `Content/NewMap.umap`: 55.699 bytes, SHA-256 `41cb523825ebc6987d78b7d1fd63e4f11fef430e96510791a4a9174c48b48815`. Este checkpoint es anterior a la colocación del objeto y no demuestra reapertura. El recibo y log están en `editor-20261108T203110Z/functional-checkpoint/` dentro del candidato.

La muestra de startup registró footprint 18,7 GiB y pico 20,1 GiB. La muestra posterior a la ventana principal registró 29,8 GiB y situó muchas muestras de GameThread en `xtajit64.dll +e42c..e5b8`, símbolo COFF `FEXCore::Utils::WritePriorityMutex::Mutex::lock_shared`. Render/RHI esperaban eventos Wine; esas muestras no identifican sus objetos ni prueban una dependencia GPU. Es una frontera también observada en los diagnósticos históricos, no una nueva causa raíz demostrada.

La inicialización CEF volvió a registrar GPU habilitada y errores de shared textures: el `Engine.ini` de la intervención anterior ya no existía en el prefijo instalado. No se atribuye toda la lentitud a CEF. El intento LLDB de leer mutex/caller no completó el attach; se cancelaron únicamente sus PIDs verificados, sin modificar memoria del editor. La identidad y el propietario del mutex siguen sin capturar.

Al retomar, comprobar primero si sigue vivo el ensayo de una hora y su guard de 6 GiB; un recibo sin cierre no basta. El siguiente control pequeño propuesto es desactivar `VKMT_WOW64_SYNC_METRICS` en un ensayo aislado manteniendo el candidato BC y el checkpoint, y volver a intentar colocar un cubo. El coste de esa instrumentación no se midió todavía. No marcar el objetivo completo hasta verificar objeto, guardado y persistencia.

Aprendizaje adicional: los comandos UI sí alcanzaron creación y primer guardado, pero las transiciones tardaron minutos. Hay que contrastar UI, logs y archivo antes de declarar éxito o bloqueo permanente.
