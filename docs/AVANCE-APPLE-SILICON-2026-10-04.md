# UEFN Apple Silicon: mapa visible, corrección FEX y rendimiento pendiente

Fecha: **4 de octubre de 2026**, America/Hermosillo (UTC−7). Registro histórico de la corrección FEX. Para retomar, leer primero [el avance del 22 de octubre](AVANCE-APPLE-SILICON-2026-10-22.md): instalación recuperada, SmallTest en lugar de MinimalTest, controles de diagnóstico ya implementados y resultados del ensayo Low. Las rutas y próximos pasos de este documento describen el estado del 4 de octubre.

## 1. Resultado actual

**UEFN 42.30 abre y carga el mapa con Wine ARM64 + FEX corregido + Madeira D3D12 → Metal, según la observación del usuario en esta sesión. Se superó la pantalla negra en este ensayo.** El usuario informa que, una vez en el mapa, la interfaz responde lentamente y tarda mucho en procesar el ratón.

La apertura visible es un avance funcional. Todavía falta comprobar una edición, guardado, cierre y reapertura con el cambio conservado. También faltan mediciones de latencia y estabilidad en varias aperturas. No se declara todavía un editor suficientemente fluido para trabajar ni una solución general de todas las pantallas negras.

| Comprobación | Estado y fuente |
| --- | --- |
| Integridad del runtime y DLL corregido | Checks y SHA-256 comprobados antes de lanzar |
| Regresión de callbacks anidados | Original falla; corregido pasa; revertido vuelve a fallar, según recibos conservados |
| Renderer del editor | Log de esta ejecución: D3D12 con SM6, adaptador Apple M3 |
| Ventana y mapa visibles | Confirmación del usuario; no hubo nueva captura ni control de UI por el agente |
| Respuesta al ratón | Lenta, reportada por el usuario; sin medición de latencia |
| Editar, guardar y reabrir | Pendiente de comprobar |
| URC, Verse, validación y sesión Fortnite/PS5 en esta ruta | Pendientes; los éxitos del perfil Rosetta no verifican Apple Silicon |
| Cierre limpio | Pendiente; esta ejecución terminó por el timeout del launcher |

## 2. Configuración exacta del ensayo

Se ejecutó `./bin/run-native-uefn.sh`, que comprobó el snapshot y seleccionó el runtime Apple Silicon preparado, sin reconstruir ni instalar otro candidato.

| Dato | Valor |
| --- | --- |
| UEFN | 42.30, CL 58557680; Engine original |
| Runtime | Wine ARM64/ARM64EC, traducción del editor Windows x64 mediante FEX |
| Gráficos | D3D12 → Madeira → Metal; sin Rosetta ni CrossOver en esta ejecución |
| Proyecto seleccionado | MinimalTest, ruta indicada abajo |
| Perfil | `.runtime/apple-silicon/` |
| Manifiesto al arrancar, SHA-256 | `a6466471902451d61e812b8dc808eb07d12eabad51b5aef191ade53f24278fa1` |
| Inicio local | 19:17:34 del 4 de octubre; 02:17:34 UTC del 5 de octubre |
| PID registrado | 31565, histórico: verificar identidad antes de usarlo |
| Fin local | 19:42:36 del 4 de octubre; salida `-15`, `stopped_for: timeout` |
| Límite configurado | 1.500 segundos; el runner cerró su ejecución al llegar a ese límite |

Proyecto seleccionado por el manifiesto:

```text
/Applications/UEFN Rossetta.app/Contents/SharedSupport/prefix/drive_c/users/Sikarugir/Documents/Fortnite Projects/MinimalTest/MinimalTest.uefnproject
```

Los archivos Fortnite/UEFN se comparten con la instalación conservada en esa app. Su nombre y ubicación no implican cargar Rosetta: el launcher usó Wine ARM64 del perfil Apple Silicon. El proyecto se pasa mediante `Z:` y esta ejecución apunta al proyecto existente, no a una copia desechable.

Argumentos conservados:

```text
-d3d12 -r.RayTracing=0 -r.CEFGPUAcceleration=0 -nohighdpi -nocefaccelpaint --disable-stack-profiler
```

`startup_verified: false` en el manifiesto y el recibo es un marcador conservador del launcher, que no certifica interacciones. La confirmación posterior del usuario se registra aquí; no se modificaron esos artefactos para convertirla en una prueba automática.

## 3. Corrección reciente: identidad de frames FEX

