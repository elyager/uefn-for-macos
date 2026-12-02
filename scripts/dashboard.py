"""Read-only local dashboard. Run: python3 -m scripts.dashboard"""
import argparse
from collections import deque
from dataclasses import dataclass
import datetime as dt
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'tools/runtime-dashboard'
UTC = dt.timezone.utc
READ_LIMIT = 256 * 1024
MAX_RUNS = 60
EDITOR = 'UnrealEditorFortnite-Win64-Shipping.exe'
SECRET = re.compile(
    r'(?i)((?:[\w.-]*(?:token|password|secret|authorization|auth_password|exchange_code|'
    r'access[_-]?key|api[_-]?key|client[_-]?secret|cookie|exchange[_-]?code|'
    r'session[_-]?(?:id|key))[^\s:=]*)["\s]*[:=]["\s]*)([^\s,;"&]+)')
BEARER = re.compile(r'(?i)\b(Bearer|Basic)\s+[A-Za-z0-9+/_.=:-]+')
LOG_TIME = re.compile(r'\[(\d{4}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}:\d{3})\]')


def redact(value):
    return SECRET.sub(r'\1[redacted]', BEARER.sub(r'\1 [redacted]', str(value)))


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        if re.fullmatch(r'\d{8}T\d{6,12}Z', value):
            fmt = '%Y%m%dT%H%M%S%fZ' if len(value) > 16 else '%Y%m%dT%H%M%SZ'
            return dt.datetime.strptime(value, fmt).replace(tzinfo=UTC).isoformat()
        parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(UTC).isoformat()
    except (ValueError, OverflowError):
        return None


def seconds_between(start, finish):
    if not start or not finish:
        return None
    return max(0, (dt.datetime.fromisoformat(finish) - dt.datetime.fromisoformat(start)).total_seconds())


def read_json(path):
    if not path or path.is_symlink():
        return {}
    try:
        with path.open('rb') as stream:
            data = json.loads(stream.read(READ_LIMIT))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def read_events(path):
    if not path or path.is_symlink():
        return []
    try:
        with path.open('rb') as stream:
            raw = stream.read(READ_LIMIT).decode('utf-8', errors='replace')
    except OSError:
        return []
    events = []
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue  # A live writer may not have finished the last line.
        if (isinstance(event, dict) and event.get('schema_version') == 1
                and event.get('kind') in ('run', 'decision', 'milestone', 'result')
                and timestamp(event.get('timestamp'))):
            events.append(event)
    return events


