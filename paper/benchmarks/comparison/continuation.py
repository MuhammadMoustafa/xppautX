#!/usr/bin/env -S uv run --locked python
"""Settled continuation workloads, using the repository's drivers and gate."""
import copy
import functools
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import shutil
import sys
import time
import traceback
from types import SimpleNamespace

from common import (BENCH, REPO, TOOLS, before_series, command, foreign_rerun, derived_program_sha, earlier_context, environment, executable_sha,
                    bytes_sha, counted_for, initialize, json_sha, link_tree, mark_reused, measure_sha, on_full_clock, progress, module, parser, reachable_sha, repetitions, rotation,
                    save, selected, sha, short_home, stop_here, summarize, tracked_text, tree_sha, write_plan, W809_NAMES)
import autoxcompare as comparison
import auto_reference as reference
import four_modes
from comparison_measure import RunClock, process_cpu
from odex_model import Odex
from xppclient import Server, open_autox
from integration import convert, same_key

# This is the original digest algorithm, not a second interpretation of W269.
sys.path.insert(0, str(BENCH / 'auto'))
old_events = module('w269_events', BENCH / 'auto/hopf_xppautx.py')
exact_source = module('w459_exact_source', BENCH / 'auto/auto07p/exact_source.py')
FIXED_POINT_BUDGET = 100000  # room for PY_S1Bf to reach its parameter bound with unit fixed steps
MIN_WINDOW = 1.0  # E1/T1 repetitions and T2 pilot sizing; never an acceptance test.
SMOKE_POINTS = 5  # start, intermediate samples and a completed endpoint for untimed harness checks
HAND_WRITTEN = BENCH / 'auto/auto07p/py_s1bf.c'  # PY_S1Bf's exact derivatives for AUTO-07p (W246, W269): by hand, jac_check.c
EXACT_AUTO07P = ('P1', 'E1', 'P2', 'E2', 'T1')  # the workloads AUTO-07p also runs with exact derivatives (W459: the others generated)
# W457 (#520): an exact-Jacobian row is judged against a run of xppautX's own exact Jacobian that is converged: the
# convergence tolerances divided by TIGHTENING, the continuation steps by REFINEMENT (and as many steps allowed).
TIGHTENING = 1e3
# W561 (#626), W581 (#646): the converged run's Newton iterations. At EPS/1000 (1e-10) Mu26 control's first cycle off the Hopf
# point needs 12, and hill_cycles_torus' torus_down needs more than 20 at its singular 1:2 point (the real BP, W578); 100 reach
# both. A run whose points all converge within the description's iterations is unchanged by the cap.
CONVERGED_NEWTON = 100
T2_SIZED_POINTS = 400  # T2's sized pilot: a fixed size, as AUTO-07p's spurious GH (finding 2) follow its step; sized from
# xppautX's pilot time it grew to 598 points once W465/W466 made it faster, and AUTO-07p labelled two, not four (series 22i)
T2_SIZED_GH = 4  # AUTO-07p's spurious GH labels at T2_SIZED_POINTS (W456's five at the description's steps)
REFINEMENT = 10
# W557 (#622): the continuations that start from a special point of cycles, maps or an orbit. Each is a tests/auto description
# of a published model or a named demo: forced_pp_pd (the PD curve of Kuznetsov, Muratori and Rinaldi 1992's forced predator-prey
# model, values of MatCont Tutorial V), forced_pp_ns (its torus curve), hen_pd and hen_tr (the flip and torus curves of the Henon
# map of AUTO-07p's hen demo), lorenz_homoclinic (the homoclinic orbit of the Lorenz equations, Sparrow 1982: AUTO-07p's lrz demo)
# and lrz_cycles (the cycles of its Hopf point, which end in a near-homoclinic orbit). Made-up models beside them, which the
# README of tests/auto keeps for the redundancy: hill_cycles_pd and hill_cycles_torus (closed forms), henon_rot_pd, henon_rot_tr and
# henon_rot_th (the Henon map with a rotation) and explicit_homoclinic (the orbit in closed form). Branch switching is W556's.
SPECIAL_POINT_DESCRIPTIONS = ('forced_pp_pd', 'forced_pp_ns', 'hen_pd', 'hen_tr', 'lorenz_homoclinic', 'lrz_cycles',
                              'hill_cycles_pd', 'hill_cycles_torus', 'henon_rot_pd', 'henon_rot_tr', 'henon_rot_th', 'explicit_homoclinic')
ON = '.autox_on'  # the reference name of xppautX's pilot with follow_all_branches on, beside the other programs' (W955)
# W955 (#1038): the option a description's first run and its cycles set differently, the workload's one value (the jobs take the first run's)
SHARED_OPTIONS = {'lrz_cycles': {'output.every': 2}}  # the cycles' density, which the near-homoclinic end of the branch needs; the equilibria then store every second point
# W955 (#1038): what the union of the branches makes the gate see that the descriptions' own runs never reached, each traced.
SNIC_END = (
    "W955 (#1038): the cycles end where xppautX's SNIC detector ends them (point 303: parameter 35.18036, period 4760, norm 39.93878) and XPPAUT "
    "goes on to MX (parameter 35.18014, period 91111, norm 39.94771). Both approach the saddle-node of the equilibria, which is this run's own "
    "steady fold (35.180137: XPPAUT's MX is at 35.18014), so they are on one curve; the cut sample of XPPAUT's (its sample 303 at 35.1803, 39.9408) lies "
    "0.002 further along it in the norm than our last point, on a stretch where the curve is vertical to XPPAUT's six printed digits "
    "(XPPAUT_CURVE_DIGITS), so the sample is 3e-5 off in the parameter and the polyline's distance is taken across it. The window "
    "of the description used to end these cycles at 36, before the stretch (W955 widened it to the equilibria's, which the jobs share).")
LRZ_END = (
    "W955 (#1038): our last sample (74: parameter 13.926557, norm 5.385, period 8.0) is where xppautX's homoclinic detector ends the cycles; XPPAUT "
    "goes on to MX at period 3.6e4 (its samples at 6 printed digits: 13.9266 at norm 5.417 and 5.092 round this stretch, where the curve is "
    "vertical: our point lies between them, 4e-5 from the printed parameter). It is the same curve, the two programs stopping at different "
    "periods: ours at the homoclinic detector (docs/manual/09-autox.md, period grown over 5 points and a lingering orbit), XPPAUT at its "
    "failure to converge.")
LRZ_TWIN = (
    "W955 (#1038): branch_3 is the cycles of the Lorenz equations' other Hopf point, the image of cycles_hb1's under (x, y, z) -> (-x, -y, z): its rows "
    "equal cycles_hb1's to 4e-9 in parameter, norm and period, and both programs label it as they label cycles_hb1 (the entry of that run).")
# forced_pp_ns' W578 traces (the cycles' TR located 2e-6 below the true one, at the description's step.max 0.01) are gone: the cycles now take the first run's
# step.max 0.02, which locates it at m = 0.31754459 against the converged run's 0.31754459415 (4e-9), so the offset they explain is not there
OFFSET_GONE = ('forced_pp_ns',)
PERIODIC_BP = (
    "W955 (#1038): the W458 start artefact of the cycles from the Hopf point at ampPar 0.5728, as XPPAUT 8.0 labels it now: the cycles take the job's step "
    "+0.02 (it was -0.02 in the description), and the label is a BP at stored point 3 (0.57279, 1.5e-7 from the Hopf point), not the LP the W458 entry "
    "traced (the label's type follows the first steps' orientation, docs/xppaut-findings.md finding 86). Ours: the second multiplier leaves 1 at the Hopf "
    "point and only rises (1.0000051, 1.0000229, 1.000081 at the first three points after it, then 1.00016): it never crosses 1, so no fold or branch point.")
BRANCH_9_CAUSE = (
    "W955 (#1038): branch_9 starts at the first BP of branch_7, the branch switch at the first BP of branch_3 (0.19262). XPPAUT 8.0's own branch there "
    "(its BR 11 from its BP at 0.19208) is another branch: 105 points to MX at 0.2313 with no BP, where ours closes after 39 points at 0.19263 "
    "with BPs. A start XPPAUT has no point for is refused by the driver (tools/auto_reference.py); the grab key it used before walked on to the next "
    "run's BP (0.5728, which gave a run of 3 points to MX) and left XPPAUT waiting for the run's end for 600 s.")
HILL_FOLDS = (
    "W955 (#1038): branch_3 is a vertical family of cycles (the second Hopf point of hill_cycles: mu stays 0.3 to 4e-8, a cycle of every amplitude, the "
    "multipliers 1, 1 and exp(0.3 T) = 43.376 twice at every amplitude: docs/studies/w955_hill_degenerate_family.py), which has no fold. XPPAUT labels the "
    "noise around zero of the parameter component of its tangent, as docs/xppaut-findings.md finding 112 explains; xppautX labels none (W958).")
HILL_FOLDS_AUTO07P = HILL_FOLDS.replace("XPPAUT labels the noise around zero of the parameter component of its tangent, as docs/xppaut-findings.md finding 112 explains",
    "AUTO-07p labels the noise around zero of the same test, the fold value FLDF, the first free parameter's component of the unit tangent, that its FNLPBV returns (reference/auto-07p/src/toolboxbv.f90:352), as docs/xppaut-findings.md finding 112 "
    "explains for XPPAUT's AUTO (the same algorithm)")
MOTONEURON_CYCLES = (
    "docs/studies/w960_motoneuron_floquet.py (the model's equations, exact derivatives, multiple shooting, the monodromy matrices' multipliers, none of the programs' collocation) at the stored cycles of "
    "xppautX's branch from the second Hopf point (branch -4 of the pilot): the fold test psi, the product of (1 - mu) over the multipliers but the trivial one, changes sign "
    "between stored points 117 and 118 (ampPar 0.18702, period 31.5), 133 and 134 (0.195547), 145 and 146 (0.194268) and at the first two folds, and at no other: it is positive at every cycle "
    "from ampPar 0.1915 to 0.1950, where XPPAUT labels two BPs (0.192083, 0.1933815), the multipliers nearest +1 being 0.975, 0.975 and 0.93")
