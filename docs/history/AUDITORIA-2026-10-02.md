> Registro histórico. Las rutas y comandos de experimentos retirados se conservan como referencias de lo que se hizo; sus artefactos se eliminan durante la limpieza del 3 de octubre de 2026. La selección vigente de Rosetta y Apple Silicon está en [la guía actual](../../README.md) y [el registro de limpieza](LIMPIEZA-2026-10-03.md).

# Auditoría integral de UEFN para macOS

**Actualización posterior:** las carpetas ausentes y el parche CEF se recuperaron después de esta auditoría. Los resultados, fixes y límites de la nueva prueba están en [Recuperación local de UEFN](RECUPERACION-2026-10-02.md). Los hallazgos siguientes conservan el estado observado al comenzar la revisión.

Revisión: **2 de octubre de 2026**, America/Hermosillo (UTC−7). Base de código: `9d7c7f0`, con el repositorio limpio al comenzar. Las ejecuciones guardadas con fecha UTC `20261003` pertenecen al 2 de octubre local.

## 1. Resultado y decisión recomendada

**Hoy no hay una instalación plenamente funcional de UEFN verificada en la ruta requerida: Wine ARM64 + FEX + D3D12. Sí existe una fuente local de archivos del editor que permite recuperar las carpetas perdidas sin reinstalar todo.**

1. La carpeta Fortnite completa desapareció del prefijo nativo principal y del candidato CEF v3 preservado. El comando nativo de comprobación y su dry run fallan por ausencia del ejecutable.
2. Cuatro copias dentro del repositorio conservan todos los archivos de UEFN esperados por sus manifiestos. En la fuente comprobada se verificaron **12.571 archivos únicos y 108.341.716.693 bytes con SHA1**, sin discrepancias entre los archivos de tamaño correcto. Esto incluye **489 contenedores `.pak`/`.ucas`/`.utoc` y 103.265.141.218 bytes**, todos coincidentes con Epic.
3. Los **78 archivos ausentes** del manifiesto general de Fortnite pertenecen a componentes excluidos de la selección original. Hay **cero archivos seleccionados ausentes**. No existe evidencia que justifique borrar los packs supervivientes o descargar esos 73,26 GB para reparar UEFN.
4. **51 archivos USD `plugInfo.json` difieren de Epic**. Son iguales en la instalación de origen y las cuatro copias, todos son JSON válido y sus 50 referencias reales a DLL existen. Su modificación no tiene procedencia demostrada. La fuente permite recuperación, pero no puede describirse como una instalación oficial completamente idéntica al manifiesto.
5. El runtime básico funciona actualmente en este Mac: Wine ARM64, Windows ARM64, x64/FEX, Vulkan y un clear/submit/fence D3D12 real pasaron en un prefijo nuevo. Esto **no demuestra que UEFN permita abrir, editar y guardar un proyecto**.
6. Hay errores concretos en el launcher, la aplicación Manager y herramientas de diagnóstico. Deben resolverse antes de interpretar nuevas ejecuciones como pruebas de compatibilidad.

**Recomendación:** recuperar una copia nativa aislada desde la fuente verificada, reconstruir el parche CEF perdido y corregir los fallos de lanzamiento/diagnóstico. Reinstalar desde cero queda como alternativa si una verificación posterior encuentra daños que no se pueden recuperar localmente, o si se decide migrar deliberadamente a una versión nueva de Epic.

Esta auditoría documenta el estado y las tareas siguientes. No restaura instalaciones, aplica parches, actualiza UEFN ni elimina archivos originales.

## 2. Para qué existe este proyecto

El proyecto intenta ejecutar el **UEFN oficial de Windows x64** en un Mac Apple Silicon. Añade un Manager AppKit, comandos de mantenimiento, una cadena de compatibilidad y pruebas pequeñas para localizar fallos. No contiene el código fuente de UEFN ni produce una edición nativa macOS del editor.

La arquitectura requerida es:

```text
UEFN Windows x64
  → traducción de instrucciones FEX / proveedores ARM64EC
  → Wine con host Unix ARM64
  → D3D12 mediante VKD3D-Proton y DXGI
  → Vulkan mediante MoltenVK
  → Metal / GPU Apple M3
```

Decisiones vigentes, presentes también en la documentación y los manifiestos locales:

