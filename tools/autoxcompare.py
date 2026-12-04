#!/usr/bin/env python3
"""W299/#357: one autoX numerical baseline for every platform.

Descriptions use W306's run vocabulary, not recorded keys. Only execute_run
translates it to today's menus. Every model runs at 1 and at auto threads, JOBS models at
once (tools/jobs.sh) at 1 thread and half as many at auto; the report is in description order.
No elapsed-time assertion: completion is done; TIMEOUT is only a hang guard.
"""
import argparse
import cmath
import csv
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from xppclient import Checker, SLOW, Server, is_ask, is_done, open_autox, placed, run_any

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'tests/autox'
# Mu26's 40-point, 28-state fold curves take minutes at one thread (W436).
# Match the reference driver's hang guard; never a numerical acceptance criterion.
TIMEOUT = 600 * SLOW
DIAGRAM_MEMBER = 'autox/diagram.csv'  # the session file's diagram (core/xpp_session_autox.h)
HOMCONT = ('homoclinic', 'heteroclinic')
KINDS = {'equilibrium', 'periodic', 'two_parameter', 'fixed_period', 'bvp', *HOMCONT}
# the per-run options a description may give: autoX's options by their names (core/autox_options.cpp)
NUMERICS = ('step.initial', 'step.min', 'step.max', 'limits.steps', 'output.every', 'limits.parameter_min', 'limits.parameter_max',
            'mesh.intervals', 'mesh.collocation_points', 'newton.parameter_tolerance', 'newton.state_tolerance', 'newton.special_point_tolerance',
            'max_branch_switches', 'one_way_branch_switch', 'output.detail', 'step.adapt_every', 'follow_all_branches')
OUTPUT_DETAILS = ('none', 'little', 'normal', 'start_jacobian', 'extensive', 'debugging')


class Diagram:
    """The stored points' labels and types, independently of event batching:
    what a run's start by type and index needs. `runs` keeps each finished run's own points as that run
    left them: a later run on other axes (a two-parameter curve) redraws the diagram and its events label
    only what it plots, but a start grabs a point by its label from the run that found it."""
    def __init__(self):
        self.points = []
        self.runs = {}
        # W454: a run sent without diagram data stores points this object has not read (their number is known from
        # the branch's own end, their labels only from the session file): `unread` of them lie after `points`.
        self.unread = 0

    @property
    def size(self):
        return len(self.points) + self.unread

    def apply(self, events):
        for e in events:
            if e.get('ev') != 'autox.diagram' or e.get('view') != 'diagram_1':
                continue
            if e['op'] == 'reset':
                del self.points[e['keep']:]
            elif e['op'] == 'add':
                if not 0 <= e['from'] <= len(self.points):
                    raise ValueError('noncontiguous diagram: ' + str(e['from']))
                del self.points[e['from']:]
                for r in e['runs']:
                    labs = {i: (lab, code_of(sym)) for i, lab, sym in r.get('lab', [])}
                    self.points += [dict(zip(('lab', 'sym'), labs.get(i, (0, ''))))
                                    for i in range(len(r['x']))]
        return self


