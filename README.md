# UEFN en macOS: dos opciones

El Manager ofrece **Rosetta 2 — MetalSharp** y **Apple Silicon — Experimental**. Ambas opciones usan la instalación de Fortnite y UEFN 43.00 (CL 59596594) con D3D12.

Los archivos del juego están en el perfil Apple Silicon, incluido el Engine con la corrección local de registro de categorías. Rosetta enlaza a esa carpeta desde su propio prefijo Wine, con registro, cuenta y configuración independientes. Cierre el editor antes de cambiar de opción o actualizar esos archivos.

| Opción | Runtime conservado | Estado demostrado |
| --- | --- | --- |
| **Rosetta 2 — MetalSharp** | MetalSharp Wine 6.0, Wine 11.17 x86_64 y D3DMetal | El 9 de noviembre, UEFN 43.00 cargó Rosetta y D3DMetal de GPTK 4 beta 3 y seleccionó D3D12 con SM6. El inicio de sesión en Epic expiró con `AuthFailed_NoConnection` antes de abrir un proyecto. |
| **Apple Silicon — Experimental** | Wine ARM64, FEX y Madeira D3D12 → Metal, Engine original | 9 de noviembre. Con el proveedor BC en un ensayo aislado se creó `NewMap`, se duplicó un Player Spawn Pad y se verificó su paquete guardado. Falta reabrir el mapa editado. |

Apple Silicon ejecuta Wine y sus componentes anfitrión en ARM64; el editor Windows x64 sigue traducido por FEX. Esta opción no usa Rosetta. No se mantiene un fallback D3D11 ni una tercera opción CrossOver.

**Para retomar Apple Silicon**, cargar una copia del checkpoint editado en `.runtime/projects/AppleSiliconMap-WithSpawnPad/` y verificar el actor al reabrir `NewMap`. El [estado vigente](docs/ESTADO-DEL-PROYECTO.md) recoge el último ensayo. El [registro del 8 de noviembre](docs/AVANCE-APPLE-SILICON-2026-11-08.md) documenta la corrección de mips BC y el [registro del 22 de octubre](docs/AVANCE-APPLE-SILICON-2026-10-22.md) conserva recuperación y rollback.

**Recuperación del 22 de octubre:** se restauró la instalación compartida ausente desde la copia local de distribución y se verificaron los hashes del runtime y del editor. MinimalTest no se encontró; el perfil nativo selecciona ahora una copia recuperada de SmallTest, con archivos locales completos. Tras liberar espacio, el ensayo ARM64/D3D12 inicializó el motor en 722,98 segundos y abrió SmallTest mediante la selección manual del usuario; el argumento del proyecto no evitó la pantalla Home. El mapa fue visible, pero los menús y la navegación resultaron inutilizables. El proceso alcanzó 42,9 GiB de memoria y registró errores de alineación de texturas en RHI; se detuvo de forma controlada. Editar, guardar y reabrir siguen pendientes de una prueba manual. La evidencia privada se conserva en `logs/evidence/apple-silicon-20261022/baseline-map-visible-unusable/`.

## 1. Comprobar y abrir

Ejecute desde la raíz del proyecto. `--check` verifica el runtime y los archivos requeridos. En Apple Silicon, `--dry-run` muestra el comando sin iniciar UEFN.

```sh
# Rosetta 2 — MetalSharp (macOS 15 o posterior; Rosetta ya instalado)
./bin/run-metalsharp-rosetta.sh --prepare-only
./bin/run-metalsharp-rosetta.sh --check
./bin/run-metalsharp-rosetta.sh

# Apple Silicon — Experimental (macOS 27.0 o posterior)
./bin/run-native-uefn.sh --check
./bin/run-native-uefn.sh --dry-run
./bin/run-native-uefn.sh
```

La primera preparación de Rosetta descarga y verifica el ZIP oficial de MetalSharp Wine. Use `--runtime-archive` con un ZIP ya descargado. El perfil y los logs de Rosetta se guardan en `.runtime/metalsharp/rosetta/`. Cierre el editor antes de iniciar otra opción. La ruta nativa selecciona `.runtime/projects/SmallTest-Recovered/SmallTest.uefnproject` y tiene un límite de ejecución de 1.500 segundos por defecto. Esta copia procede del snapshot SmallTest conservado, no del MinimalTest perdido; mantiene sus bindings Epic y no se ha verificado su edición ni sincronización. Para otro proyecto, añada `--project "/ruta/al/proyecto.uefnproject"`; use una copia desechable durante las pruebas. Los logs nativos y del Manager se guardan en `logs/`.

