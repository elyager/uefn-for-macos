> Registro histórico. Las rutas y comandos de experimentos retirados se conservan como referencias de lo que se hizo; sus artefactos se eliminan durante la limpieza del 3 de octubre de 2026. La selección vigente de Rosetta y Apple Silicon está en [la guía actual](../../README.md) y [el registro de limpieza](LIMPIEZA-2026-10-03.md).

# Recuperación local de UEFN — 2 de octubre de 2026

Actualización posterior a la [auditoría completa](AUDITORIA-2026-10-02.md), autorizada por el usuario. Los timestamps de los recibos están en UTC y corresponden al 3 de octubre.

## Resultado de archivos

Se recuperaron las carpetas Fortnite del prefijo nativo y del candidato CEF v3 mediante clones APFS de la fuente local verificada. No fue necesario descargar ni reinstalar UEFN. Se conservaron los prefijos existentes, sus registros y los proyectos del usuario.

| Destino | Verificación antes del parche CEF |
| --- | --- |
| `.runtime/prefixes/vkmt-macos-26/drive_c/Program Files/Epic Games/Fortnite` | 15.426 archivos, 108.429.210.473 bytes; 12.571 SHA1 de manifiestos correctos; 489 contenedores correctos |
| `build/private-candidates/uefn-cef-paint-v3/prefix/drive_c/Program Files/Epic Games/Fortnite` | Los mismos hashes y contenedores correctos; un `.DS_Store` adicional de 6.148 bytes, conservado |

Los 108 `plugInfo.json` encontrados son idénticos a la fuente. Esto conserva las 51 desviaciones USD documentadas en la auditoría; no demuestra que esas modificaciones sean originales de Epic. Las 78 ausencias opcionales de Fortnite siguen excluidas según los tags de la instalación auditada.

En el candidato se reconstruyó el parche de pintura CEF en software. La DLL Engine resultante tiene SHA256 `7fe78034fdf8e690bb621b05c54671e3f7e90df6a7a59ba2d239dc5e96fc3d8a`, exactamente el del candidato histórico. La DLL original del prefijo nativo permanece sin ese parche. El manifiesto histórico se conservó; el nuevo recibo corrige su error de transcripción del hash de `xtajit.dll` y usa rutas actuales.

CEF es el navegador embebido que utiliza UEFN para parte de su interfaz. Su pintura en software es una variante experimental de presentación; el renderer del editor sigue siendo D3D12.

## Lanzador y diagnóstico

1. El lanzamiento D3D12 ya inicializa el estado opcional DXMT y deja de fallar con `UnboundLocalError` antes de ejecutar Wine.
2. La configuración CEF se coloca en todas las secciones `[ConsoleVariables]`, incluidas las repetidas, preservando las otras secciones del INI.
3. Los hashes CPU del lanzador coinciden con los manifiestos de los paquetes VKMT original y derivado y con el script que realmente instala los proveedores. Se mantuvo la comparación estricta; no se promovieron los proveedores experimentales del candidato CEF al prefijo principal.
4. UEFN Manager se recompiló para ARM64. Sus acciones son Prepare, Check, Launch y View Logs. Prepare copia una carpeta ausente; no promete actualizar ni reparar una instalación parcial. Launch usa el prefijo canónico con D3D12, no el candidato CEF de esta prueba.
5. El probe AppKit solo lee propiedades de teclado para eventos de teclado. El original lanzó una excepción al recibir un evento de ratón; el nuevo aceptó y reenvió cinco eventos sintéticos de ratón, scroll y teclado.
6. Los timeouts del smoke test decodifican stdout/stderr antes de serializar JSON, incluso si contienen UTF8 inválido.

Prepare y Launch mantienen un lock del proyecto y rechazan un ejecutable UEFN activo antes de modificar proveedores. Check y dry run siguen disponibles sin ese lock ni inspección de procesos. El rechazo muestra solo el PID, sin argumentos de autenticación.

Con el Mac desbloqueado se cerró la instancia anterior del Manager y se abrió la aplicación ARM64 recompilada. Se observaron las cuatro acciones actuales; Check pasó antes y durante la ejecución del editor. Launch mostró el comando nativo D3D12 y rechazó correctamente el editor activo con PID 26305. Esto verifica la interfaz, el enrutamiento y el guard; el lanzamiento utilizable del editor canónico sigue pendiente. [Recibo de comprobación visual del Manager](../logs/recovery-20261002/editor-run-unlocked/manager-ui-verification.json).

