"""The programs a check starts stop with the check (W901), and a dead check's are stopped by the next one (W908).

Every xppautX or helper program a check starts goes through launch(): it runs as the leader of its own process group (on
Windows a new process group, stopped with its tree by taskkill), and the check records it in a file of its own in the
temp folder, xppcheck-run-<pid>.json. Every exit of the check stops what it still runs and removes that file: the end of
the script (atexit), an exception, SIGINT (Python's KeyboardInterrupt, which ends in atexit), SIGTERM and SIGHUP (each a
SystemExit of 128 + the signal, so the check's own finally blocks and atexit cleanups run too, its scratch folders'
removal among them). A SIGKILL cannot be caught: the next check to start calls clean_stale(), which stops what a dead
check recorded, each process verified before its group is killed. Nothing is ever stopped by name.

The record is the one contract between the Python checks and tools/cdp.mjs (the browser checks), so both sweep each
other's dead runs (W908):

    {"owner": <the check's PID>, "folders": [<scratch folders>], "groups": [{"pid": ..., "name": ..., "marker": ...}]}

name is the program's file name (what Windows' tasklist shows); marker is a string its command line holds (the program's
name by default, Chrome's profile argument for cdp.mjs). A folder is removed by the sweep only when it sits directly in the
temp folder and its name starts with one of SCRATCH_PREFIXES. The Python side runs the sweep; cdp.mjs runs it through
`checkrun.py --clean-stale` at its own start.

    proc = checkrun.launch([binary, '--server', model], cwd=run, stdin=PIPE, ...)   # a subprocess.Popen
    checkrun.stop(proc)                                                              # kill its group, wait, forget
    checkrun.launch(['taskset', '-c', '2', binary, ...], program='xppautX')           # a launcher that execs the program
"""
import atexit, collections, json, os, shutil, signal, subprocess, sys, tempfile, threading

RECORD_PREFIX = 'xppcheck-run-'
RECORD_DIR = tempfile.gettempdir()  # a test points this elsewhere
RECORD_LIMIT = 64 * 1024  # bytes read from a record: a record is a few lines, anything bigger is not one of ours
SCRATCH_PREFIXES = ('xppweb2-profile-',)  # the Chrome profile folders web2check makes (cdp.mjs): the only folders a sweep removes
WINDOWS = sys.platform == 'win32'
STOP_SIGNALS = [getattr(signal, name) for name in ('SIGTERM', 'SIGHUP') if hasattr(signal, name)]  # SIGINT is KeyboardInterrupt already

Started = collections.namedtuple('Started', 'proc name marker')  # a program this check started: its Popen and what its record says
owned = []  # Started: the programs this check started and has not stopped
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


def is_program(pid, name, marker):
    """True when pid still runs the program a record names: on Windows its image name is name (tasklist), elsewhere its
    command line holds marker. A PID reused by another program is not ours to stop."""
    if WINDOWS:
        out = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/FO', 'CSV', '/NH'], capture_output=True, text=True).stdout
        return str(pid) in out and name.lower() in out.lower()
    line = command_line(pid)
    return line is not None and marker.lower() in line.lower()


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
    body = json.dumps({'owner': os.getpid(), 'folders': [],
                       'groups': [{'pid': s.proc.pid, 'name': s.name, 'marker': s.marker} for s in owned]}) + '\n'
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


def launch(argv, program=None, **kwargs):
    """subprocess.Popen(argv, **kwargs) as the leader of its own process group, recorded until stop(). program is the
    name of the program that runs (default: argv[0]'s file name), for a launcher that execs another, such as taskset"""
    _install()
    if WINDOWS:
        kwargs['creationflags'] = kwargs.get('creationflags', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    else:
        kwargs.setdefault('start_new_session', True)
    proc = subprocess.Popen(argv, **kwargs)
    name = program or os.path.basename(argv[0])
    with record_lock:
        owned.append(Started(proc, name, name))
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
        owned[:] = [s for s in owned if s.proc is not proc]
        save()


def cleanup():
    """stops every program this check started and removes its record (atexit, the signal handler; idempotent)"""
    for s in list(owned):
        stop(s.proc)
    with record_lock:
        save()
    for path in folders:
        shutil.rmtree(path, ignore_errors=True)
    folders.clear()


def _on_signal(sig, frame):
    cleanup()
    raise SystemExit(128 + sig)  # the shell's status for a signal; finally blocks and atexit run, unlike the default action


def _named(value):
    return isinstance(value, str) and value != ''


def read_record(path):
    """(owner, groups, folders) of a record, groups as (pid, name, marker), or None when the file is not a record of ours"""
    try:
        with open(path, 'rb') as f:
            data = json.loads(f.read(RECORD_LIMIT).decode('utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get('owner'), int):
        return None
    entries = data.get('groups') if isinstance(data.get('groups'), list) else []
    groups = [(g['pid'], g['name'], g['marker']) for g in entries
              if isinstance(g, dict) and isinstance(g.get('pid'), int) and g['pid'] > 0
              and _named(g.get('name')) and _named(g.get('marker'))]
    listed = data.get('folders') if isinstance(data.get('folders'), list) else []
    return data['owner'], groups, [f for f in listed if _named(f)]


def remove_scratch(path):
    """removes a recorded scratch folder: only one directly in the temp folder with a SCRATCH_PREFIXES name, never through a
    link. Anything else is not ours to remove. True when nothing of it is left."""
    if os.path.dirname(os.path.abspath(path)) != os.path.abspath(RECORD_DIR) or not os.path.basename(path).startswith(SCRATCH_PREFIXES):
        return True
    if os.path.islink(path):
        os.unlink(path)
    else:
        shutil.rmtree(path, ignore_errors=True)
    return not os.path.lexists(path)


def clean_stale():
    """stops what dead checks recorded (cdp.mjs's runs too): each recorded program that still is the program it names is
    killed with its group, each recorded scratch folder goes, then the record. A record whose check still runs is left
    alone (side-by-side checks), and so is a record whose folder is still locked (the next sweep retries it)."""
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
        owner, groups, scratch = rec
        if owner == os.getpid() or command_line(owner) is not None:
            continue
        for pid, program, marker in groups:
            if is_program(pid, program, marker):
                kill_group(pid)
        if all([remove_scratch(f) for f in scratch]):  # a list: every folder is tried, not the first one only
            try:
                os.unlink(path)
            except OSError:
                pass


if __name__ == '__main__':
    if sys.argv[1:] != ['--clean-stale']:
        sys.exit('usage: checkrun.py --clean-stale   (the sweep of dead checks\' programs, run by tools/cdp.mjs)')
    clean_stale()