- Sin Rosetta y sin dependencia de CrossOver, sus runtimes o sus bibliotecas extraídas.
- D3D12 como renderer del editor; los experimentos D3D11/DXMT y Rosetta quedan como historial fuera de la ruta aceptada.
- Prefijos candidatos aislados, cambios pequeños, hashes y recibos para identificar los binarios realmente utilizados.
- Priorizar componentes públicos y reconstruibles. Diferenciar una reconstrucción equivalente de fuentes de una recuperación exacta del historial privado original.
- Validar resultados visibles e interacción antes de declarar el editor utilizable. Los exit codes y microtests no sustituyen esa prueba.

Epic sigue documentando UEFN como una herramienta para PC Windows; una instalación íntegra de sus archivos no constituye soporte oficial de macOS. [Instalación y requisitos oficiales de UEFN](https://dev.epicgames.com/documentation/fortnite/install-and-launch-fortnite-creative-and-unreal-editor-for-fortnite?lang=en-US).

## 3. Alcance y método

Se revisaron las ocho guías Markdown mantenidas: README, estado, estructura, plan de lanzamiento/memoria, experimento Rosetta, guía de traducción y las dos guías de VKD3D/shim Metal. También se revisaron las familias de código en `app/`, `bin/`, `scripts/`, `native/`, `config/` y `tests/`; manifiestos de reconstrucción, snapshots privados, registros históricos y archivos de instalación en las ubicaciones descubiertas.

Las fuentes de evidencia tienen alcances distintos:

| Evidencia | Qué demuestra |
| --- | --- |
| Manifiesto binario Epic y hashes calculados ahora | Integridad del contenido de la versión local 42.10 |
| Inventario de todas las copias | Presencia y tamaños; no equivale a recalcular todos los hashes en cada copia |
| Pruebas ejecutadas durante esta auditoría | Estado actual del host/runtime y defectos reproducidos |
| Logs/recibos de septiembre | Progreso histórico; no certificación de una ejecución actual |
| Documentación upstream consultada | Disponibilidad pública y requisitos; no prueba de compatibilidad local |

Los manifiestos Epic se analizaron offline con el lector de manifiestos del checkout local de Legendary. Se inspeccionaron metadatos de instalación histórica de CrossOver **como fuente de datos**, sin ejecutar sus componentes. La fuente recomendada para recuperar contenido está dentro del repositorio y solo aporta archivos del juego/editor.

No se descargó ni instaló software. No se inició el editor completo: el prefijo canónico carece de sus archivos, y los errores de código impiden considerar su ruta lista para una prueba útil. Sí se abrió el Manager y se comprobó su botón Launch en vivo.

No se encontró un componente separado llamado **Unreal Agent** en el proyecto, los snapshots o las rutas Epic inspeccionadas. Se auditaron Unreal Engine/UEFN, sus DLL, plugins y contenido. Si ese nombre corresponde a otro agente o plugin externo, su ubicación sigue pendiente de identificación.

## 4. Host, almacenamiento y componentes disponibles

| Elemento | Observación actual |
| --- | --- |
| Equipo | MacBook Air `Mac15,12`, Apple M3, 8 núcleos, **16 GB de memoria** |
| Sistema | **macOS 27.0**, build `26A428`, procesos de comprobación ARM64 |
| HEAD | `9d7c7f0` — simplificación de estructura, 15 de septiembre |
| Espacio al comenzar | Aproximadamente **20 GiB libres**, volumen de datos al 96 % |
| Runtime original | `.runtime/vkmt-1.0-candidate`, presente; loader y 14.910 hashes verificados |
| Runtime adaptado | `.runtime/vkmt-macos-26`, presente; loader y smoke D3D12 actual aprobados |
| Runtime CEF preservado | `.runtime/translation-suite/runtime-cef-paint-v3`, presente; 93 enlaces sin enlaces rotos |
| Snapshot CEF privado | `build/private-candidates/uefn-cef-paint-v3`, runtime/recibos presentes; juego ausente |
| Manager construido | `build/UEFN Manager.app`, binario ARM64; su botón Launch rechaza el backend histórico |
| Compiladores | Python, Swift/Xcode y Zig disponibles; typecheck del Manager aprobado |

Aunque las carpetas se llamen `macos26`, el launcher acepta sistemas posteriores por su mínimo `26.6+`; **el nombre no prueba incompatibilidad con macOS 27**. El comando de lanzamiento solo ofrece `--macos 26`; la configuración reserva una ruta 27, pero no proporciona un launcher equivalente para preparar/lanzar ese target.

`du` reportó aproximadamente 473 G en `.runtime`, 9,9 G en `logs` y 6,8 G en `build`. Dentro de `.runtime`: 209 G en prefijos, 103 G en el wrapper histórico, 103 G en el experimento Rosetta, 31 G en la suite y 18 G en inputs de build. **No sumar esas cifras como espacio físico recuperable:** las copias APFS pueden compartir bloques. No se calculó cuánto liberaría eliminar cada copia, y no se recomienda hacerlo antes de recuperar y verificar una base canónica.

Los proyectos de usuario y estado de cuenta no son contenido de los manifiestos de instalación. Esta auditoría no demuestra la integridad semántica del proyecto de ese ensayo ni permite borrar sus datos por considerarlos duplicados del juego.

## 5. Integridad de UEFN/Fortnite y packs

### 5.1. Versión y fuente de recuperación

Los dos manifiestos locales corresponden a **`++Fortnite+Release-42.10-CL-57819926-Windows`**:

| Manifiesto | Archivos esperados | Resultado |
| --- | ---: | --- |
| Fortnite | 870 | 792 seleccionados presentes; 78 excluidos ausentes; tamaños presentes correctos |
| Fortnite Studio / UEFN | 11.831 | Todos presentes; 11.780 de tamaño correcto; 51 metadatos USD modificados |

Los manifiestos se conservan bajo `.egstore` en la fuente local:

```text
.runtime/UEFN.app/Contents/SharedSupport/prefix/drive_c/
  Program Files/Epic Games/Fortnite
```

Hashes de identificación, calculados en los archivos supervivientes:

```text
Editor EXE SHA256:
090d530a271e3d91b4ab26ffa1ee8897e1cbca9a5fbe46d7d0f7c78057a5fe63

Engine DLL original SHA256:
0c6967c67bfe41e4cfe4d20609db9d5d84a685bc062906bdbc32d2a59840b121

Engine DLL con parche CEF esperado por el recibo histórico:
7fe78034fdf8e690bb621b05c54671e3f7e90df6a7a59ba2d239dc5e96fc3d8a
```

La DLL original todavía coincide con el input exacto del parche CEF preservado. Esto permite reconstruir el parche perdido sobre un candidato nuevo; **no se aplicó durante la auditoría**.

### 5.2. Dónde quedan los archivos

Las rutas de juego de las copias supervivientes terminan en `drive_c/Program Files/Epic Games/Fortnite`:

| Copia/prefijo | Estado del contenido |
| --- | --- |
| `.runtime/UEFN.app/Contents/SharedSupport/prefix` | Fuente principal: inventario completo y comprobación SHA1 de 108,34 GB |
| `.runtime/experiments/rosetta/A-baseline/UEFN.app/Contents/SharedSupport/prefix` | Inventario completo; uso de runtime Rosetta excluido |
| `.runtime/prefixes/.uefn-candidate-l52_g9wk/prefix` | Inventario completo; candidato abandonado |
| `.runtime/prefixes/hangover-fex-suspend-candidate` | Inventario completo; candidato experimental |
| `.runtime/prefixes/vkmt-macos-26` | **Carpeta del juego ausente**; prefijo/runtime no equivalen a instalación preparada |
| `build/private-candidates/uefn-cef-paint-v3/prefix` | **Carpeta del juego ausente**, incluida la DLL Engine parcheada |

La lectura completa de hashes se hizo sobre la primera fuente. Las otras tres recibieron inventario completo, comparación de tamaños, hashes de Editor/Engine y comparación de todos los metadatos USD. No se afirma que se hayan leído otros 108 GB de hashes por cada copia.

### 5.3. Packs instalados y contenido excluido

| Contenedor | Cantidad | Integridad en la fuente auditada |
| --- | ---: | --- |
| `.pak` | 278 | SHA1 Epic aprobado |
| `.ucas` | 111 | SHA1 Epic aprobado |
| `.utoc` | 100 | SHA1 Epic aprobado |
| Total | **489** | **103.265.141.218 bytes; todos aprobados** |

No se encontraron contenedores inesperados. Los archivos `.sig` y demás contenido presente también están incluidos en la verificación general cuando figuran en los manifiestos.

Los 78 ausentes suman 73.258.695.280 bytes. De ellos, 67 llevan `FortniteBROnDemand`; los otros 11 son placeholders de opciones/lenguajes/OfferCatalog no seleccionados. Se cotejaron sus tags con el registro Epic original: **todos quedan fuera de la selección, y los 86.238.777.234 bytes seleccionados de Fortnite coinciden exactamente con `InstallSize`**. Los archivos Studio no llevan esa exclusión y están todos presentes.

Esto explica las ausencias frente a un manifiesto que contiene más opciones que la instalación elegida. No demuestra qué archivos eliminó el usuario ni cuándo. macOS denegó leer la Papelera; no se pudo determinar si hay recuperaciones adicionales allí.

### 5.4. Las 51 diferencias USD

Son `FortniteGame/Binaries/ThirdParty/USD/UsdResources/Win64/X64/plugins/.../resources/plugInfo.json`. Todos:

- Se pueden analizar como JSON.
- Son byte a byte iguales en las cuatro copias y en la instalación histórica de origen.
- Tienen sus referencias reales a bibliotecas resueltas: 50 DLL presentes; el archivo restante es una plantilla con `@PLUG_INFO_LIBRARY_PATH@`.

La procedencia exacta de estas modificaciones y su diferencia textual con el contenido original Epic siguen sin verificarse. No se debe atribuirles automáticamente el hang histórico ni sobrescribirlos durante la recuperación inicial. Si se exige una base idéntica a Epic, verificar/reparar esos 51 recursos en una copia separada y volver a probar USD/UEFN. Esto no requiere reinstalar 100 GB de packs.

## 6. Integridad y comportamiento del runtime

### 6.1. Verificación de archivos

Se recalcularon las entradas de `metadata/SHA256SUMS` en ambos runtimes:

| Runtime | Resultado |
| --- | --- |
| VKMT original | **14.910 / 14.910 hashes coinciden**, 5.664.774.467 bytes leídos |
| macOS 26 local | 14.908 / 14.910 coinciden después de respetar los dos reemplazos `_pipe2` registrados; las dos diferencias adicionales tienen explicación local |

Las dos diferencias adicionales del segundo runtime son:

1. `source/nested-source/Wine-14c236a84fdb/dlls/ntdll/sync.c`: se reconstruyó en `/tmp` desde el original más `wine-steam-wait-poll-scope.patch`; el resultado es **idéntico** al instalado.
2. `wine/build-ec/dlls/ntdll/aarch64-windows/ntdll.dll`: su hash `e860aea37efa13373563c632f483a196f43901b58a5629fdc304f2f85b72b992` coincide con `.runtime/build-inputs/wine-wait-scope/manifest.json`.

Son cambios de un experimento conocido, no evidencia de corrupción aleatoria. Sin embargo, el recibo principal de compatibilidad no enumera todo ese estado: una receta canónica debe incluirlos y no limitarse al recibo `_pipe2`.

Los hashes packaged no cubren archivos no enumerados, todo el toolchain o los proveedores candidatos externos. Los recibos de lanzamiento verifican piezas seleccionadas, no una instalación completa.

En el snapshot privado CEF v3 coinciden ntdll ARM64X, shim Metal, runner y los tres proveedores RHI. `xtajit64.dll` coincide. `xtajit.dll` coincide con el proveedor CPU dispatcher real, pero el manifiesto privado contiene un **error de transcripción** (`fdbc9f58...` frente a `fdbc9e58...`). La DLL Engine parcheada falta junto con el juego. No describir el snapshot como candidato completo y recuperado sin reconstruir esa parte.

### 6.2. Pruebas actuales

| Comprobación | Resultado actual | Alcance |
| --- | --- | --- |
| Loader Wine target 26 | Aprobado, `wine-11.12-29-gc13760f` | Loader ARM64 solamente |
| Loader Wine target 27 original | Aprobado, misma versión | Loader ARM64 solamente; no suite completa de ese target |
| Smoke runtime local 26 en host 27 | **10 / 10 checks aprobados** | Prefijo nuevo, ARM64 Windows, x64/FEX, Vulkan, D3D12 FL12.2 y clear/submit/fence; no compara píxeles |
| `run-native-uefn --check` y dry run | Fallan: `UEFN game files missing; run --prepare` | Estado real del prefijo canónico |
| Suite de traducción con config mantenida `--check` | Falla: falta `dxcompiler.dll` | Apunta al juego desaparecido del prefijo principal |
| Suite con DXC local restaurado solo en config temporal | Preflight aprobado; inicialización de prefijo **fallida** | No llegó a ejecutar los seis workloads seleccionados |
| Comparación con Wine base y mismos proveedores/ajustes | Inicialización de prefijo **fallida** | Tampoco ejecutó workloads; no demuestra fallo de cada CPU/GPU test |
| Manager, Launch en vivo | Falla por política no-Rosetta, exit 1 | Confirma backend GUI incorrecto para el objetivo actual |

Las dos inicializaciones de la suite terminaron con error tras aproximadamente 16,9 y 16,8 segundos, con registro creado pero sin recibo de preparación exitoso. El log breve no establece la causa raíz. El smoke limpio aprobado usa un conjunto más pequeño de inputs/ajustes, por lo que no es correcto atribuir estos errores a todo Wine o a macOS 27. La comparación controlada de configuración, overrides, runtime y shim queda pendiente.

Las primeras pruebas sufrieron restricciones del entorno: escritura en `logs/` y bind del socket Wine denegados. El smoke aprobado se ejecutó fuera de ese sandbox con un **prefijo propio nuevo bajo `/private/tmp`** y limpieza de su Wine server. Esas negativas no se presentan como defectos del producto.

## 7. Qué se ha hecho y qué sigue sin demostrarse

| Fecha | Progreso demostrado históricamente | Límite |
| --- | --- | --- |
| 10 sep | Ruta Intel/Sikarugir: proyecto, Verse, validación/upload alternativo y sesión PS5 documentados | Arquitectura excluida; no trasladar esos éxitos a ARM64 |
| 10 sep | Wine ARM64, FEX x64, Vulkan y D3D12 offscreen | No demuestra editor usable |
| 11 sep | Reconstrucción FEX/toolchain; correcciones TEB/registros; pruebas reales de Engine CRC/SHA1/RSA | No recuperación exacta del historial privado original |
| 13 sep | D3D12/SM6, shaders, Verse, login Epic, init del motor y swapchain | Editor blanco; GameThread ausente en muestras tardías; causa sin cerrar |
| 14 sep | CEF software-paint: selector de proyectos, intento de abrir el proyecto de ese ensayo | Usuario confirmó UI colgada a 0 % y región negra; timeout 1.800 s |
| 15 sep | Preservación CEF; ensayos white/SwiftShader/focus alcanzaron init | Todos conservan startup no verificado; el juego de ese snapshot ya no está |
| 15 sep | Fix FEX de suspensión en saltos condicionales: 10.000 ciclos sintéticos y controles CPU/D3D12 | Integración UEFN no verificada; problemas de inicialización de prefijo |
| 2 oct | Auditoría de packs/runtime, smoke D3D12 actual y verificación Manager | Ningún flujo de proyecto completo nuevo |

Evidencia clave conservada:

- [Smoke nativo histórico](../logs/native-macos26-smoke-20260910-195927-89946/smoke-result.json).
- [Reconstrucción FEX/toolchain](../.runtime/build-inputs/vkmt-reconstruction/RECONSTRUCTION.md).
- [Resultado combinado del 13 de septiembre](../logs/native-uefn-macos26-20260913-145946-16786/combined-result.json).
- [Manifiesto privado CEF v3](../build/private-candidates/uefn-cef-paint-v3/candidate-manifest.json) y [ejecución original](../build/private-candidates/uefn-cef-paint-v3/run/run.json).
- [Comparación de suspensión FEX](../.runtime/build-inputs/hangover-suspend-20260915/fex-conditional-suspend-comparison.json).
- [Suite shared-handle histórica fallida](../logs/translation-suite/20260915T121932455954Z-24213/result.json).

Los experimentos de suspensión D3D12 más recientes duraron 270–300 segundos, menos que los ~820 segundos de inicialización observados en CEF v3. Su falta de una UI útil no demuestra por sí sola una regresión. Los once launches genéricos más recientes de septiembre fueron D3D11/DXMT y quedaron fallidos/interrumpidos/no verificados; no forman la base recomendada.

No están demostrados en la ruta requerida: apertura completa de proyecto, viewport correcto, interacción fiable, edición, guardado/reapertura, validación completa, URC check-in, sesión Fortnite/PS5 y cierre limpio.

## 8. Hallazgos de código y aplicación

| Prioridad | Hallazgo comprobado | Efecto / tarea |
| --- | --- | --- |
| P0 | `native_uefn.py:694` usa `dxmt_paths` sin inicializar en D3D12 | Después de recuperar archivos, el launch real produciría `UnboundLocalError` antes de ejecutar Wine. Dry run y tests existentes no lo detectan. |
| P0 | `app/main.swift:92` ejecuta scripts legacy; `runtime.py:76` los rechaza | El Manager abre, pero sus operaciones no ofrecen el workflow nativo. Launch fue comprobado en vivo. |
| P0 | `native_uefn.py:553` no verifica packs, Engine DLL ni manifiestos Epic | Un fixture sin Content ni Engine pasa `--check`; falta un check de contenido independiente. |
| P1 | `clone_game()` conserva destino si existe el EXE | `--prepare` no repara packs eliminados de un destino parcialmente instalado. Aquí falta toda la carpeta, pero este comportamiento importa para mantenimiento futuro. |
| P1 | `uefn-window-probe.m:144` consulta propiedades de teclado en eventos mouse/scroll | AppKit lanza `NSInternalInconsistencyException` antes de reenviar el evento. Puede contaminar el diagnóstico de interacción cuando se carga ese shim. |
| P1 | `native_uefn.py:344` añade variable CEF al final del INI | Si hay una sección posterior a ConsoleVariables, la variable queda en la sección equivocada. |
| P2 | `macos26_smoke.py:77` guarda bytes en campos de texto durante timeout | Puede perder el informe por `TypeError` al concatenar o serializar salida parcial. |
| P2 | Parche SwiftShader modifica Engine antes de crear su recibo | Una carpeta de salida inválida puede dejar un candidato modificado sin recibo. |

Se reprodujeron cinco defectos mediante fixtures/mocks y un evento sintético AppKit: variable de launch, sección INI, falso check de integridad, salida timeout no serializable y excepción en evento mouse. No se modificó la implementación.

Otras limitaciones relevantes:

- Las opciones editor D3D11/fallback siguen expuestas pese a la restricción vigente; mantenerlas identificadas como experimentos históricos, fuera del flujo recomendado.
- No hay mantenimiento nativo completo para update/repair de una instalación existente.
- El Manager fija `UEFNWorkspace` al compilar: depende del checkout y sus scripts, no es una aplicación distribuible autónoma.
- Parches Engine y probes internos son específicos de hash/versión. Actualizar Epic exige validar o reconstruirlos, no copiar offsets.
- Suite sintética, guards y feature-level/shader-model anunciado no son prueba de soporte general SM6.6.

Validación de código: **95 tests Python aprobados**, 34 archivos Python con sintaxis AST válida, 38 scripts con `bash -n`, cuatro JSON mantenidos válidos y typecheck Swift del Manager aprobado. La suite actual no cubre las rutas defectuosas señaladas; su resultado verde no certifica el producto.

## 9. Bloqueos técnicos que la reinstalación no resuelve

1. **UEFN/CEF/presentación e interacción.** El progreso más avanzado terminó con una UI colgada a 0 % y región negra. La causa no está cerrada. Separar GameThread/RenderThread, pintura CEF, entrega de píxeles y eventos. Un run con el probe de eventos defectuoso requiere interpretación cuidadosa.
2. **Shared handles.** El guard intenta devolver unsupported, pero un test del stack CEF seleccionado llegó a ejecución en dirección nula, exit 5. Falta asegurar las rutas efectivas o implementar el transporte requerido. Guard y soporte real son resultados diferentes.
3. **FEX/ARM64EC: excepciones y suspensión.** Hay correcciones concretas y progresos; no una garantía general. Los pequeños reproducers y 10.000 ciclos no prueban todas las esperas del editor.
4. **SM6.6 y memoria.** Existen gates de capacidades ausentes; logs D3D12 registran atomic64 no soportado aun anunciando SM6.6. El workaround de recursos reserved usa almacenamiento committed. Reinstalar assets no implementa estas capacidades.
5. **Receta reproducible y prefix bootstrap.** El candidato privado está incompleto por pérdida del juego, y las nuevas preparaciones de la suite fallaron. Necesita una receta conjunta válida para host 27.
6. **Presión del equipo.** Se documentaron footprints históricos 28,6–32 GiB en un equipo con 16 GB. No prueba una fuga ni consumo actual; medir por etapa antes de pruebas largas y de optimizar. El almacenamiento libre también es limitado.

Se comprobaron rutas públicas existentes antes de considerar dependencia externa: VKMT y sus fuentes/reconstrucción, FEX, VKD3D, MoltenVK y workarounds locales están disponibles. No se declara bloqueado todo el proyecto por falta de un componente propietario. El camino D3D12/Vulkan tiene ejecución local real; falta cerrar la integración del editor.

La revisión upstream del 2 de octubre encontró **VKMT-1.0 como release pública más reciente**. [Releases VKMT](https://github.com/metalsharp/VKMT-Wine/releases). MetalSharp tiene releases nuevas, pero no se instalaron ni se evaluaron como reemplazo de la cadena fijada. [Releases MetalSharp](https://github.com/metalsharp/MetalSharp/releases).

La auditoría upstream D3DMetal describe un proveedor host x86_64 y una adaptación ARM64 aún no validada. No ofrece un reemplazo ya probado para esta ruta sin Rosetta; continuar con la ruta VKD3D/MoltenVK existente. [Estado upstream de D3DMetal](https://github.com/metalsharp/VKMT-Wine/blob/main/D3DMetal.md).

## 10. Tareas siguientes, en orden

| Orden | Tarea concreta | Criterio de cierre |
| --- | --- | --- |
| 1 — P0 | Preservar la fuente verificada, proyectos, recibos y artefactos candidatos. Elegir una copia canónica de contenido. | Copia de respaldo recuperable y manifiesto que incluya contenido y runtime; no borrar la única fuente verificada. |
| 2 — P0 | Corregir la variable del launch, enrutar Manager al backend nativo y añadir verificación Epic de contenido. | Launch D3D12 llega a ejecutar Wine; Manager usa esa ruta; un pack faltante se detecta explícitamente. |
| 3 — P0 | Recuperar la carpeta de juego del prefijo nativo y del candidato necesario por APFS clone desde la fuente local. | Manifiestos, packs, Editor y Engine verificados en el destino; estado de usuario preservado. |
| 4 — P0 | Reconstruir solo en candidato el parche software-paint de Engine y el conjunto CEF/RHI/CPU requerido. Corregir/registrar hashes del manifiesto. | Recibo conjunto completo, hash Engine esperado y reproducción sin depender de `/private/tmp` histórico. |
| 5 — P1 | Investigar preparación de prefijo de la suite; corregir INI, probe mouse y reporte de timeout antes de diagnosticar UI. | Prefijo nuevo preparado; controles CPU/D3D12 actuales ejecutados; logger no rompe interacción; fallo conserva evidencia. |
| 6 — P1 | Ejecutar un solo candidato D3D12 en host 27 con medida de memoria y observación en vivo. | Selector responsive y proyecto abierto; correlación de mismo run entre procesos/logs/UI. Dar margen al init histórico de 820 s, sin aceptar espera indefinida sin progreso. |
| 7 — P1 | Completar flujo real de trabajo. | Abrir, navegar viewport, editar, compilar Verse, guardar, cerrar y reabrir conservando cambios; después validación, URC y sesión. |
| 8 — P2 | Medir y simplificar solo después de estabilizar; retirar duplicados seleccionados. | Tiempos/memoria comparables, respaldo validado y espacio físico realmente liberado; receta única mantenida. |

La recuperación de archivos y la corrección del launcher son necesarias, pero **no garantizan por sí solas que el proyecto ya funcione**. Si se necesita trabajar de inmediato, la ruta documentada oficialmente sigue siendo Windows; la compatibilidad local continúa como proyecto de investigación.

### Cuándo reparar o reinstalar

| Situación | Acción proporcionada |
| --- | --- |
| Estado encontrado hoy | Recuperar carpetas locales; preservar packs; corregir launcher y receta |
| Unos pocos archivos futuros dañados, copia buena disponible | Restaurar esos archivos y verificar el destino |
| Las 51 diferencias USD necesitan normalizarse | Reparación selectiva en copia aislada; probar antes de reemplazar |
| Sin fuente local válida / versión nueva deliberada | Verificar o descargar mediante Epic/Legendary y volver a fijar parches |
| UI colgada con contenido ya íntegro | Diagnosticar runtime/CEF/sincronización; reinstalar packs no resuelve esa causa |

Epic ofrece verificación selectiva de archivos en su launcher. Eso es una opción de reparación cuando sea necesaria, no evidencia de que haya que reinstalar ahora. [Verificar archivos con Epic](https://www.epicgames.com/help/c-32735058/c-36403860/a17813569?lang=en-US).

## 11. Documentación que estaba desactualizada

- README y config describen el antiguo bloqueo FEX antes del selector de proyectos y otros progresos.
- El estado del 14 de septiembre dejaba desconocido el resultado final CEF v3. El manifiesto preservado documenta hang confirmado y timeout.
- La preservación sí ocurrió el 15 de septiembre, aunque algunas guías la mantienen pendiente. **Ahora** el snapshot ha perdido la carpeta del juego; distinguir esos momentos.
- README dice que los DLL SM6 reconstruidos no fueron live-tested; la guía VKD3D registra ejecución controlada posterior.
- El estado antiguo describe checkout dirty/HEAD `05ddb53`; la base actual es `9d7c7f0` y comenzó limpia.
- Los ejemplos Rosetta y editor D3D11 no cumplen la ruta vigente. Sus éxitos son historial, no aceptación actual.
- Dos links de parches de la guía de traducción omitían el directorio `patches/` tras la reorganización.
- Counts de tests, mediciones y PID de septiembre son snapshots históricos. No reutilizar PID como prueba de proceso vivo.

Se añade esta auditoría como referencia actual y enlaces desde README/estado; se conserva el historial para no perder la evidencia de las decisiones.

## 12. Evidencia guardada y límites finales

El [JSON de evidencia de esta auditoría](audits/2026-10-02-evidence.json) conserva resumen de instalación, tags excluidos, diferencias USD, hashes de los 489 packs, recibos de loaders/smoke, resultados de suite y referencias de código. No contiene credenciales ni tokens. Las fuentes de logs históricos pueden contener información de cuenta: no publicarlas sin revisar.

Comandos de inspección actuales, sin ejecutar el editor:

```sh
git status --short
./bin/check-native-runtime.sh --macos 26
./bin/check-native-runtime.sh --macos 27
./bin/run-native-uefn.sh --macos 26 --check
./bin/run-native-uefn.sh --macos 26 --dry-run
./bin/test-translation.sh --check
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
```

Los tres comandos dependientes del juego/prefijo no deben esperarse verdes hasta su recuperación. Las comprobaciones del loader y los hashes no certifican UI, servicios Epic, proyectos ni soporte completo del target 27. No se comprobó qué versión acepta actualmente el servidor Epic: los manifiestos locales validan **esta versión 42.10**, no que siga siendo adecuada para servicios online.

Se retiraron únicamente los cuatro prefijos/workspaces desechables creados para esta auditoría, después de comprobar que sus Wine servers habían terminado. Los resultados se conservan; no se retiró ninguna instalación o candidato original. Al terminar esa limpieza, el volumen mostraba aproximadamente **18 GiB libres**; el espacio fluctúa con otras aplicaciones y cachés del sistema.

La prueba Swift comprueba compilación semántica del fuente, no una nueva app firmada/distribuida. La prueba GUI verificó únicamente apertura del Manager y rechazo de Launch. No se verificó una UI UEFN actual, ni se arregló ninguna interacción durante esta revisión.

## 13. Aprendizajes de esta sesión

- La ausencia de packs opcionales no se debe confundir con daño: cotejar manifiesto, tags y selección Epic dio una respuesta verificable sin descargar 73 GB.
- Las carpetas de juego sí desaparecieron de dos candidatos, mientras los runtimes y sus recibos sobrevivieron. Existencia del prefijo o snapshot no prueba integridad de la instalación.
- Un smoke D3D12 actual puede pasar mientras el launch real y el bootstrap del candidato fallan. Mantener gates separados permite localizar la siguiente tarea.
- Los 95 tests verdes no cubrían un error inmediato del launcher ni un logger que rompe eventos mouse. Añadir pruebas de esos comportamientos concretos en la implementación futura.
- Reconstruir un parche en un archivo temporal explicó exactamente dos diferencias de runtime; registrar esa procedencia es más útil que reinstalar componentes válidos.
- Las restricciones de sandbox causaron fallos de socket/escritura ajenos al producto; conservar esa distinción evita diagnósticos falsos.
- Los clones APFS facilitan preservar variantes, pero sus tamaños no predicen espacio liberable. Recuperar una base y un respaldo antes de limpiar.
