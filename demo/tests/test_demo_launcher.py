"""Launcher prompts, validation, and real foreground server/worker cleanup."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time
import unittest
from urllib.request import urlopen
from urllib.error import URLError

ROOT=Path(__file__).resolve().parents[2]
SCRIPT=ROOT/'demo/run.sh'

class LauncherTests(unittest.TestCase):
    def test_configuration_and_prompts(self):
        result=subprocess.run([str(SCRIPT),'--interactive','--check'],input='8877\n',
            text=True,capture_output=True,cwd='/tmp',timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('== MPHE DEMO ==',result.stdout)
        self.assertIn('Port: 8877',result.stdout)
        self.assertIn('No server started',result.stdout)
        self.assertIn('HTTP port',result.stderr)
        self.assertTrue(os.access(SCRIPT,os.X_OK))

    def test_invalid_inputs(self):
        # Company count, threshold, packing and query mode moved to the UI and are no longer launcher options.
        for args in (['--parties','3'],['--threshold','0.5'],['--packing','vertical'],['--query-mode','plain'],
                     ['--port','65536'],['--port','0'],['--data-dir',''],['--unknown'],['--port']):
            result=subprocess.run([str(SCRIPT),'--non-interactive','--check',*args],
                text=True,capture_output=True,timeout=15)
            self.assertNotEqual(result.returncode,0,args)

    def test_busy_port_and_reprompt(self):
        with socket.socket() as busy:
            busy.bind(('127.0.0.1',0));busy.listen()
            port=busy.getsockname()[1]
            result=subprocess.run([str(SCRIPT),'--non-interactive','--no-build',
                '--port',str(port)],text=True,capture_output=True,timeout=15)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('unavailable',result.stderr)
            # A replacement value is actually read; a free port then launches normally.
            with socket.socket() as free:
                free.bind(('127.0.0.1',0));replacement=free.getsockname()[1]
            with tempfile.TemporaryDirectory() as directory:
                process=subprocess.Popen([str(SCRIPT),'--interactive','--no-build',
                    '--port',str(port),'--data-dir',directory],
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
                try:
                    process.stdin.write(str(replacement)+'\n');process.stdin.flush()
                    deadline=time.monotonic()+20
                    while True:
                        if process.poll() is not None:self.fail(process.communicate()[0])
                        try:
                            with urlopen(f'http://127.0.0.1:{replacement}/state',timeout=1) as response:
                                self.assertTrue(json.load(response)['worker']['ready'])
                            break
                        except (URLError,TimeoutError):
                            if time.monotonic()>deadline:raise
                            time.sleep(0.1)
                finally:
                    if process.poll() is None:process.send_signal(signal.SIGINT)
                    output,_=process.communicate(timeout=10)
                self.assertEqual(process.returncode,0,output)
                self.assertIn('Another HTTP port',output)

    def test_real_launch_and_stop(self):
        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
        with tempfile.TemporaryDirectory() as directory:
            process=subprocess.Popen([str(SCRIPT),'--non-interactive','--no-build',
                '--port',str(port),'--data-dir',directory],
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,cwd='/tmp')
            try:
                deadline=time.monotonic()+20
                while True:
                    if process.poll() is not None:
                        self.fail('Launcher exited early: '+process.communicate()[0])
                    try:
                        with urlopen(f'http://127.0.0.1:{port}/state',timeout=1) as response:
                            state=json.load(response)
                        break
                    except (URLError,TimeoutError):
                        if time.monotonic()>deadline:raise
                        time.sleep(0.1)
                self.assertEqual(state['worker']['parties'],3)
                self.assertTrue(state['worker']['ready'])
                self.assertEqual(state['threshold'],0.5)
                self.assertEqual(state['query_mode'],'cipher')
                # The launcher defaults to the horizontal layout (16 people per 8192-slot ciphertext).
                self.assertEqual(state['packing'],'horizontal')
                self.assertEqual(state['worker']['ckks']['logical_slots'],8192)
                with urlopen(f'http://127.0.0.1:{port}/ckks_view.js') as response:
                    self.assertEqual(response.status,200)
            finally:
                if process.poll() is None:process.send_signal(signal.SIGINT)
                output,_=process.communicate(timeout=10)
            self.assertEqual(process.returncode,0,output)
            self.assertIn('== MPHE DEMO ==',output)
            with socket.socket() as probe:
                probe.settimeout(1)
                self.assertNotEqual(probe.connect_ex(('127.0.0.1',port)),0)

if __name__=='__main__':unittest.main()