## Comprobaciones

- `bin/run-native-uefn.sh --macos 26 --check`: pasa con los archivos y proveedores recuperados. Este comando comprueba una selección de archivos; la verificación de contenido completa anterior es evidencia separada.
- `bin/test-translation.sh --check`: pasa después de recuperar el DXC incluido con UEFN. Comprueba inputs, no ejecuta los workloads. Los fallos de inicialización del prefijo de la suite observados en la auditoría siguen siendo un seguimiento independiente.
- Suite Python final: 105 tests, todos correctos; incluye rechazo de mantenimiento concurrente, pins CPU, INI repetido y timeouts con output binario.
- Manager: typecheck Swift, build ARM64 y verificación de firma correctos; apertura, acciones visibles, Check y rechazo de Launch concurrente comprobados en vivo.
- Probe: compilación ARM64 con warnings como errores y prueba de eventos sintéticos correctas; interacción real en UEFN pendiente.

## Pruebas D3D12: progreso registrado y observación visual

### Primera ejecución con el Mac bloqueado

Se lanzó el candidato CEF recuperado con su Wine ARM64/FEX, proveedores CPU/RHI preservados y probe corregido. Se usó el runner mantenido, el proyecto de ese ensayo y un límite de 1.500 segundos. No se utilizó Rosetta, CrossOver ni fallback D3D11.

Observaciones verificadas durante la prueba:

- El proceso real tiene `Code Type: ARM64`.
- Se cargaron el ntdll del candidato, MoltenVK, el shim Metal y el probe reconstruido desde sus rutas previstas.
- El log alcanzó inicialización D3D12 y shader platform `PCD3D_SM6`.
- No se observaron errores de contenedores ausentes ni un fatal error en ese punto.
- Se observaron warnings Slate para iconos Android/IOS y un FlatButton de MeshPartition. Esas cinco rutas sueltas tampoco existen en la fuente ni en los manifiestos Epic. Los iconos Desktop/Windows y el FlatButton común suministrados sí están presentes. No son archivos requeridos perdidos al recuperar; su impacto en la UI y el contenido interno de los paks no se verificaron.
- El log alcanzó `FValkyrieFortniteEditor::OnPostEngineInit - Editor is ready.`. El mayor contador de frames observado fue 3; no demuestra una UI que responda.
- Los samples del proceso registraron footprint físico de 21,0 GiB y luego 29,0 GiB, con pico de 29,1 GiB en el segundo sample. Son observaciones puntuales, no una prueba de fuga de memoria. Superan la RAM física de 16 GiB del host.

La apertura utilizable del proyecto no se verificó en esta primera ejecución. El Mac bloqueado impidió observar e interactuar con sus ventanas. Tras 667,84 segundos (~11 minutos) se terminó únicamente el PID del editor iniciado para esta prueba, después de verificar su identidad, para liberar su uso de memoria. El resultado `exit_code: -15` corresponde a ese SIGTERM controlado: no fue un crash ni un timeout. El recibo conserva `startup_verified: false`. Al cerrar esa ejecución no quedaron procesos de su candidato ni del monitor de disco activos. No inferir éxito visual o hang de esta ejecución.

### Ejecuciones con el Mac desbloqueado

La segunda prueba, PID 26305, duró 8 minutos y 49 segundos. Se observó una ventana Wine transparente sin contenido UEFN visible; el log permaneció en frame 0 y no alcanzó `OnPostEngineInit`. El control del ordenador no pudo identificar ese proceso Wine sin bundle. Después de verificar su identidad se detuvo solo ese PID para repetir con una identidad de aplicación reconocible. El cierre fue controlado, sin timeout ni una conclusión de hang basada en esos tiempos. [Recibo de la ejecución](../logs/recovery-20261002/editor-run-unlocked/run.json) y [cierre controlado](../logs/recovery-20261002/editor-run-unlocked/controlled-stop.json).

La tercera prueba, PID 27591, utiliza el mismo loader Wine ARM64, copiado byte a byte dentro de un bundle local. Su SHA256 es `334122ba9c93fdc9624fe2ef7138ef6c4000b7bb9ab25e7af3e388ba1d9dbd5d`. El único cambio del comando es `argv[0]`; el runner mantenido, el entorno y los proveedores del candidato se conservan. La identidad `com.elyager.uefn-native-candidate` permite ahora identificar la aplicación mediante el control del ordenador. [Procedencia del bundle](../logs/recovery-20261002/ui-bundle/bundle-receipt.json) y [cambio del loader](../logs/recovery-20261002/editor-run-bundled/loader-bundle.json).