def members(value, allowed, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise ValueError('expected fields %s (required %s), got %s' % (allowed, required, value))


def finite(value, name, integer=False, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('%s must be finite: %s' % (name, value))
    if (integer and int(value) != value) or (positive and value <= 0):
        raise ValueError('%s has an invalid value: %s' % (name, value))


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate field: ' + key)
        result[key] = value
    return result


def read_description(path):
    d = codes_of_types(json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=no_duplicates))
    members(d, ('model', 'reason', 'parameters', 'initial_conditions', 'runs', 'skip', 'differences', 'curve_runs_on', 'same_diagram_as', *REFERENCE_SKIPS.values()), ('model', 'reason'))
    model = ROOT / d['model']
    if model.resolve().parent not in (ROOT / 'examples/tstauto', ROOT / 'examples/ode', ROOT / 'tools/models') or not model.is_file():
        raise ValueError('model must be a file in examples/tstauto, examples/ode or tools/models')
    if not isinstance(d['reason'], str) or not d['reason'].strip():
        raise ValueError('reason must explain the runs')
    for kind in ('parameters', 'initial_conditions'):
        for name, value in d.get(kind, {}).items():
            finite(value, name)
    if 'skip' in d:
        if not isinstance(d['skip'], str) or not d['skip'].strip() or 'runs' in d:
            raise ValueError('skip needs a reason and cannot also have runs')
        return d
    if not isinstance(d.get('runs'), list) or not d['runs']:
        raise ValueError('runs must be a nonempty list')
    names = set()
    for r in d['runs']:
        members(r, ('name', 'kind', 'start', 'parameter', 'parameters', 'autox', 'switch', 'skip', 'xppaut_skip', 'expected_error', 'connection', 'marks', 'ends_unconverged'),
                ('name', 'kind', 'start', 'autox'))
        if not isinstance(r['name'], str) or not r['name'] or r['name'] in names or r['kind'] not in KINDS:
            raise ValueError('invalid run name or kind: ' + str(r))
        if 'expected_error' in r and (not isinstance(r['expected_error'], str) or not r['expected_error'].strip()):
            raise ValueError('expected_error must name the error')
        st = r['start']
        if not isinstance(st, dict):
            raise ValueError('start must be an object')
        if st.get('state') == 'current':
            members(st, ('state', 'settle', 'orbit', 'step'), ('state',))
            if 'settle' in st:
                finite(st['settle'], 'settle', positive=True)
            if 'orbit' in st:
                if 'settle' not in st:
                    raise ValueError('orbit is integrated after a settle')
                finite(st['orbit'], 'orbit', positive=True)
            if 'step' in st:
                if 'settle' not in st:
                    raise ValueError('step is the step of a settle')
                finite(st['step'], 'step', positive=True)
        else:
            members(st, ('run', 'type', 'index'), ('run', 'type', 'index'))
            if st['run'] not in names or st['type'] not in ('EP', 'LP', 'HB', 'BP', 'PD', 'TR', 'UZ', 'MX'):
                raise ValueError('start must name an earlier run and point type')
            finite(st['index'], 'index', integer=True, positive=True)
        names.add(r['name'])
        marks = r.get('marks', [])
        if not isinstance(marks, list):
            raise ValueError('marks must be a list of [parameter name, value] pairs')
        for mark in marks:
            if (not isinstance(mark, list) or len(mark) != 2 or
                    not isinstance(mark[0], str) or not mark[0].strip()):
                raise ValueError('mark must be a [parameter name, value] pair')
            finite(mark[1], 'mark value')
        if r['kind'] in HOMCONT:
            connection = r.get('connection')
            members(connection, ('left', 'right', 'nunstab', 'nstab'), ('left', 'right', 'nunstab', 'nstab'))
            for side in ('left', 'right'):
                if not isinstance(connection[side], list) or not connection[side]:
                    raise ValueError('connection equilibria must be nonempty lists')
                for v in connection[side]:
                    finite(v, side)
            if len(connection['left']) != len(connection['right']):
                raise ValueError('connection equilibria must have equal dimensions')
            for key in ('nunstab', 'nstab'):
                finite(connection[key], key, integer=True, positive=True)
            if connection['nunstab'] + connection['nstab'] != len(connection['left']):
                raise ValueError('connection dimensions must span the phase space')
        elif 'connection' in r:
            raise ValueError('connection options require HomCont')
        if r['kind'] in ('two_parameter', 'fixed_period', *HOMCONT):
            if not isinstance(r.get('parameters'), list) or len(r['parameters']) != 2 or len(set(r['parameters'])) != 2:
                raise ValueError('two-parameter run needs two distinct parameters')
        elif not isinstance(r.get('parameter'), str) or not r['parameter']:
            raise ValueError('run needs its parameter')
        members(r['autox'], NUMERICS, ('step.initial', 'limits.steps', 'output.every', 'limits.parameter_min', 'limits.parameter_max', 'mesh.intervals', 'step.min', 'step.max'))
        for k, v in r['autox'].items():
            if k == 'output.detail':
                continue
            if k in ('one_way_branch_switch', 'follow_all_branches'):
                if not isinstance(v, bool):
                    raise ValueError(k + ' must be boolean')
                continue
            finite(v, k, integer=k in ('limits.steps', 'output.every', 'mesh.intervals', 'mesh.collocation_points', 'max_branch_switches'))
        a = r['autox']
        if not 0 < a['step.min'] <= abs(a['step.initial']) <= a['step.max'] or a['limits.parameter_min'] >= a['limits.parameter_max']:
            raise ValueError('invalid continuation step or parameter range')
        if any(a[k] < 1 for k in ('limits.steps', 'output.every', 'mesh.intervals')):
            raise ValueError('limits.steps, output.every and mesh.intervals must be positive')
        if ('mesh.collocation_points' in a and not 2 <= a['mesh.collocation_points'] <= 7
                or 'output.detail' in a and a['output.detail'] not in OUTPUT_DETAILS
                or 'max_branch_switches' in a and a['max_branch_switches'] < 0
                or 'step.adapt_every' in a and a['step.adapt_every'] not in (0, 1)
                or any(a[k] <= 0 for k in ('newton.parameter_tolerance', 'newton.state_tolerance', 'newton.special_point_tolerance') if k in a)):
            raise ValueError('invalid autoX option (docs/protocol.md autoX options): ' + str(a))
        for field in ('skip', 'xppaut_skip'):
            if field in r and (not isinstance(r[field], str) or not r[field].strip()):
                raise ValueError('run %s needs its reason' % field)
        if 'switch' in r and not isinstance(r['switch'], bool):
            raise ValueError('switch must be boolean')
        if 'ends_unconverged' in r and not isinstance(r['ends_unconverged'], bool):
            raise ValueError('ends_unconverged must be boolean')
    if all('skip' in r for r in d['runs']):
        raise ValueError('no runnable continuations; use a model skip with its reason')
    traced = set()
    for k in d.get('differences', ()):
        members(k, ('reference', 'run', 'side', 'type', 'index', 'cause', 'quantity'), ('reference', 'run', 'side', 'type', 'index', 'cause'))
        if (k['reference'] not in TRACEABLE or k['run'] not in names or k['side'] not in ('ours', 'reference')
                or k['type'] not in ('EP', *BIFURCATIONS.values(), *CODIM_TWO) or not isinstance(k['cause'], str) or not k['cause'].strip()):
            raise ValueError('invalid traced difference: ' + str(k))
        finite(k['index'], 'index', integer=True, positive=True)
        if k.get('quantity') in CURVE_QUANTITIES:
            # W566: a curve's sample (index counts from 1 on its side) off the other curve in that quantity: of the start, an EP
            if k['type'] != 'EP':
                raise ValueError('a curve difference is of a start sample, type EP: ' + str(k))
        elif 'quantity' in k and (k['side'] != 'ours' or k['quantity'] not in POINT_QUANTITIES):
            raise ValueError('quantity difference must name an ours point and a compared quantity: ' + str(k))
        key = tuple(k[x] for x in ('reference', 'run', 'side', 'type', 'index')) + (k.get('quantity'),)
        if key in traced:
            raise ValueError('duplicate traced difference: ' + str(k))
        traced.add(key)
    # a reference's run that stops short of ours (it reversed or ended: XPPAUT's marked Mu26 runs): our curve beyond where it
    # stops is not on its curve, and the samples of ours off its curve are this difference, one entry per reference run
    run_curves = set()
    for k in d.get('curve_runs_on', ()):
        members(k, ('reference', 'run', 'cause'), ('reference', 'run', 'cause'))
        if (k['reference'] not in TRACEABLE or k['run'] not in names or not isinstance(k['cause'], str) or not k['cause'].strip()
                or (k['reference'], k['run']) in run_curves):
            raise ValueError('invalid or duplicate curve_runs_on: ' + str(k))
        run_curves.add((k['reference'], k['run']))
    return d


def completed(s, command=None):
    if command:
        s.send(**command)
    events, end = s.collect(lambda e: is_done(e) or is_ask(e), timeout=TIMEOUT)
    ensure_completed(events, end)
    return events


def ensure_completed(events, end):
    errors = [placed(e) or str(e) for e in events if e.get('error') or e.get('ev') in ('bad', 'eof', 'ask')]
    if end is None or errors:
        raise RuntimeError('; '.join(errors) or 'command did not complete (safety timeout)')


def set_values(s, values):
    """Parameters and initial conditions as their commands: `value.set_parameters` for the parameters, `initial_conditions.set` for the states"""
    # to 16 significant digits, as the baselines were made (the old `set` took a value's text that way)
    parameters = {v['name']: float('%.16g' % v['value']) for v in values if v['kind'] == 'par'}
    states = {v['name']: float('%.16g' % v['value']) for v in values if v['kind'] == 'ic'}
    if parameters:
        completed(s, dict(cmd='value.set_parameters', values=parameters))
    if states:
        completed(s, dict(cmd='initial_conditions.set', values=states))


def restore_start(s, r, values, ranges):
    """A run from the current state starts from the description's parameters and initial conditions, as
    AUTO-07p's STPNT starts each of its runs (tools/auto_reference.py): a run before it (`ranges`) left its
    last point's parameters in the model."""
    if r['start'].get('state') == 'current' and ranges and values:
        set_values(s, values)


def integrate(s, total, step=None):
    """The model's integration from its initial conditions for `total` time (`step`, when given): run.configure, then run.initial."""
    completed(s, dict(cmd='run.configure', total_time=total, **({'dt': step} if step is not None else {})))
    s.send(cmd='run.initial')
    events, end = s.collect(is_done, timeout=TIMEOUT)
    ensure_completed(events, end)
    return events


def settle(s, total, orbit=None, step=None):
    """Integrate for `total` and start from where it ends; then, when `orbit` is given, integrate that long from there: the
    settled state is on the cycle, so one period from it is the stored orbit a Periodic start takes (W603)."""
    events = integrate(s, total, step)
    state = next(e for e in reversed(events) if e.get('ev') == 'session.state')
    set_values(s, [dict(kind='ic', name=p[0], value=float(v)) for p, v in zip(state['ics'], state['now'])])
    if orbit is not None:
        integrate(s, orbit, step)


def execute_run(s, r, diagram, ranges, diagram_data=True):
    """One description's run as the registry's commands: its options, then autox.run with its kind and start."""
    start = r['start']
    run = dict(cmd='autox.run', kind=r['kind'])
    if start.get('state') == 'current':
        if 'settle' in start:
            settle(s, start['settle'], start.get('orbit'), start.get('step'))
        if r['kind'] == 'equilibrium':
            run['replace_diagram'] = False
    else:
        if diagram.runs[start['run']] is None:
            read_unlabelled(s, diagram, ranges)
        points = [p for p in diagram.runs[start['run']] if p['sym'] == code_of(start['type'])]
        if len(points) < start['index']:
            raise ValueError('start point not found: ' + str(start))
        run['label'] = points[start['index'] - 1]['lab']
    pars = r.get('parameters', [r.get('parameter')])
    # W596: a description follows one branch, as it was written, unless it asks for follow_all_branches
    completed(s, dict(cmd='autox.configure_numerics', **{'follow_all_branches': False, **r['autox']}))
    marks = r.get('marks', [])
    completed(s, dict(cmd='autox.configure_marks', parameters=[m[0] for m in marks], values=[m[1] for m in marks]))
    diagram.apply(completed(s, dict(cmd='autox.configure_axes', parameter1=pars[0],
                                   **({'parameter2': pars[1], 'plot_type': 'two_parameter'} if len(pars) == 2 else {}))))
    if r.get('switch'):
        run['switch'] = True
    lo = diagram.size
    if 'connection' in r:
        c = r['connection']
        run.update(unstable_dimension=c['nunstab'], stable_dimension=c['nstab'], left_equilibrium=c['left'])
        if r['kind'] == 'heteroclinic':
            run['right_equilibrium'] = c['right']
    s.send(**run)
    events, end = s.collect(lambda e: is_done(e) or is_ask(e), timeout=TIMEOUT)
    if end is None:
        raise RuntimeError('autox.run did not complete (safety timeout)')
    result = [e for e in events if e.get('ev') != 'ask']
    if 'expected_error' in r:
        errors = [e for e in result if e.get('error')]
        if len(errors) != 1 or r['expected_error'] != errors[0]['error']:
            raise RuntimeError('expected error %r, got %s' % (r['expected_error'], errors))
        if not errors[0].get('file') or not errors[0].get('line'):
            raise RuntimeError('expected error has no source location')
        result.remove(errors[0])
    ensure_completed(result, events[-1] if events and is_done(events[-1]) else None)
    diagram.apply(events)
    stops = [e['stop'] for e in events if e.get('ev') == 'autox.info' and e.get('stop')]
    if not stops and 'expected_error' not in r:
        # An identical repeated branch can leave the info strip unchanged;
        # its change-only event then needs an explicit current-value request.
        current = completed(s, dict(cmd='events.subscribe', events=['autox.info', 'autox.options'], diagram=diagram_data))
        stops = [e['stop'] for e in current if e.get('ev') == 'autox.info' and e.get('stop')]
    if 'expected_error' not in r and (not stops or (stops[-1]['why'].startswith('noconv') and not r.get('ends_unconverged'))):
        raise RuntimeError('autoX failed to converge: ' + str(stops[-1:] or events[-3:]))
    if diagram_data:
        stored = len(diagram.points) - lo
    else:
        # W439/W454: the like-for-like timing row sends no diagram data, and the session is not saved after every
        # branch (a save writes the whole diagram; a branch repeated 87 times cost minutes). A branch's own end
        # (`stop.pt`) says how many points it stored, except for a cycle curve (a two-parameter run from a point of
        # cycles stores five more than it numbers): that kind counts the saved file. A grab reads the labels from the
        # file only when the run it grabs from has none yet, and compute checks the counts against the whole diagram
        # once, at its end.
        stored = (stops[-1]['pt'] if stops and numbered_points(r) else saved_count(s) - lo)
        diagram.unread += stored
    if stored <= 0 and 'expected_error' not in r:  # a run refused before its first step (W857, #938) stores none
        raise RuntimeError('autoX stored no points for ' + r['name'])
    if stored < 0:
        raise RuntimeError('autoX stored fewer points than before for ' + r['name'])
    ranges[r['name']] = lo, lo + stored
    diagram.runs[r['name']] = [dict(p) for p in diagram.points[lo:]] if not diagram.unread else None
    return events


def numbered_points(r):
    """Whether a run's last point number (`stop.pt`) is the number of points it stored."""
    return r['kind'] != 'two_parameter' or code_of(r['start'].get('type', '')) == 'HB'


def read_unlabelled(s, diagram, ranges):
    """Read the saved diagram's labels and types for the points sent without data, and give every finished run
    its own points."""
    rows = diagram_rows(saved_member(s))
    check_size(len(rows), diagram)
    diagram.points = [dict(lab=int(p['lab']), sym=code_of(p['itp'])) for p in rows]
    diagram.unread = 0
    for name, (lo, hi) in ranges.items():
        if diagram.runs.get(name) is None:
            diagram.runs[name] = [dict(p) for p in diagram.points[lo:hi]]


def saved_member(s):
    """The session file's diagram member (autox/diagram.csv), CRs removed."""
    name = 'baseline.snapx'
    completed(s, dict(cmd='session.save_as', file=name, data=False))
    path = os.path.join(s.run, name)
    with zipfile.ZipFile(path) as z:
        member = z.read(DIAGRAM_MEMBER).replace(b'\r\n', b'\n')
    os.remove(path)
    return member


def run_files(s):
    """autoX's .b, .s and .d files the runs so far left in the session's scratch folder (CRs removed), by extension"""
    files = {}
    for folder in s.autox_dirs():
        for name in os.listdir(folder):
            for extension in ('.b', '.s', '.d'):
                if name.endswith(extension):
                    with open(os.path.join(folder, name), 'rb') as f:
                        files[extension] = f.read().replace(b'\r\n', b'\n')
    return files


def point_count(data):
    """How many points a saved diagram holds: its lines but the branch constants and the header."""
    return sum(1 for line in data.splitlines() if not line.startswith(b'branch,')) - 1


def saved_count(s):
    return point_count(saved_member(s))


def check_size(count, diagram):
    if diagram.unread and count != diagram.size:
        raise RuntimeError('the saved diagram holds %d points, the branches ended at %d' % (count, diagram.size))


def session_diagram(s):
    """The diagram as the session file keeps it (autox/diagram.csv): every
    point's parameters, states, extremes and eigenvalues, each number
    written to round-trip exactly, where the diagram events carry only the
    plotted coordinates to seven digits."""
    data = saved_member(s)
    for point, row in enumerate(diagram_rows(data)):
        for key,value in row.items():
            # Calculation, curve and point type metadata are names; the core reader checks their vocabulary.
            if key in ('calc', 'flag2', 'itp'):
                continue
            # A steady state has no period: nan, the diagram's "not applicable" (W858, #939).
            if key == 'per' and value == 'nan':
                continue
            for item in value.split(';') if key in ('continued','values') else [value]:
                finite(float(item), 'diagram point %d %s' % (point,key))
    return data


def compute(binary, d, threads, *, env=None, run=None, diagram_data=True, jacobian=None, observer=None):
    s = Server(binary, ROOT / d['model'], env=env, run=run)
    try:
        if observer:
            observer.created(s)
        completed(s)
        if jacobian is not None:
            completed(s, dict(cmd='set', kind='num', name='jacobian', text=jacobian))
        completed(s, dict(cmd='settings.configure', group='general', values={'threads': '"auto"' if threads == 'auto' else str(threads)}))
        # Subscription returns the current options even when a repeated
        # threads=1 assignment changed nothing and emitted no change event.
        events = completed(s, dict(cmd='events.subscribe', events=['autox.info', 'autox.options'], diagram=diagram_data))
        setting = next(e for e in reversed(events) if e.get('ev') == 'autox.options')
        if setting['threads'] != threads:
            raise RuntimeError('thread option was not applied')
        values = [dict(kind=kind, name=k, value=v) for group, kind in
                  (('parameters', 'par'), ('initial_conditions', 'ic')) for k, v in d.get(group, {}).items()]
        if values:
            set_values(s, values)
        diagram = Diagram().apply(open_autox(s))
        if observer:
            observer.ready(s)
        ranges = {}
        for r in d['runs']:
            if 'skip' not in r:
                restore_start(s, r, values, ranges)
                events = execute_run(s, r, diagram, ranges, diagram_data=diagram_data)
                # autoX refines an inexact steady-state start by Newton (autoxinfo's start_refined, W495): that start is
                # not the one AUTO-07p starts from, so the reference comparison leaves its first point out
                infos = [e for e in events if e.get('ev') == 'autox.info' and 'start_refined' in e]
                r['start_refined'] = bool(infos and infos[-1]['start_refined'])
                if observer:
                    observer.finished(s, r, events, ranges)
        data = session_diagram(s)
        check_size(point_count(data), diagram)
        return data, diagram.size, setting['threads_auto'], ranges
    finally:
        s.close()
        if s.proc.returncode and sys.exc_info()[0] is None:
            raise RuntimeError('server exited %s: %s' % (s.proc.returncode, ''.join(s.log)[-1500:]))


# --- W300/#358: the special points compared with other programs' -----------------
# A reference file beside a diagram holds another program's special points for the
# same problem, written by tools/auto_reference.py on a machine that has the programs:
# `.auto07p` is AUTO-07p 0.9.4's, `.xppaut` XPPAUT 8.0's (its autoX window driven with
# xdotool on Xvfb). They are compared here, from the committed files alone, matched by type and
# order. A missing or extra special point is a difference.
REFERENCES = {'.auto07p': 'AUTO-07p', '.xppaut': 'XPPAUT 8.0'}
# a description with no reference file says why in this field (an explicit reason, never silence)
REFERENCE_SKIPS = {'.auto07p': 'auto07p_skip', '.xppaut': 'xppaut_skip'}
REFERENCE_FORMAT = 1
# W578 (#643): the converged exact run of paper/benchmarks/comparison/continuation.py (W457), which judges xppautX's
# exact-Jacobian rows. No file holds it, and nothing here compares with it; a description's traced difference
# (differences, curve_runs_on) may name it, with the independent evidence that explains the difference
CONVERGED_REFERENCE = '.converged'
TRACEABLE = (*REFERENCES, CONVERGED_REFERENCE)
# xppautX writes a point's type as its name (core/autox_codes.h); the comparison works in the
# two-letter codes of AUTO-07p and XPPAUT, so each name maps to its code here, once. Several
# names share one code where both programs label the points alike (fold and cycle_fold: LP).
CODE_OF_NAME = {
    'regular': '', 'output': '', 'branch_point': 'BP', 'cycle_branch_point': 'BP', 'fold': 'LP',
    'cycle_fold': 'LP', 'hopf': 'HB', 'period_doubling': 'PD', 'neimark_sacker': 'TR', 'end': 'EP', 'user_point': 'UZ',
    'no_convergence': 'MX', 'bogdanov_takens': 'BT', 'cusp': 'CP', 'zero_hopf': 'ZH', 'generalized_hopf': 'GH',
    'resonance_1_1': 'R1', 'resonance_1_2': 'R2', 'resonance_1_3': 'R3', 'resonance_1_4': 'R4', 'fold_flip': 'LPD',
    'fold_neimark_sacker': 'LTR', 'flip_neimark_sacker': 'PTR', 'double_neimark_sacker': 'TTR',
    'snic': 'SNIC', 'homoclinic': 'HOC', 'heteroclinic': 'HEC', 'hopf_end': 'HBE', 'branch_closed': 'CL'}
# the ends of a branch that only xppautX names (W518, W604): AUTO-07p and XPPAUT end that branch at MX or the
# step limit, or go on past the Hopf point or round the closed branch, a branch end like EP, which a comparison of
# special points leaves out (docs/auto-references.md)
GLOBAL_ENDS = ('SNIC', 'HOC', 'HEC', 'HBE', 'CL')


def automatic_threads(binary, model, *, env=None):
    """The count autoX gives "auto" (autox.options' threads_auto) for the CPUs this process may run on (W817): a server
    loads the model and runs nothing, so the caller's affinity is what it reads (W843)."""
    s = Server(binary, ROOT / model, env=env)
    try:
        completed(s)
        events = completed(s, dict(cmd='events.subscribe', events=['autox.options'], diagram=False))
        return next(e for e in reversed(events) if e.get('ev') == 'autox.options')['threads_auto']
    finally:
        s.close()


def code_of(name):
    """the two-letter code of a point type's name (xppautX's files and protocol); the code itself passes (a description built in Python may hold either); a name it does not know is an error"""
    if name in CODE_OF_CODE:
        return name
    name = name.split('_from_')[0]  # a composite (fold_flip_from_fold) names its kind first
    if name not in CODE_OF_NAME:
        raise ValueError('not an autoX point type name: %r' % (name,))
    return CODE_OF_NAME[name]


CODE_OF_CODE = frozenset(CODE_OF_NAME.values())


def codes_of_types(value):
    """a description with its point types (every 'type' member) read as the codes the comparison uses"""
    if isinstance(value, dict):
        return {k: code_of(v) if k == 'type' and isinstance(v, str) else codes_of_types(v) for k, v in value.items()}
    if isinstance(value, list):
        return [codes_of_types(v) for v in value]
    return value


# the types a reference point can have: the problem's own special points, then the codim-2
# points of a two-parameter curve (AUTO-07p's TY names: Bogdanov-Takens, cusp, zero-Hopf,
# generalised Hopf; the cycles' strong resonances R1-R4, fold-flip, fold-torus, ...)
SPECIAL_TYPES = ('EP', 'MX', 'BP', 'LP', 'HB', 'PD', 'TR', 'UZ')
CODIM_TWO = ('BT', 'CP', 'ZH', 'GH', 'R1', 'R2', 'R3', 'R4', 'LPD', 'LTR', 'PTR', 'TTR')
# the type of a stored point (itp, core/autox_nox.h) that both programs label a special point
BIFURCATIONS = {1: 'BP', 2: 'LP', 3: 'HB', -4: 'UZ', 5: 'LP', 6: 'BP', 7: 'PD', 8: 'TR',
                -21: 'BT', -22: 'CP', -23: 'ZH', -31: 'BT', -32: 'GH', -33: 'ZH',
                **{-10 * start - 5 - i: kind for start in (2, 5, 7, 8)
                   for i, kind in enumerate(('R1', 'R2', 'R3', 'R4'))},
                28: 'LPD', 78: 'LPD', 23: 'LTR', 83: 'LTR', 77: 'PTR', 87: 'PTR', 88: 'TTR'}
# A traced numerical discrepancy names one compared quantity; labels remain checked.
POINT_QUANTITIES = ('par', 'par2', 'norm', 'period', 'spectrum')
POINT_FIELDS = ('type', 'branch', 'label', 'point', 'par', 'norm', 'period', 'spectrum', 'values')
# Newton's convergence test of both codes (autox_lib1.c solvae, ae.f90 stepae) stops on a
# relative change below EPSL for the parameter and EPSU for the state, so a computed
# point is that close to the solution of its discretised equations
NEWTON_TOLERANCE = 2
# autoX's Jacobian is a forward difference of the right-hand side with step HMACH*(1+|u|)
# (HMACH = 1e-7): the eigenvalues of that Jacobian carry its truncation error relative to
# the Jacobian's own size
FINITE_DIFFERENCE = 1e-7
# AUTO-07p's diagnostics file prints an eigenvalue or multiplier with six significant digits
PRINTED = 5e-6
# XPPAUT's b-file curves use %14.5E (autox_lib1.c:3035-3041), six significant digits.
XPPAUT_CURVE_DIGITS = 6


def read_reference(path, d):
    """A reference file, strictly (checked_reference)."""
    ref = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=no_duplicates)
    return checked_reference(ref, next(s for s in REFERENCES if path.name.endswith(s)), d)