XPPAUT_MOTONEURON_BP = "XPPAUT's BP is not a crossing (docs/xppaut-findings.md finding 113): " + MOTONEURON_CYCLES
XPPAUT_MOTONEURON_LP_TWICE = ("XPPAUT labels the fold at ampPar 0.1942678 twice (points 143 and 149, periods 24.412246 and 24.411941) where one crossing of psi is: " + MOTONEURON_CYCLES)
XPPAUT_MOTONEURON_FOLD_PERIOD = (
    "the fold at ampPar 0.18701 is found by both (XPPAUT 0.1870109, period 31.5025; ours 0.1870119, period 31.4225, stored point 119) and a fold's period is ill-conditioned: "
    "the parameter is stationary there, so a parameter difference of 1e-6 (the curves' own offset, far inside the gate's 2.4e-4) moves the period by sqrt(1e-6 / c), 0.2 with the curvature "
    "c = 2e-5 of ampPar against the period that xppautX's stored points 118 to 120 give (their quadratic's minimum, 0.1870118 at period 31.45, lies between the two labels'). The independent check "
    "brackets it too: " + MOTONEURON_CYCLES.split(": ")[0] + ", psi changes sign between stored points 118 and 119 (periods 31.67 and 31.42)")
XPPAUT_MOTONEURON_LP_MISSED = ("XPPAUT labels no fold at ampPar 0.195547 (period 27.68), on its own curve, where psi changes sign and the parameter turns: " + MOTONEURON_CYCLES)
MOTONEURON = ('P2', 'E2', 'T2')  # their 'periodic' run's W458 entry for XPPAUT is replaced by PERIODIC_BP
UNION_TRACES = {
    'hill_cycles_pd': [dict(reference='.xppaut', run='branch_3', side='reference', type='LP', index=i, cause=HILL_FOLDS) for i in range(1, 20)]
                      + [dict(reference='.auto07p', run='branch_3', side='reference', type='LP', index=i, cause=HILL_FOLDS_AUTO07P) for i in range(1, 29)],
    'hill_cycles_torus': [dict(reference='.xppaut', run='branch_3', side='reference', type='LP', index=i, cause=HILL_FOLDS) for i in range(1, 15)]
                         + [dict(reference='.auto07p', run='branch_3', side='reference', type='LP', index=i, cause=HILL_FOLDS_AUTO07P) for i in range(1, 26)],
    **{name: [dict(reference='.xppaut', run='periodic', side='reference', type='BP', index=1, cause=PERIODIC_BP)]
       + ([dict(reference='.xppaut', run='branch_3', side='reference', type='BP', index=i, cause=XPPAUT_MOTONEURON_BP) for i in (1, 2)]
          + [dict(reference='.xppaut', run='branch_3', side='reference', type='LP', index=5, cause=XPPAUT_MOTONEURON_LP_TWICE),
             dict(reference='.xppaut', run='branch_3', side='ours', type='LP', index=4, cause=XPPAUT_MOTONEURON_LP_MISSED)]
          + [dict(reference='.xppaut', run='branch_3', side='reference', type='LP', index=3, quantity=q, cause=XPPAUT_MOTONEURON_FOLD_PERIOD) for q in ('period', 'spectrum')] if name != 'E2' else [])
       for name in MOTONEURON},
    'ode_ma23': [dict(reference='.xppaut', run='cycles', side='reference', type='EP', index=303, quantity=q, cause=SNIC_END) for q in ('curve par', 'curve norm')],
    'lrz_cycles': [dict(reference='.xppaut', run=run, side='ours', type='EP', index=74, quantity='curve norm', cause=LRZ_END) for run in ('cycles_hb1', 'branch_3')]
                  + [dict(reference=ref, run='branch_3', side='reference', type='BP', index=1, cause=LRZ_TWIN) for ref in ('.auto07p', '.xppaut')],
}
CONVERGED = comparison.CONVERGED_REFERENCE  # that run's name where compare_references names a reference
comparison.REFERENCES.setdefault(CONVERGED, 'the converged exact run')
comparison.REFERENCES.setdefault(ON, 'xppautX with follow_all_branches on')


def description(name):
    return copy.deepcopy(comparison.read_description(comparison.BASE / (name + '.json')))


def closure(d, targets):
    wanted = set(targets)
    for r in reversed(d['runs']):
        if r['name'] in wanted and 'run' in r['start']:
            wanted.add(r['start']['run'])
    d = copy.deepcopy(d)
    d['runs'] = [r for r in d['runs'] if r['name'] in wanted]
    d['differences'] = [v for v in d.get('differences', []) if v['run'] in wanted]
    return d


def workloads(a):
    # (unit, description, target runs, timed) of the selected workloads; a unit is one of them (W699). P1 has its adaptive step
    # and its fixed step, each its own unit.
    models = a.out / 'models'
    models.mkdir()
    py = models / 'PY_S1Bf.ode'
    shutil.copy2(BENCH / 'auto/models/PY_S1Bf_bench.ode', py)
    convert(a, py)
    eq = dict(**{'step.initial': -1}, **{'step.min': 1e-4}, **{'step.max': 50}, **{'limits.steps': 5000}, **{'output.every': 5000}, **{'limits.parameter_min': 200}, **{'limits.parameter_max': 20001},
              **{'mesh.intervals': 100}, **{'mesh.collocation_points': 4}, **{'newton.parameter_tolerance': 1e-4}, **{'newton.state_tolerance': 1e-4}, **{'newton.special_point_tolerance': 1e-4}, max_branch_switches=5)
    d = comparison.codes_of_types(dict(model=str(py.with_suffix('.odex')), reason='P1/E1: W269 PY_S1Bf, freshly converted by final tip', runs=[
        dict(name='steady', kind='equilibrium', start=dict(state='current'), parameter='Iapp', autox=eq),
        dict(name='periodic', kind='periodic', start=dict(run='steady', type='hopf', index=1), parameter='Iapp', autox=copy.deepcopy(eq))]))
    # W551 (#616) traced a BP of XPPAUT's and AUTO-07p's at the third point of P1's cycles (finding 86, AUTO-07p finding 8): the label follows DS < 0 there. The
    # cycles now run as follow_all_branches' job runs them, with ds = +step_size, and neither program labels it (W955: the DS > 0 run W551 did not make).
    fixed = copy.deepcopy(d)
    for r in fixed['runs']:
        r['autox'].update(**{'step.min': abs(r['autox']['step.initial'])}, **{'step.max': abs(r['autox']['step.initial'])}, **{'step.adapt_every': 0}, **{'limits.steps': FIXED_POINT_BUDGET})
    # W955 (#1038): every timed workload is a spec (four_modes.py): the first run, the options its jobs share and the hand runs; E1 and
    # E2 are P1's and P2's diagrams, which follow_all_branches' cycles make whatever the unit times
    result = [('P1', four_modes.unified(d), ['periodic'], True), ('P1-fixed', four_modes.unified(fixed), ['periodic'], True), ('E1', four_modes.unified(d), ['steady'], True)]
    mdb = description('ode_motoneuron6c')
    # A common parameter-bound window on the ascending cycles, before the legacy spurious BP/failure near .6211; it is not an NMX
    # comparison. The jobs take the first run's options, so the window narrows the whole workload (the equilibria then end at .62, not 1).
    mdb['runs'][1]['autox'].update(**{'limits.steps': 100000})
    # and the norm bound the references are given (tools/auto_reference.py FIXED A1): XPPAUT's equilibria down to -10 end at norm 1000, ours went on to 1459
    mdb_options = {'limits.parameter_max': .62, 'limits.norm_max': 1000}
    p2 = four_modes.unified(mdb, hand=(), options=mdb_options)
    p2['xppaut_unavailable'] = {'branch_9': BRANCH_9_CAUSE}
    result += [('P2', p2, ['periodic'], True), ('E2', copy.deepcopy(p2), ['steady'], True)]
    for n in (50, 100, 200, 350):
        model = models / ('E3-%d.ode' % n)
        model.write_text("par p=0\nx[1..%d]'=-x[j]+p\ndone\n" % n)
        convert(a, model)
        e3 = description('tstauto_bigaut')
        e3['model'] = str(model.with_suffix('.odex'))
        result.append(('E3-%d' % n, four_modes.unified(e3), ['steady'], True))
    blocked = description('ode_mu26_blocked')
    result.append(('T1', four_modes.unified(blocked, hand=('hb_soma',)), ['hb_soma'], True))
    t2 = copy.deepcopy(mdb)
    for r in t2['runs'][2:]:
        r['parameters'] = ['CaDen_Max', 'ampPar']
        # DS is arclength of the extended system, not a density increment.
        # Preserve W431's +/-0.1 and DSMAX .5; bound the density in both directions.
        r['autox'].update(**{'limits.parameter_min': 0}, **{'limits.parameter_max': .000336})
    t2 = four_modes.unified(t2, hand=('hb_up', 'hb_down'), options=mdb_options)
    t2['xppaut_unavailable'] = {'branch_9': BRANCH_9_CAUSE}
    # The former traces belong to another parameter order/window. Fresh
    # discrepancies are reported by the pilot, never silently transferred;
    # W456 traced the one this window's pilot reported.
    t2['differences'] = [dict(reference='.auto07p', run='hb_down', side='reference', type='GH', index=i, cause=(
        "AUTO-07p labels five GH on the arm that runs to ampPar 0.82 (hb_down: CaDen_Max falling, ampPar rising; AUTO-07p's tangent orientation is corrected to ours, W579), at ampPar 0.739 to 0.795 "
        "(CaDen_Max 9.7e-5 to 3.8e-5). An independent first Lyapunov coefficient (the model's Fortran right-hand side, quadruple precision, "
        "Kuznetsov's formula) is +8.5e-4 to +1.9e-3 at all 89 points of the arm and +9.1e-4 to +1.25e-3 at the five labels, and agrees with ours "
        "to 1.5e-4: no sign change. The cause is finding 2's (docs/auto07p-findings.md): with EPSL = EPSU = EPSS 1e-7 and 1e-9 AUTO-07p labels none "
        "(W456, docs/auto-references.md).")) for i in range(1, 6)]
    result.append(('T2', t2, ['hb_up', 'hb_down'], True))
    for name in ('ode_mu26_control', 'ode_mu26_blocked', 'ode_ma23'):
        d = description(name)
        result.append((name, four_modes.unified(d), [r['name'] for r in d['runs']], True))
    for name in ('tstauto_lecar', 'tstauto_simplefold', 'tstauto_tsthom', 'izh_class1_integrator', 'izh_class2', 'izh_resonator'):
        d = description(name)
        result.append(('V1-' + name if name.startswith('tstauto') else name, d, [r['name'] for r in d['runs']], False))
    # W557 (#622): continuation from period doublings, tori and homoclinic orbits, as the descriptions of tests/auto run them
    # (their own names; the published models first: the README's table in tests/auto), timed (phase 2).
    for name in SPECIAL_POINT_DESCRIPTIONS:
        d = description(name)
        result.append((name, four_modes.unified(d, options=SHARED_OPTIONS.get(name)), [r['name'] for r in d['runs']], True))
    for name, d, *_ in result:
        d['differences'] = [k for k in d.get('differences', []) if not (name in OFFSET_GONE and k['reference'] == CONVERGED)
                            and not (name in MOTONEURON and k['run'] == 'periodic' and k['reference'] == '.xppaut')] + list(UNION_TRACES.get(name, ()))
        if name in OFFSET_GONE:
            d['curve_runs_on'] = [k for k in d.get('curve_runs_on', []) if k['reference'] != CONVERGED]  # the same offset, as the curve's end (W578)
    if a.check:
        restart = copy.deepcopy(next(d for name, d, _, _ in result if name == 'E3-50'))
        restart['runs'][0]['autox']['limits.steps'] = SMOKE_POINTS
        restart = repeats_description(restart, ['steady'], 2)
        result.append(('V1-E1-restart', restart, [r['name'] for r in restart['runs']], False))
        fixed = description('tstauto_simplefold')
        for r in fixed['runs']:
            r['autox'].update(**{'step.min': abs(r['autox']['step.initial'])}, **{'step.max': abs(r['autox']['step.initial'])}, **{'step.adapt_every': 0})
        result.append(('V1-fixed', fixed, ['steady'], False))
    if a.list:
        for name, *_ in result:
            yield name, None, None, None
        return
    for name, d, targets, timed in result:
        if not selected(a, name):
            continue
        source = REPO / d['model']
        # Native models are restaged too; the same model serves all programs.
        if not source.is_absolute():
            source = source.resolve()
        ode = source.with_suffix('.ode')
        if ode.exists() and source.parent != models:
            folder = models / name
            folder.mkdir()
            target = folder / ode.name
            shutil.copy2(ode, target)
            convert(a, target)
            d['model'] = str(target.with_suffix('.odex'))
        if a.check and not a.plan and not a.pilots:
            # All front ends, generator, saved rows and gate, at the smallest
            # meaningful workload. Explicit --only selects additional short rows.
            if not a.only and name not in ('V1-tstauto_simplefold', 'V1-E1-restart', 'V1-fixed'):
                continue
            for r in d['runs']:
                if r['start'].get('state') == 'current':
                    r['start'].pop('settle', None)
                    r['start'].pop('step', None)
            if name.startswith(('V1-', 'E3-')):
                for r in d['runs']:
                    r['autox']['limits.steps'] = SMOKE_POINTS
            d.pop('differences', None)
        if name in ('P1', 'P1-fixed', 'E1'):
            o = Odex(REPO / d['model'])
            d['parameters'] = dict(o.pars)
            d['initial_conditions'] = dict(o.inits)
        yield name, d, targets, timed


