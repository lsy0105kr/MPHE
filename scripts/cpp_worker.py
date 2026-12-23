"""Synchronous JSONL transport to a single persistent local C++ worker."""
import json
import os
from queue import Queue, Empty
import subprocess
import threading
import uuid


class WorkerError(ValueError):
    pass


class CppWorker:
    def __init__(self, binary, parties, log_path, timeout=120, packing='none', *, dynamic_companies=False):
        self.timeout = timeout
        self.responses = Queue()
        self.status = None
        self.log = log_path.open('w')
        try:
            command = [str(binary), '--worker', '--parties', str(parties)]
            if packing != 'none':
                command += ['--packing', packing]
            if dynamic_companies:
                command.append('--dynamic-companies')
            self.process = subprocess.Popen(command,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
                text=True, bufsize=1, env={**os.environ, 'OMP_NUM_THREADS':'2'})
        except OSError:
            self.log.close()
            raise
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        try:
            reply = self._receive()
            if not reply.get('ok'):
                raise WorkerError('Worker initialization failed')
            self.status = reply['worker']
        except Exception:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.process.stdout:
                self.responses.put(line)
        finally:
            self.responses.put(None)

    def _receive(self):
        try:
            line = self.responses.get(timeout=self.timeout)
        except Empty as exc:
            raise WorkerError('C++ worker timed out; initialization is required') from exc
        if line is None:
            raise WorkerError('C++ worker exited; initialization is required')
        try:
            return json.loads(line)
        except (ValueError, TypeError) as exc:
            raise WorkerError('Invalid C++ worker response') from exc

    def call(self, op, **fields):
        identity = uuid.uuid4().hex
        try:
            if self.process.poll() is not None:
                raise WorkerError('C++ worker exited')
            self.process.stdin.write(json.dumps(dict(op=op, request_id=identity, **fields), allow_nan=False)+'\n')
            self.process.stdin.flush()
            reply = self._receive()
            if reply.get('request_id') != identity:
                raise WorkerError('Worker response does not match this request')
            self.status = reply['worker']
            if not reply.get('ok'):
                raise WorkerError(reply.get('error', 'Worker request failed'))
            return reply
        except (OSError, ValueError, KeyError) as exc:
            self.close()
            raise WorkerError(str(exc)) from exc

    def close(self):
        if self.process.stdin and not self.process.stdin.closed:
            try:
                self.process.stdin.close()
            except OSError:
                pass
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.reader.join(timeout=2)
        self.process.stdout.close()
        self.log.close()
