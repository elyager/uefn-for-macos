# Compatibilidad de Lore sobre QUIC

El parche modifica `dlls/ws2_32/socket.c` de Wine. Las opciones `IP_ECN` e `IPV6_ECN` permiten que los sockets UDP de la familia correspondiente continúen sin marcar ECN. Si la consulta `IPV6_V6ONLY` devuelve `WSAEINVAL` en un socket UDP IPv4, el parche devuelve falso. Esto permite que Lore abra el transporte QUIC para `lores://`.

El DLL ARM64X incluido se compiló desde [el código de Wine fijado por MetalSharp 6.0](https://github.com/metalsharp/MetalSharp-Wine/tree/702b230e88d538a2fa77bc3541726fcd7ada8f74), con [lore-udp-compat.patch](lore-udp-compat.patch). Para recompilarlo, aplique el parche con `git apply` en ese checkout. Con LLVM MinGW 20261020 para macOS, Xcode y Bison 3.0 o posterior disponibles, configure desde un directorio de compilación separado. Ajuste la ruta a `configure` según la ubicación del checkout.

```sh
MACOSX_DEPLOYMENT_TARGET=15.0 CC=/usr/bin/clang CXX=/usr/bin/clang++ \
  ../wine/configure --enable-archs=arm64ec,aarch64 --with-mingw=llvm-mingw \
  --without-x --without-wayland --without-gettextpo
make dlls/ws2_32/aarch64-windows/ws2_32.dll
```

El instalador incluye el binario verificado, cuyo SHA-256 se fija en el lanzador. En la primera ejecución, el lanzador aplica el DLL al runtime MetalSharp 6.0 ARM64 y al directorio `system32` del prefijo. Los perfiles existentes reciben la misma actualización al abrir el lanzador.

El 10 de noviembre de 2026, el binario superó seis comprobaciones de Winsock. LoreFully completó la consulta de historial remoto sobre QUIC y UEFN completó la subida de su repositorio temporal en 5,09 segundos. El usuario confirmó la sesión en PS5 con el runtime aislado. Tras instalar el mismo DLL en el runtime habitual, las seis comprobaciones de Winsock volvieron a pasar.

[Aviso de Wine](LICENSE) · [Licencia de Wine](COPYING.LIB)

Modificación de `dlls/ws2_32/socket.c` registrada el 2026-11-10 (LGPL-2.1 §2(b)). Para garantizar disponibilidad continua del código fuente correspondiente (LGPL-2.1 §4), conserve o publique el tarball/fork del commit `702b230e88d538a2fa77bc3541726fcd7ada8f74` junto con las publicaciones que distribuyan `ws2_32.dll`.
