> Documento histórico conservado durante la limpieza del 3 de octubre de 2026. Los comandos, políticas y rutas describen el estado del ensayo en su fecha; no son instrucciones vigentes. Los artefactos, logs, fuentes y herramientas de las variantes retiradas se eliminan en esta limpieza. Consulte [la guía actual](../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# Diagnóstico GameThread → Slate → Render → Present, 2026-10-03

La causa más probable está en el trabajo CPU de GameThread bajo FEX, que no vuelve al tick/dibujo regular de Slate después de crear la ventana principal. El primer punto sin progreso observado es el siguiente tick/dibujo regular de Slate; no se llega a DXGI `Present`. No se identifica todavía la rutina guest concreta que retiene GameThread ni se demuestra un mutex permanentemente tomado.

## Evidencia que localiza el primer salto pendiente

- EngineInit terminó y Madeira creó correctamente el swapchain principal de tres buffers, 1286×760. Su HWND `0x2009c` coincide exactamente con la ventana principal de Slate; el flag de visibilidad cacheado es 1. El probe Cocoa también registra una WineWindow visible y un WineMetalView/CAMetalLayer no ocultos. El HWND secundario `0x1200b0`, oculto y de tamaño cero, es otra ventana.
- Las 45 lecturas posteriores abarcan **89,062 segundos**. `GFrameCounter=1924`, contador de render=0, pases completados de Slate=205, ambos timestamps de tick y el índice del drawbuffer permanecen fijos. `IsTicking=0`; los tres drawbuffers permanecen desbloqueados. GameThread está en simulación FEX en las 45 lecturas, con estados/PC guardados cambiantes.
- RHI tiene ambas colas vacías en 45/45 observaciones estables. Render tiene 43 tags de cabeza distintos; su cola normal alterna diez observaciones no vacías con vaciados posteriores. El pipe oscila entre cero y un comando. No se observa un backlog persistente ni se identifica un wake perdido.
- **Cero entradas en `Present`**, con trazas privadas completas desde startup. La creación de vista/layer y de buffers retorna `S_OK`. Por tanto no se inició `nextDrawable`, el commit de Present ni su callback de finalización.
- Los **1.316 QueueSignal** completan correctamente: 474 en la cola principal y 421 en cada una de las otras dos. Las **626 llamadas SetEvent** correspondientes a registros de fence retornan éxito, todas sobre `0x790`; no quedan valores enviados ni registros pendientes. Latencia máxima Signal→completion: 94,297 ms. Cobertura: fence n1–13467, Present n1–4 y native n1, sin huecos ni límite alcanzado.

Esto demuestra ausencia de producción regular de UI después de crear el swapchain. No demuestra que la rutina de dibujo no pudiera haber empezado internamente ni que todo trabajo de Render sea un comando Slate. El caller activo que demora el siguiente tick sigue sin resolver.

## Tabla de esperas y productores

Los IDs/handles siguientes pertenecen al ensayo ligero; no se reutiliza la identidad de handles de otros procesos.

| Thread | Objeto y espera | Caller resuelto | Productor esperado | Historia observada / interpretación |
|---|---|---|---|---|
| GameThread `0x24` | Ningún objeto Wine bloqueante persistente en postinit; ejecución FEX | Caller guest activo no resuelto; puntos nativos de `xtajit64!lock_shared`, compilación y lookup resueltos | GameThread debe terminar su trabajo actual y volver a tick/dibujo de Slate | 45 lecturas en simulación; contadores/timestamps de Slate fijos. Primer productor sin progreso observado. |
| RHIThread `0x214` | Event `0x48c`, auto-reset, no señalado, timeout infinito | Engine `+2225596` → retorno `+1f77001` → `+3fe4898` | Enqueue de tarea RHI: `+1f6ed30`, Trigger del evento pooled → SetEvent | Ambas prioridades vacías 45/45. En este ensayo no hay historial Wine NtSetEvent, pues sync se desactivó; el ensayo anterior completo sí conservó esa cadena. No hay tarea RHI pendiente identificada. |
| RenderThread `0x218` | Event `0x49c`, auto-reset, no señalado, 1 ms | Engine `+2225596` → `+1f77001` → `+3fe3f14` | Enqueue de render desde GameThread/TaskGraph; cuando procede, `FRenderThreadCommandPipe::EnqueueAndLaunch` | Consume tareas transitorias; cola avanza y vuelve a vacía. Un timeout de 1 ms permite progreso sin signal, por lo que esto no prueba cada SetEvent. |
| RHISubmissionThread `0x1e4` | Event `0x798`, auto-reset, no señalado, infinito | Continuación guest Engine `+cdf57f5`; wrapper exacto sin nombre exportado | RHI/CPU debe entregar trabajo de submission | Esta thread emite los 1.316 QueueSignal completados. Signal propio de `0x798` no trazado en el ensayo ligero; ahora no hay trabajo GPU enviado pendiente. |
| RHIInterruptThread `0x1e0` | Event `0x790`, auto-reset, no señalado, infinito | Continuación guest Engine `+cdf57f5` | Worker Madeira debe completar el fence registrado y llamar SetEvent | Worker `0x208` realiza 626 SetEvent exitosos sobre `0x790`; ningún registro queda pendiente. La vuelta de cada NtWait no se capturó en este ensayo. |
| Worker Madeira `0x208` | Event de trabajo `0xd34`, auto-reset, no señalado, infinito | Identidad de worker corroborada por instrumentación; caller nativo del wait no resuelto | QueueSignal/job enqueue debe entregar trabajo al worker | 1.316 job-complete y 531 worker-idle. No hay job enviado pendiente; el signal del evento de trabajo no tiene logging separado. |

La propiedad de `0x48c/0x49c` está verificada: `[taskStorage+188]` contiene un wrapper pooled, vtable Engine `+21443a38`; su `+10` apunta al FEvent real y al mismo HANDLE del wait nativo. La vaciedad requiere tags estables, head/tail con igual índice y `head.next` de índice cero. Comparar solo head/tail habría dado una conclusión insuficiente.

## Pista CPU más fuerte y límite de la atribución

| Muestra después de main | GameThread en `WritePriorityMutex::Mutex::lock_shared` |
|---|---|
| 1 / 2 / 3 | 16/355 (4,5 %), 12/420 (2,9 %), 16/394 (4,1 %) |
| 4 / 5 / 6 | 196/324 (60,5 %), 220/313 (70,3 %), 189/324 (58,3 %) |

La función exacta está en `xtajit64.dll +e42c..e5b8`, base cargada `0x6ffffa1e0000`, con símbolo COFF y desensamblado del proveedor preservado. Las PCs dominantes son ramas de resultado/reintento LL/SC; también incluyen rutas de éxito. Miden coste de adquisición y pueden reflejar mucha actividad de lookup/compilación, contención o reintentos, sin distinguirlos por sí solas.

Los callers comprobados usan al menos dos mutexes: `LookupCache::FindBlock` toma `GuestToHostMap::Lock`; `CompileBlock` y `ExitFunctionLink` toman `Context::CodeInvalidationMutex`. Falta capturar el puntero concreto, LR/caller nativo y las adquisiciones/liberaciones de writers. Los paths exclusivos están inlined; su ausencia como símbolo separado no demuestra ausencia de writers.

El wait previo de GameThread era `RtlWaitOnAddress`, un byte en `0x1593101d8` hasta que valiera cero, continuación guest Engine `+20e41fa`, función sin export `+20e4120..20e426c`. Su propietario/productor no se resolvió, pero terminó antes de postinit. No explica por sí solo el salto pendiente actual. Los frames VCRUNTIME/libxess retenidos por FEX son históricos y no prueban un bucle de excepciones activo.

## Ensayo, conservación y límites

1. El primer arranque se cerró a los 101,53 s para separar el stream crítico de Present/fences del ring de sync. El ensayo con sync separado llegó a `Editor is ready` pero se detuvo por el guard de disco a los 451,99 s, antes de EngineInit/main.
2. El ensayo útil desactivó exclusivamente el logging Wine sync; conserva threadname/module-load, consultas pasivas y todas las trazas privadas Present/fence. Engine, CPU provider, opciones y argumentos permanecen iguales. D3D12/Madeira, ARM64/FEX, `async-submit=0`, `fence-chain=1`; sin debugger ni suspensión.
3. Corrió **772,940 s (12m53s)** y terminó por `capture_complete`, bajo timeout de 900 s y guard de 6 GiB. Dos grupos de tres muestras nativas de un segundo, aproximadamente diez segundos entre muestras, y seis consultas completas: todos los retornos fueron 0. El poll postinit se cerró con SIGTERM al completar el intervalo previsto. El poll temprano de 60 s salió 0.
4. Los mapas JIT en disco se desactivaron para limitar I/O y retención. Se resolvieron los módulos/RVAs disponibles y los símbolos nativos del proveedor; las PCs JIT desconocidas no se presentan como callers guest. No se realizó comprobación visual de píxeles, foco, click o Tab en este diagnóstico.
5. Se detuvieron los PIDs propios y el wineserver de su prefijo privado; se verificó que no quedaban procesos de ese stage antes de eliminar su clon y el build temporal. Los diez hashes de fuentes preservadas coinciden tras cleanup; los siete hashes privados coincidieron antes de eliminar el stage. Engine original: `0c6967c67bfe41e4cfe4d20609db9d5d84a685bc062906bdbc32d2a59840b121`.

## Evidencia conservada

- [Poll completo](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/task-poll.txt), primera lectura en línea 9 y última en línea 229; [análisis pasivo](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/instrumentation/review-artifacts/passive-slate-handoff-analysis.json).
- [Trazas críticas](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/presentation-fence.log): creación main en línea 32793, buffers en 32799, WineWindow visible en 33722 y Metal layer en 33725. [Conteos/cobertura](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/instrumentation/slate-present-findings-light.json).
- [Primera muestra postinit](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/sample-1.txt), [última muestra](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/sample-6.txt), [consolidación](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/instrumentation/slate-handoff-final-analysis.json), [recibo de ejecución](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/run.json), [cleanup y hashes](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/cleanup-check.json).
- Fuentes/harness/recetas bajo [instrumentation](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/instrumentation/source-manifest.json); binarios y análisis grandes se conservaron comprimidos, verificando su SHA256 restaurado en [lossless-artifact-archive.json](/Users/elyager/projects/uefn-for-macos/logs/madeira-comparison/slate-handoff-20261003-light/lossless-artifact-archive.json). Los anteriores logs también se archivaron sin pérdida.

## Siguiente diagnóstico concreto

Capturar el caller guest activo de GameThread y la instancia de los dos mutexes FEX junto con sus writers. Ese dato debe distinguir trabajo guest muy lento/compilación repetida de un conflicto de sincronización que impide volver al loop UI. No hay evidencia para corregir el fence/Present de Madeira como solución a este intervalo.

## Aprendizajes de esta sesión

- Los eventos Unreal pooled necesitan una indirección adicional; sin ella, una desigualdad de punteros normal parece un propietario incorrecto.
- Un head/tail igual no prueba cola vacía; el enlace siguiente y su estabilidad son necesarios.
- Un stream crítico separado permite demostrar ausencia de Present sin perder startup por rotación; reducir sync no eliminó el consumo de disco por swap.
- Un porcentaje alto en el lock compartido FEX localiza coste CPU, pero no identifica por sí solo el mutex ni el writer.

Retención combinada de los cinco directorios de diagnóstico: **51.1 MiB / 128 MiB**. Disco libre tras cleanup: **10.25 GiB**. El worktree mantiene su estado previo; no se modificó código del repositorio.