def checked_reference(ref, suffix, d):
    """A reference (a file's, or one a driver just made), strictly: its format, the description's model and runs. It holds
    every run, a skipped one too (kept for the card its reason names), and gives back the runs that are compared."""
    members(ref, ('format', 'source', 'model', 'runs'), ('format', 'source', 'model', 'runs'))
    # one curve format per program (W539): an .auto07p sample is [par, par2, norm, period], an .xppaut one [par, par2, norm]
    width = 4 if suffix == '.auto07p' else 3
    runs = d['runs']
    if ref['format'] != REFERENCE_FORMAT or ref['model'] != d['model'] or not isinstance(ref['source'], str):
        raise ValueError('format, source or model does not match the description')
    if [r.get('name') for r in ref['runs']] != [r['name'] for r in runs]:
        raise ValueError('runs %s, the description has %s' % ([r.get('name') for r in ref['runs']], [r['name'] for r in runs]))
    for r, dr in zip(ref['runs'], runs):
        curve = dr['kind'] in ('two_parameter', *HOMCONT)  # a curve's file holds its parameters, its samples and its second value
        axes = 'parameters' if curve else 'parameter'
        members(r, ('name', axes, 'unavailable', 'points', 'curve'), ('name', axes, 'points'))
        if r[axes] != dr.get(axes) or not isinstance(r['points'], list):
            raise ValueError('run %s: %s or points' % (r['name'], axes))
        if 'unavailable' in r and not (isinstance(r['unavailable'], str) and r['unavailable'].strip()):
            raise ValueError('run %s: unavailable needs its reason' % r['name'])
        if 'unavailable' not in r:  # every run the driver wrote holds its curve (W577: a one-parameter run's too), a reference without it is stale
            if not isinstance(r.get('curve'), list) or len(r['curve']) < 2:
                raise ValueError('run %s: a curve of at least two samples' % r['name'])
            for sample in r['curve']:
                if not isinstance(sample, list) or len(sample) != width:
                    raise ValueError('run %s: curve sample %s is not a %d-value sample of this program' % (r['name'], sample, width))
                for v in sample:
                    finite(v, 'curve sample')
            if width == 4:  # the period is kept apart: the curve comparison reads [par, par2, norm]
                r['curve_period'] = [s[3] for s in r['curve']]
                r['curve'] = [s[:3] for s in r['curve']]
        for p in r['points']:
            members(p, POINT_FIELDS + (('par2',) if curve else ()), POINT_FIELDS + (('par2',) if curve else ()))
            if p['type'] not in SPECIAL_TYPES + CODIM_TWO or p['spectrum'] not in ('', 'eigenvalue', 'multiplier'):
                raise ValueError('run %s: point %s' % (r['name'], p))
            finite(p['par'], 'par')
            if curve:
                finite(p['par2'], 'par2')
            finite(p['norm'], 'norm')
            if p['period'] is not None:
                finite(p['period'], 'period')
            if not isinstance(p['values'], list) or not all(isinstance(v, list) and len(v) == 2 for v in p['values']):
                raise ValueError('run %s: spectrum of label %s' % (r['name'], p['label']))
    return {**ref, 'runs': [r for r, dr in zip(ref['runs'], runs) if 'skip' not in dr]}