El splash de esta tercera prueba avanzó del 73 % (MetaHuman) al 75 % (Takes), 83 %, 87 % y 90 % (login), después a la obtención del perfil Creative y carga PostEngineInit de DynamicUIToolset/ValkyrieToolset. El log registró `Editor is ready` a las 06:25:29 UTC, aproximadamente 13 minutos y 11 segundos después del inicio, y login exitoso entre las 06:27:53 y 06:27:55 UTC. Los contadores del motor avanzaron, con máximo observado de 968 y vuelta al inicio del contador. Estos hitos no prueban presentación correcta ni interacción.

Después apareció la ventana principal `Unreal Editor for Fortnite`, de 1286 × 760 píxeles, completamente blanca. Se elevó y se hizo clic en ella mediante el control del ordenador; siguió sin selector ni viewport visibles. Escape cerró una ventana pequeña sin título y volvió a mostrar la ventana principal blanca: existe respuesta limitada a entrada, pero no una interfaz utilizable. Las muestras inspeccionadas del probe registraron `key=0`, `main=0` y contenido sin subviews; no registraron `WineMetalView`/`CAMetalLayer`. El probe solo inspecciona vistas hasta profundidad 4 y su propiedad `layer`, no todas las sublayers; esto no prueba la ausencia de toda superficie Metal. El foco y la creación/presentación de la superficie siguen como puntos de diagnóstico, sin causa raíz confirmada. [Observación visual y límites](../logs/recovery-20261002/editor-run-bundled/live-ui-verification.json).

**Resultado final: el editor no fue utilizable durante esta prueba.** El runner alcanzó su límite de 1.500 segundos y terminó su hijo exacto mediante SIGTERM. El recibo registra 1.500,64 segundos, `timed_out: true`, `exit_code: -15` y `startup_verified: false`; el runner devolvió 124. Este cierre por timeout no demuestra un crash ni identifica una causa raíz. La última captura conservaba la ventana principal completamente blanca. No se verificaron el selector utilizable, un viewport ni la apertura del proyecto de ese ensayo. No quedaron procesos del candidato, controles Notepad ni monitor de disco activos. [Recibo final](../logs/recovery-20261002/editor-run-bundled/run.json).

El workaround de foco ya tuvo un ensayo histórico el 15 de septiembre: `step3-white-v9-focus-method` registró `window_focus_fix: true`, diez intentos con `accepts-key=1`, `active=1`, `main=1` y `key=0`, y 16 registros de `WineMetalView`. Terminó mediante SIGTERM controlado, con `startup_verified: false`. Por tanto, no se presenta el parche de foco como una corrección establecida de la ventana blanca. [Recibo del ensayo](../build/private-candidates/uefn-cef-paint-v3/experiments/step3-white-v9-focus-method/run.json).

### Control independiente de interfaz Wine

Se ejecutó Notepad ARM64 con el mismo loader Wine en un prefijo separado, clonado solo con Windows y registros, sin Fortnite ni cachés Epic. Su bundle usa otra identidad, `com.elyager.uefn-gui-probe`. Se observaron menús y texto, y la entrada de teclado produjo `UEFN native GUI controlabc`; el control terminó con salida 0. Esto demuestra una interfaz básica Wine/Cocoa con teclado en este host. No prueba FEX x64, presentación D3D12, CEF ni interacción del editor UEFN. Su evidencia está incluida en el [recibo visual](../logs/recovery-20261002/editor-run-bundled/live-ui-verification.json).

Un segundo control solicitó Notepad AMD64 con los mismos proveedores CPU del candidato y mostró el texto introducido `X64 GUI control`. Su marca `Wine builtin DLL` permite reemplazo por un builtin del runtime; el sample y vmmap no identificaron un proveedor FEX ni la arquitectura de la imagen principal anónima. Se conserva como prueba de pintura/entrada con target x64 solicitado, sin afirmar ejecución FEX verificada. También terminó con salida 0.

El bloqueo de pantalla dejó de ser una limitación actual. Se conserva la separación entre el candidato CEF experimental y Launch del Manager, que utiliza la base canónica.

## Disco

Antes de la recuperación había aproximadamente 18,1 GiB libres. Los clones comparten bloques APFS: no requirieron otros 108 GB físicos por carpeta. Después de reconstruir Engine y los artefactos había 17,18 GiB libres. Durante startup el espacio libre descendió a aproximadamente 12–13 GiB y el sistema reportó unos 6,9 GiB de swap utilizado.

