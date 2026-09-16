#!/usr/bin/env python3
"""Rebuild one pinned native Wine function without replacing its MSYNC runtime.

Requires baseline and patched ARM64 objects compiled from the source pair.
The baseline must reproduce the installed function byte for byte. Only the
known patched body, with the same size/prologue/epilogue, is accepted. This is
a source-derived binary replacement, not a complete native Wine rebuild.
Output must be a new directory; the supplied runtime is never modified.
"""
import argparse
import struct,subprocess,re,hashlib,json
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--native', type=Path, required=True)
parser.add_argument('--baseline-object', type=Path, required=True)
parser.add_argument('--patched-object', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args=parser.parse_args()
ROOT=args.output.expanduser().resolve()
NATIVE=args.native.expanduser().resolve()
if ROOT.exists():
    parser.error('Output already exists; use a new directory')
if hashlib.sha256(NATIVE.read_bytes()).hexdigest() != '3de33d06f06ed6a80e4a497d204f22666e3c2572ca326089fe7ea1d0f9b6791e':
    parser.error('Native library differs from the verified candidate')

def macho(path):
 b=bytearray(path.read_bytes()); assert struct.unpack_from('<I',b)[0]==0xfeedfacf
 sections=[]; at=32; symtab=None
 for _ in range(struct.unpack_from('<I',b,16)[0]):
  cmd,size=struct.unpack_from('<II',b,at)
  if cmd==0x19:
   for i in range(struct.unpack_from('<I',b,at+64)[0]):
    s=at+72+i*80; name=b[s:s+16].split(b'\0')[0].decode(); seg=b[s+16:s+32].split(b'\0')[0].decode()
    addr,sz,offset,align,roff,rnum,flags=struct.unpack_from('<QQIIIII',b,s+32)
    sections.append(dict(name=name,segment=seg,addr=addr,size=sz,offset=offset,reloff=roff,nreloc=rnum,flags=flags))
  if cmd==2: symtab=struct.unpack_from('<IIII',b,at+8)
  at+=size
 so,sn,st,ss=symtab; symbols=[]
 for i in range(sn):
  ni,typ,sect,desc,value=struct.unpack_from('<IBBHQ',b,so+i*16)
  name=b[st+ni:b.index(0,st+ni)].decode(); symbols.append(dict(name=name,value=value,type=typ,section=sect))
 return b,sections,symbols

image,sections,symbols=macho(NATIVE)
addresses={s['name']:s['value'] for s in symbols if s['section']}
# Imported calls resolve to the existing library's authenticated dyld stubs.
dis=subprocess.check_output(['xcrun','llvm-objdump','--macho','--disassemble','--no-show-raw-insn',str(NATIVE)],text=True)
for match in re.finditer(r'bl\s+0x([0-9a-f]+) ; symbol stub for: (\S+)',dis):
 addresses[match[2]]=int(match[1],16)
start=addresses['_signal_set_full_context']; size=addresses['_NtSetContextThread']-start
text=next(s for s in sections if s['name']=='__text'); offset=text['offset']+start-text['addr']
old=bytes(image[offset:offset+size])

def link(path):
 b,sects,syms=macho(path); names={s['name']:s for s in syms}
 begin=names['_signal_set_full_context']['value']; end=names['_NtSetContextThread']['value']; assert end-begin==size
 section=sects[names['_signal_set_full_context']['section']-1]
 off=section['offset']+begin-section['addr']; code=bytearray(b[off:off+size]); relocations=[]
 for i in range(section['nreloc']):
  ra,info=struct.unpack_from('<II',b,section['reloff']+i*8)
  if not begin<=ra<end:continue
  index=info&0xffffff; pcrel=(info>>24)&1; length=(info>>25)&3; external=(info>>27)&1; typ=info>>28
  assert external and length==2
  sym=syms[index]['name'];target=addresses[sym];loc=ra-begin;pc=start+loc;word=struct.unpack_from('<I',code,loc)[0]
  if typ==2: # ARM64_RELOC_BRANCH26
   delta=target-pc;assert delta%4==0 and -(1<<27)<=delta<(1<<27)
   word=(word&0xfc000000)|((delta//4)&0x3ffffff)
  elif typ==5: # ARM64_RELOC_GOT_LOAD_PAGE21, relax to address of symbol
   delta=(target>>12)-(pc>>12);assert -(1<<20)<=delta<(1<<20)
   word=(word&~((3<<29)|(0x7ffff<<5)))|((delta&3)<<29)|(((delta>>2)&0x7ffff)<<5)
  elif typ==6: # GOT LDR -> ADD immediate, matching ld's relaxation
   assert word&0xffc00000==0xf9400000
   word=0x91000000|(word&0x3ff)|((target&0xfff)<<10)
  else:raise ValueError((sym,typ))
  struct.pack_into('<I',code,loc,word);relocations.append(dict(offset=loc,symbol=sym,type=typ,target=target))
 return bytes(code),relocations

base,_=link(args.baseline_object)
if base!=old:
 for i in range(0,size,4):
  if base[i:i+4]!=old[i:i+4]:print(hex(i),base[i:i+4].hex(),old[i:i+4].hex())
 raise SystemExit('Baseline source does not reproduce original function; refuse replacement')
new,relocs=link(args.patched_object)
# Same function extent, prologue and epilogue preserve original unwind metadata.
assert new[:20]==old[:20] and new[-20:]==old[-20:]
if hashlib.sha256(new).hexdigest() != 'e5c1f7f5bc0e7fd9648e450d0037fdf1005ec92f7a8f86a67a405b2d0ef7a1fb':
    parser.error('Patched function differs from the reviewed suspension change')
ROOT.mkdir(parents=True)
image[offset:offset+size]=new
output=ROOT/'ntdll-suspend.so';output.write_bytes(image)
sha=lambda x:hashlib.sha256(x).hexdigest()
receipt=dict(status='SOURCE_FUNCTION_REPLACEMENT',function='_signal_set_full_context',file_offset=offset,size=size,
 baseline_function_reproduced_exactly=True,unwind_prologue_and_epilogue_unchanged=True,
 input_sha256=sha(NATIVE.read_bytes()),unsigned_output_sha256=sha(image),function_before_sha256=sha(old),
 function_after_sha256=sha(new),relocations=relocs)
(ROOT/'native-replacement.json').write_text(json.dumps(receipt,indent=2)+'\n')
print('Original function reproduced byte-for-byte; replaced',size,'bytes at',hex(offset))

subprocess.run(['codesign', '--force', '--sign', '-', str(output)], check=True)
subprocess.run(['codesign', '--verify', '--strict', str(output)], check=True)
receipt['output_sha256']=sha(output.read_bytes())
receipt['baseline_object_sha256']=sha(args.baseline_object.read_bytes())
receipt['patched_object_sha256']=sha(args.patched_object.read_bytes())
(ROOT/'native-replacement.json').write_text(json.dumps(receipt,indent=2)+'\n')