El diagnóstico con LLDB aisló una restauración equivocada de RBP al volver de un callback nativo. `DefWindowProcW` retornaba con el RBP correcto; después, el dispatcher FEX ejecutaba `ldp x27, x29, [x11, #8]` y restauraba el RBP de un frame exterior. Dos callbacks anidados compartían la dirección de retorno RIP, pero tenían posiciones RSP distintas. La identidad basada solamente en RIP confundía esos frames.

La corrección conserva y compara **RIP + RSP** en las rutas dispatcher y JIT:

1. Guarda el RSP previo al retorno en el espacio libre `+0x48` del registro de frame de 128 bytes.
2. La deduplicación de frames anidados requiere coincidencia de RIP y RSP.
3. La restauración nativa compara RIP y `SP - 8`; esos ocho bytes corresponden a la dirección de retorno x64 ya retirada.

El constructor [fex_callback_fix.py](../scripts/runtime/fex_callback_fix.py) y los [helpers assembler](../scripts/runtime/fex_callback_guard.S) retienen una corrección reproducible para el hash exacto del proveedor local. Modifica cuatro instrucciones del emisor y añade 176 bytes en padding existente. Conserva tamaño de imagen, permisos PE, protecciones de pila y binarios UEFN. El árbol fuente exacto de este proveedor personalizado no está retenido localmente: el parche es binario y específico de versión, no una corrección portable por offsets.

| Identidad | SHA-256 |
| --- | --- |
| Proveedor original | `861ba7a22713ae68b8e253a67c1e3dc36b75f79eefb261918b00cb4e70d84eb2` |
| Proveedor corregido e instalado | `10a77243f31fe1d0ef21c0ebcedda110c9504d1cf62e185ceda2888d501793a0` |

DLL instalado: `.runtime/apple-silicon/prefix/drive_c/windows/system32/xtajit64.dll`. Se actualizó únicamente su hash en el manifiesto al instalar; el arranque posterior volvió a comprobar la integridad del snapshot.

### Pruebas ya realizadas

Estos resultados proceden de los recibos del trabajo previo, ahora preservados; no se repitieron durante esta actualización documental.

- Regresión retenida: proveedor original **FAIL**; candidato final **PASS**; prueba de dos hilos **PASS**; prueba posterior a instalar **PASS**.
- Secuencia causal adicional: original falla, corregido pasa dos veces, original restaurado vuelve a fallar.
- Reproducer con IME habilitado/deshabilitado, prueba con dos hilos, control ARM64 y control ABI de API directa: pasan.
- LLDB sobre el candidato final: 33 retornos/restauraciones, profundidad pendiente máxima 3; cero RSP sin inicializar, identidades equivocadas o restauraciones RBP incorrectas en esa traza.
- El constructor rechaza otros hashes y una salida que ya exista.

La primera variante que pasaba el test aún no guardaba/comparaba RSP en la ruta JIT anidada; no fue instalada. La revisión de la traza permitió completar ambos lados antes de promover el candidato final.

La regresión demuestra la causa y reparación del defecto de callbacks. La apertura del mapa después de instalar es consistente con haber eliminado un bloqueo real del editor, pero no se realizó un A/B completo de UEFN que atribuya todos los fallos históricos de pantalla negra a ese único defecto.

### Reproducción y rollback

Desde la raíz del repositorio, usando un directorio de salida nuevo y con el editor cerrado:

```sh
./bin/run-native-uefn.sh --check
python3 tests/fex_callback/run.py --output /private/tmp/fex-callback-followup
python3 tests/fex_callback/run.py --threaded --output /private/tmp/fex-callback-followup-threaded
```

La regresión necesita sesión gráfica desbloqueada y Zig. Sus límites y códigos de salida están en [la guía del test](../tests/fex_callback/README.md).

Respaldo original: `.runtime/fex-callback-backup-20261005T020621Z/`. Una reversión requiere cerrar el editor, adquirir el mismo bloqueo de operaciones del proyecto y restaurar **DLL y manifiesto juntos**, después ejecutar el check. No restaurar un archivo aislado ni aplicar el parche a otro hash. El diagnóstico detallado y el recibo de instalación están preservados en la sección 7.

## 4. ¿La lentitud viene del debugging?

**Hay diagnósticos activos, pero su impacto no está medido.** No se adjuntó LLDB en esta ejecución. El editor es el ejecutable Shipping y el log confirma `-D3DDebug = off` y `-D3D12GPUValidation = off`. No hay evidencia de que la latencia se deba a un debugger detenido o al modo de validación D3D12.

El launcher sí activa:

