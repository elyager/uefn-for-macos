#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <libkern/OSCacheControl.h>
typedef struct {uint16_t len,max;uint32_t pad;uint16_t *buf;} U;
static int enabled,queries; static char order[8];static int count;
static uint32_t env_query(void *unused,U *name,U *value){queries++;order[count++]='E';value->len=2;value->buf[0]=enabled?'1':'0';return 0;}
static uint32_t equal(U*a,U*b,int ignore){order[count++]='N';if(a->len!=b->len)return 0;for(int i=0;i<a->len/2;i++){int x=a->buf[i],y=b->buf[i];if(ignore){if(x>='A'&&x<='Z')x+=32;if(y>='A'&&y<='Z')y+=32;}if(x!=y)return 0;}return 1;}
extern int enter_gate(void *,void *);
__asm__(".text\n.globl _enter_gate\n.p2align 2\n_enter_gate:\n stp x28,x30,[sp,#-16]!\n sub sp,sp,#0x940\n mov x28,x1\n br x0\n");
static uint32_t u32(unsigned char*b,size_t n){uint32_t v;memcpy(&v,b+n,4);return v;}
static uint16_t u16(unsigned char*b,size_t n){uint16_t v;memcpy(&v,b+n,2);return v;}
static void thunk(unsigned char*b,size_t at,void*fn){uint32_t code[]={0x58000050,0xd61f0200};memcpy(b+at,code,8);memcpy(b+at+8,&fn,8);}
static void endpoint(unsigned char*b,size_t at,int result){uint32_t code[]={result?0x52800020:0x52800000,0x912503ff,0xa8c17bfc,0xd65f03c0};memcpy(b+at,code,16);}
int main(int argc,char**argv){
 if(argc!=3)return 10;FILE*f=fopen(argv[1],"rb");if(!f)return 11;fseek(f,0,SEEK_END);size_t size=ftell(f);rewind(f);unsigned char*file=malloc(size);if(fread(file,1,size,f)!=size)return 12;fclose(f);
 unsigned char*b=mmap(NULL,0x690000,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANON,-1,0);if(b==MAP_FAILED)return 13;
 size_t pe=u32(file,60),table=pe+24+u16(file,pe+20);for(int i=0;i<u16(file,pe+6);i++){size_t s=table+40*i;memcpy(b+u32(file,s+12),file+u32(file,s+20),u32(file,s+16));}
 for(size_t i=0x131000;i<0x132000;i+=8){uint64_t v;memcpy(&v,b+i,8);if(v>=0x180000000ULL&&v<0x180690000ULL){v=(uint64_t)b+v-0x180000000ULL;memcpy(b+i,&v,8);}}
 thunk(b,0x95740,env_query);thunk(b,0xbfbc8,equal);endpoint(b,0xd21cc,1);endpoint(b,0xd21e8,0);
 if(mprotect(b,0x690000,PROT_READ|PROT_EXEC))return 14;sys_icache_invalidate(b,0x690000);
 const char*names[]={"C:\\Games\\UnrealEditorFortnite.exe","C:\\Games\\SteamSetup.exe","C:\\Steam\\steam.exe","C:/Steam/STEAM.EXE","steam.exe","notsteam.exe"};int fixed=atoi(argv[2]),fails=0;
 for(int i=0;i<6;i++)for(enabled=0;enabled<2;enabled++){
  unsigned char teb[128]={0},peb[64]={0},params[128]={0};uint16_t name[160]={0};size_t len=strlen(names[i]);for(size_t j=0;j<len;j++)name[j]=names[i][j];void*p=peb;memcpy(teb+0x60,&p,8);p=params;memcpy(peb+0x20,&p,8);U image={len*2,len*2,0,name};memcpy(params+0x60,&image,sizeof image);queries=count=0;memset(order,0,sizeof order);
  int got=enter_gate(b+0xd20e0,teb),steam=i>=2&&i<=4,expected=steam&&enabled;int want_queries=fixed&&!steam?0:1;
  int ok=got==expected&&queries==want_queries;printf("%s enabled=%d result=%d queries=%d order=%s %s\n",names[i],enabled,got,queries,order,ok?"PASS":"FAIL");fails+=!ok;
 }
 return fails?1:0;
}