def bounded_log(path):
    """Keep initial boot signals and recent output without loading multi-GB logs."""
    try:
        if path.is_symlink():
            return '', False
        with path.open('rb') as stream:
            size = path.stat().st_size
            if size <= READ_LIMIT:
                return stream.read(READ_LIMIT).decode('utf-8', errors='replace'), False
            head = stream.read(READ_LIMIT // 4).rsplit(b'\n', 1)[0]
            stream.seek(-READ_LIMIT * 3 // 4, 2)
            tail = stream.read(READ_LIMIT * 3 // 4).split(b'\n', 1)[-1]
            return (head + b'\n[dashboard: middle of large log omitted]\n' + tail).decode('utf-8', errors='replace'), True
    except OSError:
        return '', False


def log_entries(path):
    raw, truncated = bounded_log(path)
    entries = []
    counts = {'error': 0, 'warning': 0, 'info': 0}
    signals = set()
    for index, line in enumerate(raw.splitlines()):
        if not line.strip():
            continue
        level = ('error' if re.search(r'\b(error|fatal|assertion failed|exception)\b', line, re.I) else
                 'warning' if re.search(r'\b(warning|warn)\b', line, re.I) else 'info')
        counts[level] += 1
        if re.search(r'Engine is initialized|Total time for InitEngine', line, re.I):
            signals.add('Engine initialization logged')
        if re.search(r'LogRHI:.*(?:Using|RHI Selected:|Default RHI:).*D3D12', line, re.I):
            signals.add('D3D12 selection logged')
        if re.search(r'LoadMap:|Bringing World .* up for play', line, re.I):
            signals.add('Map loading logged')
        match = LOG_TIME.search(line)
        stamp = None
        if match:
            try:
                stamp = dt.datetime.strptime(match[1], '%Y.%m.%d-%H.%M.%S:%f').replace(tzinfo=UTC).isoformat()
            except ValueError:
                pass
        entries.append({'id': f'{path.name}:{index}', 'timestamp': stamp, 'level': level,
                        'source': path.name, 'message': redact(line[:2000])})
    return entries[-240:], counts, sorted(signals), truncated


@dataclass(frozen=True)
class RunSource:
    folder: Path
    log: Path
    metadata: Path | None = None
    events: Path | None = None
    profile: str = 'unknown'

    @property
    def id(self):
        return hashlib.sha256(str(self.log).encode()).hexdigest()[:20]


def discover(root, state_dirs):
    sources = []
    logs = root / 'logs'
    if logs.is_dir():
        for folder in logs.iterdir():
            if folder.is_symlink() or not folder.is_dir():
                continue
            meta = folder / 'run.json'
            if meta.is_file() or folder.name.startswith('rosetta-'):
                sources.append(RunSource(folder, folder / 'launcher.log', meta,
                                         folder / 'decisions.jsonl',
                                         'rosetta' if folder.name.startswith('rosetta-') else
                                         'apple-silicon' if folder.name.startswith('native-') else 'unknown'))
    for state in state_dirs:
        for folder in (state, state / 'rosetta'):
            if not folder.is_dir() or folder.is_symlink():
                continue
            for log in folder.glob('launch-*.log'):
                if not log.is_symlink() and log.is_file():
                    sources.append(RunSource(folder, log, events=log.with_suffix('.decisions.jsonl'),
                                             profile='metalsharp-rosetta' if folder.name == 'rosetta' else 'metalsharp-arm64'))
    unique = {source.id: source for source in sources}

    def modified(source):
        try:
            return (source.metadata if source.metadata and source.metadata.exists() else source.log).stat().st_mtime
        except OSError:
            return 0
    return sorted(unique.values(), key=modified, reverse=True)[:MAX_RUNS]


def processes():
    try:
        result = subprocess.run(['/bin/ps', '-ww', '-axo', 'pid=,pcpu=,rss=,etime=,comm='],
                                capture_output=True, text=True, timeout=3, check=True)
    except (OSError, subprocess.SubprocessError):
        return [], 'Process inspection unavailable.'
    found = []
    for row in result.stdout.splitlines():
        fields = row.strip().split(None, 4)
        if len(fields) != 5 or Path(fields[4].replace('\\', '/')).name != EDITOR:
            continue
        try:
            found.append({'pid': int(fields[0]), 'cpu_percent': float(fields[1]),
                          'memory_gib': round(int(fields[2]) / 1024 ** 2, 3), 'elapsed': fields[3]})
        except ValueError:
            continue
    return found, None


def decision(title, selected, options, reason, source, stamp=None, elapsed=None, recorded=False, stage='configuration'):
    return {'title': redact(title)[:180], 'selected': redact(selected)[:180],
            'options': [redact(option)[:180] for option in options[:20]],
            'reason': redact(reason)[:1500], 'source': str(source), 'timestamp': stamp,
            'elapsed_ms': elapsed, 'recorded': recorded, 'stage': redact(stage)[:60]}


def decisions_for(source, meta, events):
    recorded = []
    for event in events:
        options = event.get('options')
        if event['kind'] != 'decision' or not isinstance(options, list) or not options:
            continue
        if not isinstance(event.get('selected'), str):
            continue
        elapsed = event.get('elapsed_ms')
        recorded.append(decision(event.get('title', 'Decision'), event['selected'], options,
                                 event.get('reason', 'No reason recorded.'), source.events,
                                 timestamp(event['timestamp']), elapsed if isinstance(elapsed, (int, float)) else None,
                                 True, event.get('stage', 'configuration')))
    if recorded:
        return recorded
    # These settings can be reconstructed, but their decision time cannot.
    inferred = []
    profile = profile_for(source, meta, events)
    if profile != 'unknown':
        selected = 'rosetta' if 'rosetta' in profile else 'apple-silicon'
        inferred.append(decision('Runtime route', selected, ['apple-silicon', 'rosetta'],
                                 'Reconstructed from the recorded profile or launcher log location. The time of the choice was not recorded.',
                                 source.folder, stage='runtime'))
    command = meta.get('command', [])
    if isinstance(command, list) and '-d3d12' in command:
        inferred.append(decision('Editor renderer', 'D3D12', ['D3D12'],
                                 'The recorded command includes -d3d12. D3D11 is not a supported fallback. '
                                 'A launch argument alone does not verify rendering.', source.metadata, stage='graphics'))
    diagnostics = meta.get('diagnostics')
    if isinstance(diagnostics, dict):
        if 'UEFN_WINDOW_PROBE' in diagnostics:
            inferred.append(decision('Window observer', 'enabled' if diagnostics['UEFN_WINDOW_PROBE'] else 'disabled',
                                     ['enabled', 'disabled'], 'The run metadata records the applied window observer setting.',
                                     source.metadata, stage='diagnostics'))
        debug = diagnostics.get('WINEDEBUG')
        if debug in ('+loaddll', '-loaddll'):
            inferred.append(decision('DLL tracing', 'enabled' if debug == '+loaddll' else 'disabled',
                                     ['enabled', 'disabled'], 'The run metadata records WINEDEBUG=' + debug + '.',
                                     source.metadata, stage='diagnostics'))
    if meta.get('stopped_for'):
        inferred.append(decision('Execution guard', 'stop', ['continue', 'stop'],
                                 'The launcher recorded stopped_for=' + str(meta['stopped_for']) + '.',
                                 source.metadata, stage='shutdown'))
    return inferred


def profile_for(source, meta, events):
    known = ('apple-silicon', 'rosetta', 'metalsharp-arm64', 'metalsharp-rosetta')
    recorded = next((event.get('profile') for event in events if event['kind'] == 'run'), None)
    return recorded if recorded in known else meta.get('option') if meta.get('option') in known else source.profile


class Dashboard:
    def __init__(self, root=ROOT, state_dirs=None):
        self.root = Path(root).resolve()
        self.state_dirs = list(state_dirs) if state_dirs is not None else [
            self.root / '.runtime/metalsharp',
            Path.home() / 'Library/Application Support/UEFN Apple Silicon',
            Path.home() / 'Library/Application Support/UEFN MetalSharp',
        ]
        self.samples = deque(maxlen=120)
        self.lock = threading.Lock()

    def sources(self):
        return discover(self.root, self.state_dirs)

    def summarize(self, source, active=()):
        meta = read_json(source.metadata)
        events = read_events(source.events)
        run = next((event for event in events if event['kind'] == 'run'), {})
        result = next((event for event in reversed(events) if event['kind'] == 'result'), {})
        start = timestamp(meta.get('started_utc')) or timestamp(run.get('timestamp'))
        start_basis = 'recorded' if start else 'filename'
        if not start:
            match = re.search(r'launch-(\d+)\.log$', source.log.name)
            try:
                if match:
                    start = dt.datetime.fromtimestamp(int(match[1]) / 1e9, UTC).isoformat()
                else:
                    match = re.search(r'rosetta-(\d{8}-\d{6})-', source.folder.name)
                    # Legacy filenames use host local time without an offset; never invent UTC.
                    start_basis = 'not recorded (legacy filename has no timezone)'
            except (ValueError, OverflowError, OSError):
                start = None
        finish = timestamp(meta.get('finished_utc')) or timestamp(result.get('timestamp'))
        exit_code = meta.get('exit_code', result.get('exit_code'))
        if exit_code is None and source.profile == 'rosetta':
            try:
                exit_code = int((source.folder / 'launcher-exit-code.txt').read_text()[:20])
            except (OSError, ValueError):
                pass
        if not isinstance(exit_code, int):
            exit_code = None
        duration = seconds_between(start, finish)
        if duration is None and isinstance(result.get('elapsed_ms'), (int, float)):
            duration = max(0, result['elapsed_ms'] / 1000)
        is_active = not finish and exit_code is None and any(p['pid'] == meta.get('pid') for p in active)
        stopped = redact(meta.get('stopped_for') or result.get('stopped_for') or '')[:100] or None
        status = ('running' if is_active else 'stopped' if stopped else 'exited' if exit_code == 0 else
                  'failed' if exit_code is not None else 'unfinished')
        all_decisions = decisions_for(source, meta, events)
        return {
            'id': source.id, 'name': source.folder.name if source.metadata else source.log.stem,
            'profile': profile_for(source, meta, events),
            'started_at': start, 'start_basis': start_basis,
            'finished_at': finish, 'duration_seconds': duration, 'exit_code': exit_code,
            'stopped_for': stopped,
            'status': status, 'pid': meta.get('pid') if isinstance(meta.get('pid'), int) else None,
            'decisions': len(all_decisions), 'recorded_decisions': sum(d['recorded'] for d in all_decisions),
            'source': str(source.folder), 'usability': 'Not verified by telemetry',
        }

    def snapshot(self):
        with self.lock:
            active, issue = processes()
            now = dt.datetime.now(UTC).isoformat()
            cpu = round(sum(p['cpu_percent'] for p in active), 1)
            memory = round(sum(p['memory_gib'] for p in active), 3)
            tick = time.monotonic()
            while self.samples and tick - self.samples[0]['clock'] > 600:
                self.samples.popleft()
            if not self.samples or tick - self.samples[-1]['clock'] >= 4:
                self.samples.append({'clock': tick, 'timestamp': now,
                                     'cpu_percent': cpu if active else None,
                                     'memory_gib': memory if active else None})
            runs = [self.summarize(source, active) for source in self.sources()]
            runs.sort(key=lambda run: run['started_at'] or '', reverse=True)
            disk = shutil.disk_usage(self.root)
            return {
                'generated_at': now, 'root': str(self.root), 'refresh_seconds': 5,
                'host': {'system': platform.system(), 'version': platform.mac_ver()[0] or platform.release(),
                         'architecture': platform.machine(), 'disk_free_gib': round(disk.free / 1024 ** 3, 1),
                         'disk_total_gib': round(disk.total / 1024 ** 3, 1)},
                'processes': active, 'process_issue': issue, 'runs': runs,
                'samples': [{k: v for k, v in sample.items() if k != 'clock'} for sample in self.samples],
                'coverage': f'Up to {MAX_RUNS} recent local runs. Live samples begin when this server starts.',
                'sources': [{'path': str(path), 'exists': path.is_dir()} for path in [self.root / 'logs', *self.state_dirs]],
            }

    def detail(self, run_id):
        source = next((source for source in self.sources() if source.id == run_id), None)
        if source is None:
            return None
        meta, events = read_json(source.metadata), read_events(source.events)
        decisions = decisions_for(source, meta, events)
        entries, signals, sampled = [], set(), False
        counts = {'error': 0, 'warning': 0, 'info': 0}
        paths = [source.log]
        if source.metadata:
            paths.extend(p for p in (source.folder / 'editor.log', source.folder / 'wine.log') if p.is_file())
            nested = meta.get('ue_log')
            if isinstance(nested, str):
                candidate = Path(nested).resolve()
                if candidate.is_relative_to(source.folder.resolve()) and candidate.is_file():
                    paths.append(candidate)
        for path in dict.fromkeys(paths):
            lines, totals, found, truncated = log_entries(path)
            entries.extend(lines)
            signals.update(found)
            sampled |= truncated
            for level in counts:
                counts[level] += totals[level]
        milestones = [
            {'title': redact(event.get('title', 'Event')), 'timestamp': timestamp(event['timestamp']),
             'elapsed_ms': event.get('elapsed_ms'), 'kind': event['kind']}
            for event in events if event['kind'] != 'decision'
        ]
        return {
            'id': source.id, 'decisions': [dict(item, id=f'{source.id}-{index}') for index, item in enumerate(decisions)],
            'milestones': milestones, 'logs': entries[-600:], 'log_counts': counts,
            'logs_sampled': sampled, 'signals': sorted(signals),
            'log_note': 'Counts cover the sampled head and tail of large files.' if sampled else
                        'Counts cover the available log files; the viewer shows up to 600 recent sampled lines.',
            'verification_note': 'Process completion, initialization, and map-loading logs do not prove that editing, '
                                 'saving, and reopening a project work.',
        }


def make_handler(dashboard, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            pass

        def reply(self, code, body, content_type='application/json; charset=utf-8'):
            raw = body if isinstance(body, bytes) else json.dumps(body, allow_nan=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; "
                             "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.headers.get('Host') not in (f'127.0.0.1:{port}', f'localhost:{port}'):
                self.reply(403, {'error': 'Use the dashboard loopback address.'})
                return
            url = urlsplit(self.path)
            try:
                if url.path == '/api/snapshot':
                    self.reply(200, dashboard.snapshot())
                elif url.path == '/api/run':
                    detail = dashboard.detail(parse_qs(url.query).get('id', [''])[0])
                    self.reply(200 if detail else 404, detail or {'error': 'Run no longer available.'})
                elif url.path in ('/', '/index.html', '/app.mjs', '/styles.css', '/mark.svg'):
                    name = 'index.html' if url.path == '/' else url.path[1:]
                    mime = {'html': 'text/html', 'mjs': 'text/javascript', 'css': 'text/css', 'svg': 'image/svg+xml'}
                    self.reply(200, (WEB / name).read_bytes(), mime[name.rsplit('.', 1)[-1]] + '; charset=utf-8')
                else:
                    self.reply(404, {'error': 'Not found.'})
            except (OSError, ValueError, subprocess.SubprocessError):
                self.reply(503, {'error': 'Local telemetry temporarily unavailable. Retry in a few seconds.'})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--root', type=Path, default=ROOT, help='Checkout whose logs should be read')
    parser.add_argument('--state-dir', action='append', type=Path, default=[], help='Additional launcher state directory')
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Choose a port between 1024 and 65535.')
    if not args.root.is_dir():
        parser.error('The checkout root must exist.')
    dashboard = Dashboard(args.root)
    dashboard.state_dirs.extend(path.expanduser().resolve() for path in args.state_dir)
    try:
        server = ThreadingHTTPServer(('127.0.0.1', args.port), make_handler(dashboard, args.port))
    except OSError as error:
        parser.exit(2, f'Cannot start the local dashboard: {error}. Try another --port.\n')
    server.daemon_threads = True
    print(f'Runtime dashboard: http://127.0.0.1:{args.port}/', flush=True)
    print('Reading local launch evidence. Press Ctrl+C to stop.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
