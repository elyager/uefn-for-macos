#include <windows.h>
#include <cstdio>
static volatile LONG done,started;
static DWORD WINAPI wait_thread(void*) {
  InterlockedExchange(&started,1);
  LONG zero=0;
  while(!done) WaitOnAddress((void*)&done,&zero,sizeof zero,1);
  return 0x1234;
}
int main() {
  auto ntdll=(unsigned char*)GetModuleHandleW(L"ntdll.dll");
  MEMORY_BASIC_INFORMATION m{};
  auto patch_page=ntdll+0xf2000;
  VirtualQuery(patch_page,&m,sizeof m);
  printf("ntdll=%p patch_page=%p before=%lx\n",ntdll,patch_page,m.Protect);fflush(stdout);
  auto t=CreateThread(nullptr,0,wait_thread,nullptr,0,nullptr);
  while(!started)Sleep(1);
  Sleep(50);
  DWORD old=0,unused=0;
  BOOL ok=VirtualProtect(patch_page,4096,PAGE_EXECUTE_READWRITE,&old);
  printf("RWX result=%d old=%lx error=%lu\n",ok,old,GetLastError());fflush(stdout);
  Sleep(250);
  if(ok)VirtualProtect(patch_page,4096,old,&unused);
  InterlockedExchange(&done,1);WakeByAddressAll((void*)&done);
  auto wait=WaitForSingleObject(t,3000);
  DWORD code=0;GetExitCodeThread(t,&code);
  printf("restored worker_join=%lx worker_code=%lx\n",wait,code);fflush(stdout);
  return ok&&wait==WAIT_OBJECT_0&&code==0x1234?0:1;
}