def native(a, d, folder, threads, events, jacobian, measured):
    folder.mkdir(parents=True)
    records, digests = [], {}
    ready = {}

    class Observer:
        def created(self, server):
            self.clock = RunClock(server) if measured else None

        def ready(self, server):
            if measured:
                ready.update(wall_seconds=time.monotonic()-server.started_at, cpu_seconds=process_cpu(server.proc.pid))

        def finished(self, server, run, emitted, ranges):
            if not events and any(e.get('ev') == 'autox.diagram' for e in emitted):
                raise RuntimeError('no-diagram row still received diagram events')
            metric = self.clock.rows[-1] if measured else {}
            lo, hi = ranges[run['name']]
            records.append(dict(run=run['name'], points=hi-lo, **metric))
            if events:
                digests[run['name']] = hashlib.sha256(json.dumps(old_events.points(emitted)).encode()).hexdigest()

    with short_home() as home:
        data, _, _, ranges = comparison.compute(str(a.xppautx), d, threads,
            env=environment(home), run=str(folder), diagram_data=events, jacobian=jacobian, observer=Observer())
    (folder / 'diagram.csv').write_bytes(data)
    save(folder / 'run-ranges.json', ranges)
    save(folder / 'w269-event-digests.json', digests)
    return dict(data=data, ranges=ranges, ready=ready, runs=records, digests=digests)


def first_with_jobs(a, d, folder):
    """(the diagram, the jobs of its autox.joined event) of a description's one run with follow_all_branches on, single-threaded and with the
    finite-difference Jacobian as native() runs a pilot: the event says each job's key, which says the sign of the step it ran with."""
    folder.mkdir(parents=True)
    joined = []

    class Observer:
        def created(self, server):
            pass

        def ready(self, server):
            pass

        def finished(self, server, run, emitted, ranges):
            joined.extend(job for e in emitted if e.get('ev') == 'autox.joined' for job in e['jobs'])

    with short_home() as home:
        data, _, _, _ = comparison.compute(str(a.xppautx), d, 1, env=environment(home), run=str(folder), diagram_data=True, jacobian='difference', observer=Observer())
    (folder / 'diagram.csv').write_bytes(data)
    return data, joined


def foreign(a, d, program, inputs, folder, measured, exact=None):
    folder.mkdir(parents=True)
    args = SimpleNamespace(auto_dir=str(a.auto_dir), xppaut=str(a.xppaut), keep=folder / 'files')
    args.keep.mkdir()
    measurement = {} if measured else None
    with short_home() as home:
        env = environment(home)
        env['OMP_NUM_THREADS'] = os.environ.get('OMP_NUM_THREADS', '1')
        value = reference.reference('series', d, program, args, inputs, measurement,
                exact, process_env=env)
    save(folder / 'reference.json', value)
    save(folder / 'measurement.json', measurement)
    return comparison.checked_reference(value, reference.SUFFIX[program], d), measurement


def refused(name, d, program, measured):
    """Why the reference driver cannot run the description for the program (tools/auto_reference.py's own refusal, with the
    description's traced skip left out: that skip says the program's result is not compared, not that it cannot run), or None."""
    if not (reference.BASE / (name + '.diagram.csv')).exists():
        return None  # the earlier workloads (P1, E1, ...) have no tests/auto description: the driver ran them unrefused before W557
    try:
        reference.check_description(name, {k: v for k, v in d.items() if k != program + '_skip'}, program, measured)
    except reference.Refused as e:
        return str(e)
    return None


def gate(name, d, native_result, refs):
    diffs, measures = comparison.compare_references(name, d, native_result['data'], native_result['ranges'], refs)
    unavailable = [{"program": suffix, "run": r['name'], "reason": r['unavailable']} for suffix, ref in refs.items() for r in ref['runs'] if 'unavailable' in r]
    if name in ('P1', 'P2'):  # the bounded workload: the run of the description's own name ends at the window's bound (a derived branch ends where it does)
        rows = comparison.stored_rows(native_result['data'], native_result['ranges'])
        for r in d['runs']:
            if r['name'] != 'periodic':
                continue
            a = r['autox']
            endpoints = [('xppautX', float(rows[r['name']][-1]['continued_parameter']))]
            endpoints += [(suffix, run['curve'][-1][0]) for suffix, ref in refs.items() for run in ref['runs']
                          if run['name'] == r['name'] and 'unavailable' not in run and run.get('curve')]
            for program, value in endpoints:
                if a['limits.parameter_min'] < value < a['limits.parameter_max']:
                    diffs.append('%s %s/%s ended inside the parameter bounds at %s; not the requested bounded workload' % (name, program, r['name'], value))
    unexpected = [u for u in unavailable if not (u['program'] == '.xppaut' and (u['run'] in ('lpc_soma', 'lpc_dend') or u['run'] in d.get('xppaut_unavailable', {})))]
    return dict(passed=not diffs and not unexpected, differences=diffs, measures=measures, unavailable=unavailable,
                traced_differences=d.get('differences', []), scope='special points plus both directions of every whole branch')


def pilot_gate(a, name, mode, d, initial, refs, out, tag):
    """gate() of the pilots, kept in the attempt's folder under a key of everything it reads (the description, xppautX's
    pilot and the references); an attempt reusing the pilots takes the earlier result for the same key (#525)."""
    key = json_sha([name, d, bytes_sha(initial['data']), initial['ranges'], refs])
    for folder in [out] + ([a.reuse / name / mode] if a.reuse else []):
        kept = folder / ('pilot-gate-%s.json' % tag)
        if kept.exists() and json.loads(kept.read_text())['key'] == key:
            return json.loads(kept.read_text())['result']
    result = gate(name, d, initial, refs)
    save(out / ('pilot-gate-%s.json' % tag), dict(key=key, result=result))
    return result


# W457 (#520): the exact rows' gate. XPPAUT and AUTO-07p difference the right-hand side with a step of 1e-7*(1+max|u|), too large
# for states of 1e-5 to 1e-22 (docs/auto-references.md W455), so a row with the exact Jacobian is not judged against them. It is
# equal work when its special points are xppautX's finite-difference pilot's, in order, and its values are within the gate's
# tolerances of a converged run of the same description. Both follow from one comparison with that run (compare_references,
# the rows as `ours` or as the reference) and one check of the run itself against the pilot (`signature`).

def start_artefact(r, i):
    # W458 (#521): a test function that changes sign between the first two points after a Hopf start labels a point that is
    # nothing (xppautX's BP and XPPAUT's, AUTO-07p's LP on P2's cycles, none of them at tighter EPS and DS): the stored
    # points 2 and 3 of a branch of cycles started at HB are not compared.
    return r['kind'] == 'periodic' and comparison.code_of(r['start'].get('type', '')) == 'HB' and i in (1, 2)


