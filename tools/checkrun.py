"""The programs a check starts stop with the check (W901).

Every xppautX a Python check starts goes through launch(): it runs as the leader of its own process group (on Windows
a new process group, stopped with its tree by taskkill), and the run records it in a file of its own in the temp
folder, xppcheck-run-<pid>.json. Every exit of the check stops what it still runs and removes that file: the end of
the script (atexit), an exception, SIGINT (Python's KeyboardInterrupt, which ends in atexit), SIGTERM and SIGHUP
(each a SystemExit of 128 + the signal, so the check's own finally blocks and atexit cleanups run too, its scratch
folders' removal among them). A SIGKILL cannot be caught: the next check to start calls clean_stale(), which stops what a dead
check recorded, each process verified as the program it names (its command line still names it: PID reuse) before
its group is killed. Nothing is ever stopped by name.

    proc = checkrun.launch([binary, '--server', model], cwd=run, stdin=PIPE, ...)   # a subprocess.Popen
    checkrun.stop(proc)                                                              # kill its group, wait, forget
"""
import atexit, json, os, shutil, signal, subprocess, sys, tempfile, threading

RECORD_PREFIX = 'xppcheck-run-'
RECORD_DIR = tempfile.gettempdir()  # a test points this elsewhere
RECORD_LIMIT = 64 * 1024  # bytes read from a record: a record is a few lines, anything bigger is not one of ours
WINDOWS = sys.platform == 'win32'
STOP_SIGNALS = [getattr(signal, name) for name in ('SIGTERM', 'SIGHUP') if hasattr(signal, name)]  # SIGINT is KeyboardInterrupt already

owned = []  # Popen objects this check started and has not stopped
folders = []  # scratch folders the check made that go with it (own_folder)
hooked = False
swept = False
record_lock = threading.RLock()  # a check's threads launch and stop side by side (autoxcompare's pool): one record update at a time


def record_path():
    return os.path.join(RECORD_DIR, '%s%d.json' % (RECORD_PREFIX, os.getpid()))


def command_line(pid):
    """the command line of a running process (its image name on Windows), '' for a zombie, None when it is not running"""
    if WINDOWS:
        out = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/FO', 'CSV', '/NH'], capture_output=True, text=True).stdout
        return out if str(pid) in out else None
    if sys.platform.startswith('linux') and os.path.isdir('/proc'):
        try:
            with open('/proc/%d/cmdline' % pid, 'rb') as f:
                return f.read().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
        except OSError:
            return None
    r = subprocess.run(['ps', '-o', 'command=', '-p', str(pid)], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def names_program(pid, name):
    """True when pid is running a program that names name: a PID reused by another program is not ours to stop"""
    line = command_line(pid)
    return line is not None and name.lower() in line.lower()


def kill_group(pid):
    """stops a process group by its leader's PID (its tree on Windows); a group already gone is no error"""
    if WINDOWS:
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(pid)], capture_output=True)
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def save():
    """the record of this check's running programs: the one file, written whole, never through a link"""
    path = record_path()
    try:
        os.unlink(path)  # a planted file or link at our name goes, so the write below cannot follow it
    except FileNotFoundError:
        pass
    if not owned:
        return
    body = json.dumps({'owner': os.getpid(),
                       'groups': [{'pid': p.pid, 'name': os.path.basename(p.args[0])} for p in owned]}) + '\n'
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(body)


def _install():
    """once per check: the exit hooks, and the sweep of what a dead check left"""
    global hooked, swept
    if not hooked:
        hooked = True
        atexit.register(cleanup)
        if threading.current_thread() is threading.main_thread():  # signal handlers are set from the main thread only
            for sig in STOP_SIGNALS:
                signal.signal(sig, _on_signal)
    if not swept:
        swept = True
        clean_stale()


def own_folder(path):
    """a scratch folder this check made: removed by cleanup(), after the programs it started are stopped"""
    _install()
    folders.append(path)


def launch(argv, **kwargs):
    """subprocess.Popen(argv, **kwargs) as the leader of its own process group, recorded until stop()"""
    _install()
    if WINDOWS:
        kwargs['creationflags'] = kwargs.get('creationflags', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    else:
        kwargs.setdefault('start_new_session', True)
    proc = subprocess.Popen(argv, **kwargs)
    with record_lock:
        owned.append(proc)
        save()
    return proc


def stop(proc):
    """kills proc and its group if it still runs, waits for it, and forgets it; a process that already ended is only forgotten"""
    if proc.poll() is None:
        kill_group(proc.pid)
    proc.wait()
    if proc.stdin is not None:  # a write still buffered for the killed program is dropped here, not at exit
        try:
            proc.stdin.close()
        except OSError:
            pass
    with record_lock:
        if proc in owned:
            owned.remove(proc)
        save()


def cleanup():
    """stops every program this check started and removes its record (atexit, the signal handler; idempotent)"""
    for proc in list(owned):
        stop(proc)
    with record_lock:
        save()
    for path in folders:
        shutil.rmtree(path, ignore_errors=True)
    folders.clear()


def _on_signal(sig, frame):
    cleanup()
    raise SystemExit(128 + sig)  # the shell's status for a signal; finally blocks and atexit run, unlike the default action


def read_record(path):
    """the record's owner and groups, or None when the file is not a record of ours"""
    try:
        with open(path, 'rb') as f:
            data = json.loads(f.read(RECORD_LIMIT).decode('utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get('owner'), int):
        return None
    entries = data.get('groups')
    if not isinstance(entries, list):
        entries = []
    groups = [(g['pid'], g['name']) for g in entries
              if isinstance(g, dict) and isinstance(g.get('pid'), int) and g['pid'] > 0 and isinstance(g.get('name'), str)]
    return data['owner'], groups


def clean_stale():
    """stops what a dead check recorded: each recorded program that still names its program is killed with its group,
    then the record goes. A record whose check still runs is left alone (side-by-side checks)."""
    try:
        names = os.listdir(RECORD_DIR)
    except OSError:
        return
    for name in names:
        if not (name.startswith(RECORD_PREFIX) and name.endswith('.json')):
            continue
        path = os.path.join(RECORD_DIR, name)
        rec = read_record(path)
        if rec is None:
            continue
        owner, groups = rec
        if owner == os.getpid() or command_line(owner) is not None:
            continue
        for pid, program in groups:
            if names_program(pid, program):
                kill_group(pid)
        try:
            os.unlink(path)
        except OSError:
            pass
