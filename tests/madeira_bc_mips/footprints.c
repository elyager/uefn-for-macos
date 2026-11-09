#define COBJMACROS
#define INITGUID
#include <initguid.h>
#include <windows.h>
#include <d3d12.h>
#include <stdio.h>

typedef HRESULT (WINAPI *create_fn)(IUnknown *, D3D_FEATURE_LEVEL, REFIID, void **);
typedef const char *(*marker_fn)(void);

int main(void) {
    HMODULE lib = LoadLibraryA("madeira_d3d12.dll");
    if (!lib) { printf("INVALID: provider load failed %lu\n", GetLastError()); return 2; }
    create_fn create = (create_fn)GetProcAddress(lib, "MadeiraD3D12CreateDevice");
    marker_fn marker = (marker_fn)GetProcAddress(lib, "MadeiraD3D12GetBuildMarker");
    if (!create || !marker) { puts("INVALID: missing provider export"); return 2; }
    printf("provider: %s\n", marker());
    ID3D12Device *device = NULL;
    HRESULT hr = create(NULL, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void **)&device);
    if (FAILED(hr) || !device) { printf("INVALID: device %#lx\n", hr); return 2; }
    int failures = 0;
    const struct {DXGI_FORMAT format; const char *name; unsigned block; unsigned bytes;} formats[] = {
        {DXGI_FORMAT_BC1_UNORM, "BC1", 4, 8},
        {DXGI_FORMAT_BC7_UNORM, "BC7", 4, 16},
        {DXGI_FORMAT_R8G8B8A8_UNORM, "RGBA8", 1, 4},
    };
    for (unsigned f = 0; f < sizeof(formats)/sizeof(formats[0]); f++) {
        D3D12_RESOURCE_DESC d = {0};
        d.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
        d.Width = 8; d.Height = 8; d.DepthOrArraySize = 1; d.MipLevels = 4;
        d.Format = formats[f].format; d.SampleDesc.Count = 1;
        D3D12_PLACED_SUBRESOURCE_FOOTPRINT layouts[4]; UINT rows[4]; UINT64 sizes[4], total;
        ID3D12Device_GetCopyableFootprints(device, &d, 0, 4, 0, layouts, rows, sizes, &total);
        for (unsigned i = 0; i < 4; i++) {
            unsigned actual = 8 >> i, b = formats[f].block;
            unsigned aligned = ((actual + b - 1) / b) * b;
            unsigned expected_rows = aligned / b;
            unsigned expected_rowbytes = (aligned / b) * formats[f].bytes;
            int ok = layouts[i].Footprint.Width == aligned && layouts[i].Footprint.Height == aligned &&
                     rows[i] == expected_rows && sizes[i] == expected_rowbytes &&
                     layouts[i].Footprint.RowPitch == 256;
            printf("%s mip%u: %ux%u rows=%u bytes=%llu pitch=%u %s\n", formats[f].name, i,
                   layouts[i].Footprint.Width, layouts[i].Footprint.Height, rows[i],
                   (unsigned long long)sizes[i], layouts[i].Footprint.RowPitch, ok ? "PASS" : "FAIL");
            failures += !ok;
        }
    }
    ID3D12Device_Release(device);
    printf("FOOTPRINT_%s failures=%d\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
