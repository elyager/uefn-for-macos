#!/usr/bin/env python3
"""Compare Madeira's isolated VEH guard with the preserved CEF Wine baseline.

Clones a prepared synthetic translation prefix. Does not create or launch an
editor prefix. A deliberately corrupting x64 VEH is followed by a handler that
observes and repairs its context, so the unguarded baseline can exit safely.
"""
import argparse
import contextlib
import json
from pathlib import Path
import shutil
import subprocess

from scripts.candidates.madeira_wine import DLL, ROOT, RUNTIME, TOOLCHAIN, clone, digest, require
from scripts.translation import translation_suite as suite

SOURCE = r'''#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static CONTEXT saved;
static volatile LONG mode, restored, preserved, observed;
static LONG CALLBACK mutator(EXCEPTION_POINTERS *ptr)
{
    if (ptr->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION)
        return EXCEPTION_CONTINUE_SEARCH;
    saved = *ptr->ContextRecord;
    if (!mode) ptr->ContextRecord->Rsp = 1;
    else ptr->ContextRecord->Rax ^= UINT64_C(0x1234);
    return EXCEPTION_CONTINUE_SEARCH;
}
static LONG CALLBACK observer(EXCEPTION_POINTERS *ptr)
{
    if (ptr->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION)
        return EXCEPTION_CONTINUE_SEARCH;
    if (!mode) restored = ptr->ContextRecord->Rsp == saved.Rsp;
    else preserved = ptr->ContextRecord->Rax == (saved.Rax ^ UINT64_C(0x1234));
    observed++;
    *ptr->ContextRecord = saved; /* permit a safe baseline SEH walk */
    return EXCEPTION_CONTINUE_SEARCH;
}
int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    if (argc != 2) return 2;
    int expect_guard = atoi(argv[1]);
    void *first = AddVectoredExceptionHandler(0, mutator);
    void *second = AddVectoredExceptionHandler(0, observer);
    if (!first || !second) return 3;
    volatile int caught = 0;
    for (mode = 0; mode < 2; mode++) {
        __try { RaiseException(EXCEPTION_ACCESS_VIOLATION, 0, 0, NULL); }
        __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION
                  ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) { caught++; }
    }
    RemoveVectoredExceptionHandler(first);
    RemoveVectoredExceptionHandler(second);
    printf("VEH guard restored=%ld expected=%d valid_change_preserved=%ld observed=%ld caught=%d\n",
           restored, expect_guard, preserved, observed, caught);
    if (restored != expect_guard || !preserved || observed != 2 || caught != 2) return 1;
    puts("PASS madeira-veh-guard");
    return 0;
}
'''


@contextlib.contextmanager
def cleanup_prefix(config, env, logdir):
    try:
        yield
    finally:
        records = suite.cleanup(config, env, logdir)
        require(suite.cleanup_succeeded(records), 'Private-prefix wineserver cleanup failed')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True, help='Madeira build output')
    parser.add_argument('--prepared-workspace', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=35)
    args = parser.parse_args(argv)
    candidate = args.candidate.expanduser().resolve()
    prepared = args.prepared_workspace.expanduser().resolve()
    require(args.timeout > 0, 'Timeout must be positive')
    require((prepared / 'prepared.json').is_file(), 'Prepared synthetic workspace missing')
    manifest = json.loads((candidate / 'manifest.json').read_text())
    runtime = Path(manifest['runtime'])
    require(digest(runtime / DLL) == manifest['dll_sha256'], 'Changed candidate ntdll')
    config = suite.load_config(ROOT / 'config/translation-suite.json')
    records = []
    for name, provider, expected in (('baseline', RUNTIME, 0), ('candidate', runtime, 1)):
        work = candidate / ('cpu-' + name)
        require(not work.exists(), 'Use a candidate without previous CPU probe workspaces')
        work.mkdir()
        logdir = work / 'logs'
        logdir.mkdir()
        local_config = dict(config, runtime=str(provider))
        env = suite.environment(local_config, work)
        with suite.locked(work), cleanup_prefix(local_config, env, logdir):
            clone(prepared / 'prefix', work / 'prefix')
            clone(prepared / 'graphics', work / 'graphics')
            for relative in ('home', 'cache', 'isolated-executables'):
                (work / relative).mkdir()
            target = work / 'prefix/drive_c/windows/system32/ntdll.dll'
            if target.is_symlink():
                target.unlink()
            shutil.copy2(provider / DLL, target)
            # Module tracing proves which ntdll and CPU provider actually load.
            env['WINEDEBUG'] = '+loaddll,+seh'
            source = work / 'isolated-executables/madeira-veh-guard.c'
            executable = source.with_suffix('.exe')
            source.write_text(SOURCE)
            compiler = TOOLCHAIN / 'bin/x86_64-w64-mingw32-clang'
            subprocess.run([str(compiler), '-O2', '-Wall', '-Wextra', '-Werror', '-fms-extensions',
                            '-static', str(source), '-o', str(executable)], check=True)
            result = suite.run_command(['/usr/bin/arch', '-arm64', provider / 'wine', executable, str(expected)],
                                       env, executable.parent, logdir / 'veh-guard.log', args.timeout)
            result.update(variant=name, test='madeira-veh-guard', ntdll_sha256=digest(provider / DLL),
                          expected_guard=bool(expected))
            output = Path(result['log']).read_text(errors='replace')
            result['passed'] = result['exit_code'] == 0 and 'PASS madeira-veh-guard' in output.splitlines()
            records.append(result)
            print(json.dumps(result), flush=True)
            env['WINEDEBUG'] = '-all'
            builds, probes = suite.build_probes(local_config, ['cpu-instructions', 'cpu-exceptions', 'cpu-suspend'],
                                                work, logdir, args.timeout)
            for test in ('cpu-instructions', 'cpu-exceptions', 'cpu-suspend'):
                command = ['/usr/bin/arch', '-arm64', provider / 'wine', probes['suspend' if test == 'cpu-suspend' else 'cpu']]
                if test != 'cpu-suspend':
                    command.append(test)
                result = suite.run_command(command, env, executable.parent, logdir / (test + '.log'), args.timeout)
                result.update(variant=name, test=test)
                result['status'] = suite.classify(test, result, Path(result['log']).read_text(errors='replace'))
                records.append(result)
                print(json.dumps(result), flush=True)
                if result['timed_out']:
                    suite.cleanup(local_config, env, logdir, '-' + test)
    report = dict(schema_version=1, tests=records, source_sha256=digest(source),
                  candidate_ntdll_sha256=manifest['dll_sha256'],
                  cloned_prepared_prefix=str(prepared),
                  limits=['Synthetic VEH and CPU regressions, not CEF or usable UEFN.',
                          'Prepared-prefix clone; fresh prefix initialization is not tested.'])
    (candidate / 'cpu-comparison.json').write_text(json.dumps(report, indent=2) + '\n')
    return 0 if all(x.get('passed', x.get('status') == 'PASS') for x in records) else 1


if __name__ == '__main__':
    raise SystemExit(main())
