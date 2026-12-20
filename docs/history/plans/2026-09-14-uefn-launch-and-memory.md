> Registro histórico. Las rutas y comandos de experimentos retirados se conservan como referencias de lo que se hizo; sus artefactos se eliminan durante la limpieza del 3 de octubre de 2026. La selección vigente de Rosetta y Apple Silicon está en [la guía actual](../../../README.md) y [el registro de limpieza](../LIMPIEZA-2026-10-03.md).

# Plan para ejecutar UEFN y cargar el proyecto en macOS

Fecha: 14 de septiembre de 2026. Base: `docs/ESTADO-DEL-PROYECTO.md`, parches y notas locales, y documentación oficial consultada para este plan.

## 1. Primera decisión: ¿son normales 30 GB de memoria?

**Es un consumo plausible, pero todavía no está demostrado que sea necesario ni aceptable en este candidato. La memoria pasa a P0, antes de seguir acumulando correcciones.**

Epic establece **16 GB de RAM como mínimo y 32 GB o más recomendados para el equipo** que ejecuta UEFN en Windows. Es una especificación del sistema, no un consumo esperado del proceso ni una validación de Wine en macOS. [Requisitos oficiales de UEFN](https://dev.epicgames.com/documentation/fortnite/install-and-launch-fortnite-creative-and-unreal-editor-for-fortnite).

La evidencia local aporta dos pistas:

- `native/macos26/docs/METAL-RESTRICT-SHIM.md` registra picos históricos de footprint de **28,6 y 32,0 GiB**, incluyendo memoria comprimida. No son mediciones nuevas del candidato CEF v3 ni equivalen a VRAM exclusivamente.
- `native/macos26/patches/vkd3d-proton-uefn-sm6.patch` convierte los buffers D3D12 reservados en recursos con almacenamiento committed. La nota documenta un buffer de **2 GiB** que puede consumir respaldo físico. Es un posible sobrecoste concreto; un buffer de 2 GiB no explica por sí solo 30 GB.

No confundir memoria virtual reservada, RSS residente y footprint. Tampoco sumar RAM y asignaciones gráficas como si siempre fueran consumos independientes. En este diagnóstico se debe identificar exactamente qué columna y qué proceso originaron la cifra de 30 GB. La presión de memoria, compresión y evolución del swap permiten evaluar el impacto sobre el Mac. [Cómo interpreta Apple la memoria en Monitor de Actividad](https://support.apple.com/en-gb/guide/activity-monitor/actmntr1004/mac).

**Conclusión provisional:** no hay evidencia suficiente para afirmar una fuga, pero tampoco para aceptar ese consumo como normal, especialmente sin un nivel abierto. Primero hay que distinguir carga útil, compilación temporal, sobrecoste del runtime y crecimiento sin progreso.

## 2. Objetivo y límites

Objetivo principal: abrir `MinimalTest.uefnproject`, ver y manipular su nivel, guardar, cerrar y reabrir con cambios conservados, dentro de un presupuesto de memoria sostenible para este Mac.

- Mantener Wine ARM64 + FEX para Windows x64 + D3D12/VKD3D + MoltenVK/Metal.
- Sin Rosetta, CrossOver ni fallback del editor a D3D11.
- Una instancia de prueba a la vez; candidatos aislados y un cambio por experimento.
- Preservar prefijos, proyectos, cambios locales y artefactos del candidato funcional más avanzado.
- No declarar una UI corregida por logs o exit code: requiere observación en vivo. La interacción será del usuario o mediante control de interfaz previamente autorizado.

Este documento planifica el trabajo: no se lanzó UEFN, no se midió su consumo actual y no se implementaron arreglos. La consulta de RAM instalada mediante `sysctl` fue denegada por el entorno; queda pendiente confirmar la capacidad del equipo antes de fijar un límite en GiB.

## 3. Secuencia de trabajo

### Paso 0 — Preservar la base de comparación

Prerequisito breve para poder investigar memoria sin perder el estado actual.

1. Confirmar que existen las rutas del candidato `uefn-cef-paint-run-v3` enumeradas en el informe. Copiar sus artefactos y recibos a almacenamiento persistente fuera de temporales, conservando permisos y datos privados.
2. Crear un manifiesto conjunto con hashes de Wine/ntdll, FEX, DXGI, D3D12, MoltenVK, shim Metal y Engine/CEF; registrar argumentos, variables, versiones, fuentes y orden de parches. Identificar componentes reutilizados y aquellos cuya reconstrucción sigue pendiente.
3. Verificar procesos vivos por ejecutable, hora de inicio y prefijo. No confiar en PID históricos ni cerrar procesos por coincidencia de nombre.

**Entrega:** candidato identificable y recuperable. No confundirlo con `startup v5`; no exigir reconstruir toda la cadena para empezar a medir.

### Paso 1 — Medir y clasificar la memoria (P0)

1. Confirmar RAM instalada, espacio libre, versión de UEFN, versión de macOS, proyecto y aplicaciones concurrentes. Registrar la línea base del sistema antes de iniciar el candidato.
2. Recoger una serie temporal ligera cada 10 segundos: PID y rol, RSS, CPU, footprint cuando esté disponible, compresión, swap y presión del sistema. Usar herramientas integradas como `ps`, `vm_stat` y `vmmap -summary`; reservar las capturas más costosas para hitos. Registrar unidades y no sumar memoria compartida de varios procesos como un total físico exacto.
3. Separar editor, Wine/FEX, CEF, compiladores de shaders y servicios auxiliares. Identificar bibliotecas realmente cargadas; las rutas del recibo no prueban por sí solas la procedencia del proceso vivo.
4. Marcar con hora los hitos: arranque, autenticación, inicialización, selector, solicitud de apertura, 0 %, nivel visible y cierre. Tomar snapshots de memoria antes y después de cada crecimiento grande.
5. Probar primero el selector sin abrir proyecto y después una copia de trabajo de `MinimalTest`, si el candidato permite llegar a esas etapas. No borrar cachés existentes: distinguir primera ejecución del candidato de reinicio con caché caliente y describir qué cachés están realmente frías.
6. Usar inicialmente una ventana máxima de observación de 30 minutos, ajustable por progreso verificable: el histórico ya tarda unos 820 segundos solo en inicializar. No esperar a agotar ese plazo si el sistema deja de responder. Ante presión roja persistente, swap creciendo rápidamente y pérdida de respuesta, capturar evidencia y cerrar de forma controlada la instancia verificada. Un timeout no es un crash.
7. Si se dispone de Windows, comparar la misma versión, proyecto, ajustes y estado de caché. Registrar RAM y memoria GPU por separado; esa comparación orienta, pero las métricas de ambos sistemas no son idénticas. Su ausencia no bloquea el diagnóstico local.

**Entrega:** tabla y curva por etapa con pico, valor estable, crecimiento en GiB/min, presión, delta de swap y tiempo de carga; clasificación razonada y límites de la evidencia.

| Resultado observado | Decisión |
| --- | --- |
| Pico durante shaders que se estabiliza al terminar, con UI útil y presión sostenible | Aceptar provisionalmente como coste de carga; reducirlo después si limita el equipo. |
| Crecimiento sostenido sin progreso, o acumulación reproducible en ciclos equivalentes | Investigar retención/fuga o bucle; no declararla solo por una cifra alta. |
| Gran aumento asociado a creación de buffers committed | Medir tamaños, vida útil y liberaciones de esa ruta antes de modificarla. |
| Footprint estable, pero presión/swap sostenidos impiden trabajar | Puede no ser fuga, pero es inaceptable para este equipo: reducir demanda antes de continuar pruebas largas. |
| Memoria estable y espera al 0 % sin presión significativa | Pasar al diagnóstico de apertura; la memoria deja de ser el bloqueo principal. |

**Criterio de salida:** saber qué representa la cifra y si limita la ejecución. Fijar entonces el presupuesto medido del equipo, reservando margen para macOS y otras aplicaciones; no inventar ahora un objetivo universal de 8, 16 o 20 GB.

### Paso 2 — Corregir el consumo atribuible (P0 si impide avanzar)

Aplicar solo la rama respaldada por el paso 1, de menor a mayor complejidad:

| Hipótesis | Comprobación | Cambio mínimo si se confirma |
| --- | --- | --- |
| Varias instancias o auxiliares retenidos | Relacionar procesos con cada ejecución y comprobar su cierre | Corregir ciclo de vida del launcher y de los procesos que inicia. |
| Buffers reserved → committed | Instrumentar creación/liberación, bytes vivos y pico; correlacionar con footprint | Corregir duplicados o retenciones; evaluar un ajuste soportado del subsistema solicitante antes de alterar el backend. |
| Compilación de shaders/PSO | Correlacionar pico con compiladores y comparar caché caliente | Conservar cachés compatibles y probar concurrencia menor si existe un control soportado; medir el coste en tiempo. |
| Recursos de proyecto/texturas | Medir los recursos de MinimalTest y observar asignaciones | Probar calidad o streaming mediante controles soportados en una copia, verificando contenido y renderer. |
| CEF/pintado software | Medir auxiliares y vida útil de superficies; repetir apertura/cierre de paneles | Corregir acumulación de superficies o procesos y verificar entrega de píxeles. |
| FEX/Wine o sincronización | Correlacionar crecimiento de regiones/threads con muestras y logs | Crear un reproducer y corregir la retención o bucle concreto. |

El fallback committed es una prioridad de investigación, no una causa raíz demostrada. No reducir arbitrariamente el tamaño solicitado ni anunciar sparse residency inexistente. Si la asignación completa resulta imprescindible y domina el consumo, estudiar primero capacidades reales del backend, alternativas abiertas y controles del motor. Implementar emulación sparse sería un cambio de arquitectura: presentar evidencia y alcance antes de acometerlo.

**Verificación:** comparar base y candidato en la misma etapa, proyecto y caché. Una reducción obtenida porque el editor ya no carga recursos no es una mejora. Revertir cada variante que no reduzca el coste atribuido o introduzca regresiones.

**Criterio de salida:** presión sostenible y consumo estable en la etapa alcanzable, o identificación precisa de la limitación pendiente. La verificación completa de memoria al editar se repite cuando abra el nivel.

### Paso 3 — Resolver apertura en 0 % y región negra (P0)

1. Reproducir una apertura correlacionando la misma ejecución, sus logs, memoria y observación visual. Revalidar login y servicios Epic.
2. Capturar varias muestras breves separadas en el tiempo de GameThread, RenderThread y CEF. Distinguir trabajo lento, I/O/red, compilación, espera entre threads y desaparición de un thread.
3. Tratar el 0 % y el rectángulo negro como síntomas separados hasta demostrar una relación. Comprobar si el diálogo está esperando una respuesta que no se pinta.
4. Según evidencia: reparar espera/suspensión ARM64EC, entrega de píxeles software CEF, error de proyecto o servicio. Mantener desactivado el profiler según la receta; no reintroducir el shim experimental de retry sin una prueba que lo justifique.
5. Si el fallo aparece al abrir MinimalTest, aislarlo en una copia del proyecto. Si aparece también antes de abrir el proyecto, concentrarse en runtime/editor.

**Entrega:** causa localizada, reproducer cuando sea viable y corrección acotada.

**Criterio de salida:** nivel de MinimalTest abierto y viewport interactivo observado; paneles y diálogos legibles. Un porcentaje que avance no basta.

### Paso 4 — Verificar gráficos, shaders y sincronización (P1)

1. Confirmar D3D12/SM6 en el proceso real, procedencia ARM64 del runtime y traducción FEX; verificar ausencia de Rosetta/CrossOver en la cadena utilizada.
2. Probar movimiento de cámara, selección, redimensionamiento y paneles CEF. Separar creación de swapchain de presentación correcta.
3. Corregir solamente los shaders/PSO que fallen al renderizar el nivel; preservar inputs para replay y comprobar el retry Metal dependiente de versión. Anunciar feature level 12_2/SM6.6 no demuestra soporte completo.
4. Si reaparecen shared handles, comprobar cuál de los guards ejecutó el candidato. Devolver unsupported evita una llamada inválida, pero no implementa la funcionalidad.
5. Ejecutar un test focalizado de suspensión/contexto ARM64EC si se modifica esa ruta y repetir tres aperturas completas para detectar recurrencia.

**Criterio de salida:** tres aperturas consecutivas sin crash, espera permanente ni pérdida de threads principales; viewport y paneles utilizables, sin fallos fatales de PSO en el nivel probado.

### Paso 5 — Completar el flujo de proyecto (P1)

1. Sobre una copia de trabajo: abrir MinimalTest, modificar un objeto, compilar Verse, guardar y cerrar limpiamente.
2. Reabrir y verificar que los cambios persisten. Repetir el ciclo tres veces y mantener una sesión de edición de al menos 30 minutos con medición de memoria.
3. Ejecutar validación del proyecto. Después comprobar URC y sesión Fortnite/PS5 como pruebas separadas; preparar cualquier envío remoto y ejecutarlo solo con autorización para esa acción.
4. No trasladar resultados históricos de Intel/Rosetta a esta ruta ARM64. Si falla un servicio externo, separar ese resultado del estado del editor local.

**Criterio de salida principal:** carga, edición, Verse, guardado y reapertura correctos, cierre limpio y memoria sostenible durante la sesión. **Cierre del flujo ampliado:** validación, URC y sesión de juego verificadas con evidencia propia.

### Paso 6 — Consolidar y reducir tiempos (P2)

1. Integrar la receta ganadora en el launcher general: versiones fijadas, verificación de hashes, validación del parche Engine y configuración explícita. Retirar la dependencia de rutas temporales.
2. Reproducir desde un prefijo nuevo sin alterar el existente. Documentar cualquier binario cuya reconstrucción desde fuentes aún no esté resuelta.
3. Comparar inicio y apertura con caché fría/caliente. Optimizar solo el tramo medido que domina el tiempo, conservando la prueba de memoria y funcionalidad.
4. Actualizar README, estado y manifiestos con los resultados reales y sus límites. Añadir pruebas pequeñas solo para las rutas modificadas.

**Criterio de salida:** una receta canónica reproduce el flujo sin selección manual de DLL ni dependencia de artefactos efímeros.

## 4. Registro por experimento

Guardar fuera del repositorio los logs privados, capturas y dumps; registrar en cada resultado:

- Identificador, fecha, hashes y único cambio respecto a la base.
- Proyecto, estado de caché, argumentos y procesos asociados, sin credenciales.
- Etapa alcanzada, tiempo, pico/meseta de footprint, presión y delta de swap.
- Resultado visual, error concreto, cierre normal/crash/timeout y decisión de conservar o revertir.

No se hace commit de este plan ni de artefactos de investigación sin solicitud explícita.

## 5. Decisiones y aprendizajes de esta planificación

- La memoria sube de optimización P2 a diagnóstico P0 porque puede impedir la apertura y confundir el análisis del bloqueo.
- Los requisitos de hardware de Epic no sirven como umbral de consumo de Wine.
- El fallback committed ofrece una hipótesis inspeccionable; hace falta medir sus bytes vivos antes de atribuirle el footprint completo.
- El candidato reciente debe preservarse antes de otra ejecución: los artefactos temporales y las series de versiones distintas dificultan comparaciones fiables.

**Siguiente acción concreta:** preservar e identificar el candidato v3 y obtener la primera curva de memoria por etapa, empezando por confirmar la RAM instalada y el origen exacto de los 30 GB reportados.
