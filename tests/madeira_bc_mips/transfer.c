#define COBJMACROS
#define INITGUID
#include <initguid.h>
#include <windows.h>
#include <d3d12.h>
#include <stdio.h>
#include <string.h>

typedef HRESULT (WINAPI *create_fn)(IUnknown *, D3D_FEATURE_LEVEL, REFIID, void **);
#define NEED(x, label) do { if (!(x)) { printf("INVALID: %s\n", label); return 2; } } while (0)

int main(int argc, char **argv) {
    int aligned = 0, bc7 = 0, wide = 0;
    for (int i=1; i<argc; i++) {
        if (!strcmp(argv[i], "aligned")) aligned = 1;
        else if (!strcmp(argv[i], "bc7")) bc7 = 1;
        else if (!strcmp(argv[i], "wide")) wide = 1;
        else { puts("INVALID: argument"); return 2; }
    }
    const unsigned blockbytes = bc7 ? 16 : 8;
    HMODULE lib = LoadLibraryA("madeira_d3d12.dll");
    NEED(lib, "provider load");
    create_fn create = (create_fn)GetProcAddress(lib, "MadeiraD3D12CreateDevice");
    NEED(create, "create export");
    ID3D12Device *dev = NULL;
    HRESULT hr = create(NULL, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void **)&dev);
    NEED(SUCCEEDED(hr) && dev, "device creation");
    D3D12_RESOURCE_DESC texdesc = {0};
    texdesc.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
    texdesc.Width = wide ? 16 : 8; texdesc.Height = 8; texdesc.DepthOrArraySize = 1; texdesc.MipLevels = 4;
    texdesc.Format = bc7 ? DXGI_FORMAT_BC7_UNORM : DXGI_FORMAT_BC1_UNORM; texdesc.SampleDesc.Count = 1;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprints[4]; UINT rows[4]; UINT64 sizes[4], total = 0;
    ID3D12Device_GetCopyableFootprints(dev, &texdesc, 0, 4, 0, footprints, rows, sizes, &total);
    NEED(total > 0 && total < 1024 * 1024, "footprint total");
    for (UINT i = 0; i < 4; i++)
        NEED(rows[i] && sizes[i], "empty mip footprint");
    if (aligned) for (int i = 0; i < 4; i++) {
        footprints[i].Footprint.Width = (footprints[i].Footprint.Width + 3) & ~3u;
        footprints[i].Footprint.Height = (footprints[i].Footprint.Height + 3) & ~3u;
    }
    D3D12_HEAP_PROPERTIES hp = {0}; hp.Type = D3D12_HEAP_TYPE_DEFAULT;
    ID3D12Resource *tex = NULL, *up = NULL, *rb = NULL;
    hr = ID3D12Device_CreateCommittedResource(dev,&hp,D3D12_HEAP_FLAG_NONE,&texdesc,
            D3D12_RESOURCE_STATE_COPY_DEST,NULL,&IID_ID3D12Resource,(void **)&tex);
    NEED(SUCCEEDED(hr) && tex, "BC1 texture creation");
    D3D12_RESOURCE_DESC buf = {0};
    buf.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER; buf.Width = total;
    buf.Height = 1; buf.DepthOrArraySize = 1; buf.MipLevels = 1;
    buf.SampleDesc.Count = 1; buf.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    hp.Type = D3D12_HEAP_TYPE_UPLOAD;
    hr = ID3D12Device_CreateCommittedResource(dev,&hp,D3D12_HEAP_FLAG_NONE,&buf,
            D3D12_RESOURCE_STATE_GENERIC_READ,NULL,&IID_ID3D12Resource,(void **)&up);
    NEED(SUCCEEDED(hr) && up, "upload buffer creation");
    hp.Type = D3D12_HEAP_TYPE_READBACK;
    hr = ID3D12Device_CreateCommittedResource(dev,&hp,D3D12_HEAP_FLAG_NONE,&buf,
            D3D12_RESOURCE_STATE_COPY_DEST,NULL,&IID_ID3D12Resource,(void **)&rb);
    NEED(SUCCEEDED(hr) && rb, "readback buffer creation");
    BYTE *src = NULL, *dst = NULL;
    NEED(SUCCEEDED(ID3D12Resource_Map(up,0,NULL,(void **)&src)) && src, "map upload");
    NEED(SUCCEEDED(ID3D12Resource_Map(rb,0,NULL,(void **)&dst)) && dst, "map readback");
    memset(src,0,(size_t)total); memset(dst,0xCD,(size_t)total);
    for (UINT i=0;i<4;i++) for (UINT row=0;row<rows[i];row++) for (UINT64 b=0;b<sizes[i];b++) {
        UINT64 pos=footprints[i].Offset + (UINT64)row*footprints[i].Footprint.RowPitch + b;
        NEED(pos < total,"footprint buffer bounds");
        src[pos]=(BYTE)((37*i+19*row+23*b+7)&255);
    }
    ID3D12CommandQueue *queue = NULL; ID3D12CommandAllocator *alloc = NULL;
    ID3D12GraphicsCommandList *list = NULL; ID3D12Fence *fence = NULL;
    D3D12_COMMAND_QUEUE_DESC qd = {0}; qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    hr = ID3D12Device_CreateCommandQueue(dev,&qd,&IID_ID3D12CommandQueue,(void **)&queue);
    NEED(SUCCEEDED(hr) && queue,"queue creation");
    hr = ID3D12Device_CreateCommandAllocator(dev,D3D12_COMMAND_LIST_TYPE_DIRECT,&IID_ID3D12CommandAllocator,(void **)&alloc);
    NEED(SUCCEEDED(hr) && alloc,"allocator creation");
    hr = ID3D12Device_CreateCommandList(dev,0,D3D12_COMMAND_LIST_TYPE_DIRECT,alloc,NULL,&IID_ID3D12GraphicsCommandList,(void **)&list);
    NEED(SUCCEEDED(hr) && list,"list creation");
    for (UINT i=0;i<4;i++) {
        D3D12_TEXTURE_COPY_LOCATION s={0}, d={0};
        s.pResource=up; s.Type=D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT; s.PlacedFootprint=footprints[i];
        d.pResource=tex; d.Type=D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX; d.SubresourceIndex=i;
        ID3D12GraphicsCommandList_CopyTextureRegion(list,&d,0,0,0,&s,NULL);
    }
    /* Overwrite the lower-right 4x4 block from the top-left upload block.
     * This exercises a nonzero destination origin and an explicit source box. */
    {
        D3D12_TEXTURE_COPY_LOCATION s={0}, d={0};
        D3D12_BOX box={0,0,0,4,4,1};
        s.pResource=up; s.Type=D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT; s.PlacedFootprint=footprints[0];
        d.pResource=tex; d.Type=D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX; d.SubresourceIndex=0;
        ID3D12GraphicsCommandList_CopyTextureRegion(list,&d,4,4,0,&s,&box);
    }
    D3D12_RESOURCE_BARRIER barrier={0};
    barrier.Type=D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    barrier.Transition.pResource=tex; barrier.Transition.Subresource=D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
    barrier.Transition.StateBefore=D3D12_RESOURCE_STATE_COPY_DEST; barrier.Transition.StateAfter=D3D12_RESOURCE_STATE_COPY_SOURCE;
    ID3D12GraphicsCommandList_ResourceBarrier(list,1,&barrier);
    for (UINT i=0;i<4;i++) {
        D3D12_TEXTURE_COPY_LOCATION s={0},d={0};
        s.pResource=tex; s.Type=D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX; s.SubresourceIndex=i;
        d.pResource=rb; d.Type=D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT; d.PlacedFootprint=footprints[i];
        ID3D12GraphicsCommandList_CopyTextureRegion(list,&d,0,0,0,&s,NULL);
    }
    NEED(SUCCEEDED(ID3D12GraphicsCommandList_Close(list)),"list close");
    hr=ID3D12Device_CreateFence(dev,0,D3D12_FENCE_FLAG_NONE,&IID_ID3D12Fence,(void **)&fence);
    NEED(SUCCEEDED(hr) && fence,"fence creation");
    ID3D12CommandList *lists[1]={(ID3D12CommandList *)list};
    ID3D12CommandQueue_ExecuteCommandLists(queue,1,lists);
    HANDLE done=CreateEventA(NULL,FALSE,FALSE,NULL); NEED(done,"event creation");
    NEED(SUCCEEDED(ID3D12Fence_SetEventOnCompletion(fence,1,done)),"fence completion");
    NEED(SUCCEEDED(ID3D12CommandQueue_Signal(queue,fence,1)),"queue signal");
    NEED(WaitForSingleObject(done,10000)==WAIT_OBJECT_0,"fence wait"); CloseHandle(done);
    int failures=0;
    for (UINT i=0;i<4;i++) {
        int ok=1;
        for (UINT row=0;row<rows[i];row++) for (UINT64 b=0;b<sizes[i];b++) {
            UINT64 pos=footprints[i].Offset+(UINT64)row*footprints[i].Footprint.RowPitch+b;
            UINT64 expected=pos;
            if (i == 0 && row == 1 && b >= blockbytes && b < 2 * blockbytes)
                expected=footprints[0].Offset+b-blockbytes;
            if (src[expected]!=dst[pos]) ok=0;
        }
        printf("%s transfer mip%u %s\n",bc7?"BC7":"BC1",i,ok?"PASS":"FAIL"); failures+=!ok;
    }
    printf("TRANSFER_%s mode=%s format=%s shape=%s failures=%d\n",failures?"FAIL":"PASS",aligned?"aligned":"reported",bc7?"BC7":"BC1",wide?"wide":"square",failures);
    return failures?1:0;
}