def tightened(d):
    out = copy.deepcopy(d)
    out.pop('differences', None)
    for r in out['runs']:
        a = r['autox']
        for k in ('newton.parameter_tolerance', 'newton.state_tolerance', 'newton.special_point_tolerance'):
            a[k] = a.get(k, reference.DEFAULTS[reference.AUTO_NAMES[k]]) / TIGHTENING
        for k in ('step.initial', 'step.min', 'step.max'):
            a[k] /= REFINEMENT
        a['limits.steps'] *= REFINEMENT
        a['newton.max_iterations'] = max(a.get('newton.max_iterations', 0), CONVERGED_NEWTON)
    return out


def signature(d, data, ranges):
    rows = comparison.stored_rows(data, ranges)
    def points(r):
        run = rows[r['name']]
        labels = comparison.labelled(run, r['kind'])
        return comparison.coincident_sorted(labels, [comparison.row_position(run[i]) for _, i in labels], comparison.location_tolerance(r['autox']))
    return {r['name']: [s for s, i in points(r) if not start_artefact(r, i)] for r in d['runs'] if r['name'] in rows}


def reference_of(d, data, ranges):
    """A diagram as the runs of a reference file (tools/autoxcompare.py read_reference), what compare_references reads of
    another program: the special points (spectrum values as the diagram stores them: multipliers), and every point's
    [parameter, second parameter, norm]."""
    rows = comparison.stored_rows(data, ranges)
    runs = []
    for r in d['runs']:
        if r['name'] not in rows:
            continue
        curve = r['kind'] in ('two_parameter', *comparison.HOMCONT)
        points = [dict(type=symbol, point=i + 1, par=comparison.quantity(rows[r['name']][i], 'par'), norm=comparison.quantity(rows[r['name']][i], 'norm'),
                       period=comparison.quantity(rows[r['name']][i], 'period'), spectrum='multiplier',
                       values=[list(v) for v in comparison.spectrum(rows[r['name']][i])] if i else [],
                       **({'par2': comparison.quantity(rows[r['name']][i], 'par2')} if curve else {}))
                  for symbol, i in comparison.labelled(rows[r['name']], r['kind'])]
        samples = [[comparison.quantity(row, 'par'), comparison.quantity(row, 'par2') if 'continued_parameter2' in row else 0.0, comparison.quantity(row, 'norm')]
                   for row in rows[r['name']] if not curve or 'continued_parameter2' in row]
        runs.append(dict(name=r['name'], points=points, curve=samples))
    return dict(runs=runs)


def converged_pilot(a, d, out, initial):
    """The converged run of the description (untimed, one more pilot), what it is judged by, and whether its special points are
    xppautX's finite-difference pilot's."""
    run = native(a, tightened(d), out / 'pilot-xppautx-converged', 1, True, 'exact', measured=False)
    run['reference'] = reference_of(d, run['data'], run['ranges'])
    run['mismatch'] = converged_mismatch(d, run, initial)
    return run


def converged_mismatch(d, run, initial):
    """None when the converged run's special points are the finite-difference pilot's, in order, else what differs. The
    converged run runs on past a pilot's run that stops at its step limit (W562, D3): its points past that run's end are not
    compared (W578: hill_cycles_pd's lens, gone round once more, has a sixth R2), the cut where clipped_ranges cuts its curve."""
    ranges = clipped_ranges(run['data'], run['ranges'], d, reference_of(d, initial['data'], initial['ranges']))
    want, got = untraced(d, signature(d, initial['data'], initial['ranges']), 'ours'), untraced(d, signature(d, run['data'], ranges), 'reference')
    return None if want == got else 'special points of the converged exact run %s, of the finite-difference pilot %s' % (got, want)


def converged_traced(d):
    """The description's traced differences against the converged run (W578): where that run, at a singular point or an
    ill-conditioned quantity, is not a judge, each with the independent evidence that explains it."""
    return [k for k in d.get('differences', ()) if k['reference'] == CONVERGED]


def untraced(d, points, side):
    """A signature without the special points that converged_traced names on `side` ('ours': xppautX's rows and pilot,
    'reference': the converged run)."""
    dropped = set()
    for k in converged_traced(d):
        at = [i for i, symbol in enumerate(points.get(k['run'], ())) if symbol == k['type']]
        if k['side'] == side and 'quantity' not in k and len(at) >= k['index']:
            dropped.add((k['run'], at[k['index'] - 1]))
    return {run: [symbol for i, symbol in enumerate(symbols) if (run, i) not in dropped] for run, symbols in points.items()}


def converged_compare(name, d, data, ranges, suffix, ref):
    """(differences, measures) of `ref` against the converged run, the stored points that W458 leaves out dropped from both:
    `data` is the side that is `ours` for compare_references and `ref` the other (a row of xppautX against the converged run's
    reference form, or another program's row against the converged run's data)."""
    rows = comparison.stored_rows(data, ranges)
    by_name = {r['name']: r for r in d['runs']}
    seen = {}
    known = converged_traced(d) if suffix == CONVERGED else []
    for r in d['runs']:
        for symbol, i in comparison.labelled(rows[r['name']], r['kind']) if r['name'] in rows else ():
            seen[r['name'], symbol] = seen.get((r['name'], symbol), 0) + 1
            if start_artefact(r, i):
                known.append(dict(reference=suffix, run=r['name'], side='ours', type=symbol, index=seen[r['name'], symbol], cause='W458'))
    if suffix == CONVERGED:
        # W562 (D3): the converged run runs on past a row that stops at its step limit; its curve is cut at our last point
        # (the other program's row is cut in clipped_ranges instead, the converged run being ours there)
        rows = comparison.stored_rows(data, ranges)
        ref = dict(ref, runs=[comparison.stop_at_row_end(rows[r['name']], r, beyond=1) if r['name'] in rows else r for r in ref['runs']])
    # W566: compare_curve compares only the samples inside both curves' ends: the converged side's past the row's end, and the
    # row's before the converged side's start where the run starts from the end of another (to_snic from the cycles'), cut at its step limit
    side = 'reference' if suffix == CONVERGED else 'ours'
    ref = dict(ref, runs=[dict(r, converged=dict(side=side, head=by_name[r['name']]['start'].get('type') == 'EP'),
                               points=[p for p in r['points'] if not start_artefact(by_name[r['name']], abs(p['point']) - 1)])
                          for r in ref['runs']])
    return comparison.compare_references(name, dict(d, differences=known), data, ranges, {suffix: ref})


def clipped_ranges(data, ranges, d, ref):
    """The converged run's ranges cut where each of another program's rows ends (W562, D3): the converged run runs on past a row
    that stops at its step limit, and its samples past that row's last point are not the row's. The cut is the converged sample
    the row's last sample matches, the row followed along the converged curve (as stop_at_row_end cuts a reference at our end),
    read through the stored rows."""
    rows = comparison.stored_rows(data, ranges)
    curve_runs = {r['name']: r['kind'] in ('two_parameter', *comparison.HOMCONT) for r in d['runs']}
    out = dict(ranges)
    for r in ref['runs']:
        if 'unavailable' in r or not r.get('curve') or r['name'] not in rows:
            continue
        stored = rows[r['name']]
        kept = [i for i, row in enumerate(stored) if not curve_runs[r['name']] or 'continued_parameter2' in row]
        if not kept:
            continue
        # the sample the row's end matches, the row followed along the converged curve, and the next one (as stop_at_row_end's
        # beyond=1): the row's end lies between them
        cut = min(comparison.followed_sample(comparison.curve_samples(stored, curve_runs[r['name']]), r['curve']) + 1, len(kept) - 1)
        out[r['name']] = (ranges[r['name']][0], ranges[r['name']][0] + kept[cut] + 1)
    return out


def converged_sides(d, converged, program, folder):
    """The arguments of converged_compare for a row's folder (its saved output): a row of xppautX is `ours` against the converged
    run in reference form; another program's row is the reference to the converged run's data."""
    if program == 'xppautx':
        return ((folder / 'diagram.csv').read_bytes(), json.loads((folder / 'run-ranges.json').read_text()), CONVERGED,
                repeat_references(d, {CONVERGED: converged['reference']})[CONVERGED])
    ref = saved_reference(folder, program, given(d, program))
    return (converged['data'], clipped_ranges(converged['data'], by_original(d, converged['ranges']), d, ref), reference.SUFFIX[program], ref)


def given(d, program):
    """The description a program is given: XPPAUT is not given the limit-point-of-cycles runs, past 600 s each (W436/W437)."""
    return dict(d, runs=[r for r in d['runs'] if not r['name'].startswith('lpc_')]) if program == 'xppaut' else d


def exact_gate(name, d, converged, program, folder):
    """The gate of a row with the exact Jacobian, from its folder (a fresh row's, an imported row's, a pilot's)."""
    sides = converged_sides(d, converged, program, folder)
    diffs, measures = converged_compare(name, d, *sides)
    unavailable = [{"program": sides[2], "run": r['name'], "reason": r['unavailable']} for r in sides[3]['runs'] if 'unavailable' in r]
    return dict(passed=not diffs and not unavailable and converged['mismatch'] is None, differences=([converged['mismatch']] if converged['mismatch'] else []) + diffs,
                measures=measures, unavailable=unavailable, traced_differences=converged_traced(d),
                scope='exact Jacobian: special points of the finite-difference pilot, values within the gate\'s tolerances of the converged exact run')


def exact_gate_refusal(gates):
    # W900: xppautX's exact pilot (gates: label -> gate, each judged against the converged run) not equal work refuses its unit, as a
    # failed gate does: the report would drop its rows. AUTO-07p's is its own program's result, reused and never run again; None when
    # ours is equal work.
    unequal = {label: g for label, g in gates.items() if label == 'xppautx-exact' and not g['passed']}
    if not unequal:
        return None
    return dict(passed=False, differences=['%s: %s' % (label, text) for label, g in unequal.items() for text in (g['differences'] or ['not equal work'])],
                measures=[], unavailable=[], traced_differences=[], scope='exact pilots against the converged run (W900)')


