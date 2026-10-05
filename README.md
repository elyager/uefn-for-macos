# UEFN en macOS: dos opciones

Se mantienen **Rosetta** y **Apple Silicon — Experimental**, ambas con UEFN y Fortnite 42.30 (CL 58557680) y D3D12.

Ambas opciones comparten una sola instalación de Fortnite/UEFN dentro de `/Applications/UEFN Rossetta.app`. Apple Silicon conserva su runtime, registro, cuenta y configuración propios; su carpeta Fortnite enlaza a los archivos compartidos. No carga el runtime Rosetta. Cierre el editor antes de cambiar de opción o actualizar esos archivos.

| Opción | Runtime conservado | Estado demostrado |
| --- | --- | --- |
| **Rosetta** | Sikarugir 1.0.15, Wine 10.0 revisión 6, D3DMetal 3.0, Winsock con compatibilidad ECN | 42.30: parche QUIC aplicado después de verificar MinimalTest, upload URC scratch y activación de contenido en una copia aislada; el usuario confirmó el mapa funcionando en PS5. Se conserva D3D12. |
| **Apple Silicon — Experimental** | Wine ARM64, FEX y Madeira D3D12 → Metal, Engine original | 42.30 con la corrección de callbacks FEX: el usuario confirma mapa visible y pantalla negra superada en el ensayo del 4 de octubre. La interfaz responde lentamente; edición, guardado y reapertura siguen pendientes. |

Apple Silicon ejecuta Wine y sus componentes anfitrión en ARM64; el editor Windows x64 sigue traducido por FEX. Esta opción no usa Rosetta. No se mantiene un fallback D3D11 ni una tercera opción CrossOver.

**Para retomar Apple Silicon:** consulte [el avance del 4 de octubre](docs/AVANCE-APPLE-SILICON-2026-10-04.md): corrección instalada, evidencia preservada, diagnósticos activos, problemas de rendimiento y próximos ensayos. El log registra 666,04 segundos de inicialización del motor; todavía no se midió la latencia del ratón ni el coste de la instrumentación.

## 1. Comprobar y abrir

Ejecute desde la raíz del proyecto. `--check` verifica archivos, configuración y hashes; `--dry-run` muestra el comando sin iniciar UEFN. Ninguno demuestra que el editor funcione.

```sh
# Rosetta (macOS 14.6 o posterior; Rosetta ya instalado)
./bin/run-uefn.sh --check
./bin/run-uefn.sh --dry-run
./bin/run-uefn.sh

# Apple Silicon — Experimental (macOS 27.0 o posterior)
./bin/run-native-uefn.sh --check
./bin/run-native-uefn.sh --dry-run
./bin/run-native-uefn.sh
```

Los dos lanzadores seleccionan sus binarios preparados sin descargar, instalar ni reconstruir otro candidato. Cierre el editor antes de iniciar otra opción. La ruta nativa selecciona MinimalTest, ubicado en `/Applications/UEFN Rossetta.app/Contents/SharedSupport/prefix/drive_c/users/Sikarugir/Documents/Fortnite Projects/MinimalTest/MinimalTest.uefnproject`, y tiene un límite de ejecución de 1.500 segundos por defecto. Para otro proyecto, añada `--project "/ruta/al/proyecto.uefnproject"`. Los logs privados de los nuevos arranques se guardan en `logs/`; se conservan los tres últimos por opción y tres logs del Manager.

La opción Rosetta configura automáticamente al arrancar:

```text
Valkyrie.SyncModule.EnableURCScratchTransport 1
```

Confirme **Connect to Platform** antes de lanzar la sesión. El parche de `ws2_32.dll` evita el error QUIC `10022` mediante stubs de opciones ECN; no implementa ECN real en la red. Las dos copias del DLL y el ajuste de arranque están registrados en `.runtime/rosetta-manifest.json`; los archivos originales y el recibo de instalación se conservan en `.runtime/quic-fix-backup-*`. El cierre limpio sigue pendiente de verificación.

## 2. Manager

```sh
./bin/build-app.sh
open "build/UEFN Manager.app"
```

Seleccione **Rosetta** o **Apple Silicon — Experimental**, después **Check** o **Launch**. El Manager usa los mismos comandos. Es una app local firmada ad hoc y ligada a la ubicación del checkout; reconstruya la app si mueve el proyecto.

El Manager se verificó en UI con exactamente dos opciones y Check satisfactorio en ambas. La [comparación histórica Wine 10/Wine 11](docs/history/COMPARACION-WINE-10-11-2026-10-03.md) confirmó apertura y Verse en tres ensayos por versión con el proyecto usado entonces; se conserva Wine 10 porque no se demostró una mejora suficiente. Esos resultados no verifican MinimalTest. Consulte el [registro de limpieza y verificación](docs/LIMPIEZA-2026-10-03.md).

## 3. Qué se conserva

- `/Applications/UEFN Rossetta.app`: wrapper Rosetta completo, con instalación, proyectos, registro y estado de cuenta; sus hashes están en `.runtime/rosetta-manifest.json`. Puede abrirse directamente sin Python ni CrossOver; requiere Rosetta de Apple. El Manager y los comandos del proyecto usan esta misma instalación.
- `.runtime/apple-silicon/`: runtime, prefijo y loader seleccionados, manifiesto privado, licencias y procedencia; el juego se comparte mediante un enlace a la instalación Rosetta.
- `app/`, `bin/`, `scripts/runtime/`, `config/` y `tests/`: Manager y lanzadores pequeños.
- `docs/`: historia, conclusiones y [estructura actual](docs/PROJECT-STRUCTURE.md).

Los binarios privados y Fortnite/UEFN quedan fuera de Git. Se conservan binarios preparados; las fuentes y toolchains de terceros de los experimentos se retiran. Una reparación del runtime puede requerir recuperar de nuevo sus entradas de compilación.

La [historia completa anterior](docs/history/README-HISTORICO.md), el [ensayo Madeira](docs/MADEIRA-2026-10-03.md) y el [diagnóstico Slate](docs/history/DIAGNOSTICO-SLATE-2026-10-03.md) se mantienen como documentación histórica. Sus comandos y rutas de experimentos retirados no son instrucciones vigentes.
