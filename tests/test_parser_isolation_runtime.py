"""Actual process termination and Linux native confinement acceptance."""
from __future__ import annotations
import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from src.cloud.isolation import ParserFailure, parse_isolated
from src.cloud.parser_security import cleanup_staging, staging_directory
from tests.test_phase2 import settings

ROOT = Path(__file__).resolve().parents[1]


class TestRealParserTermination(unittest.TestCase):
    def run_probe(self, directory: Path, action: str, timeout: int = 5, cpu: int = 3, secure: bool = False) -> dict:
        original = subprocess.Popen
        processes: list[subprocess.Popen] = []
        bootstrap = "import sys,os,time,json,ctypes,socket;from pathlib import Path;sys.path.insert(0,sys.argv[1]);p=Path.cwd();\nwhile not (p/'budget.ready').exists():time.sleep(.01)\n"
        if secure:
            bootstrap += "from src.cloud.parser_security import restrict_child\nspec=json.loads((p/'spec.json').read_text());restrict_child(spec)\n"
        bootstrap += action
        def launch(command: list[str], **kwargs: object) -> subprocess.Popen:
            process = original([sys.executable, '-I', '-B', '-c', bootstrap, str(ROOT)], **kwargs)
            processes.append(process)
            return process
        try:
            with patch('src.cloud.isolation.subprocess.Popen', side_effect=launch):
                return parse_isolated(directory, 'probe.pdf', replace(settings(), parser_timeout=timeout,
                                      parser_memory_mb=512, parser_cpu_seconds=cpu), threading.Event())
        finally:
            self.assertEqual(len(processes), 1)
            self.assertIsNotNone(processes[0].poll(), 'Parser survived supervisor return')

    def test_slow_and_crashed_processes_are_reaped_and_staging_removed(self) -> None:
        with TemporaryDirectory() as root:
            for action, code in (("time.sleep(30)", 'parser_timeout'), ("os._exit(7)", 'parser_abnormal_exit')):
                started = time.monotonic()
                with staging_directory(root) as directory, self.assertRaises(ParserFailure) as error:
                    self.run_probe(directory, action, timeout=1)
                self.assertEqual(error.exception.code, code)
                self.assertLess(time.monotonic() - started, 5)
                self.assertEqual(list(Path(root).iterdir()), [])

    @unittest.skipUnless(sys.platform == 'linux', 'Requires actual Linux seccomp/Landlock')
    def test_linux_native_network_filesystem_fork_memory_limits(self) -> None:
        with TemporaryDirectory() as root:
            secret = Path(root) / 'outside-secret'
            secret.write_text('private-fixture')
            with staging_directory(root) as directory:
                action = (
                    "checks=[]\n"
                    f"for call in (lambda:Path({str(secret)!r}).read_text(),lambda:Path({str(secret)!r}).write_text('overwrite'),lambda:Path('/proc/'+str(spec['parent_pid'])+'/environ').read_bytes(),"
                    "lambda:socket.socket(socket.AF_INET),lambda:ctypes.CDLL(None,use_errno=True).socket(2,1,0),lambda:os.fork(),lambda:os.execv('/bin/true',['true'])):\n"
                    " try: value=call();checks.append(value==-1)\n"
                    " except PermissionError:checks.append(True)\n"
                    "try: data=bytearray(1024*1024*1024);checks.append(False)\n"
                    "except MemoryError:checks.append(True)\n"
                    "checks.append(all(k not in os.environ for k in ('GROQ_API_KEY','JINA_API_KEY','SUPABASE_SECRET_KEY','DATABASE_URL','WORKER_DATABASE_URL')))\n"
                    "(p/'parsed.json').write_text(json.dumps(dict(checks=checks)))")
                with patch.dict(os.environ, {'GROQ_API_KEY': 'must-not-reach-child', 'DATABASE_URL': 'must-not-reach-child'}):
                    payload = self.run_probe(directory, action, secure=True)
                self.assertEqual(payload['checks'], [True] * 9)

    @unittest.skipUnless(sys.platform == 'linux', 'Requires actual Linux RLIMIT_CPU')
    def test_linux_cpu_limit_kills_busy_process(self) -> None:
        with TemporaryDirectory() as root, staging_directory(root) as directory:
            started = time.monotonic()
            with self.assertRaises(ParserFailure) as error:
                self.run_probe(directory, 'while True:pass', timeout=8, cpu=1, secure=True)
            self.assertEqual(error.exception.code, 'parser_abnormal_exit')
            self.assertLess(time.monotonic() - started, 5)

    @unittest.skipUnless(sys.platform == 'linux', 'Requires actual Linux parent-death enforcement')
    def test_linux_supervisor_death_kills_parser_and_restart_removes_staging(self) -> None:
        child = "import sys,os,time,json;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from src.cloud.parser_security import restrict_child;restrict_child(dict(memory_mb=512,timeout=30,cpu_seconds=10,parent_pid=os.getppid()));Path('child.pid').write_text(str(os.getpid()));time.sleep(30)"
        parent = "import os,subprocess,sys,time,json;from pathlib import Path;Path('owner.json').write_text(json.dumps(dict(pid=os.getpid())));p=subprocess.Popen([sys.executable,'-I','-B','-c',sys.argv[2],sys.argv[1]]);time.sleep(30)"
        with TemporaryDirectory() as root:
            directory = Path(root) / 'job-death-test'
            directory.mkdir()
            process = subprocess.Popen([sys.executable, '-I', '-B', '-c', parent, str(ROOT), child], cwd=directory,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            child_pid = None
            try:
                deadline = time.monotonic() + 5
                while not (directory / 'child.pid').exists() and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue((directory / 'child.pid').exists(), 'Linux controls failed before child startup')
                child_pid = int((directory / 'child.pid').read_text())
                process.kill()
                process.wait(timeout=5)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    status = Path(f'/proc/{child_pid}/stat')
                    if not status.exists() or status.read_text().split(') ', 1)[1].startswith('Z '):
                        break
                    time.sleep(.05)
                else:
                    self.fail('Parser survived supervisor death')
                self.assertEqual(cleanup_staging(root), 1)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
                if child_pid is not None:
                    try:os.kill(child_pid, signal.SIGKILL)
                    except ProcessLookupError:pass