def repeat_window(earlier, count, shortest):
    # W899: the window a restart takes: the earlier attempt's chosen one, so programs not run again compare equal work with those run
    # now; else one sized from the warm-up's shortest run.
    return earlier['chosen'] if earlier else max(count + 1, math.ceil(count * MIN_WINDOW / shortest))


def by_original(d, ranges):
    return {r['name']: ranges[original_run(r['name'])] for r in d['runs'] if 'skip' not in r}


def exact_equations(a, name, d, eqs, start, rhs, out):
    """The equation file AUTO-07p's exact rows run: PY_S1Bf's by hand, or the model's generated (W459) and checked against
    central differences and the Fortran right-hand side (`rhs` None: a plan, which keys the generated text and runs no check,
    W802); None where AUTO-07p has no exact row."""
    if name not in EXACT_AUTO07P:
        return None
    if name in ('P1', 'E1'):
        return HAND_WRITTEN
    text = exact_source.source(eqs, start, d)
    if rhs is None:
        (out / 'exact').mkdir(parents=True, exist_ok=True)
        (out / 'exact/exact.c').write_text(text)
        return out / 'exact/exact.c'
    check = exact_source.check(text, eqs, d, out / 'exact', a.auto_dir, rhs)
    if not check['passed']:
        raise RuntimeError('the generated derivatives of %s fail their check: %s' % (name, out / 'exact/exact-check.json'))
    return out / 'exact/exact.c'


NO_ERROR = dict(by_quantity={}, ratio=0.0)


def worse(a, b):
    return dict(by_quantity={q: max(a['by_quantity'].get(q, 0.0), b['by_quantity'].get(q, 0.0)) for q in a['by_quantity'].keys() | b['by_quantity'].keys()},
                ratio=max(a['ratio'], b['ratio']))


def converged_errors(name, d, converged, program, folder):
    """{run: {'by_quantity': the worst difference of each quantity, 'ratio': the worst difference over its tolerance}} of a row
    (its folder's output) against the converged run, whatever the row's gate: its error beside its time (W445). A run's
    includes those of the runs it started from."""
    _, measures = converged_compare(name, d, *converged_sides(d, converged, program, folder))
    own = {}
    for _, run, quantity, _, diff, tolerance in measures:
        own[original_run(run)] = worse(own.get(original_run(run), NO_ERROR), dict(by_quantity={quantity: diff}, ratio=diff / tolerance))
    # a run starts from a point of the run before it (a Hopf point's period moves its cycles): its error includes theirs. Only
    # the original runs: a repeat restarts its own branch (E1, T1), which would make the chain a cycle
    starts = {r['name']: r['start'].get('run') for r in d['runs'] if r['name'] == original_run(r['name'])}
    errors = {}
    for run in own:
        errors[run], source = NO_ERROR, run
        while source:
            errors[run], source = worse(errors[run], own.get(source, NO_ERROR)), starts.get(source)
    return errors


def reused_errors(a, name, mode, d, converged, recs):
    """The errors an imported row's records already carry (converged_error, converged_error_ratio: with_error), in the shape
    converged_errors gives; None unless the earlier attempt measured against the very converged run of this description
    (its converged.json: the same tightened description and mismatch, the runs being the same program's), so recomputing
    would give the same numbers."""
    earlier = earlier_mode_file(a, name, mode, 'converged.json')
    if not earlier or 'errors' not in earlier or earlier['description'] != tightened(d) or earlier['mismatch'] != converged['mismatch']:
        return None
    return {r['workload'].rsplit('/', 1)[1]: dict(by_quantity=r['converged_error'], ratio=r['converged_error_ratio'])
            for r in recs if r['row'] == 'run' and 'converged_error' in r}


def with_error(record, errors):
    if record['row'] != 'run' or record['workload'].rsplit('/', 1)[1] not in errors:
        return record
    e = errors[record['workload'].rsplit('/', 1)[1]]
    return dict(record, converged_error=e['by_quantity'], converged_error_ratio=e['ratio'])


def repeats_description(d, targets, count):
    out = copy.deepcopy(d)
    for i in range(1, count):
        for r in d['runs']:
            if r['name'] in targets:
                extra = copy.deepcopy(r)
                extra['name'] += '-repeat-%d' % i
                if r['start'].get('state') == 'current':
                    extra['start'] = dict(run=r['name'], type='EP', index=1)
                out['runs'].append(extra)
                out.setdefault('differences', []).extend(dict(k, run=extra['name']) for k in d.get('differences', []) if k['run'] == r['name'])
    return out


def original_run(name):
    return name.split('-repeat-', 1)[0]


def repeat_references(d, refs):
    result = {}
    for suffix, ref in refs.items():
        by_name = {r['name']: r for r in ref['runs']}
        result[suffix] = dict(ref, runs=[dict(by_name[original_run(r['name'])], name=r['name']) for r in d['runs'] if 'skip' not in r])
    return result


def aggregate(result, targets):
    out = {}
    for name in targets:
        runs = [r for r in result['runs'] if r['run'] == name or r['run'].startswith(name + '-repeat-')]
        if not runs:
            continue
        points = sum(r.get('points', 0) for r in runs)
        row = dict(points=points, branches=len(runs))
        if all('wall_seconds' in r for r in runs):
            row.update(wall_seconds=sum(r['wall_seconds'] for r in runs), cpu_seconds=sum(r['cpu_seconds'] for r in runs))
            if points:
                row.update(wall_per_point=row['wall_seconds']/points, cpu_per_point=row['cpu_seconds']/points)
        out[name] = row
    return out


def variants(name, timed, check):
    if check or not timed:
        return [('xppautx-fd-1-diagram', 'xppautx', 1, True, 'difference'), ('xppaut-fd', 'xppaut', 1, False, 'difference'), ('auto07p-fd-1', 'auto07p', 1, False, 'difference')]
    rows = []
    for jac, label in (('difference', 'fd'), ('exact', 'exact')):
        for threads in (1, 2, 4, 'auto'):
            for events in (True, False):
                rows.append(('xppautx-%s-%s-%s' % (label, threads, 'diagram' if events else 'none'), 'xppautx', threads, events, jac))
    rows += [('xppaut-fd', 'xppaut', 1, False, 'difference')]
    rows += [('auto07p-fd-%d' % n, 'auto07p', n, False, 'difference') for n in (1, 2, 4)]
    if name in EXACT_AUTO07P:
        rows += [('auto07p-exact-1', 'auto07p', 1, False, 'exact')]
    return rows


def digest_history(name, result, folder):
    history = []
    for root in (BENCH / 'auto/results', BENCH / 'modeldb-267710/results'):
        for path in root.glob('*w269*/runs.json'):
            raw = json.loads(path.read_text())
            for row in raw if isinstance(raw, list) else raw.get('runs', []):
                for run, v in row.items():
                    if isinstance(v, dict) and 'digest' in v:
                        history.append(dict(source=str(path.relative_to(BENCH)), run=run, digest=v['digest']))
    save(folder / 'w269-digest-comparison.json', dict(workload=name, current=result['digests'], historical=history,
         comparisons={r: dict(matches=[h for h in history if h['run'] == r and h['digest'] == digest],
                              changed_or_different_window=not any(h['run'] == r and h['digest'] == digest for h in history),
                              status='reported; inspect docs/auto-references.md W302, W421, W425, W436-W438 before attributing a changed digest')
                      for r, digest in result['digests'].items()},
         note='W269 used SMT siblings for thread rows. Its old tip is history and is never timed again.'))


# W454 (#517): a program whose code, inputs and options did not change is not run again. A row's key names what its result
# depended on; an earlier attempt's row is imported (its records, its run folder linked) only when every part is equal.
# xppautX's rows depend on tools/autoxcompare.py's driver and xppclient's Server; XPPAUT's and AUTO-07p's on what they are
# given (below, W575), so a change to the xppautX driver is never a change to theirs.
TRACKED = (('tools/autoxcompare.py', ('compute',)), ('tools/xppclient.py', ('Server',)), ('tools/comparison_measure.py', None))


@functools.cache
def measure_key(commit=None):
    # xppautX's measurement code: the tracked files' reachable parts (as of `commit`, or now) and this driver's own function.
    tracked = [(path, (bytes_sha(tracked_text(path, commit).encode()) if roots is None
                       else reachable_sha(tracked_text(path, commit), roots)).encode()) for path, roots in TRACKED]
    return tree_sha([('tracked', tree_sha(tracked).encode()), ('local', measure_sha(native).encode())])


def description_sha(d, engine):
    # What a program is asked to do: the description with the model's contents in place of where this attempt put it (for
    # xppautX, which reads the .odex; XPPAUT and AUTO-07p read the files made from it, their key's inputs), its settings under
    # AUTO's names (W531 renamed them in the descriptions, not in what a program is given) and without what only the gate
    # reads: the explained differences, whether our pilot refined a run's start (W495) and the reason, the description's prose
    # (autoxcompare's required text, which no program is given) (W575, W802).
    d = given(copy.deepcopy(d), engine)
    if engine == 'xppautx':
        d['model'] = sha(d['model'])
    else:
        del d['model']
    d.pop('differences', None)
    d.pop('reason', None)
    for r in d['runs']:
        r.pop('start_refined', None)
        for key in ('auto', 'autox'):  # 'auto' in a description written before W599 renamed it
            if key in r:
                r['autox'] = {reference.AUTO_NAMES.get(n := W809_NAMES['continuation'].get(k, k), n): v for k, v in r.pop(key).items()}
    return json_sha(d)


# W575 (#640): a foreign row depends on its program, the files it is given (auto_reference's auto07p_files/xppaut_files: the
# equations, constants and script; the .ode), what is typed or passed from the description, and the clock. The driver's
# own code is not keyed: a change to it reached old workloads only through those files or a description field.
FOREIGN_CLOCK = ('clock', 'elapsed', 'run_foreground')


@functools.cache
def foreign_timing(commit=None):
    return tree_sha([('comparison_measure.py', reachable_sha(tracked_text('tools/comparison_measure.py', commit), FOREIGN_CLOCK).encode()),
                     *((f.__name__, inspect.getsource(f).encode()) for f in (command, environment, foreign))])