def read_references(descriptions):
    """{description: {suffix: reference}}: every reference file read and checked against its
    description; a description that is not skipped has each program's file or its reason for
    having none; a file without a description is refused."""
    found = {suffix: {p.name[:-len(suffix)] for p in BASE.glob('*' + suffix)} for suffix in REFERENCES}
    refs = {name: {} for name in descriptions}
    for suffix, names in found.items():
        for name in sorted(names):
            d = descriptions.get(name)
            path = BASE / (name + suffix)
            if d is None or 'skip' in d:
                raise ValueError('%s: no runnable description %s.json' % (path.relative_to(ROOT), name))
            try:
                refs[name][suffix] = read_reference(path, d)
            except (ValueError, TypeError, KeyError, AttributeError) as e:
                raise ValueError('%s: %s' % (path.relative_to(ROOT), e)) from e
    for name, d in descriptions.items():
        for suffix, field in REFERENCE_SKIPS.items():
            if 'skip' in d:
                continue
            has_file, reason = name in found[suffix], d.get(field)
            if has_file == (reason is not None) or (reason is not None and not (isinstance(reason, str) and reason.strip())):
                raise ValueError('%s: needs either %s%s or a %s reason, not both or neither' % (name, name, suffix, field))
    return refs


def reference_spectrum(p):
    """A reference point's spectrum as the diagram stores it, sorted, and the size of its
    eigenvalues: XPPAUT's diagram keeps the multiplier e^lambda of an equilibrium's eigenvalue
    lambda (so the stability circle is the unit circle; autox_evd.c send_eigen), a periodic orbit's
    Floquet multipliers as they are."""
    values = [complex(*v) for v in p['values']]
    size = max(abs(v) for v in values)
    if p['spectrum'] == 'eigenvalue':
        values = [cmath.exp(v) for v in values]
    return by_value((v.real, v.imag) for v in values), size


def diagram_rows(data):
    """Resolve branch constants and sparse continued values from the current diagram layout."""
    lines=data.decode('utf-8').splitlines()
    branches={}
    while lines and lines[0].startswith('branch,'):
        record=next(csv.reader([lines.pop(0)]))
        branches[record[1]]=record[2:]
    rows = list(csv.DictReader(lines))
    for row in rows:
        parameters=list(branches[row['branch']])
        for index,value in zip(row['continued'].split(';'),row['values'].split(';')):
            if int(index)<len(parameters): parameters[int(index)]=value
        for index,value in enumerate(parameters): row['par%d'%(index+1)]=value
        row['continued_parameter']=row['values'].split(';')[0]
        if ';' in row['values']:  # a two-parameter run continues two: the second, in the order of the run's parameters
            row['continued_parameter2']=row['values'].split(';')[1]
    return rows


def stored_rows(data, ranges):
    rows=diagram_rows(data)
    return {name: rows[lo:hi] for name, (lo, hi) in ranges.items()}


def by_value(values):
    """A spectrum in order of value. A conjugate pair's real parts agree only to rounding, so they are
    ordered by the real part rounded, then the imaginary part: the same order for both programs' pair."""
    return sorted(values, key=lambda v: (round(v[0], 9), v[1]))


def spectrum(row):
    n = sum(1 for k in row if k.startswith('evr'))
    return by_value((float(row['evr%d' % i]), float(row['evi%d' % i])) for i in range(1, n + 1))


def quantity(row, name):
    if name == 'spectrum':
        return spectrum(row)
    return float(row[{'par': 'continued_parameter', 'par2': 'continued_parameter2', 'norm': 'norm', 'period': 'per'}[name]])


def spread(a, b):
    """The distance between two values of a quantity: of two spectra, the largest between
    eigenvalues paired in order."""
    if isinstance(a, list):
        return max(abs(complex(*x) - complex(*y)) for x, y in zip(a, b))
    return abs(a - b)


def slope(rows, i, name, cycle=False):
    """The largest rate of change of a quantity per unit of the (parameter, norm) path length
    between the stored point i and its neighbours: a position error along the branch moves a
    quantity by at most this much per unit."""
    best = 0.0
    for j in (i - 1, i + 1):
        if 0 <= j < len(rows):
            coordinates = ('par', 'par2', 'norm') if cycle and 'continued_parameter2' in rows[i] and 'continued_parameter2' in rows[j] else ('par', 'norm')
            ds = math.hypot(*(quantity(rows[i], q) - quantity(rows[j], q) for q in coordinates))
            if ds > 0:
                best = max(best, spread(quantity(rows[i], name), quantity(rows[j], name)) / ds)
    return best


def labelled(rows, kind):
    """The special points a run stored, (symbol, index) in order: its start is an EP for an equilibrium or a
    boundary value problem."""
    points = []
    for i, r in enumerate(rows):
        symbol = code_of(r['itp'])
        if symbol and symbol != 'EP' and symbol not in GLOBAL_ENDS:
            points.append((symbol, i))
        elif i == 0 and symbol == 'EP' and kind in ('equilibrium', 'bvp', *HOMCONT):
            points.append(('EP', i))
    return points