Para comparar diagnósticos, `--no-window-probe` desactiva el observador Cocoa y `--no-dll-logging` desactiva el canal `loaddll` de Wine. Son controles independientes y los valores por defecto se conservan. `--dry-run` y `run.json` registran la configuración efectiva. Cambie una opción por ensayo y mantenga proyecto, caché y runtime constantes. Para la prueba manual puede ampliar el límite con `--timeout 3600`; el umbral de disco de 6 GiB sigue activo.

**Configuración de rendimiento en evaluación:** el perfil privado Apple Silicon tiene las once categorías de calidad en Low y las miniaturas en tiempo real desactivadas. El log confirma Low, sombras desactivadas y Lumen GI/reflejos desactivados. El ensayo inicializó el motor en unos 18 min 32 s y abrió SmallTest en 94,39 s, frente a 95,69 s del ensayo anterior; no demostró una mejora de carga. El usuario confirmó que el mapa abrió, pero toda la aplicación seguía sin responder, incluido Dismiss en un aviso de actualización. La muestra final registró 40,2 GiB de memoria, un stack overflow en el log y los mismos 5.234 errores RHI. No se identificó en el log el aviso de preparación de texturas al 97 % reportado por el usuario.

Se configuraron resolución al 50 % y límite de 30 FPS, pero su efecto en el viewport aún no está verificado. El intento de desactivar la aceleración del navegador mediante un argumento INI no surtió efecto y se retiró; el siguiente ensayo usa `r.CEFGPUAcceleration=0` en `[ConsoleVariables]` del `Engine.ini` local del prefijo. El log completo confirma CEF GPU desactivada, pero persisten CreateSharedHandle no implementado y fallback de pintado. Ese ensayo terminó por timeout de una hora, con 3.724 errores RHI y sin apertura de proyecto registrada; la UI utilizable sigue pendiente. Este ajuste afecta al navegador integrado; el editor conserva D3D12. Los originales y recibos están en `.runtime/performance-settings-20261022T125413Z/` y `.runtime/browser-software-settings-*`; la evidencia del ensayo Low está en `logs/evidence/apple-silicon-20261022/low-settings-trial/`. No se instalaron DLL nuevos.

