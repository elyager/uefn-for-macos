# Estructura del proyecto

El proyecto mantiene exactamente dos perfiles de lanzamiento. Los binarios y prefijos privados se conservan preparados; la limpieza histórica está en el [registro del 3 de octubre](LIMPIEZA-2026-10-03.md). Desde el 22 de octubre se conserva además un bundle privado reproducible del candidato Madeira, sus fuentes y controles aislados.

El wrapper Rosetta está en `/Applications/UEFN Rossetta.app`. El 22 de octubre se recuperó desde `build/rosetta-share/UEFN Rosetta.app` mediante clon APFS tras encontrar ausente la instalación original. La configuración y manifiesto apuntan a la app recuperada. La copia de distribución saneada no contenía sus antiguos proyectos ni cuenta. La app puede abrirse sin Python ni CrossOver y requiere Rosetta de Apple; no se repitió un flujo funcional completo tras recuperarla.

Desde el 4 de octubre ambos perfiles comparten los archivos de Fortnite/UEFN de esa app. La carpeta `.runtime/apple-silicon/prefix/drive_c/Program Files/Epic Games/Fortnite` es un enlace a `Contents/SharedSupport/prefix/drive_c/Program Files/Epic Games/Fortnite` dentro del wrapper Rosetta. Los runtimes y el resto de sus prefijos siguen separados. Apple Silicon comprueba que el destino coincida exactamente con la configuración Rosetta y mantiene el rechazo de otros enlaces externos. Su manifiesto declara `shared_game_directory`; `.runtime/shared-game-receipt.json` registra la comparación y el espacio observado.

```text
uefn-for-macos/
├── README.md
├── app/
│   └── main.swift
├── bin/
│   ├── build-app.sh
│   ├── package-rosetta.py         # Copia saneada y DMG opcional; no lanzar para preservar proyectos
│   ├── run-native-uefn.sh
│   └── run-uefn.sh
├── config/
│   └── uefn-runtime.json
├── scripts/
│   ├── __init__.py
│   └── runtime/
│       ├── __init__.py
│       ├── common.py
│       ├── fex_callback_fix.py
│       ├── fex_callback_guard.S
│       ├── native_uefn.py
│       └── runtime.py
├── tests/                        # Pruebas de lanzadores y regresión fex_callback/
├── docs/
│   ├── AVANCE-APPLE-SILICON-2026-10-04.md
│   ├── AVANCE-APPLE-SILICON-2026-10-22.md
│   ├── ESTADO-DEL-PROYECTO.md
│   ├── LIMPIEZA-2026-10-03.md
│   ├── PROJECT-STRUCTURE.md
│   ├── history/                  # Narrativa, guías y diagnósticos históricos
│   └── …                         # Auditorías y registros anteriores
├── .runtime/                     # Privado, fuera de Git
│   ├── rosetta-manifest.json     # Integridad del wrapper conservado
│   ├── shared-game-receipt.json  # Comparación y consolidación del juego
│   ├── recovery-20261022T121212Z/ # Recuperación APFS y manifiestos
│   ├── projects/SmallTest-Recovered/
│   ├── performance-settings-20261022T125413Z/ # Rollback Low
│   ├── browser-software-settings-20261022T134222Z/ # Rollback CEF
│   ├── candidates/madeira-quietlog-20261022/ # Fuentes/receta/canary; sin instalar
│   └── apple-silicon/
│       ├── runtime/
│       ├── prefix/
│       ├── UEFN Apple Silicon.app/
│       ├── manifest.json         # Hashes, argumentos y entorno seleccionados
│       ├── provenance/           # Manifiestos del build de origen
│       ├── licenses/
│       └── probes/
│           └── libUEFNWindowProbe.dylib
├── build/
│   ├── UEFN Manager.app/         # App generada
│   └── rosetta-share/UEFN Rosetta.app/ # Copia saneada usada para recuperar
└── logs/                         # Logs privados de arranques y evidencia preservada
    └── evidence/
        ├── apple-silicon-20261004/
        └── apple-silicon-20261022/ # Baseline, Low y retry CEF
```

`run-uefn.sh` usa el wrapper fijado en `config/uefn-runtime.json`. `run-native-uefn.sh` usa el manifiesto privado de Apple Silicon y comprueba la integridad del snapshot. El Manager solamente elige uno de los dos lanzadores y presenta su salida.

Los documentos históricos pueden mencionar rutas que ya no existen. Se conserva su narrativa y sus resultados; no se mantienen sus herramientas ni variantes como opciones ejecutables.

El [avance del 8 de noviembre](AVANCE-APPLE-SILICON-2026-11-08.md) es la entrada vigente para retomar; el [avance del 22 de octubre](AVANCE-APPLE-SILICON-2026-10-22.md) conserva recuperación y preferencias; el [avance del 4 de octubre](AVANCE-APPLE-SILICON-2026-10-04.md) conserva el callback corregido. Las carpetas `logs/evidence/` quedan fuera de la rotación de `native-*`; siguen siendo privadas y no se recuperan mediante un clon de Git. El respaldo del proveedor y manifiesto FEX originales está en `.runtime/fex-callback-backup-20261005T020621Z/`. Respaldar también proyectos, preferencias, candidato y juego antes de limpiar o mover el checkout.

El candidato privado `.runtime/candidates/madeira-bc-mips-20261108/` conserva DLL, parche, manifiesto, controles y el ensayo UEFN en un prefijo/proyecto clonados. La regresión reproducible está en `tests/madeira_bc_mips/`. La evidencia final del ensayo CEF anterior se preservó en `logs/evidence/apple-silicon-20261108/cef-final/`. Ninguno de estos candidatos reemplaza el runtime instalado.
