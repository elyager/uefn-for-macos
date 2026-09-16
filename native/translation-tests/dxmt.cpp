/* Windows x64 -> FEX/Wine -> D3D11/DXMT -> Metal.
 * The offscreen clear is copied to a staging texture and checked on the CPU. */
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <stdio.h>

#define HR(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { fprintf(stderr, "FAIL %s: %08lx\n", #x, (unsigned long)hr_); return 1; } } while (0)
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "FAIL %s\n", #x); return 1; } } while (0)

static int print_module(const wchar_t *name)
{
    HMODULE module = GetModuleHandleW(name);
    wchar_t path[MAX_PATH] = {};
    CHECK(module != nullptr);
    CHECK(GetModuleFileNameW(module, path, MAX_PATH) > 0);
    printf("module %ls: %ls\n", name, path);
    return 0;
}

int main(void)
{
    setvbuf(stdout, nullptr, _IONBF, 0);

    const D3D_FEATURE_LEVEL requested[] = {
        D3D_FEATURE_LEVEL_11_1,
        D3D_FEATURE_LEVEL_11_0,
    };
    D3D_FEATURE_LEVEL selected = D3D_FEATURE_LEVEL_9_1;
    ID3D11Device *device = nullptr;
    ID3D11DeviceContext *context = nullptr;
    HMODULE d3d11 = LoadLibraryW(L"d3d11.dll");
    if (!d3d11) {
        fprintf(stderr, "FAIL LoadLibraryW(d3d11.dll): win32=%lu\n",
                (unsigned long)GetLastError());
        return 1;
    }
    auto create_device = reinterpret_cast<decltype(&D3D11CreateDevice)>(
        GetProcAddress(d3d11, "D3D11CreateDevice"));
    CHECK(create_device != nullptr);
    HR(create_device(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0,
                     requested, ARRAYSIZE(requested), D3D11_SDK_VERSION,
                     &device, &selected, &context));
    CHECK(selected >= D3D_FEATURE_LEVEL_11_0);

    IDXGIDevice *dxgi_device = nullptr;
    IDXGIAdapter *adapter = nullptr;
    HR(device->QueryInterface(IID_PPV_ARGS(&dxgi_device)));
    HR(dxgi_device->GetAdapter(&adapter));
    DXGI_ADAPTER_DESC info = {};
    HR(adapter->GetDesc(&info));
    printf("adapter: %ls vendor=%04x device=%04x feature-level=%04x\n",
           info.Description, info.VendorId, info.DeviceId, selected);

    CHECK(print_module(L"d3d11.dll") == 0);
    CHECK(print_module(L"dxgi.dll") == 0);
    CHECK(print_module(L"winemetal.dll") == 0);

    D3D11_TEXTURE2D_DESC texture_desc = {};
    texture_desc.Width = 64;
    texture_desc.Height = 64;
    texture_desc.MipLevels = 1;
    texture_desc.ArraySize = 1;
    texture_desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    texture_desc.SampleDesc.Count = 1;
    texture_desc.Usage = D3D11_USAGE_DEFAULT;
    texture_desc.BindFlags = D3D11_BIND_RENDER_TARGET;
    ID3D11Texture2D *texture = nullptr;
    HR(device->CreateTexture2D(&texture_desc, nullptr, &texture));

    ID3D11RenderTargetView *target = nullptr;
    HR(device->CreateRenderTargetView(texture, nullptr, &target));
    const float color[] = {0.25f, 0.5f, 0.75f, 1.0f};
    context->ClearRenderTargetView(target, color);

    D3D11_TEXTURE2D_DESC staging_desc = texture_desc;
    staging_desc.Usage = D3D11_USAGE_STAGING;
    staging_desc.BindFlags = 0;
    staging_desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Texture2D *staging = nullptr;
    HR(device->CreateTexture2D(&staging_desc, nullptr, &staging));
    context->CopyResource(staging, texture);

    D3D11_MAPPED_SUBRESOURCE mapped = {};
    HR(context->Map(staging, 0, D3D11_MAP_READ, 0, &mapped));
    for (unsigned y = 0; y < 64; ++y) {
        const unsigned char *row = static_cast<const unsigned char *>(mapped.pData) + y * mapped.RowPitch;
        for (unsigned x = 0; x < 64; ++x) {
            const unsigned char *pixel = row + x * 4;
            CHECK(pixel[0] >= 63 && pixel[0] <= 64);
            CHECK(pixel[1] >= 127 && pixel[1] <= 128);
            CHECK(pixel[2] >= 191 && pixel[2] <= 192);
            CHECK(pixel[3] == 255);
        }
    }
    context->Unmap(staging, 0);
    HR(device->GetDeviceRemovedReason());

    puts("verified 4096 DXMT RGBA pixels");
    puts("PASS dxmt-clear");
    return 0;
}
