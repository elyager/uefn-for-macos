# UEFN Apple Silicon: recuperación y pruebas del 22 de octubre

Fecha: **22 de octubre de 2026**, America/Hermosillo (UTC−7).

Registro para retomar el proyecto; complementa el [avance del 4 de octubre](AVANCE-APPLE-SILICON-2026-10-04.md) y sustituye sus próximos pasos. Resultados procedentes de recibos, logs y observaciones del usuario de hoy. Esta actualización documental no lanzó ni controló UEFN.

## 1. Estado actual

**Instalación recuperada y SmallTest abierto; el editor sigue sin ser utilizable.** En el baseline el mapa fue visible, pero el usuario no pudo abrir menús ni navegar de forma útil. En el ensayo Low volvió a abrirse el mapa; el usuario informó preparación de texturas aparentemente detenida al 97 % y un aviso de nueva versión cuyo botón Dismiss no respondía. No hay edición, guardado ni reapertura comprobados.

| Área | Resultado y límite |
| --- | --- |
| Instalación compartida | Restaurada mediante clon APFS; hashes del runtime y editor verificados |
| Apple Silicon | Wine ARM64/ARM64EC + FEX corregido + Madeira D3D12 → Metal; Engine original; sin instalar DLL candidatos |
| Proyecto | MinimalTest no se encontró. SmallTest recuperado y copia persistente preparada; son proyectos distintos |
| Apertura | SmallTest completó la apertura en ambos ensayos; mapa visible confirmado por el usuario |
| Interacción | Baseline inutilizable; ensayo Low también reportado sin respuesta |
| Persistencia | Editar → guardar → cerrar → reabrir sigue pendiente |
| Servicios | Verse compiló durante la apertura. URC, validación y sesión Fortnite/PS5 en Apple Silicon siguen pendientes |
| Cierre | Terminación solicitada de los procesos de ensayo; no demuestra cierre limpio desde UEFN |
| Rosetta | Integridad recuperada; sin nueva validación funcional completa del perfil restaurado |

**Último cambio al cerrar esta actualización:** el retry del navegador está en curso. El nuevo INI local ya produce `r.CEFGPUAcceleration:0` en el log de arranque. Todavía no confirma la inicialización real de CEF sin GPU ni que los menús respondan. Recibo: `.runtime/browser-software-settings-20261022T134222Z/receipt.json`; evidencia: `logs/evidence/apple-silicon-20261022/browser-software-trial/`. Este es el ensayo que debe revisarse primero al retomar.

El éxito histórico de QUIC/URC/PS5 corresponde a Rosetta antes de perder su instalación. La recuperación desde la copia saneada no restituye sus antiguos proyectos ni su sesión Epic. El prefijo Apple Silicon conserva su estado separado.

## 2. Recuperación y mejoras conservadas

1. **Instalación compartida restaurada.** Faltaba `/Applications/UEFN Rossetta.app`; por ello fallaban ambos perfiles aunque el runtime ARM64 estaba intacto. Se recuperó desde `build/rosetta-share/UEFN Rosetta.app` mediante `cp -cR`, sin sobrescritura ni otra descarga completa. El manifiesto Rosetta registra los hashes y el recibo de recuperación.
2. **SmallTest recuperado.** Se verificaron los archivos del snapshot `.runtime/update-20261004/SmallTest-smoke`. El perfil nativo selecciona ahora `.runtime/projects/SmallTest-Recovered/SmallTest.uefnproject`. Conserva sus bindings Epic; la recuperación demuestra integridad local, no sincronización remota.
3. **Argumento de proyecto validado.** El launcher comprueba que el archivo exista también para rutas Wine `Z:` y rechaza rutas `Z:` relativas. Antes podía aceptar una referencia inexistente a MinimalTest. `--check` verifica el snapshot; `--dry-run` comprueba además el proyecto al construir el comando.
4. **Diagnósticos opcionales.** `--no-window-probe` desactiva el observador Cocoa y `--no-dll-logging` desactiva `loaddll`. Son independientes, conservan los defaults y registran su entorno efectivo en `run.json` y `--dry-run`. No desactivan todas las métricas Wine ni todos los logs Madeira.
5. **Preferencias Low reversibles.** Se respaldaron los INI y el manifiesto antes del ensayo. La sección 4 distingue configuración escrita de efecto confirmado.
6. **Candidato Madeira aislado.** Fuentes y adaptaciones recuperadas, baseline y cambio de logging construidos y probados sin reemplazar el DLL instalado.

