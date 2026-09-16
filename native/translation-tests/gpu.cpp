/* Windows x64 -> FEX/Wine -> D3D12/VKD3D -> Vulkan/MoltenVK -> Metal.
 * Offscreen tests compare GPU readback, not just successful API returns. */
#include <windows.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <d3dcompiler.h>
#include <dxcapi.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <vector>

#define HR(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { fprintf(stderr, "FAIL %s: %08lx\n", #x, (unsigned long)hr_); return 1; } } while (0)
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "FAIL %s\n", #x); return 1; } } while (0)

static ID3D12Device *device;
static ID3D12CommandQueue *queue;
static ID3D12GraphicsCommandList *list;

static int setup(void)
{
    IDXGIFactory4 *factory = nullptr;
    HR(CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
    IDXGIAdapter1 *adapter = nullptr;
    HR(factory->EnumAdapters1(0, &adapter));
    DXGI_ADAPTER_DESC1 info = {};
    HR(adapter->GetDesc1(&info));
    printf("adapter: %ls vendor=%04x device=%04x\n", info.Description, info.VendorId, info.DeviceId);
    CHECK(!(info.Flags & DXGI_ADAPTER_FLAG_SOFTWARE));
    HR(D3D12CreateDevice(adapter, D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&device)));
    D3D12_COMMAND_QUEUE_DESC desc = {};
    desc.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    HR(device->CreateCommandQueue(&desc, IID_PPV_ARGS(&queue)));
    ID3D12CommandAllocator *allocator = nullptr;
    HR(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
    HR(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator, nullptr, IID_PPV_ARGS(&list)));
    return 0;
}

static int buffer(UINT64 size, D3D12_HEAP_TYPE heapType, D3D12_RESOURCE_STATES state,
                  D3D12_RESOURCE_FLAGS flags, ID3D12Resource **out)
{
    D3D12_HEAP_PROPERTIES heap = {};
    heap.Type = heapType;
    D3D12_RESOURCE_DESC desc = {};
    desc.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    desc.Width = size;
    desc.Height = 1;
    desc.DepthOrArraySize = desc.MipLevels = 1;
    desc.SampleDesc.Count = 1;
    desc.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    desc.Flags = flags;
    HR(device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &desc, state, nullptr, IID_PPV_ARGS(out)));
    return 0;
}

static void transition(ID3D12Resource *resource, D3D12_RESOURCE_STATES before, D3D12_RESOURCE_STATES after)
{
    D3D12_RESOURCE_BARRIER b = {};
    b.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    b.Transition.pResource = resource;
    b.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
    b.Transition.StateBefore = before;
    b.Transition.StateAfter = after;
    list->ResourceBarrier(1, &b);
}

