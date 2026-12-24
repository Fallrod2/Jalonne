"""Reproducible, local-only Linux benchmark. Run with python3 tests/benchmark.py."""
import os
import shutil
import statistics
import subprocess as sp
import tempfile
import time
from pathlib import Path


def run(*args):
    sp.run(args, cwd=work, env=env, stdout=sp.PIPE, check=True, timeout=30)


def bench(label, code, *args):
    samples = []
    for i in range(33):
        start = time.perf_counter_ns()
        pid = os.posix_spawn(str(binary), [str(binary), *args], env,
                             file_actions=[(os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0)])
        _, status = os.waitpid(pid, 0)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        if os.waitstatus_to_exitcode(status) != code:
            raise RuntimeError((label, status))
        if i >= 3:
            samples.append(elapsed)
    print(label, round(statistics.median(samples), 2), round(sorted(samples)[28], 2))


def memory(*args):
    # Sample the CLI after exec, excluding both Python and Git children.
    peak = 0
    with sp.Popen([binary, *args], env=env, stdout=sp.DEVNULL) as proc:
        status = Path(f"/proc/{proc.pid}/status")
        while proc.poll() is None:
            try:
                for line in status.read_text().splitlines():
                    if line.startswith("VmHWM:"):
                        peak = max(peak, int(line.split()[1]))
            except (FileNotFoundError, ProcessLookupError):
                break
            time.sleep(0.001)
        if proc.wait() or not peak:
            raise RuntimeError("RSS sampling failed")
    print("sampled Jalonne peak KiB", peak)


src = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='jarvis-bench-') as name:
    work = Path(name).resolve()
    binary = work / 'j'
    env = dict(PATH=os.environ['PATH'], HOME=name, LC_ALL='C', GIT_ALLOW_PROTOCOL='file',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    shutil.copytree(src / 'src', work / 'src')
    shutil.copy(src / 'Makefile', work)
    shutil.copy(src / 'VERSION', work)
    builds = []
    for _ in range(5):
        run('make', 'clean')
        start = time.perf_counter_ns()
        run('make', '-j1', 'j')
        builds.append((time.perf_counter_ns() - start) / 1e6)
    print('build median ms', statistics.median(builds), 'bytes', binary.stat().st_size)
    print('case median_ms p95_ms')
    os.chdir(work)
    bench('help', 0, '--help')
    for n in (10, 1000, 10000):
        work = binary.parent / str(n)
        work.mkdir()
        os.chdir(work)
        run('git', 'init', '-b', 'main')
        for k in range(n):
            Path(str(k)).write_bytes(b'x' * 128)
        run('git', 'add', '.')
        run('git', '-c', 'user.name=Fixture', '-c', 'user.email=a@example.invalid',
            'commit', '-m', 'fixture')
        remote = work.with_suffix('.git')
        run('git', 'clone', '--bare', '.', remote)
        run('git', 'remote', 'add', 'origin', remote)
        run('git', 'remote', 'add', 'missing', work.parent / 'absent.git')
        receipt = ('receipt', '--json')
        bench(f'{n}-clean', 0, *receipt)
        memory(*receipt)
        bench(f'{n}-offline', 2, *receipt, '--offline')
        bench(f'{n}-missing', 2, *receipt, '--remote', 'missing')
        # One otherwise clean paused project, including its final recheck.
        run('git', 'fetch', 'origin')
        run('git', 'branch', '--set-upstream-to=origin/main')
        run(binary, 'pause')
        bench(f'{n}-sweep', 0, 'sweep', '--json')
        run(binary, 'forget', '--all')
        Path('0').write_text('changed')
        Path('extra').touch()
        bench(f'{n}-dirty', 1, *receipt)
    os.chdir(src)
