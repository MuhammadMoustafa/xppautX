#!/usr/bin/env python3
"""Drive xppautX --server through the JSON protocol and check what comes back.

usage: tools/servercheck.py [--server ./xppautX] [--ode examples/ode/lecar.odex] [-v]

Plays a fixed session (integrate, change a parameter, answer a menu, a
string prompt and a form, find an equilibrium, open a second plot window)
and prints PASS/FAIL per step. No display needed; runs in a few seconds.
"""
import argparse, base64, cmath, copy, csv, glob, hashlib, io, json, math, os, re, shutil, struct, subprocess, sys, tempfile, threading, time, queue, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xppclient import wait_until, scratch_dirs, FollowOneBranch, versioned, versioned_anix, copy_model, staged_model_names, CONFIG_ROOT, Server, Checker, recording_text, read_recx, make_recording, replay_recording, run_commands, file_bytes, LogLines, SeriesMirror, drain_stderr, is_ask, placed, whole_series, save_permission, ALL_EVENTS
import autoxcompare
import checkrun  # every xppautX a check starts stops with it, a signal included (W901)

ap = argparse.ArgumentParser()
ap.add_argument('--server', default='./xppautX')
ap.add_argument('--ode', default='examples/ode/lecar.odex')
ap.add_argument('-v', action='store_true')
ap.add_argument('--only', default='', help='run only these sections, comma-separated (registry, data, stops); the rest needs the whole run')
ap.add_argument('--update-registry-docs', action='store_true', help='regenerate the registry section of docs/protocol.md')
args = ap.parse_args()
# XPP_CHECK_SLOW=F multiplies every wait by F (tools/xppclient.py)
SLOW = float(os.environ.get('XPP_CHECK_SLOW', '1'))
MAX_VALUE_UNDO = 100  # core/value_undo.h

def P(*cmds):
    """W775: keymap.set's pins, one pin of one step for each command value, named as it is"""
    return {'pinned': list(cmds), 'steps': {c: [c] for c in cmds}}


def PINS(*cmds):
    """the pins of the keymap object that P(*cmds) makes"""
    return [{'name': c, 'steps': [c]} for c in cmds]


def _reject_non_finite(text):
    """json.loads' parse_constant: NaN/Infinity/-Infinity are not valid
    JSON (W35a, json_number.h); a strict parse must fail on them instead
    of silently making a Python float, so a "-nan" that leaks past the
    core's writer fails this check instead of round-tripping."""
    raise ValueError('non-finite JSON constant: %s' % text)

def check_logging():
    """core/xpp_log.h: --silent is quiet by default, --verbose shows the
    banner/parser stats, and a real parse error still reaches stderr even
    at the default (quiet) level. Uses --silent so this needs no JSON
    conversation; see CLAUDE.md "Logging"."""
    run_dir = tempfile.mkdtemp(prefix='xppquiet')
    try:
        copy_model(args.ode, run_dir)
        odename = os.path.basename(args.ode)

        p = subprocess.run([os.path.abspath(args.server), odename, '--silent'],
                            cwd=run_dir, capture_output=True, text=True, timeout=30 * SLOW)
        check('log: --silent is quiet by default', p.stderr.strip() == '', repr(p.stderr[:300]))

        p = subprocess.run([os.path.abspath(args.server), '--verbose', odename, '--silent'],
                            cwd=run_dir, capture_output=True, text=True, timeout=30 * SLOW)
        check('log: --verbose shows the banner and parser stats',
              'Copyright' in p.stderr and 'nvar=' in p.stderr, repr(p.stderr[:300]))

        bad_dir = tempfile.mkdtemp(prefix='xppbadode')
        try:
            bad_ode = os.path.join(bad_dir, 'bad.ode')
            with open(bad_ode, 'w') as f:
                f.write("x'=(1+2\ndone\n")
            p = subprocess.run([os.path.abspath(args.server), 'bad.ode', '--silent'],
                                cwd=bad_dir, capture_output=True, text=True, timeout=30 * SLOW)
            check('log: a syntax error still reaches stderr at the default level',
                  p.stderr.strip() != '', repr(p.stderr[:300]))
        finally:
            shutil.rmtree(bad_dir, ignore_errors=True)
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


# the values files and the data a command names, as the registry names them
WHAT_TARGET = {'table': 'table', 'plot': 'plot_curves', 'output': 'output'}


def xppaut_par(pars):
    """XPPAUT's .par text for the (name, value) pairs: the count, a "value  name" line each, then its trailer.
    XPPAUT wrote these files and nothing of ours writes them (W321), so a check makes its own."""
    return '%d   Number params\n' % len(pars) + ''.join('%r  %s\n' % (value, name) for name, value in pars) \
        + '\n\nFile:model.odex\nWed Jun 30 21:49:08 1993\n'


def xppaut_ic(ics):
    """XPPAUT's .ic text for the (name, value) pairs: the values alone, one per line"""
    return ''.join('%r\n' % value for _, value in ics)


def launch_server(extra_env=None, ode=None, log=None, extra_args=None, no_model=False, server=None, prepare=None):
    """Start one xppautX --server instance in its own scratch directory and
    return (proc, run_dir, send, collect, events) -- send/collect work just
    like the module-level ones below but are bound to this instance, so a
    second, differently-configured server (e.g. a bad HOME, another model)
    can be driven the same way without disturbing the main session. With
    `log` (a list), the server's stderr lines are appended to it. With
    `no_model` the program starts with no file (the start screen, W232). `server` is another
    copy of the program to run (W233: the bundled examples are found beside the executable). `prepare(run_dir)` runs
    once the model is copied and before the program starts (W791: a model folder's .xppautx)."""
    ode = ode or args.ode
    run_dir = tempfile.mkdtemp(prefix='xppserver')
    checkrun.own_folder(run_dir)
    copy_model(ode, run_dir)
    if prepare:
        prepare(run_dir)
    env = None
    if extra_env is not None:
        env = dict(os.environ)
        env.update(extra_env)
    # encoding='utf-8' explicitly (docs/protocol.md: the protocol is UTF-8):
    # text=True alone decodes with locale.getpreferredencoding(), which on a
    # Windows box without the UTF-8 system locale is the ANSI code page
    # (cp1252 here), mojibake-ing a non-ASCII name on this side even though
    # the wire bytes and xppautX itself (card W35b) are correct UTF-8.
    proc = checkrun.launch([os.path.abspath(server or args.server), '--server'] + ([] if no_model else [os.path.basename(ode)]) + (extra_args or []), cwd=run_dir,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding='utf-8', bufsize=1, env=env)
    proc.run_dir = run_dir  # where its model is: autoX's scratch is in its .xppautx/tmp (W791)
    events = queue.Queue()
    mirror = SeriesMirror()

    def reader():
        for l in proc.stdout:
            try:
                ev = json.loads(l, parse_constant=_reject_non_finite)
                mirror.feed(ev)
                events.put(ev)
            except ValueError:
                print('BAD LINE: %r' % l[:300])
                events.put({'ev': 'bad'})

    threading.Thread(target=reader, daemon=True).start()
    drain_stderr(proc, (lambda l: log.append(l.rstrip('\n'))) if log is not None else None)

    follow = FollowOneBranch()

    def send(**cmd):
        follow.apply(cmd)
        save_permission(cmd)
        if args.v:
            print('  >', json.dumps(cmd))
        proc.stdin.write(json.dumps(cmd) + '\n')
        proc.stdin.flush()

    def collect(until, timeout=10 * SLOW):
        """events up to and including the first one for which until(ev) is true"""
        got = []
        while True:
            try:
                ev = events.get(timeout=timeout)
            except queue.Empty:
                return got, None
            if args.v:
                s = json.dumps(ev)
                print('  <', s[:160] + ('...' if len(s) > 160 else ''))
            got.append(ev)
            if until(ev):
                return got, ev

    return proc, run_dir, send, collect, events


check = Checker()


def check_diagram_subscription():
    """W439: delivery is presentation only; resubscribe recovers every point."""
    d = copy.deepcopy(autoxcompare.read_description(autoxcompare.BASE / 'tstauto_simplefold.json'))
    d['runs'][0]['autox']['limits.steps'] = 5
    with_events = autoxcompare.compute(args.server, d, 1)[0]
    without_events = autoxcompare.compute(args.server, d, 1, diagram_data=False)[0]
    check('data.diagram: opt-out keeps every saved number', with_events == without_events)
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        autoxcompare.open_autox(s)
        autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info'], diagram=False))
        autoxcompare.completed(s, dict(cmd='initial_conditions.set', values=dict(d.get('initial_conditions', {}))))
        events = autoxcompare.execute_run(s, d['runs'][0], autoxcompare.Diagram(), {}, diagram_data=False)
        check('data.diagram: opt-out emits no diagram events', not any(e.get('ev') == 'autox.diagram' for e in events))
        before = autoxcompare.session_diagram(s)
        events = autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info'], diagram=True))
        check('data.diagram: resubscribe replays the existing points',
              any(e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for e in events))
        check('data.diagram: resubscribe keeps every saved number', before == autoxcompare.session_diagram(s))
        s.send(cmd='events.subscribe', events=[], diagram='invalid')
        events, end = s.collect(autoxcompare.is_done)
        errors = [e for e in events if e.get('error')]
        check('data.diagram: invalid choice has one placed command error',
              end is not None and len(errors) == 1 and errors[0].get('file') and errors[0].get('line'), str(events))
    finally:
        s.close()


def stop_server(p, r, snd):
    if p.poll() is None:  # a program a signal already stopped (checkrun, W901) takes no quit
        snd(cmd='session.quit', save=False)
    try:
        p.wait(timeout=5 * SLOW)
    except subprocess.TimeoutExpired:
        p.kill()
    shutil.rmtree(r, ignore_errors=True)


# W480 "every stop says why" (docs/studies/w480-stops.md; card W486). One small model per stop in
# tools/models/stops/, run through --server, and through --silent where the stop has an exit code.
# A case names the parts its message must have (regular expressions, never the exact wording), the
# model line of the equation the error must name, and parts the message must not have. A case whose
# fixing card has not landed is KNOWN while a part is missing; it FAILs once every part holds, so the
# card that fixes it moves it out of this table. A case that would hang today is not started. Each run
# waits for done, never for time.
def stops_done(e):
    return e.get('ev') == 'done'


STOPS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'stops')
STOPS_KNOWN = {}  # case id -> (card that fixes it, reason it is not started or None)
STOPS_RUN = {'cmd': 'run.initial'}
STOPS_RANGE_A = {'cmd': 'run.range', 'variable': 'a', 'steps': 2, 'start': 1, 'end': 3}  # Range over a, 1 to 3 (the three runs a = 1, 2, 3)
STOPS_CASES = [
    # says: the message's parts; at: the equation the error names; forbids: parts it must not have
    dict(id='section_crossing', model='section', command=STOPS_RUN, at=None, bottom=True,
         says=[r'Stopped at the section crossing t = (0\.99|1)', r'poincare_stop = true']),
    dict(id='section_no_crossing', model='section_no_crossing', command=STOPS_RUN, at=None, bottom=True,
         says=[r'No crossing found', r'poincare\.variable', r'poincare\.plane = 10', r'0, 2', r'integrate longer']),
    dict(id='monte_carlo', model='monte_carlo', command=dict(cmd='equilibrium.search', guesses=4, tolerance=0.001, append=False, shoot=False, bounds={'x': [-1, 1]}), replies=[], at=None, bottom=True,
         says=[r'Monte Carlo: 0 of 4 guesses converged to 0 distinct equilibria', r'newton\.max_iterations', r'newton\.tolerance']),
    dict(id='monte_carlo_manifold', model='manifold', command=dict(cmd='equilibrium.search', guesses=4, tolerance=0.001, append=False, shoot=False, bounds={'x': [0, 0], 'y': [0, 0]}), replies=[], at='newton.tolerance: 1e-200', bottom=True,
         says=[r'No eigenvector', r'singular', r'newton.tolerance = 1e-200',
               r'Monte Carlo: 4 of 4 guesses converged to 1 distinct equilibria']),
    dict(id='nan', model='nan_sqrt', command=STOPS_RUN, at="x' = sqrt",
         says=[r'X is NaN', r't ?= ?']),
    dict(id='qualrk_bound', model='blowup_qualrk', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'X out of bounds', r'state_limit ?= ?1000\b', r't ?= ?1\b']),
    dict(id='dopri5_bound', model='blowup_dopri5', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'X reaches state_limit ?= ?100\b', r't ?= ?0\.9']),
    dict(id='rk4_bound', model='bound_rk4', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'X out of bounds', r'state_limit ?= ?100\b', r't ?= ?1']),
    dict(id='min_step', model='min_step', command=STOPS_RUN, at='method: gear',
         says=[r'\b[Dd]t\b', r'0\.01', r'min_step', r'0\.1'],
         silent=dict(says=[r'min_step'], forbids=[r'will write anyway'])),
    dict(id='gear', model='blowup_gear', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'\bGear\b', r'integration\.step\.min', r't ?= ?0\.9'],
         silent=dict(says=[r'\bGear\b', r'integration\.step\.min', r't ?= ?0\.9'], forbids=[r'will write anyway'])),
    dict(id='backward_euler', model='blowup_backward_euler', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'Backward Euler', r'integration\.euler\.iterations ?= ?10\b', r'integration\.euler\.tolerance', r't ?= ?0\.(9|89)']),
    dict(id='cvode', model='blowup_cvode', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'CVode', r't ?= ?0\.9', r'tolerance'], forbids=[r'oh well', r'\?\?\?', r'Hmmm']),
    dict(id='rosenbrock', model='blowup_rosenbrock', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'Rosenbrock', r't ?= ?']),
    dict(id='delay', model='delay', command=STOPS_RUN, at="x' = -delay",
         says=[r'tau ?= ?2\b', r'\bdelay\b', r't ?= ?']),
    dict(id='qualrk_min_step', model='unbounded_qualrk', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'QualRK', r'integration\.step\.min ?= ?1e-12', r't ?= ?1\.0']),
    dict(id='stiff_min_step', model='unbounded_stiff', command=STOPS_RUN, at="x' = a*x^2",
         says=[r'\bStiff\b', r'integration\.step\.min ?= ?1e-12', r't ?= ?(0\.9|1\.0)']),
    dict(id='stiff_singular', model='stiff_singular', command=STOPS_RUN, at="x' = 2*x",
         says=[r'\bStiff\b', r'singular', r't ?= ?0\b', r'dt ?= ?1\b', r'integration\.jacobian\.kind ?= ?exact'],
         silent=dict(says=[r'\bStiff\b', r'singular', r't ?= ?0\b'], forbids=[])),
    dict(id='dopri5_rounding', model='unbounded_dopri5', command=STOPS_RUN, at=None,
         says=[r'DoPri5', r'rounding limit', r't ?= ?(0\.9|1\.0)', r'relative_tolerance'],
         silent=dict(says=[r'DoPri5', r'rounding limit'], forbids=[r'Exit of dopri5'])),
    dict(id='dae_no_root', model='dae_no_root', command=STOPS_RUN, at='0 = y^2+1',
         says=[r'algebraic equations', r't ?= ?0\b', r'newton\.max_iterations ?= ?100\b', r'newton\.tolerance']),
    dict(id='event_halt', model='event_halt', command=STOPS_RUN, at=None, bottom=True,
         says=[r'Stopped at t ?= ?3:', r'global event \\"x-3\\"', r'arret', r'model line 6']),
    dict(id='store_from_past_end', model='store_from_past_end', command=STOPS_RUN, at='store_from: 20',
         says=[r'store_from ?= ?20\b', r'starts at t ?= ?0\b', r'ends at t ?= ?10\b']),
    dict(id='store_from_backward', model='store_from_backward', command=STOPS_RUN, at='store_from: -20',
         says=[r'store_from ?= ?-20\b', r'starts at t ?= ?0\b', r'ends at t ?= ?-10\b']),
    dict(id='sing_pts', model='sing_pts', command=dict(cmd='equilibrium.find'), replies=[], at="x' = x^2+1",
         says=[r'X ?= ?0\.5', r'newton\.max_iterations ?= ?100\b', r'newton\.tolerance', r'iterations']),
    dict(id='bvp_max_iterates', model='bvp_max_iterates', command={'cmd': 'boundary_value.solve', 'show': False}, at=None,
         first=[{'cmd': 'boundary_value.configure', 'max_iterates': 1, 'tolerance': 1e-12}],
         says=[r'Shoot', r'integration\.boundary_value\.max_iterates ?= ?1\b', r'integration\.boundary_value\.tolerance ?= ?1e-12', r'residual']),
    dict(id='nullcline_delay', model='nullcline_delay', command=dict(cmd='nullcline.compute'), replies=[], at="x' = -delay",
         says=[r'tau ?= ?2\b', r'X ?= ?-?\d', r'Y ?= ?-?\d']),
    dict(id='postprocess_one_variable', model='fourier_one_variable', command=STOPS_RUN, at=None,
         then=[{'cmd': 'spectrum.fourier_series'}], says=[r'1 variable', r'at least 2']),
    dict(id='eq_range', model='eq_range', command=dict(cmd='equilibrium.range', parameter='a', steps=5, start=-1, end=1), replies=[], at=None, bottom=True,
         says=[r'\d of 6 values have no equilibrium', r'a ?= ?0\.2\d*: no equilibrium found']),
    dict(id='range_gear', model='blowup_gear', command=STOPS_RANGE_A, at=None,
         says=[r'Range stopped at a ?= ?1 \(run 1 of 3\)', r'\bGear\b', r't ?= ?0\.9']),
    dict(id='range_backward_euler', model='blowup_backward_euler', command=STOPS_RANGE_A, at=None,
         says=[r'Range stopped at a ?= ?1 \(run 1 of 3\)', r'Backward Euler', r'integration\.euler\.iterations']),
    dict(id='range_bound', model='bound_rk4', command=STOPS_RANGE_A, at=None, bottom=True,
         says=[r'3 of 3 runs ended early', r'a ?= ?1: X out of bounds at t ?= ?(0\.9|1\.0)', r'state_limit ?= ?100\b']),
]


def stops_run(path, command, replies, then=(), first=()):
    """the messages and state of one run: the command (a registry command) and the answers to
    its asks in order, then done; then each of the commands `then`, run to done; the commands `first`
    before it"""
    s = Server(args.server, path)
    try:
        s.collect(stops_done)
        for setting in first:
            s.send(**setting)
            s.collect(stops_done, timeout=60 * SLOW)
        s.send(**command)
        pending, got = list(replies), []
        while True:
            evs, e = s.collect(lambda e: is_ask(e) or stops_done(e), timeout=60 * SLOW)
            got += evs
            if e is None or stops_done(e):
                break
            s.send(cmd='answer', id=e['id'], **(pending.pop(0) if pending else {'ok': 0}))
        for command in then:
            s.send(**command)
            evs, _ = s.collect(stops_done, timeout=60 * SLOW)
            got += evs
        return got
    finally:
        s.close()


def stops_line(path, text):
    with open(path) as f:
        for n, line in enumerate(f, 1):
            if text in line:
                return n
    raise ValueError('%s has no line %r' % (path, text))


def stops_parts(case, evs, path):
    # a bottom line is progress, except where the case reads one as its message (a stop that is no error)
    msgs = [e for e in evs if (e.get('ev') in ('session.message', 'done') and (case.get('bottom') or 'bottom' not in e)) or (e.get('ev') == 'done' and e.get('error'))]
    text = ' | '.join(json.dumps(e) for e in msgs)
    parts = [('a message is shown', bool(msgs), str(evs[-4:]))]
    parts.append(('at most one placed error', sum(bool(e.get('error')) for e in msgs) <= 1, text[:400]))
    for rx in case['says']:
        parts.append(('the message says %s' % rx, re.search(rx, text) is not None, text[:400]))
    for rx in case.get('forbids', []):
        parts.append(('the message does not say %s' % rx, re.search(rx, text) is None, text[:400]))
    if case['at']:
        line = stops_line(path, case['at'])
        name = os.path.basename(path)
        errs = [(e.get('file'), e.get('line')) for e in msgs if e.get('error')]
        parts.append(('the error names %s, model line %d' % (name, line), (name, line) in errs, str(errs)))
    return parts


def stops_silent(path, rule):
    folder = tempfile.mkdtemp(prefix='w486stops')
    try:
        p = subprocess.run([os.path.abspath(args.server), path, '--silent'], cwd=folder,
                           capture_output=True, text=True, timeout=60 * SLOW)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    parts = [('--silent exits with an error', p.returncode != 0, str(p.returncode))]
    for rx in rule['says']:
        parts.append(('--silent says %s' % rx, re.search(rx, p.stderr) is not None, p.stderr[:400]))
    for rx in rule['forbids']:
        parts.append(('--silent does not say %s' % rx, re.search(rx, p.stderr) is None, p.stderr[:400]))
    return parts


def check_stops():
    """W480: a computation that stops early says what stopped, the option with its value, and the
    model line (docs/studies/w480-stops.md). Known cases are listed in STOPS_KNOWN."""
    assert set(STOPS_KNOWN) <= {c['id'] for c in STOPS_CASES}, 'a known case has no model'
    for case in STOPS_CASES:
        card, reason = STOPS_KNOWN.get(case['id'], (None, None))
        if reason:
            print('KNOWN stops %s (%s): not started, %s' % (case['id'], card, reason))
            continue
        path = os.path.join(STOPS_DIR, case['model'] + '.odex')
        try:
            parts = stops_parts(case, stops_run(path, case['command'], case.get('replies', []), case.get('then', ()), case.get('first', ())), path)
            if 'silent' in case:
                parts += stops_silent(path, case['silent'])
        except Exception as exc:  # a crash or a wait that ran out is a failure of the case, never a pass
            parts = [('the run finishes', False, repr(exc))]
        missing = [name for name, ok, _ in parts if not ok]
        if card is None:
            for name, ok, detail in parts:
                check('stops %s: %s' % (case['id'], name), ok, detail)
        elif missing:
            print('KNOWN stops %s (%s): missing %s' % (case['id'], card, '; '.join(missing)))
        else:
            check('stops %s: every part holds, so %s fixed it: move the case out of STOPS_KNOWN'
                  % (case['id'], card), False, 'all parts hold')


def autox_lost_points(itmx):
    """W491: a steady-state run of examples/ode/lecar.odex (tests/autox/ode_lecar.json's first run) with
    ITMX itmx: the last autoxinfo's notes and stop, and the types of the points it labelled"""
    d = autoxcompare.read_description(autoxcompare.BASE / 'ode_lecar.json')
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
        diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
        autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'newton.max_location_iterations': itmx}))
        r = d['runs'][0]
        autoxcompare.restore_start(s, r, [], {})
        infos = [e for e in autoxcompare.execute_run(s, r, diagram, {}) if e.get('ev') == 'autox.info']
        labelled = [p['sym'] for p in diagram.points if p['sym']]
        return (infos[-1].get('notes'), infos[-1].get('stop'), labelled) if infos else (None, None, labelled)
    finally:
        s.close()


def check_autox_stops():
    """W480's autoX cases (docs/studies/w480-stops.md A4): a special point autoX does not locate or accept is a
    note naming it, its points and why; the branch goes on. W545: a search that uses up ITMX bisects the bracket
    it holds, so ITMX 1 no longer loses the folds, and a zero that is a jump or noise, not a crossing of a smooth
    test, is refused with its measurements. Restart-file checks below cover A2 and A3's load-time rejection;
    tests/test_autox_restart.cpp also covers direct short reads."""
    notes, stop, labelled = autox_lost_points(1)
    notes8, _, labelled8 = autox_lost_points(8)
    check('stops autoX special point: newton.max_location_iterations 1 no longer loses the folds, the bracket is bisected: they are located and labelled as with 8, no note',
          notes == [] and notes8 == [] and 'LP' in labelled8 and labelled == labelled8
          and isinstance(stop, dict) and stop.get('why') == 'limits.parameter_max', '%s %s %s %s' % (notes, stop, labelled, labelled8))
    d = autoxcompare.read_description(autoxcompare.BASE / 'pp2_heteroclinic_coarse.json')

    class Notes:
        notes, stop = [], None
        def created(self, s): pass
        def ready(self, s): pass
        def finished(self, s, r, events, ranges):
            infos = [e for e in events if e.get('ev') == 'autox.info']
            if infos:
                self.notes, self.stop = infos[-1].get('notes', []), infos[-1].get('stop')
    observed = Notes()
    autoxcompare.compute(args.server, d, 1, observer=observed)
    refused = [n for n in observed.notes if 'was not accepted' in n]
    check('stops autoX refused zero: the fold of pp2 at NTST 15 that is a jump of the mesh, not a crossing, is a note naming it, its points, its parameter and the slopes; the branch goes on to its end',
          len(refused) == 1
          and all(re.search(r'^Br \d+ Pt \d+: a fold \(LP\) between points \d+ and \d+ was not accepted at parameter 0\.70[0-9]+: '
                            r'its test is not a smooth crossing: across the last [0-9.e-]+ of the search its slope is [0-9.]+ times its slope across the step, more than 3 either way; '
                            r'it is missing from the diagram$', n) for n in refused)
          and isinstance(observed.stop, dict) and observed.stop.get('why') == 'heteroclinic', '%s %s' % (refused, observed.stop))
    # W869 (#951): a branch started at a label takes the next free number, so one number never names two branches of
    # different kinds in one diagram: ode_motoneuron6c's cycles from its Hopf label 10 used to share 10 with the Hopf curve
    d_mot = autoxcompare.read_description(autoxcompare.BASE / 'ode_motoneuron6c.json')
    data_mot, _, _, _ = autoxcompare.compute(args.server, d_mot, 1)
    kinds_of = {}
    for row in csv.reader(io.StringIO(data_mot.decode().replace('\r', ''))):
        if row and row[0] not in ('calc', 'branch') and len(row) > 1 and row[1].lstrip('-').isdigit():
            kinds_of.setdefault(abs(int(row[1])), set()).add(row[0])
    shared = {b: sorted(k) for b, k in kinds_of.items() if len(k) > 1}
    check('branch numbers W869: no branch number names two branches of different kinds in ode_motoneuron6c',
          kinds_of and not shared, '%s' % shared)
    # W547: a cycle's branch-point test out of scale is refused for every bracket, AUTO-07p's own included: the two
    # branch points AUTO-07p labels on global_heteroclinic's cycles, where the cycles' second multiplier is far from 1
    observed = Notes()
    autoxcompare.compute(args.server, autoxcompare.read_description(autoxcompare.BASE / 'global_heteroclinic.json'), 1, observer=observed)
    refused = [n for n in observed.notes if 'was not accepted' in n]
    check('stops autoX refused branch point: the branch points of global_heteroclinic\'s cycles whose test is beyond its scale are each a note naming it, its points, its parameter and the test\'s values; the branch goes on to its end',
          len(refused) == 2
          and all(re.search(r'^Br 2 Pt \d+: a branch point \(BP\) between points \d+ and \d+ was not accepted at parameter 0\.3314[0-9]+: '
                            r'its test is a ratio of consecutive determinants, and its values [-0-9.e+]+ and [-0-9.e+]+ at the ends of the step are beyond what a crossing within it gives; '
                            r'it is missing from the diagram$', n) for n in refused)
          and isinstance(observed.stop, dict) and observed.stop.get('why') == 'heteroclinic', '%s %s' % (refused, observed.stop))


def check_autox_global_ends():
    """W518 (#582): a cycle branch whose period grows without bound while its orbit lingers at equilibria ends on a
    SNIC, a homoclinic orbit or a heteroclinic cycle: the run stops there, the stop says which with the period, the
    parameter and the equilibria approached, and the end point is stored and marked with the new type. W604 (#671):
    the same for a cycle branch whose amplitude falls to zero at a Hopf point and for a branch that closes on itself."""
    cases = [
        ('global_snic', 'snic', 'SNIC', ['parameter mu = 0.99999', 'period growing without bound: T = ', 'times the shortest period of the branch (6.28319)',
                                         'the ghost of an equilibrium', 'zero eigenvalue approached, on or near a fold of the equilibria', 'point type snic (SNIC)']),
        ('global_homoclinic', 'homoclinic', 'HOC', ['parameter mu = 0.3287', 'period growing without bound: T = ', 'times the shortest period of the branch (4.44288)',
                                                    'lingers near a saddle (1 unstable and 1 stable eigenvalues) at "X" = ', 'point type homoclinic (HOC)']),
        ('global_heteroclinic', 'heteroclinic', 'HEC', ['parameter mu = 0.3314', 'period growing without bound: T = ',
                                                        # the two saddles in the order the last orbit passes them, which the cycle's end does not fix (W547)
                                                        'lingers near a saddle (1 unstable and 1 stable eigenvalues) at "X" = ', '; then a saddle (1 unstable and 1 stable eigenvalues) at "X" = ',
                                                        '"X" = 1, "Y" = 0', '"X" = -1, "Y" = 0',
                                                        'point type heteroclinic (HEC)']),
        # W604 (#671): the cycles of Hodgkin-Huxley's first Hopf point end at its second, and the isola of enz closes on itself
        # (W967, #1051: with the equilibrium's eigenvalues accurate, the step that turns round at the Hopf point is confirmed there)
        ('hodgkin_huxley_hopf_pair', 'hopf_end', 'HBE', ['parameter I = 154.5', "the cycles' amplitude shrank over the steps and the step to amplitude ", " turned round in the parameter at the Hopf parameter 154.52", "the equilibrium has the imaginary pair ",
                                                          '"V" = 21.94', ': a Hopf point, point type hopf_end (HBE)']),
        # W970 (#1054): the same run with step.max 1, whose cycles fall to amplitude 0.001 over the last 3 points before the step turns round (the amplitude path's text)
        ('hodgkin_huxley_hopf_amplitude', 'hopf_end', 'HBE', ['parameter I = 154.5', "the cycles' amplitude fell to ", " of their variables' size (at most 0.001) over the last 3 points", " at the Hopf parameter 154.52", "the equilibrium has the imaginary pair ",
                                                               '"V" = 21.94', ': a Hopf point, point type hopf_end (HBE)'])]
    for name, key, mark, words in cases:
        d = autoxcompare.read_description(autoxcompare.BASE / (name + '.json'))
        s = Server(args.server, autoxcompare.ROOT / d['model'])
        try:
            autoxcompare.completed(s)
            autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
            diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
            events = []
            for r in d['runs']:
                autoxcompare.restore_start(s, r, [], {})
                events = autoxcompare.execute_run(s, r, diagram, {})
            stops = [e['stop'] for e in events if e.get('ev') == 'autox.info' and e.get('stop')]
            stop = stops[-1] if stops else {}
            check('stops autoX %s: the branch ends there and says why, with the parameter and what it found' % key,
                  stop.get('why') == key and all(w in stop.get('text', '') for w in words), str(stop))
            ends = [lab for e in events if e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for r in e['runs'] for lab in r.get('lab', [])]
            check('stops autoX %s: the end point is stored with its type, which the page marks %s (hello\'s point types)' % (key, mark),
                  bool(ends) and ends[-1][2] == key and diagram.points[-1]['sym'] == mark, str(ends[-1:]))
        finally:
            s.close()


def check_autox_closed_branch():
    """W604 (#671): a branch that comes back to its start ends there (branch_closed, CL). enz_isola's runs: from a point of
    the isola of equilibria; from its start label (autoX offers no run from a fold, so no start at a special point: a user mark there is the case of a special point where
    the branch closes); and with a user's own mark at the start's parameter value, whose points
    are still stored and labelled while the branch closes. A special point located where the branch closes keeps its label."""
    d = autoxcompare.read_description(autoxcompare.BASE / 'enz_isola.json')
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
        diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
        seen = {}
        for r in d['runs']:
            autoxcompare.restore_start(s, r, [], {})
            events = autoxcompare.execute_run(s, r, diagram, {})
            stops = [e['stop'] for e in events if e.get('ev') == 'autox.info' and e.get('stop')]
            labels = [lab[2] for e in events if e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for run in e['runs'] for lab in run.get('lab', [])]
            seen[r['name']] = (stops[-1] if stops else {}, labels)
        stop, labels = seen['isola']
        check('stops autoX branch_closed: the isola of equilibria ends where it started, says why and marks the end CL',
              stop.get('why') == 'branch_closed' and labels[-1] == 'branch_closed' and labels.count('fold') == 2
              and all(w in stop.get('text', '') for w in ['parameter s0 = 25.617: the branch closed on itself: back at its start, every parameter and state within ',
                                                         ' times newton.special_point_tolerance = ', 'point type branch_closed (CL)']), str(seen['isola']))
        stop, labels = seen['from_label']
        check("stops autoX branch_closed: a run restarted from the isola's start label closes at its start again",
              stop.get('why') == 'branch_closed' and labels[-1] == 'branch_closed', str(seen['from_label']))
        stop, labels = seen['marked']
        check("stops autoX branch_closed: a user's own mark at the start's parameter value is still stored and labelled while the branch closes",
              stop.get('why') == 'branch_closed' and labels.count('user_point') == 2 and labels[-1] == 'user_point', str(seen['marked']))
    finally:
        s.close()


def check_autox_range_branch():
    """W745 (#824): autox.range_branch runs the sweep once for each point of a stretch of a branch, each run starting at the point's
    state with the point's parameter set. On enz_isola's isola of equilibria (AUTO-07p's demo enz) a run of one step from a
    point stays where it began exactly when the sweep set the point's parameter: the data keep two rows per point, the same
    state in both, the first row the point's state as autox.show_branch lists it, its parameter the point's own, in order."""
    d = autoxcompare.read_description(autoxcompare.BASE / 'enz_isola.json')
    first, last = 3, 8
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
        diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
        points = jobs_diagram(autoxcompare.execute_run(s, d['runs'][0], diagram, {}))
        stretch = [p for p in points if p[0] == 1 and first <= p[1] <= last]
        autoxcompare.completed(s, dict(cmd='run.configure', total_time=0.25, dt=0.25))
        s.send(cmd='autox.range_branch', branch=1, first_point=first, last_point=last)
        # the Range dialog's answers: its own options, with the storage kept (a reset would empty the data after each run)
        evs, end = s.answer_asks(autoxcompare.is_done, {'form': lambda e: {'ok': 1, 'values': e['values'][:4] + ['false'] + e['values'][5:]}})
        autoxcompare.ensure_completed([e for e in evs if not is_ask(e)], end)
        page = autoxcompare.completed(s, dict(cmd='data.page', from_row=0, count=100, first_column=1, columns=3))
        rows = [e for e in page if e.get('ev') == 'done'][-1]['result']['rows']
        autoxcompare.completed(s, dict(cmd='autox.show_branch', branch=1, first_point=first, last_point=last))
        branch = [e for e in autoxcompare.completed(s, dict(cmd='data.page', from_row=0, count=100, first_column=1, columns=3)) if e.get('ev') == 'done'][-1]['result']['rows']
        runs = [(rows[2 * k], rows[2 * k + 1]) for k in range(len(rows) // 2)]
        check('W745: autox.range_branch makes one run for each point of the stretch and stores its rows (%d points, 2 rows each)' % len(stretch),
              len(stretch) == last - first + 1 and len(rows) == 2 * len(stretch) and len(branch) == len(stretch), '%d points, %d rows, %d listed' % (len(stretch), len(rows), len(branch)))
        check("W745: the stretch's parameter values, as autox.show_branch lists them, are the diagram's points' own, in order",
              all(abs(b[0] - p[2]) <= 1e-5 * abs(p[2]) for b, p in zip(branch, stretch)), str([(b[0], p[2]) for b, p in zip(branch, stretch)]))
        check("W745: each run starts at its point's state and stays there: the sweep set the point's parameter, in the points' order",
              all(abs(a[i] - b[i + 1]) <= 1e-5 and abs(a[i] - z[i]) <= 1e-5 for (a, z), b in zip(((r[0][1:], r[1][1:]) for r in runs), branch) for i in range(2)),
              str(runs)[:600])
    finally:
        s.close()


def check_autox_starts():
    """W495: reject bad starts before a first diagram point is produced. A start at or past a
    bound is refused only when Ds leads away from the interval (autoxcheck's extend of a branch
    that ended just past Par Min goes back in)."""
    path = os.path.join(STOPS_DIR, 'autox_start.odex')
    # a start Newton cannot refine (no steady state) is refused; autox_start.odex's X = 1 is refined instead (below)
    no_root = os.path.join(STOPS_DIR, 'autox_start_no_root.odex')
    cases = [
        ('residual', no_root, {}, {}, ['largest residual', 'did not converge', 'Newton options', 'Sing pts']),
        ('parameter low', path, {'pars': {'a': -3}}, {'step.initial': -0.02}, ['parameter "a" = -3', 'limits.parameter_min = -2', 'limits.parameter_max = 2']),
        ('parameter high', path, {'pars': {'a': 3}}, {}, ['parameter "a" = 3', 'limits.parameter_min = -2', 'limits.parameter_max = 2']),
        ('parameter below Par Min', path, {}, {'limits.parameter_min': 0.2, 'limits.parameter_max': 0.9, 'step.initial': -0.02}, ['parameter "a" = 0', 'limits.parameter_min = 0.2', 'limits.parameter_max = 0.9']),
        ('bound outward', path, {}, {'limits.parameter_min': 0, 'step.initial': -0.02}, ['step.initial = -0.02', 'pointing away']),
        ('norm low', path, {}, {'limits.norm_min': 1}, ['Start norm = 0', 'limits.norm_min = 1', 'widen']),
        ('norm high', path, {'ics': {'X': 1}, 'pars': {'a': 1}}, {'limits.norm_max': 0.5}, ['Start norm = 1', 'limits.norm_max = 0.5', 'widen']),
    ]
    for name, case_path, values, limits, words in cases:
        s = Server(args.server, case_path)
        try:
            autoxcompare.completed(s)
            autoxcompare.open_autox(s)
            if values.get('ics'):
                autoxcompare.completed(s, dict(cmd='initial_conditions.set', values=values['ics']))
            if values.get('pars'):
                autoxcompare.completed(s, dict(cmd='value.set_parameters', values=dict(values['pars'])))
            autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'limits.parameter_min': -2, 'limits.parameter_max': 2, **limits}))
            evs = autoxcompare.run_any(s, 's')
            errors = [e for e in evs if e.get('error')]
            text = errors[0]['error'] if len(errors) == 1 else str(errors)
            check('stops autoX start ' + name, len(errors) == 1 and all(w in text for w in words)
                  and bool(errors[0].get('file')) and bool(errors[0].get('line'))
                  and not any(e.get('ev') == 'autox.diagram' and e.get('op') == 'add' and e.get('runs') for e in evs), text)
            if name == 'residual':
                check('stops autoX residual names the equation line', len(errors) == 1
                      and errors[0].get('line') == stops_line(case_path, "x' ="), str(errors))
        finally:
            s.close()
    # W495 (maintainer, 2026-10-26): autox_start.odex's X = 1 (residual 1 at a = 0) is refined by Newton to X = 0, and the run starts
    s = Server(args.server, path)
    try:
        autoxcompare.completed(s)
        autoxcompare.open_autox(s)
        autoxcompare.completed(s, dict(cmd='initial_conditions.set', values={'X': 1}))
        autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'limits.parameter_min': -2}, **{'limits.parameter_max': 2}))
        evs = autoxcompare.run_any(s, 's')
        errors = [e for e in evs if e.get('error')]
        check('stops autoX start refined by Newton: X = 1 is refined and the run starts',
              not errors and any(e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for e in evs), str(errors))
    finally:
        s.close()


def check_script_refused_run():
    """W857 (#938): a script's run that is refused before its first step (the lab's "h down" starts outside [0, 1]) adds no branch and
    no point, shows as that run's error in autox.script_runs (never done), ends autox.run_script in an error, and makes --silent exit
    non-zero: the same decision over --server and --silent"""
    source = autoxcompare.ROOT / 'tools/models'
    folder = tempfile.mkdtemp(prefix='xppw857')
    try:
        for name in ('pvn_slowfast_hcn.odex', 'pvn_slowfast_hcn_w857.autox'):
            shutil.copy(source / name, folder)
        script = os.path.join(folder, 'pvn_slowfast_hcn_w857.autox')
        s = Server(args.server, script, run=folder)
        try:
            autoxcompare.completed(s)
            autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.script_runs']))
            s.send(cmd='autox.run_script')
            evs, end = s.collect(autoxcompare.is_done, timeout=300 * SLOW)
            text = placed(end) if end else 'no done'
            check('W857: a refused run ends autox.run_script in an error naming the run, the script and the parameter',
                  end is not None and end.get('status') == 'error' and 'run "h down" of pvn_slowfast_hcn_w857.autox' in text and 'hfix' in text, text)
            held = [e for e in evs if e.get('ev') == 'autox.script_runs']
            runs = {r['name']: r for r in held[-1]['runs']} if held else {}
            check('W857: the refused run is not done and carries its error on the Script panel; the run before it is done and has none',
                  runs.get('h down', {}).get('done') is False and 'hfix' in (runs.get('h down', {}).get('error') or '')
                  and runs.get('h up', {}).get('done') is True and runs['h up'].get('error') is None, str(held)[-400:])
        finally:
            s.close()
        proc = subprocess.run([os.path.abspath(args.server), 'pvn_slowfast_hcn_w857.autox', '--silent'], cwd=folder, capture_output=True, text=True, timeout=300 * SLOW)
        csv_file = os.path.join(folder, 'pvn_slowfast_hcn_w857_branches.csv')
        rows = list(csv.DictReader(open(csv_file, encoding='utf-8'))) if os.path.exists(csv_file) else []
        counts = {}
        for row in rows:
            counts[row['branch']] = counts.get(row['branch'], 0) + 1
        check('W857: --silent exits non-zero for the refused run, says why, and writes no branch of one point (the refused run added none)',
              proc.returncode != 0 and 'run "h down"' in proc.stderr and 'hfix' in proc.stderr and bool(counts) and min(counts.values()) > 1,
              '%s %s %s' % (proc.returncode, counts, proc.stderr[:300]))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def check_script_unknown_option():
    """W856: a script's run that names an option the Numerics do not have is refused when the file is read, at the option's own
    line and column, the run by its name, "no option named" with the nearest option names: the one error --silent gives"""
    source = autoxcompare.ROOT / 'tools/models'
    folder = tempfile.mkdtemp(prefix='xppw856')
    try:
        shutil.copy(source / 'pvn_slowfast_hcn.odex', folder)
        lines = ['version: 4,', 'model: "pvn_slowfast_hcn.odex",', 'runs: [',
                 '  { name: "h up", kind: equilibrium, replace_diagram: true, parameters: ["hfix"],',
                 '    options: { step.intial: 0.001, limits.steps: 5000 } },', ']']
        with open(os.path.join(folder, 'typo_w856.autox'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines) + '\n')
        proc = subprocess.run([os.path.abspath(args.server), 'typo_w856.autox', '--silent'], cwd=folder, capture_output=True, text=True, timeout=300 * SLOW)
        where = '%s:%d:%d:' % ('typo_w856.autox', 5, lines[4].index('step.intial') + 1)
        message = 'in run "h up": no option named "step.intial" (the nearest: "step.initial")'
        check('W856: a script naming an option the Numerics lack is refused at that option\'s line and column, naming the run and the nearest option names',
              proc.returncode != 0 and where in proc.stderr and message in proc.stderr and 'Unknown argument' not in proc.stderr,
              '%s %s' % (proc.returncode, proc.stderr[:300]))
    finally:
        shutil.rmtree(folder, ignore_errors=True)

def check_script_opens_window():
    """W854 (#935): a .autox opened on the command line opens the autoX window at the load: the load's session.state carries autox
    (the window's axes), with no command sent; a .odex's session.state has no autox, so the window stays closed for a model"""
    folder = tempfile.mkdtemp(prefix='xppw854')
    try:
        for name in ('pvn_slowfast_hcn.odex', 'pvn_slowfast_hcn_w857.autox'):
            shutil.copy(autoxcompare.ROOT / 'tools/models' / name, folder)
        for name in ('pvn_slowfast_hcn_w857.autox', 'pvn_slowfast_hcn.odex'):
            s = Server(args.server, os.path.join(folder, name), run=folder)
            try:
                states = [e for e in autoxcompare.completed(s) if e.get('ev') == 'session.state']
                opened = bool(states) and 'autox' in states[-1]
                check('W854 (#935): %s %s the autoX window at the load (session.state carries autox)' % (name, 'opens' if name.endswith('.autox') else 'does not open'),
                      opened == name.endswith('.autox'), str(states)[-300:])
            finally:
                s.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def check_script_repeated_run():
    """W857 variant (b): follow_all_branches stays on in a script, and a run whose start lies on a branch the diagram already holds is not
    made: no branch and no point, no error, the Script panel's row says why (autox.script_runs' skipped), the log says it once, and the
    runs after it go on. The lab's "h up" stopped after 200 steps, then the same run again from where it ended"""
    source = autoxcompare.ROOT / 'tools/models'
    folder = tempfile.mkdtemp(prefix='xppw857b')
    try:
        shutil.copy(source / 'pvn_slowfast_hcn.odex', folder)
        run = '{ name: "%s", kind: equilibrium, replace_diagram: %s, parameters: ["hfix"], options: { step.initial: 0.001, step.min: 1e-7, step.max: 0.01, limits.steps: 200, limits.parameter_min: 0, limits.parameter_max: 1 } },\n'
        with open(os.path.join(folder, 'again.autox'), 'w', encoding='utf-8') as f:
            f.write('version: 4,\nmodel: "pvn_slowfast_hcn.odex",\ndiagram: "again.csv",\nruns: [\n' + run % ('first', 'true') + run % ('again', 'false') + ']\n')
        s = Server(args.server, os.path.join(folder, 'again.autox'), run=folder)
        try:
            autoxcompare.completed(s)
            autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.script_runs']))
            s.send(cmd='autox.run_script')
            evs, end = s.collect(autoxcompare.is_done, timeout=300 * SLOW)
            held = [e for e in evs if e.get('ev') == 'autox.script_runs']
            runs = {r['name']: r for r in held[-1]['runs']} if held else {}
            check('W857 (b): a run that starts on a branch the diagram holds is not made, with no error, and the Script panel says why; the first run is done',
                  end is not None and end.get('status') == 'ok' and runs.get('first', {}).get('done') is True and not runs.get('again', {}).get('done')
                  and 'lies on a branch the diagram already holds' in (runs.get('again', {}).get('skipped') or '') and runs['again'].get('error') is None, str(held)[-500:])
        finally:
            s.close()
        proc = subprocess.run([os.path.abspath(args.server), 'again.autox', '--silent'], cwd=folder, capture_output=True, text=True, timeout=300 * SLOW)
        rows = list(csv.DictReader(open(os.path.join(folder, 'again.csv'), encoding='utf-8')))
        sizes = {}
        for row in rows:
            sizes[row['branch']] = sizes.get(row['branch'], 0) + 1
        check('W857 (b): --silent exits zero, the log says once why the run was not made, and the diagram holds only the first run\'s branches',
              proc.returncode == 0 and proc.stderr.count('the run is not made') == 1 and len(sizes) == 2 and max(sizes.values()) <= 201,
              '%s %s %s' % (proc.returncode, sizes, proc.stderr[:300]))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def check_script_hopf_cycles_replace():
    """W868 (#950): a script's periodic run from a Hopf point whose cycles a follow-all job already traced (the steady run's copy) replaces
    that copy: the named run runs with its own options, the copy goes out of the diagram before it stores its branch, and the log
    says once which branch it replaced. Two named runs from one Hopf point both run (bautin_near_hopf: cycles_up and cycles_down).
    The finite-period rows are 19 (the steady run's Hopf point and the 18 cycle points); with the copy they would be 29"""
    folder = tempfile.mkdtemp(prefix='xppw868hopf')
    try:
        shutil.copy(autoxcompare.ROOT / 'tools/models/bautin_near_hopf.odex', folder)
        run = '  { name: "%s", kind: periodic, replace_diagram: false, start: { run: "steady", type: hopf, index: 1 }, parameters: ["b1"],\n    options: { step.initial: %s, step.min: 1e-05, step.max: 0.1, limits.steps: 10, output.every: 100, limits.parameter_min: -0.1, limits.parameter_max: 0.1, mesh.intervals: 20, max_branch_switches: 0 } },\n'
        with open(os.path.join(folder, 'hopf.autox'), 'w', encoding='utf-8') as f:
            f.write('version: 4,\nmodel: "bautin_near_hopf.odex",\ndiagram: "hopf.csv",\nruns: [\n'
                    '  { name: "steady", kind: equilibrium, replace_diagram: true, parameters: ["b1"],\n'
                    '    options: { step.initial: 0.002, step.min: 1e-05, step.max: 0.005, limits.steps: 10, output.every: 100, limits.parameter_min: -0.1, limits.parameter_max: 0.01, mesh.intervals: 20, max_branch_switches: 0 } },\n'
                    + run % ('cycles_up', '0.02') + run % ('cycles_down', '-0.02') + ']\n')
        # the page's list, replayed from the diagram events, holds the store's points in order: the branch of each (the replacement is a redraw the page follows)
        s_page = Server(args.server, os.path.join(folder, 'hopf.autox'), run=folder)
        try:
            autoxcompare.completed(s_page)
            autoxcompare.completed(s_page, dict(cmd='events.subscribe', events=['autox.info'], diagram=True))
            s_page.send(cmd='autox.run_script')
            evs, end = s_page.collect(autoxcompare.is_done, timeout=300 * SLOW)
            page = []
            for e in evs:
                if e.get('ev') != 'autox.diagram' or e.get('view') != 'diagram_1':
                    continue
                if e['op'] == 'reset':
                    del page[e['keep']:]
                elif e['op'] == 'add':
                    del page[e['from']:]
                    for r in e['runs']:
                        for i in range(len(r['x'])):
                            page.append(abs(r['br']))
            store = [abs(int(r['ibr'])) for r in autoxcompare.diagram_rows(autoxcompare.session_diagram(s_page))]
            check('W868 (#950): the page\'s diagram, replayed from its events, is the store\'s points after the replacement',
                  end is not None and page == store and len(store) > 0, 'page %s, stored %s' % (page[:12], store[:12]))
        finally:
            s_page.close()
        proc = subprocess.run([os.path.abspath(args.server), 'hopf.autox', '--silent'], cwd=folder, capture_output=True, text=True, timeout=300 * SLOW)
        rows = list(csv.DictReader(open(os.path.join(folder, 'hopf.csv'), encoding='utf-8')))
        periodic = sum(1 for row in rows if row['period'] not in ('nan', ''))
        check('W868 (#950): a named periodic run from a Hopf point replaces the follow-all copy of its cycles, once logged: both named runs store their cycles, and the copy is gone',
              proc.returncode == 0 and proc.stderr.count('is replaced by this run') == 1 and 'not made' not in proc.stderr and periodic == 19,
              '%s %s %s' % (proc.returncode, periodic, proc.stderr[:300]))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def check_autox_two_parameter_starts():
    d = autoxcompare.read_description(autoxcompare.BASE / 'tstauto_ab_fold.json')
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
        autoxcompare.execute_run(s, d['runs'][0], diagram, {})
        autoxcompare.completed(s, dict(cmd='autox.grab', type='fold', index=1))
        autoxcompare.completed(s, dict(cmd='autox.configure_axes', **{'parameter1': 'p0', 'parameter2': 'p1'}))
        evs = autoxcompare.run_any(s, 't')
        errors = [e for e in evs if e.get('error')]
        # W495: autoX bounds only the principal parameter (ae.f90 tests U(NDIM+1)), so p1 = 14 starts the run
        check('stops autoX second parameter is not bounded: p1 = 14 outside [Par Min, Par Max] starts the run',
              not errors and any(e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for e in evs), str(errors))
        autoxcompare.completed(s, dict(cmd='autox.grab', type='fold', index=1))
        autoxcompare.completed(s, dict(cmd='autox.configure_axes', **{'parameter2': 'p0'}))
        evs = autoxcompare.run_any(s, 't')
        errors = [e for e in evs if e.get('error')]
        check('stops autoX duplicate parameters', len(errors) == 1
              and 'same parameter "p0"' in errors[0]['error']
              and 'two different parameters' in errors[0]['error'], str(errors))
        # Restart uses the last run's two-parameter formulation but this label is a plain EP.
        evs = autoxcompare.completed(s, dict(cmd='autox.configure_axes', **{'parameter2': 'p1'}))
        s.send(cmd='autox.run', kind='two_parameter', label=1)
        evs, _ = s.collect(stops_done)
        errors = [e for e in evs if e.get('error')]
        check('stops autoX incompatible start kind: the error names the kind, the label and its type', len(errors) == 1
              and 'two_parameter needs a point of type hopf' in errors[0]['error'] and 'label 1 is an end point' in errors[0]['error'], str(errors))
    finally:
        s.close()


def check_autox_directions():
    """W596: follow_all_branches runs both directions of a start as jobs at once and joins them in a fixed order: the
    diagram is the two directions run one after another, at 1 and at automatic threads, from a steady state, from an
    inexact start Newton's method refines (once, before the jobs), from an integrated orbit (a Periodic start) and for a
    model whose evaluation cannot be shared (the jobs then run in turn). (The .b, .s and .d files are compared byte for
    byte, and Stop while the jobs compute is checked, in tests/test_session_autox.cpp.)"""
    both = autoxcompare.read_description(autoxcompare.BASE / 'tstauto_ab_both.json')
    in_turn = autoxcompare.read_description(autoxcompare.BASE / 'tstauto_ab_in_turn.json')

    def inexact(d):  # no integration before the run: the zero state is not a steady state at p0 = 0.05
        d = copy.deepcopy(d)
        for r in d['runs']:
            r['start'].pop('settle', None)
        return d

    def in_turn_of(d):  # the description's one run as two: its step, then the opposite step
        d = copy.deepcopy(d)
        up = d['runs'][0]
        up['name'] = 'up'
        up['autox'].pop('follow_all_branches', None)
        down = copy.deepcopy(up)
        down['name'] = 'down'
        down['autox']['step.initial'] = -up['autox']['step.initial']
        d['runs'] = [up, down]
        return d

    cases = [('a steady state', both, in_turn), ('an inexact start', inexact(both), inexact(in_turn)),
             ('a model that cannot share its evaluation',
              autoxcompare.read_description(autoxcompare.BASE / 'ode_del_log.json'), None)]
    for what, followed_d, turn_d in cases:
        if turn_d is None:
            turn_d = in_turn_of(followed_d)
            followed_d = copy.deepcopy(followed_d)
            followed_d['runs'][0]['autox']['follow_all_branches'] = True
            for d in (followed_d, turn_d):  # the second run starts from the first one's start again
                d['parameters'] = {'r': 2.177}
        for threads in (1, 'auto'):
            followed = autoxcompare.compute(args.server, followed_d, threads)[0]
            turn = autoxcompare.compute(args.server, turn_d, threads)[0]
            check('W596: follow_all_branches\'s diagram from %s is the two directions run in turn, byte for byte (threads %s)' % (what, threads),
                  followed == turn and len(followed) > 1000, '%d vs %d bytes' % (len(followed), len(turn)))
        if what == 'an inexact start':
            check('W596: the inexact start was refined by Newton\'s method', followed_d['runs'][0].get('start_refined') is True,
                  str(followed_d['runs'][0].get('start_refined')))
    check_autox_directions_from_orbit()
    folder = tempfile.mkdtemp(prefix='xppauto-directions')
    shutil.copy(autoxcompare.ROOT / 'examples/tstauto/ab.odex', folder)
    s = Server(args.server, os.path.join(folder, 'ab.odex'))
    try:
        autoxcompare.completed(s)
        autoxcompare.open_autox(s)
        # the steady state at p0 = 0.05 (tstauto_ab_both's first point), so the start needs no Newton refinement
        autoxcompare.set_values(s, [dict(kind='par', name='p0', value=0.05), dict(kind='ic', name='U1', value=0.06282240276322631),
                                    dict(kind='ic', name='U2', value=0.2931712128950587)])
        autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'limits.steps': 1000000}, **{'output.every': 1000}, **{'limits.parameter_min': 0}, **{'limits.parameter_max': 1.5},
                                       **{'step.initial': 1e-6}, **{'step.min': 1e-7}, **{'step.max': 1e-6}))
        s.send(cmd='autox.run', kind='equilibrium', replace_diagram=False, follow_all_branches=True)
        s.send(cmd='run.stop')
        evs, end = s.collect(is_done, timeout=60 * SLOW)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done' and e.get('job')), {})
        check('W596: an Abort sent with the run ends it cleanly (no job started, nothing stored, no error); a run stopped while its jobs compute is checked in tests/test_session_autox.cpp',
              end is not None and not any(e.get('error') for e in evs) and done.get('status') == 'stopped', str(done)[:300])
    finally:
        s.close()


def orbit_directions(model, parameter, values, orbit, numerics, settle=None):
    """One run of a Periodic start from an integrated orbit, both directions: as one run with follow_all_branches, and as two
    runs in turn (+step, then -step from the same start); each (diagram, autoX's .b, .s and .d files). The orbit is the model
    integrated for orbit[1] from the state values (settled first for settle, when given)."""
    results = []
    for follow in (True, False):
        folder = tempfile.mkdtemp(prefix='xppauto-orbit')
        shutil.copy(autoxcompare.ROOT / model, folder)
        s = Server(args.server, os.path.join(folder, os.path.basename(model)))
        try:
            autoxcompare.completed(s)
            autoxcompare.open_autox(s)
            autoxcompare.set_values(s, values)
            if settle:
                autoxcompare.settle(s, settle, orbit)
            else:
                autoxcompare.integrate(s, orbit)
            autoxcompare.completed(s, dict(cmd='autox.configure_axes', parameter1=parameter))
            step = numerics.pop('step.initial') if 'step.initial' in numerics else 0.01
            for sign in ((1,) if follow else (1, -1)):
                autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'step.initial': sign * step}, follow_all_branches=follow, **numerics))
                s.send(cmd='autox.run', kind='periodic')
                events, end = s.collect(lambda e: is_done(e) or is_ask(e), timeout=600 * SLOW)
                autoxcompare.ensure_completed(events, end)
                autoxcompare.set_values(s, [v for v in values if v['kind'] == 'par'])  # the second run starts from the same parameter
            results.append((autoxcompare.saved_member(s), autoxcompare.run_files(s)))
            numerics['step.initial'] = step
        finally:
            s.close()
    return results


def check_autox_directions_from_orbit():
    """W596: a Periodic start from an integrated orbit continues both directions, as two runs in turn do (the diagram and
    autoX's .b, .s and .d files the same): Morris-Lecar's stable cycle at iapp 0.3 with Rinzel and Ermentrout's class-II
    values, settled for 100 and then integrated for one period, as tests/autox/ode_lecar_orbit_hopf.json starts (W603); and
    the Hodgkin-Huxley equations' stable cycle at I = 49.119 (tests/autox/hodgkin_huxley_hopf_pair.json's cycles, one period
    from its first state), whose family ends at a Hopf point on both sides (point type hopf_end, W604): the search for the
    Hopf point's equilibrium must run on each job's own evaluation, at the parameter the end is at"""
    lecar = dict(iapp=0.3, v3=0, v4=0.3, gca=1.1, phi=0.2)
    values = [dict(kind='par', name=n, value=v) for n, v in lecar.items()] + [dict(kind='ic', name='v', value=-0.144), dict(kind='ic', name='w', value=0.03)]
    numerics = dict(**{'step.min': 1e-5}, **{'step.max': 0.01}, **{'limits.steps': 20}, **{'output.every': 10}, **{'limits.parameter_min': 0.1}, **{'limits.parameter_max': 0.4},
                    **{'mesh.intervals': 15}, max_branch_switches=0)
    (diagram, files), (turn_diagram, turn_files) = orbit_directions('examples/ode/lecar.odex', 'iapp', values, 20, numerics, settle=100)
    check('W596: a Periodic start from an integrated orbit continues both directions: the diagram and the autoX .b, .s and .d files are the two runs in turn, byte for byte',
          diagram == turn_diagram and files == turn_files and sorted(files) == ['.b', '.d', '.s'] and len(diagram) > 1000,
          '%d vs %d bytes; %s' % (len(diagram), len(turn_diagram), {k: (len(v), len(turn_files.get(k, b''))) for k, v in files.items()}))
    states = dict(V=8.585767401388178, m=0.12087667611762813, n=0.5133969213640369, h=0.2520504470303479)
    values = [dict(kind='par', name='I', value=49.119058076613086)] + [dict(kind='ic', name=n, value=v) for n, v in states.items()]
    numerics = dict(**{'step.min': 1e-5}, **{'step.max': 4}, **{'limits.steps': 400}, **{'output.every': 100}, **{'limits.parameter_min': -10}, **{'limits.parameter_max': 200},
                    **{'mesh.intervals': 30}, max_branch_switches=0, **{'step.initial': 2})
    (diagram, files), (turn_diagram, turn_files) = orbit_directions('tools/models/hodgkin_huxley.odex', 'I', values, 12, numerics)
    rows = lambda d, *prefixes: [line for line in d.decode().splitlines() if line.startswith(prefixes)]
    first_two = ('periodic,-1,', 'periodic,-2,')
    ends = [line for line in rows(diagram, *first_two) if ',hopf_end,' in line]
    check('W596, W605: both directions of a cycle family that ends at a Hopf point on each side (HBE) are the two runs in turn, byte for byte (branches -1 and -2); '
          'each end starts the equilibria through it (W605), so the diagram holds equilibrium rows besides, which the runs in turn do not',
          rows(diagram, *first_two) == rows(turn_diagram, *first_two) and len(ends) == 2 and len(rows(diagram, 'equilibrium,')) > 0
          and not rows(turn_diagram, 'equilibrium,'),
          '%d rows against %d; %d hopf_end points; %d equilibrium rows' % (len(rows(diagram, *first_two)), len(rows(turn_diagram, *first_two)), len(ends), len(rows(diagram, 'equilibrium,'))))


# W606 (#673): a run of branch jobs (follow_all_branches): a job that fails ends alone, an error of the whole run and Stop
# end every job, the counts they say, and a stopped run and the shipped recordings replayed
LORENZ = 'tools/models/lorenz_homoclinic.odex'  # the Lorenz equations, AUTO-07p's lrz demo (tests/autox/lrz_follow_all.json)
LORENZ_START = [dict(kind='par', name='r', value=0.0)] + [dict(kind='ic', name=n, value=0.0) for n in ('x', 'y', 'z')]
LORENZ_RUN = dict(kind='equilibrium', replace_diagram=False, follow_all_branches=True, **{'step.initial': 0.5}, **{'step.min': 1e-5},
                  **{'step.max': 0.5}, **{'limits.steps': 300}, **{'output.every': 100}, **{'limits.parameter_min': 0}, **{'limits.parameter_max': 31}, **{'mesh.intervals': 35},
                  max_branch_switches=0)
# AUTO-07p's tstauto ab at p0 = 0.05, run with a step too small to end in the time a check takes: the jobs run until they are stopped
STOPPED_MODEL = 'examples/tstauto/ab.odex'
STOPPED_START = [dict(kind='par', name='p0', value=0.05), dict(kind='ic', name='U1', value=0.06282240276322631),
                 dict(kind='ic', name='U2', value=0.2931712128950587)]
STOPPED_RUN = dict(kind='equilibrium', replace_diagram=False, follow_all_branches=True, **{'limits.steps': 1000000}, **{'output.every': 1000},
                   **{'limits.parameter_min': 0}, **{'limits.parameter_max': 1.5}, **{'step.initial': 1e-6}, **{'step.min': 1e-7}, **{'step.max': 1e-6})


def jobs_session(model, start, env=None, threads=None, record=None):
    """A server on `model` at `start`, with autoX open (inside the recording when `record` is set)"""
    s = Server(args.server, autoxcompare.ROOT / model, env=env)
    autoxcompare.completed(s)
    if threads is not None:
        autoxcompare.completed(s, dict(cmd='settings.configure', group='general', values={'threads': '"auto"' if threads == 'auto' else str(threads)}))
    autoxcompare.set_values(s, start)
    if record:
        autoxcompare.completed(s, dict(cmd='recording.start'))
    autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
    autoxcompare.completed(s, dict(cmd='autox.open'))
    if model == LORENZ:
        autoxcompare.completed(s, dict(cmd='autox.configure_axes', parameter1='r'))
    return s


def jobs_done(e):
    return e.get('ev') == 'done' and e.get('job')


def jobs_diagram(evs):
    """the diagram the events leave: (branch, point, x, y, job) per point"""
    pts = []
    for e in evs:
        if e.get('ev') != 'autox.diagram' or e.get('view') != 'diagram_1':
            continue
        if e['op'] == 'reset':
            del pts[e['keep']:]
        elif e['op'] == 'add':
            del pts[e['from']:]
            for r in e['runs']:
                pts += [(r['br'], r['pt'] + i, x, r['y'][i], r.get('job', 0)) for i, x in enumerate(r['x'])]
    return pts


def jobs_notes(evs):
    notes = [e['notes'] for e in evs if e.get('ev') == 'autox.info' and e.get('notes')]
    return notes[-1] if notes else []


def jobs_errors(evs):
    return [e['error'] for e in evs if e.get('ev') == 'session.message' and e.get('error')]


def stop_when_running(s, running, run):
    """a run that Stop ends: sent once `running` jobs run (the autox.jobs event says so, no time waited for); its events and done"""
    s.send(cmd='autox.run', **run)
    evs = []
    while True:
        e = s.events.get(timeout=60 * SLOW)
        evs.append(e)
        if e.get('ev') == 'autox.jobs' and e['running'] == running:
            break
    s.send(cmd='run.stop')
    more, end = s.collect(jobs_done, timeout=120 * SLOW)
    return evs + more, end or {}


def live_state(evs):
    """what the events leave of view diagram_1's points: the `live` job of each (0 for the diagram's own), after every reset and add"""
    pts = []
    for e in evs:
        if e.get('ev') != 'autox.diagram' or e.get('view') != 'diagram_1':
            continue
        if e['op'] == 'reset':
            del pts[e['keep']:]
        elif e['op'] == 'add':
            del pts[e['from']:]
            for r in e['runs']:
                pts += [r.get('live', 0)] * len(r['x'])
    return pts


def check_autox_live_jobs():
    """W620 (#691): while branch jobs run, each job's points reach the client as they are stored, as runs that name their job
    (`live`), typed and not numbered; `autox.jobs` gives each running job's key and points; the join's `reset` replaces them with
    the joined diagram. With the jobs at once on two threads (the main thread sends what the threads record) and in turn on one;
    XPP_NO_THROTTLE sends every point, so the counts are exact. (Job 2, the -step_size direction of the start, leaves the parameter
    window at once and never runs: the jobs run are 1 and 3 to 6.)"""
    for threads, what in ((2, 'two threads'), (1, 'one thread')):
        s = jobs_session(LORENZ, LORENZ_START, env={'XPP_NO_THROTTLE': '1'}, threads=threads)
        try:
            s.send(cmd='autox.run', **LORENZ_RUN)
            evs, end = s.collect(jobs_done, timeout=300 * SLOW)
            adds = [(i, e) for i, e in enumerate(evs) if e.get('ev') == 'autox.diagram' and e.get('view') == 'diagram_1' and e['op'] == 'add']
            live_runs = [(i, r) for i, e in adds for r in e['runs'] if 'live' in r]
            joined_runs = [(i, r) for i, e in adds for r in e['runs'] if 'live' not in r]
            resets = [i for i, e in enumerate(evs) if e.get('ev') == 'autox.diagram' and e.get('view') == 'diagram_1' and e['op'] == 'reset']
            ids = sorted({r['live'] for _, r in live_runs})
            check('W620: the points of every job reach the client as they are stored, each run naming its job (%s)' % what,
                  end.get('status') == 'ok' and ids == [1, 3, 4, 5, 6] and len(live_runs) > 5 and all('job' not in r for _, r in live_runs),
                  '%s %d live runs' % (ids, len(live_runs)))
            check('W620: they come before the join: the first live point, then (the diagram had none) one reset to 0 and the joined points, none live (%s)' % what,
                  len(resets) == 1 and live_runs[0][0] < resets[0] < joined_runs[0][0] and live_runs[-1][0] < resets[0]
                  and sorted({r['job'] for _, r in joined_runs}) == [1, 2, 3, 4, 5] and live_state(evs) == [0] * len(jobs_diagram(evs))
                  and len(jobs_diagram(evs)) == 390, '%s %s' % (resets, len(jobs_diagram(evs))))
            typed = [lab for _, r in live_runs for lab in r.get('lab', [])]
            check('W620: a live point has its type and no number (the labels are [index, 0, type]); the join numbers them (%s)' % what,
                  typed and all(lab[1] == 0 and lab[2] for lab in typed) and any(lab[2] == 'hopf' for lab in typed)
                  and all(lab[1] > 0 for _, r in joined_runs for lab in r.get('lab', [])), str(typed[:4]))
            per_job = {}
            for _, r in live_runs:
                per_job[r['live']] = per_job.get(r['live'], 0) + len(r['x'])
            events = [e for e in evs if e.get('ev') == 'autox.jobs']
            # each event is read against the live points sent before it (W627, #699): a count is the points drawn, never ahead of the
            # client's; a job is listed (with its key) before its first live point, but a job that ends between two events may only ever
            # be listed with 0, so no count above 0 is asked of each
            sent, seen, ordered, listed_late = {}, {}, True, []
            for e in evs:
                if e.get('ev') == 'autox.diagram' and e.get('view') == 'diagram_1' and e['op'] == 'add':
                    for r in e['runs']:
                        if 'live' in r:
                            sent[r['live']] = sent.get(r['live'], 0) + len(r['x'])
                            if r['live'] not in seen:
                                listed_late.append(r['live'])
                if e.get('ev') != 'autox.jobs':
                    continue
                keys = [j['key'] for j in e['jobs']]
                ordered = ordered and len(keys) == e['running'] and keys == sorted(keys, key=lambda k: (len(k), k))
                for j in e['jobs']:
                    ordered = ordered and j['points'] >= seen.get(j['live'], 0) and j['points'] <= sent.get(j['live'], 0) and all(isinstance(n, int) for n in j['key'])
                    seen[j['live']] = j['points']
            check('W620: autox.jobs lists the running jobs in the join order, each with its key and its points so far, which the points drawn live account for (%s)' % what,
                  ordered and not listed_late and sorted(seen) == [1, 3, 4, 5, 6] and events[-1]['jobs'] == []
                  and events[-1]['running'] == 0 and sum(per_job.values()) >= 390, '%s %s late %s' % (seen, per_job, listed_late))
            stabs = [e for e in evs if e.get('ev') == 'autox.info' and e.get('stab')]
            check('W620: the stability circle is sent while the jobs run, before the join (%s)' % what,
                  stabs and stabs[0]['_t'] < next(e['_t'] for e in evs if e.get('ev') == 'autox.diagram' and e.get('op') == 'reset'),
                  str(len(stabs)))
            # W629 (#701): a live run holds one job's points only, so each job's runs, in arrival order, number on from the last
            # run's last number (the first run starts at 1): no repeat, no gap, no point of another job
            expect_pt, bad = {}, None
            for _, r in live_runs:
                want = expect_pt.get(r['live'], 1)
                if r['pt'] != want and bad is None:
                    bad = (r['live'], want, r['pt'])
                expect_pt[r['live']] = want + len(r['x'])
            check('W629: a live run holds one job\'s points: each job\'s runs go on from its last number, 1, 2, 3, ... (%s)' % what,
                  bad is None and sorted(expect_pt) == [1, 3, 4, 5, 6],
                  'first mismatch: job, expected pt, got pt = %s; ends at %s' % (bad, sorted(expect_pt.items())))
            # W631 (#703): one autox.joined after the join's points: the jobs that kept points, in the join's order, each once,
            # listed by autox.jobs, with the one branch its joined points carry (a job is one run: every point of it has it)
            joins = [(i, e) for i, e in enumerate(evs) if e.get('ev') == 'autox.joined']
            listed = {tuple(j['key']) for e in events for j in e['jobs']}
            kept = joins[0][1]['jobs'] if joins else []
            keys = [tuple(j['key']) for j in kept]
            kept_branches = {}
            for _, r in joined_runs:
                if 'job' in r:
                    kept_branches.setdefault(r['job'], set()).add(r['br'])
            check('W631: one autox.joined follows the join\'s points: the jobs that kept points, in the join\'s order, each listed by autox.jobs once, each with the one branch its points carry (%s)' % what,
                  len(joins) == 1 and resets and joins[0][0] > resets[0] and keys and len(set(keys)) == len(keys) and set(keys) <= listed
                  and sorted(kept_branches) == list(range(1, len(kept) + 1))
                  and all(kept_branches[k + 1] == {j['branch']} for k, j in enumerate(kept)),
                  '%s %s %s' % (len(joins), keys, sorted(kept_branches.items())))
        finally:
            s.close()
    # W631: a run of one branch, follow_all_branches off, has no jobs to join and sends no autox.joined
    s = jobs_session(LORENZ, LORENZ_START)
    try:
        s.send(cmd='autox.run', **dict(LORENZ_RUN, follow_all_branches=False))
        evs, end = s.collect(autoxcompare.is_done, timeout=300 * SLOW)
        check('W631: a run of one branch (follow_all_branches off) sends no autox.joined',
              end.get('status') == 'ok' and not [e for e in evs if e.get('ev') == 'autox.joined'], str(end)[:200])
    finally:
        s.close()


def check_autox_repeated_branches():
    """W862 (#943): a cycle branch's end at a SNIC starts no equilibria already in the diagram. XPPAUT's demo lecar at Rinzel and
    Ermentrout's class-I values (tests/autox/ml_follow_all_snic.json): the cycles from the equilibria's Hopf point end on the SNIC at
    the equilibria's fold, which at newton.special_point_tolerance 1e-6 the same-point rule no longer calls the fold; the end lies on the
    equilibria's branch, so the diagram keeps three branches (the equilibria's two directions, the cycles), each once, and a note says why."""
    d = autoxcompare.read_description(autoxcompare.BASE / 'ml_follow_all_snic.json')
    options = {k: v for k, v in d['runs'][0]['autox'].items()}
    start = [dict(kind=kind, name=k, value=v) for group, kind in (('parameters', 'par'), ('initial_conditions', 'ic')) for k, v in d[group].items()]
    for threads in (1, 'auto'):
        s = jobs_session(d['model'], start, threads=None if threads == 'auto' else threads)
        try:
            autoxcompare.settle(s, d['runs'][0]['start']['settle'])
            s.send(cmd='autox.run', kind='equilibrium', replace_diagram=False, **options)
            evs, end = s.collect(jobs_done, timeout=300 * SLOW)
            pts = jobs_diagram(evs)
            notes = [n for n in jobs_notes(evs) if 'are not followed' in n]
            check('W862: the equilibria through a SNIC end already on the diagram\'s equilibrium branch are not run again: three branches, each once (threads %s)' % threads,
                  end.get('status') == 'ok' and sorted({abs(p[0]) for p in pts}) == [1, 2, 3] and len(pts) == 285, '%s, %d points' % (sorted({abs(p[0]) for p in pts}), len(pts)))
            check('W862: one note says why no job follows the end (threads %s)' % threads,
                  len(notes) == 1 and 'end of branch 3' in notes[0] and 'already holds' in notes[0], str(notes))
        finally:
            s.close()


def check_autox_branch_jobs():
    check_autox_live_jobs()
    check_autox_repeated_branches()
    s = jobs_session(LORENZ, LORENZ_START, env={'XPP_AUTOX_FAIL_CHILD_AT': '80'})
    try:  # the branch points' two branches fail at their 80th point, after their Hopf point (the 74th)
        s.send(cmd='autox.run', **LORENZ_RUN)
        evs, end = s.collect(jobs_done, timeout=300 * SLOW)
        errors = jobs_errors(evs)
        pts = jobs_diagram(evs)
        first_error = next((i for i, e in enumerate(evs) if jobs_errors([e])), None)
        first_points = next((i for i, e in enumerate(evs) if e.get('ev') == 'autox.diagram' and e.get('op') == 'add'
                             and any('live' not in r for r in e['runs'])), None)  # the join's points (those drawn live come as they are stored)
        check('W606: a job that fails ends alone: its reason is shown at once (the job, its start, its points, the option), the run ends ok',
              len(errors) == 2 and all('the job of steady states from the point at r = 1.0000001' in m and 'ended early after 80 points' in m
                                       and 'XPP_AUTOX_FAIL_CHILD_AT=80' in m for m in errors) and end.get('status') == 'ok'
              and first_error is not None and first_points is not None and first_error < first_points, str(errors) + str(end)[:200])
        check('W606: a failed job keeps its points, and the Hopf point it found before failing still starts its cycles (5 jobs, 366 points)',
              sorted({p[4] for p in pts}) == [1, 2, 3, 4, 5] and len(pts) == 366, '%s, %d points' % (sorted({p[4] for p in pts}), len(pts)))
        check('W606: the run counts only the jobs that ended early', jobs_notes(evs) and jobs_notes(evs)[-1:] == ['autoX: 2 of 5 jobs ended early (the messages above say why)'],
              str(jobs_notes(evs)))
        counts = [(e['running'], e['queued'], e['done']) for e in evs if e.get('ev') == 'autox.jobs']
        check('W606: the autox.jobs event counts the jobs running, queued and done, and ends at all of them done',
              counts and counts[-1] == (0, 0, 5) and all(sum(c) <= 5 for c in counts), str(counts))
    finally:
        s.close()

    for threads in (1, 'auto'):  # a limit of the whole run (the diagram's points) stops every job as Stop does, the error shown once
        s = jobs_session(LORENZ, LORENZ_START, env={'XPP_DIAGRAM_POINTS_LIMIT': '150'},
                         threads=None if threads == 'auto' else threads)
        try:
            s.send(cmd='autox.run', **LORENZ_RUN)
            evs, end = s.collect(jobs_done, timeout=300 * SLOW)
            errors = jobs_errors(evs) + ([end['error']] if end.get('error') else [])
            check('W606: an error of the whole run (the diagram\'s limit) is shown once, the finished jobs and the points so far kept (threads %s)' % threads,
                  len(errors) == 1 and 'holds 150 points' in errors[0] and len(jobs_diagram(evs)) == 150, str(errors) + ' %d points' % len(jobs_diagram(evs)))
            check('W606: it stops the other jobs as Stop does, and says how many (threads %s)' % threads,
                  any(n.startswith('autoX stopped: ') for n in jobs_notes(evs)), str(jobs_notes(evs)))
        finally:
            s.close()

    for threads, running in ((1, 1), ('auto', 2)):  # Stop: finished jobs kept, running ones keep their points, queued ones dropped
        s = jobs_session(STOPPED_MODEL, STOPPED_START, threads=threads)
        try:
            evs, end = stop_when_running(s, running, STOPPED_RUN)
            stop = [n for n in jobs_notes(evs) if n.startswith('autoX stopped: ')]
            found = re.fullmatch(r'autoX stopped: (\d+) of 2 jobs finished, (\d+) stopped, (\d+) never started', stop[0]) if stop else None
            got = tuple(int(g) for g in found.groups()) if found else ()
            check('W606: Stop counts the jobs finished, stopped and never started (threads %s: %s)' % (threads, got),
                  end.get('status') == 'stopped' and got and got[0] == 0 and got[1] + got[2] == 2 and (threads != 1 or got[2] >= 1),
                  str(jobs_notes(evs)) + str(end)[:200])
            check('W606: the points of the stopped jobs are kept, each as its job', len(jobs_diagram(evs)) >= 2 and len({p[4] for p in jobs_diagram(evs)}) == 2 - got[2],
                  str(len(jobs_diagram(evs))))
        finally:
            s.close()
    check_autox_stopped_replay()
    check_autox_stop_at_a_solve_replays()
    check_single_run_stop_at_a_solve_replays()
    check_periodic_stop_at_a_solve_replays()
    check_autox_branch_recordings()


def replayed_events(model, recording):
    """the events of a recording played by the core's own player over --server, and its silent play's exit code"""
    run = tempfile.mkdtemp(prefix='xppauto-replay')
    try:
        result = replay_recording(args.server, autoxcompare.ROOT / model, recording, run)
        return result.returncode, [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')], result.stderr
    finally:
        shutil.rmtree(run, ignore_errors=True)


def check_autox_stopped_replay():
    """a stopped run of branch jobs is recorded with how each job ended and replayed so: each job armed to its own point, the
    never-started ones not started: the same diagram and the same counts"""
    s = jobs_session(STOPPED_MODEL, STOPPED_START, record=True)
    try:
        evs, end = stop_when_running(s, 2, STOPPED_RUN)
        path = stopped_recording(s)
        with open(path, encoding='utf-8') as f:
            text = f.read()
        jobs = re.search(r'"abort":\{"what":"autox","branch":\d+,"point":\d+,"jobs":(\[.*?\])\}\}', text)
        check('W606: a stopped run is recorded with its jobs: each with its key and how it ended',
              jobs and '"key":[0]' in jobs.group(1) and '"key":[1]' in jobs.group(1) and '"state":"stopped"' in jobs.group(1), text[text.find('@steps'):][:600])
        replay = check_stopped_run_replays(path, evs, 'each job stopped at its recorded point: the same diagram', (0, 0, 2))
        check_recorded_jobs_refused(text)
    finally:
        s.close()


def stopped_recording(s):
    """the recording of a session that has run and been stopped, written; its path"""
    autoxcompare.completed(s, dict(cmd='recording.stop', file='stopped.recx'))
    return os.path.join(s.run, 'stopped.recx')


def check_stopped_run_replays(path, evs, what, counts_wanted):
    """the recording at `path` of the stopped run whose events are `evs` replays silently, to the same diagram and the same job
    counts (running, queued, done)"""
    code, replay, err = replayed_events(STOPPED_MODEL, path)
    errors = jobs_errors(replay) + [e['error'] for e in replay if e.get('ev') == 'done' and e.get('error')]
    check('W606: the stopped run replays: no error, silently too (exit %s), %s' % (code, what),
          code == 0 and not errors and jobs_diagram(replay) == jobs_diagram(evs) and len(jobs_diagram(evs)) > 2,
          '%s %s %d vs %d points' % (errors, err[-200:], len(jobs_diagram(replay)), len(jobs_diagram(evs))))
    last_done = [e for e in replay if e.get('ev') == 'done' and e.get('job')][-1]
    counts = lambda events: [(e['running'], e['queued'], e['done']) for e in events if e.get('ev') == 'autox.jobs'][-1]
    check('W606: the replay ends stopped, with the same jobs ended (running, queued, done)',
          last_done.get('status') == 'stopped' and counts(replay) == counts(evs) == counts_wanted, str(last_done)[:200] + str(counts(replay)) + str(counts(evs)))
    return replay


def check_autox_stop_at_a_solve_replays():
    """W750 (#829): where Stop lands in a job's first solves (a race at machine speed) never changes how the job ends: a job
    asked to Stop as its Nth solve begins (XPP_AUTOX_CANCEL_AT_SOLVE, so it lands there every time) ends on a repeat of its last
    stored point, from its third point on, and its recording replays to the same diagram. The jobs run one after another: the
    first is stopped, the second never starts."""
    for solve in (1, 2, 3):
        s = jobs_session(STOPPED_MODEL, STOPPED_START, env={'XPP_AUTOX_CANCEL_AT_SOLVE': str(solve)}, threads=1, record=True)
        try:
            s.send(cmd='autox.run', **STOPPED_RUN)
            evs, end = s.collect(jobs_done, timeout=120 * SLOW)
            points = jobs_diagram(evs)
            check('W750: a job stopped as its solve %d begins ends on a repeat of its last stored point, with three or more points' % solve,
                  end.get('status') == 'stopped' and len(points) >= 3 and points[-1][2:4] == points[-2][2:4], '%s %s' % (end.get('status'), points))
            check_stopped_run_replays(stopped_recording(s), evs, 'a Stop at solve %d: the same diagram' % solve, (0, 0, 1))
        finally:
            s.close()


# W751 (#830): the same run as STOPPED_RUN without follow_all_branches, a single run that is not a branch job
SINGLE_RUN = dict(kind='equilibrium', replace_diagram=False, **{'limits.steps': 1000000}, **{'output.every': 1000}, **{'limits.parameter_min': 0}, **{'limits.parameter_max': 1.5},
                  **{'step.initial': 1e-6}, **{'step.min': 1e-7}, **{'step.max': 1e-6})


def check_single_run_stop_at_a_solve_replays():
    """W751 (#830): W750's rule holds for a single run too, which is not a branch job: a Stop asked as its Nth solve begins
    (XPP_AUTOX_CANCEL_AT_SOLVE) ends on a repeat of its last stored point, from its third point on, and its recording replays to
    the same diagram. Without the rule the Stop in the second point's solve ended on the start, and the next one on an unstored
    point, so the recorded point count replayed to a different diagram."""
    for solve in (1, 2, 3):
        s = jobs_session(STOPPED_MODEL, STOPPED_START, env={'XPP_AUTOX_CANCEL_AT_SOLVE': str(solve)}, threads=1, record=True)
        try:
            s.send(cmd='autox.run', **SINGLE_RUN)
            evs, end = s.collect(lambda e: e.get('ev') == 'done', timeout=120 * SLOW)
            points = jobs_diagram(evs)
            check('W751: a single run stopped as its solve %d begins ends on a repeat of its last stored point, with three or more points' % solve,
                  end.get('status') == 'stopped' and len(points) >= 3 and points[-1][2:4] == points[-2][2:4], '%s %s' % (end.get('status'), points))
            check_single_run_replays(stopped_recording(s), evs, 'a Stop at solve %d: the same diagram' % solve)
        finally:
            s.close()


def check_single_run_replays(path, evs, what, model=STOPPED_MODEL):
    """the recording at `path` of a stopped single run whose events are `evs` replays silently to the same diagram, ending stopped"""
    code, replay, err = replayed_events(model, path)
    errors = jobs_errors(replay) + [e['error'] for e in replay if e.get('ev') == 'done' and e.get('error')]
    last_done = [e for e in replay if e.get('ev') == 'done'][-1]
    check('W751: the stopped single run replays: no error, silently too (exit %s), %s' % (code, what),
          code == 0 and not errors and jobs_diagram(replay) == jobs_diagram(evs) and len(jobs_diagram(evs)) > 2 and last_done.get('status') == 'stopped',
          '%s %s %d vs %d points %s' % (errors, err[-200:], len(jobs_diagram(replay)), len(jobs_diagram(evs)), str(last_done)[:200]))


# W752 (#831): a periodic run's Stop waits for two points too. Morris-Lecar at Rinzel and Ermentrout's class-II values
# (tests/autox/ode_lecar_orbit_hopf.json): its stable cycle lies on the family born at the Hopf point near 0.2624, and the
# run starts from that cycle's stored orbit, so no steady run finds the Hopf point first and the hook (process-wide) reaches
# only this run
PERIODIC_MODEL = 'examples/ode/lecar.odex'
PERIODIC_START = [dict(kind='par', name=n, value=v) for n, v in (('iapp', 0.3), ('v3', 0), ('v4', 0.3), ('gca', 1.1), ('phi', 0.2))] + [
    dict(kind='ic', name='v', value=-0.144), dict(kind='ic', name='w', value=0.03)]
# mesh.adapt_every 0: a Stop at a step that adapts the mesh ends on the re-meshed point of the same parameter, which is no repeat
# of the stored one (its orbit norm differs in the last digits), so the check keeps the mesh as it is
PERIODIC_NUMERICS = dict(**{'step.initial': 0.01}, **{'step.min': 1e-5}, **{'step.max': 0.01}, **{'limits.steps': 200}, **{'output.every': 10}, **{'limits.parameter_min': 0.1},
                         **{'limits.parameter_max': 0.4}, **{'mesh.intervals': 15}, max_branch_switches=0, **{'mesh.adapt_every': 0})


def periodic_session(env):
    """A server on lecar with autoX open, recording from its start, the cycle settled and one period integrated (the orbit a
    Periodic start from the current state takes), single-threaded, its autoX options set"""
    s = Server(args.server, autoxcompare.ROOT / PERIODIC_MODEL, env=env)
    autoxcompare.completed(s)
    autoxcompare.completed(s, dict(cmd='settings.configure', group='general', values={'threads': '1'}))
    autoxcompare.completed(s, dict(cmd='recording.start'))
    autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
    autoxcompare.set_values(s, PERIODIC_START)
    autoxcompare.settle(s, 100, 20)
    autoxcompare.completed(s, dict(cmd='autox.open'))
    autoxcompare.completed(s, dict(cmd='autox.configure_axes', parameter1='iapp'))
    autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **PERIODIC_NUMERICS))
    return s


def check_periodic_stop_at_a_solve_replays():
    """W752 (#831): W750 and W751's rule holds for a periodic run: a Stop asked as its Nth solve begins (XPP_AUTOX_CANCEL_AT_SOLVE,
    counted once per continuation point of the boundary-value continuation) ends on a repeat of its last stored point, from its
    third point on, and its recording replays to the same diagram"""
    for solve in (1, 2, 3):
        s = periodic_session({'XPP_AUTOX_CANCEL_AT_SOLVE': str(solve)})
        try:
            s.send(cmd='autox.run', kind='periodic')
            evs, end = s.collect(lambda e: e.get('ev') == 'done', timeout=120 * SLOW)
            points = jobs_diagram(evs)
            check('W752: a periodic run stopped as its solve %d begins ends on a repeat of its last stored point, with three or more points' % solve,
                  end.get('status') == 'stopped' and len(points) >= 3 and points[-1][2:4] == points[-2][2:4], '%s %s' % (end.get('status'), points))
            check_single_run_replays(stopped_recording(s), evs, 'a periodic run stopped at solve %d: the same diagram' % solve, PERIODIC_MODEL)
        finally:
            s.close()


def check_recorded_jobs_refused(text):
    """W618 (#689): a recorded run's jobs list is read whole, and a list a run cannot make is refused at its step, with its place
    and why, nothing played: over what a run holds (XPP_DIAGRAM_POINTS_LIMIT=1 makes that 6 jobs), a key longer than that, a
    negative key element, an unknown state, a stopped job without its point, an empty list, a list that is not one"""
    job = lambda key, state='finished', point='': '{"key":[%s],"state":"%s"%s}' % (key, state, point)
    # where each job stopped is the race the Stop ran (W58: no check on machine speed), so its point is any number
    found = re.search(r'"jobs":\[\{"key":\[0\],"state":"stopped","point":\d+\},\{"key":\[1\],"state":"stopped","point":\d+\}\]', text)
    assert found, 'the recording lists its two stopped jobs'
    listed = found.group(0)
    cases = [
        ('over what a run holds', {'XPP_DIAGRAM_POINTS_LIMIT': '1'}, '"jobs":[%s]' % ','.join(job(str(i)) for i in range(7)),
         r'it lists more jobs than a run of branch jobs makes \(6 at most\)'),
        ('a key longer than that', {'XPP_DIAGRAM_POINTS_LIMIT': '1'}, '"jobs":[%s]' % job(','.join(['0'] * 7)),
         r"a job's key is longer than the jobs a run makes"),
        ('a negative key element', {}, '"jobs":[%s]' % job('-1', 'stopped', ',"point":2'),
         r"a job's key holds -1, not a point number"),
        ('an unknown state', {}, '"jobs":[%s]' % job('0', 'bogus'), r"a job's state \"bogus\" is not finished, stopped or never_started"),
        ('a stopped job without its point', {}, '"jobs":[%s]' % job('0', 'stopped'), r'a stopped job has no point'),
        ('an empty list', {}, '"jobs":[]', r'its jobs list is empty'),
        ('a list that is not one', {}, '"jobs":5', r'its jobs is not a list'),
    ]
    tmp = tempfile.mkdtemp(prefix='xppauto-jobs')
    try:
        for name, extra, jobs_text, reason in cases:
            path = os.path.join(tmp, 'bad.recx')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(text.replace(listed, jobs_text))
            result = subprocess.run([os.path.abspath(args.server), path, '--silent', '--yes'], cwd=tmp, env=dict(os.environ, **extra),
                                    capture_output=True, text=True, encoding='utf-8', timeout=120 * SLOW)
            refused = re.search(r'bad\.recx:\d+: step \d+ cannot be played: it has an invalid recorded interruption: ' + reason, result.stderr)
            check('W618: a recorded run with %s is refused at its step, with its place and why, and nothing is played (exit %s)' % (name, result.returncode),
                  refused is not None and result.returncode == 1 and 'autoX stopped' not in result.stderr, result.stderr[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_autox_branch_recordings():
    """examples/recordings/lorenz_follow_off.recx and lorenz_follow_on.recx: the Lorenz equations (AUTO-07p's lrz demo), the branch
    point at r = 1 and the Hopf point at r = 24.74, run one branch after another from their points (off), or all of them as one run
    (on, 5 jobs): each plays to its end, silently and over --server, to the diagram its own commands give"""
    for name, jobs in (('lorenz_follow_off', 0), ('lorenz_follow_on', 5)):
        path = str(autoxcompare.ROOT / 'examples' / 'recordings' / (name + '.recx'))
        with open(path, encoding='utf-8') as f:
            _, _, steps, written, computed = read_recx(f.read())
        s = jobs_session(LORENZ, LORENZ_START)
        try:  # the recorded commands run live
            live = []
            for step, _ in steps:
                if step['cmd']['cmd'] in ('autox.open', 'autox.configure_axes'):
                    continue
                s.send(**step['cmd'])
                got, end = s.collect(jobs_done, timeout=300 * SLOW)
                live += got
                if jobs_errors(got) or end.get('error'):
                    break
        finally:
            s.close()
        code, replay, err = replayed_events(LORENZ, path)
        errors = jobs_errors(replay) + [e['error'] for e in replay if e.get('ev') == 'done' and e.get('error')]
        labelled = {p['sym'] for p in autoxcompare.Diagram().apply(replay).points}
        check('%s.recx: follow_all_branches is in its commands, it plays silently (exit %s) and over --server with no error' % (name, code),
              written == computed and code == 0 and not errors and any(step['cmd'].get('follow_all_branches') is (jobs > 0)
                                                                         for step, _ in steps), '%s %s' % (errors, err[-200:]))
        check('%s.recx: it replays to the diagram its commands give, byte for byte (%d points), with its branch point and Hopf point, in %s'
              % (name, len(jobs_diagram(live)), 'jobs 1..5' if jobs else 'no jobs'),
              jobs_diagram(replay) == jobs_diagram(live) and len(jobs_diagram(live)) > 200 and {'BP', 'HB'} <= labelled
              and sorted({p[4] for p in jobs_diagram(replay)}) == (list(range(1, jobs + 1)) if jobs else [0]),
              '%d vs %d points, %s, %s' % (len(jobs_diagram(replay)), len(jobs_diagram(live)), labelled, sorted({p[4] for p in jobs_diagram(replay)})))


def check_autox_registry():
    """W516: the auto.* commands: a good call with its result, a refused argument with its message, and the old forms unknown"""
    folder = tempfile.mkdtemp(prefix='xppauto-registry')
    shutil.copy(autoxcompare.ROOT / 'examples/ode/lecar.odex', folder)
    s = Server(args.server, os.path.join(folder, 'lecar.odex'))

    def call(**c):
        s.send(**c)
        evs, _ = s.collect(stops_done)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        return evs, done
    try:
        autoxcompare.completed(s)
        autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info', 'autox.options']))
        _, done = call(cmd='autox.run', kind='equilibrium')
        check('autox.run: autoX not open is refused naming autox.open', done['status'] == 'error' and 'autox.open' in done['error'], str(done))
        evs_open, done = call(cmd='autox.open')
        check('autox.open: the window opens', done['status'] == 'ok' and done['result'] == {'open': True}, str(done))
        d = autoxcompare.read_description(autoxcompare.BASE / 'ode_lecar.json')
        diagram = autoxcompare.Diagram().apply(evs_open)
        autoxcompare.restore_start(s, d['runs'][0], [], {})
        evs = autoxcompare.execute_run(s, d['runs'][0], diagram, {})
        check('autox.run: a steady run ends with its points and branches',
              any(e.get('ev') == 'done' and e.get('result', {}).get('points_computed', 0) > 5 and e['result']['branches_tracked'] == 1 for e in evs), str(evs[-2:])[:300])
        _, done = call(cmd='autox.run', kind='equilibrium')
        check('autox.run: a new start from the current state with a diagram needs replace_diagram', done['status'] == 'error'
              and 'replace_diagram' in done['error'], str(done))
        _, done = call(cmd='autox.run', kind='two_parameter', label=1)
        check('autox.run: a kind that does not fit the point is an error naming the kind, the label and the type',
              done['status'] == 'error' and 'two_parameter needs a point of type hopf' in done['error']
              and 'label 1 is an end point of a steady branch' in done['error'], str(done))
        _, done = call(cmd='autox.run', kind='equilibrium', switch=True, label=1)
        check('autox.run: a switch needs a branch point or period doubling', done['status'] == 'error' and 'switch' in done['error'], str(done))
        _, done = call(cmd='autox.run', kind='periodic', label=1, type='hopf', index=1)
        check('autox.run: two starts are refused', done['status'] == 'error' and 'At most one of' in done['error'], str(done))
        _, done = call(cmd='autox.run', kind='homoclinic', unstable_dimension=1, stable_dimension=2)
        check('autox.run: homoclinic dimensions must add up to the variables', done['status'] == 'error'
              and 'must add up to the number of variables, 2' in done['error'] and 'unstable_dimension (1)' in done['error'], str(done))
        grab_events, done = call(cmd='autox.grab', type='hopf', index=1)
        check('autox.grab: the 1st hopf', done['status'] == 'ok' and done['result']['type'] == 'hopf', str(done))
        before_numerics = next(e for e in call(cmd='events.subscribe', events=['autox.options'])[0] if e.get('ev') == 'autox.options')['numerics']
        evs, done = call(cmd='autox.run', kind='periodic', type='hopf', index=1, **{'limits.steps': 10}, **{'mesh.intervals': 10})
        starts = [e['start'] for e in grab_events if e.get('ev') == 'autox.info' and e.get('start')]
        check('autox.run: a periodic run from the 1st hopf computes; autoxinfo says the kinds that fit the grabbed point',
              done['status'] == 'ok' and done['result']['points_computed'] > 2
              and any(x['type'] == 'hopf' and x['kinds'] == ['equilibrium', 'periodic', 'two_parameter'] for x in starts), str(done)[:200] + str(starts)[:200])
        after_numerics = next(e for e in call(cmd='events.subscribe', events=['autox.options'])[0] if e.get('ev') == 'autox.options')['numerics']
        check('autox.run: the options given hold for that run only', after_numerics == before_numerics and before_numerics['limits.steps'] != 10,
              str((before_numerics['limits.steps'], after_numerics['limits.steps'])))
        _, done = call(cmd='autox.grab', label=999999)
        check('autox.grab: an unknown label is refused', done['status'] == 'error' and 'no point labelled 999999' in done['error'], str(done))
        _, done = call(cmd='autox.grab', label=1, type='hopf', index=1)
        check('autox.grab: a label and a type are refused', done['status'] == 'error' and 'At most one of' in done['error'], str(done))
        for script_cmd in ('autox.script', 'autox.run_script'):
            _, done = call(cmd=script_cmd)
            check('W306 %s: a session opened with no .autox script says so' % script_cmd, done['status'] == 'error' and 'no autoX script is open' in done['error'], str(done))
        _, done = call(cmd='autox.fit')
        check('autox.fit: the view ranges are the result', done['status'] == 'ok' and done['result']['window'] == 'diagram_1'
              and done['result']['x_range'][0] < done['result']['x_range'][1], str(done))
        _, done = call(cmd='autox.zoom_in', x_min=0, x_max=0.05, y_min=-0.5, y_max=0)
        check('autox.zoom_in: the box is the view', done['result']['x_range'] == [0, 0.05] and done['result']['y_range'] == [-0.5, 0], str(done))
        _, done = call(cmd='autox.zoom_in', x_min=1, x_max=0, y_min=-0.5, y_max=0)
        check('autox.zoom_in: an unordered box is refused', done['status'] == 'error' and 'x_min' in done['error'], str(done))
        _, done = call(cmd='autox.scroll', dx=0.01, dy=0.1)
        check('autox.scroll: the ranges move', abs(done['result']['x_range'][0] - 0.01) < 1e-12 and abs(done['result']['x_range'][1] - 0.06) < 1e-12, str(done))
        _, done = call(cmd='autox.set_display', x_range=[0.02, 0.04], y_range=[])
        check('autox.set_display: a zoom for x, the whole range for y', done['result']['x_range'] == [0.02, 0.04] and done['result']['y_range'] == [], str(done))
        _, done = call(cmd='autox.set_display', x_range=[3, 3])
        check('autox.set_display: a bad range is refused', done['status'] == 'error', str(done))
        _, done = call(cmd='autox.configure_axes', plot_type='norm', x_min=1, x_max=0)
        check('autox.configure_axes: ranges in order', done['status'] == 'error' and 'x_min' in done['error'].lower().replace('xmin', 'x_min'), str(done))
        _, done = call(cmd='autox.configure_marks', parameters=['iapp', 'T'], values=[0.02])
        check('autox.configure_marks: parameters and values of one length', done['status'] == 'error' and '2 parameters but 1 values' in done['error'], str(done))
        _, done = call(cmd='autox.configure_marks', parameters=['iapp', 'T'], values=[0.02, 30])
        check('autox.configure_marks: the marks are set', done['status'] == 'ok' and done['result'] == {'marks_count': 2}, str(done))
        _, done = call(cmd='autox.configure_numerics', **{'output.detail': 'loud'})
        check('autox.configure_numerics: a level is a name', done['status'] == 'error' and 'loud' in done['error'], str(done))
        _, done = call(cmd='autox.configure_numerics', **{'one_way_branch_switch': True}, **{'output.detail': 'extensive'}, special_points={'cusp': False})
        check('autox.configure_numerics: the levels and the boolean are set', done['status'] == 'ok', str(done))
        _, done = call(cmd='autox.export_data', target='diagram', file='w516.csv')
        check('autox.export_data: target diagram with a file writes it and says how many points', done['status'] == 'ok'
              and done['result']['points_written'] > 5 and (glob.glob(os.path.join(folder, 'w516*.csv')) or glob.glob(os.path.join(s.run, 'w516*.csv'))), str(done))
        _, done = call(cmd='autox.export_data', target='diagram', file='../w516.csv')
        check('autox.export_data: a file name is a base name', done['status'] == 'error', str(done))
        _, done = call(cmd='autox.export_data', file='w516.csv')
        check('autox.export_data: a target is required', done['status'] == 'error' and 'target' in done['error'], str(done))
        _, done = call(cmd='autox.export_data', target='csv', file='w516b.csv')
        check('autox.export_data: a target outside its choices is refused', done['status'] == 'error', str(done))
        _, done = call(cmd='settings.configure', group='general', values={'threads': '1'})
        check('settings.configure: a count', done['status'] == 'ok' and done['result']['values']['threads'] == 1, str(done))
        _, done = call(cmd='settings.configure', group='general', values={'threads': '2', 'log_level': '"loud"'})
        _, now = call(cmd='settings.get')
        check('settings.configure: one bad value refuses the whole command', done['status'] == 'error' and now['result']['threads'] == 1, str(done))
        for old in ({'cmd': 'autox', 'op': 'grab', 'label': 1}, {'cmd': 'autox', 'op': 'set', 'numerics': {}}, {'cmd': 'autox', 'op': 'restart', 'label': 1}):
            s.send(**old)
            evs, _ = s.collect(stops_done)
            check('the old form %s is an unknown command' % json.dumps(old),
                  any('Unknown command' in e.get('error', '') for e in evs), str(evs)[:200])
    finally:
        s.close()
        shutil.rmtree(folder, ignore_errors=True)
    # a model whose autoX equations use t is refused, naming each equation's line
    with tempfile.TemporaryDirectory() as folder:
        model = os.path.join(folder, 'timed.odex')
        with open(model, 'w') as f:
            f.write(versioned("par a = 0.5\nfun g(u) = u*t\nx' = -x + a + sin(t)\ny' = g(y) - y\nz' = -z\ninit x = 0, y = 0, z = 0\n"))
        s = Server(args.server, model)
        try:
            autoxcompare.completed(s)
            autoxcompare.completed(s, dict(cmd='autox.open'))
            _, done = call(cmd='autox.run', kind='equilibrium', replace_diagram=False)
            check('autox.run: equations that use t are refused with each one\'s file and line',
                  done['status'] == 'error' and "x' (" in done['error'].lower() and "y' (" in done['error'].lower() and "z' (" not in done['error'].lower()
                  and 'timed.odex:4' in done['error'] and 'timed.odex:5' in done['error'] and done.get('line') == 4, str(done))
        finally:
            s.close()


def check_autox_periodic_start_kind():
    d = autoxcompare.read_description(autoxcompare.BASE / 'ode_lecar.json')
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
        autoxcompare.restore_start(s, d['runs'][0], [], {})
        for r in d['runs']:
            autoxcompare.execute_run(s, r, diagram, {})
        s.send(cmd='autox.run', kind='periodic', label=1)
        evs, _ = s.collect(stops_done)
        errors = [e for e in evs if e.get('error')]
        check('stops autoX periodic from a steady EP', len(errors) == 1
              and 'periodic needs a point of type hopf' in errors[0]['error'] and 'label 1 is an end point of a steady branch' in errors[0]['error'], str(errors))
    finally:
        s.close()


def check_fit_stops():
    for name, parameters, maxiter, words in [
            ('maxiter', 'a', 1, ['maxiter = 1', 'chisq', 'tol', 'last iterate']),
            ('singular', 'a,b', 50, ['Singular matrix', 'lambda', 'b', 'column 2 of 2'])]:
        s = Server(args.server, os.path.join(STOPS_DIR, 'fit.odex'))
        try:
            autoxcompare.completed(s)
            with open(os.path.join(s.run, 'fit.dat'), 'w') as f:
                f.write(''.join('%d %.17g\n' % (i, math.exp(0.5*i)) for i in range(6)))
            s.send(cmd='fit.parameters',variables=['x'],parameters=parameters.split(','),tolerance=1e-12,points=6,columns=2,data_columns=[2],epsilon=1e-6,**{'max_iterations': maxiter},file='fit.dat')
            evs,end=s.collect(stops_done)
            msgs = [e for e in evs if e.get('ev') in ('session.message', 'done')]
            text = ' | '.join(str(e) for e in msgs)
            check('stops fit ' + name, end is not None and all(w in text for w in words), text)
            if name == 'singular':
                errors = [e for e in msgs if e.get('error')]
                check('stops singular fit is one placed error', len(errors) == 1
                      and bool(errors[0].get('file')) and bool(errors[0].get('line')), str(errors))
        finally:
            s.close()



def check_event_count_note():
    s = Server(args.server, os.path.join(STOPS_DIR, 'events.odex'))
    try:
        autoxcompare.completed(s)
        s.send(cmd='run.initial')
        evs, end = s.collect(stops_done)
    finally:
        s.close()  # Joins stderr's reader before inspecting a log note.
    text = ''.join(s.log)
    check('stops event count: the incomplete step says how many, where and what was omitted',
          end is not None and re.search(r'more than 3 events inside one step at t =', text)
          and 'step was taken without the later ones' in text, text)


def check_autox_restart_file_stops():
    s = Server(args.server, os.path.join(STOPS_DIR, 'autox_start.odex'))
    try:
        autoxcompare.completed(s)
        autoxcompare.open_autox(s)
        autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'limits.parameter_min': -2, 'limits.parameter_max': 2, 'limits.steps': 4}))
        evs = autoxcompare.run_any(s, 's')
        snapshot = os.path.join(s.run, 'base.snapx')
        autoxcompare.completed(s, dict(cmd='session.save_as', file='base.snapx', data=False))
        with zipfile.ZipFile(snapshot) as z:
            members = {n: z.read(n) for n in z.namelist()}
        # A3: corrupt input is refused by the all-or-nothing session reader,
        # before autoX can reach a short restart read (also unit-tested directly).
        short = dict(members)
        short['autox/solutions.s'] = short['autox/solutions.s'].rsplit(b'\n', 2)[0] + b'\n'
        path = os.path.join(s.run, 'short.snapx')
        with zipfile.ZipFile(path, 'w') as z:
            for name, value in short.items():
                z.writestr(name, value)
        s.send(cmd='session.open_model', file=path)
        evs, _ = s.answer_asks(stops_done, {'choice': lambda e: dict(key='d')})
        errors = [e for e in evs if e.get('error')]
        check('stops autoX A3: a short solution is rejected at its file line, with the label',
              len(errors) == 1 and 'label' in errors[0]['error']
              and 'solutions.s' in errors[0].get('file', '') and errors[0].get('line', 0) > 0
              and not any(e.get('ev') == 'hello' for e in evs), str(errors))
        # A2: a valid empty solution stream has no label 1, even though the diagram does.
        missing = dict(members)
        missing['autox/solutions.s'] = b''
        path = os.path.join(s.run, 'missing.snapx')
        with zipfile.ZipFile(path, 'w') as z:
            for name, value in missing.items():
                z.writestr(name, value)
        s.send(cmd='session.open_model', file=path)
        evs, _ = s.answer_asks(stops_done, {'choice': lambda e: dict(key='d')})
        s.send(cmd='autox.run', kind='equilibrium', label=1)
        evs, _ = s.collect(stops_done)
        errors = [e for e in evs if e.get('error')]
        check('stops autoX A2: a missing restart label is one placed error',
              len(errors) == 1 and 'restart label 1 is not in' in errors[0]['error']
              and bool(errors[0].get('file')) and errors[0].get('line', 0) > 0, str(errors))
    finally:
        s.close()


def check_autox_multiplier_note():
    d = autoxcompare.read_description(autoxcompare.BASE / 'ode_lecar.json')
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
        diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
        autoxcompare.restore_start(s, d['runs'][0], [], {})
        autoxcompare.execute_run(s, d['runs'][0], diagram, {})
        r = copy.deepcopy(d['runs'][1])
        r['autox'].update(**{'mesh.intervals': 2}, **{'mesh.collocation_points': 2}, **{'limits.steps': 50}, **{'step.initial': 0.05}, **{'step.max': 0.1})
        # The coarse mesh intentionally loses the unit Floquet multiplier.
        evs = autoxcompare.execute_run(s, r, diagram, {})
        notes = [n for e in evs if e.get('ev') == 'autox.info' for n in e.get('notes', [])]
        check('stops autoX A8: inaccurate Floquet multipliers name the point and mesh fix',
              any(re.search(r'Br \d+ Pt \d+: the Floquet multipliers are inaccurate', n)
                  and 'mesh.intervals or mesh.collocation_points' in n and 'detection are off' in n for n in notes), str(notes))
    finally:
        s.close()


# the point types whose steady state starts a periodic orbit, so keep the period (autox_evd.cpp addbif)
HOPF_TYPES = ('hopf', 'zero_hopf', 'generalized_hopf')


def check_autox_frozen_time():
    """W867 (#949): a model whose equations use t is refused without the continuation.frozen_time option, the refusal naming
    the option; with it, the run holds t at that value, says so once in its log, and its first point solves the equations
    at that t (the residual is zero there, and not at t = 0). examples/ode/fhn.odex is XPPAUT's forced FitzHugh-Nagumo demo:
    s(t) = al*sin(omega*t), omega 2, so at t = pi/4 the forcing is al, and at t = 0 it is 0."""
    frozen = math.pi / 4
    alpha, a, eps, gamma, i0 = 0.5, 0.25, 0.05, 1.0, 0.25
    s = Server(args.server, autoxcompare.ROOT / 'examples/ode/fhn.odex')
    try:
        autoxcompare.completed(s)
        autoxcompare.completed(s, dict(cmd='autox.open'))
        autoxcompare.completed(s, dict(cmd='value.set_parameters', values={'al': alpha}))
        s.send(cmd='autox.run', kind='equilibrium', replace_diagram=False)
        _, done = s.collect(stops_done)
        check('W867: without the option, a run of a model that uses t is refused, naming continuation.frozen_time',
              done is not None and done.get('status') == 'error' and 'continuation.frozen_time' in done.get('error', ''), str(done)[:300])
        set_done = autoxcompare.completed(s, dict(cmd='options.configure', group='continuation', values={'frozen_time': repr(frozen)}))
        check('W867: options.configure sets continuation.frozen_time', any(e.get('ev') == 'done' and e.get('status') == 'ok' for e in set_done), str(set_done)[-300:])
        s.send(cmd='autox.run', kind='equilibrium', replace_diagram=True)
        evs, done = s.collect(stops_done)
        check('W867: with the option, the run is made', done is not None and done.get('status') == 'ok', str(done)[:300])
        logged = [e for e in evs if 'holds t at continuation.frozen_time' in json.dumps(e)]
        check('W867: the run says once what t it holds, the option and the equations that use t',
              len(logged) == 1 and 'continuation.frozen_time = 0.7853981633974' in json.dumps(logged[0]) and "v' (" in json.dumps(logged[0]).lower() and "w' (" not in json.dumps(logged[0]).lower(), str(logged[0].get('lines', [])[:2]) if logged else 'no event')
        rows = autoxcompare.diagram_rows(autoxcompare.session_diagram(s))
        first = [r for r in rows if r['calc'] == 'equilibrium' and abs(int(r['ibr'])) == 1 and abs(int(r['ntot'])) == 1]
        check('W867: the frozen run has its first point', len(first) == 1, str(first)[:300])
        if len(first) != 1:
            return
        cols = {k.lower(): k for k in first[0]}
        v, w = float(first[0][cols['u0.v']]), float(first[0][cols['u0.w']])

        def residual(t):
            return (v * (1 - v) * (v - a) - w + alpha * math.sin(2 * t) + i0, eps * (v - gamma * w))

        at_frozen = residual(frozen)
        at_zero = residual(0.0)
        check('W867: the first point solves the equations at the frozen t (residual near zero)',
              max(abs(x) for x in at_frozen) < 1e-6, str(at_frozen))
        check('W867: at t = 0 the same point is not a solution of the model',
              abs(at_zero[0]) > 0.1, str(at_zero))
    finally:
        s.close()


def check_autox_first_point_stability():
    """W858 (#939): a fresh steady run's first point is stored with the eigenvalues of its own Jacobian and the stability
    they give (never the zeros of "not computed" read as unstable), and a steady state has no period: nan in the
    session file and in the diagram CSV that autox.export_data writes."""
    d = autoxcompare.read_description(autoxcompare.BASE / 'ode_lecar.json')
    s = Server(args.server, autoxcompare.ROOT / d['model'])
    try:
        autoxcompare.completed(s)
        diagram = autoxcompare.Diagram().apply(autoxcompare.open_autox(s))
        autoxcompare.restore_start(s, d['runs'][0], [], {})
        autoxcompare.execute_run(s, d['runs'][0], diagram, {})
        rows = autoxcompare.diagram_rows(autoxcompare.session_diagram(s))
        steady = [r for r in rows if r['calc'] == 'equilibrium']
        first = [r for r in steady if abs(int(r['ibr'])) == 1 and abs(int(r['ntot'])) == 1]
        check('W858: a fresh steady run has its first point and it is the only one at point 1', len(first) == 1, str(first))
        if len(first) != 1:
            return
        row = first[0]
        eigen = [complex(float(row[k]), float(row['evi' + k[3:]])) for k in row if k.startswith('evr')]
        check('W858: the first point has its eigenvalues (not zeros)', any(abs(z) > 0 for z in eigen), str(eigen))
        stable = all(abs(z) < 1 for z in eigen)
        check('W858: the first point is stable exactly when its eigenvalues are inside the unit circle (sign of point 1)',
              (int(row['ntot']) < 0) == stable, '%s %s' % (row['ntot'], eigen))
        # a Hopf point keeps the period of the orbit it starts (autox_evd.cpp addbif)
        check('W858: a steady state has no period: nan for every equilibrium point that is not a Hopf point',
              all(r['per'] == 'nan' for r in steady if r['itp'] not in HOPF_TYPES), str([r['per'] for r in steady][:5]))
        s.send(cmd='autox.export_data', target='diagram', file='w858_first.csv')
        _, done = s.collect(lambda e: e.get('ev') == 'done')
        check('W858: autox.export_data writes the diagram CSV', done is not None and done.get('status') == 'ok', str(done))
        if done is None or done.get('status') != 'ok':
            return
        path = done['result']['file']
        if not os.path.isabs(path):
            path = os.path.join(autoxcompare.ROOT / d['model'], '..', path)
        with open(path, newline='') as f:
            csv_rows = list(csv.DictReader(f))
        first_csv = [r for r in csv_rows if r['branch'] == '1' and r['point'] == '1']
        check('W858: the CSV first point reads stable exactly when its eigenvalues are inside the unit circle',
              len(first_csv) == 1 and first_csv[0]['stability'] == ('stable' if stable else 'unstable'), str(first_csv))
        # a periodic run's first point (a Hopf start of ode_lecar's cycles): its own Floquet multipliers, and the stability
        # they give, the multiplier 1 counted as AUTO-07p counts it (periodic.f90:2031: the tolerance 1e-5 of the circle)
        autoxcompare.restore_start(s, d['runs'][1], [], {})
        autoxcompare.execute_run(s, d['runs'][1], diagram, {})
        autoxcompare.completed(s, dict(cmd='session.get_state'))
        rows = autoxcompare.diagram_rows(autoxcompare.session_diagram(s))
        orbit = [r for r in rows if r['calc'] == 'periodic' and abs(int(r['ntot'])) == 1]
        check('W858: a periodic run\'s first point has its own Floquet multipliers (not zeros)', len(orbit) == 1
              and any(float(r[k]) != 0 for r in orbit for k in r if k.startswith('evr')), str(orbit)[:200])
        if len(orbit) == 1:
            # a Hopf start is critical (W858, #939): its multipliers sit on the circle, so its sign is the next point's, the
            # stability of its cycles as the amplitude goes to zero; the multipliers themselves stay the computed ones
            after = [r for r in rows if r['calc'] == 'periodic' and abs(int(r['ntot'])) == 2 and r['ibr'] == orbit[0]['ibr']]
            check('W858: a Hopf start\'s first point has the sign of the branch\'s next point (the limit of its cycles\' stability)',
                  len(after) == 1 and (int(orbit[0]['ntot']) < 0) == (int(after[0]['ntot']) < 0),
                  '%s %s' % (orbit[0]['ntot'], [r['ntot'] for r in after]))
        check('W858: the CSV writes an equilibrium period as nan (not applicable)',
              csv_rows and all(r['period'] == 'nan' for r in csv_rows if r['type'] not in HOPF_TYPES), str([r['period'] for r in csv_rows][:5]))
    finally:
        s.close()


class DiagramTypesOfRuns:
    """compute()'s observer: the type (`ty`) each point of a description's runs is reported with, from the `autox.diagram`
    events of the runs (a run's points are its `pt` and the points its `x` lists, as the page reads them)."""
    def __init__(self):
        self.types = {}
        self.calcs = {}
    def created(self, s):
        pass
    def ready(self, s):
        pass
    def finished(self, s, r, events, ranges):
        for e in events:
            if e.get('ev') != 'autox.diagram':
                continue
            for run in e.get('runs', []):
                for i in range(len(run.get('x', []))):
                    point = (abs(run['br']), abs(run['pt']) + i)
                    self.types[point] = run['ty']
                    self.calcs[point] = run.get('calc')


def check_autox_not_applicable():
    """W866 (#947): a boundary value branch's and a homoclinic branch's points have no stability: AUTO-07p writes their sign +
    (read as unstable), but the diagram the protocol sends reports each of them as ty 5 (not applicable, stable false), and
    the steady states of the same run keep ty 1 to 4."""
    for name, kinds in (('tstauto_exp', {'boundary_value'}), ('explicit_homoclinic', {'homoclinic'})):
        d = autoxcompare.read_description(autoxcompare.BASE / (name + '.json'))
        seen = DiagramTypesOfRuns()
        data = autoxcompare.compute(args.server, d, 1, observer=seen)[0]
        rows = autoxcompare.diagram_rows(data)
        special = [r for r in rows if r['calc'] in kinds]
        check('W866: %s has points of a %s branch' % (name, '/'.join(sorted(kinds))), len(special) > 0, str(rows[:2])[:200])
        key = lambda r: (abs(int(r['ibr'])), abs(int(r['ntot'])))
        types = [seen.types.get(key(r), 'missing') for r in special]
        check('W866: every point of the %s branch is reported ty 5 (not applicable), not unstable' % name,
              len(types) > 0 and all(t == 5 for t in types), str(types[:5]))
        check('W866: every point of the %s branch names its kind (calc %s)' % (name, '/'.join(sorted(kinds))),
              all(seen.calcs.get(key(r)) in kinds for r in special), str([seen.calcs.get(key(r)) for r in special][:5]))
        steady = [r for r in rows if r['calc'] == 'equilibrium']
        check('W866: the steady states of %s keep ty 1 to 4' % name,
              all(seen.types.get(key(r)) in (1, 2, 3, 4) for r in steady),
              str([seen.types.get(key(r)) for r in steady][:5]))


def check_autox_orbit_first_points():
    """W858 (#939): a two-parameter curve of period doublings starts at the one-parameter cycle branch's PD point, the same
    orbit: its first point takes that point's Floquet multipliers, as stored (not zeros, not a second computation)."""
    d = autoxcompare.read_description(autoxcompare.BASE / 'hill_cycles_pd.json')
    data = autoxcompare.compute(args.server, d, 1)[0]
    rows = autoxcompare.diagram_rows(data)
    label = [r for r in rows if r['calc'] == 'periodic' and r['itp'] == 'period_doubling']
    curve = [r for r in rows if r['calc'] == 'period_doubling' and abs(int(r['ntot'])) == 1]
    keys = sorted(k for k in rows[0] if k.startswith('evr'))
    values = lambda r: [complex(float(r[k]), float(r['evi' + k[3:]])) for k in keys]
    check('W858: a PD curve\'s first point has the multipliers of the PD point it starts at (the same orbit, not zeros)',
          len(label) >= 1 and len(curve) >= 1 and any(z != 0 for z in values(curve[0]))
          and all(abs(a - b) <= 1e-9 for a, b in zip(values(curve[0]), values(label[0]))),
          '%s vs %s' % (str(values(label[0]) if label else None)[:160], str(values(curve[0]) if curve else None)[:160]))
    check('W858: the PD curve\'s first point is stable exactly when its multipliers are inside the circle',
          len(curve) >= 1 and (int(curve[0]['ntot']) < 0) == all(abs(z) <= 1 + 1e-5 for z in values(curve[0])), str(curve[:1])[:200])


def check_autox_singular_pivot():
    s = Server(args.server, os.path.join(STOPS_DIR, 'autox_singular.odex'))
    try:
        autoxcompare.completed(s)
        s.send(cmd='run.initial')
        evs, _ = s.collect(stops_done)
        autoxcompare.completed(s, dict(cmd='events.subscribe', events=['autox.info']))
        autoxcompare.open_autox(s)
        autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'limits.parameter_min': -1, 'limits.parameter_max': 1, 'limits.steps': 4, 'step.adapt_every': 0, 'newton.max_iterations': 1, 'newton.state_tolerance': 1e-30, 'newton.parameter_tolerance': 1e-30}))
        evs = autoxcompare.run_any(s, 'p')
        stops = [e['stop'] for e in evs if e.get('ev') == 'autox.info' and e.get('stop')]
        check('stops autoX A7: a singular periodic solve names its pivot and bound',
              bool(stops) and 'singular' in stops[-1]['text']
              and re.search(r'smallest pivot [^ ]+ < 1e-30', stops[-1]['text'])
              and stops[-1]['br'] == 1 and stops[-1]['pt'] > 0, str(stops))
    finally:
        s.close()


# a choice's value is no text a user reads: its label is derived from it (choiceLabel), so only the words above are checked
USER_TEXT_KEYS = {'label', 'name', 'description', 'help', 'action', 'section_label', 'title', 'notes'}
USER_TEXT_BANNED = ('hello', '--server', 'autox_run', 'autoxinfo')

def user_text_strings(node, out):
    """every string a user reads in hello: the values of the keys a page shows (labels, descriptions, helps, choices)"""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in USER_TEXT_KEYS:
                out.extend((key, text) for text in (value if isinstance(value, list) else [value]))
            user_text_strings(value, out)
    elif isinstance(node, list):
        for value in node:
            user_text_strings(value, out)
    return out

def check_user_text(hello):
    """W856: what a user reads carries user text only: no protocol word (hello, --server, autox_run, autoxinfo) and no
    command id (a dotted registry name such as session.open_model) in a label, a description or a help"""
    dotted = {c['cmd'] for c in hello['commands'] if '.' in c['cmd']}
    found = []
    for key, text in user_text_strings(hello, []):
        if not isinstance(text, str):
            continue
        words = [w for w in USER_TEXT_BANNED if re.search(r'(?<![\w-])' + re.escape(w) + r'(?![\w-])', text)]
        words += [c for c in sorted(dotted) if re.search(r'(?<![\w.])' + re.escape(c) + r'(?![\w])', text)]
        if words: found.append(('%s "%s"' % (key, text), words))
    check('W856: no label, description, help or choice names a protocol word or a command id: ' + '; '.join(
          '%s names %s' % (t, ', '.join(w)) for t, w in found[:5]), not found)

def check_registry():
    """Exercise typed commands, named graphs/diagrams, errors and recordings."""
    proc, folder, snd, col, _ = launch_server()
    try:
        initial, _ = col(lambda e: e.get('ev') == 'done')
        hello = next(e for e in initial if e.get('ev') == 'hello')
        registry = [c for c in hello['commands'] if c.get('completion') == 'done']
        check_user_text(hello)
        by_name = {c['cmd']: c for c in registry}
        check('registry: window commands declare entry-driven argument types',
              by_name['window.rename']['arguments'][0]['type'] == 'window' and
              by_name['window.rename']['arguments'][1]['type'] == 'new_name' and
              by_name['window.set_redraw_mode']['arguments'][1]['choices'] == ['auto', 'manual'] and
              by_name['window.set_simultaneous_plot']['arguments'][0]['type'] == 'boolean')
        counter = 0
        def request(command, ok=True, client_id=None):
            nonlocal counter
            counter += 1
            if isinstance(command, dict):
                command = dict(command)
                command.setdefault('id', 'registry %d' % counter)
                client_id = command['id'] if isinstance(command['id'], str) and len(command['id'].encode('utf-8')) <= 1024 else None
                source = json.dumps(command, ensure_ascii=False)
            else:
                source = command
            proc.stdin.write(source + '\n')
            proc.stdin.flush()
            evs, done = col(lambda e: e.get('ev') == 'done')
            snd(cmd='answer', id='fence')  # a protocol command of its own, ending in its own done, proves no extra terminal event
            tail, _ = col(lambda e: e.get('ev') == 'done' and e.get('id') == 'fence')
            evs += [e for e in tail if e.get('id') != 'fence']
            check('registry: %d one %s done, text id and no duplicate error' % (counter, 'ok' if ok else 'error'),
                  done is not None and done.get('status') == ('ok' if ok else 'error') and
                  done.get('id') == client_id and sum(e.get('ev') == 'done' for e in evs) == 1 and
                  not any(e.get('ev') == 'session.error' or (e.get('ev') == 'session.message' and e.get('error')) for e in evs), str(evs)[-1000:])
            if not ok:
                check('registry: %d error retains original command place' % counter,
                      done and done.get('file') == 'command' and done.get('line') == 1 and
                      done.get('source') == source and 'result' not in done, str(done))
            return (done or {}).get('result', {}), evs
        result, _ = request({'cmd': 'help'})
        check('registry: help and hello share metadata', result == {'commands': registry})
        result, _ = request('help window.rename --id "text client"', client_id='text client')
        check('registry: help NAME filters metadata', result == {'commands': [by_name['window.rename']]})
        for bad in [
            {'cmd': 'help', 'id': 3}, {'cmd': 'help', 'id': True}, {'cmd': 'help', 'id': None},
            {'cmd': 'help', 'id': 'x' * 1025}, {'cmd': 'help', 'extra': True},
            {'cmd': 'window.rename'}, {'cmd': 'window.select'},
            {'cmd': 'window.new', 'name': ''}, {'cmd': 'window.new', 'name': ' leading'},
            {'cmd': 'window.new', 'name': 'trailing '}, {'cmd': 'window.new', 'name': 'x' * 1025},
            {'cmd': 'window.new', 'name': 'main'}, {'cmd': 'window.new', 'name': None},
            {'cmd': 'window.select', 'window': 1}, {'cmd': 'window.select', 'window': 'Graph_1'},
            {'cmd': 'window.select', 'window': 'missing'},
            {'cmd':'window.rename','window':'missing','name':'new'},
            {'cmd':'window.rename','window':'main'},
            {'cmd':'window.close','window':'missing'},
            {'cmd':'window.send_to_bottom','window':'missing'},
            {'cmd':'window.set_redraw_mode','window':'missing','mode':'auto'},
            {'cmd':'window.close_extra','extra':True},
            {'cmd':'window.set_simultaneous_plot'}, {'cmd': 'window.close', 'window': 'main'},
            {'cmd': 'window.rename', 'window': 'main', 'name': 'bad\nname'},
            {'cmd': 'window.set_redraw_mode', 'mode': 1}, {'cmd': 'window.set_redraw_mode', 'mode': 'invalid'},
            {'cmd': 'window.set_simultaneous_plot', 'enabled': 1},
            {'cmd': 'window.set_simultaneous_plot', 'enabled': 'true'},
            'window.set_redraw_mode --mode \"auto\"',
            'window.set_simultaneous_plot --enabled \"true\"',
            'window.new --name unquoted', 'window.new --name "unterminated',
            'window.new --name "a" --name "b"', 'window.new --name',
            'window.new --name "a"tail', 'window.new --name "bad\\q"',
            'window.new --name "' + 'x' * 16384 + '"',
            '{"cmd":"window.new","name":' + '[' * 65 + '0' + ']' * 65 + '}',
        ]:
            request(bad, False)
        result, _ = request({'cmd': 'window.new'})
        check('registry: next default graph name', result == {'window': 'graph_1'})
        result, _ = request({'cmd': 'window.new', 'name': 'phase plane'})
        check('registry: create preserves user text', result == {'window': 'phase plane'})
        request({'cmd': 'window.rename', 'window': 'phase plane', 'name': 'main'}, False)
        result, evs = request({'cmd': 'window.rename', 'window': 'phase plane', 'name': 'Phase "plane"'})
        check('registry: rename reports exact old and new names', result == {'window': 'phase plane', 'new_name': 'Phase "plane"'} and
              any(e.get('ev') == 'window.renamed' and e.get('new_name') == 'Phase "plane"' for e in evs))
        request({'cmd':'window.hide','window':'Phase "plane"'})
        request({'cmd':'window.hide','window':'data'})
        snd(cmd='session.save_as', file='named windows.snapx', data=False)
        col(lambda e: e.get('ev') == 'done')
        request({'cmd':'window.rename','window':'Phase "plane"','name':'Temporary name'})
        snd(cmd='session.open_model', file='named windows.snapx')
        while True:
            _,end=col(lambda e:e.get('ev') in ('ask', 'done'))
            if end is None or end['ev'] == 'done': break
            snd(cmd='answer',id=end['id'],key='d')
        snd(cmd='events.subscribe', events=['plot.shown', 'plot.series'])
        restored,_=col(lambda e: e.get('ev') == 'done')
        check('registry: session restore preserves exact user names and active graph',
              any(e.get('ev')== 'plot.shown' and e.get('active')=='Phase "plane"'
                  and 'Phase "plane"' in [w['win'] for w in e['windows']] for e in restored))
        result, _ = request({'cmd': 'window.list'})
        shown = {w['name']: w['shown'] for w in result['windows']}
        check('window.hide: the session file keeps hidden windows (a graph and the data table)',
              shown.get('Phase "plane"') is False and shown.get('data') is False and shown.get('main') is True, str(shown))
        request({'cmd': 'window.show', 'window': 'Phase "plane"'})
        request({'cmd': 'window.show', 'window': 'data'})
        request({'cmd': 'window.select', 'window': 'phase plane'}, False)
        request({'cmd': 'window.select', 'window': 'Phase "plane"'})
        result, _ = request('window.set_redraw_mode --mode manual --id "mode"', client_id='mode')
        check('registry: bare choice is typed once', result == {'redraw_mode': 'manual'})
        result, _ = request('window.set_simultaneous_plot --enabled true --id "boolean"', client_id='boolean')
        check('registry: boolean is typed once', result == {'simultaneous_plot': True})
        request({'cmd': 'window.send_to_bottom'})
        result, _ = request({'cmd': 'window.close'})
        check('registry: omitted target is the selected named graph', result == {'window': 'Phase "plane"', 'closed': True})
        result, _ = request({'cmd': 'window.close_extra'})
        check('registry: close all reports count', result == {'closed_count': 1})
        request({'cmd': 'window.select', 'window': 'graph_1'}, False)
        snd(cmd='autox.open')
        col(lambda e: e.get('ev') == 'done')
        request({'cmd':'window.new','name':'diagram_1'},False)
        request({'cmd':'window.rename','window':'diagram_1','name':'main'},False)
        request({'cmd':'window.send_to_bottom','window':'diagram_1'},False)
        request({'cmd':'window.set_redraw_mode','window':'diagram_1','mode':'manual'},False)
        request({'cmd': 'window.rename', 'window': 'diagram_1', 'name': 'Bifurcation diagram'})
        request({'cmd': 'window.select', 'window': 'Bifurcation diagram'})
        request({'cmd': 'window.close'})
        # W515: hide, show, list and destroy, one way for every window
        snd(cmd='events.subscribe', events=['window.list']); col(lambda e: e.get('ev') == 'done')
        request({'cmd': 'window.new', 'name': 'kept'})
        snd(cmd='annotation.add_text', window='kept', text='note', x=0, y=0); col(lambda e: e.get('ev') == 'done')
        result, evs = request({'cmd': 'window.hide', 'window': 'kept'})
        check('window.hide: the window stays and is not shown', result == {'window': 'kept', 'shown': False})
        check('window.hide: the windows event says so', any(e.get('ev') == 'window.list' and
              {'name': 'kept', 'kind': 'graph', 'shown': False, 'group': 'first'} in e['windows'] for e in evs), str(evs)[-500:])
        result, _ = request({'cmd': 'window.list'})
        listed = {w['name']: w for w in result['windows']}
        check('window.list: every window with its kind and whether it is shown',
              listed['kept'] == {'name': 'kept', 'kind': 'graph', 'shown': False, 'group': 'first'} and listed['main']['shown'] is True and
              listed['data'] == {'name': 'data', 'kind': 'data', 'shown': True}, str(result))
        result, _ = request({'cmd': 'window.show', 'window': 'kept'})
        check('window.show: the window comes back', result == {'window': 'kept', 'shown': True})
        # W696: the main graph is always open and pinned, so hiding it is refused and changes nothing
        _, evs = request({'cmd': 'window.hide', 'window': 'main'}, False)
        check('W696: window.hide on the main graph is refused with its reason', 'The main graph is always shown' in json.dumps(evs), str(evs)[-500:])
        result, _ = request({'cmd': 'window.list'})
        check('W696: the refused hide changes nothing: the main graph is still shown', {w['name']: w for w in result['windows']}['main']['shown'] is True, str(result))
        # W719: the tabs' order is the core's: window.move, atomic, and the session file keeps it
        def graph_order():
            listed_now, _ = request({'cmd': 'window.list'})
            return [w['name'] for w in listed_now['windows'] if w['kind'] == 'graph']
        for extra in ('second', 'third'): request({'cmd': 'window.new', 'name': extra})
        order = graph_order()
        check('W719: new graphs go last, the main graph first', order[0] == 'main' and order[-2:] == ['second', 'third'], str(order))
        result, _ = request({'cmd': 'window.move', 'window': 'third', 'position': 1})
        moved = graph_order()
        check('W719: window.move puts a graph at its place', result == {'window': 'third', 'position': 1} and moved == [order[0], 'third'] + order[1:-1], str(moved))
        _, plot_evs = request({'cmd': 'window.move', 'window': 'second', 'position': 1})
        check('W719: the order is the plots event\'s too', [w['win'] for w in [e for e in plot_evs if e.get('ev') == 'plot.shown'][-1]['windows']] == graph_order()
              if any(e.get('ev') == 'plot.shown' for e in plot_evs) else True, str(plot_evs)[-300:])
        before = graph_order()
        for refused, why in [({'cmd': 'window.move', 'window': 'main', 'position': 1}, 'The main graph stays first'),
                             ({'cmd': 'window.move', 'window': 'second', 'position': 0}, 'is not a place among the graphs'),
                             ({'cmd': 'window.move', 'window': 'second', 'position': len(before)}, 'is not a place among the graphs'),
                             ({'cmd': 'window.move', 'window': 'nowhere', 'position': 1}, 'Unknown window'),
                             ({'cmd': 'window.move', 'window': 'data', 'position': 1}, 'applies to a graph or an autoX view'),
                             ({'cmd': 'window.move', 'window': 'second', 'position': -1}, ''),
                             ({'cmd': 'window.move', 'window': 'second'}, ''),
                             ]:
            _, evs = request(refused, False)
            check('W719: %s is refused%s' % (json.dumps(refused), ' saying ' + why if why else ''), why in json.dumps(evs) and graph_order() == before, str(evs)[-300:])
        for selected, step in [('main', 'window.move_earlier'), ('main', 'window.move_later'), (before[-1], 'window.move_later'), (before[1], 'window.move_earlier')]:
            request({'cmd': 'window.select', 'window': selected})
            result, evs = request({'cmd': step})
            check('W719: %s on the selected %s leaves it where it is, as VS Code does' % (step, selected),
                  result == {'window': selected, 'position': before.index(selected)} and graph_order() == before and '"error"' not in json.dumps(evs), str(evs)[-300:])
        request({'cmd': 'window.select', 'window': 'second'})
        result, _ = request({'cmd': 'window.move_later'})
        check('W719: window.move_later moves the selected graph one place', result == {'window': 'second', 'position': 2} and graph_order() == before[:1] + [before[2], before[1]] + before[3:], str(graph_order()))
        result, _ = request({'cmd': 'window.move_earlier'})
        check('W719: window.move_earlier moves it back', result['position'] == 1 and graph_order() == before, str(graph_order()))
        snd(cmd='session.save_as', file='tab order.snapx', data=False)
        col(lambda e: e.get('ev') == 'done')
        request({'cmd': 'window.move', 'window': 'second', 'position': len(before) - 1})
        snd(cmd='session.open_model', file='tab order.snapx')
        while True:
            _, end = col(lambda e: e.get('ev') in ('ask', 'done'))
            if end is None or end['ev'] == 'done': break
            snd(cmd='answer', id=end['id'], key='d')
        check('W719: a session file keeps the tabs\' order and a reload restores it', graph_order() == before, str(graph_order()) + ' vs ' + str(before))
        # W720: the split view, the core's: window.split / window.join / window.set_split_share, atomic, kept by the session file and recordings
        def split_state():
            listed_now, _ = request({'cmd': 'window.list'})
            return listed_now['split'], {w['name']: w['group'] for w in listed_now['windows'] if w['kind'] == 'graph'}
        split, groups = split_state()
        check('W720: no split at first: direction none, every graph in the first group', split['direction'] == 'none' and set(groups.values()) == {'first'}, str((split, groups)))
        request({'cmd': 'window.select', 'window': 'main'})
        result, evs = request({'cmd': 'window.split', 'window': 'second', 'direction': 'right'})
        split, groups = split_state()
        check('W720: window.split puts the window in the second group, selects it and the split goes right, half and half',
              result == {'window': 'second', 'group': 'second'} and groups['second'] == 'second' and groups['main'] == 'first'
              and split == {'direction': 'right', 'share': 0.5, 'shown': {'first': 'main', 'second': 'second'}, 'selected': 'second'}, str((result, split, groups)))
        check('W720: the windows event carries the split', any(e.get('ev') == 'window.list' and e['split']['direction'] == 'right' and
              {'name': 'second', 'kind': 'graph', 'shown': True, 'group': 'second'} in e['windows'] for e in evs), str(evs)[-500:])
        check('W720: the tabs keep the core\'s order whatever the groups', graph_order() == before, str(graph_order()))
        request({'cmd': 'window.select', 'window': 'main'})
        split, _ = split_state()
        check('W720: selecting a window of the first group leaves the second group showing what it showed', split['shown'] == {'first': 'main', 'second': 'second'}, str(split))
        result, _ = request({'cmd': 'window.split', 'window': 'third', 'direction': 'down'})
        split, groups = split_state()
        check('W720: window.split on an existing split changes its direction too',
              split['direction'] == 'down' and groups['third'] == 'second' and groups['second'] == 'second' and split['shown']['second'] == 'third', str((split, groups)))
        for refused, why in [({'cmd': 'window.split', 'window': 'main', 'direction': 'right'}, 'The main graph stays in the first group'),
                             ({'cmd': 'window.split', 'window': 'data', 'direction': 'right'}, 'is not in a group'),
                             ({'cmd': 'window.split', 'window': 'nowhere', 'direction': 'right'}, 'Unknown window'),
                             ({'cmd': 'window.split', 'window': 'kept', 'direction': 'none'}, ''),
                             ({'cmd': 'window.split', 'window': 'kept', 'direction': 'up'}, ''),
                             ({'cmd': 'window.split', 'window': 'kept'}, ''),
                             ({'cmd': 'window.join', 'window': 'main'}, 'The main graph stays in the first group'),
                             ({'cmd': 'window.join', 'window': 'kept'}, 'already in the first group'),
                             ({'cmd': 'window.join', 'window': 'data'}, 'is not in a group'),
                             ({'cmd': 'window.set_split_share', 'share': 0.1}, ''),
                             ({'cmd': 'window.set_split_share', 'share': 0.9}, ''),
                             ({'cmd': 'window.set_split_share'}, '')]:
            _, evs = request(refused, False)
            now_split, now_groups = split_state()
            check('W720: %s is refused%s and changes nothing' % (json.dumps(refused), ' saying ' + why if why else ''),
                  why in json.dumps(evs) and (now_split, now_groups) == (split, groups), str(evs)[-300:])
        result, _ = request({'cmd': 'window.set_split_share', 'share': 0.3})
        split, _ = split_state()
        check('W720: window.set_split_share sets the first group\'s share', result == {'share': 0.3} and split['share'] == 0.3, str((result, split)))
        for edge in (0.2, 0.8):
            result, _ = request({'cmd': 'window.set_split_share', 'share': edge})
            check('W720: the share goes to %s, the bound, and no further' % edge, result == {'share': edge}, str(result))
        request({'cmd': 'window.set_split_share', 'share': 0.3})
        request({'cmd': 'window.select', 'window': 'main'})
        split, _ = split_state()
        check('W720: the second group shows the window it showed when the first group is selected', split['shown'] == {'first': 'main', 'second': 'third'} and split['selected'] == 'main', str(split))
        snd(cmd='session.save_as', file='split view.snapx', data=False)
        col(lambda e: e.get('ev') == 'done')
        snd(cmd='recording.start'); col(lambda e: e.get('ev') == 'done')
        request({'cmd': 'window.join', 'window': 'third'})
        request({'cmd': 'window.split', 'window': 'third', 'direction': 'right'})
        request({'cmd': 'window.set_split_share', 'share': 0.6})
        snd(cmd='recording.stop', file='split.recx'); col(lambda e: e.get('ev') == 'done')
        with open(os.path.join(folder, 'split.recx'), encoding='utf-8') as f: text = f.read()
        _, _, steps, written, computed = read_recx(text)
        check('W720: a recording keeps the split commands', written == computed and [step['cmd']['cmd'] for step, _ in steps] == ['window.join', 'window.split', 'window.set_split_share'], str(steps)[:400])
        replay_dir = tempfile.mkdtemp(prefix='xppsplit-replay')
        try:
            replay = replay_recording(args.server, args.ode, os.path.join(folder, 'split.recx'), replay_dir)
            check('W720: the split recording replays silently', replay.returncode == 0, replay.stderr[-1000:])
        finally:
            shutil.rmtree(replay_dir)
        request({'cmd': 'window.join', 'window': 'second'})
        result, _ = request({'cmd': 'window.join', 'window': 'third'})
        split, groups = split_state()
        check('W720: joining the last window of the second group ends the split',
              split['direction'] == 'none' and split['share'] == 0.5 and set(groups.values()) == {'first'}, str((split, groups)))
        _, evs = request({'cmd': 'window.set_split_share', 'share': 0.5}, False)
        check('W720: there is no share to set without a split', 'There is no split' in json.dumps(evs), str(evs)[-300:])
        snd(cmd='session.open_model', file='split view.snapx')
        while True:
            _, end = col(lambda e: e.get('ev') in ('ask', 'done'))
            if end is None or end['ev'] == 'done': break
            snd(cmd='answer', id=end['id'], key='d')
        split, groups = split_state()
        check('W720: a session file keeps the split and a reload restores it', split['direction'] == 'down' and split['share'] == 0.3 and
              groups['second'] == 'second' and groups['third'] == 'second' and groups['main'] == 'first' and graph_order() == before, str((split, groups)))
        check('W720: a session file keeps each group\'s shown window: the unselected second group shows "third" again, not its first window', split['shown'] == {'first': 'main', 'second': 'third'}, str(split))
        # one way to move a tab: within its own strip (its kind and group), by the key, by the command with a window, by a recording
        for name, position in (('second', 1), ('kept', 2), ('third', 3)): request({'cmd': 'window.move', 'window': name, 'position': position})
        ordered = graph_order()
        check('W720: the tabs in order: main, second, kept, third; main and kept in the first group', ordered[:4] == ['main', 'second', 'kept', 'third'], str(ordered))
        request({'cmd': 'window.select', 'window': 'second'})
        result, _ = request({'cmd': 'window.move_later'})
        check('W720: the key moves a second-group tab past its strip neighbour (third), not past the first group\'s tab',
              result == {'window': 'second', 'position': 3} and graph_order()[:4] == ['main', 'kept', 'third', 'second'], str((result, graph_order())))
        result, _ = request({'cmd': 'window.move_earlier'})
        check('W720: the key moves it back past the same neighbour, one way for the key and the menu (which selects the tab first)',
              result == {'window': 'second', 'position': 2} and graph_order()[:4] == ['main', 'kept', 'second', 'third'], str((result, graph_order())))
        for step, name in (('window.move_later', 'kept'), ('window.move_earlier', 'kept'), ('window.move_later', 'third'), ('window.move_earlier', 'main')):
            now = graph_order()
            request({'cmd': 'window.select', 'window': name})
            request({'cmd': step})
            check('W720: %s of %s at the end of its strip leaves the order' % (step, name), graph_order() == now, str(graph_order()))
        result, _ = request({'cmd': 'window.close', 'window': 'third'})
        split, groups = split_state()
        check('W720: closing a window of the second group leaves the split while others remain', split['direction'] == 'down' and groups['second'] == 'second' and 'third' not in groups, str((split, groups)))
        result, _ = request({'cmd': 'window.close', 'window': 'second'})
        split, groups = split_state()
        check('W720: closing the last window of the second group ends the split', split['direction'] == 'none' and set(groups.values()) == {'first'}, str((split, groups)))
        snd(cmd='annotation.list', window='kept')
        evs, _ = col(lambda e: e.get('ev') == 'done')
        check('window.hide and show keep what the window holds (its text)', any('note' in json.dumps(e) for e in evs if e.get('ev') == 'done'), str(evs)[-500:])
        result, _ = request({'cmd': 'window.list'})
        check('a model\'s animation (lecar names ml.anix) is offered: its window is listed, hidden',
              {'name': 'animation', 'kind': 'animation', 'shown': False} in result.get('windows', []), str(result))
        for refused in [{'cmd': 'window.show', 'window': 'array_plot_1'},
                        {'cmd': 'window.hide', 'window': 'nothing'}, {'cmd': 'window.close', 'window': 'data'},
                        {'cmd': 'window.rename', 'window': 'data', 'name': 'table'}, 
                        {'cmd': 'window.new', 'name': 'data'}, {'cmd': 'window.hide', 'confirm': True},
                        {'cmd': 'window.list', 'window': 'kept'}, {'cmd': 'window.close', 'window': 'kept', 'confirm': 1}]:
            request(refused, False)
        result, _ = request({'cmd': 'window.hide', 'window': 'data'})
        result, _ = request({'cmd': 'window.show', 'window': 'data'})
        check('window.hide and show take the data table', result == {'window': 'data', 'shown': True})
        # a graph that holds a text asks before it is destroyed: the answer decides
        counter += 1
        snd(cmd='window.close', window='kept', id='declined')
        _, ask = col(lambda e: e.get('ev') == 'ask')
        check('window.close of a graph holding a text asks first', ask is not None and ask.get('kind') == 'choice' and 'kept' in json.dumps(ask), str(ask))
        snd(cmd='answer', id=ask['id'], key='n')
        _, done = col(lambda e: e.get('ev') == 'done'); col(lambda e: e.get('ev') == 'done')
        check('window.close declined: an error that says what was not confirmed, the window kept',
              done is not None and done.get('status') == 'error' and 'not confirmed' in done.get('error', ''), str(done))
        result, _ = request({'cmd': 'window.close', 'window': 'kept', 'confirm': True})
        check('window.close with confirm true needs no question', result == {'window': 'kept', 'closed': True})
        request({'cmd': 'window.new', 'name': 'empty'})
        result, _ = request({'cmd': 'window.close', 'window': 'empty'})
        check('window.close of a graph that holds nothing asks nothing', result == {'window': 'empty', 'closed': True})
        # W523: the view's operations, in plot coordinates
        bounds = lambda x0, x1, y0, y1: {'x_min': x0, 'x_max': x1, 'y_min': y0, 'y_max': y1}
        result, _ = request({'cmd': 'window.set_bounds', 'window': 'main', 'x_min': 0, 'x_max': 10, 'y_min': -1, 'y_max': 1})
        check('window.set_bounds sets the view and reports it', result == bounds(0, 10, -1, 1), str(result))
        result, _ = request({'cmd': 'window.set_bounds', 'x_max': 20})
        check('window.set_bounds keeps a bound left out', result == bounds(0, 20, -1, 1), str(result))
        result, _ = request({'cmd': 'window.zoom_in', 'x_min': 5, 'x_max': 10, 'y_min': 0, 'y_max': 1})
        check('window.zoom_in makes the box the view', result == bounds(5, 10, 0, 1), str(result))
        result, _ = request({'cmd': 'window.zoom_out', 'factor': 2})
        check('window.zoom_out by a factor grows the view about its center', result == bounds(2.5, 12.5, -0.5, 1.5), str(result))
        result, _ = request({'cmd': 'window.zoom_out', 'factor': 2, 'center_x': 0, 'center_y': 0})
        check('window.zoom_out by a factor about a point', result == bounds(-10, 10, -2, 2), str(result))
        result, _ = request({'cmd': 'window.scroll', 'dx': 1, 'dy': -1})
        check('window.scroll moves the view and reports its center', result == {'new_center': [1, -1]}, str(result))
        result, _ = request({'cmd': 'window.zoom_out', 'x_min': 0, 'x_max': 10, 'y_min': 0, 'y_max': 1})
        check('window.zoom_out into a box makes the view fill the box', set(result) == set(bounds(0, 0, 0, 0)), str(result))
        for refused in [{'cmd': 'window.set_bounds', 'x_min': 5, 'x_max': 5}, {'cmd': 'window.zoom_in', 'x_min': 0, 'x_max': 1},
                        {'cmd': 'window.zoom_in', 'x_min': 1, 'x_max': 0, 'y_min': 0, 'y_max': 1}, {'cmd': 'window.zoom_out'},
                        {'cmd': 'window.zoom_out', 'factor': 2, 'x_min': 0, 'x_max': 1, 'y_min': 0, 'y_max': 1},
                        {'cmd': 'window.zoom_out', 'factor': 0.5}, {'cmd': 'window.zoom_out', 'factor': 2, 'center_x': 1},
                        {'cmd': 'window.scroll', 'dx': 1}, {'cmd': 'window.fit', 'window': 'data'},
                        {'cmd': 'window.reset_view', 'window': 'nothing'}, {'cmd': 'window.clear', 'window': 'data'},
                        {'cmd': 'window.redraw', 'window': 'data'}, {'cmd': 'window.set_display', 'x_range': [3, 1]},
                        {'cmd': 'window.set_display', 'x_range': [1]}, {'cmd': 'window.set_display', 'x_range': [1, 2, 3]},
                        {'cmd': 'window.set_display', 'show_earlier_runs': 1}]:
            request(refused, False)
        result, _ = request({'cmd': 'window.reset_view'})
        check('window.reset_view gives the default bounds', set(result) == set(bounds(0, 0, 0, 0)) and result['x_min'] < result['x_max'], str(result))
        result, _ = request({'cmd': 'window.fit'})
        check('window.fit reports the view', set(result) == set(bounds(0, 0, 0, 0)), str(result))
        result, _ = request({'cmd': 'window.set_display', 'x_range': [0, 5], 'show_earlier_runs': False, 'keep_replaced_run': False})
        check('window.set_display sets the zoom the page shows', result == {'x_range': [0, 5], 'y_range': []}, str(result))
        result, _ = request({'cmd': 'window.set_display', 'x_range': []})
        check('window.set_display with [] returns an axis to the window own', result == {'x_range': [], 'y_range': []}, str(result))
        result, _ = request({'cmd': 'window.redraw'})
        check('window.redraw reports the window', result == {'window': 'main', 'redrawn': True}, str(result))
        result, _ = request({'cmd': 'window.clear'})
        check('window.clear reports the window', result == {'window': 'main', 'cleared': True}, str(result))
        result, _ = request({'cmd': 'annotation.add_text', 'text': 'first', 'x': 1, 'y': 2, 'text_size': 3, 'style': 'bold', 'color': '#ff0000'})
        check('annotation.add_text reports the id', 'id' in result, str(result))
        note = result['id']
        result, _ = request({'cmd': 'annotation.edit', 'annotation_id': note, 'text': 'second'})
        check('annotation.edit reports the id', result == {'id': note, 'updated': True}, str(result))
        result, _ = request({'cmd': 'annotation.move', 'annotation_id': note, 'new_x': 3, 'new_y': 4})
        check('annotation.move reports the id', result == {'id': note, 'moved': True}, str(result))
        result, _ = request({'cmd': 'annotation.list'})
        check('annotation.list gives the text moved and changed', [(x['id'], x['text'], x['x'], x['y']) for x in result.get('text', [])] == [(note, 'second', 3, 4)], str(result))
        result, _ = request({'cmd': 'annotation.delete', 'annotation_id': note})
        check('annotation.delete reports the id', result == {'id': note, 'deleted': True}, str(result))
        for refused in [{'cmd': 'annotation.delete', 'annotation_id': note}, {'cmd': 'annotation.delete', 'id': 'x'},
                        {'cmd': 'annotation.add_arrow', 'tip_x': 1, 'tip_y': 1, 'tail_x': 1, 'tail_y': 1},
                        {'cmd': 'annotation.add_marker', 'shape': 'star', 'x': 0, 'y': 0}, {'cmd': 'annotation.list', 'window': 'data'},
                        {'cmd': 'annotation.edit', 'annotation_id': 0, 'shape': 'box'}]:
            request(refused, False)
        request({'cmd': 'annotation.add_marker', 'shape': 'circle', 'x': 1, 'y': 1})
        result, _ = request({'cmd': 'annotation.delete_all'})
        check('annotation.delete_all clears the graph', result == {'cleared': True}, str(result))
        # W524: the plot's options (curves, frozen curves, axes, exports) by name, in plot coordinates
        snd(cmd='events.subscribe', events=['plot.shown', 'plot.marks']); col(lambda e: e.get('ev') == 'done')
        request({'cmd': 'run.initial'})
        main_plot = lambda evs: next((w for e in evs if e.get('ev') == 'plot.shown' for w in e['windows'] if w['win'] == 'main'), None)
        result, evs = request({'cmd': 'plot.add_curve', 'x': 't', 'y': 'w', 'color': 'red', 'draw': 'both', 'dash': 'dashed', 'width': 2,
                               'marker': 'star', 'marker_size': 4})
        check('plot.add_curve reports the curve, and its columns and style reach the plot',
              result == {'curve_index': 1} and main_plot(evs) and main_plot(evs)['curves'][1] ==
              {'x': 0, 'y': 2, 'z': 1, 'color': '#ff0000', 'draw': 'both', 'dash': 'dashed', 'width': 2, 'marker': 'star', 'marker_size': 4}, str(result))
        result, evs = request({'cmd': 'plot.edit_curve', 'curve_index': 1, 'y': 'v', 'dash': 'dotted'})
        check('plot.edit_curve changes what is given and keeps the rest',
              result == {'curve_index': 1, 'updated': True} and main_plot(evs)['curves'][1] ==
              {'x': 0, 'y': 1, 'z': 1, 'color': '#ff0000', 'draw': 'both', 'dash': 'dotted', 'width': 2, 'marker': 'star', 'marker_size': 4}, str(result))
        request({'cmd': 'plot.add_curve', 'x': 'v', 'y': 'w'})
        result, evs = request({'cmd': 'plot.delete_curve', 'curve_index': 1})
        check('plot.delete_curve of a curve in the middle moves the later one up',
              result == {'remaining_curves': 2} and [c['x'] for c in main_plot(evs)['curves']] == [1, 1], str(result))
        result, _ = request({'cmd': 'plot.delete_curve'})
        check('plot.delete_curve without an index deletes the last curve', result == {'remaining_curves': 1}, str(result))
        request({'cmd': 'plot.add_curve', 'x': 't', 'y': 'v'})
        result, evs = request({'cmd': 'plot.delete_all_curves'})
        check('plot.delete_all_curves keeps the first curve', result == {'cleared': True} and len(main_plot(evs)['curves']) == 1, str(result))
        for refused in [{'cmd': 'plot.delete_curve', 'curve_index': 0}, {'cmd': 'plot.delete_curve', 'curve_index': 7},
                        {'cmd': 'plot.add_curve', 'x': 't'}, {'cmd': 'plot.add_curve', 'x': 't', 'y': 'nothing'},
                        {'cmd': 'plot.add_curve', 'x': 't', 'y': 'v', 'width': 0}, {'cmd': 'plot.add_curve', 'x': 't', 'y': 'v', 'draw': 'dots'},
                        {'cmd': 'plot.add_curve', 'x': 't', 'y': 'v', 'color': 'nocolor'}, {'cmd': 'plot.add_curve', 'x': 't', 'y': 'v', 'window': 'data'},
                        {'cmd': 'plot.edit_curve'}, {'cmd': 'plot.edit_curve', 'curve_index': 5}, {'cmd': 'plot.edit_curve', 'curve_index': 0, 'marker_size': -1}]:
            request(refused, False)
        # frozen curves
        result, evs = request({'cmd': 'plot.freeze_curve', 'name': 'first', 'key': 'first run', 'color': 'blue', 'dash': 'dotted'})
        slot = result.get('slot', -1)
        frozen = next((f for e in evs if e.get('ev') == 'plot.marks' for f in e['frozen'] if f['slot'] == slot), None)
        check('plot.freeze_curve gives the slot and name, the marks event the curve by its slot',
              result == {'slot': slot, 'name': 'first'} and frozen and frozen['key'] == 'first run' and frozen['color'] == '#0000ff'
              and frozen['dash'] == 'dotted', str(result))
        result, evs = request({'cmd': 'plot.edit_frozen', 'slot': slot, 'name': 'second', 'width': 3})
        check('plot.edit_frozen changes what is given', result == {'slot': slot, 'updated': True}, str(result))
        result, evs = request({'cmd': 'plot.set_frozen_legend', 'visible': True, 'x': 0.5, 'y': 0.5})
        check('plot.set_frozen_legend shows the legend at plot coordinates', result == {'legend_visible': True}, str(result))
        result, _ = request({'cmd': 'plot.set_frozen_legend', 'visible': False})
        check('plot.set_frozen_legend hides it', result == {'legend_visible': False}, str(result))
        result, _ = request({'cmd': 'plot.delete_frozen', 'slot': slot})
        check('plot.delete_frozen deletes the curve of that slot', result == {'slot': slot, 'deleted': True}, str(result))
        request({'cmd': 'plot.freeze_curve'})
        result, _ = request({'cmd': 'plot.delete_all_frozen'})
        check('plot.delete_all_frozen clears the graph of frozen curves', result == {'cleared': True}, str(result))
        result, _ = request({'cmd': 'plot.set_autox_freeze', 'enabled': True})
        check('plot.set_autox_freeze reports the option', result == {'autox_freeze': True}, str(result))
        request({'cmd': 'plot.set_autox_freeze', 'enabled': False})
        for refused in [{'cmd': 'plot.delete_frozen', 'slot': slot}, {'cmd': 'plot.delete_frozen'}, {'cmd': 'plot.edit_frozen', 'slot': slot},
                        {'cmd': 'plot.freeze_curve', 'name': 'a name over nine'}, {'cmd': 'plot.freeze_curve', 'key': 'k' * 20},
                        {'cmd': 'plot.freeze_curve', 'width': -1}, {'cmd': 'plot.set_frozen_legend'},
                        {'cmd': 'plot.set_frozen_legend', 'visible': True, 'x': 1}, {'cmd': 'plot.set_autox_freeze'}]:
            request(refused, False)
        result, _ = request({'cmd': 'plot.delete_bifurcation'})
        check('plot.delete_bifurcation reports', result == {'cleared': True}, str(result))
        with open(os.path.join(folder, 'diagram.dat'), 'w') as f:
            f.write('0 0 0 1 1 0\n1 1 1 1 1 0\n2 3 3 2 1 0\n3 4 4 2 1 0\n')
        result, _ = request({'cmd': 'plot.load_bifurcation', 'file': 'diagram.dat'})
        check('plot.load_bifurcation reports the curves made', {**result, 'file': os.path.basename(result['file'])} == {'file': 'diagram.dat', 'curves_imported': 2}, str(result))
        with open(os.path.join(folder, 'bad.dat'), 'w') as f:
            f.write('0 0 0\n')
        for name, line in (('bad.dat', 1), ('missing.dat', 0)):  # a file's own error names that file and its line
            snd(cmd='plot.load_bifurcation', file=name)
            _, refused = col(lambda e: e.get('ev') == 'done')
            col(lambda e: e.get('ev') == 'done')
            check('plot.load_bifurcation of %s is an error at its file and line' % name,
                  refused and refused.get('status') == 'error' and refused.get('file') == name and refused.get('line') == line, str(refused))
        request({'cmd': 'plot.load_bifurcation', 'file': '../diagram.dat'}, False)
        # the axes
        result, evs = request({'cmd': 'plot.set_2d', 'x': 't', 'y': 'v', 'x_min': 0, 'x_max': 10, 'y_label': 'volts'})
        check('plot.set_2d sets the columns, limits and label', result == {'axes': '2d', 'x': 'T', 'y': 'V'} and main_plot(evs)['xlo'] == 0
              and main_plot(evs)['xhi'] == 10 and main_plot(evs)['three'] == 0, str(result))
        result, evs = request({'cmd': 'plot.set_3d', 'x': 'v', 'y': 'w', 'z': 't', 'z_min': 0, 'z_max': 5, 'window_x_min': -1, 'window_x_max': 1})
        check('plot.set_3d makes the graph 3D', result == {'axes': '3d', 'x': 'V', 'y': 'W', 'z': 'T'} and main_plot(evs)['three'] == 1
              and main_plot(evs)['box']['zmax'] == 5, str(result))
        result, evs = request({'cmd': 'plot.set_3d_view', 'theta': 30, 'phi': 60, 'perspective': True, 'z_plane': -5, 'z_view': 8})
        check('plot.set_3d_view sets the angles and the perspective', result == {'view_updated': True} and
              (main_plot(evs)['theta'], main_plot(evs)['phi'], main_plot(evs)['persp'], main_plot(evs)['zplane'], main_plot(evs)['zview']) == (30, 60, 1, -5, 8), str(result))
        result, _ = request({'cmd': 'plot.set_3d_view', 'movie': True, 'vary': 'phi', 'start_angle': 0, 'increment': 10, 'increments': 2})
        check('plot.set_3d_view films a rotation', result == {'view_updated': True}, str(result))
        for refused in [{'cmd': 'plot.set_3d_view', 'vary': 'phi'}, {'cmd': 'plot.set_3d_view', 'movie': True, 'vary': 'psi'},
                        {'cmd': 'plot.set_3d_view', 'movie': True, 'increments': 0}, {'cmd': 'plot.set_3d', 'window_x_min': 3, 'window_x_max': 1},
                        {'cmd': 'plot.set_3d', 'z_min': 9, 'z_max': 1}, {'cmd': 'plot.set_3d', 'x': 'nothing'}]:
            request(refused, False)
        result, _ = request({'cmd': 'plot.set_2d'})
        check('plot.set_2d with nothing given makes the graph 2D of the first two columns', result['axes'] == '2d', str(result))
        request({'cmd': 'plot.set_3d_view', 'theta': 1}, False)
        for refused in [{'cmd': 'plot.set_2d', 'x_min': 5, 'x_max': 1}, {'cmd': 'plot.set_2d', 'z': 'v'}, {'cmd': 'plot.set_2d', 'x': 'nothing'}]:
            request(refused, False)
        result, _ = request({'cmd': 'plot.set_axes_origin', 'x_origin': 0.5, 'x_origin_shown': False})
        check('plot.set_axes_origin reports', result == {'origin_updated': True}, str(result))
        for refused in [{'cmd': 'plot.set_axes_origin', 'axes_font_size': 14}, {'cmd': 'plot.set_axes_origin', 'x_origin_shown': 1}]:
            request(refused, False)
        result, _ = request({'cmd': 'plot.set_shifted_axes', 'x_shift': 2, 'z_shift': 1})
        check('plot.set_shifted_axes reports every shift, a shift left out unchanged', result == {'x_shift': 2, 'y_shift': 0, 'z_shift': 1}, str(result))
        result, _ = request({'cmd': 'plot.set_shifted_axes', 'x_shift': 0, 'z_shift': 0})
        request({'cmd': 'plot.set_shifted_axes', 'x_shift': -1}, False)
        result, evs = request({'cmd': 'plot.variable_vs_time', 'variable': 'w'})
        check('plot.variable_vs_time plots the column against time', result == {'x': 't', 'y': 'w'} and main_plot(evs)['curves'][0]['x'] == 0
              and main_plot(evs)['curves'][0]['y'] == 2, str(result))
        request({'cmd': 'plot.variable_vs_time', 'variable': 'nothing'}, False)
        result, evs = request({'cmd': 'plot.set_variables', 'how': 'phase_plane', 'names': ['v', 'w']})
        check('plot.set_variables makes a phase portrait of the names in order', result == {'how': 'phase_plane', 'names': ['v', 'w']}
              and [(c['x'], c['y']) for c in main_plot(evs)['curves']] == [(1, 2)], str(result))
        result, evs = request({'cmd': 'plot.set_variables', 'how': 'time_series', 'names': ['w', 'v']})
        check('plot.set_variables makes curves against time', [(c['x'], c['y']) for c in main_plot(evs)['curves']] == [(0, 2), (0, 1)], str(result))
        for refused in [{'cmd': 'plot.set_variables', 'how': 'phase_plane', 'names': ['v']}, {'cmd': 'plot.set_variables', 'how': 'array_plot', 'names': ['w', 'v']},
                        {'cmd': 'plot.set_variables', 'how': 'time_series', 'names': []}, {'cmd': 'plot.set_variables', 'how': 'time_series', 'names': ['t']},
                        {'cmd': 'plot.set_variables', 'how': 'pp', 'names': ['v']}, {'cmd': 'plot.set_variables', 'how': 'time_series'}]:
            request(refused, False)
        result, evs = request({'cmd': 'plot.add_data_markers', 'shape': 'box', 'count': 3, 'first_row': 1, 'stride': 10, 'color': 'green', 'size': 2})
        check('plot.add_data_markers reports how many were put', result == {'count': 3}, str(result))
        result, _ = request({'cmd': 'plot.add_data_markers', 'count': 2})
        check('plot.add_data_markers keeps the options left out from the last time', result == {'count': 2}, str(result))
        for refused in [{'cmd': 'plot.add_data_markers', 'count': 3, 'stride': 100000}, {'cmd': 'plot.add_data_markers', 'shape': 'star'},
                        {'cmd': 'plot.add_data_markers', 'count': 0}, {'cmd': 'plot.add_data_markers', 'first_row': -1}]:
            request(refused, False)
        result, _ = request({'cmd': 'plot.set_colormap', 'colormap': 'viridis'})
        check('plot.set_colormap reports the scale', result == {'colormap': 'viridis'}, str(result))
        request({'cmd': 'plot.set_colormap', 'colormap': 'nothing'}, False)
        request({'cmd': 'plot.set_colormap'}, False)
        # the exports
        result, _ = request({'cmd': 'plot.export', 'format': 'svg', 'file': 'plot.svg'})
        svg = open(os.path.join(folder, 'plot.svg')).read()
        check('plot.export svg writes the picture into the model folder', os.path.basename(result['file']) == 'plot.svg' and result['bytes_written'] > 100 and
              svg.lstrip().startswith(('<?xml', '<svg')), str(result))
        # W656: the panel as shown, its axes text at the page's 12 px and its curves in their colors
        check('W656: plot.export svg draws the axes text at the panel\'s size', 'font-size="12"' in svg, svg[:400])
        result, _ = request({'cmd': 'plot.export', 'format': 'pdf', 'file': 'plot.pdf'})
        check('plot.export pdf writes the picture into the model folder', os.path.basename(result['file']) == 'plot.pdf' and result['bytes_written'] > 100 and
              open(os.path.join(folder, 'plot.pdf'), 'rb').read(4) == b'%PDF', str(result))
        result, _ = request({'cmd': 'data.export', 'target': 'plot_curves', 'file': 'plot.csv'})
        check('data.export of plot_curves writes what the plot shows in the format of the extension', os.path.basename(result['file']) == 'plot.csv' and result['rows_written'] > 0 and
              'curve,x,y' in open(os.path.join(folder, 'plot.csv')).read().splitlines()[:2], str(result))
        result, _ = request({'cmd': 'data.export', 'target': 'plot_curves', 'file': 'plot.out', 'format': 'dat'})
        check('data.export of plot_curves takes the format by name', result['rows_written'] > 0, str(result))
        # W873: a format left out is the one the file's extension names; an extension that names none (or no extension) is an error listing the choices
        result, _ = request({'cmd': 'plot.export', 'file': 'plot-ext.svg'})
        check('W873: plot.export with no format takes svg from the .svg extension', os.path.basename(result['file']) == 'plot-ext.svg' and
              open(os.path.join(folder, 'plot-ext.svg')).read().lstrip().startswith(('<?xml', '<svg')), str(result))
        result, _ = request({'cmd': 'plot.export', 'file': 'plot-ext.pdf'})
        check('W873: ... and pdf from .pdf', open(os.path.join(folder, 'plot-ext.pdf'), 'rb').read(4) == b'%PDF', str(result))
        for odd in ('plot-ext.txt', 'plot-ext'):
            snd(cmd='plot.export', file=odd)
            _, done = col(lambda e: e.get('ev') == 'done')
            check('W873: plot.export of %s with no format names the extensions and the choices' % odd,
                  done.get('status') == 'error' and '.pdf for pdf, .svg for svg' in done.get('error', '') and odd in done.get('error', ''), str(done))
            check('W873: ... and writes nothing', not os.path.exists(os.path.join(folder, odd)))
        # W873: a picker with the format left out (a key, the palette) filters by every format's extension and offers the name with the first's,
        # so a save taken as offered (a browser's download) still names one
        snd(cmd='plot.export', file_picker=True)
        _, ask = col(lambda e: e.get('ev') == 'ask' or e.get('ev') == 'done')
        offered = os.path.basename(ask.get('file', '')) if ask and ask.get('ev') == 'ask' else ''
        check('W873: plot.export by the picker with no format filters by every picture format and offers a .pdf name',
              offered.endswith('.pdf') and all('*.' + f in ask.get('wild', '') for f in ('pdf', 'svg')), str(ask)[:300])
        if not offered and ask and ask.get('ev') == 'ask':
            snd(cmd='answer', id=ask['id'], ok=0)
            col(lambda e: e.get('ev') == 'done')
        if offered:
            snd(cmd='answer', id=ask['id'], file=offered, replace=1)
            _, done = col(lambda e: e.get('ev') == 'done')
            check('W873: ... and the offered name, taken as it is, writes a PDF', done.get('status') == 'ok' and
                  open(os.path.join(folder, offered), 'rb').read(4) == b'%PDF', str(done)[:300])
        for refused in [{'cmd': 'plot.export', 'format': 'svg'}, {'cmd': 'plot.export'}, {'cmd': 'plot.export', 'format': 'svg', 'file': '../plot.svg'}, {'cmd': 'plot.export', 'format': 'pdf', 'file': 'plot.pdf', 'axes_font_size': 12},
                        {'cmd': 'plot.export', 'format': 'pdf', 'file': 'plot.pdf', 'color': True}, {'cmd': 'plot.export', 'format': 'svg', 'file': 'plot.svg', 'color': False},
                        {'cmd': 'data.export', 'target': 'plot_curves', 'file': 'plot.zip', 'format': 'zip'}]:
            request(refused, False)
        # the old forms are gone
        for obsolete in [{'cmd': 'plotvars', 'how': 0, 'names': ['v']}, {'cmd': 'colormap', 'name': 'jet'}]:
            snd(**obsolete)
            evs, _ = col(lambda e: e.get('ev') == 'done')
            check('W524: the old %s command is unknown' % obsolete['cmd'], any('Unknown command' in e.get('error', '') for e in evs if e.get('ev') in ('session.message', 'done')), str(evs)[-300:])
        for obsolete in [
            {'cmd':'click','win':1},
            {'cmd':'key','menu':'main','item':'makewindow'},
            {'cmd':'autox','op':'view','active':0},
            {'cmd':'autox','op':'view','close':0},
            {'cmd':'autox','op':'close'},
            {'cmd':'window.close'},
            {'cmd':'window.close','window':'graph_1'},
            {'cmd':'display','window':'main','x':[0,1]},
            {'cmd':'redraw'},
            {'cmd':'annotation','op':'list'},
            {'cmd':'key','menu':'main','item':'erase'},
            {'cmd':'annotation','op':'list','win':1},
        ]:
            snd(**obsolete)
            events,_=col(lambda e: e.get('ev') == 'done')
            check('registry: old window forms are errors',
                  sum(e.get('ev')== 'done' and e.get('status') == 'error' for e in events)==1
                  and not any(e.get('ev')== 'session.message' and 'error' in e for e in events), str(obsolete))
        # W522: every analysis row returns its declared data, validates before mutation, and has no old route.
        request({'cmd': 'plot.set_variables', 'how': 'phase_plane', 'names': ['V', 'W']})
        result, _ = request({'cmd': 'equilibrium.find'})
        check('W522: equilibrium.find returns values, eigenvalues and named stability',
              result.get('converged') is True and len(result.get('equilibrium', {})) == 2
              and len(result.get('eigenvalues', [])) == 2 and result.get('stability') in ('stable', 'unstable', 'saddle'), str(result))
        bounds = {name: [value, value] for name, value in result.get('equilibrium', {}).items()}
        calls = [
            ({'cmd': 'equilibrium.guess', 'coordinates': {'V': -0.5, 'W': 0.1}}, 'converged'),
            ({'cmd': 'initial_conditions.set_from_equilibrium'}, 'applied'),
            ({'cmd': 'equilibrium.export', 'file': 'w522-equilibrium.dat'}, 'written'),
            ({'cmd': 'equilibrium.configure', 'newton.max_iterations': 100}, 'options'),
            ({'cmd': 'equilibrium.search', 'guesses': 2, 'tolerance': 0.001, 'bounds': bounds}, 'found'),
            ({'cmd': 'equilibrium.range', 'parameter': 'iapp', 'start': 0, 'end': 0.1, 'steps': 1}, 'points_found'),
            ({'cmd': 'nullcline.set_mesh', 'mesh': 20}, 'nullcline_mesh'),
            ({'cmd': 'nullcline.compute'}, 'curves_computed'),
            ({'cmd': 'nullcline.redraw'}, 'drawn'),
            ({'cmd': 'nullcline.set_redraw_mode', 'enabled': True}, 'auto_redraw'),
            ({'cmd': 'nullcline.freeze'}, 'frozen_curves_count'),
            ({'cmd': 'nullcline.range_freeze', 'parameter': 'iapp', 'start': 0, 'end': 0.1, 'steps': 1}, 'steps_frozen'),
            ({'cmd': 'nullcline.animate', 'delay_ms': 0}, 'animated'),
            ({'cmd': 'nullcline.export', 'file': 'w522-nullclines.csv', 'format': 'csv'}, 'points_written'),
            ({'cmd': 'nullcline.delete_frozen'}, 'cleared'),
            ({'cmd': 'direction_field.compute', 'grid': 2, 'scaled': True}, 'vectors_drawn'),
            ({'cmd': 'direction_field.export', 'file': 'w522-dirfield.dat'}, 'written'),
            ({'cmd': 'direction_field.flow', 'grid': 2}, 'trajectories_run'),
            ({'cmd': 'direction_field.colorize', 'grid': 2}, 'cells_colored'),
            ({'cmd': 'direction_field.clear'}, 'cleared')]
        for command, field in calls:
            result, _ = request(command)
            check('W522: ' + command['cmd'] + ' declares and returns ' + field, field in result, str(result))
            request({**command, 'unknown_argument': True}, False)
        request({'cmd': 'equilibrium.find', 'print_eigenvalues': False}, False)
        request({'cmd': 'equilibrium.configure', 'print_eigenvalues': 'yes'}, False)
        request({'cmd': 'equilibrium.search', 'guesses': 1, 'tolerance': 0.001, 'bounds': {'V': [0, 1, 2]}}, False)
        request({'cmd': 'equilibrium.search', 'guesses': 1, 'tolerance': 0.001, 'bounds': {'V': [1, 0]}}, False)
        request({'cmd': 'equilibrium.configure', 'newton.max_iterations': 20, 'newton.tolerance': -1}, False)
        result, _ = request({'cmd': 'equilibrium.configure'})
        check('W522: configure is all or nothing', result.get('options', {}).get('newton.max_iterations') == 100, str(result))
        request('equilibrium.search --guesses 1 --tolerance 0.001 --bounds {"V" [0 0] "W" [0 0]}')
        request({'cmd': 'nullcline.export', 'file': '../outside.dat'}, False)
        for obsolete in [dict(cmd='equilibrium', op='write', name='old.dat'), dict(cmd='dfield', op='write', name='old.dat'),
                         dict(cmd='key', win='equilibrium', key='i'), dict(cmd='key', key='Ctrl+R'), dict(cmd='key', key='I G'),
                         dict(cmd='set', kind='num', name='nullcline_mesh', value=20)]:
            snd(**obsolete); evs, _ = col(lambda e: e.get('ev') == 'done')
            check('W522: old analysis form is unknown', any('Unknown' in e.get('error', '') or 'needs key, and nothing else' in e.get('error', '')
                  for e in evs), str(evs)[-500:])
        # W529: there is no `key` command: the page maps a key to its command itself, and a script sends the command
        snd(cmd='key', key='Ctrl+R'); evs, _ = col(lambda e: e.get('ev') == 'done')
        check('W529: the key command is gone: an unknown command, nothing run',
              len([e for e in evs if e.get('error')]) == 1 and 'Unknown command key' in str(evs[-1].get('error')) and not any(e.get('ev') in ('ask', 'job.computing') for e in evs), str(evs)[-500:])
        # These are real recorded steps, whose JSON commands retain names.
        snd(cmd='recording.start'); col(lambda e: e.get('ev') == 'done')
        request({'cmd': 'window.new', 'name': 'Recorded graph'})
        # W793: a setting changed while recording (the page folds a panel) is the user's, not a step: the replay would refuse it
        request({'cmd': 'settings.configure', 'group': 'page', 'values': {'folds': '["+num"]'}})
        request({'cmd': 'window.rename', 'window': 'Recorded graph', 'name': 'Recorded phase plane'})
        request({'cmd': 'window.select', 'window': 'main'})
        request({'cmd': 'window.close', 'window': 'Recorded phase plane'})
        snd(cmd='recording.stop', file='named.recx'); col(lambda e: e.get('ev') == 'done')
        with open(os.path.join(folder, 'named.recx'), encoding='utf-8') as f: text = f.read()
        _, _, steps, written, computed = read_recx(text)
        check('registry: recording keeps dotted commands and quoted window names', written == computed and
              [step['cmd']['cmd'] for step, _ in steps] == ['window.new', 'window.rename', 'window.select', 'window.close'] and
              steps[1][0]['cmd']['window'] == 'Recorded graph' and 'win' not in steps[1][0]['cmd'])
        replay_dir = tempfile.mkdtemp(prefix='xppnamed-replay')
        try:
            replay = replay_recording(args.server, args.ode, os.path.join(folder, 'named.recx'), replay_dir)
            check('registry: named window recording replays silently', replay.returncode == 0, replay.stderr[-1000:])
        finally:
            shutil.rmtree(replay_dir)
        generated = ['| Command | Arguments | Kind / category | Menu | Result | Events | Description |',
                     '|---|---|---|---|---|---|---|']
        for command in registry:
            def describe_argument(a):
                text = '`%s`: %s%s%s' % (a['name'], 'required ' if a['required'] else 'optional ', a['type'],
                                         ' (' + ', '.join(a['choices']) + ')' if a['choices'] else
                                         ' (max %s bytes)' % a['max_length'] if a['type'] not in ('boolean', 'integer', 'real', 'list', 'map') else '')
                extras = []
                if 'min' in a: extras.append('at least %s' % a['min'])
                if 'min_of' in a: extras.append('at least the session\'s %s' % a['min_of'])
                if 'max' in a: extras.append('at most %s' % a['max'])
                if 'max_of' in a: extras.append('at most the session\'s %s' % a['max_of'])
                if 'names' in a: extras.append('of %s' % a['names'])
                if 'element' in a: extras.append('of %s, at most %s' % (a['element'], a['max_items']))
                return text + (' [' + ', '.join(extras) + ']' if extras else '')
            groups = {'exactly_one': 'exactly one of', 'at_most_one': 'at most one of', 'together': 'all or none of'}
            arguments = ', '.join(describe_argument(a) for a in command['arguments']) or 'none'
            if command.get('groups'):
                arguments += '; ' + '; '.join('%s %s' % (groups[g['rule']], ', '.join('`%s`' % n for n in g['arguments'])) for g in command['groups'])
            results = ', '.join('`%s`: `%s`' % (r['name'], r['type']) for r in command['result'])
            generated.append('| `%s` | %s | `%s` / %s | %s | %s | %s | %s |' %
                             (command['cmd'], arguments, command['kind'], command['category'],
                              '/'.join(part for part in (command['menu_path'], command['label']) if part), results,
                              ', '.join('`%s`' % e for e in command['events']), command['description']))
        generated = '\n'.join(generated) + '\n'
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs', 'protocol.md')
        with open(path, encoding='utf-8', newline='') as f: doc = f.read()
        start, end = '<!-- registry:start -->\n', '<!-- registry:end -->'
        before, rest = doc.split(start, 1); existing, after = rest.split(end, 1)
        if args.update_registry_docs:
            with open(path, 'w', encoding='utf-8', newline='') as f: f.write(before + start + generated + end + after)
            existing = generated
        check('registry: generated docs match metadata', existing == generated,
              'uv run --locked python tools/servercheck.py --only registry --update-registry-docs')
        # W529: the events table is made from `help events` the same way
        listed, _ = request({'cmd': 'help', 'name': 'events'})
        names = [e['name'] for e in listed['events']]
        check('registry: help events lists every event once, each with its fields and meaning',
              len(names) == len(set(names)) and all(e['description'] and isinstance(e['fields'], list) for e in listed['events'])
              and {'hello', 'done', 'ask', 'exit', 'session.state', 'plot.series', 'autox.diagram'} <= set(names)
              and not {'idle', 'title', 'series', 'state'} & set(names), str(names))
        subscribable = [e['name'] for e in listed['events'] if e['stream'] == e['name']]
        check('registry: the subscribable events are the ones hello names as features', sorted(subscribable) == sorted(hello['features']), str(subscribable))
        declared = {e for c in registry for e in c['events']}
        check('registry: every event a command lists is declared', declared <= set(names), str(sorted(declared - set(names))))
        events_doc = '| Event | Fields | Sent with | Meaning |\n|---|---|---|---|\n' + ''.join(
            '| `%s` | %s | %s | %s |\n' % (e['name'], ', '.join('`%s`' % f for f in e['fields']) or 'none', ('`%s`' % e['stream'] if e['stream'] else 'always'), e['description'])
            for e in listed['events'])
        estart, eend = '<!-- events:start -->\n', '<!-- events:end -->'
        with open(path, encoding='utf-8', newline='') as f: doc = f.read()
        before, rest = doc.split(estart, 1); existing, after = rest.split(eend, 1)
        if args.update_registry_docs:
            with open(path, 'w', encoding='utf-8', newline='') as f: f.write(before + estart + events_doc + eend + after)
            existing = events_doc
        check('registry: generated events docs match metadata', existing == events_doc,
              'uv run --locked python tools/servercheck.py --only registry --update-registry-docs')
    finally:
        if proc.poll() is None:
            snd(cmd='session.quit', save=False)
            try: proc.wait(timeout=5 * SLOW)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        shutil.rmtree(folder, ignore_errors=True)


def check_manifold_export_clock():
    """W533: each branch of a saddle's export starts at the saddle and is written whole, whatever store_from says, and the session's time is left as it was."""
    for model, store_from in (('saddle_manifolds.odex', 0), ('saddle_manifolds_transient.odex', .5)):
        s = Server(args.server, 'tools/models/' + model)
        try:
            s.collect(lambda e: e.get('ev') == 'done')
            s.send(cmd='run.initial')  # the session's clock is now off zero: every branch must still start at the saddle
            s.collect(lambda e: e.get('ev') == 'done')
            s.send(cmd='session.get_state')
            evs, _ = s.collect(lambda e: e.get('ev') == 'done')
            t_before = [e for e in evs if e.get('ev') == 'session.state'][-1]['time']
            check('W533: the session clock is off zero before the export (store_from %g)' % store_from, t_before != 0,
                  str(t_before))
            s.send(cmd='equilibrium.export', file='seed.dat', shoot=True, replace=1)
            evs, _ = s.collect(lambda e: e.get('ev') == 'done')
            done = next((e for e in evs if e.get('ev') == 'done'), {})
            files = sorted(os.path.basename(f) for f in glob.glob(os.path.join(s.run, 'seed-eigen*.dat')))
            check('W533: a saddle export with store_from %g writes every branch, named by its type' % store_from,
                  done.get('status') == 'ok' and files == ['seed-eigen0-unstable.dat', 'seed-eigen1-unstable.dat',
                                                          'seed-eigen2-stable.dat', 'seed-eigen3-stable.dat'], str(done)[:300] + str(files))
            rows = {f: [list(map(float, line.split())) for line in open(os.path.join(s.run, f)) if line.strip()] for f in files}
            whole = all(len(table) == 21 and table[0][0] == 0 and abs(table[-1][0]) == 1 for table in rows.values())
            check('W533: each exported branch starts at the saddle (t = 0) and holds its whole run (store_from %g)' % store_from, whole,
                  str({f: (len(t), t[0][0], t[-1][0]) for f, t in rows.items()})[:500])
            s.send(cmd='session.get_state')
            evs, _ = s.collect(lambda e: e.get('ev') == 'done')
            t_after = [e for e in evs if e.get('ev') == 'session.state'][-1]['time']
            check('W533: the export leaves the session time as it found it (store_from %g)' % store_from, t_after == t_before,
                  '%s -> %s' % (t_before, t_after))
        finally:
            s.close()


def check_session_commands():
    """W528: the session, recording, keymap, events and tool commands of the registry: each answered with its result
    and ending in done, a refused argument naming itself and the old protocol forms refused as unknown commands."""
    folder = tempfile.mkdtemp(prefix='xppbuttons')
    model = os.path.join(folder, 'buttons.ode')
    with open(model, 'w') as f:
        f.write("x'=-x\ninit x=1\n@ total=1,dt=0.1,but=Go:ig,but=Frames:ks\ndone\n")
    config = tempfile.mkdtemp(prefix='xppconfig')
    proc, run_dir, snd, col, _ = launch_server(ode=model, extra_env={'XPP_CONFIG_DIR': config})
    try:
        def last_state(evs):
            return next((e for e in reversed(evs) if e.get('ev') == 'session.state'), None)

        initial, _ = col(lambda e: e.get('ev') == 'done')
        hello = next(e for e in initial if e.get('ev') == 'hello')
        check('W528: the model makes the button, and hello names every event stream the commands take',
              hello.get('userbuttons') == [{'label': 'Go', 'command': 'run.initial'}, {'label': 'Frames', 'command': 'kinescope.export --output frames', 'run': {'cmd': 'kinescope.export', 'output': 'frames', 'file_picker': True}}]
              and 'recording.player' in hello.get('features', []) and 'features' in hello, str(hello.get('userbuttons')))

        def call(answers=(), **command):
            """the done of a command, answering its asks with `answers` (keys or fields), and every event up to it"""
            snd(**command)
            got, pending = [], list(answers)
            while True:
                evs, end = col(lambda e: e.get('ev') in ('done', 'ask'))
                got += evs
                if end is None or end['ev'] == 'done':
                    return (end or {}), got
                reply = pending.pop(0) if pending else {'ok': 0}
                snd(cmd='answer', id=end['id'], **(reply if isinstance(reply, dict) else {'key': reply}))

        def error_of(done):
            return done.get('error', '') if done.get('status') == 'error' else ''

        # the old forms: refused as unknown commands, nothing run
        for old in ('open', 'reload', 'session', 'record', 'play', 'keymap', 'data', 'equations', 'state', 'quit', 'action', 'userbut'):
            snd(cmd=old)
            evs, _ = col(lambda e: e.get('ev') == 'done')
            check('W528: the old command %s is unknown' % old,
                  any('Unknown command %s' % old in e.get('error', '') for e in evs), str(evs)[-300:])
        # the tools
        done, _ = call(cmd='calculator.evaluate', expression='2*3+1')
        check('W528: calculator.evaluate works a formula out', done.get('status') == 'ok' and done['result'] == {'expression': '2*3+1', 'value': 7}, str(done))
        done, _ = call(cmd='calculator.evaluate', expression='2*')
        check('W528: calculator.evaluate refuses a formula that does not compile', 'expression' in error_of(done), str(done))
        done, _ = call(cmd='button.run', index=5)
        check('W528: button.run refuses a button the model lacks', 'no button 5' in error_of(done), str(done))
        done, evs = call(cmd='button.run', index=0)
        st = last_state(evs)
        check('W528: button.run presses the model\'s button: Go ran', done.get('result') == {'ran': True} and st and st['rows'] > 1, str(done))
        done, _ = call(cmd='source.run_action', index=0)
        check('W528: source.run_action refuses a comment with no action', 'no action' in error_of(done), str(done))
        # the state and the source
        done, evs = call(cmd='session.get_state')
        check('W528: session.get_state answers the state\'s members and sends the state event too',
              done.get('result', {}).get('rows') == st['rows'] and done['result']['pars'] == [] and
              any(e.get('ev') == 'session.state' for e in evs), str(done)[:200])
        done, evs = call(cmd='session.get_source')
        check('W528: session.get_source answers the source and the equations, and sends both events',
              done['result']['equations'] == ['dX/dT=(-X)'] and "x' = -x" in done['result']['source']
              and {'session.source', 'session.equations'} <= {e.get('ev') for e in evs}, str(done)[:300])
        # the event subscriptions: added, removed, the encoding kept
        done, _ = call(cmd='events.subscribe', events=['plot.series', 'plot.shown'], encoding='f32')
        check('W528: events.subscribe answers the events now subscribed', done['result'] == {'subscribed': ['plot.series', 'plot.shown']}, str(done))
        done, _ = call(cmd='events.subscribe', events=['plot.marks'])
        check('W528: events.subscribe adds to what the client has', done['result'] == {'subscribed': ['plot.series', 'plot.shown', 'plot.marks']}, str(done))
        done, _ = call(cmd='events.unsubscribe', events=['plot.shown', 'plot.marks'])
        check('W528: events.unsubscribe removes the ones named', done['result'] == {'unsubscribed': ['plot.shown', 'plot.marks']}, str(done))
        done, evs = call(cmd='events.subscribe', events=[])
        check('W528: events.subscribe with no event keeps the rest, and the encoding', done['result'] == {'subscribed': ['plot.series']}, str(done))
        for bad, text in ((dict(events=['nothing']), 'Invalid choice'), (dict(events=['plot.series'], encoding='f64'), 'Invalid choice'),
                          (dict(), 'events'), (dict(events=['plot.series'], diagram='yes'), 'diagram')):
            done, _ = call(cmd='events.subscribe', **bad)
            check('W528: events.subscribe %s is refused' % json.dumps(bad), text in error_of(done), str(done))
        call(cmd='events.unsubscribe', events=ALL_EVENTS)
        # the keymap
        done, evs = call(cmd='keymap.get')
        check('W528: keymap.get answers the user\'s own differences, and sends the keymap event',
              done['result'] == {'bindings': {}, 'pinned': [], 'steps': {}} and any(e.get('ev') == 'keymap.changed' and e['op'] == 'get' for e in evs), str(done))
        done, evs = call(cmd='keymap.set', bindings={'session.reload_model': ['Ctrl+B']}, **P('calculator.evaluate'))
        km = next((e['keymap'] for e in evs if e.get('ev') == 'keymap.changed'), {})
        check('W528: keymap.set writes the parts given and sends the effective keymap',
              done['result'] == {'saved': True} and 'preset' not in km and km.get('pinned') == PINS('calculator.evaluate')
              and os.path.exists(os.path.join(config, 'settings.json')), str(done) + str(km)[:200])
        done, _ = call(cmd='keymap.set', **P('session.reload_model'))
        done2, _ = call(cmd='keymap.get')
        check('W528: keymap.set leaves out what it is not given: the bindings stay',
              done2['result'] == {'bindings': {'session.reload_model': ['Ctrl+B']}, 'pinned': ['session.reload_model'], 'steps': {'session.reload_model': ['session.reload_model']}}, str(done2))
        for bad, text in ((dict(bindings={'session.reload_model': 'Ctrl+B'}), 'bindings'), (dict(bindings={'nosuch': ['Ctrl+B']}), 'nosuch'),
                          (dict(bindings={'session.reload_model': ['ctrl+b']}), 'ctrl+b'), (dict(bindings={'session.reload_model': ['Ctrl+W']}), 'Ctrl+W'),
                          (dict(bindings={'session.reload_model': ['Ctrl+B'], 'calculator.evaluate': ['Ctrl+B']}), 'Ctrl+B'), (dict(pinned=['quit']), 'quit'),
                          (dict(preset='default'), 'preset'),
                          (dict(bindings={'session.reload_model': ['Ctrl+K S']}), 'never a sequence'),
                          (dict(bindings={'session.reload_model': ['Ctrl+K Ctrl+S']}), 'Ctrl+K Ctrl+S'),
                          (dict(bindings={'autox.run': ['Ctrl+R']}), 'run.initial')):
            done, _ = call(cmd='keymap.set', **bad)
            kept, _ = call(cmd='keymap.get')
            check('W528: keymap.set %s is refused, the keymap as it was' % json.dumps(bad),
                  text in error_of(done) and kept['result'] == done2['result'], str(done)[:300])
        done, evs = call(cmd='keymap.reset')
        check('W528: keymap.reset clears the differences, the file stays', done['result'] == {'reset': True}
              and 'bindings' in open(os.path.join(config, 'settings.json')).read() and any(e.get('ev') == 'keymap.changed' and e['op'] == 'reset' for e in evs), str(done))
        # the recording and the player
        done, _ = call(cmd='recording.add_note', note='no recording yet')
        check('W528: recording.add_note refuses while not recording', 'Not recording' in error_of(done), str(done))
        done, _ = call(cmd='recording.stop', file='none')
        check('W528: recording.stop refuses while not recording', 'Not recording' in error_of(done), str(done))
        done, evs = call(cmd='recording.start')
        check('W528: recording.start answers and the state says recording',
              done['result'] == {'recording': True} and last_state(evs)['recording'] == {'steps': 0, 'note': ''}, str(done))
        done, _ = call(cmd='recording.start')
        check('W528: recording.start refuses a second recording', 'Already recording' in error_of(done), str(done))
        done, evs = call(cmd='recording.add_note', note='First run.\nSettles.')
        check('W528: recording.add_note answers, a note may hold line breaks',
              done['result'] == {'note_added': True} and last_state(evs)['recording']['note'] == 'First run.\nSettles.', str(done))
        done, _ = call(cmd='recording.add_note', note='bell\u0007')
        check('W528: recording.add_note refuses another control character', 'note' in error_of(done), str(done))
        call(cmd='run.initial')
        done, evs = call(cmd='recording.stop', file='mine.recx')
        check('W528: recording.stop answers the file and the steps, and ends the recording',
              {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': 'mine.recx', 'steps_recorded': 1} and 'recording' not in last_state(evs)
              and os.path.exists(os.path.join(run_dir, 'mine.recx')), str(done))
        # the session files
        done, evs = call(answers=[{'ok':0}], cmd='session.save')
        check('W517: first session.save asks for its filename and allows cancel', any(is_ask(e) and e.get('kind') == 'file' for e in evs) and done.get('status') == 'ok', str(done))
        done, _ = call(cmd='session.save_as', file='first', data=False)
        check('W528: session.save_as writes name.snapx and answers it',
              {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': 'first.snapx', 'saved': True} and os.path.exists(os.path.join(run_dir, 'first.snapx')), str(done))
        done, evs = call(cmd='session.save', data=False)
        check('W528: session.save then saves to that file with no question', {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': 'first.snapx', 'saved': True}
              and not any(e.get('ev') == 'ask' for e in evs), str(done))
        done, evs = call(answers=[{'key': 'n'}], cmd='session.save_as', file='first', replace=0)
        check('W528: session.save_as asks before replacing without confirm, and a refusal saves nothing',
              done['result']['saved'] is False and any(e.get('ev') == 'ask' for e in evs), str(done))
        done, _ = call(cmd='session.save_copy', file='copy')
        check('W528: session.save_copy answers the file and leaves the session\'s own file', {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': 'copy.snapx', 'copied': True}
              and last_state(call(cmd='session.get_state')[1])['session']['file'].endswith('first.snapx'), str(done))
        for bad in (dict(file='../up'), dict(file='/tmp/x'), dict()):
            done, _ = call(cmd='session.save_as', **bad)
            check('W528: session.save_as %s is refused' % json.dumps(bad), error_of(done) != '' and 'file' in error_of(done), str(done))
        done, _ = call(cmd='session.export_info', file='info.pars')
        check('W528: session.export_info writes the file', {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': 'info.pars', 'written': True}
              and 'Equations' in open(os.path.join(run_dir, 'info.pars')).read(), str(done))
        done, _ = call(cmd='model.export', language='python', file='model_as.py')
        script = os.path.join(run_dir, 'model_as.py')
        check('W764: model.export writes the model as a Python program and answers the file',
              {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': 'model_as.py'} and os.path.exists(script) and 'def rhs(t, _y):' in open(script).read(), str(done))
        for language, marker in (('python_numpy', 'import numpy as np'), ('python_numba', 'from numba import njit')):
            name = 'model_as_%s.py' % language
            done, _ = call(cmd='model.export', language=language, file=name)
            written = open(os.path.join(run_dir, name)).read() if os.path.exists(os.path.join(run_dir, name)) else ''
            check('W766: model.export with language %s writes the model with %s and answers the file' % (language, marker),
                  {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': name} and marker in written and 'def rhs(t, _y):' in written, str(done))
        check('W766: python imports the standard library only', 'numpy' not in open(script).read(), '')
        done, evs = call(answers=[{'key': 'n'}], cmd='model.export', language='python', file='model_as.py')
        check('W764: model.export asks before replacing a file, and a refusal writes nothing',
              any(e.get('ev') == 'ask' for e in evs) and 'declined' in error_of(done), str(done))
        done, _ = call(cmd='model.export', language='julia', file='model_as.jl')
        check('W764: model.export with a language it has not is refused, naming it', 'julia' in error_of(done) and not os.path.exists(os.path.join(run_dir, 'model_as.jl')), str(done))
        done, _ = call(cmd='model.export', language='python', file='../up.py')
        check('W764: model.export takes a file of the model\'s folder only', 'file' in error_of(done), str(done))
        done, _ = call(cmd='session.import_xppaut_state', file='absent.set')
        check('W528: session.import_xppaut_state names the file it cannot read', 'absent.set' in error_of(done), str(done))
        done, evs = call(answers=['d'], cmd='session.open', file='first.snapx')
        check('W528: session.open loads the saved session and sends a new hello',
              {**done['result'], 'file': os.path.basename(done['result']['file'])} == {'file': 'first.snapx', 'loaded': True} and any(e.get('ev') == 'hello' for e in evs), str(done))
        done, _ = call(cmd='session.open', file='missing.snapx')
        check('W528: session.open names a session file that is not there', 'missing.snapx' in error_of(done), str(done))
        done, evs = call(answers=['d'], cmd='session.reload_model')
        check('W528: session.reload_model reloads the model', done['result'] == {'reloaded': True} and any(e.get('ev') == 'hello' for e in evs), str(done))
        done, evs = call(answers=['d'], cmd='session.open_model', file=model)
        res = done.get('result', {})
        check('W528: session.open_model answers the model now loaded, its variables and parameters',
              res.get('variables') == ['X'] and res.get('parameters') == [] and 'buttons' in res.get('model', ''), str(done))
        done, _ = call(cmd='session.open_model', file='/no/such/model.ode')
        check('W528: session.open_model names a model that is not there and keeps this one',
              'model.ode' in error_of(done) and call(cmd='session.get_state')[0]['result']['ics'] == [['X', 1]], str(done))
        for bad, text in ((dict(file='a.ode', example='lecar.odex'), 'one of'), (dict(recent=-1), 'recent'),
                          (dict(recent=5), 'no recent model 5'), (dict(file='x.recx'), 'recording')):
            done, _ = call(cmd='session.open_model', **bad)
            check('W528: session.open_model %s is refused' % json.dumps(bad), text in error_of(done), str(done))
        # the player (it loads the recording's model in its own folder, so after the session files)
        done, _ = call(answers=['d'], cmd='recording.open', file=os.path.join(run_dir, 'mine.recx'), play=False)
        check('W528: recording.open answers the file and the number of steps', done['result'] == {'file': os.path.join(run_dir, 'mine.recx'), 'total_steps': 1}, str(done))
        for bad, text in ((dict(play=True), 'file'),):
            done, _ = call(cmd='recording.open', **bad)
            check('W528: recording.open %s is refused' % json.dumps(bad), text in error_of(done), str(done))
        done, evs = call(cmd='recording.set_speed', speed=2)
        check('W528: recording.set_speed answers the speed', done['result'] == {'speed': 2}, str(done))
        for speed in (0.1, 9):
            done, _ = call(cmd='recording.set_speed', speed=speed)
            check('W528: recording.set_speed %s is outside 0.25 to 8' % speed, 'speed' in error_of(done), str(done))
        done, _ = call(cmd='recording.set_step_note', step=5, note='x')
        check('W528: recording.set_step_note refuses a step the recording lacks', 'no step 5' in error_of(done), str(done))
        done, evs = call(cmd='recording.set_step_note', step=0, note='A note.', replace=1)
        check('W528: recording.set_step_note answers the step and sends the player', done['result'] == {'step': 0} and any(e.get('ev') == 'recording.player' for e in evs), str(done))
        done, _ = call(cmd='recording.pause')
        check('W528: recording.pause answers', done['result'] == {'paused': True}, str(done))
        done, _ = call(cmd='recording.seek', step=0, play=False)
        check('W528: recording.seek answers the step', done['result'] == {'step': 0}, str(done))
        done, _ = call(cmd='recording.close')
        check('W528: recording.close leaves the player', done['result'] == {'closed': True}, str(done))
        for name in ('play', 'pause', 'step', 'close'):
            done, _ = call(cmd='recording.' + name)
            check('W528: recording.%s with no recording open is refused' % name, 'No recording is open' in error_of(done), str(done))
        # the quit: left out asks and a cancel keeps the session; save false leaves at once
        done, evs = call(answers=[{'ok': 0}], cmd='session.quit')
        check('W528: session.quit with save left out asks the leave question, and a cancel keeps the session',
              done['result'] == {'quitting': False} and any(e.get('ev') == 'ask' and e.get('keys') == 'sd' for e in evs), str(done))
        # W796: a browser's quit takes the saved session as a download: a copy in the scratch folder, offered, the session still open
        for what, args, answers in (('the question answered Save session', {}, [{'key': 's'}]), ('save true', {'save': True}, [])):
            done, evs = call(answers=answers, cmd='session.quit', download=True, **args)
            offered = done.get('result', {}).get('file', '')
            check('W796: session.quit with download and %s answers the session file and keeps the session open' % what,
                  done.get('result', {}).get('quitting') is False and offered.endswith('.snapx') and not any(e.get('ev') in ('session.bye', 'exit') for e in evs), str(done))
            check('W796: the offered file is a session archive in a scratch folder, not in the model\'s folder',
                  os.path.isfile(offered) and open(offered, 'rb').read(2) == b'PK' and os.path.dirname(offered) != os.path.dirname(os.path.abspath(model)), offered)
        snd(cmd='session.quit', save=False)
        evs, bye = col(lambda e: e.get('ev') == 'session.bye')
        check('W528: session.quit with save false says bye and leaves at once, with no done',
              bye is not None and not any(e.get('ev') == 'done' for e in evs), str([e.get('ev') for e in evs]))
    finally:
        if proc.poll() is None:
            try:
                snd(cmd='session.quit', save=False)
            except BrokenPipeError:
                pass  # it left between the poll and the write (a quit above was already on its way)
        try:
            proc.wait(timeout=5 * SLOW)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(run_dir, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(config, ignore_errors=True)


def check_export_several():
    """W774: the File > Export > Several window's core parts: hello's default name of each export format, the state's commands that
    cannot run now (the greyed rows: no animation, no captured frames, no array plot), and session.file_exists for a file of the model's
    folder, refused for a path out of it."""
    s = Server(args.server, 'examples/ode/lecar.ode')
    try:
        events, _ = s.collect(lambda e: e.get('ev') == 'done')
        hello = next(e for e in events if e.get('ev') == 'hello')
        names = hello.get('output_names', {})
        check('W774: hello names every export format its file (the core rule: the model base, the format\'s extension, a second kind\'s qualifier)',
              names.get('plot.export.pdf') == 'lecar.pdf' and names.get('array_plot.export.pdf') == 'lecar-array.pdf'
              and names.get('model.export.python_numba') == 'lecar-python_numba.py' and names.get('session.export_info') == 'lecar.txt', str(names))
        s.send(cmd='session.get_state')
        events, _ = s.collect(lambda e: e.get('ev') == 'done')
        state = next(e for e in reversed(events) if e.get('ev') == 'session.state')
        reasons = {u.get('cmd'): u.get('reason') for u in state.get('unavailable', [])}
        check('W774: the state names the three exports that cannot run now, each with its reason',
              reasons == {'animation.export': 'needs an animation loaded', 'kinescope.export': 'needs captured frames',
                          'array_plot.export': 'needs an array plot'}, str(reasons))
        for command, extra, label in [
                ('animation.export', {'output': 'animated_gif', 'file': 'lecar.gif'}, 'Animation'),
                ('kinescope.export', {'output': 'animated_gif', 'file': 'lecar.gif'}, 'Kinescope'),
                ('array_plot.export', {'format': 'pdf', 'file': 'lecar.pdf'}, 'Array plot')]:
            s.send(cmd=command, **extra)
            _, done = s.collect(lambda e: e.get('ev') == 'done')
            want = 'File \u203a Export \u203a %s %s' % (label, reasons[command])  # W775: the submenu's "as" is not part of the sentence
            check('W774: %s refuses with the reason the window greys it with, before it runs' % command,
                  done.get('status') == 'error' and str(done.get('error', '')).startswith(want), str(done))
        s.send(cmd='session.file_exists', file='lecar.txt')
        _, done = s.collect(lambda e: e.get('ev') == 'done')
        check('W774: session.file_exists says a file of the model\'s folder is not there before it is written',
              done.get('status') == 'ok' and done.get('result', {}).get('exists') is False, str(done))
        s.send(cmd='session.export_info', file='lecar.txt')
        _, done = s.collect(lambda e: e.get('ev') == 'done')
        s.send(cmd='session.file_exists', file='lecar.txt')
        _, done = s.collect(lambda e: e.get('ev') == 'done')
        check('W774: session.file_exists finds the file once the export has written it',
              done.get('status') == 'ok' and done.get('result', {}).get('exists') is True, str(done))
        s.send(cmd='session.file_exists', file='../lecar.txt')
        _, done = s.collect(lambda e: e.get('ev') == 'done')
        check('W774: session.file_exists refuses a path out of the model\'s folder, with the core\'s reason',
              done.get('status') == 'error' and 'not a plain file name' in str(done.get('error', '')), str(done))
    finally:
        s.close()

def check_saved_session_leave():
    """W880 (#962): a session saved, or opened from a file, with nothing changed since is not asked to be saved again when another
    model opens (xpp_session_has_unsaved). A change after the save is asked about, and so is an autoX diagram run after it (the
    file does not hold its points), and a session never saved is asked about as before."""
    source = autoxcompare.ROOT / 'examples/ode'

    def finished(snd, col, cmd, **args):
        snd(cmd=cmd, **args)
        col(lambda e: e.get('ev') == 'done')

    def opened_asks(prepare):
        """whether File > Open model asks the leave question once `prepare` has set the session up; the question is answered
        Don't save, so the model opens and the command ends"""
        proc, run_dir, snd, col, _ = launch_server(ode=str(source / 'lecar.odex'))
        try:
            shutil.copy(str(source / 'amari.ode'), run_dir)
            col(lambda e: e.get('ev') == 'done')  # the model the server loaded at start
            prepare(snd, col)
            snd(cmd='session.open_model', file='amari.ode')
            asked = False
            while True:
                evs, end = col(lambda e: e.get('ev') in ('done', 'ask'))
                asked = asked or any(e.get('ev') == 'ask' for e in evs + [end or {}])
                if end is None or end['ev'] == 'done':
                    return asked, end or {}
                snd(cmd='answer', id=end['id'], key='d')
        finally:
            stop_server(proc, run_dir, snd)

    def saved(snd, col):
        finished(snd, col, 'session.save_as', file='first.snapx', data=False)

    def saved_then_changed(snd, col):
        saved(snd, col)
        finished(snd, col, 'value.set_parameters', values={'iapp': 0.1})

    def saved_then_run(snd, col):
        saved(snd, col)
        finished(snd, col, 'autox.open')
        finished(snd, col, 'autox.run', kind='equilibrium')

    asked, end = opened_asks(saved)
    check('W880: a session saved with nothing changed since is not asked to be saved again when a model opens',
          not asked and end.get('status') == 'ok', str((asked, end)))
    asked, end = opened_asks(saved_then_changed)
    check('W880: a change after the save is still asked about when a model opens', asked and end.get('status') == 'ok', str((asked, end)))
    asked, end = opened_asks(saved_then_run)
    check('W880: an autoX run after the save is still asked about (its diagram is not in the saved file)', asked and end.get('status') == 'ok', str((asked, end)))
    asked, end = opened_asks(lambda snd, col: None)
    check('W880: a session never saved is asked about when a model opens, as before', asked and end.get('status') == 'ok', str((asked, end)))

    def saved_then_label(snd, col):
        saved(snd, col)
        finished(snd, col, 'plot.set_2d', x_label='W884 label')

    asked, end = opened_asks(saved_then_label)
    check('W884: a change the session file holds but the values do not (a graph\'s axis label) is asked about after the save',
          asked and end.get('status') == 'ok', str((asked, end)))


def check_equilibrium_exports():
    """W522: explicit side filenames and one error value, including a refused derived destination."""
    s = Server(args.server, 'tools/models/equilibrium_registry.odex')
    try:
        s.collect(lambda e: e.get('ev') == 'done')
        def export(file):
            s.send(cmd='equilibrium.export', file=file, shoot=True, replace=1)
            events, end = s.collect(lambda e: e.get('ev') in ('ask', 'done'))
            if end and end.get('ev') == 'ask':
                s.send(cmd='answer', id=end['id'], ok=0)
                tail, _ = s.collect(lambda e: e.get('ev') == 'done')
                events += tail
            return events, next((e for e in events if e.get('ev') == 'done'), {})
        s.send(cmd='plot.set_autox_freeze', enabled=True)
        s.collect(lambda e: e.get('ev') == 'done')
        events, done = export('seed.dat')
        files = sorted(glob.glob(os.path.join(s.run, 'seed-eigen*.dat')))
        s.send(cmd='plot.freeze_curve')
        _, froze = s.collect(lambda e: e.get('ev') == 'done')
        check('W742: with auto-freeze on, each manifold the export runs leaves its frozen curve (the next one takes slot 2)',
              froze and froze.get('result', {}).get('slot') == 2, str(froze)[:300])
        check('W522: shoot export writes two derived manifold files without filename asks',
              done.get('status') == 'ok' and done.get('result', {}).get('written') is True and len(files) == 2
              and not any(e.get('ev') == 'ask' for e in events), str(events)[-500:])
        rows = [[list(map(float, row.split())) for row in open(file) if row.strip()] for file in files]
        check('W522: manifold exports hold finite time and state columns', len(rows) == 2 and
              all(len(table) >= 2 and all(len(row) == 4 and all(math.isfinite(v) for v in row) for row in table) for table in rows), str(rows)[:500])
        os.mkdir(os.path.join(s.run, 'blocked-eigen0-stable.dat'))
        events, done = export('blocked.dat')
        check('W522: a derived output failure returns one placed error through done',
              done.get('status') == 'error' and done.get('file') == 'command' and done.get('line') == 1
              and 'blocked-eigen0-stable.dat' in done.get('error', '')
              and not any(e.get('ev') == 'session.message' and e.get('error') for e in events), str(events)[-800:])
    finally:
        s.close()
    check_manifold_export_clock()


def check_replace_answer():
    """W780: one answer for replacing a file. Every command takes the replace field (1 replaces without a question, -1
    declines, 0 or left out asks), and confirm, the old spelling of eight commands, is an unknown argument."""
    s = Server(args.server, 'tools/models/equilibrium_registry.odex')
    try:
        s.collect(lambda e: e.get('ev') == 'done')

        def run_command(replace, command):
            """the command with its replace field, its question (if it asks) answered No: (asked, its done, its events)"""
            s.send(replace=replace, **command)
            events, end = s.collect(lambda e: e.get('ev') in ('ask', 'done'))
            asked = end is not None and end.get('ev') == 'ask'
            if asked:
                s.send(cmd='answer', id=end['id'], key='n')
                tail, _ = s.collect(lambda e: e.get('ev') == 'done')
                events += tail
            return asked, next((e for e in reversed(events) if e.get('ev') == 'done'), {}), events

        def content(name):
            with open(os.path.join(s.run, name), 'rb') as f:
                return f.read()

        def answers(label, command, name, declined):
            """the answers to replacing name, which exists: -1 declines, 0 asks (answered No), 1 replaces, and confirm is refused"""
            before = content(name)
            asked, done, _ = run_command(-1, command)
            check('W780: %s with replace -1 declines without a question, keeps the file and says so' % label,
                  not asked and content(name) == before and declined(done), str(done)[:300])
            asked, done, _ = run_command(0, command)
            check('W780: %s with replace 0 asks, and a No keeps the file' % label,
                  asked and content(name) == before and declined(done), str(done)[:300])
            asked, done, _ = run_command(1, command)
            check('W780: %s with replace 1 replaces the file without a question' % label,
                  not asked and content(name) != before and done.get('status') == 'ok', str(done)[:300])
            s.send(replace=0, confirm=True, **command)
            events, end = s.collect(lambda e: e.get('ev') in ('ask', 'done'))
            done = next((e for e in reversed(events) if e.get('ev') == 'done'), {})
            check('W780: %s refuses confirm as an unknown argument, asking nothing' % label,
                  end is not None and end.get('ev') == 'done' and 'Unknown argument "confirm"' in done.get('error', ''), str(events)[-300:])

        def marker(name):
            with open(os.path.join(s.run, name), 'wb') as f:
                f.write(b'existing')

        def declined_result(field):
            return lambda done: done.get('status') == 'ok' and done.get('result', {}).get(field) is False

        def declined_error(done):
            return 'declined' in done.get('error', '')

        # the session files and the simulation information: a decline answers saved, copied or written false
        for command, name, field in (
                ({'cmd': 'session.save_as', 'file': 'answer.snapx'}, 'answer.snapx', 'saved'),
                ({'cmd': 'session.save_copy', 'file': 'answer-copy.snapx'}, 'answer-copy.snapx', 'copied'),
                ({'cmd': 'session.export_info', 'file': 'answer.pars'}, 'answer.pars', 'written')):
            marker(name)
            answers(command['cmd'], command, name, declined_result(field))

        # a recording: its stop writes the file and ends the recording; a decline keeps it going
        marker('answer.recx')
        s.send(cmd='recording.start'); s.collect(lambda e: e.get('ev') == 'done')
        answers('recording.stop', {'cmd': 'recording.stop', 'file': 'answer.recx'}, 'answer.recx', declined_error)


        # the analysis exports: an equilibrium, its nullclines and its direction field
        s.send(cmd='plot.set_variables', how='phase_plane', names=['V', 'W']); s.collect(lambda e: e.get('ev') == 'done')
        s.send(cmd='nullcline.compute'); s.collect(lambda e: e.get('ev') == 'done')
        s.send(cmd='direction_field.compute', grid=2, scaled=True); s.collect(lambda e: e.get('ev') == 'done')
        for command, name in (
                ({'cmd': 'equilibrium.export', 'file': 'answer-equilibrium.dat', 'shoot': False}, 'answer-equilibrium.dat'),
                ({'cmd': 'nullcline.export', 'file': 'answer-nullclines.csv', 'format': 'csv'}, 'answer-nullclines.csv'),
                ({'cmd': 'direction_field.export', 'file': 'answer-dirfield.dat'}, 'answer-dirfield.dat')):
            marker(name)
            answers(command['cmd'], command, name, declined_error)
        # last: a recording open in the player reads and writes its own copy of the folder's files, so the exports above
        # run before it (the player's own file system is a separate question, recorded in the report)
        # a step note writes the recording the player has open
        s.send(cmd='recording.start'); s.collect(lambda e: e.get('ev') == 'done')
        s.send(cmd='window.new', name='note graph'); s.collect(lambda e: e.get('ev') == 'done')
        s.send(cmd='recording.stop', file='note.recx', replace=1); s.collect(lambda e: e.get('ev') == 'done')
        s.send(cmd='recording.open', file='note.recx', play=False)
        opened, ask = s.collect(lambda e: e.get('ev') in ('ask', 'done'))
        if ask and ask.get('ev') == 'ask':
            s.send(cmd='answer', id=ask['id'], key='d')
            tail, _ = s.collect(lambda e: e.get('ev') == 'done')
            opened += tail
        check('W780: the step note check has a recording to open', any(e.get('ev') == 'done' and e.get('status') == 'ok' for e in opened), str(opened)[-300:])
        answers('recording.set_step_note', {'cmd': 'recording.set_step_note', 'step': 0, 'note': 'Answered.'}, 'note.recx', declined_error)
    finally:
        s.close()


def check_data_value_set():
    """W526: the data table, the values and the sets as registry commands: a good call with its result, a
    refused argument with its message, and the old forms refused as unknown."""
    folder = tempfile.mkdtemp(prefix='w526')
    sets_model = os.path.join(folder, 'w526sets.odex')
    with open(sets_model, 'w') as f:
        f.write(versioned("x'=-a*x+b\ny'=-y+c\npar a=1,b=2,c=0.5\ninit x=0.5,y=2\n"
                "options { integration: { dt: 0.02, total_time: 9 } }\n"
                "set \"pa\" { a: 10, b: 20 }\n"
                "set \"mix\" { a: 5, x: 0.9, options: { integration: { dt: 0.1, total_time: 7 }, plot: { axes.x_min: -3, axes.x_max: 3 } } }\n"))
    post_model = os.path.join(folder, 'w526post.odex')
    with open(post_model, 'w') as f:
        f.write(versioned("x'=-x+sin(t)\ninit x=0.5\noptions { integration: { total_time: 50, dt: .05 }, analysis: { histogram.column: x, histogram.low: -1, histogram.high: 1, histogram.bins: 20 }, output: { after_run: histogram } }\n"))
    servers = []
    # this section also runs alone (--only), before the helpers below the registry's are defined
    is_done = lambda e: e.get('ev') == 'done'
    last_state = lambda evs: next((e for e in reversed(evs) if e.get('ev') == 'session.state'), None)

    def stop_server(proc, folder, snd):
        if proc.poll() is None:
            snd(cmd='session.quit', save=False)
            try: proc.wait(timeout=5 * SLOW)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        shutil.rmtree(folder, ignore_errors=True)

    def start(ode=None):
        s = launch_server(ode=ode)
        servers.append(s)
        s[3](is_done)
        return s

    def requester(snd, col):
        def request(**command):
            snd(**command)
            evs, done = col(is_done, timeout=60 * SLOW)
            return evs, (done if done and done.get('ev') == 'done' else {}), [e for e in evs if e.get('ev') == 'data.updated']
        return request

    def good(request, what, expect, **command):
        evs, done, _ = request(**command)
        result = done.get('result')
        # the answer names the full path of the file (W786): the expectation names it by its base name
        named = {**result, 'file': os.path.basename(result['file'])} if isinstance(result, dict) and 'file' in result else result
        check('W526: %s' % what, done.get('status') == 'ok' and (expect(result) if callable(expect) else named == expect),
              json.dumps(done)[:400])
        return result

    def refused(request, why, words, **command):
        evs, done, _ = request(**command)
        check('W526: %s is refused, saying %s' % (json.dumps(command)[:100], words),
              done.get('status') == 'error' and words in done.get('error', '') and 'result' not in done, json.dumps(done)[:400])

    try:
        p, r, snd, col, _ = start()
        request = requester(snd, col)
        # the old forms are no commands
        for old in ({'cmd': 'browser', 'from': 0, 'count': 1}, {'cmd': 'browser', 'op': 'write', 'what': 'table'},
                    {'cmd': 'values', 'op': 'write', 'kind': 'par'}, {'cmd': 'applyset', 'set': 'pa', 'scope': 'all'},
                    {'cmd': 'saveset', 'set': 's', 'mode': 'new', 'scope': 'all'}, {'cmd': 'savedefaults', 'scope': 'all'},
                    {'cmd': 'exportset', 'set': 's', 'scope': 'all', 'file': 'x.odex'}, {'cmd': 'renameset', 'set': 'a', 'to': 'b'},
                    {'cmd': 'deleteset', 'set': 'a'}, {'cmd': 'restoredefaults', 'scope': 'all'},
                    {'cmd': 'value.save_file', 'kind': 'parameters', 'file': 'x.par'}, {'cmd': 'session.import_settings', 'file': 'x.set'},
                    {'cmd': 'slide', 'name': 'iapp', 'value': 1}, {'cmd': 'slider', 'slot': 0, 'name': 'iapp', 'lo': 0, 'hi': 1, 'step': 0.1}):
            snd(**old)
            evs, _ = col(is_done)
            check('W526: the old form %s is an unknown command' % json.dumps(old)[:60],
                  any(e.get('ev') == 'done' and 'Unknown command' in e.get('error', '') for e in evs), str(evs)[:300])
        refused_set = request(cmd='set', kind='par', name='iapp', value=1)
        # ---- value ----
        good(request, 'value.set_parameters sets some parameters and tells the values now',
             {'updated': {'iapp': 0.1, 'gk': 2.0}}, cmd='value.set_parameters', values={'iapp': 0.1, 'gk': 2})
        state = last_state(request(cmd='session.get_state')[0])
        check('W526: ... and the state has them', dict(state['pars'])['iapp'] == 0.1 and dict(state['pars'])['gk'] == 2.0, str(state['pars'][:4]))
        for words, command in (('no parameter named "nosuch"', dict(values={'nosuch': 1})), ('finite number', dict(values={'iapp': 'x'})),
                               ('Missing argument "values"', dict()), ('Unknown argument "extra"', dict(values={'iapp': 1}, extra=1))):
            refused(request, 'value.set_parameters', words, cmd='value.set_parameters', **command)
        check('W526: set with a parameter says to send value.set_parameters',
              refused_set[1].get('status') == 'error' or any('value.set_parameters' in e.get('error', '') for e in refused_set[0]), str(refused_set[0])[:300])
        good(request, 'value.set_by_formula sets a parameter to what a formula works out to', {'name': 'iapp', 'value': 0.2},
             cmd='value.set_by_formula', name='iapp', formula='0.1*2')
        refused(request, 'value.set_by_formula', 'Argument "formula"', cmd='value.set_by_formula', name='iapp', formula='nosuch+')
        good(request, 'value.undo takes the last edit back', {'undone': True}, cmd='value.undo')
        check('W526: ... iapp is 0.1 again', dict(last_state(request(cmd='session.get_state')[0])['pars'])['iapp'] == 0.1)
        good(request, 'value.redo puts it back', {'redone': True}, cmd='value.redo')
        refused(request, 'value.redo with nothing to redo', 'No value edit to redo', cmd='value.redo')
        good(request, 'value.slide sets a parameter', {'name': 'iapp', 'value': 0.07}, cmd='value.slide', name='iapp', value=0.07)
        refused(request, 'value.slide', 'no parameter or variable named "nosuch"', cmd='value.slide', name='nosuch', value=1)
        good(request, 'value.configure_slider defines slot 0', {'slot': 0, 'configured': True},
             cmd='value.configure_slider', slot=0, name='iapp', low=-1, high=2, step=0.01)
        sliders = last_state(request(cmd='session.get_state')[0])['sliders']
        check('W526: ... and the state has the slider', sliders and sliders[0]['name'] == 'iapp' and sliders[0]['lo'] == -1
              and sliders[0]['hi'] == 2 and sliders[0]['step'] == 0.01, str(sliders))
        good(request, 'value.configure_slider keeps the slot\'s step when none is given', {'slot': 0, 'configured': True},
             cmd='value.configure_slider', slot=0, name='iapp', low=0, high=1)
        check('W526: ... the step stayed', last_state(request(cmd='session.get_state')[0])['sliders'][0]['step'] == 0.01)
        refused(request, 'value.configure_slider', 'Slot 9', cmd='value.configure_slider', slot=9, name='iapp', low=0, high=1)
        refused(request, 'value.configure_slider', 'finite low < high', cmd='value.configure_slider', slot=0, name='iapp', low=1, high=0)
        good(request, 'value.delete_slider empties the slot', {'slot': 0, 'removed': True}, cmd='value.delete_slider', slot=0)
        refused(request, 'value.delete_slider', 'Slot 5', cmd='value.delete_slider', slot=5)
        state = last_state(request(cmd='session.get_state')[0])
        with open(os.path.join(r, 'w526.par'), 'w') as f:
            f.write(xppaut_par(state['pars']))
        request(cmd='value.set_parameters', values={'iapp': 0.5})
        good(request, 'value.import_file reads the parameters back', {'file': 'w526.par', 'kind': 'parameters'},
             cmd='value.import_file', kind='parameters', file='w526.par')
        check('W526: ... iapp is what was saved', dict(last_state(request(cmd='session.get_state')[0])['pars'])['iapp'] == 0.07)
        request(cmd='value.set_parameters', values={'iapp': 0.5})
        good(request, 'W873: value.import_file with no kind takes it from the .par extension', {'file': 'w526.par', 'kind': 'parameters'}, cmd='value.import_file', file='w526.par')
        check('W873: ... iapp is what was saved again', dict(last_state(request(cmd='session.get_state')[0])['pars'])['iapp'] == 0.07)
        with open(os.path.join(r, 'w873.txt'), 'w') as f:
            f.write(xppaut_par(state['pars']))
        refused(request, 'W873: value.import_file of a file whose extension is neither', '.par for parameters, .ic for initial_conditions', cmd='value.import_file', file='w873.txt')
        refused(request, 'W873: value.import_file with neither kind nor file', 'kind', cmd='value.import_file')
        refused(request, 'value.import_file of a file that is not there', 'w526gone.par', cmd='value.import_file', kind='parameters', file='w526gone.par')
        refused(request, 'value.import_file with a path', 'not a plain file name', cmd='value.import_file', kind='parameters', file='../x.par')
        # ---- browser ----
        request(cmd='run.initial')
        result = good(request, 'data.page gives the block asked for',
                      lambda v: v['first_row'] == 10 and v['total_rows'] == 601 and len(v['rows']) == 3 and len(v['rows'][0]) == 2,
                      cmd='data.page', from_row=10, count=3, first_column=2, columns=1)
        evs, done, blocks = request(cmd='data.page', from_row=10, count=3, first_column=2, columns=1)
        check('W526: ... the browser event carries the same rows', blocks and blocks[-1]['data'] == result['rows'] and blocks[-1]['from'] == 10
              and blocks[-1]['cols'][:3] == ['T', 'V', 'W'], str(blocks)[:300])
        for words, command in (('at least 0', dict(from_row=-1, count=1)), ('at most 2000', dict(from_row=0, count=2001)),
                               ('at most 500', dict(from_row=0, count=1, columns=501)), ('at least 1', dict(from_row=0, count=1, first_column=0)),
                               ('Missing argument "count"', dict(from_row=0))):
            refused(request, 'data.page', words, cmd='data.page', **command)
        row100 = request(cmd='data.page', from_row=100, count=1, first_column=1, columns=2)[1]['result']['rows'][0]
        good(request, 'data.find selects the row nearest a value', {'row_found': 100}, cmd='data.find', column='v', value=row100[1])
        refused(request, 'data.find of a column the data has not', 'no column named "nosuch"', cmd='data.find', column='nosuch', value=1)
        refused(request, 'data.find of a value that is no number', 'finite number', cmd='data.find', column='v', value='x')
        good(request, 'data.set_slice_start keeps the data from a row on', {'first_row': 10}, cmd='data.set_slice_start', row=10)
        refused(request, 'data.set_slice_end before the first row kept', 'must not come before the first row kept, 10', cmd='data.set_slice_end', row=5)
        good(request, 'data.set_slice_end keeps the data up to a row', {'last_row': 50}, cmd='data.set_slice_end', row=50)
        evs, done, blocks = request(cmd='data.page', from_row=0, count=1)
        check('W526: ... the block says the rows kept', blocks and blocks[-1]['start'] == 10 and blocks[-1]['end'] == 51, str(blocks)[:200])
        refused(request, 'data.set_slice_start past the data', 'not in the data', cmd='data.set_slice_start', row=601)
        good(request, 'data.tabulate_column writes the rows kept as a lookup table', {'file': 'w526.tab', 'rows_written': 41},
             cmd='data.tabulate_column', variable='v', x_low=0, x_high=1, file='w526.tab')
        check('W526: ... its first line is the count', open(os.path.join(r, 'w526.tab')).readline().strip() == '41')
        refused(request, 'data.tabulate_column of a reversed range', 'low end below its high end', cmd='data.tabulate_column', variable='v', x_low=1, x_high=0, file='x.tab')
        refused(request, 'data.tabulate_column of an unknown column', 'no column named "nosuch"', cmd='data.tabulate_column', variable='nosuch', x_low=0, x_high=1, file='x.tab')
        refused(request, 'data.tabulate_column to a path', 'not a plain file name', cmd='data.tabulate_column', variable='v', x_low=0, x_high=1, file='a/b.tab')
        good(request, 'data.restore_full_slice keeps all the data again', {'first_row': 0, 'last_row': 600}, cmd='data.restore_full_slice')
        evs, done, blocks = request(cmd='data.page', from_row=0, count=1)
        check('W526: ... the block says all the rows', blocks and blocks[-1]['start'] == 0 and blocks[-1]['end'] == 601, str(blocks)[:200])
        good(request, 'data.add_column adds a column computed from the others', {'column': 'VW', 'added': True},
             cmd='data.add_column', name='vw', formula='v*w')
        evs, done, blocks = request(cmd='data.page', from_row=0, count=2, first_column=1, columns=500)
        check('W526: ... the block has it, computed', blocks and blocks[-1]['cols'][-1] == 'VW'
              and abs(blocks[-1]['data'][1][-1] - blocks[-1]['data'][1][1] * blocks[-1]['data'][1][2]) < 1e-5, str(blocks)[:300])
        refused(request, 'data.add_column of a name the data has', 'already has a column named "VW"', cmd='data.add_column', name='VW', formula='v')
        refused(request, 'data.add_column with a formula that does not compile', 'Argument "formula"', cmd='data.add_column', name='zz', formula='v*')
        good(request, 'data.replace_column replaces a column by a sequence', {'column': 'vw', 'replaced': True},
             cmd='data.replace_column', column='vw', formula='1:601')
        evs, done, blocks = request(cmd='data.page', from_row=0, count=3, first_column=1, columns=500)
        check('W526: ... its values are the sequence', blocks and [row[-1] for row in blocks[-1]['data']] == [1, 2, 3], str(blocks)[:300])
        good(request, 'data.undo_replace puts the column back', {'undone': True}, cmd='data.undo_replace')
        refused(request, 'data.undo_replace with nothing replaced', 'No replacement to undo', cmd='data.undo_replace')
        refused(request, 'data.replace_column with a bad formula', 'Illegal formula', cmd='data.replace_column', column='vw', formula='v*')
        refused(request, 'data.replace_column of a variable that is not there', 'No such variable', cmd='data.replace_column', column='vw', formula='@nosuch')
        refused(request, 'data.delete_column of a model column', 'Choose an added column', cmd='data.delete_column', name='v')
        good(request, 'data.export writes the table in a format', {'file': 'w526.csv', 'rows_written': 601},
             cmd='data.export', target='table', format='csv', file='w526.csv')
        refused(request, 'data.export with a format it has not', 'Invalid choice "xls"', cmd='data.export', target='table', format='xls', file='x.xls')
        refused(request, 'data.export with a target it has not', 'Invalid choice "all"', cmd='data.export', target='all', format='csv', file='x.csv')
        good(request, 'data.export writes what the plot shows', {'file': 'w526c.csv', 'rows_written': 601},
             cmd='data.export', target='plot_curves', format='csv', file='w526c.csv')
        good(request, 'data.load reads a data file into the table', {'file': 'w526.csv', 'rows_loaded': 601}, cmd='data.load', file='w526.csv')
        refused(request, 'data.load of a file that is not there', 'w526gone.csv', cmd='data.load', file='w526gone.csv')
        good(request, 'data.delete_column deletes an added column', {'deleted': True}, cmd='data.delete_column', name='vw')
        refused(request, 'data.delete_column with none left', 'no column named "vw"', cmd='data.delete_column', name='vw')
        good(request, 'data.transpose shows the data transposed', {'transposed_rows': 2, 'transposed_cols': 1},
             cmd='data.transpose', first_column='v', columns=2, column_skip=1, first_row=0, rows=1, row_skip=1)
        for words, command in (('reach column 7', dict(columns=7)), ('at most 5 columns', dict(rows=6)), ('reach row 601', dict(first_row=1, rows=2, row_skip=600)),
                               ('at least 1', dict(columns=0)), ('no column named "nosuch"', dict(first_column='nosuch'))):
            refused(request, 'data.transpose', words, cmd='data.transpose', **command)
        # ---- the model's @ postprocess ----
        pp, rp, sp, cp, _ = start(post_model)
        post = requester(sp, cp)
        post(cmd='run.initial')
        post(cmd='histogram.compute')
        evs, _, blocks = post(cmd='data.page', from_row=0, count=1)
        check('W526: the data table shows the histogram of the model\'s @ postprocess', blocks and blocks[-1]['rows'] == 21, str(blocks)[:200])
        # ---- W615: after_run_file, the analysis in a file of its own while output.dat keeps the trajectory ----
        for named in (False, True):
            with tempfile.TemporaryDirectory(prefix='w615after') as after:
                with open(os.path.join(after, 'm.odex'), 'w') as f:
                    f.write(versioned("x'=-x+sin(t)\ninit x=0.5\noptions { integration: { total_time: 50, dt: .05 }, analysis: { histogram.column: x, histogram.low: -1, histogram.high: 1, histogram.bins: 20 }, output: { after_run: histogram"
                                      + (', after_run_file: "hist.csv"' if named else '') + " } }\n"))
                subprocess.run([os.path.abspath(args.server), 'm.odex', '--silent'], cwd=after, capture_output=True, text=True, timeout=60 * SLOW)
                rows = lambda name: len(open(os.path.join(after, name)).read().splitlines()) if os.path.isfile(os.path.join(after, name)) else -1
                check('W615: after_run_file %s: output.dat is %s' % ('set' if named else 'unset', 'the trajectory (1001 rows)' if named else 'the histogram (21 rows)'),
                      rows('output.dat') == (1001 if named else 21), str(rows('output.dat')))
                check('W615: after_run_file %s: the histogram file %s' % ('set' if named else 'unset', 'has its 20 bins' if named else 'is not written'),
                      (rows('hist.csv') == 23) if named else rows('hist.csv') == -1, str(rows('hist.csv')))
        # ---- set ----
        ps, rs, ss, cs, _ = start(sets_model)
        sets = requester(ss, cs)
        text = lambda: open(os.path.join(rs, 'w526sets.odex')).read()
        good(sets, 'set.apply applies the parameters of a set', {'applied': 'pa', 'scope': 'parameters'}, cmd='set.apply', name='pa', scope='parameters')
        check('W526: ... the state has them', dict(last_state(sets(cmd='session.get_state')[0])['pars'])['a'] == 10)
        for words, command in (('the model has no set nosuch', dict(name='nosuch', scope='all')), ('Invalid choice "bogus"', dict(name='pa', scope='bogus')),
                               ('Missing argument "scope"', dict(name='pa')), ('Unknown window "graph_8"', dict(name='pa', scope='all', window='graph_8')),
                               ('a graph is a target of scope all or plot', dict(name='pa', scope='parameters', window='main'))):
            refused(sets, 'set.apply', words, cmd='set.apply', **command)
        good(sets, 'set.save_new writes a new set into the file', {'name': 's1', 'saved': True}, cmd='set.save_new', name='s1', scope='parameters')
        check('W526: ... the file has it', 'set "s1" {' in text())
        refused(sets, 'set.save_new of a name that is a set', 'already a set', cmd='set.save_new', name='s1', scope='parameters')
        refused(sets, 'set.save_new with a state it has not', 'Invalid choice "next"', cmd='set.save_new', name='s2', scope='parameters', state='next')
        refused(sets, 'set.save_new of the last state before any run', 'no run has reached a state', cmd='set.save_new', name='s2', scope='initial', state='last')
        good(sets, 'set.save_into replaces a part of a set', {'name': 'mix', 'updated': True}, cmd='set.save_into', name='mix', scope='initial')
        refused(sets, 'set.save_into of a set the file has not', 'no set nosuch', cmd='set.save_into', name='nosuch', scope='parameters')
        good(sets, 'set.save_defaults writes the values as the model\'s own', {'saved_as_defaults': True}, cmd='set.save_defaults', scope='parameters')
        good(sets, 'set.export writes a set into another file', {'file': 'w526out.odex', 'name': 'e1', 'exported': True},
             cmd='set.export', name='e1', scope='parameters', file='w526out.odex')
        check('W526: ... the file has it', 'set "e1" {' in open(os.path.join(rs, 'w526out.odex')).read())
        refused(sets, 'set.export into the model file', 'is the model file', cmd='set.export', name='x1', scope='parameters', file='w526sets.odex')
        good(sets, 'set.rename renames a set of the file', {'from': 's1', 'to': 's3', 'renamed': True}, cmd='set.rename', **{'from': 's1'}, to='s3')
        refused(sets, 'set.rename to a name that is a set', 'already a set', cmd='set.rename', **{'from': 's3'}, to='mix')
        good(sets, 'set.delete deletes a set of the file', {'name': 's3', 'deleted': True}, cmd='set.delete', name='s3')
        check('W526: ... the file no longer has it', 'set "s3"' not in text())
        refused(sets, 'set.delete of a set the file has not', 'no set nosuch', cmd='set.delete', name='nosuch')
        good(sets, 'set.restore_defaults puts the model\'s values back', {'restored': True}, cmd='set.restore_defaults', scope='all')
        good(sets, 'set.restore_defaults of one parameter', {'restored': True}, cmd='set.restore_defaults', scope='parameters', field='a')
        refused(sets, 'set.restore_defaults of one field of all', 'restoring all takes no field', cmd='set.restore_defaults', scope='all', field='a')
        # the recording of these commands replays
        sets(cmd='recording.start')
        sets(cmd='value.set_parameters', values={'a': 3})
        sets(cmd='set.apply', name='pa', scope='parameters')
        sets(cmd='recording.stop', file='w526.recx')
        replay = replay_recording(args.server, sets_model, os.path.join(rs, 'w526.recx'), rs)
        check('W526: a recording of value.set_parameters and set.apply replays', replay.returncode == 0, replay.stderr[-300:])
    finally:
        for server in servers:
            stop_server(server[0], server[1], server[2])
        shutil.rmtree(folder, ignore_errors=True)


def check_kinescope_animation_array_plot():
    """W527: the kinescope, the animation and the array plot on the registry: each command's good call with its result,
    a refused argument with its message, the pictures asked of the client, a Go steered by commands sent while it plays,
    and the old forms unknown."""
    proc, run_dir, snd, col, _ = launch_server()
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gui_test.ani'), run_dir)
    with open(os.path.join(run_dir, 'nograb.ani'), 'w') as f:
        f.write('dimension 0;0;1;1\nline 0;0;1;1\ndone\n')
    aplots = lambda evs: [e for e in evs if e.get('ev') == 'array_plot.shown']
    exists = lambda *names: all(os.path.exists(os.path.join(run_dir, n)) for n in names)
    head = lambda name, n: open(os.path.join(run_dir, name), 'rb').read(n)

    def req(command, ok=True):
        """the command's done event and every event up to it, the client's pictures asked for answered"""
        snd(**command)
        got = []
        while True:
            evs, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=60 * SLOW)
            got += evs
            if e is None or e['ev'] == 'done':
                break
            snd(cmd='answer', id=e['id'], **(pixels(e) if e['kind'] == 'pixels' else {'ok': 0}))
        done = got[-1] if got and got[-1].get('ev') == 'done' else {}
        check('W527: %s %s' % (command['cmd'], 'is done' if ok else 'is refused: ' + str(done.get('error'))[:80]),
              done.get('status') == ('ok' if ok else 'error') and (ok or 'result' not in done), str(got[-3:])[:400])
        return done.get('result', {}), got, done.get('error', '')

    is_done = lambda e: e.get('ev') == 'done'
    pixels = lambda e: {'w': 2, 'h': 1, 'rgb': base64.b64encode(bytes([255, 0, 0, 0, 0, 255])).decode()}

    try:
        col(is_done)
        # the kinescope
        result, evs, _ = req({'cmd': 'kinescope.capture'})
        result2, evs2, _ = req({'cmd': 'kinescope.capture'})
        films = [e for e in evs2 if e.get('ev') == 'kinescope.film']
        check('W527: kinescope.capture counts the frames and sends the film event', result == {'frame_count': 1} and result2 == {'frame_count': 2}
              and films and films[-1].get('op') == 'capture' and films[-1].get('count') == 2, str((result, result2, films)))
        result, evs, _ = req({'cmd': 'kinescope.play'})
        check('W527: kinescope.play shows every frame', result == {'frames_played': 2}
              and any(e.get('ev') == 'kinescope.film' and e.get('op') == 'play' for e in evs), str(result))
        result, evs, _ = req({'cmd': 'kinescope.autoplay', 'cycles': 2, 'frame_ms': 5})
        check('W527: kinescope.autoplay takes the cycles and the delay', result == {'cycles_completed': 2}
              and any(e.get('ev') == 'kinescope.film' and e.get('op') == 'autoplay' and e.get('cycles') == 2 and e.get('delay') == 5 for e in evs), str(result))
        result, evs, _ = req({'cmd': 'kinescope.autoplay'})
        check('W527: kinescope.autoplay keeps the last options', any(e.get('ev') == 'kinescope.film' and e.get('cycles') == 2 and e.get('delay') == 5 for e in evs), str(evs)[-300:])
        for refused in [{'cmd': 'kinescope.autoplay', 'cycles': 0}, {'cmd': 'kinescope.autoplay', 'frame_ms': -1}, {'cmd': 'kinescope.autoplay', 'cycles': 1.5},
                        {'cmd': 'kinescope.export', 'output': 'frames'}, {'cmd': 'kinescope.export', 'output': 'frames', 'file': '../k.gif'},
                        {'cmd': 'kinescope.export', 'output': 'animated_gif', 'file': 'a/b.gif'}, {'cmd': 'kinescope.export', 'file': 'x.gif'},
                        {'cmd': 'kinescope.export', 'output': 'gif', 'file': 'x.gif'}, {'cmd': 'kinescope.capture', 'file': 'x'}]:
            req(refused, False)
        result, evs, _ = req({'cmd': 'kinescope.export', 'output': 'frames', 'file': 'w527_kin.gif'})
        check('W527: kinescope.export output frames asks the pictures and writes the GIFs, numbered from 0',
              {**result, 'file': os.path.basename(result['file'])} == {'file': 'w527_kin.gif', 'frames_saved': 2} and exists('w527_kin_0000.gif', 'w527_kin_0001.gif')
              and not exists('w527_kin.gif') and head('w527_kin_0000.gif', 6) [:4] == b'GIF8', str(result))
        req({'cmd': 'kinescope.export', 'output': 'frames', 'file': 'w673_kin'}, False)
        check('W673: frames named without the format\'s extension are refused, and none is written', not exists('w673_kin_0000') and not exists('w673_kin_0000.gif'))
        os.mkdir(os.path.join(run_dir, 'atomic_0001.gif'))
        req({'cmd': 'kinescope.export', 'output': 'frames', 'file': 'atomic.gif'}, False)
        check('W534: refusing the last frame file writes no earlier frame', not exists('atomic_0000.gif'))
        result, evs, _ = req({'cmd': 'kinescope.export', 'output': 'animated_gif', 'file': 'w527_movie.gif'})
        check('W527: kinescope.export output animated_gif writes one animated GIF', os.path.basename(result.get('file', '')) == 'w527_movie.gif' and exists('w527_movie.gif')
              and result.get('bytes_written') == os.path.getsize(os.path.join(run_dir, 'w527_movie.gif')) > 20, str(result))
        result, evs, _ = req({'cmd': 'kinescope.reset'})
        check('W527: kinescope.reset clears the frames', result == {'cleared': True}
              and any(e.get('ev') == 'kinescope.film' and e.get('op') == 'reset' and e.get('count') == 0 for e in evs), str(result))
        for empty in ('kinescope.play', 'kinescope.autoplay'):
            _, _, error = req({'cmd': empty}, False)
            check('W527: %s says the kinescope holds no frames' % empty, 'holds no frames' in error, error)
        _, _, error = req({'cmd': 'kinescope.export', 'output': 'animated_gif', 'file': 'none.gif'}, False)
        check('W527: kinescope.export with no frames writes nothing, and says what it needs (the window\'s reason)', 'needs captured frames' in error and not exists('none.gif'), error)

        # the animation
        snd(cmd='events.subscribe', events=['animation.frame'])
        col(is_done)
        _, _, error = req({'cmd': 'animation.play'}, False)
        check('W527: animation.play with no stored data says so', 'no stored data' in error, error)
        req({'cmd': 'run.initial'})
        result, evs, _ = req({'cmd': 'animation.open'})
        check('W527: animation.open opens the window and says so', result == {'open': True}
              and any(e.get('ev') == 'animation.state' and e.get('open') == 1 for e in evs), str((result, evs[-3:]))[:300])
        result, evs, _ = req({'cmd': 'animation.load', 'file': 'gui_test.ani'})
        frames = [e for e in evs if e.get('ev') == 'animation.frame']
        _, evs_bad, _ = req({'cmd': 'animation.load', 'file': 'missing.ani'}, False)
        check('W527: animation.load loads the file and its first frame shows; a missing file is an error naming it',
              {**result, 'file': os.path.basename(result['file'])} == {'file': 'gui_test.ani', 'loaded': True} and frames and frames[-1]['pos'] == 0 and evs_bad[-1].get('file') == 'missing.ani', str((result, evs_bad[-1:])))
        for refused in [{'cmd': 'animation.load'}, {'cmd': 'animation.load', 'file': '../gui_test.ani'}]:
            req(refused, False)
        result, _, _ = req({'cmd': 'animation.step', 'rows': 3})
        check('W527: animation.step moves the frame shown', result == {'row': 3}, str(result))
        result, _, _ = req({'cmd': 'animation.seek', 'row': 10})
        check('W527: animation.seek goes to a stored row', result == {'row': 10}, str(result))
        result, _, _ = req({'cmd': 'animation.step', 'rows': -4})
        check('W527: animation.step goes back with a negative number', result == {'row': 6}, str(result))
        result, _, _ = req({'cmd': 'animation.step', 'rows': 2147483647})
        check('W527: animation.step past the last row stops on it', result == {'row': 600}, str(result))
        req({'cmd': 'animation.seek', 'row': 6})
        result, _, _ = req({'cmd': 'animation.set_speed', 'ms': 20})
        check('W527: animation.set_speed sets the delay', result == {'speed_ms': 20}, str(result))
        result, _, _ = req({'cmd': 'animation.faster'})
        result_slower, _, _ = req({'cmd': 'animation.slower'})
        check('W527: animation.faster and slower change the delay by a step', result == {'speed_ms': 18} and result_slower == {'speed_ms': 20}, str((result, result_slower)))
        result, _, _ = req({'cmd': 'animation.pause'})
        check('W527: animation.pause with no Go running changes nothing', result == {'speed_ms': 20}, str(result))
        result, _, _ = req({'cmd': 'animation.set_frame_skip', 'skip': 100})
        check('W527: animation.set_frame_skip sets the skip', result == {'skip': 100}, str(result))
        result, _, _ = req({'cmd': 'animation.set_live_draw', 'enabled': True})
        check('W527: animation.set_live_draw switches drawing while integrating', result == {'live_draw': True}, str(result))
        req({'cmd': 'animation.set_live_draw', 'enabled': False})
        for refused in [{'cmd': 'animation.step'}, {'cmd': 'animation.step', 'rows': 1.5}, {'cmd': 'animation.seek', 'row': -1}, {'cmd': 'animation.seek'},
                        {'cmd': 'animation.set_speed', 'ms': 1001}, {'cmd': 'animation.set_speed', 'ms': -1}, {'cmd': 'animation.set_speed'},
                        {'cmd': 'animation.set_frame_skip', 'skip': 0}, {'cmd': 'animation.set_frame_skip', 'skip': 100000001}, {'cmd': 'animation.set_live_draw', 'enabled': 'yes'},
                        {'cmd': 'animation.set_live_draw'}, {'cmd': 'animation.pause', 'ms': 1}, {'cmd': 'animation.grab_point', 'x': 0}]:
            req(refused, False)
        result, _, _ = req({'cmd': 'animation.reset'})
        check('W527: animation.reset goes back to the first frame', result == {'frame': 0}, str(result))
        req({'cmd': 'animation.set_speed', 'ms': 0})
        result, evs, _ = req({'cmd': 'animation.play'})
        frames = [e for e in evs if e.get('ev') == 'animation.frame']
        check('W527: animation.play plays to the last frame', result == {'playing': False} and frames, str(result))
        result, evs, _ = req({'cmd': 'animation.export', 'output': 'animated_gif', 'file': 'w527_an.gif'})
        check('W527: animation.export output animated_gif writes one animated GIF of the frames', result.get('frames_saved') == 7 and exists('w527_an.gif')
              and head('w527_an.gif', 6) [:4] == b'GIF8', str(result))
        result, evs, _ = req({'cmd': 'animation.export', 'output': 'frames', 'file': 'w527_an.ppm'})
        check('W527: animation.export output frames writes PPM files, numbered from 0', result.get('frames_saved') == 7
              and exists('w527_an_0000.ppm', 'w527_an_0001.ppm', 'w527_an_0006.ppm') and not exists('w527_an.ppm')
              and head('w527_an_0000.ppm', 2) == b'P6', str(result))
        # W873: the output left out is the one the file's extension names (.gif an animated GIF, .ppm the frames)
        result, evs, _ = req({'cmd': 'animation.export', 'file': 'w873_an.gif'})
        check('W873: animation.export with no output takes animated_gif from .gif', result.get('frames_saved') == 7 and exists('w873_an.gif') and head('w873_an.gif', 6)[:4] == b'GIF8', str(result))
        result, evs, _ = req({'cmd': 'animation.export', 'file': 'w873_an.ppm'})
        check('W873: ... and frames from .ppm', result.get('frames_saved') == 7 and exists('w873_an_0000.ppm') and not exists('w873_an.ppm'), str(result))
        for refused in [{'cmd': 'animation.export', 'file': 'w527_x.txt'}, {'cmd': 'animation.export', 'output': 'gif', 'file': 'w527_x.gif'},
                        {'cmd': 'animation.export', 'output': 'frames'}, {'cmd': 'animation.export', 'output': 'frames', 'file': '../x.ppm'},
                        {'cmd': 'animation.export', 'output': 'animated_gif', 'file': 'w527_x.ppm'}]:
            req(refused, False)
        check('W527: a refused export writes nothing', not exists('w527_x.ppm', 'w527_x.gif'), str(os.listdir(run_dir)))
        _, _, error = req({'cmd': 'animation.grab_point', 'x': 0.5, 'y': 0.5, 'to_x': 0.5}, False)
        check('W527: animation.grab_point takes to_x and to_y together', 'to_x' in error or 'to_y' in error, error)
        req({'cmd': 'animation.load', 'file': 'nograb.ani'})
        _, _, error = req({'cmd': 'animation.grab_point', 'x': 0.5, 'y': 0.5}, False)
        check('W527: animation.grab_point on an animation with no grab points says so', 'no grab points' in error, error)
        req({'cmd': 'animation.load', 'file': 'gui_test.ani'})
        # a Go steered by the commands sent while it plays: its speed, then Pause stops it where it is
        req({'cmd': 'animation.set_speed', 'ms': 30})
        req({'cmd': 'animation.reset'})
        snd(cmd='animation.play')
        pre, _ = col(lambda e: e.get('ev') == 'animation.frame' and e.get('pos', 0) >= 3, timeout=60 * SLOW)
        snd(cmd='animation.faster')
        snd(cmd='animation.pause')
        evs, first = col(lambda e: e.get('ev') == 'done', timeout=60 * SLOW)
        evs2, second = col(lambda e: e.get('ev') == 'done', timeout=60 * SLOW)
        evs3, third = col(lambda e: e.get('ev') == 'done', timeout=60 * SLOW)
        stopped = [e['pos'] for e in pre + evs + evs2 + evs3 if e.get('ev') == 'animation.state'][-1:]
        check('W527: Go ends on Pause, and each command sent meanwhile has its own done after it, in the order sent',
              first and first.get('result') == {'playing': False} and second and second.get('result') == {'speed_ms': 28}
              and third and third.get('result') == {'speed_ms': 28} and stopped and stopped[0] < 600, str((first, second, third, stopped)))

        # the array plot
        _, _, error = req({'cmd': 'array_plot.redraw'}, False)
        check('W527: array_plot.redraw with no window says so', 'No array plot is open' in error, error)
        for command in ('array_plot.configure', 'array_plot.fit', 'array_plot.scroll'):
            _, _, error = req({'cmd': command, **({'first_row': 1} if command.endswith('scroll') else {})}, False)
            check('W527: %s with no window says so' % command, 'No array plot is open' in error, error)
        result, evs, _ = req({'cmd': 'array_plot.open'})
        check('W527: array_plot.open opens the window', result == {'open': True}
              and any(e.get('ev') == 'window.created' and e.get('win') == 'array_plot_1' for e in evs), str(result))
        result, evs, _ = req({'cmd': 'array_plot.configure', 'first_column': 'V', 'columns': 2, 'rows': 20, 'row_skip': 5, 'z_min': -1, 'z_max': 1, 'auto_redraw': False})
        ap = aplots(evs)
        check('W527: array_plot.configure sets the columns, rows and scale and the plot shows them',
              result == {'configured': True} and ap and (ap[-1]['nx'], ap[-1]['ny'], ap[-1]['zmin'], ap[-1]['zmax'], ap[-1]['first_row']) == (2, 20, -1, 1, 0), str(ap[-1:])[:300])
        result, evs, _ = req({'cmd': 'array_plot.configure', 'rows': 10})
        check('W527: array_plot.configure leaves what it does not name', aplots(evs) and (aplots(evs)[-1]['ny'], aplots(evs)[-1]['zmin']) == (10, -1), str(aplots(evs)[-1:])[:200])
        for refused in [{'cmd': 'array_plot.configure', 'z_min': 2}, {'cmd': 'array_plot.configure', 'z_max': -5}, {'cmd': 'array_plot.configure', 'first_column': 'nothing'},
                        {'cmd': 'array_plot.configure', 'columns': 0}, {'cmd': 'array_plot.configure', 'rows': 0}, {'cmd': 'array_plot.configure', 'row_skip': 0},
                        {'cmd': 'array_plot.configure', 'column_skip': 0}, {'cmd': 'array_plot.configure', 'first_row': -1}, {'cmd': 'array_plot.configure', 'auto_redraw': 'yes'},
                        {'cmd': 'array_plot.configure', 'columns': 2000000}, {'cmd': 'array_plot.configure', 'columns': 1001, 'rows': 1001},
                        {'cmd': 'array_plot.configure', 'rows': 1000, 'row_skip': 2147483647}]:
            req(refused, False)
        result, evs, _ = req({'cmd': 'array_plot.redraw'})
        check('W527: array_plot.redraw sends the plot again', result == {'redrawn': True} and aplots(evs), str(result))
        result, evs, _ = req({'cmd': 'array_plot.fit'})
        ap = aplots(evs)
        check('W527: array_plot.fit sets the scale to the data shown', ap and abs(result['fitted_min'] - ap[-1]['zmin']) < 1e-5
              and abs(result['fitted_max'] - ap[-1]['zmax']) < 1e-5 and result['fitted_min'] < result['fitted_max'], str((result, ap[-1:]))[:300])
        result, evs, _ = req({'cmd': 'array_plot.scroll', 'first_row': 7})
        check('W527: array_plot.scroll shows the plot from a stored row', result == {'first_row': 7} and aplots(evs) and aplots(evs)[-1]['first_row'] == 7, str(result))
        for refused in [{'cmd': 'array_plot.scroll', 'first_row': -1}, {'cmd': 'array_plot.scroll'}, {'cmd': 'array_plot.scroll', 'first_row': 1.5},
                        {'cmd': 'array_plot.scroll', 'first_row': 2147483647}]:
            req(refused, False)
        result, evs, _ = req({'cmd': 'array_plot.configure', 'top_label': 'top', 'side_label': 'side', 'bottom_label': 'bottom'})
        check('W779: array_plot.configure takes the three labels and sets them alone', result == {'configured': True}, str(result))
        result, evs, _ = req({'cmd': 'array_plot.export', 'format': 'pdf', 'file': 'w527_ap.pdf'})
        check('W527: array_plot.export format pdf writes the picture', {**result, 'file': os.path.basename(result['file'])} == {'file': 'w527_ap.pdf'} and head('w527_ap.pdf', 4) == b'%PDF', str(result))
        _, _, error = req({'cmd': 'array_plot.export', 'format': 'gif', 'file': 'w527_apl.gif', 'top_label': 'top'}, False)
        check('W779: array_plot.export takes no label: format gif refuses top_label, naming it, and writes nothing',
              'top_label' in error and not exists('w527_apl.gif'), error)
        result, evs, _ = req({'cmd': 'array_plot.export', 'format': 'gif', 'file': 'w527_ap.gif'})
        check('W527: array_plot.export format gif asks the picture and writes it', os.path.basename(result.get('file', '')) == 'w527_ap.gif'
              and result.get('bytes_written') == os.path.getsize(os.path.join(run_dir, 'w527_ap.gif')) > 20 and head('w527_ap.gif', 6) [:4] == b'GIF8', str(result))
        result, evs, _ = req({'cmd': 'array_plot.export', 'file': 'w873_ap.pdf'})
        check('W873: array_plot.export with no format takes pdf from the .pdf extension', exists('w873_ap.pdf') and head('w873_ap.pdf', 4) == b'%PDF', str(result))
        for refused in [{'cmd': 'array_plot.export', 'format': 'pdf'}, {'cmd': 'array_plot.export', 'format': 'pdf', 'file': '../a.pdf'}, {'cmd': 'array_plot.export', 'format': 'gif'},
                        {'cmd': 'array_plot.export', 'format': 'gif', 'file': 'a/b.gif'}, {'cmd': 'array_plot.export', 'file': 'a.txt'}, {'cmd': 'array_plot.export', 'format': 'svg', 'file': 'a.svg'}, {'cmd': 'array_plot.range', 'file': 'r.gif', 'steps': 0}, {'cmd': 'array_plot.range'},
                        {'cmd': 'array_plot.range', 'file': 'r.gif', 'still': 'yes'}, {'cmd': 'array_plot.range', 'file': 'r.gif', 'variable': 'nothing'}]:
            req(refused, False)
        check('W527: a refused range leaves the next run alone', not exists('r.gif'), str(os.listdir(run_dir)))
        result, evs, _ = req({'cmd': 'array_plot.range', 'still': True, 'tag': True, 'file': 'w527_ar.gif', 'variable': 'iapp', 'start': 0, 'end': 0.1, 'steps': 1})
        check('W527: array_plot.range saves a GIF per run, tagged with the value, numbered from 0',
              result == {'steps_completed': 2} and exists('w527_ar_0000.gif', 'w527_ar_0001.gif') and not exists('w527_ar.gif')
              and any(e.get('tag') for e in aplots(evs)), str((result, os.listdir(run_dir))))
        result, evs, _ = req({'cmd': 'array_plot.range', 'still': False, 'file': 'w527_arm.gif', 'steps': 1})
        check('W527: array_plot.range with still false writes one movie', result == {'steps_completed': 2} and exists('w527_arm_0000.gif')
              and not exists('w527_arm_0001.gif'), str((result, os.listdir(run_dir))))
        # the old forms are gone
        for obsolete in [{'cmd': 'ani', 'op': 'pause'}, {'cmd': 'ani', 'op': 'speed', 'ms': 5}, {'cmd': 'ani', 'op': 'step', 'n': 1}, {'cmd': 'ani', 'op': 'seek', 'pos': 1},
                         {'cmd': 'ani', 'op': 'mouse', 'what': 'down', 'u': 0.5, 'v': 0.5}, {'cmd': 'aplot', 'op': 'scroll', 'dy': 1}]:
            snd(**obsolete)
            evs, _ = col(lambda e: e.get('ev') == 'done')
            check('W527: the old %s %s form is unknown' % (obsolete['cmd'], obsolete['op']),
                  any('Unknown command' in e.get('error', '') for e in evs if e.get('ev') == 'done'), str(evs)[-300:])
    finally:
        stop_server(proc, run_dir, snd)


def check_equilibrium_settings():
    """W535: the equilibrium search asks no questions. Print eigenvalues, draw invariant sets and draw
    strong sets are numerics options: equilibrium.configure sets them and the numerics event shows
    them, a bad value or an argument find no longer takes is refused and changes nothing, and find
    prints the eigenvalues exactly when print eigenvalues is on (the log, which --verbose shows)."""
    log = LogLines()
    p, r, snd, col, _ = launch_server(log=log, extra_args=['--verbose'])
    finished = lambda e: e.get('ev') == 'done'
    printed = lambda lines: sum('Eigenvalues:' in line for line in lines)

    def call(**cmd):
        snd(**cmd)
        evs, _ = col(finished, timeout=60 * SLOW)
        return next((e for e in reversed(evs) if e.get('ev') == 'done'), {}), evs

    def setting(key):
        snd(cmd='events.subscribe', events=['run.numerics'])
        evs, _ = col(finished, timeout=60 * SLOW)
        numerics = next(e for e in reversed(evs) if e.get('ev') == 'run.numerics')
        return next((f['value'] for f in numerics['fields'] if f['key'] == key), None)

    try:
        col(finished)
        done, _ = call(cmd='equilibrium.find')
        check('W535: find with no arguments converges', done.get('status') == 'ok' and done.get('result', {}).get('converged') is True, str(done)[:300])
        check('W535: print eigenvalues is off by default', setting('print_eigenvalues') is False, str(done)[:300])

        done, _ = call(cmd='equilibrium.configure', print_eigenvalues=True)
        check('W535: configure sets print eigenvalues', done.get('status') == 'ok' and setting('print_eigenvalues') is True, str(done)[:300])
        call(cmd='equilibrium.find')
        log.wait_for(lambda lines: printed(lines) >= 1)
        check('W535: find prints the eigenvalues when print eigenvalues is on', printed(log) == 1, str(log)[-600:])

        call(cmd='equilibrium.configure', print_eigenvalues=False)
        call(cmd='equilibrium.find')
        call(cmd='equilibrium.configure', print_eigenvalues=True)
        call(cmd='equilibrium.find')
        log.wait_for(lambda lines: printed(lines) >= 2)
        check('W535: find prints nothing when print eigenvalues is off', printed(log) == 2, str(log)[-600:])

        done, _ = call(cmd='equilibrium.find', print_eigenvalues=True)
        check('W535: find refuses the old print_eigenvalues argument', done.get('status') == 'error', str(done)[:300])
        done, _ = call(cmd='equilibrium.configure', print_eigenvalues='yes')
        check('W535: configure refuses a word for a boolean and keeps the option', done.get('status') == 'error' and setting('print_eigenvalues') is True, str(done)[:300])

        done, _ = call(cmd='equilibrium.configure', draw_strong_sets=True, **{'newton.tolerance': -1})
        check('W535: configure is all or nothing for the boolean options', done.get('status') == 'error' and setting('draw_strong_sets') is False, str(done)[:300])

        done, _ = call(cmd='equilibrium.configure', print_eigenvalues=False, draw_invariant_sets=True, draw_strong_sets=True)
        check('W535: configure sets all three options at once',
              done.get('status') == 'ok' and setting('print_eigenvalues') is False and setting('draw_invariant_sets') is True
              and setting('draw_strong_sets') is True, str(done)[:300])
    finally:
        stop_server(p, r, snd)


def check_atomic_commands():
    """W534: a bad final argument leaves values, windows, files and options untouched."""
    p, folder, send, collect, _ = launch_server()
    is_done = lambda event: event.get("ev") == "done"
    try:
        initial, _ = collect(is_done)
        registry = next(e['commands'] for e in initial if e.get('ev') == 'hello')

        def call(**command):
            send(**command)
            events, _ = collect(is_done, timeout=60 * SLOW)
            return next((e for e in reversed(events) if e.get('ev') == 'done'), {}), events

        def state():
            done, _ = call(cmd='session.get_state')
            return done.get('result', {}).get('state', done.get('result'))

        def saved():
            done, _ = call(cmd='session.save_copy', file='atomic.snapx', data=True, replace=1)
            assert done.get('result', {}).get('copied'), done
            with zipfile.ZipFile(os.path.join(folder, 'atomic.snapx')) as archive:
                return {name: archive.read(name) for name in archive.namelist()}

        def refused(command, archive=True):
            before_state = state()
            before = saved() if archive else None
            done, events = call(**command)
            after_state = state()
            after = saved() if archive else None
            changed = [name for name in set(before or {}) | set(after or {}) if (before or {}).get(name) != (after or {}).get(name)]
            # A rejection may publish an unchanged state, but no event claiming a value, plot or file changed.
            claims = [e for e in events if e.get('ev') in ('window.created', 'plot.marks', 'plot.shown', 'data.updated', 'plot.series', 'array_plot.shown') or (e.get('ev') == 'session.saved' and e.get('saved'))]
            check('W534: %s refuses the last value without changing the session' % command['cmd'],
                  done.get('status') == 'error' and before_state == after_state and not changed and not claims,
                  {'done': done, 'changed': changed, 'state': (before_state, after_state) if before_state != after_state else 'unchanged', 'claims': claims})

        # The schema checks the whole argument vector before entering any handler. Exercise every command
        # with several values, including the front end's own, with valid earlier types and a bad final type.
        def valid(argument):
            kind = argument['type']
            if kind == 'boolean': return True
            if kind in ('integer', 'real'):
                low, high = argument.get('min', 1), argument.get('max', 100)
                return max(low, min(high, 2))
            if kind == 'choice': return argument['choices'][0]
            if kind == 'name': return 'iapp' if argument.get('names') == 'parameter' else 'v'
            if kind == 'window': return 'main'
            if kind == 'new_name': return 'atomic candidate'
            if kind == 'color': return 'red'
            if kind == 'list[real, 2]': return [0, 1]
            if kind in ('list', 'list[text]'): return []
            if kind == 'map': return {}
            if kind in ('file', 'path'): return 'atomic-output.dat'
            if kind == 'expression': return '1'
            return 'atomic candidate'

        for row in registry:
            arguments = row.get('arguments', [])
            if len(arguments) == 1 and arguments[0]['type'] in ('map', 'list'):
                argument = arguments[0]
                if argument['type'] == 'map':
                    first = 'iapp' if argument.get('names') == 'parameter' else 'v'
                    element = '1' if argument.get('element') == 'expression' else 17
                    value = {first: element, 'absent': {}}
                else:
                    value = [argument.get('choices', ['series'])[0], {}]
                refused({'cmd': row['cmd'], argument['name']: value}, archive=False)
                continue
            if len(arguments) < 2: continue
            command = {'cmd': row['cmd']}
            for argument in arguments[:-1]: command[argument['name']] = valid(argument)
            last = arguments[-1]
            command[last['name']] = 'wrong container' if last['type'] in ('map', 'list', 'list[text]', 'list[real, 2]') else {}
            refused(command, archive=False)

        # Handler/owner checks go beyond the schema's individual types. These cases reached apply-then-check
        # paths before W534; the saved members expose options that session.get_state does not list.
        refused(dict(cmd='value.set_parameters', values={'iapp': 17, 'absent': 2}))
        refused(dict(cmd='initial_conditions.set', values={'v': 17, 'absent': 2}))
        refused(dict(cmd='equilibrium.configure', **{'newton.max_iterations': 17}, **{'newton.tolerance': -1}))
        refused(dict(cmd='run.configure', total_time=17, delay_grid=3))
        refused(dict(cmd='run.configure', total_time=17, min_step=10, max_step=1))
        refused(dict(cmd='boundary_value.configure', max_iterates=17, tolerance=-1))
        call(cmd='run.initial')
        analyses = [
            (dict(cmd='histogram.compute', bins=10, low=-1, high=1, condition=''),
             dict(cmd='histogram.compute', bins=17, low=0, high=-1)),
            (dict(cmd='histogram.compute', bins=10, low=-1, high=1, condition=''),
             dict(cmd='histogram.compute', bins=17, condition='(')),
            (dict(cmd='histogram.compute_2d', bins1=3, bins2=4, low1=-1, high1=1, low2=-1, high2=1),
             dict(cmd='histogram.compute_2d', bins1=17, low1=0, high1=1, low2=0, high2=-1)),
            (dict(cmd='spectrum.autocorrelation', bins=10, low=-1, high=1),
             dict(cmd='spectrum.autocorrelation', bins=17, low=0, high=-1)),
            (dict(cmd='spectrum.cross_correlation', column1='v', column2='w', lags=10),
             dict(cmd='spectrum.cross_correlation', column1='w', lags=1000)),
            (dict(cmd='spectrum.density', column='v', window_length=32),
             dict(cmd='spectrum.density', column='w', window_length=100000)),
        ]
        for setup, command in analyses:
            call(cmd='stochastic.show_run')
            expected, _ = call(**setup)
            call(cmd='stochastic.show_run')
            refused(command)
            got, _ = call(cmd=setup['cmd'])
            check('W534: %s keeps its earlier options for the next call' % command['cmd'],
                  got.get('status') == 'ok' and got.get('result') == expected.get('result'), got)
        call(cmd='stochastic.show_run')
        fit_probe = dict(cmd='fit.parameters', variables=['v'], parameters=['iapp'])
        expected, _ = call(**fit_probe)
        refused(dict(cmd='fit.parameters', variables=['v'], parameters=['iapp'], data_columns=[2], points=17, columns=3, file='absent.dat'))
        got, _ = call(**fit_probe)
        check('W534: a refused fit keeps its earlier lists and file options', got.get('error') == expected.get('error'), got)
        refused(dict(cmd='adjoint.compute_h_function', couplings={'v': 'v', 'w': 'w'}))
        call(cmd='array_plot.open')
        call(cmd='array_plot.configure', first_column='v', columns=2, rows=10, z_min=-1, z_max=1)
        os.mkdir(os.path.join(folder, 'blocked.pdf'))
        os.mkdir(os.path.join(folder, 'blocked.svg'))
        for command in (
            dict(cmd='plot.export',format='pdf', file='blocked.pdf'),
            dict(cmd='plot.export',format='svg', file='blocked.svg'),
        ):
            suffix = '.svg' if command.get('format') == 'svg' else '.pdf'
            before_file = 'before-' + command['cmd'] + suffix
            after_file = 'after-' + command['cmd'] + suffix
            same = {'format': command['format']}
            call(cmd=command['cmd'], file=before_file, **same)
            refused(command)
            call(cmd=command['cmd'], file=after_file, **same)
            with open(os.path.join(folder, before_file), 'rb') as before, open(os.path.join(folder, after_file), 'rb') as after:
                check('W534: %s keeps export options for the next file' % command['cmd'], before.read() == after.read())
        # W779: the labels are options: a configure refused as a whole leaves them, and the export that follows keeps them
        call(cmd='array_plot.configure', top_label='original top', side_label='original side', bottom_label='original bottom')
        call(cmd='array_plot.export', format='pdf', file='before-array_plot.pdf')
        refused(dict(cmd='array_plot.configure', top_label='must not remain', z_min=2))
        refused(dict(cmd='array_plot.export', format='pdf', file='blocked.pdf'))
        call(cmd='array_plot.export', format='pdf', file='after-array_plot.pdf')
        with open(os.path.join(folder, 'before-array_plot.pdf'), 'rb') as before, open(os.path.join(folder, 'after-array_plot.pdf'), 'rb') as after:
            check('W779: a refused array_plot.configure keeps the labels for the next picture', before.read() == after.read())
        call(cmd='autox.open')
        call(cmd='autox.new_view')
        refused(dict(cmd='autox.set_display', view='diagram_1', x_range=[0, 1], y_range=[1, 0]))
        call(cmd='window.select', window='diagram_2')
        refused(dict(cmd='autox.export', format='pdf', window='diagram_1', file='blocked.pdf'))
        call(cmd='window.select', window='diagram_2')
        refused(dict(cmd='autox.export', format='svg', window='diagram_1', file='blocked.svg'))
        refused(dict(cmd='autox.run', kind='equilibrium', decimals=4, hold=1, maximum=1, **{'limits.parameter_min': 10}, **{'limits.parameter_max': 1}))
        call(cmd='window.new', name='second graph')
        call(cmd='window.select', window='diagram_2')
        refused(dict(cmd='plot.set_2d', window='main', x_min=0, x_max=1, y_min=1, y_max=0))
        selection, _ = call(cmd='window.set_redraw_mode', mode='auto')
        check('W534: a refused graph edit preserves the selected autoX window', selection.get('status') == 'error', selection)
        refused(dict(cmd='autox.configure_numerics', **{'limits.steps': 17}, **{'limits.parameter_min': 10}, **{'limits.parameter_max': 1}))
        call(cmd='recording.start')
        call(cmd='recording.add_note', note='keep for the next successful step')
        refused(dict(cmd='run.configure', total_time=17, dt=0), archive=False)
        call(cmd='recording.stop', file='atomic-note.recx', replace=1)
        # Refusing a numerics edit must not consume or clear redo history either.
        call(cmd='value.set_parameters', values={'iapp': 0.123})
        call(cmd='value.undo')
        refused(dict(cmd='run.configure', total_time=17, bandlo=1))
        done, _ = call(cmd='value.redo')
        check('W534: refused numerics keeps redo history', done.get('status') == 'ok', done)
    finally:
        stop_server(p, folder, send)
    # Keep the published Morris-Lecar equations and values; only the demonstration action is made invalid.
    with tempfile.TemporaryDirectory(prefix='xppatomic-action') as source_folder:
        model = os.path.join(source_folder, 'lecar.odex')
        with open('examples/ode/lecar.odex') as original, open(model, 'w') as changed:
            changed.write(versioned(original.read().replace('{total_time=100,iapp=.1}', '{iapp=.1,dt=0}')))
        p, folder, send, collect, _ = launch_server(ode=model)
        try:
            collect(is_done)
            _, events = call(cmd='session.get_source')
            comments = next(e['comments'] for e in events if e.get('ev') == 'session.source')
            index = next(i for i, comment in enumerate(comments) if comment[1])
            refused(dict(cmd='source.run_action', index=index))
        finally:
            stop_server(p, folder, send)



def check_options_panels():
    """W616: the options panels' data. hello carries the option table (every group, its rows with key, section, label, kind, help,
    default and limits); options.get gives a group's values as text and options.configure sets some of them, all or nothing, by their
    option keys; output.configure is the same for the output group, its path picked in the file dialog; settings.configure keeps the
    log's level and file in the settings."""
    is_done = lambda e: e.get('ev') == 'done'  # this section also runs alone (--only), before the module's helper below is defined
    proc, run, send, collect, _ = launch_server()
    try:
        events, _ = collect(is_done)
        hello = next(e for e in events if e.get('ev') == 'hello')
        groups = {g['group']: g for g in hello['options']}
        check('W616: hello carries the table: every group a panel has, titled by its name as words',
              list(groups) == ['integration', 'poincare', 'equilibria', 'sweep', 'continuation', 'diagram', 'plot', 'analysis', 'output']
              and groups['integration']['label'] == 'Integration' and all(g['rows'] for g in groups.values()), str(list(groups)))
        advanced = sorted(r['key'] for g in hello['options'] for r in g['rows'] if r.get('advanced'))
        check('W809: hello marks the advanced rows: 43 of the table, the Numerics ones among them, the basic ones not',
              len(advanced) == 43 and 'global.min_step_fraction' in advanced and 'newton.max_iterations' in advanced
              and 'range.steps' not in advanced and 'print_eigenvalues' not in advanced, str(advanced))
        step_min = next((r for r in groups['integration']['rows'] if r['key'] == 'step.min'), {})
        check('W616: a row has its key, section, label, kind, help, default and limit',
              step_min.get('section') == 'step' and step_min.get('label') == 'Min' and step_min.get('kind') == 'number'
              and step_min.get('help') and step_min.get('default') == '1e-12' and step_min.get('exclusiveMinimum') == 0, str(step_min))
        method = next(r for r in groups['integration']['rows'] if r['key'] == 'method')
        check('W616: a choice row lists its named choices, a yes/no is a boolean row',
              'runge_kutta' in method['choices'] and next(r for r in groups['integration']['rows'] if r['key'] == 'stop_at_limit').get('boolean') is True, str(method))
        commands = {c['cmd']: c for c in hello['commands'] if 'arguments' in c}
        check('W641: every command row has the text of its action, never OK or Run, and an option\'s is Apply', all(c.get('action') for c in commands.values())
              and not any(c['action'] in ('OK', 'Run') for c in commands.values()) and commands['run.configure']['action'] == 'Apply', str([c['cmd'] for c in commands.values() if not c.get('action')]))
        check('W641: an argument has its description where the row gives one', next(a for a in commands['settings.configure']['arguments'] if a['name'] == 'values').get('description'))
        check('W616: no key twice in a group', all(len({r['key'] for r in g['rows']}) == len(g['rows']) for g in groups.values()))

        def call(**command):
            send(**command)
            return collect(is_done)[1]

        done = call(cmd='options.get', group='equilibria')
        values = done.get('result', {}).get('values', {})
        check('W616: options.get gives each row of a group its value as text, in the table\'s keys',
              done.get('status') == 'ok' and list(values) == [r['key'] for r in groups['equilibria']['rows']]
              and values['newton.max_iterations'] == next(r for r in groups['equilibria']['rows'] if r['key'] == 'newton.max_iterations')['default'], str(done)[:400])
        done = call(cmd='options.configure', group='equilibria', values={'newton.max_iterations': '77', 'print_eigenvalues': 'true'})
        check('W616: options.configure sets the rows it names', done.get('status') == 'ok' and done['result']['applied'] == ['newton.max_iterations', 'print_eigenvalues'], str(done))
        values = call(cmd='options.get', group='equilibria')['result']['values']
        check('W616: and the group holds them', values['newton.max_iterations'] == '77' and values['print_eigenvalues'] == 'true' and values['newton.search_limit'] == '100', str(values))
        before = call(cmd='options.get', group='integration')['result']['values']
        done = call(cmd='options.configure', group='integration', values={'dt': '0.25', 'step.min': '-1'})
        after = call(cmd='options.get', group='integration')['result']['values']
        check('W616: one bad value refuses the whole set, and nothing changes', done.get('status') == 'error' and 'integration.step.min' in done.get('error', '') and after == before, str(done))
        done = call(cmd='options.configure', group='integration', values={'nonesuch': '1'})
        check('W616: a key the group does not have is refused by name', done.get('status') == 'error' and 'nonesuch is no option of integration' in done.get('error', ''), str(done))
        done = call(cmd='options.configure', group='integration', values={'dt': '0.25', 'step.max': '0.5'})
        check('W616: a group the sets hold changes by its keys, with its numerics applied',
              done.get('status') == 'ok' and call(cmd='options.get', group='integration')['result']['values']['dt'] == '0.25')
        done = call(cmd='options.get', group='plot')
        check('W616: the plot group is a graph\'s: its curves and ranges as text', done.get('status') == 'ok' and 'axes.x_min' in done['result']['values'] and 'colormap' in done['result']['values'], str(done)[:300])
        rows = {r['key'] for r in groups['integration']['rows']}
        check('W616: the delay guesses and grid are rows of the delay section', {'delay.real_guess', 'delay.imaginary_guess', 'delay.grid'} <= rows
              and 'autoeval' not in rows and any(r['key'] == 'special_points' for r in groups['continuation']['rows']))
        done = call(cmd='options.configure', group='continuation', values={'special_points': 'zero_hopf, cusp'})
        values = call(cmd='options.get', group='continuation')['result']['values']
        check('W616: special_points is a row: the names of the codimension-two points detected', done.get('status') == 'ok' and values['special_points'] == 'cusp,zero_hopf', str(done) + str(values.get('special_points')))
        check('W616: a point that is no codimension-two point is refused', call(cmd='options.configure', group='continuation', values={'special_points': 'nonesuch'}).get('status') == 'error')
        done = call(cmd='options.configure', group='diagram', values={'x_min': '-0.1', 'x_max': '0.3'})
        values = call(cmd='options.get', group='diagram')['result']['values']
        check('W616: the diagram group reads and sets the open view\'s axes', done.get('status') == 'ok' and values['x_min'] == '-0.1' and values['x_max'] == '0.3' and 'colors.stable_equilibrium' not in values, str(done) + str(values))
        check('W616: run.configure no longer takes autoeval', call(cmd='run.configure', autoeval=False).get('status') == 'error')
        done = call(cmd='output.configure', values={'data_file': 'panel.dat', 'after_run': 'histogram'})
        values = call(cmd='options.get', group='output')['result']['values']
        check('W616: output.configure sets the output group (the data file and what a batch run makes of its data)',
              done.get('status') == 'ok' and values['data_file'].endswith('panel.dat') and values['after_run'] == 'histogram', str(done) + str(values))
        # W664: the picture a batch run writes is a path row of this panel, its extension the format, empty for none
        done = call(cmd='output.configure', values={'picture_file': 'panel.svg'})
        values = call(cmd='options.get', group='output')['result']['values']
        check('W664: output.configure sets picture_file', done.get('status') == 'ok' and values['picture_file'].endswith('panel.svg'), str(done) + str(values))
        done = call(cmd='output.configure', values={'picture_file': 'panel.png'})
        check('W664: a picture_file of no picture format is refused', done.get('status') == 'error' and 'picture format' in done.get('error', ''), str(done))
        done = call(cmd='output.configure', values={'picture_file': ''})
        values = call(cmd='options.get', group='output')['result']['values']
        check('W664: an empty picture_file is no picture', done.get('status') == 'ok' and values['picture_file'] == '', str(done) + str(values))
        send(cmd='output.configure', option='data_file', file_picker=True)
        events, _ = collect(is_ask)
        ask = next(e for e in events if e.get('ev') == 'ask')
        check('W616: a path is picked in the core\'s file dialog (a write ask)', ask.get('kind') == 'file' and ask.get('mode') == 'write', str(ask))
        send(cmd='answer', id=ask['id'], file='picked.dat')
        _, done = collect(is_done)
        values = call(cmd='options.get', group='output')['result']['values']
        check('W616: the picked file is the path\'s value', done.get('status') == 'ok' and values['data_file'].endswith('picked.dat'), str(done) + str(values))
        done = call(cmd='output.configure', option='dt', file='x.dat')
        check('W616: only an output path takes a picked file', done.get('status') == 'error' and 'no path option of output' in done.get('error', ''), str(done))
        done = call(cmd='output.configure', option='data_file')
        check('W616: an option and its file go together', done.get('status') == 'error', str(done))
        done = call(cmd='settings.configure', group='general', values={'log_level': '"info"', 'log_to_file': 'false'})
        check('W616: settings.configure keeps the log level in the settings beside the threads', done.get('status') == 'ok' and done['result']['values']['log_level'] == 'info', str(done))
        done = call(cmd='settings.get')
        check('W616: settings.get gives the threads, whether automatic, the log level and whether it goes to a file', done.get('status') == 'ok' and done['result']['log_level'] == 'info' and 'automatic' in done['result'] and 'log_to_file' in done['result'], str(done))
        # W655: the eight colors are settings: set, read back, kept in the file, refused in a model's options
        kept = call(cmd='settings.get')['result']
        done = call(cmd='settings.configure', group='colors', values={'x_nullcline_color': '"#123456"', 'unstable_manifold_color': '"red"'})
        check('W655: settings.configure sets colors and answers with them', done.get('status') == 'ok' and done['result']['values']['x_nullcline_color'] == '#123456'
              and done['result']['values']['unstable_manifold_color'] == 'red', str(done))
        done = call(cmd='settings.get')
        check('W655: settings.get lists the eight colors', done.get('status') == 'ok' and done['result']['x_nullcline_color'] == '#123456'
              and sum(k.endswith('_color') for k in done['result']) == 8, str(done))
        check('W655: a color is a color', call(cmd='settings.configure', group='colors', values={'y_nullcline_color': '"notacolor"'}).get('status') == 'error')
        check('W655: the diagram group has no color rows', 'colors.stable_equilibrium' not in call(cmd='options.get', group='diagram')['result']['values'])
        call(cmd='settings.configure', group='colors', values={'x_nullcline_color': json.dumps(kept['x_nullcline_color']), 'unstable_manifold_color': json.dumps(kept['unstable_manifold_color'])})  # the settings file is shared by the later servers: back to what it held
        check('W616: a log level is one of the words', call(cmd='settings.configure', group='general', values={'log_level': '"loud"'}).get('status') == 'error')
        call(cmd='settings.configure', group='general', values={'log_level': '"warn"'})  # the settings file is shared by every server this check starts: back to the default
        # W622: the opening's update check: the switch is a setting, the core decides once a day whether it is due and records it
        check('W622: settings.get gives check_for_updates, on by default', call(cmd='settings.get')['result'].get('check_for_updates') is True)
        call(cmd='settings.configure', group='updates', values={'check_for_updates': 'false'})
        check('W622: settings.configure switches the opening check off', call(cmd='settings.get')['result'].get('check_for_updates') is False)
        check('W622: with the switch off no check is due', call(cmd='update.due')['result'] == {'due': False})
        call(cmd='settings.configure', group='updates', values={'check_for_updates': 'true'})
        first = call(cmd='update.due')
        second = call(cmd='update.due')
        check('W622: with the switch on a check is due once, the second asking the same day is not',
              first.get('result') == {'due': True} and second.get('result') == {'due': False}, str(first) + str(second))
        check('W622: a failed check is only logged', call(cmd='update.report_failure', reason='GitHub returned HTTP 503').get('status') == 'ok')
        check('W622: a failure needs its reason', call(cmd='update.report_failure').get('status') == 'error')
        # W622: update.download refuses a file the release list could not have named, before any connection is made (the transport and the
        # checks of the size and the digest are unit-tested with a stub, tests/test_update.cpp: no check reaches the network)
        release = 'https://github.com/MuhammadMoustafa/xppautX/releases/download/v0.1.0/'
        digest = 'sha256:' + '0' * 64
        for what, args, why in [
                ('an address outside this project\'s release downloads', dict(url='https://evil.example/x.zip', name='x.zip', size=10, digest=digest, version='0.1.0'), 'release download address'),
                ('a plain http address', dict(url=release.replace('https', 'http') + 'x.zip', name='x.zip', size=10, digest=digest, version='0.1.0'), 'release download address'),
                ('a name that leaves the folder', dict(url=release + 'x.zip', name='../x.zip', size=10, digest=digest, version='0.1.0'), 'plain file name'),
                ('a size of zero', dict(url=release + 'x.zip', name='x.zip', size=0, digest=digest, version='0.1.0'), 'at least 1'),
                ('a size beyond the most a release file has', dict(url=release + 'x.zip', name='x.zip', size=10**12, digest=digest, version='0.1.0'), 'at most'),
                ('a digest that is not sha256', dict(url=release + 'x.zip', name='x.zip', size=10, digest='md5:' + '0' * 32, version='0.1.0'), 'sha256 digest'),
                ('an upper-case digest', dict(url=release + 'x.zip', name='x.zip', size=10, digest='sha256:' + 'A' * 64, version='0.1.0'), 'sha256 digest')]:
            done = call(cmd='update.download', **args)
            check('W622: update.download refuses ' + what, done.get('status') == 'error' and why in done.get('error', ''), str(done))
        # W622 stage 3 and 4: a file that does not fit how this program was installed is refused before any connection (a build from a source checkout, a
        # file of another kind), and the restart and the installer start only from the window or the browser page; nothing here reaches the network
        done = call(cmd='update.download', url=release + 'x.zip', name='x.zip', size=10, digest=digest, version='0.1.0')
        check('W622: update.download refuses a file this installation does not take', done.get('status') == 'error' and 'installation' in done.get('error', ''), str(done))
        done = call(cmd='update.download', url=release + 'x.zip', name='x.zip', size=10, digest=digest)
        check('W622: update.download needs the version', done.get('status') == 'error' and 'version' in done.get('error', ''), str(done))
        done = call(cmd='update.download', url=release + 'x.zip', name='x.zip', size=10, digest=digest, version='../0.1.0')
        check('W622: update.download refuses a version that is not a tag text', done.get('status') == 'error', str(done))
        for name in ('update.restart', 'update.install'):
            done = call(cmd=name)
            check('W622: ' + name + ' is refused with no page', done.get('status') == 'error' and 'window and the browser page' in done.get('error', ''), str(done))
        # W689: the page's answer to the leave question (save) during a computation stops the run, then the command runs in its turn: here
        # refused with no page, after the run's own done (a page restarts; nothing here starts a program)
        call(cmd='run.configure', total_time=1e7)
        send(cmd='run.initial')
        collect(lambda e: e.get('ev') == 'job.computing')
        send(cmd='update.restart', save=False)
        ended = collect(is_done)[1]
        refused = collect(is_done)[1]
        check('W689: update.restart with save during a computation stops the run (its done says stopped), then is refused with no page',
              ended is not None and ended.get('status') == 'stopped' and refused is not None and refused.get('status') == 'error'
              and 'window and the browser page' in refused.get('error', ''), str(ended)[:200] + str(refused)[:300])
        check('W622: no kept update at a start with none', call(cmd='update.pending')['result'] == {'pending': False})
        check('W622: discarding what is not kept is fine', call(cmd='update.discard')['result'] == {'discarded': True})
        # W672: run_set is a sets row: its value is the checked names a line, a value given replaces the list, nothing else takes a line break
        done = call(cmd='options.configure', group='output', values={'run_set': 'pp\nvvst'})
        check('W672: run_set takes the checked sets a line each', done.get('status') == 'ok', str(done))
        check('W672: and options.get gives them back as the list', call(cmd='options.get', group='output')['result']['values']['run_set'] == 'pp\nvvst')
        call(cmd='options.configure', group='output', values={'run_set': 'pp'})
        check('W672: a list given replaces the one before', call(cmd='options.get', group='output')['result']['values']['run_set'] == 'pp')
        done = call(cmd='options.configure', group='output', values={'run_set': 'vvst\nnope'})
        check('W672: a name that is no set of the model is refused, naming it, and nothing is applied',
              done.get('status') == 'error' and 'nope' in str(done) and call(cmd='options.get', group='output')['result']['values']['run_set'] == 'pp', str(done))
        done = call(cmd='options.configure', group='output', values={'data_file': 'a\nb.dat'})
        check('W672: a line break in any other row\'s value is refused, naming the key', done.get('status') == 'error' and 'data_file' in str(done), str(done))
        done = call(cmd='output.configure', values={'run_set': ''})
        check('W672: an empty list is no run_set', done.get('status') == 'ok' and call(cmd='options.get', group='output')['result']['values']['run_set'] == '', str(done))
    finally:
        stop_server(proc, run, send)



# W860 (#941): a run's end says what it found and what can be followed from it. XPPAUT 8.0's tstauto/pen (a named demo, whose
# baseline reaches only folds) from its rest state, equilibria in ri with follow all branches on: the branch has one fold and
# nothing a follow-all run starts from, so its end says so once, and the fold's line and its branch end are in autoX's Output
PEN_MODEL = 'examples/tstauto/pen.odex'
PEN_START = [dict(kind='ic', name='ph1', value=0.411516846067488), dict(kind='ic', name='ph2', value=0.411516846067488),
             dict(kind='ic', name='ps1', value=0), dict(kind='ic', name='ps2', value=0)]
PEN_RUN = dict(kind='equilibrium', replace_diagram=False, follow_all_branches=True, **{'limits.steps': 100}, **{'output.every': 20},
               **{'limits.parameter_min': 0}, **{'limits.parameter_max': 1}, **{'step.initial': 0.02}, **{'step.min': 1e-5},
               **{'step.max': 0.02}, **{'mesh.intervals': 15}, max_branch_switches=0)


def check_run_summary():
    s = Server(args.server, autoxcompare.ROOT / PEN_MODEL)
    try:
        autoxcompare.completed(s)
        autoxcompare.set_values(s, PEN_START)
        autoxcompare.completed(s, dict(cmd='autox.open'))
        autoxcompare.completed(s, dict(cmd='autox.configure_axes', parameter1='ri'))
        evs = autoxcompare.completed(s, dict(cmd='autox.run', **PEN_RUN))
        summaries = [e for e in evs if e.get('ev') == 'autox.summary']
        lines = summaries[-1]['lines'] if summaries else []
        folds = [l for l in lines if re.match(r'Branch \d+: fold \(LP \d+\) at ri = ', l)]
        stopped = [l for l in folds if re.search(r'; stopped at point \d+: parameter ri reached limits\.parameter_(min|max) \(', l)]
        follow = [l for l in lines if re.fullmatch(r'From LP \d+: a two-parameter continuation', l)]
        check('W860: the run says what each branch found and why it stopped, in the summary and autoX\'s Output (%s)' % lines[:2],
              len(summaries) == 1 and len(folds) >= 1 and len(stopped) == len(folds), str(lines)[:400])
        check('W860: each fold found is followed as a two-parameter continuation, the table autox.run and hello use (%s)' % follow,
              len(follow) == len(folds) >= 1, str(lines)[:400])
        check('W860: follow all branches is on and nothing found starts a run from a branch point or Hopf point, so the run says so once, last',
              lines.count('No branch point or Hopf point to follow') == 1 and lines[-1] == 'No branch point or Hopf point to follow', str(lines)[-200:])
    finally:
        s.close()


def check_run_repeat_says_so():
    """W882 (#964): a follow-all job whose points repeat another job's branch is left out by the join, and the run's end says so
    once: which job, which branch it repeats, that its points are not kept. lecar_hopf_closure.json's start, one equilibrium run with
    follow_all_branches off, then the same start with it on: the child job [1, 10] (the second direction's Hopf point at point 5)
    repeats branch 4 of job [0, 46], so the join leaves it out. Nothing else is said about it: the summary's line is the only report."""
    d = autoxcompare.read_description(autoxcompare.BASE / 'lecar_hopf_closure.json')
    start = [dict(kind=kind, name=k, value=v) for group, kind in (('parameters', 'par'), ('initial_conditions', 'ic')) for k, v in d[group].items()]
    s = jobs_session(d['model'], start)
    try:
        autoxcompare.completed(s, dict(cmd='autox.configure_axes', parameter1='iapp'))
        autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'follow_all_branches': False, **d['runs'][0]['autox']}))
        autoxcompare.completed(s, dict(cmd='autox.run', kind='equilibrium', replace_diagram=False))
        autoxcompare.set_values(s, start)
        autoxcompare.completed(s, dict(cmd='autox.configure_numerics', **{'follow_all_branches': True, **d['runs'][0]['autox']}))
        evs = autoxcompare.completed(s, dict(cmd='autox.run', kind='equilibrium', replace_diagram=False))
        summaries = [e for e in evs if e.get('ev') == 'autox.summary']
        lines = summaries[-1]['lines'] if summaries else []
        repeats = [l for l in lines if re.fullmatch(r'Job \[\d+(, \d+)*\] repeats branch \d+ of job \[\d+(, \d+)*\]: its points are not kept', l)]
        check('W882: a follow-all job whose points repeat another branch says so once, in the summary: which job, which branch, that its points are not kept (%s)' % repeats,
              len(summaries) == 1 and len(repeats) == 1 and repeats[0].startswith('Job [1, 10] repeats branch 4 of job [0, 46]'), str(lines)[:400])
        check('W882: a repeat that is said does not also say that no point was followed (%s)' % lines[-2:],
              'No branch point or Hopf point to follow' not in lines, str(lines)[-200:])
    finally:
        s.close()


INDEPENDENT_SECTIONS = {'replace': check_replace_answer, 'export': check_export_several, 'options': check_options_panels, 'atomic': check_atomic_commands, 'equilibria': check_equilibrium_settings, 'registry': check_registry, 'branchjobs': check_autox_branch_jobs, 'session': check_session_commands, 'saved': check_saved_session_leave, 'data': check_data_value_set, 'kinescope': check_kinescope_animation_array_plot, 'firstpoint': lambda: (check_autox_first_point_stability(), check_autox_orbit_first_points(), check_autox_not_applicable()), 'stops': lambda: (check_stops(), check_autox_stops(), check_autox_starts(), check_run_summary(), check_run_repeat_says_so(), check_script_refused_run(), check_script_unknown_option(), check_script_repeated_run(), check_script_hopf_cycles_replace(), check_autox_two_parameter_starts(), check_autox_periodic_start_kind(), check_autox_frozen_time(), check_autox_registry(), check_fit_stops(), check_event_count_note(), check_autox_restart_file_stops(), check_autox_multiplier_note(), check_autox_singular_pivot())}
if args.only:
    for name in args.only.split(','):
        if name not in INDEPENDENT_SECTIONS:
            sys.exit('servercheck: --only has no section %r (%s)' % (name, ', '.join(INDEPENDENT_SECTIONS)))
        INDEPENDENT_SECTIONS[name]()
    print('server checks: %d checks, %s' % (check.checks, 'all passed' if check.failures == 0 else '%d failed' % check.failures))
    sys.exit(1 if check.failures else 0)


check_atomic_commands()
check_registry()
check_session_commands()
check_saved_session_leave()
check_equilibrium_exports()
check_replace_answer()
check_data_value_set()
check_kinescope_animation_array_plot()
check_diagram_subscription()

proc, run, send, collect, events = launch_server()


check_logging()


def check_load_error():
    """A model that does not load (W63c, docs/protocol.md "A model that does
    not load"): the server sends one `error` event, in place of hello, with
    the file, line, column and what is wrong (`error`), and the line as
    written, then exits 1; the log reads as it did, its first line at the
    place (file:line: what, W140). A problem in an included file is at its
    line in that file, in the event and the log alike."""
    bad_dir = tempfile.mkdtemp(prefix='xppbadload')
    try:
        def load(ode):
            p = subprocess.run([os.path.abspath(args.server), '--server', ode], cwd=bad_dir, input='',
                               capture_output=True, text=True, encoding='utf-8', timeout=30 * SLOW)
            evs = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
            return p, evs

        with open(os.path.join(bad_dir, 'bad.ode'), 'w') as f:
            f.write("# a model that does not load\npar a=1\nx'=-x+a*\ninit x=1\ndone\n")
        p, evs = load('bad.ode')
        errs = [e for e in evs if e.get('ev') == 'session.error']
        e = errs[0] if errs else {}
        check('load error: a model that does not load exits 1 after one error event, no hello',
              p.returncode == 1 and len(errs) == 1 and not any(v.get('ev') == 'hello' for v in evs),
              '%r %r' % (p.returncode, [v.get('ev') for v in evs]))
        check('load error: the event names the file, the line and what is wrong',
              e.get('file') == 'bad.ode' and e.get('line') == 3 and e.get('col') == 0
              and "ERROR compiling X'" in e.get('error', '') and e.get('source') == "x'=-x+a*", str(e))
        check('load error: the log reads as before', "ERROR compiling X'" in p.stderr
              and 'Premature end of expression' in p.stderr, repr(p.stderr[-300:]))

        with open(os.path.join(bad_dir, 'inc.ode'), 'w') as f:
            f.write("par b=2\ny'=-y+(b\n")
        with open(os.path.join(bad_dir, 'main.ode'), 'w') as f:
            f.write("par a=1\n#include inc.ode\nx'=-x\ndone\n")
        p, evs = load('main.ode')
        e = next((v for v in evs if v.get('ev') == 'session.error'), {})
        check('load error: a problem in an included file is at its line there',
              p.returncode == 1 and e.get('file') == 'inc.ode' and e.get('line') == 2
              and e.get('source') == "y'=-y+(b", str(e))

        # W140: an option an included file refuses names that file and line,
        # in the event and in the log (written once, at its place)
        with open(os.path.join(bad_dir, 'opts.inc'), 'w') as f:
            f.write("@ total=abc\n")
        with open(os.path.join(bad_dir, 'withopts.ode'), 'w') as f:
            f.write("par a=1\nx'=-a*x\n#include opts.inc\ninit x=1\ndone\n")
        p, evs = load('withopts.ode')
        e = next((v for v in evs if v.get('ev') == 'session.error'), {})
        check("load error: an included file's refused option is at its file and line (W140)",
              p.returncode == 1 and e.get('file') == 'opts.inc' and e.get('line') == 1
              and e.get('source') == '@ total=abc' and e.get('error') == 'the option `total=abc`: not a number', str(e))
        check('load error: the log names the file and line, once (W140)',
              p.stderr.count('opts.inc:1: the option `total=abc`: not a number') == 1
              and p.stderr.count('not a number') == 1, repr(p.stderr[-300:]))

        with open(os.path.join(bad_dir, 'bad.odex'), 'w') as f:
            f.write(versioned("par a = 1\nx' = -x + * a\n"))
        p, evs = load('bad.odex')
        e = next((v for v in evs if v.get('ev') == 'session.error'), {})
        check('load error: an .odex problem has its line and column',
              p.returncode == 1 and e.get('file') == 'bad.odex' and e.get('line') == 3 and e.get('col', 0) > 0
              and e.get('source') == "x' = -x + * a" and e.get('error'), str(e))

        # a value an option refuses (W119): the load stops at the option's line
        for name, text, line, src, needle in (
                ('badopt.ode', "par a=1\nx'=-x\n@ total=5\n@ nmesh=0\ndone\n", 4, '@ nmesh=0', 'nmesh=0'),
                ('badnum.ode', "par a=1\nx'=-x\n@ total=5\n@ dt=2*3\ndone\n", 4, '@ dt=2*3', 'dt=2*3'),
                ('badopt.odex', "par a = 1\nx' = -x\noptions {\n  integration: { total_time: 5 },\n  plot: { nullclines.mesh: 0 },\n}\n",
                 6, '  plot: { nullclines.mesh: 0 },', 'nullclines.mesh'),
                # W206: XPPAUT's name for store_every is a .ode's; a .odex refuses it
                ('oldname.odex', "par a = 1\nx' = -x\noptions {\n  integration: { total_time: 5, nout: 2 },\n}\n",
                 5, '  integration: { total_time: 5, nout: 2 },', 'nout')):
            with open(os.path.join(bad_dir, name), 'w') as f:
                f.write(versioned(text) if name.endswith('.odex') else text)
            p, evs = load(name)
            e = next((v for v in evs if v.get('ev') == 'session.error'), {})
            check('load error: a value an option refuses stops the load at its line (%s)' % name,
                  p.returncode == 1 and e.get('file') == name and e.get('line') == line
                  and needle in e.get('error', '') and e.get('source') == src, str(e))
        for method, reason in (('symplectic', 'even dimensions'), ('rubbish', 'is none of')):
            with open(os.path.join(bad_dir, 'badmethod.odex'), 'w') as f:
                f.write(versioned("x' = -x\ny' = x\nz' = y\noptions { integration: { method: " + method + " } }\n"))
            p, evs = load('badmethod.odex')
            e = next((v for v in evs if v.get('ev') == 'session.error'), {})
            check('W132: method: %s fails the whole load at its line' % method,
                  p.returncode == 1 and e.get('file') == 'badmethod.odex' and e.get('line') == 5
                  and e.get('source') == 'options { integration: { method: ' + method + ' } }' and reason in e.get('error', '')
                  and not any(v.get('ev') == 'hello' for v in evs), str(e))
    finally:
        shutil.rmtree(bad_dir, ignore_errors=True)


check_load_error()


def check_xpprc_not_read():
    """W675 Drop .xpprc: a ~/.xpprc is not read. The model sets no total_time, so a file that were read
    (`@ total=7`, XPPAUT's name for total_time) would set it: the run's total_time is the same as with no
    file at all, and not 7."""
    folder = tempfile.mkdtemp(prefix='xpprcmodel')
    homes = [tempfile.mkdtemp(prefix='xpprchome'), tempfile.mkdtemp(prefix='xpprchome')]
    try:
        model = os.path.join(folder, 'free.odex')
        with open(model, 'w') as f:
            f.write(versioned("x'=-x\ninit x=1\n"))
        with open(os.path.join(homes[1], '.xpprc'), 'w') as f:
            f.write('@ total=7\n')

        def total_time(home):
            p, r, snd, col, _ = launch_server(ode=model, extra_env={'HOME': home})
            try:
                finished = lambda e: e.get('ev') == 'done'
                col(finished)
                snd(cmd='events.subscribe', events=['run.numerics'])
                evs, _ = col(finished)
                num = next(e for e in reversed(evs) if e.get('ev') == 'run.numerics')
                return next(f['value'] for f in num['fields'] if f['key'] == 'total_time')
            finally:
                stop_server(p, r, snd)

        plain, with_file = total_time(homes[0]), total_time(homes[1])
        check("W675: a ~/.xpprc is not read (total_time %s with the file, as with none, not 7)" % with_file,
              with_file == plain and plain != 7, '%r %r' % (plain, with_file))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        for home in homes:
            shutil.rmtree(home, ignore_errors=True)


check_xpprc_not_read()


def is_state(e):
    return e.get('ev') == 'session.state'


def is_done(e):
    return e.get('ev') == 'done'


def last_state(evs):
    st = [e for e in evs if e.get('ev') == 'session.state']
    return st[-1] if st else None


evs, _ = collect(is_done)
st = last_state(evs)
hello = next((e for e in evs if e.get('ev') == 'hello'), None)
check('hello', hello is not None and len([c for c in hello.get('commands', []) if 'arguments' in c]) > 200)
check('hello has no legacy menu tables: no command_table, menu_names, command_categories or windows',
      hello is not None and not {'command_table', 'menu_names', 'command_categories', 'windows'} & set(hello), str(sorted(hello or {})))
check('hello says protocol 4, and no draw ops or palette follow (removed in 2)',
      hello is not None and hello.get('protocol') == 4 and not any(e.get('ev') in ('draw', 'palette') for e in evs),
      str(hello and hello.get('protocol')))
about_parts = [p for line in (hello or {}).get('about', []) for p in line]
about_links = {p['text']: p['url'] for p in about_parts if 'url' in p}
about_text = ''.join(p['text'] for p in about_parts)
check('hello carries the About lines: version, author, credit, build, and the five links with their targets',
      hello is not None and hello['about'][0][0]['text'].startswith('xppautX ')
      and about_links == {'Email': 'mailto:muhammadmoustafa22@gmail.com',
                          'GitHub': 'https://github.com/MuhammadMoustafa',
                          'LinkedIn': 'https://www.linkedin.com/in/muhammad-ahmad-62743a125/',
                          'Source': 'https://github.com/MuhammadMoustafa/xppautX',
                          'Report a problem': 'https://github.com/MuhammadMoustafa/xppautX/issues'}
      and 'by Muhammad Ahmad' in about_text and 'Based on XPPAUT 8.0 by G. Bard Ermentrout' in about_text
      and 'Protocol 4' in about_text,
      str(hello and hello.get('about')))
check('state after hello', st is not None and any(p[0] == 'iapp' for p in st['pars']), str(st))
check('W529: session.state says what the window plots (the title bar), which no `title` event does any more',
      st is not None and st['view'].get('title') == 'W vs V', str(st and st['view']))
BARE_EVENTS = ('hello', 'done', 'ask', 'exit')
check('W529: every event has a dotted resource.event name (hello, done, ask and exit are the protocol\'s own)',
      all('.' in e['ev'] or e['ev'] in BARE_EVENTS for e in evs), str(sorted({e['ev'] for e in evs if '.' not in e['ev']})))
check('window 1 is created', any(e.get('ev') == 'window.created' and e.get('win') == 'main' for e in evs))
send(cmd='size', window='main', w=800, h=600)
evs, _ = collect(is_done)
check('size is no command any more (removed in protocol 2): state, then a done with the unknown-command error',
      [e.get('ev') for e in evs] == ['session.state', 'done'] and 'Unknown command' in evs[-1].get('error', ''),
      str(evs)[:200])
# W493: a command's arguments are read by their kinds; a bad one is an error naming the command and the argument
for bad_args, what in (({'label': 'x'}, 'Argument "label" must be a whole number'),
                   ({'label': 1.5}, 'Argument "label" must be a whole number')):
    send(cmd='autox.run', kind='equilibrium', **bad_args)
    evs, _ = collect(is_done)
    msg = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
    check('a command argument of the wrong kind is a command error that names it: ' + what,
          what in msg.get('error', ''), str(evs)[:300])
proc.stdin.write('{"cmd":"autox" "op":"restart"}\n')
proc.stdin.flush()
evs, _ = collect(is_done)
msg = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
check('a command line that is not JSON is an error naming where it stops',
      'the command line is not valid JSON (at character 16)' in msg.get('error', ''), str(evs)[:300])
check('hello lists the series feature', 'plot.series' in hello.get('features', []), str(hello.get('features')))

# W95: every action's kind, one letter (c control, v view, d data, x
# computation): every command of the registry and the few that are not (the
# command table core/ui_json.cpp dispatches from); the documented commands
# (docs/protocol.md's table) are each in it
def check_hello_kinds():
    cmds = hello.get('commands', [])
    kinds = {(c['cmd'], c.get('op')): c['kind'] for c in cmds}
    doc = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'docs', 'protocol.md'),
               encoding='utf-8').read()
    section = doc[doc.index('## Commands (client to server)'):doc.index('## Action kinds')]
    documented = set(re.findall(r'^\| `([\w.]+)` \|', section, re.M))
    missing = sorted(d for d in documented if not any(c == d for c, _ in kinds))
    check('W95: hello gives every documented command a kind', not missing and cmds
          and all(k in 'cvsdx' for k in kinds.values()), str(missing))
    want = {('window.set_display', None): 'v', ('set', None): 's', ('value.set_parameters', None): 's', ('set.load_file', None): 's', ('set.list_file_contents', None): 'v',
            ('run.stop', None): 'c', ('run.initial', None): 'x', ('run.configure', None): 's', ('initial_conditions.set', None): 's', ('data.export', None): 'd', ('data.page', None): 'v', ('autox.configure_numerics', None): 's',
            ('autox.grab', None): 'd', ('autox.run', None): 'x', ('button.run', None): 'x',
            ('equilibrium.find', None): 'x', ('session.save', None): 'd', ('session.quit', None): 'c'}
    check('W95, W106: kinds as decided: display a view, set/value.set_parameters/auto.configure_numerics options, Save data and autox.grab data, autox.run a computation, '
          'abort control, a user button a computation',
          all(kinds.get(k) == v for k, v in want.items()), str({k: kinds.get(k) for k in want}))


check_hello_kinds()

# W517: the page's menu bar, palette, keymap editor and quick access are made from the registry rows of hello:
# each row has a menu path in one of the bar's menus, a description and a category, and the default keys are the table's
MENUS = ['File', 'Run', 'Analysis', 'Plot', 'Data', 'autoX', 'Windows', 'Help']
CATEGORIES = ['run', 'files', 'analysis', 'plot', 'tools', 'panels']


def check_registry_menu(table):
    # W637: a command with no menu place (its home is a view, or the palette only) has an empty path
    bad = [r['cmd'] for r in table if (r['menu_path'] and r['menu_path'].split('/')[0] not in MENUS) or not r['description'].strip() or r['category'] not in CATEGORIES]
    check('W517: every registry command has a menu path in File, Run, Analysis, Plot, Data, autoX, Windows or Help (or none, W637), a description and a known category',
          not bad, str(bad))
    paths = [r['menu_path'] for r in table if r['menu_path'].split('/')[0] not in ('Help',)]
    check('W517: every one of the bar\'s menus has commands', all(any(p.split('/')[0] == m for p in paths) for m in MENUS[:-1]), str(sorted(set(p.split('/')[0] for p in paths))))
    chords = {r['cmd']: r['default_keys'] for r in table if r['default_keys']}
    check('W517: only the frequent commands have default keys, none reserved (Alt+F4, Ctrl+W, Ctrl+Q, F11, F12, F5)',
          chords == {'run.initial': ['Ctrl+R'], 'run.stop': ['Escape'], 'value.undo': ['Ctrl+Z'], 'value.redo': ['Ctrl+Shift+Z'],
                     'session.open_model': ['Ctrl+O'], 'session.save': ['Ctrl+S'], 'session.save_as': ['Ctrl+Shift+S'],
                     'command_palette.open': ['Ctrl+Shift+P'], 'manual.open': ['F1'],
                     'window.move_earlier': ['Ctrl+Shift+PageUp'], 'window.move_later': ['Ctrl+Shift+PageDown']}, str(chords))  # W719: VS Code's tab keys
    check('W536: a command row carries no XPPAUT letters', not any('legacy_keys' in r or 'legacy_context' in r for r in table), str(table[:1]))


check_registry_menu([c for c in hello.get('commands', []) if 'arguments' in c])


# W637 (#709): no level of the menu bar holds more than MENU_LEVEL_ROWS entries (a command or a submenu), so each
# menu fits its drop-down without a scroll (12: the most a drop-down shows at 1024 px beside the graph, docs/studies/w637-menus.md)
MENU_LEVEL_ROWS = 12


def check_menu_levels(table):
    levels = {}
    for r in table:
        parts = [part for part in r['menu_path'].split('/') if part]
        for i in range(len(parts)):
            levels.setdefault('/'.join(parts[:i]), set()).add('/'.join(parts[:i + 1]))
        if parts: levels.setdefault('/'.join(parts), set()).add(r['label'])
    too_long = sorted((len(entries), place) for place, entries in levels.items() if len(entries) > MENU_LEVEL_ROWS)
    check('W637: no menu level holds more than %d rows' % MENU_LEVEL_ROWS, not too_long, str(too_long))


check_menu_levels([c for c in hello.get('commands', []) if 'arguments' in c])


# W636 (#708), W650 (#723): a row's label is its name inside its menu (short), its full name the one name everywhere else, derived
# from the menu path and the label by the core and sent in hello
def check_registry_labels(table):
    labels = [r['label'] for r in table]
    in_menu = [(r['menu_path'], r['label']) for r in table]
    repeated_in_menu = sorted({place for place in in_menu if in_menu.count(place) > 1})
    check('W650: every registry row has a label, unique within its menu', all(labels) and not repeated_in_menu, str(repeated_in_menu))
    names = [r.get('name') for r in table]
    repeated = sorted({name for name in names if names.count(name) > 1})
    check('W650: every registry row has a full name, unique among the rows', all(names) and not repeated, str(repeated))
    wrong = [r['cmd'] for r in table if r.get('name') != ' \u203a '.join([*filter(None, r['menu_path'].split('/')), r['label']])]
    check('W650: a full name is its menu path and its label, groups separated by \u203a', not wrong, str(wrong))
    # a mnemonic capital inside a word (sHoot, formUla), a listed choice (No show, Show) or a path's slash
    bad = [r['label'] for r in table
           if not re.fullmatch(r"[A-Z0-9][^,/]*", r['label']) or re.search(r'[a-z][A-Z]', r['label'].replace('autoX', '').replace('xppautX', ''))
           or ' or ' in r['label'] or r['label'] != r['label'].strip()]
    check('W636: no label holds a mnemonic capital, a listed choice or a slash', not bad, str(bad))
    check('W636: a menu path holds only the groups above its label', not [r['cmd'] for r in table if r['menu_path'].split('/')[-1] == r['label']],
          str([r['cmd'] for r in table if r['menu_path'].split('/')[-1] == r['label']]))


check_registry_labels([c for c in hello.get('commands', []) if 'arguments' in c])


# W649 (#722): what a model has that some options and commands need is one list, computed once in the core and sent in hello; a row
# (an option's or a command's) names the feature it needs, and a command whose feature the model lacks is refused with the reason
FEATURE_MODELS = {'lecar.odex': ['parameters'], 'dde.odex': ['parameters', 'delays'], 'dumbbvp.odex': ['parameters', 'boundary_conditions'],
                  'voltex1.odex': ['integral_terms'], 'clustor.odex': ['parameters', 'formula_tables'], 'lin.odex': ['parameters', 'output_columns']}


def check_model_features():
    for model, present in FEATURE_MODELS.items():
        p, r, snd, col, _ = launch_server(ode=os.path.join('examples', 'ode', model))
        try:
            initial, _ = col(is_done)
            hello_here = next(e for e in initial if e.get('ev') == 'hello')
            got = [f['name'] for f in hello_here['model_features'] if f['present']]
            check('W649: %s has the features %s' % (model, present), got == present, str(hello_here['model_features']))
            snd(cmd='events.subscribe', events=['run.numerics'])
            evs, _ = col(is_done)
            keys = {f['key'] for e in evs if e.get('ev') == 'run.numerics' for f in e['fields']}
            check('W649: %s\'s numerics hold the delay and boundary value options exactly when the model has the feature' % model,
                  ('delay' in keys) == ('delays' in present) and ('bvp_tolerance' in keys) == ('boundary_conditions' in present), str(sorted(keys)))
            snd(cmd='boundary_value.solve', show=False)
            evs, _ = col(is_done)
            done = next(e for e in reversed(evs) if e.get('ev') == 'done')
            reason = 'Run \u203a Boundary values \u203a Solve needs a model with boundary conditions'
            check('W649: %s: Solve a boundary value problem %s' % (model, 'runs' if 'boundary_conditions' in present else 'is refused with the reason'),
                  (reason not in done.get('error', '')) if 'boundary_conditions' in present else (done.get('status') == 'error' and reason in done.get('error', '')), str(done))
            if 'boundary_conditions' in present:
                snd(cmd='boundary_value.configure', max_iterates=7, tolerance=1e-7, epsilon=1e-5)
                evs, _ = col(is_done)
                done = next(e for e in reversed(evs) if e.get('ev') == 'done')
                check('W521: boundary_value.configure sets the shooting numerics together',
                      done.get('result', {}).get('options') == {'bvp_max_iterates': 7, 'bvp_tolerance': 1e-7, 'bvp_epsilon': 1e-5}, str(done))
        finally:
            stop_server(p, r, snd)
    needs = {c['cmd']: c.get('needs') for c in hello.get('commands', []) if c.get('needs')}
    check('W649: the boundary value and table commands name their feature, one list for hello and the rows',
          needs == {'boundary_value.solve': 'boundary_conditions', 'boundary_value.solve_range': 'boundary_conditions', 'boundary_value.configure': 'boundary_conditions',
                    'table.edit': 'formula_tables', 'table.show': 'formula_tables'}, str(needs))
    option_needs = sorted({row.get('needs') for group in hello.get('options', []) for row in group['rows'] if row.get('needs')})
    check('W649: the option rows name only features hello lists', set(option_needs) <= {f['name'] for f in hello['model_features']}
          and option_needs == ['boundary_conditions', 'delays', 'integral_terms', 'parameters'], str(option_needs))


check_model_features()


# W771 (#851) and W773 (#853): File > Export > Data as is the table's formats with the target fixed in the core's row (menu_fixed), and a graph's or a
# diagram's picture is one command with a format (no export_pdf or export_svg of either)
_rows = {c['cmd']: c for c in hello.get('commands', [])}
check('W771: data.export is a submenu of formats with the target table fixed in its row',
      _rows['data.export'].get('menu_choice') == 'format' and _rows['data.export'].get('menu_fixed') == {'argument': 'target', 'value': 'table'}, str(_rows['data.export']))
for _cmd in ('plot.export', 'autox.export'):
    check('W773: %s is one command with a format choice pdf or svg, shown as a submenu' % _cmd,
          _rows[_cmd].get('menu_choice') == 'format' and next(a for a in _rows[_cmd]['arguments'] if a['name'] == 'format')['choices'] == ['pdf', 'svg'], str(_rows[_cmd]))
check('W773: the two commands each of a graph and a diagram picture became one, the old names are gone',
      not any(c in _rows for c in ('plot.export_pdf', 'plot.export_svg', 'autox.export_pdf', 'autox.export_svg')))


# W636 (#708): nothing writes a command's name again. In web2/src no string a control shows is a row's label (the
# few that are the same words for another thing are named here, each with its reason), and no menu path the manual
# names (`File > Sets`, `File/Save session`) is one that no row has. A name on the page comes from the row.
LABEL_WORDS_OF_OTHER_THINGS = {
    ('ui/KeymapPane.tsx', 'Replace'): "the answer that replaces a key's other command",
    ('ui/SliderDialog.tsx', 'Step'): "a slider's step size",
    ('ui/BatchQuestion.tsx', 'Replace'): "the replace question's answer, which replaces each file that exists (no command of its own)",
}
# the window's own native menu, which no row describes
NATIVE_MENU_ITEMS = {'Help/About', 'Help/Check for updates'}


def check_names_from_rows(table):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    labels = {r['name'] for r in table}
    found = set()
    literal = re.compile(r"\'((?:[^\'\\\n]|\\.)*)\'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\]|\\.)*)`|>([^<>{}\n]+)<")
    for path in glob.glob(os.path.join(root, 'web2', 'src', '**', '*.ts*'), recursive=True):
        name = os.path.relpath(path, os.path.join(root, 'web2', 'src')).replace(os.sep, '/')
        with open(path, encoding='utf-8') as f: text = f.read()
        for m in literal.finditer(text):
            shown = next(g for g in m.groups() if g is not None).strip().rstrip('\u2026').strip()
            if shown in labels: found.add((name, shown))
    written = sorted(found - set(LABEL_WORDS_OF_OTHER_THINGS))
    check('W636: no command label is written by hand in web2/src (a control reads its row)', not written, str(written))
    stale = sorted(set(LABEL_WORDS_OF_OTHER_THINGS) - found)
    check('W636: every allowed same-word text in web2/src is still there', not stale, str(stale))

    places, groups = set(), set()
    for r in table:
        parts = r['menu_path'].split('/')
        groups.update('/'.join(parts[:i]) for i in range(1, len(parts) + 1))
        places.add('/'.join(part for part in (r['menu_path'], r['label']) if part))
    menus = 'File|Run|Analysis|Plot|Data|autoX|Windows|Help'
    path_in_text = re.compile(r'(?<![\w/.\-])(?:%s)(?:(?: (?:>|\u2192) |/)[A-Za-z0-9][^>\u2192/\n()]*)+' % menus)
    unknown = []
    for path in sorted(glob.glob(os.path.join(root, 'docs', 'manual', '*.md'))):
        with open(path, encoding='utf-8') as f: lines = f.read().splitlines()
        for number, line in enumerate(lines, 1):
            line = line.replace('\u2026', '').replace('**', '').replace('`', '')
            for m in path_in_text.finditer(line):
                # a deeper level of the path just read (autoX > Export > Data > Diagram: a segment's greedy run ends the match at
                # its second level), not a path of its own because it names a top menu (Data)
                if line[:m.start()].rstrip().endswith(('>', '\u2192')): continue
                segments = [part.strip() for part in re.split(r' (?:>|\u2192) |/', m.group(0))]
                words = segments[-1].split(' ')
                # the last segment may run on into the sentence: the longest start of it that is a place or a group
                options = ['/'.join(segments[:-1] + [re.sub(r"(?:'s)?[.,:;]*$", '', ' '.join(words[:n]))]) for n in range(len(words), 0, -1)]
                if not any(o in places or o in groups or o in NATIVE_MENU_ITEMS for o in options):
                    unknown.append('%s:%d %s' % (os.path.basename(path), number, '/'.join(segments)[:60]))
    check('W636: every menu path the manual names is one a row has', not unknown, str(unknown))


check_names_from_rows([c for c in hello.get('commands', []) if 'arguments' in c])


# W118: what core and page both know comes in hello, written once in the core
def check_hello_shared():
    check('W118: hello gives the limits (64 MB uploads, 2000 rows and 500 columns a browser block) and the window ids',
          hello.get('limits') == {'upload': 64 << 20, 'data_rows': 2000, 'data_cols': 500}
          and hello.get('window_names') == {'main':'main','autox':'diagram_1','ani':'animation','aplot':'array_plot_1','data':'data'},
          str(hello.get('limits')) + str(hello.get('window_names')))
    check('W653: hello names every file format as written, lowercase (the data formats, then the pictures)',
          hello.get('file_formats') == ['dat', 'csv', 'csv.gz', 'npz', 'pdf', 'svg', 'gif', 'ppm'], str(hello.get('file_formats')))
    check('W121b: hello gives the core player speed range', hello.get('player_speed') == {'min': 0.25, 'max': 8} and hello.get('upload_error') == 'larger than 64 MB', str(hello.get('player_speed')))
    steps = {(c['cmd'], c.get('op')): c.get('step') for c in hello.get('commands', [])}
    check('W118: every command says whether it is a step: set and an export are, state, data, an answer, '
          'the browser\'s paging and the recording\'s own are not',
          all(isinstance(v, bool) for v in steps.values())
          and steps.get(('set', None)) is True and steps.get(('data.export', None)) is True
          and not any(steps.get(k) for k in (('session.get_state', None), ('events.subscribe', None), ('answer', None), ('data.page', None),
                                             ('recording.start', None), ('recording.play', None))), str(steps))


check_hello_shared()
# W118: an error about a file the command could not read names the file (the page offers to add it)
send(cmd='session.import_xppaut_state', file='w118-gone.set')
evs, _ = collect(is_done)
err = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), None)
check('W118: File/Import XPPAUT session state of a file that is not there: the error names the file',
      err is not None and err.get('file') == 'w118-gone.set', str(err))
send(cmd='events.subscribe', events=['plot.series'])
evs, _ = collect(is_done)
ser = [e for e in evs if e.get('ev') == 'plot.series']
check('asking for the series data sends the plot at once', len(ser) == 1 and ser[0]['win'] == 'main' and ser[0]['rows'] == 0
      and len(ser[0]['curves']) == 1, str(ser)[:300])
send(cmd='run.initial')
evs, _ = collect(is_done, timeout=30 * SLOW)
st = last_state(evs)
check('storage has 601 rows', st is not None and st['rows'] == 601, str(st and st['rows']))


f32 = lambda v: struct.unpack('<f', struct.pack('<f', v))[0]


def values(ev_col, enc):
    """a series column's data as floats (NaN for null), whatever the encoding"""
    d = ev_col['data']
    if enc == 'f32':
        raw = base64.b64decode(d)
        return list(struct.unpack('<%df' % (len(raw) // 4), raw))
    return [float('nan') if v is None else f32(v) for v in d]


def same_floats(a, b):
    return len(a) == len(b) and all(x == y or (x != x and y != y) for x, y in zip(a, b))


def series_matches_output_dat(ser, ode=None):
    """the series' columns hold the numbers output.dat has for the same run
    (xppautX --silent): both are the stored floats, output.dat prints each in its shortest text"""
    ode = ode or args.ode
    silent = tempfile.mkdtemp(prefix='xppsilent')
    copy_model(ode, silent)
    subprocess.run([os.path.abspath(args.server), os.path.basename(ode), '--silent'], cwd=silent,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60 * SLOW)
    with open(os.path.join(silent, 'output.dat')) as f:
        rows = [l.split() for l in f if l.strip()]
    shutil.rmtree(silent, ignore_errors=True)
    for c in ser['columns']:
        want = [f32(float(r[c['col']])) for r in rows]
        got = values(c, ser.get('enc'))
        if not same_floats(got, want):
            bad = next(i for i, (a, b) in enumerate(zip(got, want)) if a != b) if len(got) == len(want) else -1
            return 'column %s differs at row %d (%d rows, output.dat %d)' % (c['name'], bad, len(got), len(want))
    return None


ser = whole_series(evs)  # the whole series: a full one, or a live run's appends and end
check('integration sends the series: the curve V against W, 601 rows',
      len(ser) == 1 and ser[0]['rows'] == 601 and ser[0]['curves'][0]['x'] == 1 and ser[0]['curves'][0]['y'] == 2
      and [c['name'] for c in ser[0]['columns']] == ['T', 'V', 'W'], str(ser)[:300])
if ser:
    problem = series_matches_output_dat(ser[0])
    check('the series carries the numbers of output.dat', problem is None, problem or '')
send(cmd='window.redraw')
evs, _ = collect(is_done)
check('a redraw of unchanged data sends no series', not any(e.get('ev') == 'plot.series' for e in evs))
send(cmd='plot.variable_vs_time', variable='V')
evs, _ = collect(is_done)
ser = [e for e in evs if e.get('ev') == 'plot.series']
check('Xi vs t sends the series of V against T', len(ser) == 1 and ser[0]['curves'][0]['x'] == 0
      and ser[0]['curves'][0]['y'] == 1 and [c['name'] for c in ser[0]['columns']] == ['T', 'V'], str(ser)[:300])
send(cmd='events.unsubscribe', events=ALL_EVENTS)
collect(is_done)
send(cmd='run.initial')
evs, _ = collect(is_done, timeout=30 * SLOW)
check('an empty data list stops the series', not any(e.get('ev') == 'plot.series' for e in evs))

send(cmd='value.set_parameters', values={'iapp': 0.1})
send(cmd='session.get_state')
evs, st = collect(is_state)
collect(is_done)
check('set parameter', st is not None and dict(st['pars'])['iapp'] == 0.1, str(st and st['pars']))

collect(is_done)  # the done of the state command above
send(cmd='value.set_by_formula', name='iapp', formula='0.1*2')
evs, _ = collect(is_done)
st = last_state(evs)
check('set parameter by a formula', st is not None and abs(dict(st['pars'])['iapp'] - 0.2) < 1e-12, str(st and st['pars']))
send(cmd='set.restore_defaults', scope='parameters')
evs, _ = collect(is_done)
st = last_state(evs)
check('default parameters', st is not None and dict(st['pars'])['iapp'] == 0.05, str(st and st['pars']))

# W66, W321: the values panel's Load of XPPAUT's own .par/.ic files, an import through the core
# (docs/protocol.md "values"); nothing of ours writes them, so the checks write the files XPPAUT would
send(cmd='session.get_state')
evs, _ = collect(is_done)
st = last_state(evs)
with open(os.path.join(run, 't_values.par'), 'w') as f:
    f.write(xppaut_par(st['pars']))
with open(os.path.join(run, 't_values.ic'), 'w') as f:
    f.write(xppaut_ic(st['ics']))
ic_lines = [l.strip() for l in open(os.path.join(run, 't_values.ic')) if l.strip()]
check('values: the .ic of this model holds the values alone, one per line, in the model order',
      ic_lines == ['-0.144', '0.03'], str(ic_lines))

# change both, away from what the files hold
send(cmd='value.set_parameters', values={'iapp': 0.09})
collect(is_done)
send(cmd='initial_conditions.set', values={'V': -0.4})
evs, _ = collect(is_done)
st = last_state(evs)
check('values round trip: the values changed before reading back',
      st is not None and dict(st['pars'])['iapp'] == 0.09 and dict(st['ics'])['V'] == -0.4,
      str(st and (st['pars'], st['ics'])))

send(cmd='value.import_file', kind='parameters', file='t_values.par')
evs, _ = collect(is_done)
st = last_state(evs)
check('values read par restores the value in the file exactly',
      st is not None and dict(st['pars'])['iapp'] == 0.05, str(st and st['pars']))

send(cmd='value.import_file', kind='initial_conditions', file='t_values.ic')
evs, _ = collect(is_done)
st = last_state(evs)
check('values read ic restores the values in the file exactly',
      st is not None and dict(st['ics'])['V'] == -0.144 and dict(st['ics'])['W'] == 0.03,
      str(st and st['ics']))

send(cmd='value.import_file', kind='xyz', file='t_values.bad')
evs, msg = collect(lambda e: e.get('ev') in ('session.message', 'done') and 'error' in e)
check('value.import_file with a kind other than parameters/initial_conditions is refused', msg is not None, str(msg))
collect(is_done)

send(cmd='data.page', **{'from_row': 10, 'count': 3, 'first_column': 2, 'columns': 1})
evs, br = collect(lambda e: e.get('ev') == 'data.updated')
collect(is_done)
check('browser sends the rows asked for', br is not None and br['rows'] == 601 and br['from'] == 10
      and len(br['data']) == 3 and len(br['data'][0]) == 2 and br['cols'][:3] == ['T', 'V', 'W'], str(br)[:200])
send(cmd='initial_conditions.set_from_data_row', row=10)
evs, _ = collect(is_done)
st = last_state(evs)
check('initial_conditions.set_from_data_row sets the initial conditions from a row',
      st is not None and abs(dict(st['ics'])['W'] - br['data'][0][1]) < 1e-6, str(st and st['ics']))
send(cmd='data.page', **{'from_row': 0, 'count': 0})
collect(is_done)

# W77: the data table's Add column is the Session's, not the Model's
# (docs/roadmap.md W77, #125): it must not grow neq/nvar or add a
# variable, so it stays invisible to everything that reads the model --
# but docs/manual/07-data-table.md promises it stays computed "as
# though ... another auxiliary variable", so it is recomputed (not
# dropped) after every run, and find_variable resolves it by name so it
# can be plotted.
def fetch_data(nrows):
    send(cmd='data.page', **{'from_row': 0, 'count': nrows, 'first_column': 1, 'columns': 500})
    evs, br = collect(lambda e: e.get('ev') == 'data.updated')
    collect(is_done)
    return br


def near(a, b, tol=1e-5):
    """elementwise, for a value recomputed in double precision from JSON
    text against a value the core computed in float32: same_floats wants
    bit-identical floats, appropriate for the same stored value read two
    ways, not for redoing its arithmetic"""
    return len(a) == len(b) and all(abs(x - y) < tol for x, y in zip(a, b))


send(cmd='data.add_column', name='VW', formula='v*w')
evs, _ = collect(is_done)
st = last_state(evs)
check("addcol does not grow the model (still 2 ICs: V, W)", st is not None and len(st['ics']) == 2,
      str(st and st['ics']))

br = fetch_data(601)
vi, wi, vwi = br['cols'].index('V'), br['cols'].index('W'), br['cols'].index('VW')
orig_cols = br['cols'][:-1]
check('the browser shows the added column, computed from the others, for every row',
      br['cols'][-1] == 'VW' and near([row[vwi] for row in br['data']],
                                       [row[vi] * row[wi] for row in br['data']]), str(br)[:200])
send(cmd='data.export', target='table', format='csv', file='added_col.csv')
collect(is_done)
with open(os.path.join(run, 'added_col.csv')) as f:
    csv_lines = [l.strip() for l in f if l.strip() and not l.startswith('#')]
check('the saved CSV has a VW column, one more than the model columns',
      csv_lines[0].split(',') == orig_cols + ['VW']
      and len(csv_lines[1].split(',')) == len(orig_cols) + 1, str(csv_lines[:2]))

# plot it by name (Xi vs t: graf_par.cpp find_variable resolves it)
send(cmd='events.subscribe', events=['plot.series'])
collect(is_done)
send(cmd='plot.variable_vs_time', variable='VW')
evs, _ = collect(is_done)
ser = [e for e in evs if e.get('ev') == 'plot.series']
check('Xi vs t can plot the added column by name',
      len(ser) == 1 and [c['name'] for c in ser[0]['columns']] == ['T', 'VW'], str(ser)[:200])
if ser:
    plotted = values(ser[0]['columns'][1], ser[0].get('enc'))
    expected = [f32(row[vwi]) for row in br['data']]
    check('the plotted series is exactly the added column', same_floats(plotted, expected), '')

# a re-run, with a changed parameter so V, W (and VW) differ, recomputes
# the added column instead of dropping it
send(cmd='value.set_parameters', values={'iapp': 0.2})
collect(is_done)
send(cmd='run.initial')
evs, _ = collect(is_done, timeout=30 * SLOW)
st = last_state(evs)
check('a re-run after addcol still has 601 rows and 2 ICs (the model unchanged)',
      st is not None and st['rows'] == 601 and len(st['ics']) == 2, str(st and (st['rows'], st['ics'])))
br2 = fetch_data(601)
check("the re-run's browser columns are the model's plus VW again, recomputed",
      br2['cols'] == br['cols'] and near([row[vwi] for row in br2['data']],
                                          [row[vi] * row[wi] for row in br2['data']]), str(br2)[:200])
check('the added column actually changed after the re-run (recomputed, not stale)',
      not same_floats([row[vwi] for row in br['data']], [row[vwi] for row in br2['data']]), '')
send(cmd='events.unsubscribe', events=ALL_EVENTS)
collect(is_done)

send(cmd='events.subscribe', events=['plot.series'])
collect(is_done)
send(cmd='value.slide', name='iapp', value=0.07)
evs, _ = collect(is_done, timeout=30 * SLOW)
st = last_state(evs)
ser = whole_series(evs)
check('slide sets the parameter, no run any more (the rerun flag is gone, W69)',
      st is not None and dict(st['pars'])['iapp'] == 0.07 and not ser,
      str(st and st['pars']) + str(ser)[:200])
send(cmd='run.initial')
evs, _ = collect(is_done, timeout=30 * SLOW)
ser = whole_series(evs)
check('a later Go runs with the slid value (a new series of 601 rows)',
      ser and ser[-1]['rows'] == 601, str(ser)[:200])
send(cmd='events.unsubscribe', events=ALL_EVENTS)
collect(is_done)
send(cmd='session.get_source')
evs, eqs = collect(lambda e: e.get('ev') == 'session.equations')
collect(is_done)
check('equations', eqs is not None and eqs['lines'][0].startswith('dV/dT='), str(eqs))
send(cmd='session.get_source')
evs, src = collect(lambda e: e.get('ev') == 'session.source')
collect(is_done)
acts = [i for i, c in enumerate(src['comments']) if c[1]] if src else []
check('source lists the comments with actions', len(acts) >= 5, str(src and src['comments'][:3]))
if acts:
    send(cmd='source.run_action', index=acts[1])  # {gk=0}
    evs, _ = collect(is_done)
    st = last_state(evs)
    check('a comment action sets its parameters', st is not None and dict(st['pars'])['gk'] == 0, str(st and st['pars']))
    send(cmd='value.set_parameters', values={'gk': 2})
    send(cmd='value.set_parameters', values={'iapp': 0.1})
    collect(is_done)
    collect(is_done)

send(cmd='session.export_info', file='info.txt')
evs, _ = collect(is_done)
check('simulation information is written by the registry command', os.path.exists(os.path.join(run,'info.txt')), str(evs)[-300:])
send(cmd='session.open_model')
evs, ask = collect(lambda e:e.get('ev') == 'ask')
check('W517: the model picker is a read file question', ask and ask.get('kind') == 'file' and ask.get('mode') == 'read', str(ask))
if ask:
    long_wild='*' * 100000
    send(cmd='answer', id=ask['id'], wild=long_wild)
    _, listed=collect(lambda e:e.get('ev') == 'ask')
    check('W121b: 100,000 wildcard stars list without recursion', listed and listed.get('wild') == long_wild and 'lecar.odex' in listed.get('files',[]), str(listed)[:200])
    if listed:send(cmd='answer',id=listed['id'],ok=0)
collect(is_done)

def check_import_xppaut_state():
    """W88, W517, W321: Import XPPAUT session state reads the set file of XPPAUT's (its 2013 file for lecar counts
    4 equations and auxiliaries, the model has 6) through its uploaded basename, applies all of it, names what it
    changed and writes nothing beside it; a server of its own, since the file sets the numerics too."""
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples', 'ode', 'lecar.ode.set'), encoding='utf-8') as f:
            xppaut_set = f.read().replace('4   Number of equations', '6   Number of equations', 1).replace('0.09  iapp', '0.33  iapp', 1)
        send_file = lambda name, text: (snd(cmd='file', op='put', name=name, data=base64.b64encode(text.encode('utf-8')).decode()), col(is_done))
        send_file('w88-selected.set', xppaut_set)
        snd(cmd='value.set_parameters', values={'iapp': 0.77})
        col(is_done)
        # an expression the run would refuse is refused at its line, nothing applied (W125)
        rows = xppaut_set.split('\n')
        at = rows.index('# Delays') + 1
        rows[at] = 'x(('
        send_file('w321-bad.set', '\n'.join(rows))
        snd(cmd='session.import_xppaut_state', file='w321-bad.set')
        evs, done = col(is_done)
        snd(cmd='session.get_state')
        after, _ = col(is_done)
        check('W321: a delay that is not an expression is refused at its file, line and source, nothing applied',
              done.get('status') == 'error' and os.path.basename(done.get('file', '')) == 'w321-bad.set' and done.get('line') == at + 1
              and done.get('source') == 'x((' and dict(last_state(after)['pars'])['iapp'] == 0.77, str(done))
        snd(cmd='session.import_xppaut_state', file='w88-selected.set')
        evs, done = col(is_done)
        st = last_state(evs)
        check('W517: a selected external XPPAUT set file is imported through its uploaded basename',
              st is not None and dict(st['pars'])['iapp'] == 0.33, str(st and st['pars']))
        check('W321: Import XPPAUT session state names what it changed and writes nothing beside the file',
              done.get('result', {}).get('applied') is True and 'the parameters' in done.get('result', {}).get('changes', [])
              and 'the delays' not in done.get('result', {}).get('changes', [])
              and not os.path.exists(os.path.join(r, 'w88-selected.odex')), str(done))
        # by scope: only the parameters of a set file (set.load_file from file), the numerics as they were
        snd(cmd='value.set_parameters', values={'iapp': 0.5})
        col(is_done)
        snd(cmd='set.load_file', file='w88-selected.set', scope='parameters', **{'from': 'file'})
        evs, done = col(is_done)
        st = last_state(evs)
        check('W321: an XPPAUT set loads its parameters by scope', done.get('status') == 'ok' and dict(st['pars'])['iapp'] == 0.33, str(done))
        snd(cmd='set.load_file', file='w88-selected.set', scope='integration', **{'from': 'file'})
        evs, done = col(is_done)
        snd(cmd='session.get_state')
        evs, _ = col(is_done)
        check('W321: ... and its integration options by that scope',
              done.get('status') == 'ok' and dict(last_state(evs)['pars'])['iapp'] == 0.33, str(done))
        # a .par of XPPAUT's loaded by scope parameters, and refused for a scope it does not hold
        snd(cmd='session.get_state')
        evs, _ = col(is_done)
        with open(os.path.join(r, 'w321.par'), 'w') as f:
            f.write(xppaut_par(last_state(evs)['pars']))
        snd(cmd='set.load_file', file='w321.par', scope='parameters', **{'from': 'file'})
        evs, done = col(is_done)
        check('W321: an XPPAUT .par loads in the parameters scope', done.get('status') == 'ok', str(done))
        snd(cmd='set.load_file', file='w321.par', scope='integration', **{'from': 'file'})
        evs, done = col(is_done)
        check('W321: ... and is refused, not skipped, for a scope it holds nothing of',
              done.get('status') == 'error' and 'holds no integration' in done.get('error', ''), str(done))
    finally:
        stop_server(p, r, snd)


check_import_xppaut_state()
transpose=next(c for c in hello['commands'] if c['cmd']=='data.transpose')
check('T32: Transpose arguments retain their name and integer types',
      [a['type'] for a in transpose['arguments']] == ['name','integer','integer','integer','integer','integer'],str(transpose['arguments']))


# The model's folder for a client that cannot reach it (docs/protocol.md
# "Files"): the `file` command puts, gets and lists files there, base names
# only, as the /files endpoints of browser mode do (tools/webcheck.py).
def file_cmd(**kw):
    send(cmd='file', **kw)
    evs, ev = collect(lambda e: e.get('ev') == 'file.result')
    collect(is_done)
    return ev or {}


long_op = 'list' + 'x' * 40
long_reply = file_cmd(op=long_op)
check('W121b: file operation is returned whole, never cut', long_reply.get('op') == long_op and long_reply.get('ok') == 0, str(long_reply))
long_name = 'missing' + 'n' * 400
send(cmd='set.apply', name=long_name, scope='all')
long_events, _ = collect(is_done)
check('W121b: names over 300 bytes reach the handler whole', any(e.get('ev') in ('session.message', 'done') and long_name in e.get('error', '') for e in long_events), str(long_events)[:500])

blob = bytes(range(256)) * 4 + b'\x00\r\n\x1a'
before = sorted(os.listdir(run))
outside = os.path.join(os.path.dirname(run), 'x')  # where ../x would land
stat_of = lambda p: (os.stat(p).st_mtime_ns, os.stat(p).st_size) if os.path.exists(p) else None
above = stat_of(outside)
ev = file_cmd(op='put', name='srv.bin', data=base64.b64encode(blob).decode())
with open(os.path.join(run, 'srv.bin'), 'rb') as f:
    on_disk = f.read()
check('file put writes the bytes into the model\'s folder', ev.get('ok') == 1 and ev.get('name') == 'srv.bin'
      and ev.get('size') == len(blob) and ev.get('sha256') == hashlib.sha256(blob).hexdigest() and on_disk == blob, str(ev))
ev = file_cmd(op='get', name='srv.bin')
check('file get gives them back', ev.get('ok') == 1 and base64.b64decode(ev.get('data', '')) == blob
      and ev.get('sha256') == hashlib.sha256(blob).hexdigest(), str(ev)[:200])
ev = file_cmd(op='list')
names = [f['name'] for f in ev.get('files', [])]
check('file list names the folder\'s files with their digests', ev.get('ok') == 1 and 'srv.bin' in names
      and 'lecar.odex' in names and all(len(f['sha256']) == 64 for f in ev['files']), str(ev)[:300])
refused = {n: file_cmd(op='put', name=n, data='eA==').get('ok') for n in ['../x', 'a/b', 'a\\b', '.hidden', '..', 'C:x', '']}
refused['a\\u0000b'] = file_cmd(op='put', name='a\x00b', data='eA==').get('ok')
refused['get ../lecar.odex'] = file_cmd(op='get', name='../' + os.path.basename(run) + '/lecar.odex').get('ok')
check('file put and get refuse anything but a base name', all(v == 0 for v in refused.values()), str(refused))
ev = file_cmd(op='put', name='../escape', data='AA==')
check('W121b: refused upload keeps its name and all error-place fields',
      ev.get('ok') == 0 and ev.get('name') == '../escape' and ev.get('file') == '../escape'
      and ev.get('line') == 0 and ev.get('col') == 0 and ev.get('source') == ''
      and ev.get('field') == '' and bool(ev.get('error'))
      and not os.path.exists(os.path.join(run, '../escape')), str(ev))
ev = file_cmd(op='put', name='bad.bin', data='not base64!')
check('file put refuses data that is not base64', ev.get('ok') == 0 and 'base64' in ev.get('error', ''), str(ev))
ev = file_cmd(op='get', name='none.bin')
check('file get of a missing file says so', ev.get('ok') == 0 and ev.get('error'), str(ev))
check('refused file commands leave nothing behind', sorted(os.listdir(run)) == sorted(before + ['srv.bin'])
      and stat_of(outside) == above, str(sorted(os.listdir(run))))

# UTF-8 file names (card W35b, MI-001/WF-002): "mu options.set" ('μ',
# a Greek mu) written, listed and read back with its real name, not the
# mojibake ('Î¼...') the old byte-as-Latin-1 JSON string
# reader/writer produced -- and, on Windows, not mangled by the ANSI code
# page either (assets/xppautx.manifest's activeCodePage UTF-8).
utf8_name = 'μ options.set'
ev = file_cmd(op='put', name=utf8_name, data=base64.b64encode(b'hi').decode())
check('file put takes a UTF-8 name and writes that file', ev.get('ok') == 1 and ev.get('name') == utf8_name
      and os.path.exists(os.path.join(run, utf8_name)), str(ev))
ev = file_cmd(op='list')
names = [f['name'] for f in ev.get('files', [])]
check('file list gives the UTF-8 name back whole', utf8_name in names, str(names))
ev = file_cmd(op='get', name=utf8_name)
check('file get of the UTF-8 name gives its bytes back', ev.get('ok') == 1 and base64.b64decode(ev.get('data', '')) == b'hi', str(ev))

send(cmd='run.configure',total_time=40)
collect(is_done)
poincare=next(c for c in hello['commands'] if c['cmd']=='poincare_map.set')
check('W485: Poincare arguments declare a real section, named direction and boolean stop',
      {a['name']:a['type'] for a in poincare['arguments']} == {'type':'choice','variable':'name','section':'real','direction':'choice','stop_on_section':'boolean'}, str(poincare['arguments']))
send(cmd='plot.set_2d',x_max=40)
collect(is_done)
send(cmd='session.get_state')
evs,_=collect(is_done)
before_axes=last_state(evs)['view']
send(cmd='plot.set_2d',x_label='changed',y_min=1e9)
evs,_=collect(is_done)
errors=[e for e in evs if e.get('error')]
check('W225: invalid axes have one placed error and apply nothing',len(errors)==1 and 'y_min' in errors[0]['error'] and last_state(evs)['view']==before_axes,str(evs)[-500:])

# T31: an integer field (run.range's steps) and a name (Xi vs t: T or a variable, hello.lists[0])
range_command = next((c for c in hello.get('commands', []) if c.get('cmd') == 'run.range'), {})
types = {a['name']: a['type'] for a in range_command.get('arguments', [])}
check('T31: run.range says steps is an integer, start and end numbers and its options booleans',
      types.get('steps') == 'integer' and types.get('start') == 'real' and types.get('end') == 'real'
      and types.get('variable') == 'name' and [types[k] for k in ('reset_storage', 'use_old_ic', 'cycle_color', 'movie', 'write_each_run_to_file')] == ['boolean'] * 5,
      str(types))
variable_time=next(c for c in hello['commands'] if c['cmd']=='plot.variable_vs_time')
check('T31: variable versus time takes a model column name',any(a['name']=='variable' and a['type']=='name' and a['names']=='column' for a in variable_time['arguments']),str(variable_time['arguments']))

send(cmd='run.initial')
evs, _ = collect(is_done, timeout=30 * SLOW)
st = last_state(evs)
check('total 40 gives 801 rows', st is not None and st['rows'] == 801, str(st and st['rows']))
check('a run that is not cancelled sends no stopped', not any(e.get('ev') == 'job.stopped' for e in evs))

# An Abort right behind the answer that starts the run: the run stops, and
# says where (docs/protocol.md "stopped") before its state and done. Armed
# by row count ahead of time (xpp::job::stop_at_rows, the same mechanism
# .recx --silent's own abort replay uses: docs/protocol.md "Playing a recording without an interface"), in a
# one-shot .recx --silent subprocess of its own, not raced against the clock in
# the middle of this session: how many rows are kept is known in advance,
# not discovered by luck.
def run_replay(lines, ode=None):
    """A .recx played silently for its exit code, and through the same
    player over --server to inspect its events (xppclient owns both)."""
    ode = ode or args.ode
    with tempfile.TemporaryDirectory(prefix='xppreplay') as run:
        path = make_recording(args.server, ode, lines, run)
        with open(path, encoding='utf-8') as f:
            run_replay.places = [(i, l.rstrip()) for i, l in enumerate(f, 1) if l.startswith('{')]
        r = replay_recording(args.server, ode, path, run)
        return r.returncode, r.stdout, r.stderr

STOP_ROWS = 400  # well inside total 40's 801 rows
code, out, err = run_replay([
    {'cmd': 'run.configure', 'total_time': 40},
    {'cmd': 'run.initial'},
    {'cmd': 'run.stop', 'at': {'what': 'integrate', 'rows': STOP_ROWS, 't': 0}},
    {'cmd': 'run.initial'},
])
check('xppautX .recx --silent plays the armed interruption', code == 0, 'exit %d, %s' % (code, err[-300:]))
evs = [json.loads(l) for l in out.splitlines() if l.strip()]
kinds = [e.get('ev') for e in evs]
stopped = [e for e in evs if e.get('ev') == 'job.stopped']
# every command ends with state then done (docs/protocol.md), so the whole
# session's transcript has one state per done, not just the run's: the row
# count that matters is the state right before each done, in done order
rows_at_done, last_rows = [], None
for e in evs:
    if e.get('ev') == 'session.state':
        last_rows = e.get('rows')
    elif e.get('ev') == 'done':
        rows_at_done.append(last_rows)
check('a cancelled integration sends stopped, then state and done',
      len(stopped) == 1 and kinds.index('job.stopped') < len(kinds) - 1 - kinds[::-1].index('session.state'), str(kinds[-8:]))
at = stopped[0]['at'] if stopped else {}
check('stopped says exactly how many rows the armed stop kept, and the last time',
      at.get('what') == 'integrate' and at.get('rows') == STOP_ROWS and isinstance(at.get('t'), (int, float)),
      str(at))
check('state at the interrupted run\'s done agrees with the armed row count',
      len(rows_at_done) >= 2 and rows_at_done[-2] == STOP_ROWS, str(rows_at_done[-2:]))
check('the next run is whole again', len(rows_at_done) >= 1 and rows_at_done[-1] == 801 and len(stopped) == 1,
      str(rows_at_done[-1:]))

# W678: a run of more steps than an int counts (total_time/dt past 2^31) is counted in 64 bits: it runs
# (the count used to overflow, and the run ended after its first step), and an armed stop at row 20000
# ends it there, with those rows and the last time t = 19999 (dt 1, so row k is at t = k).
LONG_RUN_ROWS = 20000
with tempfile.TemporaryDirectory(prefix='xppw678') as long_folder:
    long_model = os.path.join(long_folder, 'long.odex')
    with open(long_model, 'w') as f:
        f.write(versioned("x'=-x\ninit x=1\noptions { integration: { method: euler, dt: 1, total_time: 3000000000 } }\n"))
    code, out, err = run_replay([
        {'cmd': 'run.initial'},
        {'cmd': 'run.stop', 'at': {'what': 'integrate', 'rows': LONG_RUN_ROWS, 't': 0}},
    ], ode=long_model)
    long_evs = [json.loads(l) for l in out.splitlines() if l.strip().startswith('{')]
    long_stopped = [e for e in long_evs if e.get('ev') == 'job.stopped']
    long_at = long_stopped[0].get('at', {}) if long_stopped else {}
    check('W678: a run of 3e9 steps (past 2^31) plays, its armed stop reached (exit %s)' % code,
          code == 0 and len(long_stopped) == 1, '%s %s' % (err[-300:], str(long_evs[-3:])))
    check('W678: the stop keeps the armed rows, the last t being %d (row k at t = k)' % (LONG_RUN_ROWS - 1),
          long_at.get('what') == 'integrate' and long_at.get('rows') == LONG_RUN_ROWS
          and isinstance(long_at.get('t'), (int, float)) and abs(long_at['t'] - (LONG_RUN_ROWS - 1)) < 1e-6, str(long_at))
    # a run past any step count is refused before it starts, with the options and their values (every stop says why)
    huge_model = os.path.join(long_folder, 'huge.odex')
    with open(huge_model, 'w') as f:
        f.write(versioned("x'=-x\ninit x=1\noptions { integration: { method: euler, dt: 1, total_time: 1e30 } }\n"))
    p, r, snd, col, _ = launch_server(ode=huge_model)
    try:
        col(lambda e: e.get('ev') == 'done')
        snd(cmd='run.initial')
        evs, _ = col(lambda e: e.get('ev') == 'done', timeout=60 * SLOW)
        errs = [e.get('error', '') for e in evs if e.get('error')]
        check('W678: a run past any step count is refused before it starts, naming its options and values',
              any('more than a step count holds' in x and 'integration.total_time = 1e+30' in x and 'integration.dt = 1' in x for x in errs)
              and not any(e.get('ev') == 'job.stopped' for e in evs), str(errs)[:300])
    finally:
        stop_server(p, r, snd)
    # W682: a two-parameter sweep whose runs ((steps1+1) x (steps2+1), 2500100001 here) pass an int's range is refused
    # before it starts, naming its steps and the most runs a sweep takes (the product used to overflow int: it counted
    # -1794867295 runs, and the sweep ended having run none, without a word)
    sweep_model = os.path.join(long_folder, 'sweep.odex')
    with open(sweep_model, 'w') as f:
        f.write(versioned("x'=-a*x+b\ninit x=1\npar a=1,b=1\noptions { integration: { method: euler, dt: 1, total_time: 1 } }\n"))
    p, r, snd, col, _ = launch_server(ode=sweep_model)
    try:
        col(lambda e: e.get('ev') == 'done')
        snd(cmd='run.double_range', variable1='a', start1=0, end1=1, variable2='b', start2=0, end2=1,
            steps1=50000, steps2=50000, vary='independently')
        evs, _ = col(lambda e: e.get('ev') == 'done', timeout=60 * SLOW)
        errs = [e.get('error', '') for e in evs if e.get('error')]
        check('W682: a sweep of 2500100001 runs (past 2^31) is refused before it starts, naming its steps and the most runs',
              any('2500100001' in x and '16777216' in x and 'steps = 50000' in x and 'steps2 = 50000' in x for x in errs)
              and not any(e.get('ev') == 'job.stopped' for e in evs), str(errs)[:300])
        # W683: a sweep's seeds are held before its first run (a worker reads them out of order), so a sweep of
        # 50051001 runs, well inside an int but past what that costs, is refused too, and not started
        snd(cmd='run.double_range', variable1='a', start1=0, end1=1, variable2='b', start2=0, end2=1,
            steps1=50000, steps2=1000, vary='independently')
        evs, _ = col(lambda e: e.get('ev') == 'done', timeout=60 * SLOW)
        errs = [e.get('error', '') for e in evs if e.get('error')]
        check('W683: a sweep of 50051001 runs is refused before it starts, naming the most runs a sweep takes',
              any('50051001' in x and '16777216' in x for x in errs) and not any(e.get('ev') == 'job.stopped' for e in evs), str(errs)[:300])
    finally:
        stop_server(p, r, snd)

send(cmd='equilibrium.find')
evs, _ = collect(is_done)
eq = next((e for e in evs if e.get('ev') == 'equilibrium.found'), None)
check('Sing pts/Go reports an equilibrium', eq is not None and eq['type'] in ('STABLE', 'UNSTABLE', 'NEUTRAL'), str(eq))
ev = (eq or {}).get('eigenvalues') or []
check('with its eigenvalues, one [re, im] per variable, as its counts say',
      len(ev) == len(eq['values']) and sum(1 for r, i in ev if r < 0) == eq['cminus'] + eq['rminus'], str(ev))
collect(is_done)

send(cmd='window.new')
evs, _ = collect(lambda e: e.get('ev') == 'window.created', timeout=5 * SLOW)
check('Makewindow/Create opens window 2', any(e.get('ev') == 'window.created' and e.get('win') == 'graph_1' for e in evs))
collect(is_done)


def answer_asks(until, replies, timeout=20 * SLOW, sender=send, collector=collect):
    """collect up to until(ev), answering asks whose kind is in replies"""
    got = []
    while True:
        evs, e = collector(lambda e: e.get('ev') == 'ask' or until(e), timeout)
        got += evs
        if e is None or e.get('ev') != 'ask' or e['kind'] not in replies:
            return got, e
        sender(cmd='answer', id=e['id'], **replies[e['kind']](e))


pixels = lambda e: {'w': 2, 'h': 1, 'rgb': base64.b64encode(bytes([255, 0, 0, 0, 0, 255])).decode()}
menu = lambda key: (lambda e: {'key': key})
for _ in range(2):
    send(cmd='kinescope.capture')
    evs, _ = collect(lambda e:e.get('ev')== 'kinescope.film')
    collect(is_done)
check('Kinescope/Capture sends film captures', evs and evs[-1].get('count') == 2, str(evs[-1:]))
send(cmd='kinescope.export',output='frames',file='kin_0.gif')
evs, e = answer_asks(is_done, {'pixels':pixels})
check('Kinescope/Save asks for the pixels and writes GIFs, numbered from 0',
      all(os.path.exists(os.path.join(run, n)) for n in ('kin_0_0000.gif', 'kin_0_0001.gif')), str(os.listdir(run)))
send(cmd='animation.open')
evs, _ = collect(is_done)
check('the animation window opens', any(e.get('ev') == 'animation.state' and e.get('open') == 1 for e in evs) or any(e.get('ev') == 'window.created' and e.get('win') == 'animation' for e in evs), str([e for e in evs if e.get('ev') == 'window.created']))
send(cmd='window.hide', window='animation')
evs, _ = collect(is_done)
check('window.hide hides the animation window and keeps it',
      any(e.get('ev') == 'done' and e.get('status') == 'ok' and e['result'] == {'window': 'animation', 'shown': False} for e in evs), str(evs[-3:]))
send(cmd='window.list')
evs, _ = collect(is_done)
check('window.list shows the hidden animation', any({'name': 'animation', 'kind': 'animation', 'shown': False} in e.get('result', {}).get('windows', [])
      for e in evs if e.get('ev') == 'done'), str(evs[-3:]))
send(cmd='window.show', window='animation')
collect(is_done)
send(cmd='window.close', window='animation')
evs, _ = collect(is_done)
check('the animation window closes', any(e.get('ev') == 'window.destroyed' for e in evs))

send(cmd='plot.set_variables', how='array_plot', names=['V', 'W'])
evs, _ = collect(is_done)
ap = [e for e in evs if e.get('ev') == 'array_plot.shown']
check('the IC arry button opens an array plot, its color scale a ramp of 256 colors (W492)',
      ap and ap[-1]['nx'] == 2 and 'cells' not in ap[-1] and ap[-1]['colormap'] == 'jet' and len(ap[-1]['ramp']) == 256
      and ap[-1]['ramp'][0] == '#000081' and ap[-1]['ramp'][255] == '#fe2600', str(ap[-1]['ramp'][-3:]))

# docs/ui-v2.md T12: `values`, the cells' numbers before XPP maps them to a
# color, equal the browser's own numbers for the same rows and columns.
# optimize_aplot (core/graf_par.cpp) always starts at row 0 with ColSkip 1 and
# picks RowSkip so `ny` rows span the run (ndown = min(201, nrows), nskip =
# nrows // ndown, both integer division as the core computes them); the
# columns are V, W (set_variables picked them, in that order).
send(cmd='session.get_state')
evs, st = collect(is_state)
collect(is_done)
nrows = st['rows']
send(cmd='data.page', **{'from_row': 0, 'count': nrows, 'first_column': 1, 'columns': 500})
evs, br = collect(lambda e: e.get('ev') == 'data.updated')
collect(is_done)
iv, iw = br['cols'].index('V'), br['cols'].index('W')
nskip = max(1, nrows // ap[-1]['ny'])
want = []
for j in range(ap[-1]['ny']):
    row = br['data'][nskip * j]
    want += [f32(row[iv]), f32(row[iw])]
got = values({'data': ap[-1]['values']}, ap[-1].get('enc'))
check('aplot values equal the browser numbers for the same rows and columns',
      same_floats(got, want), '%s != %s' % (got[:6], want[:6]))

# the same, base64 float32, when the client last asked for it (reused from
# the "data" subscription's own "enc", core/plot_data_want_f32)
send(cmd='events.unsubscribe', events=ALL_EVENTS)
collect(is_done)
send(cmd='events.subscribe', events=[], encoding='f32')
collect(is_done)
send(cmd='array_plot.redraw')
evs, _ = collect(is_done)
ap2 = [e for e in evs if e.get('ev') == 'array_plot.shown']
check('aplot values as base64 float32 when the client asked for it',
      ap2 and ap2[-1].get('enc') == 'f32' and isinstance(ap2[-1]['values'], str)
      and same_floats(values({'data': ap2[-1]['values']}, 'f32'), got), str(ap2[-1:])[:200])
send(cmd='events.unsubscribe', events=ALL_EVENTS)
collect(is_done)

array_range=next(c for c in hello['commands'] if c['cmd']=='array_plot.range')
check('T32: array range arguments retain named booleans and tags',any(a['name']=='tag' and a['type']=='boolean' for a in array_range['arguments']),str(array_range['arguments']))

send(cmd='window.close', window='array_plot_1')
collect(is_done)
send(cmd='window.select', window='main')
evs, _ = collect(is_done)
send(cmd='session.get_state')
evs, st = collect(is_state)
collect(is_done)
view = st and st.get('view')
check('state has the view of the active window', view is not None and view['right'] > view['left'], str(view))
send(cmd='window.scroll',dx=-0.1,dy=0)
evs,_=collect(is_done)
st=last_state(evs)
check('Window/Scroll moves the view through the registry',st is not None and st['view']['xlo']<view['xlo'],str(st and st['view']))

send(cmd='autox.open')
evs, _ = collect(lambda e: e.get('ev') == 'window.created' and e.get('win') == 'diagram_1')
check('File/autoX opens the autoX window', any(e.get('ev') == 'window.created' and e.get('win') == 'diagram_1' for e in evs))
collect(is_done)
send(cmd='autox.redraw')
evs, _ = collect(is_done)
axes = [e for e in evs if e.get('ev') == 'autox.diagram' and e['op'] in ('axes', 'reset')]
check('the autoX diagram sends its axes as data', axes and axes[-1]['wid'] > 0 and axes[-1]['xlabel'], str(axes))

# autoX restart still reads a labelled solution through the registry.
send(cmd='autox.run',kind='equilibrium')
evs,_=collect(is_done,timeout=60*SLOW)
check('W517: autoX starts without a menu ask',not any(e.get('ev')== 'ask' for e in evs) and not any(e.get('error') for e in evs),str(evs)[-500:])
send(cmd='autox.grab',label=1)
evs,_=collect(is_done)
check('autoX: a labelled solution is grabbed by name',not any(e.get('error') for e in evs),str(evs)[-300:])
send(cmd='autox.run',kind='equilibrium',label=1)
evs,_=collect(is_done,timeout=60*SLOW)
check('autoX: restarting from a labelled solution stays clean',not any(e.get('error') for e in evs),str(evs)[-500:])

# Live plotting (docs/protocol.md "The plot as data"): while an integration
# runs, a subscribed client gets the rows as they are stored, in "append"
# series events, then the full series. tools/models/live.odex stores 20 001
# rows in about a second, long enough for several appends.
LIVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'live.odex')


def live_run(send, collect, command=None):
    """integrate (run.initial, or the `command` given, as Continue) and return the series events of the command"""
    send(**(command or {'cmd': 'run.initial'}))
    evs, _ = collect(is_done, timeout=120 * SLOW)
    return [e for e in evs if e.get('ev') == 'plot.series']


def check_appends(what, ser, first_from, enc=None):
    """appends, then the end (docs/protocol.md "Live runs"); returns the whole
    series the client then holds (SeriesMirror), its columns as floats"""
    apps = [e for e in ser if e.get('op') == 'append']
    ends = [e for e in ser if e.get('op') == 'end']
    check('%s: several appends before the end' % what, len(apps) >= 3, '%d appends' % len(apps))
    check('%s: one end, nothing after it, and no full series' % what,
          len(ends) == 1 and ser and ser[-1] is ends[0] and len(apps) + 1 == len(ser),
          str([(e.get('op'), e.get('rows')) for e in ser])[:300])
    if not apps or not ends:
        return None
    froms = [e['from'] for e in apps]
    contiguous = froms[0] == first_from and all(apps[i]['from'] == apps[i - 1]['rows'] for i in range(1, len(apps)))
    sizes = all(len(values(c, enc)) == e['rows'] - e['from'] for e in apps for c in e['columns'])
    check('%s: the appends go from row %d on, contiguous' % (what, first_from), contiguous and sizes,
          str([(e['from'], e['rows']) for e in apps])[:300])
    check('%s: in the encoding asked for' % what, all(e.get('enc') == enc for e in apps),
          str([e.get('enc') for e in apps]))
    held = ends[0].get('held')
    check('%s: the end has the rows the appends gave, and the data version' % what,
          held is not None and ends[0]['rows'] == apps[-1]['rows'] == held['rows'] and isinstance(ends[0].get('version'), int)
          and all(len(c['data']) == held['rows'] for c in held['columns']), str(ends[0]))
    return {c['col']: c['data'] for c in held['columns']} if held else None


def check_live_series():
    proc3, run3, send3, collect3, _ = launch_server(ode=LIVE)
    try:
        collect3(is_done)
        send3(cmd='events.subscribe', events=['plot.series'])
        collect3(is_done)
        ser = live_run(send3, collect3)
        final = check_appends('live run', ser, 0)
        full = whole_series(ser)
        if full:
            check('live run: the whole series (appends, end) has the 20 001 rows of output.dat',
                  full[0]['rows'] == 20001 and series_matches_output_dat(full[0], LIVE) is None,
                  str(full[0]['rows']) + ' ' + str(series_matches_output_dat(full[0], LIVE)))
        ser = live_run(send3, collect3)
        again = check_appends('run again', ser, 0)
        check('run again: the same numbers', final is not None and again is not None
              and all(same_floats(final[c], again[c]) for c in final))
        ser = live_run(send3, collect3, command={'cmd': 'run.continue', 'until': 2000})
        more = check_appends('Continue', ser, 20001)
        check('Continue: the rows before it are kept', more is not None and final is not None
              and all(same_floats(more[c][:20001], final[c]) for c in final))

        send3(cmd='events.subscribe', events=['plot.series'], encoding='f32')
        evs, _ = collect3(is_done)
        now = [e for e in evs if e.get('ev') == 'plot.series']
        check('enc f32: the series comes at once, base64 in each column',
              len(now) == 1 and now[0].get('enc') == 'f32' and all(isinstance(c['data'], str) for c in now[0]['columns']),
              str(now)[:200])
        if now and more is not None:
            check('enc f32: the decoded columns equal the JSON ones',
                  all(same_floats(values(c, 'f32'), more[c['col']]) for c in now[0]['columns']))
        ser = live_run(send3, collect3)
        dec = check_appends('enc f32 run', ser, 0, 'f32')
        check('enc f32 run: the decoded numbers equal the JSON run\'s', dec is not None and final is not None
              and all(same_floats(dec[c], final[c]) for c in final))

        send3(cmd='events.unsubscribe', events=ALL_EVENTS)
        collect3(is_done)
        ser = live_run(send3, collect3)
        check('a client not subscribed gets no series, appended or full', ser == [], str(ser)[:200])
    finally:
        send3(cmd='session.quit', save=False)
        try:
            proc3.wait(timeout=5 * SLOW)
        except subprocess.TimeoutExpired:
            proc3.kill()
        shutil.rmtree(run3, ignore_errors=True)


check_live_series()


def check_split_live_series():
    """W720: in a split view a run's rows go live to the shown graph of each group, not only the active one (docs/protocol.md "Live runs")"""
    proc3, run3, send3, collect3, _ = launch_server(ode=LIVE)
    try:
        collect3(is_done)
        send3(cmd='events.subscribe', events=['plot.series'])
        collect3(is_done)
        send3(cmd='window.new', name='beside'); collect3(is_done)
        send3(cmd='window.split', window='beside', direction='right'); collect3(is_done)
        send3(cmd='window.select', window='main'); collect3(is_done)
        ser = live_run(send3, collect3)
        for name in ('main', 'beside'):
            mine = [e for e in ser if e.get('win') == name]
            check('W720: the split\'s %s group\'s graph gets live appends and its end' % ('first' if name == 'main' else 'second'),
                  len([e for e in mine if e.get('op') == 'append']) >= 3 and [e for e in mine if e.get('op') == 'end'] and not [e for e in mine if e.get('op') not in ('append', 'end')],
                  str([(e.get('op'), e.get('rows')) for e in mine])[:300])
    finally:
        send3(cmd='session.quit', save=False)
        try:
            proc3.wait(timeout=5 * SLOW)
        except subprocess.TimeoutExpired:
            proc3.kill()
        shutil.rmtree(run3, ignore_errors=True)


check_split_live_series()


# Answers in data coordinates (docs/protocol.md "Asks"): a mouse, rubber or
# drag ask also takes xd,yd (xd2,yd2), which the core turns into the pixels
# of its window that map to them. Two fresh servers zoom by the same box,
# one answered in pixels, the other in the data coordinates of those pixels
# (state.view's mapping): the views must be the same.
def zoomed_view(answer_of):
    """a fresh lecar server's view after Window/Zoom answered with answer_of(view), and the server's session"""
    p, r, snd, col, _ = launch_server()
    col(is_done)
    snd(cmd='session.get_state')
    evs, st = col(is_state)
    col(is_done)
    view = st['view']
    answer = answer_of(view)
    if 'xd' in answer:
        x, y, x2, y2 = (answer[k] for k in ('xd', 'yd', 'xd2', 'yd2'))
    else:
        x, y = pixel_to_data(view, answer['x'], answer['y'])
        x2, y2 = pixel_to_data(view, answer['x2'], answer['y2'])
    snd(cmd='window.set_bounds', x_min=min(x,x2), x_max=max(x,x2), y_min=min(y,y2), y_max=max(y,y2))
    evs, _ = col(is_done)
    ok = not any('error' in e for e in evs)
    st = last_state(evs)
    return ok, view, st and st['view'], (p, r, snd, col)


def pixel_to_data(v, i, j):
    return (v['xlo'] + (v['xhi'] - v['xlo']) * (i - v['left']) / (v['right'] - v['left']),
            v['ylo'] + (v['yhi'] - v['ylo']) * (j - v['bottom']) / (v['top'] - v['bottom']))


def check_stable_navigation():
    server=Server(args.server,args.ode)
    try:
        server.collect(is_done)
        for command in [dict(cmd='key',key='Ctrl+R'),dict(cmd='key',menu='main',item='undo'),dict(cmd='key',win='autox',key='r')]:
            server.send(**command);evs,_=server.collect(is_done)
            check('W517: obsolete key layer is refused with one placed error',len([e for e in evs if e.get('error')])==1 and not any(e.get('ev')== 'ask' for e in evs),str(evs)[-300:])
    finally:server.close()


check_stable_navigation()


def check_continue():
    """W213: one Continue: `continue` takes a duration or an end time, rounds the end up to the output
    grid (Dt times Store every N steps), stores at that stride, and the old `C` prompt is gone"""
    p, r, snd, col, _ = launch_server()

    def command(**cmd):
        snd(**cmd)
        evs, _ = col(is_done)
        return evs, next((e for e in reversed(evs) if e.get('ev') == 'session.state'), {})
    try:
        col(is_done)
        snd(cmd='run.initial')
        col(is_done)
        _, st = command(cmd='session.get_state')
        t0, rows0 = st['time'], st['rows']
        evs, st = command(cmd='run.continue', extra=1)
        check('W213: continue extra appends a Dt grid of rows from the core time',
              abs(st['time'] - (t0 + 1)) < 1e-8 and st['rows'] == rows0 + 20 and not any(e.get('ev') == 'ask' for e in evs), str(st.get('time')))
        t1, rows1 = st['time'], st['rows']
        evs, st = command(cmd='run.continue', until=t1 + .02)
        check('W213: continue until off the grid is rounded up to the next Dt and the state reports the end',
              abs(st['time'] - (t1 + .05)) < 1e-8 and st['rows'] == rows1 + 1, str(st.get('time')))
        t2, rows2 = st['time'], st['rows']
        evs, _ = command(cmd='run.configure', store_every=3)
        evs, st = command(cmd='run.continue', extra=1)
        check('W213: with Store every 3 the end is rounded up to the output grid (7 groups of 3 Dt) and every third row is stored',
              abs(st['time'] - (t2 + 1.05)) < 1e-8 and st['rows'] == rows2 + 7, '%s %s' % (st.get('time'), st.get('rows')))
        t3, rows3 = st['time'], st['rows']
        evs, st = command(cmd='run.continue', until=t3 + .2)
        check('W213: continue until at that stride ends on an output grid point',
              abs(st['time'] - (t3 + .3)) < 1e-8 and st['rows'] == rows3 + 2, '%s %s' % (st.get('time'), st.get('rows')))
        t4, rows4 = st['time'], st['rows']
        evs, st = command(cmd='run.continue')
        check('W213: run.continue with no value asks nothing (the legacy prompt is gone) and continues for another Total',
              not any(e.get('ev') == 'ask' for e in evs) and abs(st['time'] - (t4 + 30)) < 1e-8 and st['rows'] == rows4 + 200, '%s %s' % (st.get('time'), st.get('rows')))
        t5 = st['time']
        for bad in (dict(extra=1, until=t5 + 1), dict(extra='1'), dict(until=t5 - 1), dict(extra=0)):
            evs, st = command(cmd='run.continue', **bad)
            check('W213: continue %r is an error and changes nothing' % (bad,),
                  any(e.get('ev') in ('session.message', 'done') and e.get('error') for e in evs) and st.get('time') == t5, str(evs[-3:]))
    finally:
        stop_server(p, r, snd)


check_continue()


def box_of(v):
    """a box from 20% to 60% of the window across and 30% to 80% down, in whole pixels"""
    w, h = v['right'] - v['left'], v['bottom'] - v['top']
    return (v['left'] + int(0.2 * w), v['top'] + int(0.3 * h), v['left'] + int(0.6 * w), v['top'] + int(0.8 * h))


def check_data_coordinates():
    ok1, v1, by_pixels, s1 = zoomed_view(lambda v: dict(zip(('x', 'y', 'x2', 'y2'), box_of(v))))
    stop_server(*s1[:3])

    def data_box(v):
        i1, j1, i2, j2 = box_of(v)
        (xd, yd), (xd2, yd2) = pixel_to_data(v, i1, j1), pixel_to_data(v, i2, j2)
        return {'xd': xd, 'yd': yd, 'xd2': xd2, 'yd2': yd2}
    ok2, v2, by_data, s2 = zoomed_view(data_box)
    p, r, snd, col = s2
    try:
        check('Window/Zoom asks for a box (rubber)', ok1 and ok2)
        keys = ('xlo', 'xhi', 'ylo', 'yhi')
        check('a box answered in data coordinates zooms as the same box in pixels',
              by_pixels is not None and by_data is not None and v1 == v2
              and all(by_pixels[k] == by_data[k] for k in keys) and by_data['xhi'] - by_data['xlo'] < v2['xhi'] - v2['xlo'],
              '%s vs %s' % (by_pixels, by_data))
        want = data_box(v2)
        px = (v2['xhi'] - v2['xlo']) / (v2['right'] - v2['left'])
        py = (v2['yhi'] - v2['ylo']) / (v2['bottom'] - v2['top'])
        got = by_data or {}
        check('the zoomed view is the box asked for, within a pixel',
              by_data is not None and abs(min(got['xlo'], got['xhi']) - min(want['xd'], want['xd2'])) <= px
              and abs(max(got['xlo'], got['xhi']) - max(want['xd'], want['xd2'])) <= px
              and abs(min(got['ylo'], got['yhi']) - min(want['yd'], want['yd2'])) <= py
              and abs(max(got['ylo'], got['yhi']) - max(want['yd'], want['yd2'])) <= py, '%s vs %s' % (got, want))
        # run.from_point in data coordinates: the ICs are that point
        if by_data:
            v = by_data
            xd, yd = v['xlo'] + 0.3 * (v['xhi'] - v['xlo']), v['ylo'] + 0.6 * (v['yhi'] - v['ylo'])
            snd(cmd='run.from_point', coordinates={'V': xd, 'W': yd})
            evs, _ = col(is_done, timeout=30 * SLOW)
            st = last_state(evs)
            ics = dict(st['ics']) if st else {}
            pxm = abs(v['xhi'] - v['xlo']) / (v['right'] - v['left'])
            pym = abs(v['yhi'] - v['ylo']) / (v['bottom'] - v['top'])
            check('run.from_point in data coordinates starts from that point, within a pixel',
                  abs(ics.get('V', 1e9) - xd) <= pxm
                  and abs(ics.get('W', 1e9) - yd) <= pym, '%s vs %s' % (ics, (xd, yd)))
    finally:
        stop_server(p, r, snd)


check_data_coordinates()


# Plot windows as data (docs/protocol.md "The plot as data", docs/ui-v2.md
# T6): "plots" lists every window and the active one; "series" comes per
# window, each with its win, when that window's data or curves changed;
# appends only for the active window. live.odex runs long enough for appends.
def check_plot_windows():
    proc4, run4, send4, collect4, _ = launch_server(ode=LIVE)


    def after(cmd):
        send4(**cmd)
        return collect4(is_done, timeout=30 * SLOW)[0]

    plots = lambda evs: [e for e in evs if e.get('ev') == 'plot.shown']
    full = whole_series
    wins = lambda p: [w['win'] for w in p['windows']]
    try:
        evs, _ = collect4(is_done)
        hello4 = next((e for e in evs if e.get('ev') == 'hello'), {})
        check('hello lists the plots feature', 'plot.shown' in hello4.get('features', []), str(hello4.get('features')))
        evs = after({'cmd': 'events.subscribe', 'events': ['plot.series', 'plot.shown']})
        pl = plots(evs)
        w1 = pl[0]['windows'][0] if pl and pl[0]['windows'] else {}
        check('plots at once: window 1, active, its title, axes and curves',
              len(pl) == 1 and pl[0]['active'] == 'main' and wins(pl[0]) == ['main'] and w1.get('title') == 'main'
              and w1.get('three') == 0 and w1.get('xlo') == -0.6 and w1.get('yhi') == 1.2
              and w1.get('curves') and w1['curves'][0]['x'] == 1 and 'theta' in w1 and 'zmax' in w1.get('box', {}),
              str(pl)[:400])
        check('plots comes before the series', evs.index(pl[0]) < [e.get('ev') for e in evs].index('plot.series') if pl and full(evs) else False)
        after({'cmd': 'run.initial'})
        evs = after({'cmd':'window.new'})
        pl, ser = plots(evs), full(evs)
        check('Makewindow/Create: plots has windows 1 and 2, 2 active',
              len(pl) == 1 and wins(pl[0]) == ['main', 'graph_1'] and pl[0]['active'] == 'graph_1', str(pl)[:300])
        check('the new window gets its own series, with the data', [e['win'] for e in ser] == ['graph_1']
              and ser[0]['rows'] == 20001, str([(e['win'], e['rows']) for e in ser]))
        evs = after({'cmd':'plot.variable_vs_time','variable':'V'})
        pl, ser = plots(evs), full(evs)
        cur = {w['win']: (w['curves'][0]['x'], w['curves'][0]['y']) for w in pl[0]['windows']} if pl else {}
        check('Xi vs t in window 2: its curves change, window 1 keeps its own',
              cur == {'main': (1, 2), 'graph_1': (0, 1)} and [w['title'] for w in pl[0]['windows']] == ['main', 'graph_1'],
              str(pl)[:400])
        check('... and only window 2 gets a new series', [e['win'] for e in ser] == ['graph_1']
              and [c['name'] for c in ser[0]['columns']] == ['T', 'V'], str([(e['win'], e['rows']) for e in ser]))
        evs = after({'cmd': 'window.select', 'window': 'main'})
        pl = plots(evs)
        check('selecting window 1 (click) makes it active in plots, and sends no series',
              len(pl) == 1 and pl[0]['active'] == 'main' and not full(evs), str(pl)[:200])
        evs = after({'cmd': 'run.initial'})
        ser = [e for e in evs if e.get('ev') == 'plot.series']
        apps = [e for e in ser if e.get('op') == 'append']
        check('a run appends to the active window only', len(apps) >= 3 and all(e['win'] == 'main' for e in apps),
              str([(e['win'], e.get('op')) for e in ser])[:300])
        check('... and ends with the whole series of each window, the active one first (its end, then the full series of window 2)',
              [e['win'] for e in full(evs)] == ['main', 'graph_1'] and all(e['rows'] == 20001 for e in full(evs)),
              str([(e['win'], e['rows']) for e in full(evs)]))
        after({'cmd': 'window.select', 'window': 'graph_1'})
        evs = after({'cmd':'window.close'})
        pl = plots(evs)
        check('Makewindow/Destroy of window 2: plots has window 1 only, active',
              len(pl) == 1 and wins(pl[0]) == ['main'] and pl[0]['active'] == 'main' and not full(evs), str(pl)[:300])
        after({'cmd':'window.new'})
        evs = after({'cmd':'window.new'})
        check('two more windows', plots(evs) and wins(plots(evs)[0]) == ['main', 'graph_1', 'graph_2'], str(plots(evs))[:200])
        evs = after({'cmd':'window.close_extra'})
        pl = plots(evs)
        check('Makewindow/Kill all leaves window 1', len(pl) == 1 and wins(pl[0]) == ['main'] and pl[0]['active'] == 'main',
              str(pl)[:300])
        evs = after({'cmd':'window.new'})
        check('a window made again gets its series again', [e['win'] for e in full(evs)] == ['graph_1'],
              str([(e['win'], e['rows']) for e in full(evs)]))
        evs = after({'cmd': 'window.redraw'})
        check('a redraw sends neither plots nor series', not plots(evs) and not full(evs))
        after({'cmd': 'events.unsubscribe', 'events': ['plot.shown']})
        evs = after({'cmd': 'events.subscribe', 'events': ['plot.series']})
        check('without plots in the list: series only', not plots(evs) and [e['win'] for e in full(evs)] == ['graph_1', 'main'],
              str([(e['ev'], e.get('win')) for e in evs if e.get('ev') in ('plot.shown', 'plot.series')]))
    finally:
        stop_server(proc4, run4, send4)


check_plot_windows()


def check_model_plot_windows():
    """W619 (W348): a model opens one graph, its curves in it, in every mode; XPPAUT's several starting graphs
    (multiwin, simplot, xlo2 ...) import with one warning and leave the run's data as it was."""
    model = os.path.join('tools', 'models', 'curves3.odex')
    proc, run, send, collect, _ = launch_server(ode=model)
    try:
        collect(is_done)
        send(cmd='events.subscribe', events=['plot.shown', 'plot.series'])
        events, _ = collect(is_done)
        plots = next((e for e in events if e.get('ev') == 'plot.shown'), {})
        windows = plots.get('windows', [])
        check('W619: a model opens one graph, with its three curves in it',
              [w['win'] for w in windows] == ['main'] and plots.get('active') == 'main' and len(windows[0]['curves']) == 3
              and [(c['x'], c['y']) for c in windows[0]['curves']] == [(1, 2), (2, 1), (0, 2)], str(plots)[:400])
        send(cmd='run.initial')
        events, _ = collect(is_done)
        series = whole_series(events)
        check('W619: the one graph carries the unchanged silent trajectory', len(series) == 1
              and series_matches_output_dat(series[0], model) is None, str([s['win'] for s in series]))
    finally:
        stop_server(proc, run, send)
    # W322: a session reopens exactly the graphs it saved, three or one, with their curves
    keep = tempfile.mkdtemp(prefix='xppgraphs')
    try:
        for count in (3, 1):
            proc, run, send, collect, _ = launch_server(ode=model)
            try:
                collect(is_done)
                for _ in range(count - 1):
                    send(cmd='window.new')
                    collect(is_done)
                send(cmd='session.save_as', file='graphs%d' % count, data=False)
                collect(is_done)
                shutil.copy(os.path.join(run, 'graphs%d.snapx' % count), keep)
            finally:
                stop_server(proc, run, send)
            proc, run, send, collect, _ = launch_server(ode=model)
            try:
                collect(is_done)
                shutil.copy(os.path.join(keep, 'graphs%d.snapx' % count), run)
                send(cmd='session.open_model', file='graphs%d.snapx' % count)
                while True:
                    _, e = collect(lambda e: e.get('ev') in ('ask', 'done'), timeout=20 * SLOW)
                    if e is None or e['ev'] == 'done':
                        break
                    send(cmd='answer', id=e['id'], key='d' if e.get('keys') == 'sd' else 'g')
                send(cmd='events.subscribe', events=['plot.shown'])
                events, _ = collect(is_done)
                plots = next((e for e in reversed(events) if e.get('ev') == 'plot.shown'), {})
                windows = plots.get('windows', [])
                check('W322: a session that saved %d graph%s reopens exactly %d, each with its three curves' % (count, 's' * (count > 1), count),
                      [w['win'] for w in windows] == ['main'] + ['graph_%d' % k for k in range(1, count)] and all(len(w['curves']) == 3 for w in windows),
                      str(plots)[:400])
            finally:
                stop_server(proc, run, send)
    finally:
        shutil.rmtree(keep, ignore_errors=True)
    with tempfile.TemporaryDirectory(prefix='xppmultiwin') as run:
        body = "x'=-x\ny'=-2*y\ninit x=1,y=2\n@ total=1,dt=.1,meth=rk4%s\ndone\n"
        several = ',multiwin=1,simplot=1,nplot=3,xp=x,yp=y,xp2=y,yp2=x,xlo2=-2,xhi2=3,ylo2=-4,yhi2=5,xp3=t,yp3=y,xlo3=0,xhi3=1'
        outputs = []
        for name, extra in (('several', several), ('one', '')):
            with open(os.path.join(run, name + '.ode'), 'w', encoding='utf-8') as source:
                source.write(body % extra)
            converted = subprocess.run([os.path.abspath(args.server), '--convert', name + '.ode'], cwd=run,
                                       capture_output=True, text=True, timeout=60 * SLOW)
            with open(os.path.join(run, name + '.odex'), encoding='utf-8') as source:
                text = source.read()
            if extra:
                check('W619: several starting graphs import with one warning that curves 2 to N join main',
                      converted.returncode == 0 and converted.stderr.count('xppautX opens one graph') == 1
                      and 'curves: [ { x: x, y: y }, { x: y, y: x }, { x: t, y: y } ]' in text, converted.stderr + text)
            result = subprocess.run([os.path.abspath(args.server), name + '.odex', '--silent'], cwd=run,
                                    capture_output=True, text=True, timeout=60 * SLOW)
            check('W619: silent model runs / ' + name, result.returncode == 0, result.stderr)
            with open(os.path.join(run, 'output.dat'), 'rb') as data:
                outputs.append(data.read())
        check('W619: the several-graphs model writes the same output.dat as the one-graph model', outputs[0] == outputs[1])


check_model_plot_windows()


def check_after_run_stochastic():
    """W619: `output: { after_run }` of mean_of_runs or variance_of_runs runs the sweep as a stochastic compute and writes the
    mean or the variance of its runs; XPPAUT's stoch=1/2 import as those words, and the spectra's names are the protocol's."""
    runs = 50
    model = ("version 4\nwiener n\npar dummy = 0\nx' = dummy*0\naux nsamp = normal(0, 1)\noptions {\n"
             "  integration: { total_time: 10, dt: 1, method: euler, seed: 7 },\n"
             "  sweep: { variable: dummy, steps: %d, low: 0, high: 0 },\n  output: { after_run: %%s },\n}\n" % (runs - 1))
    with tempfile.TemporaryDirectory(prefix='xppafterrun') as run:
        for word, centre, tolerance in (('mean_of_runs', 0.0, 4 / math.sqrt(runs)), ('variance_of_runs', 1.0, 4 * math.sqrt(2 / runs))):
            with open(os.path.join(run, word + '.odex'), 'w', encoding='utf-8') as source:
                source.write(model % word)
            result = subprocess.run([os.path.abspath(args.server), word + '.odex', '--silent'], cwd=run,
                                    capture_output=True, text=True, timeout=60 * SLOW)
            rows = []
            if os.path.isfile(os.path.join(run, 'output.dat')):
                with open(os.path.join(run, 'output.dat'), encoding='utf-8') as data:
                    rows = [list(map(float, line.split())) for line in data]
                os.remove(os.path.join(run, 'output.dat'))
            check('W619: after_run %s writes that statistic of the %d runs, one row for each time' % (word, runs),
                  result.returncode == 0 and len(rows) == 11 and all(abs(r[2] - centre) < tolerance for r in rows), result.stderr + str(rows[:3]))
        with open(os.path.join(run, 'both.ode'), 'w', encoding='utf-8') as source:
            source.write("wiener n\npar dummy=0\nx'=dummy*0\n@ total=10,dt=1,meth=euler,stoch=2,postprocess=1\ndone\n")
        converted = subprocess.run([os.path.abspath(args.server), '--convert', 'both.ode'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
        with open(os.path.join(run, 'both.odex'), encoding='utf-8') as source:
            text = source.read()
        check('W619: stoch=2 imports as after_run variance_of_runs, with a warning when postprocess is also set',
              converted.returncode == 0 and 'after_run: variance_of_runs' in text and 'the stoch one, variance_of_runs, is imported, not histogram' in converted.stderr,
              converted.stderr + text)


check_after_run_stochastic()


def check_import_only_options():
    """W619: XPPAUT options that a .odex has no key for: autoeval is each formula table's own auto_evaluate, quiet and logfile
    (the log is the user's) are dropped with a warning each, maxstor is ignored; a table's auto_evaluate is true or false."""
    with tempfile.TemporaryDirectory(prefix='xppimportonly') as run:
        with open(os.path.join(run, 'ae.ode'), 'w', encoding='utf-8') as source:
            source.write("par a=1\ntable w % 5 0 4 sin(a*t)\ntable v % 5 0 4 cos(a*t)\nx'=w(t)+v(t)\n"
                         "@ total=1,dt=.1,autoeval=0,quiet=1,logfile=zz.log,maxstor=100\ndone\n")
        converted = subprocess.run([os.path.abspath(args.server), '--convert', 'ae.ode'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
        with open(os.path.join(run, 'ae.odex'), encoding='utf-8') as source:
            text = source.read()
        check('W619: autoeval=0 is auto_evaluate=false on each formula table, quiet and logfile each warn once, maxstor says nothing',
              converted.returncode == 0 and 'table w sin(a*t), n=5, lo=0, hi=4, auto_evaluate=false' in text
              and 'table v cos(a*t), n=5, lo=0, hi=4, auto_evaluate=false' in text
              and converted.stderr.count('@ quiet=1') == 1 and converted.stderr.count('@ logfile=zz.log') == 1 and 'maxstor' not in converted.stderr
              and 'auto_evaluate' not in text.split('options', 1)[-1], converted.stderr + text)
        with open(os.path.join(run, 'bad.odex'), 'w', encoding='utf-8') as source:
            source.write("version 4\ntable w sin(t), n=5, lo=0, hi=4, auto_evaluate=maybe\nx' = w(t)\n")
        refused = subprocess.run([os.path.abspath(args.server), 'bad.odex', '--check'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
        check('W619: a table\'s auto_evaluate is true or false, refused at its line', 'auto_evaluate is true or false' in refused.stdout + refused.stderr
              and '"line":2' in refused.stdout.replace(' ', ''), refused.stdout + refused.stderr)
        with open(os.path.join(run, 'log.odex'), 'w', encoding='utf-8') as source:
            source.write("version 4\nx' = 1\noptions { output: { log_file: \"x.log\" } }\n")
        moved = subprocess.run([os.path.abspath(args.server), 'log.odex', '--check'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
        check('W619: log_file is no key of a model (the settings hold it)', 'log_file' in moved.stdout + moved.stderr and moved.returncode != 0, moved.stdout + moved.stderr)


check_import_only_options()


def check_buttons():
    """W663: a button is a quoted label and a registry command; XPPAUT's name:keys is read on import only and converted; a bad button is
    an error at its line, nothing applied; there is no limit on how many a model has."""
    with tempfile.TemporaryDirectory(prefix='xppbuttons') as run:
        with open(os.path.join(run, 'b.ode'), 'w', encoding='utf-8') as source:
            source.write("x'=-x\n@ total=1,dt=.1,but=Go:ig,but=Auto:fa,but=Again:ig,but=Mouse:im,but=Nokeys:zz\ndone\n")
        converted = subprocess.run([os.path.abspath(args.server), '--convert', 'b.ode'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
        with open(os.path.join(run, 'b.odex'), encoding='utf-8') as source:
            text = source.read()
        check('W663: --convert turns but=name:keys into the command those keys ran, one button for a command, and says what it drops',
              converted.returncode == 0 and 'buttons: [ { label: "Go", command: run.initial }, { label: "Auto", command: autox.open } ]' in text
              and '@ but=Mouse:im' in converted.stderr and '@ but=Nokeys:zz' in converted.stderr, converted.stderr + text)
        # W662 review: a dropped BUT is warned at its own @ line, not the last option line of the .ode (the BUT line is not last here)
        with open(os.path.join(run, 'order.ode'), 'w', encoding='utf-8') as source:
            source.write("x'=-x\n@ but=Mouse:im\n@ total=1,dt=.1\ndone\n")
        ordered = subprocess.run([os.path.abspath(args.server), '--convert', 'order.ode'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
        check('W662 review: a dropped @ but= is warned at its own line (order.ode:2), not at the last option line',
              ordered.returncode == 0 and 'order.ode:2: @ but=Mouse:im' in ordered.stderr and 'order.ode:3: @ but' not in ordered.stderr, ordered.stderr)
        many = ', '.join('{ label: "b%d", command: run.initial }' % k if k == 0 else '{ label: "b%d", command: run.last }' % k for k in range(1, 30))
        for name, buttons, line, why in (
                ('nocommand', '[ { label: "A", command: nosuch.command } ]', 3, 'nosuch.command'),
                ('nolabel', '[ { label: "", command: run.initial } ]', 3, 'label'),
                ('twice', '[ { label: "A", command: run.initial }, { label: "A", command: run.last } ]', 3, 'two buttons are labelled'),
                ('letters', '"AUTO:fa"', 3, 'list of buttons')):
            with open(os.path.join(run, name + '.odex'), 'w', encoding='utf-8') as source:
                source.write("version 4\nx' = -x\noptions { interface: { buttons: %s } }\n" % buttons)
            refused = subprocess.run([os.path.abspath(args.server), name + '.odex', '--check'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
            check('W663: a bad button (%s) is refused at its line, naming it' % name,
                  why in refused.stdout + refused.stderr and refused.returncode != 0 and '"line":%d' % line in refused.stdout.replace(' ', ''), refused.stdout + refused.stderr)
        with open(os.path.join(run, 'many.odex'), 'w', encoding='utf-8') as source:
            source.write("version 4\nx' = -x\noptions { interface: { buttons: [ { label: \"Go\", command: run.initial }, %s ] } }\n" % many.replace('b0', 'Go0'))
        accepted = subprocess.run([os.path.abspath(args.server), 'many.odex', '--check'], cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
        check('W663: thirty buttons are no limit', accepted.returncode == 0, accepted.stdout + accepted.stderr)


check_buttons()


check_options_panels()


# The values panel and the run history of web2 (GitHub #18, #117): hello's
# defaults, state's now, a batched set (never a run of its own: the `rerun`
# flag is gone from set/slide/default and ignored if sent), the ICs from
# where the last run ended, the state at the start of a run, the series
# version, and the erase/redraw events of the Erase and Redraw commands only.
def check_param_set_cancel():
    """W101: a cancelled Param set menu is silent; Save of an edited parameter
    writes the file with no error"""
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        snd(cmd='value.set_parameters', values={'iapp': 0.3})
        col(is_done)
        snd(cmd='set.apply',scope='all')
        evs,_=col(is_done)
        check('W517: an incomplete set form applies nothing',len([e for e in evs if e.get('error')])==1 and dict(last_state(evs)['pars'])['iapp']==0.3,str(evs)[-300:])
    finally:
        stop_server(p, r, snd)



check_param_set_cancel()


def answer_scope(col, snd):
    """Apply set asks its scope after the set: the first item, all (docs/protocol.md "Apply set");
    the events up to the command's done"""
    evs, ask = col(lambda e: e.get('ev') == 'ask')
    check('Apply set asks the scope after the set, all first',
          ask is not None and ask['kind'] == 'choice' and ask['name'] == 'set_scope' and ask['choices'][0].endswith('all'), str(ask))
    if ask:
        snd(cmd='answer', id=ask['id'], key='a')
    more, _ = col(is_done)
    return evs + more


def check_param_set_list():
    """Named sets stay reachable past the old letter and fixed-count limits."""
    with tempfile.TemporaryDirectory(prefix='w229sets') as folder:
        for count,selected in [(30,29),(30,3),(500,500)]:
            model=os.path.join(folder,'sets.ode')
            with open(model,'w') as f:f.write("par a=0\ninit x=0\nx'=-x\n"+''.join(f'set s{i} {{a={i}}}\n' for i in range(1,count+1))+'done\n')
            server=Server(args.server,model)
            try:
                server.collect(is_done)
                server.send(cmd='set.apply',name=f's{selected}',scope='all')
                evs,_=server.collect(is_done)
                check(f'W229: set s{selected} of {count} is reachable by name',dict(last_state(evs)['pars'])['a']==selected and not any(e.get('error') for e in evs),str(evs)[-300:])
            finally:server.close()


check_param_set_list()


def check_values_protocol():
    pv, rv, sndv, colv, _ = launch_server()

    def after(**cmd):
        sndv(**cmd)
        return colv(is_done, timeout=30 * SLOW)[0]


    full = whole_series
    pics = lambda evs: [(e['ev'], e['win']) for e in evs if e.get('ev') in ('plot.cleared', 'plot.redrawn')]
    par = lambda st, n: next(v for k, v in st['pars'] if k.lower() == n)
    ic = lambda st, n: next(v for k, v in st['ics'] if k.lower() == n)
    try:
        evs, _ = colv(is_done)
        hv = next((e for e in evs if e.get('ev') == 'hello'), {})
        st0 = last_state(evs)
        d = hv.get('defaults', {})
        check('hello: defaults, one per parameter and IC, equal to the values as loaded',
              st0 and len(d.get('pars', [])) == len(st0['pars']) and len(d.get('ics', [])) == len(st0['ics'])
              and d['pars'] == [v for _, v in st0['pars']] and d['ics'] == [v for _, v in st0['ics']], str(d)[:200])
        check('state: no now before any run', st0 and 'now' not in st0, str(st0)[:200])
        after(cmd='events.subscribe', events=['plot.series'])
        evs = after(cmd='run.initial')
        st, ser = last_state(evs), full(evs)
        cols = {c['col']: c['data'] for c in ser[-1]['columns']} if ser else {}
        check('a run: the full series carries the data version',
              ser and isinstance(ser[-1].get('version'), int), str(ser and {k: v for k, v in ser[-1].items() if k != 'columns'})[:200])
        check('state: now is where the run ended (the last stored row)',
              st and len(st.get('now', [])) == len(st['ics']) and ser
              and all(abs(st['now'][i] - cols[i + 1][-1]) < 1e-6 for i in range(len(st['ics'])) if i + 1 in cols),
              str(st and st.get('now')))
        v0 = ser[-1]['version'] if ser else None

        # W69: the value commands never run anything themselves:
        # the values panel holds edits pending and sends them
        # right before the next command that computes.
        evs = after(cmd='value.set_parameters', values={'iapp': 0.1})
        evs += after(cmd='initial_conditions.set', values={'v': -0.2})
        st = last_state(evs)
        check('value.set_parameters and initial_conditions.set: both set, no run (W69)',
              st and abs(par(st, 'iapp') - 0.1) < 1e-12 and abs(ic(st, 'v') + 0.2) < 1e-12 and not full(evs),
              str(st and st['pars'][:3]))
        check('value.set_parameters sends no erase event', not pics(evs), str(pics(evs)))
        evs = after(cmd='run.initial')
        st, ser = last_state(evs), full(evs)
        v_col = ser[-1]['columns'][[c['col'] for c in ser[-1]['columns']].index(1)]['data'] if ser else []
        check('a later Go runs with the values the set left (no rerun needed)',
              st and abs(par(st, 'iapp') - 0.1) < 1e-12 and len(ser) == 1
              and ser[0]['rows'] == 601 and v_col and abs(v_col[0] - f32(-0.2)) < 1e-9 and ser[0]['version'] != v0,
              str(st and st['pars'][:3]) + str([(s['rows'], s.get('version')) for s in ser]))
        evs = after(cmd='value.set_by_formula', name='iapp', formula='nosuch+')
        check('value.set_by_formula with a bad formula: an error, and no run',
              any(e.get('ev') in ('session.message', 'done') and 'error' in e for e in evs) and not full(evs), str(evs)[:300])
        # W131: one number rule (all of the text), a set applies all or nothing,
        # its error names the field, and default is the core's own command
        errs = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        st1 = last_state(after(cmd='session.get_state'))
        evs = after(cmd='value.set_parameters', values={'iapp': 'abc'})
        st = last_state(evs)
        check('value.set_parameters with text that is not a number: refused naming the argument, nothing changes',
              len(errs(evs)) == 1 and 'values.iapp' in errs(evs)[0]['error']
              and st and par(st, 'iapp') == par(st1, 'iapp'), str(errs(evs)) + str(st and st['pars'][:3]))
        evs = after(cmd='value.set_parameters', values={'iapp': '1O0'})
        check('value.set_parameters 1O0 (a letter O): refused, nothing changes', len(errs(evs)) == 1
              and par(last_state(evs), 'iapp') == par(st1, 'iapp'), str(errs(evs)))
        evs = after(cmd='value.slide', name='iapp', value='5x')
        check('value.slide with a value that is not all a number: refused, nothing changes', len(errs(evs)) == 1
              and par(last_state(evs), 'iapp') == par(st1, 'iapp'), str(errs(evs)))
        evs = after(cmd='value.set_parameters', values={'iapp': 0.31, 'gk': '%bad(', 'gca': 1.1})
        st = last_state(evs)
        check('value.set_parameters of three with the second bad: one error naming values.gk, nothing applied',
              len(errs(evs)) == 1 and 'values.gk' in errs(evs)[0]['error'] and st
              and par(st, 'iapp') == par(st1, 'iapp') and par(st, 'gca') == par(st1, 'gca') and par(st, 'gk') == par(st1, 'gk'),
              str(errs(evs)) + str(st and st['pars'][:3]))
        evs = after(cmd='set', values=[{'kind': 'num', 'name': 'nullcline_mesh', 'text': '50'},
                                       {'kind': 'num', 'name': 'nullcline_mesh', 'text': '1O0'}])
        check('a set with a bad numerics value applies none of it, its error names num:nullcline_mesh',
              len(errs(evs)) == 1 and errs(evs)[0].get('field') == 'num:nullcline_mesh', str(errs(evs)))
        evs = after(cmd='value.set_parameters', values={'nosuch': 1})
        check('value.set_parameters of a name the model does not have: refused naming the parameter',
              len(errs(evs)) == 1 and 'nosuch' in errs(evs)[0]['error'], str(errs(evs)))
        # W494: a range or an order broken by `set num` is refused with the option, its value and the rule
        for name, text, words in (('min_step', '1e9', 'integration.step.min (1e+09) must be at most integration.step.max'),
                                  ('relative_tolerance', '0', 'must be a number above 0'),
                                  ('newton.max_iterations', '0', 'must be at least 1')):
            evs = (after(cmd='equilibrium.configure', **{'newton.max_iterations': int(text)}) if name == 'newton.max_iterations'
                   else after(cmd='run.configure', **{name: float(text)}))
            check('W494: option num %s=%s is refused naming %s' % (name, text, words),
                  len(errs(evs)) == 1 and words in errs(evs)[0].get('error', '') and (name == 'newton.max_iterations' or errs(evs)[0].get('field') == 'num:' + name),
                  str(errs(evs)))
        evs = after(cmd='run.configure', total_time='1O0')
        check('run.configure with a total time that is not a number is refused, naming the argument',
              len(errs(evs)) == 1 and 'total_time' in errs(evs)[0]['error'], str(errs(evs)))
        evs = after(cmd='value.set_parameters', values={'iapp': 0.31, 'gca': 1.2})
        evs += after(cmd='initial_conditions.set', values={'v': -0.2})
        st = last_state(evs)
        check('a good value.set_parameters of two and initial_conditions.set apply, no error', not errs(evs) and st
              and abs(par(st, 'iapp') - 0.31) < 1e-12 and abs(ic(st, 'v') + 0.2) < 1e-12, str(errs(evs)) + str(st and st['pars'][:3]))
        evs = after(cmd='set.restore_defaults', scope='parameters')
        st = last_state(evs)
        check('default par after edits: every parameter back to the model file value, no error',
              not errs(evs) and st and [v for _, v in st['pars']] == d['pars'], str(errs(evs)) + str(st and st['pars'][:3]))
        after(cmd='initial_conditions.set', values={'v': -0.2})
        before = last_state(after(cmd='session.get_state'))
        evs = after(cmd='set', kind='ic', name='v', value=-0.5)
        st = last_state(evs)
        check('set no longer takes initial conditions (initial_conditions.set does): refused naming initial_conditions.set, the ICs stay, no run',
              len(errs(evs)) == 1 and 'initial_conditions.set' in errs(evs)[0]['error'] and errs(evs)[0].get('field') == 'ic:v'
              and st and st['ics'] == before['ics'] and not full(evs), str(errs(evs)) + str(st and st['ics']))
        after(cmd='initial_conditions.set', values={'v': -0.3})
        prev_now = last_state(after(cmd='session.get_state'))['now']
        evs = after(cmd='run.last')
        states = [i for i, e in enumerate(evs) if is_state(e)]
        sers = [i for i, e in enumerate(evs) if e.get('ev') == 'plot.series']
        first = evs[states[0]] if states else None
        check('Initialconds/Last: a state at the start of the run already has the ICs from where the last one ended',
              first and sers and states[0] < sers[-1] and [v for _, v in first['ics']] == prev_now,
              str(first and first['ics']) + ' vs ' + str(prev_now))
        evs = after(cmd='set.restore_defaults', scope='parameters')
        st = last_state(evs)
        check('set.restore_defaults: the model values, no run (W69)',
              st and par(st, 'iapp') == d['pars'][[k.lower() for k, _ in st['pars']].index('iapp')] and not full(evs),
              str(st and st['pars'][:3]))
        evs = after(cmd='run.initial')
        check('a later Go runs with the default values the default command left',
              last_state(evs) and par(last_state(evs), 'iapp') == d['pars'][[k.lower() for k, _ in st['pars']].index('iapp')]
              and len(full(evs)) == 1, str(last_state(evs) and last_state(evs)['pars'][:3]))

        evs = after(cmd='value.slide', name='iapp', value=0.07)
        check('a slide sets the parameter, no run (the rerun flag is gone, W69)',
              not pics(evs) and not full(evs) and abs(par(last_state(evs), 'iapp') - 0.07) < 1e-12, str(pics(evs)))
        evs = after(cmd='run.initial')
        check('a later Go runs with the slid value, no erase event', not pics(evs) and len(full(evs)) == 1, str(pics(evs)))
        evs = after(cmd='window.clear')
        check('Erase: one erase event for the active window, no series', pics(evs) == [('plot.cleared', 'main')] and not full(evs),
              str(pics(evs)))
        evs = after(cmd='window.redraw')
        check('Redraw: one redraw event for the active window, no series', pics(evs) == [('plot.redrawn', 'main')] and not full(evs),
              str(pics(evs)))
        evs = after(cmd='window.redraw')
        check('window.redraw again: one redraw event, no erase', pics(evs) == [('plot.redrawn', 'main')], str(pics(evs)))
    finally:
        stop_server(pv, rv, sndv)


check_values_protocol()


# W66 review: XPPAUT's .ic file (io_ic_file) reads and writes exactly `node`
# values -- one per differential-equation variable, never the Markov
# chains -- so a Markov model's .ic file stays the file XPPAUT itself
# reads (kepler.odex: x1, x2 are node, z is a markov chain, not in the file).
def check_ic_file_markov():
    pm, rm, sndm, colm, _ = launch_server(ode='examples/ode/kepler.odex')
    ic = lambda st, n: next(v for k, v in st['ics'] if k.lower() == n)
    try:
        evs, _ = colm(is_done)
        st0 = last_state(evs)
        # state.ics (the values panel's own list, docs/protocol.md `state`)
        # still has all 3 -- x1, x2 and the markov chain z, which the panel
        # does let a user edit -- unlike the .ic file below, which is
        # exactly XPPAUT's own node-only format.
        check('kepler.odex: state.ics has x1, x2 and the markov chain z (3)',
              st0 is not None and len(st0['ics']) == 3
              and [n.lower() for n, _ in st0['ics']] == ['x1', 'x2', 'z'],
              str(st0 and st0['ics']))

        # XPPAUT's .ic holds the node values only, one per line (the chain z is not in it)
        with open(os.path.join(rm, 'kepler_markov.ic'), 'w') as f:
            f.write(xppaut_ic([('x1', 0.0001), ('x2', 0.0001)]))

        sndm(cmd='initial_conditions.set', values={'x1': 0.5})
        colm(is_done)
        sndm(cmd='value.import_file', kind='initial_conditions', file='kepler_markov.ic')
        evs, _ = colm(is_done)
        st = last_state(evs)
        check('values read ic on a markov model restores the 2 node values (z untouched)',
              st is not None and ic(st, 'x1') == 0.0001 and ic(st, 'x2') == 0.0001 and ic(st, 'z') == ic(st0, 'z'),
              str(st and st['ics']))
    finally:
        stop_server(pm, rm, sndm)


check_ic_file_markov()


def check_error_places():
    """Every error event carries what failed and where (docs/protocol.md
    "Errors", W140): a values file with a line that does not read names
    the file, the line and the line as written; a file that cannot be read
    names the file with line 0 (the page offers to add it)."""
    pe, re_, snde, cole, _ = launch_server()
    try:
        cole(is_done)
        with open(os.path.join(re_, 'w140bad.par'), 'w') as f:
            f.write('3   Number params\n1\n2\n3\n')
        snde(cmd='value.import_file', kind='parameters', file='w140bad.par')
        evs, _ = cole(is_done, timeout=30 * SLOW)
        m = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
        check('an error event: a values file at its line names the file, the line and the line as written (W140)',
              os.path.basename(m.get('file', '')) == 'w140bad.par' and m.get('line') == 1 and m.get('col') == 0
              and m.get('source') == '3   Number params' and 'parameters' in m.get('error', ''), str(m))
        snde(cmd='value.import_file', kind='parameters', file='w140gone.par')
        evs, _ = cole(is_done, timeout=30 * SLOW)
        m = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
        check('an error event: a file that cannot be read is named with line 0 (W140)',
              os.path.basename(m.get('file', '')) == 'w140gone.par' and m.get('line') == 0
              and m.get('source') == '' and m.get('error'), str(m))
        snde(cmd='nosuchcommand')
        evs, _ = cole(is_done, timeout=30 * SLOW)
        m = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
        check('an error event: a live command error has its one-line source (W130)',
              m.get('file') == 'command' and m.get('line') == 1 and m.get('col') == 0 and json.loads(m.get('source', '{}')).get('cmd') == 'nosuchcommand'
              and 'nosuchcommand' in m.get('error', ''), str(m))
    finally:
        stop_server(pe, re_, snde)


check_error_places()


def check_error_places_of_each_kind():
    """W140b: every error names its file and line, by kind (docs/protocol.md
    "Errors"): a table file a model line names and that cannot be read, at
    that model line; a table file that ends too soon, at its own last line;
    a variable an equation makes NaN at run time, at the equation's line; a
    script's step that fails, at the script's file and line."""
    d = tempfile.mkdtemp(prefix='xppw140b')
    try:
        def load(ode):
            p = subprocess.run([os.path.abspath(args.server), '--server', ode], cwd=d, input='',
                               capture_output=True, text=True, encoding='utf-8', timeout=30 * SLOW)
            return next((json.loads(l) for l in p.stdout.splitlines() if '"ev":"session.error"' in l), {}), p

        def write(name, text):
            with open(os.path.join(d, name), 'w') as f:
                f.write(versioned(text) if name.endswith('.odex') else text)

        write('gonetab.odex', "par a=1\ntable tb \"gone.tab\"\nx'=-x+tb(t)\n")
        e, p = load('gonetab.odex')
        check('an error event: a table file that is not there is named at the model line that names it (W140b)',
              p.returncode == 1 and e.get('file') == 'gonetab.odex' and e.get('line') == 3
              and e.get('source') == 'table tb "gone.tab"' and 'gone.tab' in e.get('error', ''), str(e))
        check('... and the log reads file:line:column: what', 'gonetab.odex:3:1: gone.tab: cannot be read' in p.stderr,
              repr(p.stderr[-300:]))
        write('short.tab', '5\n0\n1\n0.5\n')
        write('shorttab.odex', "table tb \"short.tab\"\nx'=-x+tb(t)\n")
        e, p = load('shorttab.odex')
        check('an error event: a table file that ends too soon is named at its own last line (W140b)',
              p.returncode == 1 and e.get('file') == 'short.tab' and e.get('line') == 4 and e.get('source') == '0.5'
              and 'too short' in e.get('error', ''), str(e))
        # W505: every table number is read through the typed reader: a word, a nan or an infinite
        # value or endpoint is refused at its own line, naming the value
        for name, text, line, source in [('word.tab', '3\n0\n2\n1\nnonsense\n3\n', 5, 'nonsense'),
                                         ('nanvalue.tab', '3\n0\n2\n1\n2\nnan\n', 6, 'nan'),
                                         ('infend.tab', '3\n0\ninf\n1\n2\n3\n', 3, 'inf')]:
            write(name, text)
            write(name[:-4] + '.odex', "table tb \"%s\"\nx'=-x+tb(t)\n" % name)
            e, p = load(name[:-4] + '.odex')
            check('an error event: a table value that is not a finite number is named at its line (W505): ' + name,
                  p.returncode == 1 and e.get('file') == name and e.get('line') == line and e.get('source') == source
                  and 'is not a finite number' in e.get('error', ''), str(e))

        write('nan.odex', "# NaN at the first step\npar a=1\nx'=sqrt(x-2*a)\ninit x=1\n")
        code, out, err = run_replay([{'cmd': 'run.initial'},
                                     {'cmd': 'nosuchcommand'}], ode=os.path.join(d, 'nan.odex'))
        errs = [json.loads(l) for l in out.splitlines() if '"error"' in l and ('"message"' in l or '"done"' in l)]
        nan = next((m for m in errs if 'NaN' in m.get('error', '')), {})
        check('an error event: a run-time NaN is named at the equation that makes it (W140b)',
              nan.get('file') == 'nan.odex' and nan.get('line') == 4 and nan.get('source') == "x'=sqrt(x-2*a)"
              and nan.get('error', '').startswith('X is NaN at t'), str(errs))
        step = next((m for m in errs if 'nosuchcommand' in m.get('error', '')), {})
        check("an error event: a script's step is named at the script's file and line (W140b)",
              step.get('file', '').endswith('run.recx') and
              (step.get('line'), step.get('source')) == run_replay.places[-1], str(step))
    finally:
        shutil.rmtree(d, ignore_errors=True)


check_error_places_of_each_kind()


def check_load_all_or_nothing():
    """W125, W321: loading values from a file is all or nothing. A file of sets (`set.load_file`), an XPPAUT
    parameter file and an initial-conditions file (`value.import_file`) whose last value is bad are refused at that
    line, naming the file and the line as written, and the session is exactly as it was (its state, and the
    options it writes). A model's internal set is checked whole when the model loads (W318), so none can fail
    here."""
    model = os.path.join(tempfile.mkdtemp(prefix='w125m'), 'w125.odex')
    with open(model, 'w') as f:
        f.write(versioned("x'=-a*x+b\ny'=x-y\npar a=1,b=2\ninit x=1,y=0\nset \"good\" { a: 3, b: 4 }\n"))
    p, r, snd, col, _ = launch_server(ode=model)

    def answered(answers, **cmd):
        """cmd, its asks answered in order (a str is a key, a dict the answer; then cancel), up to done"""
        snd(**cmd)
        got, n = [], 0
        while True:
            evs, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=60 * SLOW)
            got += evs
            if e is None or e['ev'] == 'done':
                return got
            a = answers[n] if n < len(answers) else {'ok': 0}
            n += 1
            snd(cmd='answer', id=e['id'], **({'key': a} if isinstance(a, str) else a))

    def state():
        st = last_state(answered((), cmd='session.get_state'))
        return {k: v for k, v in st.items() if k not in ('_t', 'session', 'changed')} if st else st

    def errors(evs):
        return [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]

    written = []

    def set_file():
        """the options the session saves now (the par, init and options statements and the session statement
        up to its sliders: the values, the numerics, the run position, the delays, the boundary conditions); CR LF read as LF"""
        written.append('now%d' % len(written))
        answered((), cmd='session.save_as', file=written[-1], data=False)
        with zipfile.ZipFile(os.path.join(r, written[-1] + '.snapx')) as z:
            return z.read('session.odex').decode().replace('\r\n', '\n').split('\n  sliders: [')[0]

    def load_set(name, from_='set', part=None, scope='all'):
        """Load values from file name: its set `part`, or its defaults (from_ defaults)"""
        cmd = {'cmd': 'set.load_file', 'file': name, 'scope': scope, 'from': from_}
        if part is not None:
            cmd['name'] = part
        return answered((), **cmd)

    try:
        col(is_done)
        answered((), cmd='value.set_parameters', values={'a': 1.5})
        answered((), cmd='initial_conditions.set', values={'x': 0.25})
        st0, set0 = state(), set_file()
        # a file of sets whose last set names what the model has not is refused at that line, nothing applied
        bad_text = versioned('set "fine" { a: 5 }\nset "worse" {\n  a: 6,\n  nosuch: 1\n}\n')
        high = next(k for k, row in enumerate(bad_text.split('\n')) if 'nosuch' in row) + 1
        with open(os.path.join(r, 'bad.odex'), 'w') as f:
            f.write(bad_text)
        par = '2   Number params\n9  a\noops  b\n'
        with open(os.path.join(r, 'bad.par'), 'w') as f:
            f.write(par)
        with open(os.path.join(r, 'bad.ic'), 'w') as f:
            f.write('9\nnan?\n')
        for what, cmd, file, line, source in (
                ('a file of sets', dict(cmd='set.load_file', file='bad.odex', scope='all', **{'from': 'set'}, name='worse'), 'bad.odex', high, '  nosuch: 1'),
                ('a parameter file', dict(cmd='value.import_file', kind='parameters', file='bad.par'), 'bad.par', 3, 'oops  b'),
                ('an initial-conditions file', dict(cmd='value.import_file', kind='initial_conditions', file='bad.ic'), 'bad.ic', 2, 'nan?')):
            errs = errors(answered((), **cmd))
            e = errs[0] if len(errs) == 1 else {}
            check('W125: %s whose last value is bad is refused at that line (%s:%d)' % (what, file, line),
                  os.path.basename(e.get('file', '')) == file and e.get('line') == line
                  and e.get('source') == source, str(errs))
            st, set1 = state(), set_file()
            check('W125: after %s refused, the session is as it was (its state, its options)' % what,
                  st == st0 and set1 == set0, str([(k, st0.get(k), st.get(k)) for k in st0 if st.get(k) != st0.get(k)])[:300])
        # W310: foreign .par names determine the destination; rejection is atomic.
        with open(os.path.join(r, 'reordered.par'), 'w') as f:
            f.write('2   Number params\n4  b\n3  a\n\nFile:w125.odex\nWed Jun 30 21:49:08 1993\n')
        evs = answered((), cmd='value.import_file', kind='parameters', file='reordered.par')
        reordered = state()
        check('W310: reordered parameters load by name, with the XPPAUT trailer accepted',
              not errors(evs) and dict(reordered['pars']) == {'a': 3, 'b': 4}, str(reordered['pars']))
        answered((), cmd='value.set_parameters', values={'a': 1.5, 'b': 2})
        for file, kind, text, line, name in (
                ('renamed.par', 'par', '2   Number params\n9  a\n8  renamed\n', 3, 'renamed'),
                ('duplicate.par', 'par', '2   Number params\n9  a\n8  a\n', 3, 'a'),
                ('missing.par', 'par', '2   Number params\n9  a\n', 1, 'b'),
                ('short.ic', 'ic', '9\n', 2, None),
                ('long.ic', 'ic', '9\n8\n7\n', 3, None),
                ('oversize.par', 'par', ' ' * (4 * 1024 * 1024 + 1), 0, None),
                ('oversize.ic', 'ic', ' ' * (4 * 1024 * 1024 + 1), 0, None)):
            with open(os.path.join(r, file), 'w') as f:
                f.write(text)
            errs = errors(answered((), cmd='value.import_file', kind={'par': 'parameters', 'ic': 'initial_conditions'}[kind], file=file))
            e = errs[0] if len(errs) == 1 else {}
            source = text.splitlines()[line - 1] if 0 < line <= len(text.splitlines()) else ''
            check('W310: %s refused with its file, line, source and name' % file,
                  os.path.basename(e.get('file', '')) == file and e.get('line') == line
                  and e.get('source') == source and (name is None or '"%s"' % name in e.get('error', '')),
                  str(errs))
            st, set1 = state(), set_file()
            check('W310: %s leaves all values and options unchanged' % file,
                  st == st0 and set1 == set0, str(st))
        # W153, W321: another model's names; valid earlier changes must not apply.
        other_text = versioned('set "foreign" {\n  a: 9,\n  another_models_parameter: 9\n}\n')
        named_line = next(k for k, row in enumerate(other_text.split('\n')) if 'another_models' in row)
        with open(os.path.join(r, 'other.odex'), 'w') as f:
            f.write(other_text)
        errs = errors(load_set('other.odex', part='foreign'))
        e = errs[0] if len(errs) == 1 else {}
        check('W153: another model refused with file, wrong line and source',
              os.path.basename(e.get('file', '')) == 'other.odex' and e.get('line') == named_line + 1
              and e.get('source') == other_text.split('\n')[named_line] and 'another_models_parameter' in e.get('error', ''), str(errs))
        check('W153: refused names apply nothing', state() == st0 and set_file() == set0)
        # a set the file has not, an XPPAUT-only file kind it is not, and a file that is none of them
        with open(os.path.join(r, 'mix.odex'), 'w') as f:
            f.write(versioned('set "mix" { a: 2.5 }\npar a = 7\ninit x = 0.5\n'))
        errs = errors(load_set('mix.odex', part='nosuch'))
        check('W321: a set the file does not have is refused naming the file and the set',
              len(errs) == 1 and 'nosuch' in errs[0].get('error', '') and 'mix.odex' in errs[0].get('error', ''), str(errs))
        with open(os.path.join(r, 'values.txt'), 'w') as f:
            f.write('a = 1')
        errs = errors(load_set('values.txt', from_='file'))
        check('W321: a file that is none of the files of values is refused', len(errs) == 1 and 'values.txt' in errs[0].get('error', ''), str(errs))
        check('W321: refused files apply nothing', state() == st0 and set_file() == set0)
        # what a file offers: its parts that hold the scope's kind
        done = answered((), cmd='set.list_file_contents', file='mix.odex', scope='parameters')
        contents = next(e for e in done if e.get('ev') == 'done').get('result', {})
        check('W321: set.list_file_contents lists the defaults and the set that hold parameters',
              contents.get('format') == 'odex' and contents.get('parts') == [{'from': 'defaults', 'name': ''}, {'from': 'set', 'name': 'mix'}], str(contents))
        done = answered((), cmd='set.list_file_contents', file='mix.odex', scope='poincare')
        check('W321: ... and none for a kind it does not hold',
              next(e for e in done if e.get('ev') == 'done').get('result', {}).get('parts') == [], str(done)[-300:])
        # a set loads only the scope's part; a part that holds none of it is refused, not skipped
        errs = errors(load_set('mix.odex', part='mix', scope='initial'))
        mix_line = 2  # the line of `set "mix"`, after the version line
        check('W321: a set with no initial values refuses to load them, at its file, line and source',
              len(errs) == 1 and 'holds no initial' in errs[0].get('error', '') and os.path.basename(errs[0].get('file', '')) == 'mix.odex'
              and errs[0].get('line') == mix_line and errs[0].get('source') == 'set "mix" { a: 2.5 }', str(errs))
        # a value the model refuses, in a set's options: the file, line and source of that entry
        bad_value = versioned('set "s" {\n  a: 5,\n  options: { integration: { dt: 0 } }\n}\n')
        with open(os.path.join(r, 'vals.odex'), 'w') as f:
            f.write(bad_value)
        bad_line = next(k for k, row in enumerate(bad_value.split('\n')) if 'dt: 0' in row)
        errs = errors(load_set('vals.odex', part='s'))
        check('W321: a bad value in a set names the command, its file, line and source',
              len(errs) == 1 and os.path.basename(errs[0].get('file', '')) == 'vals.odex' and errs[0].get('line') == bad_line + 1
              and errs[0].get('source') == bad_value.split('\n')[bad_line] and 'dt' in errs[0].get('error', ''), str(errs))
        check('W321: ... and applied nothing', state() == st0 and set_file() == set0)
        # the whole read is within one bound, the imports of a values file in it
        pad = versioned('# padding padding padding padding\n' * 60000)  # about 2 MiB
        for k in (1, 2, 3):
            with open(os.path.join(r, 'imp%d.odex' % k), 'w') as f:
                f.write(pad)
        with open(os.path.join(r, 'imports.odex'), 'w') as f:
            f.write(versioned('import "imp1.odex"\nimport "imp2.odex"\nimport "imp3.odex"\nset "i" { a: 3 }\n'))
        errs = errors(load_set('imports.odex', part='i'))
        check('W321: a values file whose imports exceed the read bound is refused, nothing applied',
              len(errs) == 1 and state() == st0, str(errs)[:300])
        with open(os.path.join(r, 'import1.odex'), 'w') as f:
            f.write(versioned('import "imp1.odex"' + chr(10) + 'set "i" { a: 3 }' + chr(10)))
        errs = errors(load_set('import1.odex', part='i', scope='initial'))
        check('W321: ... while one import within the bound is read (the set has no initial values to load)',
              len(errs) == 1 and 'holds no initial' in errs[0].get('error', ''), str(errs)[:300])
        # a file of many sets is offered within a cap
        with open(os.path.join(r, 'many.odex'), 'w') as f:
            f.write(versioned(''.join('set "s%d" { a: 1 }\n' % k for k in range(1200))))
        errs = errors(answered((), cmd='set.list_file_contents', file='many.odex', scope='parameters'))
        check('W321: set.list_file_contents says why it will not list more than its cap of parts',
              len(errs) == 1 and 'more than' in errs[0].get('error', ''), str(errs))
        errs = errors(load_set('mix.odex', part='mix', scope='parameters'))
        st = state()
        check('W321: a set file loads its parameters only, the initial values and the options stay',
              not errs and dict(st['pars'])['a'] == 2.5 and st['ics'] == st0['ics'], str(errs))
        errs = errors(load_set('mix.odex', from_='defaults', scope='all'))
        st = state()
        check('W321: a file\'s defaults load too: its par and init lines',
              not errs and dict(st['pars'])['a'] == 7 and {k.lower(): v for k, v in st['ics']}['x'] == 0.5, str(errs))
        # a default that is a formula cannot be loaded: said where it is, and when it is offered
        with open(os.path.join(r, 'formula.odex'), 'w') as f:
            f.write(versioned('par a = 1\ninit y = 2*a\n'))
        errs = errors(load_set('formula.odex', from_='defaults'))
        check('W321: a default that is a formula is refused at its line',
              len(errs) == 1 and os.path.basename(errs[0].get('file', '')) == 'formula.odex' and errs[0].get('line') == 3, str(errs))
        answered((), cmd='value.set_parameters', values={'a': 8})
        answered((), cmd='initial_conditions.set', values={'x': 7})
        st0 = state()
        errs = errors(answered((), cmd='set.apply', name='good', scope='all'))
        st = state()
        check('W125: a good internal set still applies whole', not errs and st['pars'] != st0['pars'], str(errs))
    finally:
        stop_server(p, r, snd)


check_load_all_or_nothing()


def check_apply_restore():
    """W319: Apply set (`set.apply`) and Restore defaults (`set.restore_defaults`): a patch limited to a
    scope, a target graph, all or nothing, and a recording replays both"""
    folder = tempfile.mkdtemp(prefix='w319')
    model = os.path.join(folder, 'w319.odex')
    with open(model, 'w') as f:
        f.write(versioned("x'=-a*x+b\ny'=-y+c\npar a=1,b=2,c=0.5\ninit x=0.5,y=2\n"
                "options { integration: { dt: 0.02, total_time: 9 } }\n"
                "set \"pa\" { a: 10, b: 20 }\n"
                "set \"mix\" { a: 5, x: 0.9, options: { integration: { dt: 0.1, total_time: 7 }, plot: { axes.x_min: -3, axes.x_max: 3 } } }\n"))
    p, r, snd, col, _ = launch_server(ode=model)
    errs = lambda evs: [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]

    def run(**cmd):
        snd(**cmd)
        return col(is_done, timeout=60 * SLOW)[0]

    def view():
        """the parameters, initial values, dt and total time, and each plot window's x axis"""
        st = last_state(run(cmd='session.get_state'))
        evs = run(cmd='events.subscribe', events=['run.numerics', 'plot.shown'])
        num = next(dict((f['key'], f['value']) for f in e['fields']) for e in reversed(evs) if e.get('ev') == 'run.numerics')
        pl = next(e for e in reversed(evs) if e.get('ev') == 'plot.shown')
        return (dict(st['pars']), {k.lower(): v for k, v in st['ics']}, num['dt'], num['total_time'],
                {w['win']: (w['xlo'], w['xhi']) for w in pl['windows']}, pl['active'])

    try:
        col(is_done)
        start = view()
        check('W319: the model gives its defaults (init y = 2)',
              start[0] == {'a': 1, 'b': 2, 'c': 0.5} and start[1] == {'x': 0.5, 'y': 2} and start[2] == 0.02 and start[3] == 9, str(start))
        evs = run(cmd='set.apply', name='pa', scope='parameters')
        v = view()
        check('W319: a parameter-only apply changes the parameters and leaves the initial values (y = 2 stays 2)',
              not errs(evs) and v[0] == {'a': 10, 'b': 20, 'c': 0.5} and v[1] == start[1] and v[2:] == start[2:], str(v))
        evs = run(cmd='set.apply', name='mix', scope='initial')
        v = view()
        check('W319: scope initial applies only the states of the set',
              not errs(evs) and v[1] == {'x': 0.9, 'y': 2} and v[0]['a'] == 10 and v[2:] == start[2:], str(v))
        evs = run(cmd='set.apply', name='mix', scope='integration')
        v = view()
        check('W319: scope integration applies only the numerics of the set',
              not errs(evs) and v[2] == 0.1 and v[3] == 7 and v[0]['a'] == 10 and v[4] == start[4], str(v))
        evs = run(cmd='set.apply', name='mix', scope='plot')
        v = view()
        check('W319: scope plot applies only the plot options, to the active graph',
              not errs(evs) and v[4] == {'main': (-3, 3)} and v[0]['a'] == 10, str(v))
        # restore a field, a section, then everything
        run(cmd='set.restore_defaults', scope='integration', field='dt')
        v = view()
        check('W319: restoring a field gives the model\'s value (the options block over the built-in) and no other',
              v[2] == 0.02 and v[3] == 7, str(v))
        run(cmd='set.restore_defaults', scope='parameters', field='a')
        v = view()
        check('W319: restoring one parameter leaves the others', v[0] == {'a': 1, 'b': 20, 'c': 0.5}, str(v))
        run(cmd='set.restore_defaults', scope='initial')
        v = view()
        check('W319: restoring the initial values gives the model\'s (init y = 2 as loaded)', v[1] == start[1], str(v))
        run(cmd='set.restore_defaults', scope='integration')
        v = view()
        check('W319: restoring a section gives the model\'s numerics', v[2:4] == start[2:4], str(v))
        run(cmd='set.apply', name='mix', scope='all')
        v = view()
        check('W319: scope all applies parameters, states, numerics and plot',
              v[0]['a'] == 5 and v[1]['x'] == 0.9 and v[2] == 0.1 and v[4] == {'main': (-3, 3)}, str(v))
        evs = run(cmd='set.restore_defaults', scope='all')
        check('W319: restoring all gives every default back', not errs(evs) and view() == start, str(view()))
        # a failure changes nothing and says why
        before = view()
        for bad, text in ((dict(cmd='set.apply', name='nosuch', scope='all'), 'the model has no set nosuch'),
                          (dict(cmd='set.apply', name='mix', scope='bogus'), 'Invalid choice "bogus" for scope'),
                          (dict(cmd='set.apply', name='mix', scope='all', window='graph_4'), 'Unknown window "graph_4"'),
                          (dict(cmd='set.apply', name='mix', scope='all', window=1e300), 'must be text'),
                          (dict(cmd='set.restore_defaults', scope='plot', window='graph_0'), 'Unknown window "graph_0"'),
                          (dict(cmd='set.apply', name='mix', scope='parameters', window='main'), 'a graph is a target of scope all or plot'),
                          (dict(cmd='set.apply', name='mix'), 'Missing argument "scope"'),
                          (dict(cmd='set.restore_defaults', scope='all', field='a'), 'restoring all takes no field'),
                          (dict(cmd='set.restore_defaults', scope='parameters', field='nosuch'), 'the model has no parameter nosuch'),
                          (dict(cmd='set.restore_defaults', scope='integration', field='xlo'), 'xlo is not an option of integration')):
            es = errs(run(**bad))
            check('W319: %s is refused (%s), nothing changed' % (json.dumps(bad), text),
                  len(es) == 1 and text in es[0] and view() == before, str(es))
        # a target graph: window 2 is active, the set goes to window 1
        snd(cmd='window.new')
        col(is_done)
        v = view()
        check('W319: Makewindow/Create made window 2 active', v[5] == 'graph_1' and sorted(v[4]) == ['graph_1', 'main'], str(v))
        x2 = v[4]['graph_1']
        evs = run(cmd='set.apply', name='mix', scope='plot', window='main')
        v = view()
        check('W319: win names the target graph: window 1 changes, window 2 and the active graph stay',
              not errs(evs) and v[4]['main'] == (-3, 3) and v[4]['graph_1'] == x2 and v[5] == 'graph_1', str(v))
        evs = run(cmd='set.restore_defaults', scope='plot', window='main')
        v = view()
        check('W319: restore names its target graph too', not errs(evs) and v[4]['main'] == start[4]['main'] and v[4]['graph_1'] == x2 and v[5] == 'graph_1', str(v))
        # a recording of both replays to the same end
        run(cmd='recording.start')
        run(cmd='set.apply', name='pa', scope='parameters')
        run(cmd='set.apply', name='mix', scope='integration')
        run(cmd='set.restore_defaults', scope='parameters', field='b')
        end = view()
        run(cmd='recording.stop', file='w319.recx')
        replay = replay_recording(args.server, model, os.path.join(r, 'w319.recx'), r)
        replayed = [json.loads(l) for l in replay.stdout.splitlines() if l.strip()]
        last = next((e for e in reversed(replayed) if is_state(e)), {})
        check('W319: a recording of Apply set and Restore defaults replays to the same values',
              replay.returncode == 0 and dict(last.get('pars', [])) == end[0] and {k.lower(): v for k, v in last.get('ics', [])} == end[1], '%d %s' % (replay.returncode, replay.stderr[-300:]))
    finally:
        stop_server(p, r, snd)
        shutil.rmtree(folder, ignore_errors=True)


check_apply_restore()


def check_save_values():
    """W320: Save values into the model file (`set.save_new`, `set.save_into`, `set.save_defaults`,
    `set.export`, `set.rename`, `set.delete`): the file's text before and after (the rest byte for byte), the live model following,
    a refused write changing nothing, and a recording replaying the saves"""
    folder = tempfile.mkdtemp(prefix='w320')
    model = os.path.join(folder, 'w320.odex')
    original = ("# W320 test model\n"
                "version 4\n"
                "import \"lib.odex\"\n"
                "x' = -a*x + b   # decay\n"
                "y' = -y + c\n"
                "par a = 1, b = 2, c = 0.5\n"
                "init x = 0.5, y = 2\n"
                "\n"
                "options {\n"
                "  integration: { dt: 0.02, total_time: 9 },\n"
                "}\n"
                "\n"
                "# regimes\n"
                "set \"pa\" { a: 10, b: 20 }\n"
                "set \"mix\" { a: 5, x: 0.9, options: { integration: { dt: 0.1, total_time: 7 }, plot: { axes.x_min: -3, axes.x_max: 3 } } }\n")
    with open(model, 'w', newline='') as f:
        f.write(original)
    with open(os.path.join(folder, 'lib.odex'), 'w', newline='') as f:
        f.write(versioned("set \"shared\" { a: 3 }\n"))
    s = Server(args.server, model, run=folder)
    errs = lambda evs: [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]

    def run(**cmd):
        s.send(**cmd)
        return s.answer_asks(is_done, {'choice': lambda e: {'key': 'y'}}, timeout=60 * SLOW)[0]

    def text(name='w320.odex'):
        with open(os.path.join(folder, name), newline='') as f:
            return f.read()

    def view():
        st = last_state(run(cmd='session.get_state'))
        evs = run(cmd='events.subscribe', events=['run.numerics'])
        num = next(dict((f['key'], f['value']) for f in e['fields']) for e in reversed(evs) if e.get('ev') == 'run.numerics')
        return (dict(st['pars']), {k.lower(): v for k, v in st['ics']}, num['dt'], num['total_time'])

    try:
        s.collect(is_done)
        before = text()
        # W323: the state lists the sets for the sections' Sets lists: the scopes each holds, an import's marked with its file
        listed = {x['name']: x for x in last_state(run(cmd='session.get_state'))['sets']}
        check('W323: the state lists each set with the scopes it holds and an imported one with its file',
              listed['pa']['scopes'] == ['parameters'] and 'file' not in listed['pa']
              and listed['mix']['scopes'] == ['parameters', 'initial', 'integration', 'plot']
              and listed['shared']['scopes'] == ['parameters'] and os.path.basename(listed['shared'].get('file', '')) == 'lib.odex', str(listed))
        run(cmd='value.set_parameters', values={'a': 7, 'b': 2.5})
        # a new set goes at the end of the file, the rest as it was
        evs = run(cmd='set.save_new', name='s1', scope='parameters')
        after = text()
        check('W320: a new set is appended; the rest of the file is byte for byte as it was',
              not errs(evs) and after.startswith(before) and after[len(before):].strip().startswith('set "s1" {')
              and 'a: 7' in after[len(before):] and 'b: 2.5' in after[len(before):] and 'x:' not in after[len(before):], repr(after[len(before):]) + str(errs(evs)))
        run(cmd='value.set_parameters', values={'a': 1})
        evs = run(cmd='set.apply', name='s1', scope='parameters')
        check('W320: the live model knows the new set at once', not errs(evs) and view()[0]['a'] == 7, str(errs(evs)))
        check("W323: a set saved is in the state's list at once, holding the parameters",
              any(x['name'] == 's1' and x['scopes'] == ['parameters'] for x in last_state(run(cmd='session.get_state'))['sets']), '')
        # a part of a set replaced, its other parts as they were
        run(cmd='initial_conditions.set', values={'x': 0.1, 'y': 0.2})
        old = text()
        evs = run(cmd='set.save_into', name='mix', scope='initial')
        new = text()
        mix = [new[new.index('set "mix"'):]]
        check('W320: replacing the initial values of mix keeps its parameter and its options as written',
              not errs(evs) and mix and 'a: 5' in mix[0] and 'x: 0.1' in mix[0] and 'y: 0.2' in mix[0] and 'x: 0.9' not in mix[0]
              and 'integration: { dt: 0.1, total_time: 7 }' in mix[0] and 'plot: { axes.x_min: -3, axes.x_max: 3 }' in mix[0], str(mix) + str(errs(evs)))
        check('W320: the rest of the file is byte for byte as it was', new[:old.index('set "mix"')] == old[:old.index('set "mix"')], '')
        run(cmd='initial_conditions.set', values={'x': 3})
        run(cmd='set.apply', name='mix', scope='initial')
        check('W320: the live model uses the replaced part', view()[1]['x'] == 0.1)
        evs = run(cmd='set.save_into', name='mix', scope='plot')
        mix = [text()[text().index('set "mix"'):]]
        check('W320: replacing the plot options leaves the rest of the set', not errs(evs) and mix and 'axes.x_min: -3' not in mix[0]
              and 'x: 0.1' in mix[0] and 'integration: { dt: 0.1, total_time: 7 }' in mix[0] and 'plot: {' in mix[0], str(mix) + str(errs(evs)))
        # the defaults: par and init lines in place, an options group
        run(cmd='value.set_parameters', values={'a': 4})
        run(cmd='run.configure', dt=0.05)
        old = text()
        evs = run(cmd='set.save_defaults', scope='parameters')
        new = text()
        check('W320: Save as defaults rewrites the changed values of the par line where they stand, nothing else',
              not errs(evs) and 'par a = 4, b = 2.5, c = 0.5' in new and new.replace('par a = 4, b = 2.5, c = 0.5', 'par a = 1, b = 2, c = 0.5') == old, new[:300] + str(errs(evs)))
        run(cmd='value.set_parameters', values={'a': 9})
        run(cmd='set.restore_defaults', scope='parameters')
        check('W320: Restore defaults uses the new defaults at once', view()[0]['a'] == 4 and view()[0]['b'] == 2.5, str(view()))
        evs = run(cmd='set.save_defaults', scope='integration')
        new = text()
        check('W320: an options group is replaced in the options block',
              not errs(evs) and 'dt: 0.05' in new and 'dt: 0.02' not in new and new.count('options {') == 1, new[new.index('options'):][:200] + str(errs(evs)))
        run(cmd='run.configure', dt=0.5)
        run(cmd='set.restore_defaults', scope='integration')
        check('W320: Restore defaults gives the saved options', view()[2] == 0.05, str(view()))
        # W680: the Output panel's options are the model's: Save as defaults writes them (a path from the model's folder), as it does every group
        evs = run(cmd='output.configure', values={'data_file': 'w680.dat'})
        evs = run(cmd='set.save_defaults', scope='output')
        new = text()
        check('W680: Save as defaults writes the Output panel\'s options into the model file, a path by its name',
              not errs(evs) and 'output: {' in new and 'data_file: "w680.dat"' in new and new.count('options {') == 1, new[new.index('options'):][:300] + str(errs(evs)))
        check('W680: and a scope no set holds is refused where a set is saved',
              errs(run(cmd='set.save_new', name='w680', scope='output')), '')
        evs = run(cmd='set.save_defaults', scope='initial')
        new = text()
        check('W320: the initial values saved as defaults replace the init line where it stands',
              not errs(evs) and 'init x = ' in new, new[new.index('init'):][:80] + str(errs(evs)))
        # export to another file, a new one then an existing one with a set of that name
        evs = run(cmd='set.export', name='e1', scope='parameters', file='out.odex')
        out = text('out.odex')
        check('W320: Export writes a new file with the Saved-from header and the set',
              not errs(evs) and out.startswith('# Saved from w320.odex at ') and 'set "e1" {' in out, out + str(errs(evs)))
        evs = run(cmd='set.export', name='e1', scope='initial', file='out.odex')
        out2 = text('out.odex')
        check('W320: Export to an existing set asks and replaces its part of that kind',
              not errs(evs) and out2.count('set "e1"') == 1 and out2.startswith(out.split('set "e1"')[0]), out2 + str(errs(evs)))
        evs = run(cmd='set.export', name='e2', scope='integration', file='out.odex')
        out3 = text('out.odex')
        check('W320: Export to an existing file appends a set of another name', not errs(evs) and 'set "e2" {' in out3 and out3.startswith(out2), out3 + str(errs(evs)))
        # rename and delete
        evs = run(cmd='set.rename', **{'from': 'pa'}, to='pb')
        new = text()
        check('W320: Rename changes the name in the file and in the model',
              not errs(evs) and 'set "pb" { a: 10, b: 20 }' in new and 'set "pa"' not in new, str(errs(evs)))
        evs = run(cmd='set.apply', name='pb', scope='parameters')
        check('W320: the renamed set applies, the old name is gone', not errs(evs) and view()[0]['a'] == 10
              and errs(run(cmd='set.apply', name='pa', scope='parameters')), '')
        old = text()
        evs = run(cmd='set.delete', name='pb')
        new = text()
        check('W320: Delete removes the set and its line only', not errs(evs) and new == old.replace('set "pb" { a: 10, b: 20 }\n', ''), new[-200:] + str(errs(evs)))
        # refusals change nothing
        old = text()
        for bad, why in ((dict(cmd='set.save_new', name='s1', scope='parameters'), 'already a set'),
                         (dict(cmd='set.save_into', name='shared', scope='parameters'), 'read-only'),
                         (dict(cmd='set.save_into', name='nosuch', scope='parameters'), 'no set nosuch'),
                         (dict(cmd='set.save_new', name='bad name', scope='parameters'), 'not a valid name'),
                         (dict(cmd='set.save_new', name='s9', scope='bogus'), 'Invalid choice "bogus" for scope'),
                         (dict(cmd='set.save_new', name='s9', scope='plot', window='graph_6'), 'Unknown window'),
                         (dict(cmd='set.save_new', name='s9', scope='parameters', state='next'), 'Invalid choice "next" for state'),
                         (dict(cmd='set.save_new', name='s9', scope='initial', state='last'), 'no run has reached a state'),
                         (dict(cmd='set.rename', **{'from': 'shared'}, to='mine'), 'read-only'),
                         (dict(cmd='set.rename', **{'from': 's1'}, to='mix'), 'already a set'),
                         (dict(cmd='set.delete', name='shared'), 'read-only'),
                         (dict(cmd='set.delete', name='nosuch'), 'no set nosuch'),
                         (dict(cmd='set.export', name='x1', scope='parameters', file='w320.odex'), 'is the model file'),
                         (dict(cmd='set.export', name='x1', scope='parameters', file='notodex.txt'), 'not an .odex file')):
            es = errs(run(**bad))
            check('W320: %s is refused (%s), the file is as it was' % (json.dumps(bad), why),
                  len(es) == 1 and why in es[0] and text() == old, str(es))
        # the file changed on disk since the load: refused, said so, left alone
        with open(model, 'a', newline='') as f:
            f.write('# someone else\n')
        changed = text()
        es = errs(run(cmd='set.save_new', name='s2', scope='parameters'))
        check('W320: a file changed on disk since the load is refused and left as it is',
              len(es) == 1 and 'changed on disk' in es[0] and text() == changed, str(es))
        with open(model, 'w', newline='') as f:
            f.write(old)
        # File > Save values, Export and Delete by their menus: the same writer through the same commands
        evs = run(cmd='set.save_new', name='menuset', scope='parameters')
        check('W320: File > Save values: New set, a name, parameters writes the set', not errs(evs) and 'set "menuset" {' in text(), str(errs(evs)))
        evs = run(cmd='set.export', file='menu_out.odex', name='menuex', scope='plot')
        check('W320: File > Export values writes the set to the file picked', not errs(evs) and 'set "menuex" {' in text('menu_out.odex'), str(errs(evs)))
        evs = run(cmd='set.delete', name='menuset')
        check('W320: File > Delete set asks, then deletes the set from the file', not errs(evs) and 'set "menuset"' not in text(), str(errs(evs)))
        evs = run(cmd='set.rename', **{'from': 's1', 'to': 's1b'})
        check('W320: File > Rename set asks which set and the new name', not errs(evs) and 'set "s1b" {' in text() and 'set "s1" {' not in text(), str(errs(evs)))
        old = text()
        # a plot's options saved and applied again
        evs = run(cmd='set.apply', name='mix', scope='plot')
        check('W320: the plot options saved in a set apply again', not errs(evs), str(errs(evs)))
        # a recording of the saves replays on the model it recorded (a saved model's copy changes, not the disk)
        run(cmd='recording.start')
        run(cmd='value.set_parameters', values={'a': 3})
        run(cmd='set.save_new', name='rec1', scope='parameters')
        run(cmd='value.set_parameters', values={'a': 1})
        run(cmd='set.rename', **{'from': 'rec1'}, to='rec2')
        run(cmd='set.apply', name='rec2', scope='parameters')
        end = view()
        run(cmd='recording.stop', file='w320.recx')
        on_disk = text()
        replay = replay_recording(args.server, model, os.path.join(folder, 'w320.recx'), folder)
        replayed = [json.loads(l) for l in replay.stdout.splitlines() if l.strip()]
        last = next((e for e in reversed(replayed) if is_state(e)), {})
        check('W320: a recording of Save values, Rename and Apply set replays to the same values',
              replay.returncode == 0 and dict(last.get('pars', [])) == end[0], '%d %s' % (replay.returncode, replay.stderr[-300:]))
        check('W320: the replay wrote nothing to the model file on the disk', text() == on_disk)
        with open(model, 'w', newline='') as f:
            f.write(old)
        # the saved file loads again and gives the same values
        t = Server(args.server, model, run=folder)
        try:
            evs, _ = t.collect(is_done)
            st = last_state(evs)
            check('W320: the file as saved loads again, with the saved defaults',
                  st and dict(st['pars'])['a'] == 4 and dict(st['pars'])['b'] == 2.5, str(st and st['pars']))
        finally:
            t.close()
    finally:
        s.close()
        shutil.rmtree(folder, ignore_errors=True)


check_save_values()


# Nullclines, direction fields and flows as data (docs/protocol.md "The
# plot as data", docs/ui-v2.md T7), in plot coordinates.
def check_phase_data():
    proc5, run5, send5, collect5, _ = launch_server()


    def after(cmd):
        send5(**cmd)
        return collect5(is_done, timeout=30 * SLOW)[0]

    of = lambda evs, name: [e for e in evs if e.get('ev') == name]

    def segments_ok(segs, v):
        """'' when segs [x1,y1,x2,y2,...] are whole segments inside the view (a little slack), else why"""
        if not segs or len(segs) % 4:
            return '%d values' % len(segs)
        dx, dy = (v['xhi'] - v['xlo']) * 0.01, (v['yhi'] - v['ylo']) * 0.01
        for k in range(0, len(segs), 2):
            x, y = segs[k], segs[k + 1]
            if not (v['xlo'] - dx <= x <= v['xhi'] + dx and v['ylo'] - dy <= y <= v['yhi'] + dy):
                return 'point %s outside the view %s' % ((x, y), v)
        return ''

    def grid_ok(grid, n, v):
        """'' when the arrows start on the n x n grid of the view, else why"""
        if len(grid) != 4 * n * n:
            return 'count %d arrows' % (len(grid) // 4)
        xs = sorted({round(grid[k], 6) for k in range(0, len(grid), 4)})
        ys = sorted({round(grid[k + 1], 6) for k in range(0, len(grid), 4)})
        if len(xs) != n or len(ys) != n:
            return '%d x %d distinct starts' % (len(xs), len(ys))
        if abs(xs[0] - v['xlo']) > 1e-4 * (v['xhi'] - v['xlo']) or abs(ys[0] - v['ylo']) > 1e-4 * (v['yhi'] - v['ylo']):
            return 'first start %s, view %s' % ((xs[0], ys[0]), v)
        return ''

    try:
        evs, _ = collect5(is_done)
        hello5 = next((e for e in evs if e.get('ev') == 'hello'), {})
        check('hello lists the nullclines and dfield features',
              {'nullcline.curves', 'direction_field.field'} <= set(hello5.get('features', [])), str(hello5.get('features')))
        evs = after({'cmd': 'events.subscribe', 'events': ['nullcline.curves', 'direction_field.field']})
        nc, df = of(evs, 'nullcline.curves'), of(evs, 'direction_field.field')
        check('data sends both at once, empty, for window 1',
              len(nc) == 1 and len(df) == 1 and nc[0]['win'] == 'main' and nc[0]['x'] == [] and nc[0]['frozen'] == []
              and df[0]['grid'] == [] and df[0]['flows'] == [] and not of(evs, 'plot.series'), str(evs)[:300])

        evs = after({'cmd': 'nullcline.compute'})
        nc, v = of(evs, 'nullcline.curves'), last_state(evs)['view']
        n0 = nc[0] if nc else {}
        check('Nullcline/New: the event names V and W, colors #f06400 and #00e100 (XPPAUT\'s 2 and 7)',
              len(nc) == 1 and n0['xname'] == 'V' and n0['yname'] == 'W' and n0['xcolor'] == '#f06400' and n0['ycolor'] == '#00e100',
              str(nc)[:300])
        why = (segments_ok(n0.get('x', []), v) or segments_ok(n0.get('y', []), v)) if n0 else 'no event'
        check('... its x- and y-nullclines are whole segments inside the view', not why, why)
        evs = after({'cmd': 'window.redraw'})
        check('a redraw draws them again and sends nothing', not of(evs, 'nullcline.curves') and not of(evs, 'direction_field.field'))

        evs = after({'cmd': 'direction_field.compute', 'grid': 16, 'scaled': True})
        df, v = of(evs, 'direction_field.field'), last_state(evs)['view']
        d0 = df[0] if df else {}
        check('Dir.field/Scaled: dfield has a 17 x 17 grid, scaled, in the curve\'s color',
              len(df) == 1 and d0['n'] == 17 and d0['scaled'] == 1 and d0['color'] == 'foreground'
              and len(d0['grid']) == 4 * 289 and len(d0['speed']) == 289, str(df)[:300])
        why = grid_ok(d0.get('grid', []), 17, v) if d0 else 'no event'
        check('... its arrows start on the 17 x 17 grid of the view', not why, why)
        check('... unit directions', all(abs(d0['grid'][k + 2] ** 2 + d0['grid'][k + 3] ** 2 - 1) < 1e-5
                                         for k in range(0, len(d0.get('grid', [])), 4)) if d0 else False)

        evs = after({'cmd': 'nullcline.freeze'})
        nc = of(evs, 'nullcline.curves')
        ncx = nc[0]['x'] if nc else []
        check('Nullcline/Freeze/Freeze: the frozen nullclines are in the event',
              len(nc) == 1 and len(nc[0]['frozen']) == 1 and nc[0]['frozen'][0]['x'] == nc[0]['x']
              and nc[0]['frozen'][0]['y'] == nc[0]['y'], str(nc)[:300])

        evs = after({'cmd': 'window.clear'})
        nc, df = of(evs, 'nullcline.curves'), of(evs, 'direction_field.field')
        check('Erase clears them: both events empty',
              len(nc) == 1 and nc[0]['x'] == [] and nc[0]['frozen'] == [] and len(df) == 1 and df[0]['grid'] == [],
              str(evs)[:300])
        evs = after({'cmd': 'window.redraw'})
        nc, df = of(evs, 'nullcline.curves'), of(evs, 'direction_field.field')
        check('a redraw draws the nullclines again (not the field Erase turned off)',
              len(nc) == 1 and len(nc[0]['x']) > 0 and len(nc[0]['frozen']) == 1 and not df, str(evs)[:300])

        evs = after({'cmd': 'direction_field.flow', 'grid': 5})
        df = of(evs, 'direction_field.field')
        fl = df[0]['flows'] if df else []
        xs = fl[0]['x'] if fl else []
        starts = [0] + [i + 1 for i, a in enumerate(xs) if a is None]
        check('Dir.field/Flow: one curve of 72 trajectories (6 x 6, forward and back), finite points',
              len(fl) == 1 and fl[0]['color'] == 'foreground' and len(starts) == 72 and len(xs) == len(fl[0]['y'])
              and all(a is None or abs(a) < 1e6 for a in xs), '%d curves, %d trajectories, %d points'
              % (len(fl), len(starts), len(xs)))
        check('... each trajectory starts on the grid',
              bool(fl) and all(abs((xs[s] + 0.6) / 0.36 - round((xs[s] + 0.6) / 0.36)) < 1e-4 for s in starts),
              str([xs[s] for s in starts][:8]))

        evs = after({'cmd': 'events.subscribe', 'events': ['nullcline.curves', 'direction_field.field'], 'encoding': 'f32'})
        nc, df = of(evs, 'nullcline.curves'), of(evs, 'direction_field.field')
        same = False
        if nc and df and fl:
            same = (nc[0].get('enc') == 'f32' and df[0].get('enc') == 'f32'
                    and same_floats(values({'data': nc[0]['x']}, 'f32'), values({'data': ncx}, None))
                    and same_floats(values({'data': df[0]['flows'][0]['x']}, 'f32'), values({'data': xs}, None)))
        check('enc f32: the same values as base64 float32', same, str(evs)[:200])
        after({'cmd': 'events.unsubscribe', 'events': ['nullcline.curves', 'direction_field.field']})
        evs = after({'cmd': 'events.subscribe', 'events': ['plot.series']})
        check('not asked for: neither is sent', not of(evs, 'nullcline.curves') and not of(evs, 'direction_field.field'))
    finally:
        stop_server(proc5, run5, send5)


check_phase_data()


# "Use this view" (docs/ui-v2.md T9, GitHub issue #18, W60): the keys
# Window/Window (w w) and its form's four numbers set the active window's axes
# (graf_par.cpp user_window), so state.view, "plots" and a PostScript export
# all agree with them afterward. The `view` command that used to do it is gone
# (an unknown command).
def check_view():
    proc6, run6, send6, collect6, _ = launch_server()
    collect6(is_done)  # startup hello/state/done
    send6(cmd='events.subscribe', events=['plot.shown'])
    collect6(is_done)

    def view_keys(xlo, xhi, ylo, yhi):
        """Window/Window answered with the four numbers; returns (plots or
        None, message-error text or None, state.view) of the events up to done"""
        send6(cmd='window.set_bounds',x_min=xlo,x_max=xhi,y_min=ylo,y_max=yhi)
        got,_=collect6(is_done)
        pl = next((e for e in got if e.get('ev') == 'plot.shown'), None)
        msg = next((e.get('error') for e in got if e.get('ev') in ('session.message', 'done') and 'error' in e), None)
        st = last_state(got)
        return pl, msg, st and st.get('view')

    def axes(v):
        return v and (v['xlo'], v['xhi'], v['ylo'], v['yhi'])

    try:
        pl, msg, view = view_keys(-100, 100, -100, 100)
        w = pl and next((x for x in pl['windows'] if x['win'] == 'main'), None)
        check('Window/Window sets the axes of the window: plots reflects them',
              msg is None and axes(w) == (-100, 100, -100, 100), str(w))
        check('... and state.view matches, for the active window',
              view is not None and view['win'] == 'main' and axes(view) == (-100, 100, -100, 100), str(view))

        # the command the page's "Use this view" button used to send is gone
        send6(cmd='view', window='main', xlo=-1, xhi=1, ylo=-1, yhi=1)
        evs, _ = collect6(is_done)
        msg5 = next((e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), None)
        check('the view command is gone: an unknown command', msg5 is not None and 'Unknown command' in msg5, str(msg5))
        check('... and leaves the axes unchanged', axes(last_state(evs).get('view')) == (-100, 100, -100, 100))

        # Graphic stuff/Postscript (key g, then its submenu's p): a menu,
        # then a form for the PS parameters (answered with its own
        # defaults), then a file to write; the written file's axes come
        # from the same MyGraph Window/Window set, so its tick labels
        # ("%g" of the boundary, Box_axis/draw_xtics/draw_ytics in
        # axes2.cpp) are the boundary values themselves, -100 and 100 (a
        # symmetric [-100,100] range makes make_tics() choose a 20-wide
        # tic, which lands exactly on the boundary).
        psname='t9view.pdf'
        send6(cmd='plot.export',format='pdf',file=psname)
        collect6(is_done)
        pspath = os.path.join(run6, psname)
        ps = ''
        if os.path.exists(pspath):
            with open(pspath, encoding='latin-1') as f:
                ps = f.read()
        check('the PDF file was written', ps.startswith('%PDF-1.4'))
        check("its axes use the new view: the boundary tick labels (-100, 100) appear in the file's text",
              '(-100) Tj' in ps and '(100) Tj' in ps, str(len(ps)))
    finally:
        stop_server(proc6, run6, send6)



# 3D plots turned by the client (docs/ui-v2.md T14, GitHub issue #18, W60):
# the key 3 (3d-params) and its form, with Theta and Phi answered with the
# angles web2 settled on after projecting the box itself and turning it
# locally, set the active window's angles and redraw it, so "plots" and
# state.view.theta/phi agree. The `view3d` command that used to do it is gone
# (an unknown command). lorenz.odex sets axes=3d and phi=60 (theta stays the
# default 45).
def check_view3d():
    proc7, run7, send7, collect7, _ = launch_server(ode='examples/ode/lorenz.odex')
    evs0, _ = collect7(is_done, timeout=30 * SLOW)
    view0 = last_state(evs0) and last_state(evs0)['view']
    check('lorenz.odex opens a 3D window at its @ phi=60 (theta the default 45)',
          view0 is not None and view0['three'] == 1 and view0['theta'] == 45 and view0['phi'] == 60, str(view0))

    send7(cmd='events.subscribe', events=['plot.shown'])
    collect7(is_done)

    def turn(theta, phi):
        """key 3, its form answered with theta and phi (the rest as offered);
        returns (plots or None, message-error text or None, state.view)"""
        send7(cmd='plot.set_3d_view',theta=theta,phi=phi)
        got,_=collect7(is_done)
        pl = next((e for e in got if e.get('ev') == 'plot.shown'), None)
        msg = next((e.get('error') for e in got if e.get('ev') in ('session.message', 'done') and 'error' in e), None)
        st = last_state(got)
        return pl, msg, st and st.get('view')

    def angles(v):
        return v and (v['theta'], v['phi'])

    try:
        pl, msg, view = turn(10, -20)
        w = pl and next((x for x in pl['windows'] if x['win'] == 'main'), None)
        check('3d-params sets the angles of the window: plots reflects them',
              msg is None and w is not None and (w['theta'], w['phi']) == (10, -20), str(w))
        check('... and state.view.theta/phi matches, for the active window',
              view is not None and view['win'] == 'main' and angles(view) == (10, -20), str(view))

        # the command the page used to send is gone
        send7(cmd='view3d', window='main', theta=0, phi=0)
        evs, _ = collect7(is_done)
        msg2 = next((e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), None)
        check('the view3d command is gone: an unknown command', msg2 is not None and 'Unknown command' in msg2, str(msg2))
        check('... and leaves the angles unchanged', angles(last_state(evs)['view']) == (10, -20))
    finally:
        stop_server(proc7, run7, send7)



# Marks as data (docs/protocol.md "The plot as data", docs/ui-v2.md T8): the
# equilibria Sing pts marks, Text,etc's text, arrows and markers, and frozen
# curves, as the classic window shows them: a redraw draws the labels,
# objects and frozen curves again but not the equilibria, Erase clears them
# all, a deleted one goes at once.
def check_marks():
    proc6, run6, send6, collect6, _ = launch_server()
    of = lambda evs, name: [e for e in evs if e.get('ev') == name]

    def after(cmd):
        send6(**cmd)
        return collect6(is_done, timeout=30 * SLOW)[0]

    def marks_of(evs):
        m = of(evs, 'plot.marks')
        return m[-1] if len(m) == 1 else None

    def near(a, b, tol):
        return a is not None and b is not None and abs(a - b) <= tol

    try:
        evs, _ = collect6(is_done)
        hello6 = next((e for e in evs if e.get('ev') == 'hello'), {})
        check('hello lists the marks feature', 'plot.marks' in hello6.get('features', []), str(hello6.get('features')))
        evs = after({'cmd': 'events.subscribe', 'events': ['plot.marks', 'plot.shown', 'plot.series']})
        m = marks_of(evs)
        check('data sends marks at once, empty, for window 1',
              m is not None and m['win'] == 'main' and m['equilibria'] == [] and m['text'] == [] and m['arrows'] == []
              and m['markers'] == [] and m['frozen'] == [], str(of(evs, 'plot.marks'))[:300])
        curve = of(evs, 'plot.shown')[0]['windows'][0]['curves'][0]

        evs = after({'cmd': 'run.initial'})
        ser = whole_series(evs)
        v = last_state(evs)['view']
        px = (v['xhi'] - v['xlo']) / abs(v['right'] - v['left']) * 1.5
        py = (v['yhi'] - v['ylo']) / abs(v['bottom'] - v['top']) * 1.5
        check('an integration sends no marks', bool(ser) and not of(evs, 'plot.marks'))
        cols = {c['col']: c['data'] for c in ser[-1]['columns']} if ser else {}

        typed = r'\1a\0-point \{2*3}'
        evs = after(dict(cmd='annotation.add_text', x=-.3, y=.5, text=typed, text_size=3, style='bold', color='#ffcd00'))
        m = marks_of(evs)
        t = m['text'] if m else []
        check('Text,etc/Text: a text mark with its text (\\{expr} filled in), size, style, color and position',
              len(t) == 1 and t[0]['text'] == r'\1a\0-point 6' and t[0]['source'] == typed and t[0]['size'] == 3
              and t[0]['font'] == 0 and t[0]['style'] == 'bold' and t[0]['color'] == '#ffcd00'
              and near(t[0]['x'], -0.3, px) and near(t[0]['y'], 0.5, py), str(m)[:300])
        asks = of(evs, 'ask')
        check('W517: typed annotation has no navigation asks', not asks)
        check('W227: hello.text says what a text takes',
              hello6.get('text') == {'max_length': 1000, 'size_max': 4, 'default_size': 2} and hello6.get('text_styles') == ['normal', 'bold', 'italic', 'bold_italic'],
              str(hello6.get('text')))
        tid = t[0]['id'] if t else -1

        # W227, W513: the annotation command edits what is given, moves it, adds and deletes, by id
        def result_of(evs):
            return next((e.get('result', {}) for e in of(evs, 'done')), {})

        def ann(op, **fields):
            cmd = {'cmd': 'annotation.' + op, **fields}
            if 'id' in cmd: cmd['annotation_id'] = cmd.pop('id')
            if op in ('add_text', 'add_arrow', 'add_pointer', 'add_marker', 'list', 'delete_all'): cmd.setdefault('window', 'main')
            evs = after(cmd)
            return evs, marks_of(evs), [e.get('error', '') for e in of(evs, 'done') if e.get('status') == 'error']
        _, m, errs = ann(op='edit', id=tid, color='#0000ff')
        t = m['text'] if m else []
        check('W227: annotation edit of a text with only a color changes only the color',
              len(t) == 1 and t[0]['color'] == '#0000ff' and t[0]['style'] == 'bold' and t[0]['size'] == 3 and t[0]['source'] == typed
              and not errs, str((m, errs))[:300])
        ann(op='edit', id=tid, text='moved', text_size=0, style='bold_italic', color='foreground')
        _, m, errs = ann(op='move', id=tid, new_x=0.25, new_y=0.75)
        t = m['text'] if m else []
        check('W227: annotation edit changes the text, size, style, color and move its position',
              len(t) == 1 and t[0]['text'] == 'moved' and t[0]['source'] == 'moved' and t[0]['size'] == 0
              and t[0]['style'] == 'bold_italic' and t[0]['color'] == 'foreground' and t[0]['id'] == tid and near(t[0]['x'], 0.25, 1e-6)
              and near(t[0]['y'], 0.75, 1e-6) and not errs, str((m, errs))[:300])
        for what, fields, want in [
                ('a size above 4', dict(op='edit', id=tid, text_size=9), 'must be at most 4'),
                ('a style that is no name', dict(op='edit', id=tid, style='4'), 'Invalid choice'),
                ('a color that is none', dict(op='edit', id=tid, color='banana'), 'must be a CSS color name'),
                ('a color that is a number', dict(op='edit', id=tid, color=3), 'must be text'),
                ('a size that is not whole', dict(op='edit', id=tid, text_size=1.5), 'a whole number'),
                ('an empty text', dict(op='edit', id=tid, text=''), 'not empty'),
                ('a text of 1001 characters', dict(op='edit', id=tid, text='x' * 1001), 'at most 1000'),
                ('a move to a position that is not a number', dict(op='move', id=tid, new_x='left', new_y=0), 'must be a finite number'),
                ('a move with no position', dict(op='move', id=tid), 'Missing argument "new_x"'),
                ('an edit of an id there is not', dict(op='edit', id=7777), 'no annotation with that id'),
                ('a delete of an id there is not', dict(op='delete', id=7777), 'no annotation with that id'),
                ('a move of an id there is not', dict(op='move', id=7777, new_x=0, new_y=0), 'no annotation with that id'),
                ('an id that is not a number', dict(op='delete', id='a'), 'must be a whole number'),
                ('an add with no position', dict(op='add_text', text='a'), 'Missing argument "x"'),
                ('an add with no text', dict(op='add_text', x=0, y=0), 'Missing argument "text"'),
                ('a window it has not', dict(op='list', window='graph_8'), 'Unknown window')]:
            evs, m, errs = ann(**fields)
            check('W227: annotation refuses %s, naming it, and changes nothing' % what,
                  m is None and len(errs) == 1 and want in errs[0], str((m, errs))[:300])
        evs, m, errs = ann(op='add_text', text=r'%a\{2*3}', x=0.5, y=-0.5, text_size=4, style='italic', color='#00e100c0')
        t = m['text'] if m else []
        added = next((x for x in t if x['id'] != tid), None)
        added_ev = result_of(evs)
        check('W227: annotation add_text: a new label with its look, a % text stored as its value, its id reported',
              len(t) == 2 and added and added['text'] == added['source'] and added['text'] == 'a6'
              and added['size'] == 4 and added['style'] == 'italic' and added['color'] == '#00e100c0' and not errs
              and added_ev.get('id') == added['id'] and added['id'] > tid, str((m, errs))[:300])
        _, m, errs = ann(op='delete', id=added['id'] if added else -1)
        check('W227: annotation delete removes that label only', m is not None and [x['id'] for x in m['text']] == [tid] and not errs,
              str((m, errs))[:300])
        ann(op='edit', id=tid, text=typed, text_size=3, style='bold', color='#ffcd00')
        _, m, errs = ann(op='move', id=tid, new_x=-0.3, new_y=0.5)
        check('W227: ... and the first label is as Text left it', m is not None and len(m['text']) == 1
              and m['text'][0]['text'] == r'\1a\0-point 6' and not errs, str((m, errs))[:300])

        evs = after(dict(cmd='annotation.add_pointer', tip_x=.1, tip_y=.2, tail_x=.6, tail_y=.8, size=.2, color='#c8c800'))
        m = marks_of(evs)
        a = m['arrows'] if m else []
        check('Text,etc/Pointer: an arrow mark from the first point to the second, its size and color',
              len(a) == 1 and a[0]['kind'] == 'pointer' and a[0]['size'] == 0.2 and a[0]['color'] == '#c8c800'
              and near(a[0]['x1'], 0.1, px) and near(a[0]['y1'], 0.2, py) and near(a[0]['x2'], 0.6, px)
              and near(a[0]['y2'], 0.8, py) and len(m['text']) == 1, str(m)[:300])

        evs = after(dict(cmd='annotation.add_marker', x=.9, y=.1, shape='diamond', color='#00e100', size=2))
        m = marks_of(evs)
        k = m['markers'] if m else []
        check('Text,etc/Marker: a marker mark with its shape, size, color and position',
              len(k) == 1 and k[0]['shape'] == 'diamond' and k[0]['size'] == 2 and k[0]['color'] == '#00e100'
              and near(k[0]['x'], 0.9, px) and near(k[0]['y'], 0.1, py), str(m)[:300])

        # W513: every annotation kind has an id, listed, edited, moved and deleted by it, in plot coordinates
        pid, kid = (a[0]['id'] if a else -1), (k[0]['id'] if k else -1)
        check('W513: the pointer and the marker have ids of their own, none the text\'s',
              len({tid, pid, kid}) == 3 and min(tid, pid, kid) >= 0, str((tid, pid, kid)))
        evs, _, errs = ann(op='list')
        ls = [result_of(evs)]
        check('W513: annotation list sends every text, arrow and marker of the window with its id',
              len(ls) == 1 and ls[0].get('window') == 'main' and [x['id'] for x in ls[0]['text']] == [tid]
              and [x['id'] for x in ls[0]['arrows']] == [pid] and [x['id'] for x in ls[0]['markers']] == [kid]
              and ls[0]['arrows'][0]['kind'] == 'pointer' and ls[0]['markers'][0]['shape'] == 'diamond' and not errs, str(ls)[:300])
        _, m, errs = ann(op='move', id=pid, new_x=0.3, new_y=0.4)
        ar = m['arrows'][0] if m else {}
        check('W513: move of a pointer by id puts its tip there and the tail the same way off (data coordinates)',
              near(ar.get('x1'), 0.3, 1e-6) and near(ar.get('y1'), 0.4, 1e-6) and near(ar.get('x2'), 0.8, 2e-3)
              and near(ar.get('y2'), 1.0, 2e-3) and not errs, str((m, errs))[:300])
        _, m, errs = ann(op='edit', id=pid, size=0.5, color='#ff0000')
        ar = m['arrows'][0] if m else {}
        check('W513: edit of a pointer by id changes its size and color',
              ar.get('size') == 0.5 and ar.get('color') == '#ff0000' and ar.get('id') == pid and not errs, str((m, errs))[:300])
        _, m, errs = ann(op='move', id=kid, new_x=0.6, new_y=0.2)
        _, m, errs = ann(op='edit', id=kid, shape='plus', size=3, color='#0000ff')
        mk = m['markers'][0] if m else {}
        check('W513: move and edit of a marker by id change its position, shape, size and color',
              mk.get('shape') == 'plus' and mk.get('size') == 3 and mk.get('color') == '#0000ff' and mk.get('id') == kid
              and near(mk.get('x'), 0.6, 1e-6) and near(mk.get('y'), 0.2, 1e-6) and not errs, str((m, errs))[:300])
        for what, fields, want in [('a shape it has not', dict(op='edit', id=kid, shape='star'), 'Invalid choice'),
                                   ('a negative size', dict(op='edit', id=pid, size=-1), 'at least 0'),
                                   ('an arrow with the tip on the tail', dict(op='add_arrow', tip_x=1, tip_y=1, tail_x=1, tail_y=1), 'the same point'),
                                   ('an arrow with no tail', dict(op='add_pointer', tip_x=1, tip_y=1), 'Missing argument "tail_x"'),
                                   ('a marker with no position', dict(op='add_marker', shape='box'), 'Missing argument "x"')]:
            _, m, errs = ann(**fields)
            check('W513: annotation refuses %s' % what, m is None and len(errs) == 1 and want in errs[0], str((m, errs)))
        evs, m, errs = ann(op='add_arrow', tip_x=0.1, tip_y=0.1, tail_x=0.2, tail_y=0.3, color='#00c8c8')
        new_arrow = result_of(evs).get('id', -1)
        evs, m, errs = ann(op='add_marker', shape='circle', x=0.5, y=0.5)
        new_marker = result_of(evs).get('id', -1)
        check('W513: add_arrow and add_marker report ids no other annotation has; the arrow keeps its look',
              len({tid, pid, kid, new_arrow, new_marker}) == 5 and m is not None and len(m['arrows']) == 2 and len(m['markers']) == 2
              and next((x for x in m['arrows'] if x['id'] == new_arrow), {}).get('kind') == 'arrow'
              and next((x for x in m['arrows'] if x['id'] == new_arrow), {}).get('color') == '#00c8c8', str((m, errs))[:300])
        _, m, errs = ann(op='delete', id=new_marker)
        _, m, errs = ann(op='delete', id=new_arrow)
        _, m, errs = ann(op='delete', id=7777)
        check('W513: delete by id removes only that arrow or marker; the others keep their ids',
              m is None and not [e for e in errs if 'no annotation' not in e], str(errs))
        evs, m, _ = ann(op='list')
        ls = result_of(evs)
        check('... the pointer, marker and text are as they were, with the same ids',
              [x['id'] for x in ls['text']] == [tid] and [x['id'] for x in ls['arrows']] == [pid]
              and [x['id'] for x in ls['markers']] == [kid], str(ls)[:300])
        # no caps: more than 50 texts and 400 arrows and markers
        ids = []
        for i in range(60):
            evs, _, _ = ann(op='add_text', text='t%d' % i, x=i / 100, y=0.5)
            ids += [result_of(evs).get('id', -1)]
        for i in range(450):
            evs, _, _ = ann(op='add_marker', shape='box', x=i / 1000, y=0.1) if i % 2 else ann(op='add_arrow', tip_x=0, tip_y=0, tail_x=i / 1000 + 0.1, tail_y=0.3)
            ids += [result_of(evs).get('id', -1)]
        evs, _, errs = ann(op='list')
        ls = result_of(evs)
        check('W513: no cap of 50 texts or 400 arrows and markers: 61 texts and 452 arrows and markers are kept, ids all different',
              len(ls['text']) == 61 and len(ls['arrows']) + len(ls['markers']) == 452 and len(set(ids)) == 510 and not errs,
              str((len(ls['text']), len(ls['arrows']), len(ls['markers']), len(set(ids)))))
        for i in ids:
            send6(cmd='annotation.delete', annotation_id=i)
            collect6(is_done, timeout=30 * SLOW)
        evs, _, _ = ann(op='list')
        ls = result_of(evs)
        check('... and deleting them leaves the first three', [len(ls[k]) for k in ('text', 'arrows', 'markers')] == [1, 1, 1], str(ls)[:200])

        evs = after(dict(cmd='plot.freeze_curve', color='#ffcd00', draw='line', dash='solid', width=1, marker='circle', marker_size=3, key='first run', name='frz1'))
        m = marks_of(evs)
        f = m['frozen'] if m else []
        check('Graphic stuff/Freeze: a frozen curve equal to the series at freeze time, its key and color',
              len(f) == 1 and f[0]['key'] == 'first run' and f[0]['name'] == 'frz1' and f[0]['color'] == '#ffcd00'
              and f[0]['draw'] == 'line' and f[0]['dash'] == 'solid' and f[0]['width'] == 1 and values({'data': f[0]['x']}, None) == cols.get(curve['x']) and values({'data': f[0]['y']}, None) == cols.get(curve['y'])
              and len(f[0]['x']) > 2, str(m)[:300])

        got = after({'cmd': 'equilibrium.find'})
        eq = next(iter(of(got, 'equilibrium.found')), None)
        m = marks_of(got)
        q = m['equilibria'] if m else []
        vals = [val for _, val in eq['values']] if eq else []
        check("Sing pts: an equilibrium mark at the equilibrium's values of the plotted variables",
              eq is not None and len(q) == 1 and near(q[0]['x'], vals[curve['x'] - 1], 1e-12)
              and near(q[0]['y'], vals[curve['y'] - 1], 1e-12), '%s vs %s' % (q, vals))
        check('... its type and symbol as the stability says',
              len(q) == 1 and q[0]['symbol'] == {'stable': 'circle', 'unstable': 'box', 'saddle': 'triangle'}[q[0]['type']]
              and (q[0]['type'] == 'stable') == (eq['cplus'] + eq['rplus'] == 0)
              and (q[0]['type'] == 'saddle') == (eq['cplus'] + eq['rplus'] > 0 and eq['cminus'] + eq['rminus'] > 0),
              '%s, %s' % (q, eq and eq['type']))
        check('... the other marks unchanged', m is not None and len(m['text']) == 1 and len(m['frozen']) == 1)

        evs = after({'cmd': 'window.redraw'})
        m = marks_of(evs)
        check('a redraw draws text, objects and frozen curves again, not the equilibrium (as the classic window)',
              m is not None and m['equilibria'] == [] and len(m['text']) == 1 and len(m['arrows']) == 1
              and len(m['markers']) == 1 and len(m['frozen']) == 1, str(m)[:300])
        evs = after({'cmd': 'window.redraw'})
        check('... and a second one sends nothing', not of(evs, 'plot.marks'))

        evs = after({'cmd': 'events.subscribe', 'events': ['plot.marks'], 'encoding': 'f32'})
        m = marks_of(evs)
        check('enc f32: the frozen curve as base64 float32, the same values',
              m is not None and m.get('enc') == 'f32' and len(m['frozen']) == 1 and bool(f)
              and same_floats(values({'data': m['frozen'][0]['x']}, 'f32'), values({'data': f[0]['x']}, None)),
              str(m)[:200])
        after({'cmd': 'events.subscribe', 'events': ['plot.marks']})

        evs = after(dict(cmd='plot.delete_all_frozen'))
        m = marks_of(evs)
        check('Freeze/Remove all: the frozen curve goes at once', m is not None and m['frozen'] == []
              and len(m['text']) == 1, str(m)[:300])

        evs = after({'cmd': 'window.clear'})
        m = marks_of(evs)
        check('Erase clears every mark',
              m is not None and not any(m[k] for k in ('equilibria', 'text', 'arrows', 'markers', 'frozen')),
              str(m)[:300])
        evs = after({'cmd': 'window.redraw'})
        m = marks_of(evs)
        check('... a redraw brings the text and objects back', m is not None and len(m['text']) == 1
              and len(m['arrows']) == 1 and len(m['markers']) == 1, str(m)[:300])
        evs = after(dict(cmd='annotation.delete_all'))
        m = marks_of(evs)
        check('Text,etc/Delete all deletes them', m is not None and m['text'] == [] and m['arrows'] == []
              and m['markers'] == [], str(m)[:300])
        after({'cmd': 'events.unsubscribe', 'events': ['plot.marks']})
        evs = after({'cmd': 'events.subscribe', 'events': ['plot.series']})
        evs += after({'cmd': 'equilibrium.find'})
        check('not asked for: no marks', not of(evs, 'plot.marks'))
    finally:
        stop_server(proc6, run6, send6)


def check_ani_data():
    """The animation as data (docs/protocol.md "The animation as data",
    docs/ui-v2.md T13): tools/gui_test.ani (one of every command) on lecar.
    Each frame event's primitives are in unit coordinates of the dimension
    box, colors as #rrggbb or foreground; the player's step, seek and Go
    send the frames they show, Go at most 25 a second and always its last
    one."""
    proc6, run6, send6, collect6, _ = launch_server()
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gui_test.ani'), run6)
    of = lambda evs, name: [e for e in evs if e.get('ev') == name]
    frames = lambda evs: [e for e in evs if e.get('ev') == 'animation.frame']
    states = lambda evs: [e for e in evs if e.get('ev') == 'animation.state']

    def answered(pending):
        got = []
        while True:
            evs, e = collect6(lambda e: e.get('ev') in ('ask', 'done'), timeout=60 * SLOW)
            got += evs
            if e is None or e['ev'] == 'done':
                return got
            send6(cmd='answer', id=e['id'], **(pending.pop(0) if pending else {'ok': 0}))


    ani_commands = {'go': ('animation.play', {}), 'reset': ('animation.reset', {}), 'step': ('animation.step', {'n': 'rows'}),
                    'seek': ('animation.seek', {'pos': 'row'}), 'speed': ('animation.set_speed', {})}
    def ani(op, *answers, **kw):
        if op == 'file': send6(cmd='animation.load', file=answers[0]['file'])
        elif op == 'grab': send6(cmd='animation.grab_point')
        else:
            name, renamed = ani_commands[op]
            send6(cmd=name, **{renamed.get(k,k):v for k,v in kw.items()})
        return answered([])

    named = {'foreground', '#ff0000', '#f06400', '#ffa500', '#ffcd00', '#c8c800', '#c8eb4b', '#00e100', '#00c8c8', '#0000ff', '#a020f0'}

    def colors_ok(f):
        """'' when every primitive's color is `foreground` or a #rrggbb, else why"""
        for p in f['prims']:
            c = p[4] if p[0] in ('dot', 'text') else p[5]
            if not (c == 'foreground' or (isinstance(c, str) and len(c) == 7 and c[0] == '#')):
                return 'color %r of %s' % (c, p)
        return ''

    def in_unit(f):
        """None when every coordinate is in [0,1] but a line's (a line may leave the box), else what"""
        for p in f['prims']:
            if p[0] == 'line':
                continue
            pts = [(p[1], p[2])] + ([(p[3], p[4])] if p[0] == 'rect' else [])
            for u, v in pts:
                if not (0 <= u <= 1 and 0 <= v <= 1):
                    return '%s at %s' % (p, (u, v))
        return None

    try:
        evs, _ = collect6(is_done)
        hello = of(evs, 'hello')
        check('ani data: hello lists the ani feature', bool(hello) and 'animation.frame' in hello[0].get('features', []))
        send6(cmd='events.subscribe', events=['animation.frame'])
        evs, _ = collect6(is_done)
        check('ani data: no frame before one is drawn', not frames(evs))
        send6(cmd='run.initial')
        collect6(is_done)
        send6(cmd='animation.open')
        evs = answered([])
        check('ani data: animation.open opens the animation window',
              any(e.get('open') == 1 for e in states(evs)) or any(e.get('ev') == 'window.created' and e.get('win') == 'animation' for e in evs))
        evs = ani('file', {'file': 'gui_test.ani'})
        fr, st = frames(evs), states(evs)
        check('ani data: loading an animation shows its first frame', len(fr) == 1 and fr[0]['pos'] == 0
              and fr[0]['rows'] == 601 and bool(st) and st[-1]['loaded'] == 1, str(evs)[-400:])
        if not fr:
            return
        f0 = fr[0]
        native_path = os.path.join(run6, 'gui_test.anix')
        check('W520: opening .ani writes its native companion once', os.path.isfile(native_path))
        native_events = ani('file', {'file': 'gui_test.anix'})
        native_frames = frames(native_events)
        check('W520: the native animation reproduces the imported frame data',
              bool(native_frames) and native_frames[-1]['prims'] == f0['prims'], str(native_events)[-300:])
        with open(os.path.join(run6, 'bad.anix'), 'w') as f:
            f.write(versioned_anix('options { speed: 7 }\nline { x1: 0, y1: 0, x2: absent, y2: 1 }\n'))
        refused = ani('file', {'file': 'bad.anix'})
        errors = [e for e in refused if e.get('error')]
        check('W520: a refused native animation names its line and preserves the frame',
              len(errors) == 1 and errors[0].get('file') == 'bad.anix' and errors[0].get('line') == 3
              and not frames(refused) and all(e['speed'] == 5 for e in states(refused)), str(refused)[-600:])
        check('ani data: the frame names its box, window, speed and time',
              f0['dim'] == [-0.6, -0.1, 0.4, 0.6] and (f0['w'], f0['h']) == (280, 350) and f0['speed'] == 5
              and f0['skip'] == 1 and f0['t'] == 0, str({k: v for k, v in f0.items() if k != 'prims'}))
        kinds = sorted({p[0] for p in f0['prims']})
        check('ani data: every kind of primitive (line, rect, circle, ellipse, dot, text)',
              kinds == ['circle', 'dot', 'ellipse', 'line', 'rect', 'text'], str(kinds))
        check('ani data: frame 0 has a primitive per drawing command of the .ani, colors as #rrggbb or foreground',
              len(f0['prims']) == 13 and not colors_ok(f0), '%d primitives %s' % (len(f0['prims']), colors_ok(f0)))
        check('ani data: its coordinates are in [0,1] (only a line may leave the box)',
              in_unit(f0) is None, str(in_unit(f0)))
        spectral = [p for p in f0['prims'] if p[0] == 'circle' and p[5] not in named]
        check('ani data: a color of the color map is #rrggbb (fcircle ...;w)', len(spectral) == 1, str(spectral))

        evs = ani('step', n=1)
        fr = frames(evs)
        check('ani data: step sends the next frame, moved on from frame 0', len(fr) == 1 and fr[0]['pos'] == 1
              and fr[0]['t'] > 0 and fr[0]['prims'] != f0['prims'] and not colors_ok(fr[0]), str(fr)[:300])
        evs = ani('seek', pos=300)
        fr = frames(evs)
        bad = in_unit(fr[-1]) if fr else 'no frame'
        check('ani data: seek sends the frame it lands on, in unit coordinates',
              bool(fr) and fr[-1]['pos'] == 300 and bad is None, str(bad))
        evs = ani('speed', ms=20)
        check('ani data: speed sets the delay between frames', bool(states(evs)) and states(evs)[-1]['speed'] == 20,
              str(states(evs)))
        evs = ani('go')
        fr = frames(evs)
        # rows 300 to 600, 20 ms apart (6 s): at most 25 frames a second is far fewer than the 300 rows shown
        check('ani data: Go sends frames as it plays, at most 25 a second, and its last one',
              3 <= len(fr) < 300 and fr[-1]['pos'] == 600 and all(a['pos'] < b['pos'] for a, b in zip(fr, fr[1:])),
              '%d frames, last %s' % (len(fr), fr and fr[-1]['pos']))
        check('ani data: the last frame of Go is whole: in unit coordinates, its colors, the comets grown',
              bool(fr) and in_unit(fr[-1]) is None and not colors_ok(fr[-1])
              and len(fr[-1]['prims']) > len(f0['prims']),
              str(fr and (in_unit(fr[-1]), colors_ok(fr[-1]), len(fr[-1]['prims']))))

        # W177: one sequence choice, then derived PPM names, even across 601 rows.
        ani('reset')
        ani('speed', ms=1)
        send6(cmd='animation.export', output='frames', file='sequence.ppm')
        saved, file_asks = [], 0
        while True:
            evs, ask = collect6(lambda e: is_ask(e) or is_done(e), timeout=60 * SLOW)
            saved += [e for e in evs if e.get('ev') == 'session.saved' and e.get('saved')]
            if not ask or is_done(ask): break
            if ask.get('kind') == 'pixels':
                send6(cmd='answer', id=ask['id'], **pixels(ask))
            elif ask.get('kind') == 'file':
                file_asks += 1
                send6(cmd='answer', id=ask['id'], ok=0)
            else:
                send6(cmd='answer', id=ask['id'], key='y')
        check('W177: 601 animation PPM frames need no further destination picker',
              file_asks == 0 and len(saved) == 601 and saved[0]['file'] == 'sequence_0000.ppm'
              and saved[-1]['file'] == 'sequence_0600.ppm', str((file_asks, len(saved), saved[-1:])))

        # grab: the grab point's cross (the last two black lines), hit in unit coordinates
        evs = ani('grab')
        fr = frames(evs)
        check('ani data: Grab shows the grab points', bool(fr) and states(evs)[-1]['grab'] == 1, str(states(evs)))
        cross = [p for p in (fr[-1] if fr else f0)['prims'] if p[0] == 'line' and p[5] == 'foreground'][-2:]
        if len(cross) == 2:
            cx, cy = (cross[1][1] + cross[1][3]) / 2, (cross[1][2] + cross[1][4]) / 2
            xlo, ylo, xhi, yhi = f0['dim']
            send6(cmd='animation.grab_point', x=xlo + cx * (xhi - xlo), y=ylo + cy * (yhi - ylo))
            evs = answered([])
            done = [e for e in evs if e.get('ev') == 'done']
            check('ani data: animation.grab_point at the point in the animation\'s coordinates grabs it',
                  bool(states(evs)) and states(evs)[-1]['grab'] == 0 and done and done[-1].get('result') == {'grabbed': True},
                  str(states(evs)) + str(done))
        else:
            check('ani data: animation.grab_point at the point in the animation\'s coordinates grabs it', False,
                  'no grab cross drawn')

        send6(cmd='events.unsubscribe', events=ALL_EVENTS)
        collect6(is_done)
        evs = ani('step', n=1)
        check('ani data: not asked for, no frame is sent', not frames(evs) and bool(states(evs)), str(evs)[:200])
    finally:
        stop_server(proc6, run6, send6)

def check_fit_retained_runs():
    """Window/Fit takes the bounds of the live data and of every retained run
    in 2D and in 3D alike: a first run that grows far past the live one is
    inside the fitted box."""
    zeq = "\nz'=a*z\ninit z=1"
    for dims, extra, plot in ((2, '', ''), (3, zeq, ', curves: [ { x: x, y: y, z: z } ], axes.kind: 3, axes.z_min: 0, axes.z_max: 10')):
        d = tempfile.mkdtemp(prefix='xppfit')
        ode = os.path.join(d, 'fit.odex')
        with open(ode, 'w') as f:
            f.write(versioned("par a=2\nx'=a*x\ny'=a*y\ninit x=1,y=1" + extra + "\noptions { integration: { total_time: 1, dt: .1 }, "
                    "plot: { axes.x_min: 0, axes.x_max: 1, axes.y_min: 0, axes.y_max: 1" + plot + " } }\n"))
        proc, run, snd, col, _ = launch_server(ode=ode)

        try:
            col(is_done, timeout=60 * SLOW)
            snd(cmd='events.subscribe', events=['plot.series', 'plot.shown'])
            col(is_done)
            snd(cmd='run.initial')
            col(is_done)
            snd(cmd='value.set_parameters', values={'a': 0.1})
            col(is_done)
            snd(cmd='run.initial')
            col(is_done)
            snd(cmd='window.fit'); evs,_=col(is_done)
            snd(cmd='events.subscribe', events=['plot.series', 'plot.shown'])
            evs, _ = col(is_done)
            w = next((x for e in evs if e.get('ev') == 'plot.shown' for x in e['windows'] if x['win'] == 'main'), {})
            box = w.get('box', {})
            grown = 7.3  # the first run ends near e^2, far past the live run's 1.1
            check('Fit includes a retained run that extends past the live one (%dD)' % dims,
                  box.get('ymax', 0) >= grown and (dims == 2 or (box.get('xmax', 0) >= grown and box.get('zmax', 0) >= grown)), str(box))
        finally:
            stop_server(proc, run, snd)
            shutil.rmtree(d, ignore_errors=True)


check_view()
check_view3d()
check_fit_retained_runs()
check_marks()
check_ani_data()
# autoX's info strip and stability circle as data (docs/protocol.md "The autoX
# diagram as data", `autoxinfo`), and a grab answered with a point of the
# diagram's data (`point`). lecar's steady-state branch from its "hopf" fixed
# point, then the periodic branch from the Hopf point, as
# examples/recordings/lecar_autox.recx does it.
def autox_scratch(p):
    """the private scratch directories of server process p (xpp::files::make_temp_dir): autoX's, in its model folder's .xppautx/tmp, and a
    recording replay's, in the system's temp folder"""
    return scratch_dirs(p.run_dir, p.pid, replay=True)


NUM = r'([-+]?\d\.\d+E[-+]\d+)'


def printed_stability(p):
    """(branch, point) -> the eigenvalues or multipliers autoX printed for it
    (its fort.9, kept as <model>.d in its scratch directory), the last printing"""
    out = {}
    for d in autox_scratch(p):
        for f in glob.glob(os.path.join(d, '*.d')):
            with open(f) as fh:
                for line in fh:
                    m = re.match(r'\s*(\d+)\s+(\d+)\s+(Eigenvalue|Multiplier)\s*(\d+)\s*' + NUM + r'\s*' + NUM + r'\s*$',
                                 line)
                    if m:
                        key = (int(m.group(1)), int(m.group(2)))
                        if int(m.group(4)) == (1 if m.group(3) == 'Eigenvalue' else 0):  # the first of a printing
                            out[key] = []
                        out.setdefault(key, []).append([float(m.group(5)), float(m.group(6))])
    return out


def strip_matches(info, diag):
    """None when autoxinfo's point is the diagram data's point it names (branch, point, the
    parameter as the diagram's x), else why not"""
    if not 0 <= info['point'] < len(diag):
        return 'point %d of %d' % (info['point'], len(diag))
    p = diag[info['point']]
    if (abs(p[0]), p[1]) != (info['br'], info['pt']):
        return 'br/pt %s vs %s' % (p[:2], (info['br'], info['pt']))
    x = info['par'][0]['value']
    if abs(p[3] - x) > 1e-6 * max(1, abs(x)):
        return 'x %r vs %s %r' % (p[3], info['par'][0]['name'], x)
    return None


def close_pairs(a, b, tol):
    """two lists of [re, im] the same within tol (relative to 1 or more), in any order"""
    if a is None or b is None or len(a) != len(b):
        return False
    rest = list(b)
    for x in a:
        k = next((i for i, y in enumerate(rest) if abs(x[0] - y[0]) <= tol * max(1, abs(y[0]))
                  and abs(x[1] - y[1]) <= tol * max(1, abs(y[1]))), None)
        if k is None:
            return False
        rest.pop(k)
    return True


def diagram_view_name(evs, view):
    if isinstance(view, str):
        return view
    names = next((e['names'] for e in reversed(evs) if e.get('ev') == 'autox.diagram' and e.get('op') == 'views'), ['diagram_1'])
    return names[view] if view < len(names) else 'diagram_%d' % (view + 1)


def rebuild_diagram(evs, pts, view=0):
    """view `view`'s diagram data after these events: (br, pt, ty, x, y, y2, from) per point"""
    for e in evs:
        if e.get('ev') != 'autox.diagram' or e.get('view') != diagram_view_name(evs, view):
            continue
        if e['op'] == 'reset':
            del pts[e['keep']:]
        elif e['op'] == 'add':
            del pts[e['from']:]
            for r in e['runs']:
                for i, x in enumerate(r['x']):
                    pts.append((r['br'], r['pt'] + i, r['ty'], x, r['y'][i], (r.get('y2') or r['y'])[i],
                                r.get('from', 0) if i == 0 else 0))
    return pts


def lecar_to_autox(snd, col):
    """Apply hopf, find its equilibrium and start autoX through registry commands."""
    result=[]
    for command in [dict(cmd='set.apply',name='hopf',scope='all'),
                    dict(cmd='equilibrium.find'),
                    dict(cmd='initial_conditions.set_from_equilibrium'),dict(cmd='autox.open'),dict(cmd='autox.run',kind='equilibrium')]:
        snd(**command)
        evs,_=col(is_done,timeout=60*SLOW)
        result.extend(evs)
    return result


def infos(evs):
    return [e for e in evs if e.get('ev') == 'autox.info']


# XPP_NO_THROTTLE (core/xpp_job.h): every throttled flush happens, so the
# autoxinfo events are each state the strip passes through on any machine,
# not the few a 0.1 s rate limit happens to catch (W49: a redraw's passage
# of the circle over every point showed only on a slow runner)
NO_THROTTLE = {'XPP_NO_THROTTLE': '1'}


def check_autoxinfo():
    pa, ra, snda, cola, _ = launch_server(NO_THROTTLE)
    pb, rb, sndb, colb, _ = launch_server(NO_THROTTLE)
    try:
        cola(is_done)
        colb(is_done)
        snda(cmd='events.subscribe', events=['autox.info'])
        evs, _ = cola(is_done)
        check('autoxinfo: sent at once after data, empty before autoX',
              [(e['info'], e['stab']) for e in infos(evs)] == [(None, None)], str(infos(evs)))
        evs = lecar_to_autox(snda, cola)
        diag_a = rebuild_diagram(evs, [])
        runs = [r for e in evs if e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for r in e['runs']]
        check('W118: every diagram run says whether it is stable and periodic, as its ty (1..4) is',
              runs and all(r.get('stable') == (r['ty'] in (1, 3)) and r.get('periodic') == (r['ty'] in (3, 4))
                           for r in runs), str([(r['ty'], r.get('stable'), r.get('periodic')) for r in runs])[:300])
        got = infos(evs)
        stab = got[-1]['stab'] if got else None
        last = diag_a[-1] if diag_a else None
        pr = printed_stability(pa).get(last[:2]) if last else None
        check("autoxinfo: after a run, the circle is its last point's (e^eigenvalue), as autoX printed it",
              stab is not None and got[-1]['info'] is None and stab['periodic'] == 0 and len(stab['circle']) == 2
              and close_pairs(stab['eig'], pr, 2e-5), '%s vs %s' % (got[-1:], pr))
        evs = lecar_to_autox(sndb, colb)
        diag_b = rebuild_diagram(evs, [])
        check('autoxinfo: a client that did not ask gets none', not infos(evs))

        snda(cmd='autox.grab')
        evs, ask = cola(lambda e: e.get('ev') == 'ask')
        got = infos(evs)
        info = got[-1]['info'] if got else None
        check("autoxinfo: Grab sends the strip of the point under the cursor (the first), the diagram data's point",
              info is not None and info['point'] == 0 and info['br'] == 1 and info['pt'] == 1
              and strip_matches(info, diag_a) is None, info and strip_matches(info, diag_a) or str(got))
        check('W118: the strip says whether its point is stable and periodic, as its type is',
              info is not None and info.get('stable') == (info['type'] in (1, 3))
              and info.get('periodic') == (info['type'] in (3, 4)), str(info))
        snda(cmd='answer', id=ask['id'], key='Tab')
        evs, ask = cola(lambda e: e.get('ev') == 'ask')
        got = infos(evs)
        info, stab = (got[-1]['info'], got[-1]['stab']) if got else (None, None)
        check('autoxinfo: Tab to the Hopf point: its strip', info is not None and info['sym'] == 'hopf'
              and info['lab'] > 0 and strip_matches(info, diag_a) is None, info and strip_matches(info, diag_a) or str(got))
        hb = info
        printed = printed_stability(pa)
        pr = printed.get((1, hb['pt'])) if hb else None
        check("autoxinfo: the Hopf point's eigenvalues are what autoX printed for it, a pair on the imaginary axis",
              stab is not None and stab['periodic'] == 0 and len(stab['circle']) == 2 and close_pairs(stab['eig'], pr, 2e-5)
              and all(abs(e[0]) < 1e-3 and abs(e[1]) > 0.1 for e in stab['eig']), '%s vs %s' % (stab, pr))
        check('autoxinfo: the circle is e^eigenvalue', stab is not None and all(
            abs(complex(*z) - cmath.exp(complex(*e))) < 1e-9 for z, e in zip(stab['circle'], stab['eig'])))
        # a point of the data by its index moves the cursor there
        snda(cmd='answer', id=ask['id'], point=5)
        evs, ask = cola(lambda e: e.get('ev') == 'ask')
        got = infos(evs)
        info, stab = (got[-1]['info'], got[-1]['stab']) if got else (None, None)
        p5 = diag_a[5] if len(diag_a) > 5 else None
        pr = printed.get((info['br'], info['pt'])) if info else None
        check('grab by point: the cursor goes to point 5 of the data, its strip and eigenvalues',
              info is not None and p5 is not None and info['point'] == 5 and (info['br'], info['pt']) == p5[:2]
              and strip_matches(info, diag_a) is None and stab is not None and close_pairs(stab['eig'], pr, 2e-5),
              '%s %s %s' % (info, p5, pr))
        snda(cmd='answer', id=ask['id'], point=100000, key='Return')
        evs, ask = cola(lambda e: e.get('ev') == 'ask' or is_done(e))
        check('grab by point: a point the data do not have is ignored, and so is its key',
              ask is not None and ask.get('ev') == 'ask' and not infos(evs), str(evs)[:300])
        # take the Hopf point by its index, in one answer; the other server by its keys
        snda(cmd='answer', id=ask['id'], point=hb['point'], key='Return')
        evs, end = cola(is_done)
        check('grab by point: point and Return take it in one answer', end is not None
              and not any(e.get('ev') == 'ask' for e in evs), str(evs)[:300])
        sndb(cmd='autox.grab')
        for k in ['Tab', 'Return']:
            evs, ask = colb(lambda e: e.get('ev') == 'ask')
            sndb(cmd='answer', id=ask['id'], key=k)
        colb(is_done)
        run_evs = []
        for snd, col, diag in ((snda, cola, diag_a), (sndb, colb, diag_b)):
            # W338: keep the circle fixture short. W341 (#402) also preserves
            # the restored solution's multipliers at a failed-step MX endpoint.
            snd(cmd='autox.configure_numerics', **{'limits.steps': 20})
            evs, _ = col(is_done)
            check('W338: the short periodic circle fixture is configured',
                  not any(e.get('ev') in ('session.message', 'done') and 'error' in e for e in evs), str(evs)[-300:])
            snd(cmd='autox.run', kind='periodic', label=hb['lab'])
            evs, _ = col(is_done, timeout=120 * SLOW)
            rebuild_diagram(evs, diag)
            run_evs = run_evs or evs
        per = [p for p in diag_a if p[0] == 2]
        check('grab by point, then Run: the periodic branch is the one grabbing by keys gives',
              len(per) == 20 and diag_a == diag_b, '%d periodic points; %d vs %d points' % (len(per), len(diag_a), len(diag_b)))
        check('diagram: the periodic branch says it started from the Hopf label (from)',
              per and per[0][6] == hb['lab'] and all(p[6] == 0 for p in per[1:]), str(per[:2]))
        got = infos(run_evs)
        stab = got[-1]['stab'] if got else None
        pr = printed_stability(pa).get(per[-1][:2]) if per else None
        check("autoxinfo: after the periodic run, the circle holds its last point's Floquet multipliers, as autoX printed them",
              stab is not None and stab['periodic'] == 1 and 'eig' not in stab and close_pairs(stab['circle'], pr, 2e-5)
              and any(abs(complex(*z) - 1) < 1e-3 for z in stab['circle']), '%s vs %s' % (stab, pr))
        snda(cmd='window.redraw')
        evs, _ = cola(is_done)
        check('autoxinfo: a redraw sends none (nothing it shows changed, nor on its way)', not infos(evs),
              '%d events, the first %s' % (len(infos(evs)), str(infos(evs)[:1])[:300]))
        # a redraw after a grab: the strip and the circle stay the grabbed point's (W49: the circle
        # used to move to the diagram's last point, under the grabbed point's info)
        snda(cmd='autox.grab')
        evs, ask = cola(lambda e: e.get('ev') == 'ask')
        snda(cmd='answer', id=ask['id'], point=5, key='Return')
        evs, _ = cola(is_done)
        snda(cmd='window.redraw')
        evs, _ = cola(is_done)
        sent = infos(evs)
        snda(cmd='events.subscribe', events=['autox.info'])  # sends what it holds, changed or not
        evs, _ = cola(is_done)
        got = infos(evs)
        info, stab = (got[-1]['info'], got[-1]['stab']) if got else (None, None)
        pr = printed.get((info['br'], info['pt'])) if info else None
        check("autoxinfo: a redraw after a grab sends none, and the strip and circle stay the grabbed point's",
              not sent and info is not None and info['point'] == 5 and strip_matches(info, diag_a) is None
              and stab is not None and stab['periodic'] == 0 and close_pairs(stab['eig'], pr, 2e-5),
              '%d sent; %s %s vs %s' % (len(sent), info, stab, pr))
        snda(cmd='autox.pick', x=0.125, y=-0.25)
        evs, _ = cola(is_done)
        hint = [e.get('autox') for e in evs if e.get('ev') in ('session.message', 'done') and 'autox' in e]
        check('auto point in data coordinates shows exactly those', hint and hint[-1] == 'x=0.125,y=-0.25', str(hint))
        snda(cmd='window.close', window='diagram_1')
        evs, _ = cola(is_done)
        got = infos(evs)
        check('autoxinfo: closing autoX empties it', got and got[-1]['info'] is None and got[-1]['stab'] is None, str(got))
    finally:
        stop_server(pa, ra, snda)
        stop_server(pb, rb, sndb)


check_autoxinfo()


# W151: a file dialog starts in the model's folder, never in autoX's scratch
# folder: the ask's `dir` (the process's current folder) after an autoX run
def check_dialog_folder_after_autox():
    p, r, snd, col, _ = launch_server(NO_THROTTLE)
    try:
        col(is_done)
        want = os.path.realpath(r)

        def ask_dir(keys):
            snd(cmd='recording.open', play=False, file_picker=True)
            evs, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30*SLOW)
            directory = ask.get('dir') if ask and is_ask(ask) else None
            if directory is not None:
                snd(cmd='answer', id=ask['id'], ok=0)
                col(is_done)
            return ask, directory
        ask, d = ask_dir(['f', 'y'])
        check('W151: a file ask before autoX starts in the model folder',
              ask and d and os.path.realpath(d) == want, str(d))
        lecar_to_autox(snd, col)
        scratch = autox_scratch(p)
        ask, d = ask_dir(['f', 'y'])
        check('W151: a file ask after an autoX run still starts in the model folder, not in autoX scratch folder',
              ask and scratch and d and os.path.realpath(d) == want and
              not any(os.path.realpath(d).startswith(os.path.realpath(x)) for x in scratch), str(d) + ' ' + str(scratch))
        # a replay runs in a scratch folder of its own: its dialogs still start in the model's
        snd(cmd='recording.start')
        col(is_done, timeout=30 * SLOW)
        snd(cmd='recording.add_note', note='note')
        col(is_done, timeout=30 * SLOW)
        snd(cmd='recording.stop', file='dlg')
        col(is_done, timeout=30 * SLOW)
        snd(cmd='recording.open', play=False, file='dlg.recx')
        evs, ask = col(lambda e: e.get('ev') == 'ask' or is_done(e), timeout=30 * SLOW)
        if ask and ask.get('ev') == 'ask':
            snd(cmd='answer', id=ask['id'], key='d')
            col(is_done, timeout=30 * SLOW)
        ask, d = ask_dir(['f', 'y'])
        scratch = autox_scratch(p)
        check('W151: a file ask in a replayed recording starts in the folder of the recording, not in the replay scratch folder',
              ask and scratch and d and os.path.realpath(d) == want and
              not any(os.path.realpath(d).startswith(os.path.realpath(x)) for x in scratch), str(d) + ' ' + str(scratch))
        # a later dialog of one kind starts where the last of its kind was answered
        sub = os.path.join(r, 'sub')
        os.mkdir(sub)
        snd(cmd='recording.open', play=False, file_picker=True)
        _, ask = col(lambda e: e.get('ev') == 'ask' and e.get('kind') == 'file', timeout=30 * SLOW)
        snd(cmd='answer', id=ask['id'], file=os.path.join(sub, 'x.recx'), replace=1)
        col(is_done, timeout=30 * SLOW)
        ask, d = ask_dir(['f', 'y'])
        check('W151: a file dialog starts in the folder of the file of its kind last chosen',
              ask and d and os.path.realpath(d) == os.path.realpath(sub), str(d))
    finally:
        stop_server(p, r, snd)


check_dialog_folder_after_autox()


def check_play_export_folders():
    """W786 (#866): during Play an export answers with the full path of the file it wrote, in the replay's scratch folder when
    the command gives its name (no question); a page's export (file_picker) asks where, starting in the model's own folder
    (the launch folder here), never the replay's scratch folder, and the file is written there."""
    p, r, snd, col, _ = launch_server(NO_THROTTLE)
    try:
        col(is_done)
        want = os.path.realpath(r)
        snd(cmd='recording.start')
        col(is_done, timeout=30 * SLOW)
        snd(cmd='recording.add_note', note='note')
        col(is_done, timeout=30 * SLOW)
        snd(cmd='recording.stop', file='exprec')
        col(is_done, timeout=30 * SLOW)
        snd(cmd='recording.open', play=False, file='exprec.recx')
        evs, ask = col(lambda e: e.get('ev') == 'ask' or is_done(e), timeout=30 * SLOW)
        if ask and ask.get('ev') == 'ask':
            snd(cmd='answer', id=ask['id'], key='d')
            col(is_done, timeout=30 * SLOW)
        snd(cmd='session.export_info', file='info_rec.txt')
        evs, _ = col(is_done, timeout=30 * SLOW)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        full = (done.get('result') or {}).get('file', '')
        check('W786: an export with its file given writes it (in the replay) and answers with the full path of that file',
              done.get('status') == 'ok' and os.path.isabs(full) and os.path.basename(full) == 'info_rec.txt'
              and os.path.isfile(full) and os.path.realpath(full) != os.path.join(want, 'info_rec.txt'), str(done)[:400])
        snd(cmd='session.export_info', file_picker=True)
        evs, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        check('W786: a page export during Play asks where, starting in the model folder (not the scratch or the recording folder)',
              ask and is_ask(ask) and ask.get('kind') == 'file' and ask.get('mode') == 'write' and ask.get('file', '').endswith('.txt')
              and os.path.realpath(ask.get('dir', '')) == want, str(ask)[:400])
        snd(cmd='answer', id=ask['id'], file='pick_rec.txt', replace=0)
        evs, _ = col(is_done, timeout=30 * SLOW)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        full = (done.get('result') or {}).get('file', '')
        check('W786: the name typed in the dialog is written in the model folder, and the answer names that path',
              done.get('status') == 'ok' and os.path.realpath(full) == os.path.join(want, 'pick_rec.txt')
              and os.path.isfile(os.path.join(want, 'pick_rec.txt')), str(done)[:400] + ' ' + want)
    finally:
        stop_server(p, r, snd)


check_play_export_folders()


def check_browser_save_scratch():
    """W786 (round 3, #866): a browser save's answer with scratch names the file the core writes into a scratch folder (under the
    model's .xppautx), never the model's folder; the answer names that path. A cancelled answer writes nothing."""
    p, r, snd, col, _ = launch_server(NO_THROTTLE)
    try:
        col(is_done)
        snd(cmd='session.export_info', file_picker=True)
        _, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        snd(cmd='answer', id=ask['id'], file='fig1.txt', scratch=True)
        evs, _ = col(is_done, timeout=30 * SLOW)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        full = (done.get('result') or {}).get('file', '')
        check('W786: a browser save writes its file into a scratch folder: the answer names it, the model folder has no copy',
              done.get('status') == 'ok' and os.path.basename(full) == 'fig1.txt' and os.path.isabs(full)
              and os.path.isfile(full) and '.xppautx' in full and not os.path.exists(os.path.join(r, 'fig1.txt')), str(done)[:400])
        snd(cmd='session.export_info', file_picker=True)
        _, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        snd(cmd='answer', id=ask['id'], file='', scratch=True)
        evs, _ = col(is_done, timeout=30 * SLOW)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        check('W786: a browser save the user cancels writes nothing: no file in the model folder or a new scratch file',
              not os.path.exists(os.path.join(r, 'fig1.txt')) and not os.path.exists(os.path.join(os.path.dirname(full), 'info.txt')),
              str(done)[:400])
        # a picture is read back for its size by the same path (a scratch folder's is a full path, not a name in the model's folder)
        snd(cmd='plot.export', format='pdf', file_picker=True)
        _, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        snd(cmd='answer', id=ask['id'], file='fig2.pdf', scratch=True)
        evs, _ = col(is_done, timeout=30 * SLOW)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        full = (done.get('result') or {}).get('file', '')
        check('W786: a browser picture is written into the scratch folder and its size read back from that full path',
              done.get('status') == 'ok' and os.path.basename(full) == 'fig2.pdf' and os.path.getsize(full) > 0
              and (done.get('result') or {}).get('bytes_written') == os.path.getsize(full) and not os.path.exists(os.path.join(r, 'fig2.pdf')),
              str(done)[:400])
    finally:
        stop_server(p, r, snd)


check_browser_save_scratch()







# autoX's options as data (docs/protocol.md "autoX's options as data", T22):
# the autoxoptions event holds what the autoX forms show, and `auto` `set`
# writes the same fields, checked, all or nothing.
def settings_of(evs):
    got = [e for e in evs if e.get('ev') == 'autox.options']
    return got[-1] if got else None


NUM_KEYS = ['mesh.intervals', 'limits.steps', 'output.every', 'mesh.collocation_points', 'step.initial', 'step.min', 'step.max', 'limits.parameter_min', 'limits.parameter_max', 'limits.norm_min', 'limits.norm_max', 'newton.parameter_tolerance', 'newton.state_tolerance', 'newton.special_point_tolerance',
            'mesh.adapt_every', 'max_branch_switches', 'one_way_branch_switch', 'output.detail', 'newton.max_location_iterations', 'newton.max_iterations', 'newton.full_after_steps', 'step.adapt_every', 'suppress_branch_points', 'follow_all_branches']


def check_autoxoptions():
    pa, ra, snda, cola, _ = launch_server()
    pb, rb, sndb, colb, _ = launch_server()
    try:
        cola(is_done)
        colb(is_done)

        def autox_errors(events):
            return [e['error'] for e in events if e.get('ev') in ('session.message', 'done') and 'error' in e]

        def autox_set(**c):
            """the old one-command set as the registry's commands (marks, then the Numerics and the axes), stopping at an error"""
            commands = []
            marks = c.get('marks')
            if isinstance(marks, list) and all(isinstance(m, list) and len(m) == 2 for m in marks):
                commands.append(dict(cmd='autox.configure_marks', parameters=[m[0] for m in marks], values=[m[1] for m in marks]))
            elif 'marks' in c:
                commands.append(dict(cmd='autox.configure_marks', marks=marks))
            numerics = dict(c.get('numerics', {}))
            if 'special_points' in c:
                numerics['special_points'] = c['special_points']
            if 'numerics' in c or 'special_points' in c:
                commands.append(dict(cmd='autox.configure_numerics', **numerics))
            if 'axes' in c:
                rename = {'plot': 'plot_type', 'var': 'variable', 'par1': 'parameter1', 'par2': 'parameter2', 'xmin': 'x_min', 'xmax': 'x_max', 'ymin': 'y_min', 'ymax': 'y_max'}
                commands.append(dict(cmd='autox.configure_axes', **{rename.get(k, k): v for k, v in c['axes'].items()}))
            if 'pars' in c:
                commands.append(dict(cmd='autox.configure_axes', pars=c['pars']))
            if 'threads' in c:
                commands.append(dict(cmd='settings.configure', group='general', values={'threads': '"auto"' if c['threads'] == 'auto' else str(c['threads'])}))
            evs = []
            for command in commands:
                snda(**command)
                more, _ = cola(is_done)
                evs += more
                if autox_errors(more):
                    break
            return evs, settings_of(evs), autox_errors(evs)

        snda(cmd='events.subscribe', events=['autox.options'])
        evs, _ = cola(is_done)
        st = settings_of(evs)
        check('autoxoptions: sent at once after data, before autoX is open', st is not None
              and sorted(st['numerics']) == sorted(NUM_KEYS) and 'pars' not in st
              and st['axes']['par1'] == 'iapp', str(st)[:300])
        rules = st.get('rules', {}) if st else {}
        check('W118: autoxoptions carries each Numerics rule with the message its refusal says, the pairs and the step',
              sorted(rules) == sorted(NUM_KEYS) and rules['mesh.collocation_points'].get('min') == 2 and rules['mesh.collocation_points'].get('max') == 7
              and isinstance(st['numerics']['suppress_branch_points'], bool) and rules['suppress_branch_points'].get('boolean') is True
              and rules['mesh.collocation_points'].get('integer') is True and rules['step.min'].get('positive') is True
              and rules['step.initial'].get('nonzero') is True and rules['max_branch_switches'].get('min') == 0
              and rules['output.detail'].get('choices') == ['none', 'little', 'normal', 'start_jacobian', 'extensive', 'debugging']
              and rules['mesh.collocation_points'].get('message') == 'Mesh collocation points must be a whole number from 2 to 7'
              and [(p['lo'], p['hi'], p['strict']) for p in st.get('pairs', [])]
              == [('step.min', 'step.max', False), ('limits.parameter_min', 'limits.parameter_max', True), ('limits.norm_min', 'limits.norm_max', True)]
              and st.get('step', {}).get('key') == 'step.initial', str(st and (st.get('pairs'), st.get('step')))[:300])
        point_keys = ('bogdanov_takens', 'cusp', 'zero_hopf', 'generalized_hopf', 'resonance_1_1', 'resonance_1_2', 'resonance_1_3', 'resonance_1_4', 'fold_flip', 'fold_neimark_sacker', 'flip_neimark_sacker', 'double_neimark_sacker')
        check('W364: named detection booleans enabled by default', st.get('special_points') == dict.fromkeys(point_keys, True))
        for value in (False, True):
            events, current, errors = autox_set(special_points={'generalized_hopf': value})
            check('W364: registry applies GH '+str(value), not errors and current['special_points']['generalized_hopf'] is value)
        snda(cmd='events.subscribe', events=['hello', 'autox.options'])
        window_events, _ = cola(is_done)
        window_hello = next((e for e in window_events if e.get('ev') == 'hello'), {})
        check('W339: autoX has no Parameter form or pars field', 'pars' not in st
              and 'param' not in str(window_hello.get('windows', {}).get('autox', {})))
        evs, unchanged, errs = autox_set(pars=['iapp'])
        check('W339: removed pars command is rejected atomically', len(errs)==1 and 'pars' in errs[0] and unchanged is None)
        evs, all_axes, errs = autox_set(axes={'par1':'gk'})
        check('W339: Axes accepts a parameter beyond the old eight', not errs and all_axes and all_axes['axes']['par1']=='gk')
        autox_set(axes={'par1':'iapp'})
        check('autoxoptions: no Mark values at first', st['marks'] == [])
        evs, st2, errs = autox_set(numerics={'output.every': 40})
        check('autoxoptions: typed numerics emits current values', not errs and st2['numerics']['output.every'] == 40)

        # the set: every part, then read back through the forms
        p0, p1 = 'iapp', 'gca'
        evs, st3, errs = autox_set(numerics={'limits.steps': 12, 'step.initial': -0.01}, axes={'plot': 'norm', 'var': 'W', 'par1': p1},
                                  marks=[[p0, 0.25], ['T', 30]])
        check('auto set: numerics, pars, axes and marks set, the event says so', not errs and st3
              and st3['numerics']['limits.steps'] == 12 and st3['numerics']['step.initial'] == -0.01
              and st3['axes']['plot'] == 'norm' and st3['axes']['var'] == 'W' and st3['axes']['par1'] == p1
              and st3['marks'] == [[p0, 0.25], ['T', 30]], '%s %s' % (errs, st3))
        # W331: protocol and legacy forms agree beyond all previous mark capacities.
        many_marks = [['T', 100 + i] for i in range(128)]
        evs, many, errs = autox_set(marks=many_marks)
        check('W331: protocol sets 128 marks', not errs and many and many['marks'] == many_marks)
        for bad_marks in (many_marks[:-1] + [['unknown', 0]], 'bad', [['T', 1, 2]]):
            evs, changed, errs = autox_set(numerics={'limits.steps': 99}, marks=bad_marks)
            check('W331: bad mark command rejects its numerics too', len(errs) == 1 and changed is None)
        snda(cmd='events.subscribe', events=['autox.options'])
        unchanged = settings_of(cola(is_done)[0])
        check('W331: options stayed intact after bad forms and sets',
              unchanged and unchanged['marks'] == many_marks and unchanged['numerics']['limits.steps'] == 12)
        autox_set(marks=st3['marks'])

        # refused: bad values change nothing, and say why
        for bad, why in (({'numerics': {'suppress_branch_points': 1}}, 'must be boolean'), ({'numerics': {'suppress_branch_points': 'true'}}, 'must be boolean'),
                         ({'numerics': {'mesh.collocation_points': 9}}, 'Mesh collocation points'), ({'numerics': {'mesh.intervals': 1.5}}, 'mesh.intervals'),
                         ({'numerics': {'limits.steps': 30, 'step.min': 0}}, 'Step min'), ({'numerics': {'limits.parameter_min': 5, 'limits.parameter_max': 1}}, 'Limits parameter min'),
                         ({'numerics': {'step.initial': -0.9, 'step.max': 0.5}}, 'The size of Step initial must be from Step min to Step max'),
                         ({'numerics': {'step.min': 0.5, 'step.max': 1, 'step.initial': 0.1}}, 'The size of Step initial must be from Step min to Step max'),
                         ({'numerics': {'limits.steps': 'many'}}, 'limits.steps'), ({'pars': ['nosuch']}, 'pars'),
                         ({'axes': {'par1': 'nosuch'}}, 'nosuch'),
                         ({'axes': {'var': 'nosuch'}}, 'nosuch'), ({'axes': {'plot': 'sideways'}}, 'sideways'), ({'axes': {'plot': 7}}, 'plot_type'),
                         ({'axes': {'xmin': 1, 'xmax': 0}}, 'Xmin'), ({'marks': [['W', 1]]}, 'W')):
            evs, st4, errs = autox_set(**bad)
            check('auto set %s is refused with an error naming %s, nothing changes' % (json.dumps(bad), why),
                  len(errs) == 1 and why in errs[0] and st4 is None, '%s %s' % (errs, st4))
        evs, boolean_set, errs = autox_set(numerics={'suppress_branch_points': True})
        check('W499: SuppBP accepts and publishes a boolean',
              not errs and boolean_set and boolean_set['numerics']['suppress_branch_points'] is True)
        autox_set(numerics={'suppress_branch_points': False})
        evs, st4, errs = autox_set(numerics={'mesh.collocation_points': 9})
        check('W118: a refused value says the message the event gave its rule',
              errs == ['mesh.collocation_points=9: ' + rules.get('mesh.collocation_points', {}).get('message', '?')], str(errs))

        # a set changes the next run: Nmax 12 against the default on the other server
        evs, st6, errs = autox_set(numerics={'limits.steps': 12}, axes={'plot': 'maximum_and_minimum', 'var': 'V', 'par1': p0}, marks=[])
        evs_a = lecar_to_autox(snda, cola)
        evs_b = lecar_to_autox(sndb, colb)
        na, nb = len(rebuild_diagram(evs_a, [])), len(rebuild_diagram(evs_b, []))
        check('auto set: Nmax 12 makes the next run stop at 12 points (the default goes on to %d)' % nb,
              not errs and na == 12 and nb > 12, '%s: %d vs %d points' % (errs, na, nb))
        # W155: Reload keeps autoX's options without an options file.
        before_reload = settings_of(autox_set(numerics={'limits.steps': 41}, marks=many_marks)[0])
        snda(cmd='session.reload_model')
        reload_ask = cola(lambda e: e.get('ev') == 'ask')[1]
        snda(cmd='answer', id=reload_ask['id'], key='d')
        cola(is_done)
        snda(cmd='events.subscribe', events=['autox.options'])
        after_reload = settings_of(cola(is_done)[0])
        check('W155: Reload keeps autoX numerics, parameters, axes and marks without an options file',
              before_reload is not None and after_reload is not None
              and all(before_reload[k] == after_reload[k] for k in ('numerics', 'axes', 'marks')),
              str(after_reload))

    finally:
        stop_server(pa, ra, snda)
        stop_server(pb, rb, sndb)


check_autoxoptions()


# Why a branch ended (T23, docs/protocol.md "The autoX diagram as data",
# autoxinfo's "stop"): tools/models/autox_stop.odex's line of steady states run
# into each limit in turn, one fresh server each, and a Stop.
STOP_ODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'autox_stop.odex')


def autox_stop_run(numerics, abort=False):
    """a steady-state run of autox_stop.odex with these Numerics: (the last autoxinfo's stop, the run's points)"""
    p, r, snd, col, _ = launch_server(ode=STOP_ODE)
    try:
        col(is_done)
        snd(cmd='events.subscribe', events=['autox.info'])
        col(is_done)
        snd(cmd='autox.open')
        col(is_done)
        snd(cmd='autox.configure_numerics', **numerics)
        evs, _ = col(is_done)
        errs = [e['error'] for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        if errs: return {'errors': errs}, 0
        snd(cmd='autox.run', kind='equilibrium')
        evs = []
        if abort:
            evs, _ = col(lambda e: e.get('ev') == 'autox.diagram' and e.get('op') == 'add', timeout=30 * SLOW)
            snd(cmd='run.stop')
        more, _ = col(is_done, timeout=60 * SLOW)
        evs += more
        got = infos(evs)
        return (got[-1].get('stop') if got else None), len(rebuild_diagram(evs, []))
    finally:
        stop_server(p, r, snd)


def check_autox_stop():
    wide = {'limits.parameter_min': -0.5, 'limits.parameter_max': 0.9, 'limits.norm_min': -1, 'limits.norm_max': 100, 'limits.steps': 200}
    for numerics, why, text, abort in (
            ({**wide, 'limits.parameter_max': 0.5}, 'limits.parameter_max', 'parameter a reached limits.parameter_max (0.5)', False),
            ({**wide, 'limits.parameter_min': -0.3, 'step.initial': -0.01}, 'limits.parameter_min', 'parameter a reached limits.parameter_min (-0.3)', False),
            ({**wide, 'limits.norm_max': 0.3}, 'limits.norm_max', 'the norm reached limits.norm_max (0.3)', False),
            ({**wide, 'limits.steps': 5}, 'limits.steps', 'the branch reached limits.steps (5)', False),
            ({**wide, 'limits.parameter_max': 10}, 'noconv-min', 'no convergence even at the smallest step (step.min 0.001; newton.max_iterations 7, newton.parameter_tolerance 0.0001, newton.state_tolerance 0.0001)', False),
            ({**wide, 'limits.parameter_max': 10, 'step.adapt_every': 0}, 'noconv-fixed', 'no convergence with a fixed step size (step.adapt_every 0; newton.max_iterations 7, newton.parameter_tolerance 0.0001, newton.state_tolerance 0.0001)', False),
            ({**wide, 'limits.steps': 1000000, 'step.initial': 1e-7, 'step.min': 1e-8, 'step.max': 1e-7}, 'user', 'by the user (Stop)', True)):
        stop, n = autox_stop_run(numerics, abort)
        ok = isinstance(stop, dict) and stop.get('why') == why and stop.get('text') == text and stop.get('br') == 1
        if ok and why in ('limits.parameter_max', 'limits.parameter_min', 'limits.norm_max'):
            ok = abs(stop['limit'] - numerics[why]) < 1e-9 and (
                stop['value'] < stop['limit'] if why == 'limits.parameter_min' else stop['value'] > stop['limit'])
        if ok and why == 'limits.steps':
            ok = stop['pt'] == 5 and n == 5
        if ok and why == 'user':
            ok = 1 < stop['pt'] < 1000000
        check('autoxinfo stop: %s ends the branch with "%s"' % (why, text), ok, '%s (%d points)' % (stop, n))


check_autox_stop()


def check_autox_points_limit():
    """W432 (#494): Nmax is a loop bound, not an allocation: 10^7 (XPPAUT models
    mean "no limit" by it) is accepted; the bound is where the diagram stores
    points (XPP_DIAGRAM_POINTS_LIMIT lowers it): the run stops with one error
    naming the limit and keeps the points before it."""
    p, r, snd, col, _ = launch_server(ode=STOP_ODE, extra_env={'XPP_DIAGRAM_POINTS_LIMIT': '7'})
    try:
        col(is_done)
        snd(cmd='autox.open')
        col(is_done)
        snd(cmd='autox.configure_numerics', **{'limits.parameter_min': -0.5, 'limits.parameter_max': 0.9, 'limits.norm_min': -1, 'limits.norm_max': 100, 'limits.steps': 10000000})
        evs, _ = col(is_done)
        check('W432: Nmax 10000000 is accepted', not [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e], str(evs[-3:]))
        snd(cmd='autox.run', kind='equilibrium')
        evs = []
        more, _ = col(is_done, timeout=60 * SLOW)
        evs += more
        errs = [e for e in evs if 'error' in e]
        points = rebuild_diagram(evs, [])
        check('W432: a diagram at its point limit stops the run with one error naming the limit, its points kept',
              len(errs) == 1 and 'holds 7 points' in errs[0]['error'] and len(points) == 7,
              str(errs) + ' %d points' % len(points))
    finally:
        stop_server(p, r, snd)


check_autox_points_limit()


def check_autox_no_nan_par():
    """W35a (issue #73, QA SCI-001): a periodic-continuation script left the
    model's parameter at -nan after a run that never converged, which made
    the next "state" event invalid JSON. autox_stop.odex's 'noconv-min' run
    (above: Par Max far out of reach, so autoX never converges even at its
    smallest step) is the same failure mode, small and fast. Every line
    from the server must still parse as strict JSON (a non-finite constant
    is rejected: json.loads' parse_constant, launch_server's reader), and
    the run's last "state" must show the continuation parameter 'a'
    finite, not left over from a diverged Newton step (core/autox_nox.cpp's
    autox_restore_finite_pars)."""
    wide = {'limits.parameter_min': -0.5, 'limits.parameter_max': 0.9, 'limits.norm_min': -1, 'limits.norm_max': 100, 'limits.steps': 200}
    p, r, snd, col, evq = launch_server(ode=STOP_ODE)
    try:
        col(is_done)
        snd(cmd='events.subscribe', events=['autox.info'])
        col(is_done)
        snd(cmd='autox.open')
        col(is_done)
        snd(cmd='autox.configure_numerics', **{**wide, 'limits.parameter_max': 10})
        col(is_done)
        snd(cmd='autox.run', kind='equilibrium')
        evs, _ = col(is_done, timeout=60*SLOW)
        bad = [e for e in evs if e.get('ev') == 'bad']
        states = [e for e in evs if e.get('ev') == 'session.state']
        pars = states[-1].get('pars', []) if states else []
        ok = not bad and bool(states) and all(math.isfinite(v) for _,v in pars)
        detail = str(bad or pars)
        check('autoX: a run with no convergence parses strictly and leaves every par finite', ok, detail)
        # W596: both directions as jobs leave no NaN either (the guard of do_autox, once, on the constants the jobs end with)
        snd(cmd='autox.run', kind='equilibrium', replace_diagram=True, follow_all_branches=True)
        evs, _ = col(is_done, timeout=60*SLOW)
        bad = [e for e in evs if e.get('ev') == 'bad']
        states = [e for e in evs if e.get('ev') == 'session.state']
        pars = states[-1].get('pars', []) if states else []
        check('W596: both directions with no convergence parse strictly and leave every par finite',
              not bad and bool(states) and all(math.isfinite(v) for _, v in pars), str(bad or pars))
    finally:
        stop_server(p, r, snd)


check_autox_no_nan_par()


# Save data (W52, docs/protocol.md "The data table"): the browser's
# write with `what`, `format` and `name` writes the data table or what the
# plot shows in each registered format; each file is read back here, the
# NPZ by parsing its zip and .npy headers (and by numpy.load when numpy is
# there), and the browser's load reads each back into the table.
def npz_arrays(path):
    """name -> (shape, float64 values) of an .npz, read without numpy"""
    import ast, zipfile
    out = {}
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            b = z.read(info)
            assert b[:6] == b'\x93NUMPY' and b[6] == 1
            hlen = struct.unpack('<H', b[8:10])[0]
            h = ast.literal_eval(b[10:10 + hlen].decode('latin1'))
            assert h['descr'] == '<f8' and not h['fortran_order'] and (10 + hlen) % 64 == 0
            n = len(b[10 + hlen:]) // 8
            out[info.filename[:-4]] = (h['shape'], struct.unpack('<%dd' % n, b[10 + hlen:]))
    return out


def sig_digits(text):
    """the significant digits of a number's text: its mantissa without sign, point, leading and trailing zeros"""
    mantissa = text.lower().lstrip('+-').split('e')[0].replace('.', '').strip('0')
    return max(len(mantissa), 1)


def shortest32_digits(v):
    """the fewest significant digits whose text reads back as exactly the float v"""
    if v == 0 or v != v or v in (float('inf'), float('-inf')):
        return 1
    return next(n for n in range(1, 10) if f32(float('%.*g' % (n, v))) == v)


def check_data_formats():
    import gzip
    p, r, snd, col, _ = launch_server()
    f32 = lambda v: struct.unpack('<f', struct.pack('<f', float(v)))[0]
    read = lambda d, n: open(os.path.join(d, n), 'rb').read() if os.path.exists(os.path.join(d, n)) else b''

    def table_cmd(cmd, limit=20 * SLOW, **kw):
        """a browser command, a File exists? Overwrite ask answered yes; `limit` is the hang limit of its wait"""
        snd(cmd=cmd, **kw)
        got = []
        while True:
            evs, e = col(lambda e: e.get('ev') == 'ask' or is_done(e), timeout=limit)
            got += evs
            if e is None or e.get('kind') != 'choice':
                return got, e
            snd(cmd='answer', id=e['id'], key='y')

    try:
        col(is_done)
        live_run(snd, col)
        for fmt, name in [('dat', 'd.dat'), ('csv', 'd.csv'), ('csv.gz', 'd.csv.gz'), ('npz', 'd.npz')]:
            _, e = table_cmd('data.export', target='table', format=fmt, file=name)
            check('Save data writes the table as %s without asking' % fmt,
                  e is not None and is_done(e) and os.path.exists(os.path.join(r, name)), str(e))
        silent = tempfile.mkdtemp(prefix='xppsilent')
        copy_model(args.ode, silent)
        subprocess.run([os.path.abspath(args.server), os.path.basename(args.ode), '--silent'], cwd=silent,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60 * SLOW)
        want = read(silent, 'output.dat').replace(b'\r', b'')
        shutil.rmtree(silent, ignore_errors=True)
        check("Save data as .dat is byte for byte the --silent run's output.dat",
              read(r, 'd.dat').replace(b'\r', b'') == want, '%d vs %d bytes' % (len(read(r, 'd.dat')), len(want)))
        rows = [[float(x) for x in l.split()] for l in want.decode().splitlines() if l.strip()]
        csv = read(r, 'd.csv').decode().splitlines() or ['']
        # W71: a run's own seed is a "# seed N" comment line ahead of the
        # header (every run gets one, stochastic or not: the run is what
        # is reproducible, whether or not this model itself uses it)
        seed_line = csv[0] if csv and csv[0].startswith('# seed ') else None
        if seed_line is not None:
            csv = csv[1:]
        check('Save data as CSV: a leading "# seed N" comment names the run',
              seed_line is not None and seed_line[7:].isdigit(), str(seed_line))
        header = csv[0].split(',')
        vals = [[float(x) for x in l.split(',')] for l in csv[1:]]
        check('Save data as CSV: a header of the column names, then every row',
              header[:3] == ['T', 'V', 'W'] and rows and len(header) == len(rows[0]) and len(vals) == len(rows) == 601,
              '%s, %d rows' % (header, len(vals)))
        dat_text = [l.split() for l in want.decode().splitlines() if l.strip()]
        csv_text = [l.split(',') for l in csv[1:]]
        check("CSV's values are the .dat's, digit for digit (the shortest text of each stored float)", dat_text == csv_text)
        check('every .dat value is the shortest text that reads back as exactly the stored float',
              all(sig_digits(x) == shortest32_digits(f32(float(x))) for r in dat_text for x in r))
        check('Save data as CSV.gz is the CSV, gzipped', gzip.decompress(read(r, 'd.csv.gz')) == read(r, 'd.csv'))
        try:
            arrays = npz_arrays(os.path.join(r, 'd.npz'))
            seed_array = arrays.pop('seed', None)
            ok = list(arrays) == header and all(
                arrays[n][0] == (601,) and all(v == f32(x[j]) for v, x in zip(arrays[n][1], vals))
                for j, n in enumerate(header))
            ok = ok and seed_array is not None and seed_array[0] == (1,) and int(seed_array[1][0]) == int(seed_line[7:])
            detail = str({k: v[0] for k, v in arrays.items()})
        except Exception as ex:  # any parse failure is the check's failure
            ok, detail = False, repr(ex)
        check('Save data as NPZ: one float64 array per column, named after it, plus a "seed" one', ok, detail)
        try:
            import numpy
        except ImportError:
            numpy = None
            print('SKIP numpy.load reads the NPZ: numpy is not installed for %s' % sys.executable)
        if numpy is not None:
            z = numpy.load(os.path.join(r, 'd.npz'))
            check('numpy.load reads the NPZ', sorted(z.files) == sorted(header + ['seed']) and z['V'].dtype == numpy.float64
                  and list(z['V']) == [f32(x[1]) for x in vals], str(z.files))

        # what the plot shows: the curve V against W, one row per point
        table_cmd('data.export', target='plot_curves', format='csv', file='p.csv')
        pc = read(r, 'p.csv').decode().splitlines() or ['']
        if pc and pc[0].startswith('# seed '):
            pc = pc[1:]
        check('Save data writes what the plot shows: curve,x,y, a row per point',
              pc[0] == 'curve,x,y' and len(pc) == 602 and pc[1].split(',')[0] == '1'
              and [float(x) for x in pc[1].split(',')[1:]] == vals[0][1:3], str(pc[:2]))
        table_cmd('data.export', target='plot_curves', format='npz', file='p.npz')
        try:
            arrays = npz_arrays(os.path.join(r, 'p.npz'))
            arrays.pop('seed', None)
            ok, detail = list(arrays) == ['curve1'] and arrays['curve1'][0] == (601, 2), str(arrays.keys())
        except Exception as ex:
            ok, detail = False, repr(ex)
        check('what the plot shows as NPZ: one (points, 2) array per curve', ok, detail)

        evs, _ = table_cmd('data.export', target='plot_curves', format='csv.gz', file='asked.csv.gz')
        check('Save data exposes every format through its registry choices and writes gzip',
              gzip.decompress(read(r, 'asked.csv.gz')) == read(r, 'p.csv'))

        evs, _ = table_cmd('data.export', target='plot_curves', format='csv', file='export.csv')
        check('Plot export writes what the graph shows', read(r, 'export.csv') == read(r, 'p.csv'))

        # Load reads each format back into the table, picked by its extension
        for name in ['d.csv', 'd.csv.gz', 'd.npz', 'd.dat']:
            snd(cmd='data.set_slice_start', row=300)
            col(is_done)
            table_cmd('data.export', target='table', format='dat', file='cut.dat')  # rows 300.. only
            table_cmd('data.load', file='cut.dat')
            evs, _ = table_cmd('data.load', file=name)
            snd(cmd='data.set_slice_start', row=0)
            col(is_done)
            table_cmd('data.export', target='table', format='dat', file='back.dat')
            check('Load reads %s back into the table (rows and values)' % name,
                  read(r, 'back.dat').replace(b'\r', b'') == want and last_state(evs).get('rows') == 601,
                  str(last_state(evs).get('rows')))

        # W504: a hostile data file is refused whole, naming the file and why
        import zipfile
        def npy(shape, payload=b''):
            h = ("{'descr': '<f8', 'fortran_order': False, 'shape': %s, }" % shape).encode()
            h += b' ' * ((64 - (10 + len(h) + 1) % 64) % 64) + b'\n'
            return b'\x93NUMPY\x01\x00' + struct.pack('<H', len(h)) + h + payload
        with zipfile.ZipFile(os.path.join(r, 'evil_cols.npz'), 'w') as z:
            z.writestr('a.npy', npy('(0, 18446744073709551615)'))
        with zipfile.ZipFile(os.path.join(r, 'evil_dim.npz'), 'w') as z:
            z.writestr('a.npy', npy('(1, 99999999999999999999999)', b'\0' * 8))
        with zipfile.ZipFile(os.path.join(r, 'evil_seed.npz'), 'w') as z:
            z.writestr('seed.npy', npy('(1,)', struct.pack('<d', 1e300)))
        with gzip.open(os.path.join(r, 'bomb.csv.gz'), 'wb', compresslevel=1) as g:
            zeros = b'0' * (1 << 20)
            for _ in range(513):
                g.write(zeros)
        open(os.path.join(r, 'evil_seed.csv'), 'w').write('# seed 1e300\nx\n1\n')
        # the core inflates bomb.csv.gz to its 512 MB limit before it refuses: 14 s under TSan, 48 s with the
        # machine busy (W922), so this wait is a hang limit, far above that, never a speed budget
        bomb_limit = 300 * SLOW
        for name, why in [('evil_cols.npz', 'more than 4096 columns'), ('evil_dim.npz', 'too large to count'),
                          ('evil_seed.npz', 'seed.npy: its seed is not a whole number'),
                          ('bomb.csv.gz', 'expands to more than 536870912 bytes'),
                          ('evil_seed.csv', 'its seed is not a whole number')]:
            evs, _ = table_cmd('data.load', limit=bomb_limit, file=name)
            refused = [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
            check('Load refuses %s with its name and why' % name,
                  len(refused) == 1 and name in refused[0]['error'] and why in refused[0]['error'],
                  str([e['error'] for e in refused]))
    finally:
        stop_server(p, r, snd)


check_data_formats()


def check_save_owner():
    """W129: the permission belongs to the command; only commit delivers."""
    log = LogLines()
    p, r, snd, col, _ = launch_server(log=log)
    errors = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
    results = lambda evs: [e for e in evs if e.get('ev') == 'session.saved']
    try:
        col(is_done)
        snd(cmd='data.export', target='table', format='csv')
        evs, end = col(lambda e: is_done(e) or is_ask(e))
        check('W129: nothing to save reports once before asking for a name',
              end is not None and is_done(end) and len(errors(evs)) == 1
              and errors(evs)[0]['error'] == 'Nothing to save'
              and results(evs) == [{'ev': 'session.saved', 'saved': False, 'file': ''}], str(evs)[-400:])
        live_run(snd, col)
        snd(cmd='data.export', target='table', format='csv', file='same.csv')
        evs, end = col(lambda e: is_done(e) or is_ask(e))
        check('W129: a new file saves without a question or a command decision',
              end is not None and is_done(end)
              and results(evs) == [{'ev': 'session.saved', 'saved': True, 'file': 'same.csv'}]
              and not errors(evs), str(evs)[-300:])
        before = open(os.path.join(r, 'same.csv'), 'rb').read()
        snd(cmd='value.set_parameters', values={'iapp': 0.11})
        col(is_done)
        live_run(snd, col)
        snd(cmd='data.export', target='table', format='csv', file='same.csv')
        _, ask = col(is_ask)
        check('W129: an existing target without a decision asks once',
              ask is not None and ask.get('question') == 'same.csv exists. Replace it?'
              and ask.get('keys') == 'yn', str(ask))
        snd(cmd='answer', id=ask['id'], key='n')
        evs, _ = col(is_done)
        check('W129: No preserves the file and emits saved false, the command saying it was declined',
              before == open(os.path.join(r, 'same.csv'), 'rb').read()
              and results(evs) == [{'ev': 'session.saved', 'saved': False, 'file': 'same.csv'}]
              and len(errors(evs)) == 1 and 'declined' in errors(evs)[0]['error'], str(evs)[-300:])
        snd(cmd='data.export', target='table', format='csv', file='same.csv')
        _, ask = col(is_ask)
        snd(cmd='answer', id=ask['id'], key='y')
        evs, end = col(lambda e: is_done(e) or is_ask(e))
        check('W129: Yes replaces the existing file without a second question',
              end is not None and is_done(end) and not errors(evs)
              and results(evs) == [{'ev': 'session.saved', 'saved': True, 'file': 'same.csv'}]
              and before != open(os.path.join(r, 'same.csv'), 'rb').read(), str(evs)[-300:])
        snd(cmd='data.export', target='table', format='csv', file='same.csv', replace=1)
        evs, end = col(lambda e: is_done(e) or is_ask(e))
        check('W526: replace 1 on a registry command is the save decision: the file is replaced without a question',
              end is not None and is_done(end) and not errors(evs) and not any(is_ask(e) for e in evs), str(evs)[-300:])
        kept = open(os.path.join(r, 'same.csv'), 'rb').read()
        snd(cmd='data.export', target='table', format='csv', file='same.csv', replace=-1)
        evs, end = col(lambda e: is_done(e) or is_ask(e))
        check('W526: replace -1 on a registry command declines: the file is kept, and the command says so',
              end is not None and is_done(end) and not any(is_ask(e) for e in evs) and len(errors(evs)) == 1
              and 'declined' in errors(evs)[0]['error'] and kept == open(os.path.join(r, 'same.csv'), 'rb').read(), str(evs)[-300:])
        os.mkdir(os.path.join(r, 'blocked.csv'))
        marker = os.path.join(r, 'blocked.csv', 'original')
        with open(marker, 'wb') as f: f.write(b'old bytes')
        # The temp can be created beside this directory, but rename cannot
        # replace it: a deterministic commit failure, including on Windows.
        for name in ['blocked.csv']:
            snd(cmd='data.export', target='table', format='csv', file=name)
            evs, end = col(lambda e: is_done(e) or is_ask(e))
            if end and is_ask(end):
                snd(cmd='answer', id=end['id'], key='y')
                evs, _ = col(is_done)
            check('W129: failed %s reports one error and no successful save' % name,
                  len(errors(evs)) == 1
                  and results(evs) == [{'ev': 'session.saved', 'saved': False, 'file': name}]
                  and open(marker, 'rb').read() == b'old bytes', str(evs)[-400:])
        check('W129: failed saves leave no temporary files or duplicate Writer log',
              not glob.glob(os.path.join(r, '*.tmp-*'))
              and not any('writer' in line.lower() for line in log), str(log[-5:]))
    finally:
        stop_server(p, r, snd)
    d = tempfile.mkdtemp(prefix='w129script')
    try:
        copy_model(args.ode, d)
        commands = [{'cmd': 'run.initial'}, {'cmd': 'data.export', 'target': 'table', 'format': 'csv', 'file': 'repeat.csv'}]
        folders = [d, tempfile.mkdtemp(prefix='w129script')]
        copy_model(args.ode, folders[1])
        runs = [run_commands(args.server, args.ode, commands, folder) for folder in folders]
        shutil.rmtree(folders[1], ignore_errors=True)
        check('W129: the same script saves twice, no disk-dependent ask',
              all(v.returncode == 0 and not any(e.get('ev') == 'ask' for e in
                  [json.loads(line) for line in v.stdout.splitlines() if line.strip()])
                  and '"saved":true' in v.stdout for v in runs), str([v.returncode for v in runs]))
    finally:
        shutil.rmtree(d, ignore_errors=True)


check_save_owner()

def check_output_names():
    """W130: actual asks, Cancel, whole names and the model-folder boundary."""
    p, r, snd, col, _ = launch_server()
    try:
        evs, _ = col(is_done)
        h = next(e for e in evs if e.get('ev') == 'hello')
        check('W130: hello supplies all page save names from the model base',
              h.get('output_names', {}).get('csv') == 'lecar.csv' and h.get('output_names', {}).get('curves') == 'lecar-curves.csv', str(h.get('output_names')))
        names = h.get('output_names', {})
        check('W794: hello gives the stem the names start with, so a typed stem can replace it (one naming rule)',
              h.get('output_stem') == 'lecar' and all(n.startswith(h['output_stem']) for n in names.values()), str(h.get('output_stem')))
        def cancel_name(want):
            _, ask = col(lambda e: is_ask(e) or is_done(e))
            while ask and ask.get('kind') == 'form':
                check('W130: options forms contain no filename', 'file' not in ask.get('kinds', []), str(ask))
                snd(cmd='answer', id=ask['id'], values=ask['values'])
                _, ask = col(lambda e: is_ask(e) or is_done(e))
            check('W130: file ask offers ' + want,
                  ask and ask.get('kind') == 'file' and ask.get('file') == want, str(ask))
            if ask and is_ask(ask): snd(cmd='answer', id=ask['id'], ok=0)
            evs, _ = col(is_done)
            return evs
        snd(cmd='session.save_as', file_picker=True, replace=0)
        cancel_name('lecar.snapx')
        live_run(snd, col)
        # Every file-taking registry command can explicitly ask for the existing picker.
        for command in [dict(cmd='plot.export',format='pdf'), dict(cmd='plot.export',format='svg'),
                        dict(cmd='data.tabulate_column', variable='V', x_low=0, x_high=30)]:
            snd(**command, file_picker=True)
            _, ask = col(lambda e: is_ask(e) or is_done(e))
            check('W517: '+command['cmd']+' requests a write picker', ask and ask.get('kind') == 'file' and ask.get('mode') == 'write', str(ask))
            if ask and is_ask(ask): snd(cmd='answer', id=ask['id'], ok=0); col(is_done)
        for _ in range(3): snd(cmd='kinescope.capture'); col(is_done)
        before = sorted(os.listdir(r))
        snd(cmd='kinescope.export', output='frames', file_picker=True)
        _, ask = col(is_ask)
        snd(cmd='answer', id=ask['id'], ok=0)
        evs,_ = col(is_done)
        check('W130: cancelled kinescope picker requests no pixels and writes nothing', sorted(os.listdir(r)) == before and not any(e.get('kind') == 'pixels' for e in evs))
        snd(cmd='kinescope.export', output='frames', file='lecar.gif')
        saved=[]
        while True:
            evs,e = col(lambda e: is_ask(e) or is_done(e))
            saved += [x for x in evs if x.get('ev') == 'session.saved']
            if not e or not is_ask(e): break
            snd(cmd='answer', id=e['id'], **pixels(e))
        names=['lecar_0000.gif','lecar_0001.gif','lecar_0002.gif']
        check('W130: three captured frames save through the registry', [x.get('file') for x in saved] == names and all(os.path.isfile(os.path.join(r,n)) for n in names), str(saved))
        # W177: a live JSON reply cannot grant native-picker authorization.
        victim = os.path.join(os.path.dirname(r), os.path.basename(r) + '-victim.csv')
        with open(victim, 'wb') as f: f.write(b'keep victim')
        try:
            for path in (victim, os.path.relpath(victim, r)):
                snd(cmd='data.export', target='table', format='csv')
                _, ask = col(is_ask)
                snd(cmd='answer', id=ask['id'], file=path, replace=1)
                evs, _ = col(is_done)
                check('W177: replace 1 cannot authorize an external live save: ' + path,
                      open(victim, 'rb').read() == b'keep victim'
                      and any(e.get('error') and e.get('file') and 'line' in e for e in evs)
                      and not any(e.get('saved') for e in evs), str(evs)[-400:])
        finally:
            os.unlink(victim)
        snd(cmd='nullcline.compute'); col(is_done)
        snd(cmd='nullcline.freeze'); col(is_done)
        with open(os.path.join(r, 'result.dat.1'), 'wb') as f: f.write(b'keep frozen')
        snd(cmd='nullcline.export', file='result.dat')
        evs, _ = col(is_done)
        check('W522: exporting the current nullclines leaves unrelated derived names untouched',
              open(os.path.join(r, 'result.dat.1'), 'rb').read() == b'keep frozen')
        snd(cmd='plot.set_variables', how='array_plot', names=['V', 'W'])
        col(is_done)
        row=next(c for c in h['commands'] if c['cmd'] == 'array_plot.configure')
        exported=next(c for c in h['commands'] if c['cmd'] == 'array_plot.export')
        check('W492: array PDF labels are registry text fields of array_plot.configure, with no render type; the export takes none (W779)',
              [a['name'] for a in row['arguments'] if a['type'] == 'text'] == ['top_label','side_label','bottom_label'] and not any(a['name'] == 'render' for a in row['arguments'])
              and not any(a['type'] == 'text' for a in exported['arguments']))
        snd(cmd='window.close', window='array_plot_1')
        col(is_done)
        # A long valid name is retained, while traversal/device names report an error.
        long = 'save-' + 'a' * 80 + '.csv'
        snd(cmd='data.export', target='table', format='csv')
        _, ask = col(is_ask)
        snd(cmd='answer', id=ask['id'], file=long)
        evs, _ = col(is_done)
        check('W130: a filename over 24 characters is written whole',
              os.path.isfile(os.path.join(r, long)) and any(os.path.basename(e.get('file', '')) == long and e.get('saved') for e in evs), str(evs)[-300:])
        for bad in ('../escape.csv', 'CON.csv', '.hidden.csv'):
            snd(cmd='data.export', target='table', format='csv')
            _, ask = col(is_ask)
            snd(cmd='answer', id=ask['id'], file=bad)
            evs, _ = col(is_done)
            check('W130: typed unsafe output name is a placed error: ' + bad,
                  any(e.get('error') and e.get('file') and 'line' in e for e in evs)
                  and not any(e.get('saved') for e in evs), str(evs)[-300:])
        snd(cmd='recording.start')
        col(is_done)
        snd(cmd='value.set_parameters', values={'iapp': .05})
        col(is_done)
        snd(cmd='recording.stop')
        cancel_name('lecar.recx')
    finally:
        stop_server(p, r, snd)

check_output_names()
check_export_several()



def check_seed_per_run():
    """W71 "a seed per run": examples/ode/fhn_noise.odex (wiener n) run
    twice gives different noise, each run logging its own seed in state
    (docs/protocol.md's state.seed); setting the numerics seed back to a
    run's own (Numerics > stocHast > New seed) and Go reproduces that
    run's series byte for byte."""
    p, r, snd, col, _ = launch_server(ode='examples/ode/fhn_noise.odex')


    def after(**cmd):
        snd(**cmd)
        return col(is_done, timeout=30 * SLOW)[0]

    full = whole_series
    try:
        col(is_done)
        snd(cmd='events.subscribe', events=['plot.series'])
        col(is_done)

        evs1 = after(cmd='run.initial')
        st1, ser1 = last_state(evs1), full(evs1)
        evs2 = after(cmd='run.initial')
        st2, ser2 = last_state(evs2), full(evs2)
        seed1 = st1.get('seed') if st1 else None
        seed2 = st2.get('seed') if st2 else None
        data1 = ser1[-1]['columns'] if ser1 else None
        data2 = ser2[-1]['columns'] if ser2 else None
        check('state: each Go logs its own seed', isinstance(seed1, int) and isinstance(seed2, int)
              and seed1 != seed2, str((seed1, seed2)))
        check('two Go presses give different data', data1 is not None and data1 != data2, '')

        # Numerics > stocHast > New seed: set run 2's own seed for the next Go
        after(cmd='stochastic.set_seed',seed=seed2)

        evs4 = after(cmd='run.initial')
        st4, ser4 = last_state(evs4), full(evs4)
        seed4 = st4.get('seed') if st4 else None
        data4 = ser4[-1]['columns'] if ser4 else None
        check("option run 2's logged seed reproduces it as the next run's seed",
              seed4 == seed2, str((seed4, seed2)))
        check("...and its data byte for byte", data4 == data2, '')
    finally:
        stop_server(p, r, snd)


check_seed_per_run()

# A HOME the process cannot write to used to make autoX exit(1) under the
# client when it opened fort.8 there; open_autox() now falls back to the
# model's directory. Drive a second server with such a HOME and check it survives.
bad_home = tempfile.mkdtemp(prefix='xppbadhome')
shutil.rmtree(bad_home)  # a path that is guaranteed not to exist
proc2, run2, send2, collect2, events2 = launch_server(extra_env={'HOME': bad_home})
collect2(is_done)  # startup hello/state/done
send2(cmd='autox.open')
collect2(lambda e: e.get('ev') == 'window.created' and e.get('win') == 'diagram_1')
collect2(is_done)
send2(cmd='autox.run', kind='equilibrium')
evs, e = collect2(is_done, timeout=20*SLOW)
st2 = [x for x in evs if x.get('ev') == 'session.state']
alive = proc2.poll() is None
check('bad-HOME server survives Run/Steady state (state then done, still alive)',
      st2 and e is not None and alive, str(evs)[-300:])

if alive:
    # writing to a dead server's stdin would raise and end the script
    send2(cmd='session.quit')
    evs, ask = collect2(lambda e: e.get('ev') == 'ask')
    if ask:
        send2(cmd='answer', id=ask['id'], key='d')
    try:
        proc2.wait(timeout=5 * SLOW)
        check('bad-HOME server: File/Quit exits', True)
    except subprocess.TimeoutExpired:
        proc2.kill()
        check('bad-HOME server: File/Quit exits', False)
else:
    proc2.kill()
    check('bad-HOME server: File/Quit exits', False, 'server had already exited')
shutil.rmtree(run2, ignore_errors=True)


# W154: the converter gives the foreign non-ASCII identifier Iαpp an
# .odex identifier. Its UTF-8 spelling remains intact in the source comment;
# UTF-8 protocol file names are exercised above (W35b).
UTF8_ODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'utf8name.odex')
alpha_name = 'i__pp_'
p3, r3, snd3, col3, _ = launch_server(ode=UTF8_ODE)
try:
    col3(is_done)
    snd3(cmd='session.get_state')
    evs, st = col3(is_state)
    col3(is_done)
    check('a converted non-ASCII parameter has its suggested .odex name in state', st is not None
          and dict(st['pars']).get(alpha_name) == 0.05, str(st and st['pars']))
    snd3(cmd='value.set_parameters', values={alpha_name: 0.2})
    snd3(cmd='session.get_state')
    evs, st = col3(is_state)
    col3(is_done)
    check('set by the converted name changes it, and state retains that name', st is not None
          and dict(st['pars']).get(alpha_name) == 0.2, str(st and st['pars']))
finally:
    stop_server(p3, r3, snd3)

# W68, W95 (GitHub #116, #144, docs/protocol.md "Commands during a command"):
# while a computation runs, a command of the data or computation kind is
# refused (one log line, then, after the computation, an error message, state
# and done of its own: never run), a view command is kept and runs after the
# computation, and what the computation acts on (browser with from, abort) is
# taken at once. The computation says it began (`computing`, before its
# progress). lecar with Total 1e7 (2e8 steps) does not end on its own before
# the Abort below, whatever the machine's speed; its first progress event
# says it is under way, and its stopped that it still was when the Abort
# came, after the lines under test.
def check_refused_during_run():
    log = LogLines()
    p, r, snd, col, _ = launch_server(log=log)
    is_ask = lambda e: e.get('ev') == 'ask'
    try:
        col(is_done)
        snd(cmd='run.configure', total_time=1e7)
        col(is_done)
        snd(cmd='run.initial')
        evs, prog = col(lambda e: e.get('ev') == 'job.progress', timeout=30 * SLOW)
        check('W95: the integration says it computes (computing) before its progress',
              [e.get('ev') for e in evs].count('job.computing') == 1, str([e.get('ev') for e in evs]))
        snd(cmd='equilibrium.find')  # a computation
        snd(cmd='run.continue')  # Continue: a computation
        snd(cmd='window.set_display', window='main', x_range=[0, 50])  # a view: kept for after the run
        snd(cmd='data.page', **{'from_row': 0, 'count': 1})  # only reads: answered during the run
        evs, rows = col(lambda e: e.get('ev') == 'data.updated')
        during = [e for e in evs if e.get('ev') in ('ask', 'session.message')]
        snd(cmd='run.stop')
        evs, e = col(is_done, timeout=30 * SLOW)
        stopped = any(x.get('ev') == 'job.stopped' for x in evs)
        check('W68: during a run, a browser request is answered at once and the run goes on until the Abort (stopped)',
              prog is not None and rows is not None and not during and stopped, str([x.get('ev') for x in evs])[-200:])
        after = []
        for _ in range(3):  # the two refused lines, then the display, each with its own done
            more, _ = col(is_done)
            after.append(more)
        refused = [[x.get('error', '') for x in m if x.get('ev') in ('session.message', 'done') and x.get('error')] for m in after[:2]]
        check('W95: a computation or data command sent during a run is refused after it: an error, state and done each',
              all(len(m) == 1 and 'Not while a computation runs' in m[0] for m in refused)
              and not any(is_ask(x) for m in after for x in m), str(refused))
        snd(cmd='events.subscribe', events=['plot.shown'])
        evs, _ = col(is_done)
        plots = [x for x in evs if x.get('ev') == 'plot.shown']
        w1 = plots and next((w for w in plots[-1]['windows'] if w['win'] == 'main'), None)
        check('W95: a view command sent during a run runs after it (display: the zoom shown)',
              not any(x.get('ev') == 'session.message' for x in after[2]) and w1 and w1.get('zoom', {}).get('x') == [0, 50],
              str(w1 and w1.get('zoom')))
        want = ['refused during a computation: equilibrium.find', 'refused during a computation: run.continue']
        log.wait_for(lambda lines: all(w in lines for w in want))
        check('W95: each refused line is logged once ("refused during a computation: equilibrium.find"), the view none',
              all(log.count(w) == 1 for w in want) and len([l for l in log if 'refused' in l]) == 2,
              str([l for l in log if 'refused' in l]))
        snd(cmd='run.configure', total_time=20)
        evs, done = col(is_done)
        check('W517: after the run an option command works again', done is not None and not any('error' in e for e in evs))
    finally:
        stop_server(p, r, snd)


check_refused_during_run()


# W389 (GitHub #451, docs/protocol.md "Commands during a command"): the
# input's queue is bounded. While a computation runs, normal lines wait for
# it; past MAX_PENDING_LINES the next is refused with a Busy `message`
# error naming its command and id, never queued, the reader never blocks, so an
# Abort sent after the flood is read and stops the run (stopped); the lines
# that were queued then each run (state and done), and the session works.
MAX_PENDING_LINES = 1024  # core/xpp_inbox.h
def check_busy_flood():
    flood = MAX_PENDING_LINES + 50
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        snd(cmd='run.configure', total_time=1e7)
        col(is_done)
        snd(cmd='run.initial')
        col(lambda e: e.get('ev') == 'job.progress', timeout=30 * SLOW)
        for i in range(flood):  # a view command: kept for after the run
            snd(cmd='window.set_display', window='main', x_range=[0, 50], id=i)
        evs, last = col(lambda e: e.get('ev') in ('session.message', 'done') and ('(id %d)' % (flood - 1)) in e.get('error', ''))
        busy = [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error', '').startswith('Busy:')]
        ids = [int(re.search(r'\(id (\d+)\)', e['error']).group(1)) for e in busy]
        check('W389: past the bound each line is refused with a Busy error naming its command and id, none before',
              last is not None and ids == list(range(MAX_PENDING_LINES, flood))
              and all('display' in e['error'] and e.get('source', '').startswith('{') for e in busy),
              str(ids[:3]) + ' ... %d refused' % len(ids))
        snd(cmd='run.stop')
        evs, e = col(is_done, timeout=30 * SLOW)
        check('W389: an Abort sent after the flood is read and stops the run (stopped)',
              any(x.get('ev') == 'job.stopped' for x in evs), str([x.get('ev') for x in evs])[-200:])
        done = 0
        while done < MAX_PENDING_LINES:  # the queued lines each run: state and done
            evs, e = col(is_done, timeout=30 * SLOW)
            if e is None:
                break
            done += 1
        check('W389: the queue drains: every line it held ran with its own done', done == MAX_PENDING_LINES, str(done))
        snd(cmd='session.get_state')
        evs, e = col(lambda x: x.get('ev') == 'session.state')
        snd(cmd='window.set_display', window='main', x_range=[0, 40], id=flood)
        evs, e = col(is_done)
        check('W389: afterwards the session takes commands again (no Busy)',
              e is not None and not any(str(x.get('error', '')).startswith('Busy:') for x in evs), str(evs)[-200:])
    finally:
        stop_server(p, r, snd)


check_busy_flood()


# W106 (GitHub #155, docs/protocol.md "Commands during a command"): an option
# sent during a computation (a parameter, a numerics field) is taken at once
# and kept for after it: the run in progress keeps the values it started
# with (its rows are those of a run with the old values, stopped at the same
# row: a .recx --silent with the stop armed there, not a race), and each option
# then applies as a command of its own (state and done), before anything
# else: the state after shows it, and the next run uses it. A bad numerics
# value is an error message after the run, naming the field. The numerics
# as data: `data` `numerics` sends them, and `set` kind `num` sets one.
def check_method_refusal():
    model_dir = tempfile.mkdtemp(prefix='xppmethod')
    model = os.path.join(model_dir, 'odd.odex')
    with open(model, 'w') as f:
        f.write(versioned("x'=-x\ny'=x\nz'=y\noptions { integration: { method: euler } }\n"))
    p, r, snd, col, _ = launch_server(ode=model)
    try:
        col(is_done)
        snd(cmd='run.configure', method='symplectic')
        evs, _ = col(is_done)
        errors = [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        snd(cmd='events.subscribe', events=['run.numerics'])
        fields = next((e['fields'] for e in col(is_done)[0] if e.get('ev') == 'run.numerics'), [])
        method = next((f['value'] for f in fields if f['key'] == 'method'), None)
        check('W132: run.configure refuses odd Symplectic at the command and keeps Euler',
              method == 'euler' and len(errors) == 1 and 'even dimensions' in errors[0]['error']
              and errors[0].get('file') == 'command' and errors[0].get('line') == 1, str(errors))
        snd(cmd='run.configure', method='symplectic')
        evs, _ = col(is_done)
        snd(cmd='events.subscribe', events=['run.numerics'])
        fields = next((e['fields'] for e in col(is_done)[0] if e.get('ev') == 'run.numerics'), [])
        check('W132: values panel refuses odd Symplectic and keeps Euler',
              any('even dimensions' in e.get('error', '') for e in evs)
              and next((f['value'] for f in fields if f['key'] == 'method'), None) == 'euler', str(evs))
        m_field = next((f for f in fields if f['key'] == 'method'), {})
        unav = m_field.get('unavailable', {})
        check('W379: odd model has Symplectic and Volterra unavailable in numerics',
              unav.get('symplectic') == 'Symplectic is only for even dimensions'
              and unav.get('volterra') == 'Volterra only for integral eqns', str(unav))
    finally:
        p.stdin.close()
        p.wait(timeout=10 * SLOW)
        shutil.rmtree(r, ignore_errors=True)

    wiener_model = os.path.join(model_dir, 'w.odex')
    with open(wiener_model, 'w') as f:
        f.write(versioned("wiener w\nx'=w\noptions { integration: { method: euler } }\n"))
    p, r, snd, col, _ = launch_server(ode=wiener_model)
    try:
        col(is_done)
        snd(cmd='events.subscribe', events=['run.numerics'])
        fields = next((e['fields'] for e in col(is_done)[0] if e.get('ev') == 'run.numerics'), [])
        mfield = next((f for f in fields if f['key'] == 'method'), {})
        unav = mfield.get('unavailable', {})
        reason = 'a model with Wiener noise requires a method that draws it each step'
        check('W379: Wiener model marks adaptive methods unavailable with reason',
              all(unav.get(m) == reason for m in ['gear', 'qualrk', 'stiff', 'cvode', 'dopri5', 'dopri8', 'rosenbrock'])
              and 'euler' not in unav and 'runge_kutta' not in unav, str(unav))
        snd(cmd='run.configure', method='dopri5')
        evs, _ = col(is_done)
        errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('W379: set num method refuses DoPri5 on Wiener model',
              len(errs) == 1 and ('Method: ' + reason) in errs[0], str(errs))
    finally:
        p.stdin.close()
        p.wait(timeout=10 * SLOW)
        shutil.rmtree(r, ignore_errors=True)

    bad_wiener = os.path.join(model_dir, 'bad_w.odex')
    with open(bad_wiener, 'w') as f:
        f.write(versioned("wiener w\nx'=w\noptions { integration: { method: dopri5 } }\n"))
    run_silent = subprocess.run([os.path.abspath(args.server), bad_wiener, '--silent'], capture_output=True, text=True, cwd=model_dir, timeout=60 * SLOW)
    check('W379: --silent refuses DoPri5 with Wiener noise at the line',
          run_silent.returncode == 1 and 'bad_w.odex:4:26: the option `integration.method=dopri5`: ' + reason in run_silent.stderr, run_silent.stderr)

    bad_ode = os.path.join(model_dir, 'bad_w.ode')
    with open(bad_ode, 'w') as f:
        f.write("wiener w\nx'=w\n@ meth=dopri5\ndone\n")
    run_conv = subprocess.run([os.path.abspath(args.server), bad_ode, '--convert'], capture_output=True, text=True, cwd=model_dir, timeout=60 * SLOW)
    check('W379: --convert refuses DoPri5 with Wiener noise at the @ line',
          run_conv.returncode == 1 and 'bad_w.ode:3: the option `meth=dopri5`: ' + reason in run_conv.stderr, run_conv.stderr)
    shutil.rmtree(model_dir, ignore_errors=True)


check_method_refusal()


def check_jacobian_setting():
    """W260: the numerics' jacobian, difference (the default) or exact: the
    numerics event shows it with its choices, `set num` takes a name or a
    number, and a model with no exact Jacobian says why, refuses exact and
    fails to load when its own @ line asks for it, at that line."""
    model_dir = tempfile.mkdtemp(prefix='xppjacobian')

    def fields_of(col, snd):
        snd(cmd='events.subscribe', events=['run.numerics'])
        return next((e['fields'] for e in col(is_done)[0] if e.get('ev') == 'run.numerics'), [])

    try:
        p, r, snd, col, _ = launch_server()
        try:
            col(is_done)
            jac = next((f for f in fields_of(col, snd) if f['key'] == 'jacobian'), {})
            check('W260: the numerics event has jacobian, difference by default, its choices, available',
                  jac.get('value') == 'difference' and jac.get('choices') == ['difference', 'exact'] and 'unavailable' not in jac
                  and 'integer' not in jac, str(jac))
            snd(cmd='set', kind='num', name='jacobian', text='exact')
            evs, _ = col(is_done)
            errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            jac = next((f for f in fields_of(col, snd) if f['key'] == 'jacobian'), {})
            check('W260: set num jacobian exact takes it', not errs and jac.get('value') == 'exact', '%s %s' % (errs, jac))
            snd(cmd='set', kind='num', name='jacobian', text='difference')
            col(is_done)
            snd(cmd='set', kind='num', name='jacobian', text='finite')
            evs, _ = col(is_done)
            errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            jac = next((f for f in fields_of(col, snd) if f['key'] == 'jacobian'), {})
            snd(cmd='set', kind='num', name='jacobian', text='1')
            evs, _ = col(is_done)
            errs += [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            check('W260: set num jacobian by name; a name that is no choice, a number too, is refused, naming them',
                  errs == ['Numerics: Jacobian must be difference or exact'] * 2 and jac.get('value') == 'difference', '%s %s' % (errs, jac))
            # W274 (folded into W285): the option is saved with the session and restored
            snd(cmd='set', kind='num', name='jacobian', text='exact')
            col(is_done)
            snd(cmd='session.save_as', file='jac', data=False)
            col(is_done)
            with zipfile.ZipFile(os.path.join(r, 'jac.snapx')) as z:
                check('W274: session.odex holds the Jacobian option by its word', b' jacobian.kind: exact,' in z.read('session.odex'))
            snd(cmd='set', kind='num', name='jacobian', text='difference')
            col(is_done)
            snd(cmd='session.open_model', file='jac.snapx')
            while True:
                _, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=20 * SLOW)
                if e is None or e['ev'] == 'done':
                    break
                snd(cmd='answer', id=e['id'], key='d')
            jac = next((f for f in fields_of(col, snd) if f['key'] == 'jacobian'), {})
            check('W274: opening the session restores exact', jac.get('value') == 'exact', str(jac))
        finally:
            p.stdin.close()
            p.wait(timeout=10 * SLOW)
            shutil.rmtree(r, ignore_errors=True)
        noisy = os.path.join(model_dir, 'noisy.odex')
        with open(noisy, 'w') as f:
            f.write(versioned("par a = 1\nx' = -a*x + normal(0, 1)\n"))
        p, r, snd, col, _ = launch_server(ode=noisy)
        try:
            col(is_done)
            jac = next((f for f in fields_of(col, snd) if f['key'] == 'jacobian'), {})
            check('W260: the exact Jacobian is not made until asked for: exact is offered, with no reason yet',
                  jac.get('value') == 'difference' and 'unavailable' not in jac, str(jac))
            why = 'noisy.odex:3:1: uses random numbers'
            snd(cmd='set', kind='num', name='jacobian', text='exact')
            evs, _ = col(is_done)
            errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            check('W260: set num jacobian exact is refused there, with the reason',
                  errs == ['Numerics: Jacobian: exact is not available: ' + why], str(errs))
            jac = next((f for f in fields_of(col, snd) if f['key'] == 'jacobian'), {})
            check('W260: a model with random numbers has no exact Jacobian; the field then says why, at its line',
                  jac.get('value') == 'difference' and jac.get('unavailable', {}).get('exact') == why, str(jac))
        finally:
            p.stdin.close()
            p.wait(timeout=10 * SLOW)
            shutil.rmtree(r, ignore_errors=True)
        with open(noisy, 'a') as f:
            f.write('options { integration: { jacobian.kind: exact } }\n')
        run = subprocess.run([os.path.abspath(args.server), 'noisy.odex', '--silent'], capture_output=True, text=True, cwd=model_dir,
                             timeout=60 * SLOW)
        check('W260: @ jacobian=exact in a model with none fails the load at the @ line, with the reason',
              run.returncode == 1 and 'noisy.odex:4:26: the option `integration.jacobian.kind=exact`: the model has no exact Jacobian: '
              'noisy.odex:3:1: uses random numbers' in run.stderr, run.stderr[-400:])
        smooth = os.path.join(model_dir, 'smooth.odex')
        with open(smooth, 'w') as f:
            f.write(versioned("par a = 1\nx' = -a*x\ninit x = 1\n"))

        def load_log():
            out = subprocess.run([os.path.abspath(args.server), 'smooth.odex', '--silent', '--verbose'], capture_output=True, text=True,
                                 cwd=model_dir, timeout=60 * SLOW)
            return out.stderr if out.returncode == 0 else 'exit %d: %s' % (out.returncode, out.stderr[-300:])
        log = load_log()
        check('W260: a model loaded with the default option has not made an exact Jacobian',
              'Compiled ' in log and 'Made the exact Jacobian' not in log, log[-300:])
        with open(smooth, 'a') as f:
            f.write('options { integration: { jacobian.kind: exact } }\n')
        check('W260: its own jacobian.kind: exact makes it at load (its derivatives, compiled when the run is long: W717)', 'Made the exact Jacobian' in load_log())
        # Reload keeps the option; a model with no exact Jacobian says so and takes difference
        lines = LogLines()
        p, r, snd, col, _ = launch_server(ode=smooth, log=lines)
        try:
            col(is_done)
            snd(cmd='set', kind='num', name='jacobian', text='exact')
            col(is_done)
            with open(os.path.join(r, 'smooth.odex'), 'w') as f:
                f.write(versioned("par a = 1\nx' = -a*x + normal(0, 1)\n"))
            snd(cmd='session.reload_model')
            while True:
                evs, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=20 * SLOW)
                if e is None or e['ev'] == 'done':
                    break
                snd(cmd='answer', id=e['id'], key='d')
            jac = next((f for f in fields_of(col, snd) if f['key'] == 'jacobian'), {})
            said = 'Jacobian set to difference: smooth.odex has no exact Jacobian: smooth.odex:3:1: uses random numbers'
            # stderr has its own reader: the warning may land after the command's done
            told = lines.wait_for(lambda ls: any(said in l for l in ls), timeout=20 * SLOW)
            check('W260: Reload keeping exact for a model with none says so, naming the file and why, and sets difference',
                  jac.get('value') == 'difference' and told, '%s %s' % (jac, lines[-3:]))
        finally:
            p.stdin.close()
            p.wait(timeout=10 * SLOW)
            shutil.rmtree(r, ignore_errors=True)
    finally:
        shutil.rmtree(model_dir, ignore_errors=True)


check_jacobian_setting()


def logistic_iterates(precision, steps=60, a=3.95, x=0.01):
    """the logistic map's iterates a*x*(1-x), each as the IEEE double the integrator computes (the same two operations in
    the same order), rounded to a float when precision is single: what the data store must hold, computed here and
    not by the program"""
    out = [x]
    for _ in range(steps):
        x = a * x * (1 - x)
        out.append(x)
    return [f32(v) for v in out] if precision == 'single' else out


def check_storage_precision():
    """W613: `storage_precision`, single (XPPAUT's float, the default) or double: the stored values of a map whose iterates
    are known exactly, in each mode (--server, and --silent from the model's own options), in every format (the same
    digits), and kept or rounded when the setting changes with rows stored."""
    import gzip
    model_dir = tempfile.mkdtemp(prefix='xppprecision')
    source = ("x' = a*x*(1-x)\npar a = 3.95\ninit x = 0.01\n"
              "options { integration: { total_time: 60, method: discrete%s } }\n")
    model = os.path.join(model_dir, 'map.odex')
    with open(model, 'w') as f:
        f.write(versioned(source % ''))
    read = lambda d, n: open(os.path.join(d, n), 'rb').read() if os.path.exists(os.path.join(d, n)) else b''
    table = lambda text: [l.split() for l in text.decode().splitlines() if l.strip()]
    column = lambda rows, k: [float(r[k]) for r in rows]
    p, r, snd, col, _ = launch_server(ode=model)

    def export(fmt, name):
        snd(cmd='data.export', target='table', format=fmt, file=name)
        evs, e = col(lambda e: e.get('ev') == 'ask' or is_done(e), timeout=20 * SLOW)
        while e is not None and e.get('ev') == 'ask':
            snd(cmd='answer', id=e['id'], key='y')
            evs, e = col(lambda e: e.get('ev') == 'ask' or is_done(e), timeout=20 * SLOW)
        return read(r, name)

    def setting(word):
        snd(cmd='set', kind='num', name='storage_precision', text=word)
        evs, _ = col(is_done)
        return evs

    try:
        col(is_done)
        snd(cmd='events.subscribe', events=['run.numerics'])
        evs, _ = col(is_done)
        field = next((f for e in evs if e.get('ev') == 'run.numerics' for f in e['fields'] if f['key'] == 'storage_precision'), {})
        check('W613: the numerics event has storage_precision, single by default, with its choices',
              field.get('value') == 'single' and field.get('choices') == ['single', 'double'], str(field))
        live_run(snd, col)
        single_dat = export('dat', 's.dat')
        check('W613 single: the .dat holds the iterates as floats, each in its shortest text',
              [f32(v) for v in column(table(single_dat), 1)] == logistic_iterates('single') and
              all(sig_digits(x[1]) == shortest32_digits(f32(float(x[1]))) for x in table(single_dat)), str(single_dat[:200]))
        # single to double while rows are stored: converted in place, no question, the values as they were held
        evs = setting('double')
        check('W613: changing the precision with rows stored asks nothing and fails nothing',
              not any(e.get('ev') == 'ask' or 'error' in e for e in evs), str([e for e in evs if e.get('ev') == 'ask' or 'error' in e]))
        converted = export('dat', 'c.dat')
        check('W613: single to double keeps every stored value exactly (a float, as a double)',
              column(table(converted), 1) == logistic_iterates('single') and column(table(converted), 0) == [float(i) for i in range(61)],
              str(converted[:200]))
        live_run(snd, col)
        dats = {fmt: export(fmt, 'd.' + fmt) for fmt in ('dat', 'csv', 'csv.gz')}
        iterates = logistic_iterates('double')
        check('W613 double: the .dat holds exactly what the integrator computed (its doubles, not floats)',
              column(table(dats['dat']), 1) == iterates and iterates != logistic_iterates('single'), str(dats['dat'][:300]))
        csv_rows = [l.split(',') for l in dats['csv'].decode().splitlines() if not l.startswith('#')][1:]
        check('W613: the .dat, the CSV and the CSV.gz write the same digits', table(dats['dat']) == csv_rows
              and gzip.decompress(dats['csv.gz']) == dats['csv'])
        export('npz', 'd.npz')
        try:
            arrays = npz_arrays(os.path.join(r, 'd.npz'))
            ok, detail = list(arrays['X'][1]) == iterates, str(arrays['X'][1][:3])
        except Exception as ex:
            ok, detail = False, repr(ex)
        check('W613: the NPZ holds the same doubles', ok, detail)
        snd(cmd='initial_conditions.set_from_data_row', row=60)
        evs, _ = col(is_done)
        got = next((e['result']['values']['X'] for e in evs if e.get('ev') == 'done' and 'result' in e), None)
        check('W613: a stored row taken as the initial conditions is the stored double', got == iterates[60], '%r vs %r' % (got, iterates[60]))
        # double to single: each stored value rounded as storing under single would have
        setting('single')
        back = export('dat', 'b.dat')
        check('W613: double to single rounds each stored value to the float storing it under single keeps',
              [f32(v) for v in column(table(back), 1)] == logistic_iterates('single') and back == single_dat, str(back[:200]))
        # the same model under --silent from its own options: the same .dat as the server's export
        for word in ('single', 'double'):
            silent = tempfile.mkdtemp(prefix='xppsilent')
            with open(os.path.join(silent, 'map.odex'), 'w') as f:
                f.write(versioned(source % (', storage_precision: %s' % word)))
            subprocess.run([os.path.abspath(args.server), 'map.odex', '--silent'], cwd=silent,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60 * SLOW)
            text = read(silent, 'output.dat').replace(b'\r', b'')
            shutil.rmtree(silent, ignore_errors=True)
            check('W613 --silent %s: output.dat is the server\'s .dat, digit for digit' % word,
                  text == (single_dat if word == 'single' else dats['dat']).replace(b'\r', b''), str(text[:200]))
    finally:
        p.stdin.close()
        p.wait(timeout=10 * SLOW)
        shutil.rmtree(r, ignore_errors=True)
        shutil.rmtree(model_dir, ignore_errors=True)


check_storage_precision()


def check_subsystem_split():
    """W433: the numerics' subsystem_split, equations (the default) or run: the
    information file says two subsystems for a model of two independent states
    with a Poincare stop on one of them under equations, and one under run, and
    the numerics event shows the setting with its choices."""
    model_dir = tempfile.mkdtemp(prefix='xppsubsystems')
    model = os.path.join(model_dir, 'stop.odex')
    with open(model, 'w') as f:
        f.write(versioned("x' = -x\ny' = -y\ninit x = 1, y = 1\noptions { integration: { total_time: 5 }, "
                          "poincare: { map: section, variable: x, plane: 0.5, stop: true } }\n"))
    p, r, snd, col, _ = launch_server(ode=model)
    try:
        col(is_done)

        def info():
            snd(cmd='session.export_info', file='info.txt', replace=1)
            col(is_done)
            with open(os.path.join(r, 'info.txt')) as f:
                return f.read()
        snd(cmd='events.subscribe', events=['run.numerics'])
        field = next((f for e in col(is_done)[0] if e.get('ev') == 'run.numerics' for f in e['fields'] if f['key'] == 'subsystem_split'), {})
        check('W433: the numerics event has subsystem_split, equations by default, with its choices',
              field.get('value') == 'equations' and field.get('choices') == ['equations', 'run'], str(field))
        text = info()
        check('W433: a Poincare stop does not join two independent states under equations',
              '2 independent subsystems: {X}, {Y}' in text, text[-300:])
        snd(cmd='set', kind='num', name='subsystem_split', text='run')
        evs, _ = col(is_done)
        errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        text = info()
        check('W433: it joins them under run, and the report follows the option after the load',
              not errs and '1 subsystem, joined by a Poincare stop (subsystem_split: run)' in text, '%s %s' % (errs, text[-300:]))
        snd(cmd='set', kind='num', name='subsystem_split', text='both')
        evs, _ = col(is_done)
        errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('W433: a word that is no choice is refused', len(errs) == 1 and 'Subsystem split' in errs[0], str(errs))
    finally:
        p.stdin.close()
        p.wait(timeout=10 * SLOW)
        shutil.rmtree(r, ignore_errors=True)
        shutil.rmtree(model_dir, ignore_errors=True)


check_subsystem_split()


def check_jacobian_failure():
    """W260: an exact derivative that is not finite where the right-hand
    side is (sqrt at 0) stops the run with an error at the equation's line,
    naming the variable, the time and the state, and offering the action
    "Switch to differences and continue": its commands, sent as they come,
    finish the run with differences; a recording of it replays to the same
    end; under differences the run goes through at once."""
    model_dir = tempfile.mkdtemp(prefix='xppjacfail')
    try:
        model = os.path.join(model_dir, 'sqrt.odex')
        with open(model, 'w') as f:
            f.write(versioned("x' = sqrt(x) + 1\ninit x = 0\noptions { integration: { method: stiff, total_time: 4, jacobian.kind: exact } }\n"))
        p, r, snd, col, _ = launch_server(ode=model)
        try:
            col(is_done)
            snd(cmd='recording.start')
            col(is_done)
            snd(cmd='run.initial')
            evs, _ = col(is_done)
            errs = [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            err = errs[-1] if errs else {}
            action = err.get('action') or {}
            check('W260: sqrt(x) at x=0 under the exact Jacobian stops the run: its line, the variable, time and state, '
                  'and what to do',
                  len(errs) == 1 and err.get('file') == 'sqrt.odex' and err.get('line') == 2
                  and err.get('error') == "the exact Jacobian's dX'/dX is inf at t=0 (X=0), where X' is 1: "
                                          "switch the Numerics' Jacobian to difference", str(errs))
            check('W260: the error offers Switch to differences and continue, as the commands that do it',
                  action.get('label') == 'Switch to differences and continue'
                  and action.get('commands') == [{'cmd': 'set', 'kind': 'num', 'name': 'jacobian', 'text': 'difference'},
                                                 {'cmd': 'run.continue', 'until': 4}], str(action))
            for c in action.get('commands', []):
                snd(**c)
                evs, _ = col(is_done)
            st = next((e for e in reversed(evs) if is_state(e)), {})
            errs = [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            check('W260: sending them finishes the run with differences, to t=4',
                  not errs and st.get('time') == 4 and st.get('rows', 0) > 1, '%s %s' % (errs, st))
            snd(cmd='recording.stop', file='click.recx')
            col(is_done)
            replay = replay_recording(args.server, model, os.path.join(r, 'click.recx'), r)
            replayed = [json.loads(l) for l in replay.stdout.splitlines() if l.strip()]
            end = next((e for e in reversed(replayed) if is_state(e)), {})
            # the replay meets the same failure (a step's error: exit 1, as any) and the click's commands after it
            check('W260: a recording made with the click replays to the same end (time, rows, values), '
                  'the failure on the way',
                  replay.returncode == 1 and "dX'/dX is inf at t=0" in replay.stderr
                  and all(end.get(k) == st.get(k) for k in ('time', 'rows', 'now')),
                  '%d %s / %s %s' % (replay.returncode, {k: end.get(k) for k in ('time', 'rows', 'now')},
                                     {k: st.get(k) for k in ('time', 'rows', 'now')}, replay.stderr[-300:]))
        finally:
            p.stdin.close()
            p.wait(timeout=10 * SLOW)
            shutil.rmtree(r, ignore_errors=True)
        with open(model, 'w') as f:
            f.write(versioned("x' = sqrt(x) + 1\ninit x = 0\noptions { integration: { method: stiff, total_time: 4 } }\n"))
        run = subprocess.run([os.path.abspath(args.server), 'sqrt.odex', '--silent'], capture_output=True, text=True,
                             cwd=model_dir, timeout=60 * SLOW)
        check('W260: under differences the same run goes through', run.returncode == 0 and 'Jacobian' not in run.stderr,
              run.stderr[-300:])
    finally:
        shutil.rmtree(model_dir, ignore_errors=True)


check_jacobian_failure()


def check_exit_during_native_build():
    """W837: the program exits while MIR's build threads still compile (a short run starts them at once, W717, and the
    process does not wait for them): the exit status is the run's, and in --silent nothing else reaches stderr (the
    exact Jacobian's failure, exit 1; a run that goes through, exit 0); in --server a quit right after a run exits 0.
    A thread that touched an object exit() had destroyed ended Windows' process with std::system_error (CI run
    44589021460); where the race is not met, or the platform has no such object (Linux), the check passes, so it
    counts a hundred exits and fails on any that is not clean."""
    model_dir = tempfile.mkdtemp(prefix='xppexitbuild')
    try:
        failing = os.path.join(model_dir, 'failing.odex')
        with open(failing, 'w') as f:
            f.write(versioned("x' = sqrt(x) + 1\ninit x = 0\noptions { integration: { method: stiff, total_time: 4, jacobian.kind: exact } }\n"))
        going = os.path.join(model_dir, 'going.odex')
        with open(going, 'w') as f:
            f.write(versioned("x' = sqrt(x + 1)\ninit x = 1\noptions { integration: { method: stiff, total_time: 4, jacobian.kind: exact } }\n"))
        silent = [(failing, 1)] * 40 + [(going, 0)] * 40
        bad = []
        for model, status in silent:
            run = subprocess.run([os.path.abspath(args.server), os.path.basename(model), '--silent'], capture_output=True, text=True,
                                 cwd=model_dir, timeout=60 * SLOW)
            lines = [l for l in run.stderr.splitlines() if l.strip() and 'dX\'/dX is inf at t=0' not in l]
            if run.returncode != status or lines:
                bad.append((os.path.basename(model), run.returncode, run.stderr[-200:]))
        check('W837: --silent exits with the run\'s status and a clean stderr while MIR builds (80 exits, the Jacobian\'s '
              'failure among them)', not bad, bad[:2])
        bad = []
        for _ in range(20):
            p, r, snd, col, _ = launch_server(ode=going)
            try:
                col(is_done)
                snd(cmd='run.initial')
                col(is_done)
                snd(cmd='session.quit', save=False)
                if p.wait(timeout=60 * SLOW) != 0:
                    bad.append(p.returncode)
            finally:
                shutil.rmtree(r, ignore_errors=True)
        check('W837: --server quits right after a run with status 0 while MIR builds (20 exits)', not bad, bad[:2])
    finally:
        shutil.rmtree(model_dir, ignore_errors=True)


check_exit_during_native_build()


def check_autox_jacobian_failure():
    """W275: an exact derivative that is not finite during an autoX run (the
    sqrt term is present below a = 0.5, on the branch x = 0, where its slope
    is infinite while the right-hand side is 0) stops the run as a Stop does:
    the last converged point is stored as an end point (EP) with a label.
    The error carries the action "Switch to differences and continue": the
    command that sets the Jacobian to difference, then the one that restarts
    the continuation from that label with the run's own options; sent as
    they come they take the branch on past the failure to Par Min, and a
    recording of it replays to the same diagram."""
    model_dir = tempfile.mkdtemp(prefix='xppautjacfail')
    try:
        model = os.path.join(model_dir, 'rootfail.odex')
        with open(model, 'w') as f:
            f.write(versioned("par a=1.5\nx' = (a+1)*x + if(a<0.5)then(sqrt(x*x))else(0)\ninit x=0\noptions { integration: { jacobian.kind: exact, total_time: 1 } }\n"))
        p, r, snd, col, _ = launch_server(ode=model)
        try:
            col(is_done)
            snd(cmd='events.subscribe', events=['autox.info'])
            col(is_done)
            snd(cmd='recording.start')
            col(is_done)
            snd(cmd='autox.open')
            col(lambda e: e.get('ev') == 'window.created' and e.get('win') == 'diagram_1')
            col(is_done)
            snd(cmd='autox.configure_numerics', **{'step.initial': -0.1}, **{'step.max': 0.1}, **{'limits.parameter_min': -0.5}, **{'limits.parameter_max': 2}, **{'limits.steps': 100})
            col(is_done)
            snd(cmd='autox.configure_axes', plot_type='norm', variable='x', parameter1='a')
            col(is_done)
            snd(cmd='autox.run', kind='equilibrium')
            evs, _ = col(is_done, timeout=60 * SLOW)
            errs = [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            err = errs[-1] if errs else {}
            action = err.get('action') or {}
            cmds = action.get('commands') or [{}, {}]
            labs = [(lab, sym) for e in evs if e.get('ev') == 'autox.diagram' and e.get('op') == 'add'
                    for run in e['runs'] for _i, lab, sym in run.get('lab', [])]
            info = [e['stop'] for e in evs if e.get('ev') == 'autox.info' and e.get('stop')]
            check('W275: the exact Jacobian not finite in an autoX run is one error, at the equation, naming it and the point',
                  len(errs) == 1 and err.get('file') == 'rootfail.odex' and err.get('line') == 3
                  and err.get('error', '').startswith('autoX stopped: the exact Jacobian') and '(autoX at a=' in err.get('error', ''),
                  str(errs))
            check('W275: the run stored its last converged point as an end point, with a label, and says why it stopped',
                  bool(labs) and labs[-1][1] == 'end' and labs[-1][0] > 0 and info and info[-1].get('why') == 'jacobian',
                  '%s %s' % (labs, info))
            check('W275: the error offers Switch to differences and continue: set the Jacobian to difference, then restart from the end point',
                  action.get('label') == 'Switch to differences and continue' and len(cmds) == 2
                  and cmds[0] == {'cmd': 'set', 'kind': 'num', 'name': 'jacobian', 'text': 'difference'}
                  and cmds[1] == {'cmd': 'autox.run', 'kind': 'equilibrium', 'label': labs[-1][0] if labs else None}, str(action))
            before = sum(len(run['x']) for e in evs if e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for run in e['runs'])
            went = []
            for c in cmds:
                snd(**c)
                more, _ = col(is_done, timeout=60 * SLOW)
                went += more
            errs = [e for e in went if e.get('ev') in ('session.message', 'done') and 'error' in e]
            xs = [x for e in went if e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for run in e['runs'] for x in run['x']]
            info = [e['stop'] for e in went if e.get('ev') == 'autox.info' and e.get('stop')]
            check('W275: sending them takes the branch on, past the failure (a below 0.5) to Par Min, with no error',
                  not errs and xs and min(xs) < 0.4 and info and info[-1].get('why') == 'limits.parameter_min', '%s %s %s' % (errs, xs[-3:], info))
            branch_jacobians = lambda evs: sorted({(run['br'], run['jac']) for e in evs if e.get('ev') == 'autox.diagram' and e.get('op') == 'add'
                                                   for run in e['runs']})
            first = branch_jacobians(evs)
            second = branch_jacobians(went)
            check('W278: each run of the diagram says how its Jacobian was formed: the run with the exact Jacobian exact, the restart after the switch difference (one branch, two runs)',
                  first == [(1, 'exact')] and second == [(1, 'difference')], '%s %s' % (first, second))
            snd(cmd='recording.stop', file='click.recx')
            col(is_done)
            replay = replay_recording(args.server, model, os.path.join(r, 'click.recx'), r)
            replayed = [json.loads(l) for l in replay.stdout.splitlines() if l.strip()]
            points = sum(len(run['x']) for e in replayed if e.get('ev') == 'autox.diagram' and e.get('op') == 'add' for run in e['runs'])
            check('W275: a recording made with the click replays to the same diagram (the run stopped where it did, the restart from its label)',
                  points == before + len(xs), '%d %d %s' % (points, before + len(xs), replay.stderr[-300:]))
            snd(cmd='session.save_as', file='jac')
            col(is_done)
            snd(cmd='session.open_model', file='jac.snapx')
            reopened, ask = col(lambda e: is_done(e) or is_ask(e), timeout=60 * SLOW)
            if is_ask(ask or {}):
                snd(cmd='answer', id=ask['id'], key='d')  # the question to save this session first: don't
                more, _ = col(is_done, timeout=60 * SLOW)
                reopened += more
            check("W278: a saved and reopened session keeps each run's Jacobian",
                  branch_jacobians(reopened) == sorted(first + second), '%s %s' % (first + second, branch_jacobians(reopened)))
        finally:
            p.stdin.close()
            p.wait(timeout=10 * SLOW)
            shutil.rmtree(r, ignore_errors=True)
    finally:
        shutil.rmtree(model_dir, ignore_errors=True)


check_autox_jacobian_failure()


def check_settings_during_run():
    p, r, snd, col, _ = launch_server()
    is_prog = lambda e: e.get('ev') == 'job.progress'
    num = lambda evs: next((dict((f['key'], f['value']) for f in e['fields'])
                            for e in reversed(evs) if e.get('ev') == 'run.numerics'), None)
    iapp = lambda evs: next((dict(e['pars']).get('iapp') for e in reversed(evs) if is_state(e)), None)
    try:
        col(is_done)
        snd(cmd='events.subscribe', events=['run.numerics'])
        evs, _ = col(is_done)
        n0 = num(evs)
        fields = next((e['fields'] for e in evs if e.get('ev') == 'run.numerics'), [])
        meth = next((f for f in fields if f['key'] == 'method'), {})
        check('W106: data numerics sends the numerics: total, dt, method (by name, with its choices)',
              n0 is not None and n0.get('total_time') == 30 and n0.get('dt') == 0.05
              and meth.get('value') == 'runge_kutta'
              and next((f for f in fields if f['key'] == 'store_every'), {}).get('integer') is True, str(n0))
        snd(cmd='run.configure', total_time=1e7)
        evs, _ = col(is_done)
        check('W106: set kind num sets a numerics field (total), the numerics event says so',
              (num(evs) or {}).get('total_time') == 1e7, str(num(evs)))
        snd(cmd='run.configure', dt=0)
        evs, _ = col(is_done)
        errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('W106: a bad numerics value is an error naming the field, nothing changes',
              errs == ['Dt must be a number other than 0'] and num(evs) is None, str(errs))
        # W206: Store every N steps is `store_every`; its old name nout is refused, as any unknown key
        snd(cmd='set', kind='num', name='nout', value=1)
        evs, _ = col(is_done)
        errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('W206: set num refuses the old key nout, naming it', len(errs) == 1 and 'nout' in errs[0], str(errs))
        snd(cmd='run.configure', store_every=1)
        evs, _ = col(is_done)
        errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('W206: set num takes store_every', not errs, str(errs))
        # W116: what the value commands and set cannot take is the protocol's
        # error, the value left as it was (never a 0, never the ICs reset)
        snd(cmd='session.get_state')
        v_before = dict(next((e for e in reversed(col(is_done)[0]) if is_state(e)), {'ics': []})['ics']).get('V')
        for bad, expect in (
                (dict(cmd='set', kind='par', name='iapp'), 'set no longer takes parameters: send value.set_parameters (a formula: value.set_by_formula)'),
                (dict(cmd='value.set_parameters', values={'iapp': '0.2'}), 'Argument "values.iapp" must be a finite number'),
                (dict(cmd='set', kind='parm', name='iapp', value=0.2), 'set takes kind delay, bc or num, not "parm"'),
                (dict(cmd='value.set_parameters', values={'nosuch': 0.2}), 'Argument "values": no parameter named "nosuch" in the model'),
                (dict(cmd='initial_conditions.set', values={'nosuch': 0.2}), 'Argument "values": no variable named "nosuch" in the model'),
                (dict(cmd='value.slide', name='nosuch', value=0.2), 'Argument "name": no parameter or variable named "nosuch" in the model'),
                (dict(cmd='value.slide', name='iapp'), 'Missing argument "value"'),
                (dict(cmd='set.restore_defaults', scope='pars'), 'Invalid choice "pars" for scope')):
            snd(cmd='initial_conditions.set', values={'v': 0.25})
            evs, _ = col(is_done)
            iapp0 = iapp(evs)
            snd(**bad)
            evs, _ = col(is_done)
            errs = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
            snd(cmd='session.get_state')
            st = next((e for e in reversed(col(is_done)[0]) if is_state(e)), None)
            check('W116: %s is refused (%s), iapp and V as they were' % (json.dumps(bad), expect),
                  errs == [expect] and st and dict(st['pars']).get('iapp') == iapp0 and dict(st['ics']).get('V') == 0.25,
                  '%s; %s' % (errs, st and (dict(st['pars']).get('iapp'), dict(st['ics']).get('V'))))
        snd(cmd='initial_conditions.set', values={'v': v_before})  # the ICs the checks after expect
        col(is_done)
        snd(cmd='run.configure', method='cvode')
        evs, _ = col(is_done)
        m = num(evs)
        snd(cmd='run.configure', method='runge_kutta')
        evs, _ = col(is_done)
        taken = num(evs)
        snd(cmd='run.configure', method='3')
        refused, _ = col(is_done)
        errs = [e.get('error') for e in refused if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('W106: set num method takes its name (the key of the method table), never its number',
              m and m.get('method') == 'cvode' and (taken or {}).get('method') == 'runge_kutta'
              and len(errs) == 1 and '`3` is not a method' in errs[0] and num(refused) is None, str((m, taken, errs)))
        snd(cmd='run.initial')
        # a step taken, so a row past t = 0 is stored before the Stop below (the first progress may come at step 0:
        # Windows' clang ASan build stopped there, CI 45534065753)
        evs, prog = col(lambda e: is_prog(e) and e.get('n', 0) >= 1, timeout=30 * SLOW)
        snd(cmd='value.set_parameters', values={'iapp': 0.3})
        snd(cmd='run.configure', total_time=50)
        snd(cmd='run.configure', store_every=0)  # bad: its error comes after the run
        snd(cmd='session.get_state')
        snd(cmd='data.page', **{'from_row': 0, 'count': 1})  # control, behind the sets: they were taken
        evs, _ = col(lambda e: e.get('ev') == 'data.updated')
        during = [e for e in evs if e.get('ev') == 'session.message']
        dones = [e for e in evs if e.get('ev') == 'done']  # the state's own, answered at once (session.get_state)
        check('W106: options sent during a run get no done or error while it runs; state still shows the '
              'values it runs with', prog is not None and not during and len(dones) == 1 and dones[0].get('status') == 'ok'
              and iapp(evs) == 0.05,
              'progress %s, iapp %s, during %s, dones %s, events %s' % (prog is not None, iapp(evs), during,
                                                                       [d.get('status') for d in dones], [e.get('ev') for e in evs]))
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        stopped = [e for e in evs if e.get('ev') == 'job.stopped']
        rows = next((e['rows'] for e in reversed(evs) if is_state(e)), 0)
        check('W106: the run went on with Total 1e7 until the Abort (stopped), the options not applied yet',
              stopped and rows > 1 and iapp(evs) == 0.05 and num(evs) is None, str(stopped))
        after = []
        for _ in range(3):
            more, _ = col(is_done)
            after.append(more)
        errs = [[e.get('error') for e in m if e.get('ev') in ('session.message', 'done') and e.get('error')] for m in after]
        check('W106: then each option is a command of its own, in order: the bad one an error after the run',
              iapp(after[0]) == 0.3 and (num(after[1]) or {}).get('total_time') == 50
              and errs == [[], [], ['Argument "store_every" must be at least 1']], str(errs))
        snd(cmd='data.page', **{'from_row': rows - 1, 'count': 1})
        evs, br = col(lambda e: e.get('ev') == 'data.updated')
        col(is_done)
        live = br and br['data']
        code, out, err = run_replay([
            {'cmd': 'run.configure', 'total_time': 1e7},
            {'cmd': 'run.configure', 'method': 'runge_kutta'},
            {'cmd': 'run.initial'},
            {'cmd': 'run.stop', 'at': {'what': 'integrate', 'rows': rows, 't': 0}},
            {'cmd': 'data.page', 'from_row': rows - 1, 'count': 1}])
        ref = next((e['data'] for e in map(json.loads, out.splitlines()) if e.get('ev') == 'data.updated'), None)
        check('W106: the rows the run stored are those of a run with the old values (the options did not '
              'reach it)', code == 0 and live and live == ref, '%s vs %s (%s)' % (live, ref, err[-200:]))
        snd(cmd='run.initial')
        evs, _ = col(is_done, timeout=60 * SLOW)
        rows2 = next((e['rows'] for e in reversed(evs) if is_state(e)), 0)
        snd(cmd='data.page', **{'from_row': rows2 - 1, 'count': 1})
        evs, br = col(lambda e: e.get('ev') == 'data.updated')
        col(is_done)
        code, out, err = run_replay([
            {'cmd': 'value.set_parameters', 'values': {'iapp': 0.3}},
            {'cmd': 'run.configure', 'total_time': 50},
            {'cmd': 'run.configure', 'method': 'runge_kutta'},
            {'cmd': 'run.initial'},
            {'cmd': 'data.page', 'from_row': 1000, 'count': 1}])
        ref = next((e['data'] for e in map(json.loads, out.splitlines()) if e.get('ev') == 'data.updated'), None)
        check('W106: the next run uses them (Total 50: 1001 rows, iapp 0.3: the rows of a run set so)',
              rows2 == 1001 and br and br['data'] == ref, '%d rows, %s vs %s' % (rows2, br and br['data'], ref))
    finally:
        stop_server(p, r, snd)


check_settings_during_run()


# W825 (#906): session.get_state sent during a computation answers its session.state, the values the run
# runs with, before its done, as at the end of every command. The state is waited for as the command's own
# answer: the run's first stored row also sends a session.state, which lands in the stream at a moment the
# client does not control, so the check first waits for the run's second job.progress (a later step, past
# that row) and only then reads the answer to its own get_state.
def check_state_answer_during_run():
    is_prog = lambda e: e.get('ev') == 'job.progress'
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        snd(cmd='run.configure', total_time=1e7)
        col(is_done)
        snd(cmd='run.initial')
        col(is_prog, timeout=30 * SLOW)
        col(is_prog, timeout=30 * SLOW)
        snd(cmd='value.set_parameters', values={'iapp': 0.3})  # kept for after the run: the state shows 0.05
        snd(cmd='session.get_state')
        evs, end = col(is_done, timeout=30 * SLOW)
        states = [e for e in evs if is_state(e)]
        check('W825: session.get_state during a run sends its session.state (the values it runs with) before its done',
              end is not None and end.get('status') == 'ok' and len(states) == 1
              and dict(states[0]['pars']).get('iapp') == 0.05,
              'events %s' % [e.get('ev') for e in evs])
        snd(cmd='run.stop')
        col(is_done, timeout=30 * SLOW)
    finally:
        stop_server(p, r, snd)


check_state_answer_during_run()


# W95: a command sent right behind one that asks, before the client saw the
# question, is kept for after that command, never lost: its own done comes
# (the key g opens a menu; the state behind it runs once the menu is answered)
def check_kept_behind_ask():
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        snd(cmd='session.open_model')
        snd(cmd='session.get_source')
        evs, ask = col(lambda e: e.get('ev') == 'ask')
        snd(cmd='answer', id=ask['id'], ok=0)
        evs, _ = col(is_done)
        evs2, _ = col(is_done)
        check('W95: a command sent before a question it could not see runs after that command (equations, own done)',
              any(x.get('ev') == 'session.equations' for x in evs2) and not any(x.get('ev') == 'session.equations' for x in evs),
              str([x.get('ev') for x in evs2]))
    finally:
        stop_server(p, r, snd)
check_kept_behind_ask()



def check_open_reload():
    """W61: File > Open model and Reload load in this process. Open asks
    (save first / don't save), then the page gets a new hello and the new
    model's state; Reload keeps the values by name and takes the file's
    edits; a model that cannot be loaded leaves the one before running,
    integrating to the same data."""
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        other = os.path.join(r, 'other.ode')
        with open(other, 'w') as f:
            f.write('par a=1\ninit x=0.5\nx\'=-a*x\n@ total=5, dt=0.05\ndone\n')
        with open(os.path.join(r, 'broken.ode'), 'w') as f:
            f.write('par a=1\nx\'=-a*y+\ndone\n')
        with open(os.path.join(r, 'badoption.ode'), 'w') as f:
            f.write('par a=1\nx\'=-a*x\n@ nmesh=0\ndone\n')

        def rows_of(name):
            """the stored data as written by the browser (csv), comments dropped"""
            snd(cmd='data.export', target='table', format='csv', file=name)
            col(is_done)
            with open(os.path.join(r, name)) as f:
                return [l.strip() for l in f if l.strip() and not l.startswith('#')]

        def integrate():
            snd(cmd='run.initial')
            col(is_done)

        def open_model(file, key='d'):
            """open file, answering its question with key; the events until done"""
            snd(cmd='session.open_model', file=file)
            got = []
            while True:
                evs, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=20 * SLOW)
                got += evs
                if e is None or e['ev'] == 'done':
                    return got
                if key:
                    snd(cmd='answer', id=e['id'], key=key)
                else:
                    snd(cmd='answer', id=e['id'], ok=0)

        # W135: Open replaces all definitions, including slots absent from the next model.
        for model, preset in [('lecar', '@ s1=iapp,slo1=-1,shi1=2\n'),
                              ('vanderpol', '@ s1=x,slo1=-3,shi1=3\n')]:
            with open(os.path.join('examples', 'ode', model + '.ode')) as f:
                source = f.read()
            filename = 'w135-' + model + '.ode'
            with open(os.path.join(r, filename), 'w') as f:
                f.write(preset + source)
            switched = last_state(open_model(filename))
            expected = 'iapp' if model == 'lecar' else 'x'
            check('W135: Open %s replaces the sliders with its @ presets' % model,
                  switched and [d['name'] for d in switched['sliders'] if d['name']] == [expected],
                  str(switched and switched.get('sliders')))
        with open(os.path.join(r, 'w317-sliders.odex'), 'w') as f:
            f.write(versioned("par a=1\nx'=0\ninit x=0\noptions { interface: { sliders: [" +
                    ', '.join('{ name: a, low: 0, high: %d }' % i for i in range(2, 7)) + " ] } }\n"))
        native = last_state(open_model('w317-sliders.odex'))
        check('W317: a native preset list supplies all five sliders',
              native and len(native['sliders']) == 5 and [d['hi'] for d in native['sliders']] == list(range(2, 7)), str(native and native['sliders']))
        open_model('lecar.odex')
        integrate()
        first = rows_of('lecar1.csv')
        snd(cmd='autox.open')
        evs, _ = col(is_done)

        def made(evs, event, win):
            return any(e.get('ev') == event and e.get('win') == win for e in evs)

        check('File/autoX opens window 101 before the open', made(evs, 'window.created', 'diagram_1'), '')
        evs = open_model('other.ode', key=None)
        asks = [e for e in evs if e.get('ev') == 'ask']
        check('open asks first, offering to save (choice s/d)',
              asks and asks[0]['kind'] == 'choice' and asks[0].get('keys') == 'sd', str(asks[:1]))
        check('open cancelled: no hello, lecar still loaded',
              not [e for e in evs if e.get('ev') == 'hello'] and not made(evs, 'window.destroyed', 'diagram_1')
              and last_state(evs)['ics'][0][0] == 'V',
              str(last_state(evs))[:120])
        evs = open_model('other.ode')
        hello = next((e for e in evs if e.get('ev') == 'hello'), None)
        st = last_state(evs)
        check("open: the model before's autoX window goes", made(evs, 'window.destroyed', 'diagram_1'), '')
        check('open loads the model here: a new hello names it', hello is not None and hello.get('file') == 'other.odex',
              str(hello)[:120])
        check('open: the state is the new model\'s', st and st['pars'] == [['a', 1]] and st['ics'] == [['X', 0.5]],
              str(st)[:200])
        integrate()
        other1 = rows_of('other1.csv')
        check('the opened model integrates (its 101 rows and their heading)', len(other1) == 102, str(other1[:3]))

        # Reload after editing: a's value set in the session stays, the new b comes with its file value
        snd(cmd='value.set_parameters', values={'a': 3})
        col(is_done)
        snd(cmd='initial_conditions.set', values={'X': 2})
        col(is_done)
        with open(os.path.splitext(other)[0] + '.odex', 'w') as f:
            f.write(versioned('par a=1, b=7\ninit x=0.5\nx\'=-a*x+b*0\noptions { integration: { total_time: 5, dt: 0.05 } }\n'))
        snd(cmd='session.reload_model')
        evs, ask = col(lambda e: e.get('ev') == 'ask' or is_done(e))
        check('reload asks first, as Open model does (W59d): Save session s, Don\'t save d',
              ask and ask.get('kind') == 'choice' and ask.get('keys') == 'sd'
              and ask.get('choices') == ['Save session', "Don't save"] and 'Reload other.odex?' in ask.get('question', ''),
              str(ask))
        if ask and ask.get('ev') == 'ask':
            snd(cmd='answer', id=ask['id'], key='d')
            evs, _ = col(is_done)
        st = last_state(evs)
        hello = next((e for e in evs if e.get('ev') == 'hello'), None)
        check('reload: a new hello, the file\'s own defaults', hello is not None
              and hello.get('defaults', {}).get('pars') == [1, 7], str(hello and hello.get('defaults')))
        check('reload keeps the values by name, the new parameter from the file',
              st and st['pars'] == [['a', 3], ['b', 7]] and st['ics'] == [['X', 2]], str(st and (st['pars'], st['ics'])))
        # the numerics too: nUmerics/Total 10 survives a reload (the file says 5)
        snd(cmd='run.configure', total_time=10)
        col(is_done)
        snd(cmd='session.reload_model')
        _, ask = col(lambda e: e.get('ev') == 'ask')
        if ask:
            snd(cmd='answer', id=ask['id'], key='d')
        col(is_done)
        integrate()
        check('reload keeps the numerics: Total 10 gives 201 rows', len(rows_of('other_t10.csv')) == 202, '')

        # a model that cannot be loaded: the one before stays, integrating to the same data
        snd(cmd='value.set_parameters', values={'a': 1})
        col(is_done)
        snd(cmd='initial_conditions.set', values={'X': 0.5})
        col(is_done)
        integrate()
        before = rows_of('other2.csv')
        evs = open_model('broken.ode')
        errs = [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('a broken model: an error, no hello',
              errs and errs[-1].get('file') == 'broken.ode' and not [e for e in evs if e.get('ev') == 'hello'],
              str(errs)[:200])
        check('a broken model: the model before is still loaded, its values untouched',
              last_state(evs)['pars'] == [['a', 1], ['b', 7]], str(last_state(evs))[:200])
        evs = open_model('badoption.ode')
        errs = [e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        check('a refused option value: an error naming the file, line and value, the model before kept (W119)',
              errs and errs[-1].get('file') == 'badoption.ode' and 'nmesh=0' in errs[-1]['error']
              and not [e for e in evs if e.get('ev') == 'hello']
              and last_state(evs)['pars'] == [['a', 1], ['b', 7]], str(errs)[:300])
        evs = open_model('missing.ode')
        check('a missing model: an error naming the file (line 0: it cannot be read), nothing asked',
              [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('file') == 'missing.ode' and e.get('line') == 0]
              and not [e for e in evs if e.get('ev') == 'ask'], str(evs)[:200])
        integrate()
        after = rows_of('other3.csv')
        check('after a failed open the model integrates to the same data', after == before and len(after) > 100,
              '%d vs %d rows' % (len(after), len(before)))

        # back to lecar: the same data as the first run, nothing of other.ode left
        evs = open_model(os.path.basename(args.ode))
        check('open back the first model: its hello', any(e.get('ev') == 'hello' for e in evs), '')
        integrate()
        check('the first model integrates to its first data again', rows_of('lecar2.csv') == first, '')
        check('the process is alive after it all', p.poll() is None, '')
    finally:
        stop_server(p, r, snd)


# W65: what the page displays is the core's (docs/protocol.md "Display state"):
# earlier runs until Erase (the `runs` event), the zoom shown and the earlier
# runs' toggle (`display`, `plots` zoom/runs), autoX's hidden branches and zoom
# (`autoxview`).
def check_display_state():
    p, r, snd, col, _ = launch_server(NO_THROTTLE)

    def after(**cmd):
        snd(**cmd)
        return col(is_done, timeout=60 * SLOW)[0]


    runs_of = lambda evs: [e for e in evs if e.get('ev') == 'plot.runs']
    added = lambda evs: [x for e in runs_of(evs) for x in e['add']]
    win1 = lambda evs: [w for e in evs if e.get('ev') == 'plot.shown' for w in e['windows'] if w['win'] == 'main']
    full = whole_series
    try:
        col(is_done)
        evs = after(cmd='events.subscribe', events=['plot.series', 'plot.shown'])
        w = win1(evs)
        check('display: a window shows its own axes and its earlier runs at first',
              w and w[-1].get('zoom') == {'x': None, 'y': None} and w[-1].get('runs') == 1, str(w))
        check('display: no runs event before there is a run', not runs_of(evs))
        evs = after(cmd='run.initial')
        first = full(evs)[-1]
        check('display: the first run has nothing before it', not added(evs) and not any(e['erased'] for e in runs_of(evs)))
        evs = after(cmd='run.initial')
        cols1 = {c['col']: c['data'] for c in first['columns']}
        check('display: a second run keeps the first as an earlier run (one runs event: keep, the series the client'
              ' holds, not its data again)',
              len(runs_of(evs)) == 1 and runs_of(evs)[0]['keep'] == 1 and not added(evs)
              and all(e['erased'] == 0 and not e['clear'] and e['drop'] == 0 for e in runs_of(evs)), str(runs_of(evs))[:300])
        evs = after(cmd='events.subscribe', events=['plot.series', 'plot.shown'])
        got = added(evs)
        check('display: asking for the data again sends the earlier runs whole, once: the data of the first run',
              len(runs_of(evs)) == 1 and runs_of(evs)[0]['clear'] == 1 and len(got) == 1
              and got[0]['rows'] == first['rows'] and got[0]['curves'] == first['curves']
              and {c['col']: values(c, None) for c in got[0]['columns']} == cols1, str(runs_of(evs))[:200])
        evs = after(cmd='window.redraw')
        check('display: Redraw preserves the retained trajectory without clearing it',
              all(e['clear'] == 0 and e['erased'] == 0 for e in runs_of(evs)))
        evs = after(cmd='events.subscribe', events=['plot.series', 'plot.shown'])
        got = added(evs)
        check('display: retained values remain unchanged after Redraw',
              len(got) == 1 and {c['col']: values(c, None) for c in got[0]['columns']} == cols1)
        evs = after(cmd='window.clear')
        check('display: Erase forgets the earlier runs and hides the current one',
              len(runs_of(evs)) == 1 and runs_of(evs)[0]['clear'] == 1 and runs_of(evs)[0]['erased'] == 1
              and not added(evs), str(runs_of(evs)))
        evs = after(cmd='window.redraw')
        check('display: Redraw unhides the current run without another history clear',
              len(runs_of(evs)) == 1 and runs_of(evs)[0]['clear'] == 0 and runs_of(evs)[0]['erased'] == 0
              and not added(evs), str(runs_of(evs)))

        evs = after(cmd='window.set_display', window='main', x_range=[0, 10], y_range=[-0.5, 0.5], show_earlier_runs=False)
        w = win1(evs)
        check('display: a zoom and the runs toggle are held by the window and sent in plots',
              w and w[-1]['zoom'] == {'x': [0, 10], 'y': [-0.5, 0.5]} and w[-1]['runs'] == 0, str(w))
        evs = after(cmd='window.set_display', window='main', x_range=[])
        w = win1(evs)
        check('display: null returns one axis to the window own axes', w and w[-1]['zoom'] == {'x': None, 'y': [-0.5, 0.5]}, str(w))
        evs = after(cmd='window.set_display', window='main', x_range=[5, 1])
        check('display: a range with low not below high is refused, the zoom unchanged',
              any((e.get('ev') == 'done' and e.get('status') == 'error') or (e.get('ev') in ('session.message', 'done') and 'error' in e) for e in evs) and not win1(evs), str(evs)[:200])
        evs = after(cmd='window.set_display', window='graph_6', x_range=[0, 1])
        check('display: an unknown window is refused',
              any(e.get('ev') == 'done' and e.get('status') == 'error' for e in evs), str(evs)[:200])
        evs = after(cmd='window.set_bounds',x_min=-1,x_max=1,y_min=-1,y_max=1)
        w = win1(evs)
        check('display: other axes of the window drop the zoom', w and w[-1]['zoom'] == {'x': None, 'y': None}, str(w))
    finally:
        stop_server(p, r, snd)

    p, r, snd, col, _ = launch_server(NO_THROTTLE)
    try:
        col(is_done)
        snd(cmd='events.subscribe', events=['autox.info'])
        evs, _ = col(is_done)
        av = lambda evs: [e for e in evs if e.get('ev') == 'autox.view']
        check('autoxview: sent at once after data, nothing hidden, the diagram own axes',
              [(e['earlier'], e['show'], e['active'], e['views']) for e in av(evs)] == [(0, 0, 'diagram_1', [{'name':'diagram_1','zoom': {'x': None, 'y': None}}])],
              str(av(evs)))
        evs = lecar_to_autox(snd, col)
        n = len(rebuild_diagram(evs, []))
        check('autoxview: a run hides nothing', not av(evs) or av(evs)[-1]['earlier'] == 0, str(av(evs)))
        snd(cmd='autox.hide_earlier')
        evs, _ = col(is_done)
        snd(cmd='autox.redraw')
        evs2, _ = col(is_done)
        got = av(evs) + av(evs2)
        check('autoxview: Clear makes the points so far the earlier branches, hidden',
              got and got[-1]['earlier'] == n and got[-1]['show'] == 0 and n > 1, str(got) + ' n=%d' % n)
        snd(cmd='autox.set_display', show_earlier=True, x_range=[0.1, 0.2])
        evs, _ = col(is_done)
        check('autoxview: show and the zoom are set by auto display',
              av(evs) and av(evs)[-1] == dict(av(evs)[-1], earlier=n, show=1, views=[{'name':'diagram_1','zoom': {'x': [0.1, 0.2], 'y': None}}]),
              str(av(evs)))
        snd(cmd='autox.set_display', x_range=[3, 3])
        evs, _ = col(is_done)
        check('autoxview: a bad range is refused', any(e.get('ev') in ('session.message', 'done') and 'error' in e for e in evs), str(evs)[:200])
        snd(cmd='window.close', window='diagram_1')
        evs, _ = col(is_done)
        check('autoxview: closing autoX resets it', av(evs) and av(evs)[-1]['earlier'] == 0
              and av(evs)[-1]['views'] == [{'name':'diagram_1','zoom': {'x': None, 'y': None}}], str(av(evs)))
    finally:
        stop_server(p, r, snd)


def check_silent_commands():
    """W56: --silent is a built-in script of the protocol's own commands.
    Each command it uses where the interface had none (data.export of
    the output columns with replace,
    file, dfield write, equilibrium write) writes, through --server, the very
    file the --silent run writes; its .recx also plays silently with the
    same success/error result. --silent prints nothing on stdout."""
    def silent(ode, *flags):
        d = tempfile.mkdtemp(prefix='xppsilent')
        copy_model(ode, d)
        r = subprocess.run([os.path.abspath(args.server), os.path.basename(ode), '--silent'] + list(flags), cwd=d,
                           capture_output=True, text=True, timeout=60 * SLOW)
        return d, r

    def script(ode, lines, before=None):
        d = tempfile.mkdtemp(prefix='xppscript')
        copy_model(ode, d)
        if before:
            before(d)
        r = run_commands(args.server, ode, lines, d)
        path = make_recording(args.server, ode, lines, d)
        quiet = subprocess.run([os.path.abspath(args.server), path, '--silent', '--yes'], cwd=d,
            capture_output=True, text=True, encoding='utf-8', timeout=60 * SLOW)
        r.returncode = quiet.returncode
        r.stderr = quiet.stderr
        if quiet.stdout:
            raise AssertionError('silent recording emitted interface events')
        return d, r

    def read(d, n):
        path = os.path.join(d, n)
        return open(path, 'rb').read().replace(b'\r', b'') if os.path.exists(path) else None

    go = [{'cmd': 'run.initial'}]
    dirs = []
    try:
        s, r = silent(args.ode, '--dfdraw', '4', '--equil', '0')
        dirs.append(s)
        check('--silent writes nothing on stdout', r.returncode == 0 and r.stdout == '', r.stdout[:300])
        stale = lambda d: open(os.path.join(d, 'output.dat'), 'w').write('stale\n')
        c, rc = script(args.ode, go + [
            {'cmd': 'data.export', 'target': 'output', 'format': 'dat', 'file': 'output.dat'},
            {'cmd': 'equilibrium.export', 'file': 'equil.dat'},
            {'cmd': 'direction_field.compute', 'grid': 16, 'scaled': False},
            {'cmd': 'direction_field.export', 'file': 'dirfields.dat'}])
        dirs.append(c)
        check('the script with --silent\'s commands runs through', rc.returncode == 0, rc.stderr[-300:])
        check('data.export of the output columns: --silent\'s output.dat',
              read(c, 'output.dat') is not None and read(c, 'output.dat') == read(s, 'output.dat'))
        # --silent replaces the file that is there, unasked
        over, ro = silent(args.ode)
        dirs.append(over)
        stale(over)
        ro = subprocess.run([os.path.abspath(args.server), os.path.basename(args.ode), '--silent'], cwd=over,
                            capture_output=True, text=True, timeout=60 * SLOW)
        check('--silent writes its output.dat over the file there, unasked',
              ro.returncode == 0 and read(over, 'output.dat') == read(s, 'output.dat') and 'Replace it' not in ro.stderr, ro.stderr[-300:])
        check('equilibrium write: --silent --equil 0\'s equil.dat',
              read(c, 'equil.dat') is not None and read(c, 'equil.dat') == read(s, 'equil.dat'))
        df = read(c, 'dirfields.dat') or b''
        check('dfield write: the direction field shown, one arrow a line (17 x 17), in --silent --dfdraw 4\'s form',
              len(df.splitlines()) == 17 * 17 and df == read(s, 'dirfields.dat'),
              '%d lines' % len(df.splitlines()))
        bad, rb = script(args.ode, [{'cmd': 'direction_field.export', 'file': 'none.dat'}])
        dirs.append(bad)
        check('dfield write with no field shown is an error, and writes nothing',
              rb.returncode == 1 and rb.outcome == 1 and '"error"' in rb.stdout and read(bad, 'none.dat') is None, rb.stdout[-300:])

        dirs.append(tempfile.mkdtemp(prefix='xpppost'))
        post = os.path.join(dirs[-1], 'post.odex')
        with open(post, 'w') as f:
            f.write(versioned("x'=-x+sin(t)\ninit x=0.5\noptions { integration: { total_time: 50, dt: .05 }, analysis: { histogram.column: x, histogram.low: -1, histogram.high: 1, histogram.bins: 20 }, output: { after_run: histogram } }\n"))
        s, r = silent(post)
        dirs.append(s)
        c, rc = script(post, go + [{'cmd': 'histogram.compute'},
                                   {'cmd': 'data.export', 'target': 'output', 'format': 'dat',
                                    'file': 'output.dat'}])
        dirs.append(c)
        hist = read(c, 'output.dat') or b''
        check('histogram.compute: the model\'s @ postprocess histogram (20 bins), as --silent writes it',
              len(hist.splitlines()) == 21 and hist == read(s, 'output.dat'), '%d lines' % len(hist.splitlines()))
    finally:
        for d in dirs:
            shutil.rmtree(d, ignore_errors=True)


check_silent_commands()

def check_export_elements():
    """W346: run requests populate the session before any export, in every mode."""
    import xml.etree.ElementTree as ET
    from unittest.mock import patch
    from collections import Counter

    model = 'tools/models/export-elements.ode'
    binary = os.path.abspath(args.server)
    go = [{'cmd': 'run.initial'}]

    def elements(data, fmt):
        """the picture's items as (kind, color, text): a path or a dot (a marker) in its color, a text in its color"""
        text = data.decode('utf-8')
        if fmt == 'svg':
            result = []
            for node in ET.fromstring(text).iter():
                tag = node.tag.rsplit('}', 1)[-1]
                if tag == 'polyline':
                    result.append(('path', node.get('stroke'), ''))
                elif tag == 'circle':
                    result.append(('dot', node.get('fill'), ''))
                elif tag == 'text':
                    result.append(('text', node.get('fill'), ''.join(node.itertext()).strip()))
            return result
        hexed = lambda r, g, b: '#%02x%02x%02x' % tuple(round(float(v) * 255) for v in (r, g, b))
        result, stroke, fill, curved = [], '#000000', '#000000', False
        for line in text.split('stream\n', 1)[1].splitlines():
            m = re.fullmatch(r'(\S+) (\S+) (\S+) (RG|rg)', line)
            if m:
                if m.group(4) == 'RG':
                    stroke = hexed(*m.group(1, 2, 3))
                else:
                    fill = hexed(*m.group(1, 2, 3))
            elif line.endswith(' c'):
                curved = True
            elif line == 'S':
                result.append(('path', stroke, ''))
            elif line == 'f':
                result.append(('dot' if curved else 'fill', fill, ''))
                curved = False
            elif line.endswith(' Tj'):
                result.append(('text', fill, line[line.index('('):]))
        return result

    with tempfile.TemporaryDirectory(prefix='xppexport') as root, patch.dict(os.environ, HOME=root):
        server = Server(binary, model, run=root)
        try:
            server.collect(is_done)
            server.send(cmd='events.subscribe', events=['nullcline.curves', 'direction_field.field'])
            server.collect(is_done)
            server.send(**go[0]); events, _ = server.collect(is_done)
            nc = next((e for e in events if e.get('ev') == 'nullcline.curves' and e.get('x') and e.get('y')), None)
            df = next((e for e in events if e.get('ev') == 'direction_field.field' and e.get('grid')), None)
            check('W346: a run publishes requested nullclines and field without a separate command',
                  nc is not None and df is not None, str(events[-3:])[:300])
            expected_files = {}
            picture_values = []
            for fmt in ('pdf', 'svg'):
                name = 'server.' + fmt
                def form(e):
                    picture_values[:] = e['values']
                    return {'ok': 1, 'values': e['values']}
                server.send(cmd='plot.export', format=fmt, file=name)
                server.answer_asks(is_done, {
                    'choice': lambda e: {'key': 'p' if fmt == 'pdf' else 'v'},
                    'form': form, 'file': lambda e: {'file': name}})
                with open(os.path.join(root, name), 'rb') as f:
                    expected_files[fmt] = elements(f.read(), fmt)
        finally:
            server.close()
        for fmt in ('pdf', 'svg'):
            expected = expected_files[fmt]
            # W664: XPPAUT's @ plotfmt names a format, imported as the model's name with it as the picture file
            variant = os.path.join(root, 'export-elements-' + fmt + '.ode')
            with open(model) as f:
                lines = f.read().rstrip('\n').split('\n')
            with open(variant, 'w') as f:
                f.write('\n'.join(lines[:-1] + ['@ plotfmt=' + fmt, lines[-1]]) + '\n')
            result = subprocess.run([binary, os.path.basename(variant), '--silent', '--yes'],
                                    cwd=root, capture_output=True, text=True, timeout=60 * SLOW)
            pictures = glob.glob(os.path.join(root, 'export-elements-' + fmt + '.' + fmt))
            actual = elements(open(pictures[0], 'rb').read(), fmt) if pictures else []
            for leftover in [variant, os.path.splitext(variant)[0] + '.odex'] + pictures:
                if os.path.exists(leftover):
                    os.remove(leftover)  # the recording below plays with the folder's models
            check('W346: silent/server ' + fmt + ' element lists agree',
                  result.returncode == 0 and bool(actual) and actual == expected,
                  str((len(expected), len(actual), next(((a, b) for a, b in zip(expected, actual) if a != b), None)))
                  + result.stderr[-300:])
            counts = Counter((kind, color) for kind, color, _ in actual)
            check('W346: ' + fmt + ' holds both nullclines (XPPAUT\'s colors 2 and 7) and label text',
                  counts['path', '#f06400'] > 0 and counts['path', '#00e100'] > 0
                  and any(kind == 'text' for kind, _, _ in actual), str(counts))
            # each arrow is a path with a dot at its head
            check('W346: ' + fmt + ' holds all 25 requested field arrows', counts['dot', '#000000'] == 25, str(counts))
        annotations = go + [dict(cmd='annotation.add_text',window='main',x=.2,y=.4,text='W346label'),
            dict(cmd='plot.freeze_curve',color='#ffcd00',draw='line',dash='solid',width=1,marker='circle',marker_size=3,key='W346frozen',name='frz1')]
        for fmt in ('pdf','svg'): annotations.append(dict(cmd='plot.export',format=fmt,file='annotated.'+fmt))
        result = run_commands(binary, model, annotations, root)
        annotated = {}
        for fmt in ('pdf', 'svg'):
            with open(os.path.join(root, 'annotated.' + fmt), 'rb') as f:
                annotated[fmt] = elements(f.read(), fmt)
        recording = make_recording(binary, model, annotations, root)
        result = subprocess.run([binary, recording, '--silent', '--yes'], cwd=root,
                                capture_output=True, text=True, timeout=60 * SLOW)
        for fmt in ('pdf', 'svg'):
            with open(os.path.join(root, 'annotated.' + fmt), 'rb') as f:
                replayed = elements(f.read(), fmt)
            check('W346: silent/server ' + fmt + ' preserve a label and frozen curve',
                  result.returncode == 0 and replayed == annotated[fmt]
                  and any('W346label' in text for _, _, text in replayed)
                  and len(replayed) > len(expected_files[fmt]), result.stderr[-300:])
        # ncdraw=2 and dfdraw=4 use the ordinary writer in both modes.
        server = Server(binary, model, run=root, extra_args=('--ncdraw', '2', '--dfdraw', '4'))
        try:  # a registry run carries no replace permission: the files it replaces are answered
            server.collect(is_done)
            server.send(**go[0])
            server.answer_asks(is_done, {'choice': lambda e: {'key': 'y'}})
        finally:
            server.close()
        with open(os.path.join(root, 'nullclines.dat'), 'rb') as f:
            dump = f.read()
        with open(os.path.join(root, 'dirfields.dat'), 'rb') as f:
            field_dump = f.read()
        result = subprocess.run([binary, os.path.basename(model), '--silent', '--yes', '--ncdraw', '2', '--dfdraw', '4'],
                                cwd=root, capture_output=True, text=True, timeout=60 * SLOW)
        check('W346: ncdraw=2 dumps the same nullclines in server and silent',
              result.returncode == 0 and dump and dump.splitlines()[0].split()[0] in (b'1', b'2') and len(dump.splitlines()[0].split()) == 5
              and dump == open(os.path.join(root, 'nullclines.dat'), 'rb').read(), result.stderr[-300:])
        check('W346: dfdraw=4 dumps the same 25 arrows in server and silent',
              len(field_dump.splitlines()) == 25
              and field_dump == open(os.path.join(root, 'dirfields.dat'), 'rb').read())


check_export_elements()


def check_outcomes_once():
    """W133: results, file places, film failures, and every exit route."""
    d = tempfile.mkdtemp(prefix='xppoutcomes')
    try:
        with open(os.path.join(d, 'linear.odex'), 'w') as f:
            f.write(versioned("par a=1\nx'=a\ny'=a\ninit x=0,y=0\naux type=1\naux branch=1\naux f2=0\noptions { integration: { dt: .1, total_time: 1 } }\n"))
        with open(os.path.join(d, 'fit.dat'), 'w') as f:
            f.write(''.join('%d %d\n' % (t, 2*t) for t in range(6)))
        def run(lines, *flags):
            if any((c.get('cmd') == 'run.stop' and 'at' in c) or c.get('cmd') == 'kinescope.capture' for c in lines):
                path = make_recording(args.server, os.path.join(d, 'linear.odex'), lines, d)
                with open(path, encoding='utf-8') as f:
                    run.places = [(i, l.rstrip()) for i, l in enumerate(f, 1) if l.startswith('{')]
                r = replay_recording(args.server, os.path.join(d, 'linear.odex'), path, d,
                    pixel_answers=[c for c in lines if 'rgb' in c])
            else:
                r = run_commands(args.server, os.path.join(d, 'linear.odex'), lines, d, flags)
                if not any('rgb' in c for c in lines):
                    path = make_recording(args.server, os.path.join(d, 'linear.odex'), lines, d)
                    quiet = subprocess.run([os.path.abspath(args.server), path, '--silent', '--yes', *flags],
                        cwd=d, capture_output=True, text=True, encoding='utf-8', timeout=60 * SLOW)
                    r.returncode = quiet.returncode
                    r.quiet_stdout = quiet.stdout
            return r, [json.loads(line) for line in r.stdout.splitlines() if line.startswith('{')]
        def fit(name):
            return [dict(cmd='fit.parameters',variables=['x'],parameters=['a'],tolerance=1e-6,points=6,columns=2,data_columns=[2],epsilon=1e-5,**{'max_iterations': 50},file=name)]
        r, evs = run(fit('fit.dat'))
        results = [e.get('bottom', '').strip() for e in evs if e.get('ev') in ('session.message', 'done')]
        errors = [e for e in evs if e.get('error')]
        check('a converged script fit exits 0 and sends exactly one info outcome, no error dialog event',
              r.returncode == 0 and results.count('Success!') == 1 and not errors, str((r.returncode, results, errors, r.stderr[-300:])))
        saved_csv = [
            {'cmd': 'value.set_parameters', 'values': {'a': 2}},
            {'cmd': 'run.initial'},
            {'cmd': 'data.export', 'target': 'table', 'format': 'csv', 'file': 'saved.csv'},
            {'cmd': 'value.set_parameters', 'values': {'a': 1}}]
        r, evs = run(saved_csv + fit('saved.csv'))
        results = [e.get('bottom', '').strip() for e in evs if e.get('ev') in ('session.message', 'done')]
        errors = [e for e in evs if e.get('error')]
        states = [e for e in evs if e.get('ev') == 'session.state']
        check('curve fit reads a CSV written by Save data and recovers the parameter',
              r.returncode == 0 and results.count('Success!') == 1 and not errors
              and states and abs(dict(states[-1]['pars'])['a'] - 2) < 1e-4,
              str((r.returncode, results, errors, states[-1].get('pars') if states else None)))
        STOP_MOVIE_ROWS = 15  # after the first 11-row frame, inside the second integration
        # Arm Stop while answering the first captured frame; the second
        # integration stops at row 15, after a real frame reached the temp file.
        range_movie = [
            {'cmd': 'run.initial'},
            {'cmd': 'plot.set_variables', 'how': 'array_plot', 'names': ['x', 'y']},
            dict(cmd='array_plot.range',still=False,tag=False,file='movie.gif',variable='a',steps=2,start=1,end=3,reset_storage=False,use_old_ic=True,cycle_color=False,movie=False,write_each_run_to_file=False),
            {'cmd': 'answer', **pixels(None)},
            {'cmd': 'run.stop', 'at': {'what': 'integrate', 'rows': STOP_MOVIE_ROWS, 't': 0}}]
        movie_path = os.path.join(d, 'movie_0000.gif')  # a range movie's one file, numbered from 0 (W673)
        for old in [None, b'previous complete movie']:
            if old is not None:
                with open(movie_path, 'wb') as f:
                    f.write(old)
            r, evs = run(range_movie)
            saved = [e for e in evs if e.get('ev') == 'session.saved']
            got = open(movie_path, 'rb').read() if os.path.exists(movie_path) else None
            check('stopped range movie preserves %s and reports no successful save' % ('the old file' if old else 'an absent file'),
                  r.returncode == 0 and any(e.get('ev') == 'job.stopped' for e in evs)
                  and len(saved) == 1 and saved[0].get('saved') is False and got == old
                  and not glob.glob(os.path.join(d, '*.tmp-*')),
                  str((r.returncode, saved, got, r.stderr[-300:])))
        r, evs = run(range_movie[:-1] + [{'cmd': 'answer', **pixels(None)}] * 2, '--yes')
        saved = [e for e in evs if e.get('ev') == 'session.saved']
        got = open(movie_path, 'rb').read() if os.path.exists(movie_path) else b''
        check('completed range movie replaces the old file with a complete GIF',
              r.returncode == 0 and len(saved) == 1 and saved[0].get('saved') is True
              and got.startswith(b'GIF') and got.endswith(b';')
              and not glob.glob(os.path.join(d, '*.tmp-*')),
              str((r.returncode, saved, len(got), r.stderr[-300:])))
        r, evs = run(fit('missing.dat') + [{'cmd': 'session.quit'}, {'cmd': 'answer', 'key': 'd'}])
        errors = [e for e in evs if e.get('error')]
        check('an unreadable fit file has its Place; the asking quit also exits 1, without bye',
              r.returncode == 1 and len(errors) == 1 and errors[0].get('file') == 'missing.dat'
              and errors[0].get('line') == 0 and r.quiet_stdout == '', str(errors))
        r, evs = run([dict(cmd='animation.load',file='missing.ani')])
        errors = [e for e in evs if e.get('error')]
        check('an unreadable animation names its file at line 0 once',
              r.returncode == 1 and len(errors) == 1 and errors[0].get('file') == 'missing.ani'
              and errors[0].get('line') == 0, str(errors))
        # W500: a bad number in an animation file is a load error at its file and line (no value is applied)
        with open(os.path.join(d, 'bad.ani'), 'w') as f:
            f.write('line 0;0;1;1;$RED;thick_bad\n')
        r, evs = run([dict(cmd='animation.load',file='bad.ani')])
        errors = [e for e in evs if e.get('error')]
        check('an animation line with a bad number names its file, line and the value',
              r.returncode == 1 and len(errors) == 1 and errors[0].get('file') == 'bad.ani'
              and errors[0].get('line') == 1 and 'thick_bad' in errors[0].get('error', ''), str(errors))
        # Kinescope capture has a fixed capacity; its last attempted frame fails once.
        capture = [dict(cmd='kinescope.capture')]
        r, evs = run(capture * 251)
        errors = [e for e in evs if e.get('error')]
        frames = [e for e in evs if e.get('ev') == 'kinescope.film' and e.get('op') == 'capture']
        check('the full kinescope returns one error at its command, retaining 250 frames',
              r.returncode == 1 and len(frames) == 250 and len(errors) == 1
              and errors[0].get('file', '').endswith('run.recx')
              and (errors[0].get('line'), errors[0].get('source')) == run.places[-1], str(errors))
        r, evs = run([{'cmd': 'file', 'op': 'get', 'name': '../outside.dat'}])
        check('a file command refusal also counts towards exit status without a second event',
              r.returncode == 1 and len([e for e in evs if e.get('error')]) == 1, str(evs[-3:]))
        # A directory at the output path makes the write fail on every platform.
        os.mkdir(os.path.join(d, 'output.dat'))
        r = subprocess.run([os.path.abspath(args.server), 'linear.odex', '--silent'], cwd=d,
                           capture_output=True, text=True, timeout=60 * SLOW)
        check('a failed silent output write exits 1 and keeps stdout empty',
              r.returncode == 1 and r.stdout == '' and 'output.dat' in r.stderr, str((r.returncode, r.stderr[-300:])))
        os.rmdir(os.path.join(d, 'output.dat'))
        # Windows directory readonly attributes do not deny writes; use its ACL.
        if os.name == 'nt':
            denied = subprocess.run(['icacls', d, '/deny', '*S-1-1-0:(W)'], capture_output=True)
            try:
                r = subprocess.run([os.path.abspath(args.server), 'linear.odex', '--silent'], cwd=d,
                                   capture_output=True, text=True, timeout=60 * SLOW)
                check('silent in a read-only folder exits 1 for output.dat',
                      denied.returncode == 0 and r.returncode == 1 and 'output.dat' in r.stderr,
                      str((denied.returncode, r.returncode, r.stderr[-300:])))
            finally:
                subprocess.run(['icacls', d, '/remove:d', '*S-1-1-0'], capture_output=True, check=True)
        elif os.geteuid() != 0:
            os.chmod(d, 0o555)
            try:
                r = subprocess.run([os.path.abspath(args.server), 'linear.odex', '--silent'], cwd=d,
                                   capture_output=True, text=True, timeout=60 * SLOW)
                check('silent in a read-only folder exits 1 for output.dat',
                      r.returncode == 1 and 'output.dat' in r.stderr, str((r.returncode, r.stderr[-300:])))
            finally:
                os.chmod(d, 0o755)
    finally:
        shutil.rmtree(d, ignore_errors=True)

check_outcomes_once()



def check_dae_fold():
    """W127: a DAE run stops at a fold instead of stepping over it.
    dae_ex3.odex (w'=v, 0=v(1-v^2)-w, v(0)=1) reaches the fold v=1/sqrt(3) at
    t*=0.450694, past which its branch has no solution (docs/w126-dae-check.md):
    the run keeps the rows to t=0.45 (dt .05: 10 rows) and says once, as an
    error, that there is no solution past the last time solved. dae.odex, a
    DAE with no fold, runs to its end (total 20, dt .05: 401 rows)."""
    GO = [{'cmd': 'run.initial'}]
    SING = [{'cmd': 'equilibrium.find'}]

    def run(ode, lines=GO):
        code, out, err = run_replay(lines, ode=ode)
        evs = [json.loads(l) for l in out.splitlines() if l.strip()]
        errs = [e['error'] for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e]
        return code, errs, (last_state(evs) or {}).get('rows'), err

    code, errs, rows, err = run('examples/ode/dae_ex3.odex')
    # .recx --silent exits 1 after an error message (docs/protocol.md "Playing a recording without an interface")
    check('dae_ex3 stops at the fold: the rows to t=0.45, then one error',
          code == 1 and rows == 10 and len(errs) == 1, 'exit %d, rows %s, %s %s' % (code, rows, errs, err[-200:]))
    check('... saying there is no solution past t=0.45, a fold',
          len(errs) == 1 and errs[0].startswith('No solution of the algebraic equations past t=0.45:')
          and 'fold' in errs[0], str(errs))
    code, out, err = run_replay(GO, ode='examples/ode/dae_ex3.odex')
    fold = next((json.loads(l) for l in out.splitlines() if 'No solution of the algebraic' in l), {})
    check('... at the 0= line, the place of every error (W140b)',
          fold.get('file') == 'dae_ex3.odex' and fold.get('line') == 6 and fold.get('source') == '0 = v_*(1-v_*v_)-w',
          str(fold))
    code, errs, rows, err = run('examples/ode/dae.odex')
    check('dae.odex, a DAE without a fold, runs to its end with no error',
          code == 0 and rows == 401 and not errs, 'exit %d, rows %s, %s %s' % (code, rows, errs, err[-200:]))

    # The branch is the run's alone (DaeRun): Sing pts after it solves the
    # algebraic equations without one, as before W127, both after the run
    # that stopped at the fold and after one that ended on the branch
    # (total .3, before the fold). dae_ex3's equilibrium, w=0 and v=0, is on
    # the middle branch, which Newton from the run's v (the outer branch)
    # does not reach, before W127 or since: "No equilibrium from W = 0",
    # and no DAE error of the search's own.
    code, errs, rows, err = run('examples/ode/dae_ex3.odex', GO + SING)
    check('Sing pts right after the run stopped at the fold: as before W127',
          rows == 10 and len(errs) == 2 and 'fold' in errs[0] and errs[1].startswith('No equilibrium from W = 0: Newton'), str(errs))
    short_dir = tempfile.mkdtemp(prefix='xppdae')
    try:
        short = os.path.join(short_dir, 'dae_ex3.odex')
        with open('examples/ode/dae_ex3.odex') as f:
            text = f.read().replace('integration: {', 'integration: { total_time: .3,', 1)
        with open(short, 'w') as f:
            f.write(text)
        code, errs, rows, err = run(short, GO + SING)
        check('Sing pts after a run that ended on its branch: as before W127',
              rows == 7 and len(errs) == 1 and errs[0].startswith('No equilibrium from W = 0: Newton'), 'rows %s, %s' % (rows, errs))
    finally:
        shutil.rmtree(short_dir, ignore_errors=True)

check_dae_fold()


def check_session_random():
    """W123: a session file holds the random generator's state (the random group of session.odex):
    Go on a stochastic model, save, open in a new server and Continue gives
    the rows Continue gives without the save; a file without the member or
    with one that is no generator state is refused naming it; a recording's
    snapshot holds it, and its replay writes the same rows"""
    import zipfile
    ode = 'tools/models/stoch_rng.odex'
    is_ask = lambda e: e.get('ev') == 'ask'

    def mk():
        p, r, snd, col, _ = launch_server(ode=ode)
        col(is_done)

        def run(**cmd):
            snd(**cmd)
            evs = []
            while True:
                got, e = col(lambda e: is_ask(e) or is_done(e), timeout=60 * SLOW)
                evs += got
                if e is None or is_done(e):
                    return evs
                snd(cmd='answer', id=e['id'], key='d' if e.get('keys') == 'sd' else 'g')

        return p, r, snd, col, run

    def write(run, name):
        run(cmd='data.export', target='output', format='dat', file=name)

    def read(r, name):
        path = os.path.join(r, name)
        return open(path, 'rb').read() if os.path.exists(path) else None

    keep = tempfile.mkdtemp(prefix='xpprandom')
    p, r, snd, col, run = mk()
    try:
        # a recording of a Go and a Continue after an earlier Go: its snapshot
        # holds the generator and the next Go's seed
        run(cmd='run.initial')
        run(cmd='recording.start')
        run(cmd='run.initial')
        run(cmd='run.continue')
        write(run, 'rec.dat')
        run(cmd='recording.stop', file='rr')
        rec = read(r, 'rec.dat')
        text = open(os.path.join(r, 'rr.recx'), encoding='utf-8').read()
        shutil.copy(os.path.join(r, 'rr.recx'), keep)
        snap = recx_snapshot(text) or {}
        check('random: a recording snapshot holds the random group', b'\n  random: {\n' in snap.get('session.odex', b''), str(sorted(snap)))
        run(cmd='run.initial')
        run(cmd='session.save_as', file='r1')
        run(cmd='run.continue')
        write(run, 'a.dat')
        a = read(r, 'a.dat')
        z = zipfile.ZipFile(os.path.join(r, 'r1.snapx'))
        check('random: a session file holds the random group', b'\n  random: {\n' in z.read('session.odex'), str(z.namelist()))
        members = {n: z.read(n) for n in z.namelist()}
        shutil.copy(os.path.join(r, 'r1.snapx'), keep)
    finally:
        stop_server(p, r, snd)

    p, r, snd, col, run = mk()
    try:
        shutil.copy(os.path.join(keep, 'r1.snapx'), r)
        run(cmd='session.open_model', file='r1.snapx')
        run(cmd='run.continue')
        write(run, 'b.dat')
        b = read(r, 'b.dat')
        check('random: save, open, Continue gives the rows of Continue without the save',
              a is not None and a == b, '%s vs %s bytes' % (len(a or b''), len(b or b'')))
        state = members['session.odex'].decode()
        random_line = state.split('\n').index('  random: {') + 1
        no_random = re.sub(r'\n  random: \{\n.*?\n  \},', '', state, count=1, flags=re.S)
        no_seed = re.sub(r'\n    seed: [^\n]*', '', state, count=1)
        bad_generator = re.sub(r'generator: "[^"]*"', 'generator: "not a state"', state, count=1)
        for name, change, expect in (('norandom', lambda m: m.__setitem__('session.odex', no_random.encode()), 'the session has no `random`'),
                                     ('noseed', lambda m: m.__setitem__('session.odex', no_seed.encode()),
                                      ('noseed.snapx/session.odex:%d:' % random_line, 'random has no `seed`')),
                                     ('badrandom', lambda m: m.__setitem__('session.odex', bad_generator.encode()),
                                      ('badrandom.snapx/session.odex:%d:' % (random_line + 4), 'not a random generator'))):
            damaged = dict(members)
            change(damaged)
            with zipfile.ZipFile(os.path.join(r, name + '.snapx'), 'w') as out:
                for n, bts in damaged.items():
                    out.writestr(n, bts)
            evs = run(cmd='session.open_model', file=name + '.snapx')
            msgs = ' '.join(placed(e) for e in evs if e.get('ev') in ('session.message', 'done'))
            check('random: %s.snapx is refused, the error names the member' % name,
                  all(x in msgs for x in (expect if isinstance(expect, tuple) else (expect,))), msgs[:300])
    finally:
        stop_server(p, r, snd)

    p, r, snd, col, run = mk()
    try:
        shutil.copy(os.path.join(keep, 'rr.recx'), r)
        snd(cmd='recording.open', play=False, file='rr.recx')
        evs, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], key='d')
            col(is_done, timeout=30 * SLOW)
        run(cmd='recording.set_speed', speed=8)
        snd(cmd='recording.play')
        got, _ = col(lambda e: e.get('ev') == 'session.state' and (e.get('player') or {}).get('step') == 3
                     and e['player']['running'] == -1, timeout=60 * SLOW)
        got += col(is_done, timeout=10 * SLOW)[0]
        snd(cmd='file', op='get', name='rec.dat')
        _, ev = col(lambda e: e.get('ev') == 'file.result')
        col(is_done)
        again = base64.b64decode(ev['data']) if ev and ev.get('ok') else None
        check('random: the recording replays the rows it wrote', rec is not None and again == rec,
              '%s vs %s bytes' % (len(rec or b''), len(again or b'')))
    finally:
        stop_server(p, r, snd)
        shutil.rmtree(keep, ignore_errors=True)


def check_save_session():
    """W209: Save session (File item savesession, Ctrl+S) writes the session
    file the Session remembers with no ask, and asks for a path when it has
    none; Save session as (savesessionas, Ctrl+Shift+S) always asks, and asks
    before replacing a file; state.changed follows the values (a parameter, an
    initial condition, a numerics setting, a run's data) and a save or a load
    clears it"""
    p, r, snd, col, _ = launch_server()

    def run(*answers, **cmd):
        """cmd, its asks answered in order (a dict is the answer; then cancel), up to done; the events"""
        snd(**cmd)
        got, n = [], 0
        while True:
            evs, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=60 * SLOW)
            got.extend(evs)
            if e is None or e['ev'] == 'done':
                return got
            a = answers[n] if n < len(answers) else {'ok': 0}
            n += 1
            snd(cmd='answer', id=e['id'], **a)

    state = lambda evs: next((e for e in reversed(evs) if e.get('ev') == 'session.state'), {})
    asks = lambda evs: [e for e in evs if e.get('ev') == 'ask']
    saved = lambda evs: [e for e in evs if e.get('ev') == 'session.saved']
    snapx = lambda name: os.path.join(r, name)
    try:
        col(is_done)
        evs = run(cmd='events.subscribe', events=['plot.series'])
        check('W209: a loaded model is unchanged and has no session file',
              state(evs).get('changed') is False and 'session' not in state(evs), str(state(evs).get('changed')))
        evs = run({'file': 'sv1'}, cmd='session.save')
        a = asks(evs)
        check('W209: the first Save session asks for a path (the file picker), as Save as does',
              len(a) == 1 and a[0].get('kind') == 'file' and a[0].get('wild') == '*.snapx', str(a))
        check('W209: it writes sv1.snapx and the Session remembers it, unchanged',
              os.path.exists(snapx('sv1.snapx')) and os.path.basename(state(evs).get('session', {}).get('file', '')) == 'sv1.snapx'
              and state(evs).get('changed') is False, str(state(evs)))
        evs = run(cmd='value.set_parameters', values={'phi': 0.4})
        check('W209: a parameter edit sets changed', state(evs).get('changed') is True, str(state(evs).get('changed')))
        before = open(snapx('sv1.snapx'), 'rb').read()
        evs = run(cmd='session.save')
        after = open(snapx('sv1.snapx'), 'rb').read()
        check('W209: the second Save session asks nothing, replaces sv1.snapx and clears changed',
              not asks(evs) and saved(evs) and saved(evs)[-1].get('saved') is True and before != after
              and state(evs).get('changed') is False and os.path.basename(state(evs).get('session', {}).get('file', '')) == 'sv1.snapx', str(asks(evs))[:200])
        for what, command in (('an initial condition', dict(cmd='initial_conditions.set', values={'V': -0.3})),
                              ('the time span', dict(cmd='run.configure', total_time=77))):
            evs = run(**command)
            check('W209: %s sets changed' % what, state(evs).get('changed') is True, str(state(evs).get('changed')) + str(evs[-4:])[:200])
            evs = run(cmd='session.save')
            check('W209: Save session after %s clears it' % what, state(evs).get('changed') is False)
        evs = run(cmd='run.initial')
        check('W209: a run changes the data, so changed', state(evs).get('changed') is True, str(state(evs).get('changed')))
        evs = run({'file': 'sv1'}, {'key': 'n'}, cmd='session.save_as', file_picker=True, replace=0)
        a = asks(evs)
        check('W209: Save session as asks for a path, then before replacing the file that is there',
              len(a) == 2 and a[0].get('kind') == 'file' and a[1].get('kind') == 'choice', str(a)[:300])
        check('W209: declining the replacement saves nothing and keeps changed',
              saved(evs) and saved(evs)[-1].get('saved') is False and state(evs).get('changed') is True, str(saved(evs)))
        evs = run({'file': 'sv2'}, cmd='session.save_as', file_picker=True, replace=0)
        check('W209: Save session as a new name writes it, remembers it and clears changed',
              os.path.exists(snapx('sv2.snapx')) and state(evs).get('session') == {'file': 'sv2.snapx'}
              and state(evs).get('changed') is False, str(state(evs)))
        evs = run(cmd='value.set_parameters', values={'phi': 0.5})
        evs = run(cmd='session.save')
        check('W209: Save session now goes to sv2.snapx, asking nothing',
              not asks(evs) and state(evs).get('session') == {'file': 'sv2.snapx'} and state(evs).get('changed') is False, str(asks(evs))[:200])
        # W218: Reload keeps the session file; Save a copy leaves file and changed alone
        evs = run({'key': 'd'}, cmd='session.reload_model')
        check('W218: Reload keeps the session file, and its dropped data read as changed',
              state(evs).get('session') == {'file': 'sv2.snapx'} and state(evs).get('changed') is True, str(state(evs).get('session')) + str(state(evs).get('changed')))
        evs = run(cmd='session.save')
        check('W218: Save session after Reload asks nothing and writes sv2.snapx',
              not asks(evs) and saved(evs) and saved(evs)[-1].get('saved') is True and state(evs).get('changed') is False
              and state(evs).get('session') == {'file': 'sv2.snapx'}, str(asks(evs))[:200])
        evs = run(cmd='value.set_parameters', values={'phi': 0.7})
        evs = run({'file': 'cp1'}, cmd='session.save_copy', file_picker=True, replace=0)
        a = asks(evs)
        check('W218: Save a copy asks for a path (the file picker), writes it, and leaves the file and changed as they were',
              len(a) == 1 and a[0].get('kind') == 'file' and a[0].get('wild') == '*.snapx' and os.path.exists(snapx('cp1.snapx'))
              and state(evs).get('session') == {'file': 'sv2.snapx'} and state(evs).get('changed') is True, str(a)[:200] + str(state(evs).get('session')))
        copy_bytes = open(snapx('cp1.snapx'), 'rb').read()
        evs = run({'file': 'cp1'}, {'key': 'n'}, cmd='session.save_copy', file_picker=True, replace=0)
        a = asks(evs)
        check('W218: Save a copy of a file that exists asks before replacing it; declined, nothing changes',
              len(a) == 2 and a[1].get('kind') == 'choice' and saved(evs) and saved(evs)[-1].get('saved') is False
              and open(snapx('cp1.snapx'), 'rb').read() == copy_bytes and state(evs).get('changed') is True
              and state(evs).get('session') == {'file': 'sv2.snapx'}, str(a)[:300])
        evs = run(cmd='session.save')
        check('W218: Save session after a copy still writes sv2.snapx, not the copy',
              not asks(evs) and state(evs).get('session') == {'file': 'sv2.snapx'} and state(evs).get('changed') is False
              and open(snapx('cp1.snapx'), 'rb').read() == copy_bytes, str(asks(evs))[:200])
        evs = run(cmd='value.set_parameters', values={'phi': 0.6})
        evs = run({'key': 'd'}, cmd='session.open', file='sv1')
        check('W209: opening a session file clears changed and names it',
              state(evs).get('changed') is False and state(evs).get('session', {}).get('file', '').endswith('sv1.snapx'),
              str(state(evs).get('session')) + str(state(evs).get('changed')))
        # W210: undo and redo of the value edits (a Reload starts the stacks empty)
        evs = run({'key': 'd'}, cmd='session.reload_model')
        pars = lambda evs: {k: v for k, v in state(evs)['pars']}
        ics = lambda evs: {k: v for k, v in state(evs)['ics']}
        errs = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
        undo = lambda: run(cmd='value.undo')
        redo = lambda: run(cmd='value.redo')
        edit = lambda v: run(cmd='value.set_parameters', values={'phi': v})
        phi0 = pars(evs)['phi']
        check('W210: a loaded model has nothing to undo or redo',
              state(evs).get('can_undo') is False and state(evs).get('can_redo') is False, str(state(evs).get('can_undo')))
        evs = undo()
        check('W210: Undo with nothing to undo is an error naming the command, and changes nothing',
              len(errs(evs)) == 1 and 'undo' in str(errs(evs)[0]) and pars(evs)['phi'] == phi0, str(errs(evs))[:200])
        edit(0.1)
        evs = edit(0.2)
        check('W210: an edit can be undone', state(evs).get('can_undo') is True and state(evs).get('can_redo') is False)
        evs = undo()
        check('W210: Undo takes back the last edit, in one step', pars(evs)['phi'] == 0.1 and state(evs).get('can_redo') is True, str(pars(evs)['phi']))
        evs = redo()
        check('W210: Redo puts it back', pars(evs)['phi'] == 0.2 and state(evs).get('can_redo') is False, str(pars(evs)['phi']))
        undo()
        evs = undo()
        check('W210: Undo twice reaches the first values, and the stack is then empty',
              pars(evs)['phi'] == phi0 and state(evs).get('can_undo') is False and state(evs).get('can_redo') is True, str(pars(evs)['phi']))
        evs = edit(0.3)
        check('W210: a new edit forgets what could be redone', state(evs).get('can_redo') is False and state(evs).get('can_undo') is True)
        evs = redo()
        check('W210: Redo with nothing to redo is an error', len(errs(evs)) == 1 and 'redo' in str(errs(evs)[0]) and pars(evs)['phi'] == 0.3)
        evs = run(cmd='value.set_parameters', values={'phi': 0.4})
        evs = run(cmd='run.configure', total_time=123)
        evs = undo()
        check('W210: run.configure is an undo step of its own: the parameter edit before it stays', pars(evs)['phi'] == 0.4, str(pars(evs)['phi']))
        evs = undo()
        check('W210: ... and the parameter edit is the step after it', pars(evs)['phi'] == 0.3, str(pars(evs)['phi']))
        evs = run(cmd='set.restore_defaults', scope='parameters')
        check('W210: Reset all (default) goes on the stack too', pars(evs)['phi'] != 0.3)
        evs = undo()
        check('W210: ... and Undo brings the edited values back', pars(evs)['phi'] == 0.3)
        # Run from last state pushes the initial conditions it overwrites
        run(cmd='run.initial')
        before = ics(run(cmd='session.get_state'))
        evs = run(cmd='run.last')
        after = ics(evs)
        check('W210: Run from last state copies the last state into the initial conditions', after != before)
        evs = undo()
        check('W210: Undo after Run from last state restores the old initial conditions', ics(evs) == before, str(ics(evs)) + str(before))
        # the stack is bounded
        for i in range(MAX_VALUE_UNDO + 5):
            evs = edit(0.5 + i * 1e-3)
        n = 0
        while state(evs).get('can_undo') and n < MAX_VALUE_UNDO + 10:
            evs = undo()
            n += 1
        check('W210: the undo stack keeps the last %d edits' % MAX_VALUE_UNDO, n == MAX_VALUE_UNDO, str(n))
        # a slider drag is one edit: its steps share one snapshot
        evs = edit(0.11)
        before = pars(evs)['phi']
        for v in (0.12, 0.13, 0.14):
            evs = run(cmd='value.slide', name='phi', value=v)
        check('W210: a slider drag moves the value', pars(evs)['phi'] == 0.14)
        evs = undo()
        check('W210: one Undo takes back the whole drag', pars(evs)['phi'] == before, str(pars(evs)['phi']))
    finally:
        stop_server(p, r, snd)



def check_plot_limits():
    """W376: the protocol and --silent share dynamically sized plot state."""
    import zipfile
    with tempfile.TemporaryDirectory(prefix='w376-model-') as source:
        model = os.path.join(source, 'limits.odex')
        with open(model, 'w', encoding='utf-8') as f:
            f.write(versioned(''))
            f.write(''.join("x%d'=-x%d\n" % (i, i) for i in range(13)))
            f.write(''.join('init x%d=0\n' % i for i in range(13)))
            f.write('options { integration: { total_time: 1, dt: 0.1 } }\n')
        s = Server(args.server, model)
        def command(menus=(), form=None, **cmd):
            keys = iter(menus)
            s.send(**cmd)
            replies = {
                'choice': lambda e: {'key': next(keys, '\x1b')},
                'form': lambda e: {'ok': 1, 'values': form} if form is not None else {'ok': 0},
            }
            if cmd.get('cmd') in ('session.open_model', 'session.open'):
                replies['choice'] = lambda e: {'key': 'd'}  # Discard the scratch session being replaced.
            events, end = s.answer_asks(is_done, replies)
            check('W376: plot command finishes without error', end is not None and is_done(end)
                  and not any(e.get('error') for e in events), str(events[-2:])[:200])
            return events
        try:
            s.collect(is_done)
            command(cmd='events.subscribe', events=['plot.shown', 'plot.series', 'plot.marks'])
            events = command(cmd='plot.set_variables', how='time_series', names=['x%d' % i for i in range(13)])
            graph = next((e for e in reversed(events) if e.get('ev') == 'plot.shown'), {})
            check('W376: xvst retains all thirteen selected states',
                  len(graph.get('windows', [{}])[0].get('curves', [])) == 13, str(graph)[:200])
            command(cmd='run.initial')
            for i in range(32):
                command(cmd='plot.freeze_curve', color='#ffcd00', draw='line', dash='solid', width=1, marker='circle', marker_size=3, key='frozen%d'%i, name='f%d'%i)
            for i in range(26):
                command(cmd='window.new')
            command(cmd='events.subscribe', events=['plot.shown', 'plot.series', 'plot.marks'])
            command(cmd='session.save_as', file='limits', data=True)
            snap = os.path.join(s.run, 'limits.snapx')
            check('W376: large session archive is written', os.path.exists(snap))
            if not os.path.exists(snap):
                return
            with zipfile.ZipFile(snap) as z:
                # the windows and the marks (the end of the session statement) and the frozen curves' points
                plots_of = lambda zf: (zf.read('session.odex')[zf.read('session.odex').index(b'\n  windows: ['):], zf.read('frozen.npz'))
                saved = plots_of(z)
            for win in ('missing graph', 1.5, -1, 2147483647):
                s.send(cmd='window.select', window=win)
                invalid, _ = s.collect(is_done)
                errors = [e for e in invalid if e.get('error')]
                check('W376: missing/fractional plot ID is a placed error',
                      len(errors) == 1 and errors[0].get('file') == 'command' and errors[0].get('line') == 1, str(errors))
            # Opening the session uses the same transactional member readers as snapshots.
            command(cmd='session.open_model', file='limits.snapx')
            all_data = command(cmd='events.subscribe', events=['plot.shown', 'plot.series', 'plot.marks'])
            plots = next((e for e in reversed(all_data) if e.get('ev') == 'plot.shown'), {})
            frozen = next((e.get('frozen', []) for e in all_data if e.get('ev') == 'plot.marks' and e.get('win') == 'main'), [])
            check('W376: archive reload restores 27 windows with 13 curves each',
                  len(plots.get('windows', [])) == 27 and all(len(w.get('curves', [])) == 13 for w in plots['windows']))
            check('W376: archive reload restores every frozen curve and its data',
                  len(frozen) == 32 and frozen[-1].get('name') == 'f31' and len(frozen[-1].get('x', [])) == 11,
                  str(frozen[-1:])[:150])
            command(cmd='session.save_as', file='again', data=True)
            with zipfile.ZipFile(os.path.join(s.run, 'again.snapx')) as z:
                check('W376: plot and frozen archive members round-trip exactly', plots_of(z) == saved)
            # --silent restores sessions through a recording snapshot, not a .snapx argument.
            command(cmd='recording.start')
            command(cmd='run.initial')
            command(cmd='session.save_as', file='silent', data=True)
            command(cmd='recording.stop', file='limits.recx')
            os.remove(os.path.join(s.run, 'silent.snapx'))  # Require the replay's output, not the original save.
            replay = replay_recording(args.server, model, os.path.join(s.run, 'limits.recx'), s.run)
            check('W376: --silent loads and runs the recording snapshot with large plot state',
                  replay.returncode == 0 and os.path.exists(os.path.join(s.run, 'silent.snapx')),
                  str((replay.returncode, replay.stderr[-200:])))
            with zipfile.ZipFile(os.path.join(s.run, 'silent.snapx')) as z:
                check('W376: recording replay preserves every window, curve and frozen curve', plots_of(z) == saved)
        finally:
            s.close()

def check_session_file():
    """W57, W103: Save session writes one name.snapx (a zip of the files
    listed in core/snapx.h, the model's own included); a new server that
    opens it shows the same state, plots, marks, autoX view and diagram, and
    autoX continues from the restored diagram; with the .ode on the disk
    edited, the saved model is the one loaded; a session file without its
    model, or a zip opened as a model, is refused and nothing changes; an
    added browser column comes back computed (W145)"""
    import zipfile
    allev = []
    last = lambda name, **m: next((e for e in reversed(allev) if e.get('ev') == name
                                    and all(e.get(k) == v for k, v in m.items())), None)
    no_t = lambda e: {k: v for k, v in e.items() if k != '_t'} if e else e

    def answered(snd, col, answers, **cmd):
        """cmd, its asks answered in order (a str is a key, a dict the answer; then cancel), up to done"""
        snd(**cmd)
        n = 0
        while True:
            evs, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=60 * SLOW)
            allev.extend(evs)
            if e is None or e['ev'] == 'done':
                return evs
            a = answers[n] if n < len(answers) else {'ok': 0}
            n += 1
            snd(cmd='answer', id=e['id'], **({'key': a} if isinstance(a, str) else a))

    SUBSCRIBE = dict(cmd='events.subscribe', events=['plot.shown', 'plot.marks', 'autox.info', 'nullcline.curves'])
    p, r, snd, col, _ = launch_server()
    keep = tempfile.mkdtemp(prefix='xppsnapx')
    try:
        col(is_done)
        answered(snd, col, (), **SUBSCRIBE)
        allev.extend(lecar_to_autox(snd, col))
        answered(snd, col, (), cmd='value.set_parameters', values={'phi': 0.4})
        answered(snd, col, (), cmd='initial_conditions.set', values={'V': -0.3})
        answered(snd, col, (), cmd='run.initial')
        answered(snd, col, (), cmd='window.set_display', window='main', x_range=[0, 50], y_range=[-0.5, 0.3], show_earlier_runs=False)
        answered(snd, col, (), cmd='autox.set_display', x_range=[0.05, 0.3])
        # W50: a second view of the diagram, the norm, with a zoom of its own; the first active again
        answered(snd, col, (), cmd='autox.new_view')
        answered(snd, col, (), cmd='autox.configure_axes', **{'view': 'diagram_2', 'plot_type': 'norm', 'fit': True})
        answered(snd, col, (), cmd='autox.set_display', view='diagram_2', y_range=[0, 0.5])
        answered(snd, col, (), cmd='window.select', window='diagram_1')
        answered(snd, col, (), cmd='annotation.add_text', window='main', x=10, y=.1, text='here', text_size=2, style='italic', color='#ffcd00')
        answered(snd, col, (), cmd='plot.freeze_curve', window='main', color='#ffcd00', draw='line', dash='dashed', width=2, marker='square', marker_size=4, key='first', name='frz1')
        answered(snd, col, (), cmd='window.new')
        # W145: an added browser column is saved with the session and comes back computed
        answered(snd, col, (), cmd='data.add_column', name='VW', formula='v*w')
        browser1 = next((no_t(e) for e in reversed(answered(snd, col, (), cmd='data.page', **{'from_row': 0, 'count': 2}))
                         if e.get('ev') == 'data.updated'), None)
        check('W145: the added column VW is in the browser before the save',
              browser1 is not None and browser1.get('cols', [])[-1:] == ['VW'], str(browser1)[:200])
        # W135: definitions and computed/frozen nullclines are Session members.
        answered(snd, col, (), cmd='value.configure_slider', slot=0, name='iapp', low=-1, high=2, step=0.01)
        answered(snd, col, (), cmd='value.configure_slider', slot=2, name='V', low=-2, high=2, step=0.02)
        answered(snd, col, (), cmd='value.configure_slider', slot=3, name='phi', low=0, high=1, step=0.001)
        answered(snd, col, (), cmd='nullcline.compute')
        answered(snd, col, (), cmd='nullcline.freeze')
        answered(snd, col, (), cmd='session.save_as', file='s1')
        st1 = no_t(last('session.state'))
        check('session save: state.session names the .snapx', st1 and st1.get('session') == {'file': 's1.snapx'},
              str(st1 and st1.get('session')))
        saved = {k: no_t(last(k)) for k in ('plot.shown', 'autox.view', 'nullcline.curves')}
        check('W135: the saved nullclines contain a current curve and one frozen pair',
              saved['nullcline.curves'] and saved['nullcline.curves'].get('x') and len(saved['nullcline.curves'].get('frozen', [])) == 1,
              str(saved['nullcline.curves'] and [len(saved['nullcline.curves'].get('x', [])), len(saved['nullcline.curves'].get('frozen', []))]))
        marks1 = [no_t(last('plot.marks', win=w)) for w in ('main', 'graph_1')]
        diagram1 = rebuild_diagram(allev, [])
        view1 = rebuild_diagram(allev, [], 1)
        snap = os.path.join(r, 's1.snapx')
        names = zipfile.ZipFile(snap).namelist() if os.path.exists(snap) else []
        check('session save: s1.snapx is a zip of the files listed, the model in it',
              sorted(names) == sorted(['session.odex', 'model/lecar.odex', 'model/ml.anix', 'autox/diagram.csv', 'autox/solutions.s', 'frozen.npz', 'data.npz']),
              str(names))
        if names:
            z = zipfile.ZipFile(snap)
            check('session save: session.odex holds the options of lecar and names it',
                  b'\nversion 4\n' in b'\n' + z.read('session.odex') and b'\noptions {\n' in z.read('session.odex') and b' total_time: ' in z.read('session.odex')
                  and b'\n  model: "lecar.odex",\n' in z.read('session.odex'), str(z.read('session.odex')[:200]))
            check('W663: the session names its animation once, as the animation option of its options block, never in the session statement',
                  z.read('session.odex').count(b'animation: "ml.anix"') == 1 and b'\n  animation: "ml.anix",\n' in z.read('session.odex'),
                  str(z.read('session.odex')[:300]))
            with open(os.path.join(r, 'lecar.odex'), 'rb') as f:
                check('session save: model/lecar.odex is the model, byte for byte', z.read('model/lecar.odex') == f.read())
            vt = z.read('session.odex').decode()
            views = vt[vt.index('    views: ['):vt.index('    active: ')]
            check('session save: the autox group of session.odex holds both views, the first active',
                  views.count('name: "diagram_') == 2 and 'name: "diagram_1",\n        hidden: false,\n        group: first,\n        plot: maximum_and_minimum,\n        var: V,\n        par1: iapp,' in views
                  and 'name: "diagram_2",\n        hidden: false,\n        group: first,\n        plot: norm,\n        var: V,\n        par1: iapp,' in views
                  and re.search(r'y: \{\n\s+set: true,\n\s+low: 0,\n\s+high: 0.5,', views) and '    active: "diagram_1",' in vt, views[:600])
            shutil.copy(snap, keep)
        answered(snd, col, (), cmd='session.save_as', file='s2.snapx', data=False)
        s2 = os.path.join(r, 's2.snapx')
        check('session save with data false leaves data.npz out',
              os.path.exists(s2) and 'data.npz' not in zipfile.ZipFile(s2).namelist(), '')
    finally:
        stop_server(p, r, snd)

    def open_snapx(ode_text=None, name='s1.snapx'):
        """a new server in a new folder with s1.snapx beside its lecar.odex (ode_text: an edited one)"""
        p, r, snd, col, _ = launch_server()
        col(is_done)
        shutil.copy(os.path.join(keep, 's1.snapx'), os.path.join(r, name))
        if ode_text is not None:
            with open(os.path.join(r, 'lecar.odex'), 'w') as f:
                f.write(versioned(ode_text))
            answered(snd, col, ('d',), cmd='session.reload_model')
        answered(snd, col, (), **SUBSCRIBE)
        del allev[:]
        answered(snd, col, ('d',), cmd='session.open_model', file=name)
        answered(snd, col, (), **SUBSCRIBE)
        return p, r, snd, col

    def restored_as_saved(tag):
        st2 = no_t(last('session.state'))
        drop = lambda s: {k: v for k, v in (s or {}).items() if k not in ('session', 'can_undo', 'can_redo')}  # the undo stacks are not saved
        check('%s: the state is the saved one' % tag, st2 and drop(st1) == drop(st2),
              str([k for k in drop(st1) if drop(st1).get(k) != drop(st2).get(k)]))
        check('%s: state.session names the file opened' % tag,
              st2 and st2.get('session', {}).get('file', '').endswith('s1.snapx'), str(st2 and st2.get('session')))
        for k in saved:
            # Nullclines are per plot window: subscription order can differ after a load.
            restored = no_t(last(k, **({'win': saved[k]['win']} if k == 'nullcline.curves' else {})))
            check('%s: the %s event is the saved one' % (tag, k), saved[k] == restored,
                  str([field for field in (saved[k] or {}) if saved[k].get(field) != (restored or {}).get(field)]))
        diagram2 = rebuild_diagram(allev, [])
        # the diagram keeps every point at full precision (W92): the same points exactly
        check("%s: the diagram is the saved one, exactly" % tag,
              diagram1 and diagram1 == diagram2,
              '%d vs %d points, first difference %s' % (len(diagram1), len(diagram2),
                                                          next(((a, b) for a, b in zip(diagram1, diagram2) if a != b), None)))
        view2 = rebuild_diagram(allev, [], 1)
        check('%s: the second view is the saved one, its points exactly' % tag,
              view1 and view1 == view2 and last('autox.view') and len(last('autox.view')['views']) == 2,
              '%d vs %d points' % (len(view1), len(view2)))
        return diagram2

    # the same model open (the same bytes): the session it replaces may be
    # saved first, as File > Open asks (W103 review), then the session loads
    p, r, snd, col = open_snapx()
    try:
        asks = [e for e in allev if e.get('ev') == 'ask']
        check('open session of the model open: asks once whether to save this session first',
              len(asks) == 1 and asks[0].get('kind') == 'choice' and asks[0].get('keys') == 'sd', str(asks[:2]))
        diagram2 = restored_as_saved('open session')
        browser2 = next((no_t(e) for e in reversed(answered(snd, col, (), cmd='data.page', **{'from_row': 0, 'count': 2}))
                         if e.get('ev') == 'data.updated'), None)
        check('W145: open session: the added column VW is back, computed as before the save',
              browser1 is not None and browser2 == browser1, '%s\n    %s' % (str(browser1)[:200], str(browser2)[:200]))
        m2 = [no_t(last('plot.marks', win=w)) for w in ('main', 'graph_1')]
        strip = lambda m: m and dict(m, equilibria=[])
        check('open session: the labels and frozen curves are the saved ones (not Sing pts\' symbols)',
              [strip(m) for m in marks1] == [strip(m) for m in m2], str(m2)[:300])
        answered(snd, col, (), cmd='autox.grab', type='hopf', index=1)
        evs = answered(snd, col, (), cmd='autox.run', kind='periodic', type='hopf', index=1)
        more = rebuild_diagram(allev, [])
        check('open session: a grab and a periodic run continue the restored diagram',
              len(more) > len(diagram2) and more[:len(diagram2)] == diagram2 and p.poll() is None,
              '%d points after %d' % (len(more), len(diagram2)))
    finally:
        stop_server(p, r, snd)

    # the .ode on the disk edited (phi renamed) and loaded: the session's own
    # saved model is loaded, not the disk's, and everything is as saved
    with open(args.ode) as f:
        text = f.read()
    p, r, snd, col = open_snapx(re.sub(r'\bphi\b', 'phi2', text))
    try:
        hello = last('hello')
        check('open session with the .ode edited: the saved model loads, the title names it',
              hello is not None and 'lecar.odex (saved in s1.snapx)' in hello.get('title', ''), str(hello and hello.get('title')))
        restored_as_saved('open session with the .ode edited')
        with open(os.path.join(r, 'lecar.odex')) as f:
            check('open session with the .ode edited: the .ode on the disk is left as it was, nothing written beside it',
                  'phi2' in f.read() and sorted(os.listdir(r)) == sorted(staged_model_names(args.ode) + ['s1.snapx', '.xppautx']), str(os.listdir(r)))  # .xppautx: autoX's scratch (W791)
        # a zip opened as a model: refused, its bytes never shown, nothing changes
        shutil.copy(os.path.join(r, 's1.snapx'), os.path.join(r, 'zip.ode'))
        del allev[:]
        answered(snd, col, ('d',), cmd='session.open_model', file='zip.ode')
        msgs = ' '.join(str(e.get('bottom', '')) + str(e.get('error', '')) for e in allev if e.get('ev') in ('session.message', 'done'))
        check('a zip opened as a model is refused, its bytes never shown',
              'model text' in msgs and 'PK' not in msgs and not last('hello'), msgs[:300])
        # a session file without its model: refused, nothing changes
        z = zipfile.ZipFile(os.path.join(r, 's1.snapx'))
        with zipfile.ZipFile(os.path.join(r, 'nomodel.snapx'), 'w') as out:
            for n in z.namelist():
                if not n.startswith('model/'):
                    out.writestr(n, z.read(n))
        del allev[:]
        answered(snd, col, ('d',), cmd='session.open_model', file='nomodel.snapx')
        msgs = ' '.join(str(e.get('bottom', '')) + str(e.get('error', '')) for e in allev if e.get('ev') in ('session.message', 'done'))
        check('a session file without its model is refused, an error says the model is missing',
              'model is missing' in msgs and not last('hello') and not any(e.get('ev') == 'ask' for e in allev), msgs[:300])
        # W50: a session file without the active view of its diagram: an error names the group (no older files)
        with zipfile.ZipFile(os.path.join(r, 'noviews.snapx'), 'w') as out:
            for n in z.namelist():
                out.writestr(n, z.read(n).decode().replace('    active: "diagram_1",\n', '').encode() if n == 'session.odex' else z.read(n))
        del allev[:]
        answered(snd, col, ('d',), cmd='session.open_model', file='noviews.snapx')
        msgs = ' '.join(str(e.get('error', '')) for e in allev if e.get('ev') in ('session.message', 'done'))
        check('a session file without the active view of its diagram: an error names it, the session before stays',
              'autox has no `active`' in msgs and not last('hello'), msgs[:300])
        # W116: a member missing, cut short or with a line that does not
        # read fails the open before its model is kept: the error names the
        # member and the line, and the session before stays (no hello)
        members = {n: z.read(n) for n in z.namelist()}

        state_text = members['session.odex'].decode()
        state_rows = state_text.split('\n')

        def line_starting(key, start=0, last=False, depth=None):
            """the line (from 1) of session.odex that starts, after its blanks, with key, from line start on (at depth, the
            session statement's own keys being at 1: two blanks a level); the last one with last"""
            starts = (lambda row: row.startswith('  ' * depth + key)) if depth else (lambda row: row.lstrip().startswith(key))
            hits = [k + 1 for k in range(max(start - 1, 0), len(state_rows)) if starts(state_rows[k])]
            return hits[-1] if last else hits[0]

        def line_with(text):
            """the line (from 1) of session.odex that holds text (an option, several to a line)"""
            return next(k + 1 for k, row in enumerate(state_rows) if text in row)

        def edited(change):
            """a damage: session.odex with change(text) in it"""
            return lambda m: m.__setitem__('session.odex', change(state_text).encode())

        def with_line(k, line):
            """session.odex's text with its line k (from 1) set to line"""
            rows = list(state_rows)
            rows[k - 1] = line
            return '\n'.join(rows)

        def with_text(old, new):
            """session.odex's text with its first `old` replaced by `new`"""
            assert old in state_text, old
            return state_text.replace(old, new, 1)

        def with_value(key, value, start=0):
            """session.odex's text with the first `key: ...` entry from line start on, which is on its own line, set to `key: value,`"""
            k = line_starting(key + ':', start)
            return with_line(k, state_rows[k - 1][:len(state_rows[k - 1]) - len(state_rows[k - 1].lstrip())] + '%s: %s,' % (key, value))

        def with_list(key, value, start=0):
            """session.odex's text with the list `key: [...]` (first from line start on; it may run over lines) set to `key: [value]`"""
            k = line_starting(key + ':', start)
            before = '\n'.join(state_rows[:k - 1])
            rest = '\n'.join(state_rows[k - 1:])
            indent = state_rows[k - 1][:len(state_rows[k - 1]) - len(state_rows[k - 1].lstrip())]
            return before + '\n' + indent + '%s: [%s]' % (key, value) + rest[rest.index(']') + 1:]

        def with_options_list(key, value):
            """session.odex's text with the options row `key: [...]` (a list on one line) set to `key: value`"""
            changed, n = re.subn(r'%s: \[[^\]]*\]' % key, '%s: %s' % (key, value), state_text, count=1)
            assert n == 1, key
            return changed

        def with_block(key, new_rows, indent='  '):
            """session.odex's text with the group or list `key` (at the session's depth) replaced by new_rows (lines)"""
            k = line_starting(key + ':', depth=1)
            end = next(n for n in range(k, len(state_rows) + 1) if state_rows[n].rstrip() in (indent + '},', indent + '],'))
            return '\n'.join(state_rows[:k - 1] + [indent + r for r in new_rows] + state_rows[end + 1:])

        marks_line = line_starting('marks:', depth=1)
        sliders_line = line_with('sliders: [')  # W663: the sliders are an options row, written with the buttons under interface
        nullclines_line = line_starting('nullclines:', depth=1)
        added_line = line_starting('added_columns:', depth=1)
        session_line = line_starting('session {')
        generator_line = line_starting('generator:', depth=2)
        generator = state_rows[generator_line - 1].split('"')[1].split(' ')

        def label_marks(**over):
            """the marks group with one label (its fields over the defaults); the label's lines are 5 (window) to 12 (text) below marks:"""
            f = dict(id='0', window='"main"', x='0.5', y='0.5', size='2', font='0', style='normal', color='"foreground"', text='"hi"')
            f.update(over)
            rows = ['marks: {', '  next_annotation_id: 1,', '  labels: [', '    {'] + ['      %s: %s,' % (k, f[k]) for k in ('id', 'window', 'x', 'y', 'size', 'font', 'style', 'color', 'text')]
            rows += ['    },', '  ],', '  arrows_and_markers: [],', '  freeze_each_run: 0,', '  frozen_curves: [],', '},']
            return rows

        def mark_marks(**over):
            """the marks group with one arrow or marker; its lines are 6 (window) to 13 below marks:"""
            f = dict(id='0', window='"main"', type='0', color='"foreground"', size='1', x_start='0', y_start='0', x_end='1', y_end='1')
            f.update(over)
            rows = ['marks: {', '  next_annotation_id: 1,', '  labels: [],', '  arrows_and_markers: [', '    {'] + ['      %s: %s,' % (k, f[k]) for k in
                                                                       ('id', 'window', 'type', 'color', 'size', 'x_start', 'y_start', 'x_end', 'y_end')]
            rows += ['    },', '  ],', '  freeze_each_run: 0,', '  frozen_curves: [],', '},']
            return rows

        def marks_with(rows):
            return edited(lambda text: with_block('marks', rows[:]))

        def added_columns(items):
            """the added columns replaced by items (name, formula)"""
            rows = ['added_columns: [']
            for name, formula in items:
                rows += ['  {', '    name: "%s",' % name, '    formula: "%s",' % formula, '  },']
            rows += ['],']
            return edited(lambda text: with_block('added_columns', rows))

        def generator_with(tokens):
            return edited(lambda text: with_line(generator_line, '    generator: "%s",' % ' '.join(tokens)))

        curve_x = line_starting('x:', line_starting('windows:'))
        high_line = line_with('boundary_value.range_high:')
        damages = [
            ('badslider', edited(lambda text: with_options_list('sliders', '[ { name: nonsense, low: 0, high: 1, step: 0 } ]')),
             ('badslider.snapx/session.odex:%d:' % sliders_line, 'nonsense')),
            ('badsliderrange', edited(lambda text: with_options_list('sliders', '[ { name: iapp, low: -1, high: -2, step: 0 } ]')),
             ('badsliderrange.snapx/session.odex:%d:' % sliders_line, 'slider range -1 -2')),
            ('badbutton', edited(lambda text: with_options_list('buttons', '[ { label: "A", command: nosuch.command } ]')),
             ('badbutton.snapx/session.odex:%d:' % sliders_line, 'nosuch.command')),
            ('nannullcline', edited(lambda text: with_list('x_segments', 'nan, 0, 0, 0', nullclines_line)),
             ('nannullcline.snapx/session.odex:%d:' % line_starting('x_segments:', nullclines_line), 'nan')),
            ('badnullcline', edited(lambda text: with_list('x_segments', '0, 0, 0, 0, 0', nullclines_line)),
             ('badnullcline.snapx/session.odex:%d:' % line_starting('x_segments:', nullclines_line), 'four for each segment')),
            ('nostate', lambda m: m.pop('session.odex'), 'its session.odex is missing'),
            ('nowindows', edited(lambda text: with_block('windows', [])),
             ('nowindows.snapx/session.odex:%d:' % session_line, 'the session has no `windows`')),
            ('cutwindows', edited(lambda text: '\n'.join(state_rows[:line_starting('windows:') + 3]) + '\n'),
             ('cutwindows.snapx/session.odex:', 'missing `}`')),
            ('badset', edited(lambda text: with_text('total_time: 30,', 'total_time: x,')),
             ('badset.snapx/session.odex:%d:' % line_with(' total_time: 30,'), "the option total_time's value `x` is not a number")),
            ('badname', edited(lambda text: with_line(curve_x, '          x: nosuch,')),
             ('badname.snapx/session.odex:%d:' % curve_x, 'the model has no variable "nosuch"')),
            # W125: a bad value on the last line of the session: refused at it, nothing applied
            ('lastmarks', edited(lambda text: '\n'.join(state_rows[:marks_line] + ['    more: 1,'] + state_rows[marks_line:])),
             ('lastmarks.snapx/session.odex:%d:' % (marks_line + 1), '`more` is not an option')),
            ('lastset', edited(lambda text: with_text('boundary_value.range_high: 1', 'boundary_value.range_high: 1e999')),
             ('lastset.snapx/session.odex:%d:' % high_line, '`1e999` is not a number')),
            # W662: a session of the older layout (its moved options still groups of the session statement) is refused at that line
            # every group W662 moved out of the session statement is refused at its line, none skipped
            *[('oldgroup_' + g, edited(lambda text, g=g: with_line(session_line + 1, '  %s: { item: iapp },\n' % g + state_rows[session_line])),
               ('oldgroup_%s.snapx/session.odex:%d:' % (g, session_line + 1), '`%s` is not an option' % g))
              for g in ('transpose', 'coupling', 'array_plot', 'torus', 'sweep', 'equilibrium_range', 'bvp_range')],
            ('latermanifest', edited(lambda text: '\n'.join(state_rows[:session_line] + ['  later: 1,'] + state_rows[session_line:])),
             ('latermanifest.snapx/session.odex:%d:' % (session_line + 1), '`later` is not an option')),
            # W145: every value checked by the rule that checks it anywhere else, before anything is applied
            ('zerostore_every', edited(lambda text: with_text('store_every: 1,', 'store_every: 0,')),
             ('zerostore_every.snapx/session.odex:%d:' % line_with(' store_every: 1,'), 'Store every N steps must be a whole number of at least 1')),
            ('zerodt', edited(lambda text: with_text('dt: 0.05,', 'dt: 0,')),
             ('zerodt.snapx/session.odex:%d:' % line_with(' dt: 0.05,'), 'Dt must be a number other than 0')),
            # W285: a session of the older layout (XPPAUT's set lines) is refused as any text that is no session file
            ('oldset', lambda m: m.__setitem__('session.odex', b'## Set file for lecar.odex\n4   Number of equations and auxiliaries\n'),
             ('oldset.snapx/session.odex:2:1:', 'starts with `version 4`')),
            ('manycolumns', added_columns([('X%d' % k, 'v*w') for k in range(5001)]),
             ('manycolumns.snapx/session.odex:%d:' % added_line, 'entries: at most')),
            ('badformula', added_columns([('VW', 'unknown_symbol+')]),
             ('badformula.snapx/session.odex:%d:' % (added_line + 3), 'the formula of the added column VW does not compile')),
            ('spareflag', generator_with(generator[:-2] + ['9', generator[-1]]),
             ('spareflag.snapx/session.odex:%d:' % generator_line, "not a random generator's state")),
            ('aftergenerator', generator_with(generator + ['not_generator_state']),
             ('aftergenerator.snapx/session.odex:%d:' % generator_line, "not a random generator's state")),
            # W227: a label's every value is checked at its line (window, x, y, size, font, style, color, text)
            ('labelsize', marks_with(label_marks(size='9')),
             ('labelsize.snapx/session.odex:%d:' % (marks_line + 8), '9 is not a text size (0 to 4)')),
            ('labelfont', marks_with(label_marks(font='5')),
             ('labelfont.snapx/session.odex:%d:' % (marks_line + 9), '5 is not a text font (0 to 1)')),
            ('labelstyle', marks_with(label_marks(style='oblique')),
             ('labelstyle.snapx/session.odex:%d:' % (marks_line + 10), '`style`: `oblique` is not one of normal, bold, italic, bold_italic')),
            ('labelcolor', marks_with(label_marks(color='"99"')),
             ('labelcolor.snapx/session.odex:%d:' % (marks_line + 11), '`99` is not a color')),
            ('labelempty', marks_with(label_marks(text='""')),
             ('labelempty.snapx/session.odex:%d:' % (marks_line + 12), 'a text is not empty')),
            ('labellong', marks_with(label_marks(text='"' + 'x' * 1001 + '"')),
             ('labellong.snapx/session.odex:%d:' % (marks_line + 12), 'at most 1000')),
            # W513: ids are checked at their line: below next_annotation_id, each above the one before, none shared by two kinds
            ('labelid', marks_with(label_marks(id='1')),
             ('labelid.snapx/session.odex:%d:' % (marks_line + 4), '1 is not an id below next_annotation_id 1')),
            ('labelnegid', marks_with(label_marks(id='-1')),
             ('labelnegid.snapx/session.odex:%d:' % (marks_line + 4), '-1 is not an id below next_annotation_id 1')),
            ('markid', marks_with(mark_marks(id='5')),
             ('markid.snapx/session.odex:%d:' % (marks_line + 5), '5 is not an id below next_annotation_id 1')),
            ('sharedid', marks_with(mark_marks()[:2] + label_marks()[2:15] + mark_marks()[3:]),
             ('sharedid.snapx/session.odex:', 'belongs to a text and an arrow, pointer or marker')),
            ('labelnan', marks_with(label_marks(x='nan')),
             ('labelnan.snapx/session.odex:%d:' % (marks_line + 6), 'is not a finite number')),
            ('marktype', marks_with(mark_marks(type='999')),
             ('marktype.snapx/session.odex:%d:' % (marks_line + 7), "999 is not an object's type (0 to 7)")),
            ('markcolor', marks_with(mark_marks(color='"999"')),
             ('markcolor.snapx/session.odex:%d:' % (marks_line + 8), '`999` is not a color')),
            ('twonames', edited(lambda text: '\n'.join(state_rows[:session_line] + ['  model: "lecar.odex",'] + state_rows[session_line:])),
             ('twonames.snapx/session.odex:%d:' % (session_line + 2), 'is given twice')),
        ]
        if 'data.npz' in members:
            damages.append(('nodata', lambda m: m.pop('data.npz'), 'its data.npz is missing'))
        for name, change, expect in damages:
            damaged = dict(members)
            change(damaged)
            with zipfile.ZipFile(os.path.join(r, name + '.snapx'), 'w') as out:
                for n, b in damaged.items():
                    out.writestr(n, b)
            del allev[:]
            answered(snd, col, ('d',), cmd='session.open_model', file=name + '.snapx')
            msgs = ' '.join(placed(e) for e in allev if e.get('ev') in ('session.message', 'done'))
            check('W116: %s.snapx is refused, the error says where (%s), the session before stays' % (name, expect),
                  all(x in msgs for x in (expect if isinstance(expect, tuple) else (expect,))) and not last('hello'), msgs[:300])
        snd(cmd='session.get_state')
        st2 = no_t(next((e for e in reversed(col(is_done)[0]) if is_state(e)), None))
        check('W116: after the refused opens the session before stays: its state, s1.snapx its session',
              st2 and st2.get('pars') == st1.get('pars') and st2.get('sliders') == st1.get('sliders') and st2.get('rows') == st1.get('rows')
              and st2.get('session', {}).get('file', '').endswith('s1.snapx'), str(st2 and st2.get('session')))
    finally:
        stop_server(p, r, snd)
        shutil.rmtree(keep, ignore_errors=True)


# W50: any number of views of the one autoX diagram (docs/protocol.md "Views
# of the diagram"): each with its own axes and zoom, every one holding the
# same points in the same order; a new view, a closed one and the active one
# over `auto` `view` and the Axes menu; a run's points reach every view, a
# grab goes by the active view's data.
def check_autox_views():
    p, r, snd, col, _ = launch_server(NO_THROTTLE)
    allev = []

    def after(**cmd):
        snd(**cmd)
        evs = col(is_done, timeout=60 * SLOW)[0]
        allev.extend(evs)
        return evs

    av = lambda evs: [e for e in evs if e.get('ev') == 'autox.view']
    dg = lambda evs, view=None: [e for e in evs if e.get('ev') == 'autox.diagram' and (view is None or e.get('view') == diagram_view_name(allev, view))]
    views_n = lambda evs: [e['n'] for e in dg(evs) if e['op'] == 'views']
    last_axes = lambda view: next((e for e in reversed(dg(allev, view)) if e['op'] in ('axes', 'reset')), None)
    same_points = lambda a, b: len(a) == len(b) and [x[:3] for x in a] == [x[:3] for x in b]
    try:
        col(is_done)
        after(cmd='events.subscribe', events=['autox.info'])
        allev.extend(lecar_to_autox(snd, col))
        v0 = rebuild_diagram(allev, [])
        evs = after(cmd='autox.new_view')
        check('views: a new view says there are two, then sends the diagram at the same axes, view 0 unchanged',
              views_n(evs) == [2] and len(v0) > 1 and rebuild_diagram(allev, [], 1) == v0
              and not [e for e in dg(evs, 0) if e['op'] != 'axes'], str([(e.get('op'), e.get('view')) for e in dg(evs)]))
        check('views: the new view is the active one, with a zoom of its own',
              av(evs) and av(evs)[-1]['active'] == 'diagram_2' and len(av(evs)[-1]['views']) == 2, str(av(evs)))

        evs = after(cmd='autox.configure_axes', **{'view': 'diagram_2', 'plot_type': 'norm', 'fit': True})
        a0, a1 = last_axes(0), last_axes(1)
        check("views: a view's axes are its own: view 1 plots the norm, view 0 still hI-lo",
              a1 and a1['plot'] == 'norm' and a1['ylabel'] == 'Norm' and a0 and a0['plot'] == 'maximum_and_minimum'
              and not [e for e in dg(evs, 0) if e['op'] != 'axes'], '%s | %s' % (a0, a1))
        v1 = rebuild_diagram(allev, [], 1)
        check('views: every view holds the same points in the same order (branch, point, kind), at its own axes',
              same_points(v0, v1) and rebuild_diagram(allev, [], 0) == v0 and v1 != v0, '%d vs %d' % (len(v0), len(v1)))

        evs = after(cmd='autox.new_view')
        a2 = last_axes(2)
        check("views: the Axes menu's new view makes a third, the active one, with the active one's axes (the norm)",
              views_n(evs) == [3] and a2 and a2['plot'] == 'norm' and av(evs) and av(evs)[-1]['active'] == 'diagram_3'
              and rebuild_diagram(allev, [], 2) == v1, '%s %s' % (views_n(evs), a2))

        evs = after(cmd='autox.set_display', view='diagram_1', x_range=[0.1, 0.2])
        check('views: auto display with a view zooms that view alone',
              av(evs) and [v['zoom']['x'] for v in av(evs)[-1]['views']] == [[0.1, 0.2], None, None], str(av(evs)))

        # W719: the views' order is the core's too, within the autoX views; the active view stays the active one
        names_now = lambda evs: [v['name'] for v in av(evs)[-1]['views']] if av(evs) else None
        evs = after(cmd='window.move', window='diagram_3', position=0)
        check('W719: window.move puts an autoX view first, and the active view stays active',
              names_now(evs) == ['diagram_3', 'diagram_1', 'diagram_2'] and av(evs)[-1]['active'] == 'diagram_1', str(av(evs)))
        evs = after(cmd='window.move', window='diagram_3', position=2)
        check('W719: and back to the end', names_now(evs) == ['diagram_1', 'diagram_2', 'diagram_3'] and av(evs)[-1]['active'] == 'diagram_1', str(av(evs)))
        snd(cmd='window.move', window='diagram_1', position=3)
        evs = col(is_done)[0]
        check('W719: a place past the last view is refused, nothing moved', 'is not a place among the autoX views' in json.dumps(evs), str(evs)[-300:])
        snd(cmd='window.move', window='diagram_1', position=0)
        col(is_done)

        after(cmd='window.select', window='diagram_1')
        after(cmd='autox.grab', type='hopf', index=1)
        after(cmd='autox.run', kind='periodic', type='hopf', index=1)
        lists = [rebuild_diagram(allev, [], v) for v in range(3)]
        check("views: a run's points reach every view, the same points in each",
              len(lists[0]) > len(v0) and same_points(lists[0], lists[1]) and same_points(lists[0], lists[2])
              and lists[0][:len(v0)] == v0, str([len(x) for x in lists]))

        after(cmd='window.select', window='diagram_2')
        snd(cmd='autox.grab')
        evs, ask = col(lambda e: e.get('ev') == 'ask', timeout=60 * SLOW)
        at = next((i for i, x in enumerate(lists[1]) if x[3] is not None and x[4] is not None and i > 3), 4)
        snd(cmd='answer', id=ask['id'], point=at)
        evs, ask = col(lambda e: e.get('ev') == 'ask', timeout=60 * SLOW)
        info = next((e['info'] for e in reversed(evs) if e.get('ev') == 'autox.info' and e.get('info')), None)
        check('views: a grab in another view goes to the point of its data (the same index in every view)',
              info is not None and info['point'] == at and (info['br'], info['pt']) == lists[1][at][:2]
              and (info['br'], info['pt']) == lists[0][at][:2], '%s %s' % (info, lists[1][at] if at < len(lists[1]) else None))
        snd(cmd='answer', id=ask['id'], key='Escape')
        col(is_done, timeout=60 * SLOW)

        evs = after(cmd='window.close', window='diagram_1')
        check('views: closing view 0 leaves two, the others move down, the active one stays active (now view 0)',
              views_n(evs) == [2] and av(evs) and av(evs)[-1]['active'] == 'diagram_2' and len(av(evs)[-1]['views']) == 2
              and rebuild_diagram(allev, [], 0) == lists[1] and rebuild_diagram(allev, [], 1) == lists[2],
              '%s %s' % (views_n(evs), av(evs)))
        evs = after(cmd='window.close', window='diagram_8')
        check('views: closing a view there is not is refused', any(e.get('ev') == 'done' and e.get('status') == 'error' for e in evs), '')
        after(cmd='window.close', window='diagram_3')
        evs = after(cmd='window.close', window='diagram_2')
        check('views: closing the last diagram closes autoX', any(e.get('ev') == 'window.destroyed' for e in evs), str(evs)[:200])
        check('the process is alive after it all', p.poll() is None, '')
    finally:
        stop_server(p, r, snd)


def check_autox_subscriptions():
    """W335: autoX's subscriptions are the protocol client's: subscribe,
    unsubscribe and subscribe again send, stop and resend autoxoptions,
    autoxinfo and autoxview (a reload and a grab after it: autoxcheck's
    subscriptions section)."""
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        # 1. Subscribe to autoxinfo, autoxoptions
        snd(cmd='events.subscribe', events=['autox.info', 'autox.options'])
        evs, _ = col(is_done)
        st = [e for e in evs if e.get('ev') == 'autox.options']
        info = [e for e in evs if e.get('ev') == 'autox.info']
        av = [e for e in evs if e.get('ev') == 'autox.view']
        check('auto subscriptions: subscribe sends autoxoptions, autoxinfo and autoxview',
              len(st) > 0 and len(info) > 0 and len(av) > 0, str([len(st), len(info), len(av)]))

        # Unsubscribe
        snd(cmd='events.unsubscribe', events=ALL_EVENTS)
        evs, _ = col(is_done)
        unsub_evs = [e for e in evs if e.get('ev') in ('autox.info', 'autox.options', 'autox.view')]
        check('auto subscriptions: unsubscribe stops auto events', len(unsub_evs) == 0, str(unsub_evs))

        # Subscribe again
        snd(cmd='events.subscribe', events=['autox.info', 'autox.options'])
        evs, _ = col(is_done)
        st2 = [e for e in evs if e.get('ev') == 'autox.options']
        info2 = [e for e in evs if e.get('ev') == 'autox.info']
        av2 = [e for e in evs if e.get('ev') == 'autox.view']
        check('auto subscriptions: subscribe again resends events',
              len(st2) > 0 and len(info2) > 0 and len(av2) > 0, str([len(st2), len(info2), len(av2)]))

    finally:
        stop_server(p, r, snd)


check_autox_subscriptions()



def check_model_bcs():
    """W99: the state event's `bcs` are the model's own boundary conditions;
    a model with no b/bndry lines sends none (the core's default 0 ones are not
    the model's), one with them sends its own."""
    for ode, want in (('examples/ode/amari.odex', 0), ('examples/ode/dumbbvp.odex', 2), ('examples/ode/vdp.odex', 2)):
        p, r, snd, col, _ = launch_server(ode=ode)
        snd(cmd='session.get_state')
        evs, e = col(lambda e: e.get('ev') == 'done')
        st = [x for x in evs if x.get('ev') == 'session.state']
        n = len(st[-1].get('bcs', [])) if st else -1
        check('bcs: %s sends %d boundary conditions' % (os.path.basename(ode), want), n == want, str(n))
        if want:
            check('bcs: %s formulas are its own' % os.path.basename(ode),
                  all(len(b) == 2 and b[1] not in ('', '0') for b in st[-1]['bcs']), str(st[-1]['bcs']))
        stop_server(p, r, snd)


check_model_bcs()



def check_save_recording():
    """W129: key saves replay explicit decisions and recorded choice answers."""
    p, r, snd, col, _ = launch_server()
    def run(**cmd):
        snd(**cmd)
        return col(is_done, timeout=30 * SLOW)[0]
    try:
        col(is_done)
        with open(os.path.join(r, 'browser-no.csv'), 'wb') as f: f.write(b'unchanged')
        run(cmd='recording.start')
        for name in ('first.snapx', 'second.snapx'):
            run(cmd='session.save_as', file=name)
        snd(cmd='session.save_as', file_picker=True, replace=0)
        _, ask = col(is_ask)
        snd(cmd='answer', id=ask['id'], file='dialog-save.snapx')
        col(is_done)
        run(cmd='run.initial')
        fresh = run(cmd='data.export', target='table', format='csv', file='browser-new.csv')
        snd(cmd='data.export', target='table', format='csv', file='browser-no.csv')
        _, ask = col(is_ask)
        snd(cmd='answer', id=ask['id'], key='n')
        declined, _ = col(is_done)
        run(cmd='recording.stop', file='key-save.recx')
        path = os.path.join(r, 'key-save.recx')
        _, _, steps, written, got = read_recx(open(path, encoding='utf-8').read())
        saves = [step for step,_ in steps if step.get('cmd',{}).get('cmd') == 'session.save_as']
        check('W517: saves record registry commands and the picker answer', len(saves) == 3 and written == got
              and saves[-1].get('answers', [])[:1] == [{'file':'dialog-save.snapx'}], str(saves))
        check('W534: a core refused save is not recorded',
              any(e.get('saved') for e in fresh) and any(e.get('ev') == 'session.saved' and not e.get('saved') for e in declined)
              and all(step.get('cmd', {}).get('file') != 'browser-no.csv' for step,_ in steps), str(steps))
        snd(cmd='recording.open', play=False, file=path)
        evs, end = col(lambda e: is_ask(e) or is_done(e))
        if end and is_ask(end):
            snd(cmd='answer', id=end['id'], key='d')
            col(is_done)
        run(cmd='recording.set_speed', speed=8)
        prepared = run(cmd='session.save_as', file='dialog-save.snapx', replace=1)
        check('W129: the replay folder already contains the native dialog destination',
              any(e.get('ev') == 'session.saved' and e.get('saved') and e.get('file') == 'dialog-save.snapx' for e in prepared), str(prepared)[-200:])
        snd(cmd='data.export', target='table', format='csv', file='browser-new.csv')
        evs, end = col(lambda e: is_ask(e) or is_done(e))
        if end and is_ask(end):
            snd(cmd='answer', id=end['id'], key='y')
            col(is_done)
        snd(cmd='recording.play')
        evs, end = col(lambda e: e.get('ev') == 'session.state'
                        and (e.get('player') or {}).get('step') == len(steps)
                        and e['player']['running'] == -1, timeout=120 * SLOW)
        check('W129: Play reuses explicit/dialog decisions when the destination now exists',
              end is not None and [e['saved'] for e in evs if e.get('ev') == 'session.saved'] == [True, True, True, True]
              and not any(e.get('ev') in ('session.message', 'done') and e.get('error') for e in evs), str(evs)[-500:])
        col(is_done)
        listing = run(cmd='file', op='list')
        names = {f['name'] for e in listing if e.get('ev') == 'file.result' for f in e.get('files', [])}
        check('W534: replay omits a refused save even when its target no longer exists',
              not any(e.get('ev') == 'session.saved' and e.get('file') == 'browser-no.csv' for e in evs)
              and 'browser-no.csv' not in names and 'browser-new.csv' in names
              and not any(e.get('ev') == 'ask' and e.get('kind') == 'choice'
                          and e.get('question', '').endswith(' exists. Replace it?') for e in evs), str(names))
    finally:
        stop_server(p, r, snd)


check_save_recording()


def check_quit():
    """W59d: every way of leaving asks one question: File/Quit (F Q) and the
    quit that asks ({"cmd": "session.quit"}: the desktop window's File >
    Quit and close box): Save session (s), Don't save (d), Cancel; s saves
    the session (and a recording in progress) then exits, d exits, a cancel
    keeps the session; a quit during a computation stops it, then asks. The
    plain quit (scripts, --server's clients) exits at once, asking nothing.
    W110: hello carries the question, which the page asks itself during a
    run; its Save session is {"cmd": "session.quit", "save": true} (the run stops, the
    session is saved, the exit), its Don't save the plain quit."""
    is_ask = lambda e: e.get('ev') == 'ask'
    question = 'Quit xppautX? Save this session first?'

    def asked(snd, col, **cmd):
        snd(**cmd)
        return col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)

    def ended(p, col):
        """the events up to the exit, and whether it said bye and exited 0"""
        evs, bye = col(lambda e: e.get('ev') == 'session.bye', timeout=30 * SLOW)
        try:
            p.wait(timeout=10 * SLOW)
        except subprocess.TimeoutExpired:
            p.kill()
            return evs, False
        return evs, bye is not None and p.returncode == 0

    def done(p, r, snd):
        if p.poll() is None:
            stop_server(p, r, snd)
        shutil.rmtree(r, ignore_errors=True)

    # F Q asks; Esc (a cancel) keeps the session
    p, r, snd, col, _ = launch_server()
    try:
        evs, _ = col(is_done)
        hello = next((e for e in evs if e.get('ev') == 'hello'), {})
        _, ask = asked(snd, col, cmd='session.quit')
        check('File/Quit asks one question: Save session (s), Don\'t save (d), Cancel',
              ask and is_ask(ask) and ask.get('kind') == 'choice' and ask.get('question') == question
              and ask.get('choices') == ['Save session', "Don't save"] and ask.get('keys') == 'sd', str(ask))
        quit = hello.get('quit') or {}
        check('hello carries File/Quit\'s question as the core asks it (W110: the page asks the same during a run)',
              ask and quit.get('question') == ask.get('question') and quit.get('choices') == ask.get('choices')
              and quit.get('keys') == ask.get('keys')
              and quit.get('recording') == 'Quit xppautX? Save this session, and the recording in progress, first?',
              str(quit))
        check("hello carries an update's own leave questions (W691: the core's update.restart / update.install ask these same words idle)",
              quit.get('restart') == {'question': 'Restart xppautX to use the new version? Save this session first?',
                                      'recording': 'Restart xppautX to use the new version? Save this session, and the recording in progress, first?'}
              and quit.get('install') == {'question': 'Install the update and quit xppautX? Save this session first?',
                                          'recording': 'Install the update and quit xppautX? Save this session, and the recording in progress, first?'},
              str(quit))
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], ok=0)
        col(is_done)
        snd(cmd='session.get_state')
        evs, _ = col(is_done)
        check('quit: Cancel (Esc) keeps xppautX running', last_state(evs) is not None and p.poll() is None, '')
        # a question open when the window's quit comes is cancelled; the quit then asks its own
        _, ask = asked(snd, col, cmd='session.open_model')
        snd(cmd='session.quit')
        evs, ask2 = col(is_ask, timeout=30 * SLOW)
        check('quit with ask while a menu is open: the menu is cancelled (its done), then the question of the quit',
              ask and is_ask(ask) and ask.get('kind') == 'file' and any(is_done(e) for e in evs)
              and ask2 and ask2.get('question') == question, str(ask2))
        if ask2:
            snd(cmd='answer', id=ask2['id'], ok=0)
        col(is_done)
        # the window's quit asks the same; d exits, saving nothing
        _, ask = asked(snd, col, cmd='session.quit')
        check('quit with ask (the window\'s Quit and close box) asks the same question',
              ask and is_ask(ask) and ask.get('question') == question and ask.get('keys') == 'sd', str(ask))
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], key='d')
        _, ok = ended(p, col)
        check('quit: Don\'t save (d) exits (bye, status 0), writing nothing', ok and sorted(os.listdir(r)) == staged_model_names(args.ode),
              str(os.listdir(r)))
    finally:
        done(p, r, snd)

    # s saves the session, and the recording in progress with it, then exits
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        snd(cmd='recording.start')
        col(is_done)
        snd(cmd='run.initial')
        col(is_done, timeout=30 * SLOW)
        _, ask = asked(snd, col, cmd='session.quit')
        check('quit while recording: the question says the recording is saved with the session',
              ask and is_ask(ask) and ask.get('question') == 'Quit xppautX? Save this session, and the recording in progress, first?',
              str(ask))
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], key='s')
        _, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        check('quit: Save session asks the session file\'s name, as Save session does',
              ask and is_ask(ask) and ask.get('kind') == 'file' and ask.get('wild') == '*.snapx', str(ask))
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], file='left')
        _, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        check('quit: then the recording\'s name, as its stop asks', ask and is_ask(ask) and ask.get('wild') == '*.recx', str(ask))
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], file='left')
        _, ok = ended(p, col)
        snap, rec = os.path.join(r, 'left.snapx'), os.path.join(r, 'left.recx')
        text = open(rec, encoding='utf-8').read() if os.path.exists(rec) else ''
        _, _, steps, written, got = read_recx(text)
        check('quit: Save session (s) saves the session and the recording, then exits',
              ok and os.path.exists(snap) and 'session.odex' in zipfile.ZipFile(snap).namelist()
              and [x.get('cmd') for x, _ in steps] == [{'cmd': 'run.initial'}] and written == got, str(sorted(os.listdir(r))))
    finally:
        done(p, r, snd)

    # a quit that asks during a computation stops it, then asks
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        snd(cmd='run.configure', total_time=1e7)
        col(is_done)
        snd(cmd='run.initial')
        col(lambda e: e.get('ev') == 'job.progress', timeout=30 * SLOW)
        snd(cmd='session.quit')
        evs, ask = col(is_ask, timeout=30 * SLOW)
        kinds = [e.get('ev') for e in evs if e.get('ev') in ('job.stopped', 'done', 'ask')]
        check('quit during a run: the run stops first (stopped, done), then the question',
              kinds[:3] == ['job.stopped', 'done', 'ask'] and ask and ask.get('question') == question, str(kinds))
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], ok=0)
        col(is_done)
        # the plain quit: at once, nothing asked
        snd(cmd='session.quit', save=False)
        try:
            p.wait(timeout=10 * SLOW)
        except subprocess.TimeoutExpired:
            pass
        evs, _ = col(lambda e: False, timeout=1)
        check('the plain quit (scripts, --server) exits at once, asking nothing',
              p.poll() == 0 and not any(is_ask(e) for e in evs), str(p.poll()))
    finally:
        done(p, r, snd)

    def long_run(snd, col):
        """an integration that goes on for minutes, going"""
        snd(cmd='run.configure', total_time=1e7)
        col(is_done)
        snd(cmd='run.initial')
        col(lambda e: e.get('ev') == 'job.progress', timeout=30 * SLOW)

    # W110: the page asked during a run and was answered Save session: the
    # run stops, the session is saved (its file asked), then the exit
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        long_run(snd, col)
        snd(cmd='session.quit', save=True)
        evs, ask = col(is_ask, timeout=30 * SLOW)
        kinds = [e.get('ev') for e in evs if e.get('ev') in ('job.stopped', 'done', 'ask')]
        check('quit with save (the page\'s Save session) during a run: the run stops, then the session file is asked, '
              'no question before it', kinds[:3] == ['job.stopped', 'done', 'ask'] and ask and ask.get('kind') == 'file'
              and ask.get('wild') == '*.snapx', str(kinds) + ' ' + str(ask))
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], file='kept')
        _, ok = ended(p, col)
        snap = os.path.join(r, 'kept.snapx')
        check('quit with save: the session saved, then the exit (bye, status 0)',
              ok and os.path.exists(snap) and 'session.odex' in zipfile.ZipFile(snap).namelist(), str(sorted(os.listdir(r))))
    finally:
        done(p, r, snd)

    # a cancelled save keeps the session (its run already stopped); the
    # page's Don't save is the plain quit, which ends a run at once
    p, r, snd, col, _ = launch_server()
    try:
        col(is_done)
        snd(cmd='session.quit', save=True)
        _, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], ok=0)
        col(is_done)
        snd(cmd='session.get_state')
        evs, _ = col(is_done)
        check('quit with save: a cancelled save keeps xppautX running', ask and is_ask(ask) and ask.get('kind') == 'file'
              and last_state(evs) is not None and p.poll() is None, str(ask))
        long_run(snd, col)
        snd(cmd='session.quit', save=False)
        try:
            p.wait(timeout=10 * SLOW)
        except subprocess.TimeoutExpired:
            pass
        check('the plain quit during a run (the page\'s Don\'t save) exits at once, asking nothing, saving nothing',
              p.poll() == 0 and sorted(os.listdir(r)) == staged_model_names(args.ode), str(p.poll()) + ' ' + str(os.listdir(r)))
    finally:
        done(p, r, snd)


def recx_snapshot(text):
    """the session a .recx begins from (its @snapshot section, W59d): the
    .snapx's members {name: bytes}, or None when it has none"""
    lines = text.split('\n')
    if '@snapshot' not in lines:
        return None
    i = lines.index('@snapshot') + 1
    digits = ''.join(lines[i:lines.index('@end', i)])
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode(digits)))
    return {n: z.read(n) for n in z.namelist()}


def check_recording():
    """W59a: File/recorD and the record command write name.recx: the model
    embedded, one step per command done to done (a menu's key, a dialog's
    answers, a cancel, an Abort with where it stopped, a view), a note above
    its step, and a fingerprint of the files and steps, not the notes"""
    p, r, snd, col, _ = launch_server()
    is_ask = lambda e: e.get('ev') == 'ask'

    def run(**cmd):
        snd(**cmd)
        evs, _ = col(is_done, timeout=30 * SLOW)
        return evs

    def asked(**cmd):
        snd(**cmd)
        return col(is_ask)[1]

    try:
        col(is_done)
        st = last_state(run(cmd='recording.start'))
        check('record: start, and state says recording, no step yet',
              st and st.get('recording') == {'steps': 0, 'note': ''}, str(st and st.get('recording')))
        st = last_state(run(cmd='recording.add_note', note='First run.\nThe cell settles.'))
        check('record: a note waits for the next step (state.recording.note)',
              st and st['recording'] == {'steps': 0, 'note': 'First run.\nThe cell settles.'}, str(st and st.get('recording')))
        run(cmd='run.initial')
        run(cmd='window.clear')
        run(cmd='run.configure', total_time=1e7)
        snd(cmd='run.initial')
        col(lambda e: e.get('ev') == 'job.progress', timeout=30 * SLOW)
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        stopped = [e['at'] for e in evs if e.get('ev') == 'job.stopped']
        run(cmd='window.set_display', window='main', x_range=[0, 50])
        st = last_state(run(cmd='value.set_parameters', values={'iapp': 0.1}))
        check('record: state counts the steps taken', st and st['recording']['steps'] == 6, str(st and st.get('recording')))
        evs = run(cmd='recording.stop', file='mine')
        path = os.path.join(r, 'mine.recx')
        check('record: stop writes name.recx and the recording ends',
              os.path.exists(path) and 'recording' not in (last_state(evs) or {'recording': 1}), str(os.listdir(r)))
        text = open(path, encoding='utf-8').read() if os.path.exists(path) else ''
        header, files, steps, written, got = read_recx(text)
        ode = os.path.basename(args.ode)
        check('record: the header names the format, program, model and date',
              header[0] == 'version 4' and header[1] == 'session {' and header[2].startswith('  program: "xppautX ')
              and header[3] == '  model: "%s",' % ode and re.match(r'  recorded: "\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",$', header[4]),
              str(header))
        want = open(os.path.join(r, ode), encoding='utf-8').read().splitlines()
        check('record: the model is embedded whole, and nothing else was read',
              list(files) == [ode, 'ml.anix'] and files[ode] == want, str(list(files)))
        s = [x for x, _ in steps]
        check('record: run.initial is one step, its full name from its row, its note above it',
              s and s[0] == {'step': 'Run \u203a Run from initial', 'cmd': {'cmd': 'run.initial'}} and steps[0][1] == 'First run.\nThe cell settles.',
              str(steps[:1]))
        check('record: a cancelled menu is a step (keys g, Escape)',
              len(s) > 1 and s[1] == {'step': 'Clear plot', 'cmd': {'cmd':'window.clear'}, 'view': True} and steps[1][1] == '', str(s[1:2]))
        check('record: run.configure is a step with its arguments',
              s[2:3] == [{'step': 'Run \u203a Options', 'cmd': {'cmd': 'run.configure', 'total_time': 1e7}}], str(s[2:3]))
        check('record: an Abort belongs to its step, where it stopped as the stopped event said',
              len(s) > 3 and s[3].get('cmd') == {'cmd': 'run.initial'} and stopped and s[3].get('abort') == stopped[0]
              and stopped[0]['what'] == 'integrate', str(s[3:4]) + str(stopped))
        check('record: a zoom is a view step with its command; a set a step of its own',
              s[4:6] == [{'step': 'Zoom window main', 'cmd': {'cmd': 'window.set_display', 'window': 'main', 'x_range': [0, 50]}, 'view': True},
                         {'step': 'Set iapp = 0.1', 'cmd': {'cmd': 'value.set_parameters', 'values': {'iapp': 0.1}}}]
              and len(s) == 6, str(s[4:]))
        check('record: the fingerprint is the files\' and steps\' SHA-256', written == got and len(got) == 64, '%s %s' % (written, got))
        edited = text.replace('# First run.', '# The first run.')
        _, _, _, w2, g2 = read_recx(edited)
        check('record: editing a note keeps the fingerprint', edited != text and w2 == g2, '')
        edited = text.replace('window.clear', 'window.redraw')
        _, _, _, w2, g2 = read_recx(edited)
        check('record: editing a step changes it', edited != text and w2 != g2, '')

        # File/recorD starts and stops; the File menu opened to stop is no step
        with open(os.path.join(r, 'saved.par'), 'w') as f:
            f.write(xppaut_par(last_state(run(cmd='session.get_state'))['pars']))
        run(cmd='recording.start')
        run(cmd='value.import_file', kind='parameters', file='saved.par')
        run(cmd='window.clear')
        snd(cmd='recording.stop')
        evs, ask = col(lambda e: is_ask(e) or is_done(e))
        check('File/recorD again asks the name, as the other File saves (*.recx, the model\'s name)',
              ask and ask.get('kind') == 'file' and ask.get('wild') == '*.recx' and ask.get('file') == 'lecar.recx', str(ask))
        if ask and ask.get('kind') == 'file':
            run(cmd='answer', id=ask['id'], file='menu')
        _, files, steps, written, got = read_recx(open(os.path.join(r, 'menu.recx'), encoding='utf-8').read()
                                                  if os.path.exists(os.path.join(r, 'menu.recx')) else '')
        check('File/recorD: the steps between (the file a step read named by its section), and not the File menu opened to stop',
              [x for x, _ in steps] == [{'step': 'Data \u203a Import values file', 'cmd': {'cmd': 'value.import_file', 'kind': 'parameters', 'file': 'saved.par'},
                                         'files': [2]},
                                        {'step': 'Clear plot', 'cmd': {'cmd': 'window.clear'}, 'view': True}] and written == got, str(steps))
        par = open(os.path.join(r, 'saved.par'), encoding='utf-8').read().splitlines()
        check('record: a file the session read while recording is embedded after the model',
              list(files) == [ode, 'ml.anix', 'saved.par'] and files['saved.par'] == par, str(list(files)))
        evs = run(cmd='recording.add_note', note='x')
        check('record: a note while not recording is an error',
              any(e.get('ev') in ('session.message', 'done') and 'Not recording' in e.get('error', '') for e in evs), '')
    finally:
        stop_server(p, r, snd)


def check_player():
    """W59b: a recording played back: its model from the file, each step
    run as recorded (a menu's key, a dialog's answer, a setting, an Abort at
    its row), a press event before each input, the same data as the
    session that was recorded; a note saved keeps the fingerprint, and a
    changed step warns and still plays"""
    p, r, snd, col, _ = launch_server()
    is_ask = lambda e: e.get('ev') == 'ask'

    def run(**cmd):
        snd(**cmd)
        evs, _ = col(is_done, timeout=30 * SLOW)
        return evs

    def asked(**cmd):
        snd(**cmd)
        return col(is_ask)[1]

    def write(name):
        run(cmd='data.export', target='output', format='dat', file=name)

    def open_player(name):
        """play open, answering the question about this model's session"""
        snd(cmd='recording.open', play=False, file=name)
        evs, ask = col(lambda e: is_ask(e) or is_done(e), timeout=30 * SLOW)
        if ask and is_ask(ask):
            snd(cmd='answer', id=ask['id'], key='d')
            evs, _ = col(is_done, timeout=30 * SLOW)
        return next((e for e in evs if e.get('ev') == 'recording.player'), None), evs

    def play_to_end(n):
        """play start, at 8x, until the player's last step ended: the events"""
        run(cmd='recording.set_speed', speed=8)
        snd(cmd='recording.play')
        got = []
        deadline = time.time() + 120 * SLOW
        while time.time() < deadline:
            evs, st = col(lambda e: e.get('ev') == 'session.state' and (e.get('player') or {}).get('step') == n
                          and e['player']['running'] == -1, timeout=60 * SLOW)
            got += evs
            if st:
                break
        got += col(is_done, timeout=10 * SLOW)[0]
        return got

    def get(name):
        snd(cmd='file', op='get', name=name)
        evs, ev = col(lambda e: e.get('ev') == 'file.result')
        col(is_done)
        return base64.b64decode(ev['data']) if ev and ev.get('ok') else None

    try:
        col(is_done)
        # W59d: the recording begins partway through the session, after a
        # parameter changed and a run: the replay starts from that state
        run(cmd='value.set_parameters', values={'phi': 0.06})
        run(cmd='run.initial')
        run(cmd='recording.start')
        run(cmd='recording.add_note', note='The cell fires once and settles.')
        run(cmd='run.initial')
        write('run1.dat')
        run(cmd='value.set_parameters', values={'iapp': 0.08})
        run(cmd='run.initial')
        write('run2.dat')
        run(cmd='run.configure', total_time=1e7)
        snd(cmd='run.initial')
        col(lambda e: e.get('ev') == 'job.progress', timeout=30 * SLOW)
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        stopped = [e['at'] for e in evs if e.get('ev') == 'job.stopped']
        write('run3.dat')
        run(cmd='recording.stop', file='play')
        path = os.path.join(r, 'play.recx')
        text = open(path, encoding='utf-8').read() if os.path.exists(path) else ''
        _, _, steps, _, _ = read_recx(text)
        orig = {n: open(os.path.join(r, n), 'rb').read() for n in ('run1.dat', 'run2.dat', 'run3.dat')
                if os.path.exists(os.path.join(r, n))}
        check('player: the session recorded (8 steps, an abort at its row)',
              len(steps) == 8 and len(orig) == 3 and stopped and stopped[0]['what'] == 'integrate',
              '%d steps, %s' % (len(steps), stopped))
        snap = recx_snapshot(text) or {}
        check('record: the recording begins with the session as it was (@snapshot: a .snapx without the data table)',
              'session.odex' in snap and 'model/lecar.odex' in snap and 'data.npz' not in snap,
              str(sorted(snap)))
        # no fallback: a recording without its snapshot is refused
        lines = text.split('\n')
        at = lines.index('@snapshot') if '@snapshot' in lines else 0
        cut = '\n'.join(lines[:at] + lines[lines.index('@end', at) + 1:]) if at else text
        open(os.path.join(r, 'nosnap.recx'), 'w', encoding='utf-8').write(cut)
        evs = run(cmd='recording.open', play=False, file=os.path.join(r, 'nosnap.recx'))
        check('play open: a recording without its @snapshot is an error, nothing asked',
              any(e.get('ev') in ('session.message', 'done') and 'no @snapshot section' in e.get('error', '') for e in evs)
              and not any(is_ask(e) for e in evs), str([e for e in evs if e.get('ev') in ('session.message', 'done')]))

        pl, evs = open_player(path)
        st = last_state(evs)
        check('play open: the player event with the steps and their notes, the file intact',
              pl and pl.get('intact') is True and len(pl.get('steps', [])) == 8
              and pl['steps'][0].get('note') == 'The cell fires once and settles.'
              and pl['steps'][0].get('cmd') == {'cmd': 'run.initial'}, str(pl)[:300])
        check('play open: state.player at step 0, paused, 1x',
              st and st.get('player') == {'step': 0, 'running': -1, 'playing': False, 'speed': 1, 'fast': False,
                                          'intact': True}, str(st and st.get('player')))
        os.remove(os.path.join(r, 'run1.dat'))  # nothing may read the disk's copies
        evs = play_to_end(8)
        presses = [(e['step'], e['what'], e['index']) for e in evs if e.get('ev') == 'recording.press']
        check('play: a press before every input (the commands)',
              presses[:2] == [(0, 'cmd', 0), (1, 'cmd', 0)] and (2, 'cmd', 0) in presses and (5, 'cmd', 0) in presses
              and all(what == 'cmd' for _, what, _ in presses), str(presses[:12]))
        # W150: 1x is slower (core/json_player.cpp PACE_SLOWDOWN 1.5): the first press of step 0 (700 ms + the note's
        # reading time, 35 ms a character, at most 3 s), played at 8x
        note0 = 'The cell fires once and settles.'
        want0 = (700 + min(3000, 35 * len(note0))) * 1.5 / 8
        ms0 = next((e['ms'] for e in evs if e.get('ev') == 'recording.press' and e['step'] == 0 and e['index'] == 0), None)
        check('play: the first press of a step is paced 1.5 times the old pace (%.1f ms at 8x)' % want0,
              ms0 is not None and abs(ms0 - want0) <= 2, str(ms0))
        again = [e['at'] for e in evs if e.get('ev') == 'job.stopped']
        check('play: the recorded Abort stops the replayed run at its row', again == stopped, '%s %s' % (again, stopped))
        errors = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
        check('play: no error on the way', not errors, str(errors))
        for n in ('run1.dat', 'run2.dat', 'run3.dat'):
            check('play: the replay, from the session\'s state at Record (phi 0.06), gives the same data (%s)' % n,
                  get(n) == orig.get(n) and orig.get(n), 'differs' if n in orig else 'missing')
        check('play: the replay wrote in its own folder, not beside the recording',
              not os.path.exists(os.path.join(r, 'run1.dat')), str(sorted(os.listdir(r))))

        # a note saved keeps the fingerprint
        evs = run(cmd='recording.set_step_note', step=3, note='Now the drive current is raised.')
        pl = next((e for e in evs if e.get('ev') == 'recording.player'), None)
        _, _, steps2, w2, g2 = read_recx(open(path, encoding='utf-8').read())
        check('play note: written above its step in the file, which stays intact',
              pl and pl['steps'][3].get('note') == 'Now the drive current is raised.' and pl.get('intact') is True
              and steps2[3][1] == 'Now the drive current is raised.' and w2 == g2, str(steps2[3:4]))

        # a changed step: a warning (intact false) and it still plays
        changed = text.replace('"iapp": 0.08', '"iapp": 0.09')
        open(os.path.join(r, 'changed.recx'), 'w', encoding='utf-8').write(changed)
        pl, evs = open_player(os.path.join(r, 'changed.recx'))
        check('play open: a changed step makes the file not intact', pl and pl.get('intact') is False and changed != text,
              str(pl and pl.get('intact')))
        evs = play_to_end(8)
        check('play: a changed recording still plays to its end',
              (last_state(evs) or {}).get('player', {}).get('step') == 8, '')
        check('play: its changed step ran as it now reads (other data)', get('run2.dat') not in (None, orig.get('run2.dat')), '')

        # play from a step: the steps before run with no pace or press
        snd(cmd='recording.seek', step=6, play=False)
        evs, _ = col(lambda e: e.get('ev') == 'session.state' and (e.get('player') or {}).get('step') == 6
                     and e['player']['running'] == -1 and not e['player']['fast'], timeout=120 * SLOW)
        check('play from: the steps before it run with no pace, then it waits',
              _ is not None and all(e['ms'] == 0 for e in evs if e.get('ev') == 'recording.press'), '')
        col(is_done, timeout=10 * SLOW)

        # W59c: a recording on the command line starts in the player, no question asked
        done = subprocess.run([os.path.abspath(args.server), '--server', path], cwd=r, input='',
                              capture_output=True, text=True, encoding='utf-8', timeout=60 * SLOW)
        evs = [json.loads(l) for l in done.stdout.splitlines() if l.strip().startswith('{')]
        pl = next((e for e in evs if e.get('ev') == 'recording.player'), None)
        check('command line: xppautX name.recx opens the recording in the player, asking nothing',
              pl is not None and len(pl.get('steps', [])) == 8 and not any(e.get('ev') == 'ask' for e in evs),
              done.stderr[-300:])

        # a recording that is not one
        open(os.path.join(r, 'bad.recx'), 'w').write('hello\n')
        evs = run(cmd='recording.open', play=False, file=os.path.join(r, 'bad.recx'))
        check('play open: a file that is not a recording is an error',
              any(e.get('ev') in ('session.message', 'done') and 'not a recording' in e.get('error', '') for e in evs), '')

        # W125: a recording whose last step does not read is refused at its line, before
        # anything is played or loaded: the player as it was
        rows = text.split('\n')
        k = max(i for i, l in enumerate(rows) if l.startswith('{'))
        rows[k] = 'not json'
        open(os.path.join(r, 'laststep.recx'), 'w', encoding='utf-8').write('\n'.join(rows))
        before = (last_state(run(cmd='session.get_state')) or {}).get('player')
        evs = run(cmd='recording.open', play=False, file=os.path.join(r, 'laststep.recx'))
        m = next((e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')), {})
        check('W125: a recording whose last step does not read is refused at that line, the line as written',
              os.path.basename(m.get('file', '')) == 'laststep.recx' and m.get('line') == k + 1
              and m.get('source') == 'not json' and 'cannot be played' in m.get('error', ''), str(m))
        check('W125: after the refused recording the player is as it was',
              before is not None and (last_state(run(cmd='session.get_state')) or {}).get('player') == before, str(before))
    finally:
        stop_server(p, r, snd)


def check_ani_grab_job():
    # An armed row stop makes grab integration/cancellation independent of speed.
    grab_rows = 400  # strictly inside lecar's default 601 stored rows
    with tempfile.TemporaryDirectory(prefix='xppgrab') as r:
        copy_model(args.ode, r)
        for name, runnow in [('grab.ani', 1), ('view.ani', 0)]:
            with open(os.path.join(r, name), 'w') as f:
                f.write(chr(10).join(['dimension -1;-1;1;1', 'speed 0', 'transient',
                                       'circle 0;0;0.1;$RED;1', 'grab 0;0;0.2',
                                       '{w=w}', '{runnow=%d}' % runnow, 'end', '']))
        lines = [
            {'cmd': 'run.initial'},
            {'cmd':'animation.open'},
            dict(cmd='animation.load',file='grab.ani'),
            {'cmd': 'recording.start'},
            {'cmd':'animation.grab_point'},
            {'cmd': 'animation.grab_point', 'x': 0.0, 'y': 0.0},
            {'cmd': 'run.stop', 'at': {'what': 'integrate', 'rows': grab_rows, 't': 0}},
            {'cmd': 'animation.pause'},
            dict(cmd='animation.load',file='view.ani'),
            {'cmd':'animation.grab_point'},
            {'cmd': 'animation.grab_point', 'x': 0.0, 'y': 0.0},
            {'cmd': 'recording.stop', 'file': 'grab'},
        ]
        path = make_recording(args.server, args.ode, lines, r)
        result = replay_recording(args.server, args.ode, path, r)
        evs = [json.loads(l) for l in result.stdout.splitlines() if l.strip()]
        stopped = [e for e in evs if e.get('ev') == 'job.stopped']
        check('W136: animator grab computes as a job and stops at its armed row',
              result.returncode == 0 and sum(e.get('ev') == 'job.computing' for e in evs) == 2
              and len(stopped) == 1 and stopped[0]['at'].get('rows') == grab_rows, result.stderr[-300:])
        path = os.path.join(r, 'grab.recx')
        text = open(path, encoding='utf-8').read() if os.path.exists(path) else ''
        _, _, steps, _, _ = read_recx(text)
        grabs = [x for x, _ in steps if x.get('cmd', {}).get('cmd') == 'animation.grab_point' and 'x' in x['cmd']]
        check('W136: a grab that integrates is a computing recording step, stopped at its armed row',
              len(grabs) == 2 and not any(x.get('view') for x in grabs) and grabs[0].get('abort', {}).get('rows') == grab_rows, str(grabs))
        check('W136: pause while idle is recorded as a view without an error',
              any(x.get('cmd', {}).get('cmd') == 'animation.pause' and x.get('view') for x, _ in steps)
              and not any(e.get('error') for e in evs if e.get('ev') == 'session.message'), '')


check_ani_grab_job()





def check_parser_group():
    """W312/W313/W315/W324 share the core load in server and silent modes."""
    with tempfile.TemporaryDirectory(prefix='xppparser') as source:
        binary = os.path.abspath(args.server)

        def run(file, mode, extra=()):
            return subprocess.run([binary, file, mode] + list(extra), cwd=source,
                                  input='{"cmd": "session.quit", "save": False}\n' if mode == '--server' else '',
                                  capture_output=True, text=True, encoding='utf-8', timeout=30 * SLOW)

        def write(file, text):
            with open(os.path.join(source, file), 'w', encoding='utf-8') as f:
                f.write(versioned(text) if file.endswith('.odex') else text)

        empty_message = 'it has no equations: it is a file to import into a model, not a model to run'
        for text in ('# empty\n', 'par gain=2\n', 'par gain=2\naux z=gain\n'):
            write('values.odex', text)
            for mode in ('--server', '--silent'):
                p = run('values.odex', mode)
                check('W324: %s refuses a file without equations (%r)' % (mode, text),
                      p.returncode == 1 and 'values.odex: ' + empty_message in p.stderr, p.stderr)
                if mode == '--server':
                    evs = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
                    errs = [e for e in evs if e.get('ev') == 'session.error']
                    check('W324: one core error, file named, no hello',
                          len(errs) == 1 and errs[0].get('file') == 'values.odex'
                          and errs[0].get('error') == empty_message
                          and not any(e.get('ev') == 'hello' for e in evs), str(evs))

        # W317: the same strict option reader in check, server and silent modes.
        presets = ', '.join('{ name: x, low: -1, high: %d }' % i for i in range(1, 6))
        write('presets.odex', "x'=0\ninit x=0\noptions { integration: { total_time: .02, dt: .01 }, interface: { sliders: [" + presets + " ] } }\n")
        for mode in ('--check', '--server', '--silent'):
            p = run('presets.odex', mode)
            check('W317: %s accepts all five native presets' % mode, p.returncode == 0, p.stderr)
            for group in ('numerics', 'autox', 'sliders', 'range', 'histogram', 'batch', 'log', 'buttons'):
                write('oldgroup.odex', "x'=0\ninit x=0\noptions { " + group + ": {} }\n")
                p = run('oldgroup.odex', mode)
                if mode == '--check':
                    diagnostics = json.loads(p.stdout)['diagnostics']
                    rejected = p.returncode == 2 and any(d['file'] == 'oldgroup.odex' and d['line'] == 4 and d['col'] == 11
                                                        and group in d['message'] for d in diagnostics)
                else:
                    rejected = p.returncode != 0 and 'oldgroup.odex:4:11:' in p.stderr and group in p.stderr
                check('W317: %s refuses old group %s at its source line' % (mode, group), rejected, p.stderr + p.stdout)
        # W494: a value outside its range, or two that break an order, is refused at its line in every mode
        for body, line, words in (
                ('integration: { total_time: .02, dt: .01, step.min: 1, step.max: 0.5 }', 2, 'integration.step.min (1) must be at most integration.step.max (0.5)'),
                ('plot: { axes.x_min: 3, axes.x_max: 1 }', 2, 'plot.axes.x_min (3) must be below plot.axes.x_max (1)'),
                ('plot: { axes.x_low: 3, axes.x_high: 5 }', 2, '`axes.x_low` is not an option'),
                ('plot: { nullclines.x_color: "#ff0000" }', 2, '`nullclines.x_color` is not an option'),
                ('diagram: { colors.stable_equilibrium: "#ff0000" }', 2, '`colors.stable_equilibrium` is not an option'),
                ('analysis: { histogram.low: 2, histogram.high: 2 }', 2, 'analysis.histogram.low (2) must be below analysis.histogram.high (2)'),
                ('analysis: { histogram.bins: 1 }', 2, 'must be a whole number of at least 2'),
                ('plot: { curves: [ {}, {}, {}, {}, {}, {}, {}, {}, {} ] }', 2, '`curves` has 9 entries: at most 8'),
                ('plot: { direction_field.grid: 1 }', 2, 'must be a whole number of at least 2'),
                ('integration: { torus.period: 0 }', 2, 'must be a number above 0'),
                ('sweep: { steps: 0 }', 2, 'must be a whole number of at least 1')):
            write('badrange.odex', "x'=0\ninit x=0\noptions { " + body + " }\n")
            for mode in ('--check', '--silent'):
                p = run('badrange.odex', mode)
                check('W494: %s refuses %s (%s)' % (mode, body, words),
                      p.returncode != 0 and words in p.stdout + p.stderr and 'badrange.odex' in p.stdout + p.stderr,
                      p.stderr + p.stdout)
        options = 'options { integration: { total_time: .02, dt: .01 } }\n'
        write('missing.odex', "x'=0\ny'=0\ninit x=2\n" + options)
        write('array.odex', "x[j]'=0 for j in 1..4\ninit x[2]=1\n" + options)
        write('stepped.odex', "x[j]'=0 for j in 1..5 by 2\n" + options)
        for mode in ('--server', '--silent'):
            p = run('missing.odex', mode)
            check('W313: %s warns once naming only the missing equation' % mode,
                  p.returncode == 0 and p.stderr.count('states without init') == 1
                  and 'missing.odex:3:1: y' in p.stderr and 'missing.odex:2:1: x' not in p.stderr, p.stderr)
            p = run('array.odex', mode)
            check('W313: %s names a partial array once with its missing ranges' % mode,
                  p.returncode == 0 and p.stderr.count('array.odex:2:1: x[1, 3..4]') == 1, p.stderr)
            p = run('stepped.odex', mode)
            check('W313: %s names a stepped array once' % mode,
                  p.returncode == 0 and 'stepped.odex:2:1: x[1..5 by 2]' in p.stderr, p.stderr)
            p = run('missing.odex', mode, ['--runnow'])
            check('W312: %s refuses --runnow as an unknown flag' % mode,
                  p.returncode != 0 and '--runnow' in p.stderr and 'no such option --runnow' in p.stderr, p.stderr)
            write('runnow.odex', "x'=0\noptions { output: { runnow: 1 } }\n")
            p = run('runnow.odex', mode)
            check('W312: %s refuses runnow at its file and line' % mode,
                  p.returncode == 1 and 'runnow.odex:3:' in p.stderr and '`runnow` is not an option' in p.stderr, p.stderr)
            write('prefix.odex', 'import "values.odex" as c1\n')
            p = run('prefix.odex', mode)
            check('W315: %s rejects the prefix at the import line' % mode,
                  p.returncode == 1 and 'prefix.odex:2:22:' in p.stderr and '`as`' in p.stderr, p.stderr)

        write('zero.ode', "x'=0\ny'=0\n@ runnow=1,total=.02,dt=.01\ndone\n")
        p = subprocess.run([binary, 'zero.ode', '--convert'], cwd=source,
                           capture_output=True, text=True, encoding='utf-8', timeout=30 * SLOW)
        check('W312: conversion drops runnow with its diagnostic',
              p.returncode == 0 and '[warning: runnow-removed]' in p.stderr, p.stderr)
        for mode in ('--server', '--silent'):
            p = run('zero.odex', mode)
            check('W313: %s loads the converted zero initial conditions quietly' % mode,
                  p.returncode == 0 and not p.stderr.strip(), p.stderr)


check_parser_group()

def check_player_ani():
    """W59b: Escape during the animation's Go, a key the running job reads
    itself, is recorded with the frame it came at, and the replay stops the
    Go at that frame; the .ani the session read is played from the
    recording"""
    p, r, snd, col, _ = launch_server()
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gui_test.ani'), r)
    frames = lambda evs: [e['pos'] for e in evs if e.get('ev') == 'animation.frame']

    def run(**cmd):
        snd(**cmd)
        got = []
        while True:
            evs, e = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=60 * SLOW)
            got += evs
            if e is None or e['ev'] == 'done':
                return got
            snd(cmd='answer', id=e['id'], ok=0)

    try:
        col(is_done)
        run(cmd='events.subscribe', events=['animation.frame'])
        run(cmd='recording.start')
        run(cmd='run.initial')
        run(cmd='animation.open')
        run(cmd='animation.load', file='gui_test.ani')
        run(cmd='animation.set_speed', ms=20)
        snd(cmd='animation.play')
        went, _ = col(lambda e: e.get('ev') == 'animation.frame' and e['pos'] >= 40, timeout=30 * SLOW)
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        escape_last = frames(went + evs)[-1:]
        run(cmd='animation.reset')
        snd(cmd='animation.play')
        went, _ = col(lambda e: e.get('ev') == 'animation.frame' and e['pos'] >= 40, timeout=30 * SLOW)
        snd(cmd='animation.set_speed', ms=10)
        snd(cmd='animation.pause')
        evs, _ = col(is_done, timeout=30 * SLOW)
        last = frames(went + evs)[-1:]
        for _ in range(2):  # each steering command's own done, after the Go's end
            col(lambda e: e.get('ev') == 'done', timeout=30 * SLOW)
        run(cmd='recording.stop', file='ani')
        text = open(os.path.join(r, 'ani.recx'), encoding='utf-8').read() if os.path.exists(os.path.join(r, 'ani.recx')) else ''
        _, files, steps, _, _ = read_recx(text)
        check('player: Escape during the animation\'s Go is recorded with its frame; the .ani is embedded',
              escape_last and 0 < escape_last[0] < 600 and 'gui_test.ani' in files
              and any(x.get('during', [{}])[0].get('at', {}).get('what') == 'ani' for x, _ in steps),
              '%s %s' % (last, [x for x, _ in steps][-2:]))
        controls = [d for x, _ in steps for d in x.get('during', []) if 'cmd' in d]
        check('W136: speed and pause during Go retain their commands and frames',
              [d['cmd'].get('cmd') for d in controls] == ['animation.set_speed', 'animation.pause']
              and all(d['at'].get('what') == 'ani' for d in controls), str(controls))
        os.remove(os.path.join(r, 'gui_test.ani'))  # the replay reads the recording's copy
        snd(cmd='recording.open', play=False, file=os.path.join(r, 'ani.recx'))
        evs, ask = col(lambda e: e.get('ev') in ('ask', 'done'), timeout=30 * SLOW)
        if ask and ask.get('ev') == 'ask':
            snd(cmd='answer', id=ask['id'], key='d')
            col(is_done, timeout=30 * SLOW)
        run(cmd='events.subscribe', events=['animation.frame'])
        run(cmd='recording.set_speed', speed=8)
        snd(cmd='recording.play')
        evs, _ = col(lambda e: e.get('ev') == 'session.state' and (e.get('player') or {}).get('step') == len(steps)
                     and e['player']['running'] == -1, timeout=120 * SLOW)
        errors = [e.get('error') for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
        check('W136: replayed pause stops Go at its recorded frame, after its speed change',
              last and frames(evs)[-1:] == last and not errors
              and any(e.get('ev') == 'animation.state' and e.get('speed') == 10 for e in evs),
              '%s vs %s %s' % (frames(evs)[-1:], last, errors))
        col(is_done, timeout=10 * SLOW)
    finally:
        stop_server(p, r, snd)


def check_ode_open():
    """W154: the shared open commits only the converted model and asks."""
    p, r, snd, col, _ = launch_server()
    try:
        initial, _ = col(is_done)
        original = last_state(initial)
        foreign = os.path.join(r, 'foreign.ode')
        converted = os.path.join(r, 'foreign.odex')

        def write_foreign(value):
            with open(foreign, 'w') as f:
                f.write("par and=%d\nx'=and-x\ninit x=0\n@ total=1,dt=.1\ndone\n" % value)

        def begin():
            snd(cmd='session.open_model', file='foreign.ode')
            _, leave = col(is_ask)
            snd(cmd='answer', id=leave['id'], key='d')
            return col(lambda e: e.get('ev') in ('ask', 'done'))

        write_foreign(1)
        _, rename = begin()
        check('ode open: reserved names ask string with the suggested default',
              rename and rename.get('kind') == 'string' and rename.get('value') == 'and_', str(rename))
        snd(cmd='answer', id=rename['id'], ok=False)
        col(is_done)
        snd(cmd='window.redraw')
        kept, _ = col(is_done)
        check('ode open: cancelling the name keeps the model and writes nothing',
              not os.path.exists(converted) and last_state(kept)['pars'] == original['pars'])

        _, rename = begin()
        snd(cmd='answer', id=rename['id'], value=rename['value'])
        opened, _ = col(is_done)
        check('ode open: saves and opens odex, with the manual link',
              os.path.exists(converted) and any(e.get('ev') == 'hello' and 'foreign.odex' in e.get('title', '') for e in opened)
              and any(e.get('help') == {'chapter': '02-ode-files', 'anchor': 'odex'} for e in opened), str(opened)[:300])
        with open(converted, 'rb') as f:
            before = f.read()
        write_foreign(2)

        for key in (None, 'n', 'y'):
            _, rename = begin()
            snd(cmd='answer', id=rename['id'], value=rename['value'])
            _, choice = col(is_ask)
            check('ode open: existing different text uses the overwrite ask (%s)' % key,
                  choice and choice.get('question') == 'File Exists! Overwrite?'
                  and choice.get('choices') == ['Replace', 'Open existing .odex'] and choice.get('keys') == 'yn', str(choice))
            snd(cmd='answer', id=choice['id'], **({'ok': False} if key is None else {'key': key}))
            col(is_done)
            with open(converted, 'rb') as f:
                after = f.read()
            check('ode open: %s leaves/writes the selected file' % ('Cancel' if key is None else key),
                  (after == before) if key != 'y' else (after != before))

        _, rename = begin()
        snd(cmd='answer', id=rename['id'], value=rename['value'])
        _, settled = col(lambda e: e.get('ev') in ('ask', 'done'))
        check('ode open: identical conversion opens without an overwrite ask', settled and settled.get('ev') == 'done')
        write_foreign(3)
        snd(cmd='session.reload_model')
        _, leave = col(is_ask)
        snd(cmd='answer', id=leave['id'], key='d')
        reloaded, _ = col(is_done)
        check('ode open: Reload uses odex after the foreign source changes',
              any(e.get('ev') == 'hello' and 'foreign.odex' in e.get('title', '') for e in reloaded)
              and any(e.get('ev') == 'session.state' and ['and_', 2] in e.get('pars', []) for e in reloaded))
        with open(converted, 'rb') as f:
            before = f.read()
        silent = subprocess.run([os.path.abspath(args.server), 'foreign.ode', '--silent'], cwd=r, input='and_\n',
                                capture_output=True, text=True, timeout=30 * SLOW)
        with open(converted, 'rb') as f:
            after = f.read()
        check('ode open: silent with no answer refuses different existing text, names both files and writes nothing',
              silent.returncode == 1 and 'foreign.ode' in silent.stderr and 'foreign.odex' in silent.stderr and before == after)
        os.remove(converted)
        silent = subprocess.run([os.path.abspath(args.server), 'foreign.ode', '--silent', '-y'], cwd=r, input='',
                                capture_output=True, text=True, timeout=30 * SLOW)
        check('ode open: silent -y takes suggestions and prints the saved path',
              silent.returncode == 0 and 'Converted foreign.ode and saved as foreign.odex' in silent.stderr and os.path.exists(converted))
        # A directory at the destination exercises a write failure on Windows
        # too, even for a user who can bypass Unix permission bits.
        with open(os.path.join(r, 'blocked.ode'), 'w') as f:
            f.write("x'=-x\ndone\n")
        os.mkdir(os.path.join(r, 'blocked.odex'))
        snd(cmd='session.open_model', file='blocked.ode')
        _, leave = col(is_ask)
        snd(cmd='answer', id=leave['id'], key='d')
        failed, _ = col(is_done)
        check('ode open: an unwritable destination is named, no model replacement',
              any(e.get('file') == 'blocked.odex' and e.get('error') for e in failed)
              and not any(e.get('ev') == 'hello' for e in failed)
              and last_state(failed)['pars'] == [['and_', 2]], str(failed[-5:])[:300])
        # At command-line startup the rename must be answerable before hello.
        p2, r2, snd2, col2, _ = launch_server(ode=foreign)
        try:
            _, rename = col2(is_ask)
            check('ode startup: reserved names ask string before hello',
                  rename and rename.get('kind') == 'string' and rename.get('value') == 'and_', str(rename))
            if rename:
                snd2(cmd='answer', id=rename['id'], value=rename['value'])
            startup, _ = col2(is_done)
            check('ode startup: accepting saves and opens the converted model',
                  os.path.isfile(os.path.join(r2, 'foreign.odex'))
                  and any(e.get('ev') == 'hello' and e.get('file') == 'foreign.odex' for e in startup)
                  and last_state(startup)['pars'] == [['and_', 3]], str(startup[-5:])[:300])
        finally:
            stop_server(p2, r2, snd2)
    finally:
        stop_server(p, r, snd)


check_ode_open()
check_quit()
check_recording()
check_player()
check_player_ani()

check_open_reload()
check_display_state()
check_autox_views()
check_plot_limits()
check_session_file()
check_save_session()
check_session_random()

send(cmd='session.quit')
evs, ask = collect(lambda e: e.get('ev') == 'ask')
if ask:
    send(cmd='answer', id=ask['id'], key='d')
try:
    proc.wait(timeout=5 * SLOW)
    check('File/Quit exits', True)
except subprocess.TimeoutExpired:
    proc.kill()
    check('File/Quit exits', False)

shutil.rmtree(run, ignore_errors=True)

def check_terminal_playback():
    """W144 review: outputs survive, and only the terminal authorizes replacement."""
    binary = os.path.abspath(args.server)
    with tempfile.TemporaryDirectory(prefix='xpprec-input') as source, \
            tempfile.TemporaryDirectory(prefix='xpprec-output') as destination:
        data = b'recorded output\n'
        lines = [{'cmd':'file', 'op':'put', 'name':'saved.dat', 'data':base64.b64encode(data).decode()},
                 {'cmd':'file', 'op':'put', 'name':'after.dat', 'data':'YWZ0ZXI='}]
        path = make_recording(binary, args.ode, lines, source)
        def play(answer='', automatic=False):
            return subprocess.run([binary, path, '--silent'] + (['--yes'] if automatic else []),
                cwd=destination, input=answer, capture_output=True, text=True, encoding='utf-8', timeout=30 * SLOW)
        saved = os.path.join(destination, 'saved.dat')
        after = os.path.join(destination, 'after.dat')
        result = play()
        check('W144: silent recording output survives in the launch folder with its recorded content',
              result.returncode == 0 and result.stdout == '' and open(saved, 'rb').read() == data
              and not os.path.exists(os.path.join(source, 'saved.dat')), result.stderr)
        os.remove(after)
        with open(saved, 'wb') as f: f.write(b'keep')
        result = play()
        check('W144: closed stdin refuses replacement once at the step and plays nothing after it',
              result.returncode == 1 and open(saved, 'rb').read() == b'keep' and not os.path.exists(after)
              and 'saved.dat exists. Replace it? [no] (60 s)' in result.stderr
              and 'saved.dat already exists; replace not confirmed (--yes replaces)' in result.stderr
              and result.stderr.count(path + ':') == 1, result.stderr)
        result = play('y\n')
        check('W144: a confirmation line on piped stdin replaces the output and resumes playback',
              result.returncode == 0 and open(saved, 'rb').read() == data and os.path.exists(after), result.stderr)
        with open(saved, 'wb') as f: f.write(b'keep again')
        result = play(automatic=True)
        check('W144: --yes replaces existing outputs without a terminal question',
              result.returncode == 0 and open(saved, 'rb').read() == data and '(60 s)' not in result.stderr
              and 'saved.dat exists. Replace it? -> yes (answered automatically)' in result.stderr, result.stderr)
        with open(path, encoding='utf-8') as f: template = f.read()
        for name in ['../escaped.par', 'sub/escaped.par', os.path.join(destination, 'escaped.par'), 'bad..par']:
            steps = [{'cmd':{'cmd': 'session.export_info', 'file':name}},
                     {'cmd':{'cmd':'file', 'op':'put', 'name':'after.dat', 'data':'YWZ0ZXI='}}]
            with open(path, 'w', encoding='utf-8', newline='\n') as f: f.write(recording_text(template, steps))
            if os.path.exists(after): os.remove(after)
            before = sorted(os.listdir(destination))
            result = play(automatic=True)
            check('W144: recorded path %r is refused at its step without writing anything' % name,
                  result.returncode == 1 and result.stderr.count(path + ':') == 1
                  and sorted(os.listdir(destination)) == before and open(saved, 'rb').read() == data, result.stderr)
        for form in [{'keys': ['i', 'g']}, {'cmd': {'cmd': 'run.initial'}, 'keys': ['Ctrl+R']}, {'cmd': {'cmd': 'run.initial'}, 'win': 'autox'}]:
            with open(path, 'w', encoding='utf-8', newline='\n') as f: f.write(recording_text(template, [form]))
            result = play(automatic=True)
            member = next(m for m in ('keys', 'win') if m in form)
            check('W536: a recorded step with %s is refused with its file, line and value' % member,
                  result.returncode == 1 and result.stderr.count(path + ':') >= 1 and '`%s`' % member in result.stderr
                  and 'a step is a command' in result.stderr, result.stderr)
        foreign = os.path.join(source, 'reserved.ode')
        with open(foreign, 'w') as f: f.write("par and=1\nx'=and\ndone\n")
        converted = foreign[:-4] + '.odex'
        result = subprocess.run([binary, '--convert', foreign], input='', capture_output=True,
                                text=True, encoding='utf-8', timeout=30 * SLOW)
        check('W144: --convert still refuses a reserved name when terminal input ends',
              result.returncode == 1 and not os.path.exists(converted), result.stderr)
        result = subprocess.run([binary, '--convert', foreign], input='and_\n', capture_output=True,
                                text=True, encoding='utf-8', timeout=30 * SLOW)
        check('W144: --convert uses the shared terminal question with piped input',
              result.returncode == 0 and os.path.exists(converted) and 'par and_ = 1' in open(converted).read()
              and '(60 s)' in result.stderr, result.stderr)
        model = os.path.join(source, 'other.odex')
        with open(args.ode, 'rb') as f: embedded = f.read().replace(b'  animation: \"ml.anix\",\n', b'')
        steps = [{'cmd':{'cmd': 'session.open_model', 'file': model}, 'answers':[{'key':'d'}]},
                 {'cmd':{'cmd':'file', 'op':'put', 'name':'next.dat', 'data':base64.b64encode(data).decode()}}]
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(recording_text(template, steps, [('other.odex', embedded), ('.xpprc', b'')]))
        result = play()
        check('W144: opening an embedded model keeps later outputs in the launch folder',
              result.returncode == 0 and os.path.exists(os.path.join(destination, 'next.dat'))
              and open(os.path.join(destination, 'next.dat'), 'rb').read() == data
              and not os.path.exists(model) and not os.path.exists(os.path.join(source, 'next.dat')), result.stderr)
        check("W288: a recording's recorded answer in --silent is printed with what it answers",
              "the recording's choice -> " in result.stderr and '(answered automatically)' in result.stderr, result.stderr)

check_terminal_playback()

def check_conversion_modes():
    """W288: a .ode's conversion in every mode that is not the page (check_ode_open
    is --server, web2check's files section the page): the answer comes from the
    terminal, from nobody (refused, naming the file) or from --yes (printed)."""
    binary = os.path.abspath(args.server)
    asked = '`and` is a reserved word in .odex; its new name'
    printed = asked + ' -> and_ (answered automatically)'
    replaced = 'foreign.odex exists; replace it -> yes (answered automatically)'
    differs = 'File Exists! Overwrite? -> Replace (answered automatically)'
    with tempfile.TemporaryDirectory(prefix='xppconvert') as d:
        ode = os.path.join(d, 'foreign.ode')
        odex = os.path.join(d, 'foreign.odex')
        with open(ode, 'w') as f: f.write("par and=1\nx'=and\ninit x=0\n@ total=1,dt=.1\ndone\n")
        def run(flags, answer=''):
            return subprocess.run([binary, *flags], cwd=d, input=answer, capture_output=True, text=True,
                                  encoding='utf-8', timeout=30 * SLOW)
        def forget():
            for n in ('foreign.odex', 'output.dat'):
                if os.path.exists(os.path.join(d, n)): os.remove(os.path.join(d, n))
        result = run(['foreign.ode', '--silent'], 'my_and\n')
        check('W288: --silent asks the conversion question on the terminal; the answer is used',
              result.returncode == 0 and asked in result.stderr and '(60 s)' in result.stderr
              and 'par my_and = 1' in open(odex).read(), result.stderr)
        forget()
        result = run(['foreign.ode', '--silent'])
        check('W288: --silent with no answer refuses, names the file and the name, writes nothing',
              result.returncode == 1 and 'foreign.ode' in result.stderr and 'and' in result.stderr
              and not os.path.exists(odex), result.stderr)
        result = run(['foreign.ode', '--silent', '--yes'])
        check('W288: --silent --yes takes the suggestion and prints question and answer',
              result.returncode == 0 and printed in result.stderr and 'par and_ = 1' in open(odex).read()
              and '(60 s)' not in result.stderr, result.stderr)
        with open(odex, 'a') as f: f.write('# changed\n')
        result = run(['foreign.ode', '--silent', '-y'])
        check('W288: --silent -y replacing a different .odex prints the replacement',
              result.returncode == 0 and differs in result.stderr and '# changed' not in open(odex).read(), result.stderr)
        forget()
        result = run(['--convert', 'foreign.ode'], 'my_and\n')
        check('W288: --convert asks on the terminal and uses the answer',
              result.returncode == 0 and asked in result.stderr and 'par my_and = 1' in open(odex).read(), result.stderr)
        result = run(['--convert', 'foreign.ode', '--yes'])
        check('W288: --convert --yes prints the suggestion taken and the replacement of the existing file',
              result.returncode == 0 and printed in result.stderr and replaced in result.stderr
              and 'par and_ = 1' in open(odex).read(), result.stderr)
        forget()
        result = run(['--convert', 'foreign.ode'])
        check('W288: --convert with no answer refuses and writes nothing',
              result.returncode == 1 and not os.path.exists(odex), result.stderr)

check_conversion_modes()

def check_question_policy():
    """W304 (#363): compare persisted data across the five answering policies.
    --check validates only; recording playback and --convert's write never run there.
    Interactive playback writes its private scratch, so cannot ask about a launch-folder output.
    """
    binary = os.path.abspath(args.server)
    modes = ('server', 'stdin', 'yes', 'eof', 'check', 'server yes')
    before_checks = check.checks
    with tempfile.TemporaryDirectory(prefix='xppquestions') as temp:
        root = os.path.realpath(temp)
        for case in ('name', 'conversion replacement', 'outside path', 'recording replacement'):
            for mode in modes:
                folder = os.path.join(root, case.replace(' ', '_') + '_' + mode)
                os.makedirs(folder)
                env = {'XPP_CONFIG_DIR': os.path.join(folder, 'config')}
                model = os.path.join(folder, 'model.ode')
                converted = model[:-4] + '.odex'
                text = "par %s=1\nx'=%s-x\ninit x=0\n@ total=1,dt=.1\ndone\n" % (('and', 'and') if case == 'name' else ('a', 'a'))
                with open(model, 'w') as f: f.write(text)
                keep = b"par a = 7\nx' = a-x\n"
                if case == 'conversion replacement':
                    with open(converted, 'wb') as f: f.write(keep)
                target = model
                if case == 'outside path':
                    table = os.path.join(root, 'outside.tab').replace(os.sep, '/')
                    with open(table, 'w') as f: f.write('5\n0\n4\n0\n1\n4\n9\n16\n')
                    target = os.path.join(folder, 'model.odex')
                    with open(target, 'w') as f: f.write(versioned('table w "' + table + '"\n' + "x'=w(1)-x\noptions { integration: { total_time: 1 } }\n"))
                saved = os.path.join(folder, 'saved.dat')
                if case == 'recording replacement':
                    os.remove(model)  # Recordings accept native model text only; do not embed the foreign fixture.
                    target = make_recording(binary, args.ode,
                        [{'cmd':'file', 'op':'put', 'name':'saved.dat', 'data':base64.b64encode(b'new').decode()}], folder)
                    with open(saved, 'wb') as f: f.write(b'keep')
                if mode in ('server', 'server yes'):
                    server = Server(binary, target, run=folder, env=env, extra_args=['--yes'] if mode == 'server yes' else [])
                    try:
                        events, event = server.collect(lambda e: e.get('ev') in ('ask', 'done'))
                        expected_kind = 'string' if case == 'name' else 'choice'
                        valid_ask = bool(event) and ((event.get('ev') == 'done') if mode == 'server yes' or case == 'recording replacement' else (event.get('ev') == 'ask' and event.get('kind') == expected_kind))
                        if case != 'recording replacement' and mode == 'server' and valid_ask:
                            server.send(cmd='answer', id=event['id'], **({'value':'and_'} if case == 'name' else {'key':'o' if case == 'outside path' else 'y'}))
                            later, _ = server.collect(is_done)
                            events += later
                        if case == 'recording replacement':
                            server.send(cmd='recording.play')
                            _, finished = server.collect(lambda e: e.get('ev') == 'session.state' and e.get('player', {}).get('step') == 1)
                            valid_ask = bool(finished) and file_bytes(server, 'saved.dat') == b'new'
                        ok = valid_ask and (open(saved, 'rb').read() == b'keep' if case == 'recording replacement' else any(e.get('ev') == 'session.state' for e in events))
                        detail = str(events)[-500:]
                    finally:
                        server.close()
                    if mode == 'server yes' and case != 'recording replacement':
                        ok = ok and '(answered automatically)' in ''.join(server.log) and not any(e.get('ev') == 'ask' for e in events)
                else:
                    flags = ['--check'] if mode == 'check' else ['--silent'] + (['--yes'] if mode == 'yes' else [])
                    answer = ('and_\n' if case == 'name' else 'o\n' if case == 'outside path' else 'y\n') if mode in ('stdin', 'check') else ''
                    result = subprocess.run([binary, target, *flags], cwd=folder, env=dict(os.environ, **env), input=answer,
                                            capture_output=True, text=True, encoding='utf-8', timeout=90 * SLOW)
                    # --check takes a reserved name's suggestion and warns (docs/odex.md "Checking a .ode")
                    expected = 0 if mode in ('stdin', 'yes') or (mode == 'check' and case == 'conversion replacement') else 1 if mode == 'check' and case == 'name' else 2 if mode == 'check' else 1
                    ok = result.returncode == expected
                    if mode == 'check':
                        ok = ok and '(60 s)' not in result.stderr and '(answered automatically)' not in result.stderr and not os.path.exists(os.path.join(folder, 'output.dat'))
                        if case != 'recording replacement':
                            diagnostic = json.loads(result.stdout)
                            ok = ok and isinstance(diagnostic.get('diagnostics'), list)
                        if case == 'name':
                            ok = ok and not os.path.exists(converted) and any(
                                d['id'] == 'reserved-word' and 'and is and_' in d['message'] for d in diagnostic['diagnostics'])
                    elif mode == 'yes':
                        ok = ok and '(answered automatically)' in result.stderr and '(60 s)' not in result.stderr
                    else:
                        ok = ok and '(60 s)' in result.stderr
                    detail = result.stderr + result.stdout[:500]
                if case == 'name' and mode in ('server', 'server yes', 'stdin', 'yes'):
                    ok = ok and 'par and_ = 1' in open(converted).read()
                if case == 'conversion replacement':
                    changed = open(converted, 'rb').read() != keep
                    ok = ok and changed == (mode in ('server', 'server yes', 'stdin', 'yes'))
                if case == 'recording replacement':
                    ok = ok and open(saved, 'rb').read() == (b'new' if mode in ('stdin', 'yes') else b'keep')
                if case == 'outside path':
                    prefs = os.path.join(env['XPP_CONFIG_DIR'], 'state.json')
                    ok = ok and (not os.path.exists(prefs) or table not in open(prefs, encoding='utf-8').read().replace('\\', '/'))
                check('W304: %s / %s' % (case, mode), ok, detail)
        # The converter's write-only replacement has terminal policies; there is no server command for it.
        for mode, flags, answer in [('stdin', [], 'y\n'), ('yes', ['--yes'], ''), ('eof', [], '')]:
            model = os.path.join(root, 'convert.ode')
            converted = model[:-4] + '.odex'
            with open(model, 'w') as f: f.write("x'=-x\ndone\n")
            with open(converted, 'wb') as f: f.write(b'keep')
            result = subprocess.run([binary, '--convert', model, *flags], input=answer, capture_output=True,
                                    text=True, encoding='utf-8', timeout=90 * SLOW)
            check('W304: converter replacement / ' + mode,
                  result.returncode == (1 if mode == 'eof' else 0) and (open(converted, 'rb').read() != b'keep') == (mode != 'eof')
                  and ('(answered automatically)' in result.stderr if mode == 'yes' else '(60 s)' in result.stderr), result.stderr)
    print('W304 question matrix: %d checks (4 questions x 5 modes + 4 server --yes + 3 converter replacements)' % (check.checks - before_checks))

check_question_policy()

def keymap_file_text(keymap_file):
    """W790: a keymap file of the old form, as the keymap group of a settings.json: the object keeps its lines (line 1 opens it)"""
    head = '{"version": 4,'
    assert keymap_file.startswith(head), keymap_file[:40]
    body = keymap_file[len(head):].rstrip()
    assert body.endswith('}')
    return '{"version": 4, "keymap": {' + body[:-1] + '}}\n'

def check_keymap():
    """W211, docs/protocol.md "Keymap": the keymap is the keymap group of settings.json in the config folder; hello carries its
    effective keys; `keymap` get / set / reset read, replace (checked whole, then written) and remove it;
    a bad file is an error with its place and the defaults shown as marked, never applied in part; a
    second server reads what the first wrote."""
    folder = os.path.join(CONFIG_ROOT, 'nested', 'xppautX')     # the first start or save makes it
    path = os.path.join(folder, 'settings.json')
    env = {'XPP_CONFIG_DIR': folder}
    same = lambda a, b: os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    keymap_events = lambda evs: [e for e in evs if e.get('ev') == 'keymap.changed']
    errors = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
    by_id = lambda km: {c['id']: c for c in km['commands']}
    p, r, snd, col, _ = launch_server(extra_env=env)
    try:
        evs, _ = col(is_done)
        km = next(e for e in evs if e.get('ev') == 'hello')['keymap']
        cmds = by_id(km)
        check("W211: hello gives the default keymap when there is no file: ok, preset default, nothing pinned, the table's keys, all source default",
              km['ok'] is True and 'preset' not in km and km['pinned'] == [] and same(km['path'], path)
              and cmds['session.open_model']['keys'] == ['Ctrl+O'] and cmds['run.initial']['keys'] == ['Ctrl+R']
              and all(c['source'] == 'default' for c in cmds.values()) and 'file' not in cmds, str(km)[:300])
        check('W211: hello gives the reserved keys and the limits the editor keeps to',
              'Ctrl+W' in km['reserved'] and 'F12' in km['reserved'] and km['limits'] == {'keys': 8, 'key_bytes': 64},
              str(km['limits']))
        # W232: the start made the folder for state.json (the model it was started with); reading the keymap made no file
        check('W211: reading the keymap makes no settings.json', not os.path.exists(path))
        snd(cmd='keymap.get')
        evs, _ = col(is_done)
        check('W211: get answers a keymap event with the same effective keymap, then state and done',
              [e.get('op') for e in keymap_events(evs)] == ['get'] and keymap_events(evs)[0]['keymap'] == km
              and not errors(evs), str(evs)[-300:])

        good = {**P('session.reload_model', 'calculator.evaluate'),
                'bindings': {'session.reload_model': ['Ctrl+B', 'Ctrl+K'], 'session.save': [], 'run.continue': ['Alt+I']}}
        snd(cmd='keymap.set', **good)
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        cmds = by_id(ev[0]['keymap']) if ev else {}
        check('W211: set checks the map, makes the folder, writes the file and answers the effective keymap',
              len(ev) == 1 and ev[0]['op'] == 'set' and ev[0]['keymap']['ok'] is True and not errors(evs)
              and 'preset' not in ev[0]['keymap'] and ev[0]['keymap']['pinned'] == PINS('session.reload_model', 'calculator.evaluate')
              and cmds['session.reload_model'] == {'id': 'session.reload_model', 'keys': ['Ctrl+B', 'Ctrl+K'], 'source': 'user'}
              and cmds['session.save'] == {'id': 'session.save', 'keys': [], 'source': 'user'}
              and cmds['session.open_model']['source'] == 'default' and os.path.isfile(path), str(evs)[-300:])
        written = open(path, 'rb').read()
        check('W211: the file holds only the differences, one binding to a line, and no other file is left beside it but state.json',
              b'"bindings": {\n      "run.continue": ["Alt+I"],\n      "session.reload_model": ["Ctrl+B", "Ctrl+K"]' in written and b'session.open_model' not in written
              and sorted(os.listdir(folder)) == ['settings.json', 'state.json'], repr(written[:200]))

        for what, bad, line, value in [
                ('a reserved key', {'bindings': {'session.reload_model': ['Ctrl+W']}}, 1, 'Ctrl+W'),
                ('a key two commands would share', {'bindings': {'calculator.evaluate': ['Ctrl+O']}}, 1, 'session.open_model'),
                ('a sequence of keys', {'bindings': {'calculator.evaluate': ['F S']}}, 1, 'F S'),
                ('an unknown command', P('nosuch'), 1, 'nosuch'),
                ('a removed command pinned', P('retired_help'), 1, 'retired_help'),
                ('a removed command bound', {'bindings': {'tutorial': ['Ctrl+T']}}, 1, 'tutorial'),
                ('a command that cannot be pinned', P('quit'), 1, 'quit'),
                ('a malformed key', {'bindings': {'session.reload_model': ['ctrl+r']}}, 1, 'ctrl+r'),
                ]:
            snd(cmd='keymap.set', **bad)
            evs, _ = col(is_done)
            err = errors(evs)
            check('W211: set refuses %s at its place with its value, and neither answers nor writes' % what,
                  len(err) == 1 and err[0]['file'] == 'the keymap sent' and err[0]['line'] >= 1 and value in err[0]['error']
                  and not keymap_events(evs) and open(path, 'rb').read() == written, str(evs)[-300:])
        snd(cmd='keymap.set', color=1)
        evs, _ = col(is_done)
        check('W211: set refuses a setting the keymap does not have, shown once', len(errors(evs)) == 1 and 'color' in errors(evs)[0]['error'] and not keymap_events(evs), str(evs)[-200:])
        snd(cmd='keymap.set', bindings=[1])
        evs, _ = col(is_done)
        check('W211: set needs an object of bindings, shown once', len(errors(evs)) == 1 and not keymap_events(evs), str(evs)[-200:])
        snd(cmd='keymap.frob')
        evs, _ = col(is_done)
        check('W211: an unknown op is an error', len(errors(evs)) == 1 and not keymap_events(evs), str(evs)[-200:])
    finally:
        stop_server(p, r, snd)

    # a second server (the browser beside the window) reads what the first wrote
    p, r, snd, col, _ = launch_server(extra_env=env)
    try:
        evs, _ = col(is_done)
        km = next(e for e in evs if e.get('ev') == 'hello')['keymap']
        check('W211: another server reads the same file: window and browser never disagree',
              km['ok'] is True and by_id(km)['session.reload_model']['keys'] == ['Ctrl+B', 'Ctrl+K'] and km['pinned'] == PINS('session.reload_model', 'calculator.evaluate'), str(km)[:200])

        # a bad file, written by hand: shown as an error at its line, the defaults marked, nothing applied
        with open(path, 'w', newline='\n') as f:
            f.write(keymap_file_text('{"version": 4,\n  "pinned": [{"name": "A", "steps": ["session.reload_model"]}],\n  "bindings": {"session.reload_model": ["Ctrl+Q"]}\n}\n'))
        snd(cmd='keymap.get')
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        km = ev[0]['keymap'] if ev else {}
        check('W211: a bad file is an error with its file, line and value; the keymap is the defaults, marked, nothing applied; no message event',
              len(ev) == 1 and km.get('ok') is False and same(km['file'], path) and km['line'] == 3 and 'Ctrl+Q' in km['error']
              and 'Ctrl+Q' in km['source'] and km['pinned'] == [] and 'preset' not in km
              and by_id(km)['session.reload_model']['keys'] == [] and not errors(evs), str(evs)[-400:])
        for what, text, line, value in [('a preset', '{"version": 4,\n  "preset": "xppaut"\n}\n', 2, 'preset'),
                                        ('a chord', '{"version": 4,\n  "bindings": {\n    "calculator.evaluate": ["F S"]\n  }\n}\n', 3, 'F S')]:
            with open(path, 'w', newline='\n') as f:
                f.write(keymap_file_text(text))
            snd(cmd='keymap.get')
            evs, _ = col(is_done)
            ev = keymap_events(evs)
            km = ev[0]['keymap'] if ev else {}
            check('W536: a file with %s is refused with its file, line and value, nothing applied' % what,
                  len(ev) == 1 and km.get('ok') is False and same(km['file'], path) and km['line'] == line and value in km['error']
                  and by_id(km)['calculator.evaluate']['keys'] == [], str(evs)[-400:])
        snd(cmd='keymap.set', **P('calculator.evaluate'))
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        check('W790: set refuses to replace a bad settings.json: the error names the file, nothing is written', len(ev) == 0 and len(errors(evs)) == 1 and same(errors(evs)[0]['file'], path), str(evs)[-300:])
        with open(path, 'w', newline='\n') as f:
            f.write(keymap_file_text('{"version": 4,\n  "pinned": [{"name": "A", "steps": ["calculator.evaluate"]}]}\n'))
        snd(cmd='keymap.set', **P('calculator.evaluate'))
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        check('W211: set replaces the keymap of a good file, the rest left as it is', len(ev) == 1 and ev[0]['keymap']['ok'] is True
              and ev[0]['keymap']['pinned'] == PINS('calculator.evaluate'), str(evs)[-300:])

        # W772: a binding and a pin name a command with its arguments, written as the text command; the page gets what runs it
        value = 'model.export --language python'
        snd(cmd='keymap.set', bindings={value: ['Ctrl+E']}, **P(value))
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        km = ev[0]['keymap'] if ev else {}
        check('W772: set takes a command with arguments, bound and pinned by its value, and answers what runs it',
              len(ev) == 1 and km.get('ok') is True and km['pinned'] == PINS(value) and by_id(km)[value]['keys'] == ['Ctrl+E'] and by_id(km)[value]['source'] == 'user'
              and km['values'] == [{'value': value, 'run': {'cmd': 'model.export', 'language': 'python'}}] and not errors(evs), str(evs)[-300:])
        before = open(path, 'rb').read()
        for what, bad, text in [('a value no choice has', {'bindings': {'model.export --language nosuch': ['Ctrl+E']}}, 'nosuch'),
                                ('an argument the command lacks', P('model.export --nosuch python'), 'nosuch'),
                                ('another spelling', {'bindings': {'model.export  --language python': ['Ctrl+E']}}, 'write the value as')]:
            snd(cmd='keymap.set', **bad)
            evs, _ = col(is_done)
            err = errors(evs)
            check('W772: set refuses %s with the value, and writes nothing' % what,
                  len(err) == 1 and text in err[0]['error'] and err[0]['file'] == 'the keymap sent' and not keymap_events(evs) and open(path, 'rb').read() == before, str(evs)[-300:])

        # W775: a pin is a name and its steps, each a command value; keymap.check_step reads a step as the one reader does, writing nothing
        steps = ['run.initial', 'plot.export --format pdf', 'plot.export --format svg --file "fig1.svg"']
        snd(cmd='keymap.set', pinned=['Figures'], steps={'Figures': steps})
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        km = ev[0]['keymap'] if ev else {}
        check('W775: set takes a pin of several steps, and answers it with its steps in order',
              len(ev) == 1 and km.get('ok') is True and km['pinned'] == [{'name': 'Figures', 'steps': steps}] and not errors(evs), str(evs)[-300:])
        check('W775: the command each step runs is given for a step with arguments (a file the step names is kept)',
              {'value': steps[2], 'run': {'cmd': 'plot.export', 'format': 'svg', 'file': 'fig1.svg'}} in km['values']
              and {'value': steps[1], 'run': {'cmd': 'plot.export', 'format': 'pdf', 'file_picker': True}} in km['values'], str(km['values']))
        snd(cmd='keymap.get')
        evs, _ = col(is_done)
        done = next(e for e in evs if e.get('ev') == 'done')
        check('W775: get answers the pins as names in order and steps by name', done['result']['pinned'] == ['Figures'] and done['result']['steps'] == {'Figures': steps}, str(done))
        snd(cmd='keymap.set', steps={'Figures': steps[:1], 'Other': steps[1:2]})
        evs, _ = col(is_done)
        km = keymap_events(evs)[0]['keymap']
        check('W775: set with steps changes those pins: the steps of one given, a pin only steps has added at the end',
              km['pinned'] == [{'name': 'Figures', 'steps': steps[:1]}, {'name': 'Other', 'steps': steps[1:2]}], str(km['pinned']))
        before = open(path, 'rb').read()
        for what, bad, text in [('a pin with no steps', dict(pinned=['None']), 'no steps'),
                                ('a pin twice', dict(pinned=['Figures', 'Figures']), 'twice'),
                                ('an empty name', dict(pinned=['']), 'name'),
                                ('a step that is no command', dict(steps={'Figures': ['run.initial', 'nosuch']}), 'nosuch'),
                                ('a step with a bad argument', dict(steps={'Figures': ['data.export --format cvs']}), 'cvs'),
                                ('a step of another spelling', dict(steps={'Figures': ['plot.export  --format pdf']}), 'write the value as'),
                                ('too many steps', dict(steps={'Figures': ['run.initial'] * 9}), 'more than 8')]:
            snd(cmd='keymap.set', **bad)
            evs, _ = col(is_done)
            err = errors(evs)
            # a list too long is the command's own check, placed at the command
            check('W775: set refuses %s with its value, and writes nothing' % what,
                  len(err) == 1 and text in err[0]['error'] and err[0]['file'] in ('the keymap sent', 'command') and not keymap_events(evs) and open(path, 'rb').read() == before, str(evs)[-300:])
        for step, run, text in [('plot.export --format pdf', {'cmd': 'plot.export', 'format': 'pdf', 'file_picker': True}, None),
                                ('plot.export --format svg --file "a.svg"', {'cmd': 'plot.export', 'format': 'svg', 'file': 'a.svg'}, None),
                                ('run.initial', {'cmd': 'run.initial'}, None),
                                ('data.export --format cvs', None, 'cvs'), ('nosuch', None, 'nosuch'), ('plot.export  --format pdf', None, 'write the value as')]:
            snd(cmd='keymap.check_step', step=step)
            evs, _ = col(is_done)
            done = next(e for e in evs if e.get('ev') == 'done')
            check('W775: check_step reads %r %s' % (step, 'as the command it runs' if run else 'and refuses it with the reason'),
                  (done['status'] == 'ok' and done['result'] == {'run': run}) if run else (done['status'] == 'error' and text in done['error']), str(done))
        check('W775: check_step writes nothing', open(path, 'rb').read() == before)

        # W775: a pin of several steps is bound like a command, by pin "Name" in the one binding table
        pid = 'pin "Figures"'
        snd(cmd='keymap.set', pinned=['Figures'], steps={'Figures': steps}, bindings={pid: ['Ctrl+Shift+F']})
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        km = ev[0]['keymap'] if ev else {}
        check('W775: a pin of several steps takes keys by its id pin "Name", answered with the commands',
              len(ev) == 1 and km.get('ok') is True and by_id(km).get(pid) == {'id': pid, 'keys': ['Ctrl+Shift+F'], 'source': 'user'} and not errors(evs), str(evs)[-300:])
        before = open(path, 'rb').read()
        for what, bad, text in [('a key another command has', dict(bindings={pid: ['Ctrl+O']}), 'session.open_model'),
                                ('the keys of a pin that is not there', dict(bindings={'pin "Nope"': ['Ctrl+K']}), 'no pin has that name'),
                                ('a pin removed while its keys stay', dict(pinned=[]), 'no pin has that name'),
                                ('a pin cut to one step while its keys stay', dict(steps={'Figures': steps[:1]}), 'one step')]:
            snd(cmd='keymap.set', **bad)
            evs, _ = col(is_done)
            err = errors(evs)
            check('W775: set refuses %s, naming it, and writes nothing' % what,
                  len(err) == 1 and text in err[0]['error'] and not keymap_events(evs) and open(path, 'rb').read() == before, str(evs)[-300:])
        snd(cmd='keymap.set', pinned=[], bindings={})
        evs, _ = col(is_done)

        # a file too large is refused as it is read
        with open(path, 'w') as f:
            f.write(' ' * 300000 + '{}')
        snd(cmd='keymap.get')
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        check('W211: a file over the limit is an error naming the file', len(ev) == 1 and ev[0]['keymap']['ok'] is False
              and same(ev[0]['keymap']['file'], path), str(evs)[-300:])

        # each check from its own clean file: the oversized one is replaced by a small one with a pin and another setting
        with open(path, 'w') as f:
            f.write('{"version": 4, "page": {"theme": "dark"}, "keymap": {"pinned": [{"name": "A", "steps": ["session.reload_model"]}]}}\n')
        snd(cmd='keymap.reset')
        evs, _ = col(is_done)
        ev = keymap_events(evs)
        check('W211: reset clears the differences and answers the defaults; the file stays with its other settings',
              len(ev) == 1 and ev[0]['op'] == 'reset' and ev[0]['keymap']['ok'] is True and ev[0]['keymap']['pinned'] == []
              and os.path.exists(path) and '"pinned": []' in open(path, encoding='utf-8').read()
              and '"theme": "dark"' in open(path, encoding='utf-8').read(), str(evs)[-300:])
        os.remove(path)
        snd(cmd='keymap.reset')
        evs, _ = col(is_done)
        check('W211: reset with no file is fine', len(keymap_events(evs)) == 1 and not errors(evs), str(evs)[-200:])
    finally:
        stop_server(p, r, snd)

def check_settings():
    """W790, Discussion #873: settings.json is the user's settings in the config folder. hello carries its page group (theme,
    dock, folds) and an error when the file is bad; `settings.configure` sets one value, the value as JSON text, checked and written
    whole: a refused value names itself and writes nothing, the file's comments and layout stay, and another server reads it."""
    folder = os.path.join(CONFIG_ROOT, 'settings', 'xppautX')
    path = os.path.join(folder, 'settings.json')
    env = {'XPP_CONFIG_DIR': folder}
    errors = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
    hello_settings = lambda evs: next(e for e in evs if e.get('ev') == 'hello')['settings']
    p, r, snd, col, _ = launch_server(extra_env=env)
    try:
        evs, _ = col(is_done)
        st = hello_settings(evs)
        check('W790: hello carries the settings: ok, the path of settings.json, the page defaults',
              st['ok'] is True and st['path'].endswith('settings.json') and st['page'] == {'theme': 'system', 'dock_hidden': False, 'dock_width': None, 'folds': []},
              str(st)[:300])
        snd(cmd='settings.configure', group='page', values={'theme': '"dark"'})
        evs, _ = col(is_done)
        check('W790: settings.configure writes one value into settings.json, no error', not errors(evs) and os.path.isfile(path)
              and b'"theme": "dark"' in open(path, 'rb').read(), str(evs)[-300:])
        before = open(path, 'rb').read()
        for what, group, key, value, text in [('a theme no choice has', 'page', 'theme', '"blue"', 'none of system, light or dark'),
                                              ('a dock width outside the limits', 'page', 'dock_width', '100', 'dock_width is 288 to 800'),
                                              ('a value of the wrong kind', 'updates', 'check_for_updates', '"yes"', 'true or false'),
                                              ('the keymap, which has its own commands', 'keymap', 'pinned', '[]', 'keymap commands'),
                                              ('a setting that does not exist', 'page', 'nosuch', '1', 'unknown setting')]:
            snd(cmd='settings.configure', group=group, values={key: value})
            evs, _ = col(is_done)
            err = errors(evs)
            check('W790: settings.configure refuses %s with the value, and writes nothing' % what,
                  len(err) == 1 and text in err[0]['error'] and open(path, 'rb').read() == before, str(evs)[-300:])
        snd(cmd='settings.configure', group='page', values={'dock_width': '300'})
        evs, _ = col(is_done)
        snd(cmd='settings.configure', group='page', values={'folds': '["par", "values"]'})
        evs, _ = col(is_done)
        check('W790: settings.configure takes a number and a list of section ids', not errors(evs) and b'"folds": ["par", "values"]' in open(path, 'rb').read()
              and b'"dock_width": 300' in open(path, 'rb').read(), str(evs)[-300:])
    finally:
        stop_server(p, r, snd)

    # another server reads what the first wrote; the file's comments and layout are kept by a change
    p, r, snd, col, _ = launch_server(extra_env=env)
    try:
        evs, _ = col(is_done)
        st = hello_settings(evs)
        check('W790: another server reads the same settings.json: the theme, the dock width and the folds it wrote',
              st['ok'] is True and st['page']['theme'] == 'dark' and st['page']['dock_width'] == 300 and st['page']['folds'] == ['par', 'values'], str(st)[:300])
    finally:
        stop_server(p, r, snd)
    commented = ('{\n  // the user\'s settings, kept as written\n  "version": 4,\n  "general": {"threads": 2}, // threads\n'
                 '  "page": {"theme": "light"} /* the theme */,\n  /* last */ "updates": {"check_for_updates": false}\n}\n')
    with open(path, 'w', newline='\n') as f:
        f.write(commented)
    p, r, snd, col, _ = launch_server(extra_env=env)
    try:
        evs, _ = col(is_done)
        check('W790: a settings.json with comments is read: the theme light', hello_settings(evs)['page']['theme'] == 'light', str(evs)[-200:])
        snd(cmd='settings.configure', group='page', values={'folds': '["a"]'})
        evs, _ = col(is_done)
        kept = open(path, encoding='utf-8', newline='').read()
        check('W790: a change keeps every comment and byte, a new key goes on its own line after the last one of its group, indented four spaces',
              not errors(evs) and kept == commented.replace('"page": {"theme": "light"}', '"page": {"theme": "light",\n    "folds": ["a"]}'), repr(kept)[:300])
    finally:
        stop_server(p, r, snd)
    # a keymap write keeps the comments too: the group is made at the end, its members indented like every group's, nested ones one step more
    keymap_commented = '{\n  // top\n  "version": 4, /* v */\n  "page": {"theme": "light"}\n  /* end */\n}\n'
    with open(path, 'w', newline='\n') as f:
        f.write(keymap_commented)
    p, r, snd, col, _ = launch_server(extra_env=env)
    try:
        col(is_done)
        snd(cmd='keymap.set', bindings={'run.continue': ['Alt+I']}, pinned=[])
        evs, _ = col(is_done)
        kept = open(path, encoding='utf-8', newline='').read()
        check('W790: a keymap write keeps every comment and byte, the group and its bindings indented like the other groups',
              not errors(evs) and kept == keymap_commented.replace('"theme": "light"}', '"theme": "light"},\n  "keymap": {\n    "bindings": {\n      "run.continue": ["Alt+I"]\n    },\n    "pinned": []\n  }'), repr(kept)[:400])
    finally:
        stop_server(p, r, snd)
    with open(path, 'w', newline='\n') as f:
        f.write('{"version": 4,\n  "page": {"theme": "blue"}\n}\n')
    p, r, snd, col, _ = launch_server(extra_env=env)
    try:
        evs, _ = col(is_done)
        st = hello_settings(evs)
        check('W790: a bad settings.json is an error at its file and line, the page defaults shown, and never overwritten',
              st['ok'] is False and st['line'] == 2 and 'blue' in st['error'] and st['page']['theme'] == 'system', str(st)[:300])
        snd(cmd='settings.configure', group='page', values={'theme': '"light"'})
        evs, _ = col(is_done)
        check('W790: settings.configure refuses to write over a bad settings.json', len(errors(evs)) == 1 and '"theme": "blue"' in open(path).read(), str(evs)[-200:])
    finally:
        stop_server(p, r, snd)


check_keymap()
check_settings()

def check_model_folder():
    """W791: a model's folder may hold `.xppautx`: its settings.json goes on top of the user's, key by key (never the update check), the log
    is xppautx.log in it when `general.log_to_file` is on, autoX's scratch is its tmp, emptied at exit, with a dead run's folder removed at
    the next start; it holds no .gitignore (W951). A bad file is refused with its file and line and nothing of it used; a read-only
    folder is an error naming it."""
    config = os.path.join(CONFIG_ROOT, 'model-folder', 'xppautX')
    os.makedirs(config, exist_ok=True)
    user = os.path.join(config, 'settings.json')
    env = {'XPP_CONFIG_DIR': config}
    errors = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
    hello_settings = lambda evs: next(e for e in evs if e.get('ev') == 'hello')['settings']

    def folder_file(text):
        def prepare(run):
            os.makedirs(os.path.join(run, '.xppautx'))
            with open(os.path.join(run, '.xppautx', 'settings.json'), 'w', newline='\n') as f:
                f.write(text)
        return prepare

    def quit_and_wait(p, snd):
        snd(cmd='session.quit', save=False)
        try:
            p.wait(timeout=10 * SLOW)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()

    with open(user, 'w', newline='\n') as f:
        f.write('{"version": 4, "page": {"theme": "light", "dock_width": 500}, "updates": {"check_for_updates": false}}\n')
    # the folder's keys on top of the user's, the rest the user's
    p, r, snd, col, _ = launch_server(extra_env=env, prepare=folder_file('{"version": 4, "page": {"theme": "dark"}}\n'))
    try:
        evs, _ = col(is_done)
        st = hello_settings(evs)
        check('W791: a folder\'s settings.json overrides the user\'s key by key: its theme, the user\'s dock width',
              st['ok'] is True and st['page']['theme'] == 'dark' and st['page']['dock_width'] == 500, str(st)[:300])
        snd(cmd='settings.get')
        evs, _ = col(is_done)
        check('W791: nothing made a .xppautx tmp or log for a model that needs none', not os.path.exists(os.path.join(r, '.xppautx', 'tmp'))
              and not os.path.exists(os.path.join(r, '.xppautx', 'xppautx.log')), str(os.listdir(os.path.join(r, '.xppautx'))))
    finally:
        stop_server(p, r, snd)
    # refused: a bad value, the update check, the old log_file: the load fails (no model opens) with the file and line, none of it used
    for what, text, word in [('a bad value', '{"version": 4,\n"page": {"theme": "blue"}}\n', 'blue'),
                             ('the update check', '{"version": 4,\n"updates": {"check_for_updates": true}}\n', 'update check'),
                             ('the old log_file', '{"version": 4,\n"general": {"log_file": "/tmp/x.log"}}\n', 'log_file')]:
        lines = []
        p, r, snd, col, _ = launch_server(extra_env=env, prepare=folder_file(text), log=lines)
        try:
            p.wait(timeout=30 * SLOW)
            wait_until(lambda: any('settings.json:2' in l.replace(os.sep, '/') for l in lines))  # the stderr reader's lines arrive after the exit
            joined = '\n'.join(lines).replace(os.sep, '/')
            check('W791: a folder file with %s fails the load at its file and line, none of it used' % what,
                  p.returncode != 0 and '.xppautx/settings.json:2' in joined and word in joined, str(p.returncode) + joined[:300])
        finally:
            shutil.rmtree(r, ignore_errors=True)
    # the log is the folder's xppautx.log, and the folder the log made holds no .gitignore
    with open(user, 'w', newline='\n') as f:
        f.write('{"version": 4, "general": {"log_level": "info", "log_to_file": true}}\n')
    log_lines = []
    p, r, snd, col, _ = launch_server(extra_env=env, log=log_lines)
    try:
        col(is_done)
    finally:
        quit_and_wait(p, snd)
    folder = os.path.join(r, '.xppautx')
    check('W951: .xppautx holds no .gitignore', os.path.isdir(folder) and not os.path.exists(os.path.join(folder, '.gitignore')), str(os.listdir(r)))
    logged = open(os.path.join(folder, 'xppautx.log'), encoding='utf-8').read() if os.path.exists(os.path.join(folder, 'xppautx.log')) else ''
    check('W791: the log is written into .xppautx/xppautx.log, not the terminal', logged != '' and logged.splitlines()[0] not in log_lines,
          logged[:200] + ' | ' + str(log_lines[:3]))
    shutil.rmtree(r, ignore_errors=True)
    # autoX's scratch folder is in the folder's tmp and gone at exit; a dead run's is removed at the next start
    dead = subprocess.Popen([sys.executable, '-c', 'pass'])
    dead.wait()
    stale = []

    def leftover(run):
        stale.append(os.path.join(run, '.xppautx', 'tmp', 'xppautoX-%d-0' % dead.pid))
        os.makedirs(stale[0])

    p, r, snd, col, _ = launch_server(extra_env=env, prepare=leftover)
    try:
        col(is_done)
        check('W791: a dead run\'s scratch folder is removed at the start', not os.path.exists(stale[0]), str(os.listdir(os.path.join(r, '.xppautx', 'tmp'))))
        lecar_to_autox(snd, col)
        dirs = scratch_dirs(r, p.pid)
        check('W791: autoX\'s scratch folder is in the model folder\'s .xppautx/tmp', len(dirs) == 1, str(dirs))
    finally:
        quit_and_wait(p, snd)
    check('W791: the scratch folders are gone once the program exits', scratch_dirs(r, p.pid) == [] and os.path.isdir(os.path.join(r, '.xppautx', 'tmp')),
          str(os.listdir(os.path.join(r, '.xppautx', 'tmp'))))
    shutil.rmtree(r, ignore_errors=True)
    # a model opened later from another folder takes that folder's settings and log, a bad folder file refuses the load
    with open(user, 'w', newline='\n') as f:
        f.write('{"version": 4, "general": {"log_level": "info", "log_to_file": true}}\n')
    other = []
    for text in ['{"version": 4, "general": {"threads": 2}}\n', '{"version": 4,\n"general": {"threads": "many"}}\n']:
        folder = tempfile.mkdtemp(prefix='xppother')
        other.append(folder)
        copy_model(args.ode, folder)
        os.makedirs(os.path.join(folder, '.xppautx'))
        with open(os.path.join(folder, '.xppautx', 'settings.json'), 'w', newline='\n') as f:
            f.write(text)
    first, bad = other
    model = os.path.basename(args.ode)

    def open_model(path):
        snd(cmd='session.open_model', file=path)
        seen = []
        while True:
            evs, end = col(lambda e: is_done(e) or e.get('ev') == 'ask', timeout=60 * SLOW)
            seen += evs
            if not end or end.get('ev') != 'ask':
                return seen
            snd(cmd='answer', id=end['id'], key='d')

    p, r, snd, col, _ = launch_server(extra_env=env, prepare=folder_file('{"version": 4, "general": {"threads": 3}}\n'))
    try:
        col(is_done)
        snd(cmd='settings.get')
        evs, _ = col(is_done)
        threads = lambda evs: next(e for e in evs if e.get('ev') == 'done')['result']['threads']
        check('W791: the first model has its folder\'s threads', threads(evs) == 3, str(evs)[-200:])
        evs = open_model(os.path.join(first, model))
        snd(cmd='settings.get')
        evs, _ = col(is_done)
        check('W791: a model opened from another folder takes that folder\'s settings.json', threads(evs) == 2, str(evs)[-200:])
        evs = open_model(os.path.join(bad, model))
        err = errors(evs)
        check('W791: a bad folder file refuses the load with its file and line',
              len(err) == 1 and err[0].get('file', '').replace(os.sep, '/').endswith('.xppautx/settings.json') and err[0].get('line') == 2 and 'many' in err[0]['error'], str(evs)[-300:])
        snd(cmd='settings.get')
        evs, _ = col(is_done)
        check('W791: ... and the model before stays, with its settings', threads(evs) == 2, str(evs)[-200:])
        check('W791: the log moved to the opened model\'s .xppautx/xppautx.log, where the load error was written',
              os.path.exists(os.path.join(first, '.xppautx', 'xppautx.log')) and 'many' in open(os.path.join(first, '.xppautx', 'xppautx.log'), encoding='utf-8').read(),
              str(os.listdir(os.path.join(first, '.xppautx'))))
    finally:
        stop_server(p, r, snd)
        for folder in other:
            shutil.rmtree(folder, ignore_errors=True)
    # a read-only folder: an error naming it where something needs .xppautx, never a fall back elsewhere
    if os.name != 'nt' and os.geteuid() != 0:
        log_lines = []
        p, r, snd, col, _ = launch_server(extra_env=env, log=log_lines, prepare=lambda run: os.chmod(run, 0o555))
        try:
            col(is_done)
            check('W791: a read-only model folder is an error naming it where the log needs .xppautx', any(r in l and 'xppautx' in l for l in log_lines), str(log_lines[:5]))
            snd(cmd='set.apply', name='hopf', scope='all')
            col(is_done)
            for command in [dict(cmd='equilibrium.find'), dict(cmd='initial_conditions.set_from_equilibrium'), dict(cmd='autox.open')]:
                snd(**command)
                col(is_done, timeout=60 * SLOW)
            snd(cmd='autox.run', kind='equilibrium')
            evs, _ = col(is_done, timeout=60 * SLOW)
            err = errors(evs)
            check('W791: autoX in a read-only model folder is an error naming the folder, and makes nothing elsewhere',
                  len(err) == 1 and r in err[0]['error'] and not os.path.exists(os.path.join(r, '.xppautx')), str(evs)[-300:])
        finally:
            os.chmod(r, 0o755)
            stop_server(p, r, snd)


check_model_folder()

def check_settings_window():
    """W792: the Settings window's commands. settings.configure takes a scope (the user's settings.json, or the model folder's .xppautx/settings.json), in
    place and keeping the file's comments; the update check is the user's and is refused in the folder's; settings.reset takes a key out of either
    file, keeping the comments; settings.get gives each value with where it comes from (user or folder; a key in neither is the default), the
    user's file alone with scope user; hello carries the groups and the rows the window lists."""
    config = os.path.join(CONFIG_ROOT, 'settings-window', 'xppautX')
    os.makedirs(config, exist_ok=True)
    user = os.path.join(config, 'settings.json')
    with open(user, 'w', newline='\n') as f:
        f.write('{\n  // the user\'s\n  "version": 4,\n  "general": {"log_level": "info"}, // info\n  "page": {"theme": "light"}\n}\n')
    # the system's opener is a stand-in that records its argument: no program is opened by a check
    fake = tempfile.mkdtemp(prefix='xppopener')
    opened_log = os.path.join(fake, 'opened.txt')
    opener = os.path.join(fake, 'xdg-open' if sys.platform != 'darwin' else 'open')
    with open(opener, 'w', newline='\n') as f:
        f.write('#!/bin/sh\nprintf "%%s\\n" "$1" > "%s"\n' % opened_log)
    os.chmod(opener, 0o755)
    p, r, snd, col, _ = launch_server(extra_env={'XPP_CONFIG_DIR': config, 'PATH': fake + os.pathsep + os.environ['PATH']})
    try:
        evs, _ = col(is_done)
        hello = next(e for e in evs if e.get('ev') == 'hello')
        rows = hello['settings']['rows']
        check('W792: hello carries the groups of settings.json in its order and the rows the window lists',
              hello['settings']['groups'] == ['general', 'colors', 'keymap', 'page', 'updates']
              and [x['key'] for x in rows if x['group'] == 'general'] == ['threads', 'log_level', 'log_to_file']
              and len([x for x in rows if x['group'] == 'colors']) == 8 and not next(x for x in rows if x['key'] == 'check_for_updates')['in_folder']
              and next(x for x in rows if x['key'] == 'log_level')['choices'] == ['error', 'warn', 'info', 'debug'], str(rows)[:300])

        def call(**command):
            snd(**command)
            return col(is_done)[1]

        folder_file = os.path.join(r, '.xppautx', 'settings.json')
        done = call(cmd='settings.configure', group='general', values={'threads': '1'}, scope='folder')
        check('W792: settings.configure with scope folder makes the model folder\'s .xppautx/settings.json', done.get('status') == 'ok' and os.path.exists(folder_file)
              and json.load(open(folder_file))['general'] == {'threads': 1}, str(done))
        check('W792: ... and leaves the user\'s file as it was', open(user).read().count('threads') == 0 and '// info' in open(user).read())
        done = call(cmd='settings.get')
        res = done['result']
        check('W792: settings.get says where each key is set: the folder\'s, the user\'s, a key in neither is the default',
              res['sources'] == {'general.log_level': 'user', 'page.theme': 'user', 'general.threads': 'folder'} and res['scope'] == 'folder' and res['threads'] == 1
              and res['log_level'] == 'info' and os.path.realpath(res['folder']) == os.path.realpath(r)
              and os.path.realpath(res['file']) == os.path.realpath(folder_file) and res['theme'] == 'light' and res['threads_max'] >= 1, str(res))
        res = call(cmd='settings.get', scope='user')['result']
        check('W792: settings.get with scope user is the user\'s file alone, its file named',
              res['sources'] == {'general.log_level': 'user', 'page.theme': 'user'} and res['automatic'] is True and res['scope'] == 'user' and res['file'] == user, str(res))
        with open(folder_file, 'w', newline='\n') as f:
            f.write('{\n  // this model\'s\n  "version": 4,\n  "general": {\n    "threads": 1, // one\n    "log_level": "debug"\n  }\n}\n')
        done = call(cmd='settings.configure', group='page', values={'theme': '"dark"'}, scope='folder')
        text = open(folder_file).read()
        check('W792: a folder write is in place: the comments and the other keys stay, the group is added',
              done.get('status') == 'ok' and "// this model's" in text and '// one' in text and '"log_level": "debug"' in text and json.loads(re.sub(r'//.*', '', text))['page'] == {'theme': 'dark'}, text)
        before = open(folder_file).read()
        done = call(cmd='settings.configure', group='updates', values={'check_for_updates': 'false'}, scope='folder')
        check('W792: the update check is the user\'s: refused in the folder\'s file, nothing written', done.get('status') == 'error' and 'update check' in done['error']
              and open(folder_file).read() == before, str(done))
        done = call(cmd='settings.configure', group='general', values={'threads': 'true'}, scope='folder')
        check('W792: a value the file would not take is refused in the folder\'s file too', done.get('status') == 'error' and open(folder_file).read() == before, str(done))
        check('W792: a scope is one of its names', call(cmd='settings.configure', group='general', values={'threads': '1'}, scope='everywhere').get('status') == 'error')
        done = call(cmd='settings.reset', group='general', key='log_level', scope='folder')
        text = open(folder_file).read()
        check('W792: settings.reset takes the key out of the folder\'s file: its comments and the other keys stay',
              done.get('status') == 'ok' and 'log_level' not in text and '// one' in text and '"threads": 1' in text and "// this model's" in text, text)
        res = call(cmd='settings.get')['result']
        check('W792: ... and the setting is then the user\'s', res['log_level'] == 'info' and res['sources']['general.log_level'] == 'user', str(res))
        done = call(cmd='settings.reset', group='general', key='log_level')
        text = open(user).read()
        check('W792: settings.reset in the user\'s file keeps its comments', done.get('status') == 'ok' and 'log_level' not in text and '// the user\'s' in text and '// info' in text
              and '"theme": "light"' in text, text)
        kept = open(folder_file).read()
        check('W792: a key that is not there is nothing to do: no error, no change',
              call(cmd='settings.reset', group='general', key='log_to_file', scope='folder').get('status') == 'ok' and open(folder_file).read() == kept)
        shutil.rmtree(os.path.join(r, '.xppautx'))
        done = call(cmd='settings.reset', group='general', key='threads', scope='folder')
        check('W792: removing a key from a folder file that is not there makes no file', done.get('status') == 'ok' and not os.path.exists(folder_file), str(done))
        done = call(cmd='settings.open_file', scope='folder')
        check('W792: settings.open_file refuses a file that is not there yet, and starts no program', done.get('status') == 'error' and 'No file yet' in done['error']
              and not os.path.exists(opened_log), str(done))
        check('W792: settings.get says whether the file shown is there', call(cmd='settings.get', scope='folder')['result']['file_exists'] is False
              and call(cmd='settings.get', scope='user')['result']['file_exists'] is True)
        # Windows opens it with ShellExecute, which no stand-in on PATH replaces: the check would start a real program there
        if sys.platform != 'win32':
            done = call(cmd='settings.open_file')
            check('W792: settings.open_file opens the user\'s settings.json, the path its own, in the system\'s opener',
                  done.get('status') == 'ok' and done['result']['file'] == user
                  and open(opened_log).read().strip() == user, str(done))
        check('W792: a path from the page is no argument', call(cmd='settings.open_file', file='/etc/passwd').get('status') == 'error')
        done = call(cmd='settings.configure', group='general', values={'threads': '2'}, scope='folder')
        res = call(cmd='settings.get')['result']
        check('W792: the thread count a change gives is the session\'s at once', res['threads'] == 2 and res['automatic'] is False, str(res))
        call(cmd='settings.reset', group='general', key='threads', scope='folder')
        res = call(cmd='settings.get')['result']
        check('W792: ... and a reset gives the user\'s back', res['automatic'] is True, str(res))
    finally:
        stop_server(p, r, snd)
        shutil.rmtree(fake, ignore_errors=True)


check_settings_window()

def recent_text(models):
    """W287: a state.json holding these recent models (a quoted string is JSON's)"""
    return '{"version": 4, "recent_models": [%s]}\n' % ', '.join(json.dumps(m) for m in models)

def recent_models(path):
    """W287: the recent_models of the state.json the program wrote"""
    return json.load(open(path, encoding='utf-8')).get('recent_models', []) if os.path.exists(path) else []

def check_start_screen():
    """W232, docs/protocol.md "Start screen": a program started with no file has a session with no model.
    hello carries `start` (the recent models, newest first, a missing file listed as missing) and no
    state; nothing is asked until the user opens a model (maintainer, 2026-11-09); Open model asks for the
    file (the filter takes .ode, .odex, .snapx and .recx); Cancel leaves the start screen (no error, no exit); a command that needs a model is
    refused; Open model of a file, from the screen, is a normal open (new hello with no `start`, the model
    in state.json); a bad state.json is an error with its file and line, no entries listed, and is not
    overwritten by an open; a hostile file is refused whole."""
    folder = os.path.join(CONFIG_ROOT, 'start', 'xppautX')
    path = os.path.join(folder, 'state.json')
    env = {'XPP_CONFIG_DIR': folder}
    errors = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
    model = os.path.abspath(args.ode)
    same = lambda a, b: os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))

    def start_up():
        p, r, snd, col, _ = launch_server(extra_env=env, no_model=True)
        evs, _ = col(lambda e: e.get('ev') == 'hello')
        return p, r, snd, col, evs

    p, r, snd, col, evs = start_up()
    try:
        hello = next((e for e in evs if e.get('ev') == 'hello'), {})
        start = hello.get('start', {})
        check('W232: with no file hello carries the start screen: no recent model, the limit, the file, and no state',
              start.get('recent') == [] and start.get('limit') == 10 and same(start.get('path', ''), path)
              and 'error' not in start and not [e for e in evs if e.get('ev') in ('session.state', 'window.created')] and hello.get('file') == '', str(evs)[:300])
        # the first command's done: anything the start queued would come before it
        snd(cmd='events.subscribe', events=['plot.series'])
        more, _ = col(is_done)
        check('W232: the start asks nothing: no dialog until the user opens a model, and data is accepted with nothing to send',
              not [e for e in evs + more if e.get('ev') == 'ask'] and not errors(more), str(evs + more)[-300:])
        snd(cmd='session.open_model')
        evs, ask = col(lambda e: e.get('ev') == 'ask')
        check('W232: Open model asks for the file: one dialog, .ode .odex .snapx .recx .anix .autox',
              ask and ask['kind'] == 'file' and ask['title'] == 'Open model' and ask['mode'] == 'read'
              and ask['wild'].split() == ['*.ode', '*.odex', '*.snapx', '*.recx', '*.anix', '*.autox'], str(ask))
        snd(cmd='answer', id=ask['id'], ok=0)
        evs, _ = col(is_done)
        check('W232: Cancel leaves the start screen: no error, no exit', not errors(evs) and p.poll() is None, str(evs)[-300:])
        for cmd in ({'cmd': 'session.get_state'}, {'cmd': 'run.initial'}):
            snd(**cmd)
            evs, _ = col(is_done)
            err = errors(evs)
            check('W232: %s needs a model: refused once, ending in done' % cmd['cmd'],
                  len(err) == 1 and 'No model is open' in err[0]['error'] and not [e for e in evs if e.get('ev') == 'session.state'], str(evs)[-300:])
        # W937: the user's own settings (the page's theme) are accepted with no model open, and the model folder's file is refused
        snd(cmd='settings.configure', group='page', values={'theme': '"dark"'})
        evs, _ = col(is_done)
        check('W937: settings.configure of the page group is ok with no model open, the value in the user\'s settings.json',
              any(e.get('ev') == 'done' and e.get('status') == 'ok' for e in evs) and not errors(evs)
              and '"dark"' in open(os.path.join(folder, 'settings.json'), encoding='utf-8').read(), str(evs)[-300:])
        snd(cmd='settings.configure', group='page', values={'dock_hidden': 'true'}, scope='folder')
        evs, _ = col(is_done)
        err = errors(evs)
        check('W937: settings.configure with scope folder is refused with no model: the model folder has no file',
              len(err) == 1 and 'No model is open' in err[0]['error'] and 'dock_hidden' not in open(os.path.join(folder, 'settings.json'), encoding='utf-8').read(), str(evs)[-300:])
        check('W232: opening nothing wrote nothing', not os.path.exists(path), '')
        # a model opened from the screen: no question about saving, a new hello with no start
        snd(cmd='session.open_model', file=model)
        evs, _ = col(is_done)
        hello = next((e for e in evs if e.get('ev') == 'hello'), {})
        check('W232: Open model of a file loads it: a hello with no start screen, its state, no question, no error',
              hello and 'start' not in hello and last_state(evs) and not [e for e in evs if e.get('ev') == 'ask'] and not errors(evs), str(evs)[-300:])
        check('W232: the opened model is the first of recent_models in state.json, an absolute path',
              same(recent_models(path)[0], model), '')
    finally:
        stop_server(p, r, snd)

    # a second start lists it; a file that was removed is listed as missing, not dropped
    gone = os.path.join(CONFIG_ROOT, 'gone.odex')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(recent_text([model, gone]))
    p, r, snd, col, evs = start_up()
    try:
        recent = next(e for e in evs if e.get('ev') == 'hello')['start']['recent']
        check('W232: the next start lists the models, a missing file as missing and kept',
              len(recent) == 2 and same(recent[0]['path'], model) and not recent[0]['missing']
              and same(recent[1]['path'], gone) and recent[1]['missing'], str(recent))
        snd(cmd='session.open_model', file=gone)
        evs, _ = col(is_done)
        err = errors(evs)
        check('W232: opening a missing recent model is an ordinary open error naming it, the start screen stays',
              len(err) == 1 and 'gone.odex' in err[0]['error'] + err[0].get('file', '') and p.poll() is None, str(evs)[-300:])
        check('W232: and it is not made the newest', same(recent_models(path)[0], model), '')
    finally:
        stop_server(p, r, snd)

    # a bad state.json: an error at its line, nothing listed, never overwritten
    bad = '{"version": 4,\n  "recent_models": [%s,\n    "relative.odex"]}\n' % json.dumps(model)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(bad)
    p, r, snd, col, evs = start_up()
    try:
        start = next(e for e in evs if e.get('ev') == 'hello')['start']
        check('W232: a bad state.json is an error with its file, line and value, and nothing is listed',
              start['recent'] == [] and same(start['file'], path) and start['line'] == 3
              and 'relative.odex' in start['error'] and 'relative.odex' in start['source'], str(start))
        snd(cmd='session.open_model', file=model)
        evs, _ = col(is_done)
        err = errors(evs)
        check('W232: opening still works, the bad file shown once and left as it was',
              len(err) == 1 and 'relative.odex' in err[0]['error'] and any(e.get('ev') == 'hello' and 'start' not in e for e in evs)
              and open(path, encoding='utf-8', newline='').read() == bad, str(evs)[-300:])
    finally:
        stop_server(p, r, snd)

    # a hostile file: too long, and too many lines
    for what, text in (('a file over the limit', 'x' * 300000), ('more entries than are kept', recent_text([model + str(i) for i in range(11)]))):
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        p, r, snd, col, evs = start_up()
        try:
            start = next(e for e in evs if e.get('ev') == 'hello')['start']
            check('W232: %s is refused whole' % what, start['recent'] == [] and start.get('error'), str(start)[:200])
        finally:
            stop_server(p, r, snd)

    # --silent has nothing to open: an error and exit 1, as before
    run_dir = tempfile.mkdtemp(prefix='xppnofile')
    try:
        q = subprocess.run([os.path.abspath(args.server), '--silent'], cwd=run_dir, capture_output=True, text=True, timeout=30 * SLOW)
        check('W232: --silent with no file is an error and exit 1', q.returncode == 1 and 'no model file was named' in q.stderr, repr(q.stderr[-200:]))
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)

check_start_screen()

def check_start_examples():
    """W233, docs/protocol.md "Start screen": the bundled examples are the .odex files of examples/ beside
    the executable, listed in hello.start.examples (none, with the reason, when there is no such folder); the
    page opens one by its name only: a path, `..` or a name that is not listed is refused, and an example
    is opened as a copy in the config folder's examples/, asking before it replaces one that is there."""
    root = tempfile.mkdtemp(prefix='xppexamples')
    config = os.path.join(root, 'config')
    env = {'XPP_CONFIG_DIR': config}
    same = lambda a, b: os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    errors = lambda evs: [e for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
    try:
        # no examples/ beside the executable: none, and the reason is there to be shown
        p, r, snd, col, _ = launch_server(extra_env=env, no_model=True)
        try:
            evs, _ = col(lambda e: e.get('ev') == 'hello')
            ex = next(e for e in evs if e.get('ev') == 'hello')['start'].get('examples', {})
            check('W233: with no examples folder beside the program, none are listed and the reason is given',
                  ex.get('names') == [] and ex.get('reason') and ex.get('folder', '').endswith('examples'), str(ex))
        finally:
            stop_server(p, r, snd)

        # a copy of the program with examples/ beside it
        bin_dir = os.path.join(root, 'bin')
        os.makedirs(os.path.join(bin_dir, 'examples', 'sub'))
        exe = os.path.join(bin_dir, os.path.basename(args.server))
        shutil.copy(args.server, exe)
        copy_model(args.ode, os.path.join(bin_dir, 'examples', 'lecar.odex'))
        copy_model(args.ode, os.path.join(bin_dir, 'examples', 'sub', 'deep.odex'))
        with open(os.path.join(bin_dir, 'examples', 'notes.txt'), 'w') as f:
            f.write('not a model\n')
        copied = os.path.join(config, 'examples', 'lecar.odex')
        p, r, snd, col, _ = launch_server(extra_env=env, no_model=True, server=exe)
        try:
            evs, _ = col(lambda e: e.get('ev') == 'hello')
            ex = next(e for e in evs if e.get('ev') == 'hello')['start'].get('examples', {})
            check('W233: the .odex files of examples/ beside the program are listed, sorted, no folder or other file',
                  ex.get('names') == ['lecar.odex'] and 'reason' not in ex, str(ex))
            for name in ('../lecar.odex', '..', 'sub/deep.odex', os.path.join(bin_dir, 'examples', 'lecar.odex'), 'notes.txt', 'nothere.odex', ''):
                snd(cmd='session.open_model', example=name)
                evs, _ = col(is_done)
                err = errors(evs)
                check('W233: the example %r is refused (not listed), nothing opened or written' % name,
                      len(err) == 1 and 'not one of the bundled examples' in err[0]['error'] and not os.path.exists(config)
                      and not any(e.get('ev') == 'hello' for e in evs), str(evs)[-300:])
            snd(cmd='session.open_model', example='lecar.odex')
            evs, _ = col(is_done)
            hello = next((e for e in evs if e.get('ev') == 'hello'), {})
            with open(args.ode, 'rb') as a, open(copied, 'rb') as b:
                same_bytes = a.read() == b.read()
            check('W233: opening an example copies it into the config folder and opens the copy: a hello with no start, a state, no error, no question',
                  hello and 'start' not in hello and last_state(evs) and not errors(evs) and not [e for e in evs if e.get('ev') == 'ask']
                  and same_bytes and same(recent_models(os.path.join(config, 'state.json'))[0], copied),
                  str(evs)[-300:])
            check('W233: and says where the copy is', any(same(e['bottom'].split(' is copied to ')[1].split(';')[0], copied) for e in evs if e.get('ev') in ('session.message', 'done') and ' is copied to ' in e.get('bottom', '')), str(evs)[-300:])
            # a changed copy is asked about before it is replaced; No keeps it as it is
            with open(copied, 'a') as f:
                f.write('# mine\n')
            changed = open(copied, 'rb').read()
            snd(cmd='session.open_model', example='lecar.odex')
            evs, ask = col(lambda e: e.get('ev') == 'ask')
            check('W233: a copy that is there is asked about: Replace?', ask and ask.get('question', '').endswith(' exists. Replace it?'), str(ask))
            snd(cmd='answer', id=ask['id'], key='n')
            evs, _ = col(is_done)
            check('W233: No keeps the copy as it was and opens nothing', open(copied, 'rb').read() == changed and not [e for e in evs if e.get('ev') == 'ask']
                  and not any(e.get('ev') == 'hello' for e in evs), str(evs)[-300:])
            snd(cmd='session.open_model', example='lecar.odex')
            evs, ask = col(lambda e: e.get('ev') == 'ask')
            snd(cmd='answer', id=ask['id'], key='y')
            evs, ask = col(lambda e: e.get('ev') == 'ask')
            check('W233: Yes replaces the copy with the example, then Open model asks its usual question about this session',
                  open(copied, 'rb').read() != changed and ask and ask.get('kind') == 'choice', str(ask))
            snd(cmd='answer', id=ask['id'], key='d')
            evs, _ = col(is_done)
            check('W233: and the example opens', any(e.get('ev') == 'hello' for e in evs) and not errors(evs), str(evs)[-300:])
        finally:
            stop_server(p, r, snd)
    finally:
        shutil.rmtree(root, ignore_errors=True)


check_start_examples()

def check_threads():
    """W267, docs/protocol.md "autoX's options as data": the thread count is a program setting: the
    autoxoptions event carries it ("auto" or the count, what automatic gives, the most), `auto` `set`
    `threads` saves it in state.json (in a config folder of its own) and a server started later reads
    it; a count outside 1 to threads_max, or a word that is not "auto", is refused whole, nothing saved."""
    root = tempfile.mkdtemp(prefix='xppthreads')
    config = os.path.join(root, 'config')
    env = {'XPP_CONFIG_DIR': config}
    prefs = os.path.join(config, 'settings.json')
    errors = lambda evs: [e['error'] for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]

    def threads_of(snd, col):
        snd(cmd='events.subscribe', events=['autox.options'])
        return settings_of(col(is_done)[0])

    def text():
        with open(prefs) as f:
            return f.read()
    try:
        p, r, snd, col, _ = launch_server(extra_env=env)
        try:
            col(is_done)
            st = threads_of(snd, col)
            most = st['threads_max']
            check('W267: the event gives threads "auto" at first, what automatic gives (1 to 4) and the most (the logical processors)',
                  st['threads'] == 'auto' and 1 <= st['threads_auto'] <= min(4, most) and most >= 1, str(st)[-200:])
            snd(cmd='settings.configure', group='general', values={'threads': str(most)})
            evs, _ = col(is_done)
            st = settings_of(evs)
            check('W267: set threads (the most) shows in the event and is saved in settings.json',
                  not errors(evs) and st and st['threads'] == most and '"threads": %d' % most in text(), str(evs)[-300:])
            before = text()
            for bad in (0, most + 1, -1, 1.5, 'many', 'autoX', [2]):
                snd(cmd='settings.configure', group='general', values={'threads': json.dumps(bad)})
                evs, _ = col(is_done)
                err = errors(evs)
                check('W267: set threads %r is refused naming the rule, the file is as it was' % (bad,),
                      len(err) == 1 and 'thread' in err[0] and text() == before, str(evs)[-300:])
            check('W267: and the shown count is the one before', threads_of(snd, col)['threads'] == most)
            snd(cmd='settings.configure', group='general', values={'threads': '1'})
            check('W267: set threads 1', col(is_done) and '"threads": 1' in text())
        finally:
            stop_server(p, r, snd)
        # a later start reads it, and "auto" puts the word back
        p, r, snd, col, _ = launch_server(extra_env=env)
        try:
            col(is_done)
            check('W267: a later server starts with the saved count', threads_of(snd, col)['threads'] == 1)
            snd(cmd='settings.configure', group='general', values={'threads': '"auto"'})
            evs, _ = col(is_done)
            check('W267: set threads "auto" is saved as the word and shown', not errors(evs) and '"threads": "auto"' in text()
                  and settings_of(evs)['threads'] == 'auto', str(evs)[-300:])
        finally:
            stop_server(p, r, snd)
        # a file with a bad count is an error at its line on start and is never overwritten
        bad_text = '{"version": 4,\n"general": {\n  "threads": 0\n}}\n'
        with open(prefs, 'w') as f:
            f.write(bad_text)
        p, r, snd, col, _ = launch_server(extra_env=env)
        try:
            evs, _ = col(is_done)
            snd(cmd='settings.configure', group='general', values={'threads': '2'})
            evs2, _ = col(is_done)
            err = errors(evs2)
            check('W267: a bad count in the file is refused with its file and line, the set is refused with it and the file is left as it is',
                  len(err) == 1 and 'thread count' in err[0] and text() == bad_text
                  and any(e.get('file', '').endswith('settings.json') and e.get('line') == 3 for e in evs2 if e.get('ev') == 'done'), str(err) + str(evs2)[-300:])
        finally:
            stop_server(p, r, snd)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def check_outside_paths():
    """W286, docs/protocol.md "Paths outside the model's folder": a path a model names outside its folder is
    a question (`ask` kind `choice`, keys `aor`): Allow always is kept in the settings for this model file and
    this exact path, Allow once is for this load, Refuse (and --silent with no answer) stops the load at the
    model's line. --yes allows once, printed."""
    binary = os.path.abspath(args.server)
    # its real path: macOS's temp folder is under /var, a link to /private/var, and a link on the way is refused
    root = os.path.realpath(tempfile.mkdtemp(prefix='xppoutside'))
    config = os.path.join(root, 'config')
    env = {'XPP_CONFIG_DIR': config}
    prefs = os.path.join(config, 'state.json')
    table = os.path.join(root, 'w.tab').replace(os.sep, '/')
    table2 = os.path.join(root, 'w2.tab').replace(os.sep, '/')
    for t in (table, table2):
        with open(t, 'w') as f:
            f.write(chr(10).join(['5', '0', '4', '0', '1', '4', '9', '16', '']))
    proj = os.path.join(root, 'proj')
    os.makedirs(proj)
    def model_with(path, name):
        full = os.path.join(proj, name)
        with open(full, 'w') as f:
            f.write(versioned(chr(10).join(['table w "' + path + '"', 'par a=1.5', "x'=w(a)-x", 'init x=0',
                                  'options { integration: { total_time: 4 } }', ''])))
        return full
    # the settings keep the resolved path, on Windows with backslashes (written \\): read them as / to
    # compare with the path as the model names it
    kept = lambda: open(prefs, encoding='utf-8').read().replace('\\\\', '/') if os.path.exists(prefs) else ''
    is_hello = lambda e: e.get('ev') == 'hello'
    try:
        model = model_with(table, 'tab.odex')
        def start(path):
            return Server(args.server, path, env=env, run=proj, verbose=args.v)
        failed = lambda e: e.get('ev') == 'session.error' or (e.get('ev') in ('session.message', 'done') and e.get('error'))
        # no answer: the question, then the load stops at the model's line
        s = start(model)
        try:
            evs, ask = s.collect(lambda e: e.get('ev') == 'ask')
            check('W286: a table outside the model folder asks one choice: Allow always / Allow once / Refuse, naming the model, its line and the path',
                  ask and ask.get('kind') == 'choice' and ask.get('choices') == ['Allow always', 'Allow once', 'Refuse']
                  and ask.get('keys') == 'aor' and table in ask.get('question', '') and 'line 2 of' in ask.get('question', '')
                  and 'tab.odex' in ask.get('question', ''), str(ask))
            s.send(cmd='answer', id=ask['id'], key='r')
            evs, _ = s.collect(failed)
            errs = [e for e in evs if failed(e)]
            check('W286: Refuse stops the load with the refusal at the table line, nothing kept',
                  errs and 'refused' in str(errs[-1]) and 'tab.odex' in str(errs[-1]) and not any(e.get('ev') == 'session.state' for e in evs)
                  and table not in kept(), str(evs)[-400:])
        finally:
            s.close()
        # Allow once: loads, keeps nothing, asks again next time
        s = start(model)
        try:
            evs, ask = s.collect(lambda e: e.get('ev') == 'ask')
            s.send(cmd='answer', id=ask['id'], key='o')
            evs, _ = s.collect(is_done)
            check('W286: Allow once loads the model and keeps nothing', any(e.get('ev') == 'session.state' for e in evs) and not [e for e in evs if failed(e)]
                  and table not in kept(), str(evs)[-300:])
        finally:
            s.close()
        # Allow always: loads, kept for this model file and this path
        s = start(model)
        try:
            evs, ask = s.collect(lambda e: e.get('ev') == 'ask')
            check('W286: Allow once kept nothing, so the same model asks again', ask and ask.get('kind') == 'choice', str(ask))
            s.send(cmd='answer', id=ask['id'], key='a')
            evs, _ = s.collect(is_done)
            check('W286: Allow always loads the model and keeps the model file and the path in the settings',
                  any(e.get('ev') == 'session.state' for e in evs) and table in kept(), str(evs)[-300:] + kept())
        finally:
            s.close()
        # the remembered pair is not asked again
        s = start(model)
        try:
            evs, _ = s.collect(is_done)
            check('W286: a remembered approval is not asked again', not any(e.get('ev') == 'ask' for e in evs) and any(e.get('ev') == 'session.state' for e in evs), str(evs)[-300:])
        finally:
            s.close()
        # a changed path asks again
        model2 = model_with(table2, 'tab.odex')
        s = start(model2)
        try:
            evs, ask = s.collect(lambda e: e.get('ev') == 'ask')
            check('W286: a changed path asks again', ask and ask.get('kind') == 'choice' and table2 in ask.get('question', ''), str(ask))
            s.send(cmd='answer', id=ask['id'], key='r')
            s.collect(failed)
        finally:
            s.close()
        # an ask after the load (a command naming a file): Allow always is kept at the answer, so another run does not ask
        plain = os.path.join(proj, 'plain.odex')
        with open(plain, 'w') as f:
            f.write(versioned(chr(10).join(["par a=1.5", "x'=-a*x", 'init x=0', 'options { integration: { total_time: 4 } }', ''])))
        runtime_out = os.path.join(root, 'runtime.dat').replace(os.sep, '/')
        s = start(plain)
        try:
            s.collect(is_done)
            s.send(cmd='options.configure', group='output', values={'data_file': runtime_out})
            evs, ask = s.collect(lambda e: e.get('ev') == 'ask')
            check('W741: a command naming a path outside the folder asks after the load', ask and runtime_out in ask.get('question', ''), str(ask))
            s.send(cmd='answer', id=ask['id'], key='a')
            s.collect(is_done)
        finally:
            s.close()
        check('W741: an Allow always given after the load is kept in the settings', runtime_out in kept(), kept())
        s = start(plain)
        try:
            s.collect(is_done)
            s.send(cmd='options.configure', group='output', values={'data_file': runtime_out})
            evs, _ = s.collect(is_done)
            check('W741: a runtime Allow always is not asked again by another load', not any(e.get('ev') == 'ask' for e in evs), str(evs)[-300:])
        finally:
            s.close()
        # --silent: the terminal's question; no answer refuses at the model's line, --yes allows once and says so
        def silent(flags, answer=''):
            return subprocess.run([binary, 'tab.odex', '--silent'] + flags, cwd=proj, input=answer,
                                  capture_output=True, text=True, encoding='utf-8', timeout=60 * SLOW, env=dict(os.environ, **env))
        with open(prefs, 'w', encoding='utf-8') as f:
            f.write('{"version": 4}\n')
        result = silent([])
        check('W286: --silent with no answer refuses and quits with the error at the model\'s line',
              result.returncode == 1 and '(60 s)' in result.stderr and 'tab.odex:2' in result.stderr and 'refused' in result.stderr, result.stderr)
        result = silent([], 'o\n')
        check('W286: --silent takes the answer from the terminal', result.returncode == 0 and '(60 s)' in result.stderr, result.stderr)
        result = silent(['--yes'])
        check('W286: --silent --yes allows once and prints the question and what it took',
              result.returncode == 0 and '(60 s)' not in result.stderr and ' -> Allow once (answered automatically)' in result.stderr
              and table2 not in kept(), result.stderr)

        # W297: conversion approvals survive into the native load; no second ask.
        outside = os.path.join(root, 'output.dat').replace(os.sep, '/')
        ode = os.path.join(proj, 'once.ode')
        with open(ode, 'w') as f:
            f.write("@ output=" + outside + "\nx'=-x\ninit x=1\n@ total=1\ndone\n")
        for key in ('o', 'a'):
            s = start(ode)
            try:
                evs, ask = s.collect(lambda e: e.get('ev') == 'ask')
                check('W297: .ode outside output asks approval before loading (' + key + ')',
                      ask and outside in ask.get('question', ''), str(ask))
                s.send(cmd='answer', id=ask['id'], key=key)
                evs, end = s.collect(lambda e: is_done(e) or e.get('ev') == 'ask' or failed(e))
                check('W297: .ode outside output is asked exactly once (' + key + ')',
                      end and is_done(end) and not any(e.get('ev') == 'ask' or failed(e) for e in evs), str(evs)[-400:])
            finally:
                s.close()
        for path in (ode, ode.replace('.ode', '.odex')):
            s = start(path)
            try:
                evs, end = s.collect(lambda e: is_done(e) or e.get('ev') == 'ask' or failed(e))
                check('W297: Allow always applies to ' + os.path.basename(path),
                      end and is_done(end) and not any(e.get('ev') == 'ask' for e in evs), str(evs)[-400:])
            finally:
                s.close()
        with open(prefs, 'w', encoding='utf-8') as f:
            f.write('{"version": 4}\n')
        result = subprocess.run([binary, ode, '--silent', '--yes'], cwd=proj, input='',
                                capture_output=True, text=True, timeout=60 * SLOW, env=dict(os.environ, **env))
        check('W297: --silent --yes .ode prints exactly one outside approval',
              result.returncode == 0 and result.stderr.count(' -> Allow once (answered automatically)') == 1,
              result.stderr)

        # A table must actually be read by the converter, then read again by the native load.
        tableode = os.path.join(proj, 'once-table.ode')
        with open(tableode, 'w') as f:
            f.write('table w ' + table + "\nx'=w(1)-x\ninit x=0\n@ total=1\ndone\n")
        s = start(tableode)
        try:
            evs, ask = s.collect(lambda e: e.get('ev') == 'ask')
            check('W297: converter asks before reading an outside table', ask and table in ask.get('question', ''), str(ask))
            s.send(cmd='answer', id=ask['id'], key='o')
            evs, end = s.collect(lambda e: is_done(e) or e.get('ev') == 'ask' or failed(e))
            check('W297: outside table approval transfers to native load',
                  end and is_done(end) and not any(e.get('ev') == 'ask' or failed(e) for e in evs), str(evs)[-400:])
        finally:
            s.close()

        # The log is the user's, not a model's: the model folder's xppautx.log refuses a link and names it.
        os.makedirs(os.path.join(proj, '.xppautx'), exist_ok=True)
        log = os.path.join(proj, '.xppautx', 'xppautx.log')
        target = os.path.join(root, 'target.txt')
        with open(target, 'w') as f:
            f.write('keep target')
        try:
            os.symlink(target, log)
        except OSError as error:
            if os.name != 'nt':
                raise
            print('SKIP W297 Windows log symlink: ' + str(error))
        else:
            log_config = os.path.join(root, 'log-config')
            os.makedirs(log_config)
            with open(os.path.join(log_config, 'settings.json'), 'w', encoding='utf-8') as f:
                f.write('{"version": 4, "general": {"log_to_file": true}}\n')
            result = subprocess.run([binary, 'tab.odex', '--silent'], cwd=proj, input='',
                                    capture_output=True, text=True, timeout=60 * SLOW,
                                    env=dict(os.environ, XPP_CONFIG_DIR=log_config))
            check('W297: the settings log file refuses a link and names file',
                  result.returncode != 0 and 'xppautx.log' in result.stderr and open(target).read() == 'keep target', result.stderr)

    finally:
        shutil.rmtree(root, ignore_errors=True)


check_threads()
check_outside_paths()

def check_sweep_threads():
    """W434, docs/protocol.md "Sweeps on threads": a sweep's runs on 1 and on several threads give the same files, bit for
    bit, a sweep that cannot go side by side says why, Stop ends a sweep whose runs are all long, and a sweep that fails at
    a run fails with the same message and the same runs' files. ml-range.odex is the Morris-Lecar model of XPPAUT's
    examples (Morris and Lecar 1981; Ermentrout's ml-range.ode) with its Wiener noise term; its `sig` is the noise
    amplitude (0 in the file)."""
    root = tempfile.mkdtemp(prefix='xppsweep')
    config = os.path.join(root, 'config')
    env = {'XPP_CONFIG_DIR': config}
    errors = lambda evs: [e['error'] for e in evs if e.get('ev') in ('session.message', 'done') and e.get('error')]
    model = os.path.join(root, 'ml-range.odex')
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples', 'ode', 'ml-range.odex'), model)
    failing = os.path.join(root, 'fails.odex')
    with open(failing, 'w') as f:
        f.write(versioned("par a=1\nx'=a/a\ninit x=0\noptions { integration: { dt: 0.1, total_time: 1 } }\n"))
    sweeps = [
        ('range over a parameter', dict(cmd='run.range', variable='i', start=-.2, end=.5, steps=11)),
        ('range over a state', dict(cmd='run.range', variable='v', start=-.2, end=.4, steps=7)),
        ('two parameters independently', dict(cmd='run.double_range', variable1='i', start1=-.2, end1=.5, steps1=3,
                                              variable2='sig', start2=0, end2=.1, steps2=2, vary='independently')),
        ('two parameters together', dict(cmd='run.double_range', variable1='i', start1=-.2, end1=.5, steps1=5,
                                         variable2='sig', start2=0, end2=.1, vary='together')),
        ('one value four times, only the noise differs', dict(cmd='run.range', variable='i', start=.2, end=.2, steps=3)),
    ]
    common = dict(reset_storage=True, use_old_ic=True, cycle_color=False, movie=False, write_each_run_to_file=True)

    def files(folder, base):
        names = glob.glob(os.path.join(folder, base + '_*.dat'))
        names.sort(key=lambda n: int(n[len(folder) + len(base) + 2:-4]))
        got = []
        for n in names:
            with open(n, 'rb') as f:
                got.append(f.read())
            os.remove(n)
        return got

    def sweep(threads, odex, command, base, set_sig=True, use_old_ic=True, configure=None):
        """the files of the sweep, its done, and the log, from a server whose thread count is `threads`"""
        folder = tempfile.mkdtemp(prefix='run', dir=root)
        s = Server(args.server, odex, run=folder, env=env, extra_args=('--verbose',))
        try:
            s.collect(is_done)
            s.send(cmd='settings.configure', group='general', values={'threads': str(threads)})
            s.collect(is_done)
            if set_sig:
                s.send(cmd='value.set_parameters', values={'sig': .05})
                s.collect(is_done)
            if configure:
                s.send(cmd='run.configure', **configure)
                s.collect(is_done)
            s.send(**command, **dict(common, use_old_ic=use_old_ic))
            evs, done = s.collect(is_done, timeout=120 * SLOW)
            return files(folder, base), done, list(s.log)
        finally:
            s.close()
    try:
        p, r, snd, col, _ = launch_server(extra_env=env)
        try:
            col(is_done)
            snd(cmd='events.subscribe', events=['autox.options'])
            most = settings_of(col(is_done)[0])['threads_max']
        finally:
            stop_server(p, r, snd)
        many = min(4, most)
        for what, command in sweeps:
            serial, done1, log1 = sweep(1, model, command, 'ml-range')
            wide, doneN, logN = sweep(many, model, command, 'ml-range')
            check('W434: %s: the runs are the same on 1 and on %d threads, byte for byte' % (what, many),
                  done1 and doneN and done1['status'] == doneN['status'] == 'ok' and len(serial) > 1 and serial == wide
                  and done1['result'] == doneN['result'], str(done1)[-200:] + str(doneN)[-200:])
            check('W434: %s: on %d threads the runs are computed side by side (no note that they go one after another)' % (what, many),
                  many == 1 or not any('one after another' in l for l in logN), str([l for l in logN if 'Range' in l])[-300:])
            if what.startswith('one value'):
                check('W434: %s: the runs differ from each other, each has its own seed' % what, len(set(serial)) == len(serial) == 4, str(len(set(serial))))
        # every method: a solver that keeps anything from one run to the next would show as a difference
        for method in ('euler', 'modified_euler', 'runge_kutta', 'adams', 'gear', 'backward_euler', 'qualrk', 'stiff', 'cvode', 'dopri5', 'dopri8', 'rosenbrock'):
            command = dict(cmd='run.range', variable='i', start=-.2, end=.5, steps=5)
            configure = dict(method=method, total_time=20, store_from=0)
            serial, done1, _ = sweep(1, model, command, 'ml-range', configure=configure)
            wide, doneN, _ = sweep(many, model, command, 'ml-range', configure=configure)
            check('W434: method %s: six runs, the same on 1 and on %d threads, byte for byte' % (method, many),
                  done1 and doneN and done1['status'] == doneN['status'] == 'ok' and len(serial) == 6 and serial == wide,
                  str(done1)[-200:] + str(doneN)[-200:])
        # a sweep whose runs start where the last ended is one after another, and says why
        command = dict(sweeps[0][1])
        chained, done, log = sweep(many, model, command, 'ml-range', use_old_ic=False)
        check('W434: a sweep with Use old I.C.s off runs one after another on %d threads and says why' % many,
              done and done['status'] == 'ok' and (many == 1 or any('one after another' in l and 'Use old I.C.s' in l for l in log)),
              str(log)[-300:])
        # a sweep that fails at a run: the same error and the files of the runs before it, on 1 and on several threads
        fail_command = dict(cmd='run.range', variable='a', start=-1, end=1, steps=4)
        serial, done1, _ = sweep(1, failing, fail_command, 'fails', False)
        wide, doneN, _ = sweep(many, failing, fail_command, 'fails', False)
        check('W434: a sweep that fails at its third run fails with the same message and the same two files on 1 and on %d threads' % many,
              done1 and doneN and done1['status'] == doneN['status'] == 'error' and done1['error'] == doneN['error']
              and 'run 3 of 5' in done1['error'] and len(serial) == 2 and serial == wide, str(done1)[-300:] + str(doneN)[-300:])
        # Stop ends every run of a sweep whose runs each take long
        folder = tempfile.mkdtemp(prefix='run', dir=root)
        s = Server(args.server, model, run=folder, env=env)
        try:
            s.collect(is_done)
            s.send(cmd='settings.configure', group='general', values={'threads': str(many)})
            s.collect(is_done)
            s.send(cmd='run.configure', total_time=1e7, store_every=100000)
            s.collect(is_done)
            s.send(cmd='run.range', variable='i', start=-.2, end=.5, steps=7, reset_storage=True, use_old_ic=True)
            s.collect(lambda e: e.get('ev') == 'job.computing', timeout=30 * SLOW)
            s.send(cmd='run.stop')
            evs, done = s.collect(is_done, timeout=60 * SLOW)
            check('W434: Stop ends a sweep whose runs each take 2e8 steps, on %d threads' % many,
                  done is not None and any(e.get('ev') == 'job.stopped' for e in evs), str([e.get('ev') for e in evs])[-300:])
        finally:
            s.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)


check_sweep_threads()

def check_create_folders():
    """W303: all writers use the same parent-folder decision and OS denial."""
    binary = os.path.abspath(args.server)
    before = check.checks
    with tempfile.TemporaryDirectory(prefix='xpp-create-') as temporary:
        root = os.path.realpath(temporary)
        model = os.path.join(root, 'model.odex')
        copy_model(args.ode, model)
        env = {'XPP_CONFIG_DIR': os.path.join(root, 'config')}
        for option in ('--outfile',):
            for mode, flags, answer in [('yes', ['--yes'], ''), ('terminal', [], 'y\n'), ('eof', [], '')]:
                folder = os.path.join(root, option[2:] + '-' + mode)
                destination = os.path.join(folder, 'result.dat')
                result = subprocess.run([binary, model, '--silent', option, destination, *flags],
                                        cwd=root, env=dict(os.environ, **env), input=answer,
                                        capture_output=True, text=True, encoding='utf-8', timeout=90 * SLOW)
                transcript = result.stderr
                expected = mode in ('yes', 'terminal')
                check('W303: %s / %s' % (option, mode),
                      os.path.isfile(destination) == expected and os.path.isdir(folder) == expected
                      and (result.returncode == 0 if mode != 'eof' else result.returncode != 0)
                      and ('Create the folder' not in result.stderr if mode == 'check' else 'Create the folder' in transcript)
                      and ('administrator rights' not in result.stderr), result.stderr)
        for mode, flags, answer in [('yes', ['--yes'], ''), ('terminal', [], 'y\n'), ('eof', [], ''), ('check', ['--check', '--yes'], '')]:
            output = 'model-output-' + mode + '/data.dat'
            origin = os.path.join(root, 'output.odex')
            with open(origin, 'w', encoding='utf-8') as f:
                f.write(versioned("x' = -x\noptions { output: { data_file: \"%s\" }, integration: { total_time: 1 } }\n" % output))
            command = [binary, '--check', origin, '--yes'] if mode == 'check' else [binary, origin, '--silent', *flags]
            result = subprocess.run(command, cwd=root, env=dict(os.environ, **env),
                                    input=answer, capture_output=True, text=True, encoding='utf-8', timeout=90 * SLOW)
            check('W303: model output retains its source / ' + mode,
                  os.path.isfile(os.path.join(root, output)) == (mode in ('yes', 'terminal'))
                  and ('output.odex:2' in result.stderr if mode == 'eof' else result.returncode == 0)
                  and ('Create the folder' not in result.stderr if mode == 'check' else result.stderr.count('Create the folder') == 1), result.stderr)
        inspection = os.path.join(root, 'inspect-log.odex')
        with open(inspection, 'w', encoding='utf-8') as f:
            f.write(versioned("x' = -x\noptions { output: { data_file: \"inspect-missing/data.dat\" } }\n"))
        result = subprocess.run([binary, '--check', inspection, '--yes'], cwd=root, env=dict(os.environ, **env),
                                input='', capture_output=True, text=True, encoding='utf-8', timeout=90 * SLOW)
        check('W303: inspection neither asks nor creates an output folder', result.returncode == 0
              and 'Create the folder' not in result.stderr and not os.path.exists(os.path.join(root, 'inspect-missing')), result.stderr)
        # (a model no longer opens a log: the log is the user's, so no model-created log folder is asked about, W619)
        denied = os.path.join(root, 'denied')
        os.mkdir(denied)
        sid = None
        try:
            if os.name == 'nt':
                sid = 'S-1-1-0'  # Everyone: the ACL convention used by the silent output checks.
                subprocess.run(['icacls', denied, '/deny', '*' + sid + ':(OI)(CI)(W)'], check=True, capture_output=True)
            else:
                os.chmod(denied, 0o500)
            for nested in (False, True):
                destination = os.path.join(denied, 'child', 'result.dat') if nested else os.path.join(denied, 'result.dat')
                result = subprocess.run([binary, model, '--silent', '--yes', '--outfile', destination], cwd=root,
                                        env=dict(os.environ, **env), input='', capture_output=True, text=True,
                                        encoding='utf-8', timeout=90 * SLOW)
                check('W303: OS permission denial / ' + ('create' if nested else 'write'),
                      result.returncode != 0 and 'Permission denied:' in result.stderr
                      and 'administrator rights' in result.stderr and 'choose another place' in result.stderr
                      and 'denied' in result.stderr and not os.path.exists(destination), result.stderr)
        finally:
            if sid:
                subprocess.run(['icacls', denied, '/remove:d', '*' + sid], check=True, capture_output=True)
            else:
                os.chmod(denied, 0o700)
    print('W303 folder matrix: %d checks' % (check.checks - before))


check_create_folders()

def check_range_files():
    """W349: range-owned files, persisted options and foreign option import."""
    with tempfile.TemporaryDirectory(prefix='w349') as folder:
        model = os.path.join(folder, 'range.odex')
        with open(model, 'w') as f:
            f.write(versioned("par a=1\nx'=a\ninit x=0\noptions { integration: { dt: 0.1, total_time: 0.2 }, "
                    "sweep: { variable: a, steps: 2, low: 1, high: 3, "
                    "reset: true, old_ic: true, write_files: true } }\n"))
        with tempfile.TemporaryDirectory(prefix='w349run') as run:
            s = Server(args.server, model, run=run)
            try:
                s.collect(is_done)
                s.send(cmd='session.save_as', file='before', data=False)
                s.collect(is_done)
                with zipfile.ZipFile(os.path.join(run, 'before.snapx')) as z:
                    options = z.read('session.odex').decode()
                check('W349: session saves rangefiles by name', 'write_files: true' in options, options[-600:])
                for enabled, reset, expected in (('Y', 'Y', 3), ('N', 'Y', 0), ('Y', 'N', 0)):
                    s.send(cmd='run.range', variable='a', steps=2, start=1, end=3, reset_storage=reset == 'Y', use_old_ic=True,
                           cycle_color=False, movie=False, write_each_run_to_file=enabled == 'Y')
                    s.collect(is_done)
                    paths = sorted(glob.glob(os.path.join(run, 'range_*.dat')))
                    rows = [[list(map(float, line.split())) for line in open(path)] for path in paths]
                    check('W349: server reset=%s files=%s writes %d runs' % (reset, enabled, expected),
                          len(paths) == expected and (not expected or all(len(r) == 3 and
                          abs(r[-1][0] - .2) < 1e-6 and abs(r[-1][1] - .2 * (i + 1)) < 1e-6
                          for i, r in enumerate(rows))), str(rows))
                    for path in paths:
                        os.remove(path)
                s.send(cmd='run.double_range', variable1='a', start1=1, end1=3, variable2='x', start2=0, end2=2, steps1=1, steps2=1,
                       reset_storage=True, use_old_ic=True, cycle_color=False, movie=False, vary='independently', write_each_run_to_file=True)
                s.collect(is_done)
                paths = sorted(glob.glob(os.path.join(run, 'range_*.dat')))
                rows = [[list(map(float, line.split())) for line in open(path)] for path in paths]
                check('W349: double range gives every run a separate file', len(rows) == 4
                      and all(len(r) == 3 and abs(r[-1][1] - expected) < 1e-6
                              for r, expected in zip(rows, [.2, .6, 2.2, 2.6])), str(rows))
                for path in paths:
                    os.remove(path)
                s.send(cmd='session.open_model', file='before.snapx')
                s.answer_asks(is_done, {'choice': lambda e: {'key': 'd'}})
                s.send(cmd='run.range')
                s.collect(is_done)
                paths = sorted(glob.glob(os.path.join(run, 'range_*.dat')))
                check('W349: session load restores rangefiles: a range with no arguments writes its runs', len(paths) == 3, str(paths))
                for path in paths:
                    os.remove(path)
                s.send(cmd='set.save_defaults', scope='all')
                s.answer_asks(is_done, {'choice': lambda e: {'key': 'y'}})
                saved = open(os.path.join(run, 'range.odex')).read()
                check('W349: saving .odex writes the named range option', 'write_files: true' in saved, saved)
                s.send(cmd='session.open_model', file='range.odex')
                s.answer_asks(is_done, {'choice': lambda e: {'key': 'd'}})
                s.send(cmd='session.save_as', file='odex-roundtrip', data=False)
                s.collect(is_done)
                with zipfile.ZipFile(os.path.join(run, 'odex-roundtrip.snapx')) as z:
                    text = z.read('session.odex').decode()
                check('W349: saved .odex reloads rangefiles', 'write_files: true' in text, text[-600:])
            finally:
                s.close()
        for enabled in ('Y', 'N'):
            with tempfile.TemporaryDirectory(prefix='w349rec') as run:
                lines = [dict(cmd='run.range', variable='a', steps=2, start=1, end=3, reset_storage=True, use_old_ic=True,
                              cycle_color=False, movie=False, write_each_run_to_file=enabled == 'Y')]
                rec = make_recording(args.server, model, lines, run)
                result = subprocess.run([os.path.abspath(args.server), rec, '--silent', '--yes'],
                                        cwd=run, capture_output=True, text=True, timeout=60 * SLOW)
                paths = sorted(glob.glob(os.path.join(run, 'range_*.dat')))
                rows = [[list(map(float, line.split())) for line in open(path)] for path in paths]
                check('W349: silent recording files=' + enabled,
                      result.returncode == 0 and len(paths) == (3 if enabled == 'Y' else 0)
                      and all(len(r) == 3 and abs(r[-1][0] - .2) < 1e-6
                              and abs(r[-1][1] - .2 * (i + 1)) < 1e-6 for i, r in enumerate(rows)),
                      result.stderr + str(rows))
        foreign = os.path.join(folder, 'legacy.ode')
        with open(foreign, 'w') as f:
            f.write("par a=1\nx'=a\n@ range=1,rangeover=a,rangestep=2,rangelow=1,rangehigh=3,total=.2,dt=.1\ndone\n")
        imported = subprocess.run([os.path.abspath(args.server), '--convert', foreign], cwd=folder,
                                  capture_output=True, text=True, timeout=60 * SLOW)
        converted = os.path.join(folder, 'legacy.odex')
        text = open(converted).read() if os.path.isfile(converted) else ''
        check('W349: .ode range=1 imports as sweep write_files: true',
              imported.returncode == 0 and 'write_files: true' in text and 'range: 1' not in text, imported.stderr + text)
        result = subprocess.run([os.path.abspath(args.server), converted, '--silent', '--outfile', 'out.dat'],
                                cwd=folder, capture_output=True, text=True, timeout=60 * SLOW)
        paths = sorted(glob.glob(os.path.join(folder, 'out_*.dat')))
        rows = [[list(map(float, line.split())) for line in open(path)] for path in paths]
        check('W349: built-in silent range honours its output filename and each run',
              result.returncode == 0 and len(rows) == 3 and all(len(r) == 3
              and abs(r[-1][1] - .2 * (i + 1)) < 1e-6 for i, r in enumerate(rows)), result.stderr + str(rows))
        # W673: a run's picture is numbered as its data file is (out_0000.dat beside out_0000.svg), one per run
        pictured = os.path.join(folder, 'pictured.odex')
        with open(pictured, 'w') as f:
            f.write(text.replace('options {', 'options {\n  output: { picture_file: "pic.svg" },', 1))
        result = subprocess.run([os.path.abspath(args.server), pictured, '--silent', '--outfile', 'out.dat'],
                                cwd=folder, capture_output=True, text=True, timeout=60 * SLOW)
        pictures = sorted(glob.glob(os.path.join(folder, 'pic_*.svg')))
        check('W673: a sweep writes its picture per run, numbered like its data',
              result.returncode == 0 and len(pictures) == 3 and all('<svg' in open(p).read(200) for p in pictures)
              and len(glob.glob(os.path.join(folder, 'out_*.dat'))) == 3, result.stderr + str(pictures))
        for group, key, value in (('sweep', 'rangefiles', '1'), ('sweep', 'rangefiles', 'maybe'), ('output', 'range', '1')):
            bad = os.path.join(folder, 'bad.odex')
            with open(bad, 'w') as f:
                f.write(versioned("x'=1\noptions { %s: { %s: %s } }\n" % (group, key, value)))
            result = subprocess.run([os.path.abspath(args.server), bad, '--silent'], cwd=folder,
                                    capture_output=True, text=True, timeout=60 * SLOW)
            check('W349: own .odex refuses %s: %s' % (key, value),
                  result.returncode != 0 and 'bad.odex:3' in result.stderr, result.stderr)
        # Reading and saving the converted model exercises the named option round trip.
        with tempfile.TemporaryDirectory(prefix='w349load') as run:
            s = Server(args.server, converted, run=run)
            try:
                s.collect(is_done)
                s.send(cmd='session.save_as', file='roundtrip', data=False)
                s.collect(is_done)
                with zipfile.ZipFile(os.path.join(run, 'roundtrip.snapx')) as z:
                    text = z.read('session.odex').decode()
                check('W349: converted .odex loads the named option', 'write_files: true' in text, text[-600:])
            finally:
                s.close()


check_range_files()

# the rows the data store starts with at a load (core/storage.h DataStore::start_rows)
STORE_START_ROWS = 5000


def check_storage_full():
    with tempfile.TemporaryDirectory(prefix='w347') as folder:
        model = os.path.join(folder, 'full.odex')
        with open(model, 'w') as f:
            f.write(versioned("x'=1\noptions { integration: { total_time: 4000, dt: .5, state_limit: 100000 } }\n"))
        # W48 removed XPP_MEM_FAIL_AT. The storage owner's narrow hook tests
        # this recoverable failure without failing unrelated allocations.
        s = Server(args.server, model, env={'XPP_STORAGE_FAIL_GROW': '1'})
        try:
            s.collect(is_done)
            s.send(cmd='events.subscribe', events=['plot.series'])
            s.collect(is_done)
            s.send(cmd='run.initial')
            evs, _ = s.collect(is_done)
            errors = [e for e in evs if e.get('error')]
            state = next((e for e in reversed(evs) if e.get('ev') == 'session.state'), {})
            series = whole_series(evs)
            cols = {c['col']: c['data'] for c in series[-1]['columns']} if series else {}
            check('W347: failed storage growth stops with one placed error and no overwrite question',
                  len(errors) == 1 and errors[0].get('line', 0) > 0
                  and 'Cannot allocate sufficient storage' in errors[0].get('error', '')
                  and not any(e.get('kind') == 'choice' for e in evs), str(errors))
            check('W347: failed growth preserves every stored row in time order',
                  state.get('rows') == STORE_START_ROWS and len(cols.get(0, [])) == STORE_START_ROWS
                  and all(abs(t - i * .5) < 1e-6 for i, t in enumerate(cols.get(0, [])))
                  and all(abs(x - i * .5) < 1e-6 for i, x in enumerate(cols.get(1, []))), str(cols)[:300])
            s.send(cmd='run.configure', total_time=-2)
            evs, _ = s.collect(is_done)
            check('W347: protocol rejects negative Total with its command place',
                  any(e.get('error') and e.get('line', 0) > 0 for e in evs), str(evs[-3:]))
        finally:
            s.close()
        env = dict(os.environ, XPP_STORAGE_FAIL_GROW='1')
        result = subprocess.run([os.path.abspath(args.server), model, '--silent'], env=env,
                                cwd=folder, capture_output=True, text=True, timeout=30 * SLOW)
        check('W347: silent failed growth reports the same error once',
              result.stderr.count('Cannot allocate sufficient storage') == 1, result.stderr)
        foreign = os.path.join(folder, 'negative.ode')
        with open(foreign, 'w') as f:
            f.write("x'=1\n@ total=-.2,dt=.1\ndone\n")
        result = subprocess.run([os.path.abspath(args.server), '--convert', foreign], cwd=folder,
                                capture_output=True, text=True, timeout=30 * SLOW)
        converted = os.path.join(folder, 'negative.odex')
        text = open(converted).read() if os.path.isfile(converted) else ''
        check('W347: negative .ode Total converts to its absolute finite duration',
              result.returncode == 0 and 'total_time: 0.2' in text, result.stderr + text)
        result = subprocess.run([os.path.abspath(args.server), converted, '--silent'], cwd=folder,
                                capture_output=True, text=True, timeout=30 * SLOW)
        output = os.path.join(folder, 'output.dat')
        rows = [list(map(float, line.split())) for line in open(output)] if os.path.isfile(output) else []
        check('W347: imported negative Total stores data and ends at its absolute duration',
              result.returncode == 0 and len(rows) == 3 and abs(rows[-1][0] - .2) < 1e-6
              and abs(rows[-1][1] - .2) < 1e-6, result.stderr + str(rows))
        os.remove(output)
        zero = os.path.join(folder, 'zero.odex')
        with open(zero, 'w') as f:
            f.write(versioned("x'=1\ninit x=0\noptions { integration: { total_time: 0 } }\n"))
        result = subprocess.run([os.path.abspath(args.server), zero, '--silent'], cwd=folder,
                                capture_output=True, text=True, timeout=30 * SLOW)
        rows = [line.split() for line in open(output)] if os.path.isfile(output) else []
        check('W347: Total=0 loads and stores only the starting point',
              result.returncode == 0 and len(rows) == 1, result.stderr + str(rows))
        for total in (-2, -0.5):
            bad = os.path.join(folder, 'bad.odex')
            with open(bad, 'w') as f:
                f.write(versioned("x'=1\noptions { integration: { total_time: %s } }\n" % total))
            result = subprocess.run([os.path.abspath(args.server), bad, '--silent'], cwd=folder,
                                    capture_output=True, text=True, timeout=30 * SLOW)
            check('W347: own .odex rejects Total=%s at its line' % total,
                  result.returncode != 0 and 'bad.odex:3' in result.stderr, result.stderr)


check_storage_full()


def check_stop_checks():
    """W388: long computations (fixed-step chunks, flow, range nullclines,
    range equilibria, pairwise histograms, and fitting) reach cancellation
    checkpoints, stopping cleanly on abort, and silent replays honour armed stops."""
    # Each run below would take hours without its Stop check, so only the
    # check can end it within the wait's safety limit (no race on speed).
    W388_GRID = 400        # flow: 2 x 401^2 trajectories
    W388_STEPS = 1000000   # range of nullclines / equilibria: points
    W388_ROWS = 400000     # stored rows (at dt 0.05) for the pairwise histogram
    W388_HIST_ROWS = 4000000  # stored rows (at dt 0.05) for the histogram with a condition, long enough to stop in
    def stopped_in(evs):
        return any(e.get('ev') == 'job.stopped' for e in evs)
    p, r, snd, col, _ = launch_server()
    try:
        initial, _ = col(is_done)
        registry = next(e for e in initial if e.get('ev') == 'hello')['commands']
        null_steps = int(next(a['max'] for c in registry if c['cmd'] == 'nullcline.range_freeze'
                              for a in c['arguments'] if a['name'] == 'steps'))
        max_mesh = int(next(a['max'] for c in registry if c['cmd'] == 'nullcline.set_mesh'
                            for a in c['arguments'] if a['name'] == 'mesh'))
        snd(cmd='events.subscribe', events=['run.numerics'])
        numerics, _ = col(is_done)
        old_mesh = int(next(f['value'] for e in numerics if e.get('ev') == 'run.numerics'
                            for f in e['fields'] if f['key'] == 'nullcline_mesh'))
        # 1. Fixed-step chunk with large store_every (core/odesol2.cpp)
        snd(cmd='run.configure', store_every=50000000)
        col(is_done)
        snd(cmd='run.configure', total_time=10000000)
        col(is_done)
        snd(cmd='run.configure', method='euler')
        col(is_done)
        snd(cmd='run.initial')
        col(lambda e: e.get('ev') == 'job.progress', timeout=30 * SLOW)
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        stopped = any(e.get('ev') == 'job.stopped' for e in evs)
        check('W388: fixed-step chunk with large store_every stops on abort', stopped, str([e.get('ev') for e in evs]))

        # Restore standard options
        snd(cmd='run.configure', store_every=1)
        col(is_done)
        snd(cmd='run.configure', total_time=20)
        col(is_done)

        # 2. Flow grid cancellation (core/nullcline.cpp)
        snd(cmd='direction_field.flow', grid=W388_GRID)
        _, started = col(lambda e: e.get('ev') == 'job.computing' or is_done(e))
        flow_started = started is not None and started.get('ev') == 'job.computing'
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        check('W388: direction field flow loop stops on abort', flow_started and stopped_in(evs), str([e.get('ev') for e in evs][-8:]))

        # 3. Range nullclines cancellation (core/nullcline.cpp)
        # A maximal advertised mesh makes this range hours of work without Stop, independently of machine speed.
        snd(cmd='nullcline.set_mesh', mesh=max_mesh)
        col(is_done)
        snd(cmd='nullcline.range_freeze', parameter='iapp', steps=null_steps, start=0, end=1)
        _, started = col(lambda e: e.get('ev') == 'job.computing' or is_done(e))
        null_started = started is not None and started.get('ev') == 'job.computing'
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        check('W388: range nullclines sweep stops on abort', null_started and stopped_in(evs), str([e.get('ev') for e in evs][-8:]))
        snd(cmd='nullcline.set_mesh', mesh=old_mesh)
        col(is_done)

        # 4. Range equilibria sweep cancellation (core/runs.cpp)
        snd(cmd='equilibrium.range', parameter='iapp', steps=W388_STEPS, start=-0.5, end=0.5)
        _, started = col(lambda e: e.get('ev') == 'job.computing' or is_done(e))
        eq_started = started is not None and started.get('ev') == 'job.computing'
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        check('W388: range equilibria sweep stops on abort', eq_started and stopped_in(evs), str([e.get('ev') for e in evs][-8:]))

        snd(cmd='run.configure', total_time=20)
        col(is_done)


        # 6. Fitting cancellation (core/do_fit.cpp): the data span W388_ROWS steps, so each Levenberg-Marquardt
        #    step integrates that far and the stop lands in the fit, never after it (the fit sends no
        #    job.computing to wait for; a fit over 10 time units could converge before the stop was read)
        fit_path = os.path.join(r, 'fit_data.dat')
        with open(fit_path, 'w') as f:
            for i in range(20):
                f.write(f'{i * W388_ROWS * 0.05 / 20} {-0.5 + i * 0.05}\n')
        snd(cmd='fit.parameters', variables=['V'], parameters=['iapp'], tolerance=1e-9, points=20, columns=2, data_columns=[2], epsilon=1e-4, **{'max_iterations': 1000}, file='fit_data.dat')
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        msgs = [e.get('bottom') for e in evs if e.get('ev') in ('session.message', 'done') and 'bottom' in e]
        check('W388: fitting Levenberg-Marquardt loop stops on abort', ' Stopped ' in msgs, str(msgs))
    finally:
        stop_server(p, r, snd)

    # 6b. Cross-correlation cancellation (core/histogram.cpp mycor2) on a server of its own, so the stored
    #    rows are the ones this case set: the direct method is a pass over the rows for each of 4097 lags,
    #    Stop is checked before each lag, and the warning says which lag it stopped before
    lines = LogLines()
    p, r, snd, col, _ = launch_server(log=lines)
    try:
        col(is_done)
        snd(cmd='run.configure', store_every=1)
        col(is_done)
        snd(cmd='run.configure', total_time=W388_ROWS * 0.05)
        col(is_done)
        snd(cmd='run.initial')
        _, ran = col(is_done, timeout=120 * SLOW)
        ran_rows = (ran.get('result') or {}).get('steps', 0) if ran and ran.get('status') != 'error' else 0
        snd(cmd='spectrum.cross_correlation', column1='V', column2='V', lags=4096, method='direct')
        _, started = col(lambda e: e.get('ev') == 'job.computing' or is_done(e))
        xcor_started = started is not None and started.get('ev') == 'job.computing'
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        said = 'the cross-correlation stopped by Stop before lag'
        told = lines.wait_for(lambda ls: any(said in l for l in ls), timeout=20 * SLOW)
        check('W388: cross-correlation loop stops on abort and says which lag', ran_rows >= W388_ROWS and xcor_started and stopped_in(evs) and told,
              '%d rows; %s %s %s' % (ran_rows, str(started)[:300], [e.get('ev') for e in evs][-8:], lines[-2:]))
    finally:
        stop_server(p, r, snd)

    # 6c0. Histogram (core/histogram.cpp new_hist, which 0) on a server of its own: W388_HIST_ROWS rows, each
    #    tested against a condition, so the loop runs long enough for Stop to land in it; the warning names the
    #    row it stopped before
    lines = LogLines()
    p, r, snd, col, _ = launch_server(log=lines)
    try:
        col(is_done)
        snd(cmd='run.configure', store_every=1)
        col(is_done)
        snd(cmd='run.configure', total_time=W388_HIST_ROWS * 0.05)
        col(is_done)
        snd(cmd='run.initial')
        col(is_done, timeout=300 * SLOW)
        snd(cmd='histogram.compute', column='V', bins=10, low=-100, high=100, condition='V*V+sin(t)')
        _, started = col(lambda e: e.get('ev') == 'job.computing' or is_done(e))
        hist_started = started is not None and started.get('ev') == 'job.computing'
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        said = 'the histogram stopped by Stop before row'
        told = lines.wait_for(lambda ls: any(said in l for l in ls), timeout=20 * SLOW)
        check('W388: histogram loop stops on abort and says which row', hist_started and stopped_in(evs) and told,
              '%s %s %s' % (str(started)[:300], [e.get('ev') for e in evs][-8:], lines[-2:]))
    finally:
        stop_server(p, r, snd)

    # 6c. Pairwise differences (core/histogram.cpp new_hist, which 1) on a server of its own: W388_ROWS^2
    #    differences, Stop is checked before each row and the warning names the row it stopped before
    lines = LogLines()
    p, r, snd, col, _ = launch_server(log=lines)
    try:
        col(is_done)
        snd(cmd='run.configure', store_every=1)
        col(is_done)
        snd(cmd='run.configure', total_time=W388_ROWS * 0.05)
        col(is_done)
        snd(cmd='run.initial')
        col(is_done, timeout=120 * SLOW)
        snd(cmd='spectrum.autocorrelation', column='V', bins=10, low=0, high=10)
        _, started = col(lambda e: e.get('ev') == 'job.computing' or is_done(e))
        hist_started = started is not None and started.get('ev') == 'job.computing'
        snd(cmd='run.stop')
        evs, _ = col(is_done, timeout=30 * SLOW)
        said = 'the pairwise differences stopped by Stop before row'
        told = lines.wait_for(lambda ls: any(said in l for l in ls), timeout=20 * SLOW)
        check('W388: pairwise histogram O(N^2) loop stops on abort and says which row', hist_started and stopped_in(evs) and told,
              '%s %s %s' % (str(started)[:300], [e.get('ev') for e in evs][-8:], lines[-2:]))
    finally:
        stop_server(p, r, snd)

    # 7. --silent: recx replay with armed abort on large store_every
    code, out, err = run_replay([
        {'cmd': 'run.configure', 'store_every': 1000000},
        {'cmd': 'run.configure', 'method': 'euler'},
        {'cmd': 'run.configure', 'total_time': 10000000},
        {'cmd': 'run.initial'},
        {'cmd': 'run.stop', 'at': {'what': 'integrate', 'rows': 2, 't': 0}},
    ])
    check('W388: --silent plays armed stop on fixed-step integration', code == 0, 'exit %d, %s' % (code, err[-300:]))


check_stop_checks()


# W521: the run, ic and bvp resources on the registry: each command's good call with its result,
# a refused argument with its message, and the old forms refused as unknown
def check_run_registry():
    p, r, snd, col, _ = launch_server()

    def call(**cmd):
        snd(**cmd)
        evs, _ = col(is_done, timeout=60 * SLOW)
        done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        return done, evs

    def ok(what, cmd, want):
        done, evs = call(**cmd)
        got = done.get('result', {})
        check('W521: %s' % what, done.get('status') == 'ok' and all(got.get(k) == v for k, v in want.items() if v is not None)
              and all(k in got for k in want), str(done)[:300])
        return got

    def refused(what, cmd, words):
        done, evs = call(**cmd)
        check('W521: %s is refused (%s)' % (what, words), done.get('status') == 'error' and words in done.get('error', ''),
              str(done)[:300])

    try:
        col(is_done)
        got = ok('run.initial runs and says rows and time', {'cmd': 'run.initial'}, {'status': 'completed', 'steps': 601, 'time': None})
        ok('initial_conditions.set_from_data_row makes a stored row the initial values', {'cmd': 'initial_conditions.set_from_data_row', 'row': 2}, {'row': 2, 'values': None})
        call(cmd='run.configure', total_time=0.5)
        ok('run.backward runs backward', {'cmd': 'run.backward'}, {'status': 'completed', 'steps': 11, 'time': None})
        call(cmd='run.configure', total_time=30)
        ok('run.last runs from the last state', {'cmd': 'run.last'}, {'status': 'completed', 'steps': 601, 'time': None})
        ok('run.old runs from the initial values as they stand', {'cmd': 'run.old'}, {'status': 'completed', 'steps': 601, 'time': None})
        ok('run.shift continues the clock', {'cmd': 'run.shift'}, {'status': 'completed', 'steps': 601, 'time': None})
        ok('run.configure sets the numerics together and says their values',
           {'cmd': 'run.configure', 'total_time': 10, 'dt': 0.05, 'method': 'runge_kutta', 'store_every': 1, 'stop_at_limit': True},
           {'options': {'total_time': 10, 'dt': 0.05, 'method': 'runge_kutta', 'store_every': 1, 'stop_at_limit': True}})
        ok('run.continue extends by a duration', {'cmd': 'run.continue', 'extra': 1}, {'status': 'completed', 'end_time': None})
        ok('run.continue with no value continues for another Total', {'cmd': 'run.continue'}, {'status': 'completed', 'end_time': None})
        ok('run.steady settles or reaches its limit',
           {'cmd': 'run.steady', 'decimals': 6, 'hold': 1, 'maximum': 100}, {'status': None, 'decimals': 6, 'time': None})
        ok('run.range with no arguments takes the session\'s range', {'cmd': 'run.range', 'variable': 'iapp', 'start': 0, 'end': 0.1, 'steps': 2},
           {'runs_completed': 3, 'total_steps': None})
        ok('run.double_range runs the grid',
           {'cmd': 'run.double_range', 'variable1': 'iapp', 'start1': 0, 'end1': 0.1, 'variable2': 'phi', 'start2': 0.3, 'end2': 0.4,
            'steps1': 1, 'steps2': 1, 'vary': 'independently'}, {'grid_points': 4, 'total_steps': None})
        ok('initial_conditions.set sets some initial values', {'cmd': 'initial_conditions.set', 'values': {'v': -0.1}}, {'applied': None})
        ok('initial_conditions.set_by_formula sets an initial value from a formula', {'cmd': 'initial_conditions.set_by_formula', 'variable': 'w', 'formula': '2*0.25'},
           {'variable': 'w', 'formula': '2*0.25'})
        ok('initial_conditions.set_by_array_formula sets states from a formula of t', {'cmd': 'initial_conditions.set_by_array_formula', 'name': 'v', 'size': 2, 'formula': 't+1'}, {'name': 'v', 'size': 2})
        ok('run.from_point runs from a point of the graph', {'cmd': 'run.from_point', 'coordinates': {'v': 0.1, 'w': 0.2}}, {'applied': None})
        ok('run.from_every_point runs from each point', {'cmd': 'run.from_every_point', 'x': [0.1, 0.2], 'y': [0.1, 0.2]}, {'trajectories_run': 2})
        refused('initial_conditions.set_dae_guess of a model with no algebraic variable', {'cmd': 'initial_conditions.set_dae_guess'}, 'no algebraic variables')
        refused('run.shoot with no shooting data', {'cmd': 'run.shoot', 'manifold_index': 1}, 'No shooting data')
        refused('run.continue with both extra and until', {'cmd': 'run.continue', 'extra': 1, 'until': 50}, 'At most one')
        refused('run.continue with a text duration', {'cmd': 'run.continue', 'extra': '1'}, 'extra')
        refused('run.steady without its hold', {'cmd': 'run.steady', 'decimals': 6, 'maximum': 10}, 'hold')
        refused('run.steady with 16 decimals', {'cmd': 'run.steady', 'decimals': 16, 'hold': 1, 'maximum': 10}, 'decimals')
        refused('run.range over a name the model does not have', {'cmd': 'run.range', 'variable': 'nosuch'}, 'nosuch')
        refused('run.range with no steps', {'cmd': 'run.range', 'steps': 0}, 'steps')
        refused('run.double_range with an unknown way of varying', {'cmd': 'run.double_range', 'vary': 'sideways'}, 'sideways')
        refused('run.configure with nothing to set', {'cmd': 'run.configure'}, 'at least one')
        refused('run.configure with a total time that is not a number', {'cmd': 'run.configure', 'total_time': 'long'}, 'total_time')
        refused('run.configure with an unknown method', {'cmd': 'run.configure', 'method': 'nosuch'}, 'nosuch')
        refused('run.configure with a minimum step above the maximum', {'cmd': 'run.configure', 'min_step': 1e9}, 'integration.step.max')
        refused('initial_conditions.set with a name that is no variable', {'cmd': 'initial_conditions.set', 'values': {'nosuch': 1}}, 'nosuch')
        refused('initial_conditions.set with no values', {'cmd': 'initial_conditions.set', 'values': {}}, 'at least one')
        refused('initial_conditions.set_by_formula that does not parse', {'cmd': 'initial_conditions.set_by_formula', 'variable': 'v', 'formula': '2*('}, '2*(')
        refused('initial_conditions.set_by_array_formula past the last state', {'cmd': 'initial_conditions.set_by_array_formula', 'name': 'w', 'size': 5, 'formula': '1'}, 'do not fit')
        refused('initial_conditions.set_from_data_row past the data', {'cmd': 'initial_conditions.set_from_data_row', 'row': 100000}, 'past the data')
        refused('initial_conditions.import of a file that is not there', {'cmd': 'initial_conditions.import', 'file': 'nosuch.ic'}, 'nosuch.ic')
        refused('initial_conditions.import of a path', {'cmd': 'initial_conditions.import', 'file': '../x.ic'}, 'file')
        refused('run.from_point with a state the graph does not plot', {'cmd': 'run.from_point', 'coordinates': {'v': 0.1, 'iapp': 1}}, 'iapp')
        refused('run.from_point with one coordinate', {'cmd': 'run.from_point', 'coordinates': {'v': 0.1}}, 'Give both')
        refused('run.from_every_point with unequal lists', {'cmd': 'run.from_every_point', 'x': [1, 2], 'y': [1]}, 'one pair')
        refused('run.from_point in a window that is not open', {'cmd': 'run.from_point', 'coordinates': {'v': 0, 'w': 0}, 'window': 'nowhere'}, 'nowhere')
        with open(os.path.join(r, 'start.ic'), 'w') as f:
            f.write('-0.2\n0.1\n')
        got = ok('initial_conditions.import reads the file of the model folder', {'cmd': 'initial_conditions.import', 'file': 'start.ic'}, {'file': 'start.ic', 'applied': None})
        check('W521: initial_conditions.import applied the values', got.get('applied', {}).get('V') == -0.2 and got['applied'].get('W') == 0.1, str(got))
        done, _ = call(cmd='boundary_value.configure', max_iterates=7, tolerance=1e-7, epsilon=1e-5)
        check('W649: boundary_value.configure on a model with no boundary conditions is refused with the reason (W521: dumbbvp sets them together)',
              done.get('status') == 'error' and 'needs a model with boundary conditions' in done.get('error', ''), str(done))
        refused('boundary_value.configure with no iterations', {'cmd': 'boundary_value.configure', 'max_iterates': 0}, 'max_iterates')
        refused('boundary_value.solve without show', {'cmd': 'boundary_value.solve'}, 'show')
        refused('boundary_value.solve_periodic with a name that is no parameter', {'cmd': 'boundary_value.solve_periodic', 'frequency_parameter': 'v', 'section_variable': 'v', 'section': 0, 'show': False}, 'parameter')
        refused('boundary_value.solve_range with an unknown side', {'cmd': 'boundary_value.solve_range', 'side': 'middle'}, 'middle')
        for old in ({'cmd': 'continue'}, {'cmd': 'steady', 'decimals': 3, 'hold': 1, 'maximum': 5}, {'cmd': 'abort'}):
            snd(**old)
            evs, _ = col(is_done)
            err = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
            check('W521: the old %s is refused as unknown' % old['cmd'], 'Unknown command' in err.get('error', ''), str(evs)[-200:])
        evs = []
        for old in ({'cmd': 'set', 'kind': 'ic', 'name': 'v', 'value': 0}, {'cmd': 'set', 'kind': 'num', 'name': 'total_time', 'value': 5}):
            done, evs = call(**old)
            err = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
            check('W521: set no longer takes %s' % old['kind'], 'no longer takes' in err.get('error', ''), str(evs)[-200:])
        snd(cmd='run.initial'); evs,_ = col(is_done)
        check('W517: run.initial (Ctrl+R) runs directly', any(e.get('ev') == 'session.state' and e.get('rows',0)>1 for e in evs) and not any(is_ask(e) for e in evs))
    finally:
        stop_server(p, r, snd)


check_run_registry()

# W525: the analysis and table resources on the registry: each command's good call with its result, a refused
# argument with its message, and the old forms refused as unknown
def check_analysis_registry():
    def helpers(snd, col):
        def call(**cmd):
            snd(**cmd)
            evs, _ = col(is_done, timeout=60 * SLOW)
            done = next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
            return done, evs

        def ok(what, cmd, want):
            done, evs = call(**cmd)
            got = done.get('result', {})
            check('W525: %s' % what, done.get('status') == 'ok' and all(got.get(k) == v for k, v in want.items() if v is not None)
                  and all(k in got for k in want), str(done)[:300])
            return got

        def refused(what, cmd, words):
            done, evs = call(**cmd)
            check('W525: %s is refused (%s)' % (what, words), done.get('status') == 'error' and (words in done.get('error', '') or words in done.get('file', '')),
                  str(done)[:300])

        return call, ok, refused

    def session(model=None):
        p, r, snd, col, _ = launch_server(ode=model)
        col(is_done)
        return (p, r, snd, col) + helpers(snd, col)

    p, r, snd, col, call, ok, refused = session()

    def data_rows():
        snd(cmd='data.page', **{'from_row': 0, 'count': 12, 'first_column': 1, 'columns': 2})
        _, rows = col(lambda e: e.get('ev') == 'data.updated')
        col(is_done)
        return (rows or {}).get('data')

    try:
        ok('stochastic.set_seed seeds the next run', {'cmd': 'stochastic.set_seed', 'seed': 42}, {'seed': 42})
        refused('stochastic.set_seed with a negative seed', {'cmd': 'stochastic.set_seed', 'seed': -1}, 'seed')
        refused('stochastic.set_seed with no seed', {'cmd': 'stochastic.set_seed'}, 'seed')
        refused('stochastic.show_mean before any stochastic run', {'cmd': 'stochastic.show_mean'}, 'No stochastic runs')
        refused('stochastic.show_variance before any stochastic run', {'cmd': 'stochastic.show_variance'}, 'No stochastic runs')
        refused('histogram.compute with no stored data', {'cmd': 'histogram.compute', 'column': 'v', 'bins': 10, 'low': -1, 'high': 1}, 'nothing to analyse')
        ok('run.initial stores the orbit the analyses read', {'cmd': 'run.initial'}, {'status': 'completed', 'steps': 601, 'time': None})
        got = ok('statistics.compute gives the mean, variance and standard deviation', {'cmd': 'statistics.compute', 'column': 'v'},
                 {'mean': None, 'variance': None, 'std_dev': None})
        check('W525: the standard deviation is the variance\'s root', abs(got['std_dev'] ** 2 - got['variance']) < 1e-9 * max(1, got['variance']), str(got))
        ok('histogram.compute counts every row in its bins', {'cmd': 'histogram.compute', 'column': 'v', 'bins': 10, 'low': -100, 'high': 100, 'condition': ''},
           {'bins': 10, 'total_samples': 601})
        ok('histogram.compute with a condition counts the rows where it holds', {'cmd': 'histogram.compute', 'condition': 't<1'}, {'bins': 10})
        ok('histogram.show_last shows it again', {'cmd': 'histogram.show_last'}, {'reloaded': True})
        ok('stochastic.show_run puts the run\'s data back', {'cmd': 'stochastic.show_run'}, {'loaded': True})
        ok('run.initial again', {'cmd': 'run.initial'}, {'status': 'completed'})
        refused('histogram.compute with one bin', {'cmd': 'histogram.compute', 'column': 'v', 'bins': 1}, 'bins')
        refused('histogram.compute with its low above its high', {'cmd': 'histogram.compute', 'column': 'v', 'bins': 10, 'low': 1, 'high': -1}, 'Low')
        refused('histogram.compute of a column the model does not have', {'cmd': 'histogram.compute', 'column': 'nosuch'}, 'nosuch')
        refused('histogram.compute with a condition that does not parse', {'cmd': 'histogram.compute', 'bins': 10, 'low': -1, 'high': 1, 'condition': '2*('}, 'condition')
        ok('histogram.compute_2d counts the pairs', {'cmd': 'histogram.compute_2d', 'column1': 'v', 'column2': 'w', 'bins1': 5, 'bins2': 4,
                                                      'low1': -100, 'high1': 100, 'low2': -100, 'high2': 100}, {'bins_x': 5, 'bins_y': 4})
        refused('histogram.compute_2d with more bins than the data table has rows',
                {'cmd': 'histogram.compute_2d', 'column1': 'v', 'column2': 'w', 'bins1': 4096, 'bins2': 4096, 'low1': -1, 'high1': 1, 'low2': -1, 'high2': 1}, 'room for')
        call(cmd='stochastic.show_run')
        ok('spectrum.fourier_series gives the harmonics', {'cmd': 'spectrum.fourier_series', 'column': 'v'}, {'harmonics': 299})
        call(cmd='stochastic.show_run')
        ok('spectrum.power gives the frequencies', {'cmd': 'spectrum.power', 'column': 'v'}, {'frequencies': 299})
        call(cmd='stochastic.show_run')
        ok('spectrum.autocorrelation gives its bins', {'cmd': 'spectrum.autocorrelation', 'column': 'v', 'bins': 20, 'low': -5, 'high': 5}, {'lags_computed': 21})
        call(cmd='stochastic.show_run')
        ok('spectrum.cross_correlation directly', {'cmd': 'spectrum.cross_correlation', 'column1': 'v', 'column2': 'w', 'lags': 10, 'method': 'direct'},
           {'lags_computed': None})
        call(cmd='stochastic.show_run')
        ok('spectrum.cross_correlation by the FFT', {'cmd': 'spectrum.cross_correlation', 'column1': 'v', 'column2': 'w', 'lags': 10, 'method': 'fft'},
           {'lags_computed': None})
        refused('spectrum.cross_correlation with more lags than half the data allows', {'cmd': 'spectrum.cross_correlation', 'lags': 4000}, 'lags')
        refused('spectrum.cross_correlation by a method that is not one', {'cmd': 'spectrum.cross_correlation', 'method': 'slow'}, 'slow')
        call(cmd='stochastic.show_run')
        ok('spectrum.density of one column', {'cmd': 'spectrum.density', 'type': 'spectral_density', 'column': 'v', 'window_length': 64, 'window': 'hann'},
           {'points': 32})
        call(cmd='stochastic.show_run')
        ok('spectrum.density of two (their coherence)', {'cmd': 'spectrum.density', 'type': 'coherence', 'column': 'v', 'column2': 'w',
                                                                  'window_length': 64, 'window': 'square'}, {'points': 32})
        refused('spectrum.density with a window of one point', {'cmd': 'spectrum.density', 'window_length': 1}, 'window_length')
        refused('spectrum.density with a window longer than the data', {'cmd': 'spectrum.density', 'window_length': 100000}, 'No window of')
        refused('spectrum.density of a type that is not one', {'cmd': 'spectrum.density', 'type': 'psd_z'}, 'psd_z')
        refused('spectrum.density with a window that is not one', {'cmd': 'spectrum.density', 'window': 'hat'}, 'hat')
        call(cmd='stochastic.show_run')
        got = ok('lyapunov_exponent.compute of the stored orbit', {'cmd': 'lyapunov_exponent.compute'}, {'max_lyapunov_exponent': None, 'runs_completed': 1})
        got = ok('lyapunov_exponent.compute over a range gives the runs of the sweep',
                 {'cmd': 'lyapunov_exponent.compute', 'range_over_parameters': True, 'variable': 'iapp', 'start': 0, 'end': 0.1, 'steps': 2},
                 {'max_lyapunov_exponent': None, 'runs_completed': 3})
        refused('lyapunov_exponent.compute with the sweep\'s options and no range', {'cmd': 'lyapunov_exponent.compute', 'steps': 3}, 'range_over_parameters')
        refused('lyapunov_exponent.compute over a range of a name the model does not have',
                {'cmd': 'lyapunov_exponent.compute', 'range_over_parameters': True, 'variable': 'nosuch'}, 'nosuch')
        ok('poincare_map.set sets a section', {'cmd': 'poincare_map.set', 'type': 'section', 'variable': 'v', 'section': 0.1, 'direction': 'positive',
                                                    'stop_on_section': False}, {'poincare_configured': True})
        ok('poincare_map.set of the maxima and minima', {'cmd': 'poincare_map.set', 'type': 'max_min'}, {'poincare_configured': True})
        ok('poincare_map.set none', {'cmd': 'poincare_map.set', 'type': 'none'}, {'poincare_configured': False})
        refused('poincare_map.set of a type that is not one', {'cmd': 'poincare_map.set', 'type': 'max'}, 'max')
        refused('poincare_map.set with no type', {'cmd': 'poincare_map.set'}, 'type')
        refused('poincare_map.set with a direction that is not one', {'cmd': 'poincare_map.set', 'type': 'section', 'direction': 'up'}, 'up')
        refused('poincare_map.set of a variable the model does not have', {'cmd': 'poincare_map.set', 'type': 'section', 'variable': 'nosuch'}, 'nosuch')
        ok('plot.set_torus folds all variables', {'cmd': 'plot.set_torus', 'mode': 'all', 'period': 6.28}, {'torus_variables': None})
        got = ok('plot.set_torus folds the chosen variables', {'cmd': 'plot.set_torus', 'mode': 'choose', 'variables': ['v']}, {'torus_variables': None})
        check('W525: only the chosen variable is folded', len(got.get('torus_variables', [])) == 1, str(got))
        ok('plot.set_torus none', {'cmd': 'plot.set_torus', 'mode': 'none'}, {'torus_variables': []})
        refused('plot.set_torus with a period of 0', {'cmd': 'plot.set_torus', 'mode': 'all', 'period': 0}, 'period')
        refused('plot.set_torus with a mode that is not one', {'cmd': 'plot.set_torus', 'mode': 'some'}, 'some')
        refused('plot.set_torus choosing a name that is no variable', {'cmd': 'plot.set_torus', 'mode': 'choose', 'variables': ['iapp']}, 'iapp')
        ok('plot.set_color_coding by velocity, its range from the stored data', {'cmd': 'plot.set_color_coding', 'mode': 'velocity'}, {'color_coding': 'velocity'})
        ok('plot.set_color_coding by a column between limits', {'cmd': 'plot.set_color_coding', 'mode': 'variable', 'variable': 'w', 'low': 0, 'high': 1},
           {'color_coding': 'variable'})
        ok('plot.set_color_coding by a column, its range from the stored data', {'cmd': 'plot.set_color_coding', 'mode': 'variable', 'variable': 'w'},
           {'color_coding': 'variable'})
        ok('plot.set_color_coding none', {'cmd': 'plot.set_color_coding', 'mode': 'none'}, {'color_coding': 'none'})
        refused('plot.set_color_coding with one limit', {'cmd': 'plot.set_color_coding', 'mode': 'velocity', 'low': 0}, 'low')
        refused('plot.set_color_coding with its limits in the wrong order', {'cmd': 'plot.set_color_coding', 'mode': 'variable', 'low': 1, 'high': 0}, 'empty')
        refused('plot.set_color_coding by a negative low velocity', {'cmd': 'plot.set_color_coding', 'mode': 'velocity', 'low': -1, 'high': 1}, 'below 0')
        refused('plot.set_color_coding by a mode that is not one', {'cmd': 'plot.set_color_coding', 'mode': 'rainbow'}, 'rainbow')
        refused('plot.set_color_coding in a window that is not open', {'cmd': 'plot.set_color_coding', 'mode': 'none', 'window': 'nowhere'}, 'nowhere')
        with open(os.path.join(r, 'fit.dat'), 'w') as f:
            for i in range(20):
                f.write(f'{i * 0.5} {-0.5 + i * 0.05}\n')
        got = ok('fit.parameters says if it converged and the parameters it found',
                 {'cmd': 'fit.parameters', 'variables': ['v'], 'parameters': ['iapp'], 'data_columns': [2], 'columns': 2, 'points': 20, 'tolerance': 1e-9,
                  'epsilon': 1e-4, 'max_iterations': 3, 'file': 'fit.dat'}, {'converged': None, 'parameters': None})
        check('W525: the fit names its parameter', list(got.get('parameters', {})) == ['iapp'] and isinstance(got['converged'], bool), str(got))
        refused('fit.parameters of a file that is not there', {'cmd': 'fit.parameters', 'variables': ['v'], 'parameters': ['iapp'], 'file': 'nosuch.dat'}, 'nosuch.dat')
        refused('fit.parameters of a path', {'cmd': 'fit.parameters', 'variables': ['v'], 'parameters': ['iapp'], 'file': '../fit.dat'}, 'file')
        refused('fit.parameters with a variable the model does not have', {'cmd': 'fit.parameters', 'variables': ['nosuch'], 'parameters': ['iapp']}, 'nosuch')
        refused('fit.parameters with no variables', {'cmd': 'fit.parameters', 'parameters': ['iapp']}, 'variables')
        refused('fit.parameters with a data column below 2', {'cmd': 'fit.parameters', 'variables': ['v'], 'parameters': ['iapp'], 'data_columns': [1]}, 'data_columns')
        refused('fit.parameters with more columns than the file has', {'cmd': 'fit.parameters', 'variables': ['v'], 'parameters': ['iapp'], 'data_columns': [2],
                                                                           'columns': 5, 'points': 20, 'file': 'fit.dat'}, 'needs')
        refused('fit.parameters with more points than the file has', {'cmd': 'fit.parameters', 'variables': ['v'], 'parameters': ['iapp'], 'data_columns': [2],
                                                                          'columns': 2, 'points': 900000, 'file': 'fit.dat'}, 'needs')
        refused('fit.parameters with a tolerance of 0', {'cmd': 'fit.parameters', 'variables': ['v'], 'parameters': ['iapp'], 'tolerance': 0}, 'tolerance')
        refused('adjoint.show before the adjoint is computed', {'cmd': 'adjoint.show'}, 'No adjoint')
        # many runs: the mean and variance of the runs are kept for the data table
        call(cmd='stochastic.show_run')
        call(cmd='run.range', variable='iapp', start=0, end=0.1, steps=2)
        ok('stochastic.compute runs the trials', {'cmd': 'stochastic.compute', 'trials': 4}, {'trials_completed': 4})
        ok('stochastic.show_mean shows the mean of the runs', {'cmd': 'stochastic.show_mean'}, {'loaded': True})
        ok('stochastic.show_variance shows their variance', {'cmd': 'stochastic.show_variance'}, {'loaded': True})
        refused('stochastic.compute with one trial', {'cmd': 'stochastic.compute', 'trials': 1}, 'trials')
        # the old forms are gone
        for old, words in (({'cmd': 'browser', 'op': 'postprocess'}, 'Unknown command browser'), ({'cmd': 'browser', 'op': 'postprocess', 'kind': 'hist'}, 'Unknown command browser'),
                           ({'cmd': 'set', 'kind': 'options', 'name': 'seed', 'value': 3}, 'set takes kind')):
            snd(**old)
            evs, _ = col(is_done)
            err = next((e for e in evs if e.get('ev') in ('session.message', 'done') and 'error' in e), {})
            check('W525: the old form %s is refused' % json.dumps(old), words in err.get('error', ''), str(evs)[-200:])
    finally:
        stop_server(p, r, snd)

    # the adjoint of a limit cycle (borrowed.ode: a stable cycle of period 2*pi) and its H function
    p, r, snd, col, call, ok, refused = session(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'borrowed.ode'))
    try:
        refused('adjoint.compute with no orbit', {'cmd': 'adjoint.compute'}, 'Compute a periodic orbit first')
        refused('adjoint.compute_h_function before the adjoint', {'cmd': 'adjoint.compute_h_function'}, 'Must compute adjoint first')
        refused('adjoint.show before the adjoint', {'cmd': 'adjoint.show'}, 'No adjoint')
        refused('adjoint.show_h_function before the H function', {'cmd': 'adjoint.show_h_function'}, 'No H function')
        ok('the orbit', {'cmd': 'run.initial'}, {'status': 'completed'})
        ok('adjoint.configure sets the adjoint\'s iterations and tolerance', {'cmd': 'adjoint.configure', 'max_iterates': 50, 'tolerance': 1e-5},
           {'updated': True})
        refused('adjoint.configure with a tolerance of 0', {'cmd': 'adjoint.configure', 'tolerance': 0}, 'tolerance')
        refused('adjoint.configure with no iterations', {'cmd': 'adjoint.configure', 'max_iterates': 0}, 'max_iterates')
        ok('adjoint.compute', {'cmd': 'adjoint.compute'}, {'computed': True})
        ok('adjoint.show shows it', {'cmd': 'adjoint.show'}, {'loaded': True})
        ok('adjoint.compute_h_function with the coupling of one equation', {'cmd': 'adjoint.compute_h_function', 'couplings': {'x': 'x-y'}}, {'computed': True})
        ok('adjoint.show_h_function shows the H function', {'cmd': 'adjoint.show_h_function'}, {'loaded': True})
        ok('adjoint.show_orbit shows the orbit', {'cmd': 'adjoint.show_orbit'}, {'loaded': True})
        refused('adjoint.compute_h_function with a coupling that does not parse', {'cmd': 'adjoint.compute_h_function', 'couplings': {'y': '2*('}}, 'couplings')
        refused('adjoint.compute_h_function for a name that is no differential equation', {'cmd': 'adjoint.compute_h_function', 'couplings': {'r': '1'}}, 'r')
        ok('adjoint.range is off at first', {'cmd': 'adjoint.range'}, {'adjoint_range': False})
        ok('adjoint.range on', {'cmd': 'adjoint.range', 'enabled': True}, {'adjoint_range': True})
        ok('adjoint.range off', {'cmd': 'adjoint.range', 'enabled': False}, {'adjoint_range': False})
        refused('adjoint.range with a number for its boolean', {'cmd': 'adjoint.range', 'enabled': 1}, 'enabled')
        got = ok('histogram.compute of the model\'s own options (@ histbins, histcol, histlo, histhi)', {'cmd': 'histogram.compute'}, {'bins': 20, 'total_samples': None})
        check('W525: that histogram counted the orbit', got.get('total_samples', 0) > 100, str(got))
    finally:
        stop_server(p, r, snd)

    # the lookup tables: one of a formula, one of a file
    folder = tempfile.mkdtemp(prefix='xpptables')
    try:
        with open(os.path.join(folder, 'ft.tab'), 'w') as f:
            f.write('5\n0\n1\n0.5\n0.6\n0.7\n0.8\n0.9\n')
        with open(os.path.join(folder, 'ft2.tab'), 'w') as f:
            f.write('3\n0\n1\n1\n2\n3\n')
        model = os.path.join(folder, 'tables.ode')
        with open(model, 'w') as f:
            f.write('table ft "ft.tab"\ntable fn % 5 0 4 3*t\nx\'=-x+ft(t)+fn(t)\ninit x=0\n@ total=2\ndone\n')
        s = Server(args.server, model, run=folder)
        snd, col = s.send, s.collect
        call, ok, refused = helpers(snd, col)
        try:
            col(is_done)
            ok('table.edit changes a formula table\'s formula, points and range', {'cmd': 'table.edit', 'name': 'fn', 'formula': '2*t', 'x_min': 0, 'x_max': 8, 'points': 9,
                                                                                   'auto_evaluate': False}, {'table': 'FN', 'points_evaluated': 9})
            ok('table.edit leaves out what stays', {'cmd': 'table.edit', 'name': 'FN', 'points': 17}, {'table': 'FN', 'points_evaluated': 17})
            ok('table.edit of a file table reads its file again', {'cmd': 'table.edit', 'name': 'ft'}, {'table': 'FT', 'points_evaluated': 5})
            ok('table.edit of a file table reads another file', {'cmd': 'table.edit', 'name': 'ft', 'file': 'ft2.tab'}, {'table': 'FT', 'points_evaluated': 3})
            got = ok('table.show shows the points', {'cmd': 'table.show', 'name': 'fn'}, {'table': 'FN', 'shown_in_data': True})
            refused('table.edit of a name that is no table', {'cmd': 'table.edit', 'name': 'x'}, 'no table named')
            refused('table.edit of a name the model does not have', {'cmd': 'table.edit', 'name': 'nosuch'}, 'nosuch')
            refused('table.edit of a formula table with a file', {'cmd': 'table.edit', 'name': 'fn', 'file': 'ft.tab'}, 'not a file')
            refused('table.edit of a file table with a formula', {'cmd': 'table.edit', 'name': 'ft', 'formula': 't'}, 'read from a file')
            refused('table.edit of a file table with a file that is not there', {'cmd': 'table.edit', 'name': 'ft', 'file': 'nosuch.tab'}, 'nosuch.tab')
            refused('table.edit with a formula that does not parse', {'cmd': 'table.edit', 'name': 'fn', 'formula': '2*('}, 'formula')
            refused('table.edit with one point', {'cmd': 'table.edit', 'name': 'fn', 'points': 1}, 'points')
            refused('table.edit with its range the wrong way round', {'cmd': 'table.edit', 'name': 'fn', 'x_min': 5, 'x_max': 1}, 'low end')
            refused('table.edit with a table of a million and one points', {'cmd': 'table.edit', 'name': 'fn', 'points': 1000001}, 'points')
            refused('table.edit with no name', {'cmd': 'table.edit', 'points': 5}, 'name')
            refused('table.show of a name that is no table', {'cmd': 'table.show', 'name': 'x'}, 'no table named')
        finally:
            s.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


check_analysis_registry()


# W521: the numerics with no key of the main table (the Volterra points, the CVODE band, the delay's guesses and grid)
# are run.configure's arguments, named as the .odex options name them, each only where it applies
def check_numerics_extras():
    def session(model):
        p, r, snd, col, _ = launch_server(ode=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples', 'ode', model))

        def call(**cmd):
            snd(**cmd)
            evs, _ = col(is_done, timeout=60 * SLOW)
            return next((e for e in reversed(evs) if e.get('ev') == 'done'), {})
        col(is_done)
        return p, r, snd, call

    p, r, snd, call = session('delay.odex')
    try:
        done = call(cmd='run.configure', delay_real_guess=1.5, delay_imaginary_guess=3, delay_grid=40)
        check('W521: run.configure sets the delay guesses and grid and says them',
              done.get('status') == 'ok' and done['result']['options'] == {'delay_real_guess': 1.5, 'delay_imaginary_guess': 3, 'delay_grid': 40}, str(done))
        done = call(cmd='run.configure', delay_grid=0)
        check('W521: a delay grid of 0 is refused naming the argument', done.get('status') == 'error' and 'delay_grid' in done.get('error', ''), str(done))
        done = call(cmd='run.configure', bandlo=2)
        check('W521: bandlo refused with a method that cannot be banded, nothing set',
              done.get('status') == 'error' and 'bandlo' in done.get('error', ''), str(done))
        done = call(cmd='run.configure', method='cvode', total_time=7, bandlo=2, bandup=3)
        check('W521: with CVODE the band is set together with the method',
              done.get('status') == 'ok' and done['result']['options'].get('bandlo') == 2 and done['result']['options'].get('bandup') == 3
              and done['result']['options'].get('total_time') == 7, str(done))
        done = call(cmd='run.configure', method='euler', vmaxpts=100)
        check('W521: a refused extra takes the whole call back (the method stays CVode)',
              done.get('status') == 'error' and 'vmaxpts' in done.get('error', ''), str(done))
    finally:
        stop_server(p, r, snd)

    p, r, snd, call = session('voltex1.odex')
    try:
        done = call(cmd='run.configure', vmaxpts=5000)
        check('W521: run.configure sets the Volterra points',
              done.get('status') == 'ok' and done['result']['options'] == {'vmaxpts': 5000}, str(done))
        done = call(cmd='run.configure', delay_grid=10)
        check('W521: a delay grid is refused for a model with no delays',
              done.get('status') == 'error' and 'delay_grid' in done.get('error', ''), str(done))
    finally:
        stop_server(p, r, snd)


check_numerics_extras()


def check_recursive_user_functions():
    """W387: a user function that recurses without end stops the run with its file and line,
    preserving already-stored rows, while terminating recursion (e.g. test.odex) runs cleanly."""
    with tempfile.TemporaryDirectory(prefix='w387') as folder:
        # 1. Direct recursion probe: f(x)=f(x)+1, x1'=-f(x1)
        probe = os.path.join(folder, 'probe.ode')
        with open(probe, 'w') as f:
            f.write("f(x)=f(x)+1\nx1'=-f(x1)\ndone\n")
        s = Server(args.server, probe)
        try:
            s.collect(is_done)
            s.send(cmd='run.initial')
            evs, _ = s.collect(is_done)
            errors = [e for e in evs if e.get('error')]
            check('W387: direct recursion in server mode stops with one placed error',
                  len(errors) == 1 and errors[0].get('line') == 4
                  and 'probe' in errors[0].get('file', '')
                  and errors[0].get('source') == 'fun f(x) = f(x)+1'
                  and "user function 'f' nests deeper than" in errors[0].get('error', '').lower(),
                  str(errors))
        finally:
            s.close()

        res_silent = subprocess.run([os.path.abspath(args.server), probe, '--silent'],
                                    cwd=folder, capture_output=True, text=True, timeout=30 * SLOW)
        check('W387: direct recursion in --silent mode exits 1 with placed error and no segfault',
              res_silent.returncode == 1 and 'probe.odex:4' in res_silent.stderr
              and "user function 'f' nests deeper than" in res_silent.stderr.lower(),
              f'rc={res_silent.returncode}, stderr={res_silent.stderr}')

        # 2. Mutual recursion: f(x)=g(x), g(x)=f(x), x1'=-f(x1)
        mutual = os.path.join(folder, 'mutual.ode')
        with open(mutual, 'w') as f:
            f.write("f(x)=g(x)\ng(x)=f(x)\nx1'=-f(x1)\ndone\n")
        s = Server(args.server, mutual)
        try:
            s.collect(is_done)
            s.send(cmd='run.initial')
            evs, _ = s.collect(is_done)
            errors = [e for e in evs if e.get('error')]
            check('W387: mutual recursion in server mode stops with one placed error',
                  len(errors) == 1 and 'mutual' in errors[0].get('file', '')
                  and errors[0].get('line') in (4, 5)
                  and "nests deeper than" in errors[0].get('error', '').lower(),
                  str(errors))
        finally:
            s.close()

        res_mutual = subprocess.run([os.path.abspath(args.server), mutual, '--silent'],
                                    cwd=folder, capture_output=True, text=True, timeout=30 * SLOW)
        check('W387: mutual recursion in --silent mode exits 1 with placed error',
              res_mutual.returncode == 1 and 'mutual.odex:' in res_mutual.stderr
              and "nests deeper than" in res_mutual.stderr.lower(),
              f'rc={res_mutual.returncode}, stderr={res_mutual.stderr}')

        # 3. Preserves stored rows before recursion error:
        # f(x, s) recurses only when s > 0.5
        partial = os.path.join(folder, 'partial.odex')
        with open(partial, 'w') as f:
            f.write(versioned("fun f(x, s) = if s>0.5 then f(x, s)+1 else x\nx' = -f(x, t)\noptions { integration: { total_time: 2, dt: 0.1 } }\n"))
        s = Server(args.server, partial)
        try:
            s.collect(is_done)
            s.send(cmd='run.initial')
            evs, _ = s.collect(is_done)
            errors = [e for e in evs if e.get('error')]
            state = next((e for e in reversed(evs) if e.get('ev') == 'session.state'), {})
            check('W387: recursion stops run and preserves stored rows',
                  len(errors) == 1 and 'nests deeper than' in errors[0].get('error', '').lower()
                  and state.get('rows', 0) >= 5, f'errors={errors}, rows={state.get("rows")}')
        finally:
            s.close()

        # 4. What no caller takes is shown when the command ends (ui_json.cpp):
        # the direction field's grid stops at the first call nested too deep
        field = os.path.join(folder, 'field.odex')
        with open(field, 'w') as f:
            f.write(versioned("fun f(x) = f(x)+1\nx' = -f(x)\ny' = x\n"
                    "options { plot: { curves: [ { x: x, y: y } ], axes.x_min: -1, axes.x_max: 1, axes.y_min: -1, axes.y_max: 1 } }\n"))
        s = Server(args.server, field)
        try:
            s.collect(is_done)
            s.send(cmd='direction_field.compute', grid=10)
            evs, _ = s.collect(is_done)
            errors = [e for e in evs if e.get('error')]
            check('W387: a direction field nested too deep shows one placed error when the command ends',
                  len(errors) == 1 and errors[0].get('line') == 2
                  and 'nests deeper than' in errors[0].get('error', ''), str(errors))
        finally:
            s.close()

        # 5. Terminating recursion: examples/ode/test.odex (factorial) loads and runs
        test_odex = os.path.abspath('examples/ode/test.odex')
        s = Server(args.server, test_odex)
        try:
            s.collect(is_done)
            s.send(cmd='run.initial')
            evs, _ = s.collect(is_done)
            errors = [e for e in evs if e.get('error')]
            state = next((e for e in reversed(evs) if e.get('ev') == 'session.state'), {})
            check('W387: test.odex terminating recursion runs without error',
                  len(errors) == 0 and state.get('rows', 0) > 0, f'errors={errors}, rows={state.get("rows")}')
        finally:
            s.close()

        res_test = subprocess.run([os.path.abspath(args.server), test_odex, '--silent'],
                                  cwd=folder, capture_output=True, text=True, timeout=30 * SLOW)
        check('W387: test.odex runs cleanly in --silent',
              res_test.returncode == 0, f'rc={res_test.returncode}, stderr={res_test.stderr}')


check_recursive_user_functions()
check_equilibrium_settings()
check_run_registry()
check_stops()
check_autox_stops()
check_autox_global_ends()
check_autox_closed_branch()
check_autox_range_branch()
check_autox_starts()
check_script_refused_run()
check_script_opens_window()
check_script_repeated_run()
check_script_hopf_cycles_replace()
check_autox_two_parameter_starts()
check_autox_periodic_start_kind()
check_autox_frozen_time()
check_autox_directions()
check_autox_branch_jobs()
check_autox_registry()
check_fit_stops()
check_event_count_note()
check_autox_restart_file_stops()
check_autox_multiplier_note()
check_autox_singular_pivot()
check_autox_first_point_stability()
check_autox_orbit_first_points()
check_autox_not_applicable()

print('server checks: %d checks, %s' % (check.checks, 'all passed' if check.failures == 0 else '%d failed' % check.failures))
sys.exit(1 if check.failures else 0)
