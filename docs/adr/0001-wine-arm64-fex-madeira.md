# Ejecutar UEFN con Wine ARM64, FEX y Madeira

> **Estado:** Histórico (octubre 2026). Para el backend gráfico D3D12/SM6 -> Metal, la ruta activa actual usa **MetalSharp Wine 6.0 + `lib/mullion`** (con toggle opcional `--rosetta`). Ver [ARCHITECTURE.md](../ARCHITECTURE.md) y [el índice histórico](../history/README.md).

Para abrir MinimalTest, editar y guardar en macOS, se elige Wine ARM64 como runtime, FEX para traducir las instrucciones del editor Windows x64 y Madeira para la ruta gráfica D3D12 hacia Metal. Se acepta la traducción CPU mediante FEX sobre el host ARM64; esta decisión no exige un ejecutable UEFN compilado para ARM64. Se conservan las restricciones previas de no depender de Rosetta ni CrossOver y mantener D3D12 como renderer del editor.
