"""Dev-tree staging: new builds and data packages reach the dev run folder (out/build/relwithdebinfo) only while
the dev skate3.exe there is closed, so the game can be played while builds run.

  cmake --build out/build/relwithdebinfo
      With SKATE3_DEV_STAGE_DIR set in the dev tree's cache, skate3 (and the files staged beside it) link into
      <stage>/bin and the skate3_dev_deploy target runs 'dev_stage.py deploy-build'.
  python tools/dev_stage.py data <label> -- <command ...> [:: <command ...>]
      Runs data builders (and their tests) against a shadow of the run folder: a scratch tree of symlinks to the
      run folder's files plus every change still queued. Whatever the commands write lands in the shadow; when
      they all succeed, the changed / new / removed files are queued. The tools take their root from
      SKATE3_DEV_ROOT (set to the shadow); a Python-level guard (dev_shadow_site/sitecustomize.py) refuses any
      write into the run folder itself.
  python tools/dev_stage.py check <label> -- <command ...> [:: ...]
      The same shadow run, for tests / CI that should see the queued changes; whatever they write is dropped.
  python tools/dev_stage.py status | apply | watch

Queued changes are placed at once when the dev skate3.exe is not running. Otherwise a hidden background watcher
(pythonw, no window) waits for it to close, places them immediately, and exits. settings.toml is never placed.
Everything lives under the stage folder: bin/, pending/<job>/, shadow-<pid>/, deploy.log.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import filecmp
import json
import msvcrt
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUN = REPO / 'out' / 'build' / 'relwithdebinfo'
STAGE = REPO / 'out' / 'build' / 'relwithdebinfo-stage'
SITE = Path(__file__).resolve().parent / 'dev_shadow_site'
EXE = 'skate3.exe'
BUILD_SKIP_NAMES = {'settings.toml'}
BUILD_SKIP_SUFFIXES = ('.ilk', '.exp', '.lib')
# Build-system and game-written folders at the top of the run folder that the shadow leaves out.
SHADOW_SKIP_DIRS = {'cmakefiles', '_deps', 'rexglue-sdk', 'include', 'title_update_codegen', 'logs', 'cache',
                    'native_render_snapshots', 'native_texture_dumps'}
SHADOW_SKIP_FILES = {'.ninja_deps', '.ninja_log', 'build.ninja', 'cmakecache.txt', 'compile_commands.json'}
LOCK_ERRORS = {5, 32, 33}  # access denied, sharing violation, lock violation

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.WaitForMultipleObjects.argtypes = [wt.DWORD, ctypes.POINTER(wt.HANDLE), wt.BOOL, wt.DWORD]
k32.WaitForMultipleObjects.restype = wt.DWORD
psapi.EnumProcesses.argtypes = [ctypes.POINTER(wt.DWORD), wt.DWORD, ctypes.POINTER(wt.DWORD)]


def log(stage, msg, echo=True):
    if echo and sys.stdout:
        print(msg, flush=True)
    stage.mkdir(parents=True, exist_ok=True)
    with open(stage / 'deploy.log', 'a', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + msg + '\n')


# ---------------------------------------------------------------- the dev game process (by full path)

def dev_games(run):
    """[(pid, handle)] of every running skate3.exe whose image is run/skate3.exe (the release build elsewhere
    is ignored); each handle can be waited on."""
    want = os.path.normcase(os.path.realpath(run / EXE))
    pids = (wt.DWORD * 8192)()
    got = wt.DWORD()
    if not psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got)):
        raise OSError(ctypes.get_last_error(), 'EnumProcesses failed')
    found = []
    for pid in pids[:got.value // 4]:
        if not pid:
            continue
        h = k32.OpenProcess(0x1000 | 0x100000, False, pid)  # QUERY_LIMITED_INFORMATION | SYNCHRONIZE
        if not h:
            continue
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if (k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) and
                os.path.basename(buf.value).lower() == EXE and os.path.normcase(buf.value) == want):
            found.append((pid, h))
        else:
            k32.CloseHandle(h)
    return found


def close_handles(games):
    for _, h in games:
        k32.CloseHandle(h)


def wait_games(games):
    arr = (wt.HANDLE * len(games))(*[h for _, h in games])
    k32.WaitForMultipleObjects(len(games), arr, True, 0xFFFFFFFF)
    close_handles(games)


# ---------------------------------------------------------------- locks (released by the OS if a holder dies)

class Lock:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(path, 'a+b')
        self.held = False

    def try_acquire(self):
        try:
            self.f.seek(0)
            msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            self.held = True
        except OSError:
            pass
        return self.held

    def acquire(self):
        while not self.try_acquire():
            time.sleep(0.2)
        return self

    def release(self):
        if self.held:
            self.f.seek(0)
            msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            self.held = False

    def close(self):
        self.release()
        self.f.close()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.close()


def deploy_lock(stage):
    return Lock(stage / 'deploy.lock')


def shadows_active(stage):
    """True while a data / check run holds its shadow (its links may point into pending/)."""
    d = stage / 'shadows'
    for p in (d.glob('*.lock') if d.is_dir() else []):
        lk = Lock(p)
        free = lk.try_acquire()
        lk.close()
        if not free:
            return True
        p.unlink(missing_ok=True)
    return False


# ---------------------------------------------------------------- queued jobs

def pending_jobs(stage, include_applied=False):
    d = stage / 'pending'
    if not d.is_dir():
        return []
    jobs = []
    for p in d.iterdir():
        if p.is_dir() and not p.name.endswith('.part') and (p / 'job.json').is_file():
            info = json.loads((p / 'job.json').read_text(encoding='utf-8'))
            if include_applied or not info.get('applied'):
                jobs.append((int(p.name.split('-')[0]), p, info))
    return [(p, info) for _, p, info in sorted(jobs, key=lambda j: j[0])]


def pending_index(stage):
    """rel (lower case) -> (rel, path of the queued file, or None when a queued job removes it)."""
    index = {}
    for job, info in pending_jobs(stage):
        for rel in info['changes']:
            index[rel.lower()] = (rel, job / 'files' / rel)
        for rel in info['deletes']:
            index[rel.lower()] = (rel, None)
    return index


def new_job(stage, label):
    d = stage / 'pending'
    d.mkdir(parents=True, exist_ok=True)
    for stale in d.glob('*.part'):  # left by a run that died (the caller holds the deploy lock)
        remove_tree(stale)
    name = f'{time.time_ns()}-{label}'
    part = d / (name + '.part')
    (part / 'files').mkdir(parents=True)
    return part, d / name


def finish_job(stage, part, final, label, changes, deletes):
    info = {'label': label, 'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'changes': changes, 'deletes': deletes}
    (part / 'job.json').write_text(json.dumps(info, indent=1) + '\n', encoding='utf-8')
    if not shadows_active(stage):
        supersede(stage, {r.lower() for r in changes + deletes})
    os.replace(part, final)


def supersede(stage, rels):
    """Drop entries of older queued jobs that the new job replaces (only while no shadow links into them)."""
    for job, info in pending_jobs(stage):
        changes = [r for r in info['changes'] if r.lower() not in rels]
        deletes = [r for r in info['deletes'] if r.lower() not in rels]
        if (changes, deletes) == (info['changes'], info['deletes']):
            continue
        for r in info['changes']:
            if r.lower() in rels:
                (job / 'files' / r).unlink(missing_ok=True)
        if not changes and not deletes:
            remove_tree(job)
        else:
            info.update(changes=changes, deletes=deletes)
            (job / 'job.json').write_text(json.dumps(info, indent=1) + '\n', encoding='utf-8')


def remove_tree(path):
    """Delete a tree without following links and without touching link targets (no chmod through a link)."""
    if not os.path.lexists(path):
        return
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            p = os.path.join(root, name)
            try:
                os.unlink(p)
            except PermissionError:
                if os.path.islink(p):
                    raise
                os.chmod(p, 0o666)
                os.unlink(p)
        for name in dirs:
            p = os.path.join(root, name)
            if not os.path.islink(p):
                os.rmdir(p)
    os.rmdir(path)


def retry(fn, tries=60):
    for i in range(tries):
        try:
            return fn()
        except OSError as e:
            if getattr(e, 'winerror', None) not in LOCK_ERRORS or i == tries - 1:
                raise
            time.sleep(0.5)


def place(src, dst, move):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if move:
        os.replace(src, dst)
    else:
        tmp = dst.with_name(dst.name + '.devstage-new')
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)


def prune_empty(path, run):
    p = path.parent
    while p != run and p.is_dir() and not any(p.iterdir()):
        p.rmdir()
        p = p.parent


def apply_all(stage, run):
    """Place every queued job into the run folder, oldest first (caller holds the deploy lock and has checked
    that the dev game is closed). Returns the number of files placed or removed."""
    move = not shadows_active(stage)
    count = 0
    for job, info in pending_jobs(stage):
        for rel in sorted(info['changes'], key=lambda r: (r.lower() == EXE, r)):  # the exe last
            src = job / 'files' / rel
            if src.exists():
                retry(lambda: place(src, run / rel, move))
                count += 1
        for rel in info['deletes']:
            dst = run / rel
            if dst.is_file():
                retry(lambda: dst.unlink())
                prune_empty(dst, run)
                count += 1
        if move:
            remove_tree(job)
        else:
            info['applied'] = True
            (job / 'job.json').write_text(json.dumps(info, indent=1) + '\n', encoding='utf-8')
    if move:
        for job, _ in pending_jobs(stage, include_applied=True):
            if json.loads((job / 'job.json').read_text(encoding='utf-8')).get('applied'):
                remove_tree(job)
    return count


def queued_files(stage):
    return sum(len(i['changes']) + len(i['deletes']) for _, i in pending_jobs(stage))


def place_or_watch(stage, run):
    """Caller holds the deploy lock: place the queue now, or leave it to the background watcher."""
    if not pending_jobs(stage):
        if not shadows_active(stage):  # jobs placed by copy while a shadow linked into them
            for job, _ in pending_jobs(stage, include_applied=True):
                remove_tree(job)
        return
    games = dev_games(run)
    if not games:
        n = apply_all(stage, run)
        log(stage, f'dev_stage: placed {n} file(s) into {run}')
        return
    pids = ', '.join(str(p) for p, _ in games)
    close_handles(games)
    log(stage, f'dev_stage: the dev skate3.exe is running (PID {pids}): {queued_files(stage)} queued file(s) '
               f'are placed the moment it closes')
    ensure_watcher(stage, run)


def ensure_watcher(stage, run):
    lk = Lock(stage / 'watcher.lock')
    free = lk.try_acquire()
    lk.close()
    if not free:
        pid = (stage / 'watcher.pid').read_text().strip() if (stage / 'watcher.pid').is_file() else '?'
        log(stage, f'dev_stage: a watcher already waits (PID {pid})')
        return
    pyw = Path(sys.executable).with_name('pythonw.exe')
    exe = str(pyw if pyw.is_file() else sys.executable)
    env = {k: v for k, v in os.environ.items()
           if k not in ('SKATE3_DEV_ROOT', 'SKATE3_SHADOW_ROOT', 'SKATE3_LIVE_ROOT', 'PYTHONPATH')}
    cmd = [exe, str(Path(__file__).resolve()), 'watch', '--stage', str(stage), '--run', str(run)]
    flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
              cwd=str(REPO), env=env)
    try:
        proc = subprocess.Popen(cmd, creationflags=flags | 0x01000000, **kw)  # CREATE_BREAKAWAY_FROM_JOB
    except OSError:
        proc = subprocess.Popen(cmd, creationflags=flags, **kw)
    log(stage, f'dev_stage: started the background watcher (PID {proc.pid}; log {stage / "deploy.log"})')


# ---------------------------------------------------------------- commands

def same_file(a, b):
    sa, sb = os.stat(a), os.stat(b)
    if sa.st_size != sb.st_size:
        return False
    return sa.st_mtime_ns == sb.st_mtime_ns or filecmp.cmp(a, b, shallow=False)


def cmd_deploy_build(args):
    stage, run, bin_dir = Path(args.stage), Path(args.run), Path(args.bin)
    with deploy_lock(stage):
        index = pending_index(stage)
        changes = []
        for root, _, files in os.walk(bin_dir):
            for name in files:
                src = Path(root) / name
                rel = src.relative_to(bin_dir).as_posix()
                if rel.lower() in BUILD_SKIP_NAMES or name.lower().endswith(BUILD_SKIP_SUFFIXES):
                    continue
                cur = index[rel.lower()][1] if rel.lower() in index else run / rel
                if cur is not None and cur.is_file() and same_file(src, cur):
                    continue
                changes.append(rel)
        if changes:
            part, final = new_job(stage, 'build')
            for rel in changes:
                dst = part / 'files' / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bin_dir / rel, dst)
            finish_job(stage, part, final, 'build', changes, [])
            log(stage, f'dev_stage: build: {len(changes)} changed file(s): {", ".join(changes[:6])}'
                       f'{" ..." if len(changes) > 6 else ""}')
        else:
            log(stage, 'dev_stage: build: no changed files')
        place_or_watch(stage, run)


def build_shadow(run, shadow, index):
    """Symlink every run-folder file (minus build-system / game-written folders) into shadow, then lay the
    queued jobs over it. Returns {rel lower: (rel, target)}."""
    mapping = {}
    for root, dirs, files in os.walk(run):
        top = Path(root) == run
        if top:
            dirs[:] = [d for d in dirs if d.lower() not in SHADOW_SKIP_DIRS]
            files = [f for f in files if f.lower() not in SHADOW_SKIP_FILES and not f.lower().endswith('.cmake')]
        for name in files:
            rel = (Path(root) / name).relative_to(run).as_posix()
            mapping[rel.lower()] = (rel, os.path.join(root, name))
    for key, (rel, src) in index.items():
        if src is None:
            mapping.pop(key, None)
        else:
            mapping[key] = (rel, str(src))
    for rel, target in mapping.values():
        p = shadow / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, p)
    return mapping


def diff_shadow(shadow, mapping):
    changes, seen = [], set()
    for root, _, files in os.walk(shadow):
        for name in files:
            p = os.path.join(root, name)
            rel = Path(p).relative_to(shadow).as_posix()
            seen.add(rel.lower())
            if os.path.islink(p):
                continue
            old = mapping.get(rel.lower())
            if old and os.path.isfile(old[1]) and filecmp.cmp(p, old[1], shallow=False):
                continue
            changes.append(rel)
    deletes = [rel for key, (rel, _) in mapping.items() if key not in seen]
    return changes, deletes


def cmd_shadow_run(args, commands, queue):
    stage, run = Path(args.stage), Path(args.run)
    live = os.path.normcase(os.path.abspath(run)) + os.sep
    for cmd in commands:
        for a in cmd:
            if (os.path.normcase(os.path.abspath(os.path.join(REPO, a))) + os.sep).startswith(live):
                raise SystemExit(f'dev_stage: {a} is inside the run folder; leave out --root (the shadow root is '
                                 f'given through SKATE3_DEV_ROOT)')
    shadow = stage / f'shadow-{os.getpid()}'
    mine = Lock(stage / 'shadows' / f'{os.getpid()}.lock')
    mine.try_acquire()
    try:
        with deploy_lock(stage):
            for old in stage.glob('shadow-*'):  # left by runs that died
                lk = Lock(stage / 'shadows' / f'{old.name[7:]}.lock')
                free = lk.try_acquire()
                if free or old == shadow:
                    remove_tree(old)
                lk.close()
            mapping = build_shadow(run, shadow, pending_index(stage))
        env = dict(os.environ, SKATE3_DEV_ROOT=str(shadow), SKATE3_SHADOW_ROOT=str(shadow),
                   SKATE3_LIVE_ROOT=str(run))
        env['PYTHONPATH'] = os.pathsep.join([str(SITE)] + ([env['PYTHONPATH']] if env.get('PYTHONPATH') else []))
        log(stage, f'dev_stage: {args.label}: shadow {shadow} ({len(mapping)} files linked)')
        for cmd in commands:
            if cmd[0].lower() in ('python', 'python3', 'py', 'python.exe'):
                cmd = [sys.executable] + cmd[1:]
            rc = subprocess.run(cmd, cwd=str(REPO), env=env).returncode
            if rc:
                log(stage, f'dev_stage: {args.label}: {" ".join(cmd)} failed (exit {rc}); nothing queued')
                return rc
        changes, deletes = diff_shadow(shadow, mapping)
        with deploy_lock(stage):
            if not queue:
                log(stage, f'dev_stage: {args.label}: ok; {len(changes) + len(deletes)} written / removed file(s) '
                           f'dropped (check run)')
            elif changes or deletes:
                part, final = new_job(stage, args.label)
                for rel in changes:
                    dst = part / 'files' / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(shadow / rel, dst)
                remove_tree(shadow)
                mine.close()
                finish_job(stage, part, final, args.label, changes, deletes)
                shown = changes[:4] + [f'-{d}' for d in deletes[:4]]
                log(stage, f'dev_stage: {args.label}: queued {len(changes)} changed / new and {len(deletes)} removed '
                           f'file(s): {", ".join(shown)}{" ..." if len(changes) + len(deletes) > len(shown) else ""}')
            else:
                log(stage, f'dev_stage: {args.label}: no changed files')
            remove_tree(shadow)
            mine.close()
            if queue:
                place_or_watch(stage, run)
        return 0
    finally:
        mine.close()
        if os.path.lexists(shadow):
            remove_tree(shadow)


def cmd_watch(args):
    stage, run = Path(args.stage), Path(args.run)
    me = Lock(stage / 'watcher.lock')
    if not me.try_acquire():
        return
    (stage / 'watcher.pid').write_text(str(os.getpid()))
    log(stage, 'watcher: waiting for the dev skate3.exe to close', echo=False)
    failures = 0
    while True:
        games = dev_games(run)
        if games:
            wait_games(games)
            continue
        with deploy_lock(stage):
            games = dev_games(run)
            if games:  # started again before the queue was placed
                close_handles(games)
                continue
            try:
                n = apply_all(stage, run)
                failures = 0
                log(stage, f'watcher: the dev skate3.exe closed; placed {n} file(s)', echo=False)
            except OSError as e:
                failures += 1
                log(stage, f'watcher: placing failed ({e}); attempt {failures}', echo=False)
                if failures >= 10:
                    log(stage, 'watcher: giving up; run "python tools/dev_stage.py apply"', echo=False)
                    (stage / 'watcher.pid').unlink(missing_ok=True)
                    me.close()
                    return
            if not pending_jobs(stage):
                (stage / 'watcher.pid').unlink(missing_ok=True)
                me.close()  # released while the deploy lock is held: a new job either sees it gone or is placed
                return
        time.sleep(2)


def cmd_apply(args):
    stage, run = Path(args.stage), Path(args.run)
    with deploy_lock(stage):
        place_or_watch(stage, run)
        if not pending_jobs(stage):
            print('dev_stage: nothing queued')


def cmd_status(args):
    stage, run = Path(args.stage), Path(args.run)
    games = dev_games(run)
    print(f'dev skate3.exe: {"running, PID " + ", ".join(str(p) for p, _ in games) if games else "not running"}')
    close_handles(games)
    lk = Lock(stage / 'watcher.lock')
    free = lk.try_acquire()
    lk.close()
    pid = (stage / 'watcher.pid').read_text().strip() if (stage / 'watcher.pid').is_file() else '?'
    print(f'watcher: {"none" if free else "waiting, PID " + pid}')
    jobs = pending_jobs(stage)
    print(f'queued: {len(jobs)} job(s)' + ''.join(
        f'\n  {i["created"]} {i["label"]}: {len(i["changes"])} changed, {len(i["deletes"])} removed'
        for _, i in jobs))
    if (stage / 'deploy.log').is_file():
        tail = (stage / 'deploy.log').read_text(encoding='utf-8').splitlines()[-6:]
        print('log:\n  ' + '\n  '.join(tail))


def main():
    argv = sys.argv[1:]
    commands = []
    if '--' in argv:
        rest = argv[argv.index('--') + 1:]
        argv = argv[:argv.index('--')]
        cur = []
        for a in rest:
            if a == '::':
                commands.append(cur)
                cur = []
            else:
                cur.append(a)
        commands.append(cur)
        commands = [c for c in commands if c]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('action', choices=['deploy-build', 'data', 'check', 'watch', 'apply', 'status'])
    ap.add_argument('label', nargs='?', default='data')
    ap.add_argument('--stage', default=str(STAGE))
    ap.add_argument('--run', default=str(RUN))
    ap.add_argument('--bin')
    args = ap.parse_args(argv)
    if args.action == 'deploy-build':
        if not args.bin:
            ap.error('deploy-build needs --bin')
        return cmd_deploy_build(args)
    if args.action in ('data', 'check'):
        if not commands:
            ap.error('give the commands after --')
        if not args.label.replace('_', '').replace('-', '').isalnum():
            ap.error('label: letters, digits, - and _ only')
        return cmd_shadow_run(args, commands, queue=args.action == 'data')
    return {'watch': cmd_watch, 'apply': cmd_apply, 'status': cmd_status}[args.action](args)


if __name__ == '__main__':
    sys.exit(main() or 0)
