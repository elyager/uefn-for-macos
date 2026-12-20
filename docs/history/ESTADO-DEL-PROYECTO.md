# UEFN en macOS: estado para retomar

Actualizado: **9 de noviembre de 2026**, America/Hermosillo (UTC−7).

**Reapertura en prueba.** En el ensayo anterior de Apple Silicon se reabrió `NewMap`, creado desde Blank el 8 de noviembre, y se duplicó un Player Spawn Pad en la UI. Se verificó en disco el paquete guardado del actor. El nuevo ensayo arrancó desde un clon del prefijo que contiene esa edición. Queda comprobar que el actor aparece al reabrir el mapa editado.

| Área | Estado vigente |
| --- | --- |
| Arquitectura | UEFN x64 → FEX + Wine ARM64/ARM64EC; D3D12 → Madeira → Metal; sin Rosetta/CrossOver en Apple Silicon |
| Runtime instalado | Wine personalizado 11.12, FEX con callback corregido, UEFN 42.30 CL 58557680. El ensayo usó un proveedor BC en un clon y el check de integridad pasó antes de arrancar. |
| Último ensayo CEF anterior | Motor 662,35 s; CEF GPU desactivada de forma efectiva, pero shared handle y fallback de pintado siguen fallando. 3.724 errores RHI; terminó por timeout de una hora; sin apertura de proyecto registrada |
| Defecto BC reproducido | Proveedor instalado devuelve footprints 2×2/1×1 sin redondear a bloque; redondear sin limitar copia excede límites Metal |
| Candidato BC | Footprints y transferencias BC7/BC1 rectangular pasan con Metal validation; canary 95/95; ABI ARM64EC comprobada. Sin instalar |
| Último ensayo UEFN | Relanzado a las 03:10 (Hermosillo) desde el prefijo editado. El log confirma D3D12 SM6 y cero errores RHI durante el arranque observado. La reapertura sigue pendiente. |
| Ensayo con edición | Motor en 1.016,38 s, SmallTest en 117,10 s tras seleccionarlo en Home, cero errores RHI. Salida −15 al detener el editor por solicitud del usuario. |
| Checkpoint editado | `.runtime/projects/AppleSiliconMap-WithSpawnPad/SmallTest.uefnproject`, 30 archivos verificados, incluidos `NewMap.umap` y 11 paquetes de actores externos. La copia anterior con 10 paquetes sigue en `AppleSiliconMap-Checkpoint/`. |
| Criterio pendiente | Reabrir el checkpoint editado y comprobar en la UI que aparece `Player 1 Spawn Pad2`. |

## Evidencia del 9 de noviembre

1. El log confirmó `OnLevelLoaded(NewMap)` y `OpenProject_End - Done (Success)`. La comprobación del mapa antes de editar dio cero errores y advertencias.
2. En el viewport se seleccionó `Player 1 Spawn Pad`, se duplicó con Ctrl+D y se guardó con Ctrl+S. Details mostró `Player 1 Spawn Pad2 (Instance)`. El log registró `ACTOR DUPLICATE` a las 09:53:54 UTC y la escritura del paquete a las 09:54:09 UTC.
3. El paquete nuevo es `Content/__ExternalActors__/NewMap/8/JV/L4MRC1K8ILMGZCJJLKES7B.uasset`, de 24.611 bytes, SHA-256 `a37b423b4d29953e2eb0e109fcc177c9d1acc76983bd02a4654bef4c2c7b15f0`. Contiene el nombre del duplicado. El hash de `NewMap.umap` coincide con el checkpoint anterior.
4. La UI llegó a mostrar `1 Unsaved` después de la escritura. La posición final tras intentar mover el duplicado y la reapertura tras la edición siguen sin verificarse.

