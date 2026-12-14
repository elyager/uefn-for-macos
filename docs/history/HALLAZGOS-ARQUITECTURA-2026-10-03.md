# Hallazgos: arquitectura y alternativas de UEFN en Apple Silicon

Fecha: 3 de octubre de 2026.

Este documento resume la conversación sobre las dos rutas conservadas. Se consultaron documentos del proyecto y fuentes públicas; no se ejecutó UEFN ni se realizaron nuevos benchmarks en esta conversación. Los resultados del editor son resultados previamente registrados, no verificaciones nuevas.

## 1. Arquitectura actual

| Componente | Ruta Rosetta | Ruta Apple Silicon experimental |
| --- | --- | --- |
| Aplicación | UEFN Windows x64 original | UEFN Windows x64 original |
| Traducción CPU | Rosetta 2 | FEX |
| Compatibilidad Windows | Wine Intel x86-64, ejecutado mediante Rosetta | Wine ARM64 con integración ARM64EC |
| Gráficos | D3DMetal: D3D12 → Metal | Backend D3D12 de Madeira: D3D12 → Metal |
| Resultado registrado | Apertura de proyectos, Verse, validación y sesión PS5; existen límites de transporte y URC | Conversión de shaders y creación del swapchain; ventana principal negra, sin editor utilizable verificado |

Ambas rutas se ejecutan en hardware Apple Silicon. La experimental elimina Rosetta, pero no convierte UEFN en una aplicación ARM64 nativa: FEX sigue traduciendo su código x64. CPU, APIs Windows y gráficos son problemas separados.

La selección vigente conserva UEFN 42.10 y D3D12 en ambas rutas. La experimental requiere macOS 27 o posterior. Véanse [README](../../README.md) y [registro de consolidación](LIMPIEZA-2026-10-03.md).

## 2. FEX frente a Rosetta

| Aspecto | FEX | Rosetta 2 |
| --- | --- | --- |
| Responsable | Proyecto de código abierto | Apple |
| Función | Traducción de instrucciones x86/x64 a ARM64 | Traducción de instrucciones Intel x64 para Apple Silicon |
| Entorno principal | Linux ARM64; dispone de integración con Wine | macOS |
| Uso aquí | Adaptación que traduce UEFN y mantiene Wine anfitrión ARM64 | Ejecuta la pila Intel Wine y el código x64 de UEFN |
| Posibilidad de modificar | Código fuente disponible | Implementación controlada por Apple |
| Comparación de rendimiento | No hay benchmark controlado que establezca un ganador | No hay benchmark controlado que establezca un ganador |

