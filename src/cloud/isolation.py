"""Wall-time, process-memory and CPU boundaries for untrusted PDF conversion."""
from __future__ import annotations
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from src.cloud.settings import Settings


class WindowsMemoryJob:
    def __init__(self,process: subprocess.Popen,memory_bytes: int) -> None:
        from ctypes import wintypes
        class Basic(ctypes.Structure):
            _fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),
                ('LimitFlags',wintypes.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),
                ('ActiveProcessLimit',wintypes.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',wintypes.DWORD),('SchedulingClass',wintypes.DWORD)]
        class IO(ctypes.Structure):
            _fields_=[(n,ctypes.c_ulonglong) for n in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
        class Extended(ctypes.Structure):
            _fields_=[('BasicLimitInformation',Basic),('IoInfo',IO),('ProcessMemoryLimit',ctypes.c_size_t),
                      ('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
        self.kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR]
        self.kernel.CreateJobObjectW.restype=wintypes.HANDLE
        self.kernel.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
        self.kernel.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE]
        self.kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        self.handle=self.kernel.CreateJobObjectW(None,None)
        info=Extended(); info.BasicLimitInformation.LimitFlags=0x100|0x2000
        info.ProcessMemoryLimit=memory_bytes
        if not self.handle or not self.kernel.SetInformationJobObject(self.handle,9,ctypes.byref(info),ctypes.sizeof(info)) or not self.kernel.AssignProcessToJobObject(self.handle,int(process._handle)):
            self.close()
            raise RuntimeError('Could not establish parser memory isolation')

    def close(self) -> None:
        if self.handle: self.kernel.CloseHandle(self.handle); self.handle=None


def parse_isolated(directory: Path,filename: str,settings: Settings,cancel: threading.Event) -> dict:
    spec={'filename':filename,'memory_mb':settings.parser_memory_mb,'timeout':settings.parser_timeout,
          'max_pages':settings.max_pages,'max_asset_bytes':settings.max_asset_bytes}
    (directory/'spec.json').write_text(json.dumps(spec),encoding='utf-8')
    # No Auth/database/Jina/Groq credentials or parent environment secrets.
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','HOME')}
    env.update({'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2','TOKENIZERS_PARALLELISM':'false','PYTHONUTF8':'1','PYTHON_DOTENV_DISABLED':'1'})
    process=subprocess.Popen([sys.executable,'-B','-m','src.cloud.parse_job',str(directory)],
        cwd=str(Path(__file__).resolve().parents[2]),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    job=None
    try:
        if os.name=='nt': job=WindowsMemoryJob(process,settings.parser_memory_mb*1024*1024)
        deadline=time.monotonic()+settings.parser_timeout
        while process.poll() is None:
            if cancel.wait(0.25) or time.monotonic()>deadline: raise RuntimeError('Parser cancelled or time limit exceeded')
        if process.returncode: raise RuntimeError('Parser rejected PDF or resource limit exceeded')
        artifact=directory/'parsed.json'
        if not artifact.is_file() or artifact.stat().st_size>64_000_000: raise ValueError('Invalid parser artifact')
        return json.loads(artifact.read_bytes())
    finally:
        if process.poll() is None: process.kill()
        process.wait(timeout=10)
        if job: job.close()