Los cambios de launcher y tests siguen en el árbol de trabajo. Al revisar esta sesión, `bin/package-rosetta.py` y `tests/test_package_rosetta.py` también están sin seguimiento; no dependa solo de HEAD para recuperar el trabajo local. La [guía principal](../../README.md) conserva las instrucciones del paquete Rosetta, su limpieza de la copia de distribución y los límites de verificación en otro Mac.

## 3. Ensayos y mediciones

El primer intento terminó a los **3 min 38 s** por caer por debajo de **6 GiB libres** mientras crecía swap. Tras liberar espacio se completaron estos ensayos:

| Medida | Baseline | Configuración Low |
| --- | --- | --- |
| Inicialización del motor | 722,98 s, unos 12 min 3 s | Unos 1.112 s, 18 min 32 s |
| Apertura de SmallTest | 95,69 s | 94,39 s |
| Check de contenido del mapa | 0 errores / 0 warnings | 0 errores / 0 warnings |
| Errores RHI preservados | 5.234 | 5.234 al detener el ensayo |
| Footprint observado | Pico muestreado de 42,9 GiB | Muestra final 40,2 GiB; pico muestreado 40,3 GiB |
| UI según el usuario | Mapa visible; menús/navegación inutilizables | Mapa visible; texturas aparentemente al 97 % y Dismiss sin respuesta |

**No se demostró una mejora de rendimiento.** Low no acortó materialmente la apertura y el arranque del motor fue más lento. También cambiaron observador, trazas DLL, caché y estado de memoria del host: no es un A/B que permita atribuir el resultado a un ajuste concreto. El Mac tiene 16 GiB de RAM; footprint, RAM física, swap y memoria del adaptador son medidas distintas.

El argumento del proyecto **no evitó Home**. El usuario seleccionó SmallTest manualmente; el baseline registró el proyecto existente en Documents del prefijo Wine. No atribuir estas cifras automáticamente a `SmallTest-Recovered`. El recibo identifica el proyecto solicitado; el log OpenProject identifica el realmente abierto.

## 4. Preferencias y efecto comprobado

| Ajuste | Estado |
| --- | --- |
| Once categorías de calidad Low | Confirmadas en el log |
| Sombras, Lumen GI y reflejos | Desactivados según valores finales del log |
| Miniaturas en tiempo real | Desactivadas en preferencias; efecto visual sin verificar |
| Resolución 50 %, límite 30 FPS | Configurados; efecto en viewport sin verificar |
| Observador Cocoa y trazas DLL | Desactivados en el ensayo Low; recibo lo confirma |
| CEF GPU acceleration | **Continuó en 1 en Low**. El retry posterior con INI local registra 0 al arrancar; modo real del navegador y UI aún pendientes |
| Realtime Viewport off / Unlit | Recomendación manual; no se confirmó que el usuario pudiera aplicarla |

Las preferencias globales están en `AppData/Local/UnrealEngine/6.0/Saved/Config/WindowsEditor/EditorSettings.ini`, dentro del usuario del prefijo nativo. Cambiar solo la configuración de UEFN no cubre esas preferencias. Los otros ajustes se prepararon en `UnrealEditorFortnite/Saved/Config/WindowsEditor/GameUserSettings.ini` y los argumentos del manifiesto. El `Engine.ini` inicial no sobrevivió al ensayo. Después de detener Low se retiró el argumento INI ineficaz y se creó un nuevo `Engine.ini` en `UnrealEditorFortnite/Saved/Config/WindowsEditor/` con `[ConsoleVariables]` y `r.CEFGPUAcceleration=0`. Este sí fue aceptado al arrancar; el editor conserva D3D12.

Rollback: `.runtime/performance-settings-20261022T125413Z/` conserva `0-EditorSettings.ini.before`, `1-GameUserSettings.ini.before`, `apple-silicon-manifest.before-performance.json` y `receipt.json`. Cerrar UEFN y adquirir el bloqueo de operaciones antes de restaurar los ajustes del ensayo elegido; preservar cualquier cambio posterior. Comprobar después `--check` y `--dry-run`.

El cambio CEF posterior tiene su propio rollback en `.runtime/browser-software-settings-20261022T134222Z/`: `manifest.before.json` y `receipt.json`. El recibo indica que no existía `Engine.ini` antes de esta intervención. Restaurar el estado previo requiere retirar únicamente ese INI creado para el ensayo y restaurar su manifiesto conjuntamente, sin perder las preferencias Low ni cambios posteriores.

