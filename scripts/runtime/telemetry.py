"""Small, append-only decision receipts for the local runtime dashboard."""
import datetime
import json
import os
from pathlib import Path
import sys
import time


class DecisionLog:
    """Observe a launch without changing its outcome if telemetry cannot be saved."""

    def __init__(self, path, profile):
        self.path = Path(path)
        self.started = time.monotonic()
        self.sequence = 0
        self.failed = False
        self.emit('run', 'Launch settings applied', profile=profile)

    def emit(self, kind, title, **data):
        if self.failed:
            return
        self.sequence += 1
        event = {
            'schema_version': 1, 'id': self.sequence, 'kind': kind, 'title': title,
            'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'elapsed_ms': round((time.monotonic() - self.started) * 1000, 2), **data,
        }
        try:
            descriptor = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, 'a', encoding='utf-8') as stream:
                stream.write(json.dumps(event) + '\n')
        except OSError as error:
            self.failed = True
            print(f'Dashboard telemetry unavailable: {error}', file=sys.stderr, flush=True)

    def decision(self, title, selected, options, reason, stage='configuration'):
        self.emit('decision', title, selected=selected, options=options, reason=reason, stage=stage)

    def finish(self, code, stopped_for=None):
        self.emit('result', 'Launcher process ended', exit_code=code, stopped_for=stopped_for,
                  reason='A process exit does not verify editor usability.')
