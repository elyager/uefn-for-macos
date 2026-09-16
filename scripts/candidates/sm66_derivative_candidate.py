#!/usr/bin/env python3
"""Build and run the isolated linear compute-derivative lowering candidate."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
CANDIDATE = ROOT / ".runtime/build-inputs/sm66-derivative-candidate"
SPIRV_CROSS = CANDIDATE / "spirv-cross"
SPIRV_CROSS_REVISION = "6c09849fe88c48eaed08413aa022aaa136a3a057"
SPIRV_PATCH = ROOT / "native/macos26/patches/spirv-cross-compute-derivative.patch"
METAL_RUNNER = ROOT / "native/macos26/probes/metal_spirv_derivative_probe.m"
MOLTENVK = CANDIDATE / "moltenvk"
MOLTENVK_REVISION = "db66022459ffb663aa2b50f6b018bc2e124f5edf"
MOLTENVK_PATCH = ROOT / "native/macos26/patches/moltenvk-compute-derivative.patch"
PRESERVED_OVERLAY = (ROOT / ".runtime/vkmt-macos-26/source/nested-source/"
                     "MoltenVK-1be06988")
PRESERVED_SAFETY_PATCH = (ROOT / ".runtime/vkmt-macos-26/source/VKMT/patches/"
                          "moltenvk-665b11e7.patch")
MOLTENVK_LIBRARY = (MOLTENVK /
    "Package/Release/MoltenVK/dynamic/dylib/macOS/libMoltenVK.dylib")
VULKAN_HEADERS = MOLTENVK / "External/Vulkan-Headers/include"
VULKAN_RUNNER = ROOT / "native/macos26/probes/moltenvk_compute_derivative_probe.c"
CAPABILITY_PROBE = ROOT / "native/macos26/probes/sm66_capability_probe.c"
ACTIVE_MOLTENVK = (ROOT / ".runtime/vkmt-macos-26/graphics/"
                   "vkd3d-proton-macos-v1.0/libMoltenVK.dylib")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(args, **kwargs):
    print("+ " + " ".join(str(value) for value in args), flush=True)
    return subprocess.run([str(value) for value in args], check=True, **kwargs)


def git_output(*args):
    return subprocess.run(
        ["git", "-C", str(SPIRV_CROSS), *args], check=True,
        capture_output=True, text=True).stdout


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_host():
    require(platform.system() == "Darwin" and platform.machine() == "arm64",
            "Native Apple Silicon macOS required; Rosetta is prohibited")
    for tool in ("cmake", "clang", "git"):
        require(shutil.which(tool), "Missing build tool: " + tool)


def validate_source():
    require((SPIRV_CROSS / ".git").is_dir(),
            "Isolated SPIRV-Cross source missing: " + str(SPIRV_CROSS))
    require(git_output("rev-parse", "HEAD").strip() == SPIRV_CROSS_REVISION,
            "Isolated SPIRV-Cross source is not at the pinned revision")
    require(SPIRV_PATCH.is_file(), "SPIRV-Cross candidate patch missing")
    expected = SPIRV_PATCH.read_text()
    actual = git_output("diff", "--", "spirv_msl.cpp", "spirv_msl.hpp")
    require(actual == expected,
            "Isolated SPIRV-Cross source does not exactly match the candidate patch")


def validate_moltenvk_source():
    require((MOLTENVK / ".git").is_dir(),
            "Isolated MoltenVK source missing: " + str(MOLTENVK))
    revision = subprocess.run(
        ["git", "-C", str(MOLTENVK), "rev-parse", "HEAD"], check=True,
        capture_output=True, text=True).stdout.strip()
    require(revision == MOLTENVK_REVISION,
            "Isolated MoltenVK source is not at the pinned v1.4.2 revision")
    require(MOLTENVK_PATCH.is_file(), "MoltenVK candidate patch missing")
    reverse_check = subprocess.run(
        ["git", "-C", str(MOLTENVK), "apply", "--check", "-R", MOLTENVK_PATCH],
        capture_output=True, text=True)
    require(reverse_check.returncode == 0,
            "Isolated MoltenVK source does not contain the candidate feature patch")
    dependency = MOLTENVK / "External/SPIRV-Cross"
    require(dependency.resolve() == SPIRV_CROSS.resolve(),
            "MoltenVK is not wired to the isolated patched SPIRV-Cross tree")
    require((VULKAN_HEADERS / "vulkan/vulkan.h").is_file(),
            "MoltenVK pinned dependencies are missing; run fetchDependencies first")


def prepare_source():
    CANDIDATE.mkdir(parents=True, exist_ok=True)
    if not SPIRV_CROSS.exists():
        command(["git", "clone", "https://github.com/KhronosGroup/SPIRV-Cross.git",
                 SPIRV_CROSS])
        command(["git", "checkout", "--detach", SPIRV_CROSS_REVISION],
                cwd=SPIRV_CROSS)
        command(["git", "apply", SPIRV_PATCH], cwd=SPIRV_CROSS)
    validate_source()

    if not MOLTENVK.exists():
        require(PRESERVED_OVERLAY.is_dir(), "Preserved MoltenVK source overlay missing")
        require(PRESERVED_SAFETY_PATCH.is_file(), "Preserved MoltenVK safety patch missing")
        command(["git", "clone", "https://github.com/KhronosGroup/MoltenVK.git",
                 MOLTENVK])
        command(["git", "checkout", "--detach", MOLTENVK_REVISION], cwd=MOLTENVK)
        for source in PRESERVED_OVERLAY.rglob("*"):
            if not source.is_file() or source.name.startswith("._") or \
                    source.name == "NOTICE-METALSHARP.md":
                continue
            target = MOLTENVK / source.relative_to(PRESERVED_OVERLAY)
            require(target.parent.is_dir(), "Unexpected preserved overlay path: " + str(source))
            shutil.copy2(source, target)
        command(["git", "apply", PRESERVED_SAFETY_PATCH], cwd=MOLTENVK)
        command(["git", "apply", MOLTENVK_PATCH], cwd=MOLTENVK)

    dependency = MOLTENVK / "External/SPIRV-Cross"
    if not (VULKAN_HEADERS / "vulkan/vulkan.h").is_file() or \
            dependency.resolve() != SPIRV_CROSS.resolve():
        command([MOLTENVK / "fetchDependencies", "--macos",
                 "--spirv-cross-root", SPIRV_CROSS], cwd=MOLTENVK)
    validate_moltenvk_source()
    if not MOLTENVK_LIBRARY.is_file():
        command(["make", "macos"], cwd=MOLTENVK)


def instruction(opcode, *operands):
    return [((len(operands) + 1) << 16) | opcode, *operands]


def string_words(value):
    encoded = value.encode("utf-8") + b"\0"
    encoded += b"\0" * ((4 - len(encoded) % 4) % 4)
    return list(struct.unpack("<" + "I" * (len(encoded) // 4), encoded))


def linear_derivative_spirv():
    # Four linear invocations write float3(dFdx(index), dFdy(index), fwidth(index)).
    words = [0x07230203, 0x00010600, 0, 23, 0]
    words += instruction(17, 1)  # OpCapability Shader
    words += instruction(17, 5350)  # ComputeDerivativeGroupLinearKHR
    words += instruction(10, *string_words("SPV_KHR_compute_shader_derivatives"))
    words += instruction(14, 0, 1)  # Logical, GLSL450
    words += instruction(15, 5, 14, *string_words("main"), 11, 12)
    words += instruction(16, 14, 17, 4, 1, 1)  # LocalSize
    words += instruction(16, 14, 5290)  # DerivativeGroupLinearKHR
    words += instruction(71, 6, 6, 16)  # ArrayStride 16
    words += instruction(71, 7, 2)  # Block
    words += instruction(72, 7, 0, 35, 0)  # member Offset 0
    words += instruction(71, 11, 34, 0)  # DescriptorSet 0
    words += instruction(71, 11, 33, 0)  # Binding 0
    words += instruction(71, 12, 11, 29)  # LocalInvocationIndex
    words += instruction(19, 1)  # void
    words += instruction(33, 2, 1)  # void function
    words += instruction(21, 3, 32, 0)  # uint
    words += instruction(22, 4, 32)  # float
    words += instruction(23, 5, 4, 3)  # float3
    words += instruction(29, 6, 5)  # runtime array float3
    words += instruction(30, 7, 6)  # output block
    words += instruction(32, 8, 12, 7)  # StorageBuffer pointer to block
    words += instruction(32, 9, 12, 5)  # StorageBuffer pointer to float3
    words += instruction(32, 10, 1, 3)  # Input pointer to uint
    words += instruction(43, 3, 13, 0)  # uint zero
    words += instruction(59, 8, 11, 12)  # output variable
    words += instruction(59, 10, 12, 1)  # local invocation index
    words += instruction(54, 1, 14, 0, 2)
    words += instruction(248, 15)
    words += instruction(61, 3, 16, 12)
    words += instruction(112, 4, 17, 16)
    words += instruction(207, 4, 18, 17)
    words += instruction(208, 4, 19, 17)
    words += instruction(209, 4, 20, 17)
    words += instruction(80, 5, 21, 18, 19, 20)
    words += instruction(65, 9, 22, 11, 13, 16)
    words += instruction(62, 22, 21)
    words += instruction(253)
    words += instruction(56)
    return struct.pack("<" + "I" * len(words), *words)


def configure_and_build(build_dir):
    command([
        "cmake", "-S", SPIRV_CROSS, "-B", build_dir,
        "-DSPIRV_CROSS_ENABLE_TESTS=OFF",
        "-DSPIRV_CROSS_ENABLE_GLSL=ON",
        "-DSPIRV_CROSS_ENABLE_HLSL=ON",
        "-DSPIRV_CROSS_ENABLE_MSL=ON",
        "-DSPIRV_CROSS_ENABLE_CPP=ON",
        "-DSPIRV_CROSS_ENABLE_REFLECT=ON",
        "-DSPIRV_CROSS_ENABLE_C_API=ON",
        "-DSPIRV_CROSS_ENABLE_UTIL=ON",
        "-DCMAKE_BUILD_TYPE=Release",
    ])
    command(["cmake", "--build", build_dir, "--parallel", "4"])
    compiler = build_dir / "spirv-cross"
    require(compiler.is_file(), "SPIRV-Cross candidate binary missing after build")
    return compiler


def build_runner(output):
    require(METAL_RUNNER.is_file(), "Metal derivative runner source missing")
    command([
        "clang", "-arch", "arm64", "-fobjc-arc", METAL_RUNNER,
        "-framework", "Foundation", "-framework", "Metal", "-o", output,
    ])


def build_vulkan_runner(source, output):
    require(source.is_file(), "Vulkan probe source missing: " + str(source))
    command([
        "clang", "-arch", "arm64", "-O2", "-I", VULKAN_HEADERS, source,
        "-L", MOLTENVK_LIBRARY.parent, "-lMoltenVK",
        "-Wl,-rpath," + str(MOLTENVK_LIBRARY.parent),
        "-framework", "Metal", "-framework", "Foundation",
        "-framework", "QuartzCore", "-framework", "IOSurface", "-o", output,
    ])


def run_full_moltenvk_candidate(directory, spirv, rebuild):
    if rebuild:
        command(["make", "macos"], cwd=MOLTENVK)
    require(MOLTENVK_LIBRARY.is_file(),
            "Isolated MoltenVK library missing; build the candidate first")
    environment = os.environ.copy()
    environment["MVK_CONFIG_LOG_LEVEL"] = "1"

    vulkan_runner = directory / "moltenvk-compute-derivative-probe"
    build_vulkan_runner(VULKAN_RUNNER, vulkan_runner)
    command(["/usr/bin/arch", "-arm64", vulkan_runner, spirv], env=environment)

    capability_runner = directory / "sm66-candidate-capability-probe"
    build_vulkan_runner(CAPABILITY_PROBE, capability_runner)
    capability = subprocess.run(
        ["/usr/bin/arch", "-arm64", str(capability_runner)], env=environment,
        capture_output=True, text=True)
    print(capability.stdout, end="")
    if capability.stderr:
        print(capability.stderr, end="", file=sys.stderr)
    require(capability.returncode == 2,
            "Expected the isolated SM6.6 gate to remain red with exit 2")
    require("compute_derivative_group_linear: pass" in capability.stdout,
            "MoltenVK candidate did not advertise linear compute derivatives")
    require("shader_buffer_int64_atomics: fail" in capability.stdout,
            "The candidate unexpectedly changed the separate int64 atomic blocker")
    return {
        "moltenvk_sha256": sha256(MOLTENVK_LIBRARY),
        "compute_derivative_group_linear": True,
        "shader_buffer_int64_atomics": False,
        "vkd3d_sm66_predicate": False,
        "vkd3d_sm66_exit_code": capability.returncode,
    }


def run_candidate(keep_artifacts=None, rebuild_moltenvk=True):
    context = (tempfile.TemporaryDirectory(prefix="uefn-sm66-derivative-")
               if keep_artifacts is None else None)
    directory = Path(context.name) if context else keep_artifacts.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    active_hash = sha256(ACTIVE_MOLTENVK)
    try:
        build_dir = directory / "spirv-cross-build"
        compiler = configure_and_build(build_dir)
        spirv = directory / "linear-derivative.spv"
        msl = directory / "linear-derivative.metal"
        runner = directory / "metal-spirv-derivative-probe"
        spirv.write_bytes(linear_derivative_spirv())
        with msl.open("w") as output:
            command([compiler, spirv, "--msl", "--msl-version", "30200"], stdout=output)
        generated = msl.read_text()
        for expected in ("spvComputeDerivativeX", "spvComputeDerivativeY",
                         "spvComputeFwidth", "simd_shuffle_xor",
                         "thread_index_in_simdgroup"):
            require(expected in generated, "Generated MSL missing: " + expected)
        require("dfdx(" not in generated and "dfdy(" not in generated,
                "Compute derivative was not lowered away from fragment-only builtins")
        build_runner(runner)
        command(["/usr/bin/arch", "-arm64", runner, msl])
        result = run_full_moltenvk_candidate(directory, spirv, rebuild_moltenvk)
        require(sha256(ACTIVE_MOLTENVK) == active_hash,
                "Active MoltenVK provider changed during isolated candidate run")
        result.update({
            "spirv_cross_revision": SPIRV_CROSS_REVISION,
            "moltenvk_revision": MOLTENVK_REVISION,
            "active_moltenvk_sha256": active_hash,
            "metal_linear_dfdx": True,
            "metal_linear_dfdy": True,
            "metal_linear_fwidth": True,
            "active_runtime_modified": False,
        })
        if keep_artifacts is not None:
            (directory / "candidate-result.json").write_text(
                json.dumps(result, indent=2) + "\n")
        print("candidate_result: pass")
        print("active_runtime_modified: no")
    finally:
        if context:
            context.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-artifacts", type=Path,
                        help="preserve generated SPIR-V, MSL, and build output here")
    parser.add_argument("--skip-moltenvk-build", action="store_true",
                        help="reuse the existing isolated MoltenVK candidate build")
    parser.add_argument("--prepare", action="store_true",
                        help="fetch and reconstruct missing isolated public source inputs")
    args = parser.parse_args()
    try:
        validate_host()
        if args.prepare:
            prepare_source()
        validate_source()
        validate_moltenvk_source()
        require(ACTIVE_MOLTENVK.is_file(), "Active MoltenVK provider missing")
        run_candidate(args.keep_artifacts, not args.skip_moltenvk_build)
        return 0
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print("Blocked: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