def location_tolerance(auto):
    """The arclength within which autoX takes a zero as found (core/autox_lib1.cpp location_tolerance): EPSS (1 + sqrt(|DS DSMAX|))."""
    return auto.get('newton.special_point_tolerance', 1e-4) * (1 + math.sqrt(abs(auto['step.initial'] * auto['step.max'])))


def row_position(row):
    """A stored point's place: its parameters and norm."""
    return [quantity(row, q) for q in ('par', 'norm')] + ([quantity(row, 'par2')] if 'continued_parameter2' in row else [])


def coincident_sorted(points, positions, tolerance):
    """W587 (#652): special points, in their stored order, with the labels at one point as one set. Labels whose places
    (`positions`, one per point) lie within the location tolerance of the one before are one point, a torus curve's BP
    and R2 at its 1:2 resonance say: which a run stores first depends on which side its locations land (W585, W586), so
    within such a group they are in the order of their types (stable: one type's points keep their order). A point is
    labelled's (type, index) or a reference's dict."""
    def type_of(point):
        return point[0] if isinstance(point, tuple) else point['type']
    groups = []
    for point, place in zip(points, positions):
        if groups and math.dist(groups[-1][-1][1], place) <= tolerance:
            groups[-1].append((point, place))
        else:
            groups.append([(point, place)])
    return [point for g in groups for point, _ in sorted(g, key=lambda x: type_of(x[0]))]


def compare_run(rows, auto, kind, ref_points, who, known=(), compare_start=True):
    """Differences (strings) and measurements (quantity, point, difference, tolerance) of one run
    against a reference's special points. The tolerance of a quantity q at a special point:

      2 * EPSS*(1+DSMAX) * g  +  2 * EPS * (1+|q|)  [+ 2 * FD * (1+|q|) for an eigenvalue]

    The first term is the position error along the branch: both programs locate a special point
    by the secant method until the arclength step is below EPSS*(1+sqrt|DS*DSMAX|) (autox_lib1.c
    lcspae, ae.f90 lcspae), at most EPSS*(1+DSMAX); the two may differ by twice that, and g is
    the rate of change of q per unit of the (parameter, norm) path length measured from our own
    stored points around it (so the formula never allows more than the branch itself moves q).
    The second is the Newton convergence of each point (EPSL for the parameter, EPSU for the
    rest), twice. The third is the finite-difference Jacobian's accuracy. The tolerance is never
    widened to make a point pass: a difference beyond it is traced (docs/auto-references.md)."""
    epss, epsl, epsu = auto.get('newton.special_point_tolerance', 1e-4), auto.get('newton.parameter_tolerance', 1e-4), auto.get('newton.state_tolerance', 1e-4)
    loc = epss * (1 + auto['step.max'])
    # a branch that ends where it did not converge (MX) is the end of that branch, as the global ends are: the other programs' MX is a step limit or a failure of its own
    ours = [(symbol, i) for symbol, i in labelled(rows, kind) if symbol != 'MX']
    if not compare_start:
        ours = [(symbol, i) for symbol, i in ours if not (symbol == 'EP' and i == 0)]
    detected = (*BIFURCATIONS.values(), *(CODIM_TWO if kind == 'two_parameter' else ()))
    theirs = [p for p in ref_points if p['type'] in detected or (compare_start and p['type'] == 'EP' and p['point'] == 1)]
    tolerance = location_tolerance(auto)
    ours = coincident_sorted(ours, [row_position(rows[i]) for _, i in ours], tolerance)
    theirs = coincident_sorted(theirs, [[p['par'], p['norm']] + ([p['par2']] if p.get('par2') is not None else [])
                                        for p in theirs], tolerance)
    diffs = []
    dropped = {'ours': set(), 'reference': set()}
    numerical = {}
    # Indices count the original type occurrences, before any unmatched point is removed.
    for k in known:
        kinds = [t for t, _ in ours] if k['side'] == 'ours' else [p['type'] for p in theirs]
        at = [j for j, t in enumerate(kinds) if t == k['type']]
        if len(at) < k['index']:
            diffs.append('%s: traced difference not present any more, remove it: %s' % (who, k))
        elif 'quantity' in k:
            numerical[ours[at[k['index'] - 1]][1], k['quantity']] = k
        else:
            dropped[k['side']].add(at[k['index'] - 1])
    ours = [x for j, x in enumerate(ours) if j not in dropped['ours']]
    theirs = [x for j, x in enumerate(theirs) if j not in dropped['reference']]
    want, got = [p['type'] for p in theirs], [t for t, _ in ours]
    if want != got:
        return diffs + ['%s: special points %s, ours %s' % (who, want, got)], []
    measures = []
    for (t, i), p in zip(ours, theirs):
        # the first stored point of a run holds no spectrum (zeros: not computed, core/autox_stability.cpp)
        names = ['par', 'norm'] + (['par2'] if kind == 'two_parameter' and 'par2' in p else []) + (['period'] if (t == 'HB' or kind == 'periodic') and p['period'] is not None else []) \
            + (['spectrum'] if p['values'] and i else [])
        for q in names:
            a = quantity(rows[i], q)
            b, size = reference_spectrum(p) if q == 'spectrum' else (p[q], 0)
            if q == 'spectrum' and len(a) != len(b):
                diffs.append('%s %s spectrum: %d values, ours %d' % (who, t, len(b), len(a)))
                continue
            scale = max(abs(complex(*x)) for x in a) if q == 'spectrum' else abs(a)
            # a spectrum's error: its printed digits and the Jacobian's finite differences, relative to
            # the size of the eigenvalues, carried through e^lambda when that is what is stored
            tol = (2 * loc * slope(rows, i, q, kind == 'two_parameter' and p.get('spectrum') == 'multiplier') + NEWTON_TOLERANCE * (epsl if q in ('par', 'par2') else epsu) * (1 + scale)
                   + (NEWTON_TOLERANCE * (FINITE_DIFFERENCE + PRINTED) * (1 + size) * scale if q == 'spectrum' else 0))
            diff = spread(a, b)
            measures.append((q, '%s %d' % (t, i + 1), diff, tol))
            traced_quantity = numerical.pop((i, q), None)
            if traced_quantity is not None:
                if diff <= tol:
                    diffs.append('%s: traced difference not present any more, remove it: %s' % (who, traced_quantity))
            elif not diff <= tol:
                diffs.append('%s %s (stored point %d) %s: ours %s, reference %s, difference %.3g > tolerance %.3g'
                             % (who, t, i + 1, q, a, b, diff, tol))
    for k in numerical.values():
        diffs.append('%s: traced quantity was not compared: %s' % (who, k))
    return diffs, measures


def fit_segments(point, a, b, tolerances):
    """How well a sample matches every segment from a[i] to b[i] with its coordinate-wise tube (`tolerances`,
    one row of three bounds per segment): the largest fraction of a bound consumed, and the residual, at
    the point of the segment that keeps all three coordinates inside their bounds together (the closest
    such point when none does). All segments at once, each in the order of operations of one segment."""
    with np.errstate(divide='ignore', invalid='ignore'):
        along = (b - a) / tolerances
        length = along[:, 0] * along[:, 0] + along[:, 1] * along[:, 1] + along[:, 2] * along[:, 2]
        dot = (point - a) / tolerances * along
        t = np.where(length == 0, 0.0, np.minimum(1.0, np.maximum(0.0, (dot[:, 0] + dot[:, 1] + dot[:, 2]) / length)))
        lo, hi = np.zeros(len(a)), np.ones(len(a))
        for k in range(3):
            delta = b[:, k] - a[:, k]
            ends = [(point[k] - a[:, k] + sign * tolerances[:, k]) / delta for sign in (-1, 1)]
            moving = delta != 0
            off = ~moving & (np.abs(point[k] - a[:, k]) > tolerances[:, k])
            lo = np.where(moving, np.maximum(lo, np.minimum(*ends)), np.where(off, 1.0, lo))
            hi = np.where(moving, np.minimum(hi, np.maximum(*ends)), np.where(off, 0.0, hi))
        t = np.where(lo <= hi, np.minimum(hi, np.maximum(lo, t)), t)
        residual = point - (a + t[:, None] * (b - a))
        return (np.abs(residual) / tolerances).max(axis=1), residual


# a polyline of fewer segments is fitted whole: the search costs more than it saves
INDEXED_FROM = 2000
# the segments with the nearest start (in the first coordinate) fitted first, to learn how good a match is to be beaten
NEAREST_STARTS = 8
# a computed fraction of a bound is that of the exact position up to this many rounding units of the
# coordinates' size over the bound (a position is a few operations on them): generous, it only widens the search
ROUNDING_UNITS = 16