static int submit(void)
{
    HR(list->Close());
    ID3D12CommandList *lists[] = {list};
    queue->ExecuteCommandLists(1, lists);
    ID3D12Fence *fence = nullptr;
    HR(device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
    HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    CHECK(event != nullptr);
    HR(queue->Signal(fence, 1));
    HR(fence->SetEventOnCompletion(1, event));
    CHECK(WaitForSingleObject(event, 10000) == WAIT_OBJECT_0);
    HR(device->GetDeviceRemovedReason());
    CloseHandle(event);
    fence->Release();
    return 0;
}

static int clear_readback(void)
{
    D3D12_HEAP_PROPERTIES heap = {};
    heap.Type = D3D12_HEAP_TYPE_DEFAULT;
    D3D12_RESOURCE_DESC desc = {};
    desc.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
    desc.Width = 64; desc.Height = 64;
    desc.DepthOrArraySize = desc.MipLevels = 1;
    desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    desc.SampleDesc.Count = 1;
    desc.Flags = D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET;
    ID3D12Resource *texture = nullptr, *readback = nullptr;
    HR(device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &desc,
        D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr, IID_PPV_ARGS(&texture)));
    D3D12_DESCRIPTOR_HEAP_DESC hd = {};
    hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV; hd.NumDescriptors = 1;
    ID3D12DescriptorHeap *rtvs = nullptr;
    HR(device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&rtvs)));
    D3D12_CPU_DESCRIPTOR_HANDLE handle = rtvs->GetCPUDescriptorHandleForHeapStart();
    device->CreateRenderTargetView(texture, nullptr, handle);
    const float color[] = {1, 0, 1, 1};
    list->ClearRenderTargetView(handle, color, 0, nullptr);
    transition(texture, D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE);
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint = {};
    UINT64 bytes = 0;
    device->GetCopyableFootprints(&desc, 0, 1, 0, &footprint, nullptr, nullptr, &bytes);
    CHECK(buffer(bytes, D3D12_HEAP_TYPE_READBACK, D3D12_RESOURCE_STATE_COPY_DEST,
                 D3D12_RESOURCE_FLAG_NONE, &readback) == 0);
    D3D12_TEXTURE_COPY_LOCATION src = {}, dst = {};
    src.pResource = texture; src.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
    dst.pResource = readback; dst.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
    dst.PlacedFootprint = footprint;
    list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
    CHECK(submit() == 0);
    unsigned char *pixels = nullptr;
    D3D12_RANGE range = {0, (SIZE_T)bytes};
    HR(readback->Map(0, &range, (void **)&pixels));
    for (unsigned y = 0; y < 64; ++y) for (unsigned x = 0; x < 64; ++x) {
        unsigned char *p = pixels + footprint.Offset + y * footprint.Footprint.RowPitch + x * 4;
        CHECK(p[0] == 255 && p[1] == 0 && p[2] == 255 && p[3] == 255);
    }
    D3D12_RANGE written = {0, 0};
    readback->Unmap(0, &written);
    puts("verified 4096 RGBA pixels");
    puts("PASS gpu-clear");
    return 0;
}