El [recibo del ensayo con edición](../.runtime/candidates/madeira-bc-mips-20261108/editor-syncmetrics-off-20261109T092321Z/run.json) identifica el prefijo, el log del editor y los hashes. Ese ensayo se detuvo a las 09:56:05 UTC. El [recibo del relanzamiento](../.runtime/candidates/madeira-bc-mips-20261108/editor-syncmetrics-off-20261109T101009Z/run.json) identifica el nuevo clon. Se reutilizó el runner `run-editor-syncmetrics-off.py` con el prefijo del ensayo editado como origen y se verificó el hash del actor antes de arrancar. El siguiente paso es abrir SmallTest en ese clon, cargar `NewMap` y buscar `Player 1 Spawn Pad2` en la UI.

## Aprendizajes

- World Partition escribió el actor en un paquete externo sin cambiar el hash del mapa. Conviene conservar el proyecto completo y comprobar ambos archivos.
- El contador de cambios pendientes y la escritura del paquete se observaron por separado. La reapertura en la UI sigue siendo la comprobación de persistencia.
- El ensayo quitó `VKMT_WOW64_SYNC_METRICS` con caché reutilizada. El tiempo registrado no aísla el efecto de esa bandera.

El [registro del 8 de noviembre](AVANCE-APPLE-SILICON-2026-11-08.md) contiene el desenlace CEF, defecto reproducido, candidato y pruebas. El [registro del 22 de octubre](AVANCE-APPLE-SILICON-2026-10-22.md) conserva recuperación, preferencias y rollback. La [validación](VALIDACION-APPLE-SILICON.md) define el criterio funcional. `.runtime/` y `logs/` son privados y no se recuperan con un clon de Git.

## Registro histórico del 14 de septiembre

El texto siguiente se conserva como evidencia histórica. Sus candidatos, rutas, versiones, pendientes y comandos **no describen la instalación vigente**. La ruta VKD3D/MoltenVK fue sustituida por Madeira. No ejecutar estas recetas como instrucciones actuales.

### Estado y pendientes registrados entonces

**Referencias posteriores a este diagnóstico:** [avance del 4 de octubre de 2026](AVANCE-APPLE-SILICON-2026-10-04.md), [auditoría del 2 de octubre](AUDITORIA-2026-10-02.md) y [recuperación posterior](RECUPERACION-2026-10-02.md).
El texto siguiente conserva el diagnóstico histórico del 14 de septiembre.
Las carpetas de juego del prefijo principal y el snapshot CEF ya se recuperaron
y verificaron. El nuevo informe separa integridad de archivos, fixes del
lanzador y verificación pendiente del editor utilizable.

Fecha de revisión: **14 de septiembre de 2026**, zona America/Hermosillo (UTC−7).

## 1. Resultado actual

**Prueba de concepto avanzada, todavía sin un editor utilizable verificado.** La captura proporcionada por el usuario muestra la pantalla de inicio de Unreal Editor for Fortnite, el selector de proyectos recientes y un diálogo de apertura con `0%` visible. Un rectángulo negro cubre gran parte del diálogo. No aparece un nivel abierto ni un viewport de edición utilizable.

Esto supera el estado de ventana completamente blanca documentado anteriormente. Sin embargo, una imagen fija no permite determinar si el proceso está colgado, cuánto tiempo lleva esperando, si responde a entradas o qué representa el rectángulo negro. Su causa queda **sin diagnosticar**; no se debe atribuir automáticamente a CEF, D3D12 o un fallo de autenticación.

El último recibo localizado corresponde a `uefn-cef-paint-run-v3`, iniciado el **14 de septiembre a las 08:03:14 UTC** (01:03:14 local). El log del prefijo registra:

- Motor inicializado a las **08:16:56 UTC**.
- Inicialización completada en **820,43 segundos** a las 08:16:59 UTC.
- `CEF GPU acceleration disabled` a las **08:19:04 UTC**.

La captura se llama `Screenshot 2026-09-14 at 1.27.33 a.m..png`. La proximidad temporal es consistente con ese candidato, pero la imagen por sí sola no identifica el proceso ni demuestra qué bibliotecas cargó. El recibo v3 no contenía resultado final al revisarlo; no se verificó si el proceso seguía vivo. El candidato v2 anterior terminó por el límite del runner a los 900 segundos (`timed_out: true`, salida `-15`), lo cual no equivale a un crash espontáneo.

