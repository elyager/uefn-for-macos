# Validación del editor en Apple Silicon

## Estado vigente al 9 de noviembre de 2026

**Edición guardada en disco. Reapertura pendiente.** El candidato aislado inició UEFN con D3D12 SM6 y cero errores RHI. El 8 de noviembre se creó y guardó `NewMap` desde Blank. El 9 de noviembre se reabrió ese mapa, se duplicó un Player Spawn Pad en la UI y se verificó el nuevo paquete de actor en disco. El checkpoint editado se preservó en `.runtime/projects/AppleSiliconMap-WithSpawnPad/` al detener el ensayo. El [estado del proyecto](ESTADO-DEL-PROYECTO.md) detalla la evidencia y los límites.

El [registro del 8 de noviembre](AVANCE-APPLE-SILICON-2026-11-08.md) identifica el candidato, pruebas, evidencia y ensayo. El [registro del 22 de octubre](AVANCE-APPLE-SILICON-2026-10-22.md) conserva recuperación y rollback. Las secciones históricas no son instrucciones vigentes.

## Criterios acordados

1. Ejecutar UEFN, crear un mapa, colocar un objeto y guardar es el objetivo vigente; cerrar y reabrir debe comprobar que persiste. Se puede usar una copia aislada de SmallTest como proyecto contenedor; no equivale a recuperar MinimalTest.
2. La arquitectura elegida es Wine ARM64 + FEX + Madeira, con D3D12 hacia Metal. Se mantienen las restricciones de no depender de Rosetta ni CrossOver.
3. Un arranque lento es aceptable para esta primera verificación funcional. La optimización del arranque queda para después.
4. El proyecto por defecto es `.runtime/projects/SmallTest-Recovered/SmallTest.uefnproject`. En los ensayos del 8 y 9 de noviembre el argumento no evitó Home. Confirmar la ruta en OpenProject antes de atribuir resultados a una copia concreta.

La definición de editor utilizable está en [el glosario](../../CONTEXT.md). La elección del runtime está en [la decisión de arquitectura](../adr/0001-wine-arm64-fex-madeira.md).

## Evidencia requerida

La prueba debe observar la interacción real con el editor y verificar que la edición se guarda en el proyecto. Ver una ventana, crear un swapchain o superar un check de archivos no demuestra este resultado.

## Preparación comprobada

SmallTest se recuperó desde `.runtime/update-20261004/SmallTest-smoke` y el manifiesto selecciona `.runtime/projects/SmallTest-Recovered/SmallTest.uefnproject`. Sus archivos locales se verificaron y conserva bindings Epic. La copia saneada que permitió restaurar `/Applications/UEFN Rossetta.app` no contenía los proyectos ni la cuenta del wrapper perdido; no asumir que allí siga MinimalTest o que exista otra copia aislada histórica.

El baseline abrió SmallTest en Documents del usuario Wine por selección manual. Los proyectos y copias distintos requieren resultados separados; un check de integridad o una ruta solicitada no identifica por sí solo el mapa realmente abierto.

## Flujo de validación pendiente

1. En el relanzamiento con el proveedor BC aislado y D3D12, seleccionar la copia editada de SmallTest y confirmar en OpenProject la ruta efectiva.
2. Abrir `NewMap` y verificar en la UI que `Player 1 Spawn Pad2` se cargó desde el paquete externo guardado.

El control de versiones no forma parte de este primer resultado; debe comprobarse por separado.

## Resultado histórico del 4 de octubre de 2026

**No superada; proyecto anterior.** Se lanzaron Wine ARM64 + FEX + Madeira con D3D12 y la ruta de una copia temporal del proyecto usado entonces. La UI real avanzó por el splash y el login; la ventana principal apareció a los 18 minutos y 40 segundos, pero permaneció negra. No se comprobó la apertura del nivel, una edición, el guardado ni la reapertura. Esta observación visual no corresponde a MinimalTest.

La observación continuó casi diez minutos después de crear la ventana. El timestamp de Slate avanzó hasta otro tick, pero ese dibujo no terminó: el contador de juego quedó en 1.893, el de render en cero y las pasadas completadas de Slate en 194. Wine registró una excepción `c0000005` en un callback y posteriormente un stack overflow del thread `0024`, identificado antes como GameThread. Ese thread ya no aparece en la captura posterior de todos los threads de Windows ni en el sample nativo. La causa de las excepciones no está aislada; no se ha demostrado un deadlock permanente.