def given_sha(files):
    return tree_sha((name, text.encode()) for name, text in files.items())


def foreign_files(engine, d, start, measured, exact):
    odex = Odex(REPO / d['model'])
    eqs = reference.Equations(odex, d.get('parameters', {}))
    d = given(copy.deepcopy(d), engine)
    if engine == 'auto07p':
        return reference.auto07p_files(d, odex, eqs, start, False, exact, measured)[0]
    return reference.xppaut_files(d, odex, eqs, start)


def kept_files(engine, folder):
    # The files an earlier row gave its program, from the work folders auto_reference kept (files/series, series-homoclinic)
    kept = {}
    for series in sorted((folder / 'files').glob('series*')):
        for f in series.iterdir():
            if engine == 'xppaut' and f.name == 'model.ode':
                kept[series.name[len('series'):] + '/model.ode'] = f.read_text(encoding='utf-8')
            elif engine == 'auto07p' and (f.name in ('eq.f90', 'eqs.f90', 'eq.c', 'run.auto') or f.name.startswith('c.')):
                kept[f.name] = f.read_text(encoding='utf-8')
    return kept


def start_values(data):
    first = comparison.diagram_rows(data)[0]
    return [float(first[k]) for k in first if k.startswith('u0.')]


def import_foreign(source, folder, program, d, inputs):
    # An earlier foreign row's folder, linked into this attempt. AUTO-07p's reference is read again from the output the row
    # kept, so it has this parser's format (W575: W539 added the period to a curve's samples); the link is replaced, never
    # written through, since it is the earlier attempt's file too.
    link_tree(source, folder)
    if program == 'auto07p':
        path = folder / 'reference.json'
        path.unlink()
        save(path, reference.reread_auto07p(d, inputs, folder / 'files' / 'series'))


def saved_reference(folder, program, d):
    """A row's saved reference, checked against the description. Its model's path names the attempt that wrote it, and a row
    reused from another attempt has the same model only by its key (the model's contents): the path checked is this one's."""
    ref = json.loads((folder / 'reference.json').read_text())
    return comparison.checked_reference(dict(ref, model=d['model']), reference.SUFFIX[program], d)


def reference_digest(ref):
    # A foreign row's result without the model's path, which names the attempt's folder: a row reused from another attempt
    # was otherwise never equal to a fresh one (series 22h, 2026-10-23)
    return json_sha({k: v for k, v in ref.items() if k != 'model'})


def row_key(a, engine, d, start, row, cpus, exact=None):
    if engine == 'xppautx':
        return dict(program=executable_sha(a, engine), measure=measure_key(), description=description_sha(d, engine), row=row, cpus=list(cpus))
    return dict(program=executable_sha(a, engine), timing=foreign_timing(), inputs=given_sha(foreign_files(engine, d, start, row['measured'], exact)),
                description=description_sha(d, engine), row=row, cpus=list(cpus), start=start)


def derived_row_key(a, engine, earlier_d, earlier_start, row, cpus, folder):
    # The key of an earlier row that recorded none (a series before W454; a foreign row before W575), from what the earlier
    # attempt kept: its provenance (binaries, commit), its description, the start its pilot found, a foreign row's given files
    # (its folder's); the tracked code as of its commit and this driver's own functions as they are (taken as unchanged, as
    # W452 took common.py).
    commit = earlier_context(a)['provenance']['commit']
    if engine == 'xppautx':
        return dict(program=derived_program_sha(a, engine), measure=measure_key(commit), description=description_sha(earlier_d, engine),
                    row=row, cpus=list(cpus), derived=True)
    return dict(program=derived_program_sha(a, engine), timing=foreign_timing(commit), inputs=given_sha(kept_files(engine, folder)),
                description=description_sha(earlier_d, engine), row=row, cpus=list(cpus), start=earlier_start, derived=True)


def earlier_mode_file(a, name, mode, file):
    # The window and sizing an earlier attempt chose: --window-of's (a pass after the first takes pass 1's, W902), else --reuse's.
    path = (a.window_of or a.reuse) / name / mode / file
    return json.loads(path.read_text()) if path.exists() else None


def kept_description(a, d):
    # An earlier description names a model its attempt wrote by that attempt's path, a folder since moved or deleted (W807):
    # the model is read from the earlier attempt's own copy, at the same place under it (models/...). A model of the repository
    # (tools/models/...) keeps its path.
    if '/attempt-' not in d['model']:
        return d
    return dict(d, model=str(a.reuse / d['model'].split('/attempt-', 1)[1].split('/', 1)[1]))


def earlier_start(a, name, mode):
    path = a.reuse / name / mode / 'pilot-xppautx' / 'diagram.csv'
    return start_values(path.read_bytes()) if path.exists() else None


def earlier_key(a, name, mode, engine, recorded, description_file, row, cpus, folder):
    # The recorded key (a foreign one only when it has the given files'), else the one derived from the earlier attempt's
    # files; None when there is nothing to derive it from. The description part is always the earlier attempt's kept description
    # through description_sha as it is now (W802): a recorded hash is of the description_sha of its day, which a change of what
    # the hash leaves out (the prose) would make unequal for the very same description.
    window = earlier_mode_file(a, name, mode, description_file)
    earlier_d = None if window is None else kept_description(a, window['description'] if description_file == 'window.json' else window)
    if recorded and (engine == 'xppautx' or 'inputs' in recorded):
        return recorded if earlier_d is None else dict(recorded, description=description_sha(earlier_d, engine))
    start = earlier_start(a, name, mode)
    if earlier_d is None or start is None:
        return None
    return derived_row_key(a, engine, earlier_d, start, row, cpus, folder)


def key_differences(have, key):
    return [k for k in key if have is None or have.get(k) != key[k]] if have is not None else ['everything: no earlier key']


def reusable_row(a, name, mode, rep, label, engine, key, row, cpus):
    # (records, folder) of this row of an earlier attempt when it ran valid equal work and its key equals this run's; else
    # (None, why). Imported means the records are copied (marked reused_from) and the run folder linked.
    prefix = name + '/' + mode
    recs = [r for r in earlier_context(a)['records'] if r['engine'] == label and r['repetition'] == rep
            and (r['workload'] == prefix or r['workload'].startswith(prefix + '/'))]
    folder = a.reuse / name / mode / 'runs' / str(rep) / label
    runs = [r for r in recs if r['row'] == 'run']
    if not runs or not (folder / 'gate.json').exists():
        return None, 'no earlier row'
    if not all(r.get('valid') for r in runs):
        return None, 'the earlier row was not valid'
    have = earlier_key(a, name, mode, engine, next((r['reuse_key'] for r in runs if r.get('reuse_key')), None), 'window.json', row, runs[0]['pinned_cpus'], folder)
    if not same_key(have, key):
        return None, 'differs in ' + ', '.join(key_differences(have, key))
    return recs, folder


def reusable_pilot(a, name, mode, program, key):
    folder = a.reuse / name / mode / ('pilot-' + program)
    if not (folder / 'reference.json').exists():
        return None, 'no earlier pilot'
    recorded = folder / 'reuse-key.json'
    have = earlier_key(a, name, mode, program, json.loads(recorded.read_text()) if recorded.exists() else None, 'description.json', key['row'], key['cpus'], folder)
    return (folder, None) if same_key(have, key) else (None, 'differs in ' + ', '.join(key_differences(have, key)))


def plan_reuse(a, name, mode, d, targets, timed, threads_auto, start, phase, pilots_only=False):
    # --plan (a dry run): what an earlier attempt would supply of this workload and what would run, decided by the same
    # keys and checks the series uses. Nothing but xppautX's pilot has run. The plan (common.write_plan) lists what would run.
    imported, would_run, unsupported = 0, [], set()
    for program in ('xppaut', 'auto07p'):
        if refused(name, d, program, timed):  # a program that cannot run the description is recorded, not run (a run's own pilots)
            unsupported.add(program)
            continue
        rd = copy.deepcopy(d)
        key = row_key(a, program, rd, start, dict(label='pilot-' + program, measured=timed), a.cores[:1])  # as a series measures it
        earlier, why = reusable_pilot(a, name, mode, program, key) if a.reuse else (None, 'no --reuse')
        phase('plan: %s pilot %s' % (program, 'imported' if earlier else 'runs: ' + why))
        imported += bool(earlier)
        if not earlier:
            would_run.append('%s pilot: %s' % (program, why))
    if pilots_only or not a.measures or not timed:
        return write_plan(a, name + '/' + mode, would_run, imported)  # no row is measured here: the workload ends after its pilots
    sized = earlier_mode_file(a, name, mode, 'window.json') if a.reuse else None
    count = sized['branch_repetitions'] if name in ('E1', 'T1') and sized else 1
    run_d = repeats_description(d, targets, count)
    exact = exact_equations(a, name, d, reference.Equations(Odex(REPO / d['model']), d.get('parameters', {})), start, None, a.out / name / mode)
    for label, program, threads, events, jac in variants(name, timed, False):
        if program in unsupported:
            continue
        cpus = a.cores[:threads_auto if threads == 'auto' else threads]
        row = dict(label=label, threads=threads, jacobian=jac, events=events, measured=True)
        key = row_key(a, program, run_d, start, row, cpus, exact if jac == 'exact' else None)
        reasons, eligible, counted = set(), True, 0
        for rep in repetitions(a):
            if rep > 0 and not eligible:  # a row that was not equal work in its warm-up has no later repetition
                continue
            recs, why = reusable_row(a, name, mode, rep, label, program, key, row, cpus) if a.reuse else (None, 'no --reuse')
            counted += bool(recs)
            if not recs:
                reasons.add(why)
            elif rep == 0:
                eligible = all(r['equal_work'] for r in recs)
        phase('plan: row %s: %d repetitions imported%s' % (label, counted, '; runs: ' + '; '.join(sorted(reasons)) if reasons else ''))
        imported += counted
        would_run += ['row %s: %s' % (label, why) for why in sorted(reasons)]
    write_plan(a, name + '/' + mode, would_run, imported)