**No considerar completados:** apertura de proyecto, navegación y edición del nivel, guardado/reapertura, validación, envío de cambios URC, sesión Fortnite/PS5 y cierre limpio en esta ruta ARM64.

## 2. Alcance y restricciones

La ruta requerida es **Wine en ARM64 + traducción FEX de Windows x64 + D3D12/VKD3D + MoltenVK/Metal**. No es una compilación ARM64 nativa de UEFN: el editor sigue siendo un ejecutable Windows x64.

- Sin Rosetta ni dependencia de CrossOver, sus runtimes o bibliotecas extraídas.
- Mantener **D3D12 como renderer del editor**, sin fallback a D3D11.
- Las menciones a `D3D11CreateDevice` en errores del navegador auxiliar no prueban que el renderer del editor haya cambiado.
- Trabajar con candidatos aislados y preservar los prefijos y datos existentes.

Esta revisión fue documental: lectura de código, manifiestos, recibos y registros locales, junto con la captura del usuario. No se lanzó ni reinició UEFN, no se controló la interfaz y no se ejecutaron builds o pruebas de runtime. Los resultados históricos indicados abajo proceden de evidencia guardada, no de una nueva ejecución.

## 3. Qué se ha conseguido y qué demuestra

| Área | Evidencia y alcance | Límite pendiente |
| --- | --- | --- |
| Loader macOS 26 | Se documentaron Wine ARM64, ejecución x64 mediante FEX y workaround de `_pipe2` para un paquete construido para macOS 27. | No constituye una reconstrucción completa de todas las fuentes del paquete. |
| Gráficos básicos | Smoke tests históricos pasaron Vulkan, dispositivo D3D12 12.2 y clear/submit/fence offscreen en Apple M3. | No demuestran renderizado correcto de un nivel UEFN. |
| Inicio de UEFN | Candidatos alcanzaron selección D3D12/SM6, carga de shaders, compilación Verse e inicialización del motor. El último log vuelve a confirmar inicialización. | No demuestra un flujo completo de trabajo. |
| Autenticación | El resultado combinado del 13 de septiembre registra inicio de sesión Epic exitoso. | Revalidar autenticación y servicios al retomar; no inferirlo solo de la pantalla inicial. |
| Shaders Metal | Corrección de `__restrict` y retry de profundidad de corchetes pasaron pruebas específicas; el resultado combinado registra éxito del retry real. | No equivale a soporte general de todos los shaders ni SM6.6 completo. |
| Swapchain | DXGI parcheado pasó prueba con formato R10G10B10A2, tres buffers y flags `0x842`; el resultado combinado registra creación de swapchain del editor. | Presentación correcta de todo el editor y viewport sin verificar. |
| Interfaz | Captura del usuario: selector de proyectos visible, diálogo parcialmente oculto y progreso visible en 0 %. | Abrir un proyecto y usarlo sigue pendiente. |
| macOS 27 | Existe candidato separado. | No se verificó ejecución en un host macOS 27. |

Los resultados de PS5, validación y apertura mencionados en la sección **Historical Intel/Rosetta proof of concept** del README pertenecen a otra ruta. No trasladar esos éxitos a la migración ARM64.

## 4. Candidato más reciente: identificación para reproducir

El recibo v3 selecciona estos componentes. Son rutas locales; **no se garantiza que sobrevivan a una limpieza de temporales**.