El test se detuvo a los 28 minutos y 35 segundos. Los procesos propios y el wineserver del snapshot fueron detenidos. Los 5.142 archivos originales conservan sus hashes; la copia de trabajo tampoco cambió. El check del runtime ARM64 instalado volvió a pasar.

La evidencia histórica y los scripts temporales están en `/private/tmp/uefn-lore-validation-20261004/`. No se aplicó un workaround al runtime ni se cambió la arquitectura.

## Ensayo posterior del proyecto anterior

En UEFN 42.10, el ensayo posterior alcanzó `Editor is ready`, pero el proyecto anterior no se abrió. Se capturó una excepción de ejecución `c0000005` en la dirección de stack `0x1000021EF90`, después del foco de ventana y la creación de Wine IME. La ruta de excepciones terminó en stack overflow del GameThread. Esta secuencia es una pista; no demuestra todavía que IME sea la causa.

Los controles sin aceleración GPU de CEF, sin XeSS y sin observador de ventanas no evitaron el fallo. La evidencia está en [el primer fallo capturado](/private/tmp/uefn-smalltest-20261004T063242Z/attempt-8/first-game-callback-fault.log) y [el recibo de ejecución](/private/tmp/uefn-smalltest-20261004T063242Z/attempt-8/run.json). Estos resultados corresponden a 42.10.

El siguiente diagnóstico planteado entonces era aislar la ruta de callback y verificar después apertura, edición, guardado y reapertura de MinimalTest. La corrección y el avance posteriores están en el registro vigente enlazado arriba.

## Comparación con UEFN 42.30

**Resultado histórico del proyecto anterior, antes de corregir FEX; en ese momento MinimalTest seguía sin apertura verificada en Apple Silicon.** El baseline 42.30 con Wine ARM64, FEX y D3D12 alcanzó `Editor is ready` y reprodujo el salto a `0x1000021EF90` del GameThread. Se detuvo por límite de 20 minutos. Un segundo ensayo con la bandera IME deshabilitada y comprobada en el PID real reprodujo la excepción después de `NtUserSetFocus`, antes de crear Wine IME, y terminó en stack overflow. La creación de IME no es necesaria para este fallo; deshabilitarla no es una corrección.

Pasaron siete controles pequeños de callbacks: x64 y ARM64 básicos, IME deshabilitado por API o bandera, contexto IME explícito y callbacks anidados con y sin IME. Estos controles no prueban el comportamiento del editor. Un `c0000409` adicional apareció en otro thread, en una instrucción `int 0x29` de Engine.dll; su causa sigue sin demostrar.

Los recibos, fuentes de los controles y límites están en [el informe 42.30](/private/tmp/uefn-smalltest-4230-20261004T195012Z/RESULTADO.md). En ese ensayo no se había promovido un workaround al runtime instalado. El siguiente ensayo planteado entonces capturaba los mensajes y callbacks de foco específicos del editor mediante los canales diagnósticos de Wine.

## Aprendizaje de la definición del alcance

Se separó la funcionalidad de la velocidad de arranque para comprobar primero el flujo de trabajo que importa: abrir, editar y guardar. La apertura directa permite verificar ese flujo sin ampliar la primera prueba al selector Home.

La copia anterior falló por placeholders de metadata del control de versiones. Comprobar los flags de los archivos por carpeta mostró que el nivel y los assets de trabajo estaban disponibles, y evitó confundir aquel fallo con la ausencia del proyecto usado entonces.

Observar más allá de la creación de la ventana permitió distinguir trabajo de arranque que sí termina de una falla posterior al comenzar el dibujo de Slate. Una ventana negra y contadores quietos no bastan para diagnosticar un deadlock: en esta prueba la captura posterior descubrió que el GameThread había desaparecido tras un stack overflow.

El observador por nombre puede omitir un thread cuyo nombre cambia. Se contrastó la lectura con una enumeración de todos los threads y con su identidad nativa anterior. El helper existente, sin filtro, permitió comprobarlo aunque el compilador guardado en las notas antiguas ya no estaba disponible.

En el estado del 4 de octubre, MinimalTest era el mapa de prueba vigente. Desde la recuperación del 22 de octubre se usa SmallTest porque MinimalTest no se encontró. Se conservan nombres y resultados de evidencia histórica para no trasladar éxitos o mediciones entre proyectos.
