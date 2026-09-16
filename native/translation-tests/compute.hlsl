// The DXBC fallback compiles as cs_5_0. To exercise DXIL, compile this same
// source with an independently obtained DXC using -T cs_6_0 -E main.
RWByteAddressBuffer output : register(u0);
[numthreads(64, 1, 1)]
void main(uint3 id : SV_DispatchThreadID)
{
    output.Store(id.x * 4, (id.x * 17u) ^ 0x5a5a1234u);
}
