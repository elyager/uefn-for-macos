# Estructura del proyecto

El proyecto mantiene exactamente dos perfiles de lanzamiento. Los binarios y prefijos privados se conservan preparados; las fuentes de terceros, clones de ensayos y logs anteriores se retiran según el [registro de limpieza](LIMPIEZA-2026-10-03.md).

El wrapper Rosetta completo está instalado en `/Applications/UEFN Rossetta.app`, trasladado desde `.runtime/UEFN.app` a petición del usuario. La configuración del proyecto y su manifiesto privado apuntan a esa misma app; no se conserva una copia duplicada. La app puede abrirse directamente sin Python ni CrossOver y requiere Rosetta de Apple.

Desde el 4 de octubre ambos perfiles comparten los archivos de Fortnite/UEFN de esa app. La carpeta `.runtime/apple-silicon/prefix/drive_c/Program Files/Epic Games/Fortnite` es un enlace a `Contents/SharedSupport/prefix/drive_c/Program Files/Epic Games/Fortnite` dentro del wrapper Rosetta. Los runtimes y el resto de sus prefijos siguen separados. Apple Silicon comprueba que el destino coincida exactamente con la configuración Rosetta y mantiene el rechazo de otros enlaces externos. Su manifiesto declara `shared_game_directory`; `.runtime/shared-game-receipt.json` registra la comparación y el espacio observado.

```text
uefn-for-macos/
├── README.md
├── app/
│   └── main.swift
├── bin/
│   ├── build-app.sh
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
│   ├── LIMPIEZA-2026-10-03.md
│   ├── PROJECT-STRUCTURE.md
│   ├── history/                  # Narrativa, guías y diagnósticos históricos
│   └── …                         # Auditorías y registros anteriores
├── .runtime/                     # Privado, fuera de Git
│   ├── rosetta-manifest.json     # Integridad del wrapper conservado
│   ├── shared-game-receipt.json  # Comparación y consolidación del juego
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
│   └── UEFN Manager.app/         # App generada
└── logs/                         # Logs privados de arranques y evidencia preservada
    └── evidence/apple-silicon-20261004/
```

`run-uefn.sh` usa el wrapper fijado en `config/uefn-runtime.json`. `run-native-uefn.sh` usa el manifiesto privado de Apple Silicon y comprueba la integridad del snapshot. El Manager solamente elige uno de los dos lanzadores y presenta su salida.

Los documentos históricos pueden mencionar rutas que ya no existen. Se conserva su narrativa y sus resultados; no se mantienen sus herramientas ni variantes como opciones ejecutables.

El [avance de Apple Silicon](AVANCE-APPLE-SILICON-2026-10-04.md) es la entrada vigente para el callback corregido, el mapa visible y la investigación de lentitud. `logs/evidence/apple-silicon-20261004/` conserva logs y recibos fuera de la rotación de `native-*`; sigue siendo privado y no se recupera mediante un clon de Git. El respaldo del proveedor y manifiesto originales está en `.runtime/fex-callback-backup-20261005T020621Z/`.
