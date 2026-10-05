> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# Diagnóstico de la cadena GameThread/RHIThread — 2026-10-03

La evidencia favorece un problema en la producción de trabajo de CPU/UI bajo FEX. **No se reprodujo un GameThread detenido esperando un evento Wine en las tres muestras posteriores a la inicialización.** RHIThread estaba en su espera de trabajo del task graph; RenderThread repetía esperas de 1 ms. Todos los fences enviados que se capturaron completaron su trabajo.

La causa exacta y la primera dependencia incumplida siguen sin identificarse. El siguiente punto concreto que falta observar es la creación y ejecución de las tareas de Slate/Render después de crear la ventana principal: qué tarea debe producir GameThread y por qué no llega nuevo trabajo al renderizador. El coste del dispatcher/cache de FEX es un candidato medido, no un deadlock demostrado.

## Ejecución y límites

- Engine original, loader ARM64 y CPU FEX; renderer D3D12 → Madeira → Metal. Sin Rosetta ni runtime CrossOver.
- Ejecución útil: 2026-10-03T09:36:31.660375+00:00 a 2026-10-03T09:49:52.346660+00:00; 800.68 s (13m21s). Fin `capture_complete`.
- Timeout configurado: 900 s. Piso de disco: 6 GiB. Espacio al terminar el proceso: 7.504 GiB.
- Inicialización y swapchain principal de 1286×760 confirmados por los registros antes de las tres muestras.
- Tres muestras nativas de 1 s desde 2026-10-03T09:49:11.188730+00:00, separadas por 10.150 s y 10.207 s. Las tres terminaron con código 0; también las tres consultas pasivas.
- `async-submit=0` y `fence-chain=1` conservados; mismo proyecto y argumentos del candidato original.
- No se adjuntó un debugger al editor ni se suspendieron sus hilos para consultar contextos. Las consultas solo leen memoria/estado y duplican handles para inspección; no esperan, resetean ni señalan objetos del editor.
- No se tomó una captura visual de la ventana en esta ejecución; este resultado diagnostica la cadena de espera y no declara corregido el problema negro.

## Cadena observada

Los cinco handles de evento consultados eran **auto-reset y no señalados** en las instantáneas. Ese estado es esperado cuando un worker no tiene trabajo pendiente. Los IDs son de Wine; proceso del editor `0x20` (PID nativo 62532).

| Hilo / Wine TID | Objeto y espera | Caller confirmado | Productor esperado y observado | Historial observado / interpretación |
|---|---|---|---|---|
| GameThread / `0x24` | Ningún `NtWaitForSingleObject` sostenido corroborado en las 3 muestras | Ejecución FEX; estado guest cambia. PCs guardados: Engine `+0x204ffc4`, `+0x3ee2081`, `+0x7a1d159`; no son un contexto vivo estable | GameThread debe producir el trabajo de UI/Slate; la tarea exacta no está identificada | Activo durante las tres capturas. No hay handle bloqueante ni señal faltante que pueda asignarse a GameThread |
| RHIThread / `0x238` | Evento `0x490`, infinito, no alertable | Engine `+0x2225596` → `+0x1f77001` → `+0x3fe4898`; wrapper de evento y bucle del task graph | Scheduler del task graph al encolar trabajo. Últimos 32 intentos de señal: Foreground Worker #1 / `0x168` | Última señal antes de entrar en la espera final; ninguna nueva tentativa de señal registrada después. Espera de trabajo, no fence GPU |
| RenderThread 0 / `0x23c` | Evento `0x4a0`, 1 ms, no alertable | Engine `+0x2225596` → `+0x1f77001` → `+0x3fe3f14` → `+0x3fe490a`; bucle del task graph | Productor de tareas de render vía task graph; origen exacto pendiente | Sin `SetEvent` retenido para este handle; repetidos retornos `STATUS_TIMEOUT`. La espera termina normalmente cada 1 ms |
| RHISubmissionThread / `0x1f8` | Evento `0x7a0`, infinito | Engine `+0xcdf57f5` tras `WaitForSingleObject`; bucle de worker | GameThread / `0x24` y RHIThread / `0x238` | Últimos 32 intentos: 3 de GameThread y 29 de RHIThread; luego queda idle tras completarse el trabajo capturado |
| RHIInterruptThread / `0x1f4` | Evento `0x798`, infinito; compartido por registros de fences | Engine `+0xcdf57f5` tras `WaitForSingleObject` | RHISubmissionThread / `0x1f8` y worker Madeira / `0x224` | Ambos señalan el evento; hay retornos de espera exitosos. Las entregas de evento registradas por Madeira son exitosas |
| Worker de fences Madeira / `0x224` | Evento `0xe20`, infinito | `mad_fence_worker`, rama sin jobs, correlacionada por log privado + Wine + consulta | `queue_Signal`/RHISubmissionThread al agregar un job | Últimos 32 intentos de señal de RHISubmissionThread. Worker procesó todos los jobs capturados y quedó idle |