def sized_t2(d, targets, fastest):
    """T2 grows its point count by untimed pilots: (the description at T2_SIZED_POINTS, its old points) when our pilot took
    `fastest` seconds, less than MIN_WINDOW, else (None, old points)."""
    old = d['runs'][-1]['autox']['limits.steps']
    if fastest >= MIN_WINDOW or old >= T2_SIZED_POINTS:
        return None, old
    larger, new = copy.deepcopy(d), T2_SIZED_POINTS
    # Keep both physical parameter windows fixed while taking more steps.
    for r in larger['runs']:
        if r['name'] in targets:
            r['autox']['limits.steps'] = new
            for key in ('step.initial', 'step.max', 'step.min'):
                r['autox'][key] *= old / new
    # AUTO-07p's spurious GH (finding 2) come from the Newton residual, so their count follows the step: at the doubled
    # points and halved steps it labels four, not five (series 22e, 2026-10-22); the traced entries follow it
    larger['differences'] = [k for k in larger.get('differences', []) if not (k['type'] == 'GH' and k['index'] > T2_SIZED_GH)]
    return larger, old


def auto_threads(a, model):
    """xppautX's count for "auto" with its process allowed the comparison's cores (a.cores), which is where the auto rows run:
    the pilot is pinned to one core, so its own count is 1 (W843). An untimed query, read from the program, not computed here."""
    pinned = os.sched_getaffinity(0)
    os.sched_setaffinity(0, a.cores)
    try:
        with short_home() as home:
            return comparison.automatic_threads(str(a.xppautx), model, env=environment(home))
    finally:
        os.sched_setaffinity(0, pinned)


def workload(a, name, d, targets, timed, records, mode='adaptive', branch_repetitions=1):
    out = a.out / name / mode
    out.mkdir(parents=True)
    on = None
    if d.get('unified'):
        # W955 (#1038): the workload's spec becomes the other three programs' description and xppautX's with the option on, from
        # the diagram of the spec's first run with the option on, which holds every branch it finds
        first, joined = first_with_jobs(a, four_modes.on_description(dict(d, runs=d['runs'][:1])), out / 'pilot-xppautx-on-first')
        d, on, on_ranges = four_modes.unfold(d, first, joined)
        save(out / 'description-on.json', on)
    save(out / 'description.json', d)
    original_affinity = os.sched_getaffinity(0)
    os.sched_setaffinity(0, a.cores[:1])
    try:
        began = time.monotonic()

        def phase(text):
            progress(a, '%s/%s: %s (%.0f s)' % (name, mode, text, time.monotonic() - began))

        def stop(g):
            save(out / 'gate.json', g)
            progress(a, 'NOT EQUAL WORK; measurements omitted: %s %s (%d differences, details in %s)' % (name, mode, len(g['differences']), out / 'gate.json'))
            for line in g['differences'][:3]:
                progress(a, '    ' + line[:240])
            return False

        def refuse(reason):
            # W900: the unit stops with its reason (a row or pilot a reuse should have imported, a row not equal work), kept in refused.json
            save(out / 'refused.json', dict(reason=reason))
            progress(a, 'REFUSED %s/%s: %s' % (name, mode, reason[:400]))
            return False

        phase('our pilot starts')
        initial = native(a, d, out / 'pilot-xppautx', 1, True, 'difference', measured=not a.check and timed)
        phase('our pilot finished')
        threads_auto = auto_threads(a, d['model'])
        odex = Odex(REPO / d['model'])
        eqs = reference.Equations(odex, d.get('parameters', {}))
        start = start_values(initial['data'])
        inputs = odex, eqs, start, False
        refs = {}
        if on:
            # the fourth program: xppautX with the option on, the first run's branches read under the names of the runs that follow them
            on_pilot = native(a, on, out / 'pilot-xppautx-on', 1, True, 'difference', measured=False)
            on_ranges.update({n: r for n, r in on_pilot['ranges'].items() if n != d['runs'][0]['name']})
            refs[ON] = reference_of(d, on_pilot['data'], on_ranges)
            phase('the pilot with follow_all_branches on finished')
        if a.plan:
            # a plan times nothing: T2 is sized as the earlier attempt's pilot was (as a run's own pilot decides), then planned in its sized mode
            sizing = earlier_mode_file(a, name, mode, 'pilot-sizing.json') if name == 'T2' and a.reuse else None
            larger = sized_t2(d, targets, sizing['pilot_wall'])[0] if sizing else None
            plan_reuse(a, name, mode, d, targets, timed, threads_auto, start, phase, pilots_only=bool(larger))  # a sized T2's own mode has the rows
            return workload(a, name, larger, targets, timed, records, mode + '-sized') if larger else True
        rhs = reference.check_rhs(a.xppautx, eqs, start, out / 'rhs')
        phase('RHS check %s' % ('passed' if rhs['passed'] else 'FAILED'))
        digest_history(name, initial, out)
        if not rhs['passed']:
            return stop(dict(passed=False, differences=['%s: the right-hand side check failed, see %s' % (name, out / 'rhs')], measures=[],
                             unavailable=[], traced_differences=[], rhs=rhs, scope='stopped after the right-hand side check'))
        pilots, unsupported = {}, set()
        for program in ('xppaut', 'auto07p'):
            rd = given(copy.deepcopy(d), program)
            measured = not a.check and timed
            why = refused(name, d, program, measured)
            if why:
                # W557 (#622): a program that cannot run the description (its driver's own refusal) is recorded, not run
                save(out / ('pilot-%s-unsupported.json' % program), dict(program=program, reason=why))
                phase('%s does not run this description: %s' % (program, why))
                unsupported.add(program)
                continue
            pilot_key = row_key(a, program, rd, start, dict(label='pilot-' + program, measured=measured), a.cores[:1])
            earlier, why = reusable_pilot(a, name, mode, program, pilot_key) if a.reuse else (None, 'no --reuse')
            if earlier:
                import_foreign(earlier, out / ('pilot-' + program), program, rd, inputs)
                ref, metric = saved_reference(out / ('pilot-' + program), program, rd), json.loads((earlier / 'measurement.json').read_text())
                phase('%s pilot REUSED from %s' % (program, a.reuse))
            else:
                refusal = foreign_rerun(a.reuse, name, program)  # W900: before the program runs
                if refusal:
                    return refuse('%s pilot (%s): %s' % (program, why, refusal))
                phase('%s pilot starts%s' % (program, ' (not reused: %s)' % why if a.reuse else ''))
                ref, metric = foreign(a, rd, program, inputs, out / ('pilot-' + program), measured)
                save(out / ('pilot-' + program) / 'reuse-key.json', pilot_key)
                phase('%s pilot finished' % program)
            if program == 'xppaut':
                for r in d['runs']:
                    if r['name'].startswith('lpc_'):
                        ref['runs'].append(dict(name=r['name'], parameters=r['parameters'], points=[], unavailable='past 600 s (W436/W437); deliberately not repeated in this series'))
            if program + '_skip' in d:
                # a traced skip of the description (tests/auto): the run's data is kept for the plots, but not gated
                save(out / ('pilot-%s-not-gated.json' % program), dict(program=program, reason=d[program + '_skip']))
                phase('%s ran; not gated: %s' % (program, d[program + '_skip'][:200]))
                continue
            refs[reference.SUFFIX[program]] = ref
            pilots[program] = metric
            if program == 'xppaut':
                # a reference's differences do not depend on the other: stop before the next pilot when this one already fails
                phase('gate against %s starts' % program)
                g = pilot_gate(a, name, mode, d, initial, refs, out, 'xppaut')
                g['rhs'] = rhs
                if not g['passed']:
                    return stop(g)
        phase('gate starts')
        g = pilot_gate(a, name, mode, d, initial, refs, out, 'both')
        g['rhs'] = rhs
        g['passed'] &= rhs['passed']
        phase('gate finished')
        if not g['passed']:
            return stop(g)
        converged, exact_c = None, None
        if timed:
            # W457/W459: the converged exact run that judges the exact rows and measures every row's error (not for the fixed
            # step, whose step is the workload), and the exact rows' own pilots, untimed, against it
            exact_c = exact_equations(a, name, d, eqs, start, rhs, out)
            if mode != 'fixed':
                phase('converged exact pilot starts')
                try:
                    converged = converged_pilot(a, d, out, initial)
                    phase('converged exact pilot finished%s' % (': ' + converged['mismatch'] if converged['mismatch'] else ''))
                except RuntimeError as e:
                    # tight tolerances and short steps can fail where the description's do not (cycles near a homoclinic orbit):
                    # no converged run, so the exact rows keep the gate of the finite-difference programs
                    save(out / 'converged.json', dict(unavailable=str(e)))
                    phase('converged exact pilot UNAVAILABLE: %s' % str(e)[:300])
            if converged:
                native(a, d, out / 'pilot-xppautx-exact', 1, True, 'exact', measured=False)
                gates = {'xppautx-exact': exact_gate(name, d, converged, 'xppautx', out / 'pilot-xppautx-exact')}
                if exact_c:
                    foreign(a, d, 'auto07p', inputs, out / 'pilot-auto07p-exact', False, exact=exact_c)
                    gates['auto07p-exact'] = exact_gate(name, d, converged, 'auto07p', out / 'pilot-auto07p-exact')
                errors = {**{program + '-fd': converged_errors(name, d, converged, program, out / ('pilot-' + program))
                             for program in ('xppautx', 'xppaut', 'auto07p') if program not in unsupported},
                          **{label: converged_errors(name, d, converged, label.split('-')[0], out / ('pilot-' + label)) for label in gates}}
                save(out / 'converged.json', dict(mismatch=converged['mismatch'], description=tightened(d), exact_pilots=gates, errors=errors))
                for label, g_exact in gates.items():
                    phase('%s pilot against the converged run: %s' % (label, 'equal work' if g_exact['passed'] else 'NOT EQUAL WORK: ' + '; '.join(g_exact['differences'])[:300]))
                refusal = exact_gate_refusal(gates)  # W900: our unequal exact pilot stops its unit
                if refusal:
                    return stop(refusal)
        if a.check or not timed:
            save(out / 'completion.json', dict(passed=True, timed=False))
            return True
        # E1 and T1 repeat the branch inside each fresh session. T2 grows its
        # point count by untimed pilots; no pilot contributes a measured row.
        count = branch_repetitions
        sized = earlier_mode_file(a, name, mode, 'window.json') if a.reuse else None
        if name in ('E1', 'T1') and sized:
            # the earlier attempt's window, so programs not run again compare equal work with those run now
            count = sized['branch_repetitions']
        elif name in ('E1', 'T1'):
            fastest = min(r['wall_seconds'] for r in initial['runs'] if r['run'] in targets)
            count = max(count, math.ceil(MIN_WINDOW / fastest))
        if name == 'T2':
            fastest = min(r['wall_seconds'] for r in initial['runs'] if r['run'] in targets)
            larger, old = sized_t2(d, targets, fastest)
            if larger:
                save(out / 'pilot-sizing.json', dict(old_points=old, chosen_points=T2_SIZED_POINTS, pilot_wall=fastest))
                return workload(a, name, larger, targets, timed, records, mode + '-sized')
        run_d = repeats_description(d, targets, count)
        save(out / 'window.json', dict(branch_repetitions=count, nominal_min_seconds=MIN_WINDOW, description=run_d))
        engines = [e for e in variants(name, timed, a.check) if e[1] not in unsupported]
        required = 4
        if len(a.cores) < required:
            raise ValueError('settled thread rows require four distinct physical cores in the machine record')
        before_series(a)
        baselines, eligibility, row_errors = {}, {}, {}
        shortest = None
        for rep in repetitions(a):
            for label, program, threads, events, jac in rotation(engines, rep):
                if rep > 0 and not eligibility[label]:
                    continue
                cpus = a.cores[:threads_auto if threads == 'auto' else threads]
                os.sched_setaffinity(0, cpus)
                folder = out / 'runs' / str(rep) / label
                progress(a, '%s/%s: repetition %d of %d, row %s' % (name, mode, rep, a.repeats, label))
                os.environ['OMP_NUM_THREADS'] = str(threads)
                os.environ['OPENBLAS_NUM_THREADS'] = '1'
                exact = jac == 'exact'
                fd = given(copy.deepcopy(run_d), program)
                row = dict(label=label, threads=threads, jacobian=jac, events=events, measured=True)
                key = row_key(a, program, run_d, start, row, cpus, exact_c if exact else None)
                recs, source = reusable_row(a, name, mode, rep, label, program, key, row, cpus) if a.reuse else (None, 'no --reuse')
                if recs:
                    if program == 'xppautx':
                        link_tree(source, folder)
                    else:
                        import_foreign(source, folder, program, fd, inputs)
                    agreement = json.loads((folder / 'gate.json').read_text())
                    digest = (bytes_sha((folder / 'diagram.csv').read_bytes()) if program == 'xppautx' else
                              reference_digest(json.loads((folder / 'reference.json').read_text())))
                    progress(a, '%s/%s: row %s REUSED from %s: program, measurement code, inputs and options unchanged' % (name, mode, label, a.reuse))
                    if rep > 0:
                        # The same check as a fresh repetition: against this attempt's repetition 0, which may be fresh or from another attempt
                        agreement = dict(passed=digest == baselines[label])
                    made = [(r['workload'].rsplit('/', 1)[1], r) for r in recs if r['row'] == 'run']
                    new_records = [dict(mark_reused(a, r), reuse_key=key, equal_work=agreement['passed']) for r in recs]
                else:
                    refusal = foreign_rerun(a.reuse, name, program)  # W900: a row of another program is not run again under a reuse
                    if refusal:
                        return refuse('%s/%s row %s (%s): %s' % (name, mode, label, source, refusal))
                    if a.reuse:
                        progress(a, '%s/%s: row %s runs fresh: %s' % (name, mode, label, source))
                    if program == 'xppautx':
                        result = on_full_clock(a, folder, lambda: native(a, run_d, folder, threads, events, jac, True),
                                               row=dict(engine=label, pinned_cpus=list(cpus)))  # W888, W890, W934
                        agreement = gate(name, run_d, result, repeat_references(run_d, refs)) if rep == 0 else dict(passed=bytes_sha(result['data']) == baselines[label])
                        digest = bytes_sha(result['data'])
                    else:
                        ref, result = foreign(a, fd, program, inputs, folder, True, exact=exact_c if exact else None)
                        # the digest of the file as saved, as a reused row's is (W562, D1): ref was rewritten by checked_reference
                        saved = json.loads((folder / 'reference.json').read_text())
                        digest = reference_digest(saved)
                        shared = dict(initial, ranges=by_original(run_d, initial['ranges']))
                        agreement = gate(name, run_d, shared, {reference.SUFFIX[program]: ref}) if rep == 0 else dict(passed=digest == baselines[label])
                        for r in result['runs']:
                            # the saved file's runs: a skipped run is timed but not compared (henon_rot_tr's down, W405)
                            branch = next(v for v in saved['runs'] if v['name'] == r['run'])
                            r['points'] = len(branch.get('curve', []))
                    save(folder / 'gate.json', agreement)
                    made = list(aggregate(result, targets).items())
                    new_records = [dict(workload=name + '/' + mode, engine=label, row='ready', repetition=rep,
                                        valid=result.get('ready') is not None, equal_work=agreement['passed'], reuse_key=key, **(result.get('ready') or {}))]
                    new_records += [dict(workload=name + '/' + mode + '/' + run, engine=label, row='run', repetition=rep,
                                         valid=True, equal_work=agreement['passed'], pinned_cpus=cpus, jacobian=jac, reuse_key=key,
                                         wrapper_wall_seconds=result.get('wrapper_wall_seconds'), **metrics) for run, metrics in made]
                if rep == 0 and exact and converged:
                    # W457: a row with the exact Jacobian is equal work against the converged run, whichever gate its folder was under
                    agreement = exact_gate(name, run_d, converged, program, folder)
                    save(folder / 'gate.json', agreement)
                    new_records = [dict(r, equal_work=agreement['passed']) for r in new_records]
                if rep == 0:
                    baselines[label] = digest
                    eligibility[label] = agreement['passed']
                    if converged:
                        row_errors[label] = (reused_errors(a, name, mode, d, converged, recs) if recs else None) or converged_errors(name, run_d, converged, program, folder)
                if not agreement['passed']:
                    progress(a, 'ROW NOT EQUAL WORK: %s/%s %s repetition %d: %s' % (name, mode, label, rep, '; '.join(agreement.get('differences', ['digest changed from repetition 0']))[:300]))
                    if program == 'xppautx':  # W900: ours stops the unit; another program's (hen_tr's XPPAUT, no R2-R4) is its own, reused
                        return refuse('%s/%s %s repetition %d is not equal work (W900): %s' % (name, mode, label, rep, '; '.join(agreement.get('differences', ['digest changed from repetition 0']))[:300]))
                for run, metrics in made:
                    if rep == 0 and agreement['passed'] and name in ('E1', 'T1'):
                        shortest = metrics['wall_seconds'] if shortest is None else min(shortest, metrics['wall_seconds'])
                records.extend(with_error(r, row_errors.get(label, {})) for r in new_records)
                save(a.out / 'runs.json', records)
                summarize(records, a.out, counted=counted_for(a))
            # W926: where the earlier attempt timed this window without sizing it again, neither does this one (W899 at every stage)
            final = a.reuse and earlier_mode_file(a, name, mode, 'completion.json') and not earlier_mode_file(a, name, mode, 'repeat-sizing.json')
            if rep == 0 and shortest is not None and shortest < MIN_WINDOW and not final:
                # Size all rows from their warm-ups, including exact/parallel
                # rows. Restart excluded warm-ups with the longer common window.
                # the earlier attempt's choice where there is one, as the first stage takes its window (W899): programs not run
                # again then compare equal work with those run now
                earlier = earlier_mode_file(a, name, mode, 'repeat-sizing.json') if a.reuse else None
                longer = repeat_window(earlier, count, shortest)
                save(out / 'repeat-sizing.json', dict(shortest_warmup=shortest, old=count, chosen=longer))
                return workload(a, name, d, targets, timed, records, mode + '-repeat-%d' % longer, longer)
        save(out / 'completion.json', dict(passed=True, timed=True))
        return True
    finally:
        os.sched_setaffinity(0, original_affinity)