Referencias consultadas: [Epic: scalability](https://dev.epicgames.com/documentation/en-us/unreal-engine/scalability-reference-for-unreal-engine), [Epic: viewport](https://dev.epicgames.com/documentation/en-us/fortnite/viewport-toolbar), [Epic: configuración](https://dev.epicgames.com/documentation/unreal-engine/configuration-files-in-unreal-engine), [usuarios UEFN: Low](https://www.reddit.com/r/FortniteCreative/comments/13tvb8a/) y [usuarios Unreal: Realtime/FPS](https://www.reddit.com/r/UnrealEngine5/comments/16w4vhx/). Son referencias de configuración; no demuestran mejora o compatibilidad en este runtime.

## 5. Madeira preparado, sin instalar

`.runtime/candidates/madeira-quietlog-20261022/` conserva un bundle fuente, validación estática y controles gráficos. El cambio reduce diagnósticos PE conservando Wine, FEX, bridge nativo y convertidor. No incorpora batching, lazy pipelines ni el resto de cambios upstream.

| Entrada / artefacto | Identidad |
| --- | --- |
| Madeira fuente base | `8a5c39ab26bda0ea639857e22689a6c9f4638b14` |
| Headers DXMT | `35a4db11bd1bda380c5176a3bc6c1878f7192101` |
| Referencia quiet logging | [commit 78483a96](https://github.com/willfaust/Madeira/commit/78483a96dc2637f6c75fc981d5959d783aa6a33d) |
| DLL instalado, SHA-256 | `e1ef1d35abf50891ffb2b175fb07697ff6ca8dcc7b3f8c2277bac3c9e8d933d8` |
| Baseline reconstruido, SHA-256 | `8f695def3d625096740833e6d14bb4b8eb2d4d3c1e72a46b4432cfff1461125c` |
| Quiet candidato, SHA-256 | `89637cf102cebe7987c347c9779867ad96796e1fe8a5c3d4a1359fcbb2a5099e` |

Se conservaron ABI ARM64EC, exports/ordinals, imports y protecciones PE. Fue necesario adaptar tanto las cargas TLS como el guard condicional `cbz x18` a la convención **x28** del runtime macOS; el fixer público de cargas omitía el guard. El CRT se reconstruyó con los registros reservados correspondientes. Toolchain, pins, hashes, receta y parches están en el README dentro de `madeira-quietlog-source-bundle.tar.gz`.

**95 checks gráficos pasaron en cada uno de cuatro ensayos:** DLL instalado, baseline reconstruido, quiet desactivado y quiet activado. Solo el último mostró el marcador de activación. Cubren creación D3D12 vía FEX/ARM64EC, submission, fences, readback de bytes/píxeles, texturas/profundidad y estado del dispositivo. No miden rendimiento UEFN ni demuestran una corrección de mips BC.

El README del bundle y `candidate-static-validation.json` son anteriores a esos controles y aún indican runtime no probado. Para el resultado posterior consultar **`canary-results/result.json`**. Los recibos originales se conservan sin reescribirlos.

## 6. Dependencias investigadas

La auditoría identificó [Wine 11.20](https://github.com/wine-mirror/wine/blob/wine-11.20/ANNOUNCE.md), [FEX-2610](https://github.com/FEX-Emu/FEX/releases/tag/FEX-2610), cambios Madeira de logging/batching y UEFN 42.40 como revisiones a evaluar. **No se instalaron esos upgrades.** El runtime retenido sigue siendo Wine personalizado 11.12 + FEX `FEX-2607-10-g8307aff` con el callback corregido + UEFN/Fortnite 42.30 CL 58557680. Sus adaptaciones impiden tratar los componentes como binarios intercambiables.

Corrección a la primera auditoría: los registros recuperados identifican el convertidor actual como **Metal Shader Converter 4.0 beta 2**. Una referencia genérica a 4.0 beta no establece un upgrade útil. Se decidió mantener Wine/FEX/convertidor fijos y preparar primero el cambio Madeira acotado. Revalidar versiones upstream al retomar; esta lista es el snapshot de investigación de hoy.

## 7. Pendientes y orden para retomar

1. **Comprobar el estado más reciente.** La investigación continúa en otra sesión. Revisar recibos y procesos antes de iniciar otra instancia; los PID guardados son históricos y no autorizan a detener procesos actuales. La UI permanece manual salvo autorización explícita.
2. **CEF sin GPU de forma efectiva.** Los ensayos anteriores registraron `CreateSharedHandle` no soportado y fallo al compartir texturas del navegador D3D12. El retry ya confirma valor 0 en startup; falta verificar que no se revierta, el modo real de pintado y la respuesta de menús. No hay una causa única demostrada de la app sin respuesta.
3. **Footprints de mips comprimidos.** La inspección encontró dimensiones 1×1/2×2 frente al redondeo a bloque 4×4 del helper de Microsoft. Falta un reproducer BC upload/copy/readback y corrección validada; no ocultar checks ni confundir Low con una reparación RHI.
4. **Memoria, fences y stack overflow.** Medir presión de memoria/swap y esperas después de cargar el mismo proyecto. Identificar el thread del stack overflow antes de relacionarlo con el callback ya corregido.
5. **Candidato Madeira en UEFN.** El canary pasó; falta ejecutar UEFN en aislamiento con quiet logging y medir el efecto. Preservar DLL y manifiesto instalados; cambiar una variable por ensayo cuando sea posible.
6. **Cerrar el criterio funcional.** Modificar un actor/propiedad, guardar, cerrar desde UEFN y reabrir verificando persistencia. Después validar estabilidad, URC y sesión de juego en Apple Silicon.

Inspección inicial, sin lanzar el editor:

```sh
git status --short
./bin/run-uefn.sh --check
./bin/run-native-uefn.sh --check
./bin/run-native-uefn.sh --dry-run
./bin/run-native-uefn.sh --dry-run --no-window-probe --no-dll-logging --timeout 3600
```

Los checks no prueban interacción. El último dry-run prepara menos diagnósticos, pero no reproduce automáticamente un baseline ni confirma CEF desactivado. El timeout normal de 1.500 s deja poco margen para motor, Home, mapa y edición según los tiempos observados. Dar margen en el siguiente ensayo manual, conservando el umbral de 6 GiB.

## 8. Evidencia y respaldo

| Ruta privada | Contenido |
| --- | --- |
| `.runtime/recovery-20261022T121212Z/` | Recibo APFS y manifiestos antes/después de recuperar instalación y proyecto |
| `.runtime/projects/SmallTest-Recovered/` | Proyecto recuperado persistente, distinto de MinimalTest |
| `logs/evidence/apple-silicon-20261022/` | Primer intento limitado por disco, recuperación, manifiesto y preferencias |
| `logs/evidence/apple-silicon-20261022/baseline-map-visible-unusable/` | Logs, métricas, samples, proyecto abierto, resumen y terminación baseline |
| `logs/evidence/apple-silicon-20261022/low-settings-trial/` | Logs, samples y resumen Low; contrastar snapshot con recibos posteriores |
| `logs/evidence/apple-silicon-20261022/browser-software-trial/` | Snapshot del retry CEF, valor 0 en startup; resultado funcional pendiente |
| `.runtime/performance-settings-20261022T125413Z/` | Rollback de preferencias y manifiesto |
| `.runtime/browser-software-settings-20261022T134222Z/` | Recibo CEF, manifiesto previo y estado previo del INI |
| `.runtime/candidates/madeira-quietlog-20261022/` | Bundle reproducible, validación ABI y canary; sin instalar |
| `.runtime/fex-callback-backup-20261005T020621Z/` | Rollback histórico del callback: DLL y manifiesto juntos |

`.runtime/`, `logs/` y `build/` están fuera de Git. Un clon no recupera runtime, juego, preferencias, proyectos ni candidato: respaldarlos junto al checkout si se mueve el proyecto. Los logs/prefijos pueden contener datos de cuenta y deben conservarse privadamente. La rotación de `native-*` retiene tres ejecuciones; `logs/evidence/` preserva los ensayos fuera de esa rotación.

## 9. Aprendizajes

- El único juego compartido dentro de una app eliminable hizo fallar ambos perfiles; el clon APFS saneado permitió recuperarlo.
- `Editor is ready`, motor inicializado, proyecto abierto, mapa visible y edición utilizable requieren pruebas distintas. UEFN usa marcadores OpenProject propios; buscar solo LoadMap omitió una apertura real.
- Verificar valores finales del log: una configuración posterior volvió a habilitar CEF GPU pese al ajuste solicitado.
- Low redujo calidad, pero no estableció mejora ni corrigió RHI. Configuración aplicada no equivale a optimización demostrada.
- Fuentes exactas y adaptación x28 en cargas y guards permitieron probar un cambio pequeño sin reemplazar toda la pila.
- El canary delimita funcionamiento gráfico básico; el resultado pendiente sigue siendo editar, guardar y reabrir desde una UI utilizable.