El wrapper Engine `+0x2225596` es la instrucción de retorno tras una llamada indirecta a **KERNEL32!WaitForSingleObject**, import IAT `+0x21347d70`; el handle se obtiene de `this+0x10`. La cadena RHI/Render se validó con el layout del thunk Wine y metadata x64 `.pdata`, no solo buscando punteros en la pila. El acceso a `FTaskGraphInterface::Get()` es el export exacto `?Get@FTaskGraphInterface@@SAAEAV1@XZ`, RVA `0x1f6fa80`. Los nombres de los bucles internos no exportados se infieren del código de pop/ejecución/espera de tareas.

## Fences y entrega de señales

- 12.298 registros privados únicos y consecutivos, `n=1..12298`, sin huecos; duplicados de salida eliminados.
- **1.202 operaciones Queue Signal y 1.202 jobs completados**, todos exitosos.
- **567 registros de espera de eventos y 567 entregas exitosas**.
- Ningún par `(fence,value)` enviado permanecía sin completar al terminar la captura.
- Máximo intervalo Signal → completion observado: **128,4 ms**.
- La actividad de fences cesó después de crear la ventana principal. Por sí sola, la ausencia de nuevas tareas no identifica qué productor falta.
- El worker `0x224` observa el serial GPU, completa el fence y hace `SetEvent`; el trace registra el resultado real de estas entregas. Esto comprueba que el transporte Wine/Madeira funcionó para los fences capturados.

No se encontró evidencia de un fence enviado que la GPU no completara ni de una entrega Madeira `SetEvent` fallida. Esto no prueba que la UI ya haya enviado todas las tareas que necesita.

## CPU/FEX y caller no bloqueado

| Muestra | Ticks GameThread | Ticks dentro de `lock_shared` FEX | Porcentaje |
|---|---:|---:|---:|
| 1 | 435 | 10 | 2,3 % |
| 2 | 495 | 15 | 3,0 % |
| 3 | 396 | 195 | 49,2 % |

Las muestras también recorren JIT/dispatcher/CompileBlock. Estar dentro de `lock_shared` no demuestra que un mutex esté permanentemente bloqueado; los tres perfiles son distintos. Las direcciones y RSP guest cambian y las consultas indican simulación FEX activa. El estado syscall guardado de las dos primeras muestras corresponde a `NtQueryPerformanceCounter`, no a una espera de evento.

El frame retenido `VCRUNTIME140_1+0x3b12` se resolvió al builtin x64 de Wine: `find_catch_block4` después de `RtlUnwindEx`, con metadata de `libxess`. FEX puede conservar frames de llamadas nativas tras un unwind no local. Es una ruta histórica de compatibilidad que merece inspección, **no evidencia de un loop de excepción actual**.

## Instrumentación y evidencia que falta

El primer intento de `trace+sync` se detuvo por su guard de tamaño a los 8,14 s: cientos de miles de trazas `RtlWakeAddressAll/Single` y un mapa FEX demasiado grande. El intento útil empleó copias APFS privadas. Solo se eliminaron dos instrucciones fuente `TRACE` en RtlWakeAddressAll/Single, sin modificar la lógica; ntdll nativo permaneció intacto. Madeira añadió logging opt-in acotado a 50.000 registros. Los binarios Engine no se modificaron.