| Componente | Ubicación |
| --- | --- |
| Runner | `scripts/candidates/run_uefn_sync_config_candidate.py` |
| Runtime aislado | `/private/tmp/uefn-sync-config-runtime` |
| Prefijo | `/private/tmp/uefn-cef-paint-candidate-prefix-v2` |
| Manifiesto de ntdll | `/private/tmp/uefn-wine-sync-config-build/manifest.json` |
| Recibo de parche CEF | `/private/tmp/uefn-cef-paint-patch-receipt-v2/receipt.json` |
| RHI | `.runtime/build-inputs/vkmt-reconstruction/candidate/rhi-dxvk-patched-swapchain` |
| CPU | `.runtime/build-inputs/vkmt-reconstruction/candidate/providers-dispatcher` |
| Shim Metal | `.runtime/build-inputs/metal-restrict-shim/libUEFNMetalRestrict.dylib` |
| Recibo y salida | `/private/tmp/uefn-cef-paint-run-v3/run.json` y `launcher.log` |

Hashes registrados, conservados aquí para identificar el candidato aunque desaparezcan los recibos:

```text
ntdll ARM64X:
28b2fea0cc2103b307b4a0aae0b66ecac78d1fa71974cf019ab7e9b77caeff13
Shim Metal:
f6606172206320564adc192f64784242649183e12995f645afd0c0e2243e6517
Engine original antes del parche CEF:
0c6967c67bfe41e4cfe4d20609db9d5d84a685bc062906bdbc32d2a59840b121
Engine después del parche CEF:
7fe78034fdf8e690bb621b05c54671e3f7e90df6a7a59ba2d239dc5e96fc3d8a
```

Estos hashes fueron leídos de los recibos; no se recalcularon sobre las bibliotecas instaladas en esta revisión. El manifiesto de ntdll declara explícitamente: `Windows ARM64X ntdll only; Unix runtime reused`.

Argumentos registrados: archivo `.uefnproject` del ensayo histórico, `-d3d12`, `-r.RayTracing=0`, `-r.CEFGPUAcceleration=0`, `-nohighdpi`, `-nocefaccelpaint` y `--disable-stack-profiler`. El runner fija `VKD3D_CONFIG=nodxr`, feature level `12_2` y shader model `6_6`. También habilita entradas diagnósticas de sincronización; el parche intenta mantener la recuperación específica de Steam desactivada para UEFN.

**No confundir candidatos:** `scripts/candidates/run_uefn_startup_candidate.py` y `.runtime/build-inputs/uefn-startup-fixes/artifacts/manifest.json` preservan el candidato anterior **v5**, con otro conjunto de DLL y shim de reintento de ejecución. No reproducen automáticamente el v3 más reciente de la serie `cef-paint`. Los números de versión pertenecen a series distintas.

## 5. Correcciones existentes y limitaciones

1. **Excepciones FEX/ARM64EC.** `fex-arm64ec-dispatcher-exception.patch` permitió expresar como excepción guest un fallo que antes entraba en el unwinder nativo. El reproducer acotado pasó; UEFN expuso después otros fallos. No es una solución general de excepciones o suspensión de threads.
2. **Exportación KMT y shared handles.** Los parches VKD3D evitan llamadas a procedimientos Vulkan ausentes. Devolver `DXGI_ERROR_UNSUPPORTED` evita un crash, pero no implementa memoria compartida Windows ni entrega de texturas CEF. El guard de KMT y el guard de `CreateSharedHandle` cubren rutas diferentes. Verificar qué DLL contiene cada candidato antes de combinarlos.
3. **Memoria reservada y shaders.** El workaround de buffers usa almacenamiento committed; no implementa sparse residency. El shim conserva `__restrict` y reintenta el error de profundidad con `-fbracket-depth 2048`, usando una propiedad privada comprobada en runtime. Conservarlo como workaround dependiente de versión.
4. **DXGI.** Se adaptó DXVK a MoltenVK para crear el swapchain requerido, con D3D8–11 deshabilitados en ese build. Falta verificar el viewport real.
5. **CEF InitOnce.** Hay un puente y artefactos preservados (`scripts/candidates/cef_once_bridge.py`, `native/macos26/shims/cef-once-bridge.c`). Su éxito aislado no demuestra que todo CEF funcione dentro del editor.
6. **Sincronización Wine.** `wine-sync-startup-config.patch` mueve lecturas de configuración al arranque para evitar acceso al entorno/PEB desde rutas de espera y restringe la recuperación Steam. Existe build parcial ARM64X; verificar estabilidad y reproducibilidad del conjunto.
7. **Pintado software CEF.** `scripts/candidates/patch_uefn_cef_software_paint.py` modifica un punto específico de la DLL Engine para forzar el flag cacheado `nocefaccelpaint`. El recibo conserva hashes y bytes. Es un parche binario de una versión concreta; no aplicarlo a otras versiones por offset sin validación. Desactivar aceleración CEF y forzar pintado software son controles distintos.
8. **Profiler y retry de ejecución.** La investigación previa relacionó un stall con `StackSamplingProfiler`, `NtGetContextThread` y una trampa `brk #0xCAFE`. Desactivar el profiler es un intento de evitar el disparador, no una reparación general de FEX. El runner reciente no carga el shim experimental de retry de ejecución; no reintroducirlo por copiar una receta antigua.

