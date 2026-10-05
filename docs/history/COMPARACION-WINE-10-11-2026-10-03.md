# Comparación Wine 10 / Wine 11 — 3 de octubre de 2026

**Comparación terminada: conservar Wine 10.** Wine 11 abrió el proyecto de ese ensayo y compiló Verse en sus tres ensayos, pero no demostró una mejora de rendimiento suficiente para reemplazar el runtime Rosetta de trabajo. Se mantienen exactamente dos perfiles: Rosetta con Wine 10 y Apple Silicon con Wine ARM64/FEX/Madeira y Engine original. Apple Silicon sigue siendo experimental, con baseline histórico de ventana negra.

## Control compartido y procedencia

| Parámetro | Configuración |
| --- | --- |
| Proyecto | Proyecto del ensayo histórico, elegido por el usuario; copia privada de los mismos archivos |
| Editor y wrapper | UEFN 42.10, Engine original, Sikarugir 1.0.15 |
| Engines comparados | WS12WineSikarugir10.0_6 y WS12WineSikarugir11.0_1 |
| CPU | Rosetta en ambos ensayos |
| Renderer cargado | D3D12 / D3DMetal 3.0, comprobado en los procesos de prueba |
| Sincronización | MSYNC=1, ESYNC=0; DXMT, DXVK y D9VK deshabilitados |
| Argumentos gráficos | `-d3d12 -nohighdpi` |
| Host | Apple M3, 16 GiB RAM, macOS 27.0 |
| Vista verificada | Perspective / Unlit, realtime habilitado, 2.568 × 1.058, 5.171 objetos; misma cámara estática del puente y edificio blanco |