Hay espacio para esta recuperación por clon. Eso no demuestra espacio suficiente para una copia física independiente o una reinstalación completa. El monitor de la primera prueba tenía un umbral de 6 GiB y no necesitó intervenir. Al cerrar esa prueba quedaron **17,21 GiB libres**; durante startup se observaron aproximadamente 11,25 GiB libres. El margen de disco de una futura sesión debe incluir swap y cachés además de los archivos recuperados.

En la tercera prueba se observaron aproximadamente 9,73 GiB libres y samples de footprint de 21, 26, 29 y 32 GB, según las unidades reportadas por `footprint`, frente a 16 GiB de RAM física. No son una medición continua ni prueba de fuga. El monitor conservó su umbral de 6 GiB y no necesitó intervenir. Después del cierre quedaron **16,77 GiB libres**. La recuperación por clones está completada; ese margen no alcanza para otra copia física completa de los ~108 GB de contenido.

## Evidencia local

Los recibos nuevos están en `logs/recovery-20261002/`: `clone.json`, `integrity.json`, `cef-paint-receipt/receipt.json`, `candidate-manifest.json`, `window-probe/build.json`, `editor-run/`, `editor-run-unlocked/`, `editor-run-bundled/` y `ui-bundle/`. Estos artefactos privados permanecen ignorados por Git. Los logs brutos pueden incluir datos de autenticación de Epic; no publicarlos sin filtrarlos.

La [evidencia consolidada sin logs ni credenciales](audits/2026-10-02-recovery.json) conserva inventarios, resultados de hashes, procedencia de binarios, tests, milestones, cierre controlado y disco final. Los manifiestos/recibos históricos permanecen conservados.

La [verificación final con el Mac desbloqueado](audits/2026-10-02-live-ui.json) agrega Manager, procedencia del bundle, observaciones visuales, controles GUI, timeout y disco tras el cierre, sin logs brutos ni datos de cuenta.

## Próximo paso

1. La presentación mínima ya se aisló el 3 de octubre: el stack existente dibuja tres bandas RGBA8 y RGB10, con readback exacto e input comprobado en Mac. El candidato Madeira también presenta un clear completo RGB10; los clears parciales siguen fallando. El [ensayo Madeira](MADEIRA-2026-10-03.md) registra implementación, pruebas y límites del nuevo [probe visible](../native/macos26/probes/uefn-visible-present-test.cpp).
2. El control posterior con CrossOver/Rosetta, solicitado por el usuario, dibujó el selector con UEFN 42.10 y el ejecutable/Engine original idénticos al runtime canónico. El candidato CEF usa otro hash de Engine.dll. La repetición aislada con el Engine original, D3D12 y ARM64/FEX también mostró una ventana negra tras foco e input; terminó a los 11 min 54 s por el umbral de disco de 6 GiB. GameThread/RHIThread esperaban en Wine en la muestra actual. Identificar sus handles, callers guest y señalizadores, y correlacionarlos con swapchain/superficie, Slate y CEF. Verificar viewport y apertura del proyecto de ese ensayo antes de declarar el editor utilizable; los detalles y límites están en el [informe Madeira y control CrossOver](MADEIRA-2026-10-03.md).

Los packs recuperados no explican por sí solos la ventana blanca con login y readiness registrados. No hay evidencia que justifique reinstalarlos como siguiente intento de presentación.

## Aprendizajes de esta recuperación

- El helper de preparación instalaba proveedores CPU válidos, pero el lanzador conservaba pins antiguos. La comparación con los manifiestos y el helper permitió corregir el desacuerdo manteniendo la verificación estricta.
- Recuperar toda la carpeta ausente y reparar packs parciales son operaciones diferentes. El Manager expone la operación implementada sin prometer la segunda.
- APFS permitió recuperar dos carpetas de ~108 GB lógicos con menos de 1 GiB adicional inicial; el coste de swap al ejecutar el editor fue mayor que el coste de clonación.
- `Editor is ready` precedió login, perfil Creative y módulos PostEngineInit. Los contadores avanzaron sin demostrar píxeles presentados; la observación con el Mac desbloqueado confirmó después una ventana principal blanca.
- Una identidad de bundle hizo reconocible el mismo Wine para el control del ordenador. El control separado con Notepad verificó pintura básica y teclado, manteniendo pendiente la presentación D3D12/CEF de UEFN.