class Matcher:
    """Match samples to the uncertainty tubes of a polyline's segments. A geometrically nearest vertex can be
    a worse match than a coarser chord on another lap of a closed curve, so rank every segment by the largest
    fraction of a bound its best point consumes, without changing any bound (`fit_segments`: the feasible
    interval keeps all three coordinates together). The first of equally good segments wins.

    A long polyline is searched, not fitted whole. A segment consumes at least as much of a bound as its
    bounding box does, less the rounding allowance (the gap in a coordinate over the bound), so once some
    segment is fitted to `best`, a segment whose box is further than best times the largest bound
    in the first coordinate, or whose box already consumes more than `best`, is strictly worse, never a
    tie. Segments fit independently of each other, so fitting the rest alone gives each its own fraction
    and residual, and the first minimum among them, in segment order, is the first overall."""

    def __init__(self, polyline):
        self.a, self.b = polyline[:-1], polyline[1:]
        self.searched = len(self.a) >= INDEXED_FROM and bool(np.isfinite(polyline).all())
        if self.searched:
            self.low, self.high = np.minimum(self.a, self.b), np.maximum(self.a, self.b)
            size = np.abs(self.a) + np.abs(self.b)
            self.largest = size.max(axis=0)
            self.starts = np.argsort(self.low[:, 0], kind='stable')
            self.sorted_starts = self.low[self.starts, 0]
            self.longest = (self.high[:, 0] - self.low[:, 0]).max()
        self.last = 0  # the segment the previous sample matched: consecutive samples lie close

    def project(self, point, tubes):
        """The segment, the residual of `point` there and the segment's three bounds. `tubes(rows)`
        gives the bounds of those segments, of the largest of each coordinate for `rows` None."""
        rows = self.candidates(point, tubes) if self.searched and np.isfinite(point).all() else None
        found = rows is not None
        rows = rows if found else slice(None)
        bounds = tubes(rows)
        distance, residual = fit_segments(point, self.a[rows], self.b[rows], bounds)
        i = int(np.argmin(distance))
        self.last = int(rows[i]) if found else i
        return self.last, residual[i].tolist(), bounds[i]

    def candidates(self, point, tubes):
        """The segments, in order, that can match `point` as well as the best of a few it fits first (None:
        search nothing)."""
        n = np.searchsorted(self.sorted_starts, point[0])
        seed = np.unique(np.concatenate([np.arange(max(0, self.last - 2), self.last + 3).clip(0, len(self.a) - 1),
                                         self.starts[max(0, n - NEAREST_STARTS // 2):n + NEAREST_STARTS // 2]]))
        bounds = tubes(seed)
        best = fit_segments(point, self.a[seed], self.b[seed], bounds)[0].min()
        if not np.isfinite(best):
            return None
        rounding = ROUNDING_UNITS * np.finfo(float).eps * (self.largest + np.abs(point))
        reach = 2 * (best * tubes(None)[0, 0] + rounding[0])
        left = np.searchsorted(self.sorted_starts, point[0] - reach - 1.000001 * self.longest, 'left')
        right = np.searchsorted(self.sorted_starts, point[0] + reach, 'right')
        rows = np.sort(self.starts[left:right])
        rows = rows[self.high[rows, 0] >= point[0] - reach]
        gap = np.maximum(np.maximum(self.low[rows] - point, point - self.high[rows]), 0.0)
        allowance = ROUNDING_UNITS * np.finfo(float).eps * (np.abs(self.a[rows]) + np.abs(self.b[rows]) + np.abs(point))
        return rows[~(((gap - allowance) / tubes(rows)).max(axis=1) > best)]  # a NaN stays


def chord_error(polyline, i):
    """What replacing the curve between vertices i and i+1 by the straight line costs in each coordinate: a
    quarter of the largest second difference at either end. The chord of a smooth curve through points a
    step h apart misses it by at most h^2|q''|/8, which the second difference estimates as h^2|q''|; the
    steps vary by at most a factor two (their adaptation), hence a quarter and not an eighth."""
    worst = [0.0, 0.0, 0.0]
    for j in (i, i + 1):
        if 0 < j < len(polyline) - 1:
            for k in range(3):
                worst[k] = max(worst[k], abs(polyline[j - 1][k] - 2 * polyline[j][k] + polyline[j + 1][k]) / 4)
    return worst


CURVE_QUANTITIES = ('curve par', 'curve par2', 'curve norm')


def curve_samples(rows, two_parameter):
    """A run's stored points as curve samples, (parameter, second parameter or 0, norm). A curve of cycles first stores the
    starting data of the curve (the run xppautX does before it) as a branch of one continued parameter: with
    `two_parameter` those rows are not on the curve and are left out."""
    return [(float(r['continued_parameter']), float(r.get('continued_parameter2', 0)), float(r['norm']))
            for r in rows if not two_parameter or 'continued_parameter2' in r]


def compare_curve(rows, auto, ref_curve, who, printed_digits=None, two_parameter=True, runs_on=None, converged=None, traced=()):
    """Differences (strings) and measurements of a two-parameter run's curve against a reference's
    samples. The programs' steps differ, so points are matched by where they lie: every sample of one
    curve against the other as a polyline. Match all three coordinates against each segment's
    uncertainty tube: parameter, second parameter and norm must agree within

      2 * EPS * (1+|q|)  +  the chord error of the other curve's polyline (chord_error)

    XPPAUT's six-significant-digit export adds half a last printed unit, bounded by the largest
    reference coordinate of the point or segment endpoints; this is file quantization, not a solver tolerance.
    EPS is Newton's convergence tolerance of every continued point (EPSL for a parameter, EPSU for the norm),
    twice for two programs; no location term, a curve's samples being converged points and not located
    ones. Both directions are checked, so a curve that stops short or runs on is a difference too.
    Only samples inside the run's bounds on its first parameter (RL0, RL1) are compared: a run ends at
    the first point beyond a bound, which depends on the step before it, and two programs' step
    sequences differ; samples inside the bounds have the other curve's polyline around them. For the
    same reason, when both runs end at their NMX-th point the samples of one beyond the other's last
    point are not compared (W405): where a run of NMX steps ends is its step sequence's, not the curve's.
    `runs_on`, a traced difference of the description (`curve_runs_on`): the samples of ours off the reference's curve are expected, not
    differences; with none off it the traced difference is gone and is reported.
    `traced`, the description's traced differences of a sample of this curve (a quantity of CURVE_QUANTITIES, the side, the sample's index): that sample is
    expected off the other curve in that quantity, and a traced sample that agrees is reported.
    `converged` (W566), {'side': 'ours' or 'reference', 'head': bool}: that side is a run converged beyond the other's, which runs
    on past where the other stops at its step limit. Its samples past the other's last are not compared (the other's last
    sample is, against the whole converged polyline), so no sample past an end counts; a run that ends on a global end (SNIC, HBE, CL,
    HOC, HEC) stops where its own detection tripped, so there the other side's samples past the converged side's end are left
    out too. `head`: the run starts from the end of another run cut at its step limit (to_snic from the cycles' last point),
    which is not where the converged run's step limit left it, so the other side's samples before the converged side's first
    are not compared either."""
    epsl, epsu = auto.get('newton.parameter_tolerance', 1e-4), auto.get('newton.state_tolerance', 1e-4)
    ours = curve_samples(rows, two_parameter)
    ref = [tuple(v) for v in ref_curve]
    diffs, worst = [], {}
    if len(ours) < 2 or len(ref) < 2:
        return ['%s: fewer than two branch samples' % who], []
    both_end_at_nmax = len(ours) == len(ref) == auto.get('limits.steps')
    first, last = {'ours': 0, 'reference': 0}, {'ours': len(ours), 'reference': len(ref)}
    if converged:
        row, conv = ('ours', 'reference') if converged['side'] == 'reference' else ('reference', 'ours')
        curves = {'ours': ours, 'reference': ref}
        last[conv] = samples_before(curves[conv], curves[row])
        if code_of(rows[-1]['itp']) in GLOBAL_ENDS:
            last[row] = samples_before(curves[row], curves[conv])
        if converged['head']:
            first[row] = samples_from(curves[row], curves[conv][0])

    def printed_by_segment(vertices):
        # the half last printed unit of the largest reference coordinate of each segment's endpoints
        return np.array([[half_unit(max(abs(vertices[i][k]), abs(vertices[i + 1][k]))) for k in range(3)]
                         for i in range(len(vertices) - 1)])

    def half_unit(scale):
        return 0.5 * 10 ** (math.floor(math.log10(scale)) - printed_digits + 1) if printed_digits and scale else 0

    def tubes(point, chords, vertices, printed):
        # Only the reference was rounded: the point when projecting onto ours, otherwise the two reference
        # segment endpoints (including NMX trimming).
        base = [NEWTON_TOLERANCE * (epsu if k == 2 else epsl) * (1 + abs(point[k])) for k in range(3)]
        if vertices is ours:
            printed = np.array([half_unit(abs(point[k])) for k in range(3)])
        return (np.array(base) + chords) + printed

    for source, target, side in ((ref, ours, 'reference'), (ours, ref, 'ours')):
        chords = np.array([chord_error(target, i) for i in range(len(target) - 1)])
        printed = None if target is ours else printed_by_segment(target)
        compared = len(source)
        if both_end_at_nmax:
            # the vertex of `source` past the other curve's last point: the end of the last segment it lies on
            end = target[-1]
            polyline = np.array(source)
            bounds = tubes(end, np.array([chord_error(source, i) for i in range(len(source) - 1)]), source,
                           None if source is ours else printed_by_segment(source))
            fits = fit_segments(np.array(end), polyline[:-1], polyline[1:], bounds)[1]
            inside = (np.abs(fits) <= bounds).all(axis=1)
            compared = next((i + 1 for i in range(len(source) - 2, -1, -1) if inside[i]), compared)
        failed = {}
        matcher = Matcher(np.array(target))
        chords_max, printed_max = chords.max(axis=0, keepdims=True), None if printed is None else printed.max(axis=0)

        def bounds_of(point, rows):
            # the bounds of the segments `rows`; None: the largest of each coordinate (one row), which none exceeds
            if rows is None:
                return tubes(point, chords_max, target, printed_max)
            return tubes(point, chords[rows], target, None if printed is None else printed[rows])

        for n in range(first[side], min(compared, last[side])):
            point = source[n]
            if not auto['limits.parameter_min'] <= point[0] <= auto['limits.parameter_max']:
                continue
            i, residual, tolerances = matcher.project(np.array(point), lambda rows: bounds_of(point, rows))
            for k, q in enumerate(CURVE_QUANTITIES):
                tol = float(tolerances[k])
                diff = abs(residual[k])
                if q not in worst or diff / tol > worst[q][0] / worst[q][1]:
                    worst[q] = diff, tol, '%s sample %d' % (side, n + 1)
                if diff > tol:
                    failed.setdefault(q, []).append((n + 1, point, diff, tol))
        for k in traced:
            if k['side'] == side:
                bad = failed.get(k['quantity'], [])
                if any(b[0] == k['index'] for b in bad):
                    failed[k['quantity']] = [b for b in bad if b[0] != k['index']]
                    if not failed[k['quantity']]:
                        del failed[k['quantity']]
                else:
                    diffs.append('%s: traced difference not present any more, remove it: %s' % (who, k))
        if runs_on and side == 'ours':
            if not failed:
                diffs.append('%s: traced difference not present any more, remove it: %s' % (who, runs_on))
            failed = {}
        for q, bad in failed.items():
            n, point, diff, tol = bad[0]
            diffs.append('%s %s: %d of %d %s samples are off the other curve; the first, sample %d %s, is %.3g away in the %s > tolerance %.3g'
                         % (who, q, len(bad), len(source), side, n, list(point), diff, q[6:], tol))
    return diffs, [(q, w[2], w[0], w[1]) for q, w in worst.items()]


def agreement(suffix, measures, diffs, traced=0):
    """One cell of docs/auto-references.md's table: a reference's result, the points compared and the
    largest absolute difference per quantity."""
    worst = {}
    for sx, _, q, _, diff, tol in measures:
        if sx == suffix:
            worst[q] = max(worst.get(q, 0.0), diff)
    points = ', '.join('%s %.2g' % (q, worst[q]) for q in ('par', 'par2', 'norm', 'period', 'spectrum') if q in worst)
    curve = ', '.join('%s %.2g' % (q[6:], worst[q]) for q in CURVE_QUANTITIES if q in worst)
    result = 'differs: %d' % len(diffs) if diffs else 'agrees, %d traced' % traced if traced else 'agrees'
    return '%s (%d points; %s)' % (result, sum(1 for m in measures if m[0] == suffix and m[2] == 'par'),
                                   '; '.join(x for x in (points, curve and 'curve ' + curve) if x) or '-')


def table_row(name, d, rows, references, measures, diffs):
    """One row of docs/auto-references.md's table: the special points xppautX stored in each run it ran,
    and the agreement with each reference (not run: the description holds none)."""
    runs = '; '.join('%s: %s' % (r['name'], ' '.join(s for s, _ in labelled(rows[r['name']], r['kind'])) or '-')
                     for r in d['runs'] if r['name'] in rows)
    cells = [agreement(suffix, measures, [x for x in diffs if REFERENCES[suffix] in x],
                       sum(1 for k in d.get('differences', ()) if k['reference'] == suffix))
             if suffix in references else 'not run' for suffix in REFERENCES]
    return '| %s | %s | %s |' % (name, runs, ' | '.join(cells))


# W578 (#643): a coordinate that moves less than this, relative to its size, over a whole curve does not tell where along the
# curve a point is (hill_cycles_torus' torus curve keeps c = -0.3 and the norm to 1e-15): it is scaled by this, not by its span,
# so that its rounding does not decide the match
CONSTANT_SPAN = 1e-6


def curve_spans(curve):
    """Each coordinate's scale over `curve` for locating a point along it: its span, or CONSTANT_SPAN of its size when it hardly moves."""
    curve = np.asarray(curve, dtype=float)
    return np.maximum(np.ptp(curve, axis=0), CONSTANT_SPAN * (1 + np.abs(curve).max(axis=0)))


def followed_sample(curve, path):
    """The index of the sample of `curve` that the last point of `path` matches when `path` is followed along `curve` in order
    (W578): the matches of its points never go back along `curve`, and their squared distances, each coordinate scaled by
    curve_spans, add up to the least. A curve that comes back over itself (a torus curve folding back at its 1:2 resonance,
    hen_tr) or goes round a closed curve more than once (hill_cycles_pd's lens) has a sample near `path`'s end on every pass;
    the nearest one alone can be on the wrong pass, the one `path` reaches in order is not."""
    curve, path = np.asarray(curve, dtype=float), np.asarray(path, dtype=float)
    spans = curve_spans(curve)
    cost = np.zeros(len(curve))
    for point in path:
        cost = np.minimum.accumulate(cost) + (((curve - point) / spans) ** 2).sum(axis=1)
    return int(np.argmin(cost))


def project_on_curve(curve, path):
    """(i, t): the last point of `path` lies a fraction t (0 to 1) along segment i of the polyline `curve`, on one of the two
    segments of the sample followed_sample matches it to, each coordinate scaled by curve_spans."""
    curve = np.array(curve, dtype=float)
    spans = curve_spans(curve)
    j = followed_sample(curve, path)
    segments = np.array([i for i in (j - 1, j) if 0 <= i < len(curve) - 1])
    a, b, p = curve[segments] / spans, curve[segments + 1] / spans, np.array(path[-1], dtype=float) / spans
    along = b - a
    length = (along ** 2).sum(axis=1)
    t = np.clip(np.where(length > 0, ((p - a) * along).sum(axis=1) / np.where(length > 0, length, 1), 0.0), 0.0, 1.0)
    k = int(np.argmin((((a + t[:, None] * along) - p) ** 2).sum(axis=1)))
    return int(segments[k]), float(t[k])


def samples_before(curve, path):
    """How many leading samples of `curve` lie before the point of it where `path` ends: none of the samples past it counts."""
    i, t = project_on_curve(curve, path)
    return i + 2 if t >= 1 else i + 1


def samples_from(curve, point):
    """The index of the first sample of `curve` at or after the point of it nearest `point`: none of the samples before it counts."""
    i, t = project_on_curve(curve, [point])
    return i if t <= 0 else i + 1


def stop_at_global_end(rows, r):
    """The reference run up to where ours ends. A run of ours that ends on a global end (SNIC, HOC, HEC: W518)
    stops there; the reference has no such end and runs on to its step limit through ever slower cycles, whose
    special points are the mesh's (docs/auto-references.md). Its points and curve after our end are left out.
    With the period in the curve (an .auto07p reference, W539) our end is where the reference's period, along its
    samples, reaches our last point's period: the segment whose period passes it is cut there, by linear
    interpolation, so a reference sample that lies past our end (ode_mu26_blocked: our snic lies between two of
    its samples) is not kept. Where several segments pass it (a cycle's period is not monotone early on: pp2's coarse
    cycles fall back from 94 to 72 before their end; a curve that comes back over itself crosses it on each pass),
    the one nearest the sample our curve follows along the reference in order (W961) is cut. Without a period (an
    .xppaut reference) the cut is the sample our curve follows to in order (followed_sample)."""
    if code_of(rows[-1]['itp']) not in GLOBAL_ENDS:
        return r
    return stop_at_row_end(rows, r)


def stop_at_row_end(rows, r, beyond=0):
    """stop_at_global_end's cut at our last point, whatever ours ends on (W562, D3): a converged run of a description runs
    on past a row that stops at its step limit, and its samples past that row's end are not the row's. Without a period,
    `beyond` samples past the one our end matches (followed_sample, our curve followed along the reference's) are kept too:
    our end lies on the polyline between that sample and the next, so that sample alone would leave our last point off the curve."""
    if 'curve' not in r:
        return r
    if 'curve_period' in r:
        period = np.array(r['curve_period'], dtype=float)
        last = float(rows[-1]['per'])
        crossing = [i for i in range(len(period) - 1) if period[i] <= last < period[i + 1]]
        # W961: a curve that comes back over its own samples crosses our end's period on each pass; the crossing is the one
        # on the pass our curve follows in order (followed_sample), not the last of them
        matched = followed_sample(r['curve'], curve_samples(rows, any('continued_parameter2' in row for row in rows)))
        # no crossing: our period is past the reference's last sample, or before its first
        cut = min(crossing, key=lambda i: abs(i - matched)) if crossing else (len(period) - 1 if period[-1] <= last else 0)
        curve, periods = r['curve'][:cut + 1], r['curve_period'][:cut + 1]
        if crossing and period[cut] < last:
            fraction = (last - period[cut]) / (period[cut + 1] - period[cut])
            curve = curve + [[a + fraction * (b - a) for a, b in zip(r['curve'][cut], r['curve'][cut + 1])]]
            periods = periods + [last]
        return {**r, 'points': [p for p in r['points'] if p['point'] <= cut + 1], 'curve': curve, 'curve_period': periods}
    cut = min(followed_sample(r['curve'], curve_samples(rows, any('continued_parameter2' in row for row in rows))) + beyond, len(r['curve']) - 1)
    # a sample is row PT - 1 of the file (the curve starts at point 1): the points up to the cut's own point stay
    return {**r, 'points': [p for p in r['points'] if p['point'] <= cut + 1], 'curve': r['curve'][:cut + 1]}


def compare_reference_run(name, suffix, dr, r, rows, known, runs_on=None):
    """One reference run against one of our runs: its special points, then its curve."""
    # a reference that stops short of our end has no sample there to cut at
    r = r if runs_on else stop_at_global_end(rows[dr['name']], r)
    who = '%s %s/%s' % (name, REFERENCES[suffix], r['name'])
    a, m = compare_run(rows[dr['name']], dr['autox'], dr['kind'], r['points'], who, [k for k in known if k.get('quantity') not in CURVE_QUANTITIES],
                       # An equilibrium restarted from an EP reuses that point;
                       # its seed remains checked by the whole branch,
                       # rather than counted as a newly labelled point.
                       compare_start=not (dr['kind'] == 'equilibrium' and code_of(dr['start'].get('type', '')) == 'EP')
                       and not dr.get('start_refined'))
    if 'curve' in r:
        c, cm = compare_curve(rows[dr['name']], dr['autox'], r['curve'], who, XPPAUT_CURVE_DIGITS if suffix == '.xppaut' else None,
                              dr['kind'] in ('two_parameter', *HOMCONT), runs_on, r.get('converged'),
                              [k for k in known if k.get('quantity') in CURVE_QUANTITIES])
        a, m = a + c, m + cm
    return a, m


def compare_references(name, d, data, ranges, refs):
    """Our runs against every reference's, each run with the run of ours of its name. Two arms of one curve (a Hopf curve
    continued up and down from one Hopf point) are different runs: a program that follows an arm the other way round has the
    other arm's curve under this name and differs here (W579: a pairing by overlap passed AUTO-07p's T2 arms run the other
    way, and compared different branches under one name)."""
    rows = stored_rows(data, ranges)
    diffs, measures = [], []
    for suffix, ref in refs.items():
        for r in ref['runs']:
            if 'unavailable' in r:
                continue
            dr = next(x for x in d['runs'] if x['name'] == r['name'])
            known = [k for k in d.get('differences', ()) if k['reference'] == suffix and k['run'] == dr['name']]
            runs_on = next((k for k in d.get('curve_runs_on', ()) if k['reference'] == suffix and k['run'] == dr['name']), None)
            a, m = compare_reference_run(name, suffix, dr, r, rows, known, runs_on)
            diffs += a
            measures += [(suffix, dr['name']) + x for x in m]
    return diffs, measures


def difference(name, want, got):
    a, b = want.splitlines(), got.splitlines()
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return '%s: first difference at %s\n  want: %s\n  got:  %s' % (
        name, 'the header' if i == 0 else 'point %d' % i, a[i].decode() if i < len(a) else '(end of diagram)',
        b[i].decode() if i < len(b) else '(end of diagram)')


class Report:
    """What one model said at one thread option, kept to be replayed in description order: models run side by
    side (JOBS at a time), and a line printed when it was made would come in the order they finish."""

    def __init__(self):
        self.lines = []  # (text,) a line to print, or (name, ok, detail) a check
        self.data = b''  # the diagram this run stored; b'' when it failed
        self.points = 0

    def say(self, text):
        self.lines.append((text,))

    def check(self, name, ok, detail=''):
        self.lines.append((name, ok, detail))

    def replay(self, check):
        for line in self.lines:
            if len(line) == 1:
                print(line[0])
            else:
                check(*line)


def run_pass(binary, name, d, threads, first, refs, args):
    """One model at one thread option: a worker's whole job, its output a Report. `first` is the diagram the
    1-thread pass stored (--update compares the auto-thread one with it)."""
    report = Report()
    path = BASE / (name + '.diagram.csv')
    try:
        data, count, autox_count, ranges = compute(binary, d, threads)
        report.data, report.points = data, count
        if args.update:
            if threads == 'auto':
                same = first == data
                report.check(name + ': 1 and auto threads agree', same, difference(name, first, data) if not same else '')
                if same:
                    old = path.read_bytes().replace(b'\r', b'') if path.exists() else b''
                    if old != data:
                        path.write_bytes(data)
                        report.say('UPDATE %s: %d points' % (name, count))
        else:
            want = path.read_bytes().replace(b'\r', b'') if path.exists() else b''
            same = want == data
            report.check('%s threads=%s (%d points, auto=%d)' % (name, threads, count, autox_count),
                         same, difference(name, want, data) if not same else '')
            if 'same_diagram_as' in d:  # W596: follow_all_branches's diagram is the runs in turn
                other = (BASE / (d['same_diagram_as'] + '.diagram.csv')).read_bytes().replace(b'\r', b'')
                report.check('%s threads=%s equals %s, byte for byte' % (name, threads, d['same_diagram_as']), other == data,
                             difference(name, other, data) if other != data else '')
            if not same and args.keep:
                args.keep.mkdir(parents=True, exist_ok=True)
                (args.keep / ('%s.threads-%s.diagram.csv' % (name, threads))).write_bytes(data)
                (args.keep / (name + '.expected.diagram.csv')).write_bytes(want)
            if threads == 1 and refs:
                diffs, measures = compare_references(name, d, data, ranges, refs)
                report.check('%s against %s (%d quantities)' % (name, ' and '.join(
                             REFERENCES[x] for x in refs), len(measures)), not diffs, '\n'.join(diffs))
                for m in measures if args.measures else ():
                    report.say('MEASURE %s %s %s %s %s difference %.3g tolerance %.3g' % ((name,) + m))
                if args.table:
                    report.say('TABLE ' + table_row(name, d, stored_rows(data, ranges), refs, measures, diffs))
    except (OSError, ValueError, RuntimeError, StopIteration, KeyError) as e:
        report.check('%s threads=%s' % (name, threads), False, str(e))
    return report


def description_notes(name, d):
    """The lines a description gives before its model's results: what it skips, and why"""
    if 'skip' in d:
        return ['SKIP %s: %s' % (name, d['skip'])]
    notes = []
    for suffix, field in REFERENCE_SKIPS.items():
        if field in d:
            status = 'PENDING' if 'pending' in d[field].lower() else 'SKIP'
            notes.append('%s %s %s: %s' % (status, name, REFERENCES[suffix], d[field]))
    return notes + ['SKIP %s/%s: %s' % (name, r['name'], r['skip']) for r in d['runs'] if 'skip' in r]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--server', '--bin', default=None)
    ap.add_argument('--only', help='comma-separated description names (without .json)')
    ap.add_argument('--update', action='store_true', help='rewrite only for an intended numerical change')
    ap.add_argument('--measures', action='store_true', help='print every compared quantity: difference and tolerance')
    ap.add_argument('--table', action='store_true', help='print the lines of docs/auto-references.md table')
    ap.add_argument('--keep', type=Path, help='save differing diagrams here (CI artifact)')
    args = ap.parse_args()
    os.chdir(ROOT)
    binary = args.server or ('./xppautX.exe' if Path('xppautX.exe').exists() else './xppautX')
    check = Checker()
    descriptions = {}
    try:
        for path in sorted(BASE.glob('*.json')):
            try:
                descriptions[path.stem] = read_description(path)
            except (ValueError, TypeError, KeyError, AttributeError) as e:
                raise ValueError('%s: %s' % (path.relative_to(ROOT), e)) from e
        # a model's name is its folder and f.name: MSYS2's Python gives as_posix() a backslash (W344)
        expected = {'examples/tstauto/' + f.name for f in Path('examples/tstauto').iterdir() if f.suffix in ('.ode', '.odex')}
        expected.update('examples/ode/' + f.name for f in Path('examples/ode').glob('*.odex')
                        if re.search(r'\b(continuation|diagram)\s*:', re.sub(r'#[^\n]*', '', f.read_text(encoding='utf-8'))))
        models = [d['model'] for d in descriptions.values()]
        # tools/models also holds non-AUTO checks; only described models join this set.
        expected.update(model for model in models if (ROOT / model).resolve().parent == ROOT / 'tools/models')
        if set(models) != expected:
            raise ValueError('description coverage: missing %s, extra %s' %
                             (sorted(expected - set(models)), sorted(set(models) - expected)))
        references = read_references(descriptions)
        selected = args.only.split(',') if args.only else list(descriptions)
        if not selected or set(selected) - descriptions.keys():
            raise ValueError('unknown --only models: ' + str(set(selected) - descriptions.keys()))
    except (ValueError, OSError) as e:
        print('FAIL descriptions: ' + str(e))
        return 1
    # JOBS is tools/jobs.sh's: how many models run at once. The 1-thread pass runs JOBS at a time; the auto pass
    # gives each model up to four threads (autoX's most), so it runs half as many models rather than JOBS times
    # four threads on JOBS cores. The diagrams are byte for byte the same at any thread count: only the time changes.
    jobs = max(1, int(os.environ.get('JOBS', '4')))
    wall = {}
    first = {}
    skipped = points = 0
    for threads, width in ((1, jobs), ('auto', max(1, jobs // 2))):
        began = time.monotonic()
        with ThreadPoolExecutor(max_workers=width) as pool:
            futures = {name: pool.submit(run_pass, binary, name, descriptions[name], threads, first.get(name, b''),
                                         references[name], args)
                       for name in selected if 'skip' not in descriptions[name]}
            for name in selected:  # description order, whichever model finishes first
                if threads == 1:
                    skipped += 'skip' in descriptions[name]
                    for note in description_notes(name, descriptions[name]):
                        print(note)
                if name in futures:
                    report = futures[name].result()
                    report.replay(check)
                    points += report.points
                    first[name] = report.data
        wall[threads] = time.monotonic() - began
    print('perf: autoX 1 thread %.3fs; auto threads %.3fs' % (wall[1], wall['auto']))
    print('autoX %s: %d models, %d skipped, %d points, %d checks, %d failures' %
          ('FAILED' if check.failures else 'ok', len(selected), skipped, points, check.checks, check.failures))
    return int(bool(check.failures))


if __name__ == '__main__':
    sys.exit(main())