## 6. Pendientes priorizados y criterio de cierre

| Prioridad | Trabajo pendiente | Cómo demostrar que quedó resuelto |
| --- | --- | --- |
| P0 | Preservar el candidato reciente y su receta fuera de temporales. | Manifiesto conjunto de runtime, CPU, RHI, shim, Engine y CEF; inputs y orden de parches; reconstrucción en un prefijo nuevo. No basta el manifiesto v5. |
| P0 | Diagnosticar apertura en 0 % y región negra. | Correlacionar la misma ejecución con logs de apertura, muestras del GameThread/RenderThread/CEF y observación del usuario. Identificar una espera o fallo concreto; después verificar un proyecto abierto y una UI interactiva. |
| P1 | Validar presentación y fallback software CEF. | Paneles y diálogos legibles, sin zonas negras persistentes; navegador funcional. Probar entrega de píxeles y presentación por separado. |
| P1 | Consolidar sincronización y suspensión ARM64EC. | Reproducer acotado de suspensión y varias aperturas completas sin loop de unwind ni threads principales desaparecidos. Evitar declarar causalidad por mera ausencia de un mensaje. |
| P1 | Verificar compatibilidad real de shaders y memoria. | Cargar un nivel representativo, renderizarlo y editarlo sin PSO fatales; medir memoria. Anunciar SM6.6 mediante configuración no implementa capacidades ausentes. |
| P1 | Completar flujo de proyecto. | Crear/abrir, editar, compilar Verse, guardar, cerrar y reabrir con cambios conservados; luego validación, URC y sesión de juego. |
| P2 | Reducir tiempo y consumo después de estabilizar. | Comparar arranques fríos/calientes y footprint bajo el mismo proyecto. Se registraron 32–33 GiB en ensayos anteriores; no son mediciones del último candidato ni de VRAM exclusivamente. |
| P2 | Actualizar documentación y launcher general. | Una receta canónica reproduce el mejor candidato sin selección manual de temporales; README y estados de versión coinciden con evidencia nueva. |

No hay una causa raíz demostrada para el estado de la captura. Los errores históricos de shared handles, suspensión y shaders son fronteras conocidas; no deben presentarse como diagnóstico confirmado del bloqueo actual.

## 7. Orden recomendado al retomar

