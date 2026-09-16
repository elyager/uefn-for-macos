// Regression probe for the MoltenVK candidate without Win32 memory export.
#include <windows.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <cstdio>
int main() {
 IDXGIFactory4 *factory=nullptr;IDXGIAdapter1 *adapter=nullptr;ID3D12Device *device=nullptr;
 HRESULT hr=CreateDXGIFactory2(0,IID_PPV_ARGS(&factory));if(FAILED(hr))return 10;
 hr=factory->EnumAdapters1(0,&adapter);if(FAILED(hr))return 11;
 hr=D3D12CreateDevice(adapter,D3D_FEATURE_LEVEL_12_0,IID_PPV_ARGS(&device));
 printf("D3D12CreateDevice=%08lx\n",(unsigned long)hr);fflush(stdout);if(FAILED(hr))return 12;
 D3D12_HEAP_PROPERTIES heap={};heap.Type=D3D12_HEAP_TYPE_DEFAULT;
 D3D12_RESOURCE_DESC desc={};desc.Dimension=D3D12_RESOURCE_DIMENSION_TEXTURE2D;desc.Width=32;desc.Height=32;desc.DepthOrArraySize=1;desc.MipLevels=1;desc.Format=DXGI_FORMAT_B8G8R8A8_UNORM;desc.SampleDesc.Count=1;desc.Layout=D3D12_TEXTURE_LAYOUT_UNKNOWN;desc.Flags=D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET;
 ID3D12Resource *resource=nullptr;
 hr=device->CreateCommittedResource(&heap,D3D12_HEAP_FLAG_SHARED,&desc,D3D12_RESOURCE_STATE_COMMON,nullptr,IID_PPV_ARGS(&resource));
 printf("CreateSharedResource=%08lx\n",(unsigned long)hr);fflush(stdout);if(FAILED(hr))return 13;
 HANDLE handle=nullptr;
 hr=device->CreateSharedHandle(resource,nullptr,GENERIC_ALL,nullptr,&handle);
 printf("CreateSharedHandle=%08lx handle=%p\n",(unsigned long)hr,handle);fflush(stdout);
 if(handle)CloseHandle(handle);
 resource->Release();device->Release();adapter->Release();factory->Release();
 return hr==DXGI_ERROR_UNSUPPORTED?0:14;
}