def main():
    p = parser(__doc__)
    p.add_argument('--window-of', type=Path, help='W902: an earlier attempt whose chosen windows this run takes (a pass after the first takes pass 1\'s), in place of --reuse\'s for them')
    p.add_argument('--pilots', action='store_true', help='with --only: the full descriptions\' pilots and gates, the converged and exact pilots included, untimed, then stop (W457)')
    a = p.parse_args()
    a.measures = not a.check  # whether a run times rows: a plan, like a pilots run, forces a.check without being one
    if a.plan or a.pilots:
        a.check = True
    initialize(a)
    if a.list:
        print(json.dumps([name for name, *_ in workloads(a)]))
        return
    records, failed, driver_failures = [], [], []
    for unit, d, targets, timed in workloads(a):
        name, mode = ('P1', 'fixed') if unit == 'P1-fixed' else (unit, 'adaptive')
        try:
            progress(a, 'WORKLOAD %s' % unit)
            if not workload(a, name, d, targets, timed, records, mode):
                failed.append(unit)
                if a.stop_on_failure:
                    stop_here(a, unit, 'not equal work, see the differences above', check=a.check, failed_gates=failed, driver_failures=driver_failures,
                              measured_rows=len(records))
        except Exception as e:
            failed.append(unit)
            driver_failures.append(unit)
            save(a.out / name / 'failure.json', dict(error=str(e), type=type(e).__name__, traceback=traceback.format_exc()))
            progress(a, 'FAILED %s: %s' % (unit, e))
            if a.stop_on_failure:
                stop_here(a, unit, '%s: %s' % (type(e).__name__, e), check=a.check, failed_gates=failed, driver_failures=driver_failures,
                              measured_rows=len(records))
    save(a.out / 'completion.json', dict(check=a.check, failed_gates=failed, driver_failures=driver_failures, measured_rows=len(records)))
    # A refused workload means missing measurements: the unit is not done.
    if failed:
        sys.exit('refused or failed workloads: ' + ', '.join(failed))


if __name__ == '__main__':
    main()