1. Leer este informe y ejecutar `git status --short`. La revisión encontró cambios previos en README, launchers y tests, además de muchos scripts/parches sin seguimiento. El HEAD era `05ddb533bf60f33ebd3db2fc5ac69446fadacca5`; **HEAD no contiene por sí solo el estado experimental descrito**.
2. Comprobar que siguen existiendo las rutas de la sección 4. Preservar artefactos y recibos antes de limpiar `/private/tmp`. `.runtime/`, `logs/` y `build/` están ignorados por Git; un clon del repositorio no los recupera. Guardar logs privadamente, pues pueden contener datos de cuenta y autenticación.
3. Verificar hashes y diferencias contra el runtime base. Capturar los hashes CPU/RHI realmente instalados, no solo las rutas seleccionadas. Documentar el estado exacto de CEF y del Engine modificado.
4. Revisar procesos existentes antes de iniciar otra instancia. Los PID de recibos son históricos y pueden reutilizarse; nunca detener procesos por nombre o por un PID antiguo sin verificar propiedad.
5. Con el editor cerrado y los inputs verificados, reconstruir una ejecución aislada usando la interfaz `--help` del runner reciente. Este runner modifica el prefijo candidato y aplica timeout: no es un comando de inspección. Elegir un directorio de salida nuevo, preservar D3D12 y dar margen respecto a los 820 segundos observados solo para inicialización.
6. Reproducir una sola apertura y obtener la evidencia del bloqueo descrita en P0. Pedir observación del usuario o autorización explícita antes de usar control de interfaz. No evaluar respuesta visual solo con el exit code.
7. Aplicar un cambio acotado, volver a probar la misma apertura y conservar el resultado, incluso si falla. Cuando funcione, completar el flujo de proyecto antes de declarar compatibilidad.

## 8. Mapa de evidencia y advertencias de lectura

- `README.md`: contexto general e historial Intel; su resumen del 13 de septiembre quedó atrás respecto a la captura y los candidatos posteriores.
- `config/native-runtime-versions.json`: conserva `uefn-startup-fex-blocked` para macOS 26; describe una frontera anterior, no todo el progreso posterior.
- `native/macos26/docs/UEFN-SM6-VKD3D.md`: reconstrucción de VKD3D, diagnóstico FEX/KMT y shaders.
- `native/macos26/docs/METAL-RESTRICT-SHIM.md`: shaders, DXGI y resultado combinado anterior de ventana blanca.
- `logs/native-uefn-macos26-20260913-145946-16786/combined-result.json`: login, swapchain, retry de shader, ventana blanca y ausencia tardía del GameThread.
- `logs/native-macos26-smoke-20260910-195927-89946/smoke-result.json`: referencia histórica de smoke test nativo, citada en README.
- `/private/tmp/uefn-cef-paint-run-v2/run.json`: terminación por timeout; `/private/tmp/uefn-cef-paint-run-v3/run.json`: selección del candidato posterior.
- Logs recientes del editor: dentro del prefijo v2, en `drive_c/users/<usuario>/AppData/Local/UnrealEditorFortnite/Saved/Logs/`. Son archivos mutables; una nueva ejecución puede reemplazarlos.
- `/private/tmp/uefn-handoff-20260914.md` y `/private/tmp/uefn-cef-once-continuation-20260913.md`: investigación anterior, útil como historial. Sus instrucciones y PID corresponden a aquel momento, no son autorización actual ni estado vivo.
- Captura original: carpeta Downloads del usuario, nombre indicado en la sección 1. No se copió al repositorio; conservarla junto con un respaldo si se necesita evidencia visual portable.

El informe conserva resultados y límites, pero **no sustituye un respaldo de los binarios, fuentes y registros locales**. No se implementaron correcciones ni se hizo commit durante esta revisión.

## 9. Aprendizajes para futuras sesiones

- Separar runtime ARM64, traducción x64, dispositivo D3D12, swapchain, píxeles visibles y flujo de proyecto: cada etapa necesita su propia prueba.
- Los sucesivos workarounds exponen fallos posteriores. Que una excepción desaparezca no demuestra estabilidad del editor.
- La configuración de aceleración CEF no garantiza el modo de pintado real; conservar evidencia de ambos controles.
- Los candidatos más recientes avanzaron más que la documentación principal, pero dependen de temporales. La siguiente mejora práctica es preservar una receta conjunta antes de seguir acumulando variantes.
- Las pruebas Metal específicas y los recibos con hashes ayudaron a delimitar cambios; los resultados históricos de otra arquitectura no sirven como validación de esta ruta.
