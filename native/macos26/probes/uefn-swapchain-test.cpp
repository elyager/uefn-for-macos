#include <windows.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <stdio.h>
#define CHECK(x) do {HRESULT hr=(x); printf("%s: %08lx\n",#x,(unsigned long)hr);fflush(stdout);if(FAILED(hr))return 1;}while(0)
int main(){
WNDCLASSW wc={};wc.lpfnWndProc=DefWindowProcW;wc.hInstance=GetModuleHandleW(NULL);wc.lpszClassName=L"UEFNSwapchainTest";RegisterClassW(&wc);
HWND hwnd=CreateWindowW(wc.lpszClassName,L"UEFN swapchain verification",WS_OVERLAPPEDWINDOW|WS_VISIBLE,100,100,640,480,NULL,NULL,wc.hInstance,NULL);
IDXGIFactory4 *factory=nullptr;CHECK(CreateDXGIFactory2(0,IID_PPV_ARGS(&factory)));
IDXGIAdapter1 *adapter=nullptr;CHECK(factory->EnumAdapters1(0,&adapter));
ID3D12Device *device=nullptr;CHECK(D3D12CreateDevice(adapter,D3D_FEATURE_LEVEL_12_0,IID_PPV_ARGS(&device)));
D3D12_FEATURE_DATA_SHADER_MODEL model={D3D_SHADER_MODEL_6_6};CHECK(device->CheckFeatureSupport(D3D12_FEATURE_SHADER_MODEL,&model,sizeof(model)));printf("Shader model: %x\n",model.HighestShaderModel);
D3D12_COMMAND_QUEUE_DESC qd={};qd.Type=D3D12_COMMAND_LIST_TYPE_DIRECT;ID3D12CommandQueue *queue=nullptr;CHECK(device->CreateCommandQueue(&qd,IID_PPV_ARGS(&queue)));
DXGI_SWAP_CHAIN_DESC1 desc={};desc.Width=640;desc.Height=480;desc.Format=DXGI_FORMAT_R10G10B10A2_UNORM;desc.SampleDesc.Count=1;desc.BufferUsage=DXGI_USAGE_RENDER_TARGET_OUTPUT;desc.BufferCount=3;desc.SwapEffect=DXGI_SWAP_EFFECT_FLIP_DISCARD;desc.Flags=0x842;
IDXGISwapChain1 *swap=nullptr;CHECK(factory->CreateSwapChainForHwnd(queue,hwnd,&desc,NULL,NULL,&swap));
ID3D12Resource *buffer=nullptr;CHECK(swap->GetBuffer(0,IID_PPV_ARGS(&buffer)));CHECK(swap->Present(1,0));
puts("PASS UEFN-format swapchain creation, buffer access and present");fflush(stdout);DestroyWindow(hwnd);return 0;
}