// mode: 0 = HLSL -> DXBC, 1 = precompiled DXIL, 2 = HLSL -> DXIL via UEFN's DXC.
static int compute(const char *path, int mode)
{
    FILE *file = fopen(path, "rb");
    CHECK(file != nullptr);
    CHECK(fseek(file, 0, SEEK_END) == 0);
    long size = ftell(file);
    CHECK(size > 0 && size <= 16 * 1024 * 1024);
    rewind(file);
    std::vector<unsigned char> data((size_t)size);
    CHECK(fread(data.data(), 1, data.size(), file) == data.size());
    fclose(file);
    ID3DBlob *shader = nullptr, *errors = nullptr;
    D3D12_SHADER_BYTECODE bytecode = {data.data(), data.size()};
    if (mode == 0) {
        HRESULT hr = D3DCompile(data.data(), data.size(), path, nullptr, nullptr, "main", "cs_5_0",
                               D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &shader, &errors);
        if (errors) fprintf(stderr, "%.*s\n", (int)errors->GetBufferSize(), (char *)errors->GetBufferPointer());
        HR(hr);
        bytecode = {shader->GetBufferPointer(), shader->GetBufferSize()};
    } else if (mode == 2) {
        puts("DXC: loading dxcompiler.dll");
        HMODULE module = LoadLibraryW(L"dxcompiler.dll");
        CHECK(module != nullptr);
        auto create = (DxcCreateInstanceProc)(void *)GetProcAddress(module, "DxcCreateInstance");
        CHECK(create != nullptr);
        IDxcCompiler3 *compiler = nullptr;
        puts("DXC: creating compiler");
        HR(create(CLSID_DxcCompiler, IID_PPV_ARGS(&compiler)));
        DxcBuffer source = {data.data(), data.size(), DXC_CP_UTF8};
        const wchar_t *arguments[] = {L"compute.hlsl", L"-E", L"main", L"-T", L"cs_6_0", L"-O3"};
        IDxcResult *result = nullptr;
        puts("DXC: compiling cs_6_0");
        HR(compiler->Compile(&source, arguments, (UINT32)(sizeof(arguments) / sizeof(arguments[0])),
                             nullptr, IID_PPV_ARGS(&result)));
        puts("DXC: reading compiler result");
        IDxcBlobUtf8 *diagnostics = nullptr;
        HR(result->GetOutput(DXC_OUT_ERRORS, IID_PPV_ARGS(&diagnostics), nullptr));
        if (diagnostics && diagnostics->GetStringLength()) fprintf(stderr, "%s\n", diagnostics->GetStringPointer());
        HRESULT status = E_FAIL;
        HR(result->GetStatus(&status));
        HR(status);
        IDxcBlob *object = nullptr;
        HR(result->GetOutput(DXC_OUT_OBJECT, IID_PPV_ARGS(&object), nullptr));
        CHECK(object != nullptr);
        bytecode = {object->GetBufferPointer(), object->GetBufferSize()};
    }
    printf("shader input: %s\n", mode == 2 ? "UEFN DXC / DXIL cs_6_0" : mode == 1 ? "precompiled DXIL" : "HLSL cs_5_0 / DXBC (D3D12)");
    D3D12_ROOT_PARAMETER parameter = {};
    parameter.ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
    parameter.Descriptor.ShaderRegister = 0;
    D3D12_ROOT_SIGNATURE_DESC rootDesc = {};
    rootDesc.NumParameters = 1; rootDesc.pParameters = &parameter;
    ID3DBlob *serialized = nullptr;
    HR(D3D12SerializeRootSignature(&rootDesc, D3D_ROOT_SIGNATURE_VERSION_1, &serialized, nullptr));
    ID3D12RootSignature *root = nullptr;
    HR(device->CreateRootSignature(0, serialized->GetBufferPointer(), serialized->GetBufferSize(), IID_PPV_ARGS(&root)));
    D3D12_COMPUTE_PIPELINE_STATE_DESC pipelineDesc = {};
    pipelineDesc.pRootSignature = root; pipelineDesc.CS = bytecode;
    ID3D12PipelineState *pipeline = nullptr;
    HR(device->CreateComputePipelineState(&pipelineDesc, IID_PPV_ARGS(&pipeline)));
    ID3D12Resource *output = nullptr, *readback = nullptr;
    CHECK(buffer(256 * 4, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_UNORDERED_ACCESS,
                 D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS, &output) == 0);
    CHECK(buffer(256 * 4, D3D12_HEAP_TYPE_READBACK, D3D12_RESOURCE_STATE_COPY_DEST,
                 D3D12_RESOURCE_FLAG_NONE, &readback) == 0);
    list->SetComputeRootSignature(root);
    list->SetPipelineState(pipeline);
    list->SetComputeRootUnorderedAccessView(0, output->GetGPUVirtualAddress());
    list->Dispatch(4, 1, 1);
    transition(output, D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COPY_SOURCE);
    list->CopyBufferRegion(readback, 0, output, 0, 256 * 4);
    CHECK(submit() == 0);
    uint32_t *values = nullptr;
    D3D12_RANGE range = {0, 256 * 4};
    HR(readback->Map(0, &range, (void **)&values));
    for (unsigned i = 0; i < 256; ++i) {
        if (values[i] != ((i * 17u) ^ 0x5a5a1234u)) {
            fprintf(stderr, "FAIL element %u: got %08x expected %08x\n", i, values[i], (i * 17u) ^ 0x5a5a1234u);
            return 1;
        }
    }
    D3D12_RANGE written = {0, 0};
    readback->Unmap(0, &written);
    puts("verified 256 GPU-computed integers");
    puts(mode ? "PASS gpu-dxil" : "PASS gpu-compute");
    return 0;
}

int main(int argc, char **argv)
{
    setvbuf(stdout, nullptr, _IONBF, 0);
    if (argc < 2) return 2;
    if (setup()) return 1;
    if (!strcmp(argv[1], "gpu-clear")) return clear_readback();
    if (argc == 3 && !strcmp(argv[1], "gpu-compute")) return compute(argv[2], 0);
    if (argc == 3 && !strcmp(argv[1], "gpu-dxil")) return compute(argv[2], 1);
    if (argc == 3 && !strcmp(argv[1], "gpu-dxil-hlsl")) return compute(argv[2], 2);
    return 2;
}