| Diagnóstico/configuración | Estado observado | Cómo interpretarlo |
| --- | --- | --- |
| `WINEDEBUG=+loaddll` | Trazas de carga de DLL | Posible coste, principalmente durante carga; medir |
| `DYLD_INSERT_LIBRARIES` + `UEFN_WINDOW_PROBE=1` | Inyecta `libUEFNWindowProbe.dylib`; registra ventanas e input | Candidato sencillo para un control sin observador |
| `VKMT_WOW64_SYNC_METRICS=1` | Configurado en el manifiesto | Posible coste de instrumentación; no cuantificado |
| Diagnósticos Madeira/DXMT | Logs `[madeira-d3d12]`, `[draw-dump]`, `[transient]`, `[perf]` | Hay instrumentación en los binarios; no se ha comprobado cómo desactivarla |
| `MADEIRA_FRAME_STATS=0`, `FEX_SILENTLOG=1` | Ya configurados | No silencian todos los diagnósticos observados |
| `--disable-stack-profiler` | Presente en los argumentos | Mantenerlo inicialmente; desactivar este profiler no convierte el runtime en una build sin instrumentación |

En la copia de logs preservada hay **26.089 líneas** del launcher: **15.544** del observador de ventanas y **945** trazas de carga de DLL. Es volumen diagnóstico comprobado, no una medición del tiempo que cuesta escribirlo.

## 5. Problemas y pistas actuales

| Prioridad | Hallazgo | Evidencia y límite |
| --- | --- | --- |
| P0 | Ratón e interfaz tardan en responder | Reporte del usuario después de cargar el mapa. Sin tiempos de entrada a respuesta ni FPS medidos |
| P0 | Flujo editar/guardar/reabrir sin comprobar | La apertura visible no completa este criterio |
| P1 | Inicio prolongado | El log registra inicialización de motor de **666,04 s** (11 min 6 s). No es el tiempo exacto hasta el mapa interactivo; no hay comparación fría/caliente |
| P1 | Esperas de sincronización durante frames | Un contador `[perf] ml1109` reporta **289,5 ms/frame** bloqueados en esperas de fences, **51 %** del wall time, y 102,8 consultas `GetCompletedValue` por frame. Es instrumentación interna con ventana de medida no validada de forma independiente; no es latencia del ratón ni benchmark controlado |
| P1 | Alineación de copias de texturas/mips | **5.234** entradas `LogRHI: Error:` con checks de dimensiones/alineación de bloques. Incluyen copias de mips pequeños de 1×1 y 2×2 contra dimensiones de bloque 4×4. No se identificó todavía si el origen es footprint, CopyBox o implementación del backend, ni su relación con la lentitud |
| P1 | Esperas por creación de PSO | El log contiene esperas de 100 ms por creación de pipelines. Pista para distinguir compilación inicial de lentitud persistente; sin atribución global |
| P1 | Estabilidad incompleta | Una entrada de `stack overflow` en el thread Wine `05f0`. No se identificó su PID/rol ni se demostró que repita el defecto de RBP corregido; no atribuirla automáticamente al GameThread |
| P2 | Cierre y límites del runner | `stopped_for: timeout`, salida `-15`. La terminación fue solicitada por el launcher a los 25 minutos; este resultado no demuestra crash espontáneo ni cierre limpio |

El log confirma la selección D3D12/SM6 y creación de swapchains. La presencia de eventos Cocoa del ratón demuestra que el observador recibe entrada, pero no mide cuándo la consume el editor ni cuándo presenta la respuesta. La declaración de memoria del adaptador D3D12 tampoco equivale al footprint real del proceso. No se midieron RAM, swap o presión de memoria en esta sesión.

## 6. Siguiente trabajo, en orden