Fuentes: [FEX](https://github.com/FEX-Emu/FEX), [integración ARM64EC de FEX](https://wiki.fex-emu.com/index.php/Development%3AARM64EC), [Rosetta 2](https://support.apple.com/en-gb/guide/security/secebb113be1/web).

## 3. D3DMetal frente al backend D3D12 de Madeira

| Aspecto | D3DMetal | Madeira D3D12 |
| --- | --- | --- |
| Responsable | Apple | Proyecto Madeira, de código abierto |
| Función aquí | D3D12 → Metal | D3D12 → Metal |
| Pila conservada | Wine Intel + Rosetta | Wine ARM64 + FEX |
| Posibilidad de modificar | Implementación sin fuente pública disponible | Código fuente disponible |
| Evidencia del proyecto | Editor utilizable dentro de la pila Rosetta | Shaders y superficies gráficas; editor negro |
| Rendimiento | Sin comparación controlada frente a Madeira | Menos capas que la ruta Vulkan; no demuestra ventaja frente a D3DMetal |

Madeira completo reúne varios componentes; en esta comparación se habla específicamente de su implementación D3D12. Esta utiliza Metal Shader Converter de Apple para convertir shaders DXIL. La integración macOS del proyecto es experimental, con adaptaciones y correcciones propias; no equivale a una distribución macOS soportada por Apple.

Fuentes: [Game Porting Toolkit](https://developer.apple.com/games/game-porting-toolkit), [Madeira D3D12](https://github.com/willfaust/Madeira/blob/main/madeira-d3d12/README.md), [ensayo local](MADEIRA-2026-10-03.md).

## 4. Qué aporta CrossOver

CrossOver integra componentes D3DMetal de Apple dentro de su runtime Wine. CodeWeavers aporta su Wine, correcciones de compatibilidad, configuración, integración y pruebas. La versión de D3DMetal incluida puede diferir de la disponible en el toolkit de Apple.

No se encontró evidencia oficial de una implementación D3DMetal independiente y especialmente modificada por CodeWeavers. Diferencias de comportamiento pueden proceder de Wine, la integración, la configuración o la versión gráfica incluida; no deben atribuirse automáticamente a un D3DMetal especial.

Fuente: [explicación de CodeWeavers sobre la integración](https://www.codeweavers.com/blog/mjohnson/2023/9/27/crossover-235-is-a-real-game-changer).

## 5. Alternativas

### Traducción CPU: alternativas a FEX

| Alternativa | Aporte | Límite para UEFN en este Mac |
| --- | --- | --- |
| [Rosetta 2](https://support.apple.com/en-gb/guide/security/secebb113be1/web) | Traducción x64 → ARM64 de Apple | Ya utilizada en la ruta funcional; conserva la dependencia de Rosetta |
| [Box64](https://github.com/ptitSeb/box64) | Traducción x64 → ARM64 abierta y soporte de Wine | Principalmente Linux; no se verificó una sustitución lista para nuestro runtime macOS |
| [QEMU](https://www.qemu.org/docs/master/user/main.html) | Emulación general de CPU | No ofrece aquí un reemplazo listo de la integración Wine ARM64EC; sin flujo UEFN verificado |

[Hangover](https://github.com/AndreRH/hangover) es un proyecto de integración Wine y emuladores, no un traductor CPU independiente. Su ruta x64 documentada utiliza FEX; elegirlo no elimina automáticamente FEX.

### Gráficos: alternativas a Madeira D3D12

| Alternativa | Ruta | Límite para este proyecto |
| --- | --- | --- |
| [D3DMetal](https://developer.apple.com/games/game-porting-toolkit) | D3D12 → Metal | Funciona dentro de la pila Rosetta registrada; integración con nuestro Wine ARM64/FEX no verificada |
| [VKD3D-Proton](https://github.com/HansKristian-Work/vkd3d-proton) + [MoltenVK](https://github.com/KhronosGroup/MoltenVK) | D3D12 → Vulkan → Metal | Requiere cobertura compatible de funciones Vulkan e integración macOS; no es garantía de compatibilidad UEFN |
| [VKD3D-Proton macOS](https://github.com/metalsharp/vkd3d-proton-macos) | D3D12 → MoltenVK personalizado → Metal | El autor documenta una pila Wine x64/Rosetta; no se verificó UEFN ni su uso en nuestra ruta ARM64 |

[DXMT](https://github.com/3Shain/dxmt) implementa D3D10/11; no sustituye el backend D3D12 bajo el requisito vigente. La documentación local también registra experimentos anteriores VKD3D/MoltenVK retirados, sin editor utilizable demostrado; véase [consolidación](LIMPIEZA-2026-10-03.md).

## 6. Qué tendría que hacer Epic para una versión nativa

La aplicación de la guía de portabilidad de Apple a UEFN sería compilar UEFN y sus dependencias para macOS ARM64, utilizar el backend Metal de Unreal y portar/verificar las funciones específicas: Verse, autenticación, revisión de código y contenido, validación, publicación y playtesting.

Esto es una recomendación técnica derivada de la guía general de Apple, no una declaración de Apple específica sobre UEFN. El Unreal Editor convencional ya tiene soporte nativo Apple Silicon; UEFN añade componentes que requieren trabajo propio. Game Porting Toolkit permite evaluar el ejecutable Windows y preparar una portabilidad; una aplicación ARM64 final puede ejecutar su CPU directamente y usar Metal sin traducción de instrucciones x64.

Fuentes: [guía de Apple](https://developer.apple.com/games/game-porting-toolkit), [soporte nativo del Unreal Editor](https://www.unrealengine.com/tech-blog/unreal-engine-5-2-brings-native-support-for-apple-silicon-and-other-developments-for-macos), [requisitos oficiales UEFN: Windows PC](https://dev.epicgames.com/documentation/fortnite/install-and-launch-fortnite-creative-and-unreal-editor-for-fortnite?lang=en-US).

## 7. Decisiones y aprendizajes

- Para usar UEFN ahora, Rosetta + D3DMetal tiene la mayor evidencia funcional registrada en este proyecto.
- Para continuar la investigación ARM64, conviene identificar la causa de la ventana negra antes de sustituir FEX o Madeira: todavía no se atribuyó a un componente concreto.
- Un shader convertido, un swapchain creado o un probe gráfico correcto no certifican un editor utilizable.
- Menos capas de traducción no demuestran mayor rendimiento; hacen falta mediciones comparables con UEFN.
- Cambiar a una alternativa orientada a Linux supone trabajo de integración macOS, no solo cambiar un binario.
- La ruta nativa real requiere una compilación de Epic desde el código fuente de UEFN; las rutas locales actuales son capas de compatibilidad alrededor del ejecutable Windows.
