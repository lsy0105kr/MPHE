"""Exercise the shell entry point and real worker through user-facing commands."""
import json
import os
import pty
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'mphe.sh'


class WorkerCliTests(unittest.TestCase):
    def run_shell(self, *args, commands='', cwd=None):
        return subprocess.run([str(SCRIPT), *args], input=commands, cwd=cwd,
                              capture_output=True, text=True, timeout=120)

    def test_example_preserves_worker_and_database(self):
        result = self.run_shell('--example')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(re.findall(r'^(PASS|DENY) \|', result.stdout, re.M),
                         ['PASS', 'PASS', 'DENY', 'PASS'])
        self.assertIn('DB fingerprint 유지', result.stdout)
        self.assertIn('DB 암호화 3회', result.stdout)
        workers = re.findall(r'^worker (\S+) \| PID (\d+)$', result.stdout, re.M)
        self.assertGreaterEqual(len(workers), 4)
        self.assertEqual(len(set(workers)), 1)

    def test_files_quoted_ids_and_saved_query_after_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            values = [1.0] + [0.0] * 511
            (folder / 'alice vector.json').write_text(json.dumps(dict(values=values)))
            (folder / 'query.txt').write_text(' '.join(map(str, [0.0, 1.0] + [0.0] * 510)))
            result = self.run_shell(commands='''# Commands run from a different directory.
add A "employee one" "alice vector.json"
fingerprints
query "employee one"
query query.txt
threshold 0.9
remove "employee one"
list
query "employee one"
status
quit
''', cwd=folder)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(re.findall(r'^(PASS|DENY) \|', result.stdout, re.M),
                         ['PASS', 'DENY', 'DENY'])
        self.assertIn('다음 query 후', result.stdout)
        self.assertIn('등록된 벡터가 없습니다.', result.stdout)
        self.assertIn('등록 0명 | DB 암호화 1회', result.stdout)

    def test_interactive_input_error_keeps_session_alive(self):
        master, slave = pty.openpty()
        try:
            with subprocess.Popen([str(SCRIPT)], stdin=slave, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as process:
                os.write(master, b'join A\nstatus\nquit\n')
                output, errors = process.communicate(timeout=120)
                self.assertEqual(process.returncode, 0, errors + output)
            self.assertIn('현재 가입 상태와 맞지 않습니다', errors)
            workers = re.findall(r'worker (\S+) \| PID (\d+)', output)
            self.assertEqual(len(workers), 2)
            self.assertEqual(len(set(workers)), 1)
            self.assertIn('mphe> ', output)
        finally:
            os.close(master)
            os.close(slave)

    def test_bad_batch_stops_with_error(self):
        result = self.run_shell(commands='add A alice --sample 512\nquery --sample 0\n')
        self.assertEqual(result.returncode, 1)
        self.assertIn('sample 번호는 0~511 정수', result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertNotRegex(result.stdout, r'(PASS|DENY) \|')


if __name__ == '__main__':
    unittest.main()