Solo se reemplazaron los componentes del engine Wine en una copia temporal. Wine 11 se obtuvo del [release oficial de Sikarugir](https://github.com/Sikarugir-App/Engines/releases/tag/v1.0): `WS12WineSikarugir11.0_1.tar.xz`, 167.322.744 bytes. Su SHA-256 coincidió con el digest publicado:

```text
67e29fb3d74f363af39c69ba11f9b13a79812c5db07cf4748672658e4a200a0e
```

Las identificaciones ejecutadas fueron `wine-10.0 (Sikarugir)` y `wine-11.0 (Sikarugir)`. Los siete binarios compartidos comprobados en cada copia coincidieron con el manifiesto conservado. Tras actualizar el prefijo Wine 11, sus `d3d12.dll` y `dxgi.dll` siguieron coincidiendo con D3DMetal; los archivos cargados por los procesos confirmaron el renderer efectivo.

| Binario compartido | SHA-256 |
| --- | --- |
| Ejecutable UEFN | `090d530a271e3d91b4ab26ffa1ee8897e1cbca9a5fbe46d7d0f7c78057a5fe63` |
| Engine original | `0c6967c67bfe41e4cfe4d20609db9d5d84a685bc062906bdbc32d2a59840b121` |
| D3DMetal d3d12.dll del prefijo | `27dcf69bedb20ed557a83953e356ab2477b688c2a2c631f880b7583f30ff0705` |
| D3DMetal dxgi.dll del prefijo | `249711d3d786a9b0bb7c3558f36e472ab07ee21b8dbf118e34c975046832f9a2` |

## Método

1. Se materializaron los placeholders de iCloud antes de medir. Se verificaron 5.141 archivos del proyecto de ese ensayo; `.lore` y `.DS_Store` se excluyeron. La descarga queda fuera de los tiempos.
2. Se calentaron ambos runtimes. El orden válido fue Wine 10, Wine 11, Wine 11, Wine 10, Wine 10 y Wine 11. Un ensayo Wine 10 interrumpido se excluyó y se repitió; los calentamientos tampoco entran en las cifras.
3. Se abrió el archivo exacto del proyecto de ese ensayo mediante Browse. El argumento posicional del proyecto llevaba al Home, y el tile reciente podía referirse a otro proyecto. Las capturas de cada ventana propia confirmaron mapa, cámara y estado antes de medir.
4. El arranque usa `Total Editor Startup Time` del log UE. La apertura usa `SetEditorPermissionsBegin` → `OpenProject_EndDone` con éxito. Excluye espera manual de selector/diálogos y contiene actividad de red de revision control. No es el tiempo total desde lanzar hasta poder editar.
5. Tras al menos 30 segundos de estabilización en foreground, se capturaron unos 60 segundos por ensayo con [Metal Performance Trace de Apple](https://developer.apple.com/videos/play/wwdc2026/388/), filtrado al PID propio. Los intervalos reales fueron 60,485–61,480 segundos, con foreground durante toda la captura, cobertura CPU superior al 99,98 % y cobertura Metal mínima del 97,68 %.
6. Todos los ensayos terminaron con recuperación de sus procesos propios comprobada por PID, inicio y archivos de la copia. `wineserver -k/-w` terminó con -6 y requirió fallback TERM/KILL acotado. Esto verifica limpieza de procesos; no demuestra cierre limpio del editor.

## Resultados

Mediana de tres ensayos por versión; mínimo–máximo entre paréntesis. CPU usa 100 % por núcleo: aproximadamente 335 % equivale a 3,35 núcleos ocupados.

| Métrica | Wine 10 | Wine 11 |
| --- | --- | --- |
| Arranque del editor, s | 44.048 (43.875–46.943) | 44.451 (42.537–50.173) |
| Apertura del proyecto, s | 28.069 (26.600–28.694) | 32.505 (28.306–34.442) |
| Revision control durante apertura, s | 9.415 (8.902–9.874) | 10.934 (9.112–11.868) |
| Etapa automática Verse, s | 1.688 (1.631–1.732) | 1.713 (1.678–1.761) |
| Carga del mapa, s | 10.248 (9.846–10.305) | 11.664 (10.846–12.196) |
| CPU editor, % | 334.940 (325.559–346.090) | 326.110 (322.979–335.048) |
| CPU runtime completo, % | 342.792 (333.119–353.302) | 334.738 (333.299–343.401) |
| RSS editor, MiB | 632.186 (620.658–638.048) | 617.209 (597.574–630.707) |
| Intervalo Metal, ms — proxy | 28.766 (27.518–30.478) | 29.855 (28.057–30.283) |
| Cadencia Metal/s — proxy | 34.763 (32.810–36.340) | 33.495 (33.022–35.641) |

RSS no mide toda la memoria física del editor y sus bibliotecas compartidas, compresión o swap. La diferencia no demuestra ahorro de RAM. En los seis ensayos, la compilación automática de los dos paquetes Verse terminó en `SUCCESS`; sus tiempos de compilador fueron 1.342,7–1.442,2 ms. La fila Verse mide la etapa completa y no equivale exclusivamente al compilador.

| Ensayo, en orden | Arranque s | Apertura s | Intervalo Metal proxy ms | CPU editor % | Conflicto de geometría Metal |
| --- | --- | --- | --- | --- | --- |
| wine10-trial1 | 46.943 | 28.694 | 30.478 | 325.559 | No |
| wine11-trial1 | 50.173 | 32.505 | 29.855 | 326.110 | Sí |
| wine11-trial2 | 44.451 | 34.442 | 30.283 | 322.979 | No |
| wine10-trial2-retry | 43.875 | 26.600 | 28.766 | 334.940 | No |
| wine10-trial3 | 44.048 | 28.069 | 27.518 | 346.090 | Sí |
| wine11-trial3 | 42.537 | 28.306 | 28.057 | 335.048 | Sí |

### Límite de la medición gráfica

**No se obtuvo una comparación independiente y verificable de FPS del viewport.** El JSON de Metal no aportó un identificador estable del layer. Había nombres y presents duplicados entre layers auxiliares; se seleccionó un único stream de trabajo D3DMetal por actualización, sin sumar los presents duplicados.

En tres de seis ensayos, ese stream tuvo configurada una geometría auxiliar de 352 × 123 en vez de la vista principal de 2.568 × 1.058. Afectó a Wine 11 ensayo 1, Wine 10 ensayo 3 y Wine 11 ensayo 3. Por eso los intervalos/cadencias se conservan como proxies, y no como FPS verificados. Los atajos probados no mostraron una lectura independiente de FPS. No se declaran p95, 1 % low ni ahorro GPU/RAM.

La prueba fue de cámara estática y Unlit. No compara navegación, viewport Lit, carga gráfica pesada, cambios/manual recompilación de Verse, guardado, check-in URC, upload, sesiones PS5 ni cierre limpio con Wine 11.

## Decisión y conservación

El arranque mediano fue prácticamente igual: 44,048 frente a 44,451 s, con variación mayor que esa diferencia. Wine 11 tuvo una apertura mediana más lenta, 32,505 frente a 28,069 s, aunque esa medida incluye red y solo hay tres muestras. Su CPU mediana algo menor tiene rangos solapados y no establece una mejora general. La medición gráfica no permite elegir por FPS.

Wine 10 conserva además el historial más amplio de proyectos, Verse, validación y PS5 con el workaround documentado. Se conserva este engine, sin promover Wine 11 ni añadir una tercera opción. Wine 11 es una alternativa compatible para la apertura probada; no un upgrade demostrado en este workflow.

Al finalizar, los diez hashes críticos del wrapper original y los 5.141 hashes del proyecto fuente seguían intactos. Los arranques fueron en clones privados; no se lanzó el wrapper original de trabajo. El snapshot Apple Silicon no cambió. No quedaron procesos propios de las copias de prueba.

El Manager final se verificó en UI: dropdown con exactamente **Rosetta** y **Apple Silicon — Experimental**. Check terminó con salida 0 y mostró el estado correcto en ambas opciones. Se revisaron capturas de su propia ventana. No se pulsó Launch desde el Manager; los lanzamientos de editor pertenecen a la comparación en clones.

## Retirada de artefactos

Los resultados de los seis ensayos se conservan en este documento. Las apps temporales, engine Wine 11 descargado, snapshots privados, helpers, capturas y logs crudos de esta comparación se retiraron tras guardar el informe. Se recuperaron 1,997 GiB en los dos grupos temporales medidos. Check y dry-run de ambos perfiles pasaron de nuevo después de la retirada. El detalle de espacio se registra en [la limpieza del proyecto](../LIMPIEZA-2026-10-03.md). Las rutas temporales retiradas no son instalaciones mantenidas ni evidencia cruda todavía disponible.

## Aprendizajes

- Un mejor tiempo aislado de arranque no justifica reemplazar el runtime cuando la variación supera la diferencia entre medianas.
- Antes de declarar FPS con Metal hay que verificar la identidad del layer; nombres y presents duplicados no identifican el viewport.
- La recuperación de ensayos interrumpidos necesita registrar PID, inicio y archivos para detener solo procesos propios.
