import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts.runtime import macos26_smoke as m


class MacOS26SmokeTests(unittest.TestCase):
    def test_timeout_output_is_text_and_json_serializable(self):
        result = m.run_step('timeout', [
            sys.executable, '-c',
            "import os, time; os.write(1, b'out\\xff\\n'); "
            "os.write(2, b'err\\xff\\n'); time.sleep(10)",
        ], os.environ.copy(), timeout=1)
        self.assertEqual(result['exit_code'], 124)
        self.assertEqual(result['stdout'], 'out\ufffd\n')
        self.assertEqual(result['stderr'], 'err\ufffd\n')
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_timeout_without_output_is_json_serializable(self):
        error = subprocess.TimeoutExpired(['fixture'], 1)
        with patch.object(m.subprocess, 'run', side_effect=error):
            result = m.run_step('timeout', ['fixture'], {}, timeout=1)
        self.assertEqual(result['stdout'], '')
        self.assertEqual(result['stderr'], '')
        self.assertEqual(json.loads(json.dumps(result)), result)


if __name__ == '__main__':
    unittest.main()