El harness temporal quedó fuera del repositorio. El trace Wine se guardó en un anillo de 4×8 MiB. El mapa FEX usaba el PID decimal **Wine**, no el PID macOS: un supervisor verificó `Dispatch_36` para `perf-32.map` y conservó inicio/colas acotadas, truncando solo ese archivo de diagnóstico. Los otros dos mapas fueron identificados como CrashReportClient y su padre dentro del prefix propio, archivados y retirados de `/tmp`.

Limitaciones concretas:

1. Wine `sync` omite los handles devueltos por creación y los cierres; no permite reconstruir generaciones de handles. `NtSetEvent`/`NtResetEvent` muestran entrada de llamada, no resultado. No se confunde un intento con una señal exitosa; Madeira sí registra resultados reales y Wine registra retornos de espera.
2. Los mapas FEX son parciales y algunos rangos se solapan por cómo FEX registra subbloques con el tamaño del bloque completo. Quedan **295/435, 344/495 y 112/396** ticks GameThread sin resolver por el mapa. Una coincidencia de bloque no equivale a la instrucción guest exacta.
3. GameThread estaba en movimiento: sus registros guest guardados no constituyen un contexto coherente detenido. Los callers de las esperas estables de RHI/Render sí están validados.
4. No se capturó la tarea concreta de CPU/UI que debería generar nuevo trabajo de render. Tres lecturas adicionales para unir objeto FEvent a objeto task-thread se prepararon después de las muestras y no llegaron a ejecutarse antes del stop.
5. No se demuestra que la ventana permaneciera negra visualmente en esta ejecución, ni se observa el primer enqueue de Slate esperado tras crearla. Esa es la evidencia que falta para asignar la causa exacta.

## Preservación, limpieza y archivos

Los hashes anteriores/posteriores de los nueve archivos preservados coinciden; también los seis de las copias privadas mientras existían. Engine original: `0c6967c67bfe41e4cfe4d20609db9d5d84a685bc062906bdbc32d2a59840b121`.

El editor propio, sus helpers y su Wine server se detuvieron; el inventario posterior no encontró ninguno. Se retiró el stage APFS privado y los tres mapas temporales propios. No se detuvo ningún proceso ajeno. Al completar la limpieza quedaron aproximadamente **11,75 GiB libres**. Ambas ejecuciones juntas retienen **114,38 MiB**, por debajo del límite de 128 MiB; los valores exactos están en `cleanup.json`.

- [Registro de ejecución](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/wait-diagnostic-20261003-bounded/run.json)
- [Análisis de callers, unwind y mapas FEX](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/wait-diagnostic-20261003-bounded/final-analysis.json)
- [Historial completo de fences](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/wait-diagnostic-20261003-bounded/fence-history.json)
- [Análisis de metadata FEX/unwind](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/wait-diagnostic-20261003-bounded/postinit-fex-frame-analysis.json)
- [Receipts de instrumentación](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/wait-diagnostic-20261003-bounded/receipts/diagnostic-stage.json)
- [Limpieza y tamaño final](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/wait-diagnostic-20261003-bounded/cleanup.json)

Los logs brutos/editor son locales y pueden contener datos de cuenta; no forman parte del resumen compartible. No se rerunearon los 21 tests anteriores porque no se cambió la implementación del repositorio. La verificación de esta sesión fue el compile de instrumentos, las consultas pasivas exitosas, las muestras nativas y la cadena real de fence/señal/retorno.

## Aprendizajes

- Esperar en NtWaitForSingleObject es normal para workers idle; el caller del task graph y el historial de señales separan esa espera de una dependencia GPU.
- El mapa de esta compilación FEX nombra procesos con el PID Wine y requiere retención acotada.
- Helpers ARM64 con CRT mingw deben respetar los registros TEB x18/x28; el entrypoint sin CRT evitó la violación de ABI observada.
- Los frames FEX retenidos después de un unwind no local no deben interpretarse como una pila activa de excepción.
