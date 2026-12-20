"""Centralized performance, quality, and battery presets for UEFN on Apple Silicon."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import sys
from typing import Callable

DEFAULT_PERF_PROFILE = 'fast'
PERF_PROFILES = ('legacy', 'fast', 'aggressive')
DEFAULT_POWER_MODE = 'auto'
POWER_MODES = ('auto', 'performance', 'balanced', 'battery', 'lite')
DEFAULT_DIRECTORY_POLL_MS = 500
METAL_4_MACOS = 27

SCALABILITY_GROUPS = (
    'sg.ViewDistanceQuality',
    'sg.ShadowQuality',
    'sg.GlobalIlluminationQuality',
    'sg.ReflectionQuality',
    'sg.AntiAliasingQuality',
    'sg.TextureQuality',
    'sg.EffectsQuality',
    'sg.PostProcessQuality',
    'sg.ShadingQuality',
    'sg.LandscapeQuality',
)


@dataclass(frozen=True)
class PowerModeSpec:
    name: str
    label: str
    max_fps: int | None
    screen_percentage: int | None
    scalability_level: int | None
    shadow_quality: int | None
    idle_when_not_foreground: bool
    cef_gpu_acceleration: bool
    virtual_shadow_maps: bool
    lumen_diffuse_indirect: bool
    wine_thread_qos: str | None
    relax_qos_on_battery: bool
    summary: str
    tradeoff: str


@dataclass(frozen=True)
class LaunchPreset:
    name: str
    label: str
    power_mode: str
    perf_profile: str
    directory_poll_ms: int
    summary: str
    tradeoff: str


POWER_MODE_SPECS: dict[str, PowerModeSpec] = {
    'battery': PowerModeSpec(
        name='battery',
        label='Battery Saver',
        max_fps=30,
        screen_percentage=40,
        scalability_level=0,
        shadow_quality=0,
        idle_when_not_foreground=True,
        cef_gpu_acceleration=False,
        virtual_shadow_maps=False,
        lumen_diffuse_indirect=False,
        wine_thread_qos=None,
        relax_qos_on_battery=True,
        summary='30 FPS cap, Low GPU (40% scale, sg.*=0, Lumen/VSM off), background throttle on, relaxed CPU QoS.',
        tradeoff='Minimizes GPU/display power and background CPU draw on battery; lowers viewport fidelity and caps frame rate at 30 FPS.',
    ),
    'lite': PowerModeSpec(
        name='lite',
        label='Lite',
        max_fps=30,
        screen_percentage=40,
        scalability_level=0,
        shadow_quality=0,
        idle_when_not_foreground=False,
        cef_gpu_acceleration=False,
        virtual_shadow_maps=False,
        lumen_diffuse_indirect=False,
        wine_thread_qos=None,
        relax_qos_on_battery=True,
        summary='30 FPS cap, Low GPU (40% scale, sg.*=0, Lumen/VSM off), active background (no idle throttle), relaxed CPU QoS.',
        tradeoff='Keeps GPU load minimal while preventing idle throttling during MCP automation or multi-window editing; uses more battery when unfocused than Battery Saver.',
    ),
    'balanced': PowerModeSpec(
        name='balanced',
        label='Balanced',
        max_fps=45,
        screen_percentage=60,
        scalability_level=1,
        shadow_quality=0,
        idle_when_not_foreground=True,
        cef_gpu_acceleration=False,
        virtual_shadow_maps=False,
        lumen_diffuse_indirect=False,
        wine_thread_qos='2',
        relax_qos_on_battery=True,
        summary='45 FPS cap, Medium scene / Low shadows (60% scale, Lumen/VSM off), background throttle on, AC P-core QoS.',
        tradeoff='Sharper viewport than Battery/Lite while avoiding heavy shadow/Lumen passes; relaxes P-core QoS automatically on battery.',
    ),
    'performance': PowerModeSpec(
        name='performance',
        label='Performance',
        max_fps=60,
        screen_percentage=None,
        scalability_level=None,
        shadow_quality=None,
        idle_when_not_foreground=True,
        cef_gpu_acceleration=False,
        virtual_shadow_maps=False,
        lumen_diffuse_indirect=False,
        wine_thread_qos='2',
        relax_qos_on_battery=False,
        summary='60 FPS editor defaults, background throttle on, P-core CPU QoS (WINE_THREAD_QOS=2).',
        tradeoff='Maximizes UI/editor responsiveness using saved INI viewport settings; draws more power and runs hotter on battery.',
    ),
}


LAUNCH_PRESETS: dict[str, LaunchPreset] = {
    'battery-saver': LaunchPreset(
        name='battery-saver',
        label='Battery Saver',
        power_mode='battery',
        perf_profile='fast',
        directory_poll_ms=500,
        summary='30 FPS, 40% Low GPU, background throttle, fast FEX profile.',
        tradeoff='Lowest battery drain and heat for unplugged editing; 30 FPS cap and 40% render scale.',
    ),
    'lite': LaunchPreset(
        name='lite',
        label='Lite (Low GPU, Active BG)',
        power_mode='lite',
        perf_profile='fast',
        directory_poll_ms=500,
        summary='30 FPS, 40% Low GPU, active background, fast FEX profile.',
        tradeoff='Low GPU draw while staying responsive in background for MCP tools and quick window switching.',
    ),
    'balanced': LaunchPreset(
        name='balanced',
        label='Balanced',
        power_mode='balanced',
        perf_profile='fast',
        directory_poll_ms=500,
        summary='45 FPS, 60% Medium scene / Low shadows, fast FEX profile.',
        tradeoff='Improved viewport readability with moderate GPU load; drops P-core QoS when unplugged.',
    ),
    'performance': LaunchPreset(
        name='performance',
        label='Performance',
        power_mode='performance',
        perf_profile='fast',
        directory_poll_ms=500,
        summary='60 FPS editor defaults, P-core CPU QoS, fast FEX profile.',
        tradeoff='Best baseline AC editing responsiveness without experimental aggressive FEX/D3D12 flags.',
    ),
    'max-performance': LaunchPreset(
        name='max-performance',
        label='Max Performance (Experimental)',
        power_mode='performance',
        perf_profile='aggressive',
        directory_poll_ms=500,
        summary='60 FPS, P-core QoS, aggressive FEX (TSO off) + Mullion D3D12 parallel commands (macOS 27+).',
        tradeoff='Highest peak throughput in supported workloads; TSO-off and parallel D3D12 flags may reduce stability on some scenes.',
    ),
}

PRESET_NAMES = tuple(LAUNCH_PRESETS.keys())


def build_exec_cmds(spec: PowerModeSpec) -> tuple[str, ...]:
    """Build deterministic Unreal -ExecCmds overrides for a resolved power mode."""
    if spec.name == 'performance':
        return ()
    cmds: list[str] = []
    if spec.max_fps is not None:
        cmds.append(f't.MaxFPS {spec.max_fps}')
    cmds.append(f't.IdleWhenNotForeground {0 if not spec.idle_when_not_foreground else 1}')
    if not spec.cef_gpu_acceleration:
        cmds.append('r.CEFGPUAcceleration 0')
    if spec.scalability_level is not None:
        for group in SCALABILITY_GROUPS:
            level = spec.shadow_quality if (group == 'sg.ShadowQuality' and spec.shadow_quality is not None) else spec.scalability_level
            cmds.append(f'{group} {level}')
    if spec.screen_percentage is not None:
        cmds.append(f'r.ScreenPercentage {spec.screen_percentage}')
        cmds.append(f'r.Editor.Viewport.ScreenPercentage {spec.screen_percentage}')
    if not spec.virtual_shadow_maps:
        cmds.append('r.Shadow.Virtual.Enable 0')
    if not spec.lumen_diffuse_indirect:
        cmds.append('r.Lumen.DiffuseIndirect.Allow 0')
    return tuple(cmds)


BATTERY_SAVER_EXEC_CMDS = build_exec_cmds(POWER_MODE_SPECS['battery'])
LITE_EXEC_CMDS = build_exec_cmds(POWER_MODE_SPECS['lite'])
BALANCED_EXEC_CMDS = build_exec_cmds(POWER_MODE_SPECS['balanced'])


def resolve_power_mode(power_mode: str, on_battery_fn: Callable[[], bool]) -> str:
    """Validate and resolve a requested --power-mode (expanding 'auto')."""
    if power_mode not in POWER_MODES:
        raise ValueError(f'Unknown power mode: {power_mode!r}. Expected one of {", ".join(POWER_MODES)}.')
    if power_mode == 'auto':
        return 'battery' if on_battery_fn() else 'performance'
    return power_mode


def apply_perf_profile(
    env: dict[str, str],
    renderer: str,
    macos: int,
    profile: str,
    *,
    relax_qos: bool = False,
    metal_4_macos: int = METAL_4_MACOS,
) -> None:
    """Apply validated FEX, Wine, and Mullion environment settings to ``env``."""
    if profile not in PERF_PROFILES:
        raise ValueError(f'Unknown perf profile: {profile!r}. Expected one of {", ".join(PERF_PROFILES)}.')
    if profile == 'legacy':
        return
    env.update(
        WINE_4K_PAGES='0',
        FEX_VECTORTSOENABLED='0',
        FEX_MEMCPYSETTSOENABLED='0',
        FEX_HALFBARRIERTSOENABLED='1',
        FEX_X87REDUCEDPRECISION='1',
        FEX_MULTIBLOCK='1',
        FEX_DYNAMICL1CACHE='1',
        MULLION_LOG_LEVEL='none',
    )
    if not relax_qos:
        env['WINE_THREAD_QOS'] = '2'
    if profile == 'aggressive':
        if renderer == 'd3d12' and macos >= metal_4_macos:
            env.update(
                MULLION_D3D12_PARALLEL_COMMANDS='1',
                MULLION_D3D12_ENCODE_THREADS='4',
                MULLION_D3D12_DEFER_PIPELINES='1',
                MULLION_D3D12_ICB_DEVICE_POOL='1',
            )
        env.update(
            FEX_TSOENABLED='0',
            FEX_SMCCHECKS='mtrack',
            FEX_DISABLEL2CACHE='1',
        )


def resolve_launch_config(
    *,
    preset: str | None = None,
    power_mode: str | None = None,
    perf_profile: str | None = None,
    directory_poll_ms: int | None = None,
    on_battery_fn: Callable[[], bool] = lambda: False,
) -> dict:
    """Resolve preset defaults and explicit overrides into a validated launch config."""
    preset_spec: LaunchPreset | None = None
    if preset is not None:
        if preset not in LAUNCH_PRESETS:
            raise ValueError(f'Unknown preset: {preset!r}. Expected one of {", ".join(PRESET_NAMES)}.')
        preset_spec = LAUNCH_PRESETS[preset]

    requested_power_mode = (
        power_mode
        if power_mode is not None
        else (preset_spec.power_mode if preset_spec else DEFAULT_POWER_MODE)
    )
    resolved_perf = (
        perf_profile
        if perf_profile is not None
        else (preset_spec.perf_profile if preset_spec else DEFAULT_PERF_PROFILE)
    )
    resolved_poll = (
        directory_poll_ms
        if directory_poll_ms is not None
        else (preset_spec.directory_poll_ms if preset_spec else DEFAULT_DIRECTORY_POLL_MS)
    )
    if resolved_perf not in PERF_PROFILES:
        raise ValueError(f'Unknown perf profile: {resolved_perf!r}. Expected one of {", ".join(PERF_PROFILES)}.')
    if resolved_poll not in (50, 500, 60000):
        raise ValueError(f'Invalid directory poll interval: {resolved_poll}. Expected 50, 500, or 60000.')

    on_battery = bool(on_battery_fn()) if (requested_power_mode == 'auto' or requested_power_mode == 'balanced') else False
    resolved_power = resolve_power_mode(requested_power_mode, lambda: on_battery)
    spec = POWER_MODE_SPECS[resolved_power]
    exec_cmds = build_exec_cmds(spec)
    relax_qos = spec.wine_thread_qos is None or (spec.relax_qos_on_battery and on_battery)
    decision_power_label = 'battery-saver' if resolved_power == 'battery' else resolved_power

    return {
        'preset': preset_spec.name if preset_spec else None,
        'requested_power_mode': requested_power_mode,
        'resolved_power_mode': resolved_power,
        'decision_power_label': decision_power_label,
        'perf_profile': resolved_perf,
        'directory_poll_ms': resolved_poll,
        'spec': spec,
        'exec_cmds': exec_cmds,
        'background_active': not spec.idle_when_not_foreground,
        'relax_qos': relax_qos,
        'on_battery': on_battery,
    }


def format_presets_table() -> str:
    """Format presets and expected tradeoffs for terminal display."""
    lines = ['UEFN for Apple Silicon — Launch Presets (no live benchmark claimed unless measured on host):']
    for name in PRESET_NAMES:
        preset = LAUNCH_PRESETS[name]
        spec = POWER_MODE_SPECS[preset.power_mode]
        qos_desc = 'auto/relaxed' if spec.wine_thread_qos is None else (
            'P-core QoS on AC' if spec.relax_qos_on_battery else 'P-core QoS'
        )
        scale_desc = f'{spec.screen_percentage}%' if spec.screen_percentage is not None else 'INI default'
        lines.append(
            f'  {preset.name:16s} | {spec.max_fps} FPS | scale={scale_desc:11s} | '
            f'perf={preset.perf_profile:10s} | {qos_desc}'
        )
        lines.append(f'    {preset.summary}')
        lines.append(f'    Tradeoff: {preset.tradeoff}')
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='Emit machine-readable preset definitions')
    args = parser.parse_args(argv)
    if args.json:
        payload = {
            name: {
                'label': preset.label,
                'power_mode': preset.power_mode,
                'perf_profile': preset.perf_profile,
                'directory_poll_ms': preset.directory_poll_ms,
                'summary': preset.summary,
                'tradeoff': preset.tradeoff,
                'exec_cmds': list(build_exec_cmds(POWER_MODE_SPECS[preset.power_mode])),
                'wine_thread_qos': POWER_MODE_SPECS[preset.power_mode].wine_thread_qos,
            }
            for name, preset in LAUNCH_PRESETS.items()
        }
        print(json.dumps(payload, indent=2))
    else:
        print(format_presets_table())
    return 0


if __name__ == '__main__':
    sys.exit(main())
