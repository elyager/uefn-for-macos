# Validación del editor en Apple Silicon

## Estado vigente: 4 de octubre de 2026, después de corregir FEX

**Apertura del mapa confirmada por el usuario; pantalla negra superada en este ensayo con UEFN 42.30.** La interfaz y el ratón responden lentamente. Editar, guardar y reabrir con persistencia siguen pendientes, por lo que el criterio completo de editor utilizable aún no se ha cerrado.

El [registro vigente de hallazgos y siguientes pasos](AVANCE-APPLE-SILICON-2026-10-04.md) identifica la corrección instalada, el lanzamiento de MinimalTest, las pruebas de callback, la evidencia privada preservada y las pistas de rendimiento. Las secciones de resultados históricos de abajo describen ensayos anteriores a esta corrección; sus pendientes de diagnóstico no son el siguiente paso actual.

## Criterios acordados

1. Abrir MinimalTest, realizar una pequeña edición y guardar el cambio constituye el primer resultado útil.
2. La arquitectura elegida es Wine ARM64 + FEX + Madeira, con D3D12 hacia Metal. Se mantienen las restricciones de no depender de Rosetta ni CrossOver.
3. Un arranque lento es aceptable para esta primera verificación funcional. La optimización del arranque queda para después.
4. MinimalTest es el proyecto por defecto del lanzador. El selector de proyectos de Home queda fuera del primer criterio de éxito.

La definición de editor utilizable está en [el glosario](../CONTEXT.md). La elección del runtime está en [la decisión de arquitectura](adr/0001-wine-arm64-fex-madeira.md).

## Evidencia requerida

La prueba debe observar la interacción real con el editor y verificar que la edición se guarda en el proyecto. Ver una ventana, crear un swapchain o superar un check de archivos no demuestra este resultado.

## Preparación comprobada

El proyecto vigente es MinimalTest y está en `/Applications/UEFN Rossetta.app/Contents/SharedSupport/prefix/drive_c/users/Sikarugir/Documents/Fortnite Projects/MinimalTest/MinimalTest.uefnproject`. El launcher nativo usa esa ruta existente mediante la unidad `Z:`. La copia aislada `UEFN ECN Test.app` también conserva MinimalTest en su propio prefijo y lo selecciona para la siguiente prueba de sesión. La existencia del archivo no demuestra todavía que todas las referencias de assets se resuelvan dentro del editor.

Los ensayos anteriores usaron proyectos distintos. Sus cifras de assets, excepciones y resultados no verifican MinimalTest.

## Flujo confirmado

1. Preparar una copia desechable del contenido local de MinimalTest y usar el snapshot temporal del runtime elegido.
2. Abrir esa copia directamente y observar si el trabajo de arranque termina y el editor responde.
3. Mediante la UI del editor, realizar una pequeña edición del nivel, guardarla y volver a abrirlo para comprobar que persiste.
4. Registrar el comportamiento observado y sus límites. El runtime instalado y el proyecto original se conservan.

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

MinimalTest es ahora el único mapa de prueba vigente. Su ruta está dentro del prefijo Wine, no en Documents de macOS. Al actualizar las referencias se conservaron los nombres de los archivos de evidencia y los resultados históricos como tales, para no atribuir a MinimalTest aperturas o mediciones de otro proyecto.