1. **Completar una prueba funcional pequeña.** Conservar el runtime corregido y D3D12, trabajar sobre una copia de MinimalTest, abrir el nivel, modificar una propiedad o transformar un actor, guardar, cerrar y reabrir para verificar persistencia. Registrar si el input mejora después de terminar carga/compilación. Para una sesión manual, el launcher permite un límite mayor, por ejemplo `--timeout 3600`; no confundir su timeout con inestabilidad.
2. **Medir el mismo estado y probar sin observador.** Registrar tiempo hasta mapa visible, respuesta de un clic y movimiento de viewport repetidos, CPU, footprint y presión de memoria después de estabilizarse. Hacer un A/B pequeño conservando hashes, proyecto, caché y argumentos: primero quitar solamente el observador Cocoa en una configuración de ensayo; después controlar trazas de DLL/métricas por separado. El launcher actual las fija y no ofrece una bandera para apagarlas: pasar variables desde el shell no basta. Aún no se implementó este control. Si cambia la apertura o estabilidad, conservar ese resultado en vez de asumir que quitar logging siempre ayuda.
3. **Localizar la espera dominante.** Tomar muestras breves del proceso y correlacionar GameThread, RenderThread/RHI, FEX, Wine y fences Metal. Los 289,5 ms/frame hacen de la sincronización una pista concreta; confirmar quién espera, quién debe señalizar y si hay trabajo GPU o CPU pendiente antes de parchear. Medir el efecto de los diagnósticos Madeira solamente después de localizar controles reales en las fuentes o el proveedor exacto.
4. **Aislar los errores de textura y el stack overflow.** Reproducer D3D12 pequeño para upload/copy/readback de mips BC 8/4/2/1, con footprints y CopyBox válidos; comparar píxeles y errores. Identificar el thread `05f0` y su stack en una nueva reproducción. Separar estos defectos del callback ya corregido salvo que una traza pruebe la relación.
5. **Validar estabilidad antes de ampliar alcance.** Repetir apertura, edición y guardado en varias ejecuciones, incluyendo arranque con caché caliente. Confirmar cierre limpio y después Verse, URC y sesión de juego en Apple Silicon. Una optimización se cierra solo con mejora medida y verificada en UI, conservando el mapa visible y la persistencia del cambio.

Cada ensayo debe cambiar una sola variable cuando sea posible, conservar su comando y resultados, y mantener Wine ARM64 + FEX + Madeira/D3D12. No modificar protecciones de pila ni elevar capacidades gráficas declaradas para evitar checks.

## 7. Evidencia para retomar

La evidencia privada se copió fuera de la rotación de los tres últimos `native-*` a [logs/evidence/apple-silicon-20261004](../logs/evidence/apple-silicon-20261004/). Está ignorada por Git y requiere respaldo local independiente si se mueve o limpia este checkout. Los logs brutos pueden contener datos de cuenta; este documento conserva únicamente resultados seleccionados.

| Archivo | Contenido |
| --- | --- |
| [run.json](../logs/evidence/apple-silicon-20261004/run.json) | Comando, inicio, identidad del manifiesto y resultado del launcher |
| [launcher.log](../logs/evidence/apple-silicon-20261004/launcher.log) | Wine, ventanas, input y métricas Madeira |
| [editor.log](../logs/evidence/apple-silicon-20261004/editor.log) | D3D12, tiempos de inicialización y errores RHI |
| [profile-manifest.json](../logs/evidence/apple-silicon-20261004/profile-manifest.json) | Hashes, argumentos y entorno del perfil corregido |
| [callback-RESULTADO.md](../logs/evidence/apple-silicon-20261004/callback-RESULTADO.md) | Diagnóstico, causa, límites y rollback del callback |
| [callback-installation.json](../logs/evidence/apple-silicon-20261004/callback-installation.json) | Recibo de instalación y respaldo original |
| `callback-balanced-*.json` y `repo-*.json` en esa carpeta | Verificación de frames y regresiones original/corregido/threaded/instalado |
| [snapshot.json](../logs/evidence/apple-silicon-20261004/snapshot.json) | Fecha de captura y alcance de la evidencia |

Directorio original del lanzamiento: [native-20261005T021734158384Z](../logs/native-20261005T021734158384Z/). Diagnóstico original del callback: [RESULTADO.md](/private/tmp/uefn-callback-trace-20261004/RESULTADO.md). Los archivos adicionales de trazas LLDB siguen en ese temporal; la copia preserva el informe y recibos principales, no todo el directorio de investigación.

Esta actualización es documental: no modifica código, argumentos, DLL, manifiesto instalado ni proyecto, y no relanza el editor. La terminación por timeout corresponde a la ejecución iniciada anteriormente.

## 8. Aprendizajes de la sesión

- Los callbacks que comparten RIP necesitan identidad de pila para preservar frames anidados; valores de registros distintos por frame permiten detectar restauraciones equivocadas.
- Un test que pasa no sustituye la revisión de ambas rutas de guardado: la traza JIT detectó una primera variante incompleta antes de instalarla.
- El reporte del usuario permite avanzar de pantalla negra a mapa visible, manteniendo separados apertura, capacidad de guardar y rendimiento.
- Shipping y validación D3D12 apagada pueden coexistir con instrumentación intensa en el runtime; el coste debe medirse con un control pequeño.
- La rotación de logs y los temporales no son un archivo histórico fiable; se preservaron los recibos y logs principales antes de seguir con otros ensayos.
- El límite de 25 minutos puede interrumpir una sesión que alcanzó el mapa; el recibo de timeout debe distinguirse de un crash y de un cierre limpio.