Para la prueba manual, desactive **Realtime Viewport** desde el menú de rendimiento del viewport (Ctrl+R alterna su estado) y seleccione **Unlit** mientras coloca objetos. [Epic documenta estos controles](https://dev.epicgames.com/documentation/en-us/fortnite/viewport-toolbar) y las [categorías de calidad y resolución](https://dev.epicgames.com/documentation/en-us/unreal-engine/scalability-reference-for-unreal-engine). Las recomendaciones de [usuarios de UEFN sobre Low](https://www.reddit.com/r/FortniteCreative/comments/13tvb8a/) y de [Unreal sobre Realtime y límite de FPS](https://www.reddit.com/r/UnrealEngine5/comments/16w4vhx/) son experiencias individuales; no prueban una mejora en este runtime. Estos ajustes afectan principalmente al trabajo de renderizado y no corrigen por sí mismos los errores de compatibilidad de RHI.

La opción Rosetta configura automáticamente al arrancar:

```text
Valkyrie.SyncModule.EnableURCScratchTransport 1
```

Confirme **Connect to Platform** antes de lanzar la sesión. El DMG de MetalSharp para Apple Silicon incluye el parche de Winsock para Lore sobre QUIC. El lanzador lo instala al preparar Wine y su prefijo, incluso si ya existen. LoreFully completó la subida y se ejecutó en PS5 con el binario incluido. [Parche, compilación y verificación](scripts/runtime/lore-winsock/README.md).

El candidato Madeira de quiet logging pasó 95 checks gráficos en cuatro configuraciones aisladas. Sigue sin instalar y sin una medición de rendimiento UEFN; las fuentes, receta y resultados están identificados en [el registro de hoy](docs/AVANCE-APPLE-SILICON-2026-10-22.md).

## 2. Manager

### Dashboard local

`python3 -m scripts.dashboard` abre un servidor local en [127.0.0.1:8765](http://127.0.0.1:8765/)
para consultar ejecuciones, tiempos, opciones y decisiones, CPU/memoria del editor y logs.
Los nuevos lanzamientos nativos y MetalSharp guardan recibos de decisiones; las ejecuciones
anteriores muestran ajustes reconstruidos sin inventar la hora de la decisión.
Consulte las [instrucciones del dashboard](tools/runtime-dashboard/README.md).

```sh
./bin/build-app.sh
open "build/UEFN Manager.app"
```

Seleccione **Rosetta 2 — MetalSharp** o **Apple Silicon — Experimental**, después **Check** o **Launch**. El Manager usa los mismos comandos. Es una app local firmada ad hoc y ligada a la ubicación del checkout; reconstruya la app si mueve el proyecto.

La [comparación histórica Wine 10/Wine 11](docs/history/COMPARACION-WINE-10-11-2026-10-03.md) corresponde al wrapper anterior de Sikarugir. Consulte el [registro de limpieza y verificación](docs/LIMPIEZA-2026-10-03.md).

## Compartir Apple Silicon con Mullion

El lanzador `python3 bin/run-mullion-uefn.py --game "/ruta/a/Fortnite"` guarda la
ruta y aplica los ajustes de rendimiento al iniciar. Prepare el ZIP con
`python3 bin/package-apple-silicon.py`. Cada persona usa sus propios archivos
de Fortnite y su cuenta Epic. Consulte las [instrucciones del paquete](docs/APPLE-SILICON-LAUNCHER.md).

## Compartir el wrapper anterior de Sikarugir

Estos comandos requieren restaurar primero `/Applications/UEFN Rossetta.app` con la instalación anterior 42.30. Con el wrapper cerrado, prepare una copia limpia y opcionalmente un DMG:

```sh
python3 bin/package-rosetta.py
python3 bin/package-rosetta.py --dmg "/Volumes/MI DISCO/UEFN Rosetta.dmg"
```

La copia está en `build/rosetta-share/UEFN Rosetta.app`. Se clona mediante APFS sin modificar la instalación original. Cada ejecución limpia de nuevo los perfiles de esta copia de distribución: no la use para conservar proyectos propios. El script elimina proyectos, datos de cuenta, credenciales del registro Wine, logs y unidades externas del creador; comprueba los hashes del runtime, del parche QUIC y del editor, y conserva D3D12. El DMG incluye un enlace a Applications y las instrucciones de uso. El destino debe disponer de al menos 110 GiB libres; la app instalada ocupa aproximadamente 99 GiB.

El destinatario copia la app a Applications, la abre con doble clic, instala Rosetta si macOS lo solicita e inicia sesión con su propia cuenta Epic. Necesita Apple Silicon, macOS 14.6 o posterior e internet; no necesita este repositorio, Python, Homebrew ni CrossOver. La copia se distribuye sin firma ni notarización y puede requerir **Privacy & Security → Open Anyway** la primera vez. El wrapper coloca DLL de Windows en Frameworks, por lo que no admite directamente el sellado estándar de bundles de macOS. Se retira la firma incompleta del launcher de la copia; los binarios conservados del runtime no se modifican.

La limpieza y los archivos se verifican de forma estática. La apertura del editor y el inicio de sesión con una cuenta nueva en otro Mac siguen pendientes de verificación.

## 3. Qué se conserva

- `.runtime/metalsharp/rosetta/`: runtime x86_64, prefijo y logs de MetalSharp. El lanzador anterior de Sikarugir (`bin/run-uefn.sh`) requiere su wrapper histórico.
- `.runtime/apple-silicon/`: runtime, prefijo, loader, manifiesto privado, licencias y archivos del juego que comparten ambos perfiles.
- `app/`, `bin/`, `scripts/runtime/`, `config/` y `tests/`: Manager y lanzadores pequeños.
- `docs/`: historia, conclusiones y [estructura actual](docs/PROJECT-STRUCTURE.md).

Los binarios privados y Fortnite/UEFN quedan fuera de Git. Se conservan binarios preparados; las fuentes y toolchains antiguas se retiraron. El 22 de octubre se preservó una excepción acotada: `.runtime/candidates/madeira-quietlog-20261022/` contiene fuentes, receta, hashes y controles del candidato de logging. Un clon de Git no recupera ese bundle ni proyectos, prefijos o evidencia privada; respáldelos antes de mover o limpiar el checkout.

La [historia completa anterior](docs/history/README-HISTORICO.md), el [ensayo Madeira](docs/MADEIRA-2026-10-03.md) y el [diagnóstico Slate](docs/history/DIAGNOSTICO-SLATE-2026-10-03.md) se mantienen como documentación histórica. Sus comandos y rutas de experimentos retirados no son instrucciones vigentes.
