#!/usr/bin/env python3
"""Build an isolated macOS port of Madeira's ARM64EC VEH context guard.

Uses the existing source-built Wine sync-config inputs; retains native Unix
Wine and every CPU/graphics provider. This ports only the off-stack Rsp guard,
not Madeira's iOS address ranges, pseudo-process changes, or JIT alias mapping.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from scripts.candidates.build_wine_sync_config import DLL, TOOLCHAIN, TOOLS, digest, require
from scripts.runtime.native_uefn import ROOT

UPSTREAM = 'de9cfea05904dbbb54954933cb6cbf6e131d3654'
UPSTREAM_PATCH_SHA = 'c7d9bfb43f8b8ba8a90d68cc079e30836b4e85c01c201cbce6bd604799c55545'
SOURCE_SHA = '03c5943c2966473eef17b64c973ffbd524fb247433b433de63770dfeee13ce81'
INPUT = ROOT / '.runtime/build-inputs/wine-sync-config-repro2'
RUNTIME = ROOT / '.runtime/translation-suite/runtime-cef-paint-v3'

ANCHOR = '''        ret = call_vectored_handler( &except_ptrs, func );'''
DECLARATION = '    VECTORED_HANDLER *handler, *to_free = NULL;\n    PLIST_ENTRY mark, entry;'
GUARD = '''#ifdef __arm64ec__
        /* Madeira Crashpad VEH guard, adapted to macOS: a handler continuing
         * the search must not leave the live AMD64 context with a corrupted
         * stack pointer. Do not assume Madeira's iOS host/JIT address bands.
         * Restore only if the original Rsp was on this thread's stack. */
        if (rec->ExceptionCode == STATUS_ACCESS_VIOLATION) saved_context = *context;
#endif
        ret = call_vectored_handler( &except_ptrs, func );
#ifdef __arm64ec__
        if (rec->ExceptionCode == STATUS_ACCESS_VIOLATION &&
            ret == EXCEPTION_CONTINUE_SEARCH && context->Rsp != saved_context.Rsp)
        {
            TEB *teb = NtCurrentTeb();
            ULONG64 stack_low = (ULONG_PTR)teb->DeallocationStack;
            ULONG64 stack_high = (ULONG_PTR)teb->Tib.StackBase;
            if (saved_context.Rsp >= stack_low && saved_context.Rsp <= stack_high &&
                (context->Rsp < stack_low || context->Rsp > stack_high))
            {
                WARN( "Madeira VEH guard restored off-stack AMD64 context\\n" );
                *context = saved_context;
            }
        }
#endif'''


def patch_source(text):
    require(text.count(ANCHOR) == 1, 'Unexpected vectored-handler call site')
    require(text.count(DECLARATION) == 1, 'Unexpected vectored-handler local declarations')
    require('Madeira VEH guard' not in text, 'Source already contains the candidate guard')
    return text.replace(DECLARATION, DECLARATION + '\n#ifdef __arm64ec__\n    CONTEXT saved_context;\n#endif').replace(ANCHOR, GUARD)


def clone(source, target):
    subprocess.run(['/bin/cp', '-cRp', str(source), str(target)], check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--upstream-patch', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=2)
    args = parser.parse_args(argv)
    output = args.output.expanduser().resolve()
    require(not output.exists(), 'Use a new isolated output directory')
    require(args.jobs > 0, '--jobs must be positive')
    require(digest(args.upstream_patch) == UPSTREAM_PATCH_SHA, 'Unexpected upstream Madeira patch')
    original = INPUT / 'wine-11.12/dlls/ntdll/exception.c'
    require(digest(original) == SOURCE_SHA, 'Unexpected source-built exception.c input')
    old_manifest = json.loads((INPUT / 'manifest.json').read_text())
    require(digest(INPUT / 'build' / DLL) == old_manifest['dll_sha256'], 'Changed source-built base ntdll')
    require(digest((TOOLCHAIN / 'bin/clang').resolve()) == old_manifest['compiler_sha256'], 'Changed compiler')
    for tool in TOOLS:
        require(digest(INPUT / 'build/tools' / tool) == old_manifest['tools'][tool], 'Changed Wine tool: ' + tool)
        subprocess.run(['/usr/bin/lipo', INPUT / 'build/tools' / tool, '-verify_arch', 'arm64'], check=True)
    output.mkdir(parents=True)
    shutil.copy2(args.upstream_patch, output / 'upstream-crashpad.patch')
    source = output / 'wine-11.12'
    clone(INPUT / 'wine-11.12', source)
    modified = source / 'dlls/ntdll/exception.c'
    modified.write_text(patch_source(modified.read_text()))
    build = output / 'build'
    build.mkdir()
    shutil.copytree(INPUT / 'build/include', build / 'include')
    for tool in TOOLS:
        target = build / 'tools' / tool
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(INPUT / 'build/tools' / tool, target)
    config = (INPUT / 'makefile-config').read_text().replace(str(INPUT / 'wine-11.12'), str(source))
    config_path = output / 'makefile-config'
    config_path.write_text(config)
    subprocess.run([str(build / 'tools/makedep'), '-C', '-i' + str(config_path)], cwd=build, check=True)
    env = dict(os.environ, PATH=str(TOOLCHAIN / 'bin') + os.pathsep + os.environ['PATH'])
    command = ['make', '-j' + str(args.jobs)]
    for target in ['tools/' + tool for tool in TOOLS[1:]] + ['Makefile', 'config.status', 'include/config.h']:
        command += ['-o', target]
    with (output / 'build.log').open('w') as log:
        subprocess.run(command + [str(DLL)], cwd=build, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    code = subprocess.check_output([str(TOOLCHAIN / 'bin/llvm-objdump'), '-d', '--no-show-raw-insn', str(build / DLL)], text=True)
    require(not re.search(r'\[x18[,\]]', code), 'Unconverted x18 TEB operand in candidate')
    runtime = output / 'runtime'
    clone(RUNTIME, runtime)
    target = runtime / DLL
    if target.is_symlink():
        target.unlink()
    shutil.copy2(build / DLL, target)
    manifest = {
        **old_manifest, 'candidate': 'madeira-macos-arm64ec-veh-stack-guard',
        'scope': 'Windows ARM64X ntdll only; Unix runtime reused',
        'upstream_commit': UPSTREAM, 'upstream_patch_sha256': UPSTREAM_PATCH_SHA,
        'port_scope': 'ARM64EC AV + CONTINUE_SEARCH + changed off-stack Rsp; no iOS address ranges',
        'source_exception_sha256': SOURCE_SHA, 'patched_exception_sha256': digest(modified),
        'guard_sha256': hashlib.sha256(GUARD.encode()).hexdigest(),
        'source_base_manifest_sha256': digest(INPUT / 'manifest.json'),
        'dll': str(build / DLL), 'dll_sha256': digest(build / DLL),
        'unix_ntdll_sha256': digest(runtime / 'dlls/ntdll/ntdll.so'),
        'baseline_dll_sha256': digest(RUNTIME / DLL), 'runtime': str(runtime),
        'setjmp_commit': '2ef8a117b1ce578823fea257c06e490ca1cd2bfe',
        'setjmp_ported': False,
        'setjmp_reason': 'iOS JIT alias reverse mapping is absent from macOS VKMT',
    }
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
