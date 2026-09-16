#!/usr/bin/env python3
"""Reorder the pinned ARM64 Wine wait gate.

After installation, rerun with --source pointing to the original DLL backup.
"""
from pathlib import Path
import struct,hashlib,json
import argparse

if not __debug__:
    raise SystemExit("Run without -O: this builder requires its integrity assertions")
root=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser(description='Build a layout-preserving candidate for the pinned Wine ARM64 wait gate.')
parser.add_argument('--source',type=Path,default=root/'.runtime/vkmt-macos-26/wine/build-ec/dlls/ntdll/aarch64-windows/ntdll.dll')
parser.add_argument('--output',type=Path,default=root/'.runtime/build-inputs/wine-wait-scope')
options=parser.parse_args()
src=options.source
b=bytearray(src.read_bytes());expected='60e50074e6ff32694581aea2c54667c39c92b9aee65ec75daf4c69f86a5c88c7'
assert hashlib.sha256(b).hexdigest()==expected,'Unexpected ntdll'
pe=struct.unpack_from('<I',b,60)[0];sz=struct.unpack_from('<H',b,pe+20)[0];n=struct.unpack_from('<H',b,pe+6)[0];sections=[struct.unpack_from('<IIII',b,pe+24+sz+i*40+8) for i in range(n)]
def off(r):return next(raw+r-va for vs,va,rs,raw in sections if va<=r<va+rs)
start,end=0xd20e0,0xd21cc
# Keep descriptor setup first, then process-name gate, then environment gate.
# Move the three environment-call argument assignments along with that call;
# RtlEqualUnicodeString uses the same volatile argument registers.
args=[0xd20e8,0xd210c,0xd2118]
order=[a for a in range(start,0xd212c,4) if a not in args]+list(range(0xd2150,end,4))+args+list(range(0xd212c,0xd2150,4))
assert len(order)*4==end-start
mapping={old:start+4*i for i,old in enumerate(order)}
def signed(v,bits):return v-(1<<bits) if v&(1<<(bits-1)) else v
branches=[]
for old,new in mapping.items():
 w=struct.unpack_from('<I',b,off(old))[0]
 if w&0x7c000000==0x14000000:bits,shift,mask=26,0,0x03ffffff
 elif w&0xff000010==0x54000000 or w&0x7e000000==0x34000000:bits,shift,mask=19,5,0x00ffffe0
 elif w&0x7e000000==0x36000000:bits,shift,mask=14,5,0x0007ffe0
 else:
  # ADRP must stay on its existing page. No other PC-relative instructions occur here.
  if w&0x9f000000==0x90000000:assert old//4096==new//4096
  assert w&0x9f000000!=0x10000000,'Unexpected ADR'
  continue
 target=old+4*signed((w&mask)>>shift,bits);dest=mapping.get(target,target);delta=(dest-new)//4
 assert (dest-new)%4==0 and -(1<<(bits-1))<=delta<(1<<(bits-1))
 branches.append((old,new,(w&~mask)|((delta&((1<<bits)-1))<<shift)))
original=bytes(b);out=bytearray(b)
for old,new in mapping.items():out[off(new):off(new)+4]=original[off(old):off(old)+4]
for old,new,w in branches:struct.pack_into('<I',out,off(new),w)
# Original environment-success fallthrough now exits the reordered region to thread-name validation.
assert len(out)==len(original)
assert out[:off(start)]==original[:off(start)] and out[off(end):]==original[off(end):]
assert hashlib.sha256(out).hexdigest()=='e860aea37efa13373563c632f483a196f43901b58a5629fdc304f2f85b72b992','Unexpected candidate hash'
p=options.output;p.mkdir(parents=True,exist_ok=True);(p/'ntdll.dll').write_bytes(out)
(p/'manifest.json').write_text(json.dumps({'original_sha256':expected,'candidate_sha256':hashlib.sha256(out).hexdigest(),'changed_rva':[hex(start),hex(end)],'mapping':{hex(k):hex(v) for k,v in mapping.items()}},indent=2))
print('candidate',p/'ntdll.dll',hashlib.sha256(out).hexdigest())
