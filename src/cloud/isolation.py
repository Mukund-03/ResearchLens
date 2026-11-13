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
from src.cloud.parser_security import effective_memory_mb, staging_directory


class ParserFailure(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__('PDF processing failed (' + code + ').')


class WindowsMemoryJob:
    def __init__(self,process: subprocess.Popen,memory_bytes: int,cpu_seconds: int = 300) -> None:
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
        info=Extended(); info.BasicLimitInformation.LimitFlags=0x100|0x200|0x2000|0x2|0x4|0x8
        info.ProcessMemoryLimit=memory_bytes
        info.JobMemoryLimit=memory_bytes
        info.BasicLimitInformation.PerProcessUserTimeLimit=cpu_seconds*10_000_000
        info.BasicLimitInformation.PerJobUserTimeLimit=cpu_seconds*10_000_000
        # Windows venv python.exe redirects through a second interpreter process.
        # Both remain in the same aggregate memory/CPU budget and kill-on-close job.
        info.BasicLimitInformation.ActiveProcessLimit=2
        if not self.handle or not self.kernel.SetInformationJobObject(self.handle,9,ctypes.byref(info),ctypes.sizeof(info)) or not self.kernel.AssignProcessToJobObject(self.handle,int(process._handle)):
            self.close()
            raise RuntimeError('Could not establish parser memory isolation')

    def close(self) -> None:
        if self.handle: self.kernel.CloseHandle(self.handle); self.handle=None


def parse_isolated(directory: Path,filename: str,settings: Settings,cancel: threading.Event, mode: str = 'parse') -> dict:
    directory = directory.resolve()
    memory = effective_memory_mb(settings.parser_memory_mb) if mode == 'parse' else 512
    spec={'filename':filename,'memory_mb':memory,'timeout':settings.parser_timeout if mode=='parse' else 15,
          'max_pages':settings.max_pages,'max_asset_bytes':settings.max_asset_bytes,'mode':mode,
          'parent_pid':os.getpid(),'cpu_seconds':settings.parser_cpu_seconds if mode=='parse' else 10,
          'max_page_points':settings.max_page_points,'max_page_pixels':settings.max_page_pixels,
          'max_render_pixels':settings.max_render_pixels,'max_output_bytes':settings.max_parser_output_bytes,
          'max_assets':settings.max_assets}
    (directory/'spec.json').write_text(json.dumps(spec),encoding='utf-8')
    # No Auth/database/Jina/Groq credentials or parent environment secrets.
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','PATH')}
    model_cache = settings.parser_model_cache or str(Path.home()/'.cache'/'huggingface')
    env.update({'TEMP':str(directory),'TMP':str(directory),'HOME':str(directory),'USERPROFILE':str(directory),
                'APPDATA':str(directory),'LOCALAPPDATA':str(directory),'HF_HOME':model_cache})
    env.update({'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2','TOKENIZERS_PARALLELISM':'false','PYTHONUTF8':'1','PYTHON_DOTENV_DISABLED':'1'})
    bootstrap = "import sys;sys.path.insert(0,sys.argv[1]);from src.cloud.parse_job import supervised_main;supervised_main(sys.argv[2])"
    process=subprocess.Popen([sys.executable,'-I','-B','-c',bootstrap,str(Path(__file__).resolve().parents[2]),str(directory)],
        cwd=str(directory),env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0, start_new_session=os.name!='nt')
    job=None
    try:
        if os.name=='nt': job=WindowsMemoryJob(process,memory*1024*1024,spec['cpu_seconds'])
        # Child processes wait for this gate before importing native/ML libraries.
        (directory/'budget.ready').touch()
        deadline=time.monotonic()+spec['timeout']
        from src.provider_policy import current_budget
        budget=current_budget.get()
        if budget is not None:deadline=min(deadline,budget.deadline)
        while process.poll() is None:
            if cancel.wait(0.1): raise ParserFailure('parser_cancelled')
            if time.monotonic()>deadline: raise ParserFailure('parser_timeout')
            entries, staging_bytes = 0, 0
            for path in directory.rglob('*'):
                entries += 1
                if path.is_file() and not path.is_symlink():
                    staging_bytes += path.stat().st_size
                # Stop enumeration at the budget; never first materialize an
                # unbounded list of child-created files or empty directories.
                if entries>settings.max_assets+32 or staging_bytes>settings.max_staging_bytes:
                    raise ParserFailure('parser_staging_limit')
        if process.returncode:
            diagnostic=directory/'failure.json'
            if diagnostic.is_file() and diagnostic.stat().st_size<=256:
                code=json.loads(diagnostic.read_bytes()).get('code')
                if code in ('pdf_invalid','pdf_page_limit','pdf_render_limit','parser_assets_missing','parser_output_limit','parser_failed','parser_isolation_unavailable'):
                    raise ParserFailure(code)
            raise ParserFailure('parser_abnormal_exit')
        artifact=directory/'parsed.json'
        if not artifact.is_file() or artifact.is_symlink() or artifact.stat().st_size>settings.max_parser_output_bytes:
            raise ParserFailure('parser_output_limit')
        return json.loads(artifact.read_bytes())
    finally:
        if os.name!='nt':
            import signal
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
        elif process.poll() is None:process.kill()
        process.wait(timeout=10)
        if job: job.close()


def preflight_pdf(content: bytes, filename: str, settings: Settings) -> None:
    from src.provider_policy import current_budget
    budget = current_budget.get()
    cancel = budget.cancel if budget is not None and budget.cancel is not None else threading.Event()
    with staging_directory(settings.parser_staging_root) as directory:
        (directory/'source.pdf').write_bytes(content)
        try:
            parse_isolated(directory,filename,settings,cancel,mode='preflight')
        except ParserFailure as error:
            from fastapi import HTTPException
            status = 413 if error.code in ('pdf_page_limit','pdf_render_limit','parser_output_limit','parser_staging_limit') else 400
            if error.code in ('parser_timeout','parser_abnormal_exit','parser_cancelled','parser_isolation_unavailable'):
                status = 503
            raise HTTPException(status, {'code':error.code,'message':'PDF admission preflight failed'}) from None
