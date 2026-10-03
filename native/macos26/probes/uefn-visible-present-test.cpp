#include <windows.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <wrl/client.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

using Microsoft::WRL::ComPtr;

#define HR(expression) do { HRESULT probe_hr = (expression); if (FAILED(probe_hr)) { \
    fprintf(stderr, "FAIL %s: %08lx\n", #expression, (unsigned long)probe_hr); return 1; \
} } while (0)

static const UINT width = 600, height = 360;
static unsigned input_count = 0;

struct HandleGuard {
    HANDLE value = nullptr;
    ~HandleGuard() { if (value) CloseHandle(value); }
};

static LRESULT CALLBACK window_proc(HWND window, UINT message, WPARAM wparam, LPARAM lparam)
{
    if (message == WM_LBUTTONDOWN || message == WM_KEYDOWN) ++input_count;
    if (message == WM_DESTROY) {
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(window, message, wparam, lparam);
}

static void transition(ID3D12GraphicsCommandList *list, ID3D12Resource *resource,
                       D3D12_RESOURCE_STATES before, D3D12_RESOURCE_STATES after)
{
    D3D12_RESOURCE_BARRIER barrier = {};
    barrier.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    barrier.Transition.pResource = resource;
    barrier.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
    barrier.Transition.StateBefore = before;
    barrier.Transition.StateAfter = after;
    list->ResourceBarrier(1, &barrier);
}

static void module_path(const wchar_t *name)
{
    wchar_t path[32768] = {};
    HMODULE module = GetModuleHandleW(name);
    if (module && GetModuleFileNameW(module, path, 32768))
        printf("MODULE %ls: %ls\n", name, path);
}

static int probe(bool uefn_format, unsigned duration, bool single_color)
{
    WNDCLASSW wc = {};
    wc.lpfnWndProc = window_proc;
    wc.hInstance = GetModuleHandleW(nullptr);
    wc.lpszClassName = L"UEFNVisiblePresentTest";
    wc.hCursor = LoadCursorW(nullptr, MAKEINTRESOURCEW(32512));
    if (!RegisterClassW(&wc)) {
        fprintf(stderr, "FAIL RegisterClassW: %lu\n", GetLastError());
        return 1;
    }
    const DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    RECT bounds = {0, 0, (LONG)width, (LONG)height};
    AdjustWindowRect(&bounds, style, FALSE);
    HWND window = CreateWindowW(wc.lpszClassName, L"UEFN D3D12 visible presentation probe",
                                style, 100, 100, bounds.right - bounds.left,
                                bounds.bottom - bounds.top, nullptr, nullptr, wc.hInstance, nullptr);
    if (!window) {
        fprintf(stderr, "FAIL CreateWindowW: %lu\n", GetLastError());
        return 1;
    }

    ComPtr<IDXGIFactory4> factory;
    HR(CreateDXGIFactory2(0, IID_PPV_ARGS(&factory)));
    ComPtr<IDXGIAdapter1> adapter;
    DXGI_ADAPTER_DESC1 adapter_desc = {};
    for (UINT index = 0; ; ++index) {
        HRESULT result = factory->EnumAdapters1(index, &adapter);
        if (result == DXGI_ERROR_NOT_FOUND) {
            fputs("FAIL no hardware DXGI adapter\n", stderr);
            return 1;
        }
        HR(result);
        HR(adapter->GetDesc1(&adapter_desc));
        if (!(adapter_desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE)) break;
        adapter.Reset();
    }
    printf("ADAPTER %ls vendor=%04x device=%04x\n", adapter_desc.Description,
           adapter_desc.VendorId, adapter_desc.DeviceId);
    ComPtr<ID3D12Device> device;
    HR(D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&device)));
    module_path(L"d3d12.dll");
    module_path(L"d3d12core.dll");
    module_path(L"dxgi.dll");

    D3D12_COMMAND_QUEUE_DESC queue_desc = {};
    queue_desc.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    ComPtr<ID3D12CommandQueue> queue;
    HR(device->CreateCommandQueue(&queue_desc, IID_PPV_ARGS(&queue)));
    DXGI_SWAP_CHAIN_DESC1 swap_desc = {};
    swap_desc.Width = width;
    swap_desc.Height = height;
    swap_desc.Format = uefn_format ? DXGI_FORMAT_R10G10B10A2_UNORM : DXGI_FORMAT_R8G8B8A8_UNORM;
    swap_desc.SampleDesc.Count = 1;
    swap_desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    swap_desc.BufferCount = uefn_format ? 3 : 2;
    swap_desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    swap_desc.Flags = uefn_format ? 0x842 : 0;
    ComPtr<IDXGISwapChain1> swap1;
    HR(factory->CreateSwapChainForHwnd(queue.Get(), window, &swap_desc, nullptr, nullptr, &swap1));
    ComPtr<IDXGISwapChain3> swap;
    HR(swap1.As(&swap));
    HR(factory->MakeWindowAssociation(window, DXGI_MWA_NO_ALT_ENTER));
    printf("CONFIG format=%s width=%u height=%u buffers=%u flags=0x%x duration=%u pattern=%s\n",
           uefn_format ? "uefn" : "rgba8", width, height, swap_desc.BufferCount,
           swap_desc.Flags, duration, single_color ? "single-magenta" : "three-bands");
    HandleGuard latency;
    if (uefn_format) {
        HR(swap->SetMaximumFrameLatency(2));
        UINT maximum = 0;
        HR(swap->GetMaximumFrameLatency(&maximum));
        if (maximum != 2) {
            fprintf(stderr, "FAIL frame latency maximum=%u expected=2\n", maximum);
            return 1;
        }
        latency.value = swap->GetFrameLatencyWaitableObject();
        if (!latency.value) {
            fputs("FAIL null frame latency waitable handle\n", stderr);
            return 1;
        }
        printf("LATENCY maximum=%u handle=%p\n", maximum, (void *)latency.value);
    }

    D3D12_DESCRIPTOR_HEAP_DESC heap_desc = {};
    heap_desc.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV;
    heap_desc.NumDescriptors = swap_desc.BufferCount;
    ComPtr<ID3D12DescriptorHeap> rtvs;
    HR(device->CreateDescriptorHeap(&heap_desc, IID_PPV_ARGS(&rtvs)));
    const UINT increment = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
    ComPtr<ID3D12Resource> backbuffers[3];
    for (UINT index = 0; index < swap_desc.BufferCount; ++index) {
        HR(swap->GetBuffer(index, IID_PPV_ARGS(&backbuffers[index])));
        auto handle = rtvs->GetCPUDescriptorHandleForHeapStart();
        handle.ptr += (SIZE_T)index * increment;
        device->CreateRenderTargetView(backbuffers[index].Get(), nullptr, handle);
    }

    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint = {};
    UINT64 bytes = 0;
    D3D12_RESOURCE_DESC texture_desc = backbuffers[0]->GetDesc();
    device->GetCopyableFootprints(&texture_desc, 0, 1, 0, &footprint, nullptr, nullptr, &bytes);
    D3D12_HEAP_PROPERTIES readback_heap = {};
    readback_heap.Type = D3D12_HEAP_TYPE_READBACK;
    D3D12_RESOURCE_DESC buffer_desc = {};
    buffer_desc.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    buffer_desc.Width = bytes;
    buffer_desc.Height = 1;
    buffer_desc.DepthOrArraySize = 1;
    buffer_desc.MipLevels = 1;
    buffer_desc.SampleDesc.Count = 1;
    buffer_desc.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    ComPtr<ID3D12Resource> readback;
    HR(device->CreateCommittedResource(&readback_heap, D3D12_HEAP_FLAG_NONE, &buffer_desc,
                                      D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&readback)));
    ComPtr<ID3D12CommandAllocator> allocator;
    HR(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
    ComPtr<ID3D12GraphicsCommandList> list;
    HR(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator.Get(),
                                nullptr, IID_PPV_ARGS(&list)));
    HR(list->Close());
    ComPtr<ID3D12Fence> fence;
    HR(device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
    HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!event) return 1;

    ShowWindow(window, SW_SHOW);
    UpdateWindow(window);
    const float magenta[] = {1, 0, 1, 1}, green[] = {0, 1, 0, 1}, cyan[] = {0, 1, 1, 1};
    const D3D12_RECT middle = {(LONG)width / 3, 0, (LONG)width * 2 / 3, (LONG)height};
    const D3D12_RECT right = {(LONG)width * 2 / 3, 0, (LONG)width, (LONG)height};
    const uint32_t rgba8[] = {0xffff00ffu, 0xff00ff00u, 0xffffff00u};
    const uint32_t rgb10[] = {0xfff003ffu, 0xc00ffc00u, 0xfffffc00u};
    const uint32_t *expected = uefn_format ? rgb10 : rgba8;
    const ULONGLONG started = GetTickCount64();
    UINT64 frames = 0;
    UINT64 latency_waits = 0;
    while (GetTickCount64() - started < (ULONGLONG)duration * 1000) {
        MSG message;
        while (PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE)) {
            if (message.message == WM_QUIT) {
                fputs("FAIL window closed before bounded run completed\n", stderr);
                CloseHandle(event);
                return 1;
            }
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
        if (uefn_format) {
            const ULONGLONG wait_started = GetTickCount64();
            const DWORD waited = WaitForSingleObject(latency.value, 5000);
            if (waited != WAIT_OBJECT_0) {
                fprintf(stderr, "FAIL frame latency wait frame=%llu result=%08lx error=%lu\n",
                        (unsigned long long)frames, (unsigned long)waited,
                        waited == WAIT_FAILED ? GetLastError() : 0);
                CloseHandle(event);
                return 1;
            }
            ++latency_waits;
            if (!frames) printf("LATENCY first-frame=WAIT_OBJECT_0 elapsed_ms=%llu before-render\n",
                                (unsigned long long)(GetTickCount64() - wait_started));
        }
        HR(allocator->Reset());
        HR(list->Reset(allocator.Get(), nullptr));
        const UINT index = swap->GetCurrentBackBufferIndex();
        if (index >= swap_desc.BufferCount) {
            fprintf(stderr, "FAIL invalid backbuffer index=%u\n", index);
            CloseHandle(event);
            return 1;
        }
        ID3D12Resource *buffer = backbuffers[index].Get();
        auto handle = rtvs->GetCPUDescriptorHandleForHeapStart();
        handle.ptr += (SIZE_T)index * increment;
        transition(list.Get(), buffer, D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_RENDER_TARGET);
        list->ClearRenderTargetView(handle, magenta, 0, nullptr);
        if (!single_color) {
            list->ClearRenderTargetView(handle, green, 1, &middle);
            list->ClearRenderTargetView(handle, cyan, 1, &right);
        }
        transition(list.Get(), buffer, D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE);
        D3D12_TEXTURE_COPY_LOCATION source = {}, destination = {};
        source.pResource = buffer;
        source.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
        destination.pResource = readback.Get();
        destination.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
        destination.PlacedFootprint = footprint;
        list->CopyTextureRegion(&destination, 0, 0, 0, &source, nullptr);
        transition(list.Get(), buffer, D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
        HR(list->Close());
        ID3D12CommandList *submitted[] = {list.Get()};
        queue->ExecuteCommandLists(1, submitted);
        HR(queue->Signal(fence.Get(), frames + 1));
        HR(fence->SetEventOnCompletion(frames + 1, event));
        if (WaitForSingleObject(event, 5000) != WAIT_OBJECT_0) {
            fputs("FAIL GPU fence did not complete within five seconds\n", stderr);
            CloseHandle(event);
            return 1;
        }

        unsigned char *pixels = nullptr;
        D3D12_RANGE range = {0, (SIZE_T)bytes};
        HR(readback->Map(0, &range, (void **)&pixels));
        bool matched = true;
        for (UINT y = 0; y < height && matched; ++y) {
            for (UINT x = 0; x < width; ++x) {
                uint32_t actual = 0;
                memcpy(&actual, pixels + footprint.Offset + (SIZE_T)y * footprint.Footprint.RowPitch + x * 4, 4);
                const uint32_t wanted = expected[single_color ? 0 : x / (width / 3)];
                if (actual != wanted) {
                    fprintf(stderr, "FAIL readback frame=%llu x=%u y=%u actual=%08x expected=%08x\n",
                            (unsigned long long)frames, x, y, actual, wanted);
                    matched = false;
                    break;
                }
            }
        }
        D3D12_RANGE written = {0, 0};
        readback->Unmap(0, &written);
        if (!matched) {
            CloseHandle(event);
            return 1;
        }
        if (!frames) printf("READBACK verified=%u pixels %s before-first-present\n", width * height,
                           single_color ? "color=magenta" : "bands=magenta,green,cyan");
        HRESULT present = swap->Present(1, 0);
        HR(present);
        if (present != S_OK) {
            fprintf(stderr, "FAIL Present status=%08lx (including occlusion, not counted as success)\n", (unsigned long)present);
            CloseHandle(event);
            return 1;
        }
        ++frames;
        if (frames == 1 || frames % 10 == 0) {
            wchar_t title[160];
            swprintf(title, 160, L"D3D12 %ls | %ls | frame %llu | input %u",
                     uefn_format ? L"UEFN RGB10" : L"RGBA8",
                     single_color ? L"MAGENTA" : L"MAGENTA GREEN CYAN", (unsigned long long)frames, input_count);
            SetWindowTextW(window, title);
        }
        if (frames == 1) printf("PRESENT first-frame=S_OK hwnd=%p\n", (void *)window);
        // Keep the message loop and visible window alive with bounded CPU/GPU work.
        Sleep(40);
    }
    CloseHandle(event);
    DestroyWindow(window);
    if (uefn_format) printf("LATENCY waits=%llu frames=%llu all=WAIT_OBJECT_0\n",
                            (unsigned long long)latency_waits, (unsigned long long)frames);
    printf("EVIDENCE frames=%llu readbacks=%llu input_events=%u elapsed_ms=%llu\n",
           (unsigned long long)frames, (unsigned long long)frames, input_count,
           (unsigned long long)(GetTickCount64() - started));
    if (!frames) return 1;
    puts("PASS d3d12-visible-present-api-readback");
    puts("LIMIT visible pixels require independent native screen capture; API/readback alone do not prove presentation");
    return 0;
}

int main(int argc, char **argv)
{
    setvbuf(stdout, nullptr, _IONBF, 0);
    if ((argc != 3 && argc != 4) || (strcmp(argv[1], "rgba8") && strcmp(argv[1], "uefn")) ||
        (argc == 4 && strcmp(argv[3], "single"))) {
        fputs("usage: uefn-visible-present-test.exe rgba8|uefn duration-seconds(1..300) [single]\n", stderr);
        return 2;
    }
    char *end = nullptr;
    const unsigned long duration = strtoul(argv[2], &end, 10);
    if (!argv[2][0] || *end || duration < 1 || duration > 300) return 2;
    return probe(!strcmp(argv[1], "uefn"), (unsigned)duration, argc == 4);
}
