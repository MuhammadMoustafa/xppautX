#!/usr/bin/env -S uv run --locked python
"""W953 (#1036): the report's autoX workloads with follow_all_branches on, against off, on one binary; xppautX only (AUTO-07p and
XPPAUT have no such option).

    w953.py --out O --xppautx X --series S [--repeats 3] [--only UNIT,...]

Each timed continuation unit of series S runs the description its pass 1 chose (window.json), as it is (description), and
its runs that start from a state with follow_all_branches off and on, at each of THREADS, through continuation.native (the series' own run of a description),
finite-difference Jacobian, diagram events on (the harness counts follow_all's jobs' points from them). Repetition 0 is a warm-up, excluded; the order of the six rows rotates; a unit whose three descriptions an earlier unit ran is not run again (same_as).
"""
import argparse
import copy
import csv
import io
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from common import REPO, before_series, bytes_sha, save, sha
from continuation import native

THREADS = (1, 4)
MODES = ('description', 'off', 'on')  # the description as the report ran it; its runs from a state, the option off, then on
UNITS = ('P1', 'P1-fixed', 'E1', 'P2', 'E2', 'E3-50', 'E3-100', 'E3-200', 'E3-350', 'T1', 'T2', 'ode_mu26_control', 'ode_mu26_blocked',
         'ode_ma23', 'forced_pp_pd', 'forced_pp_ns', 'hen_pd', 'hen_tr', 'henon_rot_pd', 'henon_rot_th', 'henon_rot_tr', 'hill_cycles_pd',
         'hill_cycles_torus', 'lorenz_homoclinic', 'lrz_cycles', 'explicit_homoclinic')  # the timed units of the series, V1 and izh untimed


def window(series, unit):
    # pass 1's choice of the unit's description: its one window that is not a repeat window (T1's adaptive-repeat-49 is the repeats')
    found = [p for p in sorted((series / 'continuation' / unit / 'pass-1').glob('*/*/window.json')) if '-repeat-' not in p.parent.name]
    if len(found) != 1:
        raise FileNotFoundError('%s: %d windows in %s' % (unit, len(found), series))
    return found[0].parent.name, json.loads(found[0].read_text())['description']


def switched(d, mode):
    d = copy.deepcopy(d)
    d.pop('differences', None)  # the references' traced differences belong to the gate, which this run does not apply
    # The runs that start from a state, in both modes: the option decides what such a run follows (one branch, or both directions
    # and every branch it finds). A run that starts at another run's point would repeat, with the option on, a branch the jobs
    # already followed (P1's cycles from its Hopf point, twice), or start at a point of a branch it has no run of (a PD of cycles).
    if mode != 'description':
        d['runs'] = [r for r in d['runs'] if 'run' not in r['start']]
    for r in d['runs']:
        r['autox']['follow_all_branches'] = mode == 'on'
    return d


def diagram_points(data):
    # the diagram's point rows (branch and calc rows are its header): their count and their branches (ibr, the second column)
    rows = [row for row in csv.reader(io.StringIO(data.decode())) if row and row[0] not in ('branch', 'calc')]
    return len(rows), sorted({int(row[1]) for row in rows})


def stats(values):
    return dict(mean=statistics.mean(values), sd=statistics.stdev(values) if len(values) > 1 else None, values=values)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--xppautx', type=Path, required=True)
    p.add_argument('--series', type=Path, required=True)
    p.add_argument('--repeats', type=int, default=3)
    p.add_argument('--only')
    a = p.parse_args()
    a.timed = True
    units = a.only.split(',') if a.only else UNITS
    a.out.mkdir(parents=True)
    work = Path(tempfile.mkdtemp(prefix='w953-'))
    records, rows, seen, same = [], [(m, n) for m in MODES for n in THREADS], {}, {}
    before_series(a)
    try:
        for unit in units:
            mode_folder, d = window(a.series, unit)
            key = json.dumps([switched(d, mode) for mode in MODES], sort_keys=True)
            if key in seen:
                same[unit] = seen[key]
                print(unit, 'is', seen[key], 'again: not run', flush=True)
                continue
            seen[key] = unit
            for rep in range(a.repeats + 1):
                k = rep % len(rows)
                for mode, n in rows[k:] + rows[:k]:
                    folder = work / ('%s-%s-%d-%d' % (unit, mode, n, rep))
                    began = time.perf_counter()
                    result = native(a, switched(d, mode), folder, n, True, 'difference', True)
                    points, ibr = diagram_points(result['data'])
                    records.append(dict(unit=unit, window=mode_folder, mode=mode, threads=n, repetition=rep,
                                        wall_seconds=sum(r['wall_seconds'] for r in result['runs']),
                                        cpu_seconds=sum(r['cpu_seconds'] for r in result['runs']),
                                        runs=[r['run'] for r in result['runs']], points=points, branches=ibr,
                                        diagram_sha256=bytes_sha(result['data']), process_wall_seconds=time.perf_counter() - began))
                    if rep == 0 and n == THREADS[0]:
                        shutil.copy2(folder / 'diagram.csv', a.out / ('%s-%s.diagram.csv' % (unit, mode)))
                    shutil.rmtree(folder)
                    r = records[-1]
                    print(unit, mode, 'threads', n, 'rep', rep, round(r['wall_seconds'], 3), 's', r['points'], 'points',
                          len(r['branches']), 'branches', flush=True)
                    save(a.out / 'runs.json', records)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    summary = []
    for unit in dict.fromkeys(r['unit'] for r in records):
        row = dict(unit=unit)
        for mode in MODES:
            mine = [r for r in records if r['unit'] == unit and r['mode'] == mode]
            row[mode] = dict(identical=len({r['diagram_sha256'] for r in mine}) == 1, points=mine[0]['points'], branches=len(mine[0]['branches']),
                             **{'wall_%d' % n: stats([r['wall_seconds'] for r in mine if r['threads'] == n and r['repetition'] > 0]) for n in THREADS},
                             **{'cpu_%d' % n: stats([r['cpu_seconds'] for r in mine if r['threads'] == n and r['repetition'] > 0]) for n in THREADS})
            row[mode]['speedup_%d' % THREADS[-1]] = row[mode]['wall_1']['mean'] / row[mode]['wall_%d' % THREADS[-1]]['mean']
        for n in THREADS:
            row['on_over_off_%d' % n] = row['on']['wall_%d' % n]['mean'] / row['off']['wall_%d' % n]['mean']
            row['on_over_description_%d' % n] = row['on']['wall_%d' % n]['mean'] / row['description']['wall_%d' % n]['mean']
        summary.append(row)
    save(a.out / 'summary.json', dict(units=summary, same_as=same))
    save(a.out / 'provenance.json', dict(argv=sys.argv, binary=str(a.xppautx), binary_sha256=sha(a.xppautx), repetitions=a.repeats,
         series=str(a.series), threads=THREADS, commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip(),
         protocol='one warm-up (rep 0, excluded), counted repetitions, rotating order of the modes x threads'))


if __name__ == '__main__':
    main()
