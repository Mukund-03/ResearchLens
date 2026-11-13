"""Child-only OS limits, offline parsing and staging lifecycle helpers."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import socket
import sys
import tempfile
from typing import Iterator


def restrict_child(spec: dict) -> None:
    if os.name != 'nt':
        import resource
        limit = spec['memory_mb'] * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit,limit))
        cpu = spec.get('cpu_seconds', spec['timeout'])
        resource.setrlimit(resource.RLIMIT_CPU, (cpu,cpu+1))
        size = spec.get('max_output_bytes',64_000_000)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size,size))
        resource.setrlimit(resource.RLIMIT_CORE, (0,0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256,256))
        if platform.system() == 'Linux':
            libc = ctypes.CDLL(None, use_errno=True)
            # Terminate when the supervisor dies, including worker restarts.
            if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != spec['parent_pid']:
                raise RuntimeError('Parser parent unavailable')
            install_network_filter(libc)
            install_filesystem_filter(libc)
    # Cooperative defense on Windows; native Windows egress needs a host rule.
    def audit(event: str, args: tuple) -> None:
        if event == 'socket.__new__' and args[1] != getattr(socket,'AF_UNIX',-1):
            raise PermissionError('Parser network access disabled')
    sys.addaudithook(audit)


def install_network_filter(libc: ctypes.CDLL) -> None:
    """Unprivileged Linux seccomp: reject creation of all non-Unix sockets.

    No inherited sockets; prevent process creation/escape and inspection or
    signalling of the credential-bearing supervisor. Threads share the child's
    rlimits. Reject x32; fail closed on unsupported architectures/kernel policy.
    """
    arch = platform.machine().lower()
    if arch in ('x86_64','amd64'):
        audit_arch, calls = 0xC000003E, (41,53)
        forbidden=(57,58,59,322,101,310,311,109,112,304,424,272,308,200)
        clone,kill,tgkill=56,62,234
    elif arch in ('aarch64','arm64'):
        audit_arch, calls = 0xC00000B7, (198,199)
        forbidden=(221,281,117,270,271,154,157,265,424,97,268,130)
        clone,kill,tgkill=220,129,131
    else:
        raise RuntimeError('Unsupported parser seccomp architecture')
    class Filter(ctypes.Structure):
        _fields_ = [('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint)]
    class Program(ctypes.Structure):
        _fields_ = [('len',ctypes.c_ushort),('filter',ctypes.POINTER(Filter))]
    # LD arch; JEQ expected; KILL; LD nr; reject x32.
    instructions = [(0x20,0,0,4),(0x15,1,0,audit_arch),(0x06,0,0,0),
        (0x20,0,0,0),(0x45,0,1,0x40000000),(0x06,0,0,0x00050001)]
    for number in forbidden:
        instructions.extend([(0x15,0,1,number),(0x06,0,0,0x00050001)])
    # clone3 returns ENOSYS so libc can fall back to clone for pthreads.
    instructions.extend([(0x15,0,1,435),(0x06,0,0,0x00050026)])
    # Allow only CLONE_THREAD; no forked process can escape the process group or
    # multiply per-process memory/CPU budgets.
    instructions.extend([(0x15,0,4,clone),(0x20,0,0,16),(0x45,1,0,0x10000),
                         (0x06,0,0,0x00050001),(0x06,0,0,0x7FFF0000)])
    for number in (kill,tgkill):
        instructions.extend([(0x15,0,4,number),(0x20,0,0,16),(0x15,1,0,os.getpid()),
                             (0x06,0,0,0x00050001),(0x06,0,0,0x7FFF0000)])
    # Nonmatching branches retain the syscall number in the accumulator.
    instructions.extend([(0x15,1,0,calls[0]),(0x15,0,3,calls[1]),(0x20,0,0,16),
        (0x15,1,0,1),(0x06,0,0,0x00050001),(0x06,0,0,0x7FFF0000)]
    )
    array = (Filter * len(instructions))(*(Filter(*row) for row in instructions))
    program = Program(len(array),array)
    if libc.prctl(38,1,0,0,0) != 0 or libc.prctl(22,2,ctypes.byref(program),0,0) != 0:
        raise RuntimeError('Could not establish parser network isolation')


def install_filesystem_filter(libc: ctypes.CDLL) -> None:
    """Linux Landlock: read runtime/models; write only this staging directory.

    Application .env files and /proc/<parent>/environ are outside the allowlist.
    Landlock is unprivileged and inherited by descendants. Unsupported kernels
    fail closed; Windows requires a separate restricted parser account/container.
    """
    libc.syscall.restype = ctypes.c_long
    abi = libc.syscall(444,0,0,1)
    if abi < 1:
        raise RuntimeError('Parser requires Linux Landlock support')
    rights = (1<<13)-1
    if abi>=2:rights |= 1<<13
    if abi>=3:rights |= 1<<14
    class Ruleset(ctypes.Structure):
        _fields_ = [('handled_access_fs',ctypes.c_uint64)]
    class PathRule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [('allowed_access',ctypes.c_uint64),('parent_fd',ctypes.c_int32)]
    ruleset = Ruleset(rights)
    fd = libc.syscall(444,ctypes.byref(ruleset),ctypes.sizeof(ruleset),0)
    if fd < 0:raise RuntimeError('Parser filesystem isolation unavailable')
    read = 1|4|8
    paths = ['/usr','/lib','/lib64',sys.prefix,sys.base_prefix,str(Path(__file__).resolve().parents[1]),
             os.environ.get('HF_HOME',''),'/etc/ld.so.cache','/etc/ssl/certs','/etc/localtime',
             '/etc/passwd','/proc/cpuinfo','/proc/meminfo','/sys/devices/system/cpu']
    try:
        for name,allowed in [(name,read) for name in paths if name] + [(os.getcwd(),rights),('/dev/null',2|4),('/dev/urandom',4)]:
            path = Path(name)
            if not path.exists():continue
            handle = os.open(path,os.O_PATH|os.O_CLOEXEC)
            try:
                if not path.is_dir():allowed &= 1|2|4|(1<<14)
                rule = PathRule(allowed,handle)
                if libc.syscall(445,fd,1,ctypes.byref(rule),0) != 0:
                    raise RuntimeError('Could not establish parser filesystem rule')
            finally:os.close(handle)
        if libc.syscall(446,fd,0) != 0:
            raise RuntimeError('Could not restrict parser filesystem')
    finally:os.close(fd)


def effective_memory_mb(requested: int) -> int:
    # Leave space for parent/domain data within a Linux cgroup memory ceiling.
    if platform.system() == 'Linux':
        for name in ('/sys/fs/cgroup/memory.max','/sys/fs/cgroup/memory/memory.limit_in_bytes'):
            try:
                value = Path(name).read_text().strip()
                if value != 'max':
                    requested = min(requested,int(value)//(1024*1024)-768)
                    break
            except (OSError, ValueError):
                continue
    if requested < 512:
        raise RuntimeError('Insufficient parser host memory budget')
    return requested


def staging_root(configured: str = '') -> Path:
    root = Path(configured) if configured else Path(tempfile.gettempdir())/'researchlens-parser'
    root.mkdir(parents=True,exist_ok=True)
    return root.resolve()


@contextmanager
def staging_directory(configured: str = '') -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix='job-',dir=staging_root(configured)) as directory:
        path = Path(directory)
        (path/'owner.json').write_text(json.dumps({'pid':os.getpid()}),encoding='utf-8')
        yield path


def process_alive(pid: int) -> bool:
    if os.name == 'nt':
        kernel = ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x100000,False,pid)
        if not handle:
            return ctypes.get_last_error() == 5
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p,ctypes.c_ulong]
        result = kernel.WaitForSingleObject(handle,0)
        kernel.CloseHandle(handle)
        return result == 0x102
    try:
        os.kill(pid,0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def read_staged_asset(directory: Path, name: str, maximum: int) -> bytes:
    """Treat child-created paths as untrusted before reading in the worker."""
    import re
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}\.png',name):
        raise ValueError('Invalid parser asset filename')
    path=directory/name
    if path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()) or path.stat().st_size>maximum:
        raise ValueError('Invalid parser asset boundary')
    return path.read_bytes()


def cleanup_staging(configured: str = '') -> int:
    root = staging_root(configured)
    count = 0
    for path in root.glob('job-*'):
        if path.is_symlink() or not path.is_dir() or not path.resolve().is_relative_to(root):
            continue
        try:
            owner = json.loads((path/'owner.json').read_text(encoding='utf-8'))
            pid = owner.get('pid')
            if type(pid) is int and pid > 0 and not process_alive(pid):
                shutil.rmtree(path)
                count += 1
        except (OSError, ValueError):
            continue
    return count
