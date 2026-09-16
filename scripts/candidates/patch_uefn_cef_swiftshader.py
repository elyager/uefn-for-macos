#!/usr/bin/env python3
"""Route only CEF's internal compositor through bundled SwiftShader.

The software-paint candidate already disables accelerated shared-texture paint
for Unreal's browser windows.  Chromium still starts a GPU helper, attempts
ANGLE D3D11/WARP, and exits when EGL initialization fails.  This candidate
removes CEF's ``disable-gpu`` append call and replaces the adjacent
``disable-gpu-compositing`` switch with ``use-angle=swiftshader``.  The editor
RHI remains D3D12/VKD3D.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from scripts.runtime import native_uefn as native
from scripts.candidates import patch_uefn_cef_software_paint as pe


EXPECTED_ENGINE_SHA256 = (
    "7fe78034fdf8e690bb621b05c54671e3f7e90df6a7a59ba2d239dc5e96fc3d8a")
DISABLE_GPU_APPEND_RVA = 0x6C13DC4
DISABLE_GPU_APPEND = bytes.fromhex("ff d3")
NOP_APPEND = bytes.fromhex("90 90")
OLD_SWITCH = b"disable-gpu-compositing"
NEW_SWITCH = b"use-angle=swiftshader"
SWITCH_LENGTH_RVA = 0x6C13E25
OLD_LENGTH = bytes.fromhex("ba 17 00 00 00")
NEW_LENGTH = bytes.fromhex("ba 15 00 00 00")


def digest(path):
    return hashlib.file_digest(path.open("rb"), "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def patch_engine(engine, output):
    original_sha256 = digest(engine)
    require(original_sha256 == EXPECTED_ENGINE_SHA256,
            "unexpected CEF software-paint engine hash: " + original_sha256)
    data = bytearray(engine.read_bytes())
    table = pe.sections(data)

    append_raw = pe.rva_to_raw(DISABLE_GPU_APPEND_RVA, table)
    length_raw = pe.rva_to_raw(SWITCH_LENGTH_RVA, table)
    switch_raw = data.find(OLD_SWITCH)
    require(append_raw is not None and length_raw is not None,
            "CEF switch code is outside mapped PE sections")
    require(bytes(data[append_raw:append_raw + 2]) == DISABLE_GPU_APPEND,
            "disable-gpu append call changed")
    require(bytes(data[length_raw:length_raw + 5]) == OLD_LENGTH,
            "disable-gpu-compositing length instruction changed")
    require(switch_raw >= 0 and data.find(OLD_SWITCH, switch_raw + 1) < 0,
            "expected exactly one disable-gpu-compositing string")

    data[append_raw:append_raw + 2] = NOP_APPEND
    data[length_raw:length_raw + 5] = NEW_LENGTH
    data[switch_raw:switch_raw + len(OLD_SWITCH)] = (
        NEW_SWITCH + b"\0" * (len(OLD_SWITCH) - len(NEW_SWITCH)))
    engine.write_bytes(data)

    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    receipt = {
        "schema_version": 1,
        "engine": str(engine),
        "original_sha256": original_sha256,
        "patched_sha256": digest(engine),
        "disable_gpu_append_rva": hex(DISABLE_GPU_APPEND_RVA),
        "switch_length_rva": hex(SWITCH_LENGTH_RVA),
        "original_switch": OLD_SWITCH.decode(),
        "replacement_switch": NEW_SWITCH.decode(),
        "behavior": "CEF internal ANGLE uses bundled SwiftShader; editor RHI unchanged",
    }
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prefix = args.prefix.expanduser().resolve()
    require(prefix != native.PREFIX.resolve(), "refusing to patch installed prefix")
    engine = (prefix / "drive_c/Program Files/Epic Games/Fortnite" /
              native.ENGINE_RELATIVE)
    require(engine.is_file(), "candidate engine missing: " + str(engine))
    print(json.dumps(patch_engine(engine, args.output.expanduser().resolve()),
                     indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        print("Blocked: " + str(error), file=sys.stderr)
        raise SystemExit(1)
